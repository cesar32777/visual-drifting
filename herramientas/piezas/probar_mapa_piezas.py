"""Prueba aparte: ¿sirve SAM 2 para sacar un mapa de piezas de fotos y de un clip?

Pieza = contorno cerrado con contraste (ladrillo, losa, placa de corteza, hoja, nube).
Mapa de piezas = por cuadro, id de pieza por píxel (0 = sin pieza), con centro y
orientación (eje principal) de cada pieza.

No toca app/. Corre con el venv de SAM 2:

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/piezas/probar_mapa_piezas.py \
        --fotos D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/fotos \
        --clip D:/drifting-video/videos/mixkit-50847-avance-bosque/source.mp4 \
        --salida D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/resultados

Fotos: generador automático de máscaras -> filtro (tamaño, solidez, contraste del borde)
-> sin solapes (la máscara más chica gana el píxel) -> ids, centro, eje -> PNG.
Clip: piezas del cuadro 0 propagadas con el predictor de video; las que entran después
NO se agregan (quedan como id 0) y se mide la cobertura que se pierde.
"""

import argparse
import gc
import json
import os
import shutil
import time

import cv2
import numpy as np
import torch

CK = r"D:\drifting-video\sam2\checkpoints"
MODELOS = {
    "hiera_small": ("sam2.1_hiera_small.pt", "configs/sam2.1/sam2.1_hiera_s.yaml"),
    "hiera_base_plus": ("sam2.1_hiera_base_plus.pt", "configs/sam2.1/sam2.1_hiera_b+.yaml"),
}

# Generador ajustado para piezas chicas (por defecto da 10-25 máscaras por foto).
GEN_KW = dict(
    points_per_side=48,
    points_per_batch=128,
    pred_iou_thresh=0.7,
    stability_score_thresh=0.85,
    box_nms_thresh=0.7,
    crop_n_layers=1,
    crop_n_points_downscale_factor=1,
    min_mask_region_area=60,
)

# Filtro de piezas (fracciones del área del cuadro).
AREA_MIN = 0.00015
AREA_MAX = 0.15
SOLIDEZ_MIN = 0.80      # descarta redes de junta/mortero y fondos con huecos
CONTRASTE_MIN = 6.0     # delta Lab entre interior y anillo exterior
RESTO_MIN = 0.6         # si tras ceder píxeles a piezas más chicas queda < 60%, se descarta


def sync():
    torch.cuda.synchronize()


def redimensionar(img, lado):
    h, w = img.shape[:2]
    k = lado / max(h, w)
    if k < 1:
        img = cv2.resize(img, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
    return img


# ---------------------------------------------------------------- filtro y mapa

def filtrar_piezas(img_rgb, mascaras):
    """Devuelve (ids uint16, lista de máscaras bool aceptadas en orden de id)."""
    h, w = img_rgb.shape[:2]
    total = h * w
    lab = cv2.cvtColor(cv2.GaussianBlur(img_rgb, (5, 5), 0), cv2.COLOR_RGB2LAB).astype(np.float32)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    cand = []
    razones = {"tamano": 0, "solidez": 0, "contraste": 0, "solape": 0}
    for m in mascaras:
        seg = m["segmentation"]
        area = int(seg.sum())
        if not (AREA_MIN * total <= area <= AREA_MAX * total):
            razones["tamano"] += 1
            continue
        u8 = seg.astype(np.uint8)
        cs, _ = cv2.findContours(u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        casco = cv2.contourArea(cv2.convexHull(np.vstack(cs)))
        if casco <= 0 or area / casco < SOLIDEZ_MIN:
            razones["solidez"] += 1
            continue
        anillo = (cv2.dilate(u8, kernel) > 0) & ~seg
        if anillo.sum() == 0:
            razones["contraste"] += 1
            continue
        contraste = float(np.linalg.norm(lab[seg].mean(0) - lab[anillo].mean(0)))
        if contraste < CONTRASTE_MIN:
            razones["contraste"] += 1
            continue
        cand.append((area, seg))
    cand.sort(key=lambda t: t[0])  # la más chica gana el píxel
    ids = np.zeros((h, w), np.uint16)
    aceptadas = []
    for area, seg in cand:
        libre = seg & (ids == 0)
        n = int(libre.sum())
        if n < RESTO_MIN * area or n < AREA_MIN * total:
            razones["solape"] += 1
            continue
        aceptadas.append(libre)
        ids[libre] = len(aceptadas)
    return ids, aceptadas, razones


def describir_piezas(ids):
    """Centro, ángulo (grados, x a la derecha, y hacia abajo) y alargamiento por id."""
    piezas = {}
    for i in np.unique(ids):
        if i == 0:
            continue
        m = cv2.moments((ids == i).astype(np.uint8), binaryImage=True)
        if m["m00"] == 0:
            continue
        cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
        mu20, mu02, mu11 = m["mu20"] / m["m00"], m["mu02"] / m["m00"], m["mu11"] / m["m00"]
        ang = 0.5 * np.arctan2(2 * mu11, mu20 - mu02)
        d = np.sqrt(((mu20 - mu02) / 2) ** 2 + mu11 ** 2)
        l1, l2 = (mu20 + mu02) / 2 + d, max((mu20 + mu02) / 2 - d, 1e-6)
        piezas[int(i)] = dict(cx=round(cx, 1), cy=round(cy, 1), ang=round(float(np.degrees(ang)), 1),
                              alarg=round(float(np.sqrt(l1 / l2)), 2), area=int(m["m00"]),
                              _l1=float(l1))
    return piezas


def colores(n, semilla=7):
    rng = np.random.default_rng(semilla)
    c = rng.integers(40, 255, (n + 1, 3), dtype=np.uint8)
    c[0] = 0
    return c


def superponer(img_rgb, ids, piezas, pal):
    out = img_rgb.copy()
    hay = ids > 0
    out[hay] = (0.55 * out[hay] + 0.45 * pal[ids[hay] % len(pal)]).astype(np.uint8)
    bordes = cv2.morphologyEx(ids.astype(np.float32), cv2.MORPH_GRADIENT, np.ones((3, 3))) > 0
    out[bordes] = (255, 255, 255)
    esc = max(1, round(max(ids.shape) / 900))
    for p in piezas.values():
        c = np.array([p["cx"], p["cy"]])
        r = 1.5 * np.sqrt(p["_l1"])
        a = np.radians(p["ang"])
        d = r * np.array([np.cos(a), np.sin(a)])
        cv2.line(out, tuple(np.int32(c - d)), tuple(np.int32(c + d)), (255, 40, 40), esc, cv2.LINE_AA)
        cv2.circle(out, tuple(np.int32(c)), 2 * esc, (255, 255, 0), -1, cv2.LINE_AA)
    return out


def limpiar(piezas):
    return {k: {kk: vv for kk, vv in v.items() if not kk.startswith("_")} for k, v in piezas.items()}


# ---------------------------------------------------------------- fotos

def generar(gen, img):
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        return gen.generate(img)


def correr_fotos(nombre, rutas, lado, salida):
    from sam2.build_sam import build_sam2
    from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator
    pt, cfg = MODELOS[nombre]
    modelo = build_sam2(cfg, os.path.join(CK, pt), device="cuda", apply_postprocessing=False)
    gen = SAM2AutomaticMaskGenerator(modelo, **GEN_KW)
    imgs = [redimensionar(cv2.cvtColor(cv2.imread(r), cv2.COLOR_BGR2RGB), lado) for r in rutas]
    generar(gen, imgs[0])  # calentamiento
    sync(); torch.cuda.reset_peak_memory_stats()
    res = {}
    for ruta, img in zip(rutas, imgs):
        base = os.path.splitext(os.path.basename(ruta))[0]
        sync(); t = time.time()
        mascaras = generar(gen, img)
        sync(); dt_sam = time.time() - t
        t = time.time()
        ids, _, razones = filtrar_piezas(img, mascaras)
        piezas = describir_piezas(ids)
        dt_filtro = time.time() - t
        pal = colores(int(ids.max()))
        sup = superponer(img, ids, piezas, pal)
        d = os.path.join(salida, "fotos", nombre)
        os.makedirs(d, exist_ok=True)
        cv2.imwrite(os.path.join(d, f"{base}_superposicion.png"), cv2.cvtColor(sup, cv2.COLOR_RGB2BGR))
        cv2.imwrite(os.path.join(d, f"{base}_ids.png"), ids)  # PNG 16 bits, 0 = sin pieza
        with open(os.path.join(d, f"{base}_piezas.json"), "w", encoding="utf-8") as f:
            json.dump(limpiar(piezas), f)
        cobertura = float((ids > 0).mean())
        res[base] = dict(px=f"{img.shape[1]}x{img.shape[0]}", mascaras_sam=len(mascaras), piezas=len(piezas),
                         descartes=razones, cobertura=round(cobertura, 3),
                         s_sam=round(dt_sam, 2), s_filtro=round(dt_filtro, 2))
        print(f"[{nombre}] {base}: mascaras={len(mascaras)} piezas={len(piezas)} cobertura={cobertura:.2f} "
              f"s_sam={dt_sam:.2f} s_filtro={dt_filtro:.2f} descartes={razones}", flush=True)
    vram = torch.cuda.max_memory_allocated() / 2 ** 20
    del gen, modelo
    torch.cuda.empty_cache()
    return dict(por_foto=res, vram_pico_mib=round(vram), generador=GEN_KW, lado=lado,
                s_por_foto_media=round(float(np.mean([r["s_sam"] for r in res.values()])), 2))


# ---------------------------------------------------------------- clip

def extraer_cuadros(clip, n, lado, carpeta):
    os.makedirs(carpeta, exist_ok=True)
    cap = cv2.VideoCapture(clip)
    cuadros = []
    for i in range(n):
        ok, fr = cap.read()
        if not ok:
            break
        fr = redimensionar(fr, lado)
        cv2.imwrite(os.path.join(carpeta, f"{i:05d}.jpg"), fr, [cv2.IMWRITE_JPEG_QUALITY, 95])
        cuadros.append(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
    cap.release()
    return cuadros


def propagar(pred, estado, mascaras, n_max=None, guardar=None, ventana=20, registro=None, liberar_cada=0):
    """Propaga desde el cuadro 0. Libera la memoria de cuadros viejos (> ventana) para que la
    VRAM no crezca con el largo del clip; SAM 2 solo mira los últimos 6 cuadros y 16 punteros.
    registro: lista donde se anota, por cuadro, segundos y memoria (asignada, reservada, dispositivo).
    liberar_cada: si > 0, torch.cuda.empty_cache() cada N cuadros."""
    pred.reset_state(estado)
    for i, m in enumerate(mascaras, start=1):
        pred.add_new_mask(estado, frame_idx=0, obj_id=i, mask=m)
    t_prev = time.time()
    for t, obj_ids, logits in pred.propagate_in_video(estado, max_frame_num_to_track=n_max):
        if registro is not None:
            sync()
            libre, total = torch.cuda.mem_get_info()
            ahora = time.time()
            registro.append(dict(t=int(t), s=round(ahora - t_prev, 3),
                                 asignada_mib=torch.cuda.memory_allocated() >> 20,
                                 reservada_mib=torch.cuda.memory_reserved() >> 20,
                                 dispositivo_mib=(total - libre) >> 20))
            t_prev = ahora
        if liberar_cada and t % liberar_cada == 0:  # después de muestrear, para no bajar la muestra
            torch.cuda.empty_cache()
        if guardar is not None:
            lg = logits[:, 0]
            gana = lg.argmax(0)
            vivo = lg.max(0).values > 0
            ids = torch.where(vivo, torch.as_tensor(obj_ids, device=lg.device)[gana], 0)
            guardar[t] = ids.to(torch.int32).cpu().numpy().astype(np.uint16)
        viejo = t - ventana
        if viejo > 0:
            for od in estado["output_dict_per_obj"].values():
                od["non_cond_frame_outputs"].pop(viejo, None)


def correr_clip(nombre, cuadros, carpeta, max_piezas, salida, lado, offload=False, liberar_cada=0):
    from sam2.build_sam import build_sam2, build_sam2_video_predictor
    from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator
    pt, cfg = MODELOS[nombre]
    ck = os.path.join(CK, pt)
    # 1) piezas del cuadro 0 con el mismo filtro que las fotos
    modelo = build_sam2(cfg, ck, device="cuda", apply_postprocessing=False)
    gen = SAM2AutomaticMaskGenerator(modelo, **GEN_KW)
    sync(); t = time.time()
    _, aceptadas, razones = filtrar_piezas(cuadros[0], generar(gen, cuadros[0]))
    sync(); dt_seg0 = time.time() - t
    del gen, modelo
    gc.collect(); torch.cuda.empty_cache()  # sin esto quedaban ~12 GB reservados y la VRAM se desbordaba
    n_total = len(aceptadas)
    if len(aceptadas) > max_piezas:  # se quedan las más grandes
        aceptadas = sorted(aceptadas, key=lambda m: -m.sum())[:max_piezas]
    print(f"[{nombre}] clip cuadro 0: piezas={n_total} propagadas={len(aceptadas)} s_seg0={dt_seg0:.2f}", flush=True)

    # 2) propagación
    pred = build_sam2_video_predictor(cfg, ck, device="cuda")
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        t = time.time()
        estado = pred.init_state(carpeta, offload_video_to_cpu=True, offload_state_to_cpu=offload)
        dt_carga = time.time() - t
        propagar(pred, estado, aceptadas, n_max=8)  # calentamiento
        gc.collect(); torch.cuda.empty_cache()
        sync(); torch.cuda.reset_peak_memory_stats()
        mapas, registro = {}, []
        t = time.time()
        propagar(pred, estado, aceptadas, guardar=mapas, registro=registro, liberar_cada=liberar_cada)
        sync(); dt_prop = time.time() - t
    vram = torch.cuda.max_memory_allocated() / 2 ** 20
    vram_res = torch.cuda.max_memory_reserved() / 2 ** 20
    del pred, estado
    torch.cuda.empty_cache()
    n = len(cuadros)
    s_cuadro = dt_prop / max(n - 1, 1)
    s_fr = np.array([r["s"] for r in registro[1:]] or [0.0])  # el cuadro 0 no se calcula
    mem = dict(asignada_pico_mib=round(vram), reservada_pico_mib=round(vram_res),
               dispositivo_pico_mib=max(r["dispositivo_mib"] for r in registro),
               s_cuadro_p50=round(float(np.median(s_fr)), 3), s_cuadro_max=round(float(s_fr.max()), 3),
               offload_estado=offload, liberar_cada=liberar_cada)
    d = os.path.join(salida, "clip", nombre)
    os.makedirs(d, exist_ok=True)
    json.dump(registro, open(os.path.join(d, "memoria_por_cuadro.json"), "w", encoding="utf-8"), indent=0)
    print(f"[{nombre}] clip: s_carga={dt_carga:.2f} s_propagacion={dt_prop:.1f} s_por_cuadro={s_cuadro:.3f} "
          f"memoria={mem}", flush=True)

    # 3) persistencia de ids y salto de centro
    desc = {t: describir_piezas(mapas[t]) for t in sorted(mapas)}
    ids0 = set(desc[0])
    area_min = AREA_MIN * cuadros[0].shape[0] * cuadros[0].shape[1] * 0.25
    pers = {}
    diag = float(np.hypot(*cuadros[0].shape[:2]))
    for tq in (30, 60, n - 1):
        if tq not in desc:
            continue
        vivas = [i for i in ids0 if i in desc[tq] and desc[tq][i]["area"] >= area_min]
        salto0 = [np.hypot(desc[tq][i]["cx"] - desc[0][i]["cx"], desc[tq][i]["cy"] - desc[0][i]["cy"]) for i in vivas]
        pers[str(tq)] = dict(vivas=len(vivas), fraccion=round(len(vivas) / max(len(ids0), 1), 3),
                             salto_desde_0_px_mediana=round(float(np.median(salto0)), 1) if salto0 else None,
                             cobertura=round(float((mapas[tq] > 0).mean()), 3))
    saltos = []
    for t in range(1, n):
        a, b = desc.get(t - 1, {}), desc.get(t, {})
        for i in set(a) & set(b):
            if a[i]["area"] >= area_min and b[i]["area"] >= area_min:
                saltos.append(np.hypot(b[i]["cx"] - a[i]["cx"], b[i]["cy"] - a[i]["cy"]))
    saltos = np.array(saltos) if saltos else np.zeros(1)
    print(f"[{nombre}] persistencia: {pers}", flush=True)
    print(f"[{nombre}] salto de centro entre cuadros (px): mediana={np.median(saltos):.2f} "
          f"p95={np.percentile(saltos, 95):.2f} max={saltos.max():.1f}", flush=True)

    # 4) salidas: MP4 lado a lado, cuadros 0/60/119, ids comprimidos
    d = os.path.join(salida, "clip", nombre)
    os.makedirs(d, exist_ok=True)
    pal = colores(max(int(m.max()) for m in mapas.values()))
    h, w = cuadros[0].shape[:2]
    vw = cv2.VideoWriter(os.path.join(d, "lado_a_lado.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 23.976,
                         (w, h // 2))
    for t in range(n):
        sup = superponer(cuadros[t], mapas[t], desc[t], pal)
        if t in (0, 30, 60, n - 1):
            cv2.imwrite(os.path.join(d, f"cuadro_{t:03d}.png"), cv2.cvtColor(sup, cv2.COLOR_RGB2BGR))
        par = np.hstack([cuadros[t], sup])
        vw.write(cv2.cvtColor(cv2.resize(par, (w, h // 2), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR))
    vw.release()
    np.savez_compressed(os.path.join(d, "ids.npz"), ids=np.stack([mapas[t] for t in range(n)]))
    return dict(px=f"{w}x{h}", cuadros=n, piezas_cuadro0=n_total, propagadas=len(aceptadas),
                descartes_cuadro0=razones, s_seg_cuadro0=round(dt_seg0, 2), s_carga=round(dt_carga, 2),
                s_propagacion=round(dt_prop, 1), s_por_cuadro=round(s_cuadro, 3), memoria=mem,
                persistencia=pers,
                salto_centro_entre_cuadros_px=dict(mediana=round(float(np.median(saltos)), 2),
                                                   p95=round(float(np.percentile(saltos, 95)), 2),
                                                   max=round(float(saltos.max()), 1)),
                ventana_memoria=20, lado=lado)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fotos", help="carpeta con JPG")
    ap.add_argument("--clip", help="MP4")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--modelos", default="hiera_small,hiera_base_plus")
    ap.add_argument("--lado", type=int, default=1280, help="lado mayor de trabajo (fotos y clip)")
    ap.add_argument("--cuadros", type=int, default=120)
    ap.add_argument("--max-piezas", type=int, default=80, help="tope de piezas propagadas en el clip")
    ap.add_argument("--offload-estado", action="store_true", help="estado de SAM 2 en RAM (offload_state_to_cpu)")
    ap.add_argument("--liberar-cada", type=int, default=0, help="torch.cuda.empty_cache() cada N cuadros (0 = nunca)")
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    ruta_m = os.path.join(a.salida, "metricas.json")
    metricas = json.load(open(ruta_m, encoding="utf-8")) if os.path.exists(ruta_m) else {}
    metricas["gpu"] = torch.cuda.get_device_name(0)
    modelos = a.modelos.split(",")
    if a.fotos:
        rutas = sorted(os.path.join(a.fotos, f) for f in os.listdir(a.fotos) if f.lower().endswith(".jpg"))
        for m in modelos:
            metricas.setdefault("fotos", {})[m] = correr_fotos(m, rutas, a.lado, a.salida)
            json.dump(metricas, open(ruta_m, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    if a.clip:
        carpeta = os.path.join(a.salida, "_cuadros_tmp")
        cuadros = extraer_cuadros(a.clip, a.cuadros, a.lado, carpeta)
        try:
            for m in modelos:
                metricas.setdefault("clip", {})[m] = correr_clip(m, cuadros, carpeta, a.max_piezas, a.salida, a.lado,
                                                         a.offload_estado, a.liberar_cada)
                json.dump(metricas, open(ruta_m, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)
    print("metricas:", ruta_m)


if __name__ == "__main__":
    main()
