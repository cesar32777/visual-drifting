from __future__ import annotations

import json
import logging
import mimetypes
import re
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from app.config import SHADERS_DIR, UI_DIR, VIDEOS_DIR

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 256 * 1024
_DISCONNECT_ERRORS = (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)

_MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".glsl": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".mp4": "video/mp4",
    ".m4v": "video/x-m4v",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".ico": "image/x-icon",
}

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _MIME_OVERRIDES:
        return _MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _safe_resolve(base_dir: Path, rel_path: str) -> Path | None:
    if not rel_path or "\x00" in rel_path:
        return None
    cleaned = rel_path.lstrip("/\\")
    if not cleaned:
        return None
    base_resolved = base_dir.resolve()
    try:
        candidate = (base_resolved / cleaned).resolve()
    except (OSError, ValueError):
        return None
    if candidate == base_resolved or not candidate.is_relative_to(base_resolved):
        return None
    return candidate


def _parse_range(header_value: str, total_size: int) -> tuple[int, int] | None:
    match = _RANGE_RE.match(header_value.strip())
    if not match or total_size <= 0:
        return None
    start_str, end_str = match.groups()
    if not start_str and not end_str:
        return None
    if start_str and end_str:
        start = int(start_str)
        end = int(end_str)
    elif start_str:
        start = int(start_str)
        end = total_size - 1
    else:
        suffix = int(end_str)
        if suffix <= 0:
            return None
        start = max(0, total_size - suffix)
        end = total_size - 1

    if start < 0 or start >= total_size:
        return None
    end = min(end, total_size - 1)
    if start > end:
        return None
    return start, end


def _is_disconnect_oserror(exc: OSError) -> bool:
    return isinstance(exc, _DISCONNECT_ERRORS) or getattr(exc, "winerror", None) in (10053, 10054)


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:  # type: ignore[override]
        _, exc, _ = __import__("sys").exc_info()
        if isinstance(exc, OSError) and _is_disconnect_oserror(exc):
            return
        logger.exception("Unhandled HTTP server error from %s", client_address)


class _MediaRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        logger.debug("HTTP %s - " + format, self.address_string(), *args)

    def do_GET(self) -> None:
        self._handle_request(send_body=True)

    def do_HEAD(self) -> None:
        self._handle_request(send_body=False)

    def _handle_request(self, *, send_body: bool) -> None:
        parsed = urlsplit(self.path)
        req_path = unquote(parsed.path)

        try:
            if req_path == "/" or req_path == "/index.html":
                target = (UI_DIR / "index.html").resolve()
                self._serve_file(target, allow_range=False, send_body=send_body)
                return

            if req_path == "/shaders/drifting_core.glsl":
                target = (SHADERS_DIR / "drifting_core.glsl").resolve()
                self._serve_file(target, allow_range=False, send_body=send_body)
                return

            if req_path.startswith("/pase_posicion/"):
                self._serve_pase_posicion(req_path[len("/pase_posicion/"):], send_body=send_body)
                return

            if req_path.startswith("/campo_eco/"):
                self._serve_campo_eco(req_path[len("/campo_eco/"):], send_body=send_body)
                return

            if req_path.startswith("/normales/"):
                self._serve_normales(req_path[len("/normales/"):], send_body=send_body)
                return

            if req_path.startswith("/media/"):
                rel = req_path[len("/media/"):]
                target = _safe_resolve(VIDEOS_DIR, rel)
                if target is None:
                    self._send_error_text(HTTPStatus.FORBIDDEN, "Ruta no permitida")
                    return
                self._serve_file(target, allow_range=True, send_body=send_body)
                return

            rel_ui = req_path.lstrip("/")
            target = _safe_resolve(UI_DIR, rel_ui)
            if target is None:
                self._send_error_text(HTTPStatus.NOT_FOUND, "No encontrado")
                return
            self._serve_file(target, allow_range=False, send_body=send_body)
        except OSError as exc:
            if _is_disconnect_oserror(exc):
                return
            logger.exception("Error serving %s", req_path)

    def _serve_pase_posicion(self, rest: str, *, send_body: bool) -> None:
        """Vista previa del pase de posición (ADR 0011): /pase_posicion/<item>/vista.json (cámaras y normalización
        de app/pase_posicion.py) y /pase_posicion/<item>/malla.bin (malla reducida). El pase vive fuera del item."""
        from app import library, pase_posicion  # aquí: OpenEXR solo se carga si un item tiene el pase

        item_id, _, nombre = rest.partition("/")
        try:
            item_dir = library._validate_item_id(item_id)
            info = pase_posicion.carpeta_del_item(item_dir, library.load_meta(item_dir))
        except ValueError:
            self._send_error_text(HTTPStatus.FORBIDDEN, "Ruta no permitida")
            return
        except FileNotFoundError as exc:
            self._send_error_text(HTTPStatus.NOT_FOUND, str(exc))
            return
        if info is None:
            self._send_error_text(HTTPStatus.NOT_FOUND, "El item no tiene pase de posición")
            return
        if nombre == "malla.bin":
            self._serve_file(info[0] / pase_posicion.CARPETA_VISTA / "malla.bin", allow_range=False,
                             send_body=send_body)
            return
        if nombre != "vista.json":
            self._send_error_text(HTTPStatus.NOT_FOUND, "No encontrado")
            return
        body = json.dumps(pase_posicion.vista_previa(*info)).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._send_no_cache_headers()
        self.end_headers()
        if send_body:
            self.wfile.write(body)

    def _serve_campo_eco(self, rest: str, *, send_body: bool) -> None:
        """Campo del eco de contornos (app/campo_eco.py): /campo_eco/<item>/campo.json y /campo_eco/<item>/campo.bin.
        El campo vive fuera del item."""
        from app import campo_eco, library

        item_id, _, nombre = rest.partition("/")
        try:
            item_dir = library._validate_item_id(item_id)
            carpeta = campo_eco.carpeta_del_item(item_dir, library.load_meta(item_dir))
        except ValueError:
            self._send_error_text(HTTPStatus.FORBIDDEN, "Ruta no permitida")
            return
        except FileNotFoundError as exc:
            self._send_error_text(HTTPStatus.NOT_FOUND, str(exc))
            return
        if carpeta is None:
            self._send_error_text(HTTPStatus.NOT_FOUND, "El item no tiene campo del eco")
            return
        if nombre not in ("campo.json", "campo.bin"):
            self._send_error_text(HTTPStatus.NOT_FOUND, "No encontrado")
            return
        self._serve_file(carpeta / nombre, allow_range=False, send_body=send_body)

    def _serve_normales(self, rest: str, *, send_body: bool) -> None:
        """Pase de normales para la vista previa del relieve (app/pase_normales.py): /normales/<item>/vista.mp4 (video)
        y /normales/<item>/frame_00000.png (foto). El pase puede vivir fuera del item."""
        from app import library, pase_normales

        item_id, _, nombre = rest.partition("/")
        try:
            item_dir = library._validate_item_id(item_id)
            carpeta = pase_normales.carpeta_del_item(item_dir, library.load_meta(item_dir))
        except ValueError:
            self._send_error_text(HTTPStatus.FORBIDDEN, "Ruta no permitida")
            return
        except FileNotFoundError as exc:
            self._send_error_text(HTTPStatus.NOT_FOUND, str(exc))
            return
        if carpeta is None:
            self._send_error_text(HTTPStatus.NOT_FOUND, "El item no tiene pase de normales")
            return
        if nombre not in ("vista.mp4", "frame_00000.png"):
            self._send_error_text(HTTPStatus.NOT_FOUND, "No encontrado")
            return
        self._serve_file(carpeta / nombre, allow_range=nombre == "vista.mp4", send_body=send_body)

    def _send_no_cache_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")

    def _send_error_text(self, status: HTTPStatus, message: str) -> None:
        body = message.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_no_cache_headers()
            self.end_headers()
            self.wfile.write(body)
        except OSError as exc:
            if not _is_disconnect_oserror(exc):
                raise

    def _serve_file(self, path: Path, *, allow_range: bool, send_body: bool) -> None:
        if not path.is_file():
            self._send_error_text(HTTPStatus.NOT_FOUND, "Archivo no encontrado")
            return

        total_size = path.stat().st_size
        mime = _guess_mime(path)
        range_header = self.headers.get("Range") if allow_range else None

        start = 0
        end = total_size - 1
        status = HTTPStatus.OK

        if range_header:
            parsed_range = _parse_range(range_header, total_size)
            if parsed_range is None:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{total_size}")
                self.send_header("Content-Length", "0")
                self._send_no_cache_headers()
                self.end_headers()
                return
            start, end = parsed_range
            status = HTTPStatus.PARTIAL_CONTENT

        content_length = max(0, end - start + 1) if total_size > 0 else 0

        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(content_length))
        if allow_range:
            self.send_header("Accept-Ranges", "bytes")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
        self._send_no_cache_headers()
        self.end_headers()

        if not send_body or content_length == 0:
            return

        remaining = content_length
        with path.open("rb") as fh:
            if start > 0:
                fh.seek(start)
            while remaining > 0:
                chunk = fh.read(min(_CHUNK_SIZE, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


class LocalMediaServer:
    """Local HTTP server with byte-range streaming for UI, shaders, and media files."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self._httpd = _QuietThreadingHTTPServer((host, port), _MediaRequestHandler)
        bound_host, bound_port = self._httpd.server_address[:2]
        self.port: int = int(bound_port)
        self.url: str = f"http://{bound_host}:{self.port}"
        self._stopped = False
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            name="LocalMediaServer",
            daemon=True,
        )
        self._thread.start()
        logger.info("LocalMediaServer listening at %s", self.url)

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        try:
            self._httpd.shutdown()
        except Exception:
            logger.exception("Error shutting down LocalMediaServer")
        try:
            self._httpd.server_close()
        except Exception:
            logger.exception("Error closing LocalMediaServer socket")
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def __enter__(self) -> LocalMediaServer:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
