"""Prototipo del ADR 0009: Geometry lee el pase UV de Blender dentro de los planos.

Dentro de un plano (B >= 0 en el EXR del pase) el patrón se dibuja con el (u, v) de ese plano, normalizado al
alto de la pantalla en el cuadro de referencia del plano, sin el escorzo de profundidad (u_geoPersp) y con la
máscara de superficie sacada de la cobertura del pase. Fuera de los planos, Geometry exactamente como hoy. En el
borde, mezcla suave de --borde-px píxeles de salida hacia adentro del plano. El pase se lee en el punto ya
desplazado por el drifting (el mismo q que recibe geometry()); el drifting no cambia.

No toca app/shaders/drifting_core.glsl: el shader se lee de ahí y se parchea en memoria. geometryPlano() se
genera por sustitución de texto a partir de geometry() del archivo, así no hay una segunda copia del patrón.
Con el pase apagado (u_paseOn = 0) el programa parcheado da la misma salida que el original
(--comprobar-identidad lo verifica byte a byte en el primer cuadro).

Contrato del pase (ADR 0006/0008): <pase>/uv/frame_00000.exr = cuadro 0 del video; R = u, G = v,
B = índice de plano, A = cobertura (fuera de los planos, A < 1 o B = -1).

Uso (python del venv de Video Depth Anything, desde la raíz del repo):
  python herramientas/pase/geometry_pase.py --item-dir <item> --pase <dir del pase> --frames 240 \
      --settings-json '{"geoAmt": 1.0}' --output <mp4> --cuadros <dir> --png 0 120 239 --comprobar-identidad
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
import Imath
import moderngl
import numpy as np
import OpenEXR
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
from herramientas.compensacion.geometry_compensado import _etiqueta, _sub

MAX_PLANOS = 8
FLOAT = Imath.PixelType(Imath.PixelType.FLOAT)


# ---------- shader ----------

def parchear_shader(src: str) -> str:
    """Shader con geometryPlano() (patrón en coordenadas del plano) mezclado sobre geometry() por el peso del pase.

    u_pase: RGBA float, xy = coordenada del plano en altos de pantalla, z = peso (cobertura con la rampa del
    borde), w = índice de plano (-1 fuera). u_paseOn: 0 = Geometry como hoy (salida original), 1 = con pase.
    u_paseD[k]: profundidad de referencia del plano k (da el tamaño, la fase y el tono, como D hoy).
    """
    src = _sub(
        src,
        "out vec4 outColor;",
        "out vec4 outColor;\n"
        "uniform sampler2D u_pase;\nuniform float u_paseOn;\n"
        f"uniform float u_paseD[{MAX_PLANOS}];\n",
    )
    ini = src.index("vec3 geometry(vec3 base, vec2 q) {")
    fin = src.index("\nvoid main()", ini)
    plano = src[ini:fin]
    plano = _sub(plano, "vec3 geometry(vec3 base, vec2 q) {", "vec3 geometryPlano(vec3 base, vec2 q, vec4 ps) {")
    # profundidad constante por plano: el patrón no cambia de tamaño ni de fase con la profundidad de cada cuadro
    plano = _sub(plano, "float D = depthAt(q, u_dfine + 2.0);",
                 f"float D = u_paseD[clamp(int(ps.w + 0.5), 0, {MAX_PLANOS - 1})];")
    # coordenada del plano en lugar de la de pantalla (bandas, tesela hexagonal y caleidoscopio)
    plano = _sub(plano, "vec2 p0 = GEO_ROT * ((q - 0.5) * vec2(u_aspect, 1.0) * Z * u_geoScale);",
                 "vec2 p0 = GEO_ROT * (ps.xy * Z * u_geoScale);")
    plano = _sub(plano, "vec2 pf = (q - 0.5) * vec2(u_aspect, 1.0);", "vec2 pf = ps.xy;")
    plano = _sub(plano, "float px = fwidth(v_uv.y);", "float px = 0.7071068 * length(fwidth(ps.xy));")
    plano = _sub(plano, "vec2 P = M * ((q - 0.5) * vec2(u_aspect, 1.0));", "vec2 P = M * ps.xy;")
    # caleidoscopio: el desplazamiento dentro de la celda se lleva a pantalla como si el plano fuera de frente
    plano = _sub(plano,
                 "vec2 qs = 0.5 + inverse(M) * (P - h + r * vec2(cos(ang), sin(ang))) / vec2(u_aspect, 1.0);",
                 "vec2 qs = q + inverse(M) * (r * vec2(cos(ang), sin(ang)) - h) / vec2(u_aspect, 1.0);")
    # sin escorzo de profundidad: el (u, v) del pase ya lleva la perspectiva del plano
    plano = _sub(plano, "if (u_geoPersp <= 0.0) {", "if (true) {")
    # máscara de superficie: la cobertura del pase (B >= 0 solo donde A = 1), no la rugosidad de la profundidad
    plano = _sub(plano,
                 "float rough = abs(depthAt(q, u_dfine) - depthAt(q, u_dfine + 3.0));\n"
                 "  float surf = (1.0 - smoothstep(0.02, 0.07, rough)) * smoothstep(0.04, 0.30, D);",
                 "float surf = ps.w >= 0.0 ? 1.0 : 0.0;")
    mezcla = (
        "\n// ADR 0009: dentro de los planos el patrón sale del pase; fuera, Geometry como hoy.\n"
        "vec3 geoConPase(vec3 base, vec2 q) {\n"
        "  vec3 g = geometry(base, q);\n"
        "  if (u_paseOn > 0.0) {\n"
        "    vec4 ps = textureLod(u_pase, muv(q), 0.0);\n"
        "    g = mix(g, geometryPlano(base, q, ps), ps.z);\n"
        "  }\n"
        "  return g;\n"
        "}\n"
    )
    src = src[:fin] + "\n" + plano + mezcla + src[fin:]
    src = _sub(src, "colA = geometry(colA, s + oA);", "colA = geoConPase(colA, s + oA);")
    src = _sub(src, "colB = geometry(colB, s + oB);", "colB = geoConPase(colB, s + oB);")
    return src


# ---------- pase ----------

def leer_pase(carpeta: Path, t: int) -> tuple[np.ndarray, np.ndarray] | None:
    """(uv HxWx2 float32, índice HxW int16 con -1 fuera de la cobertura) del cuadro t, o None si no hay EXR."""
    ruta = carpeta / f"frame_{t:05d}.exr"
    if not ruta.exists():
        return None
    f = OpenEXR.InputFile(str(ruta))
    dw = f.header()["dataWindow"]
    ew, eh = dw.max.x - dw.min.x + 1, dw.max.y - dw.min.y + 1
    r, g, b, a = (np.frombuffer(c, np.float32).reshape(eh, ew) for c in f.channels("RGBA", FLOAT))
    f.close()
    idx = np.where((a > 0.999) & (b > -0.5), np.rint(b), -1).astype(np.int16)
    return np.dstack([r, g]), idx


def escala_y_signo(uv: np.ndarray, m: np.ndarray) -> tuple[float, float]:
    """Unidades de uv por píxel del pase (mediana de sqrt|det J|, como lienzo_uv.escala_uv) y signo de v para
    que Y crezca hacia abajo como las filas de la imagen (como MetodoUV.sv)."""
    du_y, du_x = np.gradient(uv[..., 0].astype(np.float64))
    dv_y, dv_x = np.gradient(uv[..., 1].astype(np.float64))
    det = du_x * dv_y - du_y * dv_x
    m1 = cv2.erode(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    s = float(np.median(np.sqrt(np.abs(det[m1]))))
    sv = -1.0 if np.median(det[m1]) < 0 else 1.0
    return s, sv


class Pase:
    """Normaliza el pase por plano y arma la textura RGBA que lee el shader.

    Por plano k, en su cuadro de referencia (el primero donde cubre >= 2 % de la imagen; el cuadro 0 si ya está):
      X = u / (s_k * H) - ox_k,   Y = sv_k * v / (s_k * H) - oy_k
    con s_k = uv por píxel y H = alto del pase en píxeles: X, Y quedan en altos de pantalla, como (q - 0.5) * A en
    geometry(). El desfase (ox, oy) hace que en el centroide del plano X, Y coincidan con la coordenada de pantalla
    en el cuadro de referencia, así el patrón del plano arranca alineado con el de fuera.
    """

    def __init__(self, carpeta: Path, frames: int, out_h: int, borde_px: float) -> None:
        self.carpeta, self.out_h, self.borde_px = carpeta, out_h, borde_px
        self.params: dict[int, dict] = {}
        primero = leer_pase(carpeta, 0)
        if primero is None:
            raise SystemExit(f"No está {carpeta / 'frame_00000.exr'}")
        self.h, self.w = primero[1].shape
        for t in range(frames):
            p = leer_pase(carpeta, t)
            if p is None:
                break
            uv, idx = p
            for k in (int(v) for v in np.unique(idx) if v >= 0):
                if k in self.params or k >= MAX_PLANOS:
                    continue
                m = idx == k
                if m.mean() < 0.02:
                    continue
                s, sv = escala_y_signo(uv, m)
                ys, xs = np.nonzero(m)
                aspect = self.w / self.h
                sc = (((xs.mean() + 0.5) / self.w - 0.5) * aspect, (ys.mean() + 0.5) / self.h - 0.5)
                um, vm = float(uv[..., 0][m].mean()), float(uv[..., 1][m].mean())
                self.params[k] = dict(ref=t, s=s, sv=sv, ox=um / (s * self.h) - sc[0],
                                      oy=sv * vm / (s * self.h) - sc[1], cobertura_ref=round(float(m.mean()), 4))
        if not self.params:
            raise SystemExit("El pase no tiene ningún plano con cobertura suficiente.")

    def textura(self, t: int) -> tuple[np.ndarray, np.ndarray]:
        """RGBA float32 (X, Y, peso, índice) y el índice crudo del cuadro t."""
        out = np.zeros((self.h, self.w, 4), np.float32)
        out[..., 3] = -1.0
        p = leer_pase(self.carpeta, t)
        if p is None:
            return out, np.full((self.h, self.w), -1, np.int16)
        uv, idx = p
        for k, q in self.params.items():
            m = idx == k
            out[..., 0][m] = uv[..., 0][m] / (q["s"] * self.h) - q["ox"]
            out[..., 1][m] = q["sv"] * uv[..., 1][m] / (q["s"] * self.h) - q["oy"]
            out[..., 3][m] = k
        dentro = out[..., 3] >= 0
        # rampa del borde con la zona sin pase (no entre dos planos): distancia en píxeles de salida
        dist = cv2.distanceTransform(dentro.astype(np.uint8), cv2.DIST_L2, 5) * (self.out_h / self.h)
        x = np.clip(dist / max(self.borde_px, 1e-3), 0.0, 1.0)
        out[..., 2] = np.where(dentro, x * x * (3.0 - 2.0 * x), 0.0)
        return out, idx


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
    p.add_argument("--comprobar-identidad", action="store_true",
                   help="compara el shader parcheado (u_paseOn=0) con el original en el primer cuadro")
    return p.parse_args()


def main() -> int:
    a = _args()
    item_dir = a.item_dir.resolve()
    meta = load_meta(item_dir)
    if meta.get("kind") != "video":
        raise SystemExit("Este prototipo solo acepta clips de video.")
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
    d_ref = [0.5] * MAX_PLANOS
    for k, q in pase.params.items():
        d = np.frombuffer(_read_exr_norm(exr_files[min(q["ref"], len(exr_files) - 1)], dep_w, dep_h, d_min, d_span),
                          np.float32).reshape(dep_h, dep_w)
        uv, idx = leer_pase(carpeta_uv, q["ref"])
        m = cv2.resize((idx == k).astype(np.uint8), (dep_w, dep_h), interpolation=cv2.INTER_NEAREST) > 0
        v = float(d[m].mean()) if m.any() else 0.5
        d_ref[k] = 1.0 - v if settings["invert"] else v
        q["d_ref"] = round(d_ref[k], 4)
    print(json.dumps({"pase": str(carpeta_uv), "tamano": [pase.w, pase.h], "planos": pase.params}), flush=True)

    # GL
    ctx = moderngl.create_standalone_context()
    original = (SHADERS_DIR / "drifting_core.glsl").read_text(encoding="utf-8")
    prog = ctx.program(vertex_shader=_VS_SRC, fragment_shader="#version 330 core\n" + parchear_shader(original))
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
        raise SystemExit(f"Uniforms ausentes en el shader parcheado (¿geoAmt = 0?): {ausentes}")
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
    identidad = None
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
        if i == 0 and a.comprobar_identidad:
            prog0 = ctx.program(vertex_shader=_VS_SRC, fragment_shader="#version 330 core\n" + original)
            _configure_program_static(prog0, settings, src_w, src_h, dep_w, dep_h, parallax=0.0)
            _set_uniform(prog0, "u_time", 0.0)
            vao0 = ctx.simple_vertex_array(prog0, vbo, "a_pos")
            fbo.use()
            vao0.render(moderngl.TRIANGLES)
            ref = np.frombuffer(fbo.read(components=3, alignment=1), np.uint8).reshape(out_h, out_w, 3)[::-1]
            dif = np.abs(ref.astype(np.int16) - izq.astype(np.int16))
            identidad = {"identidad_paseOff_vs_original_max_dif": int(dif.max()),
                         "pixeles_distintos": int((dif.max(axis=2) > 0).sum()),
                         "bytes_iguales": bool(ref.tobytes() == izq.tobytes()),
                         "pixeles": out_w * out_h}
            print(json.dumps(identidad), flush=True)
            vao0.release()
            prog0.release()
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
               "identidad": identidad, "planos": pase.params, "settings": settings}
    a.output.with_suffix(".json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in resumen.items() if k != "settings"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
