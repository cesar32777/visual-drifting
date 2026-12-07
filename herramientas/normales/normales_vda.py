"""Normales PROVISIONALES desde la profundidad de Video Depth Anything, con el contrato de app/pase_normales.py.

Solo para probar la plomería del relieve: la profundidad de VDA es lisa a escala de ladrillo, así que estas normales
salen en bloques y sin juntas. El pase de verdad lo dará un modelo de normales (se registra con registrar.py).

Por cuadro: disparidad del EXR -> profundidad z = 1 / disparidad -> punto 3D con una focal supuesta (ancho de la
imagen, ~53° horizontal; solo cambia la escala) -> normal = producto cruz de las diferencias centradas, hacia la
cámara. El cielo (disparidad < 5 % del máximo del cuadro) queda en (0, 0, 0). Prototipo:
D:/drifting-video/pruebas/2026-12-06-normales-video/normales_vda.py.

Uso (venv de la app, CPU, sin candado de GPU):
  D:/drifting-video/Video-Depth-Anything/.venv/Scripts/python.exe herramientas/normales/normales_vda.py \
      --item <carpeta del item> [--modelo vitb] [--salida <dir>] [--registrar]
Sin --salida escribe en <item>/normales_vda/. Con --registrar llama a registrar.py (vista.mp4 y meta.json).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import Imath
import numpy as np
import OpenEXR

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.library import load_meta  # noqa: E402


def leer_z(path: Path) -> np.ndarray:
    f = OpenEXR.InputFile(str(path))
    dw = f.header()["dataWindow"]
    w, h = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    return np.frombuffer(f.channel("Z", Imath.PixelType(Imath.PixelType.FLOAT)), np.float32).reshape(h, w)


def normales(Z: np.ndarray) -> np.ndarray:
    """Normal en la cámara (x der., y arriba, z hacia la cámara); (0, 0, 0) en el cielo."""
    H, W = Z.shape
    cielo = Z < 0.05 * Z.max()
    z = 1.0 / np.maximum(Z, 1e-3)
    fx = float(W)
    u, v = np.meshgrid(np.arange(W, dtype=np.float32) - W / 2, np.arange(H, dtype=np.float32) - H / 2)
    P = np.dstack([u / fx * z, v / fx * z, z]).astype(np.float32)        # x der., y abajo, z adelante
    dx = np.zeros_like(P)
    dy = np.zeros_like(P)
    dx[:, 1:-1] = P[:, 2:] - P[:, :-2]
    dy[1:-1] = P[2:] - P[:-2]
    n = np.cross(dy, dx)
    n /= np.linalg.norm(n, axis=2, keepdims=True) + 1e-12
    # hacia la cámara: contra el rayo de vista (dot(n, P) < 0). El signo de z no sirve: en el suelo y en los muros
    # vistos de canto z es casi 0 y el prototipo dejaba la mitad de las caras al revés.
    n[np.einsum("ijk,ijk->ij", n, P) > 0] *= -1
    n *= np.array([1.0, -1.0, -1.0], np.float32)                          # -> y arriba, z hacia la cámara
    n[cielo] = 0.0
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--item", required=True, type=Path)
    ap.add_argument("--modelo", default="vitb")
    ap.add_argument("--salida", type=Path, default=None)
    ap.add_argument("--registrar", action="store_true")
    a = ap.parse_args()
    item = a.item.resolve()
    meta = load_meta(item)
    dep = meta["depths"][a.modelo]
    exr_dir = Path(dep["exr_dir"])
    exr_dir = exr_dir if exr_dir.is_absolute() else item / exr_dir
    exrs = sorted(exr_dir.glob("*.exr"))
    if not exrs:
        raise FileNotFoundError(f"Sin EXR en {exr_dir}")
    salida = (a.salida or item / "normales_vda").resolve()
    salida.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    for i, p in enumerate(exrs):
        n = normales(leer_z(p))
        png = np.round((n * 0.5 + 0.5) * 65535.0).clip(0, 65535).astype(np.uint16)[..., ::-1]
        cv2.imwrite(str(salida / f"frame_{i:05d}.png"), png)
    h, w = n.shape[:2]
    info = {"modelo": f"vda_{a.modelo}_provisional", "tamano": [w, h], "cuadros": len(exrs),
            "fuente": str(exr_dir).replace("\\", "/"), "segundos": round(time.perf_counter() - t0, 1)}
    (salida / "normales.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False))
    if a.registrar:
        import subprocess
        subprocess.run([sys.executable, str(Path(__file__).with_name("registrar.py")), "--item", str(item),
                        "--dir", str(salida)], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
