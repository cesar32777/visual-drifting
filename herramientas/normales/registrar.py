"""Registra un pase de normales en un item (contrato en app/pase_normales.py) y arma su vista previa.

Comprueba que la carpeta tenga frame_00000.png (y en un video, un cuadro por cuadro del clip o avisa), arma
<dir>/vista.mp4 para la vista previa del navegador si el item es un video y escribe {"normales": {"dir": ...}} en su
meta.json. Sirve igual para las normales provisionales (normales_vda.py) que para las de un modelo.

Uso (venv de la app):
  D:/drifting-video/Video-Depth-Anything/.venv/Scripts/python.exe herramientas/normales/registrar.py \
      --item <carpeta del item> --dir <carpeta con frame_NNNNN.png> [--rehacer-vista]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.library import load_meta, save_meta_atomic  # noqa: E402
from app.pase_normales import carpeta_del_item  # noqa: E402


def vista(carpeta: Path, fps: float, rehacer: bool) -> Path:
    destino = carpeta / "vista.mp4"
    if destino.is_file() and not rehacer:
        return destino
    # yuv444 no lo abre Chrome; 4:2:0 a crf 12 basta para la vista previa (el render lee los PNG de 16 bits)
    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", f"{fps}", "-start_number", "0",
           "-i", str(carpeta / "frame_%05d.png"), "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
           "-c:v", "libx264", "-crf", "12", "-preset", "medium", "-movflags", "+faststart", str(destino)]
    subprocess.run(cmd, check=True)
    return destino


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--item", required=True, type=Path)
    ap.add_argument("--dir", required=True, type=Path)
    ap.add_argument("--rehacer-vista", action="store_true")
    a = ap.parse_args()
    item = a.item.resolve()
    meta = load_meta(item)
    reg = {"dir": str(a.dir.resolve()).replace("\\", "/")}
    carpeta = carpeta_del_item(item, {"normales": reg})       # FileNotFoundError si falta frame_00000.png
    n = len(list(carpeta.glob("frame_*.png")))
    resumen = {"cuadros": n}
    if meta.get("kind") == "video":
        esperados = int(meta.get("frame_count") or 0)
        if esperados and n < esperados:
            print(f"Aviso: {n} cuadros de normales para {esperados} del clip; los últimos repiten el último.")
        resumen["vista"] = str(vista(carpeta, float(meta.get("fps") or 30.0), a.rehacer_vista))
    meta["normales"] = reg
    save_meta_atomic(item, meta)
    print(json.dumps({"item": str(item), "normales": reg, **resumen}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
