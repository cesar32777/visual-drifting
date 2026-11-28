"""Focal del clip a partir de los puntos de fuga, y cizalla de un solve de pase_uv.py (ADR 0008).

1. En N cuadros repartidos en el clip, segmentos con LSD. Por fachada (caja en píxeles), el punto de fuga de las
   verticales (segmentos a menos de 25° de la vertical) y el de las horizontales (el resto), por RANSAC sobre las
   rectas y ajuste final por mínimos cuadrados homogéneos (admite puntos en el infinito). Con el punto principal
   en el centro, f = sqrt(-(v1 - p)·(v2 - p)). Si queda un tercer punto de fuga entre los segmentos que no son de
   los dos primeros, se compara con la dirección v1 × v2 que predice la focal.
2. Con --camara <camara.json>, la cizalla sobre el solve: cada segmento se lleva al plano resuelto de su fachada
   (dirección 3D = n × normal del plano que forman el centro óptico y el segmento) y se mide el ángulo entre la
   dirección mediana de las verticales y la de las horizontales. Cizalla = 90° − ese ángulo.

    D:/drifting-video/sam2/.venv/Scripts/python.exe focal_fuga.py --clip <mp4> [--cuadros 240 --n 10]
        [--fachada nombre x0 y0 x1 y1 ...] [--camara <dir>/camara.json] [--png <dir>] [--json <salida.json>]
"""
import argparse
import json
import os

import cv2
import numpy as np

S = 1000.0  # escala de normalización de las coordenadas


def segmentos(gris, largo_min):
    lsd = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
    segs = lsd.detect(gris)[0]
    if segs is None:
        return np.zeros((0, 4))
    segs = segs.reshape(-1, 4).astype(np.float64)
    largo = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    return segs[largo >= largo_min]


def rectas(segs, p):
    q1 = np.c_[(segs[:, :2] - p) / S, np.ones(len(segs))]
    q2 = np.c_[(segs[:, 2:] - p) / S, np.ones(len(segs))]
    l = np.cross(q1, q2)
    return l / np.linalg.norm(l[:, :2], axis=1, keepdims=True)


def angulo_a_fuga(segs, v, p):
    """Ángulo (grados) entre cada segmento y la recta de su punto medio al punto de fuga v (homogéneo, normalizado)."""
    m = ((segs[:, :2] + segs[:, 2:]) / 2 - p) / S
    d = segs[:, 2:] - segs[:, :2]
    hacia = v[:2][None, :] - m * v[2]
    c = np.abs((d * hacia).sum(1)) / (np.linalg.norm(d, axis=1) * np.linalg.norm(hacia, axis=1) + 1e-12)
    return np.degrees(np.arccos(np.clip(c, 0, 1)))


def fuga(segs, p, tol=1.5, iters=3000, rng=None):
    """Punto de fuga por RANSAC (puntaje = largo de los inliers) y ajuste homogéneo. Devuelve (v, mascara)."""
    if len(segs) < 4:
        return None, None
    rng = rng or np.random.default_rng(0)
    l = rectas(segs, p)
    largo = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    mejor, mejor_s = None, -1
    for _ in range(iters):
        i, j = rng.choice(len(segs), 2, replace=False)
        v = np.cross(l[i], l[j])
        if np.linalg.norm(v) < 1e-12:
            continue
        inl = angulo_a_fuga(segs, v, p) < tol
        s = largo[inl].sum()
        if s > mejor_s:
            mejor, mejor_s = inl, s
    for _ in range(3):
        if mejor.sum() < 3:
            return None, None
        A = (l[mejor] * largo[mejor, None]).T @ l[mejor]
        v = np.linalg.eigh(A)[1][:, 0]
        mejor = angulo_a_fuga(segs, v, p) < tol
    return v, mejor


def focal(v1, v2):
    """f en px con el punto principal en el origen de las coordenadas normalizadas; nan si no hay solución real."""
    if abs(v1[2]) < 1e-12 or abs(v2[2]) < 1e-12:
        return np.nan
    f2 = -(v1[:2] @ v2[:2]) / (v1[2] * v2[2])
    return S * np.sqrt(f2) if f2 > 0 else np.nan


def a_pixeles(v, p):
    return (v[:2] / v[2]) * S + p if abs(v[2]) > 1e-12 else np.array([np.inf, np.inf])


def en_caja(segs, caja):
    x0, y0, x1, y1 = caja
    m = (segs[:, :2] + segs[:, 2:]) / 2
    return (m[:, 0] >= x0) & (m[:, 0] <= x1) & (m[:, 1] >= y0) & (m[:, 1] <= y1)


def es_vertical(segs, grados=25):
    d = segs[:, 2:] - segs[:, :2]
    return np.degrees(np.arctan2(np.abs(d[:, 0]), np.abs(d[:, 1]))) < grados


# ---------- cizalla sobre el solve ----------

def rayo_cam(xy, fpx, pp):
    """Dirección en coordenadas de cámara de Blender (x derecha, y arriba, mira a -z) del píxel xy (y hacia abajo)."""
    return np.c_[xy[:, 0] - pp[0], -(xy[:, 1] - pp[1]), -np.full(len(xy), fpx)]


def direcciones_en_plano(segs, R, n, fpx, pp):
    """Dirección 3D (mundo) de cada segmento sobre el plano de normal n: n × normal del plano centro-segmento."""
    a = rayo_cam(segs[:, :2], fpx, pp) @ R.T
    b = rayo_cam(segs[:, 2:], fpx, pp) @ R.T
    m = np.cross(a, b)
    d = np.cross(n[None, :], m)
    return d / np.linalg.norm(d, axis=1, keepdims=True)


def direccion_mediana(d, peso):
    """Eje principal (sin signo) ponderado de un conjunto de direcciones."""
    A = (d * peso[:, None]).T @ d
    return np.linalg.eigh(A)[1][:, -1]


def plano_ransac(pts, tol, iters=2000, rng=None):
    """Plano por RANSAC (tolerancia absoluta en unidades de la escena) y ajuste final por SVD con los inliers."""
    rng = rng or np.random.default_rng(0)
    mejor = None
    for _ in range(iters):
        a_, b_, c_ = pts[rng.choice(len(pts), 3, replace=False)]
        n = np.cross(b_ - a_, c_ - a_)
        if np.linalg.norm(n) < 1e-12:
            continue
        n /= np.linalg.norm(n)
        inl = np.abs((pts - a_) @ n) < tol
        if mejor is None or inl.sum() > mejor.sum():
            mejor = inl
    c = pts[mejor].mean(0)
    n = np.linalg.svd(pts[mejor] - c)[2][-1]
    return n, c, mejor


def angulo(a, b):
    return np.degrees(np.arccos(np.clip(abs(a @ b) / np.linalg.norm(a) / np.linalg.norm(b), 0, 1)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--cuadros", type=int, default=240, help="se reparten los N cuadros en [0, cuadros)")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--largo-min", type=float, default=30)
    ap.add_argument("--tol", type=float, default=1.5, help="grados entre segmento y recta al punto de fuga")
    ap.add_argument("--fachada", nargs=5, action="append", metavar=("NOMBRE", "X0", "Y0", "X1", "Y1"),
                    help="caja en píxeles; por defecto las de la calle")
    ap.add_argument("--camara", help="camara.json de pase_uv.py para medir la cizalla del solve")
    ap.add_argument("--bundles", help="lista JSON de puntos 3D del solve; con ella cada fachada usa un plano propio "
                                      "ajustado a los puntos que caen en su caja, en vez de los planos de camara.json")
    ap.add_argument("--png",help="carpeta para dibujar los segmentos de cada punto de fuga")
    ap.add_argument("--json", help="guarda los resultados por cuadro")
    a = ap.parse_args()
    fachadas = [(f[0], tuple(map(float, f[1:]))) for f in a.fachada] if a.fachada else \
        [("izq", (0, 0, 430, 540)), ("der", (720, 0, 1280, 520))]

    cap = cv2.VideoCapture(a.clip)
    W, H = int(cap.get(3)), int(cap.get(4))
    p = np.array([W / 2, H / 2])
    indices = [int(round(i * a.cuadros / a.n)) for i in range(a.n)]
    cam = None
    if a.camara:
        cam = json.load(open(a.camara, encoding="utf-8"))
        fpx = cam["camara"]["focal_px"]
        pp = np.array(cam["camara"]["principal_px"], float)
        # Blender guarda el punto principal con y desde abajo
        pp = np.array([pp[0], H - pp[1]])
        mats = [np.array(m) for m in cam["camara"]["matrices_por_cuadro"]]
        planos = cam["planos"]
        print(f"solve: focal {fpx:.1f} px, punto principal {pp.round(1).tolist()}, error {cam.get('solve_2', cam.get('solve_1'))['error_px']} px")
        normales = [np.array(pl["normal"]) for pl in planos]
        for i in range(len(planos)):
            for j in range(i + 1, len(planos)):
                print(f"paralelismo planos {i}-{j}: {angulo(normales[i], normales[j]):.2f} grados entre normales "
                      f"(inliers {planos[i]['inliers']}, {planos[j]['inliers']})")
        if a.bundles:
            # un plano propio por fachada: bundles cuya proyección en el cuadro 0 cae en la caja de la fachada
            pts = np.array(json.load(open(a.bundles)))
            R0, t0 = mats[0][:3, :3], mats[0][:3, 3]
            c = (pts - t0) @ R0
            delante = c[:, 2] < 0
            xy = np.c_[pp[0] + fpx * c[:, 0] / -c[:, 2], pp[1] - fpx * c[:, 1] / -c[:, 2]]
            planos = []
            for nombre, caja in fachadas:
                sel = delante & (xy[:, 0] >= caja[0]) & (xy[:, 0] <= caja[2]) & (xy[:, 1] >= caja[1]) & (xy[:, 1] <= caja[3])
                # tolerancia: 2 % de la distancia mediana a la cámara del cuadro 0
                tol = 0.02 * np.median(np.linalg.norm(c[sel], axis=1))
                n, cen, inl = plano_ransac(pts[sel], tol, rng=np.random.default_rng(1))
                planos.append(dict(normal=n.tolist(), centro=cen.tolist(), inliers=int(inl.sum()), nombre=nombre))
                print(f"plano propio {nombre}: {int(inl.sum())} inliers de {int(sel.sum())} bundles en la caja")
            print(f"paralelismo planos propios: {angulo(np.array(planos[0]['normal']), np.array(planos[1]['normal'])):.2f} grados")

    resultados = []
    rng = np.random.default_rng(0)
    print(f"{'cuadro':>6} {'fachada':>7} {'nV':>4} {'nH':>4} {'fV-H':>7} {'pitch':>6} {'horiz':>7}"
          + (f" {'plano':>5} {'cizalla':>8}" if cam else ""))
    for idx in indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, img = cap.read()
        if not ok:
            continue
        segs = segmentos(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), a.largo_min)
        vert = es_vertical(segs)
        fila = dict(cuadro=idx, fachadas={})
        # punto de fuga vertical de todo el cuadro, el de la calle con todos los no verticales
        vV_all, mV_all = fuga(segs[vert], p, a.tol, rng=rng)
        vH_all, mH_all = fuga(segs[~vert], p, a.tol, rng=rng)
        f_all = focal(vV_all, vH_all)
        # tercer punto de fuga entre los no verticales que no van a la calle
        resto = segs[~vert][~mH_all]
        v3, m3 = fuga(resto, p, a.tol, rng=rng)
        tercero = None
        if v3 is not None and np.isfinite(f_all):
            K = np.diag([1, 1, f_all / S])  # en coordenadas normalizadas: rayo = (x, y, f/S)
            r1, r2, r3 = (np.linalg.solve(K, v) for v in (vV_all, vH_all, v3))
            pred = np.cross(r1, r2)
            tercero = dict(segmentos=int(m3.sum()), largo=float(np.hypot(*(resto[m3, 2:] - resto[m3, :2]).T).sum()),
                           px=a_pixeles(v3, p).round(0).tolist(),
                           angulo_a_prediccion=round(angulo(r3, pred), 2),
                           f_con_V=round(float(focal(vV_all, v3)), 1), f_con_H=round(float(focal(vH_all, v3)), 1))
        fila["todo"] = dict(f=round(float(f_all), 1), V=a_pixeles(vV_all, p).round(1).tolist(),
                            H=a_pixeles(vH_all, p).round(1).tolist(), nV=int(mV_all.sum()), nH=int(mH_all.sum()),
                            tercero=tercero)
        print(f"{idx:>6} {'todo':>7} {int(mV_all.sum()):>4} {int(mH_all.sum()):>4} {f_all:>7.1f}   V={a_pixeles(vV_all, p).round(0)} "
              f"H={a_pixeles(vH_all, p).round(0)}" + (f"  3º: {tercero}" if tercero else ""))
        dib = img.copy() if a.png else None
        for nombre, caja in fachadas:
            dentro = en_caja(segs, caja)
            sV, sH = segs[dentro & vert], segs[dentro & ~vert]
            vV, mV = fuga(sV, p, a.tol, rng=rng)
            vH, mH = fuga(sH, p, a.tol, rng=rng)
            if vV is None or vH is None:
                print(f"{idx:>6} {nombre:>7} sin puntos de fuga")
                continue
            f = focal(vV, vH)
            # pitch con la focal estimada: ángulo del eje óptico con el plano horizontal (desde el punto de fuga vertical)
            rV = np.r_[vV[:2], vV[2] * (f / S if np.isfinite(f) else 1)]
            pitch = 90 - angulo(rV, np.array([0, 0, 1.0]))
            rH = np.r_[vH[:2], vH[2] * (f / S if np.isfinite(f) else 1)]
            horiz = 90 - angulo(rH, np.array([0, 1.0, 0]))  # inclinación del rayo de la calle respecto del eje óptico en y
            d = dict(nV=int(mV.sum()), nH=int(mH.sum()), f=round(float(f), 1),
                     V=a_pixeles(vV, p).round(1).tolist(), H=a_pixeles(vH, p).round(1).tolist())
            linea = f"{idx:>6} {nombre:>7} {int(mV.sum()):>4} {int(mH.sum()):>4} {f:>7.1f} {pitch:>6.1f} {horiz:>7.1f}"
            if cam:
                R = mats[min(idx, len(mats) - 1)][:3, :3]
                t = mats[min(idx, len(mats) - 1)][:3, 3]
                # la fachada es el plano cuyo centro cae dentro de su caja (o el más cercano a ella)
                mejor_k, mejor_dist = None, np.inf
                for k, pl in enumerate(planos):
                    c = R.T @ (np.array(pl["centro"]) - t)
                    if c[2] >= 0:
                        continue
                    xy = np.array([pp[0] + fpx * c[0] / -c[2], pp[1] - fpx * c[1] / -c[2]])
                    cx = np.clip(xy, [caja[0], caja[1]], [caja[2], caja[3]])
                    dist = np.linalg.norm(xy - cx)
                    if dist < mejor_dist:
                        mejor_k, mejor_dist = k, dist
                n = np.array(planos[mejor_k]["normal"])
                dV = direcciones_en_plano(sV[mV], R, n, fpx, pp)
                dH = direcciones_en_plano(sH[mH], R, n, fpx, pp)
                wV = np.hypot(*(sV[mV, 2:] - sV[mV, :2]).T)
                wH = np.hypot(*(sH[mH, 2:] - sH[mH, :2]).T)
                eV, eH = direccion_mediana(dV, wV), direccion_mediana(dH, wH)
                ciz = 90 - angulo(eV, eH)
                d.update(plano=mejor_k, cizalla=round(float(ciz), 2), vertical_3d=eV.round(4).tolist(),
                         horizontal_3d=eH.round(4).tolist())
                linea += f" {mejor_k:>5} {ciz:>8.2f}"
            print(linea)
            fila["fachadas"][nombre] = d
            if dib is not None:
                for s_ in sV[mV]:
                    cv2.line(dib, tuple(map(int, s_[:2])), tuple(map(int, s_[2:])), (0, 0, 255), 2)
                for s_ in sH[mH]:
                    cv2.line(dib, tuple(map(int, s_[:2])), tuple(map(int, s_[2:])), (0, 255, 0), 2)
        if dib is not None:
            for nombre, caja in fachadas:
                cv2.rectangle(dib, (int(caja[0]), int(caja[1])), (int(caja[2]), int(caja[3])), (255, 255, 0), 1)
            os.makedirs(a.png, exist_ok=True)
            cv2.imwrite(os.path.join(a.png, f"fuga_{idx:03d}.png"), dib)
        resultados.append(fila)

    print("\nresumen (mediana, cuartiles, n)")
    claves = [("todo", None)] + [(n_, n_) for n_, _ in fachadas]
    for nombre, fach in claves:
        fs = np.array([r["todo"]["f"] if fach is None else r["fachadas"].get(fach, {}).get("f", np.nan)
                       for r in resultados], float)
        fs = fs[np.isfinite(fs)]
        if len(fs):
            q1, med, q3 = np.percentile(fs, [25, 50, 75])
            print(f"focal {nombre:>5}: mediana {med:.1f} px, cuartiles {q1:.1f}-{q3:.1f}, min-max {fs.min():.1f}-{fs.max():.1f}, n {len(fs)}")
        if cam and fach:
            cz = np.array([r["fachadas"].get(fach, {}).get("cizalla", np.nan) for r in resultados], float)
            cz = cz[np.isfinite(cz)]
            if len(cz):
                print(f"cizalla {nombre:>5}: mediana {np.median(cz):.2f} grados, min-max {cz.min():.2f}-{cz.max():.2f}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(resultados, fh, indent=1)


if __name__ == "__main__":
    main()
