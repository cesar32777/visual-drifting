"""Pase de posición por malla (ADR 0011): Blender renderiza la malla fusionada de los cuadros clave en cada cuadro.

Carga las cámaras del solve (camara.json de pase_uv.py: matrix_world por cuadro en el mundo de Blender, el mismo que
usaron colmap_exportar.py y COLMAP) y la malla limpia (limpiar_malla.py), y renderiza con Cycles, 1 muestra, filtro
caja de 0,01 px (cada píxel es el rayo de su centro, sin mezcla en los bordes) y fondo transparente. Dos EXR RGBA
de 32 bits por cuadro: <salida>/posicion/frame_NNNNN.exr (RGB = XYZ mundo + desplazamiento) y
<salida>/normal/frame_NNNNN.exr (RGB = normal en el mundo + 1); A = cobertura (1 donde hay malla, 0 donde no hay
pase). Los desplazamientos van en render.json. Los pases nativos Position/Normal no se usan: en Blender 5.3 el EXR
multicapa de render.render solo escribió Combined; la emisión de Geometry da el mismo dato (atributo del primer
impacto), como el pase UV de pase_uv.py.

    "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" -b --factory-startup \
        --python herramientas/posicion/render_malla.py -- --malla malla_limpia.ply \
        --solve D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/solve_calle --salida pase_malla [--cuadros 0 60 119]

--suave usa normales suavizadas por vértice (por defecto, planas por triángulo). --dispositivo GPU usa CUDA/OptiX.
"""
import argparse
import json
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import malla_ply  # noqa: E402


def crear_malla(sc, ruta, suave):
    V, F = malla_ply.leer(ruta)
    V = malla_ply.xyz(V)
    me = bpy.data.meshes.new("malla")
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(F.size)
    me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(0, F.size, 3, dtype=np.int32))
    me.update(calc_edges=True)
    me.validate()
    me.polygons.foreach_set("use_smooth", np.full(len(me.polygons), suave, bool))
    ob = bpy.data.objects.new("malla", me)
    sc.collection.objects.link(ob)
    return ob, len(V), len(F)


def material(nombre, entrada, despl):
    """Emisión = atributo de Geometry (Position o Normal, en el mundo) + despl en cada componente."""
    mat = bpy.data.materials.new(nombre)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    suma = nt.nodes.new("ShaderNodeVectorMath")
    suma.operation = "ADD"
    suma.inputs[1].default_value = (despl, despl, despl)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 1.0
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(geo.outputs[entrada], suma.inputs[0])
    nt.links.new(suma.outputs[0], em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return mat


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--malla", required=True)
    ap.add_argument("--solve", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--cuadros", type=int, nargs="*")
    ap.add_argument("--suave", action="store_true")
    ap.add_argument("--dispositivo", default="CPU", choices=["CPU", "GPU"])
    a = ap.parse_args(argv)
    os.makedirs(a.salida, exist_ok=True)
    t0 = time.time()

    info = json.load(open(os.path.join(a.solve, "camara.json"), encoding="utf-8"))
    w, h = info["tamano"]
    cam_i = info["camara"]
    M = [np.array(m) for m in cam_i["matrices_por_cuadro"]]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    ob, nv, nf = crear_malla(sc, a.malla, a.suave)
    t_carga = time.time() - t0

    cd = bpy.data.cameras.new("cam")
    cd.sensor_fit = "HORIZONTAL"
    cd.sensor_width = 36.0
    cd.lens = cam_i["focal_px"] * 36.0 / w
    pp = cam_i["principal_px"]  # Blender: origen abajo a la izquierda
    cd.shift_x = (w / 2 - pp[0]) / w
    cd.shift_y = (h / 2 - pp[1]) / w
    cd.clip_start, cd.clip_end = 0.01, 1e5
    cam = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    r = sc.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    r.film_transparent = True
    r.filter_size = 0.01
    r.use_persistent_data = True
    r.image_settings.file_format = "OPEN_EXR"
    r.image_settings.color_depth = "32"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.exr_codec = "ZIP"
    cy = sc.cycles
    cy.samples = 1
    cy.use_denoising = False
    cy.use_adaptive_sampling = False
    cy.max_bounces = 0
    cy.pixel_filter_type = "BOX"
    cy.device = a.dispositivo
    if a.dispositivo == "GPU":
        pr = bpy.context.preferences.addons["cycles"].preferences
        for tipo in ("OPTIX", "CUDA"):
            try:
                pr.compute_device_type = tipo
                pr.get_devices()
                if any(d.type == tipo for d in pr.devices):
                    break
            except TypeError:
                continue
        for d in pr.devices:
            d.use = d.type != "CPU"
    vt = [i.identifier for i in sc.view_settings.bl_rna.properties["view_transform"].enum_items]
    sc.view_settings.view_transform = "Raw" if "Raw" in vt else "Standard"
    sc.view_settings.look = "None"
    sc.world = bpy.data.worlds.new("negro")
    sc.world.color = (0, 0, 0)

    # Pases por emisión: en Blender 5.3 el EXR multicapa de render.render solo guardó Combined (los pases nativos
    # Position/Normal activados no salieron), así que el color emitido es el dato. Se suma un desplazamiento para que
    # no haya valores negativos; las medidas lo restan (render.json lo guarda).
    despl = float(np.ceil(np.abs(np.array(ob.bound_box)).max() + 1))
    mats = {nombre: material(nombre, entrada, despl if nombre == "posicion" else 1.0)
            for nombre, entrada in (("posicion", "Position"), ("normal", "Normal"))}
    ob.data.materials.append(mats["posicion"])
    cuadros = a.cuadros if a.cuadros else list(range(len(M)))
    # La cámara va con claves por cuadro (cuadro k del video = cuadro k + 1 de la escena, como pase_uv.py): poner
    # matrix_world sin claves no siempre la mueve; con claves y frame_set sí.
    cam.rotation_mode = "QUATERNION"
    for k in cuadros:
        cam.matrix_world = Matrix(M[k].tolist())  # filas de matrix_world (una lista de listas se toma por columnas)
        cam.keyframe_insert("location", frame=k + 1)
        cam.keyframe_insert("rotation_quaternion", frame=k + 1)
    for fc in cam.animation_data.action.fcurves if hasattr(cam.animation_data.action, "fcurves") else []:
        for kp in fc.keyframe_points:
            kp.interpolation = "CONSTANT"
    tiempos = {}
    # Primero todos los cuadros con un material y luego con el otro: cambiar el material recompila y rehace datos.
    for nombre in ("posicion", "normal"):
        os.makedirs(os.path.join(a.salida, nombre), exist_ok=True)
        ob.data.materials[0] = mats[nombre]
        t = time.time()
        for i, k in enumerate(cuadros):
            sc.frame_set(k + 1)
            r.filepath = os.path.join(a.salida, nombre, f"frame_{k:05d}.exr")
            bpy.ops.render.render(write_still=True)
            if i == 0 or (i + 1) % 40 == 0:
                print(f"render {nombre} {i + 1}/{len(cuadros)} {time.time() - t:.1f}s", flush=True)
        tiempos[nombre] = time.time() - t
    res = dict(desplazamiento_posicion=despl, desplazamiento_normal=1.0, malla=a.malla, vertices=nv, triangulos=nf, suave=a.suave, dispositivo=a.dispositivo,
               cuadros=len(cuadros), s_carga=round(t_carga, 1), s_render={k: round(v, 1) for k, v in tiempos.items()},
               ms_por_cuadro={k: round(1000 * v / len(cuadros), 1) for k, v in tiempos.items()},
               s_total=round(time.time() - t0, 1))
    with open(os.path.join(a.salida, "render.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res), flush=True)


main()
