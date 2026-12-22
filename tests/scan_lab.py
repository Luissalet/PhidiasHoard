"""Objects whose exact surface is known and a pretend depth scanner to look at them: noise, blind spots, a table, clutter
and pieces floating in the air. What the cleaning steps give back is measured against the exact surface."""

from __future__ import annotations

import numpy as np

from phidias_hoard.scan import geom


# ------------------------------------------------------------------------------------------- exact shapes, millimetres
def _len(v):
    return np.sqrt((v * v).sum(-1))


def ball(p, c, r):
    return _len(p - np.asarray(c, float)) - r


def ellipsoid(p, c, r):
    r = np.asarray(r, float)
    q = (p - np.asarray(c, float)) / r
    k0, k1 = _len(q), _len(q / r)
    return k0 * (k0 - 1) / np.maximum(k1, 1e-9)


def box(p, c, half, r=0.0):
    q = np.abs(p - np.asarray(c, float)) - (np.asarray(half, float) - r)
    return _len(np.maximum(q, 0)) + np.minimum(q.max(-1), 0) - r


def rod(p, a, b, ra, rb=None):
    a, b = np.asarray(a, float), np.asarray(b, float)
    rb = ra if rb is None else rb
    h = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    return _len(p - a - h[..., None] * (b - a)) - (ra + (rb - ra) * h)


def tube(p, c, r, h):
    d = np.stack([np.hypot(p[..., 0] - c[0], p[..., 1] - c[1]) - r, np.abs(p[..., 2] - c[2]) - h], -1)
    return np.minimum(d.max(-1), 0) + _len(np.maximum(d, 0))


def ring_y(p, c, big, small):
    q = p - np.asarray(c, float)
    return np.hypot(np.hypot(q[..., 0], q[..., 2]) - big, q[..., 1]) - small


def melt(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def bust(p):
    q = p.copy()
    q[..., 0] = np.abs(q[..., 0])
    d = ellipsoid(p, (0, 0, 78), (24, 28, 32))
    d = melt(d, ellipsoid(p, (0, -20, 62), (13, 12, 12)), 8)
    d = melt(d, rod(p, (0, 4, 20), (0, 0, 62), 15, 13), 8)
    d = melt(d, ellipsoid(p, (0, 4, 14), (46, 21, 18)), 14)
    d = melt(d, rod(p, (0, -28, 80), (0, -33, 71), 3.0, 4.5), 5)
    d = melt(d, ellipsoid(q, (25, 2, 76), (3.5, 7, 10)), 2)
    d = np.maximum(d, -melt(ball(q, (10, -29, 82), 5.5), ball(q, (10, -31, 82), 5.5), 2))
    d = np.minimum(d, ball(q, (10, -22.5, 82), 5.2))
    d = np.maximum(d, -rod(q, (0, -33, 60), (7, -30, 61.5), 1.2))
    return np.maximum(d, -(p[..., 2] - 0.0))


def bracket(p):
    d = box(p, (0, 0, 6), (40, 25, 6), 0.6)
    d = np.minimum(d, box(p, (-32, 0, 30), (8, 25, 30), 0.6))
    d = np.minimum(d, np.maximum(box(p, (-10, 0, 20), (20, 4, 20), 0.4), (p[..., 0] + 24 + (p[..., 2] - 12) - 26) * 0.7071))
    for x in (8, 28):
        d = np.maximum(d, -tube(p, (x, 14 if x == 8 else -12, 6), 5, 20))
    return np.maximum(d, -tube(p[..., [1, 2, 0]] , (0, 44, -32), 7, 20))


def jug(p):
    r = 26 + 7 * np.sin(np.clip(p[..., 2], 0, 90) / 90 * 3.0)
    outer = np.maximum((np.hypot(p[..., 0], p[..., 1]) - r) * 0.93, np.maximum(-p[..., 2], p[..., 2] - 90))
    inner = np.maximum((np.hypot(p[..., 0], p[..., 1]) - r + 4.5) * 0.93, np.maximum(6 - p[..., 2], p[..., 2] - 95))
    handle = np.maximum(ring_y(p, (30, 0, 46), 25, 5), -(np.hypot(p[..., 0], p[..., 1]) - r + 2))
    return np.maximum(melt(outer, handle, 4), -inner)


def dog(p):
    q = p.copy()
    q[..., 0] = np.abs(q[..., 0])
    d = rod(p, (0, 22, 46), (0, -24, 50), 15, 17)
    d = melt(d, rod(q, (10, 24, 40), (11, 27, 5), 6.5, 5), 5)
    d = melt(d, rod(q, (11, -24, 42), (11, -26, 5), 6.5, 5), 5)
    d = melt(d, rod(p, (0, -28, 58), (0, -40, 76), 11, 9), 6)
    d = melt(d, ellipsoid(p, (0, -46, 82), (13, 15, 13)), 5)
    d = melt(d, rod(p, (0, -56, 79), (0, -68, 76), 7, 5), 3)
    d = melt(d, ellipsoid(q, (11, -42, 93), (3.5, 5, 9)), 2)
    d = melt(d, rod(p, (0, 34, 54), (0, 52, 72), 4.5, 3), 4)
    d = np.minimum(d, ball(p, (0, -73.5, 78), 2.4))
    return np.maximum(d, -p[..., 2])


def tower(p):
    d = np.minimum(tube(p, (0, 0, 40), 24, 40), box(p, (0, 0, 4), (32, 32, 4), 0.4))
    d = np.minimum(d, tube(p, (0, 0, 84), 28, 6))
    d = np.maximum(d, -np.maximum(tube(p, (0, 0, 92), 22, 8), -200.0))
    ang = np.arctan2(p[..., 1], p[..., 0])
    r = np.hypot(p[..., 0], p[..., 1])
    notch = np.maximum(np.abs(((ang / (2 * np.pi) * 8) % 1) - 0.5) * 2 * np.pi * r / 8 - 5, 84 - p[..., 2])
    d = np.maximum(d, -np.maximum(notch, r - 60))
    door = np.minimum(box(p, (0, -24, 17), (6, 5, 9)), np.maximum(np.hypot(p[..., 0], p[..., 2] - 26) - 6, np.abs(p[..., 1] + 24) - 5))
    return np.maximum(d, -door)


SHAPES = {"bust": bust, "bracket": bracket, "jug": jug, "dog": dog, "tower": tower}


def paint(name, p, n):
    """A colour for every point: three or four flat areas, as a printed or painted object has."""
    base = {"bust": (214, 168, 140), "bracket": (60, 90, 160), "jug": (226, 222, 210), "dog": (190, 130, 70), "tower": (150, 150, 145)}[name]
    c = np.tile(np.array(base, float), (len(p), 1))
    if name == "bust":
        c[(p[:, 2] > 88) | ((p[:, 1] > 6) & (p[:, 2] > 62))] = (70, 44, 30)
        c[p[:, 2] < 32] = (40, 110, 90)
    if name == "jug":
        c[(p[:, 2] > 55) & (p[:, 2] < 68)] = (30, 60, 150)
    if name == "dog":
        c[(p[:, 2] < 14)] = (240, 236, 225)
        c[p[:, 1] < -71] = (25, 22, 22)
        c[np.abs(p[:, 1] + 33) + np.abs(p[:, 2] - 66) * 0.6 < 5] = (190, 25, 30)
    if name == "tower":
        c[p[:, 2] > 78] = (120, 60, 45)
    return c


def slope(f, p, h=0.02):
    g = np.stack([f(p + np.eye(3)[k] * h) - f(p - np.eye(3)[k] * h) for k in range(3)], -1)
    return geom.unit(g)


def truth(name, step=0.8):
    """The exact surface as a fine mesh: marching on the exact distance, then every point walked onto the surface."""
    f = SHAPES[name]
    lo, hi = np.array([-60, -84, -4.0]), np.array([66, 62, 116.0])
    n = np.ceil((hi - lo) / step).astype(int) + 1
    axes = [lo[k] + step * np.arange(n[k]) for k in range(3)]
    field = np.stack([-f(np.stack(np.meshgrid([x], axes[1], axes[2], indexing="ij"), -1))[0] for x in axes[0]])
    P, F = geom.iso_surface(field)
    P = P * step + lo
    for _ in range(3):
        g = np.stack([(f(P + np.eye(3)[k] * 0.02) - f(P - np.eye(3)[k] * 0.02)) / 0.04 for k in range(3)], -1)
        P = P - np.clip(f(P) / np.maximum((g * g).sum(1), 0.25), -step / 2, step / 2)[:, None] * g
    P, F, _ = geom.compact(P, F)
    return P, F


# ----------------------------------------------------------------------------------------------------- pretend scanner
def look(f, eye, at, width, height, focal, far):
    """Exact depth along every pixel of a camera by walking the distance field."""
    z = geom.unit(np.asarray(at, float) - eye)
    x = geom.unit(np.cross(z, [0, 0, 1.0]))
    y = np.cross(z, x)
    u, v = np.meshgrid(np.arange(width), np.arange(height))
    ray = np.stack([(u - width / 2 + 0.5) / focal, (v - height / 2 + 0.5) / focal, np.ones(u.shape)], -1).reshape(-1, 3)
    d = geom.unit(ray) @ np.stack([x, y, z])
    t = np.full(len(d), 60.0)
    live = np.arange(len(d))
    for _ in range(160):
        s = f(eye + d[live] * t[live, None])
        t[live] += np.maximum(s, 0.004) * 0.9
        live = live[(s > 0.01) & (t[live] < far)]
        if not len(live):
            break
    hit = t < far
    return np.where(hit, t, 0.0), d, np.stack([x, y, z]), hit


def scan(name, *, noise=0.25, voxel=1.0, views=26, seed=1, clutter=True, table=True, blind=None, size=(320, 240)):
    """The object on its table as a depth scanner would give it: an open mesh in metres, Y up, turned and off centre.
    Returns the mesh, its colours, and the matrix that takes it back to the exact object in millimetres."""
    rng = np.random.default_rng(seed)
    thing = SHAPES[name]

    def world(p):
        d = thing(p)
        if clutter:
            d = np.minimum(d, box(p, (74, 40, 9), (9, 7, 9), 1))
        return np.minimum(d, p[..., 2]) if table else d

    width, height = size
    focal = width * 0.92
    lo, hi = np.array([-105, -108, -6.0]), np.array([105, 100, 112.0])
    n = np.ceil((hi - lo) / voxel).astype(int)
    shape = tuple(n)
    dist, weight = np.zeros(shape, np.float32), np.zeros(shape, np.float32)
    grid = np.stack(np.meshgrid(*[lo[k] + voxel * (np.arange(n[k]) + 0.5) for k in range(3)], indexing="ij"), -1).reshape(-1, 3)
    trunc = 3.5 * voxel
    for k in range(views):
        a = 2 * np.pi * k / views * 2 + rng.normal(0, 0.05)
        if blind is not None and abs((a - blind + np.pi) % (2 * np.pi) - np.pi) < 0.9:
            continue
        up = 0.42 if k < views // 2 else 1.05
        eye = np.array([np.cos(a) * np.cos(up), np.sin(a) * np.cos(up), np.sin(up)]) * 250 + [0, 0, 42]
        t, d, axes, hit = look(world, eye, (0, 0, 40), width, height, focal, 520)
        p = eye + d * t[:, None]
        facing = np.zeros(len(d))
        facing[hit] = -(slope(world, p[hit]) * d[hit]).sum(1)
        depth = t * (d @ axes[2])
        depth = depth + rng.normal(0, 1, len(d)) * noise * (1 + 1.5 * (1 - np.clip(facing, 0, 1)) ** 2)
        depth[(facing < 0.22) | (rng.random(len(d)) < 0.03) | ~hit] = 0
        depth = depth.reshape(height, width)
        q = (grid - eye) @ axes.T
        with np.errstate(divide="ignore", invalid="ignore"):
            u = np.floor(q[:, 0] / q[:, 2] * focal + width / 2).astype(int)
            v = np.floor(q[:, 1] / q[:, 2] * focal + height / 2).astype(int)
        ok = (u >= 0) & (u < width) & (v >= 0) & (v < height)
        s = np.zeros(len(q), np.float32)
        s[ok] = depth[v[ok], u[ok]]
        ok &= s > 0
        gap = s - q[:, 2]
        ok &= gap > -trunc
        value = np.clip(gap / trunc, -1, 1)
        flat_d, flat_w = dist.reshape(-1), weight.reshape(-1)
        flat_d[ok] += value[ok]
        flat_w[ok] += 1
    seen = weight > 1.5
    field = np.where(seen, -dist / np.maximum(weight, 1), 0)
    if clutter:                                             # islands in the air, as flying pixels leave
        for _ in range(7):
            c = rng.uniform([-50, -50, 70], [50, 50, 108])
            i = np.floor((c - lo) / voxel).astype(int)
            s = slice(i[0] - 4, i[0] + 5), slice(i[1] - 4, i[1] + 5), slice(i[2] - 4, i[2] + 5)
            g = np.stack(np.meshgrid(*[np.arange(-4, 5)] * 3, indexing="ij"), -1)
            if (field[s] < 0).all() and field[s].shape == (9, 9, 9):
                field[s] = np.maximum(field[s], (1.8 + rng.random() - _len(g.astype(float))) / 3.5)
    cells = np.ones(tuple(n - 1), bool)
    for x in (0, 1):
        for y in (0, 1):
            for z in (0, 1):
                cells &= seen[x:n[0] - 1 + x, y:n[1] - 1 + y, z:n[2] - 1 + z]
    P, F = geom.iso_surface(field, where=cells)
    P = lo + (P + 0.5) * voxel
    P, F, _ = geom.compact(P, F)
    N = geom.vertex_normals(P, F)
    C = np.where((np.abs(P[:, 2]) < 2 * voxel)[:, None] & (N[:, 2:] > 0.8), (120, 120, 118), paint(name, P, N)) + rng.normal(0, 5, (len(P), 3))
    # turned about the upright axis, moved, Y up and in metres, as phone and depth-camera apps write it
    turn = 0.7
    R = np.array([[np.cos(turn), -np.sin(turn), 0], [np.sin(turn), np.cos(turn), 0], [0, 0, 1.0]])
    Y = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0.0]])       # z up -> y up
    M = np.eye(4)
    M[:3, :3] = Y @ R / 1000
    M[:3, 3] = [0.31, -0.12, -0.9]
    return P @ M[:3, :3].T + M[:3, 3], F, np.clip(C, 0, 255).astype(np.uint8), np.linalg.inv(M)


# ----------------------------------------------------------------------------------------------------------- measuring
class Judge:
    """Distances between a result and the exact surface, both ways, in millimetres."""

    def __init__(self, name, step=0.8, count=60_000):
        self.name, (self.P, self.F) = name, truth(name, step)
        self.near = geom.Closest(self.P, self.F)
        self.points, self.face, _ = geom.sample(self.P, self.F, count)
        self.normals = self.near.normals[self.face]
        self.count = count

    def of(self, P, F):
        there, _, _ = self.near.query(geom.sample(P, F, self.count)[0])
        back, _, _ = geom.Closest(P, F).query(self.points)
        rms = lambda d: float(np.sqrt((np.minimum(d, 50) ** 2).mean()))
        return {"mean": float(there.mean()), "p95": float(np.quantile(there, .95)), "max": float(there.max()), "rms": rms(there),
                "missing_mean": float(back.mean()), "missing_p95": float(np.quantile(back, .95)), "missing_max": float(back.max()),
                "covered": float((back < 1.5).mean())}


def quick(name="dog", *, step=2.0, noise=0.15, seed=4):
    """A scan in a moment, without cameras: the exact surface with noise, an unseen underside and two holes, on a table
    with a box beside it and crumbs in the air. In metres, Y up, like :func:`scan`."""
    rng = np.random.default_rng(seed)
    P, F = truth(name, step)
    N = geom.vertex_normals(P, F)
    c, n = P[F].mean(1), geom.face_normals(P, F)
    top = P[P[:, 2].argmax()]
    half = 0.5 * P[:, 2].max()
    side = P[np.where(np.abs(P[:, 2] - half) < 3 * step, P[:, 0], -np.inf).argmax()]
    keep = ~((c[:, 2] < 1.2 * step) & (n[:, 2] < -0.5)) & (np.linalg.norm(c - top, axis=1) > 3.2 * step) & (np.linalg.norm(c - side, axis=1) > 4 * step)
    parts = [(P + N * rng.normal(0, noise, (len(P), 1)), F[keep])]
    x = np.arange(-100, 101, 2.5 * step)
    gx, gy = np.meshgrid(x, x, indexing="ij")
    T = np.stack([gx.ravel(), gy.ravel(), rng.normal(0, noise, gx.size)], 1)
    i = (np.arange(len(x) - 1)[:, None] * len(x) + np.arange(len(x) - 1)[None]).ravel()
    G = np.concatenate([np.stack([i, i + len(x), i + len(x) + 1], 1), np.stack([i, i + len(x) + 1, i + 1], 1)])
    under = np.abs(SHAPES[name](np.concatenate([T[G].mean(1)[:, :2], np.full((len(G), 1), 1.0)], 1)) - 0) < 0
    under |= SHAPES[name](np.concatenate([T[G].mean(1)[:, :2], np.full((len(G), 1), 1.0)], 1)) < step
    parts.append((T, G[~under]))
    for centre, r in (((82, 60, 9), 7), ((30, 40, 104), 1.6), ((-44, 30, 98), 1.4)):
        g = np.linspace(-1.4, 1.4, 12)
        B, H = geom.iso_surface(1 - np.sqrt(sum(a ** 2 for a in np.meshgrid(g, g, g, indexing="ij"))))
        parts.append(((B * (g[1] - g[0]) - 1.4) * r + centre, H))
    at, Ps, Fs = 0, [], []
    for q, f in parts:
        Ps.append(q)
        Fs.append(f + at)
        at += len(q)
    P, F, _ = geom.compact(np.concatenate(Ps), np.concatenate(Fs))
    C = np.where((np.abs(P[:, 2]) < 1.5)[:, None], (120, 120, 118), paint(name, P, None))
    M = np.eye(4)
    turn = 0.7
    M[:3, :3] = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0.0]]) @ np.array([[np.cos(turn), -np.sin(turn), 0], [np.sin(turn), np.cos(turn), 0], [0, 0, 1.0]]) / 1000
    M[:3, 3] = [0.31, -0.12, -0.9]
    return P @ M[:3, :3].T + M[:3, 3], F, np.clip(C, 0, 255).astype(np.uint8), np.linalg.inv(M)
