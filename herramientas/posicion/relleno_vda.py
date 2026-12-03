"""Relleno del pase de posición con Video Depth Anything donde no hay malla (T53, ADR 0011).

Entrada: un pase de render_malla.py (la malla), la profundidad de VDA del item (depth_<modelo>/exr, canal Z =
disparidad relativa, 0 en el cielo) y el solve (camara.json y pistas.json). Salida: un pase con el mismo contrato
(posicion/, normal/, render.json) que la app lee sin cambios. Donde hay malla (A >= 0,5) el pase se copia tal cual.
Donde no hay malla y no es cielo, la posición sale de VDA:
  1. Cielo = VDA vale exactamente 0 (VDA lo marca así; no se ajusta nada).
  2. Mapa global d -> 1/z, el mismo en todos los cuadros: regresión isotónica (creciente) de 1/z contra d, con las
     medianas por bin de los píxeles de la malla (cuadros de a 5) y de los puntos del solve que caen fuera de la malla
     (lo lejano, donde la malla no llega). Es profundidad inversa: VDA da disparidad afín, pero satura en lo lejano
     (d < ~2,5 vale ~1/23 sea cual sea d), así que un afín único no sirve; ver el LEEME de la prueba.
  3. Corrección local por cuadro, en profundidad inversa: r = 1/z_malla - g(d) en la franja de malla junto al hueco,
     solo donde la superficie sigue (VDA sin salto de profundidad entre la malla y el hueco), más los puntos del solve
     dentro del hueco. r se interpola al hueco con push-pull (pirámide gaussiana), así el relleno empalma con la malla
     sin escalón donde la superficie sigue y deja el salto donde hay oclusión.
  4. Posición = C_t + z * rayo; normal = producto cruz de las derivadas de la posición suavizada (sigma en px) dentro
     del relleno, orientada hacia la cámara.
  5. Fijo en el mundo (--malla-relleno): VDA cambia la profundidad de un mismo punto ~1-6 % en 10 cuadros, así que el
     relleno del paso 4 resbala. malla_relleno.py congela el relleno de cuadros clave en una malla y render_malla.py
     la renderiza; donde ese render cubre el hueco reemplaza a la posición del paso 4 (el resto queda del paso 4).
--largo apaga la corrección del paso 3 con la distancia a las anclas (exp(-dist/largo)); con 32 px no se cuela en
el fondo lejano (ver alineacion.log de la prueba 2026-12-01-relleno-vda).
Además escribe relleno/frame_NNNNN.png (0 = malla, 85 = relleno abierto, 170 = hueco interior, 255 = cielo); para
medir se importan las funciones de este módulo (rellenar() acepta hueco_extra, con_pistas y con_correccion).
  abierto = componente del relleno que toca el borde del cuadro o el cielo; interior = rodeado de malla.
Con --pase-base <pase> (T54: --pase es la malla con los huecos interiores cerrados de T52 y --pase-base la malla sin
cerrar) escribe además origen/frame_NNNNN.png: 0 = malla que ya estaba en la base, 64 = malla nueva (cierre T52),
128 = relleno VDA de la malla del relleno (fijo en el mundo), 192 = relleno VDA por cuadro, 255 = cielo sin malla.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/relleno_vda.py --pase pase_r5v3 \
        --vda <item>/depth_vitb/exr --solve solve_calle --salida pase_relleno --largo 32 [--malla-relleno pase_malla_final] [--cuadros 60 155]
"""
import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor

import cv2
import Imath
import numpy as np
import OpenEXR

FLOAT = Imath.PixelType(Imath.PixelType.FLOAT)
BANDA = 12          # px de malla junto al hueco que fijan la corrección local
RADIO_PISTA = 3     # px alrededor de cada marca del solve dentro del hueco


def leer_rgba(ruta):
    f = OpenEXR.InputFile(ruta)
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    c = [np.frombuffer(x, np.float32).reshape(h, w) for x in f.channels("RGBA", FLOAT)]
    f.close()
    return np.dstack(c)


def leer_z(ruta):
    f = OpenEXR.InputFile(ruta)
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    d = np.frombuffer(f.channel("Z", FLOAT), np.float32).reshape(h, w)
    f.close()
    return d.astype(np.float64)


def escribir_rgba(ruta, img):
    h, w = img.shape[:2]
    hd = OpenEXR.Header(w, h)
    hd["channels"] = {k: Imath.Channel(FLOAT) for k in "RGBA"}
    hd["compression"] = Imath.Compression(Imath.Compression.ZIP_COMPRESSION)
    f = OpenEXR.OutputFile(ruta, hd)
    f.writePixels({k: np.ascontiguousarray(img[..., i], np.float32).tobytes() for i, k in enumerate("RGBA")})
    f.close()


class Contexto:
    """Pase base, VDA y solve. z = profundidad de cámara (eje óptico), w = 1/z."""

    def __init__(self, pase, vda, solve, paridad="todas"):
        self.pase, self.vda = pase, vda
        info = json.load(open(os.path.join(pase, "render.json"), encoding="utf-8"))
        self.dp, self.dn = float(info["desplazamiento_posicion"]), float(info["desplazamiento_normal"])
        cj = json.load(open(os.path.join(solve, "camara.json"), encoding="utf-8"))
        cam = cj["camara"]
        self.M = [np.array(m, np.float64) for m in cam["matrices_por_cuadro"]]
        self.F = float(cam["focal_px"])
        self.W, self.H = cj["tamano"]
        self.CX, self.CY = cam["principal_px"][0], self.H - cam["principal_px"][1]
        pistas = json.load(open(os.path.join(solve, "pistas.json"), encoding="utf-8"))["pistas"]
        sel = {"todas": lambda i: True, "pares": lambda i: i % 2 == 0, "impares": lambda i: i % 2 == 1,
               "ninguna": lambda i: False}[paridad]
        self.pistas = [(i, np.array(p["xyz"], np.float64), {m[0]: (m[1], m[2]) for m in p["marcas"]})
                       for i, p in enumerate(pistas) if sel(i)]
        uu, vv = np.meshgrid(np.arange(self.W) + 0.5, np.arange(self.H) + 0.5)
        self.rayo_cam = np.dstack([(uu - self.CX) / self.F, -(vv - self.CY) / self.F, -np.ones_like(uu)])
        self.g = None

    # --- lectura
    def malla(self, t):
        P = leer_rgba(os.path.join(self.pase, "posicion", f"frame_{t:05d}.exr"))
        N = leer_rgba(os.path.join(self.pase, "normal", f"frame_{t:05d}.exr"))
        return P, N

    def d(self, t):
        return leer_z(os.path.join(self.vda, f"frame_{t:05d}.exr"))

    @staticmethod
    def d_cielo(d):
        """Disparidad del cielo en un cuadro de VDA: la meseta del mínimo. Casi siempre es 0, pero en algunas
        ventanas VDA le da al cielo un valor fijo mayor (calle, cuadros 25-52: 0,015-0,104) y con «d <= 0» el
        relleno lo tomaba por hueco y lo llenaba de patrón. Solo es cielo si esa meseta ocupa al menos el 0,5 % del
        cuadro: en un video sin cielo el mínimo es el punto más lejano de la escena (unos pocos píxeles) y no se
        marca nada (devuelve -1: ningún píxel cumple d <= -1)."""
        m = float(d.min()) + 1e-6
        return m if (d <= m).mean() >= 0.005 else -1.0

    def zcam(self, t, X):
        q = (X - self.M[t][:3, 3]) @ self.M[t][:3, :3]
        return -q[..., 2]

    def mundo(self, t, z):
        return (self.rayo_cam * z[..., None]) @ self.M[t][:3, :3].T + self.M[t][:3, 3]

    def marcas(self, t, A, d):
        """(u, v, 1/z) de las pistas con marca en t fuera de la malla y fuera del cielo."""
        out, dc = [], self.d_cielo(d)
        for i, X, mk in self.pistas:
            if t not in mk:
                continue
            u, v = mk[t]
            iu, iv = int(u), int(v)
            if not (0 <= iu < self.W and 0 <= iv < self.H) or A[iv, iu] >= 0.5 or d[iv, iu] <= dc:
                continue
            z = float(self.zcam(t, X))
            if z > 0:
                out.append((iu, iv, 1.0 / z, i))
        return out

    # --- 2. mapa global
    def ajustar_g(self, cuadros, paso_px=13, nbins_malla=40, por_bin_solve=40):
        dm, wm, ds, ws = [], [], [], []
        for t in cuadros:
            P, _ = self.malla(t)
            d = self.d(t)
            v = (P[..., 3] >= 0.5) & (d > 0)
            z = self.zcam(t, P[..., :3].astype(np.float64) - self.dp)
            v &= z > 0
            dm.append(d[v][::paso_px]); wm.append(1 / z[v][::paso_px])
            for iu, iv, w, _ in self.marcas(t, P[..., 3], d):
                ds.append(np.median(d[max(iv - 1, 0):iv + 2, max(iu - 1, 0):iu + 2])); ws.append(w)
        dm, wm = np.concatenate(dm), np.concatenate(wm)
        ds, ws = np.array(ds), np.array(ws)
        pts = []
        o = np.argsort(dm)
        for b in np.array_split(o, nbins_malla):
            pts.append((np.median(dm[b]), np.median(wm[b]), "malla", len(b)))
        o = np.argsort(ds)
        for b in np.array_split(o, max(len(ds) // por_bin_solve, 1)) if len(ds) else []:
            pts.append((np.median(ds[b]), np.median(ws[b]), "solve", len(b)))
        pts.sort(key=lambda p: p[0])
        x = np.array([p[0] for p in pts]); y = np.array([p[1] for p in pts])
        yi = isotonica(y, np.ones_like(y))
        # un punto por bloque de la isotónica (d medio del bloque) y lineal entre bloques: sin escalones, así un
        # cambio mínimo de d entre cuadros no hace saltar la profundidad
        bx, by = [], []
        for val in np.unique(yi):
            m = yi == val
            bx.append(x[m].mean()); by.append(val)
        o = np.argsort(bx)
        self.g = (np.array(bx)[o], np.array(by)[o])
        self.g_tabla = [(round(float(a), 3), round(float(b), 5), round(float(c), 5), s, n)
                        for (a, b, s, n), c in zip(pts, yi)]
        return self.g_tabla

    def gfun(self, d):
        x, y = self.g
        out = np.interp(d, x, y)
        k = (y[-1] - y[-2]) / max(x[-1] - x[-2], 1e-9)
        hi = d > x[-1]
        out[hi] = y[-1] + k * (d[hi] - x[-1])
        return out


def isotonica(y, w):
    """Regresión isotónica creciente (PAVA)."""
    bloques = []
    for yi, wi in zip(y, w):
        bloques.append([yi * wi, wi, 1])
        while len(bloques) > 1 and bloques[-2][0] / bloques[-2][1] > bloques[-1][0] / bloques[-1][1]:
            a = bloques.pop()
            bloques[-1] = [bloques[-1][0] + a[0], bloques[-1][1] + a[1], bloques[-1][2] + a[2]]
    out = []
    for s, wi, n in bloques:
        out += [s / wi] * n
    return np.array(out)


def push_pull(val, peso, niveles=9):
    """Interpolación suave de val (donde peso > 0) a todo el cuadro: pirámide gaussiana de (peso·val, peso)."""
    WV, Wt = [val * peso], [peso.astype(np.float64)]
    for _ in range(niveles):
        WV.append(cv2.pyrDown(WV[-1])); Wt.append(cv2.pyrDown(Wt[-1]))
    est = WV[-1] / np.maximum(Wt[-1], 1e-12)
    if Wt[-1].max() <= 0:
        return np.zeros_like(val)
    est[Wt[-1] <= 1e-12] = (WV[-1].sum() / Wt[-1].sum())
    for k in range(niveles - 1, -1, -1):
        h, w = Wt[k].shape
        up = cv2.pyrUp(est, dstsize=(w, h))
        a = np.clip(Wt[k] * 4.0, 0, 1) if k > 0 else np.clip(Wt[k], 0, 1)
        loc = WV[k] / np.maximum(Wt[k], 1e-12)
        est = a * loc + (1 - a) * up
    return est


def salto_vda(wg):
    """|grad log w| de VDA (por px), suavizado leve: marca las oclusiones."""
    lw = np.log(np.maximum(wg, 1e-6))
    lw = cv2.GaussianBlur(lw, (0, 0), 1.0)
    gx = cv2.Sobel(lw, cv2.CV_64F, 1, 0, ksize=3) / 8
    gy = cv2.Sobel(lw, cv2.CV_64F, 0, 1, ksize=3) / 8
    return np.hypot(gx, gy)


def clases(hueco, cielo):
    """85 = relleno abierto (toca el borde del cuadro o el cielo), 170 = hueco interior (rodeado de malla)."""
    n, lab = cv2.connectedComponents(hueco.astype(np.uint8), connectivity=8)
    toca = np.zeros(n, bool)
    borde = np.zeros_like(hueco); borde[0, :] = borde[-1, :] = borde[:, 0] = borde[:, -1] = True
    cerca_cielo = cv2.dilate(cielo.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    toca[np.unique(lab[(borde | cerca_cielo) & hueco])] = True
    out = np.zeros(hueco.shape, np.uint8)
    out[hueco] = np.where(toca[lab[hueco]], 85, 170)
    out[cielo] = 255
    return out


def correccion(r, peso, wg, paso_capa=None, largo=None):
    """Corrección local r interpolada al cuadro. paso_capa (en log 1/z): cada píxel toma solo las anclas de
    profundidad parecida (capas con membresía triangular, como una rejilla bilateral). largo (px): la corrección se
    apaga con exp(-distancia a las anclas / largo), así lejos de toda ancla queda el mapa global."""
    if paso_capa is None:
        capas = [(np.ones_like(wg), np.ones_like(wg))]
    else:
        lw = np.log(wg)
        lo, hi = lw.min(), lw.max()
        cs = np.arange(lo, hi + paso_capa, paso_capa)
        capas = [(np.clip(1 - np.abs(lw - c) / paso_capa, 0, 1),) * 2 for c in cs]
    corr = np.zeros_like(wg)
    for m_ancla, m_pix in capas:
        pk = peso * m_ancla
        if pk.sum() < 1:
            continue
        ck = push_pull(r, pk)
        if largo is not None:
            dk = cv2.distanceTransform((pk < 0.5).astype(np.uint8), cv2.DIST_L2, 5)
            ck = ck * np.exp(-dk / largo)
        corr += m_pix * ck
    return corr


def rellenar(ctx, t, umbral_salto, sigma_normal=4.0, hueco_extra=None, con_pistas=True, con_correccion=True,
             paso_capa=None, largo=None, fijo=None):
    """Devuelve dict con X (mundo, H×W×3) y N del relleno, máscaras y la corrección. hueco_extra: píxeles de malla
    que se tratan como hueco (para medir contra la malla ocultada). fijo: (X, máscara) de la malla del relleno
    (malla_relleno.py) renderizada en t; donde la máscara cubre el hueco reemplaza al relleno del cuadro."""
    P, Nm = ctx.malla(t)
    d = ctx.d(t)
    A = P[..., 3] >= 0.5
    if hueco_extra is not None:
        A = A & ~hueco_extra
    cielo = d <= ctx.d_cielo(d)
    hueco = ~A & ~cielo
    Xm = P[..., :3].astype(np.float64) - ctx.dp
    zm = ctx.zcam(t, Xm)
    wg = ctx.gfun(d)
    wg = np.maximum(wg, 1e-4)
    # anclas: franja de malla junto al hueco donde VDA no tiene salto
    dist = cv2.distanceTransform((~hueco).astype(np.uint8), cv2.DIST_L2, 5)
    salto = cv2.dilate(salto_vda(wg), np.ones((7, 7), np.uint8))
    banda = A & (dist <= BANDA) & (zm > 0)
    ancla = banda & (salto < umbral_salto)
    r = np.zeros_like(d); peso = np.zeros_like(d)
    r[ancla] = 1 / zm[ancla] - wg[ancla]
    peso[ancla] = 1.0
    if con_pistas:
        for iu, iv, w, _ in ctx.marcas(t, A.astype(np.float32), d):
            m = np.zeros(d.shape, np.uint8)
            cv2.circle(m, (iu, iv), RADIO_PISTA, 1, -1)
            m = m.astype(bool) & hueco
            r[m] = w - wg[iv, iu]; peso[m] = 1.0
    if not (peso.any() and con_correccion):
        corr = np.zeros_like(d)
    else:
        corr = correccion(r, peso, wg, paso_capa, largo)
    w = np.maximum(wg + corr, 1e-3)
    z = 1 / w
    X = ctx.mundo(t, z)
    de_malla = np.zeros_like(hueco)
    if fijo is not None:
        de_malla = hueco & fijo[1]
        X[de_malla] = fijo[0][de_malla]
        z = np.where(de_malla, ctx.zcam(t, X), z)
    # normal: derivadas de la posición suavizada dentro del relleno (convolución normalizada)
    m = hueco.astype(np.float64)
    den = cv2.GaussianBlur(m, (0, 0), sigma_normal)
    Xs = np.dstack([cv2.GaussianBlur(X[..., i] * m, (0, 0), sigma_normal) for i in range(3)]) / np.maximum(den, 1e-9)[..., None]
    du = np.gradient(Xs, axis=1); dv = np.gradient(Xs, axis=0)
    N = np.cross(dv, du)
    N /= np.maximum(np.linalg.norm(N, axis=2, keepdims=True), 1e-12)
    vis = ctx.M[t][:3, 3] - X
    N *= np.sign((N * vis).sum(2, keepdims=True) + 1e-12)
    return {"P": P, "Nm": Nm, "A": A, "hueco": hueco, "cielo": cielo, "X": X, "N": N, "z": z, "wg": wg,
            "corr": corr, "ancla": ancla, "banda": banda, "d": d, "zm": zm, "de_malla": de_malla}


_CTX = None


def _init(pase, vda, solve, g, umbral, sigma, salida, paso_capa, largo, malla_relleno=None, pase_base=None):
    global _CTX
    _CTX = Contexto(pase, vda, solve)
    _CTX.malla_relleno, _CTX.pase_base = malla_relleno, pase_base
    if malla_relleno:
        _CTX.dp_relleno = json.load(open(os.path.join(malla_relleno, "render.json")))["desplazamiento_posicion"]
    _CTX.g = g
    _CTX.umbral, _CTX.sigma, _CTX.salida = umbral, sigma, salida
    _CTX.paso_capa, _CTX.largo = paso_capa, largo


def _cuadro(t):
    c = _CTX
    fijo = None
    if c.malla_relleno:
        F = leer_rgba(os.path.join(c.malla_relleno, "posicion", f"frame_{t:05d}.exr"))
        fijo = (F[..., :3].astype(np.float64) - c.dp_relleno, F[..., 3] >= 0.5)
    R = rellenar(c, t, c.umbral, c.sigma, paso_capa=c.paso_capa, largo=c.largo, fijo=fijo)
    h = R["hueco"]
    P = R["P"].copy(); Nm = R["Nm"].copy()
    P[h, :3] = R["X"][h] + c.dp; P[h, 3] = 1.0
    Nm[h, :3] = R["N"][h] + c.dn; Nm[h, 3] = 1.0
    escribir_rgba(os.path.join(c.salida, "posicion", f"frame_{t:05d}.exr"), P)
    escribir_rgba(os.path.join(c.salida, "normal", f"frame_{t:05d}.exr"), Nm)
    cl = clases(h, R["cielo"] & ~R["A"])
    cv2.imwrite(os.path.join(c.salida, "relleno", f"frame_{t:05d}.png"), cl)
    if c.pase_base:
        Ab = leer_rgba(os.path.join(c.pase_base, "posicion", f"frame_{t:05d}.exr"))[..., 3] >= 0.5
        og = np.full(h.shape, 255, np.uint8)
        og[R["A"]] = np.where(Ab[R["A"]], 0, 64)
        og[h] = np.where(R["de_malla"][h], 128, 192)
        cv2.imwrite(os.path.join(c.salida, "origen", f"frame_{t:05d}.png"), og)
    return (t, float(h.mean()), float((cl == 85).mean()), float((cl == 170).mean()),
            float(R["ancla"].sum() / max(R["banda"].sum(), 1)), float(R["de_malla"].sum() / max(h.sum(), 1)))


def umbral_de_salto(ctx, cuadros):
    """Umbral de oclusión del dato: p90 de |grad log w| de VDA sobre la malla lejos de sus propios bordes."""
    vals = []
    for t in cuadros:
        P, _ = ctx.malla(t)
        d = ctx.d(t)
        A = P[..., 3] >= 0.5
        z = ctx.zcam(t, P[..., :3].astype(np.float64) - ctx.dp)
        lw = np.log(np.where(A & (z > 0), 1 / np.maximum(z, 1e-6), 1.0))
        gm = np.hypot(*np.gradient(cv2.GaussianBlur(lw, (0, 0), 1.0)))
        borde_malla = cv2.dilate((gm > 0.05).astype(np.uint8) | (~A).astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
        s = salto_vda(np.maximum(ctx.gfun(d), 1e-4))
        vals.append(s[A & ~borde_malla & (d > 0)][::7])
    v = np.concatenate(vals)
    return float(np.percentile(v, 99)), [round(float(x), 4) for x in np.percentile(v, [50, 90, 99])]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pase", required=True)
    ap.add_argument("--vda", required=True, help="carpeta de EXR de VDA (canal Z)")
    ap.add_argument("--solve", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--cuadros", type=int, nargs="*")
    ap.add_argument("--sigma-normal", type=float, default=4.0)
    ap.add_argument("--paso-capa", type=float, help="capas de profundidad de la corrección (paso en log 1/z)")
    ap.add_argument("--largo", type=float, help="px en que se apaga la corrección lejos de las anclas")
    ap.add_argument("--malla-relleno", help="pase renderizado de la malla del relleno (malla_relleno.py + render_malla.py)")
    ap.add_argument("--pase-base", help="malla sin el cierre de T52: escribe origen/ (malla base / cierre / relleno / cielo)")
    ap.add_argument("--procesos", type=int, default=6)
    a = ap.parse_args()
    t0 = time.time()
    for s in ("posicion", "normal", "relleno") + (("origen",) if a.pase_base else ()):
        os.makedirs(os.path.join(a.salida, s), exist_ok=True)
    ctx = Contexto(a.pase, a.vda, a.solve)
    n = sum(1 for f in os.listdir(os.path.join(a.pase, "posicion")) if f.endswith(".exr"))
    tabla = ctx.ajustar_g(range(0, n, 5))
    umbral, pct = umbral_de_salto(ctx, range(0, n, 30))
    print(f"mapa g: {len(tabla)} puntos; umbral de salto {umbral:.4f} (p50/p90/p99 sobre la malla {pct})", flush=True)
    cuadros = a.cuadros if a.cuadros else list(range(n))
    res = []
    with ProcessPoolExecutor(a.procesos, initializer=_init,
                             initargs=(a.pase, a.vda, a.solve, ctx.g, umbral, a.sigma_normal, a.salida, a.paso_capa,
                                       a.largo, a.malla_relleno, a.pase_base)) as ex:
        for r in ex.map(_cuadro, cuadros):
            res.append(r)
            if r[0] % 20 == 0:
                print(f"  cuadro {r[0]}: relleno {100*r[1]:.1f} % (abierto {100*r[2]:.1f}, interior {100*r[3]:.1f}); anclas/franja {100*r[4]:.0f} %; de la malla del relleno {100*r[5]:.1f} %", flush=True)
    info = json.load(open(os.path.join(a.pase, "render.json"), encoding="utf-8"))
    info["relleno_vda"] = {"pase_base": os.path.abspath(a.pase), "vda": os.path.abspath(a.vda),
                           "solve": os.path.abspath(a.solve), "banda_px": BANDA, "radio_pista_px": RADIO_PISTA,
                           "sigma_normal": a.sigma_normal, "paso_capa": a.paso_capa, "largo_px": a.largo,
                           "umbral_salto": umbral, "salto_malla_p50_90_99": pct,
                           "g_d_1_z": tabla, "cuadros": len(res), "s": round(time.time() - t0, 1),
                           "relleno_medio": round(float(np.mean([r[1] for r in res])), 4),
                           "malla_relleno": os.path.abspath(a.malla_relleno) if a.malla_relleno else None,
                           "pase_sin_cierre": os.path.abspath(a.pase_base) if a.pase_base else None,
                           "de_malla_relleno_medio": round(float(np.mean([r[5] for r in res])), 4)}
    with open(os.path.join(a.salida, "render.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    print(f"listo: {len(res)} cuadros en {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
