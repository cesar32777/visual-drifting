"""Compara el pase UV de Blender (pase_uv.py) con las homografías del prototipo del ADR 0007.

Para cada cuadro t, los dos métodos dicen de qué píxel del cuadro 0 viene cada píxel de t:
  - UV: p -> uv_t(p) -> A^-1(uv), con A = homografía px del cuadro 0 -> uv ajustada sobre el pase del cuadro 0.
  - Homografía: p -> H[t] p (homografias.json del prototipo).
Medidas:
  1. Desacuerdo entre los dos mapas (px del cuadro 0) dentro de la máscara del plano.
  2. Residuo de cada método: se deforma el cuadro 0 hacia t y se mide el corrimiento contra el cuadro t real
     con correlación de fase por parches de 96 px (solo parches con textura y respuesta clara).
  3. Ids del mapa de piezas (plano_ids.png) llevados con el pase UV: píxel de t -> píxel del cuadro 0 por el
     pase -> lienzo con la R del prototipo; superposición en 0/60/119 y bordes de ambos métodos.
Con una malla (pase_uv.py --superficie malla) uv_0 no es una homografía de los píxeles: el mapa inverso
corrige A^-1 con lo que el pase del cuadro 0 se aparta de ella (correccion_cuadro0).

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/tracking/comparar_pase_uv.py \
        --clip D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/clips/pexels-9345856-ladrillo/source.mp4 \
        --uv D:/drifting-video/pruebas/2026-11-26-tracking-pase-uv/ladrillo/uv \
        --prototipo D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/resultados_plano \
        --salida D:/drifting-video/pruebas/2026-11-26-tracking-pase-uv/comparacion --focal 930
"""
import argparse
import json
import os
import sys

import cv2
import Imath
import numpy as np
import OpenEXR  # cv2 5.1 del venv de SAM no lee EXR; misma versión que el venv de la app (3.5.3)

FLOAT = Imath.PixelType(Imath.PixelType.FLOAT)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "piezas"))
import probar_mapa_piezas as pm  # noqa: E402
import probar_piezas_en_plano as pp  # noqa: E402


def leer_uv_planos(carpeta, t, w, h):
    """Devuelve (uv HxWx2 float64, máscara bool, índice de plano HxW int16) al tamaño de los cuadros del prototipo.
    El índice sale del canal B (ADR 0008) y vale -1 fuera de la máscara. Al reducir, un píxel entra en la máscara
    solo si todo lo que cubre es de un mismo plano, para no mezclar (u, v) de dos planos en los bordes."""
    f = OpenEXR.InputFile(os.path.join(carpeta, f"frame_{t:05d}.exr"))
    dw = f.header()["dataWindow"]
    ew, eh = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    r, g, b, a = (np.frombuffer(c, np.float32).reshape(eh, ew) for c in f.channels("RGBA", FLOAT))
    f.close()
    cub = a > 0.999
    idx = np.where(cub, np.rint(b), -1).astype(np.int16)
    if ew != w:
        r = cv2.resize(r, (w, h), interpolation=cv2.INTER_LINEAR)
        g = cv2.resize(g, (w, h), interpolation=cv2.INTER_LINEAR)
        planos = [int(k) for k in np.unique(idx) if k >= 0]
        nuevo = np.full((h, w), -1, np.int16)
        for k in planos:
            mk = cv2.resize((idx == k).astype(np.float32), (w, h), interpolation=cv2.INTER_AREA) > 0.999
            nuevo[mk] = k
        idx = nuevo
    return np.dstack([r, g]).astype(np.float64), idx >= 0, idx


def leer_uv(carpeta, t, w, h, plano=None):
    """Devuelve (uv HxWx2 float64, máscara bool) al tamaño de los cuadros del prototipo. Con plano=K, la máscara
    es solo la de ese plano (canal B del pase, ADR 0008); con None, la de toda la cobertura, como antes."""
    if plano is not None:
        uv, m, idx = leer_uv_planos(carpeta, t, w, h)
        return uv, idx == plano
    f = OpenEXR.InputFile(os.path.join(carpeta, f"frame_{t:05d}.exr"))
    dw = f.header()["dataWindow"]
    ew, eh = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    r, g, a = (np.frombuffer(c, np.float32).reshape(eh, ew) for c in f.channels("RGA", FLOAT))
    f.close()
    if ew != w:
        r = cv2.resize(r, (w, h), interpolation=cv2.INTER_LINEAR)
        g = cv2.resize(g, (w, h), interpolation=cv2.INTER_LINEAR)
        a = cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA)
    return np.dstack([r, g]).astype(np.float64), a > 0.999


def correccion_cuadro0(uv0, m0, Ainv):
    """r(p0) = p0 - A^-1(uv_0(p0)): lo que el pase del cuadro 0 se aparta de una homografía (0 con un plano,
    distinto de 0 con una malla). Fuera de la máscara del cuadro 0 vale 0."""
    h, w = m0.shape
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
    q = cv2.perspectiveTransform(uv0.reshape(1, -1, 2), Ainv)[0].reshape(h, w, 2)
    r = np.dstack([xs, ys]) - q
    r[~m0] = 0
    return r.astype(np.float32)


def mapa_uv_a_cuadro0(uv, masc, Ainv, r0, iters=4):
    """Para cada píxel de t, el píxel del cuadro 0 con el mismo uv (NaN fuera del plano).
    Invierte uv_0 con punto fijo: p = A^-1(uv) + r(p)."""
    q = cv2.perspectiveTransform(uv.reshape(1, -1, 2), Ainv)[0].reshape(uv.shape).astype(np.float32)
    p = q.copy()
    for _ in range(iters):
        p = q + cv2.remap(r0, p[..., 0], p[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    p[~masc] = np.nan
    return p


class Camaras:
    """Cámaras y plano de camara.json (pase_uv.py). Píxel del cuadro t + su uv -> punto 3D -> píxel del cuadro 0.
    Sirve aunque el punto no se vea en el cuadro 0 y aunque la superficie sea una malla: el desplazamiento
    a lo largo de la normal sale de pedir que el rayo de t caiga en ese uv (mínimos cuadrados con u y v)."""

    def __init__(self, ruta, w, h):
        with open(ruta, encoding="utf-8") as f:
            info = json.load(f)
        cam = info["camara"]
        ew, eh = info["tamano"]
        self.esc = w / ew  # los cuadros del prototipo pueden ser más chicos que el render
        self.f = cam["focal_px"]
        self.cx, self.cy = cam["principal_px"][0], eh - cam["principal_px"][1]  # Blender: origen abajo
        self.M = [np.array(m) for m in cam["matrices_por_cuadro"]]
        P = np.array(info["plano"]["matriz"])
        self.o, self.ux, self.vy, self.n = P[:3, 3], P[:3, 0], P[:3, 1], P[:3, 2]

    def a_cuadro0(self, uv, masc, t):
        h, w = masc.shape
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
        x, y = (xs + 0.5) / self.esc, (ys + 0.5) / self.esc  # centro del píxel, en px del render
        R, c = self.M[t][:3, :3], self.M[t][:3, 3]
        d = np.dstack([(x - self.cx) / self.f, -(y - self.cy) / self.f, -np.ones_like(x)]) @ R.T
        base = c - self.o
        du, dv = d @ self.ux, d @ self.vy
        s = ((uv[..., 0] - base @ self.ux) * du + (uv[..., 1] - base @ self.vy) * dv) / (du ** 2 + dv ** 2)
        X = c + s[..., None] * d
        R0, c0 = self.M[0][:3, :3], self.M[0][:3, 3]
        q = (X - c0) @ R0
        p = np.dstack([self.cx + self.f * q[..., 0] / -q[..., 2], self.cy - self.f * q[..., 1] / -q[..., 2]])
        p = p * self.esc - 0.5
        p[~masc] = np.nan
        return p.astype(np.float32)


def mapa_h_a_cuadro0(Ht, w, h):
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
    return cv2.perspectiveTransform(np.dstack([xs, ys]).reshape(1, -1, 2), Ht)[0].reshape(h, w, 2).astype(np.float32)


def residuo_fase(pred, real, valido, lado=96, min_std=8.0, min_resp=0.2):
    """Corrimiento (px) entre el cuadro 0 deformado y el cuadro t real, por parches."""
    gp = cv2.cvtColor(pred, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gr = cv2.cvtColor(real, cv2.COLOR_RGB2GRAY).astype(np.float32)
    win = cv2.createHanningWindow((lado, lado), cv2.CV_32F)
    h, w = gr.shape
    out = []
    for y in range(0, h - lado + 1, lado):
        for x in range(0, w - lado + 1, lado):
            if not valido[y:y + lado, x:x + lado].all():
                continue
            a, b = gp[y:y + lado, x:x + lado], gr[y:y + lado, x:x + lado]
            if b.std() < min_std:
                continue
            (dx, dy), resp = cv2.phaseCorrelate(a, b, win)
            if resp >= min_resp:
                out.append(float(np.hypot(dx, dy)))
    return out


def resumen(v):
    if not v:
        return dict(n=0)
    v = np.asarray(v)
    return dict(n=int(v.size), mediana=round(float(np.median(v)), 3), p95=round(float(np.percentile(v, 95)), 3),
                max=round(float(v.max()), 3))


def bordes(ids):
    b = np.zeros(ids.shape, bool)
    b[:, 1:] |= ids[:, 1:] != ids[:, :-1]
    b[1:, :] |= ids[1:, :] != ids[:-1, :]
    return b & (cv2.dilate((ids > 0).astype(np.uint8), np.ones((3, 3))) > 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--uv", required=True)
    ap.add_argument("--prototipo", required=True, help="carpeta resultados_plano (homografias.json, plano_ids.png)")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--focal", type=float, default=930, help="la misma del prototipo, para rehacer R")
    ap.add_argument("--camara", help="camara.json de pase_uv.py: mapa al cuadro 0 con las cámaras (exacto también "
                                     "fuera de lo que ve el cuadro 0 y con malla); sin esto, homografía A + corrección")
    ap.add_argument("--cuadros", type=int, default=120)
    ap.add_argument("--lado", type=int, default=1280)
    ap.add_argument("--cada", type=int, default=5, help="cuadros medidos con correlación de fase")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)

    cuadros = pp.leer_cuadros(a.clip, a.cuadros, a.lado)
    n = len(cuadros)
    h, w = cuadros[0].shape[:2]
    with open(os.path.join(a.prototipo, "homografias.json"), encoding="utf-8") as f:
        H = [np.array(m, np.float64) for m in json.load(f)["H"]]
    ids_plano = cv2.imread(os.path.join(a.prototipo, "plano_ids.png"), cv2.IMREAD_UNCHANGED)
    met = dict(focal_prototipo=a.focal)

    # A: px cuadro 0 -> uv, ajustada sobre el pase del cuadro 0. Si el pase es una proyección exacta de un plano,
    # el error de ajuste debe ser ~0 (mide la coherencia interna del pase, no su exactitud).
    uv0, m0 = leer_uv(a.uv, 0, w, h)
    ys, xs = np.mgrid[0:h:4, 0:w:4]
    sel = m0[ys, xs]
    p0 = np.stack([xs[sel], ys[sel]], -1).astype(np.float64)
    q0 = uv0[ys[sel], xs[sel]]
    A, _ = cv2.findHomography(p0, q0, 0)
    err_A = np.linalg.norm(cv2.perspectiveTransform(q0[None], np.linalg.inv(A))[0] - p0, axis=1)
    Ainv = np.linalg.inv(A)
    met["mascara_plano_cuadro0"] = round(float(m0.mean()), 3)
    met["ajuste_A_px"] = resumen(err_A.tolist())
    r0 = correccion_cuadro0(uv0, m0, Ainv)
    cams = Camaras(a.camara, w, h) if a.camara else None
    a_cuadro0 = (lambda uv, m, t: cams.a_cuadro0(uv, m, t)) if cams else (lambda uv, m, t: mapa_uv_a_cuadro0(uv, m, Ainv, r0))
    met["mapa_al_cuadro0"] = "camaras" if cams else "homografia_A_mas_correccion"
    vuelta = a_cuadro0(uv0, m0, 0)  # debe devolver cada píxel del cuadro 0 a sí mismo
    met["inversion_cuadro0_px"] = resumen(np.linalg.norm(vuelta - np.dstack(np.mgrid[0:h, 0:w][::-1]), axis=2)[m0][::16].tolist())

    # G: uv -> lienzo, con la R del prototipo rehecha igual que allí (misma focal, mismo lienzo).
    R0, _ = pp.rectificacion_auto(H, a.focal, w, h)
    lienzo, _, R = pp.armar_lienzo(cuadros, H, R0, 2.5, 5)
    if lienzo.shape[:2] != ids_plano.shape[:2]:
        raise SystemExit(f"lienzo {lienzo.shape[:2]} distinto de plano_ids {ids_plano.shape[:2]}: otra focal o parámetros")

    por_cuadro, des_todo, res_uv_todo, res_h_todo = {}, [], [], []
    pal = pm.colores(int(ids_plano.max()))
    for t in range(n):
        uv, m = leer_uv(a.uv, t, w, h)
        mu = a_cuadro0(uv, m, t)
        fila_dentro = float(((mu[..., 0] >= 0) & (mu[..., 0] < w) & (mu[..., 1] >= 0) & (mu[..., 1] < h))[m].mean())
        mh = mapa_h_a_cuadro0(H[t], w, h)
        d = np.linalg.norm(mu - mh, axis=2)[m]
        fila = dict(mascara=round(float(m.mean()), 3), visto_en_cuadro0=round(fila_dentro, 3), desacuerdo_px=resumen(d.tolist()))
        des_todo.append(float(np.median(d)))
        if t % a.cada == 0 or t in (60, n - 1):
            dentro = lambda mp: (mp[..., 0] >= 0) & (mp[..., 0] < w - 1) & (mp[..., 1] >= 0) & (mp[..., 1] < h - 1)
            mu0 = np.nan_to_num(mu, nan=-1)
            pu = cv2.remap(cuadros[0], mu0[..., 0], mu0[..., 1], cv2.INTER_LINEAR)
            ph = cv2.remap(cuadros[0], mh[..., 0], mh[..., 1], cv2.INTER_LINEAR)
            ok = m & dentro(mu0) & dentro(mh)
            ru, rh = residuo_fase(pu, cuadros[t], ok), residuo_fase(ph, cuadros[t], ok)
            fila["residuo_uv_px"], fila["residuo_h_px"] = resumen(ru), resumen(rh)
            if t > 0:
                res_uv_todo += ru; res_h_todo += rh
        if t in (0, 60, n - 1):
            # ids por el pase UV: píxel de t -> píxel del cuadro 0 (pase UV) -> lienzo (R del prototipo)
            ql = cv2.perspectiveTransform(np.nan_to_num(mu, nan=-1e4).reshape(1, -1, 2).astype(np.float64), R)[0]
            ql = ql.reshape(h, w, 2).astype(np.float32)
            ids_u = cv2.remap(ids_plano, ql[..., 0], ql[..., 1], cv2.INTER_NEAREST, borderValue=0)
            ids_u[~m] = 0
            ids_h = cv2.warpPerspective(ids_plano, np.linalg.inv(R @ H[t]), (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
            sup = pm.superponer(cuadros[t], ids_u, {}, pal)
            cv2.imwrite(os.path.join(a.salida, f"uv_cuadro_{t:03d}.png"), cv2.cvtColor(sup, cv2.COLOR_RGB2BGR))
            # bordes: rojo = pase UV, verde = homografía, amarillo = coinciden
            img = cuadros[t].copy() // 2
            bu, bh = bordes(ids_u), bordes(ids_h)
            img[bu & ~bh] = (255, 40, 40); img[bh & ~bu] = (40, 255, 40); img[bu & bh] = (255, 255, 0)
            cv2.imwrite(os.path.join(a.salida, f"bordes_{t:03d}.png"), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
            fila["piezas_uv"] = int(len(np.unique(ids_u)) - (ids_u == 0).any())
            fila["piezas_h"] = int(len(np.unique(ids_h)) - (ids_h == 0).any())
            fila["ids_iguales_donde_ambos"] = round(float((ids_u == ids_h)[(ids_u > 0) & (ids_h > 0)].mean()), 3)
        por_cuadro[t] = fila
        if t % 20 == 0 or t == n - 1:
            print(t, json.dumps(fila, ensure_ascii=False), flush=True)

    met["desacuerdo_mediano_por_cuadro_px"] = resumen(des_todo)
    met["residuo_uv_px_t>0"] = resumen(res_uv_todo)
    met["residuo_h_px_t>0"] = resumen(res_h_todo)
    met["por_cuadro"] = por_cuadro
    with open(os.path.join(a.salida, "metricas.json"), "w", encoding="utf-8") as f:
        json.dump(met, f, indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in met.items() if k != "por_cuadro"}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
