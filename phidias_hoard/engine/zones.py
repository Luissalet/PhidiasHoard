"""Zones: a part of the surface chosen by where it is and not by its material, with its own sculpted detail (or none, to
keep it smooth). They make any printable part sculptable, whether it has textures or not, and leave alone the faces that
have to fit.

A zone is kept as the picks that made it, never as a list of triangles::

    {"id": "z1", "name": "Mango", "picks": [{"mode": "surface", "face": 120, "angle": 30}, {"mode": "plane", "face": 7, "op": "remove"}],
     "detail": {"pattern": "planks", "size_mm": 4, "depth_mm": 0.6, "way": "in", "fade_mm": 1}}
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Optional

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from . import patterns, wrap
from .meshio import Material, Scene
from .refine import edge_ids

MODES = ("surface", "plane", "body", "facing", "side", "all")
SIDES = {"top": (0, 0, 1), "bottom": (0, 0, -1), "front": (0, -1, 0), "back": (0, 1, 0), "left": (-1, 0, 0), "right": (1, 0, 0)}
WAYS = ("both", "in", "out")
COLORS = ((214, 150, 84), (110, 150, 190), (150, 170, 100), (190, 120, 150), (130, 120, 180), (100, 170, 160))


def clean_detail(value: Any) -> Optional[dict]:
    """The detail of a zone with every number inside its limits, or None for a smooth zone."""
    if not isinstance(value, dict) or not value:
        return None
    name = str(value.get("pattern") or "")
    if name != "image" and name not in patterns.PATTERNS:
        raise ValueError(f"pattern must be one of {', '.join(patterns.PATTERNS)} or image")
    if name == "image" and not value.get("image"):
        raise ValueError("a detail made from a picture needs its image")
    way = str(value.get("way") or "both")
    if way not in WAYS:
        raise ValueError("way must be both, in or out")

    def number(key: str, default: float, low: float, high: float) -> float:
        given = value.get(key)
        return round(float(np.clip(float(default if given is None else given), low, high)), 3)

    out = {"pattern": name, "size_mm": number("size_mm", 30.0 if name == "image" else 3.0, 0.3, 2000.0), "depth_mm": number("depth_mm", 0.5, 0.0, 10.0),
           "way": way, "fade_mm": number("fade_mm", 0.8, 0.0, 30.0), "turn": number("turn", 0.0, -360.0, 360.0)}
    if name == "image":
        out["image"] = str(value["image"])
        out["shift"] = [round(float(v), 3) for v in (value.get("shift") or (0, 0))][:2]
        out["invert"] = bool(value.get("invert", False))
    return out


def clean_pick(value: Any) -> dict:
    if not isinstance(value, dict):
        raise ValueError("a pick is {mode, at or face, angle}")
    mode = str(value.get("mode") or "surface")
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    out: dict[str, Any] = {"mode": mode}
    if mode == "side":
        if value.get("side") not in (*SIDES, "sides"):
            raise ValueError(f"side must be one of {', '.join(SIDES)} or sides")
        out["side"] = value["side"]
    elif mode != "all":
        if value.get("face") is not None:
            out["face"] = int(value["face"])
        elif isinstance(value.get("at"), (list, tuple)) and len(value["at"]) == 3:
            out["at"] = [round(float(v), 3) for v in value["at"]]
            if value.get("direction"):
                out["direction"] = [round(float(v), 4) for v in value["direction"]]
        else:
            raise ValueError(f"mode {mode} needs at [x, y, z] in millimetres or face")
    if mode in ("surface", "facing", "side"):
        out["angle"] = round(float(np.clip(float(value.get("angle") or (45 if mode == "side" else 30)), 1, 179)), 1)
    if value.get("op") == "remove":
        out["op"] = "remove"
    return out


def face_normals(scene: Scene) -> np.ndarray:
    a, b, c = scene.P[scene.F[:, 0]], scene.P[scene.F[:, 1]], scene.P[scene.F[:, 2]]
    n = np.cross(b - a, c - a)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)


def nearest_face(points: np.ndarray, faces: np.ndarray, at, direction=None, normals: Optional[np.ndarray] = None) -> int:
    """The triangle closest to a point; with ``direction`` only those that look that way count, when there are any."""
    p = np.asarray(at, float)
    a, b, c = points[faces[:, 0]], points[faces[:, 1]], points[faces[:, 2]]
    ab, ac, ap = b - a, c - a, p - a
    n = np.cross(ab, ac)
    nn = np.maximum((n * n).sum(1), 1e-30)
    v = (np.cross(ap, ac) * n).sum(1) / nn
    w = (np.cross(ab, ap) * n).sum(1) / nn
    inside = (v >= 0) & (w >= 0) & (v + w <= 1)
    plane = np.abs((ap * n).sum(1)) / np.sqrt(nn)

    def to_edge(q, d):
        t = np.clip(((p - q) * d).sum(1) / np.maximum((d * d).sum(1), 1e-30), 0, 1)
        return np.linalg.norm(p - (q + d * t[:, None]), axis=1)

    distance = np.where(inside, plane, np.minimum.reduce([to_edge(a, ab), to_edge(a, ac), to_edge(b, c - b)]))
    if direction is not None and normals is not None:
        looks = normals @ (np.asarray(direction, float) / max(float(np.linalg.norm(direction)), 1e-12)) > 0.3
        if looks.any():
            distance = np.where(looks, distance, np.inf)
    return int(np.argmin(distance))


class Surface:
    """The neighbours of every triangle of a scene, kept to answer picks quickly."""

    def __init__(self, scene: Scene):
        self.scene, self.normals = scene, face_normals(scene)
        _, fe = edge_ids(scene.F, len(scene.P))
        order = np.argsort(fe.reshape(-1), kind="stable")
        edges, owner = fe.reshape(-1)[order], order // 3
        same = edges[1:] == edges[:-1]
        self.left, self.right = owner[:-1][same], owner[1:][same]
        self.bend = np.degrees(np.arccos(np.clip((self.normals[self.left] * self.normals[self.right]).sum(1), -1, 1)))

    def spread(self, face: int, limit: float) -> np.ndarray:
        """Everything reached from ``face`` without crossing an edge that bends more than ``limit`` degrees."""
        n = len(self.scene.F)
        ok = self.bend <= limit
        _, label = connected_components(coo_matrix((np.ones(int(ok.sum()), bool), (self.left[ok], self.right[ok])), shape=(n, n)), directed=False)
        return label == label[face]

    def seen_from(self, direction) -> np.ndarray:
        """The triangles in sight from that side: the outside of the part, and not the walls of its pockets."""
        d = np.asarray(direction, float)
        d /= np.linalg.norm(d)
        right, up = frame_of(d)
        corners = self.scene.P[self.scene.F]
        areas = self.scene.face_areas()
        span = max(float(self.scene.extents.max()), 1e-9)
        cell = max(span / 160, float(np.sqrt(areas.sum() * 2.5 / 700_000)))          # some 2.5 points in each cell seen face on
        count = np.maximum(np.ceil(areas / (cell * cell) * 2.5).astype(np.int64), 4)
        owner = np.repeat(np.arange(len(areas)), count)
        rng = np.random.default_rng(5)
        r1, r2 = np.sqrt(rng.random(len(owner))), rng.random(len(owner))
        at = corners[owner, 0] * (1 - r1)[:, None] + corners[owner, 1] * (r1 * (1 - r2))[:, None] + corners[owner, 2] * (r1 * r2)[:, None]
        x, y, z = at @ right, at @ up, at @ d
        key = np.floor((x - x.min()) / cell).astype(np.int64) * 4096 + np.floor((y - y.min()) / cell).astype(np.int64)
        _, cells = np.unique(key, return_inverse=True)
        top = np.full(int(cells.max()) + 1, -np.inf)
        np.maximum.at(top, cells, z)
        front = z >= top[cells] - cell * 2
        return np.bincount(owner, weights=front, minlength=len(areas)) / count > 0.35

    def pick(self, pick: dict, scale: float) -> np.ndarray:
        """The triangles of one pick. ``at`` is in millimetres of the print, whose lowest corner is the origin."""
        n = len(self.scene.F)
        mode = pick["mode"]
        if mode == "all":
            return np.ones(n, bool)
        if mode == "side":
            limit = np.cos(np.radians(pick["angle"]))
            if pick["side"] == "sides":
                upright = np.abs(self.normals[:, 2]) < np.sin(np.radians(pick["angle"]))
                out = np.zeros(n, bool)
                for turn in np.radians(np.arange(0, 360, 45)):
                    way = np.array([np.cos(turn), np.sin(turn), 0.0])
                    out |= upright & (self.normals @ way > 0.35) & self.seen_from(way)
                return out
            way = np.asarray(SIDES[pick["side"]], float)
            return (self.normals @ way >= limit) & self.seen_from(way)
        if "face" in pick:
            face = pick["face"]
            if not 0 <= face < n:
                raise ValueError(f"the model has {n} triangles: there is no face {face}")
        else:
            points = (self.scene.P - self.scene.P.min(0)) * scale
            face = nearest_face(points, self.scene.F, pick["at"], pick.get("direction"), self.normals)
        if mode == "body":
            return self.spread(face, 360)
        if mode == "plane":
            flat = self.spread(face, 1.0)
            return flat & (self.normals @ self.normals[face] > 0.9995)
        if mode == "facing":
            return self.normals @ self.normals[face] >= np.cos(np.radians(pick["angle"]))
        return self.spread(face, pick["angle"])

    def faces_of(self, picks: list[dict], scale: float) -> np.ndarray:
        out = np.zeros(len(self.scene.F), bool)
        for pick in picks:
            found = self.pick(pick, scale)
            out = out & ~found if pick.get("op") == "remove" else out | found
        return out


def frame_of(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Right and up on a surface that looks towards ``normal``, as someone standing in front of it sees them."""
    n = normal / max(float(np.linalg.norm(normal)), 1e-12)
    up = np.array([0.0, 1.0, 0.0]) if abs(n[2]) > 0.9 else np.array([0.0, 0.0, 1.0])
    right = np.cross(up, n)
    right /= max(float(np.linalg.norm(right)), 1e-12)
    return right, np.cross(n, right)


def lie(surface: Surface, sel: np.ndarray, points: np.ndarray, areas: np.ndarray) -> dict:
    """Where a picture lies on some triangles: flat in front of them, or round the part when they go all the way round."""
    faces, normals = surface.scene.F[sel], surface.normals[sel]
    normal = (normals * areas[sel][:, None]).sum(0)
    corners = points[faces].reshape(-1, 3)
    if np.linalg.norm(normal) < 0.35 * areas[sel].sum():
        way = wrap.around(points, faces, normals, areas[sel])
        if way:
            return {"round": way, "room": (0.42 * way["length"], float(way["up"][-1]))}          # in sight from the front, all of it
    right, up = frame_of(normal)
    u, v = corners @ right, corners @ up
    return {"right": right, "up": up, "middle": right * (u.min() + u.max()) / 2 + up * (v.min() + v.max()) / 2, "room": (float(np.ptp(u)), float(np.ptp(v)))}


def fitting(room: tuple[float, float], wide: int, tall: int) -> float:
    """The longest side, in millimetres, of a picture that leaves some margin on its face."""
    longest = max(wide, tall)
    return max(2.0, round(0.8 * min(room[0] * longest / wide, room[1] * longest / tall) * 2) / 2)


def painted(surface: Surface, zones: list[dict], scale: float, picture=None) -> tuple[Scene, dict[str, dict]]:
    """The scene with each zone as a material of its own, and the detail of each. A later zone covers an earlier one.
    ``picture(name)`` gives the heights (-1..1 or 0..1) of an image detail."""
    scene = surface.scene
    if not zones:
        return scene, {}
    M, materials, details = scene.M.copy(), list(scene.materials), {}
    points = (scene.P - scene.P.min(0)) * scale
    areas = scene.face_areas()
    taken = {m.name for m in materials}
    for k, zone in enumerate(zones):
        sel = surface.faces_of(zone["picks"], scale)
        if not sel.any():
            continue
        name = zone["name"]
        while name in taken:
            name += " (zona)"
        taken.add(name)
        color = tuple(zone.get("color") or COLORS[k % len(COLORS)])
        materials.append(Material(name, color=color))
        before = M[sel].copy()
        M[sel] = len(materials) - 1
        detail = zone.get("detail")
        if detail and detail["depth_mm"] > 0:
            detail = dict(detail)
            if detail["pattern"] == "image":
                heights = picture(detail["image"]) if picture else None
                if heights is None:
                    continue
                detail.update(heights=heights, **lie(surface, sel, points, areas))
            else:
                detail["round"] = wrap.around(points, scene.F[sel], surface.normals[sel], areas[sel])
            details[name] = detail
            if detail["pattern"] == "image":               # a picture lies on what was already there: the pattern goes on around it
                for index in np.unique(before):
                    under = materials[index].name
                    if details.get(under, {}).get("pattern", "image") == "image":
                        continue
                    part = f"{name} ({under})"
                    while part in taken:
                        part += " (zona)"
                    taken.add(part)
                    materials.append(Material(part, color=color))
                    M[np.nonzero(sel)[0][before == index]] = len(materials) - 1
                    details[part] = {**detail, "under": under}
    return replace(scene, M=M, materials=materials), details


def picture_uv(points: np.ndarray, detail: dict) -> np.ndarray:
    """Where each point (millimetres) falls on the picture of a zone: 0..1 inside it, origin bottom-left."""
    if detail.get("round"):
        x, y = wrap.place(points, detail["round"])
        x, y = x * detail["round"]["length"] - detail["shift"][0], y - detail["round"]["middle"] - detail["shift"][1]
    else:
        d = points - detail["middle"]
        x, y = d @ detail["right"] - detail["shift"][0], d @ detail["up"] - detail["shift"][1]
    t = np.radians(detail["turn"])
    x, y = x * np.cos(t) + y * np.sin(t), -x * np.sin(t) + y * np.cos(t)
    h, w = detail["heights"].shape
    wide, tall = (detail["size_mm"], detail["size_mm"] * h / w) if w >= h else (detail["size_mm"] * w / h, detail["size_mm"])
    return np.stack([x / wide + 0.5, y / tall + 0.5], -1)
