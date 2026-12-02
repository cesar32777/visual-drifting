"""Cadena de producción del pase de posición en un solo comando (ADR 0011).

Para un item de la app (carpeta con source.mp4 y meta.json) deja en --salida el pase de posición listo para la app y
su malla de vista previa. Llama a los scripts de herramientas/ sin copiar su lógica, en este orden:

   1. solve          Blender, tracking/pase_uv.py --solo-solve --pistas           -> solve/ (camara.json, pistas.json)
   2. exportar       colmap_exportar.py (+ stereo/fusion.cfg con las referencias)   -> denso/ (images, sparse, cfg)
   3. patch_match    colmap patch_match_stereo, consistencia geométrica   [GPU]     -> denso/stereo/{depth,normal}_maps
   4. refinar        refinar_profundidad.py (radio 5, salto 0,1)                    -> denso_refinado/
   5. fusion         colmap stereo_fusion (geometric, min_num_pixels 2)             -> malla/fused.ply
   6. poisson        colmap poisson_mesher (defectos)                               -> malla/poisson.ply
   7. limpiar        Blender, limpiar_malla.py (tau 0,01, lambda 0,02)               -> malla/poisson_limpia.ply
   8. recorte        recortar_espacio_libre.py (margen 0,05, 3 votos)               -> malla/malla_recortada.ply
   9. suavizado      suavizar_malla.py --dispositivo cuda                  [GPU]     -> malla/malla_suave.ply
  10. render         Blender, render_malla.py --suave --dispositivo GPU    [GPU]     -> pase/{posicion,normal,render.json}
  11. vista_previa   Blender, malla_vista_previa.py                                 -> pase/vista_previa/

Los parámetros por defecto son los de la variante r5v3 (2026-11-30-silueta-bordes) más el suavizado de T42
(2026-11-30-suavizado-malla), y los del solve y el denso de la calle (2026-11-29-pase-de-posicion y
2026-11-29-pase-de-posicion-colmap). --sin-suavizado salta el paso 9 y el render toma la malla recortada.

Reanudable: cada paso deja <salida>/cadena/<paso>.json con una clave (hash del script, sus argumentos y la firma
de las salidas de los pasos de los que depende: tamaño y fecha de cada archivo) y la firma de sus propias salidas.
Si la clave coincide y las salidas siguen igual, el paso se salta. Si un paso se rehace, sus salidas cambian y los
pasos siguientes se rehacen también. --rehacer <paso> fuerza uno. Log de cada paso en <salida>/cadena/<nn>_<paso>.log
y tiempos en <salida>/cadena/tiempos.json (también la espera del candado, aparte).

GPU: los pasos marcados toman el candado D:/drifting-video/gpu.lock (mkdir; si existe, reintenta cada 20 s) y lo
sueltan al terminar, también si fallan. Los de CPU (Poisson, etc.) no lo toman.

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/cadena_pase_posicion.py \
        --item D:/drifting-video/pruebas/2026-11-28-pase-en-render/items/calle \
        --salida D:/drifting-video/pruebas/2026-12-01-cadena-pase-posicion/calle

Al final imprime el registro para el meta.json del item: {"pase_posicion": {"dir": <salida>/pase, "solve": <salida>/solve}}
(también en <salida>/registro.json). La cadena no toca el item.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
HERR = os.path.dirname(AQUI)
BLENDER = "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe"
PY = "D:/drifting-video/sam2/.venv/Scripts/python.exe"
COLMAP = "D:/drifting-video/colmap/4.2.1/bin/colmap.exe"
CANDADO = "D:/drifting-video/gpu.lock"

# Solve de la calle (2026-11-29-pase-de-posicion/LEEME.md, "Comandos") + las opciones de robustez de T50
# (2026-12-01-solve-estable/LEEME.md). --cuadros se agrega aparte.
ARGS_SOLVE = ("--focal 1000 --focal-fija --error-limpieza 2 --keyframes 1 30 --detectar-cada 20 "
              "--umbral-deteccion 0.1 --distancia-minima 40 --planos 4 --superficie plano "
              "--filtro-epipolar --limpieza iterativa --silenciar-marcas")
# patch_match de 2026-11-29-pase-de-posicion-colmap (correr_pm.sh).
ARGS_PM = ["--PatchMatchStereo.geom_consistency", "1", "--PatchMatchStereo.filter", "1",
           "--PatchMatchStereo.min_triangulation_angle", "0.5",
           "--PatchMatchStereo.filter_min_triangulation_angle", "1"]
PASOS = ["solve", "exportar", "patch_match", "refinar", "fusion", "poisson", "limpiar", "recorte", "suavizado",
         "render", "vista_previa"]


def es_enlace(ruta):
    return os.path.islink(ruta) or os.path.isjunction(ruta)


def borrar(ruta):
    """Borra un archivo o carpeta sin seguir uniones ni enlaces (refinar_profundidad deja images/ como unión a denso)."""
    if es_enlace(ruta):
        os.rmdir(ruta) if os.path.isdir(ruta) else os.unlink(ruta)
    elif os.path.isdir(ruta):
        for e in os.listdir(ruta):
            borrar(os.path.join(ruta, e))
        os.rmdir(ruta)
    elif os.path.exists(ruta):
        os.unlink(ruta)


def firma(rutas):
    """Tamaño y fecha de cada archivo bajo las rutas (sin seguir uniones). None si falta alguna ruta."""
    filas = []
    for r in rutas:
        if not os.path.exists(r):
            return None
        if os.path.isfile(r):
            st = os.stat(r)
            filas.append([r, st.st_size, st.st_mtime_ns])
            continue
        pend = [r]
        while pend:
            d = pend.pop()
            for e in sorted(os.scandir(d), key=lambda x: x.name):
                if es_enlace(e.path):
                    filas.append([e.path, "enlace", os.path.realpath(e.path)])
                elif e.is_dir():
                    pend.append(e.path)
                else:
                    st = e.stat()
                    filas.append([e.path, st.st_size, st.st_mtime_ns])
    return hashlib.sha1(json.dumps(filas).encode()).hexdigest()


def hash_archivo(ruta):
    return hashlib.sha1(open(ruta, "rb").read()).hexdigest()


class Candado:
    """D:/drifting-video/gpu.lock: mkdir para tomarlo, rmdir para soltarlo."""

    def __init__(self, log):
        self.log, self.espera, self.tomado = log, 0.0, False

    def __enter__(self):
        t0, avisado = time.time(), False
        while True:
            try:
                os.mkdir(CANDADO)
                self.tomado = True
                break
            except FileExistsError:
                if not avisado:
                    self.log(f"  GPU ocupada ({CANDADO} existe): reintento cada 20 s")
                    avisado = True
                time.sleep(20)
        self.espera = time.time() - t0
        self.log(f"  candado GPU tomado (espera {self.espera:.0f} s)")
        return self

    def __exit__(self, *exc):
        if self.tomado:  # si se cortó mientras esperaba, el candado es de otro: no se toca
            os.rmdir(CANDADO)
            self.tomado = False
            self.log("  candado GPU soltado")
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--item", required=True, help="carpeta del item (source.mp4 y meta.json)")
    ap.add_argument("--salida", required=True, help="carpeta de trabajo (fuera del repo); el pase queda en <salida>/pase")
    ap.add_argument("--sin-suavizado", action="store_true", help="salta suavizar_malla.py")
    ap.add_argument("--rehacer", nargs="+", default=[], choices=PASOS, help="fuerza estos pasos aunque estén al día")
    ap.add_argument("--hasta", choices=PASOS, help="para después de este paso")
    ap.add_argument("--args-solve", default=ARGS_SOLVE, help="argumentos de pase_uv.py (los de la calle por defecto)")
    ap.add_argument("--rejilla", type=int, default=10, help="un cuadro clave cada N (colmap_exportar.py)")
    ap.add_argument("--referencias", type=int, nargs="*",
                    help="cuadros clave extra (por defecto el del medio, n/2 - 1, y el último, n - 1: 119 y 239 en 240)")
    ap.add_argument("--vecinos", type=int, nargs="+", default=[10, 20, 40, 60, 90, 120])
    ap.add_argument("--radio", type=int, default=5, help="refinar_profundidad.py")
    ap.add_argument("--min-pixeles", type=int, default=2, help="StereoFusion.min_num_pixels")
    ap.add_argument("--margen", type=float, default=0.05, help="recortar_espacio_libre.py")
    ap.add_argument("--votos", type=int, default=3, help="recortar_espacio_libre.py")
    ap.add_argument("--render-cpu", action="store_true", help="render_malla.py en CPU (sin candado)")
    ap.add_argument("--blender", default=BLENDER)
    ap.add_argument("--python", default=PY, help="venv de SAM 2 (numpy, OpenCV, torch)")
    ap.add_argument("--colmap", default=COLMAP)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    item, S = os.path.abspath(a.item), os.path.abspath(a.salida)
    clip = os.path.join(item, "source.mp4")
    meta = json.load(open(os.path.join(item, "meta.json"), encoding="utf-8"))
    n = int(meta["frame_count"])
    refs = a.referencias if a.referencias is not None else sorted({n // 2 - 1, n - 1})
    C = os.path.join(S, "cadena")
    os.makedirs(C, exist_ok=True)
    reg_cadena = open(os.path.join(C, "cadena.log"), "a", encoding="utf-8")

    def log(msg):
        linea = f"{time.strftime('%H:%M:%S')} {msg}"
        print(linea, flush=True)
        reg_cadena.write(linea + "\n")
        reg_cadena.flush()

    sol, den, ref, mal, pase = (os.path.join(S, x) for x in ("solve", "denso", "denso_refinado", "malla", "pase"))
    sv, st = os.path.join(sol, "camara.json"), os.path.join(den, "stereo")
    blender = [a.blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python"]
    pyz = [a.python, "-u"]
    malla_render = os.path.join(mal, "malla_recortada.ply" if a.sin_suavizado else "malla_suave.ply")

    def fusion_cfg():
        # 2026-11-29-malla-cuadros-clave, paso 0: fusion.cfg = las referencias de patch-match.cfg (líneas impares)
        lineas = open(os.path.join(st, "patch-match.cfg"), encoding="utf-8").read().splitlines()
        with open(os.path.join(st, "fusion.cfg"), "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(x + "\n" for x in lineas[0::2]))

    def vaciar_mapas():
        for d in ("depth_maps", "normal_maps", "consistency_graphs"):
            borrar(os.path.join(st, d))
            os.makedirs(os.path.join(st, d))

    # paso: (script o None, comando, entradas externas, pasos previos, salidas, a borrar antes, GPU, después)
    pasos = {
        "solve": dict(
            script=os.path.join(HERR, "tracking", "pase_uv.py"),
            cmd=blender + [os.path.join(HERR, "tracking", "pase_uv.py"), "--", "--clip", clip, "--salida", sol,
                           "--cuadros", str(n)] + a.args_solve.split() + ["--solo-solve", "--pistas"],
            entradas=[clip], previos=[], salidas=[sv, os.path.join(sol, "pistas.json")], borrar=[sol]),
        "exportar": dict(
            script=os.path.join(AQUI, "colmap_exportar.py"),
            cmd=pyz + [os.path.join(AQUI, "colmap_exportar.py"), "--solve", sol, "--clip", clip, "--salida", den,
                       "--rejilla", str(a.rejilla), "--referencias", *map(str, refs),
                       "--vecinos", *map(str, a.vecinos)],
            entradas=[clip], previos=["solve"], borrar=[den], despues=fusion_cfg,
            salidas=[os.path.join(den, "images"), os.path.join(den, "sparse"), os.path.join(den, "exportar.json"),
                     os.path.join(st, "patch-match.cfg"), os.path.join(st, "fusion.cfg")]),
        "patch_match": dict(
            cmd=[a.colmap, "patch_match_stereo", "--workspace_path", den] + ARGS_PM, gpu=True,
            previos=["exportar"], antes=vaciar_mapas,
            salidas=[os.path.join(st, "depth_maps"), os.path.join(st, "normal_maps")]),
        "refinar": dict(
            script=os.path.join(AQUI, "refinar_profundidad.py"),
            cmd=pyz + [os.path.join(AQUI, "refinar_profundidad.py"), "--denso", den, "--salida", ref,
                       "--radio", str(a.radio)],
            previos=["exportar", "patch_match"], borrar=[ref],
            salidas=[os.path.join(ref, "stereo"), os.path.join(ref, "sparse"), os.path.join(ref, "refinado.json")]),
        "fusion": dict(
            cmd=[a.colmap, "stereo_fusion", "--workspace_path", ref, "--input_type", "geometric",
                 "--output_path", os.path.join(mal, "fused.ply"), "--StereoFusion.min_num_pixels", str(a.min_pixeles)],
            previos=["refinar"], borrar=[os.path.join(mal, "fused.ply"), os.path.join(mal, "fused.ply.vis")],
            salidas=[os.path.join(mal, "fused.ply"), os.path.join(mal, "fused.ply.vis")]),
        "poisson": dict(
            cmd=[a.colmap, "poisson_mesher", "--input_path", os.path.join(mal, "fused.ply"),
                 "--output_path", os.path.join(mal, "poisson.ply")],
            previos=["fusion"], borrar=[os.path.join(mal, "poisson.ply")], salidas=[os.path.join(mal, "poisson.ply")]),
        "limpiar": dict(
            script=os.path.join(AQUI, "limpiar_malla.py"),
            cmd=blender + [os.path.join(AQUI, "limpiar_malla.py"), "--", "--malla", os.path.join(mal, "poisson.ply"),
                           "--nube", os.path.join(mal, "fused.ply"), "--solve", sol,
                           "--salida", os.path.join(mal, "poisson_limpia.ply")],
            previos=["solve", "fusion", "poisson"], borrar=[os.path.join(mal, "poisson_limpia.ply")],
            salidas=[os.path.join(mal, "poisson_limpia.ply")]),
        "recorte": dict(
            script=os.path.join(AQUI, "recortar_espacio_libre.py"),
            cmd=pyz + [os.path.join(AQUI, "recortar_espacio_libre.py"), "--malla", os.path.join(mal, "poisson_limpia.ply"),
                       "--denso", ref, "--salida", os.path.join(mal, "malla_recortada.ply"),
                       "--margen", str(a.margen), "--votos", str(a.votos)],
            previos=["refinar", "limpiar"], borrar=[os.path.join(mal, "malla_recortada.ply")],
            salidas=[os.path.join(mal, "malla_recortada.ply")]),
        "suavizado": dict(
            script=os.path.join(AQUI, "suavizar_malla.py"),
            cmd=pyz + [os.path.join(AQUI, "suavizar_malla.py"), "--malla", os.path.join(mal, "malla_recortada.ply"),
                       "--solve", sol, "--salida", os.path.join(mal, "malla_suave.ply"), "--dispositivo", "cuda"],
            gpu=True, previos=["solve", "recorte"], borrar=[os.path.join(mal, "malla_suave.ply")],
            salidas=[os.path.join(mal, "malla_suave.ply")]),
        "render": dict(
            script=os.path.join(AQUI, "render_malla.py"),
            cmd=blender + [os.path.join(AQUI, "render_malla.py"), "--", "--malla", malla_render, "--solve", sol,
                           "--salida", pase, "--suave", "--dispositivo", "CPU" if a.render_cpu else "GPU"],
            gpu=not a.render_cpu, previos=["solve", "recorte" if a.sin_suavizado else "suavizado"], borrar=[pase],
            salidas=[os.path.join(pase, "posicion"), os.path.join(pase, "normal"), os.path.join(pase, "render.json")]),
        "vista_previa": dict(
            script=os.path.join(AQUI, "malla_vista_previa.py"),
            cmd=blender + [os.path.join(AQUI, "malla_vista_previa.py"), "--", "--pase", pase],
            previos=["render"], borrar=[os.path.join(pase, "vista_previa")],
            salidas=[os.path.join(pase, "vista_previa")]),
    }
    orden = [p for p in PASOS if not (a.sin_suavizado and p == "suavizado")]
    if a.hasta:
        orden = orden[:orden.index(a.hasta) + 1]

    log(f"cadena: item {item} ({n} cuadros), salida {S}, referencias extra {refs}"
        + (", sin suavizado" if a.sin_suavizado else ""))
    firmas, tiempos, t_total = {}, [], time.time()
    for i, nom in enumerate(orden, 1):
        p = pasos[nom]
        estampa = os.path.join(C, f"{nom}.json")
        previas = {q: firmas[q] for q in p.get("previos", [])}
        clave = hashlib.sha1(json.dumps(dict(
            cmd=p["cmd"], script=hash_archivo(p["script"]) if p.get("script") else None,
            entradas=firma(p.get("entradas", [])), previas=previas)).encode()).hexdigest()
        viejo = json.load(open(estampa, encoding="utf-8")) if os.path.exists(estampa) else {}
        f_sal = firma(p["salidas"])
        if nom not in a.rehacer and viejo.get("clave") == clave and f_sal is not None and viejo.get("salidas") == f_sal:
            firmas[nom] = f_sal
            log(f"[{i:02d}] {nom}: al día, se salta (hecho en {viejo.get('segundos')} s)")
            tiempos.append(dict(paso=nom, estado="saltado", segundos=0.0, segundos_original=viejo.get("segundos")))
            continue
        motivo = ("forzado" if nom in a.rehacer else "sin estampa" if not viejo else "salidas cambiadas o faltan"
                  if viejo.get("clave") == clave else "entradas cambiadas")
        ruta_log = os.path.join(C, f"{i:02d}_{nom}.log")
        log(f"[{i:02d}] {nom}: corre ({motivo}); log {ruta_log}")
        if os.path.exists(estampa):
            os.unlink(estampa)
        for r in p.get("borrar", []):
            borrar(r)
        for r in p["salidas"]:
            os.makedirs(os.path.dirname(r), exist_ok=True)
        candado = Candado(log) if p.get("gpu") else None
        espera, t0 = 0.0, None
        try:
            if candado:
                candado.__enter__()
                espera = candado.espera
            t0 = time.time()
            if p.get("antes"):
                p["antes"]()
            with open(ruta_log, "wb") as fl:
                fl.write((" ".join(f'"{x}"' if " " in x else x for x in p["cmd"]) + "\n\n").encode())
                fl.flush()
                rc = subprocess.run(p["cmd"], stdout=fl, stderr=subprocess.STDOUT, cwd=S).returncode
            if rc == 0 and p.get("despues"):
                p["despues"]()
        finally:
            if candado:
                candado.__exit__(None, None, None)
        seg = round(time.time() - t0, 1)
        f_sal = firma(p["salidas"])
        if rc != 0 or f_sal is None:
            faltan = [r for r in p["salidas"] if not os.path.exists(r)]
            log(f"[{i:02d}] {nom}: FALLÓ (rc {rc}, faltan {faltan}) tras {seg} s; ver {ruta_log}")
            tiempos.append(dict(paso=nom, estado="falló", segundos=seg, espera_gpu=round(espera, 1)))
            json.dump(tiempos, open(os.path.join(C, "tiempos.json"), "w", encoding="utf-8"), indent=1)
            sys.exit(1)
        firmas[nom] = f_sal
        json.dump(dict(clave=clave, salidas=f_sal, segundos=seg, espera_gpu=round(espera, 1),
                       fin=time.strftime("%Y-%m-%d %H:%M:%S"), cmd=p["cmd"]),
                  open(estampa, "w", encoding="utf-8"), indent=1)
        log(f"[{i:02d}] {nom}: hecho en {seg} s" + (f" (más {espera:.0f} s esperando la GPU)" if espera >= 1 else ""))
        tiempos.append(dict(paso=nom, estado="hecho", segundos=seg, espera_gpu=round(espera, 1)))

    total = round(time.time() - t_total, 1)
    json.dump(dict(total_s=total, pasos=tiempos), open(os.path.join(C, "tiempos.json"), "w", encoding="utf-8"), indent=1)
    if orden[-1] == "vista_previa":
        registro = {"pase_posicion": {"dir": pase.replace("\\", "/"), "solve": sol.replace("\\", "/")}}
        json.dump(registro, open(os.path.join(S, "registro.json"), "w", encoding="utf-8"), indent=1)
        log("registro para meta.json del item: " + json.dumps(registro))
    log(f"cadena terminada en {total} s")


if __name__ == "__main__":
    main()
