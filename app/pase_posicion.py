"""Pase de posición para Geometry (ADR 0011): lectura, normalización por clip y texturas para el shader.

Contrato del pase (lo que escribe herramientas/posicion/render_malla.py):
  <dir>/posicion/frame_NNNNN.exr  RGB = XYZ en el mundo + desplazamiento_posicion, A = cobertura (0/1)
  <dir>/normal/frame_NNNNN.exr    RGB = normal en el mundo + desplazamiento_normal
  <dir>/render.json               los dos desplazamientos
Las cámaras por cuadro salen del camara.json del solve (camara.matrices_por_cuadro, matrix_world de Blender).

En el item, el pase se registra en meta.json como {"pase_posicion": {"dir": "<carpeta>", "solve": "<carpeta>"}}.
"dir" es la carpeta de render_malla.py y "solve" la que tiene camara.json (o la ruta del camara.json); las dos,
relativas al item o absolutas. Sin esa clave, el render sale como sin pase. Si el item tiene también "pase_uv",
gana el de posición.

Normalización (fija por clip, así el patrón queda pegado al mundo):
  - Las posiciones y normales se llevan a los ejes de la cámara del cuadro 0, con la convención del shader
    (x a la derecha, y hacia abajo, z hacia adelante): el triplanar queda alineado con la pantalla del cuadro 0.
  - Escala: P = (X - C0) * 1,2 * f / (H * ref), con ref = distancia mediana cámara-superficie del cuadro 0 (si el
    pase trae origen/, solo sobre los píxeles de malla, origen 0 y 64, no sobre el relleno VDA). Una
    pared de frente a la distancia ref lleva 1,2 * u_geoScale celdas por alto de pantalla, como el escorzo de
    geoPos() con D = 0,5.
  - D (fase, tono y pulsación del patrón) = clamp(0,5 * ref / |X - C0|, 0, 1): la distancia a la cámara del
    cuadro 0, no a la de cada cuadro, para que no cambie con el movimiento de la cámara.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import Imath
import numpy as np
import OpenEXR

ESCALA_PANTALLA = 1.2      # celdas por alto (por u_geoScale) de una pared de frente a la distancia de referencia
_FLOAT = Imath.PixelType(Imath.PixelType.FLOAT)


def _ruta(item_dir: Path, valor: str) -> Path:
    p = Path(valor)
    return p if p.is_absolute() else item_dir / p


def carpeta_del_item(item_dir: Path, meta: dict) -> tuple[Path, Path] | None:
    """(carpeta del pase, camara.json) registrados en meta.json, o None si no hay pase de posición."""
    reg = meta.get("pase_posicion")
    if not isinstance(reg, dict) or not reg.get("dir") or not reg.get("solve"):
        return None
    carpeta = _ruta(item_dir, reg["dir"])
    camara = _ruta(item_dir, reg["solve"])
    if camara.is_dir():
        camara = camara / "camara.json"
    for f in (carpeta / "render.json", carpeta / "posicion" / "frame_00000.exr",
              carpeta / "normal" / "frame_00000.exr", camara):
        if not f.is_file():
            raise FileNotFoundError(f"Al pase de posición registrado le falta {f}")
    return carpeta, camara


def _leer_rgba(ruta: Path) -> np.ndarray:
    f = OpenEXR.InputFile(str(ruta))
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    c = [np.frombuffer(x, np.float32).reshape(h, w) for x in f.channels("RGBA", _FLOAT)]
    f.close()
    return np.dstack(c)


class PasePosicion:
    """Arma por cuadro las dos texturas RGBA float que lee el shader:
    u_pos = (P.xyz normalizada en los ejes de la cámara 0, cobertura) y u_posN = (normal.xyz, D)."""

    def __init__(self, carpeta: Path, camara_json: Path) -> None:
        self.carpeta = carpeta
        info = json.loads((carpeta / "render.json").read_text(encoding="utf-8"))
        self.dp = float(info["desplazamiento_posicion"])
        self.dn = float(info["desplazamiento_normal"])
        cam = json.loads(camara_json.read_text(encoding="utf-8"))
        M0 = np.array(cam["camara"]["matrices_por_cuadro"][0], np.float64)
        self.f = float(cam["camara"]["focal_px"])
        self.C0 = M0[:3, 3]
        # mundo -> cámara 0 de Blender (x der., y arriba, z atrás) -> shader (x der., y abajo, z adelante)
        self.R = (M0[:3, :3] * np.array([1.0, -1.0, -1.0])).T
        p0 = _leer_rgba(carpeta / "posicion" / "frame_00000.exr")
        self.h, self.w = p0.shape[:2]
        v = p0[..., 3] > 0.5
        if v.mean() < 0.01:
            raise ValueError("El pase de posición no cubre ni el 1 % del cuadro 0.")
        # Con relleno (origen/ de relleno_vda.py), ref sale solo de la malla (origen 0 = malla, 64 = cierre de huecos):
        # el relleno VDA es lo lejano y bajaría ref, y el patrón saldría más denso que sobre la malla sola.
        self.ref_de = "cobertura"
        og = carpeta / "origen" / "frame_00000.png"
        if og.is_file():
            o = cv2.imread(str(og), cv2.IMREAD_UNCHANGED)
            m = v & ((o == 0) | (o == 64))
            if m.any():
                v, self.ref_de = m, "malla (origen 0 y 64)"
        dist = np.linalg.norm(p0[..., :3][v].astype(np.float64) - self.dp - self.C0, axis=1)
        self.ref = float(np.median(dist))
        self.escala = ESCALA_PANTALLA * self.f / (self.h * self.ref)

    def resumen(self) -> dict:
        return {"dir": str(self.carpeta), "ref_distancia": round(self.ref, 4), "ref_de": self.ref_de,
                "escala": round(self.escala, 6), "focal_px": self.f, "tamano": [self.w, self.h]}

    def texturas(self, t: int) -> tuple[np.ndarray, np.ndarray]:
        """(u_pos, u_posN) RGBA float32 del cuadro t; sin EXR, todo fuera de la cobertura."""
        rp = self.carpeta / "posicion" / f"frame_{t:05d}.exr"
        rn = self.carpeta / "normal" / f"frame_{t:05d}.exr"
        pos = np.zeros((self.h, self.w, 4), np.float32)
        nrm = np.zeros((self.h, self.w, 4), np.float32)
        if not rp.exists() or not rn.exists():
            return pos, nrm
        P = _leer_rgba(rp)
        N = _leer_rgba(rn)
        v = P[..., 3] > 0.5
        X = P[..., :3][v].astype(np.float64) - self.dp - self.C0
        n = (N[..., :3][v].astype(np.float64) - self.dn) @ self.R.T
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        pos[v, :3] = (X @ self.R.T) * self.escala
        pos[v, 3] = 1.0
        nrm[v, :3] = n
        nrm[v, 3] = np.clip(0.5 * self.ref / np.maximum(np.linalg.norm(X, axis=1), 1e-9), 0.0, 1.0)
        return pos, nrm


# Vista previa (T39): la UI dibuja la malla del pase reducida (herramientas/posicion/malla_vista_previa.py, en
# <pase>/vista_previa/) con la cámara de cada cuadro y aplica en su shader la misma normalización que texturas().
CARPETA_VISTA = "vista_previa"
_vistas: dict[tuple, dict] = {}


def vista_previa(carpeta: Path, camara_json: Path) -> dict:
    """Lo que necesita la vista previa para dibujar el pase: cámaras por cuadro (mundo -> cámara de Blender, filas
    de 3×4), intrínsecos, normalización por clip (C0, R, escala y ref de PasePosicion) y la malla reducida.
    "malla" es None si todavía no se generó."""
    bin_ = carpeta / CARPETA_VISTA / "malla.bin"
    clave = (str(carpeta), str(camara_json), bin_.stat().st_mtime if bin_.is_file() else 0.0)
    if clave in _vistas:
        return _vistas[clave]
    pos = PasePosicion(carpeta, camara_json)
    cam = json.loads(camara_json.read_text(encoding="utf-8"))["camara"]
    vistas = []
    for m in cam["matrices_por_cuadro"]:
        M = np.array(m, np.float64)
        Rt = M[:3, :3].T                       # mundo -> cámara de Blender (x der., y arriba, z atrás)
        vistas.append(np.hstack([Rt, (-Rt @ M[:3, 3])[:, None]]).ravel().tolist())
    malla = None
    if bin_.is_file() and (carpeta / CARPETA_VISTA / "malla.json").is_file():
        malla = json.loads((carpeta / CARPETA_VISTA / "malla.json").read_text(encoding="utf-8"))
    out = {
        "tamano": [pos.w, pos.h],
        "focal_px": pos.f,
        "principal_px": [float(x) for x in cam.get("principal_px", [pos.w / 2, pos.h / 2])],
        "vistas": vistas,
        "C0": pos.C0.tolist(),
        "R": pos.R.ravel().tolist(),
        "escala": pos.escala,
        "ref": pos.ref,
        "malla": malla,
    }
    _vistas[clave] = out
    return out
