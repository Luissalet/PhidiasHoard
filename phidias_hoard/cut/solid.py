"""Any mesh as one clean solid that can be cut.

The boolean kernel (Manifold) needs a closed, oriented surface. Files from sculpting programs, scans and generators
often are not: parts that overlap without being joined, holes, inside-out shells. ``to_solid`` repairs what it can
exactly (weld, flip, close small holes, join overlapping shells) and, when that is not enough, rebuilds the surface from
the winding number on a fine grid. What it had to do is told in ``notes``."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from ..engine.foliage import isosurface
from ..engine.meshio import load_model, weld
from ..errors import PhidiasError

MISSING = ("Falta el componente que corta sólidos (manifold3d).",
           "Instálalo en el entorno de Phidias: pip install manifold3d")
MESH_TYPES = (".stl", ".3mf", ".obj", ".ply", ".glb", ".gltf", ".dae")


def kernel():
    """The boolean kernel, or an error that says what to install."""
    try:
        import manifold3d
    except ImportError as exc:
        raise PhidiasError("missing_dependency", *MISSING) from exc
    return manifold3d


def available() -> bool:
    try:
        kernel()
    except PhidiasError:
        return False
    return True


@dataclass
class Solid:
    body: Any                                   # manifold3d.Manifold
    palette: list[tuple[int, int, int]] = field(default_factory=list)
    colours: Optional[np.ndarray] = None        # palette index per input face
    notes: list[dict[str, Any]] = field(default_factory=list)
    shells: int = 1
    own: int = 0                                # what marks the faces of the original surface

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        b = np.asarray(self.body.bounding_box(), float)
        return b[:3], b[3:]

    @property
    def size(self) -> np.ndarray:
        lo, hi = self.bounds
        return hi - lo


def note(code: str, es: str, en: str, **data: Any) -> dict[str, Any]:
    return {"code": code, "es": es, "en": en, **data}


# reading -------------------------------------------------------------------------------------------------------------

def _read_stl(path: Path) -> tuple[np.ndarray, np.ndarray]:
    raw = path.read_bytes()
    if len(raw) >= 84:
        count = int(np.frombuffer(raw, "<u4", 1, 80)[0])
        if 84 + count * 50 <= len(raw) and not (raw[:5].lower() == b"solid" and b"facet" in raw[:400] and 84 + count * 50 != len(raw)):
            rec = np.frombuffer(raw, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")], count=count, offset=84)
            return rec["v"].reshape(-1, 3).astype(np.float64), np.arange(count * 3).reshape(-1, 3)
    points = [line.split()[1:4] for line in raw.decode("latin-1").splitlines() if line.lstrip().startswith("vertex")]
    P = np.asarray(points, np.float64).reshape(-1, 3)
    if not len(P):
        raise PhidiasError("invalid", "El STL no tiene triángulos.")
    return P, np.arange(len(P)).reshape(-1, 3)


_PLY = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2",
        "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4", "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}


def _read_ply(path: Path) -> tuple[np.ndarray, np.ndarray]:
    with open(path, "rb") as fh:
        if fh.readline().strip() != b"ply":
            raise PhidiasError("invalid", "El fichero no es un PLY.")
        kind, elements = "ascii", []
        for raw in iter(fh.readline, b""):
            words = raw.decode("ascii", "replace").split()
            if not words:
                continue
            if words[0] == "format":
                kind = words[1]
            elif words[0] == "element":
                elements.append([words[1], int(words[2]), []])
            elif words[0] == "property":
                elements[-1][2].append(words[1:])
            elif words[0] == "end_header":
                break
        P = F = None
        order = ">" if "big" in kind else "<"
        for name, count, props in elements:
            lists = any(p[0] == "list" for p in props)
            if kind == "ascii":
                rows = [fh.readline().split() for _ in range(count)]
                if name == "vertex":
                    at = [[p[-1] for p in props].index(k) for k in "xyz"]
                    P = np.array([[float(r[i]) for i in at] for r in rows], np.float64).reshape(-1, 3)
                elif name == "face":
                    F = [(int(r[1]), int(r[k]), int(r[k + 1])) for r in rows for k in range(2, int(r[0]))]
            elif not lists:
                rec = np.fromfile(fh, dtype=[(p[-1], order + _PLY[p[0]]) for p in props], count=count)
                if name == "vertex":
                    P = np.stack([rec[k] for k in "xyz"], 1).astype(np.float64)
            else:
                head = np.dtype(order + _PLY[props[0][1]])
                item = np.dtype(order + _PLY[props[0][2]])
                tail = sum(np.dtype(_PLY[p[0]]).itemsize for p in props[1:])
                tri = np.dtype([("k", head), ("v", item, 3), ("t", "u1", tail)]) if tail else np.dtype([("k", head), ("v", item, 3)])
                at = fh.tell()
                rec = np.fromfile(fh, dtype=tri, count=count)
                if len(rec) == count and (rec["k"] == 3).all():
                    F = rec["v"].astype(np.int64)
                    continue
                fh.seek(at)
                F = []
                for _ in range(count):
                    k = int(np.fromfile(fh, head, 1)[0])
                    v = np.fromfile(fh, item, k)
                    fh.seek(tail, 1)
                    F.extend((int(v[0]), int(v[i]), int(v[i + 1])) for i in range(1, k - 1))
    if P is None or F is None or not len(F):
        raise PhidiasError("invalid", "El PLY no tiene caras: es una nube de puntos.", "Conviértela antes en malla.")
    return P, np.asarray(F, np.int64).reshape(-1, 3)


def read(path: Path) -> dict[str, Any]:
    """``{P, F, colours, palette, mm}``: points in the file's units, triangles and, when it has them, a colour per face."""
    path = Path(path)
    kind = path.suffix.lower()
    if kind not in MESH_TYPES:
        raise PhidiasError("invalid", f"No sé abrir «{path.suffix or path.name}».", "Vale STL, 3MF, OBJ, PLY, GLB, glTF y DAE.")
    if kind == ".stl":
        P, F = _read_stl(path)
        return {"P": P, "F": F, "colours": None, "palette": [], "mm": 1.0}
    if kind == ".ply":
        P, F = _read_ply(path)
        return {"P": P, "F": F, "colours": None, "palette": [], "mm": 1.0}
    if kind == ".3mf":
        from .threemf_read import read_3mf
        data = read_3mf(path)
        rgb = [tuple(int(c[k:k + 2], 16) for k in (1, 3, 5)) for c in data["palette"]]
        labels = np.asarray(data["labels"], np.int64)
        used = len(rgb) > 1 and len(labels) and labels.max() < len(rgb) and len(np.unique(labels)) > 1
        return {"P": data["P"], "F": np.asarray(data["F"], np.int64), "mm": 1.0,
                "colours": labels if used else None, "palette": rgb if used else []}
    scene = load_model(path)
    colours, palette = None, []
    if len(scene.materials) > 1 and all(m.albedo is None for m in scene.materials):
        palette = [tuple(int(v) for v in m.color[:3]) for m in scene.materials]
        colours = np.asarray(scene.M, np.int64)
    return {"P": np.asarray(scene.P, np.float64), "F": np.asarray(scene.F, np.int64), "colours": colours, "palette": palette,
            "mm": 1000.0 if kind in (".glb", ".gltf") else 1.0}


# repairing -----------------------------------------------------------------------------------------------------------

def _clean(P: np.ndarray, F: np.ndarray, C: Optional[np.ndarray]):
    ext = float(np.ptp(P, axis=0).max()) if len(P) else 1.0
    P, inv = weld(P, max(ext, 1e-9) * 1e-6)
    F = inv.reshape(-1)[F]
    keep = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    F = F[keep]
    C = C[keep] if C is not None else None
    key = np.sort(F, axis=1)
    _, first, times = np.unique(key[:, 0] * len(P) * len(P) + key[:, 1] * len(P) + key[:, 2] if len(P) < 2_000_000 else
                                (key @ np.array([73856093, 19349663, 83492791])), return_index=True, return_counts=True)
    first = np.sort(first)
    if len(first) < len(F):                                  # the same triangle twice
        F, C = F[first], (C[first] if C is not None else None)
    return P, F, C


def _edges(F: np.ndarray, n: int):
    a, b = F.reshape(-1), np.roll(F, -1, axis=1).reshape(-1)
    return a, b, np.minimum(a, b) * n + np.maximum(a, b)


def _orient(P: np.ndarray, F: np.ndarray):
    """Neighbours agree on which side is out, and every shell encloses a positive volume unless it is a cavity."""
    n = len(P)
    a, b, key = _edges(F, n)
    order = np.argsort(key, kind="stable")
    same = np.flatnonzero(key[order][1:] == key[order][:-1])
    e0, e1 = order[same], order[same + 1]
    f0, f1 = e0 // 3, e1 // 3
    clash = a[e0] == a[e1]                                   # both walk the edge the same way: one is flipped
    if clash.any():
        # two-colouring by layers: parity of the number of clashes on the way from the first face of each shell
        m = len(F)
        g = coo_matrix((np.ones(2 * len(f0)), (np.r_[f0, f1], np.r_[f1, f0])), shape=(m, m)).tocsr()
        _, shell = connected_components(g, directed=False)
        parity = np.full(m, -1, np.int8)
        starts = np.unique(shell, return_index=True)[1]
        parity[starts] = 0
        front = starts
        src, dst, odd = np.r_[f0, f1], np.r_[f1, f0], np.r_[clash, clash]
        by = np.argsort(src, kind="stable")
        src, dst, odd = src[by], dst[by], odd[by]
        lo, hi = np.searchsorted(src, np.arange(m)), np.searchsorted(src, np.arange(m), "right")
        while len(front):
            counts = hi[front] - lo[front]
            idx = np.repeat(lo[front], counts) + (np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts))
            to, p = dst[idx], parity[src[idx]] ^ odd[idx].astype(np.int8)
            new = parity[to] < 0
            to, p = to[new], p[new]
            to, first = np.unique(to, return_index=True)
            parity[to] = p[first]
            front = to
        F = np.where((parity == 1)[:, None], F[:, ::-1], F)
    return F


def _shells(P: np.ndarray, F: np.ndarray) -> np.ndarray:
    g = coo_matrix((np.ones(2 * len(F), bool), (F[:, :2].reshape(-1), F[:, 1:].reshape(-1))), shape=(len(P), len(P)))
    return connected_components(g, directed=False)[1][F[:, 0]]


def _close_holes(P: np.ndarray, F: np.ndarray, C: Optional[np.ndarray], limit: int = 400):
    """Every open border that is a simple loop gets a patch, flat ones exactly and the rest as a fan from the middle."""
    m3 = kernel()
    n = len(P)
    a, b, key = _edges(F, n)
    uniq, inv, count = np.unique(key, return_inverse=True, return_counts=True)
    open_edge = count[inv] == 1
    if not open_edge.any():
        return P, F, C, 0
    if (count > 2).any():
        return P, F, C, -1
    after: dict[int, list[int]] = {}
    for s, t in zip(b[open_edge].tolist(), a[open_edge].tolist()):  # the patch walks the border the other way
        after.setdefault(s, []).append(t)
    loops = []
    while after:
        path = [next(iter(after))]
        place = {path[0]: 0}
        while path:                                          # a point the border passes twice closes a loop of its own
            here = path[-1]
            if here not in after:
                if len(path) == 1:
                    break
                return P, F, C, -1
            to = after[here].pop()
            if not after[here]:
                del after[here]
            if to in place:
                loop = path[place[to]:]
                loops.append(loop)
                for gone in loop[1:]:
                    del place[gone]
                path = path[:place[to] + 1]
            else:
                place[to] = len(path)
                path.append(to)
    loops = [loop for loop in loops if len(loop) > 2]
    if len(loops) > limit:
        return P, F, C, -1
    faces, points = [], [P]
    total = len(P)
    for loop in loops:
        Q = P[loop]
        c = Q.mean(0)
        area = 0.5 * np.cross(Q - c, np.roll(Q, -1, 0) - c).sum(0)
        size = np.linalg.norm(area)
        n0 = area / size if size > 0 else np.array([0, 0, 1.0])
        off = np.abs((Q - c) @ n0).max()
        u = np.linalg.svd(n0[None])[2][1]
        v = np.cross(n0, u)
        flat = np.stack([(Q - c) @ u, (Q - c) @ v], 1)
        if off < 0.05 * max(np.ptp(flat, axis=0).max(), 1e-9):
            tri = np.asarray(m3.triangulate([flat]))
            faces.append(np.asarray(loop)[tri])
        else:
            points.append(c[None])
            ring = np.asarray(loop)
            faces.append(np.stack([ring, np.roll(ring, -1), np.full(len(ring), total)], 1))
            total += 1
    extra = np.concatenate(faces)
    F = np.concatenate([F, extra])
    if C is not None:
        C = np.concatenate([C, np.full(len(extra), np.bincount(C).argmax())])
    return np.concatenate(points), F, C, len(loops)


def winding_grid(P: np.ndarray, F: np.ndarray, voxel: float, pad: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """Which cells of a grid are inside, by the vote of the winding number counted along the three axes: a hole in the
    surface spoils one of them, seldom two. Returns the cells and the corner of the grid."""
    lo = P.min(0) - pad * voxel
    shape = np.ceil((P.max(0) - lo) / voxel).astype(int) + pad + 1
    votes = np.zeros(shape, np.uint8)
    T = P[F]
    for axis in range(3):
        i, j = (axis + 1) % 3, (axis + 2) % 3
        X = (T[:, :, i] - lo[i]) / voxel - 0.5 + 1.3e-4
        Y = (T[:, :, j] - lo[j]) / voxel - 0.5 + 2.7e-4
        Z = (T[:, :, axis] - lo[axis]) / voxel - 0.5
        det = (X[:, 1] - X[:, 0]) * (Y[:, 2] - Y[:, 0]) - (X[:, 2] - X[:, 0]) * (Y[:, 1] - Y[:, 0])
        x0, x1 = np.ceil(X.min(1)).astype(int), np.floor(X.max(1)).astype(int)
        y0, y1 = np.ceil(Y.min(1)).astype(int), np.floor(Y.max(1)).astype(int)
        w, h = x1 - x0 + 1, y1 - y0 + 1
        good = np.flatnonzero((np.abs(det) > 1e-12) & (w > 0) & (h > 0))
        step = np.zeros((shape[i], shape[j], shape[axis] + 1), np.int16)
        cells = (w * h)[good]
        cut = np.searchsorted(np.cumsum(cells), np.arange(4_000_000, cells.sum() + 4_000_000, 4_000_000))
        for part in np.split(good, np.unique(np.minimum(cut + 1, len(good)))):
            if not len(part):
                continue
            c = (w * h)[part]
            t = np.repeat(part, c)
            k = np.arange(c.sum()) - np.repeat(np.cumsum(c) - c, c)
            gx, gy = x0[t] + k % w[t], y0[t] + k // w[t]
            dx, dy = gx - X[t, 0], gy - Y[t, 0]
            u = (dx * (Y[t, 2] - Y[t, 0]) - dy * (X[t, 2] - X[t, 0])) / det[t]
            v = (dy * (X[t, 1] - X[t, 0]) - dx * (Y[t, 1] - Y[t, 0])) / det[t]
            hit = (u >= 0) & (v >= 0) & (u + v <= 1)
            t, gx, gy, u, v = t[hit], gx[hit], gy[hit], u[hit], v[hit]
            z = np.ceil(Z[t, 0] + u * (Z[t, 1] - Z[t, 0]) + v * (Z[t, 2] - Z[t, 0])).astype(int)
            np.add.at(step, (gx, gy, np.clip(z, 0, shape[axis])), np.where(det[t] > 0, -1, 1).astype(np.int16))
        inside = np.cumsum(step[:, :, :-1], axis=2, dtype=np.int16) != 0
        inside[:, :, -1] = False
        votes += np.moveaxis(inside, (0, 1, 2), (i, j, axis)).astype(np.uint8)
    return votes >= 2, lo


def _rebuild(P: np.ndarray, F: np.ndarray, cells: int = 420):
    size = np.ptp(P, axis=0)
    voxel = max(float(size.max()) / cells, (float(np.prod(size + 1e-6)) / 60e6) ** (1 / 3))
    grid, lo = winding_grid(P, F, voxel)
    lab, count = ndimage.label(grid)
    if count > 1:                                            # dust from crossings that did not agree
        sizes = np.bincount(lab.ravel())
        grid &= ~np.isin(lab, np.flatnonzero(sizes < max(30, 2e-5 * sizes[1:].sum())))
    field_ = ndimage.gaussian_filter(grid.astype(np.float32), 0.8)
    Q, T = isosurface(field_, 0.5)
    return (Q + 0.5) * voxel + lo, T, voxel


def to_solid(P: np.ndarray, F: np.ndarray, colours: Optional[np.ndarray] = None, palette: Optional[list] = None) -> Solid:
    m3 = kernel()
    notes: list[dict[str, Any]] = []
    P, F, C = _clean(np.asarray(P, np.float64), np.asarray(F, np.int64), colours)
    if len(F) < 4:
        raise PhidiasError("invalid", "El modelo no tiene malla que cortar.")

    own = m3.Manifold.reserve_ids(1)

    def make(P, F, C):
        mesh = m3.Mesh(vert_properties=P.astype(np.float32), tri_verts=F.astype(np.uint32),
                       run_index=np.array([0, 3 * len(F)], np.uint32), run_original_id=np.array([own], np.uint32),
                       face_id=(C if C is not None else np.zeros(len(F), np.int64)).astype(np.uint32))
        body = m3.Manifold(mesh)
        return body if body.status() == m3.Error.NoError and not body.is_empty() else None

    F = _orient(P, F)
    P, F, C, holes = _close_holes(P, F, C)
    if holes > 0:
        notes.append(note("holes", f"Tenía {holes} agujeros y se han tapado." if holes > 1 else "Tenía un agujero y se ha tapado.",
                          f"It had {holes} holes, now closed." if holes > 1 else "It had a hole, now closed.", n=holes))
    body = make(P, F, C) if holes >= 0 else None
    shells = 1
    if body is not None:
        lab = _shells(P, F)
        shells = int(lab.max()) + 1
        T = P[F] - P.mean(0)
        volume = np.bincount(lab, weights=np.einsum("ij,ij->i", T[:, 0], np.cross(T[:, 1], T[:, 2])) / 6.0)
        if (volume < 0).any():
            boxes = [(P[F[lab == k]].reshape(-1, 3).min(0), P[F[lab == k]].reshape(-1, 3).max(0)) for k in range(shells)] if shells <= 400 else []
            flip = []
            for k in np.flatnonzero(volume < 0):
                held = any(volume[o] > -volume[k] and (boxes[o][0] <= boxes[k][0]).all() and (boxes[o][1] >= boxes[k][1]).all()
                           for o in range(len(boxes)) if o != k)
                if not held:
                    flip.append(k)
            if flip:
                turn = np.isin(lab, flip)
                F = np.where(turn[:, None], F[:, ::-1], F)
                body = make(P, F, C)
        if shells > 1 and body is not None:
            parts = body.decompose()
            shells = len(parts)
            if shells > 1:
                body = m3.Manifold.batch_boolean(parts, m3.OpType.Add)
                left = len(body.decompose())
                if left < shells:
                    notes.append(note("joined", f"Eran {shells} volúmenes que se cruzaban; ahora son {left}." if left > 1 else f"Eran {shells} volúmenes que se cruzaban; ahora es uno.",
                                      f"It was {shells} overlapping volumes, now {left}.", n=shells, left=left))
    if body is None or body.is_empty() or body.volume() <= 0:
        Q, T, voxel = _rebuild(P, F)
        body = make(Q, T, None)
        if body is None:
            raise PhidiasError("invalid", "No he podido convertir la malla en un sólido cerrado.", "Ciérrala antes con «Cerrar malla».")
        notes.append(note("rebuilt", f"La malla estaba abierta o se cruzaba consigo misma: se ha rehecho con detalle de {voxel:.2f} mm.",
                          f"The mesh was open or crossed itself: rebuilt with {voxel:.2f} mm detail.", detail_mm=round(voxel, 3)))
        if C is not None:                                    # colours go to the nearest original face
            from scipy.spatial import cKDTree
            near = cKDTree(P[F].mean(1)).query(Q[T].mean(1), workers=-1)[1]
            C = C[near]
            body = make(Q, T, C)
        else:
            C = None
        shells = len(body.decompose())
    return Solid(body, [tuple(c) for c in palette or []] if C is not None else [], C, notes, shells, own)


# reading solids back -------------------------------------------------------------------------------------------------

def unpack(body, own: Optional[int] = None) -> dict[str, np.ndarray]:
    """``{P, F, colour, cut}``: the triangles of a solid, the colour each one had, and which ones a cut made (those that do
    not come from ``own``, the mark of the original model)."""
    mesh = body.to_mesh()
    F = np.asarray(mesh.tri_verts, np.int64)
    P = np.asarray(mesh.vert_properties, np.float64)[:, :3]
    runs = np.asarray(mesh.run_index, np.int64) // 3
    ids = np.repeat(np.asarray(mesh.run_original_id, np.int64), np.diff(runs)) if len(runs) > 1 else np.zeros(len(F), np.int64)
    colour = np.asarray(mesh.face_id, np.int64)
    if len(colour) != len(F):                                # solids made here, such as a pin, carry none
        colour = np.zeros(len(F), np.int64)
    cut = ids != own if own is not None else np.zeros(len(F), bool)
    if len(mesh.merge_from_vert):                            # vertices split for their properties are one point again
        to = np.arange(len(P))
        to[np.asarray(mesh.merge_from_vert)] = np.asarray(mesh.merge_to_vert)
        F = to[F]
        used, inv = np.unique(F, return_inverse=True)
        P, F = P[used], inv.reshape(-1, 3)
    P, F, kept = _without_specks(P, F)
    return {"P": P, "F": F, "colour": colour[kept], "cut": cut[kept]}


def _without_specks(P: np.ndarray, F: np.ndarray, near: float = 1e-5) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The mesh without its edges of no length: manifold3d 3 leaves some where two colours meet a cut. Which triangles stay, too.
    An edge goes only when the skin stays closed without it."""
    every, same = np.arange(len(F)), np.arange(len(P))
    for _ in range(4):
        E = np.unique(np.sort(F[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1), axis=0)
        short = E[np.linalg.norm(P[E[:, 0]] - P[E[:, 1]], axis=1) < near]
        if not len(short):
            break
        taken, to = set(), np.arange(len(P))
        for a, b in short.tolist():                          # one edge of each knot at a time
            if a not in taken and b not in taken:
                to[b] = a
                taken.update((a, b))
        G = to[F]
        stay = (G[:, 0] != G[:, 1]) & (G[:, 1] != G[:, 2]) & (G[:, 2] != G[:, 0])
        G = G[stay]
        _, n = np.unique(np.sort(G[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1), axis=0, return_counts=True)
        if np.any(n != 2):
            break
        F, every = G, every[stay]
    used, inv = np.unique(F, return_inverse=True)
    return (P[used], inv.reshape(-1, 3), every) if len(used) != len(same) else (P, F, every)


def light(body, triangles: int):
    """A copy with at most about ``triangles`` triangles that is still a closed solid."""
    if body.num_tri() <= triangles:
        return body
    b = np.asarray(body.bounding_box(), float)
    tol = float(np.ptp(b.reshape(2, 3), axis=0).max()) / (3500 if body.num_tri() > 6 * triangles else 12000)
    out = body
    for _ in range(12):
        out = out.simplify(tol)
        many = out.num_tri() / triangles
        if many <= 1:
            break
        tol *= 3.0 if many > 6 else 2.0 if many > 2 else 1.4
    return out
