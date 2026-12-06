"""Malla de la vista previa del pase de posición (ADR 0011): la malla del pase reducida para WebGL.

La vista previa de la app (app/ui/app.js) dibuja la malla con la cámara de cada cuadro y saca de ahí la posición y la
normal, como el render final las lee de los EXR de render_malla.py. Este script toma la malla del pase (clave
"malla" de <pase>/render.json), la reduce con Decimate (colapso) hasta --triangulos y escribe, junto al pase:

  <pase>/vista_previa/malla.bin   float32 posiciones (n, 3) | float32 normales (n, 3) | uint32 índices (m, 3)
  <pase>/vista_previa/malla.json  {"vertices": n, "triangulos": m, ...}

Las posiciones van en el mundo de Blender (las del PLY, sin desplazamiento) y las normales son las suaves por vértice
que calcula Blender, las mismas que interpola Cycles en render_malla.py --suave.

    "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" -b --factory-startup \
        --python herramientas/posicion/malla_vista_previa.py -- --pase <carpeta de render_malla.py> [--triangulos 1000000]

--extra <ply> [...] une otras mallas del mismo mundo antes de reducir, por ejemplo malla/relleno_vda.ply de la cadena
(el relleno VDA fijo al mundo, ~10 % del cuadro en la calle), para que la vista previa muestre también el fondo. Donde
las dos mallas se pisan gana la más cercana (prueba de profundidad); el render final, en cambio, usa la del pase.

--quitar <quitar_voxeles.npz> borra antes de reducir los triángulos con un vértice en los vóxeles que marcó
quitar_malla_sobre_cielo.py (la malla sobre el cielo: cables y bordes engordados), como ese script los quita del pase.
"""
import argparse
import json
import os
import sys
import time

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import malla_ply  # noqa: E402


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--pase", required=True, help="carpeta de render_malla.py (con render.json)")
    ap.add_argument("--triangulos", type=int, default=1_000_000)
    ap.add_argument("--salida", help="por defecto <pase>/vista_previa")
    ap.add_argument("--extra", nargs="+", default=[], help="otras mallas PLY del mismo mundo que se unen antes de reducir")
    ap.add_argument("--quitar", help="quitar_voxeles.npz de quitar_malla_sobre_cielo.py")
    a = ap.parse_args(argv)
    t0 = time.time()
    info = json.load(open(os.path.join(a.pase, "render.json"), encoding="utf-8"))
    salida = a.salida or os.path.join(a.pase, "vista_previa")
    os.makedirs(salida, exist_ok=True)

    V, F = malla_ply.leer(info["malla"])
    V = malla_ply.xyz(V)
    for ruta in a.extra:
        Ve, Fe = malla_ply.leer(ruta)
        F = np.concatenate([F, Fe + len(V)])
        V = np.concatenate([V, malla_ply.xyz(Ve)])
    quitados = 0
    if a.quitar:
        q = np.load(a.quitar)
        K = np.floor(V / float(q["voxel"])).astype(np.int64)
        C = q["claves"].astype(np.int64)
        lo = np.minimum(K.min(0), C.min(0)) if len(C) else K.min(0)
        ba = np.maximum(K.max(0), C.max(0) if len(C) else K.max(0)) - lo + 1
        cod = lambda X: ((X[:, 0] - lo[0]) * ba[1] + (X[:, 1] - lo[1])) * ba[2] + (X[:, 2] - lo[2])
        fuera = np.isin(cod(K), cod(C))
        malo = fuera[F].any(1)
        quitados = int(malo.sum())
        F = F[~malo]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new("malla")
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(F.size)
    me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", np.arange(0, F.size, 3, dtype=np.int32))
    me.update(calc_edges=True)
    me.validate()
    ob = bpy.data.objects.new("malla", me)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    t_carga = time.time() - t0

    ratio = min(1.0, a.triangulos / max(1, len(F)))
    t = time.time()
    if ratio < 1.0:
        mod = ob.modifiers.new("reducir", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod.name)
    me = ob.data
    t_reducir = time.time() - t

    nv, nf = len(me.vertices), len(me.polygons)
    pos = np.empty(nv * 3, np.float32)
    me.vertices.foreach_get("co", pos)
    nrm = np.empty(nv * 3, np.float32)
    me.vertex_normals.foreach_get("vector", nrm)
    tot = np.empty(nf, np.int32)
    me.polygons.foreach_get("loop_total", tot)
    if not np.all(tot == 3):
        raise ValueError("Después de reducir quedaron caras que no son triángulos.")
    idx = np.empty(nf * 3, np.int32)
    me.polygons.foreach_get("vertices", idx)
    with open(os.path.join(salida, "malla.bin"), "wb") as f:
        f.write(pos.tobytes())
        f.write(nrm.tobytes())
        f.write(idx.astype("<u4").tobytes())
    res = dict(malla=info["malla"], extra=a.extra, quitar=a.quitar, triangulos_quitados=quitados, vertices=nv, triangulos=nf, triangulos_origen=len(F), ratio=round(ratio, 6),
               formato="float32 pos (n,3) | float32 normal (n,3) | uint32 indices (m,3), little endian",
               bytes=os.path.getsize(os.path.join(salida, "malla.bin")),
               s_carga=round(t_carga, 1), s_reducir=round(t_reducir, 1), s_total=round(time.time() - t0, 1))
    with open(os.path.join(salida, "malla.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res), flush=True)


main()
