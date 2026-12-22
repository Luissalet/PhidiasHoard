"""What holds two parts together, sized from the room there is at the cut.

``plan`` turns what was asked (or nothing at all) into millimetres: which kind of joint, how wide, how deep on each side,
one or two of them and with which shape so the part only goes in the right way round. ``make`` gives the solids to add to
and take from each side. Lengths in millimetres; the normal of the cut goes from side A to side B."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from . import section
from .section import Frame, Region, Room
from .solid import kernel, note

KINDS = ("auto", "peg", "dowel", "magnet", "pin", "ball", "none")
SHAPES = ("auto", "round", "d", "square", "hex")
MAGNETS = ((15, 3), (12, 3), (10, 3), (10, 2), (8, 3), (8, 2), (6, 3), (6, 2), (5, 2), (4, 2), (3, 2), (3, 1))
FILAMENT = 1.75             # a piece of filament is the pin everybody has at hand
CLEARANCE = 0.18            # around a printed peg, each side
WALL = 1.2                  # what has to be left around a hole
EMBED = 1.0                 # how far a peg goes back into its own part


def outline(shape: str, d: float, turn: float = 0.0):
    """The section of a peg ``d`` wide."""
    CS = kernel().CrossSection
    if shape == "square":
        s = d * 0.86
        out = CS.square((s, s), True).offset(-0.12 * s).offset(0.12 * s)
    elif shape == "hex":
        out = CS([[(0.5 * d * np.cos(a), 0.5 * d * np.sin(a)) for a in np.arange(6) * np.pi / 3]])
    elif shape == "d":
        out = CS.circle(d / 2, 48) ^ CS.square((d, d), True).translate((-0.18 * d, 0))
    else:
        out = CS.circle(d / 2, 48)
    return out.rotate(turn) if turn else out


def plan(body, frame: Frame, region: Region, spec: dict[str, Any], *, clearance: float = CLEARANCE, wall: float = WALL,
         sag: float = 0.0, heavier: str = "a") -> dict[str, Any]:
    room = Room(region.polygons)
    middle, widest = room.widest()
    warnings: list[dict[str, Any]] = []
    clearance = float(spec["clearance"]) if spec.get("clearance") is not None else clearance
    kind = spec.get("kind") or "auto"
    if kind == "auto":
        kind = "dowel" if widest >= 2.6 + 0.2 else "pin" if widest >= 1.5 else "none"
    out: dict[str, Any] = {"kind": kind, "shape": "round", "places": [], "d": 0.0, "depth_a": 0.0, "depth_b": 0.0, "turn": float(spec.get("turn") or 0),
                           "male": spec.get("male") if spec.get("male") in ("a", "b") else heavier, "clearance": clearance, "room": round(widest, 2),
                           "sag": sag, "warnings": warnings}
    if kind == "none":
        if (spec.get("kind") or "auto") == "auto":
            warnings.append(note("glue", "No cabe ni un pasador: esta unión va solo pegada.", "Not even a pin fits: this joint is glue only."))
        return out
    asked = float(spec.get("d") or 0)
    height = 0.0
    if kind == "magnet":
        fits = [m for m in MAGNETS if m[0] / 2 + 0.1 + wall <= widest]
        pick = next((m for m in MAGNETS if abs(m[0] - asked) < 0.01 and (not spec.get("h") or m[1] == spec["h"])), None) if asked else (fits[0] if fits else None)
        if pick is None:
            pick = (asked, float(spec.get("h") or 2)) if asked else MAGNETS[-1]
        d, height = float(pick[0]), float(spec.get("h") or pick[1])
        clearance = out["clearance"] = float(spec["clearance"]) if spec.get("clearance") is not None else 0.1
    elif kind == "pin":
        d = asked or (FILAMENT if widest >= FILAMENT / 2 + 0.6 else 1.0)
        clearance = out["clearance"] = float(spec["clearance"]) if spec.get("clearance") is not None else 0.1
    elif kind == "ball":
        d = asked or float(np.clip(1.25 * widest, 5, 30))
    else:
        d = asked or float(np.clip(round(2 * min(0.52 * widest, widest - wall - clearance) * 2) / 2, 2.0, 12.0))
    radius = d / 2 + clearance
    least = min(wall, 0.8) if kind in ("pin", "magnet") else wall
    count = int(spec.get("count") or 0)
    if kind == "ball":
        places = [middle]
    elif spec.get("places"):
        places = [np.asarray(q, float) for q in spec["places"]]
    elif count:
        places = room.spread(radius + least, count) or [middle]
        if len(places) < count:
            warnings.append(note("fewer", f"Solo caben {len(places)} de los {count} que pedías.", f"Only {len(places)} of the {count} you asked for fit.", n=len(places)))
    else:                                                    # two when the cut is long or wide: one turns, two do not
        places = room.spread(radius + least, 2) if kind != "magnet" or widest > d else [middle]
        if len(places) == 2 and np.linalg.norm(places[0] - places[1]) < max(2.2 * d, 7):
            places = [middle]
        places = places or [middle]
    shape = spec.get("shape") or "auto"
    if shape == "auto" or shape not in SHAPES:
        shape = "round" if len(places) > 1 or kind in ("magnet", "pin", "ball") else "d"
    tight = min(room.at(q) for q in places)
    if tight < radius + 0.6 * least:
        warnings.append(note("thin", f"Queda una pared de {max(tight - radius, 0):.1f} mm alrededor. Hazlo más fino o muévelo.",
                             f"Only {max(tight - radius, 0):.1f} mm of wall left around it. Make it thinner or move it.", wall_mm=round(max(tight - radius, 0), 2)))
    asked_depth = float(spec.get("depth") or 0)
    if kind == "magnet":
        want = height + 0.2
    elif kind == "pin":
        want = asked_depth or float(np.clip(3.2 * d, 3.5, 9))
    elif kind == "ball":
        want = 0.92 * d
    else:
        want = asked_depth or float(np.clip(1.35 * d, 3, 16))
    limit = want + wall + 0.5
    flip = frame.flipped()
    needed = ("b",) if kind == "peg" and out["male"] == "a" else ("a",) if kind == "peg" else ("a", "b")

    def depths(r: float) -> dict[str, float]:
        return {"b": section.clear_depth(body, frame, places, r, limit) - wall, "a": section.clear_depth(body, flip, [q[::-1] for q in places], r, limit) - wall}

    room_of = depths(radius)
    while not asked and kind in ("dowel", "peg") and min(room_of[s] for s in needed) < min(1.1 * d, 4.0) and d > 3.2:
        d = max(3.0, round(0.78 * d * 2) / 2)                # where the limb bends a thinner peg goes deeper
        radius = d / 2 + clearance
        room_of = depths(radius)
    room_a, room_b = room_of["a"], room_of["b"]
    out.update(shape=shape, places=[[round(float(v), 3) for v in q] for q in places], d=round(d, 2), h=height)
    out["depth_a"], out["depth_b"] = round(max(min(want, room_a), 0.0), 2), round(max(min(want, room_b), 0.0), 2)
    short = min(out["depth_" + s] for s in needed)
    if short < (height if kind == "magnet" else 1.5 if kind == "pin" else 2.0):
        warnings.append(note("short", f"Solo hay {max(short, 0):.1f} mm de fondo: la unión apenas agarra.",
                             f"There are only {max(short, 0):.1f} mm of depth: the joint will barely hold.", depth_mm=round(max(short, 0), 2)))
    if kind == "peg":
        out["depth_" + ("a" if out["male"] == "a" else "b")] = 0.0
    return out


def _rod(shape: str, d: float, turn: float, start: float, end: float, chamfer: float = 0.0):
    """A bar of that section from ``start`` to ``end`` along the normal, its tip rounded off by ``chamfer``."""
    M = kernel().Manifold
    c = min(chamfer, 0.45 * (end - max(start, 0)), 0.3 * d) if chamfer else 0
    bar = M.extrude(outline(shape, d, turn), end - c - start).translate((0, 0, start))
    if c > 0:
        k = 1 - 2 * c / d
        bar += M.extrude(outline(shape, d, turn), c, 0, 0, (k, k)).translate((0, 0, end - c))
    return bar


def _hole(joint: dict[str, Any], depth: float, d: Optional[float] = None):
    M = kernel().Manifold
    c, s = joint["clearance"], joint["shape"]
    wide = (d or joint["d"]) + 2 * c
    low = -(joint["sag"] + 0.6)
    hole = M.extrude(outline(s, wide, joint["turn"]), depth - low).translate((0, 0, low))
    lip = 0.0 if joint["kind"] == "magnet" else min(0.4, 0.12 * joint["d"])   # the first layer always bulges a little
    if lip:
        k = wide / (wide + 2 * lip)
        hole += M.extrude(outline(s, wide + 2 * lip, joint["turn"]), lip, 0, 0, (k, k)).translate((0, 0, 0))
    return hole


def digits(number: int, height: float):
    """A number drawn with seven segments, centred."""
    CS = kernel().CrossSection
    w, t = 0.55 * height, 0.15 * height
    bars = {"a": (0, height / 2 - t / 2, w, t), "g": (0, 0, w, t), "d": (0, -height / 2 + t / 2, w, t),
            "f": (-w / 2 + t / 2, height / 4, t, height / 2), "b": (w / 2 - t / 2, height / 4, t, height / 2),
            "e": (-w / 2 + t / 2, -height / 4, t, height / 2), "c": (w / 2 - t / 2, -height / 4, t, height / 2)}
    lit = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgecd", "7": "abc", "8": "abcdefg", "9": "abcdfg"}
    text = str(number)
    out = CS()
    for k, ch in enumerate(text):
        x = (k - (len(text) - 1) / 2) * (w + 1.6 * t)
        for bar in lit[ch]:
            cx, cy, bw, bh = bars[bar]
            out = out + CS.square((bw, bh), True).translate((x + cx, cy))
        if ch in "69" and set(text) <= set("0689"):          # a line under it, so a 6 is not a 9
            out = out + CS.square((w, t * 0.8), True).translate((x, -height / 2 - t))
    return out


def make(joint: dict[str, Any], frame: Frame, region: Region, number: int, mark: bool = True) -> dict[str, Any]:
    """``add_a, cut_a, add_b, cut_b`` as lists of solids in the place of the figure, and ``loose``: what is printed apart."""
    m3 = kernel()
    M = m3.Manifold
    out: dict[str, Any] = {"add_a": [], "cut_a": [], "add_b": [], "cut_b": [], "loose": []}
    flip = frame.flipped()
    kind, d, turn, shape = joint["kind"], joint["d"], joint["turn"], joint["shape"]
    taken: list[tuple[np.ndarray, float]] = []

    def put(solid, where: Frame, q):
        return solid.translate((float(q[0]), float(q[1]), 0)).transform(where.back)

    # the flat of a D has to look the same way from both sides: seen from B the axes are swapped
    back_turn = 90 - turn
    for q in [np.asarray(p, float) for p in joint["places"]]:
        r = q[::-1]
        taken.append((q, d / 2 + joint["clearance"] + 0.6))
        if kind == "peg":
            male_a = joint["male"] == "a"
            where, at, t = (frame, q, turn) if male_a else (flip, r, back_turn)
            depth = joint["depth_b"] if male_a else joint["depth_a"]
            if depth < 0.6:
                continue
            j = {**joint, "turn": t}
            peg = put(_rod(shape, d, t, -(EMBED + joint["sag"]), depth - 0.3, 0.16 * d), where, at)
            hole = put(_hole(j, depth), where, at)
            out["add_a" if male_a else "add_b"].append(peg)
            out["cut_b" if male_a else "cut_a"].append(hole)
        elif kind in ("dowel", "pin", "magnet"):
            deep_a, deep_b = joint["depth_a"], joint["depth_b"]
            if kind == "magnet":
                deep_a = deep_b = joint["h"] + 0.15
            if min(deep_a, deep_b) < 0.6:
                continue
            out["cut_b"].append(put(_hole({**joint, "turn": turn}, deep_b), frame, q))
            out["cut_a"].append(put(_hole({**joint, "turn": back_turn}, deep_a), flip, r))
            if kind == "dowel":
                rod = _rod(shape, d, turn, 0, deep_b - 0.25, 0.14 * d) + _rod(shape, d, back_turn, 0, deep_a - 0.25, 0.14 * d).transform(
                    np.array([[0, 1, 0, 0], [1, 0, 0, 0], [0, 0, -1, 0]], float))
                out["loose"].append({"name": f"{d:g} × {deep_a + deep_b - 0.5:.1f}", "solid": put(rod, frame, q), "axis": frame.n, "d": d,
                                     "length": deep_a + deep_b - 0.5, "shape": shape})
        elif kind == "ball":
            c = joint["clearance"]
            rb = d / 2
            up = 0.36 * rb                                   # the mouth is 7 % narrower than the ball: it clicks in
            ball = M.sphere(rb, 72).translate((0, 0, up)) + M.cylinder(up + EMBED + joint["sag"] + 0.3 * rb, 0.62 * rb, 0.5 * rb, 48).translate((0, 0, -(EMBED + joint["sag"])))
            socket = M.sphere(rb + c, 72).translate((0, 0, up))
            flare = M.cylinder(0.5 * rb, 1.02 * rb, 0.88 * rb, 48).translate((0, 0, -(joint["sag"] + 0.12 * rb)))
            male_a = joint["male"] == "a"
            where, at = (frame, q) if male_a else (flip, r)
            out["add_a" if male_a else "add_b"].append(put(ball, where, at))
            out["cut_b" if male_a else "cut_a"].append(put(socket + flare, where, at))
            joint["centre"] = [round(float(v), 3) for v in where.lift([at], up)[0]]
    if mark:
        spot, free = Room(region.polygons).free_spot(taken, 0.5)
        if free >= 1.5:
            text = digits(number, float(np.clip(1.15 * free, 1.8, 7)))
            depth = 0.5 + joint["sag"]
            for where, at, key in ((frame, spot, "cut_b"), (flip, spot[::-1], "cut_a")):
                # read from outside each face: from where the other part was
                stamp = M.extrude(text.mirror((1, 0)), depth + joint["sag"] + 0.3).translate((0, 0, -(joint["sag"] + 0.3)))
                out[key].append(put(stamp, where, at))
            joint["mark"] = number
    return out
