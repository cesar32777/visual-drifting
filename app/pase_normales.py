"""Pase de normales (Visual acuity enhancement, ADR 0005): lectura y textura para el shader.

Contrato en disco (lo escribe cualquier modelo de normales; las provisionales salen de herramientas/normales/):
  <dir>/frame_NNNNN.png  una por cuadro del video (N desde 0, 5 cifras; una foto tiene solo frame_00000.png).
                         PNG RGB de 16 bits (se acepta 8), valor = n * 0,5 + 0,5 con n la normal de superficie en
                         la cámara de ese cuadro: x a la derecha, y hacia arriba, z hacia la cámara. (0, 0, 0)
                         (gris medio) = sin normal: cielo o fuera de lo que el modelo sabe. Cualquier tamaño con
                         el aspecto del clip; el shader la lee en la coordenada de la imagen.
  <dir>/normales.json    opcional: {"modelo": "...", "tamano": [ancho, alto], "cuadros": n}.
  <dir>/vista.mp4        solo video, para la vista previa: los mismos cuadros en H.264 8 bits a los fps del clip
                         (herramientas/normales/registrar.py lo arma). La foto usa frame_00000.png.
En el item se registra en meta.json como {"normales": {"dir": "<carpeta>"}} (relativa al item o absoluta). Sin esa
clave el relieve no hace nada.

El shader lo lee como sampler2D (u_nrm) con mipmaps en la unidad UNIDAD; sin pase, u_nrm se queda en la unidad 0
(como u_pos sin pase de posición) y u_nrmOn = 0.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

UNIDAD = 6      # 0-1 imagen y profundidad, 2 pase UV, 3-4 pase de posición, 5 campo del eco


def carpeta_del_item(item_dir: Path, meta: dict) -> Path | None:
    reg = meta.get("normales")
    if not isinstance(reg, dict) or not reg.get("dir"):
        return None
    p = Path(reg["dir"])
    p = p if p.is_absolute() else item_dir / p
    if not (p / "frame_00000.png").is_file():
        raise FileNotFoundError(f"Al pase de normales registrado le falta {p / 'frame_00000.png'}")
    return p


def leer_cuadro(path: Path) -> np.ndarray:
    """El PNG tal cual: BGR uint16 (o uint8), filas de arriba abajo. La textura lo lee normalizado y con el orden
    de canales cambiado (swizzle), así no hay conversión en la CPU."""
    import cv2

    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if im is None or im.ndim != 3 or im.shape[2] < 3:
        raise ValueError(f"No es un PNG RGB de normales: {path}")
    return np.ascontiguousarray(im[..., :3])


class PaseNormales:
    """Lee un cuadro por adelantado en otro hilo (decodificar un PNG de 16 bits de 1280 × 720 tarda ~50 ms)."""

    def __init__(self, carpeta: Path):
        from concurrent.futures import ThreadPoolExecutor

        self.carpeta = carpeta
        self.cuadros = sorted(carpeta.glob("frame_*.png"))
        primero = leer_cuadro(self.cuadros[0])
        self.h, self.w = primero.shape[:2]
        self.dtype = "nu2" if primero.dtype == np.uint16 else "nu1"
        self._hilo = ThreadPoolExecutor(1)
        self._actual = (0, primero)
        self._sig = (1, self._hilo.submit(leer_cuadro, self.cuadros[min(1, len(self.cuadros) - 1)]))

    def textura(self, i: int) -> np.ndarray:
        """Cuadro i (el último si el pase tiene menos), BGR contiguo, y pide el siguiente."""
        i = min(max(i, 0), len(self.cuadros) - 1)
        if self._actual[0] != i:
            im = self._sig[1].result() if self._sig[0] == i else leer_cuadro(self.cuadros[i])
            self._actual = (i, im)
            j = min(i + 1, len(self.cuadros) - 1)
            self._sig = (j, self._hilo.submit(leer_cuadro, self.cuadros[j]))
        return self._actual[1]

    def resumen(self) -> dict:
        return {"dir": str(self.carpeta), "tamano": [self.w, self.h], "cuadros": len(self.cuadros)}


def atar(ctx, prog, carpeta: Path | None):
    """Crea la textura del pase en la unidad UNIDAD y pone u_nrm, u_nrmOn y u_ntexel. Devuelve (pase, textura) o
    (None, None) sin pase."""
    import moderngl

    def poner(k, v):
        if k in prog:
            prog[k].value = v

    if carpeta is None:
        poner("u_nrmOn", 0.0)
        return None, None
    pase = PaseNormales(carpeta)
    tex = ctx.texture((pase.w, pase.h), 3, dtype=pase.dtype, alignment=1)
    tex.swizzle = "BGRA"                                  # el PNG llega en BGR (cv2)
    tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
    tex.repeat_x = tex.repeat_y = False
    tex.write(pase.textura(0).tobytes())
    tex.build_mipmaps()
    tex.use(location=UNIDAD)
    poner("u_nrm", UNIDAD)
    poner("u_nrmOn", 1.0)
    poner("u_ntexel", (1.0 / pase.w, 1.0 / pase.h))
    return pase, tex
