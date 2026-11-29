"""Extiende los planos de un pase UV más allá de la caja de sus inliers, con la profundidad del video (ADR 0008).

Post-proceso de los EXR de pase_uv.py (--superficie plano, varios planos). No vuelve a correr Blender:
  1. Por cada cuadro, lanza el rayo de cada píxel SIN plano en el pase contra cada plano de camara.json
     (misma cámara que Blender: focal, punto principal, matriz del cuadro) y se queda con el corte más cercano.
     Cada plano se alarga solo en su eje (u o v) más paralelo a la mirada de la cámara del cuadro 1 (la dirección
     de la calle: u en las fachadas, v en el piso); el otro eje queda en la caja del pase (cornisa, base).
  2. Profundidad: la de Video Depth Anything es relativa (disparidad). En cada cuadro se ajusta
     disp ≈ a / z + b con los píxeles que ya tienen plano (z = profundidad del plano a lo largo de la mirada),
     y un píxel nuevo entra si la profundidad del video, pasada a z, cae a menos de --tolerancia (relativa) de la
     del plano. Así quedan fuera el cielo (disparidad ~0), los árboles y la otra fachada (más cerca o más lejos).
  3. Limpieza: apertura de --apertura px y solo las manchas pegadas a la cobertura original de ese plano.
  4. Recorte (--recortar): el margen lejano de la caja (más allá del último inlier en ese eje) no tiene
     puntos que lo sostengan; ahí se quitan los píxeles donde el video ve más lejos que el plano (la pared ya
     terminó y detrás hay árboles o cielo). Los objetos más cerca que el plano (el farol) no se tocan.
El resto de los píxeles que ya tenían plano no cambia (mismos R, G, B, A); los nuevos llevan (u, v) en el mismo sistema
del plano (el origen sigue en la esquina de su caja, así que pueden salir negativos).

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/tracking/extender_planos.py \
        --pase <salida de pase_uv> --profundidad <item>/depth_vitb/exr --salida <carpeta nueva>

Salida: <salida>/uv/frame_XXXXX.exr y <salida>/camara.json (copia con "extender" agregado).
"""

import argparse
import json
import os
import time

import cv2
import numpy as np
import OpenEXR
import Imath

FLOAT = Imath.PixelType(Imath.PixelType.FLOAT)


def args():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pase", required=True, help="carpeta de pase_uv.py (camara.json y uv/)")
    ap.add_argument("--profundidad", required=True, help="carpeta con los EXR de profundidad (canal Z) del video")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--tolerancia", type=float, default=0.0,
                    help="extensión: diferencia relativa máxima de profundidad; 0 = no extiende, solo recorta "
                         "(2026-11-28, calle: con 0,05 a 0,15 la fachada izquierda se pasa al edificio vecino, retranqueado "
                         "~1 m, que la profundidad del video no distingue, y el lienzo empeora)")
    ap.add_argument("--distancia-max", type=float, default=8.0, help="corte del rayo, en distancias medianas d")
    ap.add_argument("--apertura", type=int, default=5, help="lado de la apertura morfológica (px); 0 = sin")
    ap.add_argument("--ajuste", choices=["plano", "global"], default="plano",
                    help="profundidad del video a z: un ajuste por plano (default) o uno para todo el cuadro")
    ap.add_argument("--recortar", type=float, default=0.25,
                    help="en el margen del recorte (fuera del rango de los inliers), quita los píxeles donde el video "
                         "ve más de este tanto más lejos que el plano (pared que ya terminó); 0 = no quita nada")
    ap.add_argument("--cuadros", type=int, default=0, help="0 = todos los EXR del pase")
    return ap.parse_args()


def leer_rgba(ruta):
    f = OpenEXR.InputFile(ruta)
    hd = f.header()
    dw = hd["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    canales = [np.frombuffer(c, np.float32).reshape(h, w).copy() for c in f.channels("RGBA", FLOAT)]
    f.close()
    return canales, hd


def escribir_rgba(ruta, canales, hd):
    hd = dict(hd)
    hd["channels"] = {c: Imath.Channel(FLOAT) for c in "RGBA"}
    o = OpenEXR.OutputFile(ruta, hd)
    o.writePixels({c: np.ascontiguousarray(x, np.float32).tobytes() for c, x in zip("RGBA", canales)})
    o.close()


def leer_z(ruta):
    f = OpenEXR.InputFile(ruta)
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    z = np.frombuffer(f.channel("Z", FLOAT), np.float32).reshape(h, w).astype(np.float64)
    f.close()
    return z


def rayos(w, h, focal, pp):
    """Direcciones en coordenadas de cámara (Blender: mira a -Z, Y arriba) de los centros de los píxeles."""
    cx, cy = pp[0], h - pp[1]
    x, y = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    return np.dstack([(x - cx) / focal, (cy - y) / focal, -np.ones_like(x)])


def ajustar(x, y):
    """disp ≈ a · x + b (x = 1 / z) por mínimos cuadrados recortados (3 vueltas, se queda con el 80 % mejor)."""
    sel = np.ones(len(x), bool)
    for _ in range(3):
        coef = np.linalg.lstsq(np.c_[x[sel], np.ones(sel.sum())], y[sel], rcond=None)[0]
        res = np.abs(y - (coef[0] * x + coef[1]))
        sel = res <= np.percentile(res, 80)
    return float(coef[0]), float(coef[1])


def main():
    a = args()
    info = json.load(open(os.path.join(a.pase, "camara.json"), encoding="utf-8"))
    w, h = info["tamano"]
    cam = info["camara"]
    mats = np.array(cam["matrices_por_cuadro"])
    d = info["plano"]["distancia_mediana"]
    planos = info["planos"]
    r_cam = rayos(w, h, cam["focal_px"], cam["principal_px"]).reshape(-1, 3)

    # eje que se alarga: el más paralelo a la mirada del cuadro 1
    mira = -mats[0][:3, 2]
    P = []
    for pl in planos:
        c, n = np.array(pl["centro"]), np.array(pl["normal"])
        ux, vy = np.array(pl["eje_u"]), np.array(pl["eje_v"])
        u0, u1, v0, v1 = pl["extension_uv"]
        eje = 0 if abs(ux @ mira) >= abs(vy @ mira) else 1
        # rango de los inliers en ese eje: el recorte sin sus márgenes (el de arriba es --margen-arriba)
        rango = None
        if pl.get("recorte_uv") is not None:
            r0, r1, r2, r3 = pl["recorte_uv"]
            m = info.get("margen_recorte", 0.2)
            ma = info.get("margen_arriba", m)
            if eje == 0:
                du = (r1 - r0) / (1 + 2 * m)
                rango = (r0 + m * du, r1 - m * du)
            else:
                dv = (r3 - r2) / (1 + m + ma)
                rango = (r2 + m * dv, r3 - ma * dv)
        lejos = ((ux if eje == 0 else vy) @ mira) > 0  # el lado lejano del eje es el de coordenada mayor
        P.append(dict(c=c, n=n, ux=ux, vy=vy, caja=(u0, u1, v0, v1), eje=eje, rango=rango, lejos=lejos))
    os.makedirs(os.path.join(a.salida, "uv"), exist_ok=True)
    n_cuadros = a.cuadros or len(mats)
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (a.apertura, a.apertura)) if a.apertura > 0 else None
    por_cuadro, t0 = [], time.time()
    for t in range(n_cuadros):
        (R, G, B, A), hd = leer_rgba(os.path.join(a.pase, "uv", f"frame_{t:05d}.exr"))
        cub = A > 0.999
        idx = np.where(cub, np.rint(B), -1).astype(np.int16)
        M = mats[t]
        o, Rw = M[:3, 3], M[:3, :3]
        dirs = r_cam @ Rw.T  # mundo, sin normalizar (z de cámara = -1 → t del rayo = profundidad a lo largo de la mirada)
        zbest = np.full(h * w, np.inf)
        kbest = np.full(h * w, -1, np.int16)
        ubest, vbest = np.zeros(h * w), np.zeros(h * w)
        zplano = np.full(h * w, np.nan)  # profundidad del plano asignado en los píxeles que ya tienen plano
        err_uv = []
        en_margen = np.zeros(h * w, bool)  # píxeles con plano fuera del rango de sus inliers (la zona del margen)
        for k, p in enumerate(P):
            den = dirs @ p["n"]
            with np.errstate(divide="ignore", invalid="ignore"):
                tt = ((p["c"] - o) @ p["n"]) / den
            ok = np.isfinite(tt) & (tt > 0) & (tt * np.linalg.norm(dirs, axis=1) < a.distancia_max * d)
            X = o + tt[:, None] * dirs
            u, v = (X - p["c"]) @ p["ux"], (X - p["c"]) @ p["vy"]
            u0, u1, v0, v1 = p["caja"]
            dentro = (v >= v0) & (v <= v1) if p["eje"] == 0 else (u >= u0) & (u <= u1)
            ok &= dentro
            mk = (idx.ravel() == k)
            zplano[mk] = tt[mk]
            if p["rango"] is not None:
                q = u if p["eje"] == 0 else v
                en_margen |= mk & ((q > p["rango"][1]) if p["lejos"] else (q < p["rango"][0]))
            # comprobación: el (u, v) analítico contra el de Blender donde ya hay plano
            if mk.any():
                err_uv.append(float(np.median(np.hypot(u[mk] - u0 - R.ravel()[mk], v[mk] - v0 - G.ravel()[mk]))))
            mejor = ok & (tt < zbest)
            zbest[mejor], kbest[mejor] = tt[mejor], k
            ubest[mejor], vbest[mejor] = u[mejor] - u0, v[mejor] - v0
        # disparidad del video contra 1 / z de los planos, en los píxeles que ya tienen plano: un ajuste global y,
        # con --ajuste plano, uno por plano con sus propios píxeles (la disparidad del video se curva con la distancia)
        disp = leer_z(os.path.join(a.profundidad, f"frame_{t:05d}.exr")).ravel()
        base = cub.ravel() & np.isfinite(zplano)
        ajustes = {-1: ajustar(1.0 / zplano[base], disp[base])}
        if a.ajuste == "plano":
            for k in range(len(P)):
                mk = base & (idx.ravel() == k)
                if mk.sum() >= 2000:
                    ajustes[k] = ajustar(1.0 / zplano[mk], disp[mk])
        nuevo = (~cub.ravel()) & (kbest >= 0)
        z_video = np.full(h * w, np.nan)
        rel_base = []
        for k in range(len(P)):
            ga, gb = ajustes.get(k, ajustes[-1])
            mk = kbest == k
            with np.errstate(divide="ignore", invalid="ignore"):
                z_video[mk] = ga / (disp[mk] - gb)
                mb = base & (idx.ravel() == k)
                rel_base.append(round(float(np.nanmedian(np.abs(ga / (disp[mb] - gb) - zplano[mb]) / zplano[mb])), 4)
                                if mb.any() else None)
        # z_video vale para el plano de kbest en los nuevos y para el de idx en los que ya tienen plano (el ajuste es
        # el mismo cuando coinciden; si no, gana el último plano, que es el de idx salvo cruces raros)
        for k in range(len(P)):
            ga, gb = ajustes.get(k, ajustes[-1])
            mk = idx.ravel() == k
            with np.errstate(divide="ignore", invalid="ignore"):
                z_video[mk] = ga / (disp[mk] - gb)
            mk = nuevo & (kbest == k)
            with np.errstate(divide="ignore", invalid="ignore"):
                z_video[mk] = ga / (disp[mk] - gb)
        # recorte: en el margen lejano, fuera quedan los píxeles donde el video ve más lejos que el plano
        quitar = np.zeros((h, w), bool)
        if a.recortar > 0:
            with np.errstate(invalid="ignore"):
                lejos = en_margen & ((z_video > (1 + a.recortar) * zplano) | ~(z_video > 0))
            quitar = lejos.reshape(h, w)
            if ker is not None:
                quitar = cv2.morphologyEx(quitar.astype(np.uint8), cv2.MORPH_OPEN, ker) > 0
        acepta = nuevo & (a.tolerancia > 0) & np.isfinite(z_video) & (z_video > 0) & (np.abs(z_video - zbest) <= a.tolerancia * zbest)
        acepta = acepta.reshape(h, w)
        kb = kbest.reshape(h, w)
        final = np.zeros((h, w), bool)
        for k in range(len(P)):
            mk = acepta & (kb == k)
            if ker is not None:
                mk = cv2.morphologyEx(mk.astype(np.uint8), cv2.MORPH_OPEN, ker) > 0
            # solo manchas que tocan la cobertura original del plano
            orig = (idx == k)
            nl, lab = cv2.connectedComponents((mk | orig).astype(np.uint8), connectivity=8)
            buenas = np.unique(lab[orig])
            mk &= np.isin(lab, buenas[buenas > 0])
            final |= mk
        R2, G2, B2, A2 = R.copy(), G.copy(), B.copy(), A.copy()
        R2[quitar], G2[quitar], B2[quitar], A2[quitar] = 0.0, 0.0, 0.0, 0.0  # como el fondo del render
        R2[final] = ubest.reshape(h, w)[final]
        G2[final] = vbest.reshape(h, w)[final]
        B2[final] = kb[final]
        A2[final] = 1.0
        escribir_rgba(os.path.join(a.salida, "uv", f"frame_{t:05d}.exr"), (R2, G2, B2, A2), hd)
        fila = dict(t=t, ajustes={k: [round(float(x), 4) for x in v] for k, v in ajustes.items()},
                    rel_base_mediana=rel_base,
                    err_uv_mediano=[round(e, 6) for e in err_uv],
                    candidatos=int(nuevo.sum()), aceptados=int(final.sum()),
                    por_plano=[int((final & (kb == k)).sum()) for k in range(len(P))],
                    quitados=[int((quitar & (idx == k)).sum()) for k in range(len(P))])
        por_cuadro.append(fila)
        if t % 20 == 0 or t == n_cuadros - 1:
            print(fila, f"{time.time() - t0:.1f}s", flush=True)
    info["extender"] = dict(pase=a.pase, profundidad=a.profundidad, tolerancia=a.tolerancia, ajuste=a.ajuste, recortar=a.recortar,
                            distancia_max=a.distancia_max, apertura=a.apertura,
                            ejes=["u" if p["eje"] == 0 else "v" for p in P],
                            aceptados_medio=round(float(np.mean([f["aceptados"] for f in por_cuadro])), 1),
                            err_uv_max=max(max(f["err_uv_mediano"] or [0]) for f in por_cuadro))
    with open(os.path.join(a.salida, "camara.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, indent=1, ensure_ascii=False)
    print("listo", info["extender"], flush=True)


if __name__ == "__main__":
    main()
