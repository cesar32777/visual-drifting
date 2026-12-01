"""Recorta una malla de COLMAP (poisson_mesher o delaunay_mesher) a lo que tiene soporte multivista (ADR 0011).

Quita los triángulos que la nube fusionada de stereo_fusion no respalda, en vez de dejar que el mallado invente
superficie (Poisson cierra huecos; Delaunay tiende triángulos largos sobre el cielo y lo lejano):
  - lejos de la nube: algún vértice a más de --tau * z del punto fusionado más cercano;
  - alargados: alguna arista de más de --lambda_ * z.
z = distancia del centro del triángulo a la cámara más cercana del solve (las 240), así los umbrales valen en px
aproximados (f = 1000: 0,01 * z es ~10 px de huella). Corre en Blender (numpy + mathutils.kdtree):

    "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" -b --factory-startup \
        --python herramientas/posicion/limpiar_malla.py -- --malla poisson_min3.ply --nube ws_min3/fused.ply \
        --solve D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/solve_calle --salida malla_limpia.ply

Escribe <salida> y <salida>.json (umbrales, triángulos que quedan y percentiles de las dos medidas).
"""
import argparse
import json
import os
import sys
import time

import numpy as np
from mathutils import kdtree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import malla_ply  # noqa: E402


def cercanos(arbol, P):
    d = np.empty(len(P))
    for i, p in enumerate(P):
        d[i] = arbol.find(p)[2]
    return d


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--malla", required=True)
    ap.add_argument("--nube", required=True, help="fused.ply de stereo_fusion")
    ap.add_argument("--solve", required=True, help="carpeta con camara.json")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--tau", type=float, default=0.01)
    ap.add_argument("--lambda_", type=float, default=0.02)
    a = ap.parse_args(argv)
    t0 = time.time()

    V, F = malla_ply.leer(a.malla)
    V = malla_ply.xyz(V)
    P = malla_ply.xyz(malla_ply.leer(a.nube)[0])
    cam = json.load(open(os.path.join(a.solve, "camara.json"), encoding="utf-8"))["camara"]
    C = np.array([np.array(m)[:3, 3] for m in cam["matrices_por_cuadro"]])

    arbol = kdtree.KDTree(len(P))
    for i, p in enumerate(P):
        arbol.insert(p, i)
    arbol.balance()
    dv = cercanos(arbol, V)  # distancia de cada vértice a la nube

    arb_c = kdtree.KDTree(len(C))
    for i, c in enumerate(C):
        arb_c.insert(c, i)
    arb_c.balance()
    cen = V[F].mean(1)
    z = np.maximum(cercanos(arb_c, cen), 1e-6)

    r_nube = dv[F].max(1) / z
    e = np.stack([np.linalg.norm(V[F[:, i]] - V[F[:, (i + 1) % 3]], axis=1) for i in range(3)], 1).max(1) / z
    queda = (r_nube <= a.tau) & (e <= a.lambda_)

    usados = np.unique(F[queda])
    nuevo = np.full(len(V), -1, np.int64)
    nuevo[usados] = np.arange(len(usados))
    malla_ply.escribir(a.salida, V[usados], nuevo[F[queda]])

    pc = [50, 75, 90, 95, 99]
    info = dict(malla=a.malla, nube=a.nube, puntos_nube=len(P), vertices=len(V), triangulos=len(F),
                tau=a.tau, lambda_=a.lambda_, triangulos_quedan=int(queda.sum()),
                quitados_por_nube=int((r_nube > a.tau).sum()), quitados_por_arista=int((e > a.lambda_).sum()),
                percentiles=pc, dist_nube_rel=np.percentile(r_nube, pc).round(5).tolist(),
                arista_rel=np.percentile(e, pc).round(5).tolist(),
                z_mediana=float(np.median(z)), segundos=round(time.time() - t0, 1))
    with open(a.salida + ".json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    print(json.dumps(info), flush=True)


main()
