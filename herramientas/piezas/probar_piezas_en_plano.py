"""Prototipo del ADR 0007: mapa de piezas en la vista de frente del plano, llevado a cada cuadro.

Sustituye el pase UV de Blender por una homografía por cuadro (OpenCV, SIFT + RANSAC), válida
solo para una pared plana. Pasos:
  1. Homografía de cada cuadro al cuadro 0 (directa si hay coincidencias; si no, encadenada).
  2. Rectificación -> vista de frente: con --focal F, normal de la pared desde las homografías
     (focal supuesta; --solo-lienzo para comparar focales); o con --quad, 4 puntos del cuadro 0
     que forman un rectángulo en la pared. Sin ninguno, guarda el cuadro 0 con una rejilla y sale.
  3. Lienzo del plano: cada píxel se toma del cuadro que lo ve con más resolución.
  4. SAM 2.1 (generador de fotos) una vez sobre el lienzo, por mosaicos, con el mismo filtro
     de piezas de probar_mapa_piezas.py.
  5. Ids a cada cuadro con la homografía inversa (vecino más cercano). Se mide tiempo y deriva.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/piezas/probar_piezas_en_plano.py \
        --clip D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/clips/pexels-9345856-ladrillo/source.mp4 \
        --salida D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/resultados_plano --focal 930

--quad: esquinas en orden arriba-izq, arriba-der, abajo-der, abajo-izq de un rectángulo de la pared.
"""

import argparse
import json
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import probar_mapa_piezas as pm  # noqa: E402


def leer_cuadros(clip, n, lado):
    cap = cv2.VideoCapture(clip)
    out = []
    for _ in range(n):
        ok, fr = cap.read()
        if not ok:
            break
        out.append(cv2.cvtColor(pm.redimensionar(fr, lado), cv2.COLOR_BGR2RGB))
    cap.release()
    return out


# ---------------------------------------------------------------- 1. homografías

def homografias(cuadros, min_inliers=150):
    """H[t] lleva píxeles del cuadro t al cuadro 0."""
    sift = cv2.SIFT_create(nfeatures=4000)
    bf = cv2.BFMatcher(cv2.NORM_L2)
    kd = [sift.detectAndCompute(cv2.cvtColor(c, cv2.COLOR_RGB2GRAY), None) for c in cuadros]

    def emparejar(a, b):
        (ka, da), (kb, db) = kd[a], kd[b]
        pares = [m for m, n2 in bf.knnMatch(da, db, k=2) if m.distance < 0.75 * n2.distance]
        if len(pares) < 8:
            return None, 0, None
        pa = np.float32([ka[m.queryIdx].pt for m in pares])
        pb = np.float32([kb[m.trainIdx].pt for m in pares])
        H, inl = cv2.findHomography(pa, pb, cv2.RANSAC, 2.0)
        if H is None:
            return None, 0, None
        inl = inl.ravel().astype(bool)
        err = np.linalg.norm(cv2.perspectiveTransform(pa[inl][None], H)[0] - pb[inl], axis=1)
        return H, int(inl.sum()), float(np.median(err))

    H = [np.eye(3)]
    info = [dict(t=0, modo="ref", inliers=0, err_px=0.0)]
    for t in range(1, len(cuadros)):
        Hd, nd, ed = emparejar(t, 0)
        Hc, nc, ec = emparejar(t, t - 1)
        encadenada = H[t - 1] @ Hc if Hc is not None else None
        if Hd is not None and nd >= min_inliers:
            H.append(Hd / Hd[2, 2]); modo, n_i, e = "directa", nd, ed
        else:
            H.append(encadenada / encadenada[2, 2]); modo, n_i, e = "encadenada", nc, ec
        # deriva: diferencia entre directa y encadenada en las esquinas del cuadro (si hay ambas)
        deriva = None
        if Hd is not None and encadenada is not None:
            h, w = cuadros[0].shape[:2]
            esq = np.float32([[0, 0], [w, 0], [w, h], [0, h]])[None]
            deriva = float(np.abs(cv2.perspectiveTransform(esq, Hd) - cv2.perspectiveTransform(esq, encadenada)).max())
        info.append(dict(t=t, modo=modo, inliers=n_i, err_px=round(e, 2),
                         inliers_directa=nd, deriva_esquinas_px=None if deriva is None else round(deriva, 1)))
    return H, info


def rejilla(img, paso=50):
    out = img.copy()
    h, w = out.shape[:2]
    for x in range(0, w, paso):
        cv2.line(out, (x, 0), (x, h), (255, 255, 0) if x % 200 == 0 else (90, 90, 90), 1)
        if x % 100 == 0:
            cv2.putText(out, str(x), (x + 2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 0), 1)
    for y in range(0, h, paso):
        cv2.line(out, (0, y), (w, y), (255, 255, 0) if y % 200 == 0 else (90, 90, 90), 1)
        if y % 100 == 0:
            cv2.putText(out, str(y), (2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 0), 1)
    return out


# ---------------------------------------------------------------- 2-3. rectificación y lienzo

def escala_local(M, xs, ys):
    """sqrt|det J| de la homografía M en los puntos (cuántos px de destino por px de origen)."""
    w = M[2, 0] * xs + M[2, 1] * ys + M[2, 2]
    return np.sqrt(np.abs(np.linalg.det(M)) / np.abs(w) ** 3)


def rectificacion_por_quad(quad):
    q = np.float32(quad).reshape(4, 2)
    ancho = float(np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2
    alto = float(np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2
    # la escala la fija el lado más largo del cuadrilátero: ahí la vista de frente queda ~1:1
    lado_cerca = max(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3]),
                     np.linalg.norm(q[3] - q[0]), np.linalg.norm(q[2] - q[1]))
    k = lado_cerca / max(ancho, alto)
    dst = np.float32([[0, 0], [ancho * k, 0], [ancho * k, alto * k], [0, alto * k]])
    return cv2.getPerspectiveTransform(q, dst)


def rectificacion_auto(H, focal, w, h, refs=(40, 60, 80)):
    """Normal de la pared desde la descomposición de la homografía cuadro 0 -> cuadro t, con una
    focal supuesta. Devuelve la homografía que gira la cámara del cuadro 0 hasta mirar la pared
    de frente, y el ángulo entre el eje de la cámara y la normal."""
    K = np.array([[focal, 0, w / 2], [0, focal, h / 2], [0, 0, 1]], np.float64)
    Ki = np.linalg.inv(K)
    rayos = (Ki @ np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1], [w / 2, h / 2, 1]], np.float64).T).T
    candidatas = []
    for t in refs:
        _, _, _, ns = cv2.decomposeHomographyMat(np.linalg.inv(H[t]), K)
        # la pared está delante: todos los rayos de las esquinas la cortan del mismo lado
        cand = [n.ravel() / np.linalg.norm(n) for n in ns if np.all(rayos @ n.ravel() > 0)]
        candidatas.append(cand)
    # entre las soluciones posibles, la normal verdadera es la que se repite en los distintos t
    mejor, mejor_err = None, 1e9
    if all(candidatas):
        for n in candidatas[0]:
            err = sum(min(np.degrees(np.arccos(np.clip(n @ m, -1, 1))) for m in cs) for cs in candidatas[1:])
            if err < mejor_err:
                mejor, mejor_err = n, err
    if mejor is None:
        raise SystemExit(f"focal {focal}: ninguna normal deja la pared delante en t={refs}; probar otra focal o --quad")
    n = mejor
    x = np.array([1.0, 0, 0]) - n[0] * n
    x /= np.linalg.norm(x)
    y = np.cross(n, x)
    Rot = np.stack([x, y, n])
    angulo = float(np.degrees(np.arccos(abs(n[2]))))
    return K @ Rot @ Ki, dict(normal=[round(float(v), 3) for v in n], angulo_grados=round(angulo, 1),
                              desacuerdo_grados=round(float(mejor_err), 2), focal_px=focal)


def armar_lienzo(cuadros, H, R, escala_max, cada):
    h, w = cuadros[0].shape[:2]
    ys, xs = np.mgrid[0:h:8, 0:w:8].astype(np.float64)
    pts = []
    for t in range(0, len(cuadros), cada):
        M = R @ H[t]
        ok = escala_local(M, xs, ys) <= escala_max  # fuera lo que la vista de frente estiraría demasiado
        p = cv2.perspectiveTransform(np.stack([xs[ok], ys[ok]], -1)[None].astype(np.float32), M)[0]
        pts.append(p)
    pts = np.concatenate(pts)
    x0, y0 = np.floor(pts.min(0)); x1, y1 = np.ceil(pts.max(0))
    T = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]], np.float64)
    R = T @ R
    W, Hh = int(x1 - x0), int(y1 - y0)
    lienzo = np.zeros((Hh, W, 3), np.uint8)
    mejor = np.zeros((Hh, W), np.float32)  # px de cuadro por px de lienzo; mayor = más detalle
    vs, us = np.mgrid[0:Hh, 0:W].astype(np.float64)
    for t in range(0, len(cuadros), cada):
        M = R @ H[t]
        Minv = np.linalg.inv(M)
        img = cv2.warpPerspective(cuadros[t], M, (W, Hh), flags=cv2.INTER_LINEAR, borderValue=0)
        cob = cv2.warpPerspective(np.ones((h, w), np.uint8), M, (W, Hh), flags=cv2.INTER_NEAREST) > 0
        det = escala_local(Minv, us, vs).astype(np.float32)
        usar = cob & (det > mejor) & (det >= 1.0 / escala_max)
        lienzo[usar] = img[usar]
        mejor[usar] = det[usar]
    return lienzo, mejor > 0, R


# ---------------------------------------------------------------- 4. SAM por mosaicos

def segmentar_lienzo(lienzo, valido, modelo_nombre, mosaico, solape):
    import torch
    from sam2.build_sam import build_sam2
    from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator
    pt, cfg = pm.MODELOS[modelo_nombre]
    modelo = build_sam2(cfg, os.path.join(pm.CK, pt), device="cuda", apply_postprocessing=False)
    gen = SAM2AutomaticMaskGenerator(modelo, **pm.GEN_KW)
    Hh, W = lienzo.shape[:2]
    ids = np.zeros((Hh, W), np.uint16)
    paso = mosaico - solape
    razones_tot = {}
    n_mas = 0
    pm.generar(gen, lienzo[:min(Hh, mosaico), :min(W, mosaico)])  # calentamiento
    pm.sync(); t0 = time.time()
    for y in range(0, max(Hh - solape, 1), paso):
        for x in range(0, max(W - solape, 1), paso):
            y1, x1 = min(y + mosaico, Hh), min(x + mosaico, W)
            if valido[y:y1, x:x1].mean() < 0.2:
                continue
            tile = lienzo[y:y1, x:x1]
            mascaras = pm.generar(gen, tile)
            n_mas += len(mascaras)
            # fuera máscaras que tocan zona sin imagen del lienzo
            v = valido[y:y1, x:x1]
            mascaras = [m for m in mascaras if v[m["segmentation"]].mean() > 0.98]
            tid, acept, raz = pm.filtrar_piezas(tile, mascaras)
            for k_, v_ in raz.items():
                razones_tot[k_] = razones_tot.get(k_, 0) + v_
            # núcleo del mosaico: cada pieza la pone el mosaico que contiene su centro
            cy0 = y + (solape // 2 if y > 0 else 0); cy1 = y1 - (solape // 2 if y1 < Hh else 0)
            cx0 = x + (solape // 2 if x > 0 else 0); cx1 = x1 - (solape // 2 if x1 < W else 0)
            for m in acept:
                yy, xx = np.nonzero(m)
                cy, cx = yy.mean() + y, xx.mean() + x
                if not (cy0 <= cy < cy1 and cx0 <= cx < cx1):
                    continue
                zona = ids[y:y1, x:x1]
                libre = m & (zona == 0)
                if libre.sum() < pm.RESTO_MIN * m.sum():
                    continue
                zona[libre] = ids.max() + 1
    pm.sync(); dt = time.time() - t0
    vram = torch.cuda.max_memory_allocated() / 2 ** 20
    del gen, modelo
    torch.cuda.empty_cache()
    return ids, dict(s_sam=round(dt, 1), mascaras_sam=n_mas, descartes=razones_tot, vram_asignada_pico_mib=round(vram))


# ---------------------------------------------------------------- 5. ids a cada cuadro

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--cuadros", type=int, default=120)
    ap.add_argument("--lado", type=int, default=1280)
    ap.add_argument("--quad", help="x0,y0,x1,y1,x2,y2,x3,y3 en el cuadro 0")
    ap.add_argument("--focal", type=float, default=0, help="focal supuesta en px para hallar la pared sola (sin --quad)")
    ap.add_argument("--solo-lienzo", action="store_true", help="arma el lienzo y sale (para elegir la focal)")
    ap.add_argument("--modelo", default="hiera_base_plus")
    ap.add_argument("--escala-max", type=float, default=2.5, help="estiramiento máximo admitido en la vista de frente")
    ap.add_argument("--lienzo-cada", type=int, default=5, help="cuadros usados para armar el lienzo")
    ap.add_argument("--mosaico", type=int, default=1024)
    ap.add_argument("--solape", type=int, default=192)
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    met = {}

    t = time.time()
    cuadros = leer_cuadros(a.clip, a.cuadros, a.lado)
    h, w = cuadros[0].shape[:2]
    H, info = homografias(cuadros)
    met["s_homografias"] = round(time.time() - t, 1)
    with open(os.path.join(a.salida, "homografias.json"), "w", encoding="utf-8") as f:
        json.dump(dict(H=[m.tolist() for m in H], info=info), f)
    directas = sum(1 for i in info if i["modo"] == "directa")
    derivas = [i["deriva_esquinas_px"] for i in info if i.get("deriva_esquinas_px") is not None]
    met["homografias"] = dict(directas=directas, encadenadas=len(info) - 1 - directas,
                              err_px_mediana=round(float(np.median([i["err_px"] for i in info[1:]])), 2),
                              deriva_esquinas_px_max=max(derivas) if derivas else None)
    print(f"homografias: {met['homografias']} s={met['s_homografias']}", flush=True)

    if a.quad:
        R0 = rectificacion_por_quad([float(v) for v in a.quad.split(",")])
        met["rectificacion"] = dict(quad=a.quad)
    elif a.focal:
        R0, met["rectificacion"] = rectificacion_auto(H, a.focal, w, h)
        print(f"rectificacion: {met['rectificacion']}", flush=True)
    else:
        cv2.imwrite(os.path.join(a.salida, "cuadro0_rejilla.png"), cv2.cvtColor(rejilla(cuadros[0]), cv2.COLOR_RGB2BGR))
        print("sin --quad ni --focal: guardado cuadro0_rejilla.png", flush=True)
        return
    if a.solo_lienzo:
        a.salida = os.path.join(a.salida, f"lienzo_f{int(a.focal)}" if a.focal else "lienzo_quad")
        os.makedirs(a.salida, exist_ok=True)

    t = time.time()
    lienzo, valido, R = armar_lienzo(cuadros, H, R0, a.escala_max, a.lienzo_cada)
    met["s_lienzo"] = round(time.time() - t, 1)
    met["lienzo_px"] = f"{lienzo.shape[1]}x{lienzo.shape[0]}"
    cv2.imwrite(os.path.join(a.salida, "lienzo.png"), cv2.cvtColor(lienzo, cv2.COLOR_RGB2BGR))
    print(f"lienzo {met['lienzo_px']} s={met['s_lienzo']}", flush=True)
    if a.solo_lienzo:
        return

    ids_plano, seg = segmentar_lienzo(lienzo, valido, a.modelo, a.mosaico, a.solape)
    met["segmentacion"] = seg
    piezas_plano = pm.describir_piezas(ids_plano)
    met["piezas_plano"] = len(piezas_plano)
    met["cobertura_plano"] = round(float((ids_plano > 0)[valido].mean()), 3)
    pal = pm.colores(int(ids_plano.max()))
    cv2.imwrite(os.path.join(a.salida, "plano_ids.png"), ids_plano)
    cv2.imwrite(os.path.join(a.salida, "plano_superposicion.png"),
                cv2.cvtColor(pm.superponer(lienzo, ids_plano, piezas_plano, pal), cv2.COLOR_RGB2BGR))
    with open(os.path.join(a.salida, "plano_piezas.json"), "w", encoding="utf-8") as f:
        json.dump(pm.limpiar(piezas_plano), f)
    print(f"plano: piezas={len(piezas_plano)} cobertura={met['cobertura_plano']} {seg}", flush=True)

    # ids a cada cuadro
    vid = cv2.VideoWriter(os.path.join(a.salida, "lado_a_lado.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 30, (2 * w, h))
    t_total = 0.0
    por_cuadro = []
    for t_i, c in enumerate(cuadros):
        t0 = time.time()
        M = R @ H[t_i]
        ids = cv2.warpPerspective(ids_plano, np.linalg.inv(M), (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        t_total += time.time() - t0
        vivos = np.unique(ids); vivos = vivos[vivos > 0]
        por_cuadro.append(dict(t=t_i, piezas=int(len(vivos)), cobertura=round(float((ids > 0).mean()), 3)))
        sup = pm.superponer(c, ids, {}, pal)
        if t_i in (0, 60, len(cuadros) - 1):
            cv2.imwrite(os.path.join(a.salida, f"cuadro_{t_i:03d}.png"), cv2.cvtColor(sup, cv2.COLOR_RGB2BGR))
        vid.write(cv2.cvtColor(np.hstack([c, sup]), cv2.COLOR_RGB2BGR))
    vid.release()
    met["ms_por_cuadro_llevar_ids"] = round(1000 * t_total / len(cuadros), 2)
    met["por_cuadro"] = {k: por_cuadro[k] for k in (0, 30, 60, len(cuadros) - 1)}
    with open(os.path.join(a.salida, "metricas.json"), "w", encoding="utf-8") as f:
        json.dump(met, f, indent=1, ensure_ascii=False)
    print(f"ids por cuadro: {met['ms_por_cuadro_llevar_ids']} ms; {met['por_cuadro']}", flush=True)


if __name__ == "__main__":
    main()
