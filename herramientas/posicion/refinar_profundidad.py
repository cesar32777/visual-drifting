"""Ajusta los saltos de los mapas de profundidad de COLMAP al contorno de color de la imagen (ADR 0011).

patch_match_stereo compara ventanas de radio --radio (window_radius de COLMAP, 5 por defecto): junto a un salto de
profundidad, la ventana de un píxel del fondo todavía ve la textura del objeto cercano y se queda con su profundidad.
El objeto sale hasta `radio` px más ancho por lado (el farol de la calle: 7-10 px en el video, 18-21 en el mapa).
Este script corrige esa franja en cada cuadro clave, sin parámetros por clip:

  1. Saltos: pares de píxeles vecinos (8-vecindad) cuyas profundidades difieren más de --salto (relativo). Del lado
     cercano queda `cerca`, del lejano `lejos`.
  2. Franja dudosa: lo que se alcanza desde `cerca` en `radio` pasos sin cruzar otro salto (la superficie cercana
     hasta `radio` px del salto): ahí puede haber fondo con la profundidad del objeto. Lo mismo desde `lejos`, con
     `radio` + 1 pasos, da el anillo de fondo seguro.
  3. Marcadores: fondo = el anillo lejano; objeto = el resto de los píxeles con profundidad fuera de la franja y, en la
     franja, la cresta de la distancia al fondo (para los objetos tan delgados que la franja los cubre enteros: el
     centro de la mancha engordada es el centro del objeto).
  4. Watershed (OpenCV) sobre el cuadro en color: cada píxel de la franja se lo queda el marcador al que llega sin
     cruzar un borde de color fuerte; el límite cae en el contorno de la imagen.
  5. Lo que pasó al fondo toma la profundidad y la normal del fondo, propagadas desde el anillo (media de los vecinos
     ya resueltos, paso a paso); lo que no se alcanza en 2 * radio pasos queda sin profundidad.

Escribe un espacio de trabajo denso nuevo en --salida (no toca --denso): stereo/depth_maps y normal_maps
<img>.geometric.bin refinados (solo de los cuadros de fusion.cfg), stereo/fusion.cfg y patch-match.cfg copiados,
sparse/ copiado e images/ como unión de directorios a la de --denso. Luego corre stereo_fusion sobre --salida como
siempre. Además, <salida>/refinado.json con los píxeles cambiados por cuadro.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/refinar_profundidad.py \
        --denso D:/drifting-video/pruebas/2026-11-29-pase-de-posicion-colmap/denso --salida denso_bordes
"""
import argparse
import json
import os
import shutil
import subprocess
import time

import cv2
import numpy as np

VEC8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def leer_mapa(ruta):
    """Mapa de COLMAP (.bin): 'ancho&alto&canales&' y float32 por planos. Devuelve (alto, ancho[, canales])."""
    b = open(ruta, "rb").read()
    i, dims = 0, []
    for _ in range(3):
        j = b.index(b"&", i)
        dims.append(int(b[i:j]))
        i = j + 1
    w, h, c = dims
    a = np.frombuffer(b[i:], np.float32, w * h * c).reshape(c, h, w)
    return a[0].copy() if c == 1 else np.moveaxis(a, 0, -1).copy()


def escribir_mapa(ruta, a):
    a = np.asarray(a, np.float32)
    h, w = a.shape[:2]
    c = 1 if a.ndim == 2 else a.shape[2]
    planos = a[None] if a.ndim == 2 else np.moveaxis(a, -1, 0)
    with open(ruta, "wb") as f:
        f.write(f"{w}&{h}&{c}&".encode())
        f.write(np.ascontiguousarray(planos).tobytes())


def desplazar(a, dy, dx, relleno=0):
    """a desplazado: out[y, x] = a[y + dy, x + dx] (fuera de la imagen, relleno)."""
    h, w = a.shape[:2]
    out = np.full_like(a, relleno)
    ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
    xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
    out[yd, xd] = a[ys, xs]
    return out


def crecer(semilla, d, salto, pasos):
    """Región alcanzable desde semilla en `pasos` pasos de 8-vecindad, sin cruzar saltos de profundidad."""
    reg = semilla.copy()
    for _ in range(pasos):
        nuevo = reg.copy()
        for dy, dx in VEC8:
            r2 = desplazar(reg, dy, dx, False)
            d2 = desplazar(d, dy, dx, 0)
            nuevo |= r2 & (d > 0) & (d2 > 0) & (np.abs(d - d2) <= salto * np.minimum(d, d2))
        if (nuevo == reg).all():
            break
        reg = nuevo
    return reg


def refinar(d, n, img, radio, salto):
    """Devuelve (profundidad, normal, estadísticas) con la franja de los saltos ajustada al color de img."""
    valido = d > 0
    cerca = np.zeros_like(valido)
    lejos = np.zeros_like(valido)
    for dy, dx in VEC8:
        d2 = desplazar(d, dy, dx, 0)
        par = valido & (d2 > 0)
        cerca |= par & (d2 > d * (1 + salto))
        lejos |= par & (d > d2 * (1 + salto))
    franja = crecer(cerca, d, salto, radio)
    anillo = crecer(lejos, d, salto, radio + 1) & ~franja
    # distancia de cada píxel al lado lejano del salto más próximo; la cresta dentro de la franja marca el objeto
    dist = cv2.distanceTransform((~lejos).astype(np.uint8), cv2.DIST_L2, 5)
    df = np.where(franja, dist, 0).astype(np.float32)
    cresta = franja & (df >= cv2.dilate(df, np.ones((3, 3), np.uint8))) & (df >= 1.5)
    marc = np.zeros(d.shape, np.int32)
    marc[valido & ~franja & ~anillo] = 1          # objeto (y todo lo demás con profundidad, lejos de los saltos)
    marc[cresta] = 1
    marc[anillo] = 2                              # fondo seguro
    marc[~valido] = 3                             # sin profundidad: no decide nada (lo que inunde se queda igual)
    ws = cv2.watershed(np.ascontiguousarray(img), marc.copy())
    # límites (-1): al lado cuyo color promedio (3x3) se parece más
    lim = franja & (ws == -1)
    if lim.any():
        imgf = img.astype(np.float32)
        acc = {k: (np.zeros(d.shape + (3,), np.float32), np.zeros(d.shape, np.float32)) for k in (1, 2)}
        for dy, dx in VEC8:
            w2 = desplazar(ws, dy, dx, 0)
            i2 = desplazar(imgf, dy, dx, 0)
            for k in (1, 2):
                m = (w2 == k).astype(np.float32)
                acc[k][0][...] += i2 * m[..., None]
                acc[k][1][...] += m
        dist_k = {}
        for k in (1, 2):
            media = acc[k][0] / np.maximum(acc[k][1], 1)[..., None]
            dist_k[k] = np.where(acc[k][1] > 0, np.linalg.norm(imgf - media, axis=2), np.inf)
        ws = ws.copy()
        ws[lim] = np.where(dist_k[2][lim] < dist_k[1][lim], 2, 1)
    al_fondo = franja & (ws == 2)
    # profundidad y normal del fondo, propagadas desde el anillo
    d_out, n_out = d.copy(), n.copy()
    conocido = anillo.copy()
    falta = al_fondo.copy()
    for _ in range(2 * radio):
        if not falta.any():
            break
        sd = np.zeros_like(d)
        sn = np.zeros_like(n)
        cnt = np.zeros_like(d)
        for dy, dx in VEC8:
            k2 = desplazar(conocido, dy, dx, False).astype(np.float32)
            sd += desplazar(d_out, dy, dx, 0) * k2
            sn += desplazar(n_out, dy, dx, 0) * k2[..., None]
            cnt += k2
        ok = falta & (cnt > 0)
        d_out[ok] = sd[ok] / cnt[ok]
        nn = sn[ok] / cnt[ok][:, None]
        n_out[ok] = nn / np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-6)
        conocido |= ok
        falta &= ~ok
    d_out[falta] = 0
    n_out[falta] = 0
    est = dict(validos=int(valido.sum()), franja=int(franja.sum()), al_fondo=int(al_fondo.sum()),
               sin_profundidad=int(falta.sum()), cresta=int(cresta.sum()))
    return d_out, n_out, est


def union(destino, origen):
    if os.path.exists(destino):
        return
    subprocess.run(["cmd", "/c", "mklink", "/J", os.path.normpath(destino), os.path.normpath(origen)],
                   check=True, capture_output=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--denso", required=True, help="espacio de trabajo de patch_match_stereo (no se modifica)")
    ap.add_argument("--salida", required=True, help="espacio de trabajo nuevo con los mapas refinados")
    ap.add_argument("--radio", type=int, default=5, help="window_radius de patch_match_stereo (COLMAP: 5)")
    ap.add_argument("--salto", type=float, default=0.1, help="diferencia relativa de profundidad entre vecinos "
                    "que se toma como salto")
    ap.add_argument("--pasadas", type=int, default=1, help="repite el ajuste sobre el mapa ya ajustado (cada "
                    "pasada mueve el salto hasta `radio` px más hacia el objeto, si el color lo respalda)")
    a = ap.parse_args()
    t0 = time.time()
    st = os.path.join(a.salida, "stereo")
    for sub in ("depth_maps", "normal_maps"):
        os.makedirs(os.path.join(st, sub), exist_ok=True)
    for cfg in ("fusion.cfg", "patch-match.cfg"):
        shutil.copy(os.path.join(a.denso, "stereo", cfg), os.path.join(st, cfg))
    if not os.path.exists(os.path.join(a.salida, "sparse")):
        shutil.copytree(os.path.join(a.denso, "sparse"), os.path.join(a.salida, "sparse"))
    union(os.path.join(a.salida, "images"), os.path.join(a.denso, "images"))
    nombres = [ln.strip() for ln in open(os.path.join(a.denso, "stereo", "fusion.cfg")) if ln.strip()]
    res = {"radio": a.radio, "salto": a.salto, "pasadas": a.pasadas, "cuadros": {}}
    for nm in nombres:
        d = leer_mapa(os.path.join(a.denso, "stereo", "depth_maps", nm + ".geometric.bin"))
        n = leer_mapa(os.path.join(a.denso, "stereo", "normal_maps", nm + ".geometric.bin"))
        img = cv2.imread(os.path.join(a.denso, "images", nm))
        d2, n2 = d, n
        est = []
        for _ in range(a.pasadas):
            d2, n2, e = refinar(d2, n2, img, a.radio, a.salto)
            est.append(e)
            if e["al_fondo"] < 1e-3 * e["validos"]:
                break
        escribir_mapa(os.path.join(st, "depth_maps", nm + ".geometric.bin"), d2)
        escribir_mapa(os.path.join(st, "normal_maps", nm + ".geometric.bin"), n2)
        res["cuadros"][nm] = est
        print(nm, est, flush=True)
    res["tiempo_s"] = round(time.time() - t0, 1)
    json.dump(res, open(os.path.join(a.salida, "refinado.json"), "w"), indent=1)
    print("tiempo", res["tiempo_s"], "s")


if __name__ == "__main__":
    main()
