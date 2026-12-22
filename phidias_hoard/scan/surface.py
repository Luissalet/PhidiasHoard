"""A surface from points: directions agreed between neighbours, one equation solved on a grid for the inside of the
object, and its border drawn back onto the points. Also remakes a mesh that cannot be mended piece by piece."""

from __future__ import annotations

from typing import Callable

import numpy as np
from scipy import fft
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import breadth_first_order, connected_components, minimum_spanning_tree
from scipy.spatial import cKDTree

from . import geom

Say = Callable[[float], None]


def thin(P, step: float, *also):
    """One point per cell of ``step``: the mean of those inside, with the mean of whatever comes along."""
    q = np.floor((P - P.min(0)) / step).astype(np.int64)
    span = q.max(0) + 1
    _, inverse, count = np.unique((q[:, 0] * span[1] + q[:, 1]) * span[2] + q[:, 2], return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    mean = lambda A: np.stack([np.bincount(inverse, A[:, k].astype(float), minlength=len(count)) for k in range(A.shape[1])], 1) / count[:, None]
    return (mean(P), *[None if a is None else mean(a) for a in also])


def spacing(P) -> float:
    rng = np.random.default_rng(2)
    at = P[rng.choice(len(P), min(len(P), 20_000), replace=False)]
    return float(np.median(cKDTree(P).query(at, k=2, workers=-1)[0][:, 1]))


def lonely(P, k: int = 12, sigma: float = 3.0) -> np.ndarray:
    """Points further from their neighbours than the rest (a boolean per point)."""
    d = cKDTree(P).query(P, k=k + 1, workers=-1)[0][:, 1:].mean(1)
    mid = np.median(d)
    return d > mid + sigma * 1.4826 * np.median(np.abs(d - mid)) + mid


def normals(P, k: int = 18) -> np.ndarray:
    """Directions of a cloud, each from its neighbours, all turned to the same side along the smoothest path."""
    _, idx = cKDTree(P).query(P, k=min(k, len(P)), workers=-1)
    N = np.empty_like(P)
    for s in range(0, len(P), 200_000):
        Q = P[idx[s:s + 200_000]]
        C = Q - Q.mean(1, keepdims=True)
        N[s:s + 200_000] = np.linalg.eigh(np.einsum("nki,nkj->nij", C, C))[1][..., 0]
    rows = np.repeat(np.arange(len(P)), idx.shape[1] - 1)
    cols = idx[:, 1:].reshape(-1)
    cost = 1 - np.abs((N[rows] * N[cols]).sum(1)) + 1e-6
    graph = coo_matrix((cost, (rows, cols)), shape=(len(P), len(P))).tocsr()
    tree = minimum_spanning_tree(graph.maximum(graph.T))
    tree = tree + tree.T
    count, label = connected_components(tree, directed=False)
    parent, sign = np.arange(len(P)), np.ones(len(P), int)
    order = np.lexsort((P[:, 2], label))                    # every group starts at its highest point, which looks up
    for root in order[np.r_[np.flatnonzero(np.diff(label[order])), len(P) - 1]]:
        sequence, pred = breadth_first_order(tree, root, directed=False)
        rest = sequence[1:]
        parent[rest] = pred[rest]
        sign[rest] = np.where((N[rest] * N[pred[rest]]).sum(1) < 0, -1, 1)
        if N[root, 2] < 0:
            N[root] *= -1
            children = rest[pred[rest] == root]
            sign[children] *= -1
    return N * geom.tree_signs(parent, sign)[:, None]


def solve(P, N, area, step: float, *, hold: float = 1.0, turns: int = 18, say: Say | None = None):
    """The field that is one inside and zero outside whose change is best given by the directed points."""
    pad = 6
    lo = P.min(0) - pad * step
    shape = [fft.next_fast_len(int(n) + 1) - 1 for n in np.ceil((P.max(0) - lo) / step).astype(int) + pad]
    q = (P - lo) / step
    base = np.floor(q).astype(np.int64)
    part = q - base
    total = int(np.prod(shape))
    V = [np.zeros(total, np.float32) for _ in range(3)]
    S = np.zeros(total, np.float32)
    w0 = area / step ** 3
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = w0 * np.abs(1 - dx - part[:, 0]) * np.abs(1 - dy - part[:, 1]) * np.abs(1 - dz - part[:, 2])
                at = ((base[:, 0] + dx) * shape[1] + base[:, 1] + dy) * shape[2] + base[:, 2] + dz
                S += np.bincount(at, w, minlength=total).astype(np.float32)
                for k in range(3):
                    V[k] -= np.bincount(at, w * N[:, k], minlength=total).astype(np.float32)
    S = S.reshape(shape)
    b = np.zeros(shape, np.float32)
    for k in range(3):
        v = V[k].reshape(shape)
        for axis in range(3):                               # a light blur: the points are not a grid
            v = 0.5 * v + 0.25 * (np.roll(v, 1, axis) + np.roll(v, -1, axis))
        b += (np.roll(v, -1, k) - np.roll(v, 1, k)) / (2 * step)
    alpha = hold / step
    D = alpha * S
    b = -(b - 0.5 * D)
    eig = 0
    for k, n in enumerate(shape):
        e = (2 - 2 * np.cos(np.pi * np.arange(1, n + 1) / (n + 1))) / step ** 2
        eig = eig + e.reshape([-1 if j == k else 1 for j in range(3)])
    eig = eig.astype(np.float32)

    def apply(x):
        out = 6 * x
        for axis in range(3):
            x_ = np.moveaxis(x, axis, 0)
            o_ = np.moveaxis(out, axis, 0)
            o_[1:] -= x_[:-1]
            o_[:-1] -= x_[1:]
        return out / step ** 2 + D * x

    def loosen(r):
        return fft.idstn(fft.dstn(r, type=1, workers=-1) / eig, type=1, workers=-1).astype(np.float32)

    x = loosen(b)
    r = b - apply(x)
    z = loosen(r)
    p, rz = z.copy(), float((r * z).sum(dtype=np.float64))
    first = float(np.sqrt((b * b).sum(dtype=np.float64)))
    for turn in range(turns):
        Ap = apply(p)
        a = rz / max(float((p * Ap).sum(dtype=np.float64)), 1e-300)
        x += np.float32(a) * p
        r -= np.float32(a) * Ap
        if say:
            say((turn + 1) / turns)
        if float(np.sqrt((r * r).sum(dtype=np.float64))) < 1e-3 * first:
            break
        z = loosen(r)
        rz, old = float((r * z).sum(dtype=np.float64)), rz
        p = z + np.float32(rz / max(old, 1e-300)) * p
    near = np.minimum(np.round(q).astype(np.int64), np.array(shape) - 1)
    level = float(np.average(x[near[:, 0], near[:, 1], near[:, 2]], weights=area))
    return x, lo, min(max(level, 0.25), 0.75)


def settle(V, P, N, step: float, turns: int = 2, k: int = 14):
    """Draw the points of a surface onto the measured ones around them."""
    tree = cKDTree(P)
    for _ in range(turns):
        d, idx = tree.query(V, k=k, workers=-1)
        reach = np.maximum(d[:, 5], 0.6 * step)[:, None]
        w = np.exp(-(d / reach) ** 2)
        w /= np.maximum(w.sum(1, keepdims=True), 1e-300)
        c = np.einsum("nk,nkj->nj", w, P[idx])
        n = geom.unit(np.einsum("nk,nkj->nj", w, N[idx]))
        off = ((c - V) * n).sum(1)
        off = np.where(d[:, 0] < 2 * step, np.clip(off, -step, step), 0)
        V = V + off[:, None] * n
    return V


def from_points(P, N=None, *, detail: float | None = None, cells: int = 30_000_000, trim: float = 3.0, say: Say | None = None):
    """An open mesh over the points: where there were none, the surface is left out for the closing step to deal with."""
    P = np.asarray(P, np.float64)
    gap = spacing(P)
    step = detail or max(gap * 1.3, 1e-9)
    size = np.ptp(P, axis=0)
    step = max(step, float((np.prod(size + 12 * step) / cells) ** (1 / 3)))
    P, N = thin(P, step * 0.55, N)
    N = normals(P) if N is None else geom.unit(N)
    gap = spacing(P)
    d = cKDTree(P).query(P, k=7, workers=-1)[0][:, 6]
    area = np.pi * np.minimum(d, 4 * gap) ** 2 / 6.5
    field, lo, level = solve(P, N, area, step, say=say)
    V, F = geom.iso_surface(field, level)
    V = V * step + lo
    if trim:
        far = cKDTree(P).query(V, workers=-1)[0]
        F = F[~(far[F] > trim * max(step, gap)).any(1)]
        V, F, _ = geom.compact(V, F)
    V = settle(V, P, N, step)
    V, F = geom.tidy(V, F)
    return V, F, {"points": len(P), "step_mm": step}


def _refine(V, F):
    """Every triangle in four."""
    e, inverse, _ = geom.edge_table(F, len(V))
    mid = (len(V) + inverse).reshape(3, len(F)).T
    V = np.concatenate([V, 0.5 * (V[e[:, 0]] + V[e[:, 1]])])
    a, b, c = F.T
    x, y, z = mid.T
    return V, np.concatenate([np.stack(t, 1) for t in ((a, x, z), (x, b, y), (z, y, c), (x, y, z))])


def remake(P, F, *, step: float | None = None, extra: list[tuple[np.ndarray, np.ndarray]] | None = None, cells: int = 14_000_000, say: Say | None = None):
    """The same shape as one closed surface without crossings, open parts included: the inside is worked out from the
    whole object at once, so a large or winding opening gets a plain surface and not a lid with folds. Where there was
    surface, the new one is drawn onto it. ``extra`` are more directed points to respect (a mirrored half, a foot).
    Returns the mesh and, for every point, how much it is new (0: on the scan, 1: made up)."""
    edge = geom.edge_length(P, F)
    everything = np.concatenate([P, *(e[0] for e in extra or [])])
    size = np.ptp(everything, axis=0)
    step = max(step or 2.3 * float(np.sqrt(geom.face_areas(P, F).mean())), float((np.prod(size + 14 * edge) / cells) ** (1 / 3)))
    area = float(geom.face_areas(P, F).sum())
    count = int(np.clip(3.5 * area / step ** 2, 50_000, 3_000_000))
    Q, face, _ = geom.sample(P, F, count)
    N = geom.face_normals(P, F)[face]
    w = np.full(count, area / count)
    for q, n in extra or []:
        if len(q):
            Q, N, w = np.concatenate([Q, q]), np.concatenate([N, n]), np.concatenate([w, np.full(len(q), step * step)])
    field, lo, level = solve(Q, N, w, step, hold=2.0, say=say)
    V, G = geom.iso_surface(field, level)
    V = V * step + lo
    e, _, times = geom.edge_table(F, len(P))
    rim = np.zeros(len(P), bool)
    rim[e[times == 1]] = True
    edge_face = geom.spread(F, rim, 1)[F].any(1)
    near = geom.Closest(P, F)

    def draw(V):
        d, there, face = near.query(V, limit=2 * step)
        ok = np.isfinite(d)
        pull = np.where(ok, 1.0, 0.0)
        side = ok & edge_face[face]                          # past the border of the scan the pull fades out
        pull[side] = np.clip(1.6 - d[side] / (0.9 * step), 0, 1)
        return V + (there - V) * pull[:, None], 1 - pull

    V, new = draw(V)
    turns = int(np.clip(np.round(np.log2(step / edge) - 0.45), 0, 2)) if len(G) < 1_200_000 else 0
    for _ in range(turns):                                   # the grid was coarser than the scan: take its detail back
        V, G = _refine(V, G)
        V, new = draw(V)
    return V, G, new
