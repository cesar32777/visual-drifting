"""Lectura y escritura de PLY binario (little endian) con numpy, sin dependencias: vértices y caras triangulares.

Lo usan limpiar_malla.py y render_malla.py (dentro de Blender, que trae numpy) para las mallas y nubes de COLMAP
(stereo_fusion, poisson_mesher, delaunay_mesher).
"""
import numpy as np

TIPOS = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2", "ushort": "u2",
         "uint16": "u2", "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4", "float": "f4", "float32": "f4",
         "double": "f8", "float64": "f8"}


def leer(ruta):
    """Devuelve (vertices: array estructurado, caras: (m, 3) int64 o None)."""
    with open(ruta, "rb") as f:
        elems, actual = [], None
        if f.readline().strip() != b"ply":
            raise ValueError(f"{ruta}: no es PLY")
        while True:
            ln = f.readline().decode("ascii").strip()
            if ln.startswith("format"):
                if "binary_little_endian" not in ln:
                    raise ValueError(f"{ruta}: solo binario little endian ({ln})")
            elif ln.startswith("element"):
                _, nombre, cnt = ln.split()
                actual = dict(nombre=nombre, n=int(cnt), props=[])
                elems.append(actual)
            elif ln.startswith("property"):
                p = ln.split()
                if p[1] == "list":
                    actual["props"].append(("list", p[2], p[3], p[4]))
                else:
                    actual["props"].append((p[2], p[1]))
            elif ln == "end_header":
                break
        datos = f.read()
    off, vert, caras = 0, None, None
    for e in elems:
        if any(p[0] == "list" for p in e["props"]):
            # caras: se asume una sola lista y que todas son triángulos (lo que dan los mallados de COLMAP)
            _, tcnt, tidx, _ = e["props"][0]
            dt = np.dtype([("c", "<" + TIPOS[tcnt]), ("i", "<" + TIPOS[tidx], 3)])
            if len(e["props"]) != 1:
                raise ValueError("cara con propiedades extra")
            a = np.frombuffer(datos, dt, e["n"], off)
            if e["n"] and not np.all(a["c"] == 3):
                raise ValueError("caras que no son triángulos")
            off += dt.itemsize * e["n"]
            if e["nombre"] == "face":
                caras = a["i"].astype(np.int64)
        else:
            dt = np.dtype([(nm, "<" + TIPOS[t]) for nm, t in e["props"]])
            a = np.frombuffer(datos, dt, e["n"], off)
            off += dt.itemsize * e["n"]
            if e["nombre"] == "vertex":
                vert = a
    return vert, caras


def xyz(vert):
    return np.stack([vert["x"], vert["y"], vert["z"]], 1).astype(np.float64)


def escribir(ruta, V, F):
    """V (n, 3) float, F (m, 3) int."""
    V = np.ascontiguousarray(V, "<f4")
    caras = np.zeros(len(F), np.dtype([("c", "u1"), ("i", "<i4", 3)]))
    caras["c"], caras["i"] = 3, F
    cab = (f"ply\nformat binary_little_endian 1.0\nelement vertex {len(V)}\nproperty float x\nproperty float y\n"
           f"property float z\nelement face {len(F)}\nproperty list uchar int vertex_indices\nend_header\n")
    with open(ruta, "wb") as f:
        f.write(cab.encode("ascii"))
        f.write(V.tobytes())
        f.write(caras.tobytes())
