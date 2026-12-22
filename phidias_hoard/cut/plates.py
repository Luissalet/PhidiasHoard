"""How each part is printed: which face goes down, how much support that needs, and which parts share a bed."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.signal import fftconvolve

from .solid import kernel, light, unpack, winding_grid

BED = (220.0, 220.0, 250.0)
MARGIN = 4.0                # mm free around the bed
SPACE = 4.0                 # mm between parts


def turn_down(normal: np.ndarray) -> np.ndarray:
    """The rotation that puts that direction pointing down."""
    n = np.asarray(normal, float) / max(np.linalg.norm(normal), 1e-12)
    to = np.array([0, 0, -1.0])
    v, c = np.cross(n, to), float(n @ to)
    if c < -0.999999:
        return np.diag([1.0, -1.0, -1.0])
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K / (1 + c)


def support_of(P: np.ndarray, F: np.ndarray, cells: int = 72) -> dict[str, float]:
    """Millimetres cubed of support a part would need standing as it is, and the surface that rests on the bed. Counted on
    a grid, layer by layer: what sticks out more than 45 degrees from the layer below has to be held from the bed or from
    the part itself."""
    size = np.ptp(P, axis=0)
    voxel = max(float(size.max()) / cells, 0.25)
    grid, _ = winding_grid(P, F, voxel, pad=2)
    layers = np.flatnonzero(grid.any((0, 1)))
    if not len(layers):
        return {"support": 0.0, "bed": 0.0, "touch": 0.0}
    grid = grid[:, :, layers[0]:layers[-1] + 1]
    ball = ndimage.generate_binary_structure(2, 1)
    need = np.zeros_like(grid)
    for k in range(1, grid.shape[2]):
        out = grid[:, :, k] & ~ndimage.binary_dilation(grid[:, :, k - 1], ball)
        if out.any():
            need[:, :, k] = ndimage.binary_opening(out, ball) | (out & ~ndimage.binary_dilation(grid[:, :, k - 1], ball, iterations=3))
    total = 0
    column = np.zeros(grid.shape[:2], bool)
    for k in range(grid.shape[2] - 1, 0, -1):
        column = (column | need[:, :, k]) & ~grid[:, :, k - 1]
        total += int(column.sum())
    return {"support": total * voxel ** 3, "bed": float(grid[:, :, 0].sum()) * voxel ** 2, "touch": float(need.sum()) * voxel ** 2}


def _flat_sides(body, many: int = 8) -> list[np.ndarray]:
    """Directions of the largest flat areas of its hull: where it can stand."""
    hull = unpack(body.hull())
    P, F = hull["P"], hull["F"]
    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    size = np.linalg.norm(n, axis=1)
    ok = size > 1e-9
    n, size = n[ok] / size[ok, None], size[ok]
    out = []
    left = size.copy()
    while len(out) < many and left.max() > 0:
        k = int(np.argmax(left))
        near = n @ n[k] > 0.995
        out.append((float(size[near].sum()), n[k]))
        left[near] = 0
    return [v for _, v in sorted(out, key=lambda x: -x[0])]


def stand(small, faces: list[np.ndarray], bed=BED) -> dict[str, Any]:
    """The best way to print a part: ``{turn: 3x3, support_mm3, bed_mm2, height, size, on}``. ``faces`` are the directions its cut
    faces look to, tried first: a part that lies on its cut usually needs nothing. ``small`` is the part with few triangles."""
    u = unpack(small)
    P, F = u["P"], u["F"]
    tries: list[tuple[str, np.ndarray]] = [("cut", np.asarray(f, float)) for f in faces]
    tries += [("side", v) for v in _flat_sides(small)]
    tries += [("as", np.array([0, 0, -1.0])), ("axis", np.array([0, 0, 1.0])), ("axis", np.array([1.0, 0, 0])), ("axis", np.array([-1.0, 0, 0])),
              ("axis", np.array([0, 1.0, 0])), ("axis", np.array([0, -1.0, 0]))]
    done: list[tuple[float, dict[str, Any]]] = []
    seen: list[np.ndarray] = []
    room = np.asarray(bed, float) - np.array([2 * MARGIN, 2 * MARGIN, 1.0])
    for on, n in tries:
        n = n / max(np.linalg.norm(n), 1e-12)
        if any(float(n @ s) > 0.996 for s in seen):
            continue
        seen.append(n)
        R = turn_down(n)
        Q = P @ R.T
        # turned around the vertical so it takes the least room
        flat = Q[:, :2]
        best = None
        for a in np.radians(np.arange(0, 90, 7.5)):
            c, s = np.cos(a), np.sin(a)
            w = np.ptp(flat @ np.array([[c, s], [-s, c]]), axis=0)
            score = max(w[0] / room[0], w[1] / room[1]) + 0.05 * w[0] * w[1] / (room[0] * room[1])
            if best is None or score < best[0]:
                best = (score, a)
        c, s = np.cos(best[1]), np.sin(best[1])
        Z = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
        R = Z @ R
        Q = P @ R.T
        size = np.ptp(Q, axis=0)
        fits = bool((np.sort(size[:2]) <= np.sort(room[:2]) + 1e-6).all() and size[2] <= room[2] + 1e-6)
        s_ = support_of(Q, F)
        steady = min(s_["bed"], 300.0)
        cost = s_["support"] + 1.5 * s_["touch"] + 5.0 * size[2] - 2.0 * steady + (0 if fits else 1e7) + (400 if s_["bed"] < 12 else 0)
        done.append((cost, {"turn": R, "support_mm3": round(s_["support"], 1), "bed_mm2": round(s_["bed"], 1), "height": round(float(size[2]), 2),
                            "size": [round(float(v), 2) for v in size], "fits": fits, "on": on}))
    return min(done, key=lambda d: d[0])[1]


def footprint(body, turn: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    """The shadow of a part on the bed as a picture of ``step`` millimetres per cell, grown by half the space between parts."""
    m3 = kernel()
    M = np.hstack([turn, np.zeros((3, 1))])
    shade = body.transform(M).project().offset(SPACE / 2, m3.JoinType.Round, 2.0, 16)
    polys = [np.asarray(p, float) for p in shade.to_polygons()]
    lo = np.min([p.min(0) for p in polys], 0)
    hi = np.max([p.max(0) for p in polys], 0)
    w, h = np.ceil((hi - lo) / step).astype(int) + 1
    img = Image.new("1", (int(w), int(h)), 0)
    draw = ImageDraw.Draw(img)
    for p in sorted(polys, key=lambda p: -np.ptp(p, axis=0).prod()):
        draw.polygon([tuple(q) for q in (p - lo) / step], fill=1)
    return np.asarray(img, bool), lo


def pack(parts: list[dict[str, Any]], bed=BED, step: float = 1.0) -> list[list[dict[str, Any]]]:
    """Beds, each a list of ``{index, turn, move}``: rotate the part by ``turn`` and then move it. ``parts`` have ``body`` (with few
    triangles) and ``turn``."""
    if max(bed[0], bed[1]) > 320:
        step = 2.0
    W, H = int((bed[0] - 2 * MARGIN) / step), int((bed[1] - 2 * MARGIN) / step)
    shapes = []
    for n, p in enumerate(parts):
        ways = []
        for q in range(4):
            a = np.pi / 2 * q
            Z = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1.0]])
            turn = Z @ p["turn"]
            mask, lo = footprint(p["body"], turn, step)
            ways.append((turn, mask, lo))
        shapes.append((n, ways, int(ways[0][1].sum())))
    shapes.sort(key=lambda s: -s[2])
    beds: list[dict[str, Any]] = []
    for n, ways, _ in shapes:
        placed = None
        for bed_ in beds + [{"mask": np.zeros((H, W), bool), "parts": [], "new": True}]:
            best = None
            for turn, mask, lo in ways:
                h, w = mask.shape
                if h > H or w > W:
                    continue
                if bed_["parts"]:
                    hits = fftconvolve(bed_["mask"].astype(np.float32), mask[::-1, ::-1].astype(np.float32), "valid") > 0.5
                else:
                    hits = np.zeros((H - h + 1, W - w + 1), bool)
                free = np.argwhere(~hits)
                if len(free):
                    y, x = free[np.argmin(free[:, 0] + h + 0.35 * (free[:, 1] + w))]
                    score = y + h + 0.35 * (x + w)
                    if best is None or score < best[0]:
                        best = (score, x, y, turn, mask, lo)
            if best:
                _, x, y, turn, mask, lo = best
                bed_["mask"][y:y + mask.shape[0], x:x + mask.shape[1]] |= mask
                low = float((unpack(parts[n]["body"])["P"] @ turn.T)[:, 2].min())
                bed_["parts"].append({"index": n, "turn": turn, "move": np.array([MARGIN + x * step - lo[0], MARGIN + y * step - lo[1], -low])})
                if bed_.pop("new", False):
                    beds.append(bed_)
                placed = True
                break
        if not placed:                                       # larger than the bed: alone, in the middle, and told so
            turn = parts[n]["turn"]
            Q = unpack(parts[n]["body"])["P"] @ turn.T
            mid = 0.5 * (Q.min(0) + Q.max(0))
            beds.append({"mask": np.ones((H, W), bool), "parts": [{"index": n, "turn": turn, "over": True,
                                                                  "move": np.array([bed[0] / 2 - mid[0], bed[1] / 2 - mid[1], -Q[:, 2].min()])}]})
    return [b["parts"] for b in beds]


def planes_to_fit(body, bed=BED, most: int = 12) -> list[dict[str, Any]]:
    """Straight cuts for what is still larger than the bed: each goes where the part is thinnest near the middle, so both
    halves fit or come closer to it."""
    from .section import Frame, regions
    room = np.sort(np.asarray(bed, float) - np.array([2 * MARGIN, 2 * MARGIN, 1.0]))
    out: list[dict[str, Any]] = []
    queue = [light(body, 20000)]
    while queue and len(out) < most:
        part = queue.pop(0)
        P = unpack(part)["P"]
        c = P.mean(0)
        axes = np.linalg.svd((P - c).T @ (P - c))[0]
        size = np.ptp((P - c) @ axes, axis=0)
        if (np.sort(size) <= room + 1e-6).all() or (np.sort(np.ptp(P, axis=0)) <= room + 1e-6).all():
            continue
        best: Optional[tuple] = None
        for axis in (axes[:, 0], np.eye(3)[int(np.argmax(np.ptp(P, axis=0)))]):
            t = P @ axis
            lo, hi = float(t.min()), float(t.max())
            span = hi - lo
            parts_needed = max(2, int(np.ceil(span / room[2])))
            for f in np.linspace(0.25, 0.75, 21) if parts_needed == 2 else np.linspace(0.8, 1.15, 12) / parts_needed:
                x = lo + f * span
                frame = Frame.of(c + axis * (x - c @ axis), axis)
                found = regions(part, frame)
                if not found:
                    continue
                area = sum(r.area for r in found)
                bigger = max(f, 1 - f) if parts_needed == 2 else f
                late = max(0.0, bigger * span - room[2]) / room[2]
                score = area * (1 + 0.35 * (len(found) - 1)) * (1 + 1.2 * abs(f - 1 / parts_needed)) * (1 + 6 * late)
                if best is None or score < best[0]:
                    best = (score, frame, area)
        if best is None:
            continue
        _, frame, area = best
        a, b = part.split_by_plane(tuple(frame.n), float(frame.o @ frame.n))
        if a.is_empty() or b.is_empty():
            continue
        out.append({"point": frame.o, "normal": frame.n, "area": area, "scope": "through"})
        queue += [p for half in (a, b) for p in half.decompose()]
    return out
