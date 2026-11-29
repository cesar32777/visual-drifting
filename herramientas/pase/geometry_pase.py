"""Lado a lado del ADR 0009: Geometry sin pase (izquierda) y con el pase UV de Blender (derecha).

Era el prototipo que parcheaba el shader en memoria. Desde que el camino con pase vive en
app/shaders/drifting_core.glsl (geometryEn(..., plano), u_paseOn) y la normalización en app/pase_uv.py, solo arma
el MP4 lado a lado con el shader de la app: u_paseOn = 0 a la izquierda y 1 a la derecha. El render de la app
(app/render_worker.py) hace lo mismo con el pase registrado en meta.json ("pase_uv").

Contrato del pase (ADR 0006/0008): <pase>/uv/frame_00000.exr = cuadro 0 del video; R = u, G = v,
B = índice de plano, A = cobertura (fuera de los planos, A < 1 o B = -1).

Uso (python del venv de Video Depth Anything, desde la raíz del repo):
  python herramientas/pase/geometry_pase.py --item-dir <item> --pase <dir del pase> --frames 240 \
      --settings-json '{"geoAmt": 1.0}' --output <mp4> --cuadros <dir> --png 0 120 239
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import cv2
import moderngl
import numpy as np
from PIL import Image

from app.config import DEFAULT_SETTINGS, SHADERS_DIR
from app.library import load_meta
from app.render_worker import (
    _VS_SRC,
    _configure_program_static,
    _exr_size,
    _make_textures_and_fbo,
    _parse_settings,
    _read_exact,
    _read_exr_norm,
    _set_uniform,
)
from app.pase_uv import MAX_PLANOS, Pase
from herramientas.compensacion.geometry_compensado import _etiqueta


def superponer_mascara(img: np.ndarray, idx: np.ndarray, peso: np.ndarray) -> np.ndarray:
    """Tiñe cada plano con un color, marca la rampa del borde y dibuja los contornos."""
    colores = np.array([(255, 60, 60), (60, 200, 255), (90, 255, 90), (255, 200, 40),
                        (220, 90, 255), (255, 140, 0), (0, 255, 200), (255, 255, 255)], np.float32)
    h, w = img.shape[:2]
    idx = cv2.resize(idx.astype(np.int16), (w, h), interpolation=cv2.INTER_NEAREST)
    peso = cv2.resize(peso, (w, h), interpolation=cv2.INTER_LINEAR)
    out = img.astype(np.float32)
    for k in range(MAX_PLANOS):
        m = idx == k
        if m.any():
            out[m] = 0.55 * out[m] + 0.45 * colores[k]
            cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            cv2.drawContours(out, cs, -1, tuple(float(c) for c in colores[k]), 2)
    rampa = (peso > 0.0) & (peso < 0.999)
    out[rampa] = 0.5 * out[rampa] + 0.5 * np.array([255, 255, 255], np.float32)
    return np.clip(out, 0, 255).astype(np.uint8)


# ---------- main ----------

def _args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--item-dir", required=True, type=Path)
    p.add_argument("--pase", required=True, type=Path, help="carpeta de pase_uv.py (con uv/frame_XXXXX.exr)")
    p.add_argument("--model", default="vitb")
    p.add_argument("--frames", type=int, default=120)
    p.add_argument("--out-height", type=int, default=720, help="alto de cada mitad del MP4")
    p.add_argument("--borde-px", type=float, default=16.0, help="ancho de la mezcla en el borde (px de salida)")
    p.add_argument("--settings-json", default="{}", help="valores que pisan los de meta.json")
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--cuadros", type=Path, default=None, help="carpeta para los PNG sueltos")
    p.add_argument("--png", type=int, nargs="*", default=[], help="cuadros que se guardan como PNG")
    p.add_argument("--mascara-en", type=int, default=None, help="cuadro con la máscara de planos superpuesta")
    return p.parse_args()


def main() -> int:
    a = _args()
    item_dir = a.item_dir.resolve()
    meta = load_meta(item_dir)
    if meta.get("kind") != "video":
        raise SystemExit("Solo acepta clips de video.")
    info = meta["depths"][a.model]
    exr_files = sorted((item_dir / info["exr_dir"]).glob("*.exr"))
    d_min = np.float32(info["d_min"])
    d_span = np.float32(max(1e-6, float(info["d_max"]) - float(info["d_min"])))

    valores = dict(DEFAULT_SETTINGS)
    valores.update({k: v for k, v in (meta.get("settings") or {}).items() if k in DEFAULT_SETTINGS})
    valores.update(json.loads(a.settings_json))
    settings = _parse_settings(json.dumps(valores))

    src_w, src_h = int(meta["width"]) & ~1, int(meta["height"]) & ~1
    fps = float(meta.get("fps") or 30.0)
    out_h = a.out_height & ~1
    out_w = int(round(out_h * src_w / src_h)) & ~1
    dep_w, dep_h = _exr_size(exr_files[0])

    carpeta_uv = a.pase / "uv" if (a.pase / "uv").is_dir() else a.pase
    pase = Pase(carpeta_uv, a.frames, out_h, a.borde_px)
    if abs(pase.w / pase.h - src_w / src_h) > 1e-3:
        raise SystemExit(f"El pase ({pase.w}x{pase.h}) no tiene el aspecto del clip ({src_w}x{src_h}).")

    # profundidad de referencia de cada plano (con invert aplicado, como depthAt)
    def profundidad(t: int) -> np.ndarray:
        raw = _read_exr_norm(exr_files[min(t, len(exr_files) - 1)], dep_w, dep_h, d_min, d_span)
        return np.frombuffer(raw, np.float32).reshape(dep_h, dep_w)

    d_ref = pase.profundidades_ref(profundidad, dep_w, dep_h, settings["invert"])
    print(json.dumps({"pase": str(carpeta_uv), "tamano": [pase.w, pase.h], "planos": pase.params}), flush=True)

    # GL
    ctx = moderngl.create_standalone_context()
    fs_core = (SHADERS_DIR / "drifting_core.glsl").read_text(encoding="utf-8")
    prog = ctx.program(vertex_shader=_VS_SRC, fragment_shader="#version 330 core\n" + fs_core)
    quad = np.array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1], dtype="f4")
    vbo = ctx.buffer(quad.tobytes())
    vao = ctx.simple_vertex_array(prog, vbo, "a_pos")
    tex_color, tex_depth, fbo = _make_textures_and_fbo(ctx, src_w, src_h, dep_w, dep_h, out_w, out_h)
    tex_pase = ctx.texture((pase.w, pase.h), 4, dtype="f4", alignment=1)
    tex_pase.filter = (moderngl.NEAREST, moderngl.NEAREST)   # el índice de plano no se interpola
    tex_pase.repeat_x = tex_pase.repeat_y = False
    _configure_program_static(prog, settings, src_w, src_h, dep_w, dep_h, parallax=0.0)
    tex_color.use(location=0)
    tex_depth.use(location=1)
    tex_pase.use(location=2)
    _set_uniform(prog, "u_pase", 2)
    ausentes = [n for n in ("u_pase", "u_paseOn", "u_paseD") if n not in prog]
    if ausentes:
        raise SystemExit(f"Uniforms ausentes en el shader (¿geoAmt = 0?): {ausentes}")
    prog["u_paseD"].value = tuple(d_ref)

    def render(on: float) -> np.ndarray:
        prog["u_paseOn"].value = on
        fbo.use()
        vao.render(moderngl.TRIANGLES)
        buf = np.frombuffer(fbo.read(components=3, alignment=1), np.uint8)
        return buf.reshape(out_h, out_w, 3)[::-1]

    cmd_in = ["ffmpeg", "-v", "error", "-i", str(item_dir / meta["source_file"])]
    if (src_w, src_h) != (int(meta["width"]), int(meta["height"])):
        cmd_in += ["-vf", f"scale={src_w}:{src_h}"]
    cmd_in += ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    proc_in = subprocess.Popen(cmd_in, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    cmd_out = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{out_w * 2}x{out_h}", "-r", f"{fps}", "-i", "pipe:0",
               "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p",
               "-an", "-movflags", "+faststart", str(a.output)]
    proc_out = subprocess.Popen(cmd_out, stdin=subprocess.PIPE)
    if a.cuadros:
        a.cuadros.mkdir(parents=True, exist_ok=True)

    et_izq, et_der = _etiqueta("Geometry como hoy"), _etiqueta("Geometry con pase UV")
    frame_bytes = src_w * src_h * 3
    hechos = 0
    for i in range(a.frames):
        raw = _read_exact(proc_in.stdout, frame_bytes)
        if len(raw) != frame_bytes:
            break
        depth_bytes = _read_exr_norm(exr_files[min(i, len(exr_files) - 1)], dep_w, dep_h, d_min, d_span)
        tex_color.write(raw)
        tex_color.build_mipmaps()
        tex_depth.write(depth_bytes)
        tex_depth.build_mipmaps()
        rgba, idx = pase.textura(i)
        tex_pase.write(np.ascontiguousarray(rgba).tobytes())
        _set_uniform(prog, "u_time", float(i) / fps)

        izq = render(0.0)
        der = render(1.0)

        lado = np.concatenate([izq, der], axis=1)
        lado[8:8 + et_izq.shape[0], 8:8 + et_izq.shape[1]] = et_izq
        lado[8:8 + et_der.shape[0], out_w + 8:out_w + 8 + et_der.shape[1]] = et_der
        proc_out.stdin.write(np.ascontiguousarray(lado).tobytes())
        hechos += 1
        if a.cuadros and i in a.png:
            Image.fromarray(lado).save(a.cuadros / f"lado_{i:04d}.png")
        if a.cuadros and i == a.mascara_en:
            Image.fromarray(superponer_mascara(der, idx, rgba[..., 2])).save(a.cuadros / f"mascara_{i:04d}.png")

    proc_out.stdin.close()
    proc_in.kill()
    proc_in.wait()
    rc = proc_out.wait()
    ctx.release()
    if rc != 0:
        raise SystemExit(f"ffmpeg falló al escribir (código {rc}).")

    resumen = {"salida": str(a.output), "cuadros": hechos, "fps": fps, "borde_px": a.borde_px,
               "planos": pase.params, "settings": settings}
    a.output.with_suffix(".json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in resumen.items() if k != "settings"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
