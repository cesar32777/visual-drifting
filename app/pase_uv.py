"""Pase UV de Blender para Geometry (ADR 0009): lectura, normalización por plano y textura para el shader.

Contrato del pase (ADR 0006/0008): <pase>/uv/frame_00000.exr = cuadro 0 del video; R = u, G = v,
B = índice de plano, A = cobertura (fuera de los planos, A < 1 o B = -1).

En el item, el pase se registra en meta.json como {"pase_uv": {"dir": "<carpeta>", "borde_px": 16}}. "dir" es la
carpeta que salió de herramientas/tracking/pase_uv.py (con uv/frame_XXXXX.exr), relativa al item o absoluta; el
lugar por defecto es <item>/pase_uv/. "borde_px" es opcional. Sin esa clave, el render sale como sin pase.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import Imath
import numpy as np
import OpenEXR

MAX_PLANOS = 8          # = PASE_PLANOS en drifting_core.glsl
BORDE_PX = 16.0         # ancho por defecto de la mezcla en el borde, en píxeles de salida
_FLOAT = Imath.PixelType(Imath.PixelType.FLOAT)


def carpeta_del_item(item_dir: Path, meta: dict) -> tuple[Path, float] | None:
    """(carpeta con los frame_XXXXX.exr, borde en px) del pase registrado en meta.json, o None si no hay."""
    reg = meta.get("pase_uv")
    if not isinstance(reg, dict) or not reg.get("dir"):
        return None
    base = Path(reg["dir"])
    if not base.is_absolute():
        base = item_dir / base
    carpeta = base / "uv" if (base / "uv").is_dir() else base
    if not (carpeta / "frame_00000.exr").is_file():
        raise FileNotFoundError(f"El pase UV registrado no tiene {carpeta / 'frame_00000.exr'}")
    return carpeta, float(reg.get("borde_px", BORDE_PX))


def leer_pase(carpeta: Path, t: int) -> tuple[np.ndarray, np.ndarray] | None:
    """(uv HxWx2 float32, índice HxW int16 con -1 fuera de la cobertura) del cuadro t, o None si no hay EXR."""
    ruta = carpeta / f"frame_{t:05d}.exr"
    if not ruta.exists():
        return None
    f = OpenEXR.InputFile(str(ruta))
    dw = f.header()["dataWindow"]
    ew, eh = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    r, g, b, a = (np.frombuffer(c, np.float32).reshape(eh, ew) for c in f.channels("RGBA", _FLOAT))
    f.close()
    idx = np.where((a > 0.999) & (b > -0.5), np.rint(b), -1).astype(np.int16)
    return np.dstack([r, g]), idx


def escala_y_signo(uv: np.ndarray, m: np.ndarray) -> tuple[float, float]:
    """Unidades de uv por píxel del pase (mediana de sqrt|det J|) y signo de v para que Y crezca hacia abajo."""
    du_y, du_x = np.gradient(uv[..., 0].astype(np.float64))
    dv_y, dv_x = np.gradient(uv[..., 1].astype(np.float64))
    det = du_x * dv_y - du_y * dv_x
    m1 = cv2.erode(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    s = float(np.median(np.sqrt(np.abs(det[m1]))))
    sv = -1.0 if np.median(det[m1]) < 0 else 1.0
    return s, sv


class Pase:
    """Normaliza el pase por plano y arma la textura RGBA (X, Y, peso, índice) que lee el shader.

    Por plano k, en su cuadro de referencia (el primero donde cubre >= 2 % de la imagen):
      X = u / (s_k * H) - ox_k,   Y = sv_k * v / (s_k * H) - oy_k
    con s_k = uv por píxel y H = alto del pase: X, Y quedan en altos de pantalla, como (q - 0.5) * A en geometry().
    El desfase (ox, oy) hace que en el centroide del plano X, Y coincidan con la coordenada de pantalla en el
    cuadro de referencia, así el patrón del plano arranca alineado con el de fuera.
    """

    def __init__(self, carpeta: Path, frames: int, out_h: int, borde_px: float = BORDE_PX) -> None:
        self.carpeta, self.out_h, self.borde_px = carpeta, out_h, borde_px
        self.params: dict[int, dict] = {}
        primero = leer_pase(carpeta, 0)
        if primero is None:
            raise FileNotFoundError(f"No está {carpeta / 'frame_00000.exr'}")
        self.h, self.w = primero[1].shape
        for t in range(frames):
            p = leer_pase(carpeta, t)
            if p is None:
                break
            uv, idx = p
            for k in (int(v) for v in np.unique(idx) if v >= 0):
                if k in self.params or k >= MAX_PLANOS:
                    continue
                m = idx == k
                if m.mean() < 0.02:
                    continue
                s, sv = escala_y_signo(uv, m)
                ys, xs = np.nonzero(m)
                aspect = self.w / self.h
                sc = (((xs.mean() + 0.5) / self.w - 0.5) * aspect, (ys.mean() + 0.5) / self.h - 0.5)
                um, vm = float(uv[..., 0][m].mean()), float(uv[..., 1][m].mean())
                self.params[k] = dict(ref=t, s=s, sv=sv, ox=um / (s * self.h) - sc[0],
                                      oy=sv * vm / (s * self.h) - sc[1], cobertura_ref=round(float(m.mean()), 4))
        if not self.params:
            raise ValueError("El pase no tiene ningún plano con cobertura suficiente.")

    def profundidades_ref(self, leer_profundidad, dep_w: int, dep_h: int, invert: bool) -> list[float]:
        """Profundidad media (con invert aplicado, como depthAt) de cada plano en su cuadro de referencia.

        leer_profundidad(t) devuelve la profundidad normalizada del cuadro t como array dep_h x dep_w.
        """
        d_ref = [0.5] * MAX_PLANOS
        for k, q in self.params.items():
            d = leer_profundidad(q["ref"])
            _, idx = leer_pase(self.carpeta, q["ref"])
            m = cv2.resize((idx == k).astype(np.uint8), (dep_w, dep_h), interpolation=cv2.INTER_NEAREST) > 0
            v = float(d[m].mean()) if m.any() else 0.5
            d_ref[k] = 1.0 - v if invert else v
            q["d_ref"] = round(d_ref[k], 4)
        return d_ref

    def textura(self, t: int) -> tuple[np.ndarray, np.ndarray]:
        """RGBA float32 (X, Y, peso, índice) y el índice crudo del cuadro t; sin EXR, todo fuera (w = -1)."""
        out = np.zeros((self.h, self.w, 4), np.float32)
        out[..., 3] = -1.0
        p = leer_pase(self.carpeta, t)
        if p is None:
            return out, np.full((self.h, self.w), -1, np.int16)
        uv, idx = p
        for k, q in self.params.items():
            m = idx == k
            out[..., 0][m] = uv[..., 0][m] / (q["s"] * self.h) - q["ox"]
            out[..., 1][m] = q["sv"] * uv[..., 1][m] / (q["s"] * self.h) - q["oy"]
            out[..., 3][m] = k
        dentro = out[..., 3] >= 0
        # rampa del borde con la zona sin pase (no entre dos planos): distancia en píxeles de salida
        dist = cv2.distanceTransform(dentro.astype(np.uint8), cv2.DIST_L2, 5) * (self.out_h / self.h)
        x = np.clip(dist / max(self.borde_px, 1e-3), 0.0, 1.0)
        out[..., 2] = np.where(dentro, x * x * (3.0 - 2.0 * x), 0.0)
        return out, idx
