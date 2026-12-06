"""Campo del eco de contornos (Symmetrical texture repetition, ADR 0005): lectura y texturas para el shader.

Lo arma herramientas/piezas/campo_eco.py (piezas de SAM 2 -> distancia al borde de pieza más cercano):
  <dir>/campo.json   modo ("mundo" con pase de posición, "imagen" en una foto), tamano [ancho, alto, capas],
                     min y max de cada eje de la rejilla (mundo: acimut, elevación, ln r alrededor de la cámara 0)
  <dir>/campo.bin    float16, orden C [capas][filas][columnas]
En el item se registra en meta.json como {"campo_eco": {"dir": "<carpeta>"}} (relativa al item o absoluta). Sin esa
clave el eco no dibuja nada. El campo del mundo vale solo con el pase de posición con el que se armó.

El shader lo lee como sampler3D (u_strCampo) en la unidad UNIDAD, que queda siempre ocupada (sin campo, con una
textura de 1 × 1 × 1): dos samplers de distinto tipo en la misma unidad son un error de GL al dibujar.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

UNIDAD = 5      # 0-1 imagen y profundidad, 2 pase UV, 3-4 pase de posición


def carpeta_del_item(item_dir: Path, meta: dict) -> Path | None:
    reg = meta.get("campo_eco")
    if not isinstance(reg, dict) or not reg.get("dir"):
        return None
    p = Path(reg["dir"])
    p = p if p.is_absolute() else item_dir / p
    for f in (p / "campo.json", p / "campo.bin"):
        if not f.is_file():
            raise FileNotFoundError(f"Al campo del eco registrado le falta {f}")
    return p


def leer(carpeta: Path) -> tuple[dict, np.ndarray]:
    info = json.loads((carpeta / "campo.json").read_text(encoding="utf-8"))
    w, h, d = (int(x) for x in info["tamano"])
    datos = np.fromfile(carpeta / "campo.bin", np.float16)
    if datos.size != w * h * d:
        raise ValueError(f"campo.bin no tiene el tamaño de campo.json ({datos.size} contra {w}×{h}×{d})")
    return info, datos.reshape(d, h, w)


def uniformes(info: dict | None, con_pase: bool) -> dict:
    """u_strModo, u_strMin y u_strMax. El campo del mundo sin pase de posición no se puede leer: queda apagado."""
    if info is None or (info["modo"] == "mundo" and not con_pase):
        return {"u_strModo": 0.0, "u_strMin": (0.0, 0.0, 0.0), "u_strMax": (1.0, 1.0, 1.0)}
    return {"u_strModo": 1.0 if info["modo"] == "mundo" else 2.0,
            "u_strMin": tuple(float(x) for x in info["min"]), "u_strMax": tuple(float(x) for x in info["max"])}


def atar(ctx, prog, carpeta: Path | None, con_pase: bool) -> dict | None:
    """Sube el campo (o la textura vacía) a la unidad UNIDAD y pone sus uniformes. Devuelve el resumen o None."""
    import moderngl

    info = None
    if carpeta is not None:
        info, datos = leer(carpeta)
        w, h, d = (int(x) for x in info["tamano"])
        tex = ctx.texture3d((w, h, d), 1, np.ascontiguousarray(datos).tobytes(), dtype="f2", alignment=1)
    else:
        tex = ctx.texture3d((1, 1, 1), 1, np.zeros(1, np.float16).tobytes(), dtype="f2", alignment=1)
    tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
    tex.repeat_x = tex.repeat_y = tex.repeat_z = False
    tex.use(location=UNIDAD)
    vals = {"u_strCampo": UNIDAD, **uniformes(info, con_pase)}
    for k, v in vals.items():
        if k in prog:
            prog[k].value = v
    if info is None:
        return None
    return {"dir": str(carpeta), "modo": info["modo"], "tamano": info["tamano"], "activo": vals["u_strModo"] > 0}
