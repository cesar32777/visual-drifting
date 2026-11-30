"""Exporta el solve de Blender (pase_uv.py --pistas) a un espacio de trabajo denso de COLMAP, sin re-estimar cámaras.

Escribe <salida>/images/frame_NNNNN.png (los cuadros del clip), <salida>/sparse/{cameras,images,points3D}.txt (modelo
en texto, PINHOLE, con los puntos del solve y sus marcas como pistas) y <salida>/stereo/patch-match.cfg con los vecinos
de cada cuadro (desplazamientos --vecinos a cada lado). Ese árbol es el que espera `colmap patch_match_stereo
--workspace_path <salida>` (formato COLMAP, el mismo que deja image_undistorter; las imágenes no tienen distorsión).

Convención. Blender: la cámara mira hacia -Z con Y arriba; matrices_por_cuadro es cámara->mundo. COLMAP: mira hacia
+Z con Y abajo, y la pose (qvec, tvec) es mundo->cámara: R = (M_R · diag(1, -1, -1))^T, t = -R · c. El origen de las
coordenadas de imagen es la esquina del píxel de arriba a la izquierda en los dos (el centro del píxel j está en
j + 0,5), así que cx = principal_x, cy = alto - principal_y de Blender.
Validación: proyecta los puntos del solve con (K, R, t) de COLMAP y mide el error contra las marcas (px).

    D:/drifting-video/sam2/.venv/Scripts/python.exe herramientas/posicion/colmap_exportar.py \
        --solve D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/solve_calle \
        --clip D:/drifting-video/pruebas/2026-11-28-pase-en-render/items/calle/source.mp4 \
        --salida D:/drifting-video/pruebas/2026-11-29-pase-de-posicion-colmap/denso
"""
import argparse
import json
import os

import cv2
import numpy as np

B2C = np.diag([1.0, -1.0, -1.0])


def rot_a_quat(R):
    """Cuaternión (w, x, y, z) de una rotación, como lo escribe COLMAP."""
    tr = np.trace(R)
    if tr > 0:
        s = 2 * np.sqrt(tr + 1)
        q = [0.25 * s, (R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s]
    else:
        i = int(np.argmax(np.diag(R)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = 2 * np.sqrt(1 + R[i, i] - R[j, j] - R[k, k])
        q = [0.0] * 4
        q[0] = (R[k, j] - R[j, k]) / s
        q[1 + i] = 0.25 * s
        q[1 + j] = (R[j, i] + R[i, j]) / s
        q[1 + k] = (R[k, i] + R[i, k]) / s
    q = np.array(q)
    return q if q[0] >= 0 else -q


def quat_a_rot(q):
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                     [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                     [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def poses_colmap(M):
    """matrices cámara->mundo de Blender -> (R, t) mundo->cámara de COLMAP."""
    out = []
    for m in M:
        R = (m[:3, :3] @ B2C).T
        out.append((R, -R @ m[:3, 3]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--solve", required=True, help="carpeta con camara.json y pistas.json de pase_uv.py")
    ap.add_argument("--clip", required=True)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--vecinos", type=int, nargs="+", default=[5, 10, 20, 30, 45, 60],
                    help="desplazamientos de cuadro a cada lado para las imágenes fuente de patch_match_stereo")
    ap.add_argument("--referencias", type=int, nargs="*", help="solo estos cuadros como referencia (por defecto todos)")
    ap.add_argument("--rejilla", type=int, default=1,
                    help="referencias = múltiplos de N (más --referencias) y fuentes llevadas al múltiplo de N más "
                         "cercano, para que la pasada geométrica tenga la profundidad fotométrica de cada fuente")
    a = ap.parse_args()

    info = json.load(open(os.path.join(a.solve, "camara.json"), encoding="utf-8"))
    pistas = json.load(open(os.path.join(a.solve, "pistas.json"), encoding="utf-8"))["pistas"]
    w, h = info["tamano"]
    cam = info["camara"]
    f = cam["focal_px"]
    cx, cy = cam["principal_px"][0], h - cam["principal_px"][1]
    M = [np.array(m) for m in cam["matrices_por_cuadro"]]
    n = len(M)
    poses = poses_colmap(M)
    for d in ("images", "sparse", "stereo/depth_maps", "stereo/normal_maps", "stereo/consistency_graphs"):
        os.makedirs(os.path.join(a.salida, d), exist_ok=True)

    # cuadros
    cap = cv2.VideoCapture(a.clip)
    for k in range(n):
        ok, fr = cap.read()
        if not ok:
            raise SystemExit(f"el clip termina en el cuadro {k}")
        p = os.path.join(a.salida, "images", f"frame_{k:05d}.png")
        if not os.path.exists(p):
            cv2.imwrite(p, fr)
    cap.release()

    # validación: reproyección de los puntos del solve con la pose de COLMAP (con el cuaternión ya escrito)
    K = np.array([[f, 0, cx], [0, f, cy], [0, 0, 1]])
    err, err_bl = [], []
    obs = {k: [] for k in range(n)}  # cuadro -> [(x, y, id punto)]
    for i, p in enumerate(pistas):
        X = np.array(p["xyz"])
        for t, x, y in p["marcas"]:
            if t >= n:
                continue
            R, tv = poses[t]
            R = quat_a_rot(rot_a_quat(R))
            q = K @ (R @ X + tv)
            err.append(np.hypot(q[0] / q[2] - x, q[1] / q[2] - y))
            # la misma proyección con la convención de Blender (pase_posicion.Camaras.proyectar), para contrastar
            qb = (X - M[t][:3, 3]) @ M[t][:3, :3]
            err_bl.append(np.hypot(cx + f * qb[0] / -qb[2] - x, cy - f * qb[1] / -qb[2] - y))
            obs[t].append((x, y, i + 1))
    err, err_bl = np.array(err), np.array(err_bl)
    val = dict(n=int(err.size), media_px=round(float(err.mean()), 4), mediana_px=round(float(np.median(err)), 4),
               p95_px=round(float(np.percentile(err, 95)), 4), max_px=round(float(err.max()), 4),
               rms_px=round(float(np.sqrt((err ** 2).mean())), 4),
               diferencia_max_con_blender_px=float(np.abs(err - err_bl).max()))
    print("validacion", json.dumps(val), flush=True)

    # modelo en texto
    sp = os.path.join(a.salida, "sparse")
    with open(os.path.join(sp, "cameras.txt"), "w") as fo:
        fo.write("# CAMERA_ID, MODEL, WIDTH, HEIGHT, PARAMS[]\n")
        fo.write(f"1 PINHOLE {w} {h} {f!r} {f!r} {cx!r} {cy!r}\n")
    idx2d = {}
    with open(os.path.join(sp, "images.txt"), "w") as fo:
        fo.write("# IMAGE_ID, QW, QX, QY, QZ, TX, TY, TZ, CAMERA_ID, NAME\n# POINTS2D[] as (X, Y, POINT3D_ID)\n")
        for k in range(n):
            R, tv = poses[k]
            q = rot_a_quat(R)
            fo.write(f"{k + 1} {' '.join(repr(float(v)) for v in q)} {' '.join(repr(float(v)) for v in tv)} 1 "
                     f"frame_{k:05d}.png\n")
            fo.write(" ".join(f"{x!r} {y!r} {pid}" for x, y, pid in obs[k]) + "\n")
            for j, (_, _, pid) in enumerate(obs[k]):
                idx2d.setdefault(pid, []).append((k + 1, j))
    with open(os.path.join(sp, "points3D.txt"), "w") as fo:
        fo.write("# POINT3D_ID, X, Y, Z, R, G, B, ERROR, TRACK[] as (IMAGE_ID, POINT2D_IDX)\n")
        for i, p in enumerate(pistas):
            pid = i + 1
            if pid not in idx2d:
                continue
            x, y, z = p["xyz"]
            tr = " ".join(f"{im} {j}" for im, j in idx2d[pid])
            fo.write(f"{pid} {x!r} {y!r} {z!r} 128 128 128 {p.get('error_px', 0.0)!r} {tr}\n")

    # vecinos para patch_match_stereo
    g = a.rejilla
    refs = sorted(set(range(0, n, g)) | set(a.referencias or [])) if (g > 1 or not a.referencias) else a.referencias
    with open(os.path.join(a.salida, "stereo", "patch-match.cfg"), "w") as fo:
        for k in refs:
            src = []
            for d in a.vecinos:
                for s in (-1, 1):
                    j = int(round((k + s * d) / g) * g)
                    j = min(j, (n - 1) // g * g)
                    if 0 <= j < n and j != k and j not in src:
                        src.append(j)
            fo.write(f"frame_{k:05d}.png\n{', '.join(f'frame_{j:05d}.png' for j in src)}\n")
    with open(os.path.join(a.salida, "exportar.json"), "w", encoding="utf-8") as fo:
        json.dump(dict(validacion=val, vecinos=a.vecinos, rejilla=g, referencias=list(refs), K=K.tolist()), fo, indent=1)


if __name__ == "__main__":
    main()
