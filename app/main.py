from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import unquote

import webview

from app import library
from app import pase_worker
from app.config import (
    MODEL_LABELS,
    REPO_ROOT,
    VENV_PYTHON,
    VIDEOS_DIR,
    available_models,
    effective_settings,
)
from app.server import LocalMediaServer

logger = logging.getLogger(__name__)

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0
_DIALOG_FILTER = (
    "Videos e imágenes (*.mp4;*.mov;*.mkv;*.avi;*.webm;*.m4v;*.jpg;*.jpeg;*.png;*.webp;*.bmp)",
    "Todos (*.*)",
)


def _configure_logging() -> None:
    log_path = VIDEOS_DIR / "app.log"
    handlers: list[logging.Handler] = [
        logging.FileHandler(log_path, encoding="utf-8"),
    ]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )

    def _excepthook(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_tb))

    def _threading_excepthook(args: threading.ExceptHookArgs) -> None:
        logger.critical(
            "Uncaught thread exception in %s",
            getattr(args.thread, "name", "unknown"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = _excepthook
    threading.excepthook = _threading_excepthook


def _empty_job_state() -> dict:
    return {
        "active": False,
        "kind": None,
        "item_id": None,
        "model": None,
        "stage": "",
        "percent": 0.0,
        "message": "",
        "eta_s": None,
        "done": False,
        "cancelled": False,
        "error": None,
        "result": None,
        "steps": [],
        "gpu_wait": False,
        "salida": None,
    }


def _resolve_in_videos(rel_path: str) -> Path | None:
    if not rel_path or "\x00" in rel_path:
        return None
    cleaned = unquote(rel_path.split("?", 1)[0]).strip()
    if cleaned.startswith("/media/"):
        cleaned = cleaned[len("/media/"):]
    cleaned = cleaned.lstrip("/\\")
    base_dir = VIDEOS_DIR.resolve()
    if not cleaned:
        return base_dir
    try:
        candidate = (base_dir / cleaned).resolve()
    except (OSError, ValueError):
        return None
    if not candidate.is_relative_to(base_dir):
        return None
    return candidate


def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            creationflags=_CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=2.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


class Api:
    """Bridge exposed to the WebView2 UI via window.pywebview.api."""

    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._cancel_requested = False
        self._job: dict = _empty_job_state()

    def _set_window(self, window: webview.Window) -> None:
        self._window = window

    def list_items(self) -> dict:
        return {
            "items": library.list_items(),
            "available_models": available_models(),
            "model_labels": dict(MODEL_LABELS),
        }

    def import_dialog(self) -> dict:
        if self._window is None:
            return {"cancelled": True, "error": "Ventana no inicializada"}

        dialog_type = (
            webview.FileDialog.OPEN
            if hasattr(webview, "FileDialog")
            else getattr(webview, "OPEN_DIALOG", 10)
        )
        paths = self._window.create_file_dialog(
            dialog_type,
            allow_multiple=False,
            file_types=_DIALOG_FILTER,
        )
        if not paths:
            return {"cancelled": True}

        try:
            item = library.import_file(paths[0])
            return {"cancelled": False, "item": item}
        except Exception as exc:
            logger.exception("Error importing file %s", paths[0])
            return {"cancelled": False, "error": str(exc)}

    def get_item(self, item_id: str) -> dict:
        return library.get_item(item_id)

    def save_settings(self, item_id: str, settings_dict: dict) -> dict:
        return library.save_settings(item_id, settings_dict)

    def start_depth(self, item_id: str, model: str) -> dict:
        item_dir = _resolve_in_videos(item_id)
        if item_dir is None or not item_dir.is_dir():
            return {"ok": False, "error": "Elemento no encontrado en la biblioteca."}
        if model not in available_models():
            return {"ok": False, "error": f"Modelo no disponible: {model}"}

        cmd = [
            str(VENV_PYTHON),
            "-u",
            "-m",
            "app.depth_worker",
            "--item-dir",
            str(item_dir),
            "--model",
            str(model),
        ]
        return self._start_worker(kind="depth", item_id=item_id, model=model, cmd=cmd)

    def start_render(self, item_id: str, model: str, settings_dict: dict) -> dict:
        item_dir = _resolve_in_videos(item_id)
        if item_dir is None or not item_dir.is_dir():
            return {"ok": False, "error": "Elemento no encontrado en la biblioteca."}
        if model not in available_models():
            return {"ok": False, "error": f"Modelo no disponible: {model}"}

        saved_meta = library.save_settings(item_id, settings_dict or {})
        # El ojo de cada tarjeta se aplica aquí: meta.json guarda la intensidad y el worker recibe 0.
        render_settings = effective_settings(saved_meta.get("settings", settings_dict or {}))

        cmd = [
            str(VENV_PYTHON),
            "-u",
            "-m",
            "app.render_worker",
            "--item-dir",
            str(item_dir),
            "--model",
            str(model),
            "--settings-json",
            json.dumps(render_settings, ensure_ascii=False),
        ]
        return self._start_worker(kind="render", item_id=item_id, model=model, cmd=cmd)

    def get_pase_info(self, item_id: str) -> dict:
        """Estado del pase de posición del item (ADR 0011): registrado o no, y si la última corrida quedó a medias."""
        item_dir = library._validate_item_id(item_id)
        meta = library.load_meta(item_dir)
        if meta.get("kind") != "video":
            return {"video": False}
        from app import config

        return {"video": True, **pase_worker.estado_pase(item_dir, meta, config.PASES_DIR / item_id)}

    def start_pase(self, item_id: str, rehacer_todo: bool = False) -> dict:
        """Corre la cadena del pase de posición (T41) en PASES_DIR/<item>; al terminar queda registrada en meta.json."""
        item_dir = _resolve_in_videos(item_id)
        if item_dir is None or not (item_dir / "meta.json").is_file():
            return {"ok": False, "error": "Elemento no encontrado en la biblioteca."}
        if library.load_meta(item_dir).get("kind") != "video":
            return {"ok": False, "error": "El pase de posición solo existe para videos."}
        from app import config  # en tiempo de llamada: las rutas de las herramientas se leen al lanzar

        salida = config.PASES_DIR / item_id
        cmd = [
            str(VENV_PYTHON),
            "-u",
            "-m",
            "app.pase_worker",
            "--item-dir",
            str(item_dir),
            "--salida",
            str(salida),
            "--cadena",
            str(config.CADENA_PASE),
            "--python",
            str(config.SAM2_PYTHON),
            "--blender",
            str(config.BLENDER_EXE),
            "--colmap",
            str(config.COLMAP_EXE),
        ]
        if rehacer_todo:
            cmd.append("--rehacer-todo")
        return self._start_worker(kind="pase", item_id=item_id, model=None, cmd=cmd, salida=str(salida))

    def _start_worker(self, *, kind: str, item_id: str, model: str | None, cmd: list[str],
                      salida: str | None = None) -> dict:
        with self._lock:
            if self._job["active"] or (self._proc is not None and self._proc.poll() is None):
                return {"ok": False, "error": "Ya hay un proceso en ejecución."}

            self._cancel_requested = False
            self._job = {
                "active": True,
                "kind": kind,
                "item_id": item_id,
                "model": model,
                "stage": "starting",
                "percent": 0.0,
                "message": "Iniciando proceso...",
                "eta_s": None,
                "done": False,
                "cancelled": False,
                "error": None,
                "result": None,
                "steps": [],
                "gpu_wait": False,
                "salida": salida,
            }

            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"

            logger.info("Starting %s worker: %s", kind, cmd)
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(REPO_ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=env,
                    creationflags=_CREATE_NO_WINDOW,
                )
            except Exception as exc:
                logger.exception("Failed to start %s worker", kind)
                self._job["active"] = False
                self._job["error"] = f"No se pudo iniciar el proceso: {exc}"
                return {"ok": False, "error": self._job["error"]}

            self._proc = proc
            self._reader_thread = threading.Thread(
                target=self._watch_worker,
                args=(proc, kind),
                name=f"WorkerWatcher-{kind}",
                daemon=True,
            )
            self._reader_thread.start()

        return {"ok": True, "job": self.get_job_status()}

    def _watch_worker(self, proc: subprocess.Popen[str], kind: str) -> None:
        stderr_tail: list[str] = []

        def _drain_stderr() -> None:
            if proc.stderr is None:
                return
            for raw_line in proc.stderr:
                line = raw_line.rstrip("\r\n")
                if not line:
                    continue
                logger.info("[%s stderr] %s", kind, line)
                stderr_tail.append(line)
                if len(stderr_tail) > 25:
                    del stderr_tail[0]

        stderr_thread = threading.Thread(target=_drain_stderr, name=f"WorkerStderr-{kind}", daemon=True)
        stderr_thread.start()

        try:
            if proc.stdout is not None:
                for raw_line in proc.stdout:
                    line = raw_line.strip()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        logger.info("[%s stdout] %s", kind, line)
                        continue
                    self._apply_worker_event(event)
        except Exception as exc:
            logger.exception("Error reading %s stdout", kind)
            with self._lock:
                if not self._job["error"] and not self._cancel_requested:
                    self._job["error"] = str(exc)
        finally:
            rc = proc.wait()
            stderr_thread.join(timeout=2.0)
            with self._lock:
                cancelled = self._cancel_requested
                if cancelled:
                    self._job["cancelled"] = True
                    self._job["done"] = False
                    self._job["error"] = None
                    self._job["message"] = "Cancelado."
                elif self._job["error"]:
                    self._job["done"] = False
                elif rc != 0:
                    tail = "\n".join(stderr_tail[-4:]).strip()
                    self._job["error"] = (
                        f"El proceso falló (código {rc}). {tail}".strip()
                    )
                    self._job["done"] = False
                elif not self._job["done"]:
                    self._job["done"] = True
                    self._job["percent"] = 100.0

                self._job["active"] = False
                if self._proc is proc:
                    self._proc = None
            logger.info("%s worker finished (rc=%s, cancelled=%s)", kind, rc, cancelled)

    def _apply_worker_event(self, event: dict) -> None:
        etype = event.get("type")
        with self._lock:
            if self._cancel_requested:
                return
            if etype == "progress":
                self._job["stage"] = str(event.get("stage", self._job["stage"]))
                if event.get("percent") is not None:
                    self._job["percent"] = float(event["percent"])
                if event.get("message") is not None:
                    self._job["message"] = str(event["message"])
                self._job["eta_s"] = event.get("eta_s")
                if isinstance(event.get("steps"), list):
                    self._job["steps"] = event["steps"]
                self._job["gpu_wait"] = bool(event.get("gpu_wait"))
            elif etype == "done":
                self._job["done"] = True
                self._job["percent"] = 100.0
                self._job["eta_s"] = 0.0
                self._job["result"] = event.get("result")
                if event.get("message"):
                    self._job["message"] = str(event["message"])
            elif etype == "error":
                self._job["error"] = str(event.get("message") or "Error desconocido en el proceso.")
                self._job["done"] = False

    def get_job_status(self) -> dict:
        with self._lock:
            job = dict(self._job)
            job["steps"] = [dict(s) for s in self._job.get("steps") or []]
            return job

    def cancel_job(self) -> dict:
        with self._lock:
            proc = self._proc
            if proc is not None and proc.poll() is None:
                self._cancel_requested = True
                self._job["message"] = "Cancelando..."
                reader = self._reader_thread
            else:
                reader = None
            salida_pase = self._job.get("salida") if self._job.get("kind") == "pase" else None

        if proc is not None and proc.poll() is None:
            _terminate_process_tree(proc)
            if reader is not None and reader.is_alive():
                reader.join(timeout=3.0)
            # taskkill /F no deja correr el finally de la cadena: si murió con el candado de GPU tomado, se suelta.
            if salida_pase and pase_worker.soltar_candado_huerfano(Path(salida_pase)):
                logger.info("Candado de GPU soltado tras cancelar el pase de %s", salida_pase)

        return {"ok": True}

    def open_path(self, rel_path: str) -> dict:
        target = _resolve_in_videos(rel_path)
        if target is None:
            return {"ok": False, "error": "Ruta fuera de la carpeta de videos."}

        if target.is_file():
            subprocess.Popen(["explorer", "/select,", str(target)])
            return {"ok": True}

        if target.is_dir():
            os.startfile(str(target))
            return {"ok": True}

        parent = target.parent
        videos_root = VIDEOS_DIR.resolve()
        if parent.is_dir() and parent.is_relative_to(videos_root):
            os.startfile(str(parent))
            return {"ok": True}

        return {"ok": False, "error": "Archivo o carpeta no encontrada."}


def main() -> None:
    library.ensure_dirs()
    _configure_logging()
    library.ensure_seeded()

    server = LocalMediaServer()
    api = Api()

    icon_candidate = REPO_ROOT / "launcher" / "app.ico"
    icon_path = str(icon_candidate) if icon_candidate.is_file() else None

    window = webview.create_window(
        "Visual Drifting",
        server.url,
        js_api=api,
        width=1380,
        height=880,
        min_size=(1020, 680),
        background_color="#0b0c10",
    )
    api._set_window(window)

    def _on_closing() -> None:
        logger.info("Window closing, cleaning up active jobs and server")
        try:
            api.cancel_job()
        except Exception:
            logger.exception("Error cancelling job on close")
        server.stop()

    window.events.closing += _on_closing

    try:
        webview.start(gui="edgechromium", icon=icon_path)
    finally:
        api.cancel_job()
        server.stop()
