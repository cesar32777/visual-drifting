"""Quita del pase la malla que queda sobre el cielo: cables y bordes de fachada que patch-match engorda contra el cielo
(ADR 0011). Va después de relleno_vda.py (paso 19) y antes de la vista previa (paso 20).

El caso que la motiva: en la calle, un cable cruza el cielo entre las dos fachadas. Patch-match lo engorda (la malla
sale de 10-15 px de ancho donde el cable mide 2-3) y Poisson le tiende piel; el patrón se pinta en una franja sobre el
cielo. VDA, en cambio, ve ahí cielo (disparidad en la meseta del mínimo).

Por cuadro, sobre los píxeles de malla (origen 0 o 64):
  1. Fuera: malla donde VDA dice cielo (d <= relleno_vda.Contexto.d_cielo(d)).
  2. Fuera también lo delgado que queda pegado al cielo: lo que una apertura de --abrir px quita y está a menos de
     --cerca px del cielo, y los trozos sueltos de menos de --area-min del cuadro que tocan el cielo (los restos del
     cable que VDA alcanza a ver).
Lo quitado pasa a cielo: A = 0 en posicion/ y normal/, 255 en origen/ y relleno/. El resto del pase no cambia.

Para la vista previa (que dibuja la malla y no lee los EXR) escribe <salida>/quitar_voxeles.npz: los vóxeles del mundo
donde la malla quitada pesa más que la que se queda (votos de todos los cuadros); malla_vista_previa.py --quitar borra
los triángulos con un vértice en esos vóxeles. Vóxel = --voxel-aristas x la mediana de las aristas de la malla.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/quitar_malla_sobre_cielo.py --pase <pase> \
        --vda <item>/depth_vitb/exr --salida <pase nuevo> [--cuadros 0 60 155]
"""
import argparse
import json
import os
import shutil
import time
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

import malla_ply
from relleno_vda import Contexto, escribir_rgba, leer_rgba, leer_z

_C = {}


def mascara(origen, d, abrir, cerca, area_min):
    malla = (origen == 0) | (origen == 64)
    cielo = d <= Contexto.d_cielo(d)
    quitar = malla & cielo
    queda = malla & ~quitar
    cielo_todo = cielo | (origen == 255) | quitar
    junto = cv2.dilate(cielo_todo.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * cerca + 1,) * 2)) > 0
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (abrir, abrir))
    abierto = cv2.morphologyEx(queda.astype(np.uint8), cv2.MORPH_OPEN, k) > 0
    quitar |= queda & ~abierto & junto
    queda = malla & ~quitar
    n, lab, st, _ = cv2.connectedComponentsWithStats(queda.astype(np.uint8), connectivity=8)
    chicos = np.zeros(n, bool)
    chicos[1:] = st[1:, cv2.CC_STAT_AREA] < area_min * origen.size
    toca = np.zeros(n, bool)
    toca[np.unique(lab[junto & queda])] = True
    quitar |= (chicos & toca)[lab] & queda
    return quitar, malla & ~quitar


def _cuadro(t):
    c = _C
    nom = f"frame_{t:05d}"
    P = leer_rgba(os.path.join(c["pase"], "posicion", nom + ".exr"))
    N = leer_rgba(os.path.join(c["pase"], "normal", nom + ".exr"))
    o = cv2.imread(os.path.join(c["pase"], "origen", nom + ".png"), cv2.IMREAD_GRAYSCALE)
    d = leer_z(os.path.join(c["vda"], nom + ".exr"))
    if d.shape != o.shape:
        d = cv2.resize(d, (o.shape[1], o.shape[0]), interpolation=cv2.INTER_NEAREST)
    quitar, queda = mascara(o, d, c["abrir"], c["cerca"], c["area_min"])
    # votos por vóxel: lo quitado y lo que queda cerca (donde pueden pisarse)
    cerca = cv2.dilate(quitar.astype(np.uint8), np.ones((31, 31), np.uint8)) > 0
    X = P[..., :3].astype(np.float64) - c["dp"]
    kq, nq = np.unique(np.floor(X[quitar] / c["voxel"]).astype(np.int64), axis=0, return_counts=True)
    kk, nk = np.unique(np.floor(X[queda & cerca] / c["voxel"]).astype(np.int64), axis=0, return_counts=True)
    P[quitar, 3] = 0.0
    N[quitar, 3] = 0.0
    o = o.copy()
    o[quitar] = 255
    escribir_rgba(os.path.join(c["salida"], "posicion", nom + ".exr"), P)
    escribir_rgba(os.path.join(c["salida"], "normal", nom + ".exr"), N)
    cv2.imwrite(os.path.join(c["salida"], "origen", nom + ".png"), o)
    rr = os.path.join(c["pase"], "relleno", nom + ".png")
    if os.path.exists(rr):
        r = cv2.imread(rr, cv2.IMREAD_GRAYSCALE)
        r[quitar] = 255
        cv2.imwrite(os.path.join(c["salida"], "relleno", nom + ".png"), r)
    return t, int(quitar.sum()), kq, nq, kk, nk


def _init(cfg):
    _C.update(cfg)


def votar(lista):
    """Suma votos por vóxel: (claves (k,3), votos quitar, votos queda)."""
    K = np.concatenate([x[0] for x in lista] + [x[2] for x in lista])
    vq = np.concatenate([x[1] for x in lista] + [np.zeros(len(x[2]), np.int64) for x in lista])
    vk = np.concatenate([np.zeros(len(x[0]), np.int64) for x in lista] + [x[3] for x in lista])
    u, inv = np.unique(K, axis=0, return_inverse=True)
    inv = inv.ravel()
    return u, np.bincount(inv, vq, len(u)), np.bincount(inv, vk, len(u))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pase", required=True, help="pase final de la cadena (con origen/)")
    ap.add_argument("--vda", required=True, help="<item>/depth_<modelo>/exr")
    ap.add_argument("--salida", required=True, help="pase nuevo (no puede ser el mismo)")
    ap.add_argument("--abrir", type=int, default=9, help="px de la apertura: lo más delgado que esto, junto al cielo, sale")
    ap.add_argument("--cerca", type=int, default=6, help="px al cielo para contar como pegado al cielo")
    ap.add_argument("--area-min", type=float, default=0.002, help="trozos sueltos menores que esta fracción del cuadro")
    ap.add_argument("--voxel-aristas", type=float, default=2.0)
    ap.add_argument("--cuadros", type=int, nargs="+")
    ap.add_argument("--procesos", type=int, default=6)
    a = ap.parse_args()
    if os.path.abspath(a.salida) == os.path.abspath(a.pase):
        raise SystemExit("--salida tiene que ser otra carpeta")
    t0 = time.time()
    info = json.load(open(os.path.join(a.pase, "render.json"), encoding="utf-8"))
    V, F = malla_ply.leer(info["malla"])
    V = malla_ply.xyz(V)
    e = np.linalg.norm(V[F[:, 0]] - V[F[:, 1]], axis=1)
    voxel = float(np.median(e)) * a.voxel_aristas
    for sub in ("posicion", "normal", "origen", "relleno"):
        os.makedirs(os.path.join(a.salida, sub), exist_ok=True)
    cuadros = a.cuadros or sorted(int(f[6:11]) for f in os.listdir(os.path.join(a.pase, "origen")) if f.endswith(".png"))
    cfg = dict(pase=a.pase, vda=a.vda, salida=a.salida, abrir=a.abrir, cerca=a.cerca, area_min=a.area_min,
               voxel=voxel, dp=float(info["desplazamiento_posicion"]))
    px, lista = {}, []
    with ProcessPoolExecutor(a.procesos, initializer=_init, initargs=(cfg,)) as ex:
        for t, n, kq, nq, kk, nk in ex.map(_cuadro, cuadros):
            px[t] = n
            lista.append((kq, nq, kk, nk))
    u, vq, vk = votar(lista)
    fuera = u[vq > vk]
    np.savez_compressed(os.path.join(a.salida, "quitar_voxeles.npz"), voxel=voxel, claves=fuera)
    info2 = dict(info, quitar_malla_sobre_cielo=dict(pase=a.pase, vda=a.vda, abrir=a.abrir, cerca=a.cerca,
                                                     area_min=a.area_min, voxel=voxel))
    with open(os.path.join(a.salida, "render.json"), "w", encoding="utf-8") as f:
        json.dump(info2, f, indent=1)
    res = dict(cuadros=len(cuadros), px_media=round(float(np.mean(list(px.values()))), 1), px_max=max(px.values()),
               voxel=round(voxel, 5), voxeles_fuera=int(len(fuera)), px=px, s=round(time.time() - t0, 1))
    with open(os.path.join(a.salida, "quitar_malla_sobre_cielo.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "px"}), flush=True)


if __name__ == "__main__":
    main()
