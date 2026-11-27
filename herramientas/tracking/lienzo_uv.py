"""Lienzo de la pared armado por cada método de tracking, y residuo de cada cuadro contra el lienzo de su método.

Dos métodos (ADR 0006 y 0007):
  - uv: el lienzo vive en coordenadas (u, v) del pase de Blender (pase_uv.py, plano o malla). Paso s (uv por px)
    = mediana de la escala local del pase en el cuadro 0, así que allí hay ~1 px de lienzo por px de cuadro.
    El mapa lienzo -> píxel de t se obtiene invirtiendo el pase de t dentro de su máscara: homografía ajustada
    sobre el propio pase de t más la corrección de punto fijo (correccion_cuadro0 / mapa_uv_a_cuadro0 con el pase
    de t). Inválido fuera de lo que ve t o donde la ida y vuelta uv no cierra. Con varios planos (ADR 0008),
    --plano K arma el lienzo solo con los píxeles cuyo canal B es K (por defecto 0, el único con un plano); la
    escala de referencia sale del primer cuadro usado donde el plano cubre al menos el 2 % del cuadro.
  - homografia: el lienzo del prototipo (rectificacion_auto + armar_lienzo); mapa lienzo -> t con inv(R @ H[t]).
En los dos, cada píxel del lienzo lo pone el cuadro de más detalle (px de cuadro por px de lienzo), con
det >= 1/escala_max, igual que armar_lienzo; origen.png guarda qué cuadro lo puso (255 = vacío).

Medida (igual para ambos): para t en 0, 5, ..., 115 y 119 se lleva el cuadro t al lienzo con su mapa y se mide el
corrimiento contra el lienzo por correlación de fase en parches de 96 px de lienzo (residuo_fase), pasado a px del
cuadro t con el detalle local. Cada parche lleva su zona 3x3 en el cuadro t y la distancia |t - origen| (moda del
origen en el parche). Controles en metricas.json: ida y vuelta de la inversión (solo uv) y parches con distancia 0.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/tracking/lienzo_uv.py --metodo uv \
        --clip D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/clips/pexels-9345856-ladrillo/source.mp4 \
        --uv D:/drifting-video/pruebas/2026-11-26-tracking-pase-uv/ladrillo_malla/uv \
        --salida D:/drifting-video/pruebas/2026-11-26-tracking-pase-uv/lienzo_uv/malla --piezas

    ... --metodo homografia --prototipo D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/resultados_plano \
        --salida D:/drifting-video/pruebas/2026-11-26-tracking-pase-uv/lienzo_uv/homografia
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "piezas"))
import probar_piezas_en_plano as pp  # noqa: E402
from comparar_pase_uv import bordes, correccion_cuadro0, leer_uv, mapa_uv_a_cuadro0, residuo_fase  # noqa: E402

ZONAS = [["arriba_izq", "arriba_centro", "arriba_der"], ["medio_izq", "centro", "medio_der"],
         ["abajo_izq", "abajo_centro", "abajo_der"]]
TRAMOS = [("0", 0, 0), ("1-15", 1, 15), ("16-40", 16, 40), (">40", 41, 10 ** 6)]


def resumen(v):
    if len(v) == 0:
        return dict(n=0)
    v = np.asarray(v)
    return dict(n=int(v.size), mediana=round(float(np.median(v)), 3), p95=round(float(np.percentile(v, 95)), 3))


def escala_uv(uv, m):
    """sqrt|det J| del pase (uv por px de cuadro), NaN en el borde de la máscara."""
    du_y, du_x = np.gradient(uv[..., 0])
    dv_y, dv_x = np.gradient(uv[..., 1])
    e = np.sqrt(np.abs(du_x * dv_y - du_y * dv_x))
    m1 = cv2.erode(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    e[~m1] = np.nan
    return e


def detalle(mapa):
    """px de cuadro por px de lienzo: sqrt|det J| del mapa lienzo -> cuadro (NaN donde el mapa no es válido)."""
    x_y, x_x = np.gradient(mapa[..., 0].astype(np.float64))
    y_y, y_x = np.gradient(mapa[..., 1].astype(np.float64))
    return np.sqrt(np.abs(x_x * y_y - x_y * y_x)).astype(np.float32)


# ---------------------------------------------------------------- método uv

class MetodoUV:
    """Lienzo en (u, v): X = (u - u0) / s, Y = signo * (v - v0) / s."""

    def __init__(self, carpeta, cuadros, usados, escala_max, iters, tol_px, plano=0):
        self.carpeta, self.cuadros, self.iters, self.tol, self.plano = carpeta, cuadros, iters, tol_px, plano
        h, w = cuadros[0].shape[:2]
        self.h, self.w = h, w
        self.pases = {}
        cobertura = {t: float(self.pase(t)[1].mean()) for t in usados}
        if max(cobertura.values()) == 0:
            raise SystemExit(f"el plano {plano} no aparece en ningún cuadro usado")
        self.ref = next((t for t in usados if cobertura[t] >= 0.02), max(cobertura, key=cobertura.get))
        uv0, m0 = self.pase(self.ref)
        self.s = float(np.nanmedian(escala_uv(uv0, m0)[m0]))
        # orientación: si (x, y) -> (u, v) invierte el sentido (v hacia arriba), el lienzo da vuelta v. Signo de la
        # mediana del determinante dentro de la máscara (con un plano que cubre el centro, igual que mirar el centro)
        J = np.gradient(uv0[..., 0])[::-1], np.gradient(uv0[..., 1])[::-1]
        det = J[0][0] * J[1][1] - J[0][1] * J[1][0]
        m1 = cv2.erode(m0.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        self.sv = -1.0 if np.median(det[m1]) < 0 else 1.0
        # extensión: lo que los cuadros usados ven sin estirar más de escala_max (como armar_lienzo)
        pts = []
        for t in usados:
            uv, m = self.pase(t)
            e = escala_uv(uv, m)[::8, ::8]
            ok = np.nan_to_num(e / self.s, nan=1e9) <= escala_max
            pts.append(uv[::8, ::8][ok])
        pts = np.concatenate(pts)
        self.u0 = float(pts[:, 0].min())
        v = self.sv * pts[:, 1]
        self.v0 = float(v.min()) * self.sv
        self.W = int(np.ceil((pts[:, 0].max() - self.u0) / self.s)) + 1
        self.Hh = int(np.ceil((v.max() - v.min()) / self.s)) + 1
        Y, X = np.mgrid[0:self.Hh, 0:self.W].astype(np.float64)
        self.uv_lienzo = np.dstack([self.u0 + X * self.s, self.v0 + self.sv * Y * self.s])
        self.mapas = {}

    def pase(self, t):
        if t not in self.pases:
            self.pases[t] = leer_uv(self.carpeta, t, self.w, self.h, plano=self.plano)
        return self.pases[t]

    def a_lienzo(self, uv):
        """uv -> coordenada continua del lienzo."""
        return np.dstack([(uv[..., 0] - self.u0) / self.s, self.sv * (uv[..., 1] - self.v0) / self.s]).astype(np.float32)

    def mapa(self, t):
        """lienzo -> píxel de t (NaN inválido), invirtiendo el pase de t solo dentro de su máscara."""
        if t in self.mapas:
            return self.mapas[t]
        uv, m = self.pase(t)
        h, w = self.h, self.w
        ys, xs = np.mgrid[0:h:4, 0:w:4]
        sel = m[ys, xs]
        if sel.sum() < 50:  # el plano no se ve (o casi) en t
            self.mapas[t] = np.full(self.uv_lienzo.shape[:2] + (2,), np.nan, np.float32)
            return self.mapas[t]
        p = np.stack([xs[sel], ys[sel]], -1).astype(np.float64)
        B, _ = cv2.findHomography(p, uv[ys[sel], xs[sel]], 0)
        Binv = np.linalg.inv(B)
        r = correccion_cuadro0(uv, m, Binv)
        todo = np.ones(self.uv_lienzo.shape[:2], bool)
        q = mapa_uv_a_cuadro0(self.uv_lienzo, todo, Binv, r, iters=self.iters)
        dentro = (q[..., 0] >= 0) & (q[..., 0] <= w - 1) & (q[..., 1] >= 0) & (q[..., 1] <= h - 1)
        qx, qy = np.where(dentro, q[..., 0], -1), np.where(dentro, q[..., 1], -1)
        mq = cv2.remap(m.astype(np.float32), qx, qy, cv2.INTER_LINEAR, borderValue=0) > 0.999
        uvq = cv2.remap(uv.astype(np.float32), qx, qy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        e = escala_uv(uv, m).astype(np.float32)
        eq = cv2.remap(np.nan_to_num(e, nan=0), qx, qy, cv2.INTER_LINEAR, borderValue=0)
        cierre = np.linalg.norm(uvq.astype(np.float64) - self.uv_lienzo, axis=2) / np.maximum(eq, 1e-12)
        ok = dentro & mq & (eq > 0) & (cierre <= self.tol)
        q = q.astype(np.float32)
        q[~ok] = np.nan
        self.mapas[t] = q
        return q

    def ida_vuelta(self, t, paso=7):
        """cuadro -> uv -> lienzo -> cuadro, en píxeles de la máscara de t (cada `paso` px)."""
        uv, m = self.pase(t)
        ys, xs = np.mgrid[0:self.h:paso, 0:self.w:paso]
        sel = m[ys, xs]
        p = np.stack([xs[sel], ys[sel]], -1).astype(np.float32)
        L = self.a_lienzo(uv[ys[sel], xs[sel]][None])[0]
        mp = self.mapa(t)
        L = L.astype(np.float64)
        ok_l = (L[:, 0] >= 0) & (L[:, 0] < self.W - 1) & (L[:, 1] >= 0) & (L[:, 1] < self.Hh - 1)
        L, p = L[ok_l], p[ok_l]
        # bilineal del mapa: NaN en cualquier vecino deja NaN y se descarta
        x0, y0 = np.floor(L[:, 0]).astype(int), np.floor(L[:, 1]).astype(int)
        fx, fy = (L[:, 0] - x0)[:, None], (L[:, 1] - y0)[:, None]
        mp = mp.astype(np.float64)
        vuelta = ((1 - fx) * (1 - fy) * mp[y0, x0] + fx * (1 - fy) * mp[y0, x0 + 1]
                  + (1 - fx) * fy * mp[y0 + 1, x0] + fx * fy * mp[y0 + 1, x0 + 1])
        d = np.linalg.norm(vuelta - p, axis=1)
        d = np.concatenate([d, np.full(int((~ok_l).sum()), np.nan)])
        fin = np.isfinite(d)
        return d[fin], float(fin.mean()) if len(fin) else 0.0

    def ids_a_cuadro(self, ids, t):
        uv, m = self.pase(t)
        L = self.a_lienzo(uv)
        out = cv2.remap(ids, L[..., 0], L[..., 1], cv2.INTER_NEAREST, borderValue=0)
        out[~m] = 0
        return out


# ---------------------------------------------------------------- método homografía

class MetodoH:
    def __init__(self, prototipo, cuadros, focal, escala_max, cada):
        with open(os.path.join(prototipo, "homografias.json"), encoding="utf-8") as f:
            self.H = [np.array(m, np.float64) for m in json.load(f)["H"]]
        h, w = cuadros[0].shape[:2]
        self.h, self.w = h, w
        R0, _ = pp.rectificacion_auto(self.H, focal, w, h)
        self.lienzo_proto, self.valido_proto, self.R = pp.armar_lienzo(cuadros, self.H, R0, escala_max, cada)
        self.Hh, self.W = self.lienzo_proto.shape[:2]
        self.mapas = {}

    def mapa(self, t):
        if t in self.mapas:
            return self.mapas[t]
        Minv = np.linalg.inv(self.R @ self.H[t])
        Y, X = np.mgrid[0:self.Hh, 0:self.W].astype(np.float64)
        q = cv2.perspectiveTransform(np.dstack([X, Y]).reshape(1, -1, 2), Minv)[0].reshape(self.Hh, self.W, 2)
        q = q.astype(np.float32)
        dentro = (q[..., 0] >= 0) & (q[..., 0] <= self.w - 1) & (q[..., 1] >= 0) & (q[..., 1] <= self.h - 1)
        q[~dentro] = np.nan
        self.mapas[t] = q
        return q

    def ids_a_cuadro(self, ids, t):
        return cv2.warpPerspective(ids, np.linalg.inv(self.R @ self.H[t]), (self.w, self.h), flags=cv2.INTER_NEAREST,
                                   borderValue=0)


# ---------------------------------------------------------------- lienzo y medida comunes

def armar(metodo, cuadros, usados, escala_max):
    """Misma regla que armar_lienzo: gana el cuadro de más detalle, con det >= 1/escala_max."""
    lienzo = np.zeros((metodo.Hh, metodo.W, 3), np.uint8)
    mejor = np.zeros((metodo.Hh, metodo.W), np.float32)
    origen = np.full((metodo.Hh, metodo.W), -1, np.int16)
    for t in usados:
        mp = metodo.mapa(t)
        ok = np.isfinite(mp[..., 0])
        det = np.nan_to_num(detalle(mp), nan=0)
        usar = ok & (det > mejor) & (det >= 1.0 / escala_max)
        mx, my = np.where(ok, mp[..., 0], -1), np.where(ok, mp[..., 1], -1)
        img = cv2.remap(cuadros[t], mx, my, cv2.INTER_LINEAR, borderValue=0)
        lienzo[usar] = img[usar]
        mejor[usar] = det[usar]
        origen[usar] = t
    return lienzo, origen


def medir(metodo, cuadros, lienzo, origen, medidos, lado=96):
    h, w = cuadros[0].shape[:2]
    valido = origen >= 0
    parches = []
    for t in medidos:
        mp = metodo.mapa(t)
        ok = np.isfinite(mp[..., 0])
        mx, my = np.where(ok, mp[..., 0], -1), np.where(ok, mp[..., 1], -1)
        pred = cv2.remap(cuadros[t], mx, my, cv2.INTER_LINEAR, borderValue=0)
        det = detalle(mp)
        v = ok & valido & np.isfinite(det)
        for y in range(0, metodo.Hh - lado + 1, lado):
            for x in range(0, metodo.W - lado + 1, lado):
                sl = (slice(y, y + lado), slice(x, x + lado))
                if not v[sl].all():
                    continue
                r = residuo_fase(np.ascontiguousarray(pred[sl]), np.ascontiguousarray(lienzo[sl]), v[sl], lado=lado)
                if not r:
                    continue
                cx, cy = mp[y + lado // 2, x + lado // 2]
                zona = ZONAS[min(int(3 * cy / h), 2)][min(int(3 * cx / w), 2)]
                o = np.bincount(origen[sl].ravel()).argmax()
                parches.append(dict(t=t, px=r[0] * float(det[sl].mean()), zona=zona, dist=abs(t - int(o))))
        print(f"t={t}: {sum(1 for p in parches if p['t'] == t)} parches", flush=True)
    return parches


def agregar(parches, medidos):
    px = lambda ps: [p["px"] for p in ps]
    out = dict(global_=resumen(px(parches)))
    out["por_cuadro"] = {t: resumen(px([p for p in parches if p["t"] == t])) for t in medidos}
    out["por_zona"] = {t: {z: resumen(px([p for p in parches if p["t"] == t and p["zona"] == z]))
                           for fila in ZONAS for z in fila} for t in (60, medidos[-1])}
    out["por_distancia"] = {n: resumen(px([p for p in parches if a <= p["dist"] <= b])) for n, a, b in TRAMOS}
    out["control_distancia_0"] = out["por_distancia"]["0"]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--metodo", choices=["uv", "homografia"], required=True)
    ap.add_argument("--clip", required=True)
    ap.add_argument("--uv", help="carpeta uv/ de pase_uv.py (método uv)")
    ap.add_argument("--prototipo", help="resultados_plano (homografias.json, plano_ids.png; método homografia)")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--focal", type=float, default=930)
    ap.add_argument("--cuadros", type=int, default=120)
    ap.add_argument("--lado", type=int, default=1280)
    ap.add_argument("--cada", type=int, default=5, help="cuadros que arman el lienzo y que se miden")
    ap.add_argument("--escala-max", type=float, default=2.5)
    ap.add_argument("--iters", type=int, default=30, help="iteraciones del punto fijo de la inversión (con malla, "
                                                                  "8 dejan ~2 %% más de lienzo sin converger)")
    ap.add_argument("--tol", type=float, default=0.25, help="cierre uv máximo (px de cuadro) para aceptar la inversión")
    ap.add_argument("--plano", type=int, default=0, help="método uv: índice del plano del pase (canal B, ADR 0008)")
    ap.add_argument("--piezas", action="store_true", help="ids del lienzo (SAM 2 con uv; plano_ids.png con homografia)")
    ap.add_argument("--modelo", default="hiera_base_plus")
    a = ap.parse_args()
    if (a.metodo == "uv") != bool(a.uv) or (a.metodo == "homografia" and not a.prototipo):
        raise SystemExit("--metodo uv requiere --uv; --metodo homografia requiere --prototipo")
    os.makedirs(a.salida, exist_ok=True)

    cuadros = pp.leer_cuadros(a.clip, a.cuadros, a.lado)
    n = len(cuadros)
    usados = list(range(0, n, a.cada))
    medidos = sorted(set(usados) | {n - 1})
    met = dict(metodo=a.metodo, usados=usados)
    if a.metodo == "uv":
        metodo = MetodoUV(a.uv, cuadros, usados, a.escala_max, a.iters, a.tol, a.plano)
        met.update(plano=a.plano, cuadro_referencia=metodo.ref, paso_uv_por_px=metodo.s, signo_v=metodo.sv, iters=a.iters,
                   tol_cierre_px=a.tol)
    else:
        metodo = MetodoH(a.prototipo, cuadros, a.focal, a.escala_max, a.cada)
        met.update(focal=a.focal)
    met["lienzo_px"] = f"{metodo.W}x{metodo.Hh}"
    print(f"lienzo {met['lienzo_px']}", flush=True)

    lienzo, origen = armar(metodo, cuadros, usados, a.escala_max)
    if a.metodo == "homografia":
        met["igual_a_armar_lienzo"] = dict(
            valido=round(float(((origen >= 0) == metodo.valido_proto).mean()), 5),
            pixeles_distintos=int((np.abs(lienzo.astype(int) - metodo.lienzo_proto).max(axis=2) > 2)[origen >= 0].sum()))
    met["cobertura_lienzo"] = round(float((origen >= 0).mean()), 3)
    cv2.imwrite(os.path.join(a.salida, "lienzo.png"), cv2.cvtColor(lienzo, cv2.COLOR_RGB2BGR))
    cv2.imwrite(os.path.join(a.salida, "origen.png"), np.where(origen >= 0, origen, 255).astype(np.uint8))

    if a.metodo == "uv":
        iv, cob = [], {}
        for t in usados:
            d, f = metodo.ida_vuelta(t)
            iv.append(d); cob[t] = round(f, 3)
        met["ida_vuelta_px"] = resumen(np.concatenate(iv))
        met["ida_vuelta_fraccion_con_mapa"] = cob
        print(f"ida y vuelta: {met['ida_vuelta_px']}", flush=True)

    parches = medir(metodo, cuadros, lienzo, origen, medidos)
    met.update(agregar(parches, medidos))

    if a.piezas:
        if a.metodo == "uv":
            ids, seg = pp.segmentar_lienzo(lienzo, origen >= 0, a.modelo, 1024, 192)
            met["segmentacion"] = seg
            cv2.imwrite(os.path.join(a.salida, "ids.png"), ids)
        else:
            ids = cv2.imread(os.path.join(a.prototipo, "plano_ids.png"), cv2.IMREAD_UNCHANGED)
            if ids.shape[:2] != lienzo.shape[:2]:
                raise SystemExit(f"plano_ids {ids.shape[:2]} distinto del lienzo {lienzo.shape[:2]}")
        met["piezas"] = int(len(np.unique(ids)) - 1)
        for t in (0, 60, n - 1):
            it = metodo.ids_a_cuadro(ids, t)
            img = cuadros[t].copy() // 2
            img[bordes(it)] = (255, 60, 60)
            cv2.imwrite(os.path.join(a.salida, f"bordes_{t:03d}.png"), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))

    with open(os.path.join(a.salida, "metricas.json"), "w", encoding="utf-8") as f:
        json.dump(met, f, indent=1, ensure_ascii=False)
    g, z = met["global_"], met["por_zona"][n - 1]["abajo_der"]
    print(f"{'':16}{'n':>6}{'mediana':>9}{'p95':>8}")
    filas = [("todos", g), ("t=60", met["por_cuadro"][60]), (f"t={n - 1}", met["por_cuadro"][n - 1]),
             (f"t={n - 1} ab_der", z)] + [(f"dist {k}", v) for k, v in met["por_distancia"].items()]
    for nombre, r in filas:
        print(f"{nombre:16}{r['n']:>6}{r.get('mediana', float('nan')):>9.3f}{r.get('p95', float('nan')):>8.3f}")


if __name__ == "__main__":
    main()
