"""Offline GPU render worker using moderngl and drifting_core.glsl -> H.264/AAC MP4."""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0

import Imath
import moderngl
import numpy as np
import OpenEXR
from PIL import Image, ImageOps

from app import campo_eco, pase_normales
from app.config import CHECKPOINTS, DEFAULT_SETTINGS, QUALITY, SHADERS_DIR
from app.library import load_meta, save_meta_atomic
from app.pase_posicion import PasePosicion
from app.pase_posicion import carpeta_del_item as carpeta_posicion_del_item
from app.pase_uv import Pase, carpeta_del_item

_VS_SRC = """#version 330 core
in vec2 a_pos;
out vec2 v_uv;
void main() {
  v_uv = vec2(a_pos.x * 0.5 + 0.5, 0.5 - a_pos.y * 0.5);
  gl_Position = vec4(a_pos, 0.0, 1.0);
}
"""


def emit(payload: dict) -> None:
    """Write a single JSON-line message to stdout and flush immediately."""
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def emit_progress(
    stage: str,
    percent: float,
    message: str,
    eta_s: float | None = None,
) -> None:
    """Emit a structured progress event."""
    emit(
        {
            "type": "progress",
            "stage": stage,
            "percent": round(max(0.0, min(100.0, percent)), 1),
            "message": message,
            "eta_s": round(eta_s, 1) if eta_s is not None and eta_s >= 0.0 else None,
        }
    )


def _coerce_bool(val: object) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        norm = val.strip().lower()
        if norm in {"1", "true", "yes", "on"}:
            return True
        if norm in {"0", "false", "no", "off", ""}:
            return False
    raise ValueError(f"Invalid boolean setting value: {val!r}")


_DEFAULTS = DEFAULT_SETTINGS


def _parse_settings(raw_arg: str) -> dict:
    stripped = raw_arg.strip()
    if not stripped.startswith("{") and len(stripped) < 260:
        cand = Path(stripped)
        if cand.is_file():
            stripped = cand.read_text(encoding="utf-8")
    parsed = json.loads(stripped)
    if not isinstance(parsed, dict):
        raise ValueError("Settings JSON must be an object")

    merged = dict(_DEFAULTS)
    for key, default_val in _DEFAULTS.items():
        if key not in parsed:
            continue
        val = parsed[key]
        if isinstance(default_val, bool):
            merged[key] = _coerce_bool(val)
        else:
            fval = float(val)
            if not math.isfinite(fval):
                raise ValueError(f"Non-finite setting value for {key}: {val!r}")
            merged[key] = fval
    return merged


def _exr_size(path: Path) -> tuple[int, int]:
    inp = OpenEXR.InputFile(str(path))
    try:
        dw = inp.header()["dataWindow"]
        return (dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1)
    finally:
        inp.close()


def _read_exr_norm(
    path: Path,
    dep_w: int,
    dep_h: int,
    d_min: np.float32,
    d_span: np.float32,
) -> bytes:
    inp = OpenEXR.InputFile(str(path))
    try:
        raw = inp.channel("Z", Imath.PixelType(Imath.PixelType.FLOAT))
    finally:
        inp.close()
    arr = np.frombuffer(raw, dtype=np.float32)
    if arr.size != dep_w * dep_h:
        raise RuntimeError(
            f"EXR resolution mismatch in {path.name}: expected {dep_w * dep_h}, got {arr.size}"
        )
    norm = np.clip((arr - d_min) / d_span, np.float32(0.0), np.float32(1.0))
    return np.ascontiguousarray(norm, dtype=np.float32).tobytes()


def _read_exact(stream, n: int) -> bytes:
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _start_stderr_drain(pipe, sink: list[bytes]) -> threading.Thread:
    def _drain() -> None:
        for chunk in iter(lambda: pipe.read(4096), b""):
            sink.append(chunk)

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    return t


def _set_uniform(prog: moderngl.Program, name: str, value) -> None:
    if name in prog:
        prog[name].value = value


def _default_output_path(item_dir: Path, model: str) -> Path:
    renders_dir = item_dir / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    cand = renders_dir / f"render_{model}_{stamp}.mp4"
    suffix = 2
    while cand.exists():
        cand = renders_dir / f"render_{model}_{stamp}_{suffix}.mp4"
        suffix += 1
    return cand


def _build_writer_cmd(
    out_w: int,
    out_h: int,
    fps: float,
    out_path: Path,
    audio_source: Path | None,
    calidad: str = "estandar",
) -> list[str]:
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{out_w}x{out_h}",
        "-r",
        f"{fps}",
        "-i",
        "pipe:0",
    ]
    if audio_source is not None:
        cmd += ["-i", str(audio_source), "-map", "0:v:0", "-map", "1:a:0"]
    # "edicion" (T34): 4:4:4 conserva el croma del patrón saturado; 4:2:0 lo lava y bajar el crf casi no ayuda.
    crf, pix_fmt = ("12", "yuv444p") if calidad == "edicion" else ("17", "yuv420p")
    cmd += ["-vf", "vflip", "-c:v", "libx264", "-crf", crf, "-preset", "medium", "-pix_fmt", pix_fmt]
    if audio_source is not None:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        cmd += ["-an"]
    cmd += ["-movflags", "+faststart", str(out_path)]
    return cmd


def _capa_paths(out_path: Path, formato: str) -> tuple[Path, Path]:
    """(fondo sin Geometry .mp4, capa de Geometry: carpeta de PNG o .mov) junto al MP4 horneado."""
    fondo = out_path.with_name(f"{out_path.stem}_sin_geometry.mp4")
    capa = out_path.with_name(f"{out_path.stem}_geometry" + (".mov" if formato == "prores" else ""))
    return fondo, capa


def _build_capa_cmd(out_w: int, out_h: int, fps: float, formato: str, capa: Path) -> list[str]:
    """Capa de Geometry (ADR 0003): RGBA recto, secuencia PNG o ProRes 4444 con alfa."""
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{out_w}x{out_h}", "-r", f"{fps}", "-i", "pipe:0",
        "-vf", "vflip",
    ]
    if formato == "prores":
        cmd += ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
                "-alpha_bits", "16", "-vendor", "apl0", str(capa)]
    else:
        capa.mkdir(parents=True, exist_ok=True)
        cmd += ["-c:v", "png", "-pix_fmt", "rgba", "-start_number", "0", str(capa / "capa_%05d.png")]
    return cmd


def _configure_program_static(
    prog: moderngl.Program,
    settings: dict,
    tex_w: int,
    tex_h: int,
    dep_w: int,
    dep_h: int,
    parallax: float,
) -> None:
    steps, sub = QUALITY["max"]
    _set_uniform(prog, "u_tex", 0)
    _set_uniform(prog, "u_depth", 1)
    _set_uniform(prog, "u_steps", steps)
    _set_uniform(prog, "u_sub", sub)
    _set_uniform(prog, "u_fix", 1.0)
    _set_uniform(prog, "u_view", 0)
    _set_uniform(prog, "u_invert", 1.0 if settings["invert"] else 0.0)
    _set_uniform(prog, "u_melt", float(settings["melt"]))
    _set_uniform(prog, "u_speed", float(settings["speed"]))
    _set_uniform(prog, "u_breath", float(settings["breath"]))
    _set_uniform(prog, "u_scale", float(settings["scale"]))
    _set_uniform(prog, "u_shape", float(settings["shape"]))
    _set_uniform(prog, "u_depthAmt", float(settings["depthAmt"]))
    _set_uniform(prog, "u_parallax", parallax)
    for key in ("geoAmt", "geoScale", "geoSpeed", "geoColor", "geoDetail", "geoPulse", "geoFuse", "geoSurf", "geoHex", "geoKal", "geoPersp"):
        _set_uniform(prog, f"u_{key}", float(settings[key]))
    # Color shifting (ADR 0010)
    for key in ("csAmt", "csPeriod", "csZones", "csPhase"):
        _set_uniform(prog, f"u_{key}", float(settings[key]))
    # Color replacement
    for key in ("crAmt", "crPal", "crKeep", "crCycles", "crCover", "crEpisode", "crCalm"):
        _set_uniform(prog, f"u_{key}", float(settings[key]))
    # Environmental patterning
    for key in ("epAmt", "epScale", "epGrain", "epGray", "epEpisode", "epCalm"):
        _set_uniform(prog, f"u_{key}", float(settings[key]))
    # Visual acuity enhancement (filtro de relieve de la imagen), Forma (normales) y Respiración (T87)
    for key in ("rlAmt", "rlScale", "rlLight", "nfAmt", "nfScale", "nfLight", "rspAmt", "rspPeriod", "rspZones"):
        _set_uniform(prog, f"u_{key}", float(settings[key]))
    # Symmetrical texture repetition (eco de contornos)
    for key in ("strAmt", "strSpacing", "strReach", "strFringe", "strGrow"):
        _set_uniform(prog, f"u_{key}", float(settings[key]))
    # Melting y Flowing (ADR 0010)
    for key in ("mlAmt", "mlStripes", "mlPeriod", "mlTravel", "mlHoriz", "mlDir", "mlNear", "mlDepthPh",
                "flAmt", "flScale", "flTwist", "flTwistSpeed", "flEpisode", "flCalm"):
        _set_uniform(prog, f"u_{key}", float(settings[key]))
    # Visual acuity suppression y Diffraction (bloque de lente, ADR 0005)
    for key in ("vaAmt", "vaEpisode", "vaCalm", "dfAmt", "dfWidth", "dfThresh"):
        _set_uniform(prog, f"u_{key}", float(settings[key]))
    _set_uniform(prog, "u_aspect", float(tex_w) / float(tex_h))
    _set_uniform(prog, "u_texel", (1.0 / float(tex_w), 1.0 / float(tex_h)))
    _set_uniform(prog, "u_dtexel", (1.0 / float(dep_w), 1.0 / float(dep_h)))
    _set_uniform(prog, "u_lod", max(0.0, math.log2(max(tex_w, tex_h) / 256.0)))
    _set_uniform(prog, "u_dlod", max(0.0, math.log2(max(dep_w, dep_h) / 160.0)))
    _set_uniform(prog, "u_dfine", max(0.0, math.log2(max(dep_w, dep_h) / 768.0)))


def _make_textures_and_fbo(
    ctx: moderngl.Context,
    tex_w: int,
    tex_h: int,
    dep_w: int,
    dep_h: int,
    out_w: int,
    out_h: int,
):
    tex_color = ctx.texture((tex_w, tex_h), 3, alignment=1)
    tex_color.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
    tex_color.repeat_x = False
    tex_color.repeat_y = False

    tex_depth = ctx.texture((dep_w, dep_h), 1, dtype="f4", alignment=1)
    tex_depth.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
    tex_depth.repeat_x = False
    tex_depth.repeat_y = False

    fbo = ctx.simple_framebuffer((out_w, out_h), components=3)
    return tex_color, tex_depth, fbo


def _render_video(
    ctx: moderngl.Context,
    prog: moderngl.Program,
    vao: moderngl.VertexArray,
    meta: dict,
    source_path: Path,
    exr_files: list[Path],
    d_min: np.float32,
    d_span: np.float32,
    settings: dict,
    out_path: Path,
    max_frames: int | None,
    pase_info: tuple[Path, float] | None = None,
    pase_out: dict | None = None,
    capa_formato: str | None = None,
    calidad: str = "estandar",
    posicion_info: tuple[Path, Path] | None = None,
    posicion_out: dict | None = None,
    normales: tuple | None = None,
) -> tuple[int, int, float, int]:
    src_w = int(meta["width"])
    src_h = int(meta["height"])
    out_w = src_w & ~1
    out_h = src_h & ~1
    if out_w < 2 or out_h < 2:
        raise ValueError(f"Invalid video dimensions: {src_w}x{src_h}")

    fps = float(meta.get("fps") or 30.0)
    dep_w, dep_h = _exr_size(exr_files[0])
    tex_color, tex_depth, fbo = _make_textures_and_fbo(
        ctx, out_w, out_h, dep_w, dep_h, out_w, out_h
    )
    _configure_program_static(prog, settings, out_w, out_h, dep_w, dep_h, parallax=0.0)
    tex_color.use(location=0)
    tex_depth.use(location=1)

    expected_total = int(meta.get("frame_count") or len(exr_files) or 1)
    if max_frames is not None:
        expected_total = min(expected_total, max_frames) if expected_total > 0 else max_frames
    expected_total = max(1, expected_total)

    # Pase de posición (ADR 0011): Geometry se tiende en triplanar sobre la posición y la normal del mundo.
    # Si está, gana sobre el pase UV (que no se carga); sin él, u_posOn queda en 0.
    pos = None
    tex_pos = tex_pos_n = None
    if posicion_info is not None:
        emit_progress("loading", 2.0, "Leyendo el pase de posición...")
        pos = PasePosicion(*posicion_info)
        if (pos.w, pos.h) != (out_w, out_h):
            raise ValueError(f"El pase de posición ({pos.w}x{pos.h}) no tiene el tamaño del clip ({out_w}x{out_h}).")
        tex_pos = ctx.texture((pos.w, pos.h), 4, dtype="f4", alignment=1)
        tex_pos_n = ctx.texture((pos.w, pos.h), 4, dtype="f4", alignment=1)
        for unidad, tx in ((3, tex_pos), (4, tex_pos_n)):
            tx.filter = (moderngl.NEAREST, moderngl.NEAREST)   # sin mezclar posiciones a través de una silueta
            tx.repeat_x = False
            tx.repeat_y = False
            tx.use(location=unidad)
        _set_uniform(prog, "u_pos", 3)
        _set_uniform(prog, "u_posN", 4)
        _set_uniform(prog, "u_posOn", 1.0)
        pase_info = None
        if posicion_out is not None:
            posicion_out.update(pos.resumen())
    else:
        _set_uniform(prog, "u_posOn", 0.0)

    # Pase UV (ADR 0009): Geometry lee el (u, v) de cada plano; sin pase, u_paseOn queda en 0.
    pase = None
    tex_pase = None
    if pase_info is not None:
        emit_progress("loading", 2.0, "Leyendo el pase UV...")
        pase = Pase(pase_info[0], expected_total, out_h, pase_info[1])
        if abs(pase.w / pase.h - out_w / out_h) > 1e-3:
            raise ValueError(f"El pase UV ({pase.w}x{pase.h}) no tiene el aspecto del clip ({out_w}x{out_h}).")

        def _profundidad(t: int) -> np.ndarray:
            raw = _read_exr_norm(exr_files[min(t, len(exr_files) - 1)], dep_w, dep_h, d_min, d_span)
            return np.frombuffer(raw, np.float32).reshape(dep_h, dep_w)

        d_ref = pase.profundidades_ref(_profundidad, dep_w, dep_h, bool(settings["invert"]))
        tex_pase = ctx.texture((pase.w, pase.h), 4, dtype="f4", alignment=1)
        tex_pase.filter = (moderngl.NEAREST, moderngl.NEAREST)   # el índice de plano no se interpola
        tex_pase.repeat_x = False
        tex_pase.repeat_y = False
        tex_pase.use(location=2)
        _set_uniform(prog, "u_pase", 2)
        _set_uniform(prog, "u_paseD", tuple(d_ref))
        _set_uniform(prog, "u_paseOn", 1.0)
        if pase_out is not None:
            pase_out.update({"dir": str(pase_info[0]), "borde_px": pase_info[1], "planos": pase.params})
    else:
        _set_uniform(prog, "u_paseOn", 0.0)

    cmd_in = ["ffmpeg", "-v", "error", "-i", str(source_path)]
    if out_w != src_w or out_h != src_h:
        cmd_in += ["-vf", f"scale={out_w}:{out_h}"]
    cmd_in += ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]

    audio_src = source_path if meta.get("has_audio") else None
    cmd_out = _build_writer_cmd(out_w, out_h, fps, out_path, audio_src, calidad)

    emit_progress("loading", 4.0, f"Iniciando render {out_w}×{out_h} a {fps} fps...")
    proc_in = subprocess.Popen(
        cmd_in,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_NO_WINDOW,
    )
    proc_out = subprocess.Popen(
        cmd_out,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=_NO_WINDOW,
    )
    in_err: list[bytes] = []
    out_err: list[bytes] = []
    t_in_err = _start_stderr_drain(proc_in.stderr, in_err)
    t_out_err = _start_stderr_drain(proc_out.stderr, out_err)

    # Capa de Geometry (ADR 0003): además del horneado, el fondo con Geometry apagado (MP4) y la
    # capa RGBA que puesta encima lo reconstruye. Dos pasadas más por cuadro, solo con la opción.
    extras: list[tuple[subprocess.Popen, list[bytes], threading.Thread]] = []
    fbo_capa = None
    if capa_formato is not None:
        fondo_path, capa_path = _capa_paths(out_path, capa_formato)
        fbo_capa = ctx.simple_framebuffer((out_w, out_h), components=4)
        for cmd in (_build_writer_cmd(out_w, out_h, fps, fondo_path, audio_src, calidad),
                    _build_capa_cmd(out_w, out_h, fps, capa_formato, capa_path)):
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
            err: list[bytes] = []
            extras.append((p, err, _start_stderr_drain(p.stderr, err)))

    frame_bytes = out_w * out_h * 3
    rendered = 0
    stopped_early = False
    t_loop = time.perf_counter()

    try:
        assert proc_in.stdout is not None
        assert proc_out.stdin is not None
        while max_frames is None or rendered < max_frames:
            raw_rgb = _read_exact(proc_in.stdout, frame_bytes)
            if not raw_rgb:
                break
            if len(raw_rgb) != frame_bytes:
                raise RuntimeError(
                    f"Truncated frame from ffmpeg reader at frame {rendered}: "
                    f"expected {frame_bytes} bytes, got {len(raw_rgb)}"
                )

            exr_path = exr_files[min(rendered, len(exr_files) - 1)]
            norm_depth = _read_exr_norm(exr_path, dep_w, dep_h, d_min, d_span)

            tex_color.write(raw_rgb)
            tex_color.build_mipmaps()
            tex_depth.write(norm_depth)
            tex_depth.build_mipmaps()
            if pase is not None:
                tex_pase.write(np.ascontiguousarray(pase.textura(rendered)[0]).tobytes())
            if pos is not None:
                t_pos, t_pos_n = pos.texturas(rendered)
                tex_pos.write(t_pos.tobytes())
                tex_pos_n.write(t_pos_n.tobytes())
            if normales is not None and normales[0] is not None:
                normales[1].write(normales[0].textura(rendered).tobytes())
                normales[1].build_mipmaps()

            _set_uniform(prog, "u_time", float(rendered) / fps)
            fbo.use()
            vao.render(moderngl.TRIANGLES)
            out_bytes = fbo.read(components=3, alignment=1)
            proc_out.stdin.write(out_bytes)
            if fbo_capa is not None:
                _set_uniform(prog, "u_geoAmt", 0.0)          # fondo: el mismo cuadro sin Geometry
                vao.render(moderngl.TRIANGLES)
                extras[0][0].stdin.write(fbo.read(components=3, alignment=1))
                _set_uniform(prog, "u_geoAmt", float(settings["geoAmt"]))
                _set_uniform(prog, "u_capa", 1)
                fbo_capa.use()
                vao.render(moderngl.TRIANGLES)
                extras[1][0].stdin.write(fbo_capa.read(components=4, alignment=1))
                _set_uniform(prog, "u_capa", 0)

            rendered += 1
            if rendered == 1 or rendered % 10 == 0 or rendered == expected_total:
                frac = min(1.0, rendered / expected_total)
                elapsed = time.perf_counter() - t_loop
                eta = (elapsed / rendered) * max(0, expected_total - rendered)
                emit_progress(
                    "rendering",
                    5.0 + 93.0 * frac,
                    f"Renderizando cuadro {rendered}/{expected_total}...",
                    eta_s=eta,
                )

        if max_frames is not None and rendered >= max_frames:
            stopped_early = True

        emit_progress("finalizing", 99.0, "Cerrando MP4...")
        proc_out.stdin.close()
        for p, _, _ in extras:
            p.stdin.close()
        proc_in.stdout.close()
    except Exception:
        for p, _, _ in extras:
            p.kill()
            p.wait()
        proc_in.kill()
        proc_out.kill()
        proc_in.wait()
        proc_out.wait()
        t_in_err.join(timeout=2.0)
        t_out_err.join(timeout=2.0)
        raise

    if stopped_early and proc_in.poll() is None:
        proc_in.terminate()
    rc_in = proc_in.wait()
    rc_out = proc_out.wait()
    t_in_err.join(timeout=5.0)
    t_out_err.join(timeout=5.0)

    if not stopped_early and rc_in != 0:
        msg = b"".join(in_err).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg reader failed (code {rc_in}): {msg}")
    if rc_out != 0:
        msg = b"".join(out_err).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg writer failed (code {rc_out}): {msg}")
    for p, err, t_err in extras:
        rc = p.wait()
        t_err.join(timeout=5.0)
        if rc != 0:
            msg = b"".join(err).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"ffmpeg writer (capa de Geometry) failed (code {rc}): {msg}")
    if rendered == 0:
        raise RuntimeError("No frames were rendered from input video")

    return out_w, out_h, fps, rendered


def _render_photo(
    ctx: moderngl.Context,
    prog: moderngl.Program,
    vao: moderngl.VertexArray,
    source_path: Path,
    exr_files: list[Path],
    d_min: np.float32,
    d_span: np.float32,
    settings: dict,
    out_path: Path,
    max_frames: int | None,
    calidad: str = "estandar",
) -> tuple[int, int, float, int]:
    emit_progress("loading", 4.0, "Cargando foto y mapa de profundidad EXR...")
    with Image.open(source_path) as im:
        pil_rgb = ImageOps.exif_transpose(im).convert("RGB")
        orig_w, orig_h = pil_rgb.size
        max_tex = int(ctx.info.get("GL_MAX_TEXTURE_SIZE", 4096))
        if max(orig_w, orig_h) > max_tex:
            tex_scale = max_tex / float(max(orig_w, orig_h))
            pil_rgb = pil_rgb.resize(
                (max(2, round(orig_w * tex_scale)), max(2, round(orig_h * tex_scale))),
                Image.Resampling.LANCZOS,
            )
        img_bytes = np.ascontiguousarray(np.asarray(pil_rgb, dtype=np.uint8)).tobytes()
        tex_w, tex_h = pil_rgb.size

    scale = 1920.0 / float(max(orig_w, orig_h))
    out_w = max(2, int(round(orig_w * scale)) & ~1)
    out_h = max(2, int(round(orig_h * scale)) & ~1)

    fps = 30.0
    total_frames = max_frames if max_frames is not None else max(1, round(float(settings["photoDuration"]) * fps))

    dep_w, dep_h = _exr_size(exr_files[0])
    norm_depth = _read_exr_norm(exr_files[0], dep_w, dep_h, d_min, d_span)

    tex_color, tex_depth, fbo = _make_textures_and_fbo(
        ctx, tex_w, tex_h, dep_w, dep_h, out_w, out_h
    )
    tex_color.write(img_bytes)
    tex_color.build_mipmaps()
    tex_depth.write(norm_depth)
    tex_depth.build_mipmaps()

    _configure_program_static(
        prog,
        settings,
        tex_w,
        tex_h,
        dep_w,
        dep_h,
        parallax=float(settings["parallax"]),
    )
    tex_color.use(location=0)
    tex_depth.use(location=1)

    cmd_out = _build_writer_cmd(out_w, out_h, fps, out_path, audio_source=None, calidad=calidad)
    proc_out = subprocess.Popen(
        cmd_out,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=_NO_WINDOW,
    )
    out_err: list[bytes] = []
    t_out_err = _start_stderr_drain(proc_out.stderr, out_err)

    t_loop = time.perf_counter()
    try:
        assert proc_out.stdin is not None
        for i in range(total_frames):
            _set_uniform(prog, "u_time", float(i) / fps)
            fbo.use()
            vao.render(moderngl.TRIANGLES)
            proc_out.stdin.write(fbo.read(components=3, alignment=1))

            done_n = i + 1
            if done_n == 1 or done_n % 10 == 0 or done_n == total_frames:
                frac = done_n / total_frames
                elapsed = time.perf_counter() - t_loop
                eta = (elapsed / done_n) * (total_frames - done_n)
                emit_progress(
                    "rendering",
                    5.0 + 93.0 * frac,
                    f"Renderizando cuadro {done_n}/{total_frames}...",
                    eta_s=eta,
                )

        emit_progress("finalizing", 99.0, "Cerrando MP4...")
        proc_out.stdin.close()
    except Exception:
        proc_out.kill()
        proc_out.wait()
        t_out_err.join(timeout=2.0)
        raise

    rc_out = proc_out.wait()
    t_out_err.join(timeout=5.0)
    if rc_out != 0:
        msg = b"".join(out_err).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg writer failed (code {rc_out}): {msg}")

    return out_w, out_h, fps, total_frames


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render final Visual Drifting MP4 via moderngl + ffmpeg."
    )
    parser.add_argument("--item-dir", required=True, type=Path, help="Path to videos/<item_id>")
    parser.add_argument(
        "--model",
        required=True,
        choices=sorted(CHECKPOINTS.keys()),
        help="Depth model key to use (vits or vitb)",
    )
    parser.add_argument(
        "--settings-json",
        required=True,
        help="JSON settings string or path to a JSON settings file",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional custom MP4 output path (default: <item_dir>/renders/render_<model>_<ts>.mp4)",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Optional cap on rendered frame count (for smoke tests)",
    )
    parser.add_argument(
        "--capa-geometry",
        choices=("png", "prores"),
        default=None,
        help="Además del MP4 horneado: <stem>_sin_geometry.mp4 y la capa de Geometry con alfa "
             "(<stem>_geometry/capa_NNNNN.png o <stem>_geometry.mov ProRes 4444). Solo video. ADR 0003.",
    )
    parser.add_argument(
        "--calidad",
        choices=("estandar", "edicion"),
        default="estandar",
        help="estandar: H.264 4:2:0 crf 17, abre en cualquier reproductor. edicion: H.264 4:4:4 crf 12, conserva "
             "el color del patrón para editar (no todos los reproductores lo abren). Aplica también al fondo de "
             "--capa-geometry. ADR 0003.",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    t0 = time.perf_counter()
    out_path: Path | None = None
    ctx: moderngl.Context | None = None

    try:
        if args.max_frames is not None and args.max_frames < 1:
            raise ValueError("--max-frames must be >= 1")

        item_dir = args.item_dir.resolve()
        meta = load_meta(item_dir)
        kind = meta.get("kind")
        if kind not in {"video", "photo"}:
            raise ValueError(f"Unsupported item kind in meta.json: {kind!r}")

        depths = meta.get("depths") or {}
        depth_info = depths.get(args.model)
        if not isinstance(depth_info, dict) or not depth_info.get("ready"):
            raise RuntimeError(
                f"Depth for model {args.model!r} is not ready in {item_dir / 'meta.json'}"
            )

        exr_dir = item_dir / depth_info["exr_dir"]
        exr_files = sorted(exr_dir.glob("*.exr"))
        if not exr_files:
            raise FileNotFoundError(f"No EXR depth files found in {exr_dir}")

        source_path = item_dir / meta["source_file"]
        if not source_path.is_file():
            raise FileNotFoundError(f"Source file not found: {source_path}")

        settings = _parse_settings(args.settings_json)
        if args.capa_geometry is not None:
            if kind != "video":
                raise ValueError("--capa-geometry solo está implementado para video")
            if float(settings["geoAmt"]) <= 0.0:
                raise ValueError("--capa-geometry pide Geometry encendido (geoAmt > 0)")
        d_min = np.float32(depth_info["d_min"])
        d_max = np.float32(depth_info["d_max"])
        d_span = np.float32(max(1e-6, float(d_max - d_min)))

        out_path = (
            args.output.resolve()
            if args.output is not None
            else _default_output_path(item_dir, args.model).resolve()
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)

        fs_core = (SHADERS_DIR / "drifting_core.glsl").read_text(encoding="utf-8")
        ctx = moderngl.create_standalone_context()
        prog = ctx.program(vertex_shader=_VS_SRC, fragment_shader="#version 330 core\n" + fs_core)
        quad = np.array(
            [-1.0, -1.0, 1.0, -1.0, -1.0, 1.0, -1.0, 1.0, 1.0, -1.0, 1.0, 1.0],
            dtype="f4",
        )
        vbo = ctx.buffer(quad.tobytes())
        vao = ctx.simple_vertex_array(prog, vbo, "a_pos")
        # Campo del eco de contornos (Symmetrical texture repetition): una textura 3D para todo el clip. El del mundo
        # se lee con el pase de posición, que solo se carga en video.
        con_pase = kind == "video" and carpeta_posicion_del_item(item_dir, meta) is not None
        campo_used = campo_eco.atar(ctx, prog, campo_eco.carpeta_del_item(item_dir, meta), con_pase)
        # Pase de normales (Forma (normales)): solo se carga con ese efecto encendido; sin pase, u_nrmOn = 0 y no hace
        # nada. Visual acuity enhancement no lo usa.
        normales = pase_normales.atar(
            ctx, prog, pase_normales.carpeta_del_item(item_dir, meta) if float(settings["nfAmt"]) > 0 else None)
        normales_used = normales[0].resumen() if normales[0] is not None else None

        pase_used: dict = {}
        posicion_used: dict = {}
        if kind == "video":
            out_w, out_h, fps, frames_rendered = _render_video(
                ctx,
                prog,
                vao,
                meta,
                source_path,
                exr_files,
                d_min,
                d_span,
                settings,
                out_path,
                args.max_frames,
                carpeta_del_item(item_dir, meta),
                pase_used,
                args.capa_geometry,
                args.calidad,
                carpeta_posicion_del_item(item_dir, meta),
                posicion_used,
                normales,
            )
        else:
            out_w, out_h, fps, frames_rendered = _render_photo(
                ctx,
                prog,
                vao,
                source_path,
                exr_files,
                d_min,
                d_span,
                settings,
                out_path,
                args.max_frames,
                args.calidad,
            )

        elapsed_s = round(time.perf_counter() - t0, 2)

        capa_info = None
        if args.capa_geometry is not None:
            fondo_path, capa_path = _capa_paths(out_path, args.capa_geometry)
            capa_info = {"formato": args.capa_geometry, "fondo": str(fondo_path), "capa": str(capa_path)}
            try:
                capa_info = {"formato": args.capa_geometry,
                             "fondo": fondo_path.relative_to(item_dir).as_posix(),
                             "capa": capa_path.relative_to(item_dir).as_posix()}
            except ValueError:
                pass

        try:
            rel_file = out_path.relative_to(item_dir).as_posix()
            in_item_dir = True
        except ValueError:
            rel_file = None
            in_item_dir = False

        render_entry = None
        if in_item_dir and rel_file is not None:
            render_entry = {
                "id": out_path.stem,
                "file": rel_file,
                "model": args.model,
                "width": out_w,
                "height": out_h,
                "fps": fps,
                "frames": frames_rendered,
                "elapsed_s": elapsed_s,
                "settings": settings,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            if pase_used:
                render_entry["pase_uv"] = pase_used
            if posicion_used:
                render_entry["pase_posicion"] = posicion_used
            if capa_info:
                render_entry["capa_geometry"] = capa_info
            if campo_used:
                render_entry["campo_eco"] = campo_used
            if normales_used:
                render_entry["normales"] = normales_used
            if args.calidad != "estandar":
                render_entry["calidad"] = args.calidad
            fresh_meta = load_meta(item_dir)
            renders_list = fresh_meta.setdefault("renders", [])
            renders_list[:] = [r for r in renders_list if r.get("file") != rel_file]
            renders_list.append(render_entry)
            save_meta_atomic(item_dir, fresh_meta)

        emit_progress("finalizing", 100.0, "Render completado.")
        emit(
            {
                "type": "done",
                "result": {
                    "output": str(out_path),
                    "file": rel_file,
                    "model": args.model,
                    "width": out_w,
                    "height": out_h,
                    "fps": fps,
                    "frames": frames_rendered,
                    "elapsed_s": elapsed_s,
                    "render": render_entry,
                    "pase_uv": pase_used or None,
                    **({"pase_posicion": posicion_used} if posicion_used else {}),
                    **({"capa_geometry": capa_info} if capa_info else {}),
                    **({"campo_eco": campo_used} if campo_used else {}),
                    **({"normales": normales_used} if normales_used else {}),
                },
            }
        )
        return 0
    except Exception as exc:
        if out_path is not None and out_path.is_file():
            try:
                out_path.unlink()
            except OSError:
                pass
        emit({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
        return 1
    finally:
        if ctx is not None:
            try:
                ctx.release()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
