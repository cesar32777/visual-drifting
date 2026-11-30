"""Pase de posición (ADR 0011) con la profundidad densa de COLMAP (patch_match_stereo con las cámaras de Blender).

Lee los mapas de profundidad de <denso>/stereo/depth_maps/frame_NNNNN.png.<tipo>.bin (de colmap_exportar.py y
`colmap patch_match_stereo`). La profundidad de COLMAP es la z de cámara, la misma que usa pase_posicion.py, así que
X = c_t + z * rayo sin ajuste. Mide lo mismo que pase_posicion.py para que se pueda comparar:
  1. Validación de la conversión de cámaras (la deja colmap_exportar.py en exportar.json).
  2. Cobertura por zona: % de píxeles con profundidad válida. Zonas por píxel, aproximadas: cielo = VDA d = 0;
     fachada izq./der. = planos 0 y 1 de pase_uv (canal B); con la posición VDA (ajuste "ventana" de la prueba
     anterior), suelo = más de --altura-suelo por debajo de la cámara 0, fondo = más de --lejos de profundidad en la
     cámara 0 (árboles y edificios lejanos); otros = el resto.
  3. Error contra los puntos del solve: en cada marca, la profundidad de COLMAP (píxel más cercano) contra la z del
     punto 3D (relativo) y px al cuadro 0, como pase_posicion.errores_ajuste.
  4. Residuo t->0 (correlación de fase de comparar_pase_uv.py) con: colmap; colmap_relleno (los huecos con VDA
     ajustada por cuadro a la profundidad de COLMAP, 1/z = s*d + o); vda (ajuste ventana de la prueba anterior, se
     recalcula aquí); vda_zona_colmap (VDA medida solo donde COLMAP también es válido); planos (pase_uv, en la zona
     de los planos que COLMAP ve, y en la que ve colmap_relleno).
  5. EXR/PNG de posición, normal y damero en --cuadros-guardar, normales_3cuadros.png y, con --video, damero_colmap.mp4
     en los cuadros que tienen profundidad.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/pase_posicion_colmap.py \
        --denso D:/drifting-video/pruebas/2026-11-29-pase-de-posicion-colmap/denso \
        --solve D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/solve_calle \
        --item D:/drifting-video/pruebas/2026-11-28-pase-en-render/items/calle \
        --ajustes-vda D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/resultado/ajustes.npz \
        --pase-uv D:/drifting-video/pruebas/2026-11-28-pase-en-render/pase_calle/uv \
        --salida D:/drifting-video/pruebas/2026-11-29-pase-de-posicion-colmap/resultado --video
"""
import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pase_posicion as pp  # noqa: E402
from pase_posicion import residuo_fase, resumen  # noqa: E402

ZONAS = ["cielo", "fachada_izq", "fachada_der", "suelo", "fondo", "otros"]
NOMBRES_ZONA_PUNTOS = pp.NOMBRES_ZONA


def leer_colmap(ruta):
    """Mapa .bin de COLMAP: cabecera de texto "ancho&alto&canales&" y float32 en orden de columnas."""
    with open(ruta, "rb") as f:
        cab, amp = b"", 0
        while amp < 3:
            c = f.read(1)
            cab += c
            amp += c == b"&"
        w, h, ch = map(int, cab.decode().split("&")[:3])
        a = np.fromfile(f, np.float32)
    return a.reshape((w, h, ch), order="F").transpose(1, 0, 2).squeeze()


def normales_validas(X, valido, c, sigma=2.0):
    """Como pp.normales, pero el suavizado sólo promedia píxeles válidos (los huecos de COLMAP no ensucian el borde)."""
    m = valido.astype(np.float32)
    den = cv2.GaussianBlur(m, (0, 0), sigma)
    Xs = np.dstack([cv2.GaussianBlur((X[..., i] * m).astype(np.float32), (0, 0), sigma) / np.maximum(den, 1e-6)
                    for i in range(3)])
    gy, gx = np.gradient(Xs, axis=(0, 1))
    n = np.cross(gx, gy)
    n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-12)
    n *= np.where(((c - X) * n).sum(2, keepdims=True) < 0, -1, 1)
    bueno = valido & (cv2.erode(m, np.ones((3, 3), np.uint8)) > 0)
    n[~bueno] = 0
    return n, bueno


def zonas_pixel(cams, k, d_vda, so_v, idx, ys, xs, a, lado_plano):
    """Zona de cada píxel (índice en ZONAS)."""
    Xv, _, vv = pp.posicion(cams, k, d_vda, so_v, ys, xs)
    q = cams.a_camara(0, Xv)
    z = np.full(d_vda.shape, 5, np.int8)
    z[vv & (-q[..., 2] > a.lejos)] = 4
    z[vv & (q[..., 1] < -a.altura_suelo)] = 3
    if idx is not None:
        for p, lado in lado_plano.items():
            z[idx == p] = 1 + lado
    z[d_vda <= 0] = 0
    return z


def relleno_vda(d_vda, z_col, paso=4):
    """Ajusta 1/z = s*d + o de VDA a la profundidad de COLMAP (píxeles válidos de los dos) y da z en todo el cuadro."""
    m = np.zeros(d_vda.shape, bool)
    m[::paso, ::paso] = True
    m &= (z_col > 0) & (d_vda > 0)
    s, o = pp.ajustar(d_vda[m].astype(np.float64), z_col[m].astype(np.float64))
    inv = s * d_vda + o
    zr = np.where((d_vda > 0) & (inv > 1e-6), 1 / np.maximum(inv, 1e-6), 0)
    rel = np.abs(zr[m] / z_col[m] - 1)
    return zr, (float(s), float(o)), rel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--denso", required=True, help="espacio de trabajo de colmap_exportar.py ya pasado por patch_match")
    ap.add_argument("--tipo", default="geometric", choices=["geometric", "photometric"])
    ap.add_argument("--solve", required=True)
    ap.add_argument("--item", required=True, help="item de la app: source.mp4 y depth_<modelo>/exr (zonas y relleno)")
    ap.add_argument("--modelo", default="vitb")
    ap.add_argument("--ajustes-vda", required=True, help="ajustes.npz de pase_posicion.py (variante ventana)")
    ap.add_argument("--pase-uv", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--altura-suelo", type=float, default=1.0)
    ap.add_argument("--lejos", type=float, default=15.0)
    ap.add_argument("--oclusion", type=float, default=0.1)
    ap.add_argument("--cuadros-guardar", type=int, nargs="+", default=[60, 119, 200])
    ap.add_argument("--cada", type=int, default=10)
    ap.add_argument("--video", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    t_ini = time.time()

    cams = pp.Camaras(os.path.join(a.solve, "camara.json"))
    pistas = json.load(open(os.path.join(a.solve, "pistas.json"), encoding="utf-8"))["pistas"]
    n, h, w = len(cams.M), cams.h, cams.w
    exr = os.path.join(a.item, f"depth_{a.modelo}", "exr")
    so_vda = np.load(a.ajustes_vda)["ventana"]
    dm = os.path.join(a.denso, "stereo", "depth_maps")
    hay = [k for k in range(n) if os.path.exists(os.path.join(dm, f"frame_{k:05d}.png.{a.tipo}.bin"))]
    if 0 not in hay:
        raise SystemExit("falta la profundidad del cuadro 0")
    met = dict(tipo=a.tipo, cuadros_con_profundidad=len(hay))
    exp = os.path.join(a.denso, "exportar.json")
    if os.path.exists(exp):
        met["validacion_camaras"] = json.load(open(exp, encoding="utf-8"))["validacion"]

    def prof(k):
        return leer_colmap(os.path.join(dm, f"frame_{k:05d}.png.{a.tipo}.bin")).astype(np.float64)

    def vda(k):
        return pp.leer_z(os.path.join(exr, f"frame_{k:05d}.exr")).astype(np.float64)

    # lado de cada plano (0 izq., 1 der.), como zonas_puntos
    lado_plano = {}
    for p, pl in enumerate(cams.planos[:2]):
        lado_plano[p] = 0 if (np.array(pl["centro"]) - cams.M[0][:3, 3]) @ cams.M[0][:3, 0] < 0 else 1

    # 3. error contra los puntos del solve
    Xp = np.array([p["xyz"] for p in pistas])
    zona_p = pp.zonas_puntos(cams, Xp, a)
    filas = [(m[0], i, m[1], m[2]) for i, p in enumerate(pistas) for m in p["marcas"] if m[0] in set(hay)]
    filas = np.array(filas)
    t_o, i_o = filas[:, 0].astype(int), filas[:, 1].astype(int)
    x_o, y_o = filas[:, 2], filas[:, 3]
    zc, zr = np.zeros(len(filas)), np.zeros(len(filas))
    z_true = np.zeros(len(filas))
    for k in hay:
        m = t_o == k
        D = prof(k)
        ix = np.clip(x_o[m].astype(int), 0, w - 1)
        iy = np.clip(y_o[m].astype(int), 0, h - 1)
        zc[m] = D[iy, ix]
        zrr, _, _ = relleno_vda(vda(k), D)
        zr[m] = np.where(D[iy, ix] > 0, D[iy, ix], zrr[iy, ix])
        z_true[m] = -cams.a_camara(k, Xp[i_o[m]])[:, 2]

    def errores(zp, sel):
        rel = np.abs(zp[sel] / z_true[sel] - 1)
        px = np.full(sel.sum(), np.nan)
        tt, xx, yy, ii = t_o[sel], x_o[sel], y_o[sel], i_o[sel]
        for k in np.unique(tt):
            mm = tt == k
            Xq = cams.M[k][:3, 3] + zp[sel][mm, None] * cams.rayos(k, xx[mm], yy[mm])
            p1, _ = cams.proyectar(0, Xq)
            p0, _ = cams.proyectar(0, Xp[ii[mm]])
            px[mm] = np.linalg.norm(p1 - p0, axis=1)
        return rel, px, tt

    met["error_puntos"] = {}
    for nombre, zp, sel in (("colmap", zc, zc > 0), ("relleno_en_huecos", zr, (zc <= 0) & (zr > 0))):
        rel, px, tt = errores(zp, sel)
        zs = zona_p[i_o[sel]]
        met["error_puntos"][nombre] = dict(
            marcas=int(sel.sum()), de=len(filas), error_rel=resumen(rel.tolist()),
            px_cuadro0=resumen(px[tt > 0].tolist()),
            por_zona={nm: dict(marcas_validas=int((zs == z).sum()),
                               marcas_total=int((zona_p[i_o] == z).sum()),
                               error_rel=resumen(rel[zs == z].tolist()),
                               px_cuadro0=resumen(px[(tt > 0) & (zs == z)].tolist()))
                      for z, nm in enumerate(NOMBRES_ZONA_PUNTOS)})
        print("error_puntos", nombre, json.dumps(met["error_puntos"][nombre]), flush=True)
    met["tiempo_error_puntos_s"] = round(time.time() - t_ini, 1)

    # 2, 4 y 5. cobertura, residuo y salidas
    cuadros = pp.leer_cuadros(os.path.join(a.item, "source.mp4"), n)
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64) + 0.5
    D0 = prof(0)
    zr0, _, _ = relleno_vda(vda(0), D0)
    z0 = dict(colmap=D0, colmap_relleno=np.where(D0 > 0, D0, zr0),
              vda=pp.posicion(cams, 0, vda(0), so_vda[0], ys, xs)[1])
    medir = sorted((set(range(0, n, a.cada)) | set(a.cuadros_guardar) | {n - 1}) & set(hay))
    met["residuo"], met["cobertura"], met["relleno"] = {}, {}, {}
    acum = {}
    cob_acum = np.zeros((2, len(ZONAS)))  # píxeles válidos / totales por zona, en los cuadros medidos
    vw = None
    if a.video:
        vw = cv2.VideoWriter(os.path.join(a.salida, "damero_colmap.mp4"), cv2.VideoWriter_fourcc(*"mp4v"),
                             25 if len(hay) == n else 10, (w // 2 * 2, h // 2))
    paso_damero = float(np.median(D0[D0 > 0])) / 12
    normales_png = {}
    for k in hay:
        if k not in medir and vw is None:
            continue
        D = prof(k)
        val = D > 0
        X = cams.M[k][:3, 3] + D[..., None] * cams.rayos(k, xs, ys)
        nrm, _ = normales_validas(X, val, cams.M[k][:3, 3])
        if vw is not None:
            dmr = pp.damero(X, nrm, val, paso_damero)
            lado = np.hstack([cv2.resize(cuadros[k], (w // 2, h // 2)), cv2.resize(dmr, (w // 2, h // 2))])
            cv2.putText(lado, f"t={k}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)
            vw.write(cv2.cvtColor(lado, cv2.COLOR_RGB2BGR))
        if k not in medir:
            continue
        dv = vda(k)
        idx = pp.leer_pase_uv(os.path.join(a.pase_uv, f"frame_{k:05d}.exr"))
        zon = zonas_pixel(cams, k, dv, so_vda[k], idx, ys, xs, a, lado_plano)
        zrr, (s_r, o_r), rel_r = relleno_vda(dv, D)
        Dr = np.where(val, D, zrr)
        cob = {}
        for z, nm in enumerate(ZONAS):
            mz = zon == z
            cob[nm] = dict(pix=int(mz.sum()), colmap=round(float(val[mz].mean()), 3) if mz.any() else None,
                           relleno=round(float((Dr[mz] > 0).mean()), 3) if mz.any() else None)
            cob_acum[0, z] += val[mz].sum()
            cob_acum[1, z] += mz.sum()
        cob["total"] = dict(colmap=round(float(val.mean()), 3), relleno=round(float((Dr > 0).mean()), 3))
        met["cobertura"][int(k)] = cob
        met["relleno"][int(k)] = dict(s=s_r, o=o_r, error_rel_vda_vs_colmap=resumen(rel_r.tolist()))

        fila = {}
        Xr = cams.M[k][:3, 3] + Dr[..., None] * cams.rayos(k, xs, ys)
        Xv, _, vv = pp.posicion(cams, k, dv, so_vda[k], ys, xs)
        mapas = {}
        for nombre, XX, vl in (("colmap", X, val), ("colmap_relleno", Xr, Dr > 0), ("vda", Xv, vv)):
            u, v0, dentro, visto = pp.mapa_a_cuadro0(cams, XX, vl, z0[nombre], a.oclusion)
            pred = cv2.remap(cuadros[0], u, v0, cv2.INTER_LINEAR)
            mapas[nombre] = (pred, visto)
            r = residuo_fase(pred, cuadros[k], visto)
            fila[nombre] = dict(residuo_px=resumen(r), visto=round(float(visto.mean()), 3))
            acum.setdefault(nombre, []).extend(r if k > 0 else [])
        r = residuo_fase(mapas["vda"][0], cuadros[k], mapas["vda"][1] & mapas["colmap"][1])
        fila["vda_zona_colmap"] = dict(residuo_px=resumen(r))
        acum.setdefault("vda_zona_colmap", []).extend(r if k > 0 else [])
        r = residuo_fase(mapas["colmap"][0], cuadros[k], mapas["colmap"][1] & (idx >= 0))
        fila["colmap_en_planos"] = dict(residuo_px=resumen(r))
        acum.setdefault("colmap_en_planos", []).extend(r if k > 0 else [])
        Xq, vq = pp.posicion_planos(cams, k, idx, ys, xs)
        u, v0, dentro, _ = pp.mapa_a_cuadro0(cams, Xq, vq, None, a.oclusion)
        pred = cv2.remap(cuadros[0], u, v0, cv2.INTER_LINEAR)
        r = residuo_fase(pred, cuadros[k], dentro & mapas["colmap"][1])
        fila["planos"] = dict(residuo_px=resumen(r))
        acum.setdefault("planos", []).extend(r if k > 0 else [])
        r = residuo_fase(pred, cuadros[k], dentro & mapas["colmap_relleno"][1])
        fila["planos_zona_relleno"] = dict(residuo_px=resumen(r))
        acum.setdefault("planos_zona_relleno", []).extend(r if k > 0 else [])
        r = residuo_fase(mapas["colmap_relleno"][0], cuadros[k], mapas["colmap_relleno"][1] & (idx >= 0))
        fila["colmap_relleno_en_planos"] = dict(residuo_px=resumen(r))
        acum.setdefault("colmap_relleno_en_planos", []).extend(r if k > 0 else [])
        met["residuo"][int(k)] = fila
        print("cuadro", k, "cobertura", cob["total"], json.dumps({kk: vv_["residuo_px"] for kk, vv_ in fila.items()}),
              flush=True)

        if k in a.cuadros_guardar:
            for nombre, XX, vl in (("colmap", X, val), ("relleno", Xr, Dr > 0)):
                nn_, _ = normales_validas(XX, vl, cams.M[k][:3, 3])
                pp.escribir_exr(os.path.join(a.salida, f"posicion_{nombre}_{k:05d}.exr"),
                                {"R": XX[..., 0], "G": XX[..., 1], "B": XX[..., 2], "A": vl.astype(np.float32)})
                pp.escribir_exr(os.path.join(a.salida, f"normal_{nombre}_{k:05d}.exr"),
                                {"R": nn_[..., 0], "G": nn_[..., 1], "B": nn_[..., 2], "A": vl.astype(np.float32)})
                q = cams.a_camara(0, XX)
                pos = ((q / (4 * paso_damero)) % 1.0 * 255).astype(np.uint8)
                pos[~vl] = 0
                col = (nn_ @ cams.M[0][:3, :3] * 0.5 + 0.5) * 255
                col[~vl] = 0
                cv2.imwrite(os.path.join(a.salida, f"posicion_{nombre}_{k:03d}.png"), cv2.cvtColor(pos, cv2.COLOR_RGB2BGR))
                cv2.imwrite(os.path.join(a.salida, f"damero_{nombre}_{k:03d}.png"),
                            cv2.cvtColor(pp.damero(XX, nn_, vl, paso_damero), cv2.COLOR_RGB2BGR))
                normales_png.setdefault(nombre, []).append((k, col.astype(np.uint8)))
    if vw is not None:
        vw.release()
    for nombre, lst in normales_png.items():
        tiras = []
        for k, col in lst:
            c = col.copy()
            cv2.putText(c, f"t={k}", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (255, 255, 255), 3)
            tiras.append(np.vstack([cuadros[k], c]))
        cv2.imwrite(os.path.join(a.salida, f"normales_3cuadros_{nombre}.png"),
                    cv2.cvtColor(cv2.resize(np.hstack(tiras), None, fx=0.5, fy=0.5), cv2.COLOR_RGB2BGR))
    met["cobertura_media"] = {nm: round(float(cob_acum[0, z] / max(cob_acum[1, z], 1)), 3) for z, nm in enumerate(ZONAS)}
    met["residuo_t>0"] = {k: resumen(v) for k, v in acum.items()}
    met["paso_damero"] = paso_damero
    met["tiempo_total_s"] = round(time.time() - t_ini, 1)
    with open(os.path.join(a.salida, "metricas.json"), "w", encoding="utf-8") as f:
        json.dump(met, f, indent=1, ensure_ascii=False)
    print("cobertura_media", json.dumps(met["cobertura_media"]))
    print("residuo t>0", json.dumps(met["residuo_t>0"]), flush=True)


if __name__ == "__main__":
    main()
