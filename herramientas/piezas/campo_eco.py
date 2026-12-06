"""Campo del eco de contornos (Symmetrical texture repetition, ADR 0005): distancia al borde de pieza más cercano,
guardada fija al mundo para que el shader la lea con el pase de posición, igual que Geometry (ADR 0011).

Las piezas salen de SAM 2 (generador automático de máscaras) en unos cuadros clave. Sus bordes se llevan al mundo
con el pase de posición y de ahí se arma una rejilla 3D con la distancia de cada celda al borde más cercano. El
shader lee el punto del mundo de cada píxel (u_pos) y con él la rejilla: el dibujo queda pegado al mundo porque es
una función del punto 3D, no de la imagen de cada cuadro.

Con pase de posición (video), modo "mundo":
  - Puntos en las unidades de u_pos (app/pase_posicion.py: ejes de la cámara 0, escala del clip).
  - Rejilla en coordenadas esféricas de la cámara 0: acimut atan(x, z), elevación asin(y / r) y ln r, con celdas
    de D_ANG en las tres. Una celda mide lo mismo a lo ancho y a lo largo (r · D_ANG) y crece con la distancia,
    como la separación de las líneas.
  - Valor = distancia 3D al borde más cercano / sc, con sc = clamp(lej, 1, 32) la escala por distancia del shader
    (lej = distancia a la cámara 0 / ref, la octava kf de epSuperficie). Las líneas van en valor = k · separación.
  - Cada borde cuenta solo desde el cuadro clave que lo ve más de cerca (los demás lo ven más chico y SAM 2 lo
    parte distinto): así no salen bordes dobles.
  - La distancia se propaga con jump flooding (cada celda guarda el punto de borde más cercano, sin redondeo).
Sin pase (foto), modo "imagen": una capa 2D del tamaño de la imagen; valor = distancia en altos de imagen × 1,2
  (la misma unidad que u_pos a la distancia de referencia).

Salida en --salida: piezas/ids_NNNNN.png (16 bits, 0 = sin pieza), piezas/sup_NNNNN.jpg, campo.bin (float16,
orden C: [capas][filas][columnas] = [ln r][elevación][acimut]) y campo.json (modo, tamaño, mínimos y máximos de
cada eje, tiempos). El item lo registra en meta.json como {"campo_eco": {"dir": "<salida>"}} (app/campo_eco.py).

Uso (venv de SAM 2, con el candado de GPU tomado):
  D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/piezas/campo_eco.py --item <item> --salida <dir>
      [--claves 0,60,120,180,239] [--cpu]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from app.pase_posicion import PasePosicion, _leer_rgba, carpeta_del_item  # noqa: E402

CK = Path(r"D:\drifting-video\sam2\checkpoints")
MODELO = ("sam2.1_hiera_base_plus.pt", "configs/sam2.1/sam2.1_hiera_b+.yaml")
# Generador de herramientas/piezas/probar_mapa_piezas.py (piezas chicas), sin el filtro de solidez ni de tamaño
# máximo: el borde de una pieza grande (la calzada, una fachada) también se repite.
GEN_KW = dict(points_per_side=48, points_per_batch=128, pred_iou_thresh=0.7, stability_score_thresh=0.85,
              box_nms_thresh=0.7, crop_n_layers=1, crop_n_points_downscale_factor=1, min_mask_region_area=60)
AREA_MIN = 100          # px: las máscaras más chicas no cuentan
D_ANG = 0.006           # celda de la rejilla en acimut, elevación y ln r
DN_MAX = 0.5            # valor máximo guardado (el alcance del slider llega a 0,3)
SC_MAX = 32.0           # tope de sc = 2^EP_LOD_MAX (drifting_core.glsl)
VISIBLE_TOL = 0.015     # mismo punto en otro cuadro clave: a menos del 1,5 % de la distancia a su cámara
PASOS_JFA = (128, 64, 32, 16, 8, 4, 2, 1, 1)
# Bordes de luz: además de los bordes de pieza, los bordes fuertes de la luma del mismo cuadro clave (sombras y luces
# fijas, marcos, el bordillo) que SAM 2 no separa. Canny con histéresis sobre la luma con desenfoque LUZ_SIG; umbral
# alto = percentil LUZ_PCT del gradiente; solo donde el gradiente va en una dirección (coherencia >= LUZ_COH en un
# radio de LUZ_RAD px): en el follaje o el grano del ladrillo no hay un borde que repetir.
LUZ_SIG, LUZ_PCT, LUZ_COH, LUZ_RAD = 2.0, 95.0, 0.5, 6.0


def leer_cuadros(item_dir: Path, meta: dict, claves: list[int]) -> dict[int, np.ndarray]:
    """Cuadros clave en RGB, a la resolución del item."""
    src = Path(meta["source_file"])
    src = src if src.is_absolute() else item_dir / src
    if meta.get("kind") == "photo":
        img = cv2.imread(str(src), cv2.IMREAD_COLOR)
        return {0: cv2.cvtColor(img, cv2.COLOR_BGR2RGB)}
    cap = cv2.VideoCapture(str(src))
    out, t = {}, 0
    while t <= max(claves):
        ok, f = cap.read()
        if not ok:
            break
        if t in claves:
            out[t] = cv2.cvtColor(f, cv2.COLOR_BGR2RGB)
        t += 1
    cap.release()
    return out


def piezas_sam(cuadros: dict[int, np.ndarray], dispositivo: str) -> tuple[dict[int, np.ndarray], dict]:
    """ids por píxel de cada cuadro (la máscara más chica gana el píxel), y tiempos."""
    from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator
    from sam2.build_sam import build_sam2
    t0 = time.perf_counter()
    modelo = build_sam2(MODELO[1], str(CK / MODELO[0]), device=dispositivo, apply_postprocessing=False)
    gen = SAM2AutomaticMaskGenerator(modelo, **GEN_KW)
    t_carga = time.perf_counter() - t0
    ids, tiempos = {}, {}
    for t, img in cuadros.items():
        t1 = time.perf_counter()
        with torch.inference_mode(), torch.autocast(dispositivo, dtype=torch.bfloat16, enabled=dispositivo == "cuda"):
            masks = gen.generate(img)
        m = np.zeros(img.shape[:2], np.uint16)
        for i, mk in enumerate(sorted(masks, key=lambda x: -x["area"])):
            if mk["area"] >= AREA_MIN:
                m[mk["segmentation"]] = i + 1
        ids[t] = m
        tiempos[t] = round(time.perf_counter() - t1, 2)
        print(f"SAM 2 cuadro {t}: {len(masks)} máscaras, {len(np.unique(m)) - 1} piezas, {tiempos[t]} s", flush=True)
    pico = torch.cuda.max_memory_allocated() / 2 ** 20 if dispositivo == "cuda" else 0.0
    del gen, modelo
    if dispositivo == "cuda":
        torch.cuda.empty_cache()
    return ids, {"s_carga": round(t_carga, 2), "s_por_cuadro": tiempos, "vram_pico_mib": round(pico)}


def bordes(ids: np.ndarray) -> np.ndarray:
    """Píxeles a los dos lados de un cambio de pieza (vecinos de 4)."""
    b = np.zeros(ids.shape, bool)
    dx = ids[:, 1:] != ids[:, :-1]
    dy = ids[1:, :] != ids[:-1, :]
    b[:, 1:] |= dx
    b[:, :-1] |= dx
    b[1:, :] |= dy
    b[:-1, :] |= dy
    return b


def bordes_luz(img: np.ndarray) -> np.ndarray:
    """Bordes fuertes y claros de la luma (ver LUZ_*)."""
    L = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32), (0, 0), LUZ_SIG)
    gx, gy = cv2.Sobel(L, cv2.CV_32F, 1, 0), cv2.Sobel(L, cv2.CV_32F, 0, 1)
    hi = float(np.percentile(np.hypot(gx, gy), LUZ_PCT))
    E = cv2.Canny(np.clip(L, 0, 255).astype(np.uint8), hi * 0.25, hi * 0.5, L2gradient=True) > 0
    jxx, jyy, jxy = (cv2.GaussianBlur(v, (0, 0), LUZ_RAD) for v in (gx * gx, gy * gy, gx * gy))
    coh = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2) / (jxx + jyy + 1e-9)
    return E & (coh >= LUZ_COH)


def superponer(img: np.ndarray, ids: np.ndarray, luz: np.ndarray | None = None) -> np.ndarray:
    rng = np.random.default_rng(7)
    pal = rng.integers(40, 255, (int(ids.max()) + 1, 3)).astype(np.uint8)
    pal[0] = 0
    out = (0.55 * img + 0.45 * pal[ids]).astype(np.uint8)
    out[bordes(ids)] = (255, 255, 255)
    if luz is not None:
        out[luz & ~bordes(ids)] = (255, 60, 0)
    return out


class Camaras:
    def __init__(self, camara_json: Path, w: int, h: int) -> None:
        cam = json.loads(camara_json.read_text(encoding="utf-8"))["camara"]
        self.M = [np.array(m, np.float64) for m in cam["matrices_por_cuadro"]]
        self.f = float(cam["focal_px"])
        self.c = [float(x) for x in cam.get("principal_px", [w / 2, h / 2])]

    def proyectar(self, X: np.ndarray, t: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        M = self.M[t]
        Xc = (X - M[:3, 3]) @ M[:3, :3]                 # cámara de Blender: x der., y arriba, z atrás
        z = -Xc[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            return self.c[0] + self.f * Xc[:, 0] / z, self.c[1] - self.f * Xc[:, 1] / z, z


def semillas_mundo(ids: dict[int, np.ndarray], luz: dict[int, np.ndarray], pase_dir: Path,
                   cams: Camaras) -> tuple[np.ndarray, dict]:
    """Puntos del mundo (Blender) de los bordes (de pieza y de luz), cada uno solo desde el cuadro clave que lo ve más
    de cerca."""
    dp = float(json.loads((pase_dir / "render.json").read_text(encoding="utf-8"))["desplazamiento_posicion"])
    P = {}
    for t in luz:
        p = _leer_rgba(pase_dir / "posicion" / f"frame_{t:05d}.exr")
        P[t] = (p[..., :3].astype(np.float64) - dp, p[..., 3] > 0.5)
    todas, info = [], {}
    for k in luz:
        X, v = P[k]
        sel = ((bordes(ids[k]) if k in ids else False) | luz[k]) & v
        Xs = X[sel]
        dk = np.linalg.norm(Xs - cams.M[k][:3, 3], axis=1)
        queda = np.ones(len(Xs), bool)
        for j in luz:
            if j == k:
                continue
            Xj, vj = P[j]
            h, w = vj.shape
            u, vv, z = cams.proyectar(Xs, j)
            dj = np.linalg.norm(Xs - cams.M[j][:3, 3], axis=1)
            iu, iv = np.floor(u).astype(np.int64), np.floor(vv).astype(np.int64)
            dentro = (z > 0) & (iu >= 0) & (iu < w) & (iv >= 0) & (iv < h) & (dj < dk)
            idx = np.nonzero(dentro)[0]
            mismo = vj[iv[idx], iu[idx]] & (np.linalg.norm(Xj[iv[idx], iu[idx]] - Xs[idx], axis=1) < VISIBLE_TOL * dj[idx])
            queda[idx[mismo]] = False
        todas.append(Xs[queda])
        info[k] = {"px_borde": int(sel.sum()), "propios": int(queda.sum())}
        print(f"bordes cuadro {k}: {sel.sum()} px con pase, {queda.sum()} propios", flush=True)
    return np.concatenate(todas), info


def esfericas(U: np.ndarray) -> np.ndarray:
    r = np.linalg.norm(U, axis=-1)
    return np.stack([np.arctan2(U[..., 0], U[..., 2]), np.arcsin(np.clip(U[..., 1] / np.maximum(r, 1e-12), -1, 1)),
                     np.log(np.maximum(r, 1e-12))], -1)


def rejilla_mundo(U: np.ndarray, pos: PasePosicion, cuadros: int, dispositivo: str) -> tuple[np.ndarray, dict]:
    """Rejilla esférica con la distancia al borde (U = puntos de borde en unidades de u_pos) / sc."""
    # extensión: todo lo que cubre el pase en los cuadros (cada 10 cuadros, 1 de cada 16 píxeles), con 3 celdas de margen
    S = []
    for t in range(0, cuadros, 10):
        p, _ = pos.texturas(t)
        v = p[..., 3] > 0.5
        S.append(esfericas(p[v, :3].astype(np.float64)[::16]))
    S = np.concatenate(S + [esfericas(U)])
    lo, hi = S.min(0) - 3 * D_ANG, S.max(0) + 3 * D_ANG
    n = np.ceil((hi - lo) / D_ANG).astype(int)
    hi = lo + n * D_ANG
    na, ne, nl = (int(x) for x in n)
    print(f"rejilla {na} × {ne} × {nl} = {na * ne * nl / 1e6:.1f} M celdas", flush=True)
    dev = torch.device(dispositivo)
    # centros de las celdas en unidades de u_pos
    az = torch.tensor(lo[0] + (np.arange(na) + 0.5) * D_ANG, dtype=torch.float32, device=dev)
    el = torch.tensor(lo[1] + (np.arange(ne) + 0.5) * D_ANG, dtype=torch.float32, device=dev)
    rr = torch.exp(torch.tensor(lo[2] + (np.arange(nl) + 0.5) * D_ANG, dtype=torch.float32, device=dev))
    C = torch.stack([rr[:, None, None] * torch.cos(el)[None, :, None] * torch.sin(az)[None, None, :],
                     (rr[:, None, None] * torch.sin(el)[None, :, None]).expand(nl, ne, na),
                     rr[:, None, None] * torch.cos(el)[None, :, None] * torch.cos(az)[None, None, :]], -1)
    sem = torch.full((nl, ne, na, 3), float("nan"), dtype=torch.float32, device=dev)
    best = torch.full((nl, ne, na), float("inf"), dtype=torch.float32, device=dev)
    E = esfericas(U)
    ii = np.clip(np.floor((E - lo) / D_ANG).astype(np.int64), 0, n - 1)
    Ut = torch.tensor(U, dtype=torch.float32, device=dev)
    il, ie, ia = (torch.tensor(ii[:, k], device=dev) for k in (2, 1, 0))
    d0 = torch.linalg.norm(Ut - C[il, ie, ia], dim=1)
    # en cada celda, la semilla más cercana a su centro: primero las lejanas, la última escritura gana
    orden = torch.argsort(d0, descending=True)
    sem[il[orden], ie[orden], ia[orden]] = Ut[orden]
    best = torch.where(torch.isnan(sem[..., 0]), best, torch.linalg.norm(sem - C, dim=-1))
    t0 = time.perf_counter()
    for paso in PASOS_JFA:
        for dl in (-1, 0, 1):
            for de in (-1, 0, 1):
                for da in (-1, 0, 1):
                    if dl == de == da == 0:
                        continue
                    o = (dl * paso, de * paso, da * paso)
                    if any(abs(oo) >= N for oo, N in zip(o, (nl, ne, na))):
                        continue
                    # cand[i] = sem[i + o]
                    cand = torch.full_like(sem, float("nan"))
                    src, dst = [], []
                    for oo, N in zip(o, (nl, ne, na)):
                        if oo >= 0:
                            src.append(slice(oo, N)); dst.append(slice(0, N - oo))
                        else:
                            src.append(slice(0, N + oo)); dst.append(slice(-oo, N))
                    cand[dst[0], dst[1], dst[2]] = sem[src[0], src[1], src[2]]
                    d = torch.linalg.norm(cand - C, dim=-1)
                    d = torch.nan_to_num(d, nan=float("inf"))
                    mejor = d < best
                    best = torch.where(mejor, d, best)
                    sem = torch.where(mejor[..., None], cand, sem)
                    del cand, d, mejor
    s_jfa = time.perf_counter() - t0
    # escala del shader por distancia a la cámara 0: sc = clamp(r / r1, 1, 32), r1 = u_pos de la distancia ref
    r1 = pos.escala * pos.ref
    sc = torch.clamp(rr / r1, 1.0, SC_MAX)[:, None, None]
    dn = torch.clamp(best / sc, max=DN_MAX).to(torch.float16).cpu().numpy()
    info = {"tamano": [na, ne, nl], "min": [float(x) for x in lo], "max": [float(x) for x in hi], "d_ang": D_ANG,
            "r1": r1, "s_jfa": round(s_jfa, 1), "semillas": int(len(U))}
    return dn, info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--item", required=True, type=Path)
    ap.add_argument("--salida", required=True, type=Path)
    ap.add_argument("--claves", default="0,60,120,180,239", help="cuadros clave de SAM 2 (video)")
    ap.add_argument("--cpu", action="store_true", help="SAM 2 y la rejilla en CPU (lento)")
    ap.add_argument("--reusar-piezas", action="store_true", help="lee piezas/ids_*.png de --salida en vez de correr SAM 2")
    a = ap.parse_args()
    dispositivo = "cpu" if a.cpu or not torch.cuda.is_available() else "cuda"
    item = a.item.resolve()
    meta = json.loads((item / "meta.json").read_text(encoding="utf-8"))
    salida = a.salida.resolve()
    (salida / "piezas").mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    foto = meta.get("kind") == "photo"
    reg = None if foto else carpeta_del_item(item, meta)
    if not foto and reg is None:
        raise SystemExit("El item no tiene pase de posición: el campo del mundo lo necesita (o es una foto).")
    claves = [0] if foto else [int(x) for x in a.claves.split(",")]
    claves = [min(c, int(meta.get("frame_count") or 1) - 1) for c in claves]
    cuadros = leer_cuadros(item, meta, claves)
    if a.reusar_piezas:
        ids = {t: cv2.imread(str(salida / "piezas" / f"ids_{t:05d}.png"), cv2.IMREAD_UNCHANGED) for t in cuadros}
        anterior = salida / "campo.json"
        info_sam = json.loads(anterior.read_text(encoding="utf-8"))["sam"] if anterior.is_file() else {"reusadas": True}
    else:
        ids, info_sam = piezas_sam(cuadros, dispositivo)
    for t, m in ids.items():
        cv2.imwrite(str(salida / "piezas" / f"ids_{t:05d}.png"), m)
    # (bordes de luz de más cuadros, cada 20, empeoraron el ángulo: el mismo borde visto desde dos cuadros queda doble)
    luz = {t: bordes_luz(cuadros[t]) for t in ids}
    for t, m in ids.items():
        cv2.imwrite(str(salida / "piezas" / f"sup_{t:05d}.jpg"),
                    cv2.cvtColor(superponer(cuadros[t], m, luz[t]), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])
    t1 = time.perf_counter()
    if foto:
        m = ids[0]
        h = m.shape[0]
        d = cv2.distanceTransform((~(bordes(m) | luz[0])).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        dn = np.minimum(1.2 * d / h, DN_MAX).astype(np.float16)[None]
        info = {"modo": "imagen", "tamano": [m.shape[1], m.shape[0], 1], "min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 1.0]}
    else:
        pase_dir, camara = reg
        pos = PasePosicion(pase_dir, camara)
        cams = Camaras(camara, pos.w, pos.h)
        X, info_b = semillas_mundo(ids, luz, pase_dir, cams)
        U = (X - pos.C0) @ pos.R.T * pos.escala
        dn, info = rejilla_mundo(U, pos, int(meta.get("frame_count") or 1), dispositivo)
        info = {"modo": "mundo", **info, "pase": str(pase_dir), "escala": pos.escala, "ref": pos.ref, "bordes": info_b}
    s_campo = time.perf_counter() - t1
    (salida / "campo.bin").write_bytes(np.ascontiguousarray(dn).tobytes())
    info.update({"dn_max": DN_MAX, "cuadros_clave": claves, "dispositivo": dispositivo, "sam": info_sam,
                 "s_campo": round(s_campo, 1), "s_total": round(time.perf_counter() - t0, 1),
                 "mb": round(dn.nbytes / 2 ** 20, 1)})
    (salida / "campo.json").write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"campo {info['modo']} {info['tamano']} ({info['mb']} MB) en {info['s_total']} s -> {salida}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
