"""Cross-sections: what a plane finds inside a solid, and the room there is there for a joint."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

from .solid import kernel


@dataclass
class Frame:
    """A plane with its own axes: ``o`` a point on it, ``n`` its normal, ``u`` and ``v`` along it."""
    o: np.ndarray
    n: np.ndarray
    u: np.ndarray
    v: np.ndarray

    @classmethod
    def of(cls, point, normal, turn: float = 0.0) -> "Frame":
        n = np.asarray(normal, float)
        n = n / max(np.linalg.norm(n), 1e-12)
        ref = np.array([0, 0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0, 0])
        u = np.cross(ref, n)
        u /= np.linalg.norm(u)
        v = np.cross(n, u)
        if turn:
            a = np.radians(turn)
            u, v = u * np.cos(a) + v * np.sin(a), v * np.cos(a) - u * np.sin(a)
        return cls(np.asarray(point, float), n, u, v)

    def flat(self, P) -> np.ndarray:
        d = np.atleast_2d(np.asarray(P, float)) - self.o
        return np.stack([d @ self.u, d @ self.v], 1)

    def lift(self, Q, height: float = 0.0) -> np.ndarray:
        Q = np.atleast_2d(np.asarray(Q, float))
        return self.o + Q[:, :1] * self.u + Q[:, 1:2] * self.v + height * self.n

    def height(self, P) -> np.ndarray:
        return (np.atleast_2d(np.asarray(P, float)) - self.o) @ self.n

    @property
    def into(self) -> np.ndarray:
        """3x4 matrix that brings the model to the plane's axes."""
        R = np.stack([self.u, self.v, self.n])
        return np.hstack([R, (-R @ self.o)[:, None]])

    @property
    def back(self) -> np.ndarray:
        return np.hstack([np.stack([self.u, self.v, self.n], 1), self.o[:, None]])

    def flipped(self) -> "Frame":
        return Frame(self.o, -self.n, self.v, self.u)


@dataclass
class Region:
    """One closed piece of a cross-section: its outline and its holes, in the plane's axes."""
    polygons: list[np.ndarray]
    area: float
    centre: np.ndarray

    @property
    def outline(self) -> np.ndarray:
        return self.polygons[0]

    @property
    def extent(self) -> float:
        return float(np.ptp(self.outline, axis=0).max())


def _area(Q: np.ndarray) -> float:
    x, y = Q[:, 0], Q[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def inside(Q: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    Q = np.atleast_2d(Q)
    a, b = polygon, np.roll(polygon, -1, 0)
    hit = np.zeros(len(Q), bool)
    for k in range(0, len(Q), 4096):
        q = Q[k:k + 4096]
        over = (a[None, :, 1] > q[:, 1:2]) != (b[None, :, 1] > q[:, 1:2])
        with np.errstate(divide="ignore", invalid="ignore"):
            x = (b[None, :, 0] - a[None, :, 0]) * (q[:, 1:2] - a[None, :, 1]) / (b[None, :, 1] - a[None, :, 1]) + a[None, :, 0]
        hit[k:k + 4096] = (over & (q[:, :1] < x)).sum(1) % 2 == 1
    return hit


def regions(body, frame: Frame) -> list[Region]:
    """Every closed piece of the section of ``body`` by the plane, largest first."""
    flat = body.transform(frame.into).slice(0.0)
    out = []
    for part in flat.decompose():
        polys = [np.asarray(p, float) for p in part.to_polygons() if len(p) >= 3]
        if not polys:
            continue
        polys.sort(key=lambda p: -abs(_area(p)))
        area = part.area()
        if area < 1e-3:
            continue
        a, b = polys[0], np.roll(polys[0], -1, 0)
        w = a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1]
        centre = ((a + b) * w[:, None]).sum(0) / (3 * w.sum()) if abs(w.sum()) > 1e-9 else a.mean(0)
        out.append(Region(polys, float(area), centre))
    return sorted(out, key=lambda r: -r.area)


def region_at(found: list[Region], point) -> Optional[Region]:
    """The piece of the section that holds the point, or the nearest one."""
    if not found:
        return None
    q = np.asarray(point, float).reshape(1, 2)
    for r in found:
        if inside(q, r.outline)[0]:
            return r
    return min(found, key=lambda r: float(np.linalg.norm(r.outline - q, axis=1).min()))


class Room:
    """How much room there is at each point of a region: the distance to its edge, on a fine picture of it."""

    def __init__(self, polygons: list[np.ndarray], cells: int = 220):
        lo = np.min([p.min(0) for p in polygons], axis=0)
        hi = np.max([p.max(0) for p in polygons], axis=0)
        self.step = max(float((hi - lo).max()) / cells, 0.05)
        self.lo = lo - 2 * self.step
        w, h = (np.ceil((hi - lo) / self.step).astype(int) + 5)
        img = Image.new("1", (int(w), int(h)), 0)
        draw = ImageDraw.Draw(img)
        for poly in sorted(polygons, key=lambda p: -abs(_area(p))):
            fill = 1 if poly is polygons[0] or _area(poly) * _area(polygons[0]) > 0 else 0
            draw.polygon([tuple(p) for p in (poly - self.lo) / self.step], fill=fill)
        self.mask = np.asarray(img, bool)
        self.depth = ndimage.distance_transform_edt(self.mask) * self.step

    def point(self, iy: int, ix: int) -> np.ndarray:
        return self.lo + (np.array([ix, iy]) + 0.5) * self.step

    def widest(self) -> tuple[np.ndarray, float]:
        """The centre and radius of the largest circle that fits."""
        smooth = ndimage.gaussian_filter(self.depth, 1.0)
        iy, ix = np.unravel_index(int(np.argmax(smooth)), smooth.shape)
        return self.point(iy, ix), float(self.depth[iy, ix])

    def at(self, q) -> float:
        ix, iy = np.floor((np.asarray(q, float) - self.lo) / self.step).astype(int)
        h, w = self.depth.shape
        return float(self.depth[iy, ix]) if 0 <= ix < w and 0 <= iy < h else 0.0

    def spread(self, radius: float, count: int) -> list[np.ndarray]:
        """``count`` places as far from each other as possible where a circle of that radius fits."""
        ok = self.depth >= radius
        if not ok.any():
            return []
        iy, ix = np.nonzero(ok)
        Q = self.lo + (np.stack([ix, iy], 1) + 0.5) * self.step
        if count == 1:
            return [self.widest()[0]]
        c = Q.mean(0)
        axis = np.linalg.svd(np.cov((Q - c).T) + 1e-9 * np.eye(2))[0][:, 0]
        first = Q[np.argmax((Q - c) @ axis)]
        chosen = [first]
        while len(chosen) < count:
            far = np.min([np.linalg.norm(Q - p, axis=1) for p in chosen], axis=0)
            if far.max() < 2.4 * radius:
                break
            chosen.append(Q[np.argmax(far)])
        return chosen

    def free_spot(self, taken: list[tuple[np.ndarray, float]], margin: float) -> tuple[np.ndarray, float]:
        """The roomiest place left once some circles are taken."""
        d = self.depth.copy()
        yy, xx = np.indices(d.shape)
        X = self.lo[0] + (xx + 0.5) * self.step
        Y = self.lo[1] + (yy + 0.5) * self.step
        for c, r in taken:
            d = np.minimum(d, np.hypot(X - c[0], Y - c[1]) - r)
        iy, ix = np.unravel_index(int(np.argmax(d)), d.shape)
        return self.point(iy, ix), float(d[iy, ix] - margin)


def thinnest(body, point, normal, *, reach: float, tilt: float = 35.0) -> tuple[Frame, Region]:
    """The plane near the given one that crosses the least material without leaving that limb: moved up to ``reach`` along
    the normal and tilted up to ``tilt`` degrees."""
    from scipy.optimize import minimize
    base = Frame.of(point, normal)
    limit = np.tan(np.radians(tilt))
    first = region_at(regions(body, base), (0, 0))
    if first is None:
        raise ValueError("El plano no corta el modelo ahí.")
    scale = np.sqrt(first.area)
    seen: dict[tuple, tuple[float, Any]] = {}

    def frame_of(x):
        n = base.n + x[1] * base.u + x[2] * base.v
        return Frame.of(base.o + x[0] * base.n + centre_shift, n)

    centre_shift = base.lift([first.centre])[0] - base.o

    def cost(x):
        key = tuple(np.round(x, 5))
        if key in seen:
            return seen[key][0]
        over = max(0.0, abs(x[0]) - reach) / max(reach, 1e-9) + max(0.0, np.hypot(x[1], x[2]) - limit)
        fr = frame_of(x)
        r = region_at(regions(body, fr), (0, 0))
        if r is None:
            value = 9.0
        else:
            drift = float(np.linalg.norm(r.centre)) / scale
            value = r.area / first.area + 0.25 * max(0.0, drift - 0.6) + 4 * over + 0.02 * np.hypot(x[1], x[2])
        seen[key] = (value, (fr, r))
        return value

    best = np.zeros(3)
    for h in np.linspace(-reach, reach, 7):
        if cost(np.array([h, 0, 0])) < cost(best):
            best = np.array([h, 0, 0])
    simplex = np.vstack([best, best + [reach / 5, 0, 0], best + [0, 0.18, 0], best + [0, 0, 0.18]])
    out = minimize(cost, best, method="Nelder-Mead", options={"initial_simplex": simplex, "maxfev": 60, "xatol": 1e-3, "fatol": 1e-3})
    x = out.x if cost(out.x) <= cost(best) else best
    fr, r = seen[tuple(np.round(x, 5))][1]
    if r is None:
        return base, first
    centred = Frame.of(fr.lift([r.centre])[0], fr.n)
    again = region_at(regions(body, centred), (0, 0))
    return centred, again or r


def clear_depth(body, frame: Frame, places: list[np.ndarray], radius: float, limit: float) -> float:
    """How far a rod of that radius can go into the solid from the plane, along the normal, before it nears the outside."""
    ring = [np.zeros(2)] + [radius * np.array([np.cos(a), np.sin(a)]) for a in np.linspace(0, 2 * np.pi, 9)[:-1]]
    best = limit
    for q in places:
        for r in ring:
            start = frame.lift([np.asarray(q) + r], 0.05)[0]
            end = start + frame.n * limit
            hits = body.ray_cast(tuple(start), tuple(end))
            if hits:
                best = min(best, float(np.dot(np.asarray(hits[0].position) - start, frame.n)))
    return best


def holds(body, points) -> np.ndarray:
    """Which points are inside the solid."""
    kernel()
    points = np.atleast_2d(np.asarray(points, float))
    if hasattr(body, "winding_number"):                    # manifold3d 4
        return np.asarray(body.winding_number(points)) != 0
    if body.is_empty():
        return np.zeros(len(points), bool)
    # manifold3d 3: a way out that crosses the skin an odd number of times starts inside. Two ways, and a third when they disagree.
    box = np.asarray(body.bounding_box(), float)
    reach = float(np.linalg.norm(box[3:] - box[:3])) * 2 + 1
    within = np.all((points >= box[:3]) & (points <= box[3:]), axis=1)
    ways = np.array([[0.5773, 0.6124, 0.5400], [-0.4231, 0.3377, 0.8408], [0.2113, -0.8817, 0.4219]]) * reach
    out = np.zeros(len(points), bool)
    for i in np.nonzero(within)[0]:
        first, second = (len(body.ray_cast(tuple(points[i]), tuple(points[i] + way))) % 2 for way in ways[:2])
        out[i] = first if first == second else len(body.ray_cast(tuple(points[i]), tuple(points[i] + ways[2]))) % 2
    return out
