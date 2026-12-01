"""Suaviza la malla del pase de posición conservando los bordes, con parámetros inferidos de la propia malla (ADR 0011).

Va después de recortar_espacio_libre.py y antes de render_malla.py. El estéreo deja la superficie con bultos de unos 10-20 px; el triplanar
de Geometry salta de plano en cada bulto. Se filtran las normales por cara y luego se mueven los vértices para que
la malla siga esas normales, así la posición, la normal de render_malla.py --suave y la malla de la vista previa
salen del mismo dato.

Filtrado de normales: mínimos cuadrados ponderados en la malla (WLS, Farbman et al. 2008), resueltos con gradiente
conjugado (torch), con pesos de borde que se recalculan sobre el resultado (rolling guidance, Zhang et al. 2014):

    min_u  sum_i a_i |u_i - n_i|^2  +  sigma^2 sum_ij w_ij g_ij |u_i - u_j|^2

  a_i área de la cara en px^2 de pantalla; w_ij peso del grafo dual (longitud de arista / distancia de centros). Todo se
  mide en px de la cámara más cercana del solve: f / z por la parte del tramo perpendicular al rayo (en una fachada vista
  a ras el escorzo acorta los tramos, como en la imagen donde el estéreo hizo el ruido). Así sigma es una escala en px
  que vale igual cerca, lejos y de lado.
  g_ij = exp(-(|u_i - u_j| / d_ij / kappa)^2 / 2): corta el suavizado donde la normal gira rápido (esquinas, cornisas,
  silueta del farol). Con g = 1 es un suavizado de Poisson apantallado de radio sigma px.

Parámetros inferidos (nada se ajusta por clip; los factores fijos van en mayúsculas abajo):
  - sigma: el tamaño del ruido. Se quita la forma con un suavizado sin bordes a S_REF px, se proyecta el residuo
    tangente de las normales a CAMARAS_RUIDO cámaras del solve y se mide su autocorrelación en px de pantalla; de ahí
    sale el espectro del ruido, y sigma es el menor que deja pasar <= VAR_RESTO de su varianza.
  - kappa: el giro por px que es ruido. Con la normal suavizada a sigma sin bordes, el gradiente |u_i - u_j| / d_ij
    es casi todo ruido residual; kappa = K_MAD * 1,4826 * mediana (escala robusta; lo que pasa de ~K_MAD desviaciones
    es borde).
  - vértices: ver mover_vertices (se mueven solo a lo largo de la normal; ancla a L_VERT * sigma px).
  - iteraciones: hasta que el cambio relativo baja de TOL_*.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/suavizar_malla.py         --malla malla_limpia.ply --solve D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/solve_calle         --salida malla_suave.ply [--dispositivo cuda]

Escribe <salida> y <salida>.json (parámetros inferidos, autocorrelación del ruido, iteraciones, tiempos).
--sigma y --kappa fijan el valor a mano (para pruebas; por defecto se infieren). Usa numpy y torch, los del venv de
SAM 2. Con 7 M de caras: ~3,5 min con --dispositivo cuda (~4 GB de VRAM), mucho más en CPU.
"""
import argparse
import json
import os
import sys
import time

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import malla_ply  # noqa: E402
from pase_posicion import Camaras  # noqa: E402

S_REF = 32.0                    # px: suavizado sin bordes que quita la forma para medir el ruido (> bultos de 10-20 px)
VAR_RESTO = 0.02                # sigma: el filtro deja pasar <= este tanto de la varianza del ruido medido (con 0,05,
                                # sigma 8 px, la fachada izquierda seguía en 16° de mediana; ver LEEME de la prueba)
CAMARAS_RUIDO = 5               # cámaras del solve, repartidas en el clip, donde se mide el ruido
LAG_MAX = 64                    # px, alcance de la autocorrelación
COS_MIN = 0.1                   # escorzo máximo considerado (|n . rayo| >= COS_MIN, ~84 grados)
K_MAD = 3.0                     # desviaciones robustas a partir de las cuales un giro es borde
TOL_BORDES = 0.01               # cambio mediano de g entre iteraciones de bordes
MAX_BORDES = 8
L_VERT = 2.0                    # vértices: los anclan a su sitio a partir de L_VERT * sigma px
TOL_VERT = 1e-4                 # residuo relativo del gradiente conjugado de vértices
W_MAX = 2.0                     # cota del peso dual (longitud de arista / distancia de centros)
AREA_MIN = 0.25                 # cota inferior del área de cara, en medianas
DEV = torch.device("cpu")       # --dispositivo cuda lo cambia


def log(*a):
    print(*a, flush=True)


def vecinos(F, nv):
    """Caras vecinas por arista: (nf + 1, 3), relleno con nf (fila centinela)."""
    nf = len(F)
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    e.sort(1)
    key = e[:, 0] * nv + e[:, 1]
    fid = np.tile(np.arange(nf), 3)
    o = np.argsort(key)
    ks, fs, es = key[o], fid[o], e[o]
    i = np.nonzero(ks[1:] == ks[:-1])[0]
    a, b = fs[i], fs[i + 1]
    lado = es[i]  # vértices de la arista compartida
    nb = np.full((nf + 1, 3), nf, np.int64)
    ar = np.zeros((nf + 1, 3, 2), np.int64)
    cnt = np.zeros(nf + 1, np.int64)
    for x, y in ((a, b), (b, a)):
        oo = np.argsort(x, kind="stable")
        xs, ys, ls = x[oo], y[oo], lado[oo]
        slot = np.arange(len(xs)) - np.searchsorted(xs, xs, side="left") + cnt[xs]
        ok = slot < 3  # aristas no manifold: se ignoran los vecinos que no caben
        nb[xs[ok], slot[ok]] = ys[ok]
        ar[xs[ok], slot[ok]] = ls[ok]
        cnt[:nf] += np.bincount(xs, minlength=nf)
    return nb, ar


def normales(V, F):
    cr = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    lon = np.linalg.norm(cr, axis=1)
    return cr / np.maximum(lon, 1e-30)[:, None], 0.5 * lon


class Sistema:
    """Matriz (A + t L_g) del WLS en el grafo dual, con gradiente conjugado precondicionado (Jacobi).

    El producto matriz-vector va en una matriz dispersa CSR de torch en CPU (float32, varios hilos): con numpy cada
    iteración de 7 M de caras tardaba ~3 s; así, ~0,1 s.
    """

    def __init__(self, nb, area, W, d):
        self.nb, self.area, self.W, self.d = nb, area, W, d
        self.nf = len(area)
        self.val = nb[:self.nf] < self.nf
        cnt = self.val.sum(1)
        self.crow = torch.from_numpy(np.concatenate([[0], np.cumsum(cnt)]).astype(np.int64)).to(DEV)
        self.col = torch.from_numpy(nb[:self.nf][self.val].astype(np.int64)).to(DEV)
        self.area_t = torch.from_numpy(area.astype(np.float32))[:, None].to(DEV)

    def resolver(self, t, g, B, x0, tol=1e-3, it=2000):
        Wg = self.W * g
        sw = torch.from_numpy((t * Wg.sum(1)).astype(np.float32))[:, None].to(DEV)
        L = torch.sparse_csr_tensor(self.crow, self.col, torch.from_numpy((t * Wg[self.val]).astype(np.float32)).to(DEV),
                                    (self.nf, self.nf))
        area = self.area_t
        dg = area + sw

        def A(x):
            return (area + sw) * x - L @ x
        b = area * torch.from_numpy(B.astype(np.float32)).to(DEV)
        x = torch.from_numpy(x0.astype(np.float32)).to(DEV)
        r = b - A(x)
        z = r / dg
        p = z.clone()
        rz = (r * z).sum(0)
        n0 = torch.sqrt((b * b).sum(0))
        for k in range(it):
            if bool(torch.all(torch.sqrt((r * r).sum(0)) < tol * n0)):
                break
            Ap = A(p)
            al = rz / (p * Ap).sum(0)
            x += al * p
            r -= al * Ap
            z = r / dg
            rzn = (r * z).sum(0)
            p = z + rzn / rz * p
            rz = rzn
        return x.cpu().numpy().astype(np.float64), k

    def gradiente(self, u):
        """|u_i - u_j| / d_ij por vecino (px^-1); 0 en los huecos."""
        up = np.vstack([u, np.zeros((1, 3))])
        gr = np.linalg.norm(up[self.nb[:self.nf]] - u[:, None], axis=2) / self.d
        return np.where(self.val, gr, 0.0)


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-30)


def angulo(a, b):
    return np.degrees(np.arccos(np.clip((a * b).sum(1), -1, 1)))


def medir_ruido(cams, cen, r):
    """Autocorrelación del residuo de normales r (por cara) en px de pantalla, en CAMARAS_RUIDO cámaras del solve.

    Cada cara se proyecta por su centro a la cámara y gana la más cercana (z-buffer de puntos; las caras miden ~1 px).
    Devuelve r0, el primer desfase donde el perfil radial cae a 0: un cuarto de la longitud de onda dominante del
    ruido (en un bulto senoidal cos(k r) se anula en r = lambda / 4); el desfase donde cae a 1/e, el perfil y las cámaras.
    """
    w, h = cams.w, cams.h
    ks = np.linspace(0, len(cams.M) - 1, CAMARAS_RUIDO).round().astype(int)
    H, W = 2 * h, 2 * w
    yy, xx = np.indices((H, W))
    rr = np.hypot(yy - h, xx - w).round().astype(int)
    sel = rr <= LAG_MAX
    num = np.zeros(LAG_MAX + 1)
    den = np.zeros(LAG_MAX + 1)
    for k in ks:
        q, z = cams.proyectar(k, cen)
        x, y = np.floor(q[:, 0]), np.floor(q[:, 1])
        ok = np.nonzero((z > 0) & (x >= 0) & (x < w) & (y >= 0) & (y < h))[0]
        ok = ok[np.argsort(-z[ok])]  # de lejos a cerca: la última escritura es la más cercana
        xi, yi = x[ok].astype(np.int64), y[ok].astype(np.int64)
        img = np.zeros((h, w, 3))
        v = np.zeros((h, w))
        img[yi, xi] = r[ok]
        v[yi, xi] = 1.0
        acf = 0
        for c in range(3):
            Fr = np.fft.rfft2(img[..., c], (H, W))
            acf = acf + np.fft.irfft2(Fr * np.conj(Fr), (H, W))
        Fv = np.fft.rfft2(v, (H, W))
        cnt = np.fft.irfft2(Fv * np.conj(Fv), (H, W))
        acf, cnt = np.fft.fftshift(acf), np.fft.fftshift(cnt)
        num += np.bincount(rr[sel], acf[sel], LAG_MAX + 1)
        den += np.bincount(rr[sel], cnt[sel], LAG_MAX + 1)
    perfil = num / np.maximum(den, 1)
    perfil = perfil / perfil[0]
    cero = np.nonzero(perfil <= 0)[0]
    if len(cero):
        j = int(cero[0])
        r0 = j - 1 + perfil[j - 1] / (perfil[j - 1] - perfil[j])
    else:
        r0 = float(LAG_MAX)
    l_e = int(np.argmax(perfil < np.exp(-1)))
    return float(r0), l_e, perfil, ks.tolist()


def sigma_de_ruido(perfil):
    """sigma más chico tal que el Poisson apantallado H(k) = 1 / (1 + sigma^2 k^2) deja pasar <= VAR_RESTO de la
    varianza del ruido. El espectro del ruido sale de su autocorrelación medida (perfil radial en px): se le resta el
    piso de los desfases largos (forma que sobrevive al residuo, no ruido) y se transforma en 2D."""
    lag = np.arange(len(perfil), dtype=np.float64)
    piso = float(perfil[3 * LAG_MAX // 4:].mean())
    q = np.clip((perfil - piso) / (1 - piso), 0, None)
    n = 4 * LAG_MAX
    yy, xx = np.indices((n, n))
    rr = np.hypot(yy - n // 2, xx - n // 2)
    rho = np.where(rr <= 3 * LAG_MAX // 4, np.interp(rr, lag, q), 0.0)
    Sp = np.abs(np.fft.fft2(np.fft.ifftshift(rho)))
    k = 2 * np.pi * np.fft.fftfreq(n)
    K2 = k[:, None] ** 2 + k[None, :] ** 2
    curva = {}
    for s in np.arange(1.0, 64.01, 0.25):
        curva[float(s)] = float((Sp / (1 + s * s * K2) ** 2).sum() / Sp.sum())
        if curva[float(s)] <= VAR_RESTO:
            return float(s), piso, curva
    return 64.0, piso, curva


def mover_vertices(V, F, U, area_px, pxf, pxv, ell, tol, maxit=4000):
    """Posiciones que siguen las normales filtradas U, en mínimos cuadrados (una sola solución global). Cada vértice
    se mueve solo a lo largo de su normal filtrada n_v (promedio de U de sus caras): X_v = V_v + h_v n_v.

    min_h  sum_f c_f sum_(arista ij de f) (U_f . (X_j - X_i))^2  +  (1 / ell^2) sum_v m_v px_v^2 h_v^2

      c_f = 2 a_f px_f^2 / sum |arista|^2_px: así el primer término es la integral de |grad h|^2 de la altura sobre
      el plano de la cara (exacto en un triángulo equilátero), en px; el segundo ancla cada vértice con un Poisson
      apantallado de longitud ell px (m_v = un tercio del área de sus caras). Los bultos más chicos que ell siguen a
      las normales; la forma más grande que ell se queda donde la dejó el estéreo.
    Sustituye a las iteraciones locales de Sun et al. 2007, que con sigma de 8-16 px no convergían en 60 vueltas. El
    movimiento solo a lo largo de la normal evita que las astillas se doblen: con las tres coordenadas libres, un
    triángulo plegado (normal -U) cuesta lo mismo que uno bien orientado y se daban vuelta >5 % de las caras.
    """
    nv = len(V)
    Ft = torch.from_numpy(F.astype(np.int64)).to(DEV)
    Uf = torch.from_numpy(U).to(DEV)
    af = torch.from_numpy(area_px).to(DEV)
    nvx = torch.zeros(nv, 3, dtype=torch.float64, device=DEV)
    for q in range(3):
        nvx.index_add_(0, Ft[:, q], Uf * af[:, None])
    nvx /= torch.clamp(torch.linalg.norm(nvx, dim=1, keepdim=True), min=1e-30)
    i = torch.cat([Ft[:, 0], Ft[:, 1], Ft[:, 2]])
    j = torch.cat([Ft[:, 1], Ft[:, 2], Ft[:, 0]])
    Vt = torch.from_numpy(V).to(DEV)
    Ut = Uf.repeat(3, 1)
    d0 = Vt[j] - Vt[i]
    pf = torch.from_numpy(pxf).to(DEV)
    lon2 = (d0 * d0).sum(1).reshape(3, -1).sum(0) * pf * pf
    c = (2 * af * pf * pf / torch.clamp(lon2, min=1e-30)).repeat(3)
    m = torch.zeros(nv, dtype=torch.float64, device=DEV).index_add_(0, Ft.reshape(-1), (af / 3).repeat_interleave(3))
    eps = m * torch.from_numpy(pxv).to(DEV) ** 2 / ell ** 2
    ai = (Ut * nvx[i]).sum(1)  # U_f . n_i
    aj = (Ut * nvx[j]).sum(1)
    s0 = c * (Ut * d0).sum(1)
    del d0, Vt, pf, lon2, m, Uf, Ut

    def A(h):
        sv = c * (aj * h[j] - ai * h[i])
        return torch.zeros_like(h).index_add_(0, j, sv * aj).index_add_(0, i, -sv * ai) + eps * h
    b = torch.zeros(nv, dtype=torch.float64, device=DEV).index_add_(0, j, -s0 * aj).index_add_(0, i, s0 * ai)
    dg = torch.zeros(nv, dtype=torch.float64, device=DEV).index_add_(0, j, c * aj * aj).index_add_(0, i, c * ai * ai)
    dg += eps
    # vértices sin caras (sueltos tras la limpieza): fila vacía; se quedan en su sitio
    suelto = dg <= 0
    dg[suelto] = 1.0
    b[suelto] = 0.0
    x = torch.zeros(nv, dtype=torch.float64, device=DEV)
    r = b.clone()
    z = r / dg
    p = z.clone()
    rz = (r * z).sum()
    n0 = float(torch.sqrt((b * b).sum()))
    for k in range(maxit):
        rel = float(torch.sqrt((r * r).sum())) / n0
        if k % 100 == 0:
            log(f"  vertices: it {k}, residuo relativo {rel:.2e}")
        if rel < tol or rel != rel:
            break
        Ap = A(p)
        al = rz / (p * Ap).sum()
        x += al * p
        r -= al * Ap
        z = r / dg
        rzn = (r * z).sum()
        p = z + rzn / rz * p
        rz = rzn
    return V + (x[:, None] * nvx).cpu().numpy(), k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--malla", required=True)
    ap.add_argument("--solve", required=True, help="carpeta con camara.json")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--sigma", type=float, help="px; por defecto se infiere")
    ap.add_argument("--kappa", type=float, help="px^-1; por defecto se infiere")
    ap.add_argument("--l-vert", type=float, default=L_VERT, help="ancla de los vértices, en sigmas (pruebas)")
    ap.add_argument("--solo-ruido", action="store_true", help="medir el ruido, inferir sigma y salir")
    ap.add_argument("--dispositivo", default="cpu", choices=["cpu", "cuda"],
                    help="dónde corren los gradientes conjugados (torch); cuda con ~4 GB libres")
    a = ap.parse_args()
    global DEV
    DEV = torch.device(a.dispositivo)
    t0 = time.time()
    tiempos = {}

    V, F = malla_ply.leer(a.malla)
    V = malla_ply.xyz(V).astype(np.float64)
    nf, nv = len(F), len(V)
    cams = Camaras(os.path.join(a.solve, "camara.json"))
    C = np.array([m[:3, 3] for m in cams.M])
    f = float(cams.f)
    nb, ar = vecinos(F, nv)
    N, area_w = normales(V, F)
    cen = V[F].mean(1)
    z = np.empty(nf)
    kc = np.empty(nf, np.int64)
    for s in range(0, nf, 400000):
        dd = np.linalg.norm(cen[s:s + 400000, None] - C[None], axis=2)
        kc[s:s + 400000] = dd.argmin(1)
        z[s:s + 400000] = dd.min(1)
    px = f / z  # px por unidad del mundo, de frente
    rayo = (cen - C[kc]) / z[:, None]
    # Métrica de pantalla: un tramo del mundo mide en px lo que mide su parte perpendicular al rayo de la cámara más
    # cercana. El estéreo deja el ruido con un tamaño fijo en px de las imágenes (ventana de patch_match); en una
    # fachada vista a ras los bultos son más largos en el mundo a lo largo del escorzo, en px de pantalla no.
    val = nb[:nf] < nf
    pxp = np.append(px, 1.0)
    rayop = np.vstack([rayo, np.zeros((1, 3))])
    cenp = np.vstack([cen, np.zeros((1, 3))])
    rm = rayo[:, None] + rayop[nb[:nf]]
    rm /= np.maximum(np.linalg.norm(rm, axis=2, keepdims=True), 1e-30)
    pm = 0.5 * (px[:, None] + pxp[nb[:nf]])

    def largo_px(D):
        return np.linalg.norm(D - (D * rm).sum(2, keepdims=True) * rm, axis=2) * pm
    d = np.where(val, np.maximum(largo_px(cenp[nb[:nf]] - cen[:, None]), 1e-6), 1.0)
    lado = largo_px(V[ar[:nf, :, 0]] - V[ar[:nf, :, 1]])
    del rm, pm, rayop, cenp
    cosv = np.maximum(np.abs((N * rayo).sum(1)), COS_MIN)
    # Poisson deja astillas (1 % de caras con aristas 46 veces desiguales, áreas de 1e-5 px^2) que vuelven el sistema
    # mal condicionado (cientos de iteraciones de CG por solución). Se acotan contra la mediana de la propia malla:
    # peso dual <= W_MAX (un triángulo equilátero da ~0,58) y área >= AREA_MIN * mediana.
    W = np.where(val, np.minimum(lado / d, W_MAX), 0.0)
    area = area_w * px * px * cosv  # área en pantalla
    area = np.maximum(area, AREA_MIN * np.median(area))
    S = Sistema(nb, area, W, d)
    uno = np.ones_like(W)
    tiempos["preparar"] = round(time.time() - t0, 1)
    log(f"malla {nv} vertices {nf} caras; arista px mediana {np.median(lado[val]):.2f}; {tiempos['preparar']}s")

    # sigma: tamaño del ruido medido en la propia malla
    t1 = time.time()
    x, k = S.resolver(S_REF * S_REF, uno, N, N.copy())
    # residuo tangente: N - u_ref deja una parte fija a lo largo de la normal (1 - cos del ruido) que no es ruido y
    # sube toda la autocorrelación; se quita proyectando N sobre el plano de u_ref
    u_ref = unit(x)
    r0, l_e, perfil, ks = medir_ruido(cams, cen, N - (N * u_ref).sum(1, keepdims=True) * u_ref)
    sigma_r, piso, var_curva = sigma_de_ruido(perfil)
    sigma = a.sigma or sigma_r
    tiempos["ruido"] = round(time.time() - t1, 1)
    log(f"ruido: residuo contra S_REF={S_REF:.0f} px ({k} it CG); autocorrelacion 1/e a {l_e} px, cero a {r0:.2f} px, piso {piso:.3f}"
        f" -> sigma {sigma:.2f} px ({tiempos['ruido']}s)")
    log("  varianza que deja pasar: " + " ".join(f"{k:g}:{v:.3f}" for k, v in var_curva.items() if k in (2, 4, 8, 12, 16, 24, 32)))
    log("  perfil cada 2 px: " + " ".join(f"{q:.3f}" for q in perfil[:41:2]))
    if a.solo_ruido:
        return

    # kappa: escala robusta del giro por px del suavizado sin bordes a sigma
    t1 = time.time()
    x, _ = S.resolver(sigma * sigma, uno, N, x)
    u = unit(x)
    gr = S.gradiente(u)[val]
    kappa = a.kappa or float(K_MAD * 1.4826 * np.median(gr))
    log(f"kappa = {kappa:.4f} 1/px (mediana del giro {np.median(gr):.4f}, p95 {np.percentile(gr, 95):.4f})")

    # rolling guidance: pesos de borde sobre el resultado anterior
    g_prev, hist_g = None, []
    for it in range(MAX_BORDES):
        g = np.exp(-0.5 * (S.gradiente(u) / kappa) ** 2)
        x, k = S.resolver(sigma * sigma, g, N, x)
        u = unit(x)
        cambio = float(np.median(np.abs(g - g_prev)[val])) if g_prev is not None else 1.0
        corte = float((g[val] < 0.5).mean())
        hist_g.append(dict(it=it + 1, cg=k, cambio_g=round(cambio, 4), aristas_cortadas=round(corte, 4)))
        log(f"  bordes {it + 1}: {k} it CG, cambio de g {cambio:.4f}, aristas con g<0,5 {100 * corte:.2f} %")
        g_prev = g
        if cambio < TOL_BORDES:
            break
    tiempos["normales"] = round(time.time() - t1, 1)
    giro = angulo(u, N)

    t1 = time.time()
    zv = np.empty(nv)
    for s in range(0, nv, 400000):
        zv[s:s + 400000] = np.linalg.norm(V[s:s + 400000, None] - C[None], axis=2).min(1)
    V2, it_v = mover_vertices(V, F, u, area_w * px * px, px, f / zv, a.l_vert * sigma, TOL_VERT)
    tiempos["vertices"] = round(time.time() - t1, 1)
    log(f"vertices: {it_v} it CG ({tiempos['vertices']}s)")
    N2, _ = normales(V2, F)
    mov = np.linalg.norm(V2 - V, axis=1)
    mov_px = mov * f / zv
    malla_ply.escribir(a.salida, V2, F)
    tiempos["total"] = round(time.time() - t0, 1)

    pc = [50, 90, 95, 99]
    info = dict(malla=a.malla, solve=a.solve, vertices=nv, triangulos=nf, focal_px=f,
                ruido=dict(camaras=ks, r0_px=round(r0, 2), l_1e_px=l_e, piso=round(piso, 4),
                           autocorrelacion=[round(float(q), 4) for q in perfil]),
                sigma_px=round(sigma, 3), sigma_inferido=a.sigma is None, kappa_por_px=round(kappa, 5),
                kappa_inferido=a.kappa is None,
                constantes=dict(S_REF=S_REF, VAR_RESTO=VAR_RESTO, CAMARAS_RUIDO=CAMARAS_RUIDO, COS_MIN=COS_MIN,
                                K_MAD=K_MAD, TOL_BORDES=TOL_BORDES, L_VERT=a.l_vert, TOL_VERT=TOL_VERT, W_MAX=W_MAX,
                                AREA_MIN=AREA_MIN),
                bordes=hist_g, iteraciones_vertices=it_v, percentiles=pc,
                giro_normal_grados=np.percentile(giro, pc).round(2).tolist(),
                normal_final_vs_filtrada_grados=np.percentile(angulo(N2, u), pc).round(2).tolist(),
                movimiento_vertices_px=np.percentile(mov_px, pc).round(3).tolist(),
                movimiento_vertices_rel_z=np.percentile(mov / zv, pc).round(5).tolist(),
                dispositivo=a.dispositivo, segundos=tiempos)
    with open(a.salida + ".json", "w", encoding="utf-8") as fh:
        json.dump(info, fh, indent=1)
    log(json.dumps(info))


main()
