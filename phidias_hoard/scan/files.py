"""Reading what scanners, phones and depth cameras write, with its colours, into millimetres and Z up."""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ..engine import meshio
from . import geom

READS = (".ply", ".obj", ".glb", ".gltf", ".stl", ".3mf", ".xyz", ".pts", ".txt", ".zip")
UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}
UPS = ("+X", "-X", "+Y", "-Y", "+Z", "-Z")


@dataclass
class Raw:
    P: np.ndarray                                            # as written in the file
    F: np.ndarray | None = None                              # None: a cloud of points
    N: np.ndarray | None = None
    C: np.ndarray | None = None                              # one colour per point, 0-255
    unit: str = ""                                           # what the file itself says; empty when it does not
    up: str = ""
    picture: Any = None                                      # (scene, M) of textured models: colours come from the pictures
    notes: dict[str, Any] = field(default_factory=dict)


# ----------------------------------------------------------------------------------------------------------------- PLY
_PLY = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2",
        "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4", "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}


def read_ply(path: Path) -> Raw:
    data = Path(path).read_bytes()
    end = data.find(b"end_header")
    if not data.startswith(b"ply") or end < 0:
        raise ValueError("not a PLY file")
    header = data[:end].decode("latin1").splitlines()
    body = data.index(b"\n", end) + 1
    kind, elements, comments = "ascii", [], []
    for line in header[1:]:
        w = line.split()
        if not w:
            continue
        if w[0] == "format":
            kind = w[1]
        elif w[0] in ("comment", "obj_info"):
            comments.append(line)
        elif w[0] == "element":
            elements.append((w[1], int(w[2]), []))
        elif w[0] == "property":
            elements[-1][2].append((w[-1], _PLY[w[-2]], _PLY[w[2]] if w[1] == "list" else None))
    found: dict[str, dict[str, np.ndarray]] = {}
    if kind == "ascii":
        rows = data[body:].split(b"\n")
        at = 0
        for name, count, props in elements:
            block = rows[at:at + count]
            at += count
            if any(p[2] for p in props):
                lists = _ascii_lists(block, props)
                found[name] = lists
            elif count:
                table = np.array([r.split()[:len(props)] for r in block], np.float64)
                found[name] = {p[0]: table[:, k] for k, p in enumerate(props)}
    else:
        order = "<" if "little" in kind else ">"
        at = body
        for name, count, props in elements:
            if not count:
                continue
            if not any(p[2] for p in props):
                dtype = np.dtype([(p[0] + f"#{k}", order + p[1]) for k, p in enumerate(props)])
                table = np.frombuffer(data, dtype, count, at)
                at += dtype.itemsize * count
                found[name] = {p[0]: table[p[0] + f"#{k}"] for k, p in enumerate(props)}
            else:
                found[name], at = _binary_lists(data, at, count, props, order)
    v = found.get("vertex") or {}
    if not {"x", "y", "z"} <= v.keys():
        raise ValueError("the PLY has no points")
    P = np.stack([v["x"], v["y"], v["z"]], 1).astype(np.float64)
    raw = Raw(P)
    for names in (("red", "green", "blue"), ("r", "g", "b"), ("diffuse_red", "diffuse_green", "diffuse_blue")):
        if set(names) <= v.keys():
            c = np.stack([v[n] for n in names], 1).astype(np.float64)
            if v[names[0]].dtype.kind == "f" and c.max(initial=0) <= 1.0:
                c = c * 255
            raw.C = np.clip(np.round(c), 0, 255).astype(np.uint8)
            break
    if {"nx", "ny", "nz"} <= v.keys():
        n = np.stack([v["nx"], v["ny"], v["nz"]], 1).astype(np.float64)
        if (np.linalg.norm(n, axis=1) > 0.5).mean() > 0.95:
            raw.N = n
    faces = found.get("face") or {}
    F = faces.get("vertex_indices", faces.get("vertex_index"))
    if F is not None and len(F):
        raw.F = F
    text = " ".join(comments).lower()
    for unit, words in (("m", ("metres", "meters", "unit m", "units m")), ("mm", ("millimet", "unit mm", "units mm"))):
        if any(w in text for w in words) and not (unit == "m" and "millimet" in text):
            raw.unit = unit
    return raw


def _fan(polygons) -> np.ndarray:
    return np.asarray([(p[0], p[k], p[k + 1]) for p in polygons for k in range(1, len(p) - 1)], np.int64).reshape(-1, 3)


def _ascii_lists(block, props):
    where = next((k for k, p in enumerate(props) if p[2]), 0)
    if where == 0 and block:
        first = int(block[0].split(None, 1)[0])
        try:
            table = np.array([r.split()[:first + 1] for r in block], np.int64)
            if (table[:, 0] == first).all():
                return {props[0][0]: table[:, 1:] if first == 3 else _fan(table[:, 1:])}
        except ValueError:
            pass
    polygons = []
    for r in block:
        w = r.split()
        k = 0
        for name, _, count in props:
            if not count:
                k += 1
                continue
            n = int(w[k])
            if name in ("vertex_indices", "vertex_index"):
                polygons.append([int(x) for x in w[k + 1:k + 1 + n]])
            k += 1 + n
    return {"vertex_indices": _fan(polygons)}


def _binary_lists(data, at, count, props, order):
    # nearly every file repeats one shape of row: read it as a table and check that the counts agree
    fields, pos = [], at
    for k, (name, value, size) in enumerate(props):
        if size:
            n = int(np.frombuffer(data, order + size, 1, pos)[0])
            fields += [(f"n{k}", order + size), (f"v{k}", order + value, (n,))]
            pos += np.dtype(size).itemsize + n * np.dtype(value).itemsize
        else:
            fields.append((f"v{k}", order + value))
            pos += np.dtype(value).itemsize
    dtype = np.dtype(fields)
    if at + dtype.itemsize * count <= len(data):
        table = np.frombuffer(data, dtype, count, at)
        if all((table[f"n{k}"] == table[f"n{k}"][0]).all() for k, p in enumerate(props) if p[2]):
            for k, p in enumerate(props):
                if p[0] in ("vertex_indices", "vertex_index"):
                    v = table[f"v{k}"].astype(np.int64)
                    return {"vertex_indices": v if v.shape[1] == 3 else _fan(v)}, at + dtype.itemsize * count
            return {}, at + dtype.itemsize * count
    polygons, pos = [], at
    for _ in range(count):
        for name, value, size in props:
            if not size:
                pos += np.dtype(value).itemsize
                continue
            n = int(np.frombuffer(data, order + size, 1, pos)[0])
            pos += np.dtype(size).itemsize
            if name in ("vertex_indices", "vertex_index"):
                polygons.append(np.frombuffer(data, order + value, n, pos))
            pos += n * np.dtype(value).itemsize
    return {"vertex_indices": _fan(polygons)}, pos


# ------------------------------------------------------------------------------------------------------ other formats
def _tables(path: Path) -> np.ndarray:
    rows = []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            w = line.replace(",", " ").replace(";", " ").split()
            try:
                values = [float(x) for x in w]
            except ValueError:
                continue
            if len(values) >= 3:
                rows.append(values)
    if not rows:
        raise ValueError("the file has no points")
    width = max(set(map(len, rows)), key=[len(r) for r in rows].count)
    return np.array([r for r in rows if len(r) == width])


def read_points(path: Path) -> Raw:
    t = _tables(path)
    raw = Raw(t[:, :3])
    if t.shape[1] >= 6:
        tail = t[:, 3:]
        if tail.shape[1] in (4, 7) and tail[:, 0].max() > 255:
            tail = tail[:, 1:]                               # .pts: an intensity before the colour
        a = tail[:, :3]
        if a.min() >= 0 and a.max() > 1.5:
            raw.C = np.clip(a, 0, 255).astype(np.uint8)
        elif np.allclose(np.linalg.norm(a, axis=1).mean(), 1, atol=0.05):
            raw.N = a
    return raw


def read_stl(path: Path) -> Raw:
    data = Path(path).read_bytes()
    count = int(np.frombuffer(data, "<u4", 1, 80)[0]) if len(data) >= 84 else -1
    if len(data) == 84 + 50 * count:
        rec = np.frombuffer(data, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count, 84)
        P = rec["v"].reshape(-1, 3).astype(np.float64)
    else:
        P = np.array([line.split()[1:4] for line in data.decode("latin1").splitlines() if line.strip().startswith("vertex")], np.float64)
    if not len(P):
        raise ValueError("the STL has no triangles")
    return Raw(P, np.arange(len(P)).reshape(-1, 3), unit="mm", up="+Z")


def read_3mf(path: Path) -> Raw:
    import re
    points, faces, at, unit = [], [], 0, "mm"
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not name.lower().endswith(".model"):
                continue
            text = z.read(name).decode("utf-8", "replace")
            for block in re.findall(r"<(?:\w+:)?mesh\b.*?</(?:\w+:)?mesh>", text, re.S):
                v = [[float(re.search(rf'\b{a}="([^"]+)"', t)[1]) for a in "xyz"] for t in re.findall(r"<(?:\w+:)?vertex\b[^>]*>", block)]
                t = [[int(re.search(rf'\b{a}="(\d+)"', s)[1]) for a in ("v1", "v2", "v3")] for s in re.findall(r"<(?:\w+:)?triangle\b[^>]*>", block)]
                points += v
                faces += [[a + at, b + at, c + at] for a, b, c in t]
                at = len(points)
            said = re.search(r'\bunit="(\w+)"', text)
            unit = {"centimeter": "cm", "meter": "m", "inch": "in"}.get(said[1], "mm") if said else unit
    if not faces:
        raise ValueError("the 3MF has no triangles")
    return Raw(np.array(points, float), np.array(faces), unit=unit, up="+Z")


def _obj_colours(path: Path):
    """Points with their own colour (``v x y z r g b``), as many phone apps write; None when there are none."""
    with open(path, "rb") as fh:
        for line in fh:
            if line.startswith(b"v "):
                if len(line.split()) < 7:
                    return None
                break
        else:
            return None
    v, f = [], []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                v.append([float(x) for x in line.split()[1:7]])
            elif line.startswith("f "):
                i = [int(w.split("/")[0]) for w in line.split()[1:]]
                i = [k - 1 if k > 0 else len(v) + k for k in i]
                f += [(i[0], i[k], i[k + 1]) for k in range(1, len(i) - 1)]
    v = np.array(v)
    c = v[:, 3:] * (255 if v[:, 3:].max(initial=0) <= 1 else 1)
    return Raw(v[:, :3], np.array(f, np.int64).reshape(-1, 3) if f else None, C=np.clip(np.round(c), 0, 255).astype(np.uint8), up="+Y")


def _from_scene(scene, unit: str) -> Raw:
    P = scene.P[:, [0, 2, 1]] * [1, 1, -1]                  # the readers turn Y up into Z up: undo it, this module decides
    has = any(m.albedo is not None for m in scene.materials) or len({tuple(m.color) for m in scene.materials}) > 1
    return Raw(P, scene.F.astype(np.int64), unit=unit, up="+Y", picture=scene if has else None)


def read_gltf(path: Path) -> Raw:
    g = meshio._Gltf(Path(path))
    doc, pos, faces, cols, at = g.doc, [], [], [], 0

    def walk(i, parent, depth=0):
        nonlocal at
        node = doc["nodes"][i]
        m = parent @ g.node_matrix(node)
        for prim in doc["meshes"][node["mesh"]].get("primitives", []) if "mesh" in node else []:
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs or prim.get("mode", 4) not in (0, 4):
                continue
            v = g.accessor(attrs["POSITION"])[:, :3] @ m[:3, :3].T + m[:3, 3]
            if prim.get("mode", 4) == 4:
                idx = g.accessor(prim["indices"]).reshape(-1) if "indices" in prim else np.arange(len(v))
                f = idx[:len(idx) // 3 * 3].reshape(-1, 3).astype(np.int64)
                faces.append((f[:, ::-1] if np.linalg.det(m[:3, :3]) < 0 else f) + at)
            pos.append(v)
            c = g.accessor(attrs["COLOR_0"])[:, :3].astype(float) if "COLOR_0" in attrs else None
            if c is not None and doc["accessors"][attrs["COLOR_0"]].get("componentType") != 5126 and c.max(initial=0) > 1:
                c = c / c.max()
            cols.append(c)
            at += len(v)
        for child in node.get("children", []) if depth < 64 else []:
            walk(child, m, depth + 1)

    scenes = doc.get("scenes") or [{"nodes": list(range(len(doc.get("nodes", []))))}]
    for root in scenes[min(doc.get("scene", 0), len(scenes) - 1)].get("nodes", []):
        walk(root, np.eye(4))
    if not pos:
        raise ValueError("the file has no surface")
    if all(c is not None for c in cols):                    # colours in the points: glTF keeps them linear
        c = np.clip(np.concatenate(cols), 0, 1)
        c = np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)
        return Raw(np.concatenate(pos), np.concatenate(faces) if faces else None, C=np.round(c * 255).astype(np.uint8), unit="m", up="+Y")
    if not faces:
        return Raw(np.concatenate(pos), None, unit="m", up="+Y")
    return _from_scene(meshio.load_gltf(Path(path)), "m")


def read(path: Path) -> Raw:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".ply":
        return read_ply(path)
    if ext == ".stl":
        return read_stl(path)
    if ext == ".3mf":
        return read_3mf(path)
    if ext in (".xyz", ".pts", ".txt"):
        return read_points(path)
    if ext in (".glb", ".gltf"):
        return read_gltf(path)
    if ext == ".obj":
        return _obj_colours(path) or _from_scene(meshio.load_obj(path), "")
    raise ValueError(f"unknown format: {ext}")


# ------------------------------------------------------------------------------------------------------------- frames
def basis(up: str) -> np.ndarray:
    """Rotation that takes the file's up direction to +Z."""
    n = np.zeros(3)
    n["XYZ".index(up[1])] = 1 if up[0] == "+" else -1
    if up == "+Z":
        return np.eye(3)
    if up == "-Z":
        return np.diag([1.0, -1.0, -1.0])
    if up == "+Y":
        return np.array([[1.0, 0, 0], [0, 0, -1], [0, 1, 0]])
    if up == "-Y":
        return np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])
    return np.array([[0, 0, -1.0], [0, 1, 0], [1, 0, 0]]) if up == "+X" else np.array([[0, 0, 1.0], [0, 1, 0], [-1, 0, 0]])


def guess(raw: Raw) -> tuple[str, str]:
    """Unit and up axis when the file does not say: nobody scans an object of three metres or of three millimetres."""
    size = geom.diagonal(raw.P)
    return raw.unit or ("m" if size < 6 else "mm"), raw.up or "+Y"


def colour_points(raw: Raw, P: np.ndarray, F: np.ndarray | None, most: int = 900_000):
    """The colour of the object as points on its surface: whatever the mesh becomes later is painted from them."""
    if F is None:
        return (P, raw.C) if raw.C is not None else (None, None)
    if raw.picture is not None:
        scene = raw.picture
        Q, face, w = geom.sample(P, F, int(np.clip(6 * len(F), 300_000, most)))
        uv = np.einsum("ij,ijk->ik", w, scene.UV[face].astype(float))
        out = np.zeros((len(Q), 3), np.uint8)
        for i, mat in enumerate(scene.materials):
            rows = np.flatnonzero(scene.M[face] == i)
            if not len(rows):
                continue
            if mat.albedo is None:
                out[rows] = mat.color
                continue
            h, wide = mat.albedo.shape[:2]
            x = np.floor((uv[rows, 0] % 1.0) * wide).astype(int) % wide
            y = np.floor(((1 - uv[rows, 1]) % 1.0) * h).astype(int) % h
            out[rows] = mat.albedo[y, x, :3]
        return Q, out
    if raw.C is not None:
        if len(P) > 120_000:
            return P, raw.C
        Q, face, w = geom.sample(P, F, 300_000)
        return np.concatenate([P, Q]), np.concatenate([raw.C, np.round(np.einsum("ij,ijk->ik", w, raw.C[F[face]].astype(float))).astype(np.uint8)])
    return None, None
