"""Medidas del pase de posición por malla (ADR 0011): la malla de los cuadros clave renderizada en Blender en cada cuadro.

Lee los EXR de render_malla.py (posición, normal y cobertura) y mide, con el mismo código que
pase_posicion.py y pase_posicion_colmap.py:
  1. Cámaras: cada posición renderizada, proyectada con camara.json en su propio cuadro, contra el centro de su píxel
     (si Blender y las medidas usan la misma cámara, da ~0 px). En los cuadros clave, la z renderizada contra el mapa
     de profundidad de COLMAP (error relativo donde los dos tienen valor).
  2. Residuo t->0 (correlación de fase, parches de 96 px) en todos los cuadros: malla; planos y VDA en la zona de la
     malla; en los cuadros clave, COLMAP por cuadro (su zona, como la prueba anterior) y malla/COLMAP en la zona común.
     Se separan los cuadros clave (con mapa de COLMAP) de los intermedios.
  3. Cobertura por zona (zonas aproximadas de pase_posicion_colmap.zonas_pixel) de la malla en todos los cuadros y de
     COLMAP en los clave; y en máscaras a mano (--mascaras, polígonos por cuadro: suelo cercano, suelo lejano).
  4. Con --video: damero_malla.mp4 (clip | damero triplanar de la posición de la malla, 240 cuadros a 25 fps) y
     patron_malla.mp4 (el damero sobre el clip donde hay pase, el clip limpio donde no hay).

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/pase_posicion_malla.py --pase pase_malla \
        --denso D:/drifting-video/pruebas/2026-11-29-pase-de-posicion-colmap/denso \
        --solve D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/solve_calle \
        --item D:/drifting-video/pruebas/2026-11-28-pase-en-render/items/calle \
        --ajustes-vda D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/resultado/ajustes.npz \
        --pase-uv D:/drifting-video/pruebas/2026-11-28-pase-en-render/pase_calle/uv \
        --mascaras mascaras_suelo.json --salida resultado --video
"""
import argparse
import json
import os
import sys
import time

import cv2
import Imath
import numpy as np
import OpenEXR

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pase_posicion as pp  # noqa: E402
import pase_posicion_colmap as ppc  # noqa: E402
from pase_posicion import residuo_fase, resumen  # noqa: E402

FLOAT = Imath.PixelType(Imath.PixelType.FLOAT)


def leer_rgba(ruta):
    f = OpenEXR.InputFile(ruta)
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    c = [np.frombuffer(x, np.float32).reshape(h, w) for x in f.channels("RGBA", FLOAT)]
    f.close()
    return np.dstack(c[:3]).astype(np.float64), c[3].copy()


def leer_pase(carpeta, k):
    """render_malla.py -> P (h, w, 3) mundo, N (h, w, 3) mundo, A (h, w) cobertura."""
    info = json.load(open(os.path.join(carpeta, "render.json"), encoding="utf-8"))
    P, A = leer_rgba(os.path.join(carpeta, "posicion", f"frame_{k:05d}.exr"))
    N, _ = leer_rgba(os.path.join(carpeta, "normal", f"frame_{k:05d}.exr"))
    v = A > 0.5
    P = np.where(v[..., None], P - info["desplazamiento_posicion"], 0)
    N = np.where(v[..., None], N - info["desplazamiento_normal"], 0)
    N /= np.maximum(np.linalg.norm(N, axis=2, keepdims=True), 1e-12)
    return P, N, A


def poligono(forma, pts):
    m = np.zeros(forma, np.uint8)
    cv2.fillPoly(m, [np.array(pts, np.int32)], 1)
    return m.astype(bool)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pase", required=True, help="carpeta de render_malla.py")
    ap.add_argument("--denso", required=True)
    ap.add_argument("--solve", required=True)
    ap.add_argument("--item", required=True)
    ap.add_argument("--modelo", default="vitb")
    ap.add_argument("--ajustes-vda", required=True)
    ap.add_argument("--pase-uv", required=True)
    ap.add_argument("--mascaras", help="JSON {cuadro: {nombre: [[x, y], ...]}}")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--altura-suelo", type=float, default=1.0)
    ap.add_argument("--lejos", type=float, default=15.0)
    ap.add_argument("--oclusion", type=float, default=0.1)
    ap.add_argument("--cuadros", type=int, nargs="*", help="solo estos (por defecto, todos los que hay)")
    ap.add_argument("--solo-camaras", action="store_true", help="solo la medida 1")
    ap.add_argument("--opacidad", type=float, default=0.7, help="del damero sobre el clip en patron_malla.mp4")
    ap.add_argument("--video", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    t_ini = time.time()

    cams = pp.Camaras(os.path.join(a.solve, "camara.json"))
    n, h, w = len(cams.M), cams.h, cams.w
    hay = [k for k in range(n) if os.path.exists(os.path.join(a.pase, "posicion", f"frame_{k:05d}.exr"))]
    if a.cuadros:
        hay = [k for k in hay if k in a.cuadros]
    dm = os.path.join(a.denso, "stereo", "depth_maps")
    clave = {k for k in range(n) if os.path.exists(os.path.join(dm, f"frame_{k:05d}.png.geometric.bin"))}
    exr = os.path.join(a.item, f"depth_{a.modelo}", "exr")
    so_vda = np.load(a.ajustes_vda)["ventana"]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64) + 0.5
    mascaras = json.load(open(a.mascaras, encoding="utf-8")) if a.mascaras else {}

    def prof(k):
        return ppc.leer_colmap(os.path.join(dm, f"frame_{k:05d}.png.geometric.bin")).astype(np.float64)

    def vda(k):
        return pp.leer_z(os.path.join(exr, f"frame_{k:05d}.exr")).astype(np.float64)

    def zcam(k, P):
        return -cams.a_camara(k, P)[..., 2]

    met = dict(cuadros=len(hay), cuadros_clave=sorted(clave & set(hay)), camaras={}, prof_vs_colmap={})
    # 1. cámaras
    for k in [k for k in hay if k in (0, 60, 119, 150, 200, n - 1) or k in clave]:
        P, _, A = leer_pase(a.pase, k)
        v = A > 0.5
        p, _ = cams.proyectar(k, P[v])
        err = np.hypot(p[:, 0] - xs[v], p[:, 1] - ys[v])
        met["camaras"][k] = dict(pix=int(v.sum()), mediana=float(np.median(err)), p99=float(np.percentile(err, 99)),
                                 max=float(err.max()))
        if k in clave:
            D = prof(k)
            m = v & (D > 0)
            rel = np.abs(zcam(k, P[m]) / D[m] - 1)
            met["prof_vs_colmap"][k] = dict(pix=int(m.sum()), mediana=float(np.median(rel)),
                                            p95=float(np.percentile(rel, 95)), dentro_1pc=float((rel < 0.01).mean()))
        print("camaras", k, json.dumps(met["camaras"][k]), json.dumps(met["prof_vs_colmap"].get(k)), flush=True)
    if a.solo_camaras:
        with open(os.path.join(a.salida, "camaras.json"), "w", encoding="utf-8") as f:
            json.dump(met, f, indent=1)
        return

    # lado de cada plano (0 izq., 1 der.)
    lado_plano = {p: 0 if (np.array(pl["centro"]) - cams.M[0][:3, 3]) @ cams.M[0][:3, 0] < 0 else 1
                  for p, pl in enumerate(cams.planos[:2])}
    cuadros = pp.leer_cuadros(os.path.join(a.item, "source.mp4"), n)
    P0, _, A0 = leer_pase(a.pase, 0)
    z0 = dict(malla=np.where(A0 > 0.5, zcam(0, P0), 0), colmap=prof(0),
              vda=pp.posicion(cams, 0, vda(0), so_vda[0], ys, xs)[1])
    paso_damero = float(np.median(z0["malla"][z0["malla"] > 0])) / 12
    vws = {}
    if a.video:
        vws["damero"] = cv2.VideoWriter(os.path.join(a.salida, "damero_malla.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                                        25, (w // 2 * 2, h // 2))
        vws["patron"] = cv2.VideoWriter(os.path.join(a.salida, "patron_malla.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                                        25, (w, h))
    met.update(residuo={}, cobertura={}, mascaras={})
    acum = {}
    cob_acum = {g: np.zeros((2, len(ppc.ZONAS))) for g in ("malla_todos", "malla_clave", "colmap_clave")}
    guardar = {60, 119, 200}
    tiras = []

    def sumar(grupo, nombre, r):
        acum.setdefault(grupo, {}).setdefault(nombre, []).extend(r)

    for k in hay:
        P, N, A = leer_pase(a.pase, k)
        val = A > 0.5
        es_clave = k in clave
        dmr = pp.damero(P, N, val, paso_damero)
        if a.video:
            lado = np.hstack([cv2.resize(cuadros[k], (w // 2, h // 2)), cv2.resize(dmr, (w // 2, h // 2))])
            cv2.putText(lado, f"t={k}{' clave' if es_clave else ''}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (255, 255, 0), 2)
            vws["damero"].write(cv2.cvtColor(lado, cv2.COLOR_RGB2BGR))
            al = (val * a.opacidad)[..., None]
            comp = (cuadros[k] * (1 - al) + dmr * al).astype(np.uint8)
            vws["patron"].write(cv2.cvtColor(comp, cv2.COLOR_RGB2BGR))

        dv = vda(k)
        idx = pp.leer_pase_uv(os.path.join(a.pase_uv, f"frame_{k:05d}.exr"))
        zon = ppc.zonas_pixel(cams, k, dv, so_vda[k], idx, ys, xs, a, lado_plano)
        D = prof(k) if es_clave else None
        cob = {}
        for z, nm in enumerate(ppc.ZONAS):
            mz = zon == z
            cob[nm] = dict(pix=int(mz.sum()), malla=round(float(val[mz].mean()), 3) if mz.any() else None)
            cob_acum["malla_todos"][:, z] += (val[mz].sum(), mz.sum())
            if es_clave:
                cob[nm]["colmap"] = round(float((D[mz] > 0).mean()), 3) if mz.any() else None
                cob_acum["malla_clave"][:, z] += (val[mz].sum(), mz.sum())
                cob_acum["colmap_clave"][:, z] += ((D[mz] > 0).sum(), mz.sum())
        cob["total"] = dict(malla=round(float(val.mean()), 3))
        if es_clave:
            cob["total"]["colmap"] = round(float((D > 0).mean()), 3)
        met["cobertura"][int(k)] = cob
        if str(k) in mascaras:
            met["mascaras"][int(k)] = {}
            for nm, pts in mascaras[str(k)].items():
                mm = poligono((h, w), pts)
                fila = dict(pix=int(mm.sum()), malla=round(float(val[mm].mean()), 3))
                if es_clave:
                    fila["colmap"] = round(float((D[mm] > 0).mean()), 3)
                fila["zona_aprox"] = {ppc.ZONAS[z]: round(float((zon[mm] == z).mean()), 3) for z in range(6)
                                      if (zon[mm] == z).any()}
                met["mascaras"][int(k)][nm] = fila

        if k == 0:
            continue
        grupo = "clave" if es_clave else "intermedios"
        fila = {}
        u, v0, _, visto = pp.mapa_a_cuadro0(cams, P, val, z0["malla"], a.oclusion)
        pred_m = cv2.remap(cuadros[0], u, v0, cv2.INTER_LINEAR)
        r = residuo_fase(pred_m, cuadros[k], visto)
        fila["malla"] = resumen(r)
        sumar(grupo, "malla", r)
        sumar("todos", "malla", r)
        Xq, vq = pp.posicion_planos(cams, k, idx, ys, xs)
        u, v0, dentro, _ = pp.mapa_a_cuadro0(cams, Xq, vq, None, a.oclusion)
        pred = cv2.remap(cuadros[0], u, v0, cv2.INTER_LINEAR)
        r = residuo_fase(pred, cuadros[k], dentro & visto)
        fila["planos_zona_malla"] = resumen(r)
        sumar(grupo, "planos_zona_malla", r)
        sumar("todos", "planos_zona_malla", r)
        r = residuo_fase(pred_m, cuadros[k], visto & dentro)
        fila["malla_zona_planos"] = resumen(r)
        sumar(grupo, "malla_zona_planos", r)
        sumar("todos", "malla_zona_planos", r)
        Xv, _, vv = pp.posicion(cams, k, dv, so_vda[k], ys, xs)
        u, v0, _, visto_v = pp.mapa_a_cuadro0(cams, Xv, vv, z0["vda"], a.oclusion)
        pred_v = cv2.remap(cuadros[0], u, v0, cv2.INTER_LINEAR)
        r = residuo_fase(pred_v, cuadros[k], visto_v & visto)
        fila["vda_zona_malla"] = resumen(r)
        sumar(grupo, "vda_zona_malla", r)
        sumar("todos", "vda_zona_malla", r)
        if es_clave:
            Xc = cams.M[k][:3, 3] + D[..., None] * cams.rayos(k, xs, ys)
            u, v0, _, visto_c = pp.mapa_a_cuadro0(cams, Xc, D > 0, z0["colmap"], a.oclusion)
            pred_c = cv2.remap(cuadros[0], u, v0, cv2.INTER_LINEAR)
            for nm, pr_, mk in (("colmap", pred_c, visto_c), ("colmap_zona_comun", pred_c, visto_c & visto),
                                ("malla_zona_comun", pred_m, visto_c & visto)):
                r = residuo_fase(pr_, cuadros[k], mk)
                fila[nm] = resumen(r)
                sumar("clave", nm, r)
        met["residuo"][int(k)] = fila
        print("cuadro", k, grupo, "cob", cob["total"], json.dumps({kk: (vv_.get("n"), vv_.get("mediana"))
                                                                  for kk, vv_ in fila.items()}), flush=True)
        if k in guardar:
            col = (N @ cams.M[0][:3, :3] * 0.5 + 0.5) * 255
            col[~val] = 0
            c = col.astype(np.uint8)
            cv2.putText(c, f"t={k}", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (255, 255, 255), 3)
            tiras.append(np.vstack([cuadros[k], c, dmr]))
            pos = ((cams.a_camara(0, P) / (4 * paso_damero)) % 1.0 * 255).astype(np.uint8)
            pos[~val] = 0
            cv2.imwrite(os.path.join(a.salida, f"posicion_malla_{k:03d}.png"), cv2.cvtColor(pos, cv2.COLOR_RGB2BGR))
            cv2.imwrite(os.path.join(a.salida, f"damero_malla_{k:03d}.png"), cv2.cvtColor(dmr, cv2.COLOR_RGB2BGR))
    for vw in vws.values():
        vw.release()
    if tiras:
        cv2.imwrite(os.path.join(a.salida, "normales_3cuadros_malla.png"),
                    cv2.cvtColor(cv2.resize(np.hstack(tiras), None, fx=0.5, fy=0.5), cv2.COLOR_RGB2BGR))
    met["cobertura_media"] = {g: {nm: round(float(c[0, z] / max(c[1, z], 1)), 3) for z, nm in enumerate(ppc.ZONAS)}
                              for g, c in cob_acum.items()}
    met["residuo_resumen"] = {g: {nm: resumen(v) for nm, v in d.items()} for g, d in acum.items()}
    met["paso_damero"] = paso_damero
    met["tiempo_total_s"] = round(time.time() - t_ini, 1)
    with open(os.path.join(a.salida, "metricas.json"), "w", encoding="utf-8") as f:
        json.dump(met, f, indent=1, ensure_ascii=False)
    print("cobertura_media", json.dumps(met["cobertura_media"]))
    print("residuo", json.dumps(met["residuo_resumen"]), flush=True)


if __name__ == "__main__":
    main()
