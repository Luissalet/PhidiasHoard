"""What leaves the studio: STL, 3MF and GLB in real size, with the scan's colours where the format has them, and a small
buffer for the viewer. Every file says the unit it is in."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

from ..hoard_link.atomic import replace_with_retry
from ..engine import export, three_mf
from . import geom

FORMATS = ("glb", "stl", "3mf", "ply")


def viewer(P, F, C=None, D=None) -> bytes:
    """``uint32 points, triangles, flags`` then ``float32 xyz``, ``uint32 indices`` and, by flag, ``uint8 rgb0`` (1) and
    ``float32`` per point (2)."""
    flags = (1 if C is not None else 0) | (2 if D is not None else 0)
    parts = [np.array([len(P), len(F), flags], "<u4").tobytes(), P.astype("<f4").tobytes(), F.astype("<u4").tobytes()]
    if C is not None:
        parts.append(np.concatenate([C, np.full((len(C), 1), 255, np.uint8)], 1).tobytes())
    if D is not None:
        parts.append(D.astype("<f4").tobytes())
    return b"".join(parts)


def write_glb(path: Path, P, F, C=None, name: str = "scan", extras: dict | None = None) -> None:
    """Metres and Y up, as glTF asks; colours per point, linear."""
    Q = (P[:, [0, 2, 1]] * [1, 1, -1] / 1000).astype("<f4")
    N = geom.vertex_normals(P, F)[:, [0, 2, 1]] * [1, 1, -1]
    blobs = [(F.astype("<u4").tobytes(), 34963, 5125, "SCALAR", F.size, {}),
             (Q.tobytes(), 34962, 5126, "VEC3", len(Q), {"min": Q.min(0).tolist(), "max": Q.max(0).tolist()}),
             (N.astype("<f4").tobytes(), 34962, 5126, "VEC3", len(Q), {})]
    attributes = {"POSITION": 1, "NORMAL": 2}
    if C is not None:
        c = C.astype(float) / 255
        c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        rgba = np.concatenate([np.round(c * 65535), np.full((len(C), 1), 65535)], 1).astype("<u2")
        blobs.append((rgba.tobytes(), 34962, 5123, "VEC4", len(C), {"normalized": True}))
        attributes["COLOR_0"] = 3
    views, accessors, body = [], [], b""
    for data, target, kind, shape, count, more in blobs:
        views.append({"buffer": 0, "byteOffset": len(body), "byteLength": len(data), "target": target})
        accessors.append({"bufferView": len(views) - 1, "componentType": kind, "count": int(count), "type": shape, **more})
        body += data + b"\0" * (-len(data) % 4)
    doc = {"asset": {"version": "2.0", "generator": "Phidias", "extras": extras or {}}, "scene": 0, "scenes": [{"nodes": [0]}],
           "nodes": [{"mesh": 0, "name": name}],
           "meshes": [{"name": name, "primitives": [{"attributes": attributes, "indices": 0, "material": 0}]}],
           "materials": [{"name": name, "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1] if C is not None else [0.7, 0.63, 0.53, 1], "metallicFactor": 0, "roughnessFactor": 0.85}}],
           "buffers": [{"byteLength": len(body)}], "bufferViews": views, "accessors": accessors}
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
    text += b" " * (-len(text) % 4)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(text) + 8 + len(body)))
        fh.write(struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(body), b"BIN\0") + body)


def write_ply(path: Path, P, F, C=None) -> None:
    fields = [("p", "<f4", 3)] + ([("c", "u1", 3)] if C is not None else [])
    v = np.zeros(len(P), fields)
    v["p"] = P
    colour = ""
    if C is not None:
        v["c"] = C
        colour = "property uchar red\nproperty uchar green\nproperty uchar blue\n"
    f = np.zeros(len(F), [("n", "u1"), ("v", "<i4", 3)])
    f["n"], f["v"] = 3, F
    with open(path, "wb") as fh:
        fh.write((f"ply\nformat binary_little_endian 1.0\ncomment units mm, Z up\nelement vertex {len(P)}\nproperty float x\nproperty float y\nproperty float z\n"
                  f"{colour}element face {len(F)}\nproperty list uchar int vertex_indices\nend_header\n").encode())
        fh.write(v.tobytes() + f.tobytes())


def write(path: Path, kind: str, P, F, C, name: str, extras: dict) -> Path:
    """Files appear whole: they are written aside and then take their name."""
    temp = path.with_name(path.name + ".part")
    if kind == "glb":
        write_glb(temp, P, F, C, name, extras)
    elif kind == "stl":
        export.write_stl(temp, P, F, name)
    elif kind == "ply":
        write_ply(temp, P, F, C)
    elif kind == "3mf":
        three_mf.write(temp, [(name, P, F, None)], [(name, (205, 197, 182))])
    else:
        raise ValueError(f"unknown format: {kind}")
    replace_with_retry(temp, path)
    return path
