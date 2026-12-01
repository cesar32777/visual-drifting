"""Recorta de la malla lo que está en espacio libre según los mapas de profundidad de los cuadros clave (ADR 0011).

Si la cámara de un cuadro clave ve, por el píxel p, una superficie a profundidad D, en ese rayo no hay nada más cerca
que D. Un triángulo cuyo centro cae en p con z < D / (1 + --margen) tapa algo que la cámara ve más lejos: es
superficie inventada (Poisson engorda los bordes de los objetos delgados unos 4-5 px por lado). Se borra el triángulo
si eso pasa en al menos --votos cuadros clave, con D tomado como el mínimo de la vecindad 3x3 de p (los 9 píxeles con
profundidad), para que un píxel suelto del mapa no decida.

Pensado para los mapas ajustados al color de refinar_profundidad.py: con los de patch_match tal cual, el halo del
estéreo (+5 px por lado) seguiría protegiendo la parte de Poisson que cae encima.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/recortar_espacio_libre.py \
        --malla poisson_limpia.ply --denso denso_bordes --salida poisson_recortada.ply

Escribe <salida> y <salida>.json (triángulos borrados, votos por cuadro).
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import malla_ply  # noqa: E402
from refinar_profundidad import leer_mapa  # noqa: E402


def qrot(q):
    w, x, y, z = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--malla", required=True)
    ap.add_argument("--denso", required=True, help="espacio denso con stereo/depth_maps y sparse/ (texto)")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--margen", type=float, default=0.05, help="holgura relativa de profundidad")
    ap.add_argument("--votos", type=int, default=2, help="cuadros clave que deben ver espacio libre")
    a = ap.parse_args()
    t0 = time.time()
    cam = [ln.split() for ln in open(os.path.join(a.denso, "sparse", "cameras.txt")) if ln[0] != "#"][0]
    W, H, fx, fy, cx, cy = int(cam[2]), int(cam[3]), *map(float, cam[4:8])
    poses = {}
    for ln in open(os.path.join(a.denso, "sparse", "images.txt")):
        s = ln.split()
        if len(s) == 10 and s[-1].endswith(".png"):
            poses[s[-1]] = (qrot(list(map(float, s[1:5]))), np.array(list(map(float, s[5:8]))))
    nombres = [ln.strip() for ln in open(os.path.join(a.denso, "stereo", "fusion.cfg")) if ln.strip()]
    V, F = malla_ply.leer(a.malla)
    V = malla_ply.xyz(V)
    Cg = V[F].mean(1)
    votos = np.zeros(len(F), np.int16)
    por_cuadro = {}
    k3 = np.ones((3, 3), np.uint8)
    for nm in nombres:
        R, t = poses[nm]
        D = leer_mapa(os.path.join(a.denso, "stereo", "depth_maps", nm + ".geometric.bin"))
        Dinf = np.where(D > 0, D, np.inf).astype(np.float32)
        Dmin = cv2.erode(Dinf, k3)                       # mínimo 3x3 de los píxeles con profundidad
        lleno = cv2.erode((D > 0).astype(np.uint8), k3) > 0   # los 9 con profundidad
        Xc = Cg @ R.T + t
        z = Xc[:, 2]
        ok = z > 1e-3
        u = np.full(len(z), -1, np.int64)
        v = np.full(len(z), -1, np.int64)
        u[ok] = np.floor(fx * Xc[ok, 0] / z[ok] + cx).astype(np.int64)
        v[ok] = np.floor(fy * Xc[ok, 1] / z[ok] + cy).astype(np.int64)
        ok &= (u >= 0) & (u < W) & (v >= 0) & (v < H)
        i = np.flatnonzero(ok)
        libre = lleno[v[i], u[i]] & (z[i] * (1 + a.margen) < Dmin[v[i], u[i]])
        votos[i[libre]] += 1
        por_cuadro[nm] = int(libre.sum())
    queda = votos < a.votos
    usados = np.unique(F[queda])
    nuevo = np.full(len(V), -1, np.int64)
    nuevo[usados] = np.arange(len(usados))
    malla_ply.escribir(a.salida, V[usados], nuevo[F[queda]])
    info = dict(margen=a.margen, votos=a.votos, triangulos=int(len(F)), quedan=int(queda.sum()),
                borrados=int((~queda).sum()), por_cuadro=por_cuadro, tiempo_s=round(time.time() - t0, 1))
    with open(a.salida + ".json", "w") as f:
        json.dump(info, f, indent=1)
    print(json.dumps({k: info[k] for k in ("triangulos", "quedan", "borrados", "tiempo_s")}), flush=True)


if __name__ == "__main__":
    main()
