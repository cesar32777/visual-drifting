"""Library storage, media probing, seeding, and per-item settings management."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageOps

from app.config import (
    DEFAULT_MODEL,
    DEFAULT_SETTINGS,
    IMAGE_EXTS,
    SEED_CLIPS,
    SEED_PHOTO,
    VIDEO_EXTS,
    VIDEOS_DIR,
    available_models,
    compute_warnings,
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0


def ensure_dirs() -> None:
    """Create the root media storage directory if it does not exist."""
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)


def _validate_item_id(item_id: str) -> Path:
    if (
        not isinstance(item_id, str)
        or not item_id
        or "/" in item_id
        or "\\" in item_id
        or ".." in item_id
        or "\x00" in item_id
    ):
        raise ValueError(f"Invalid item_id: {item_id!r}")
    root = VIDEOS_DIR.resolve()
    item_dir = (root / item_id).resolve()
    if item_dir.parent != root:
        raise ValueError(f"Invalid item_id path: {item_id!r}")
    return item_dir


def load_meta(item_dir: Path) -> dict:
    """Load meta.json from an item directory."""
    meta_path = item_dir / "meta.json"
    return json.loads(meta_path.read_text(encoding="utf-8"))


def save_meta_atomic(item_dir: Path, meta: dict) -> None:
    """Atomically write meta.json via a temporary sibling file and os.replace."""
    item_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = item_dir / "meta.json.tmp"
    tmp_path.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp_path, item_dir / "meta.json")


def _norm_rel(rel_path: str) -> str:
    return rel_path.replace("\\", "/").lstrip("/")


def decorate_item(meta: dict) -> dict:
    """Return a deep copy of meta enriched with warnings and media URLs."""
    out = copy.deepcopy(meta)
    item_id = out["id"]
    source_file = _norm_rel(out["source_file"])
    depths = out.get("depths") or {}
    renders = out.get("renders") or []

    render_urls: list[str] = []
    for r in renders:
        if isinstance(r, dict) and r.get("file"):
            rel = _norm_rel(str(r["file"]))
            r["file"] = rel
            r["url"] = f"/media/{item_id}/{rel}"
            render_urls.append(r["url"])

    depth_urls = {
        model: f"/media/{item_id}/{_norm_rel(str(info['preview_file']))}"
        for model, info in depths.items()
        if isinstance(info, dict) and info.get("ready") and info.get("preview_file")
    }

    out["warnings"] = compute_warnings(out)
    out["urls"] = {
        "source": f"/media/{item_id}/{source_file}",
        "depths": depth_urls,
        "renders": render_urls,
    }
    return out


def _parse_rate(rate_str: str | None) -> float | None:
    if not rate_str or rate_str in {"0/0", "N/A"}:
        return None
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        num = float(num_s)
        den = float(den_s)
        if num <= 0 or den <= 0:
            return None
        return round(num / den, 3)
    val = float(rate_str)
    return round(val, 3) if val > 0 else None


def _extract_rotation(video_stream: dict) -> int:
    for sd in video_stream.get("side_data_list") or []:
        if isinstance(sd, dict) and "rotation" in sd:
            try:
                return int(round(float(sd["rotation"])))
            except (TypeError, ValueError):
                pass
    rot_tag = (video_stream.get("tags") or {}).get("rotate")
    if rot_tag is not None:
        try:
            return int(round(float(rot_tag)))
        except (TypeError, ValueError):
            pass
    return 0


def probe_video(path: Path) -> dict:
    """Probe video stream dimensions, frame rate, duration, frame count, and audio presence."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path.name}: {proc.stderr.strip()}")

    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video_stream is None:
        raise ValueError(f"No video stream found in {path.name}")

    width = int(video_stream["width"])
    height = int(video_stream["height"])
    if abs(_extract_rotation(video_stream)) % 180 == 90:
        width, height = height, width

    fps = (
        _parse_rate(video_stream.get("avg_frame_rate"))
        or _parse_rate(video_stream.get("r_frame_rate"))
        or 30.0
    )

    raw_dur = video_stream.get("duration") or (data.get("format") or {}).get("duration")
    try:
        duration = max(0.0, float(raw_dur)) if raw_dur is not None else 0.0
    except (TypeError, ValueError):
        duration = 0.0

    raw_frames = video_stream.get("nb_frames")
    if raw_frames is not None and str(raw_frames).isdigit() and int(raw_frames) > 0:
        frame_count = int(raw_frames)
    else:
        frame_count = max(1, round(duration * fps)) if duration > 0 else 1

    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    return {
        "width": width,
        "height": height,
        "fps": fps,
        "frame_count": frame_count,
        "duration": round(duration, 2),
        "has_audio": has_audio,
    }


def probe_photo(path: Path) -> dict:
    """Probe photo dimensions after applying EXIF orientation."""
    with Image.open(path) as img:
        transposed = ImageOps.exif_transpose(img)
        width, height = transposed.size
    return {
        "width": int(width),
        "height": int(height),
        "fps": 30.0,
        "frame_count": 1,
        "duration": 0.0,
        "has_audio": False,
    }


def _file_fingerprint(path: Path) -> str:
    size = path.stat().st_size
    h = hashlib.sha1()
    h.update(f"{size}:".encode("ascii"))
    head_bytes = 2 * 1024 * 1024
    tail_bytes = 1024 * 1024
    with path.open("rb") as f:
        h.update(f.read(head_bytes))
        if size > head_bytes:
            f.seek(max(head_bytes, size - tail_bytes))
            h.update(f.read(tail_bytes))
    return h.hexdigest()


def _find_by_fingerprint(fingerprint: str) -> dict | None:
    if not VIDEOS_DIR.is_dir():
        return None
    for child in sorted(VIDEOS_DIR.iterdir()):
        meta_file = child / "meta.json"
        if not child.is_dir() or not meta_file.is_file():
            continue
        try:
            meta = load_meta(child)
        except Exception:
            continue
        stored_fp = meta.get("fingerprint")
        if stored_fp == fingerprint:
            return meta
        if stored_fp is None and meta.get("source_file"):
            src = child / meta["source_file"]
            if src.is_file() and _file_fingerprint(src) == fingerprint:
                return meta
    return None


def _unique_item_id(stem: str) -> str:
    base = _SLUG_RE.sub("-", stem.lower()).strip("-") or "item"
    candidate = base
    suffix = 2
    while (VIDEOS_DIR / candidate).exists():
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def import_file(src_path: str | Path) -> dict:
    """Import a video or photo into videos/<item_id>, deduplicating via fast fingerprint."""
    src = Path(src_path)
    if not src.is_file():
        raise FileNotFoundError(f"Source file not found: {src}")

    ext = src.suffix.lower()
    if ext in VIDEO_EXTS:
        kind = "video"
    elif ext in IMAGE_EXTS:
        kind = "photo"
    else:
        raise ValueError(f"Unsupported media extension: {ext!r}")

    ensure_dirs()
    fingerprint = _file_fingerprint(src)
    existing = _find_by_fingerprint(fingerprint)
    if existing is not None:
        return decorate_item(existing)

    item_id = _unique_item_id(src.stem)
    item_dir = VIDEOS_DIR / item_id
    item_dir.mkdir(parents=True, exist_ok=False)

    source_filename = f"source{ext}"
    dst = item_dir / source_filename
    try:
        shutil.copy2(src, dst)
        info = probe_video(dst) if kind == "video" else probe_photo(dst)
        models = available_models()
        active_model = models[0] if models else DEFAULT_MODEL
        meta = {
            "id": item_id,
            "kind": kind,
            "name": src.name,
            "source_file": source_filename,
            "width": info["width"],
            "height": info["height"],
            "fps": info["fps"],
            "frame_count": info["frame_count"],
            "duration": info["duration"],
            "has_audio": info["has_audio"],
            "active_model": active_model,
            "depths": {},
            "settings": copy.deepcopy(DEFAULT_SETTINGS),
            "renders": [],
            "fingerprint": fingerprint,
        }
        save_meta_atomic(item_dir, meta)
        return decorate_item(meta)
    except Exception:
        shutil.rmtree(item_dir, ignore_errors=True)
        raise


def list_items() -> list[dict]:
    """List all valid library items sorted with videos first and alphabetically by id."""
    ensure_dirs()
    items: list[dict] = []
    for child in VIDEOS_DIR.iterdir():
        meta_file = child / "meta.json"
        if not child.is_dir() or not meta_file.is_file():
            continue
        try:
            meta = load_meta(child)
            items.append(decorate_item(meta))
        except Exception:
            continue
    items.sort(key=lambda it: (0 if it.get("kind") == "video" else 1, str(it.get("id", ""))))
    return items


def ensure_seeded() -> list[dict]:
    """Seed library with initial test clips and photo when videos/ has no items yet."""
    ensure_dirs()
    existing = list_items()
    if not existing:
        for seed in [*SEED_CLIPS, SEED_PHOTO]:
            if seed.is_file():
                import_file(seed)
        existing = list_items()
    return existing


def get_item(item_id: str) -> dict:
    """Return a single decorated item by id, validating against path traversal."""
    item_dir = _validate_item_id(item_id)
    if not (item_dir / "meta.json").is_file():
        raise FileNotFoundError(f"Item not found: {item_id}")
    return decorate_item(load_meta(item_dir))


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


def save_settings(item_id: str, settings_dict: dict) -> dict:
    """Merge allowed slider/option settings into an item's meta.json and save atomically."""
    if not isinstance(settings_dict, dict):
        raise ValueError("settings_dict must be a JSON object")

    item_dir = _validate_item_id(item_id)
    if not (item_dir / "meta.json").is_file():
        raise FileNotFoundError(f"Item not found: {item_id}")

    meta = load_meta(item_dir)
    merged = {**DEFAULT_SETTINGS, **(meta.get("settings") or {})}
    for key, default_val in DEFAULT_SETTINGS.items():
        if key not in settings_dict:
            continue
        raw_val = settings_dict[key]
        if isinstance(default_val, bool):
            merged[key] = _coerce_bool(raw_val)
        else:
            fval = float(raw_val)
            if not math.isfinite(fval):
                raise ValueError(f"Non-finite setting value for {key}: {raw_val!r}")
            merged[key] = fval

    meta["settings"] = merged
    save_meta_atomic(item_dir, meta)
    return decorate_item(meta)
