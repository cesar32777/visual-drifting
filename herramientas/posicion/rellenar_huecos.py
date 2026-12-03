"""Puntos de relleno para los huecos interiores de la malla del pase (T52, ADR 0011).

En cada cuadro clave, con la cobertura A y la posición del pase ya renderizado (render_malla.py):
  1. Hueco interior = lo que cierra un cierre morfológico de A con un disco de radio r: los píxeles sin malla que no
     están a menos de r de un píxel "hondo" del hueco (a más de r de toda malla). El borde del cuadro cuenta como
     hueco, así que lo pegado al borde, el cielo y lo lejano quedan abiertos. r sale de los datos (--radio 0): en
     todos los cuadros clave, el mayor salto (en log) entre los radios inscritos de los huecos separa los chicos
     (huecos en la superficie) de los grandes (cielo y fondo); r es la media geométrica de los dos lados del salto.
     Antes se quitan de A las bandas de menos de 2 * --delgado px de ancho (apertura): un objeto delgado (el cable,
     el farol contra el cielo) no encierra un hueco. --delgado = 10 px es el engorde de la malla en los objetos
     delgados (ADR 0011: ~5 px de la ventana de patch_match y 4-5 de Poisson), no un ajuste al clip.
  2. En esos píxeles se interpola la inversa de la profundidad (1/z) con la ecuación de Laplace, fija en el borde
     del hueco a la de la malla (SOR rojo-negro). El borde que es silueta de algo delante (z < 0,85 del borde más
     lejano a menos de 2 * --delgado px) no fija nada: el hueco detrás del farol se cierra con la pared, no con una
     membrana del farol a la pared. 1/z es lineal en la imagen sobre un plano, así que un hueco en
     una pared se cierra con el mismo plano; entre dos superficies queda una superficie lisa que las une sin escalón.
  3. Cada píxel rellenado se lleva al mundo con la cámara de ese cuadro, con su normal (de la superficie
     interpolada) y su color, y se agrega a la nube fusionada. La malla sale de esa nube con la cadena de siempre
     (poisson_mesher, limpiar_malla.py, recortar_espacio_libre.py, ...): queda fija en el mundo, y lo que un cuadro
     clave ve a través del relleno se vuelve a recortar.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/rellenar_huecos.py \
        --pase pase_r5v3 --denso denso_bordes --nube fused.ply --salida fused_relleno.ply [--mapas carpeta]

Escribe <salida> (nube + relleno, mismo formato que stereo_fusion) y <salida>.json (radio, puntos por cuadro).
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(os.path.dirname(AQUI)))
import malla_ply  # noqa: E402
from recortar_espacio_libre import qrot  # noqa: E402
from app.pase_posicion import _leer_rgba  # noqa: E402


def camaras(denso):
    cam = [ln.split() for ln in open(os.path.join(denso, "sparse", "cameras.txt")) if ln[0] != "#"][0]
    K = (int(cam[2]), int(cam[3]), *map(float, cam[4:8]))
    poses = {}
    for ln in open(os.path.join(denso, "sparse", "images.txt")):
        s = ln.split()
        if len(s) == 10 and s[-1].endswith(".png"):
            poses[s[-1]] = (qrot(list(map(float, s[1:5]))), np.array(list(map(float, s[5:8]))))
    return K, poses


def cobertura(pase, k, dp):
    P = _leer_rgba(os.path.join(pase, "posicion", f"frame_{k:05d}.exr"))
    A = P[..., 3] > 0.5
    return A, P[..., :3].astype(np.float64) - dp


def radio_inscrito(A):
    """Radio inscrito (máximo de la transformada de distancia) de cada componente de ~A, con el borde como hueco."""
    h = np.pad(~A, 1, constant_values=True).astype(np.uint8)
    n, lab = cv2.connectedComponents(h, connectivity=8)
    dt = cv2.distanceTransform(h, cv2.DIST_L2, 5)
    mx = np.zeros(n)
    np.maximum.at(mx, lab.ravel(), dt.ravel())
    return mx[1:]


def disco(r):
    d = 2 * int(np.ceil(r)) + 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (d, d))


def grueso(A, delgado):
    """A sin las bandas de menos de 2 * delgado + 1 px de ancho (apertura con un disco)."""
    return cv2.morphologyEx(A.astype(np.uint8), cv2.MORPH_OPEN, disco(delgado)) > 0 if delgado > 0 else A


def interior(A, r, delgado):
    """Píxeles sin malla que el cierre de A (sin lo delgado) con un disco de radio r cubre (borde = hueco)."""
    p = int(np.ceil(r)) + 2
    h = np.pad(~grueso(A, delgado), p, constant_values=True).astype(np.uint8)
    abierto = cv2.dilate(cv2.erode(h, disco(r)), disco(r))
    return ((h > 0) & (abierto == 0))[p:-p, p:-p] & ~A


def ocluyentes(z, A, libre, delgado):
    """Píxeles del borde del hueco que están delante de otro borde cercano (z < 0,85 del z máximo del borde a menos de
    2 * delgado px): son la silueta de un objeto que tapa la superficie de atrás (el farol delante de la pared). No
    fijan el relleno (borde natural), así que el hueco se cierra con la superficie de atrás y no con una membrana entre
    las dos. 0,85 es el salto de profundidad de borde de medir_planos.mascara_farol (0,15 * d)."""
    borde = A & (cv2.dilate(libre.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
    zb = np.where(borde, z, 0).astype(np.float32)
    zmax = cv2.dilate(zb, disco(2 * delgado))
    return borde & (z < 0.85 * zmax)


def dentro_de_rango(w, conocido, libre):
    """Principio del máximo: en cada componente del hueco, la solución de Laplace queda entre el mínimo y el máximo
    de los píxeles que la fijan. Lo que sale de ese rango es un píxel que el SOR no asentó (canales de 1 px con borde
    natural); se descarta."""
    n, lab = cv2.connectedComponents(libre.astype(np.uint8), connectivity=4)
    labd = cv2.dilate(lab.astype(np.float32), np.ones((3, 3), np.uint8)).astype(np.int64)
    b = conocido & (labd > 0)
    lo = np.full(n, np.inf)
    hi = np.full(n, -np.inf)
    np.minimum.at(lo, labd[b], w[b])
    np.maximum.at(hi, labd[b], w[b])
    return libre & (w >= lo[lab] - 1e-6) & (w <= hi[lab] + 1e-6) & (w > 0)


def laplace(w, conocido, libre, iters=4000, tol=1e-7):
    """Resuelve Laplace en los píxeles libres (vecinos-4), fijo en los conocidos; los demás vecinos no cuentan
    (borde natural). SOR rojo-negro; arranca del conocido más cercano."""
    _, lab = cv2.distanceTransformWithLabels((~conocido).astype(np.uint8), cv2.DIST_L2, 5,
                                             labelType=cv2.DIST_LABEL_PIXEL)
    ys, xs = np.nonzero(conocido)
    val = np.zeros(lab.max() + 1)
    val[lab[ys, xs]] = w[ys, xs]
    w = np.where(conocido, w, 0.0)
    w[libre] = val[lab[libre]]
    H, W = w.shape
    vy, vx = np.nonzero(libre)
    valido = conocido | libre
    vecinos, pesos = [], []
    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        ny, nx = np.clip(vy + dy, 0, H - 1), np.clip(vx + dx, 0, W - 1)
        ok = valido[ny, nx] & (ny == vy + dy) & (nx == vx + dx)
        vecinos.append(ny * W + nx)
        pesos.append(ok.astype(np.float64))
    vecinos, pesos = np.stack(vecinos, 1), np.stack(pesos, 1)
    suma = pesos.sum(1)
    sirve = suma > 0
    idx = vy * W + vx
    color = ((vy + vx) % 2).astype(bool)
    wf = w.ravel()
    n = max(len(idx), 1)
    omega = 2 / (1 + np.sin(np.pi / max(np.sqrt(n), 2)))
    for it in range(iters):
        cambio = 0.0
        for c in (False, True):
            m = (color == c) & sirve
            nuevo = (wf[vecinos[m]] * pesos[m]).sum(1) / suma[m]
            d = nuevo - wf[idx[m]]
            wf[idx[m]] += omega * d
            if d.size:
                cambio = max(cambio, float(np.abs(d).max()))
        if cambio < tol:
            break
    return wf.reshape(H, W), it + 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pase", required=True, help="pase de la malla de la cadena (posicion/frame_NNNNN.exr)")
    ap.add_argument("--denso", required=True, help="espacio denso (sparse/, stereo/fusion.cfg, images/)")
    ap.add_argument("--nube", required=True, help="fused.ply de stereo_fusion")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--radio", type=float, default=0, help="radio del cierre en px (0 = inferido de los datos)")
    ap.add_argument("--delgado", type=float, default=10, help="semiancho en px de lo que no encierra huecos")
    ap.add_argument("--mapas", help="carpeta para un PNG por cuadro clave (relleno en verde)")
    a = ap.parse_args()
    t0 = time.time()
    K, poses = camaras(a.denso)
    W, H, fx, fy, cx, cy = K
    claves = [ln.strip() for ln in open(os.path.join(a.denso, "stereo", "fusion.cfg")) if ln.strip()]
    dp = json.load(open(os.path.join(a.pase, "render.json"), encoding="utf-8"))["desplazamiento_posicion"]
    cob = {nm: cobertura(a.pase, int(nm[6:11]), dp) for nm in claves}

    radios = np.sort(np.concatenate([radio_inscrito(grueso(A, a.delgado)) for A, _ in cob.values()]))
    radios = radios[radios >= 1]
    g = np.diff(np.log(radios))
    i = int(np.argmax(g))
    r = a.radio or float(np.sqrt(radios[i] * radios[i + 1]))
    print(f"radio: {r:.1f} px (salto entre {radios[i]:.1f} y {radios[i + 1]:.1f})", flush=True)

    uu, vv = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
    rayo = np.stack([(uu - cx) / fx, (vv - cy) / fy, np.ones_like(uu)], -1)
    puntos, por_cuadro = [], {}
    if a.mapas:
        os.makedirs(a.mapas, exist_ok=True)
    for nm in claves:
        R, t = poses[nm]
        A, X = cob[nm]
        z = np.zeros((H, W))
        z[A] = (X[A] @ R.T + t)[:, 2]
        A &= z > 1e-6
        libre = interior(A, r, a.delgado)
        if not libre.any():
            por_cuadro[nm] = 0
            continue
        w = np.where(A, 1.0 / np.maximum(z, 1e-9), 0.0)
        ocl = ocluyentes(z, A, libre, a.delgado)
        w, iters = laplace(w, A & ~ocl, libre)
        lleno = A | libre
        Xc = rayo / np.maximum(w, 1e-9)[..., None]
        Xc[~lleno] = np.nan
        # normal de la superficie interpolada (diferencias centradas en la imagen), hacia la cámara
        du = np.zeros_like(Xc)
        dv = np.zeros_like(Xc)
        du[:, 1:-1] = Xc[:, 2:] - Xc[:, :-2]
        dv[1:-1] = Xc[2:] - Xc[:-2]
        n = np.cross(du, dv)
        n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-12)
        n *= -np.sign((n * Xc).sum(-1, keepdims=True))
        ok = libre & np.isfinite(n).all(-1) & dentro_de_rango(w, A & ~ocl, libre)
        Pw = (Xc[ok] - t) @ R
        Nw = n[ok] @ R
        img = cv2.imread(os.path.join(a.denso, "images", nm))
        col = img[ok][:, ::-1]
        puntos.append((Pw, Nw, col))
        por_cuadro[nm] = int(ok.sum())
        print(f"{nm}: {int(libre.sum())} px de hueco interior, {int(ok.sum())} puntos, Laplace {iters} iter.",
              flush=True)
        if a.mapas:
            m = img.copy()
            m[~A] = (0.35 * m[~A] + 0.65 * np.array([255, 0, 255])).astype(np.uint8)
            m[libre] = (0.3 * img[libre] + 0.7 * np.array([0, 255, 0])).astype(np.uint8)
            cv2.imwrite(os.path.join(a.mapas, nm), m)

    V, _ = malla_ply.leer(a.nube)
    nuevos = np.zeros(sum(len(p[0]) for p in puntos), V.dtype)
    if len(nuevos):
        P = np.concatenate([p[0] for p in puntos])
        N = np.concatenate([p[1] for p in puntos])
        C = np.concatenate([p[2] for p in puntos])
        for j, c in enumerate("xyz"):
            nuevos[c] = P[:, j]
            nuevos["n" + c] = N[:, j]
        for j, c in enumerate(("red", "green", "blue")):
            nuevos[c] = C[:, j]
    todo = np.concatenate([np.asarray(V), nuevos])
    cab = "ply\nformat binary_little_endian 1.0\nelement vertex %d\n" % len(todo)
    tipos = {"f4": "float", "u1": "uchar"}
    cab += "".join(f"property {tipos[todo.dtype[nm].str[1:]]} {nm}\n" for nm in todo.dtype.names) + "end_header\n"
    with open(a.salida, "wb") as f:
        f.write(cab.encode("ascii"))
        f.write(todo.astype(todo.dtype.newbyteorder("<")).tobytes())
    info = dict(radio_px=round(r, 2), delgado_px=a.delgado, salto=[round(float(radios[i]), 2), round(float(radios[i + 1]), 2)],
                puntos_nube=int(len(V)), puntos_relleno=int(len(nuevos)), por_cuadro=por_cuadro,
                segundos=round(time.time() - t0, 1))
    with open(a.salida + ".json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    print(json.dumps({k: info[k] for k in ("radio_px", "salto", "puntos_nube", "puntos_relleno", "segundos")}),
          flush=True)


if __name__ == "__main__":
    main()
