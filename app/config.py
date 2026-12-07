"""Central configuration, paths, model definitions, and clip warning helpers."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = REPO_ROOT / "app"
UI_DIR = APP_DIR / "ui"
SHADERS_DIR = APP_DIR / "shaders"
# Biblioteca (clips importados, profundidades, renders) fuera del repo: el repo solo guarda código.
VIDEOS_DIR = Path(r"D:\drifting-video\videos")

VDA_REPO = Path(r"D:\drifting-video\Video-Depth-Anything")
VENV_PYTHON = VDA_REPO / ".venv" / "Scripts" / "python.exe"
VENV_PYTHONW = VDA_REPO / ".venv" / "Scripts" / "pythonw.exe"

# Pase de posición desde la app (ADR 0011, T41): la cadena corre con el venv de SAM 2, Blender y COLMAP, y deja su
# trabajo (solve, denso, malla y el pase: varios GB por clip) en PASES_DIR/<id del item>. Fuera del item, para que
# la biblioteca siga liviana; meta.json del item apunta ahí con rutas absolutas.
PASES_DIR = Path(r"D:\drifting-video\pases")
CADENA_PASE = REPO_ROOT / "herramientas" / "posicion" / "cadena_pase_posicion.py"
SAM2_PYTHON = Path(r"D:\drifting-video\sam2\.venv\Scripts\python.exe")
BLENDER_EXE = Path(r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")
COLMAP_EXE = Path(r"D:\drifting-video\colmap\4.2.1\bin\colmap.exe")
GPU_LOCK = Path(r"D:\drifting-video\gpu.lock")

CHECKPOINTS = {
    "vits": VDA_REPO / "checkpoints" / "video_depth_anything_vits.pth",
    "vitb": VDA_REPO / "checkpoints" / "video_depth_anything_vitb.pth",
}

MODEL_CONFIGS = {
    "vits": {"encoder": "vits", "features": 64, "out_channels": [48, 96, 192, 384]},
    "vitb": {"encoder": "vitb", "features": 128, "out_channels": [96, 192, 384, 768]},
}

MODEL_LABELS = {
    "vits": "Small (rápido)",
    "vitb": "Base (más detalle)",
}

# Elegido por el usuario el 2026-11-20 tras comparar Small y Base en el clip de los pinos.
DEFAULT_MODEL = "vitb"

# Clips de prueba que se importan solos con la biblioteca vacía. La carpeta empieza con "_"
# para que ningún id de la biblioteca (solo minúsculas, dígitos y guiones) choque con ella.
SEED_CLIPS_DIR = VIDEOS_DIR / "_clips-prueba"
SEED_CLIPS = [
    SEED_CLIPS_DIR / "mixkit-50847-avance-bosque.mp4",
    SEED_CLIPS_DIR / "pexels-6304686-paneo-bosque.mp4",
]
SEED_PHOTO = REPO_ROOT / "7076054_large_1609566191.jpg"

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

QUALITY = {
    "low": (1, 1),
    "medium": (6, 1),
    "high": (10, 1),
    "extra": (12, 2),
    "ultra": (16, 3),
    "max": (24, 5),
}

DEFAULT_SETTINGS = {
    # Drifting anterior (ADR 0010): fuera de la interfaz y apagado. melt = 0 anula el flujo; breath = 0 y
    # parallax = 0, la respiración y el vaivén. depthAmt sigue en 1 porque Geometry también lo lee.
    "melt": 0.0,
    "speed": 0.0,
    "breath": 0.0,
    "scale": 0.0,
    "shape": 0.0,
    "depthAmt": 1.0,
    "parallax": 0.0,
    "invert": False,
    "photoDuration": 15.0,
    # Geometry (geoAmt = 0 lo apaga)
    "geoAmt": 0.0,
    "geoScale": 3.5,
    "geoSpeed": 0.5,
    "geoColor": 0.7,
    "geoDetail": 2.0,
    "geoPulse": 0.3,
    "geoFuse": 1.0,
    "geoSurf": 1.0,
    "geoHex": 0.0,
    "geoKal": 0.0,
    "geoPersp": 1.0,
    # Color shifting (ADR 0010): csAmt = 0 lo apaga; todos arrancan en 0
    "csAmt": 0.0,
    "csPeriod": 0.0,
    "csZones": 0.0,
    "csPhase": 0.0,
    # Color replacement: crAmt = 0 lo apaga
    "crAmt": 0.0,
    "crPal": 0.0,
    "crKeep": 0.5,
    "crCycles": 1.0,
    "crCover": 1.0,
    "crEpisode": 0.0,
    "crCalm": 0.0,
    # Environmental patterning (epAmt = 0 lo apaga)
    "epAmt": 0.0,
    "epScale": 3.0,
    "epGrain": 0.75,
    "epGray": 0.4,
    "epEpisode": 0.0,
    "epCalm": 0.0,
    # Visual acuity enhancement (T85): filtro de relieve sobre todo el cuadro, sacado de la imagen (sin pase ni
    # profundidad); rlAmt = 0 lo apaga. rlScale = tamaño del relieve (0 = 0,7 px, 0,4 = 1,25 px, 1 = 2,9 px a 1280
    # de ancho); rlLight = luz de frente (0) a rasante desde arriba a la izquierda (1).
    "rlAmt": 0.0,
    "rlScale": 0.4,
    "rlLight": 0.6,
    # Forma (normales): la forma grande del pase de normales del item (app/pase_normales.py); nfAmt = 0 lo apaga y
    # sin pase no hace nada. nfScale = sigma de la parte fina de la normal (0 = 2 px, 1 = 22 px a 720 de alto);
    # nfLight = luz, como rlLight.
    "nfAmt": 0.0,
    "nfScale": 0.4,
    "nfLight": 0.6,
    # Respiración (T87): modula lento la desviación total del relieve (VAE + Forma), fijo a la superficie;
    # rspAmt = 0 lo apaga. Sin VAE ni Forma activos no hace nada.
    "rspAmt": 0.0,
    "rspPeriod": 5.0,
    "rspZones": 0.3,
    # Symmetrical texture repetition, eco de contornos (strAmt = 0 lo apaga)
    "strAmt": 0.0,
    "strSpacing": 0.03,
    "strReach": 0.2,
    "strFringe": 1.5,
    "strGrow": 0.0,
    # Melting y Flowing (ADR 0010): mlAmt = 0 y flAmt = 0 los apagan; todos arrancan en 0
    "mlAmt": 0.0,
    "mlStripes": 0.0,
    "mlPeriod": 0.0,
    "mlTravel": 0.0,
    "mlHoriz": 0.0,
    "mlDir": 0.0,
    "mlNear": 0.0,
    "mlDepthPh": 0.0,
    "flAmt": 0.0,
    "flScale": 0.0,
    "flTwist": 0.0,
    "flTwistSpeed": 0.0,
    "flEpisode": 0.0,
    "flCalm": 0.0,
    # Visual acuity suppression y Diffraction (bloque de lente, ADR 0005): vaAmt = 0 y dfAmt = 0 los apagan
    "vaAmt": 0.0,
    "vaEpisode": 1.0,
    "vaCalm": 0.0,
    "dfAmt": 0.0,
    "dfWidth": 1.5,
    "dfThresh": 0.46,
    # Panel de efectos (ADR 0010): ojo (On) y tarjeta en el panel (Card) de cada efecto
    "geoOn": True,
    "geoCard": False,
    "csOn": True,
    "csCard": False,
    "crOn": True,
    "crCard": False,
    "epOn": True,
    "epCard": False,
    "rlOn": True,
    "rlCard": False,
    "nfOn": True,
    "nfCard": False,
    "rspOn": True,
    "rspCard": False,
    "strOn": True,
    "strCard": False,
    "mlOn": True,
    "mlCard": False,
    "flOn": True,
    "flCard": False,
}

# Ojo de cada tarjeta -> intensidad de su efecto. Con el ojo cerrado el efecto no se dibuja, pero sus
# valores se guardan en meta.json.
EFFECT_SWITCHES = {"geoOn": "geoAmt", "epOn": "epAmt", "rlOn": "rlAmt", "nfOn": "nfAmt", "rspOn": "rspAmt", "strOn": "strAmt", "csOn": "csAmt", "crOn": "crAmt", "mlOn": "mlAmt", "flOn": "flAmt"}


def effective_settings(settings: dict) -> dict:
    """Return a copy of the settings with the intensity at 0 for every effect whose eye is closed."""
    out = dict(settings)
    for on_key, amt_key in EFFECT_SWITCHES.items():
        if out.get(on_key, True) is False:
            out[amt_key] = 0.0
    return out


def available_models() -> list[str]:
    """Return model keys whose checkpoint weights exist on disk, default model first."""
    models = [m for m, p in CHECKPOINTS.items() if p.is_file()]
    return sorted(models, key=lambda m: m != DEFAULT_MODEL)


def compute_warnings(meta: dict) -> list[str]:
    """Compute Spanish UI warnings for long, vertical, or high-resolution media."""
    warnings: list[str] = []
    kind = meta.get("kind")
    width = int(meta.get("width") or 0)
    height = int(meta.get("height") or 0)
    duration = float(meta.get("duration") or 0.0)

    if kind == "video":
        if duration > 30.0:
            est_vits = round(duration * 2.0)
            est_vitb = round(duration * 4.5)
            warnings.append(
                f"El clip dura {duration:.1f} s (supera los 30 s recomendados). "
                f"Tiempo estimado de profundidad: ~{est_vits} s con Small o ~{est_vitb} s con Base."
            )
        if height > width:
            warnings.append(
                f"Video vertical ({width}×{height}): se procesará y renderizará a su resolución vertical original."
            )
        if max(width, height) > 1920:
            warnings.append(
                f"Resolución mayor a 1080p ({width}×{height}): la profundidad se calcula con max_res=1280 "
                "y el render final conserva la resolución original, por lo que tomará más tiempo."
            )
    elif kind == "photo" and max(width, height) > 4096:
        warnings.append(
            f"Foto de alta resolución ({width}×{height}): el render final saldrá con lado largo de 1920 px."
        )

    return warnings
