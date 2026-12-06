"""Worker del pase de posición (ADR 0011, T41): corre herramientas/posicion/cadena_pase_posicion.py sobre un item de
video, traduce su log a eventos JSON por línea para la app (como depth_worker.py) y, al terminar, registra el pase en
el meta.json del item con la convención de app/pase_posicion.carpeta_del_item.

    python -m app.pase_worker --item-dir <videos/item> --salida <PASES_DIR/item> [--rehacer-todo]

La cadena es reanudable: si la corrida se corta (Cancelar, cierre de la app), la siguiente salta los pasos hechos.
El avance sale de las líneas "[NN] <paso>: ..." del log, sin suponer cuántos pasos hay: la lista de pasos se lee de
PASOS en el script de la cadena y los que aparezcan fuera de ella se agregan al vuelo.

Este módulo también da a la app, sin cargar nada pesado, el estado del pase de un item (estado_pase) y la limpieza
del candado de GPU si la cadena muere con él tomado (soltar_candado_huerfano).
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from app.config import BLENDER_EXE, CADENA_PASE, COLMAP_EXE, GPU_LOCK, SAM2_PYTHON  # noqa: E402

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0
# "12:03:04 [03] patch_match: corre (sin estampa); log ..." (cadena.log y la salida de la cadena)
_RE_PASO = re.compile(r"^\d\d:\d\d:\d\d \[(\d+)\] ([A-Za-z_]\w*): (.*)$")
_RE_HECHO = re.compile(r"hecho en ([\d.]+) s")
_RE_FALLO = re.compile(r"FALLÓ \(rc (-?\d+).*?; ver (.+)$")
_RE_EXC = re.compile(r"^[A-Za-z_][\w.]*(Error|Exception)\b.*")
_RE_HORA = re.compile(r"^\d\d:\d\d:\d\d\s+")
_RE_GPU_DUENO = re.compile(r",\s*lo tiene (.+)\):")


def emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def pasos_de_la_cadena(cadena: Path = CADENA_PASE) -> list[str]:
    """PASOS del script de la cadena, leídos sin importarlo. Lista vacía si no se puede leer."""
    try:
        arbol = ast.parse(cadena.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return []
    for nodo in arbol.body:
        if isinstance(nodo, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PASOS" for t in nodo.targets):
            try:
                valor = ast.literal_eval(nodo.value)
            except ValueError:
                return []
            return [str(x) for x in valor] if isinstance(valor, (list, tuple)) else []
    return []


def _ultima_corrida(log_path: Path) -> list[str]:
    """Líneas de cadena.log desde el arranque de la última corrida ("... cadena: item ...")."""
    try:
        lineas = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    inicio = 0
    for i, ln in enumerate(lineas):
        if " cadena: item " in ln:
            inicio = i
    return lineas[inicio:]


def soltar_candado_huerfano(salida: Path) -> bool:
    """Si la última corrida de la cadena en <salida> tomó el candado de GPU y no lo soltó (la mató Cancelar), lo
    suelta. Si el candado es de otro proceso (la cadena solo esperaba), no lo toca. True si lo soltó."""
    ultimo = None
    for ln in _ultima_corrida(Path(salida) / "cadena" / "cadena.log"):
        if "candado GPU tomado" in ln:
            ultimo = "tomado"
        elif "candado GPU soltado" in ln:
            ultimo = "soltado"
    if ultimo != "tomado" or not GPU_LOCK.is_dir():
        return False
    try:
        GPU_LOCK.rmdir()
    except OSError:
        return False
    with open(Path(salida) / "cadena" / "cadena.log", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')}   candado GPU soltado por la app (corrida cancelada)\n")
    return True


def estado_pase(item_dir: Path, meta: dict, salida: Path) -> dict:
    """Lo que la UI muestra del pase de un item: si está registrado y completo, y si la última corrida de la cadena
    en <salida> quedó a medias (se reanuda sin rehacer lo hecho)."""
    out: dict = {"registrado": False, "dir": None, "error": None, "salida": str(salida).replace("\\", "/"),
                 "interrumpido": False, "ultimo_paso": None, "hechos": 0, "total": len(pasos_de_la_cadena())}
    if meta.get("pase_posicion"):
        from app import pase_posicion  # aquí: OpenEXR solo se carga si hay pase

        try:
            info = pase_posicion.carpeta_del_item(item_dir, meta)
            if info is not None:
                out["registrado"] = True
                out["dir"] = str(info[0]).replace("\\", "/")
        except FileNotFoundError as exc:
            out["error"] = str(exc)
    corrida = _ultima_corrida(salida / "cadena" / "cadena.log")
    if corrida:
        out["interrumpido"] = not any("cadena terminada" in ln for ln in corrida)
        hechos = set()
        for ln in corrida:
            m = _RE_PASO.match(ln)
            if m:
                out["ultimo_paso"] = m.group(2)
                if m.group(3).startswith(("hecho", "al día")):
                    hechos.add(m.group(2))
        out["hechos"] = len(hechos)
    return out


def _cola_del_log(ruta: str, n: int = 3) -> str:
    try:
        lineas = Path(ruta.strip()).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    utiles = [ln.strip() for ln in lineas if ln.strip()]
    return " | ".join(utiles[-n:])[-400:]


def _comprobar(args: argparse.Namespace) -> str | None:
    """Mensaje legible si falta algo para correr la cadena; None si está todo."""
    faltan = [
        (args.python, "el Python del venv de SAM 2", "SAM2_PYTHON"),
        (args.blender, "Blender", "BLENDER_EXE"),
        (args.colmap, "COLMAP", "COLMAP_EXE"),
        (args.cadena, "el script de la cadena", "CADENA_PASE"),
    ]
    for ruta, que, clave in faltan:
        if not Path(ruta).is_file():
            return f"No se encontró {que} en {ruta}. Instálalo o corrige {clave} en app/config.py."
    item = Path(args.item_dir)
    if not (item / "source.mp4").is_file():
        return f"La cadena necesita {item / 'source.mp4'} y el item no lo tiene (solo funciona con clips .mp4)."
    try:
        meta = json.loads((item / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"No se pudo leer el meta.json del item: {exc}"
    if meta.get("kind") != "video":
        return "El pase de posición solo existe para videos."
    return None


def mensaje_parada(cola: list[str], rc: int) -> str:
    """Arma el mensaje de error cuando la cadena termina sin fallar en un paso concreto:
    si hay línea de plazo de GPU devuelve solo esa; si no, la excepción o las últimas 3 líneas únicas sin reintentos."""
    for ln in reversed(cola):
        limpia = _RE_HORA.sub("", ln.strip())
        if "GPU ocupada más de " in limpia:
            return f"La cadena se detuvo (código {rc}): {limpia}"
    exc = next((ln.strip() for ln in reversed(cola) if _RE_EXC.match(ln.strip())), None)
    if exc:
        return f"La cadena se detuvo (código {rc}): {exc}"
    unicas: list[str] = []
    vistas: set[str] = set()
    for ln in reversed(cola):
        limpia = _RE_HORA.sub("", ln.strip())
        if not limpia or "reintento cada" in limpia or limpia in vistas:
            continue
        vistas.add(limpia)
        unicas.append(limpia)
        if len(unicas) == 3:
            break
    unicas.reverse()
    if unicas:
        return f"La cadena se detuvo (código {rc}): {' | '.join(unicas)}"
    return f"La cadena se detuvo (código {rc})."


class _Avance:
    """Estado de los pasos a partir de las líneas de la cadena."""

    def __init__(self, nombres: list[str]) -> None:
        self.pasos = [{"name": n, "state": "pending", "seconds": None} for n in nombres]
        self.actual: str | None = None
        self.gpu_espera = False
        self.gpu_dueno: str | None = None
        self.fallo: tuple[str, str, str] | None = None   # (paso, código, ruta del log)

    def _paso(self, nombre: str) -> dict:
        for p in self.pasos:
            if p["name"] == nombre:
                return p
        p = {"name": nombre, "state": "pending", "seconds": None}
        self.pasos.append(p)
        return p

    def linea(self, ln: str) -> bool:
        """Aplica una línea; True si cambió algo que la UI muestra."""
        m = _RE_PASO.match(ln)
        if m:
            nombre, resto = m.group(2), m.group(3)
            p = self._paso(nombre)
            self.gpu_espera = False
            self.gpu_dueno = None
            if resto.startswith("corre"):
                p["state"], self.actual = "running", nombre
            elif resto.startswith("al día"):
                p["state"] = "skipped"
            elif resto.startswith("hecho"):
                p["state"] = "done"
                h = _RE_HECHO.search(resto)
                p["seconds"] = float(h.group(1)) if h else None
            elif resto.startswith("FALLÓ"):
                p["state"] = "failed"
                f = _RE_FALLO.search(resto)
                self.fallo = (nombre, f.group(1) if f else "?", f.group(2) if f else "")
            return True
        if "GPU ocupada" in ln:
            self.gpu_espera = True
            d = _RE_GPU_DUENO.search(ln)
            if d:
                self.gpu_dueno = d.group(1).strip()
            return True
        if "candado GPU tomado" in ln:
            self.gpu_espera = False
            self.gpu_dueno = None
            return True
        return False

    def evento(self) -> dict:
        total = len(self.pasos) or 1
        hechos = sum(p["state"] in ("done", "skipped") for p in self.pasos)
        orden = next((i for i, p in enumerate(self.pasos, 1) if p["name"] == self.actual), hechos + 1)
        if self.gpu_espera:
            quien = self.gpu_dueno or "otro proceso"
            msg = f"GPU ocupada, esperando a que se libere ({GPU_LOCK.name} tomado por {quien}) · paso {self.actual}"
        elif self.actual and self._paso(self.actual)["state"] == "running":
            msg = f"Paso {orden} de {len(self.pasos)}: {self.actual}"
        else:
            msg = f"{hechos} de {len(self.pasos)} pasos al día"
        return {"type": "progress", "stage": "gpu_wait" if self.gpu_espera else "pase",
                "percent": round(min(99.0, 100.0 * hechos / total), 1), "message": msg, "eta_s": None,
                "steps": self.pasos, "gpu_wait": self.gpu_espera}


def _registrar(item_dir: Path, salida: Path, t_inicio: float) -> dict:
    """Escribe {"pase_posicion": {"dir", "solve"}} en el meta.json del item, tras comprobar el pase con
    carpeta_del_item. Usa el registro.json de esta corrida; si no lo hay, la convención <salida>/pase y /solve."""
    from app import pase_posicion
    from app.library import load_meta, save_meta_atomic

    reg = {"dir": (salida / "pase").as_posix(), "solve": (salida / "solve").as_posix()}
    rj = salida / "registro.json"
    if rj.is_file() and rj.stat().st_mtime >= t_inicio - 1:
        reg = json.loads(rj.read_text(encoding="utf-8"))["pase_posicion"]
    pase_posicion.carpeta_del_item(item_dir, {"pase_posicion": reg})   # FileNotFoundError si falta algo
    meta = load_meta(item_dir)
    meta["pase_posicion"] = reg
    save_meta_atomic(item_dir, meta)
    return reg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--item-dir", required=True, type=Path)
    ap.add_argument("--salida", required=True, type=Path)
    ap.add_argument("--rehacer-todo", action="store_true", help="fuerza el primer paso: se rehace toda la cadena")
    ap.add_argument("--cadena", default=str(CADENA_PASE))
    ap.add_argument("--python", default=str(SAM2_PYTHON))
    ap.add_argument("--blender", default=str(BLENDER_EXE))
    ap.add_argument("--colmap", default=str(COLMAP_EXE))
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    problema = _comprobar(args)
    if problema:
        emit({"type": "error", "message": problema})
        return 2

    nombres = pasos_de_la_cadena(Path(args.cadena))
    av = _Avance(nombres)
    cmd = [args.python, "-u", args.cadena, "--item", str(args.item_dir), "--salida", str(args.salida),
           "--python", args.python, "--blender", args.blender, "--colmap", args.colmap]
    if args.rehacer_todo and nombres:
        cmd += ["--rehacer", nombres[0]]
    emit({"type": "progress", "stage": "pase", "percent": 0.0, "message": "Arrancando la cadena del pase...",
          "eta_s": None, "steps": av.pasos, "gpu_wait": False})
    args.salida.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    t_inicio = time.time()
    proc = subprocess.Popen(cmd, cwd=str(_REPO_ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", bufsize=1, env=env, creationflags=_NO_WINDOW)
    cola: list[str] = []
    assert proc.stdout is not None
    for raw in proc.stdout:
        ln = raw.rstrip("\r\n")
        if not ln:
            continue
        sys.stderr.write(ln + "\n")     # la app lo deja en app.log
        cola = (cola + [ln])[-30:]
        if av.linea(ln):
            emit(av.evento())
    rc = proc.wait()

    if rc != 0:
        if av.fallo:
            paso, codigo, ruta = av.fallo
            detalle = _cola_del_log(ruta)
            msg = f"Falló el paso «{paso}» (código {codigo}). Log: {ruta.strip()}"
            if detalle:
                msg += f". Últimas líneas: {detalle}"
        else:
            msg = mensaje_parada(cola, rc)
        emit({"type": "error", "message": msg})
        return 1

    try:
        reg = _registrar(Path(args.item_dir), Path(args.salida), t_inicio)
    except (FileNotFoundError, KeyError, ValueError) as exc:
        emit({"type": "error", "message": f"La cadena terminó, pero el pase no se pudo registrar: {exc}"})
        return 1
    for p in av.pasos:
        if p["state"] == "pending":       # pasos que esta corrida no tenía (por ejemplo, saltados por opción)
            p["state"] = "skipped"
    emit({"type": "progress", "stage": "pase", "percent": 100.0, "message": "Pase listo", "eta_s": 0.0,
          "steps": av.pasos, "gpu_wait": False})
    emit({"type": "done", "message": "Pase de posición listo y registrado en el item.",
          "result": {"pase_posicion": reg}})
    return 0


if __name__ == "__main__":
    sys.exit(main())
