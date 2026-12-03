"""Malla del relleno VDA fija en el mundo (T53, ADR 0011).

El relleno por cuadro de relleno_vda.py no es el mismo punto del mundo de un cuadro al otro: VDA cambia ~1-1,5 % de
mediana (p90 4-6 %) la profundidad de un mismo punto en 10 cuadros, y el patrón triplanar resbala a lo largo del rayo.
Aquí el relleno se congela en una malla: se recorren cuadros clave en orden (cada --clave-cada) y de cada uno se toma
solo lo del hueco que todavía no cubre la malla ya armada (proyección de sus vértices con prueba de profundidad), como
rejilla de triángulos de --rejilla px cortada en los saltos de profundidad. render_malla.py la renderiza en cada
cuadro y relleno_vda.py --malla-relleno la compone con el pase de la malla.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/malla_relleno.py --pase pase_r5v3 \
        --vda <item>/depth_vitb/exr --solve solve_calle --salida malla_relleno.ply [--clave-cada 8] [--rejilla 2]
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
import relleno_vda as rv  # noqa: E402

def cubierto(ctx, t, V, z_t, hueco, tol):
    """Píxeles del hueco de t donde la malla ya armada (vértices V) está a la misma profundidad."""
    if len(V) == 0:
        return np.zeros_like(hueco)
    q = (V - ctx.M[t][:3, 3]) @ ctx.M[t][:3, :3]
    z = -q[:, 2]
    ok = z > 1e-3
    u = np.floor(ctx.CX + ctx.F * q[ok, 0] / z[ok]).astype(int)
    v = np.floor(ctx.CY - ctx.F * q[ok, 1] / z[ok]).astype(int)
    z = z[ok]
    dentro = (u >= 0) & (u < ctx.W) & (v >= 0) & (v < ctx.H)
    u, v, z = u[dentro], v[dentro], z[dentro]
    zb = np.full(ctx.H * ctx.W, np.inf)
    np.minimum.at(zb, v * ctx.W + u, z)
    zb = zb.reshape(ctx.H, ctx.W)
    m = np.isfinite(zb) & (np.abs(np.log(zb / z_t)) < tol)
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)).astype(bool)
    return m & hueco


def pieza(R, nuevo, s, salto_max):
    """Rejilla de vértices cada s px en `nuevo` y sus triángulos (sin cruzar saltos de profundidad)."""
    H, W = nuevo.shape
    ys, xs = np.arange(0, H, s), np.arange(0, W, s)
    gy, gx = np.meshgrid(ys, xs, indexing="ij")
    val = nuevo[gy, gx]
    idx = -np.ones(val.shape, np.int64)
    idx[val] = np.arange(val.sum())
    V = R["X"][gy[val], gx[val]]
    lz = np.log(R["z"][gy, gx])
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, :-1], idx[1:, 1:]
    q = np.stack([lz[:-1, :-1], lz[:-1, 1:], lz[1:, :-1], lz[1:, 1:]], -1)
    ok = (a >= 0) & (b >= 0) & (c >= 0) & (d >= 0) & ((q.max(-1) - q.min(-1)) < salto_max)
    F = np.concatenate([np.stack([a[ok], c[ok], b[ok]], 1), np.stack([b[ok], c[ok], d[ok]], 1)])
    return V, F


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pase", required=True)
    ap.add_argument("--vda", required=True)
    ap.add_argument("--solve", required=True)
    ap.add_argument("--salida", required=True, help="PLY de salida (+ .json)")
    ap.add_argument("--clave-cada", type=int, default=8)
    ap.add_argument("--rejilla", type=int, default=2)
    ap.add_argument("--paso-capa", type=float)
    ap.add_argument("--largo", type=float)
    ap.add_argument("--tol", type=float, default=0.15,
                    help="|log(z_malla/z_cuadro)| bajo el que la malla ya armada cubre el píxel")
    ap.add_argument("--inverso", action="store_true", help="recorre las claves del último cuadro al primero")
    ap.add_argument("--paridad", default="todas", help="pistas del solve usadas de ancla (pares deja las impares para medir)")
    a = ap.parse_args()
    t0 = time.time()
    ctx = rv.Contexto(a.pase, a.vda, a.solve, paridad=a.paridad)
    n = sum(1 for f in os.listdir(os.path.join(a.pase, "posicion")) if f.endswith(".exr"))
    ctx.ajustar_g(range(0, n, 5))
    umbral, _ = rv.umbral_de_salto(ctx, range(0, n, 30))
    salto_max = 3 * a.rejilla * umbral      # 3 veces el p99 del gradiente de log 1/z de la malla, por arista
    claves = list(range(0, n, a.clave_cada))
    if claves[-1] != n - 1:
        claves.append(n - 1)
    if a.inverso:
        claves = claves[::-1]
    Vs, Fs, nv, filas = [], [], 0, []
    for k in claves:
        R = rv.rellenar(ctx, k, umbral, paso_capa=a.paso_capa, largo=a.largo)
        hueco = R["hueco"]
        Vacum = np.concatenate(Vs) if Vs else np.zeros((0, 3))
        cub = cubierto(ctx, k, Vacum, R["z"], hueco, a.tol)
        nuevo = hueco & ~cub
        nuevo = cv2.dilate(nuevo.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & hueco
        V, F = pieza(R, nuevo, a.rejilla, salto_max)
        if len(F):
            usados = np.unique(F)
            remap = -np.ones(len(V), np.int64); remap[usados] = np.arange(len(usados))
            V, F = V[usados], remap[F]
            Vs.append(V); Fs.append(F + nv); nv += len(V)
        filas.append({"cuadro": k, "hueco_%": round(100 * hueco.mean(), 2), "ya_cubierto_%": round(100 * cub.mean(), 2),
                      "vertices": int(len(V)), "triangulos": int(len(F))})
        print(filas[-1], flush=True)
    V, F = np.concatenate(Vs), np.concatenate(Fs)
    malla_ply.escribir(a.salida, V, F)
    info = {"claves": claves, "rejilla": a.rejilla, "salto_max_log": salto_max, "umbral_salto": umbral,
            "paso_capa": a.paso_capa, "largo": a.largo, "tol_cubierto": a.tol, "paridad": a.paridad, "inverso": a.inverso, "vertices": int(len(V)),
            "triangulos": int(len(F)), "por_clave": filas, "s": round(time.time() - t0, 1)}
    json.dump(info, open(os.path.splitext(a.salida)[0] + ".json", "w", encoding="utf-8"), indent=1)
    print(f"malla del relleno: {len(V)} vértices, {len(F)} triángulos, {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
