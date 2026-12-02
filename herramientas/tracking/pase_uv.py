"""Tracking de cámara y pase UV de una superficie con Blender 5.3 sin interfaz (ADR 0006).

Pasos:
  1. Carga el clip, detecta puntos en el primer y el último cuadro y los sigue (hacia adelante y atrás).
  2. Resuelve la cámara (refina la focal). Con --error-limpieza, borra puntos con error alto y vuelve a resolver.
  3. Ajusta planos a la nube de puntos 3D con RANSAC en secuencia (ADR 0008): el primero es la pared o el suelo
     dominante; con --planos N > 1 se quitan sus inliers y se repite, hasta N planos o hasta que queden menos de
     MIN_PUNTOS_PLANO puntos (o el plano nuevo tenga menos de MIN_INLIERS_PLANO inliers o sea casi una recta).
     Ejes (u, v) de cada plano: v = y de la cámara del cuadro 1 proyectada; con --ejes horizontales (default) se
     giran para que las líneas horizontales de la pared en el cuadro 1 (cornisa, hiladas) queden sobre u.
     Con --piso se agrega un plano más al final: puntos detectados y seguidos después del solve solo en la parte
     baja del cuadro, triangulados con las cámaras resueltas, y un RANSAC con la normal casi perpendicular a los
     planos ya hallados y la cámara encima (calle: el piso tiene pocos bundles y el RANSAC libre no lo encuentra).
  4. Crea cada superficie en la escena: por defecto (--superficie malla) el plano subdividido y desplazado a lo
     largo de su normal según sus puntos 3D; con --superficie plano, el plano solo. Su material emite
     (x, y, índice) en coordenadas locales del plano, con el origen en una esquina para que sean positivas.
     Con un solo plano, la superficie cubre todo lo que ve la cámara (como antes); con varios, cada uno se
     recorta a la caja (u, v) de sus inliers ampliada con --margen-recorte, y el z-buffer decide cuál se ve.
  5. Renderiza con Cycles a 1 muestra y filtro casi nulo: por cada cuadro, un EXR de 32 bits con
     R = U, G = V (unidades de la escena, en el sistema propio de cada plano), B = índice del plano (0, 1, …;
     0 también donde no hay plano), A = cobertura (0 donde no hay plano).

    "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" -b --factory-startup \
        --python herramientas/tracking/pase_uv.py -- --clip <video> --salida <carpeta> --cuadros 120

Salida: <salida>/uv/frame_00000.exr ... (cuadro 0 del video = frame_00000), camara.json, escena.blend.
"""

import argparse
import json
import math
import os
import sys
import time

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

# Con --planos N > 1 (ADR 0008): no se busca otro plano si quedan menos de MIN_PUNTOS_PLANO puntos sin asignar, y
# se descarta (y se para) si tiene menos de MIN_INLIERS_PLANO inliers o si sus inliers son casi una recta
# (segundo valor singular < MIN_ANCHO_PLANO del primero): con menos, RANSAC encuentra planos al azar entre
# puntos sueltos de árboles, autos o el fondo, y una recta no fija la rotación del plano alrededor de ella.
MIN_PUNTOS_PLANO = 15
MIN_INLIERS_PLANO = 10
MIN_ANCHO_PLANO = 0.15
# nombre de la pista -> [cuadro de su detección, x, y] (px, origen arriba a la izquierda); solo para --diagnostico
DETECCION = {}


def args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--cuadros", type=int, default=0, help="0 = todo el clip")
    ap.add_argument("--focal", type=float, default=1000, help="focal inicial en px; el solve la refina")
    ap.add_argument("--umbral-deteccion", type=float, default=0.3)
    ap.add_argument("--distancia-minima", type=int, default=60)
    ap.add_argument("--error-limpieza", type=float, default=0,
                    help="px; >0 borra puntos con más error y vuelve a resolver. En ladrillo, con focal refinada rompió el "
                         "solve (88 cámaras, 187 px); con --focal 930 --focal-fija --error-limpieza 2 dio el mejor solve (0,41 px)")
    ap.add_argument("--limpieza", choices=["una", "iterativa"], default="una",
                    help="una: tras el solve 1 borra una vez las pistas con más de --error-limpieza px y vuelve a "
                         "resolver (como antes). iterativa: borra las pistas con error > mediana + k·1,4826·MAD de los "
                         "errores por pista (y > --error-limpieza si se da) y vuelve a resolver, hasta que no quede ninguna")
    ap.add_argument("--filtro-epipolar", action="store_true",
                    help="con --keyframes A B: antes del solve 1 borra las pistas que no siguen la geometría epipolar "
                         "entre A y B (LMedS, umbral 2,5 sigma robusto); libmv arranca con ellas sin RANSAC")
    ap.add_argument("--silenciar-marcas", action="store_true",
                    help="tras la limpieza por pista: silencia las marcas sueltas con error de reproyección > mediana + "
                         "k·1,4826·MAD de los errores por marca (y > --error-limpieza) y vuelve a resolver, hasta que no "
                         "quede ninguna. Son pistas que se resbalan unos cuadros (10-60 px) sin que su promedio pase el "
                         "umbral, y tiran de la cámara de esos cuadros: el bundle de libmv no tiene pérdida robusta")
    ap.add_argument("--limpieza-k", type=float, default=3.0, help="iterativa: k del umbral (identificador de Hampel)")
    ap.add_argument("--limpieza-rondas", type=int, default=10, help="iterativa: máximo de solves de limpieza")
    ap.add_argument("--focal-fija", action="store_true", help="no refina la focal")
    ap.add_argument("--distorsion", action="store_true", help="refina la distorsión radial (el pase no la aplica)")
    ap.add_argument("--superficie", choices=["plano", "malla"], default="malla",
                    help="malla: el plano subdividido y desplazado por los puntos 3D (la pared no es un plano exacto); "
                         "en ladrillo bajó el corrimiento contra el lienzo de piezas (p95 3,6 -> 2,7 px). plano: un solo plano")
    ap.add_argument("--factor-sigma", type=float, default=1.5, help="malla: sigma = factor × separación mediana")
    ap.add_argument("--factor-celda", type=float, default=0.25, help="malla: celda = factor × sigma (tope 400² celdas)")
    ap.add_argument("--solo-solve", action="store_true", help="no renderiza el pase")
    ap.add_argument("--pistas", action="store_true",
                    help="escribe pistas.json: puntos 3D del solve con sus marcas 2D por cuadro (ADR 0011)")
    ap.add_argument("--diagnostico", action="store_true",
                    help="escribe diagnostico.json: cada pista tras cada solve (bundle, error, marcas, detección)")
    ap.add_argument("--detectar-cada", type=int, default=0, metavar="K",
                    help="0 = detecta solo en el cuadro 1 y el último; K > 0 detecta también cada K cuadros y sigue en ambos sentidos")
    ap.add_argument("--keyframes", type=int, nargs=2, metavar=("A", "B"),
                    help="cuadros clave del solve (base 1); desactiva la selección automática")
    ap.add_argument("--planos", type=int, default=1,
                    help="máximo de planos por RANSAC en secuencia (ADR 0008); 1 = un plano sin recorte, como antes")
    ap.add_argument("--margen-recorte", type=float, default=0.2,
                    help="con varios planos: la caja (u, v) de los inliers se amplía esta fracción de su lado por cada borde")
    ap.add_argument("--margen-arriba", type=float, default=0.0,
                    help="margen del borde v máximo (arriba); 0 deja el borde en el inlier más alto (2026-11-28: con 0,2 o 0,05 entra cielo o salen outliers)")
    ap.add_argument("--ejes", choices=["horizontales", "camara"], default="horizontales",
                    help="horizontales: gira (u, v) para que las líneas horizontales de la pared (cornisa, hiladas) queden en u, "
                         "medidas en el cuadro 1; si no hay un pico claro, queda como camara. camara: v = y de la cámara proyectada")
    ap.add_argument("--piso", action="store_true",
                    help="agrega un plano de piso al final (índice = el siguiente): después del solve detecta y sigue puntos "
                         "solo en la parte baja del cuadro, los triangula con las cámaras ya resueltas (no entran al solve) "
                         "y ajusta un plano bajo la cámara y casi perpendicular a los planos ya hallados")
    ap.add_argument("--umbral-piso", type=float, default=0.02, help="--piso: umbral de detección en la parte baja")
    ap.add_argument("--distancia-piso", type=int, default=30, help="--piso: distancia mínima entre puntos (px)")
    ap.add_argument("--piso-desde", type=float, default=0.55,
                    help="--piso: solo se guardan los puntos detectados debajo de esta fracción del alto (0 = arriba)")
    return ap.parse_args(argv)


def contexto_clip(clip):
    """Convierte el área más grande de la ventana en editor de clips: los operadores de tracking
    solo corren con ese contexto, también con blender -b."""
    win = bpy.context.window_manager.windows[0]
    area = max(win.screen.areas, key=lambda a: a.width * a.height)
    area.type = "CLIP_EDITOR"
    sp = area.spaces.active
    sp.clip = clip
    sp.mode = "TRACKING"
    reg = [r for r in area.regions if r.type == "WINDOW"][0]
    return bpy.context.temp_override(window=win, area=area, region=reg, space_data=sp, edit_movieclip=clip)


def trackear(clip, sc, a, n):
    tr = clip.tracking
    t0 = time.time()
    sp = bpy.context.space_data
    if a.detectar_cada > 0:
        # detecciones en 1, 1+K, 1+2K, ... y en n; desde cada una se sigue hacia adelante y hacia atrás
        plan = [(f, (False, True)) for f in sorted(set(range(1, n + 1, a.detectar_cada)) | {n})]
    else:
        plan = [(1, (False,)), (n, (True,))]
    w, h = clip.size
    for frame, sentidos in plan:
        # con sc.frame_current = frame el editor de clip seguía en el cuadro 1: los puntos de la segunda
        # detección quedaban en el cuadro 1 con una sola marca y sin bundle
        sc.frame_set(frame)
        sp.clip_user.frame_current = frame
        bpy.ops.clip.select_all(action="DESELECT")
        previas = [t.markers.find_frame(frame, exact=True).co[:] for t in tr.tracks
                   if t.markers.find_frame(frame, exact=True) is not None]
        antes = set(t.name for t in tr.tracks)
        bpy.ops.clip.detect_features(threshold=a.umbral_deteccion, min_distance=a.distancia_minima, margin=16)
        nuevos = [t for t in tr.tracks if t.name not in antes]
        duplicados = 0
        if a.detectar_cada > 0 and previas:
            # descarta lo detectado a menos de media distancia mínima de una pista que ya existe en este cuadro
            pv = np.array(previas) * np.array([w, h])
            for t in list(nuevos):
                p = np.array(t.markers.find_frame(frame, exact=True).co[:]) * np.array([w, h])
                if np.min(np.hypot(*(pv - p).T)) < a.distancia_minima / 2:
                    bpy.ops.clip.select_all(action="DESELECT")
                    t.select = True
                    bpy.ops.clip.delete_track()
                    nuevos.remove(t)
                    duplicados += 1
        for t in nuevos:
            m = t.markers.find_frame(frame, exact=True)
            if m is not None:
                DETECCION[t.name] = [frame, round(m.co[0] * w, 2), round(h - m.co[1] * h, 2)]
        en_frame = sum(t.markers.find_frame(frame, exact=True) is not None for t in nuevos)
        for atras in sentidos:
            if frame == (1 if atras else n):
                continue  # no hay hacia dónde seguir
            sc.frame_set(frame)
            sp.clip_user.frame_current = frame
            bpy.ops.clip.select_all(action="DESELECT")
            for t in nuevos:
                t.select = True
            bpy.ops.clip.track_markers(backwards=atras, sequence=True)
        marcas = [len(t.markers) for t in nuevos]
        print(f"deteccion en {frame}: {len(nuevos)} puntos ({duplicados} descartados por duplicar), {en_frame} con marca en {frame}, "
              f"marcas por punto mediana {np.median(marcas) if marcas else 0}, "
              f"{sum(m > 1 for m in marcas)} con mas de una", flush=True)
        if nuevos and en_frame < len(nuevos):
            raise RuntimeError(f"la deteccion no quedo en el cuadro {frame}")
    return round(time.time() - t0, 1)


def trackear_piso(clip, sc, a, n):
    """--piso: en los mismos cuadros de detección que trackear, detecta con --umbral-piso, se queda con lo que cae
    debajo de --piso-desde y lejos de pistas existentes, y lo sigue en los dos sentidos. Corre después del solve,
    así que estas pistas no tienen bundle y no cambian la cámara. Devuelve sus nombres."""
    tr = clip.tracking
    sp = bpy.context.space_data
    w, h = clip.size
    cuadros = sorted(set(range(1, n + 1, a.detectar_cada)) | {n}) if a.detectar_cada > 0 else [1, n]
    nombres = []
    for frame in cuadros:
        sc.frame_set(frame)
        sp.clip_user.frame_current = frame
        bpy.ops.clip.select_all(action="DESELECT")
        previas = [m.co[:] for t in tr.tracks for m in [t.markers.find_frame(frame, exact=True)] if m is not None]
        antes = set(t.name for t in tr.tracks)
        bpy.ops.clip.detect_features(threshold=a.umbral_piso, min_distance=a.distancia_piso, margin=16)
        nuevos = [t for t in tr.tracks if t.name not in antes]
        pv = np.array(previas) * np.array([w, h]) if previas else np.zeros((0, 2))
        fuera = []
        for t in nuevos:
            m = t.markers.find_frame(frame, exact=True)
            p = np.array(m.co[:]) * np.array([w, h]) if m is not None else None
            # co[1] va de abajo (0) a arriba (1)
            if p is None or 1 - m.co[1] < a.piso_desde or (len(pv) and np.min(np.hypot(*(pv - p).T)) < a.distancia_piso / 2):
                fuera.append(t)
        bpy.ops.clip.select_all(action="DESELECT")
        for t in fuera:
            t.select = True
        if fuera:
            bpy.ops.clip.delete_track()
        quedan = [t.name for t in tr.tracks if t.name not in antes]
        for atras in (False, True):
            if frame == (1 if atras else n):
                continue
            sc.frame_set(frame)
            sp.clip_user.frame_current = frame
            bpy.ops.clip.select_all(action="DESELECT")
            for nm in quedan:
                tr.tracks[nm].select = True
            bpy.ops.clip.track_markers(backwards=atras, sequence=True)
        nombres += quedan
        print(f"piso: deteccion en {frame}: {len(nuevos)} detectados, {len(quedan)} quedan abajo", flush=True)
    return nombres


def triangular(sc, cam, clip, nombres, n, w, h, err_max=1.0, min_marcas=8, min_paralaje=2.0):
    """Triangula pistas sin bundle con las cámaras de la escena (punto más cercano a todos los rayos). Se queda con
    las de al menos `min_marcas` marcas, paralaje >= `min_paralaje` grados, delante de todas sus cámaras y con
    reproyección mediana <= `err_max` px. Devuelve (puntos 3D, info)."""
    tc = clip.tracking.camera
    f = tc.focal_length_pixels
    cx, cy = tc.principal_point_pixels
    mats = {}
    for k in range(1, n + 1):
        sc.frame_set(k)
        mats[k] = np.array(cam.matrix_world)
    pts, motivos = [], dict(pocas_marcas=0, paralaje=0, detras=0, error=0)
    errs = []
    for nm in nombres:
        t = clip.tracking.tracks[nm]
        obs = [(m.frame, m.co[0] * w, m.co[1] * h) for m in t.markers if not m.mute and 1 <= m.frame <= n]
        if len(obs) < min_marcas:
            motivos["pocas_marcas"] += 1
            continue
        A, b, rayos = np.zeros((3, 3)), np.zeros(3), []
        for fr, x, y in obs:
            M = mats[fr]
            r = M[:3, :3] @ np.array([(x - cx) / f, (y - cy) / f, -1.0])
            r /= np.linalg.norm(r)
            P = np.eye(3) - np.outer(r, r)
            A += P
            b += P @ M[:3, 3]
            rayos.append(r)
        X = np.linalg.solve(A, b)
        rayos = np.array(rayos)
        par = math.degrees(math.acos(np.clip(rayos @ rayos.T, -1, 1).min()))
        if par < min_paralaje:
            motivos["paralaje"] += 1
            continue
        e, detras = [], False
        for fr, x, y in obs:
            M = mats[fr]
            q = M[:3, :3].T @ (X - M[:3, 3])
            if q[2] >= 0:
                detras = True
                break
            e.append(math.hypot(cx + f * q[0] / -q[2] - x, cy + f * q[1] / -q[2] - y))
        if detras:
            motivos["detras"] += 1
            continue
        if np.median(e) > err_max:
            motivos["error"] += 1
            continue
        pts.append(X)
        errs.append(float(np.median(e)))
    info = dict(pistas=len(nombres), triangulados=len(pts), descartados=motivos,
                error_mediano_px=round(float(np.median(errs)), 3) if errs else None)
    return np.array(pts).reshape(-1, 3), info


# --piso: el plano de piso se busca con la normal a menos de MAX_GRADOS_PISO_PARED de ser perpendicular a cada
# plano ya hallado (las fachadas) y a menos de MAX_GRADOS_PISO_ARRIBA de la y de la cámara del cuadro 1, con la
# cámara del lado de la normal (el piso queda debajo).
MAX_GRADOS_PISO_PARED = 15
MAX_GRADOS_PISO_ARRIBA = 50
# Ancho mínimo del piso: más bajo que MIN_ANCHO_PLANO porque en una calle los puntos del piso forman una franja a lo
# largo de ella, y la restricción contra las paredes ya fija el giro alrededor de la franja (calle: 0,12; el
# refinado queda a 2° y 4,5° de perpendicular a las fachadas).
MIN_ANCHO_PISO = 0.05


def ajustar_piso(puntos, cam, planos, d, iters=3000, semilla=0):
    """RANSAC de 3 puntos con la restricción de arriba; umbral = 1 % de d, como los otros planos.
    Devuelve (centro, normal, info, máscara) o None."""
    rng = np.random.default_rng(semilla)
    o = np.array(cam.matrix_world.translation)
    ycam = np.array(cam.matrix_world.to_3x3() @ Vector((0, 1, 0)))
    paredes = [pl["n"] for pl in planos]
    umbral = 0.01 * d
    sin_pared, cos_arriba = math.sin(math.radians(MAX_GRADOS_PISO_PARED)), math.cos(math.radians(MAX_GRADOS_PISO_ARRIBA))
    if len(puntos) < 3:
        return None
    mejor = None
    for _ in range(iters):
        p = puntos[rng.choice(len(puntos), 3, replace=False)]
        nn = np.cross(p[1] - p[0], p[2] - p[0])
        if np.linalg.norm(nn) < 1e-9:
            continue
        nn /= np.linalg.norm(nn)
        if nn @ ycam < 0:
            nn = -nn
        if nn @ ycam < cos_arriba or any(abs(nn @ pn) > sin_pared for pn in paredes) or (o - p[0]) @ nn <= 0:
            continue
        inl = np.abs((puntos - p[0]) @ nn) < umbral
        if mejor is None or inl.sum() > mejor.sum():
            mejor = inl
    if mejor is None or mejor.sum() < 3:
        return None
    q = puntos[mejor]
    c = q.mean(0)
    nrm = np.linalg.svd(q - c)[2][2]
    if nrm @ (o - c) < 0:
        nrm = -nrm
    res = np.abs((q - c) @ nrm)
    sv = np.linalg.svd(q - c, compute_uv=False)
    info = dict(inliers=int(mejor.sum()), total=len(puntos), umbral=round(float(umbral), 5),
                residuo_mediano_rel=round(float(np.median(res) / d), 5), distancia_mediana=round(float(d), 4),
                ancho_rel=round(float(sv[1] / max(sv[0], 1e-12)), 4),
                grados_con_y_camara=round(math.degrees(math.acos(min(1.0, abs(float(nrm @ ycam))))), 2),
                grados_con_paredes=[round(90 - math.degrees(math.acos(min(1.0, abs(float(nrm @ pn))))), 2) for pn in paredes],
                altura_camara=round(float((o - c) @ nrm), 4))
    return c, nrm, info, mejor


def resolver(clip, focal_px, refinar_focal=True, distorsion=False, keyframes=None):
    tr = clip.tracking
    tr.camera.focal_length_pixels = focal_px
    tr.settings.use_keyframe_selection = keyframes is None
    if keyframes is not None:
        tr.objects.active.keyframe_a, tr.objects.active.keyframe_b = keyframes
    tr.settings.refine_intrinsics_focal_length = refinar_focal
    tr.settings.refine_intrinsics_radial_distortion = distorsion
    bpy.ops.clip.solve_camera()
    rec = tr.objects.active.reconstruction
    return dict(error_px=round(rec.average_error, 3), camaras=len(rec.cameras),
                focal_px=round(tr.camera.focal_length_pixels, 1), con_bundle=sum(t.has_bundle for t in tr.tracks),
                k=[round(tr.camera.k1, 5), round(tr.camera.k2, 5), round(tr.camera.k3, 5)])


def ocho_puntos(x1, x2):
    """F de rango 2 (x2ᵀ F x1 = 0) por el 8 puntos normalizado de Hartley; x1, x2 homogéneas (n, 3) en px."""
    def norm(x):
        c = x[:, :2].mean(0)
        s = math.sqrt(2) / max(np.mean(np.linalg.norm(x[:, :2] - c, axis=1)), 1e-9)
        return np.array([[s, 0, -s * c[0]], [0, s, -s * c[1]], [0, 0, 1]])
    T1, T2 = norm(x1), norm(x2)
    a, b = x1 @ T1.T, x2 @ T2.T
    F = np.linalg.svd(np.einsum("ni,nj->nij", b, a).reshape(len(a), 9))[2][-1].reshape(3, 3)
    U, S, Vt = np.linalg.svd(F)
    return T2.T @ (U @ np.diag([S[0], S[1], 0]) @ Vt) @ T1


def sampson(F, x1, x2):
    """Distancia de Sampson (px) de cada par a la geometría epipolar F."""
    f1, f2 = x1 @ F.T, x2 @ F
    den = f1[:, 0] ** 2 + f1[:, 1] ** 2 + f2[:, 0] ** 2 + f2[:, 1] ** 2
    return np.abs(np.sum(x2 * f1, 1)) / np.sqrt(np.maximum(den, 1e-30))


def filtro_epipolar(clip, A, B, w, h, iters=2000, semilla=0):
    """--filtro-epipolar, antes del solve 1. libmv arranca la reconstrucción con un 8 puntos por mínimos cuadrados
    sobre TODAS las pistas comunes a los keyframes A y B, sin RANSAC. Con poco paralaje (calle, 1-30: mediana 0,5°)
    unas pocas pistas atípicas desvían la traslación inicial decenas de grados, y que el bundle se recupere o caiga
    en otra solución depende de la entrada (2026-12-01-solve-estable). Aquí: F por LMedS (8 puntos sobre muestras de
    8; gana la de menor mediana de la distancia de Sampson al cuadrado), F de nuevo con sus inliers, sigma robusto
    de Rousseeuw, 1,4826 (1 + 5/(n - 7)) sqrt(mediana), y se borran las pistas a más de 2,5 sigma de esa F."""
    tr = clip.tracking
    pistas, p = [], []
    for t in tr.tracks:
        ma, mb = t.markers.find_frame(A, exact=True), t.markers.find_frame(B, exact=True)
        if ma is None or mb is None or ma.mute or mb.mute:
            continue
        pistas.append(t)
        p.append([ma.co[0] * w, ma.co[1] * h, mb.co[0] * w, mb.co[1] * h])
    n = len(p)
    if n < 16:
        return dict(pistas=n, borradas=0, nota="menos de 16 pistas comunes: sin filtro")
    p = np.array(p)
    x1, x2 = np.c_[p[:, :2], np.ones(n)], np.c_[p[:, 2:], np.ones(n)]
    rng = np.random.default_rng(semilla)
    mejor = None
    for _ in range(iters):
        idx = rng.choice(n, 8, replace=False)
        med = float(np.median(sampson(ocho_puntos(x1[idx], x2[idx]), x1, x2) ** 2))
        if mejor is None or med < mejor[0]:
            mejor = (med, idx)
    F = ocho_puntos(x1[mejor[1]], x2[mejor[1]])
    sigma = 1.4826 * (1 + 5 / (n - 7)) * math.sqrt(mejor[0])
    dentro = sampson(F, x1, x2) <= 2.5 * sigma
    F = ocho_puntos(x1[dentro], x2[dentro])
    d = sampson(F, x1, x2)
    sigma = 1.4826 * (1 + 5 / (n - 7)) * float(np.median(d))  # median(d) = sqrt(median(d²))
    fuera = d > 2.5 * sigma
    bpy.ops.clip.select_all(action="DESELECT")
    for t, f in zip(pistas, fuera):
        t.select = bool(f)
    nombres = [t.name for t, f in zip(pistas, fuera) if f]
    if nombres:
        bpy.ops.clip.delete_track()
    return dict(pistas=n, borradas=len(nombres), sigma_px=round(sigma, 4), umbral_px=round(2.5 * sigma, 4),
                distancia_max_px=round(float(d.max()), 3), nombres=nombres)


def errores_marcas(clip, w, h):
    """--silenciar-marcas: error de reproyección (px) de cada marca no silenciada de las pistas con bundle, con las
    cámaras reconstruidas (como libmv: proyección pinhole sin distorsión). Devuelve [(pista, marca, error)] y la mayor
    diferencia entre la media por pista y su average_error de libmv, que comprueba la proyección."""
    tc = clip.tracking.camera
    f = tc.focal_length_pixels
    cx, cy = tc.principal_point_pixels
    inv = {c.frame: c.matrix.inverted() for c in clip.tracking.objects.active.reconstruction.cameras}
    filas, dif = [], 0.0
    for t in clip.tracking.tracks:
        if not t.has_bundle:
            continue
        X = Vector(t.bundle)
        propias = []
        for m in t.markers:
            if m.mute or m.frame not in inv:
                continue
            q = inv[m.frame] @ X  # la cámara mira hacia -Z
            e = math.hypot(cx + f * q.x / -q.z - m.co[0] * w, cy + f * q.y / -q.z - m.co[1] * h)
            propias.append((t, m, e))
        if propias:
            dif = max(dif, abs(sum(x[2] for x in propias) / len(propias) - t.average_error))
            filas += propias
    return filas, dif


def estado_pistas(clip, n):
    """--diagnostico: cada pista con su bundle, su error medio (px), sus marcas no silenciadas en 1..n y su detección."""
    filas = []
    for t in clip.tracking.tracks:
        fr = [m.frame for m in t.markers if not m.mute and 1 <= m.frame <= n]
        filas.append(dict(nombre=t.name, bundle=bool(t.has_bundle),
                          error_px=round(t.average_error, 4) if t.has_bundle else None,
                          marcas=len(fr), desde=min(fr) if fr else None, hasta=max(fr) if fr else None,
                          det=DETECCION.get(t.name)))
    return filas


def camara_escena(sc, clip, w, h):
    cam_data = bpy.data.cameras.new("cam_track")
    cam = bpy.data.objects.new("cam_track", cam_data)
    sc.collection.objects.link(cam)
    sc.camera = cam
    tc = clip.tracking.camera
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = tc.sensor_width
    cam_data.lens = tc.focal_length
    pp = tc.principal_point_pixels
    cam_data.shift_x = (w / 2 - pp[0]) / w
    cam_data.shift_y = (h / 2 - pp[1]) / w
    cam_data.clip_start, cam_data.clip_end = 0.001, 1e5
    c = cam.constraints.new("CAMERA_SOLVER")
    c.use_active_clip = True
    return cam


def reproyeccion(sc, cam, clip, n, w, h):
    """Error entre los marcadores 2D y los puntos 3D proyectados por la cámara de la escena.
    Comprueba que cámara, focal y desplazamiento de la escena coinciden con el solve."""
    errs = []
    for f in range(1, n + 1, 5):
        sc.frame_set(f)
        for t in clip.tracking.tracks:
            if not t.has_bundle:
                continue
            m = t.markers.find_frame(f, exact=True)
            if m is None or m.mute:
                continue
            p = world_to_camera_view(sc, cam, Vector(t.bundle))
            errs.append(math.hypot((p.x - m.co[0]) * w, (p.y - m.co[1]) * h))
    e = np.array(errs)
    return dict(n=len(e), mediana_px=round(float(np.median(e)), 3), p95_px=round(float(np.percentile(e, 95)), 3))


def ajustar_plano(puntos, cam_pos, iters=3000, semilla=0, d=None):
    """Devuelve (centro, normal, info, máscara de inliers). d = distancia de referencia del umbral (por defecto,
    la mediana de las distancias de estos puntos a la cámara; con varios planos se usa la de toda la nube)."""
    rng = np.random.default_rng(semilla)
    if d is None:
        d = np.median(np.linalg.norm(puntos - cam_pos, axis=1))
    umbral = 0.01 * d
    mejor = None
    for _ in range(iters):
        p = puntos[rng.choice(len(puntos), 3, replace=False)]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if np.linalg.norm(n) < 1e-9:
            continue
        n /= np.linalg.norm(n)
        inl = np.abs((puntos - p[0]) @ n) < umbral
        if mejor is None or inl.sum() > mejor.sum():
            mejor = inl
    q = puntos[mejor]
    c = q.mean(0)
    n = np.linalg.svd(q - c)[2][2]  # refinado por mínimos cuadrados con los inliers
    if n @ (cam_pos - c) < 0:
        n = -n
    res = np.abs((q - c) @ n)
    sv = np.linalg.svd(q - c, compute_uv=False)
    return c, n, dict(inliers=int(mejor.sum()), total=len(puntos), umbral=round(float(umbral), 5),
                      residuo_mediano_rel=round(float(np.median(res) / d), 5), distancia_mediana=round(float(d), 4),
                      ancho_rel=round(float(sv[1] / max(sv[0], 1e-12)), 4)), mejor


def ajustar_planos(pts, cam_pos, maximo):
    """RANSAC en secuencia: ajusta un plano, quita sus inliers y repite (ADR 0008). El umbral de todos es el
    1 % de la distancia mediana de toda la nube a la cámara."""
    d = float(np.median(np.linalg.norm(pts - cam_pos, axis=1)))
    libres = np.arange(len(pts))
    planos = []
    while len(planos) < maximo:
        if planos and len(libres) < MIN_PUNTOS_PLANO:
            print(f"planos: quedan {len(libres)} puntos (< {MIN_PUNTOS_PLANO}); se para", flush=True)
            break
        c, nrm, pi, m = ajustar_plano(pts[libres], cam_pos, semilla=len(planos), d=d)
        if planos and (pi["inliers"] < MIN_INLIERS_PLANO or pi["ancho_rel"] < MIN_ANCHO_PLANO):
            print(f"planos: el plano {len(planos)} tendría {pi['inliers']} inliers y ancho {pi['ancho_rel']}; se para", flush=True)
            break
        mask = np.zeros(len(pts), bool)
        mask[libres[m]] = True
        pi["total"] = len(pts)
        planos.append(dict(c=c, n=nrm, info=pi, mask=mask))
        libres = libres[~m]
    return planos


def ejes_plano(nrm, c, cam):
    """Ejes (u, v) del plano vistos desde la cámara del cuadro 1: v hacia arriba, u hacia la derecha.

    v = y de la cámara proyectada en el plano, u = v × n, con n hacia la cámara. Si el plano es casi
    perpendicular a esa y (un piso visto desde arriba), u = x de la cámara proyectada, v = n × u."""
    r = cam.matrix_world.to_3x3()
    xcam, ycam = (np.array(r @ Vector(e)) for e in ((1, 0, 0), (0, 1, 0)))
    n = nrm if nrm @ (np.array(cam.matrix_world.translation) - c) >= 0 else -nrm  # n hacia la cámara
    vy = ycam - (ycam @ n) * n
    if np.linalg.norm(vy) > 0.2:
        vy /= np.linalg.norm(vy)
        return np.cross(vy, n), vy
    ux = xcam - (xcam @ n) * n
    ux /= np.linalg.norm(ux)
    return ux, np.cross(n, ux)


def suavizar_caja(a, r):
    """Promedio de `a` en una ventana de (2r+1)² con sumas acumuladas (bordes repetidos)."""
    k = 2 * r + 1
    p = np.pad(a, ((r + 1, r), (r + 1, r)), mode="edge").cumsum(0).cumsum(1)
    return (p[k:, k:] - p[:-k, k:] - p[k:, :-k] + p[:-k, :-k]) / k ** 2


def bordes_cuadro(clip_path):
    """Gris del primer cuadro del video (fila 0 arriba) y su tensor de estructura: (fuerza, coherencia, ángulo del
    gradiente). Blender da el cuadro 1 de un MOVIE con image.pixels, en espacio de pantalla y de abajo arriba."""
    img = bpy.data.images.load(clip_path)
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    bpy.data.images.remove(img)
    g = a.reshape(h, w, 4)[::-1, :, :3].mean(2).astype(np.float64)
    gx, gy = np.zeros_like(g), np.zeros_like(g)
    gx[:, 1:-1] = (g[:, 2:] - g[:, :-2]) / 2
    gy[1:-1] = (g[2:] - g[:-2]) / 2
    jxx, jyy, jxy = (suavizar_caja(x, 2) for x in (gx * gx, gy * gy, gx * gy))
    fuerza = np.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2)
    return fuerza, fuerza / np.maximum(jxx + jyy, 1e-12), 0.5 * np.arctan2(2 * jxy, jxx - jyy)


# --ejes horizontales: ventana de búsqueda (± grados alrededor de u) y pico mínimo: fracción del peso de la ventana
# en el bin suavizado del pico (uniforme = 0,01). Calle (2026-11-28): fachadas 0,036 y 0,075; ladrillo 0,015 (sin
# pico claro: las hiladas son irregulares y el ángulo cambia de -7,8 a -2,3° entre cuadros), así que queda como antes.
VENTANA_HORIZONTAL = 25
PICO_HORIZONTAL = 0.025


def giro_horizontal(bordes, cam, f, cx, cy, c, n, ux, vy, caja):
    """Ángulo (grados, de u hacia v) de las líneas casi horizontales de la pared en el cuadro 1, o None si no hay pico.

    Cada píxel de borde de la zona del plano (rayo que cae dentro de `caja` en (u, v)) da una dirección en el plano:
    el plano que forman la cámara y la línea del borde corta la pared en n × m. Se toma la moda (ponderada por la
    fuerza del borde) de esos ángulos dentro de ±VENTANA_HORIZONTAL°. Con la focal fija mal puesta, las verticales
    y las horizontales no quedan a 90° en la reconstrucción (calle: ~24° de diferencia), así que se alinea la
    cornisa, que es lo que corta el recorte de arriba."""
    fuerza, coh, ang = bordes
    h, w = fuerza.shape
    r = cam.matrix_world.to_3x3()
    R = np.array([[r[i][j] for j in range(3)] for i in range(3)])
    o = np.array(cam.matrix_world.translation)
    Y, X = np.mgrid[0:h, 0:w].astype(np.float64)
    rayo = np.stack([(X - cx) / f, -(Y - cy) / f, -np.ones_like(X)], -1) @ R.T
    den = rayo @ n
    with np.errstate(divide="ignore", invalid="ignore"):
        t = ((c - o) @ n) / den
    q = o + t[..., None] * rayo - c
    qu, qv = q @ ux, q @ vy
    zona = (t > 0) & (qu > caja[0]) & (qu < caja[1]) & (qv > caja[2]) & (qv < caja[3])
    if zona.sum() < 1000:
        return None, dict(pixeles=int(zona.sum()))
    sel = zona & (coh > 0.6) & (fuerza > np.percentile(fuerza[zona], 70))
    borde = np.stack([-np.sin(ang[sel]), -np.cos(ang[sel]), np.zeros(sel.sum())], -1) @ R.T  # (ex, -ey, 0) en cámara
    d = np.cross(n, np.cross(rayo[sel], borde))
    th = (np.degrees(np.arctan2(d @ vy, d @ ux)) + 90) % 180 - 90
    pes = fuerza[sel]
    cerca = np.abs(th) < VENTANA_HORIZONTAL
    hist, bins = np.histogram(th[cerca], bins=4 * VENTANA_HORIZONTAL, range=(-VENTANA_HORIZONTAL, VENTANA_HORIZONTAL),
                              weights=pes[cerca])
    hs = np.convolve(hist, np.ones(5) / 5, "same")
    k = int(np.argmax(hs))
    pico = float(hs[k] / max(hs.sum(), 1e-12))
    centro = 0.5 * (bins[k] + bins[k + 1])
    cerca_pico = cerca & (np.abs(th - centro) < 2)
    giro = float(np.average(th[cerca_pico], weights=pes[cerca_pico]))
    info = dict(pixeles=int(zona.sum()), bordes=int(sel.sum()), pico=round(pico, 4), giro_grados=round(giro, 2))
    return (giro if pico >= PICO_HORIZONTAL else None), info


def girar_ejes(ux, vy, grados):
    """Gira (u, v) en el plano: u pasa a la dirección a `grados` de u hacia v (sin espejar)."""
    a = math.radians(grados)
    return math.cos(a) * ux + math.sin(a) * vy, -math.sin(a) * ux + math.cos(a) * vy


def extension_plano(sc, cam, n_frames, c, n, ux, vy, w, h, d):
    """Caja en (u, v) que cubre lo que ve la cámara del plano en todos los cuadros (hasta 8 d)."""
    us, vs = [], []
    cd = cam.data
    for f in range(1, n_frames + 1, 3):
        sc.frame_set(f)
        mw = cam.matrix_world
        o = np.array(mw.translation)
        marco = [Vector(v) for v in cd.view_frame(scene=sc)]  # esquinas del encuadre en coords de cámara
        for i in range(9):
            for j in range(9):
                a, b = i / 8, j / 8
                top = marco[0].lerp(marco[3], a)  # arriba-der -> arriba-izq
                bot = marco[1].lerp(marco[2], a)
                p = np.array(mw @ top.lerp(bot, b))
                r = p - o
                den = r @ n
                if abs(den) < 1e-9:
                    continue
                t = ((c - o) @ n) / den
                if t <= 0:
                    continue
                x = o + t * r
                if np.linalg.norm(x - o) > 8 * d:
                    continue
                us.append((x - c) @ ux)
                vs.append((x - c) @ vy)
    if not us:
        raise RuntimeError("el plano no se cruza con ningún rayo de la cámara")
    return min(us), max(us), min(vs), max(vs)


def recorte_inliers(q, c, ux, vy, margen, margen_arriba=None):
    """Caja (u0, u1, v0, v1) de los inliers en (u, v), ampliada `margen` × su lado por cada borde
    (el borde v máximo, arriba, usa `margen_arriba` si se da)."""
    if margen_arriba is None:
        margen_arriba = margen
    u, v = (q - c) @ ux, (q - c) @ vy
    du, dv = u.max() - u.min(), v.max() - v.min()
    return u.min() - margen * du, u.max() + margen * du, v.min() - margen * dv, v.max() + margen_arriba * dv


def cruzar_cajas(a, b):
    """Intersección de dos cajas (u0, u1, v0, v1); None si no se tocan."""
    c = max(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), min(a[3], b[3])
    return c if c[0] < c[1] and c[2] < c[3] else None


def desplazamiento(puntos, c, n, ux, vy, d, factor_sigma=1.5):
    """Función (u, v) -> desplazamiento a lo largo de la normal, suavizada con un núcleo gaussiano sobre los
    puntos 3D (sin los que se alejan más del 10 % de la distancia, que no son de esta superficie).
    Sigma = factor_sigma (1,5 por defecto) veces la separación mediana entre vecinos en el plano. Lejos de los puntos tiende a la mediana
    de los desplazamientos (un punto de peso fijo, el de uno a 2 sigma): si siguiera al punto más cercano, entre
    dos puntos lejanos quedaría un escalón que en vista rasante es una pared de frente a la cámara."""
    off = (puntos - c) @ n
    ok = np.abs(off) < 0.1 * d
    uv = np.c_[(puntos - c) @ ux, (puntos - c) @ vy][ok]
    off = off[ok]
    dd = np.linalg.norm(uv[:, None] - uv[None], axis=2)
    np.fill_diagonal(dd, np.inf)
    sigma = factor_sigma * float(np.median(dd.min(1)))
    off_med, w_fondo = float(np.median(off)), math.exp(-2.0)

    def f(q):
        r2 = ((q[:, None, :] - uv[None]) ** 2).sum(2) / (2 * sigma ** 2)
        wts = np.exp(-r2)
        return (wts @ off + w_fondo * off_med) / (wts.sum(1) + w_fondo)
    return f, dict(puntos_malla=int(ok.sum()), sigma=round(sigma, 4),
                   desplazamiento_rel=[round(float(off.min() / d), 4), round(float(off.max() / d), 4)])


def crear_plano(sc, c, n, ux, vy, caja, despl=None, celda=None, indice=0):
    """Plano con el origen en la esquina (u0, v0). Con despl, una rejilla de celdas de lado `celda` cuyos
    vértices se mueven a lo largo de la normal; el material emite igual (x, y) locales, que siguen siendo
    las coordenadas en el plano del punto de la superficie."""
    u0, u1, v0, v1 = caja
    su, sv = u1 - u0, v1 - v0
    nombre = "plano" if indice == 0 else f"plano.{indice}"
    me = bpy.data.meshes.new(nombre)
    if despl is None:
        me.from_pydata([(0, 0, 0), (su, 0, 0), (su, sv, 0), (0, sv, 0)], [], [(0, 1, 2, 3)])
    else:
        nu, nv = max(2, int(math.ceil(su / celda))), max(2, int(math.ceil(sv / celda)))
        gu, gv = np.meshgrid(np.linspace(0, su, nu + 1), np.linspace(0, sv, nv + 1))
        q = np.c_[gu.ravel() + u0, gv.ravel() + v0]
        z = np.concatenate([despl(q[i:i + 4096]) for i in range(0, len(q), 4096)])
        verts = np.c_[gu.ravel(), gv.ravel(), z]
        k = lambda i, j: j * (nu + 1) + i
        caras = [(k(i, j), k(i + 1, j), k(i + 1, j + 1), k(i, j + 1)) for j in range(nv) for i in range(nu)]
        me.from_pydata(verts.tolist(), [], caras)
    ob = bpy.data.objects.new(nombre, me)
    sc.collection.objects.link(ob)
    o = c + u0 * ux + v0 * vy
    M = Matrix(((ux[0], vy[0], n[0], o[0]), (ux[1], vy[1], n[1], o[1]), (ux[2], vy[2], n[2], o[2]), (0, 0, 0, 1)))
    ob.matrix_world = M
    mat = bpy.data.materials.new("pase_uv" if indice == 0 else f"pase_uv.{indice}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    comb = nt.nodes.new("ShaderNodeCombineColor")
    em = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    nt.links.new(sep.outputs["X"], comb.inputs[0])
    nt.links.new(sep.outputs["Y"], comb.inputs[1])
    comb.inputs[2].default_value = float(indice)  # B = índice del plano (ADR 0008)
    nt.links.new(comb.outputs[0], em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    me.materials.append(mat)
    return ob, M


def preparar_render(sc, w, h):
    r = sc.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    r.film_transparent = True
    r.filter_size = 0.01  # sin mezcla entre píxeles: cada píxel es su centro
    r.image_settings.file_format = "OPEN_EXR"
    r.image_settings.color_depth = "32"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.exr_codec = "ZIP"
    cy = sc.cycles
    cy.samples = 1
    cy.use_denoising = False
    cy.max_bounces = 0
    cy.use_adaptive_sampling = False
    cy.pixel_filter_type = "BOX"
    sc.view_settings.view_transform = "Raw" if "Raw" in [i.identifier for i in
                                                          sc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Standard"
    sc.view_settings.look = "None"
    sc.world = bpy.data.worlds.new("negro")
    sc.world.color = (0, 0, 0)


def fallar(a, info, msg):
    """Guarda el info que haya y termina con un mensaje de una línea, sin traceback."""
    info["error"] = msg
    try:
        with open(os.path.join(a.salida, "camara.json"), "w", encoding="utf-8") as fh:
            json.dump(info, fh, indent=1, ensure_ascii=False)
    except Exception:
        pass
    print(f"ERROR: {msg}", flush=True)
    sys.exit(1)


def exportar_pistas(clip, n, w, h, ruta):
    """--pistas (ADR 0011): cada pista con bundle, su punto 3D (mundo de Blender) y sus marcas no silenciadas en
    1..n, como [cuadro del video (0 = primero), x, y] en px con el origen arriba a la izquierda (borde del píxel,
    igual que principal_px pasado a arriba). Las cámaras por cuadro ya están en camara.json."""
    pistas = []
    for t in clip.tracking.tracks:
        if not t.has_bundle:
            continue
        marcas = [[m.frame - 1, round(m.co[0] * w, 3), round(h - m.co[1] * h, 3)]
                  for m in t.markers if not m.mute and 1 <= m.frame <= n]
        pistas.append(dict(nombre=t.name, xyz=[float(v) for v in t.bundle], error_px=round(t.average_error, 4),
                           marcas=marcas))
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(dict(tamano=[w, h], cuadros=n, pistas=pistas), fh, ensure_ascii=False)
    return len(pistas)


def main():
    a = args()
    os.makedirs(os.path.join(a.salida, "uv"), exist_ok=True)
    # la escena por defecto trae un cubo de 2x2x2 en el origen, que es donde arranca la cámara resuelta
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    clip = bpy.data.movieclips.load(a.clip)
    w, h = clip.size
    n = a.cuadros or clip.frame_duration
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, n
    sc.active_clip = clip
    info = dict(clip=a.clip, cuadros=n, tamano=[w, h])
    if a.keyframes:
        info["keyframes"] = a.keyframes

    with contexto_clip(clip):
        info["s_tracking"] = trackear(clip, sc, a, n)
        t = time.time()
        if a.filtro_epipolar:
            if not a.keyframes:
                fallar(a, info, "--filtro-epipolar necesita --keyframes A B")
            info["filtro_epipolar"] = filtro_epipolar(clip, *a.keyframes, w, h)
            print(f"filtro epipolar {a.keyframes}: {info['filtro_epipolar']}", flush=True)
        try:
            info["solve_1"] = resolver(clip, a.focal, not a.focal_fija, a.distorsion, a.keyframes)
        except RuntimeError as e:
            fallar(a, info, f"solve 1 falló: {str(e).strip().splitlines()[0]}")
        print(f"solve 1: {info['solve_1']}", flush=True)
        diag = {} if a.diagnostico else None

        def anotar(clave):
            if diag is not None:  # se reescribe tras cada solve, para que quede aunque falle el siguiente
                diag[clave] = estado_pistas(clip, n)
                with open(os.path.join(a.salida, "diagnostico.json"), "w", encoding="utf-8") as fh:
                    json.dump(diag, fh, ensure_ascii=False)

        anotar("solve_1")
        if a.limpieza == "una" and a.error_limpieza > 0:
            sc.frame_current = 1
            bpy.ops.clip.select_all(action="SELECT")
            bpy.ops.clip.clean_tracks(frames=10, error=a.error_limpieza, action="DELETE_TRACK")
            try:
                info["solve_2"] = resolver(clip, clip.tracking.camera.focal_length_pixels, not a.focal_fija,
                                           a.distorsion, a.keyframes)
            except RuntimeError as e:
                fallar(a, info, f"solve 2 falló: {str(e).strip().splitlines()[0]}")
            print(f"solve 2 (tras limpiar): {info['solve_2']}", flush=True)
            anotar("solve_2")
        elif a.limpieza == "iterativa":
            for r in range(2, a.limpieza_rondas + 2):
                err = np.array([tk.average_error for tk in clip.tracking.tracks if tk.has_bundle])
                med = float(np.median(err))
                mad = float(np.median(np.abs(err - med)))
                umbral = max(med + a.limpieza_k * 1.4826 * mad, a.error_limpieza)
                malas = int((err > umbral).sum())
                print(f"limpieza {r - 1}: error por pista mediana {med:.3f} px, MAD {mad:.3f}, umbral {umbral:.3f} px, "
                      f"{malas} pistas por encima", flush=True)
                if malas == 0:
                    break
                sc.frame_current = 1
                bpy.ops.clip.select_all(action="SELECT")
                bpy.ops.clip.clean_tracks(frames=10, error=umbral, action="DELETE_TRACK")
                try:
                    info[f"solve_{r}"] = resolver(clip, clip.tracking.camera.focal_length_pixels, not a.focal_fija,
                                                  a.distorsion, a.keyframes)
                except RuntimeError as e:
                    fallar(a, info, f"solve {r} falló: {str(e).strip().splitlines()[0]}")
                info[f"solve_{r}"]["umbral_px"] = round(umbral, 4)
                print(f"solve {r} (tras limpiar): {info[f'solve_{r}']}", flush=True)
                anotar(f"solve_{r}")
        if a.silenciar_marcas:
            r0 = max(int(k.split("_")[1]) for k in info if k.startswith("solve_"))
            for r in range(r0 + 1, r0 + a.limpieza_rondas + 1):
                filas, dif = errores_marcas(clip, w, h)
                err = np.array([x[2] for x in filas])
                med = float(np.median(err))
                mad = float(np.median(np.abs(err - med)))
                umbral = max(med + a.limpieza_k * 1.4826 * mad, a.error_limpieza)
                malas = [x for x in filas if x[2] > umbral]
                print(f"marcas {r - r0}: {len(err)} marcas, error mediana {med:.3f} px, MAD {mad:.3f}, umbral "
                      f"{umbral:.3f} px, {len(malas)} por encima en {len({x[0].name for x in malas})} pistas (máx "
                      f"{err.max():.2f} px); comprobación contra average_error: {dif:.4f} px", flush=True)
                if not malas:
                    break
                for _, m, _ in malas:
                    m.mute = True
                try:
                    info[f"solve_{r}"] = resolver(clip, clip.tracking.camera.focal_length_pixels, not a.focal_fija,
                                                  a.distorsion, a.keyframes)
                except RuntimeError as e:
                    fallar(a, info, f"solve {r} falló: {str(e).strip().splitlines()[0]}")
                info[f"solve_{r}"].update(umbral_marcas_px=round(umbral, 4), marcas_silenciadas=len(malas))
                print(f"solve {r} (tras silenciar marcas): {info[f'solve_{r}']}", flush=True)
                anotar(f"solve_{r}")
        info["s_solve"] = round(time.time() - t, 1)
        if a.piso:
            t = time.time()
            pistas_piso = trackear_piso(clip, sc, a, n)
            info["s_tracking_piso"] = round(time.time() - t, 1)

    cam = camara_escena(sc, clip, w, h)
    info["reproyeccion_escena"] = reproyeccion(sc, cam, clip, n, w, h)
    print(f"reproyeccion con la camara de la escena: {info['reproyeccion_escena']}", flush=True)
    if a.pistas:
        info["pistas"] = exportar_pistas(clip, n, w, h, os.path.join(a.salida, "pistas.json"))
        print(f"pistas.json: {info['pistas']} puntos", flush=True)

    pts = np.array([t.bundle for t in clip.tracking.tracks if t.has_bundle], np.float64)
    sc.frame_set(1)
    cam_pos = np.array(cam.matrix_world.translation)
    planos = ajustar_planos(pts, cam_pos, a.planos)
    if not planos:
        fallar(a, info, "no se pudo ajustar ningún plano")
    d = planos[0]["info"]["distancia_mediana"]
    if a.piso:
        # candidatos: los puntos del piso triangulados más los bundles que no son inliers de ningún plano
        pp, info["piso"] = triangular(sc, cam, clip, pistas_piso, n, w, h)
        sc.frame_set(1)
        print(f"piso: {info['piso']}", flush=True)
        libres = ~np.any([pl["mask"] for pl in planos], axis=0)
        cand = np.r_[np.flatnonzero(libres), len(pts) + np.arange(len(pp))]
        pts = np.vstack([pts, pp])
        for pl in planos:
            pl["mask"] = np.r_[pl["mask"], np.zeros(len(pp), bool)]
        r = ajustar_piso(pts[cand], cam, planos, d)
        if r is None or r[2]["inliers"] < MIN_INLIERS_PLANO or r[2]["ancho_rel"] < MIN_ANCHO_PISO:
            print(f"piso: no sale ({None if r is None else r[2]})", flush=True)
            info["piso"]["plano"] = None if r is None else r[2]
        else:
            c, nrm, pi, m = r
            pi["total"] = len(pts)
            pi["de_pistas_piso"] = int((cand[m] >= len(pts) - len(pp)).sum())
            mask = np.zeros(len(pts), bool)
            mask[cand[m]] = True
            planos.append(dict(c=c, n=nrm, info=pi, mask=mask))
            info["piso"]["indice"] = len(planos) - 1
            print(f"piso: plano {len(planos) - 1}: {pi}", flush=True)
    bordes = bordes_cuadro(a.clip) if a.ejes == "horizontales" else None
    tc = clip.tracking.camera
    for k, pl in enumerate(planos):
        sc.frame_set(1)  # ejes con la cámara del cuadro 1; extension_plano mueve el cuadro
        pl["ux"], pl["vy"] = ejes_plano(pl["n"], pl["c"], cam)
        if bordes is not None:
            zona = recorte_inliers(pts[pl["mask"]], pl["c"], pl["ux"], pl["vy"], a.margen_recorte)
            giro, gi = giro_horizontal(bordes, cam, tc.focal_length_pixels, tc.principal_point_pixels[0],
                                       h - tc.principal_point_pixels[1], pl["c"], pl["n"], pl["ux"], pl["vy"], zona)
            gi["aplicado"] = giro is not None
            pl["info"]["ejes_horizontales"] = gi
            print(f"plano {k}: horizontales {gi}{'' if giro is not None else ' (sin pico claro: ejes de la cámara)'}", flush=True)
            if giro is not None:
                pl["ux"], pl["vy"] = girar_ejes(pl["ux"], pl["vy"], giro)
        try:
            vista = extension_plano(sc, cam, n, pl["c"], pl["n"], pl["ux"], pl["vy"], w, h, d)
        except RuntimeError as e:
            if k == 0:
                fallar(a, info, str(e))
            print(f"plano {k}: {e}; se descarta", flush=True)
            pl["caja"] = None
            continue
        if len(planos) == 1:
            pl["caja"] = vista  # un solo plano: sin recorte, igual que antes de ADR 0008
        else:
            pl["recorte"] = recorte_inliers(pts[pl["mask"]], pl["c"], pl["ux"], pl["vy"], a.margen_recorte, a.margen_arriba)
            pl["caja"] = cruzar_cajas(vista, pl["recorte"])
            if pl["caja"] is None:
                print(f"plano {k}: el recorte no cae en lo que ve la cámara; se descarta", flush=True)
    planos = [pl for pl in planos if pl["caja"] is not None]
    # puntos de la malla de cada plano: con un plano, todos (como antes); con varios, cada punto va al plano más
    # cercano entre los que tienen su (u, v) dentro del recorte (desplazamiento descarta los de más de 0,1 d)
    asignado = np.full(len(pts), -1)
    if len(planos) == 1:
        asignado[:] = 0
    else:
        dist = np.full((len(planos), len(pts)), np.inf)
        for k, pl in enumerate(planos):
            u, v = (pts - pl["c"]) @ pl["ux"], (pts - pl["c"]) @ pl["vy"]
            u0, u1, v0, v1 = pl["caja"]
            dentro = (u >= u0) & (u <= u1) & (v >= v0) & (v <= v1)
            dist[k, dentro] = np.abs((pts[dentro] - pl["c"]) @ pl["n"])
        ok = np.isfinite(dist.min(0))
        asignado[ok] = dist.argmin(0)[ok]

    info["planos"] = []
    info["ejes"] = a.ejes
    if len(planos) > 1:
        info["margen_recorte"] = a.margen_recorte
        info["margen_arriba"] = a.margen_recorte if a.margen_arriba is None else a.margen_arriba
    for k, pl in enumerate(planos):
        c, nrm, ux, vy, caja = pl["c"], pl["n"], pl["ux"], pl["vy"], pl["caja"]
        despl, celda, malla = None, None, None
        if a.superficie == "malla":
            propios = pts[asignado == k]
            if (np.abs((propios - c) @ nrm) < 0.1 * d).sum() >= 3:
                despl, malla = desplazamiento(propios, c, nrm, ux, vy, d, a.factor_sigma)
                celda = malla["sigma"] * a.factor_celda
                nceldas = (caja[1] - caja[0]) * (caja[3] - caja[2]) / celda ** 2
                if nceldas > 400 ** 2:
                    celda *= math.sqrt(nceldas / 400 ** 2)
                malla["celda"] = round(celda, 4)
            else:
                print(f"plano {k}: menos de 3 puntos para la malla; queda plano", flush=True)
            print(f"malla{'' if k == 0 else f' {k}'}: {malla}", flush=True)
        ob, M = crear_plano(sc, c, nrm, ux, vy, caja, despl, celda, indice=k)
        pi = pl["info"]
        pi.update(normal=[round(float(v), 4) for v in nrm], tamano_uv=[round(caja[1] - caja[0], 4), round(caja[3] - caja[2], 4)],
                  matriz=[list(map(float, fila)) for fila in M])
        if k == 0:
            info["plano"] = pi  # campos de antes de ADR 0008, del primer plano
            if malla is not None:
                info["malla"] = malla
        print(f"plano{'' if k == 0 else f' {k}'}: {pi}", flush=True)
        info["planos"].append(dict(
            indice=k, centro=[float(v) for v in c], normal=[float(v) for v in nrm], eje_u=[float(v) for v in ux],
            eje_v=[float(v) for v in vy], extension_uv=[float(v) for v in caja],
            recorte_uv=[float(v) for v in pl["recorte"]] if "recorte" in pl else None,
            inliers=pi["inliers"], total=pi["total"], residuo_mediano_rel=pi["residuo_mediano_rel"],
            ancho_rel=pi["ancho_rel"], puntos_asignados=int((asignado == k).sum()), malla=malla, matriz=pi["matriz"],
            ejes_horizontales=pi.get("ejes_horizontales")))
    print(f"planos: {len(planos)} ({', '.join(str(p['info']['inliers']) for p in planos)} inliers)", flush=True)

    camaras = []
    for f in range(1, n + 1):
        sc.frame_set(f)
        camaras.append([list(map(float, fila)) for fila in cam.matrix_world])
    info["camara"] = dict(focal_px=clip.tracking.camera.focal_length_pixels, sensor_mm=clip.tracking.camera.sensor_width,
                          lens_mm=cam.data.lens, principal_px=list(clip.tracking.camera.principal_point_pixels),
                          matrices_por_cuadro=camaras)

    if not a.solo_solve:
        preparar_render(sc, w, h)
        t = time.time()
        for f in range(1, n + 1):
            sc.frame_set(f)
            sc.render.filepath = os.path.join(a.salida, "uv", f"frame_{f - 1:05d}.exr")
            bpy.ops.render.render(write_still=True)
            if f == 1 or f % 20 == 0:
                print(f"render {f}/{n} {time.time() - t:.1f}s", flush=True)
        info["s_render"] = round(time.time() - t, 1)
        info["ms_render_por_cuadro"] = round(1000 * info["s_render"] / n, 1)
        print(f"render: {info['s_render']} s", flush=True)

    with open(os.path.join(a.salida, "camara.json"), "w", encoding="utf-8") as fh:
        json.dump(info, fh, indent=1, ensure_ascii=False)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(a.salida, "escena.blend"))
    print("listo", flush=True)


if __name__ == "__main__":
    main()
