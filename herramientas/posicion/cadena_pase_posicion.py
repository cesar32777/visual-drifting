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
  10. render         Blender, render_malla.py --suave --dispositivo GPU    [GPU]     -> pase_malla/ (con --sin-relleno, pase/)
 Relleno (T52 + T53/T54, 2026-12-01-cadena-completa; --sin-relleno salta del 11 al 20):
  11. huecos         rellenar_huecos.py: Laplace en 1/z en los huecos interiores    -> malla/fused_cierre.ply
  12. poisson_cierre    colmap poisson_mesher sobre la nube con el cierre           -> malla/poisson_cierre.ply
  13. limpiar_cierre    Blender, limpiar_malla.py (mismos parámetros que el 7)      -> malla/poisson_limpia_cierre.ply
  14. recorte_cierre    recortar_espacio_libre.py (mismos que el 8)                 -> malla/malla_recortada_cierre.ply
  15. suavizado_cierre  suavizar_malla.py con el sigma y kappa que el 9 infirió [GPU] -> malla/malla_suave_cierre.ply
  16. render_cierre     Blender, render_malla.py                               [GPU] -> pase_cierre/
  17. malla_relleno     malla_relleno.py (VDA del item, tol 0,5, inverso, largo 32)  -> malla/relleno_vda.ply
  18. render_relleno    Blender, render_malla.py                               [GPU] -> pase_relleno_vda/
  19. relleno_vda       relleno_vda.py --largo 32 --malla-relleno --pase-base pase_malla -> pase_relleno/ (+ relleno/, origen/)
  20. cielo            quitar_malla_sobre_cielo.py: la malla que VDA ve como cielo (cables y bordes que
                        patch-match engorda contra el cielo) pasa a cielo           -> pase/ (+ quitar_voxeles.npz)
  21. vista_previa   Blender, malla_vista_previa.py --extra malla/relleno_vda.ply --quitar -> pase/vista_previa/

Los parámetros por defecto son los de la variante r5v3 (2026-11-30-silueta-bordes) más el suavizado de T42
(2026-11-30-suavizado-malla), y los del solve y el denso de la calle (2026-11-29-pase-de-posicion y
2026-11-29-pase-de-posicion-colmap). --sin-suavizado salta los pasos 9 y 15, y el render toma la malla recortada.

Atajos (T76, 2026-12-06-cadena-rapida; ninguno cambia los valores por defecto):
  --max-image-size N    patch_match a lo sumo N px de lado (PatchMatchStereo.max_image_size). Los mapas geométricos
                        se vuelven a llevar al tamaño de los cuadros al terminar el paso 3 (vecino más cercano),
                        porque refinar, recorte y huecos los leen con la cámara a tamaño completo.
  --rejilla / --vecinos menos cuadros clave o menos fuentes por clave: el patch_match escala con los dos.
  --poisson-profundidad N  PoissonMeshing.depth de los pasos 6 y 12 (COLMAP: 13). Malla más gruesa, Poisson,
                        limpieza, recorte y suavizado más cortos.
  --sin-huecos          salta solo el cierre de huecos (11-16): malla_relleno, relleno_vda y cielo (17-20) parten
                        de pase_malla/ en vez de pase_cierre/, y origen/ no tiene 64.
  --sin-vista-previa    salta el paso 21 (la vista previa de la UI; el render de la app no la usa). El registro
                        se escribe igual.
  --rapida              atajo A de T76b: --max-image-size 960 --poisson-profundidad 11 --sin-huecos, con la rejilla
                        de 10 (con 20 se pierde la pared cercana de la calle). Unos 930 s contra 2094 s; el patrón sale
                        un 13 % más grande en la calle porque cambia la escala de referencia. No es el defecto.
                        El relleno VDA resbala de 2 a 3× más que en la cadena completa y parpadea de 1,6 a 2× más
                        (2026-12-06-rapida-resbalon); la malla resbala menos.

El relleno deja el pase que César aprobó en T54 (2026-12-01-pase-combinado): los huecos interiores se cierran con la
superficie de alrededor y la malla se rehace (pasos 11-16), y lo lejano y lo cercano sin malla ni cielo salen de VDA
fijo en el mundo (17-19). origen/frame_NNNNN.png dice de dónde sale cada píxel (0 malla, 64 cierre, 128 VDA fijo,
192 VDA por cuadro, 255 cielo); app/pase_posicion.py toma la escala del patrón solo de 0 y 64. El paso 15 no infiere
su sigma y kappa: el relleno de Laplace es liso y alarga la autocorrelación del ruido (en T52, 15,5 px / 0,02393 en
vez de 14 / 0,02194, y el relieve se movía más), así que usa los que el paso 9 midió sobre la malla sin cierre. La
profundidad VDA no se calcula aquí: se lee del item (depth_<--modelo-vda>/exr, la que genera la app) o de --vda.

Reanudable: cada paso deja <salida>/cadena/<paso>.json con una clave (hash del script, sus argumentos y la firma
de las salidas de los pasos de los que depende: tamaño y fecha de cada archivo) y la firma de sus propias salidas.
Si la clave coincide y las salidas siguen igual, el paso se salta. Si un paso se rehace, sus salidas cambian y los
pasos siguientes se rehacen también. --rehacer <paso> fuerza uno. Log de cada paso en <salida>/cadena/<nn>_<paso>.log
y tiempos en <salida>/cadena/tiempos.json (también la espera del candado, aparte).

GPU: los pasos marcados toman el candado D:/drifting-video/gpu.lock (mkdir; si existe, reintenta cada 20 s) y lo
sueltan al terminar, también si fallan. Los de CPU (Poisson, el relleno, etc.) no lo toman.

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
DUENO = CANDADO + ".dueno"  # quién tiene el candado; lo escribe la cadena. Un script que solo hace mkdir/rmdir no lo deja
RAIZ = os.path.dirname(HERR).replace("\\", "/")  # el repo: en la clave de cada paso va como <repo>

# Solve de la calle (2026-11-29-pase-de-posicion/LEEME.md, "Comandos") + las opciones de robustez de T50
# (2026-12-01-solve-estable/LEEME.md). --cuadros se agrega aparte.
ARGS_SOLVE = ("--focal 1000 --focal-fija --error-limpieza 2 --keyframes 1 30 --detectar-cada 20 "
              "--umbral-deteccion 0.1 --distancia-minima 40 --planos 4 --superficie plano "
              "--filtro-epipolar --limpieza iterativa --silenciar-marcas")
# patch_match de 2026-11-29-pase-de-posicion-colmap (correr_pm.sh). --max-image-size se suma aparte.
ARGS_PM = ["--PatchMatchStereo.geom_consistency", "1", "--PatchMatchStereo.filter", "1",
           "--PatchMatchStereo.min_triangulation_angle", "0.5",
           "--PatchMatchStereo.filter_min_triangulation_angle", "1"]
PASOS = ["solve", "exportar", "patch_match", "refinar", "fusion", "poisson", "limpiar", "recorte", "suavizado",
         "render", "huecos", "poisson_cierre", "limpiar_cierre", "recorte_cierre", "suavizado_cierre", "render_cierre",
         "malla_relleno", "render_relleno", "relleno_vda", "cielo", "vista_previa"]
PASOS_RELLENO = PASOS[PASOS.index("huecos"):PASOS.index("vista_previa")]
PASOS_HUECOS = PASOS[PASOS.index("huecos"):PASOS.index("malla_relleno")]
# relleno VDA de T53/T54 (2026-12-01-relleno-vda, "Comandos")
ARGS_MALLA_RELLENO = ["--tol", "0.5", "--inverso", "--largo", "32"]
ARGS_RELLENO_VDA = ["--largo", "32"]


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


def sin_raiz(cmd):
    """El comando con la carpeta del repo cambiada por <repo>: correr la cadena desde otra copia del repo (un
    worktree, otra máquina) no cambia la clave de los pasos si los scripts son los mismos."""
    return [c.replace("\\", "/").replace(RAIZ, "<repo>") for c in cmd]


def creado(ruta):
    st = os.stat(ruta)
    return getattr(st, "st_birthtime_ns", st.st_ctime_ns)


def pid_vivo(pid):
    """True si el proceso existe (Windows)."""
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ctypes.get_last_error() == 5  # acceso denegado: existe; cualquier otro error: no existe
    codigo = ctypes.c_ulong()
    k.GetExitCodeProcess(h, ctypes.byref(codigo))
    k.CloseHandle(h)
    return codigo.value == 259  # STILL_ACTIVE


def dueno_del_candado():
    """(texto, pid) de quien tiene el candado, o (None, None) si no dejó su nombre. El archivo solo vale si es de
    este candado (misma hora de creación de la carpeta): un rmdir ajeno puede dejar uno viejo."""
    try:
        d = json.load(open(DUENO, encoding="utf-8"))
        if d.get("creado") == creado(CANDADO):
            return f"{d.get('quien')} (pid {d.get('pid')}, desde las {d.get('hora')})", d.get("pid")
    except (OSError, ValueError):
        pass
    return None, None


class Candado:
    """D:/drifting-video/gpu.lock: mkdir para tomarlo, rmdir para soltarlo. Al tomarlo deja en gpu.lock.dueno quién
    lo tiene. La espera tiene plazo: pasado, la cadena sale diciendo quién lo tiene (se reanuda al volver a correr).
    Si el dueño anotado ya no existe, el candado es huérfano y se suelta."""

    def __init__(self, log, quien="cadena_pase_posicion", plazo_s=1800.0):
        self.log, self.espera, self.tomado, self.quien, self.plazo = log, 0.0, False, quien, plazo_s

    def __enter__(self):
        t0, avisado = time.time(), False
        while True:
            try:
                os.mkdir(CANDADO)
                self.tomado = True
                break
            except FileExistsError:
                quien, pid = dueno_del_candado()
                if pid is not None and not pid_vivo(pid):
                    self.log(f"  candado GPU huérfano: lo tenía {quien} y ese proceso ya no existe; se suelta")
                    try:
                        os.rmdir(CANDADO)
                    except OSError:
                        pass
                    continue
                if not avisado:
                    self.log(f"  GPU ocupada ({CANDADO} existe" + (f", lo tiene {quien}" if quien else "")
                             + f"): reintento cada 20 s, hasta {self.plazo / 60:g} min")
                    avisado = True
                if time.time() - t0 > self.plazo:
                    try:
                        edad = f"{(time.time() - os.stat(CANDADO).st_mtime) / 60:.1f} min"
                    except OSError:
                        edad = "?"
                    msg = (f"GPU ocupada más de {self.plazo / 60:g} min: {CANDADO} lo tiene "
                           + (quien or "un proceso que no dejó su nombre") + f" y existe desde hace {edad}. "
                           "Si ya no corre nada en la GPU, bórralo (rmdir) y vuelve a correr la cadena: reanuda.")
                    self.log("  " + msg)
                    raise SystemExit(msg)
                time.sleep(20)
        self.espera = time.time() - t0
        try:
            json.dump(dict(quien=self.quien, pid=os.getpid(), hora=time.strftime("%H:%M:%S"), creado=creado(CANDADO)),
                      open(DUENO, "w", encoding="utf-8"))
        except OSError:
            pass
        self.log(f"  candado GPU tomado (espera {self.espera:.0f} s)")
        return self

    def __exit__(self, *exc):
        if self.tomado:  # si se cortó mientras esperaba, el candado es de otro: no se toca
            try:
                os.unlink(DUENO)
            except OSError:
                pass
            os.rmdir(CANDADO)
            self.tomado = False
            self.log("  candado GPU soltado")
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--item", required=True, help="carpeta del item (source.mp4 y meta.json)")
    ap.add_argument("--salida", required=True, help="carpeta de trabajo (fuera del repo); el pase queda en <salida>/pase")
    ap.add_argument("--sin-suavizado", action="store_true", help="salta suavizar_malla.py")
    ap.add_argument("--sin-relleno", action="store_true",
                    help="salta el cierre de huecos y el relleno VDA (pasos 11-20): la cadena de antes, pase en pase/")
    ap.add_argument("--sin-huecos", action="store_true",
                    help="salta solo el cierre de huecos (pasos 11-16); el relleno VDA parte de pase_malla/")
    ap.add_argument("--sin-vista-previa", action="store_true", help="salta malla_vista_previa.py (paso 21)")
    ap.add_argument("--rapida", action="store_true",
                    help="atajo A de T76b: --max-image-size 960 --poisson-profundidad 11 --sin-huecos (rejilla 10); "
                         "el relleno VDA resbala de 2 a 3x más que en la cadena completa")
    ap.add_argument("--max-image-size", type=int, default=-1,
                    help="PatchMatchStereo.max_image_size (-1: tamaño de los cuadros); los mapas se reescalan después")
    ap.add_argument("--poisson-profundidad", type=int, help="PoissonMeshing.depth de los pasos 6 y 12 (COLMAP: 13)")
    ap.add_argument("--vda", help="carpeta de EXR de VDA (canal Z); por defecto la del item, depth_<modelo>/exr")
    ap.add_argument("--modelo-vda", default="vitb", help="modelo de la profundidad del item (T53 usó vitb)")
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
    ap.add_argument("--espera-gpu", type=float, default=30.0,
                    help="minutos que un paso espera el candado de GPU antes de salir con error (la cadena se reanuda)")
    ap.add_argument("--blender", default=BLENDER)
    ap.add_argument("--python", default=PY, help="venv de SAM 2 (numpy, OpenCV, torch)")
    ap.add_argument("--colmap", default=COLMAP)
    a = ap.parse_args()
    if a.rapida:  # lo que se pase explícito gana
        a.max_image_size = 960 if a.max_image_size == -1 else a.max_image_size
        a.poisson_profundidad = 11 if a.poisson_profundidad is None else a.poisson_profundidad
        a.sin_huecos = True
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
    # con relleno, el render de la malla sin cierre va a pase_malla/ (lo leen huecos y relleno_vda) y pase/ es el final
    pase_malla = pase if a.sin_relleno else os.path.join(S, "pase_malla")
    pase_cierre, pase_rv = os.path.join(S, "pase_cierre"), os.path.join(S, "pase_relleno_vda")
    # relleno_vda.py deja su pase en pase_relleno/ y el paso cielo deja el final en pase/
    pase_relleno = os.path.join(S, "pase_relleno")
    # con --sin-huecos el relleno VDA parte de la malla sin cierre
    pase_rel, paso_rel = (pase_malla, "render") if a.sin_huecos else (pase_cierre, "render_cierre")
    args_pm = ARGS_PM + (["--PatchMatchStereo.max_image_size", str(a.max_image_size)] if a.max_image_size > 0 else [])
    args_poisson = ["--PoissonMeshing.depth", str(a.poisson_profundidad)] if a.poisson_profundidad else []
    mc = {k: os.path.join(mal, f"{k}_cierre.ply") for k in ("fused", "poisson", "poisson_limpia", "malla_recortada",
                                                             "malla_suave")}
    malla_render_cierre = mc["malla_recortada" if a.sin_suavizado else "malla_suave"]
    malla_rv = os.path.join(mal, "relleno_vda.ply")
    vda = None
    if not a.sin_relleno:
        dep = meta.get("depths", {}).get(a.modelo_vda, {})
        vda = os.path.abspath(a.vda or os.path.join(item, dep.get("exr_dir", f"depth_{a.modelo_vda}/exr")))
        if (not a.vda and not dep.get("ready")) or not os.path.isfile(os.path.join(vda, f"frame_{n - 1:05d}.exr")):
            sys.exit(f"Falta la profundidad VDA ({vda}). Genérala en la app (modelo {a.modelo_vda}) o con\n"
                     f"  D:/drifting-video/Video-Depth-Anything/.venv/Scripts/python.exe -m app.depth_worker "
                     f"--item-dir {item} --model {a.modelo_vda}\no pasa --vda <carpeta de EXR>, o usa --sin-relleno.")

    def args_suavizado_base():
        # sigma y kappa que suavizar_malla.py infirió sobre la malla sin cierre (paso 9), para la malla con cierre
        info = json.load(open(os.path.join(mal, "malla_suave.ply.json"), encoding="utf-8"))
        return ["--sigma", repr(info["sigma_px"]), "--kappa", repr(info["kappa_por_px"])]

    def fusion_cfg():
        # 2026-11-29-malla-cuadros-clave, paso 0: fusion.cfg = las referencias de patch-match.cfg (líneas impares)
        lineas = open(os.path.join(st, "patch-match.cfg"), encoding="utf-8").read().splitlines()
        with open(os.path.join(st, "fusion.cfg"), "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(x + "\n" for x in lineas[0::2]))

    def vaciar_mapas():
        for d in ("depth_maps", "normal_maps", "consistency_graphs"):
            borrar(os.path.join(st, d))
            os.makedirs(os.path.join(st, d))

    def mapas_a_tamano_completo():
        # --max-image-size: patch_match deja mapas más chicos que los cuadros; refinar_profundidad.py (con la imagen),
        # recortar_espacio_libre.py y rellenar_huecos.py (con la cámara de cameras.txt) los leen a tamaño completo
        if a.max_image_size <= 0:
            return
        import cv2
        sys.path.insert(0, AQUI)
        from refinar_profundidad import escribir_mapa, leer_mapa
        W, H = (int(x) for x in [ln.split() for ln in open(os.path.join(den, "sparse", "cameras.txt"))
                                  if ln[0] != "#"][0][2:4])
        for sub in ("depth_maps", "normal_maps"):
            for nm in os.listdir(os.path.join(st, sub)):
                if nm.endswith(".geometric.bin"):
                    r = os.path.join(st, sub, nm)
                    m = leer_mapa(r)
                    if m.shape[:2] != (H, W):
                        escribir_mapa(r, cv2.resize(m, (W, H), interpolation=cv2.INTER_NEAREST))

    def render(malla, salida, previos):
        return dict(
            script=os.path.join(AQUI, "render_malla.py"),
            cmd=blender + [os.path.join(AQUI, "render_malla.py"), "--", "--malla", malla, "--solve", sol,
                           "--salida", salida, "--suave", "--dispositivo", "CPU" if a.render_cpu else "GPU"],
            gpu=not a.render_cpu, previos=previos, borrar=[salida],
            salidas=[os.path.join(salida, "posicion"), os.path.join(salida, "normal"),
                     os.path.join(salida, "render.json")])

    # paso: (script o None, comando (o función que lo arma al llegar al paso), entradas externas, pasos previos,
    # salidas, a borrar antes, GPU, después)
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
            cmd=[a.colmap, "patch_match_stereo", "--workspace_path", den] + args_pm, gpu=True,
            previos=["exportar"], antes=vaciar_mapas, despues=mapas_a_tamano_completo,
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
                 "--output_path", os.path.join(mal, "poisson.ply")] + args_poisson,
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
        "render": render(malla_render, pase_malla, ["solve", "recorte" if a.sin_suavizado else "suavizado"]),
        "huecos": dict(
            script=os.path.join(AQUI, "rellenar_huecos.py"),
            cmd=pyz + [os.path.join(AQUI, "rellenar_huecos.py"), "--pase", pase_malla, "--denso", ref,
                       "--nube", os.path.join(mal, "fused.ply"), "--salida", mc["fused"],
                       "--mapas", os.path.join(mal, "huecos_mapas")],
            previos=["refinar", "fusion", "render"], borrar=[mc["fused"], mc["fused"] + ".json",
                                                             os.path.join(mal, "huecos_mapas")],
            salidas=[mc["fused"], mc["fused"] + ".json"]),
        "poisson_cierre": dict(
            cmd=[a.colmap, "poisson_mesher", "--input_path", mc["fused"], "--output_path", mc["poisson"]] + args_poisson,
            previos=["huecos"], borrar=[mc["poisson"]], salidas=[mc["poisson"]]),
        "limpiar_cierre": dict(
            script=os.path.join(AQUI, "limpiar_malla.py"),
            cmd=blender + [os.path.join(AQUI, "limpiar_malla.py"), "--", "--malla", mc["poisson"],
                           "--nube", mc["fused"], "--solve", sol, "--salida", mc["poisson_limpia"]],
            previos=["solve", "huecos", "poisson_cierre"], borrar=[mc["poisson_limpia"]],
            salidas=[mc["poisson_limpia"]]),
        "recorte_cierre": dict(
            script=os.path.join(AQUI, "recortar_espacio_libre.py"),
            cmd=pyz + [os.path.join(AQUI, "recortar_espacio_libre.py"), "--malla", mc["poisson_limpia"],
                       "--denso", ref, "--salida", mc["malla_recortada"],
                       "--margen", str(a.margen), "--votos", str(a.votos)],
            previos=["refinar", "limpiar_cierre"], borrar=[mc["malla_recortada"]], salidas=[mc["malla_recortada"]]),
        "suavizado_cierre": dict(
            script=os.path.join(AQUI, "suavizar_malla.py"),
            cmd=lambda: pyz + [os.path.join(AQUI, "suavizar_malla.py"), "--malla", mc["malla_recortada"],
                               "--solve", sol, "--salida", mc["malla_suave"], "--dispositivo", "cuda"]
            + args_suavizado_base(),
            gpu=True, previos=["solve", "suavizado", "recorte_cierre"], borrar=[mc["malla_suave"]],
            salidas=[mc["malla_suave"]]),
        "render_cierre": render(malla_render_cierre, pase_cierre,
                                ["solve", "recorte_cierre" if a.sin_suavizado else "suavizado_cierre"]),
        "malla_relleno": dict(
            script=os.path.join(AQUI, "malla_relleno.py"),
            cmd=pyz + [os.path.join(AQUI, "malla_relleno.py"), "--pase", pase_rel, "--vda", vda, "--solve", sol,
                       "--salida", malla_rv] + ARGS_MALLA_RELLENO,
            entradas=[vda], previos=["solve", paso_rel],
            borrar=[malla_rv, os.path.splitext(malla_rv)[0] + ".json"],
            salidas=[malla_rv, os.path.splitext(malla_rv)[0] + ".json"]),
        "render_relleno": render(malla_rv, pase_rv, ["solve", "malla_relleno"]),
        "relleno_vda": dict(
            script=os.path.join(AQUI, "relleno_vda.py"),
            cmd=pyz + [os.path.join(AQUI, "relleno_vda.py"), "--pase", pase_rel, "--vda", vda, "--solve", sol,
                       "--salida", pase_relleno, "--malla-relleno", pase_rv, "--pase-base", pase_malla] + ARGS_RELLENO_VDA,
            entradas=[vda], previos=sorted({"solve", "render", paso_rel, "render_relleno"}, key=PASOS.index),
            borrar=[pase_relleno],
            salidas=[os.path.join(pase_relleno, x) for x in ("posicion", "normal", "relleno", "origen", "render.json")]),
        "cielo": dict(
            script=os.path.join(AQUI, "quitar_malla_sobre_cielo.py"),
            cmd=pyz + [os.path.join(AQUI, "quitar_malla_sobre_cielo.py"), "--pase", pase_relleno, "--vda", vda,
                       "--salida", pase],
            entradas=[vda], previos=["relleno_vda"], borrar=[pase],
            salidas=[os.path.join(pase, x) for x in ("posicion", "normal", "relleno", "origen", "render.json",
                                                     "quitar_voxeles.npz")]),
        "vista_previa": dict(
            script=os.path.join(AQUI, "malla_vista_previa.py"),
            cmd=blender + [os.path.join(AQUI, "malla_vista_previa.py"), "--", "--pase", pase]
            + ([] if a.sin_relleno else ["--extra", malla_rv, "--quitar", os.path.join(pase, "quitar_voxeles.npz")]),
            previos=["render"] if a.sin_relleno else ["cielo", "malla_relleno"],
            borrar=[os.path.join(pase, "vista_previa")],
            salidas=[os.path.join(pase, "vista_previa")]),
    }
    orden = [p for p in PASOS if not (a.sin_suavizado and p in ("suavizado", "suavizado_cierre"))
             and not (a.sin_relleno and p in PASOS_RELLENO) and not (a.sin_huecos and p in PASOS_HUECOS)
             and not (a.sin_vista_previa and p == "vista_previa")]
    if a.hasta:
        orden = orden[:orden.index(a.hasta) + 1]

    log(f"cadena: item {item} ({n} cuadros), salida {S}, referencias extra {refs}"
        + (", sin suavizado" if a.sin_suavizado else "") + (", sin relleno" if a.sin_relleno else f", VDA {vda}")
        + (", sin huecos" if a.sin_huecos else "") + (", sin vista previa" if a.sin_vista_previa else "")
        + (f", max_image_size {a.max_image_size}" if a.max_image_size > 0 else "")
        + (f", Poisson depth {a.poisson_profundidad}" if a.poisson_profundidad else ""))
    firmas, tiempos, t_total = {}, [], time.time()
    for i, nom in enumerate(orden, 1):
        p = pasos[nom]
        if callable(p["cmd"]):
            p["cmd"] = p["cmd"]()
        estampa = os.path.join(C, f"{nom}.json")
        previas = {q: firmas[q] for q in p.get("previos", [])}
        partes = dict(script=hash_archivo(p["script"]) if p.get("script") else None,
                      entradas=firma(p.get("entradas", [])), previas=previas)
        clave = hashlib.sha1(json.dumps(dict(cmd=sin_raiz(p["cmd"]), **partes)).encode()).hexdigest()
        viejo = json.load(open(estampa, encoding="utf-8")) if os.path.exists(estampa) else {}
        f_sal = firma(p["salidas"])
        # Estampas de antes de sin_raiz (clave con la ruta del repo): si coinciden con esta copia del repo, valen
        # y se pasan a la clave nueva.
        if viejo and viejo.get("clave") == hashlib.sha1(json.dumps(dict(cmd=p["cmd"], **partes)).encode()).hexdigest():
            viejo["clave"] = clave
            json.dump(viejo, open(estampa, "w", encoding="utf-8"), indent=1)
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
        candado = Candado(log, f"cadena_pase_posicion, paso {nom}, salida {S}", a.espera_gpu * 60) if p.get("gpu") else None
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
    ultimo = "vista_previa" if not a.sin_vista_previa else "render" if a.sin_relleno else "cielo"
    if orden[-1] == ultimo:
        registro = {"pase_posicion": {"dir": pase.replace("\\", "/"), "solve": sol.replace("\\", "/")}}
        json.dump(registro, open(os.path.join(S, "registro.json"), "w", encoding="utf-8"), indent=1)
        log("registro para meta.json del item: " + json.dumps(registro))
    log(f"cadena terminada en {total} s")


if __name__ == "__main__":
    main()
