"""Pase de posición (ADR 0011), candidata 1: profundidad de Video Depth Anything alineada a las poses de Blender.

VDA da una profundidad relativa e inversa (disparidad afín: d ~ s / z + o, con s y o desconocidos por cuadro; 0 en el
cielo). Con los puntos del solve de pase_uv.py (--pistas) se ajusta por cuadro 1/z = s*d + o, con z la profundidad
de cámara de cada punto 3D en ese cuadro. El ajuste minimiza el error relativo de profundidad ((s*d + o) * z - 1),
lineal en (s, o), con IRLS de Huber. Tres variantes:
  - cuadro: (s, o) con los puntos de ese cuadro solo.
  - ventana: (s, o) con los puntos de los cuadros t-K..t+K juntos, cada uno con su d (suavizado temporal).
  - global: un solo (s, o) para todo el clip (mide cuánto deriva VDA solo).
Posición por píxel: X = c_t + z * rayo; normal = producto cruz de los gradientes de X (con X suavizado), hacia la
cámara.

Medidas (metricas.json):
  1. Puntos del solve por cuadro y por zona (fachada izq./der. = cerca de los planos de pase_uv dentro de su recorte;
     suelo = más de --altura-suelo por debajo de la cámara del cuadro 0; fondo = el resto a más de --lejos; otros).
  2. Ajuste: error relativo de profundidad y px de reproyección al cuadro 0 (el punto rehecho con la profundidad
     ajustada contra el punto 3D del solve, los dos proyectados con la cámara del cuadro 0), en los puntos del ajuste y
     en mitad retenida (se ajusta con las pistas pares y se mide en las impares). Salto entre cuadros contiguos:
     mediana sobre una grilla de |z(s_t, o_t) / z(s_t-1, o_t-1) - 1| con el mismo d del cuadro t.
  3. Residuo t->0 como la medida 2 de comparar_pase_uv.py: X de cada píxel de t proyectado con la cámara del cuadro 0,
     se deforma el cuadro 0 hacia t y se mide el corrimiento con correlación de fase por parches de 96 px. Se excluye
     lo que el cuadro 0 no ve (fuera del cuadro o tapado: la profundidad proyectada se aparta más de --oclusion de la
     del pase del cuadro 0 en ese píxel). Al lado, los planos de pase_uv (--pase-uv, canal B = plano, A = cobertura)
     con la misma medida, en la zona común.
  4. EXR de posición (RGB = XYZ mundo, A = válido) y normal, y PNG de posición, normal y un damero triplanar, en
     --cuadros-guardar. Con --video, un MP4 del damero triplanar en todos los cuadros (lo que se vería "nadar").

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/pase_posicion.py \
        --item D:/drifting-video/pruebas/2026-11-28-pase-en-render/items/calle \
        --solve D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/solve_calle \
        --pase-uv D:/drifting-video/pruebas/2026-11-28-pase-en-render/pase_calle/uv \
        --salida D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/resultado --video
"""
import argparse
import json
import os
import sys

import cv2
import Imath
import numpy as np
import OpenEXR

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tracking"))
from comparar_pase_uv import residuo_fase, resumen  # noqa: E402

FLOAT = Imath.PixelType(Imath.PixelType.FLOAT)
VARIANTES = ("cuadro", "ventana", "global")


# ---------------------------------------------------------------- lectura

def leer_z(ruta):
    f = OpenEXR.InputFile(ruta)
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    d = np.frombuffer(f.channel("Z", FLOAT), np.float32).reshape(h, w)
    f.close()
    return d


def leer_pase_uv(ruta):
    f = OpenEXR.InputFile(ruta)
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    b, a = (np.frombuffer(c, np.float32).reshape(h, w) for c in f.channels("BA", FLOAT))
    f.close()
    return np.where(a > 0.999, np.rint(b), -1).astype(np.int16)


def escribir_exr(ruta, canales):
    h, w = next(iter(canales.values())).shape
    hd = OpenEXR.Header(w, h)
    hd["channels"] = {k: Imath.Channel(FLOAT) for k in canales}
    f = OpenEXR.OutputFile(ruta, hd)
    f.writePixels({k: np.ascontiguousarray(v, np.float32).tobytes() for k, v in canales.items()})
    f.close()


def leer_cuadros(clip, n):
    cap = cv2.VideoCapture(clip)
    out = []
    for _ in range(n):
        ok, fr = cap.read()
        if not ok:
            break
        out.append(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
    cap.release()
    return out


def bilineal(img, x, y):
    """img en coordenadas continuas (borde del píxel en 0): el centro del píxel j está en j + 0,5."""
    return cv2.remap(img, (x - 0.5).astype(np.float32)[None], (y - 0.5).astype(np.float32)[None],
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[0]


# ---------------------------------------------------------------- cámara

class Camaras:
    def __init__(self, ruta):
        info = json.load(open(ruta, encoding="utf-8"))
        cam = info["camara"]
        self.w, self.h = info["tamano"]
        self.f = cam["focal_px"]
        self.cx, self.cy = cam["principal_px"][0], self.h - cam["principal_px"][1]  # Blender: origen abajo
        self.M = [np.array(m) for m in cam["matrices_por_cuadro"]]
        self.planos = info.get("planos", [])

    def rayos(self, t, x, y):
        """Rayo en el mundo con componente -1 sobre el eje de vista: X = c + z * rayo, z = profundidad de cámara."""
        d = np.stack([(x - self.cx) / self.f, -(y - self.cy) / self.f, -np.ones_like(x)], -1)
        return d @ self.M[t][:3, :3].T

    def a_camara(self, t, X):
        return (X - self.M[t][:3, 3]) @ self.M[t][:3, :3]

    def proyectar(self, t, X):
        q = self.a_camara(t, X)
        z = -q[..., 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.stack([self.cx + self.f * q[..., 0] / z, self.cy - self.f * q[..., 1] / z], -1), z


# ---------------------------------------------------------------- ajuste

def ajustar(d, z, iters=10, delta=0.05):
    """1/z = s*d + o con IRLS de Huber sobre el error relativo (s*d + o)*z - 1. Devuelve (s, o)."""
    A = np.stack([d * z, z], 1)
    wgt = np.ones(len(d))
    so = np.array([1.0, 0.0])
    for _ in range(iters):
        sw = np.sqrt(wgt)
        so = np.linalg.lstsq(A * sw[:, None], sw, rcond=None)[0]
        r = np.abs(A @ so - 1)
        wgt = np.where(r <= delta, 1.0, delta / np.maximum(r, 1e-12))
    return so


def ajustes(obs, n, ventana, sel=None):
    """(s, o) por cuadro para cada variante con las observaciones obs (dict de arrays t, d, z); sel = máscara."""
    t, d, z = obs["t"], obs["d"], obs["z"]
    if sel is None:
        sel = np.ones(len(t), bool)
    ok = sel & (d > 0)
    out = {v: np.zeros((n, 2)) for v in VARIANTES}
    g = ajustar(d[ok], z[ok])
    for k in range(n):
        m = ok & (t == k)
        out["cuadro"][k] = ajustar(d[m], z[m]) if m.sum() >= 3 else g
        mv = ok & (np.abs(t - k) <= ventana)
        out["ventana"][k] = ajustar(d[mv], z[mv])
        out["global"][k] = g
    return out


def errores_ajuste(cams, obs, so, sel):
    """Error relativo de profundidad y px al cuadro 0 de cada observación sel, con (s, o) de su cuadro."""
    t, d, z, x, y, X = obs["t"][sel], obs["d"][sel], obs["z"][sel], obs["x"][sel], obs["y"][sel], obs["X"][sel]
    inv = so[t, 0] * d + so[t, 1]
    zp = np.where(inv > 1e-9, 1 / np.maximum(inv, 1e-9), np.inf)
    rel = np.abs(zp / z - 1)
    px = np.full(len(t), np.nan)
    for k in np.unique(t):
        m = t == k
        Xp = cams.M[k][:3, 3] + zp[m, None] * cams.rayos(k, x[m], y[m])
        p1, _ = cams.proyectar(0, Xp)
        p0, _ = cams.proyectar(0, X[m])
        px[m] = np.linalg.norm(p1 - p0, axis=1)
    return rel, px


def salto(rejilla_d, so):
    """Por cuadro t >= 1: mediana sobre la grilla (d > 0) de |z(so_t) / z(so_t-1) - 1| con el d del cuadro t."""
    out = []
    for k in range(1, len(rejilla_d)):
        d = rejilla_d[k]
        d = d[d > 0]
        a, b = so[k, 0] * d + so[k, 1], so[k - 1, 0] * d + so[k - 1, 1]
        ok = (a > 0) & (b > 0)
        out.append(float(np.median(np.abs(b[ok] / a[ok] - 1))))
    return np.array(out)


# ---------------------------------------------------------------- pase de posición

def posicion(cams, t, d, so, ys, xs):
    inv = so[0] * d + so[1]
    valido = (d > 0) & (inv > 1e-6)
    z = np.where(valido, 1 / np.where(valido, inv, 1), 0)
    X = cams.M[t][:3, 3] + z[..., None] * cams.rayos(t, xs, ys)
    return X, z, valido


def posicion_planos(cams, t, idx, ys, xs):
    """X del rayo de cada píxel contra el plano de su índice (canal B del pase UV)."""
    c = cams.M[t][:3, 3]
    r = cams.rayos(t, xs, ys)
    X = np.zeros(r.shape)
    for k, pl in enumerate(cams.planos):
        m = idx == k
        C, nn = np.array(pl["centro"]), np.array(pl["normal"])
        s = ((C - c) @ nn) / (r[m] @ nn)
        X[m] = c + s[:, None] * r[m]
    return X, idx >= 0


def normales(X, valido, c, sigma=2.0):
    Xs = np.dstack([cv2.GaussianBlur(X[..., i].astype(np.float32), (0, 0), sigma) for i in range(3)])
    gy, gx = np.gradient(Xs, axis=(0, 1))
    n = np.cross(gx, gy)
    n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-12)
    n *= np.where(((c - X) * n).sum(2, keepdims=True) < 0, -1, 1)
    n[~valido] = 0
    return n


def damero(X, n, valido, paso):
    """Damero triplanar en el mundo: el eje de proyección es la componente mayor de la normal."""
    eje = np.argmax(np.abs(n), axis=2)
    out = np.zeros(X.shape[:2], np.uint8)
    for k in range(3):
        a, b = [i for i in range(3) if i != k]
        ch = ((np.floor(X[..., a] / paso) + np.floor(X[..., b] / paso)) % 2).astype(np.uint8)
        out[eje == k] = ch[eje == k]
    col = np.array([[40, 40, 40], [230, 230, 230]], np.uint8)[out]
    col[..., 0] = np.where(eje == 0, 255, col[..., 0])  # tinte por eje: x rojo, y verde, z azul
    col[..., 1] = np.where(eje == 1, np.maximum(col[..., 1], 140), col[..., 1])
    col[..., 2] = np.where(eje == 2, np.maximum(col[..., 2], 140), col[..., 2])
    col[~valido] = 0
    return col


def mapa_a_cuadro0(cams, X, valido, z0_mapa, oclusion):
    """Píxel de t -> píxel del cuadro 0 (índice, para remap) y máscara de lo que el cuadro 0 ve."""
    p, z = cams.proyectar(0, X)
    h, w = valido.shape
    u, v = p[..., 0] - 0.5, p[..., 1] - 0.5
    dentro = valido & (z > 0) & (u >= 0) & (u < w - 1) & (v >= 0) & (v < h - 1)
    visto = dentro.copy()
    if z0_mapa is not None:
        zm = cv2.remap(z0_mapa.astype(np.float32), np.where(dentro, u, -1).astype(np.float32),
                       np.where(dentro, v, -1).astype(np.float32), cv2.INTER_NEAREST, borderValue=0)
        visto &= (zm > 0) & (np.abs(z / np.where(zm > 0, zm, 1) - 1) < oclusion)
    return np.where(dentro, u, -1).astype(np.float32), np.where(dentro, v, -1).astype(np.float32), dentro, visto


# ---------------------------------------------------------------- main

def zonas_puntos(cams, X, a):
    """Zona de cada punto 3D: 0 fachada izq., 1 fachada der. (planos 0 y 1 de pase_uv), 2 suelo, 3 fondo, 4 otros."""
    q = cams.a_camara(0, X)
    zona = np.full(len(X), 4)
    zona[-q[:, 2] > a.lejos] = 3
    zona[q[:, 1] < -a.altura_suelo] = 2
    for k, pl in enumerate(cams.planos[:2]):
        C, nn, ux, vy = (np.array(pl[c]) for c in ("centro", "normal", "eje_u", "eje_v"))
        u0, u1, v0, v1 = pl["recorte_uv"] or pl["extension_uv"]
        u, v, dist = (X - C) @ ux, (X - C) @ vy, np.abs((X - C) @ nn)
        dref = np.median(-q[:, 2])
        m = (dist < 0.05 * dref) & (u >= u0) & (u <= u1) & (v >= v0) & (v <= v1)
        lado = 0 if (C - cams.M[0][:3, 3]) @ cams.M[0][:3, 0] < 0 else 1
        zona[m] = lado
    return zona


NOMBRES_ZONA = ["fachada_izq", "fachada_der", "suelo", "fondo", "otros"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--item", required=True, help="item de la app: source.mp4 y depth_<modelo>/exr")
    ap.add_argument("--modelo", default="vitb")
    ap.add_argument("--solve", required=True, help="carpeta de pase_uv.py con camara.json y pistas.json")
    ap.add_argument("--pase-uv", help="carpeta uv/ de pase_uv.py (planos) para comparar el residuo")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--ventana", type=int, default=12, help="variante ventana: cuadros a cada lado")
    ap.add_argument("--altura-suelo", type=float, default=1.0, help="zona suelo: tanto por debajo de la cámara 0")
    ap.add_argument("--lejos", type=float, default=15.0, help="zona fondo: profundidad en el cuadro 0")
    ap.add_argument("--oclusion", type=float, default=0.1)
    ap.add_argument("--mascara", help="carpeta con mascara_<t:05d>.png (255 = objeto que se mueve, se excluye)")
    ap.add_argument("--cuadros-guardar", type=int, nargs="+", default=[0, 60, 119])
    ap.add_argument("--cada", type=int, default=10, help="cuadros medidos con el residuo, además de los guardados")
    ap.add_argument("--video", action="store_true", help="MP4 del damero triplanar en todos los cuadros")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)

    cams = Camaras(os.path.join(a.solve, "camara.json"))
    pistas = json.load(open(os.path.join(a.solve, "pistas.json"), encoding="utf-8"))["pistas"]
    exr = os.path.join(a.item, f"depth_{a.modelo}", "exr")
    n = len(cams.M)
    h, w = cams.h, cams.w
    Xp = np.array([p["xyz"] for p in pistas])
    zona = zonas_puntos(cams, Xp, a)
    met = dict(cuadros=n, puntos_solve=len(pistas), ventana=a.ventana)

    # observaciones: (cuadro, pista, x, y) de cada marca, su d de VDA y la z de cámara del punto 3D
    filas = np.array([(m[0], i, m[1], m[2]) for i, p in enumerate(pistas) for m in p["marcas"] if m[0] < n])
    obs = dict(t=filas[:, 0].astype(int), i=filas[:, 1].astype(int), x=filas[:, 2], y=filas[:, 3])
    obs["X"] = Xp[obs["i"]]
    obs["zona"] = zona[obs["i"]]
    obs["d"] = np.zeros(len(filas))
    obs["z"] = np.zeros(len(filas))
    paso_g = 8
    gy, gx = np.mgrid[paso_g // 2:h:paso_g, paso_g // 2:w:paso_g]
    rejilla = []
    for k in range(n):
        d = leer_z(os.path.join(exr, f"frame_{k:05d}.exr"))
        m = obs["t"] == k
        obs["d"][m] = bilineal(d, obs["x"][m], obs["y"][m])
        obs["z"][m] = -cams.a_camara(k, obs["X"][m])[:, 2]
        rejilla.append(d[gy, gx])
    # 1. puntos por cuadro y zona
    por_zona = np.zeros((n, len(NOMBRES_ZONA)), int)
    np.add.at(por_zona, (obs["t"], obs["zona"]), 1)
    tot = por_zona.sum(1)
    cielo = np.bincount(obs["t"][obs["d"] <= 0], minlength=n)
    met["puntos_por_cuadro"] = dict(min=int(tot.min()), mediana=float(np.median(tot)), max=int(tot.max()),
                                    cuadros_menos_50=int((tot < 50).sum()), en_cielo_d0=int(cielo.sum()))
    met["puntos_por_zona"] = {nm: dict(puntos_3d=int((zona == z).sum()), min=int(por_zona[:, z].min()),
                                       mediana=float(np.median(por_zona[:, z])), max=int(por_zona[:, z].max()),
                                       cuadros_menos_10=int((por_zona[:, z] < 10).sum()))
                              for z, nm in enumerate(NOMBRES_ZONA)}
    met["puntos_cada_20"] = {int(k): dict(total=int(tot[k]), **{nm: int(por_zona[k, z]) for z, nm in enumerate(NOMBRES_ZONA)})
                             for k in list(range(0, n, 20)) + [n - 1]}
    print("puntos", json.dumps(met["puntos_por_cuadro"]), json.dumps(met["puntos_por_zona"]), flush=True)

    # 2. ajustes
    so = ajustes(obs, n, a.ventana)
    pares = obs["i"] % 2 == 0
    so_pares = ajustes(obs, n, a.ventana, pares)
    met["ajuste"] = {}
    ok = obs["d"] > 0
    for v in VARIANTES:
        rel, px = errores_ajuste(cams, obs, so[v], ok)
        rel_r, px_r = errores_ajuste(cams, obs, so_pares[v], ok & ~pares)
        tt = obs["t"][ok]
        sal = salto(rejilla, so[v])
        met["ajuste"][v] = dict(
            error_rel=resumen(rel.tolist()), px_cuadro0=resumen(px[tt > 0].tolist()),
            retenida_error_rel=resumen(rel_r.tolist()), retenida_px_cuadro0=resumen(px_r[obs["t"][ok & ~pares] > 0].tolist()),
            px_cuadro0_por_zona={nm: resumen(px[(tt > 0) & (obs["zona"][ok] == z)].tolist()) for z, nm in enumerate(NOMBRES_ZONA)},
            salto_contiguo=dict(mediana=round(float(np.median(sal)), 5), p95=round(float(np.percentile(sal, 95)), 5),
                                max=round(float(sal.max()), 5), cuadro_max=int(np.argmax(sal) + 1)),
            s=resumen(so[v][:, 0].tolist()), o=resumen(so[v][:, 1].tolist()))
        print("ajuste", v, json.dumps(met["ajuste"][v]), flush=True)
    np.savez(os.path.join(a.salida, "ajustes.npz"), **{v: so[v] for v in VARIANTES})

    # 3 y 4. pase de posición, residuo y salidas
    cuadros = leer_cuadros(os.path.join(a.item, "source.mp4"), n)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64) + 0.5
    d0 = leer_z(os.path.join(exr, "frame_00000.exr"))
    z0 = {v: posicion(cams, 0, d0, so[v][0], ys, xs)[1] for v in VARIANTES}
    medir = sorted(set(range(0, n, a.cada)) | set(a.cuadros_guardar) | {n - 1})
    met["residuo"] = {}
    acum = {}
    vw = None
    if a.video:
        vw = cv2.VideoWriter(os.path.join(a.salida, "damero_ventana.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 25,
                             (w // 2 * 2, h // 2))
    paso_damero = None
    for k in range(n):
        if k not in medir and not a.video:
            continue
        d = leer_z(os.path.join(exr, f"frame_{k:05d}.exr"))
        mov = np.zeros((h, w), bool)
        if a.mascara:
            mp = os.path.join(a.mascara, f"mascara_{k:05d}.png")
            if os.path.exists(mp):
                mov = cv2.imread(mp, cv2.IMREAD_GRAYSCALE) > 127
        Xv, zv, vv = posicion(cams, k, d, so["ventana"][k], ys, xs)
        nv = normales(Xv, vv, cams.M[k][:3, 3])
        if paso_damero is None:
            paso_damero = float(np.median(zv[vv])) / 12
        if vw is not None:
            dm = damero(Xv, nv, vv, paso_damero)
            lado = np.hstack([cv2.resize(cuadros[k], (w // 2, h // 2)), cv2.resize(dm, (w // 2, h // 2))])
            cv2.putText(lado, f"t={k}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)
            vw.write(cv2.cvtColor(lado, cv2.COLOR_RGB2BGR))
        if k not in medir:
            continue
        fila = {}
        idx = leer_pase_uv(os.path.join(a.pase_uv, f"frame_{k:05d}.exr")) if a.pase_uv else None
        en_planos = (idx >= 0) if idx is not None else None
        for v in VARIANTES:
            X, z, val = (Xv, zv, vv) if v == "ventana" else posicion(cams, k, d, so[v][k], ys, xs)
            u, vv0, dentro, visto = mapa_a_cuadro0(cams, X, val & ~mov, z0[v], a.oclusion)
            pred = cv2.remap(cuadros[0], u, vv0, cv2.INTER_LINEAR)
            r = residuo_fase(pred, cuadros[k], visto)
            fila[v] = dict(residuo_px=resumen(r), valido=round(float(val.mean()), 3), visto=round(float(visto.mean()), 3))
            acum.setdefault(v, []).extend(r if k > 0 else [])
            if idx is not None:
                rp = residuo_fase(pred, cuadros[k], visto & en_planos)
                fila[v]["residuo_en_planos_px"] = resumen(rp)
                acum.setdefault(v + "_en_planos", []).extend(rp if k > 0 else [])
        if idx is not None:
            Xq, vq = posicion_planos(cams, k, idx, ys, xs)
            u, vv0, dentro, _ = mapa_a_cuadro0(cams, Xq, vq & ~mov, None, a.oclusion)
            pred = cv2.remap(cuadros[0], u, vv0, cv2.INTER_LINEAR)
            # zona común: dentro de los planos y vista en el cuadro 0 por el pase de posición (ventana)
            _, _, _, visto_v = mapa_a_cuadro0(cams, Xv, vv & ~mov, z0["ventana"], a.oclusion)
            rq = residuo_fase(pred, cuadros[k], dentro & visto_v)
            fila["planos"] = dict(residuo_px=resumen(rq), cobertura=round(float(vq.mean()), 3))
            acum.setdefault("planos", []).extend(rq if k > 0 else [])
        met["residuo"][int(k)] = fila
        print("residuo", k, json.dumps({kk: vv_["residuo_px"] for kk, vv_ in fila.items()}), flush=True)
        if k in a.cuadros_guardar:
            c = cams.M[k][:3, 3]
            escribir_exr(os.path.join(a.salida, f"posicion_{k:05d}.exr"),
                         {"R": Xv[..., 0], "G": Xv[..., 1], "B": Xv[..., 2], "A": vv.astype(np.float32)})
            escribir_exr(os.path.join(a.salida, f"normal_{k:05d}.exr"),
                         {"R": nv[..., 0], "G": nv[..., 1], "B": nv[..., 2], "A": vv.astype(np.float32)})
            # PNG: posición relativa a la cámara del cuadro 0 con período de 4 pasos de damero; normal en ejes de
            # la cámara del cuadro 0 (x der., y arriba, z hacia la cámara) a RGB
            q = cams.a_camara(0, Xv)
            pos = ((q / (4 * paso_damero)) % 1.0 * 255).astype(np.uint8)
            pos[~vv] = 0
            nn = (nv @ cams.M[0][:3, :3] * 0.5 + 0.5) * 255
            nn[~vv] = 0
            cv2.imwrite(os.path.join(a.salida, f"posicion_{k:03d}.png"), cv2.cvtColor(pos, cv2.COLOR_RGB2BGR))
            cv2.imwrite(os.path.join(a.salida, f"normal_{k:03d}.png"), cv2.cvtColor(nn.astype(np.uint8), cv2.COLOR_RGB2BGR))
            cv2.imwrite(os.path.join(a.salida, f"damero_{k:03d}.png"),
                        cv2.cvtColor(damero(Xv, nv, vv, paso_damero), cv2.COLOR_RGB2BGR))
    if vw is not None:
        vw.release()
    met["residuo_t>0"] = {k: resumen(v) for k, v in acum.items()}
    met["paso_damero"] = paso_damero
    with open(os.path.join(a.salida, "metricas.json"), "w", encoding="utf-8") as f:
        json.dump(met, f, indent=1, ensure_ascii=False)
    print("residuo t>0", json.dumps(met["residuo_t>0"]), flush=True)


if __name__ == "__main__":
    main()
