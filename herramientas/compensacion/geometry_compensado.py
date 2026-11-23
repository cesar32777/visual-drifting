"""Prototipo: compensación de cámara para el efecto Geometry (fuera de la app).

Mide el flujo óptico denso entre cuadros consecutivos, lo acumula en un mapa de
coordenadas por cuadro (para cada punto del cuadro t, su posición en el cuadro de
referencia) y hace que geometry() evalúe el patrón en esas coordenadas. Produce un
MP4 lado a lado: Geometry fijo a la pantalla | Geometry compensado, mismos valores.

No toca app/shaders/drifting_core.glsl: el shader se parchea en memoria. Con
u_geoTrack = 0 el programa parcheado da la misma salida que el original
(--comprobar-identidad lo verifica byte a byte en el primer cuadro).

Uso (desde la raíz del repo, con PYTHONPATH apuntando al repo):
  python herramientas/compensacion/geometry_compensado.py \
      --item-dir D:/drifting-video/videos/mixkit-50847-avance-bosque --frames 120 \
      --output D:/drifting-video/pruebas/geometry-compensacion-camara.mp4 --medir 12
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import cv2
import moderngl
import numpy as np
from PIL import Image, ImageDraw, ImageFont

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


# ---------- shader ----------

def _sub(texto: str, viejo: str, nuevo: str, veces: int = 1) -> str:
    n = texto.count(viejo)
    if n != veces:
        raise RuntimeError(
            f"El shader cambió: se esperaban {veces} apariciones de {viejo!r} y hay {n}. "
            "Hay que actualizar el parche de este script."
        )
    return texto.replace(viejo, nuevo)


def parchear_shader(src: str) -> str:
    """Devuelve el shader con geometry() leyendo el patrón en coordenadas de referencia.

    u_coord: mapa RG (UV del cuadro de referencia para cada punto del cuadro actual).
    u_depthRef: profundidad del cuadro de referencia (da el tamaño y la fase del patrón).
    u_geoTrack: 0 = fijo a la pantalla (salida original), 1 = compensado.
    Las máscaras (superficie, juntas) siguen leyendo el cuadro actual.
    """
    src = _sub(
        src,
        "out vec4 outColor;",
        "out vec4 outColor;\n"
        "uniform sampler2D u_coord;\nuniform sampler2D u_depthRef;\nuniform float u_geoTrack;\n",
    )
    ini = src.index("vec3 geometry(vec3 base, vec2 q) {")
    fin = src.index("\nvoid main()", ini)
    cuerpo = src[ini:fin]
    cuerpo = _sub(
        cuerpo,
        "float Z = mix(1.0, mix(1.9, 0.8, D), k);",
        "vec2 qp = mix(q, textureLod(u_coord, muv(q), 0.0).rg, u_geoTrack);\n"
        "  float dRef = textureLod(u_depthRef, muv(qp), u_dfine + 2.0).r;\n"
        "  float Dp = mix(D, mix(dRef, 1.0 - dRef, u_invert), u_geoTrack);\n"
        "  float Z = mix(1.0, mix(1.9, 0.8, Dp), k);",
    )
    cuerpo = _sub(cuerpo, "(q - 0.5)", "(qp - 0.5)", 2)       # celdas en espejo y tesela
    cuerpo = _sub(cuerpo, "D * k * 1.5", "Dp * k * 1.5")      # fase de los anillos
    cuerpo = _sub(cuerpo, "D * 0.5)", "Dp * 0.5)")            # tono
    return src[:ini] + cuerpo + src[fin:]


# ---------- flujo ----------

class FlujoDIS:
    nombre = "DIS"

    def __init__(self, preset: str) -> None:
        presets = {
            "ultrafast": cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST,
            "fast": cv2.DISOPTICAL_FLOW_PRESET_FAST,
            "medium": cv2.DISOPTICAL_FLOW_PRESET_MEDIUM,
        }
        self.dis = cv2.DISOpticalFlow_create(presets[preset])
        self.nombre = f"DIS {preset}"

    def calcular(self, actual: np.ndarray, previo: np.ndarray) -> np.ndarray:
        """Flujo hacia atrás: para cada píxel del cuadro actual, su desplazamiento al previo."""
        return self.dis.calc(actual, previo, None)


class MapaAcumulado:
    """Desplazamiento acumulado: posición en la referencia = píxel + dsp (en píxeles del flujo).

    Fuera del cuadro previo se repite el desplazamiento del borde: lo que entra al cuadro
    queda con una coordenada extrapolada, continua con lo que ya había.
    """

    def __init__(self, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.gx, self.gy = np.meshgrid(
            np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)
        )
        self.dsp = np.zeros((h, w, 2), np.float32)

    def avanzar(self, flujo_atras: np.ndarray) -> None:
        bx = self.gx + flujo_atras[..., 0]
        by = self.gy + flujo_atras[..., 1]
        previo = cv2.remap(self.dsp, bx, by, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        self.dsp = flujo_atras + previo

    def uv(self) -> np.ndarray:
        out = np.empty((self.h, self.w, 2), np.float32)
        out[..., 0] = (self.gx + 0.5 + self.dsp[..., 0]) / self.w
        out[..., 1] = (self.gy + 0.5 + self.dsp[..., 1]) / self.h
        return out

    def fuera_de_referencia(self) -> float:
        uv = self.uv()
        fuera = (uv[..., 0] < 0) | (uv[..., 0] > 1) | (uv[..., 1] < 0) | (uv[..., 1] > 1)
        return float(fuera.mean())

    def muestrear(self, pts: np.ndarray) -> np.ndarray:
        """Posición en la referencia (px del flujo) de puntos dados en px del flujo."""
        mx = pts[:, 0].astype(np.float32).reshape(1, -1)
        my = pts[:, 1].astype(np.float32).reshape(1, -1)
        d = cv2.remap(self.dsp, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return pts + d.reshape(-1, 2)


# ---------- medición independiente del flujo ----------

class MedidorSIFT:
    """Correspondencias directas referencia <-> cuadro t (sin acumular nada) para medir
    cuánto se aparta el mapa acumulado de la posición real en la referencia."""

    def __init__(self, ref_gray: np.ndarray) -> None:
        self.sift = cv2.SIFT_create(nfeatures=6000)
        self.kp0, self.des0 = self.sift.detectAndCompute(ref_gray, None)
        self.bf = cv2.BFMatcher(cv2.NORM_L2)

    def medir(self, gray: np.ndarray, mapa: MapaAcumulado, escala: float, depth: np.ndarray) -> dict:
        kp, des = self.sift.detectAndCompute(gray, None)
        if des is None or len(kp) < 20:
            return {"n": 0}
        pares = self.bf.knnMatch(des, self.des0, k=2)
        buenos = [m for m, n in (p for p in pares if len(p) == 2) if m.distance < 0.7 * n.distance]
        if len(buenos) < 20:
            return {"n": len(buenos)}
        xt = np.float32([kp[m.queryIdx].pt for m in buenos])
        x0 = np.float32([self.kp0[m.trainIdx].pt for m in buenos])
        # escena estática: se descartan correspondencias que no cumplen la geometría epipolar
        _, mask = cv2.findFundamentalMat(xt, x0, cv2.FM_RANSAC, 1.5, 0.999)
        if mask is None:
            return {"n": 0}
        ok = mask.ravel().astype(bool)
        xt, x0 = xt[ok], x0[ok]
        # el mapa vive en la resolución del flujo
        pred = (mapa.muestrear((xt + 0.5) * escala - 0.5) + 0.5) / escala - 0.5
        err = np.linalg.norm(pred - x0, axis=1)
        mov = np.linalg.norm(xt - x0, axis=1)
        dh, dw = depth.shape
        ix = np.clip((xt[:, 0] / gray.shape[1] * dw).astype(int), 0, dw - 1)
        iy = np.clip((xt[:, 1] / gray.shape[0] * dh).astype(int), 0, dh - 1)
        cerca = depth[iy, ix] > 0.30
        res = {
            "n": int(len(err)),
            "err_mediana_px": round(float(np.median(err)), 2),
            "err_p90_px": round(float(np.percentile(err, 90)), 2),
            "mov_mediana_px": round(float(np.median(mov)), 2),
            "mov_p90_px": round(float(np.percentile(mov, 90)), 2),
            "n_cerca": int(cerca.sum()),
        }
        if cerca.sum() >= 5:
            res["err_mediana_cerca_px"] = round(float(np.median(err[cerca])), 2)
            res["err_p90_cerca_px"] = round(float(np.percentile(err[cerca], 90)), 2)
            res["mov_mediana_cerca_px"] = round(float(np.median(mov[cerca])), 2)
        return res


def residuo(dis, gray: np.ndarray, ref_gray: np.ndarray, mapa: MapaAcumulado) -> np.ndarray:
    """Error del mapa en px del flujo: se lleva la referencia al cuadro actual con el mapa
    acumulado y se mide el flujo que todavía falta entre esa imagen y el cuadro real (un solo
    salto corto, sin acumular). En zonas destapadas no hay correspondencia y el valor es alto."""
    warp = cv2.remap(ref_gray, mapa.gx + mapa.dsp[..., 0], mapa.gy + mapa.dsp[..., 1],
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.linalg.norm(dis.calc(gray, warp, None), axis=2)


def resumen_residuo(mag_px: np.ndarray, cerca: np.ndarray) -> dict:
    def st(v: np.ndarray, suf: str) -> dict:
        if v.size == 0:
            return {}
        return {
            f"res_mediana{suf}_px": round(float(np.median(v)), 2),
            f"res_p90{suf}_px": round(float(np.percentile(v, 90)), 2),
            f"res_mas_de_20px{suf}": round(float((v > 20).mean()), 3),
        }
    out = st(mag_px.ravel(), "")
    out.update(st(mag_px[cerca], "_cerca"))
    return out


# ---------- utilidades ----------

def _etiqueta(texto: str, alto: int = 44) -> np.ndarray:
    try:
        fuente = ImageFont.truetype("arial.ttf", 26)
    except OSError:
        fuente = ImageFont.load_default()
    ancho = int(ImageDraw.Draw(Image.new("RGB", (8, 8))).textlength(texto, font=fuente)) + 28
    im = Image.new("RGB", (ancho, alto), (0, 0, 0))
    ImageDraw.Draw(im).text((14, 7), texto, font=fuente, fill=(255, 255, 255))
    return np.asarray(im)


def _args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--item-dir", required=True, type=Path)
    p.add_argument("--model", default="vitb")
    p.add_argument("--start", type=int, default=0, help="cuadro de referencia (inicio del tramo)")
    p.add_argument("--frames", type=int, default=120)
    p.add_argument("--flow-width", type=int, default=960, help="ancho al que se mide el flujo")
    p.add_argument("--dis-preset", default="medium", choices=["ultrafast", "fast", "medium"])
    p.add_argument("--out-height", type=int, default=720, help="alto de cada mitad del MP4")
    p.add_argument("--settings-json", default="{}", help="valores que pisan los de meta.json")
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--medir", type=int, default=0, help="cada N cuadros, error del mapa contra SIFT")
    p.add_argument("--cuadros", type=Path, default=None, help="carpeta para PNG sueltos y diagnóstico")
    p.add_argument("--cada", type=int, default=24, help="cada cuántos cuadros se guarda un PNG")
    p.add_argument("--comprobar-identidad", action="store_true",
                   help="compara el shader parcheado (u_geoTrack=0) con el original en el primer cuadro")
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
    fw = a.flow_width
    fh = int(round(fw * src_h / src_w))
    escala = fw / src_w
    dep_w, dep_h = _exr_size(exr_files[0])

    # GL
    ctx = moderngl.create_standalone_context()
    original = (SHADERS_DIR / "drifting_core.glsl").read_text(encoding="utf-8")
    prog = ctx.program(vertex_shader=_VS_SRC,
                       fragment_shader="#version 330 core\n" + parchear_shader(original))
    quad = np.array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1], dtype="f4")
    vbo = ctx.buffer(quad.tobytes())
    vao = ctx.simple_vertex_array(prog, vbo, "a_pos")
    tex_color, tex_depth, fbo = _make_textures_and_fbo(ctx, src_w, src_h, dep_w, dep_h, out_w, out_h)
    tex_coord = ctx.texture((fw, fh), 2, dtype="f4", alignment=1)
    tex_coord.filter = (moderngl.LINEAR, moderngl.LINEAR)
    tex_coord.repeat_x = tex_coord.repeat_y = False
    tex_dref = ctx.texture((dep_w, dep_h), 1, dtype="f4", alignment=1)
    tex_dref.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
    tex_dref.repeat_x = tex_dref.repeat_y = False
    _configure_program_static(prog, settings, src_w, src_h, dep_w, dep_h, parallax=0.0)
    tex_color.use(location=0)
    tex_depth.use(location=1)
    tex_coord.use(location=2)
    tex_dref.use(location=3)
    _set_uniform(prog, "u_coord", 2)
    _set_uniform(prog, "u_depthRef", 3)
    ausentes = [n for n in ("u_coord", "u_depthRef", "u_geoTrack") if n not in prog]
    if ausentes:
        raise SystemExit(f"Uniforms ausentes en el shader parcheado: {ausentes}")

    def render(track: float) -> np.ndarray:
        prog["u_geoTrack"].value = track
        fbo.use()
        vao.render(moderngl.TRIANGLES)
        buf = np.frombuffer(fbo.read(components=3, alignment=1), np.uint8)
        return buf.reshape(out_h, out_w, 3)[::-1]

    # entrada y salida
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

    et_izq, et_der = _etiqueta("Fijo a la pantalla"), _etiqueta("Compensado")
    flujo = FlujoDIS(a.dis_preset)
    mapa = MapaAcumulado(fw, fh)
    medidor = None
    ref_bgr = None
    ref_gray = None
    prev_gray = None
    t_flujo: list[float] = []
    t_acum: list[float] = []
    mediciones: list[dict] = []
    frame_bytes = src_w * src_h * 3

    for _ in range(a.start):                       # descartar hasta el cuadro de referencia
        if len(_read_exact(proc_in.stdout, frame_bytes)) != frame_bytes:
            raise SystemExit("El clip es más corto que --start.")

    hechos = 0
    for i in range(a.frames):
        raw = _read_exact(proc_in.stdout, frame_bytes)
        if len(raw) != frame_bytes:
            break
        n_cuadro = a.start + i
        rgb = np.frombuffer(raw, np.uint8).reshape(src_h, src_w, 3)
        gray_full = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        gray = cv2.resize(gray_full, (fw, fh), interpolation=cv2.INTER_AREA)
        depth_bytes = _read_exr_norm(exr_files[min(n_cuadro, len(exr_files) - 1)], dep_w, dep_h, d_min, d_span)

        if i == 0:
            tex_dref.write(depth_bytes)
            tex_dref.build_mipmaps()
            ref_bgr = cv2.cvtColor(cv2.resize(rgb, (fw, fh), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR)
            ref_gray = gray
            if a.medir:
                medidor = MedidorSIFT(gray_full)
        else:
            t0 = time.perf_counter()
            f = flujo.calcular(gray, prev_gray)
            t1 = time.perf_counter()
            mapa.avanzar(f)
            t2 = time.perf_counter()
            t_flujo.append(t1 - t0)
            t_acum.append(t2 - t1)
        prev_gray = gray

        tex_color.write(raw)
        tex_color.build_mipmaps()
        tex_depth.write(depth_bytes)
        tex_depth.build_mipmaps()
        tex_coord.write(np.ascontiguousarray(mapa.uv()).tobytes())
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
            dif = int(np.abs(ref.astype(np.int16) - izq.astype(np.int16)).max())
            print(json.dumps({"identidad_track0_vs_original_max_dif": dif}), flush=True)
        der = render(1.0)

        lado = np.concatenate([izq, der], axis=1)
        lado[8:8 + et_izq.shape[0], 8:8 + et_izq.shape[1]] = et_izq
        lado[8:8 + et_der.shape[0], out_w + 8:out_w + 8 + et_der.shape[1]] = et_der
        proc_out.stdin.write(np.ascontiguousarray(lado).tobytes())
        hechos += 1

        ultimo = i == a.frames - 1
        if a.medir and medidor is not None and i > 0 and (i % a.medir == 0 or ultimo):
            depth = np.frombuffer(depth_bytes, np.float32).reshape(dep_h, dep_w)
            m = {"cuadro": i, "fuera_de_referencia": round(mapa.fuera_de_referencia(), 4)}
            m.update(medidor.medir(gray_full, mapa, escala, depth))
            cerca = cv2.resize(depth, (fw, fh), interpolation=cv2.INTER_AREA) > 0.30
            m["fraccion_cerca"] = round(float(cerca.mean()), 3)
            m.update(resumen_residuo(residuo(flujo.dis, gray, ref_gray, mapa) / escala, cerca))
            mediciones.append(m)
            print(json.dumps(m), flush=True)
        if a.cuadros and (i % a.cada == 0 or ultimo):
            Image.fromarray(lado).save(a.cuadros / f"lado_{i:04d}.png")
            # diagnóstico del mapa: cuadro actual | referencia llevada al cuadro actual | diferencia
            act = cv2.cvtColor(cv2.resize(rgb, (fw, fh), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR)
            warp = cv2.remap(ref_bgr, mapa.gx + mapa.dsp[..., 0], mapa.gy + mapa.dsp[..., 1],
                             cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            # error del mapa en px de la fuente: negro = 0, rojo = 40 o más
            mag = residuo(flujo.dis, gray, ref_gray, mapa) / escala
            calor = cv2.applyColorMap(np.clip(mag * (255.0 / 40.0), 0, 255).astype(np.uint8), cv2.COLORMAP_TURBO)
            cv2.imwrite(str(a.cuadros / f"diag_{i:04d}.jpg"), np.concatenate([act, warp, calor], axis=1))

    proc_out.stdin.close()
    proc_in.kill()
    proc_in.wait()
    rc = proc_out.wait()
    ctx.release()
    if rc != 0:
        raise SystemExit(f"ffmpeg falló al escribir (código {rc}).")

    resumen = {
        "salida": str(a.output),
        "cuadros": hechos,
        "fps": fps,
        "flujo": flujo.nombre,
        "resolucion_flujo": [fw, fh],
        "flujo_ms_por_cuadro_media": round(1000 * float(np.mean(t_flujo)), 1) if t_flujo else None,
        "flujo_ms_por_cuadro_max": round(1000 * float(np.max(t_flujo)), 1) if t_flujo else None,
        "acumular_ms_por_cuadro_media": round(1000 * float(np.mean(t_acum)), 1) if t_acum else None,
        "settings": settings,
        "mediciones": mediciones,
    }
    a.output.with_suffix(".json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in resumen.items() if k not in ("settings", "mediciones")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
