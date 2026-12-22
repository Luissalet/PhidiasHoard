"""Cut a closed solid on a plane, give the halves pegs that fit, and publish the validated parts and their 3MF package.

The boolean kernel does it; Blender is only asked where the kernel is not installed."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

import numpy as np

from . import export, finish, three_mf
from .refine import edge_ids


SCRIPT = Path(__file__).with_name("blender_split.py")


def _manifold(points, faces):
    _, ids = edge_ids(faces, len(points))
    return len(faces) > 0 and np.all(np.bincount(ids.reshape(-1)) == 2)


def _in_kernel(P, F, spec, axis, cut):
    """The two halves as ``[(points, faces), (points, faces)]``, pegs on the lower one and recesses in the upper."""
    from scipy.spatial import cKDTree

    from ..cut.solid import kernel, to_solid, unpack
    m3 = kernel()
    body = to_solid(P, F).body
    normal = np.eye(3)[axis]
    upper, lower = body.split_by_plane(tuple(normal), float(cut))
    if lower.is_empty() or upper.is_empty():
        raise ValueError("El plano no corta la pieza. Prueba otro.")
    radius, depth, clearance = spec["diameter_mm"] / 2, spec["depth_mm"], spec["clearance_mm"]
    turn = [(0.0, 90.0, 0.0), (-90.0, 0.0, 0.0), (0.0, 0.0, 0.0)][axis]

    def rod(place, r, start, end):
        return m3.Manifold.cylinder(end - start, r, r, 48).rotate(turn).translate(tuple(place + normal * start))

    pegs = []
    if spec["pins"]:
        lo, hi = P.min(0), P.max(0)
        u, v = [i for i in range(3) if i != axis]
        grid = np.zeros((23 * 23, 3))
        grid[:, axis] = cut
        steps = np.arange(1, 24) / 24
        grid[:, u], grid[:, v] = [g.ravel() for g in np.meshgrid(lo[u] + (hi[u] - lo[u]) * steps, lo[v] + (hi[v] - lo[v]) * steps)]
        T = P[F]                                             # how far the skin is, near enough to order the places
        area = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
        rng = np.random.default_rng(0)
        w = np.sort(rng.random((60_000, 2)), axis=1)
        T = T[rng.choice(len(T), 60_000, p=area / area.sum())]
        skin = T[:, 0] * w[:, :1] + T[:, 1] * (w[:, 1:] - w[:, :1]) + T[:, 2] * (1 - w[:, 1:])
        far = cKDTree(skin).query(grid, workers=-1)[0]
        apart = spec["diameter_mm"] + 2 * clearance + 1
        for k in np.argsort(-far, kind="stable"):
            if any(np.linalg.norm(grid[k] - other) < apart for other in pegs):
                continue
            probe = rod(grid[k], radius + clearance + 0.25, -min(depth, 1.0), depth + clearance + 0.25)
            if (probe - body).volume() > 1e-4 * probe.volume():
                continue
            pegs.append(grid[k])
            if len(pegs) == spec["pins"]:
                break
        else:
            raise ValueError("No hay material suficiente en el plano para esos encajes. Cambia el plano, el diámetro o el número de encajes.")
    for place in pegs:
        lower += rod(place, radius, -0.15, depth)
        upper -= rod(place, radius + clearance, -0.15, depth + clearance)
    return [(half["P"], half["F"]) for half in (unpack(lower), unpack(upper))]


def _in_blender(P, F, spec, folder, blender, axis, cut):
    (folder / "cut.json").write_text(json.dumps({"axis": axis, "position": cut, "diameter": spec["diameter_mm"], "depth": spec["depth_mm"],
                                               "clearance": spec["clearance_mm"], "pins": spec["pins"]}), encoding="utf-8")
    export.write_ply(folder / "source.ply", P, F)
    run = subprocess.run([blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(SCRIPT),
                          "--", str(folder.resolve())], capture_output=True, text=True, errors="replace", timeout=1800,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    files = [folder / "piece-a.stl", folder / "piece-b.stl"]
    if run.returncode or any(not f.is_file() for f in files):
        detail = "\n".join((run.stderr + "\n" + run.stdout).strip().splitlines()[-12:])
        raise ValueError(f"Blender no pudo partir la malla.\n{detail}")
    return [finish.read_stl(file) for file in files]


def create(P, F, spec, folder, blender=None):
    if not _manifold(P, F):
        raise ValueError("La malla tiene que ser estanca para hacer el corte y los encajes.")
    axis = "xyz".index(spec["axis"])
    extent = float(np.ptp(P[:, axis]))
    position = spec["position_mm"] if spec["position_mm"] is not None else extent / 2
    if not 0.1 < position < extent - 0.1:
        raise ValueError(f"El plano tiene que cortar dentro de la pieza (0–{extent:.2f} mm).")
    from ..cut.solid import available
    cut = position + float(P[:, axis].min())
    if available():
        halves = _in_kernel(np.asarray(P, float), np.asarray(F), spec, axis, cut)
    elif blender:
        halves = _in_blender(P, F, spec, folder, blender, axis, cut)
    else:
        raise ValueError("Falta el componente que corta sólidos (manifold3d) o Blender.")
    parts = []
    offset = 0.0
    for label, (points, faces) in zip(("A", "B"), halves):
        file = folder / f"piece-{label.lower()}.stl"
        if not _manifold(points, faces):
            raise ValueError(f"La parte {label} salió abierta o vacía. Prueba otro plano de corte.")
        points -= points.min(0)
        export.write_stl(file, points, faces, f"Phidias {label}")
        layout = points.copy()
        layout[:, 0] += offset
        offset += float(np.ptp(points[:, 0])) + 5
        parts.append((f"Pieza {label}", layout, faces, None))
    three_mf.write(folder / "pieces.3mf", parts, [("Material", (205, 197, 182))])
    return {**spec, "position_mm": position, "triangles": [len(p[2]) for p in parts],
            "size_mm": [[round(float(d), 2) for d in np.ptp(p[1], axis=0)] for p in parts]}
