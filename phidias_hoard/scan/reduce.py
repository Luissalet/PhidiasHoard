"""Fewer triangles where the shape does not need them: many edges collapse at once, always the cheapest around, each to
the point that stays closest to the planes it replaces. The topology never changes."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix

from . import geom

_PAIR = [(0, 0), (0, 1), (0, 2), (0, 3), (1, 1), (1, 2), (1, 3), (2, 2), (2, 3), (3, 3)]


def _quadrics(P, F, n):
    c = geom.cross_of(P, F)
    area = np.linalg.norm(c, axis=1) / 2
    N = geom.unit(c)
    plane = np.concatenate([N, -(N * P[F[:, 0]]).sum(1, keepdims=True)], 1)
    q = np.stack([plane[:, i] * plane[:, j] for i, j in _PAIR], 1) * area[:, None] / 3
    # an open border holds its place: a wall across the face along every border edge
    e, inverse, count = geom.edge_table(F, n)
    half = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    rows = np.flatnonzero(count[inverse] == 1)
    face = rows % len(F)
    along = P[half[rows, 1]] - P[half[rows, 0]]
    wall = geom.unit(np.cross(along, N[face]))
    wp = np.concatenate([wall, -(wall * P[half[rows, 0]]).sum(1, keepdims=True)], 1)
    wq = np.stack([wp[:, i] * wp[:, j] for i, j in _PAIR], 1) * (along * along).sum(1)[:, None] * 3
    out = np.zeros((n, 11))
    for k in range(10):
        for j in range(3):
            out[:, k] += np.bincount(F[:, j], q[:, k], minlength=n)
        for j in range(2):
            out[:, k] += np.bincount(half[rows, j], wq[:, k], minlength=n)
    for j in range(3):
        out[:, 10] += np.bincount(F[:, j], area / 3, minlength=n)
    return out


def _cost(q, p):
    x, y, z = p[:, 0], p[:, 1], p[:, 2]
    total = q[:, 0] * x * x + q[:, 4] * y * y + q[:, 7] * z * z + q[:, 9]
    total += 2 * (x * (q[:, 1] * y + q[:, 2] * z + q[:, 3]) + y * (q[:, 5] * z + q[:, 6]) + q[:, 8] * z)
    return np.maximum(total, 0)


def _best(q, u, v):
    """The point of least error for every edge, or the best of its ends and middle where that point runs away."""
    M = np.stack([q[:, [0, 1, 2]], q[:, [1, 4, 5]], q[:, [2, 5, 7]]], 1)
    mid = 0.5 * (u + v)
    trace = np.maximum(np.trace(M, axis1=1, axis2=2), 1e-300) * 1e-3
    M = M + trace[:, None, None] * np.eye(3)               # flat places keep to the middle
    x = np.linalg.solve(M, (-q[:, [3, 6, 8]] + trace[:, None] * mid)[..., None])[..., 0]
    near = np.isfinite(x).all(1) & (np.linalg.norm(x - mid, axis=1) < np.linalg.norm(u - v, axis=1))
    options = np.stack([np.where(near[:, None], x, mid), mid, u, v])
    return options[np.stack([_cost(q, o) for o in options]).argmin(0), np.arange(len(u))]


def _strain(P, moved, F, rows, dead, hit, u, v, x):
    """How far every collapse moves the surface: its old points to the new faces and the new point to the old ones."""
    def least(q, T, rows):
        t, which = T[F[rows]], hit[rows]
        d = ((geom.closest_on_triangles(q[which], t[:, 0], t[:, 1], t[:, 2]) - q[which]) ** 2).sum(1)
        out = np.full(len(q), np.inf)
        np.minimum.at(out, which, d)
        return out
    ends = np.maximum(least(P[u], moved, rows), least(P[v], moved, rows))
    return np.sqrt(np.maximum(ends, least(x, P, np.r_[rows, dead])))


def reduce(P, F, *, error: float, faces: int = 0, rounds: int = 200, progress=None):
    """Collapse until the next step would take the surface further than ``error`` from the planes it replaces, or only
    ``faces`` are left."""
    P, F = P.copy(), F.copy()
    Q = _quadrics(P, F, len(P))
    idle, rng = 0, np.random.default_rng(5)
    stubborn = np.ones(len(P))
    start, limit = len(F), error * error
    for turn in range(rounds):
        n, m = len(P), len(F)
        if faces and m <= faces:
            break
        e, inverse, count = geom.edge_table(F, n)
        u, v = e[:, 0], e[:, 1]
        q, pu, pv = Q[u] + Q[v], P[u], P[v]
        cost = np.minimum(np.minimum(_cost(q, pu), _cost(q, pv)), _cost(q, 0.5 * (pu + pv)))
        height = cost / np.maximum(q[:, 10], 1e-300)        # mean squared distance to the planes gathered so far
        ok = height <= limit
        rim = np.zeros(n, bool)
        rim[e[count == 1]] = True
        ok &= ~(rim[u] & rim[v] & (count == 2))
        if not ok.any():
            break
        # by classes of cost, drawn at random within each: a strict order would let very few go at a time
        rank = np.floor(2 * np.log2((height + 1e-4 * limit) * stubborn[u] * stubborn[v])) + rng.random(len(e))
        place = np.empty(len(rank))
        place[np.argsort(rank, kind="stable")] = np.arange(len(rank))
        place[~ok] = np.inf
        low = np.full(n, np.inf)
        np.minimum.at(low, u, place)
        np.minimum.at(low, v, place)
        around = low.copy()
        np.minimum.at(around, u, low[v])
        np.minimum.at(around, v, low[u])
        go = np.flatnonzero(ok & (place == around[u]) & (place == around[v]))
        if faces:
            go = go[np.argsort(place[go])][:max((m - faces + 1) // 2, 1)]
        # the two ends may share only the points across the edge, or the surface would pinch
        A = csr_matrix((np.ones(2 * len(e)), (np.r_[u, v], np.r_[v, u])), shape=(n, n))
        shared = np.asarray(A[u[go]].multiply(A[v[go]]).sum(1)).reshape(-1)
        fine = shared == count[go]
        stubborn[u[go[~fine]]] *= 8
        go = go[fine]
        if not len(go):
            if stubborn.max() > 1e12:
                break
            continue
        x = _best(q[go], P[u[go]], P[v[go]])
        moved = P.copy()
        moved[u[go]] = moved[v[go]] = x
        edge_of = np.full(n, -1)
        edge_of[u[go]] = edge_of[v[go]] = np.arange(len(go))
        touch = edge_of[F]
        hit = touch.max(1)
        ends = (touch >= 0).sum(1)
        rows, dead = np.flatnonzero(ends == 1), np.flatnonzero(ends == 2)
        old, new = geom.cross_of(P, F[rows]), geom.cross_of(moved, F[rows])
        a0, a1 = np.linalg.norm(old, axis=1), np.linalg.norm(new, axis=1)
        widest = lambda t: np.stack([((t[:, i] - t[:, (i + 1) % 3]) ** 2).sum(1) for i in range(3)]).max(0)
        fan = np.stack([np.bincount(hit[rows], old[:, k], minlength=len(go)) for k in range(3)], 1)
        turned = (geom.unit(fan)[hit[rows]] * new).sum(1) < 0.1 * a1
        turned |= ((old * new).sum(1) < 0.3 * a0 * a1) & (a0 > 0.1 * widest(P[F[rows]]))     # slivers have no say
        thin = (a1 < 0.02 * widest(moved[F[rows]])) & (a1 < a0 * 0.5)
        strain = _strain(P, moved, F, rows, dead, hit, u[go], v[go], x)
        bad = strain > error * 0.7
        bad[hit[rows[turned | thin]]] = True
        stubborn[u[go[bad]]] *= 8
        go, x = go[~bad], x[~bad]
        if not len(go):
            if stubborn.max() > 1e12:
                break
            continue
        P[u[go]] = x
        Q[u[go]] = q[go]
        target = np.arange(n)
        target[v[go]] = u[go]
        F = target[F]
        F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0])]
        P, F, keep = geom.compact(P, F)
        Q, stubborn = Q[keep], np.maximum(stubborn[keep] * 0.7, 1)
        if progress:
            progress(min(0.99, turn / 60))
        idle = idle + 1 if len(go) * 2 < m * 0.004 else 0
        if idle > 4 and not faces:
            break
    return P, F
