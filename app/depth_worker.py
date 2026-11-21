"""GPU worker that estimates depth via Video Depth Anything and exports EXRs + preview media."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

# CRITICAL on Windows: torch MUST be imported before numpy, cv2, OpenEXR, decord, or PIL
# to avoid WinError 1114 in c10.dll when loading xformers/CUDA extensions.
import torch
import torch.nn.functional as F

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import Imath
import numpy as np
import OpenEXR
from PIL import Image, ImageOps
from torchvision.transforms import Compose

from app.config import CHECKPOINTS, MODEL_CONFIGS, VDA_REPO
from app.library import load_meta, save_meta_atomic

_REAL_STDOUT = sys.stdout
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0


def emit(payload: dict) -> None:
    """Write a single JSON-line message to stdout and flush immediately."""
    _REAL_STDOUT.write(json.dumps(payload, ensure_ascii=False) + "\n")
    _REAL_STDOUT.flush()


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


def _write_exr_z(path: Path, depth: np.ndarray) -> None:
    arr = np.ascontiguousarray(depth, dtype=np.float32)
    h, w = arr.shape
    header = OpenEXR.Header(w, h)
    header["channels"] = {"Z": Imath.Channel(Imath.PixelType(Imath.PixelType.FLOAT))}
    exr_file = OpenEXR.OutputFile(str(path), header)
    try:
        exr_file.writePixels({"Z": arr.tobytes()})
    finally:
        exr_file.close()


def _prepare_exr_dir(exr_dir: Path) -> None:
    exr_dir.mkdir(parents=True, exist_ok=True)
    for old_file in exr_dir.glob("*.exr"):
        old_file.unlink()


def _load_vda_model(model_name: str, device: str):
    if str(VDA_REPO) not in sys.path:
        sys.path.insert(0, str(VDA_REPO))

    ckpt_path = CHECKPOINTS[model_name]
    if not ckpt_path.is_file():
        raise FileNotFoundError(f"Checkpoint not found for {model_name}: {ckpt_path}")

    with contextlib.redirect_stdout(sys.stderr):
        from video_depth_anything.video_depth import VideoDepthAnything

        cfg = MODEL_CONFIGS[model_name]
        model = VideoDepthAnything(**cfg, metric=False)
        state = torch.load(str(ckpt_path), map_location="cpu")
        model.load_state_dict(state, strict=True)
        model = model.to(device).eval()
    return model


def _process_video(
    item_dir: Path,
    meta: dict,
    model_name: str,
    model,
    device: str,
    max_res: int,
) -> dict:
    with contextlib.redirect_stdout(sys.stderr):
        import video_depth_anything.video_depth as vda_mod
        from utils.dc_utils import read_video_frames

        source_path = item_dir / meta["source_file"]
        emit_progress("loading", 5.0, "Decodificando cuadros del video...")
        frames, detected_fps = read_video_frames(str(source_path), -1, -1, max_res)

    if frames is None or len(frames) == 0:
        raise RuntimeError(f"No frames decoded from {source_path}")

    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()

    orig_tqdm = vda_mod.tqdm

    def _progress_tqdm(iterable, *args, **kwargs):
        items = list(iterable)
        total = max(1, len(items))
        t_start = time.perf_counter()
        for idx, val in enumerate(items):
            pct = 10.0 + 55.0 * (idx / total)
            elapsed = time.perf_counter() - t_start
            eta = (elapsed / idx) * (total - idx) if idx > 0 else None
            emit_progress(
                "depth",
                pct,
                f"Estimando profundidad (bloque {idx + 1}/{total})...",
                eta_s=eta,
            )
            yield val

    vda_mod.tqdm = _progress_tqdm
    try:
        with contextlib.redirect_stdout(sys.stderr):
            depths, fps = model.infer_video_depth(
                frames,
                detected_fps,
                input_size=518,
                device=device,
                fp32=False,
            )
    finally:
        vda_mod.tqdm = orig_tqdm

    vram_peak_mib = (
        round(torch.cuda.max_memory_allocated() / (1024 * 1024), 1)
        if device == "cuda"
        else 0.0
    )

    n_frames, frame_h, frame_w = depths.shape
    d_min = float(np.min(depths))
    d_max = float(np.max(depths))
    if not np.isfinite(d_min) or not np.isfinite(d_max):
        raise RuntimeError("Depth inference produced non-finite values")
    if d_max <= d_min:
        d_max = d_min + 1e-6
    d_span = d_max - d_min

    depth_root = item_dir / f"depth_{model_name}"
    exr_dir = depth_root / "exr"
    _prepare_exr_dir(exr_dir)

    t_exr = time.perf_counter()
    for i in range(n_frames):
        _write_exr_z(exr_dir / f"frame_{i:05d}.exr", depths[i])
        if i == 0 or (i + 1) % 20 == 0 or (i + 1) == n_frames:
            frac = (i + 1) / n_frames
            elapsed_exr = time.perf_counter() - t_exr
            eta = (elapsed_exr / (i + 1)) * (n_frames - i - 1) if i > 0 else None
            emit_progress(
                "saving",
                65.0 + 20.0 * frac,
                f"Guardando EXR {i + 1}/{n_frames}...",
                eta_s=eta,
            )

    pw = int(frames.shape[2]) & ~1
    ph = int(frames.shape[1]) & ~1
    if pw < 2 or ph < 2:
        raise RuntimeError(f"Invalid video dimensions for packing: {frames.shape[2]}x{frames.shape[1]}")

    pack_fps = float(fps) if fps and fps > 0 else float(meta.get("fps") or 30.0)
    preview_rel = f"depth_{model_name}/preview_packed.mp4"
    preview_path = item_dir / preview_rel
    preview_path.parent.mkdir(parents=True, exist_ok=True)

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
        f"{pw}x{ph * 2}",
        "-r",
        f"{pack_fps}",
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "fast",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(preview_path),
    ]

    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=_NO_WINDOW,
    )
    stderr_chunks: list[bytes] = []

    def _drain_stderr() -> None:
        assert proc.stderr is not None
        for chunk in iter(lambda: proc.stderr.read(4096), b""):
            stderr_chunks.append(chunk)

    drain_thread = threading.Thread(target=_drain_stderr, daemon=True)
    drain_thread.start()

    t_pack = time.perf_counter()
    try:
        assert proc.stdin is not None
        for i in range(n_frames):
            rgb_top = frames[i, :ph, :pw]
            d_norm = np.clip((depths[i, :ph, :pw] - d_min) / d_span, 0.0, 1.0)
            d_u8 = (d_norm * 255.0).round().astype(np.uint8)
            d_rgb = np.repeat(d_u8[:, :, None], 3, axis=2)
            packed = np.ascontiguousarray(np.vstack((rgb_top, d_rgb)))
            proc.stdin.write(packed.tobytes())

            if i == 0 or (i + 1) % 20 == 0 or (i + 1) == n_frames:
                frac = (i + 1) / n_frames
                elapsed_pack = time.perf_counter() - t_pack
                eta = (elapsed_pack / (i + 1)) * (n_frames - i - 1) if i > 0 else None
                emit_progress(
                    "packing",
                    85.0 + 15.0 * frac,
                    f"Empaquetando vista previa {i + 1}/{n_frames}...",
                    eta_s=eta,
                )
        proc.stdin.close()
    except Exception:
        proc.kill()
        proc.wait()
        drain_thread.join(timeout=2.0)
        raise

    returncode = proc.wait()
    drain_thread.join(timeout=5.0)
    if returncode != 0:
        err_msg = b"".join(stderr_chunks).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg packing failed (code {returncode}): {err_msg}")

    return {
        "ready": True,
        "model": model_name,
        "preview_file": preview_rel,
        "exr_dir": f"depth_{model_name}/exr",
        "width": int(frame_w),
        "height": int(frame_h),
        "frame_count": int(n_frames),
        "d_min": d_min,
        "d_max": d_max,
        "vram_peak_mib": vram_peak_mib,
    }


def _process_photo(
    item_dir: Path,
    meta: dict,
    model_name: str,
    model,
    device: str,
) -> dict:
    with contextlib.redirect_stdout(sys.stderr):
        import cv2
        from video_depth_anything.util.transform import NormalizeImage, PrepareForNet, Resize

    source_path = item_dir / meta["source_file"]
    emit_progress("loading", 8.0, "Cargando imagen...")
    with Image.open(source_path) as im:
        pil_rgb = ImageOps.exif_transpose(im).convert("RGB")
        img_rgb = np.asarray(pil_rgb, dtype=np.uint8)

    frame_height, frame_width = img_rgb.shape[:2]
    input_size = 518
    ratio = max(frame_height, frame_width) / min(frame_height, frame_width)
    if ratio > 1.78:
        input_size = int(input_size * 1.777 / ratio)
        input_size = round(input_size / 14) * 14

    transform = Compose(
        [
            Resize(
                width=input_size,
                height=input_size,
                resize_target=False,
                keep_aspect_ratio=True,
                ensure_multiple_of=14,
                resize_method="lower_bound",
                image_interpolation_method=cv2.INTER_CUBIC,
            ),
            NormalizeImage(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
            PrepareForNet(),
        ]
    )

    if device == "cuda":
        torch.cuda.reset_peak_memory_stats()

    emit_progress("depth", 20.0, "Estimando profundidad de la foto...")
    sample = transform({"image": img_rgb.astype(np.float32) / 255.0})["image"]
    cur_input = torch.from_numpy(sample).unsqueeze(0).unsqueeze(0).to(device)

    with contextlib.redirect_stdout(sys.stderr):
        with torch.no_grad():
            with torch.autocast(device_type=device, enabled=(device == "cuda")):
                depth = model.forward(cur_input)
        depth = depth.to(torch.float32)
        depth = F.interpolate(
            depth,
            size=(frame_height, frame_width),
            mode="bilinear",
            align_corners=True,
        )
        depth_np = depth[0, 0].cpu().numpy().astype(np.float32)

    vram_peak_mib = (
        round(torch.cuda.max_memory_allocated() / (1024 * 1024), 1)
        if device == "cuda"
        else 0.0
    )

    d_min = float(np.min(depth_np))
    d_max = float(np.max(depth_np))
    if not np.isfinite(d_min) or not np.isfinite(d_max):
        raise RuntimeError("Depth inference produced non-finite values")
    if d_max <= d_min:
        d_max = d_min + 1e-6

    depth_root = item_dir / f"depth_{model_name}"
    exr_dir = depth_root / "exr"
    _prepare_exr_dir(exr_dir)

    emit_progress("saving", 75.0, "Guardando mapa EXR float32...")
    _write_exr_z(exr_dir / "frame_00000.exr", depth_np)

    emit_progress("packing", 90.0, "Generando vista previa de profundidad...")
    preview_rel = f"depth_{model_name}/preview_depth.png"
    preview_path = item_dir / preview_rel
    preview_path.parent.mkdir(parents=True, exist_ok=True)
    d_norm = np.clip((depth_np - d_min) / (d_max - d_min), 0.0, 1.0)
    gray_u8 = (d_norm * 255.0).round().astype(np.uint8)
    Image.fromarray(gray_u8, mode="L").save(preview_path)
    emit_progress("packing", 100.0, "Profundidad lista.")

    return {
        "ready": True,
        "model": model_name,
        "preview_file": preview_rel,
        "exr_dir": f"depth_{model_name}/exr",
        "width": int(frame_width),
        "height": int(frame_height),
        "frame_count": 1,
        "d_min": d_min,
        "d_max": d_max,
        "vram_peak_mib": vram_peak_mib,
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Estimate per-frame or photo depth with Video Depth Anything."
    )
    parser.add_argument("--item-dir", required=True, type=Path, help="Path to videos/<item_id>")
    parser.add_argument(
        "--model",
        required=True,
        choices=sorted(CHECKPOINTS.keys()),
        help="Model key (vits or vitb)",
    )
    parser.add_argument(
        "--max-res",
        type=int,
        default=1280,
        help="Maximum resolution along longest side for video inference (default: 1280)",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    t0 = time.perf_counter()
    try:
        item_dir = args.item_dir.resolve()
        meta = load_meta(item_dir)
        kind = meta.get("kind")
        if kind not in {"video", "photo"}:
            raise ValueError(f"Unsupported item kind in meta.json: {kind!r}")

        device = "cuda" if torch.cuda.is_available() else "cpu"
        emit_progress("loading", 2.0, f"Cargando modelo {args.model} en {device.upper()}...")
        model = _load_vda_model(args.model, device)

        if kind == "video":
            depth_info = _process_video(item_dir, meta, args.model, model, device, args.max_res)
        else:
            depth_info = _process_photo(item_dir, meta, args.model, model, device)

        elapsed_s = round(time.perf_counter() - t0, 2)
        depth_info["elapsed_s"] = elapsed_s

        fresh_meta = load_meta(item_dir)
        fresh_meta.setdefault("depths", {})[args.model] = depth_info
        fresh_meta["active_model"] = args.model
        save_meta_atomic(item_dir, fresh_meta)

        emit(
            {
                "type": "done",
                "result": {
                    "model": args.model,
                    "depth_info": depth_info,
                    "vram_peak_mib": depth_info["vram_peak_mib"],
                    "elapsed_s": elapsed_s,
                },
            }
        )
        return 0
    except Exception as exc:
        emit({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
