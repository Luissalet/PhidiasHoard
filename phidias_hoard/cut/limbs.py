"""Where a figure comes apart well.

From the thickest place of the body, rings are drawn at equal distances along the surface: they run down every arm, leg,
tail or spear. Where a ring is shorter than the ones before and after it there is a neck, and where a limb leaves the body
its first whole ring is its root. Both are places where a cut is small, hides well and takes the limb off in one piece."""

from __future__ import annotations

from typing import Any, Callable, Optional

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra

from . import section
from .solid import unpack, winding_grid


def _heart(P: np.ndarray, F: np.ndarray, cells: int = 72) -> tuple[np.ndarray, float]:
    """The centre and radius of the largest ball that fits inside."""
    voxel = float(np.ptp(P, axis=0).max()) / cells
    grid, lo = winding_grid(P, F, voxel)
    d = ndimage.distance_transform_edt(grid)
    at = np.unravel_index(int(np.argmax(ndimage.gaussian_filter(d, 1.0))), d.shape)
    return lo + (np.asarray(at) + 0.5) * voxel, float(d[at]) * voxel


def _split_long(P: np.ndarray, F: np.ndarray, longest: float, rounds: int = 6):
    """Triangles with an edge longer than ``longest`` cut in the middle, so distances along the surface mean something."""
    for _ in range(rounds):
        e = P[np.roll(F, -1, 1)] - P[F]
        size = np.linalg.norm(e, axis=2)
        if not (size > longest).any():
            break
        n = len(P)
        a, b = F, np.roll(F, -1, 1)
        key = np.minimum(a, b).astype(np.int64) * n + np.maximum(a, b)
        uniq, inv = np.unique(key[size > longest], return_inverse=True)
        mid = 0.5 * (P[uniq // n] + P[uniq % n])
        where = np.full(F.shape, -1, np.int64)
        where[size > longest] = n + inv
        P = np.vstack([P, mid])
        cut = (where >= 0).sum(1)
        out = [F[cut == 0]]
        one = np.flatnonzero(cut == 1)
        if len(one):
            k = np.argmax(where[one] >= 0, 1)
            f, w = F[one], where[one, k]
            r = np.arange(len(one))
            v0, v1, v2 = f[r, k], f[r, (k + 1) % 3], f[r, (k + 2) % 3]
            out += [np.stack([v0, w, v2], 1), np.stack([w, v1, v2], 1)]
        two = np.flatnonzero(cut == 2)
        if len(two):
            k = np.argmin(where[two] >= 0, 1)                # the edge that stays: k -> k+1
            f, r = F[two], np.arange(len(two))
            v0, v1, v2 = f[r, k], f[r, (k + 1) % 3], f[r, (k + 2) % 3]
            w1, w2 = where[two, (k + 1) % 3], where[two, (k + 2) % 3]
            out += [np.stack([v0, v1, w1], 1), np.stack([v0, w1, w2], 1), np.stack([w2, w1, v2], 1)]
        three = np.flatnonzero(cut == 3)
        if len(three):
            f, w = F[three], where[three]
            out += [np.stack([f[:, 0], w[:, 0], w[:, 2]], 1), np.stack([w[:, 0], f[:, 1], w[:, 1]], 1),
                    np.stack([w[:, 2], w[:, 1], f[:, 2]], 1), w]
        F = np.vstack(out)
    return P, F


def _rings(P: np.ndarray, F: np.ndarray, f: np.ndarray, h: float) -> dict[str, np.ndarray]:
    """The closed lines where ``f`` crosses each multiple of ``h``: their length, middle, area with direction, and which
    ring of the level before each one hangs from (-1 for the first)."""
    n = len(P)
    order = np.argsort(f[F], axis=1, kind="stable")
    V = np.take_along_axis(F, order, 1)
    f0, f1, f2 = f[V].T
    lo, hi = np.floor(f0 / h).astype(int) + 1, np.floor(f2 / h).astype(int)
    count = np.maximum(hi - lo + 1, 0)
    t = np.repeat(np.arange(len(F)), count)
    k = lo[t] + (np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count))
    level = k * h
    low = level <= f1[t]

    def cross(a, b):
        w = ((level - f[a]) / np.maximum(f[b] - f[a], 1e-12))[:, None]
        return P[a] * (1 - w) + P[b] * w

    a0, a2 = V[t, 0], V[t, 2]
    b0, b1 = np.where(low, V[t, 0], V[t, 1]), np.where(low, V[t, 1], V[t, 2])
    X, Y = cross(a0, a2), cross(b0, b1)
    span = int(k.max()) + 2 if len(k) else 1
    edge = lambda a, b: np.minimum(a, b).astype(np.int64) * n + np.maximum(a, b)     # noqa: E731
    ids, inv = np.unique(np.r_[edge(a0, a2) * span + k, edge(b0, b1) * span + k], return_inverse=True)
    i, j = inv[:len(t)], inv[len(t):]
    count_r, lab = connected_components(coo_matrix((np.ones(len(i), bool), (i, j)), shape=(len(ids), len(ids))), directed=False)
    seg = lab[i]
    size = np.linalg.norm(Y - X, axis=1)
    length = np.bincount(seg, weights=size, minlength=count_r).astype(float)     # with no rings it counts in whole numbers
    middle = np.stack([np.bincount(seg, weights=size * 0.5 * (X[:, c] + Y[:, c]), minlength=count_r) for c in range(3)], 1).astype(float)
    middle /= np.maximum(length, 1e-12)[:, None]
    # every segment turns the same way round: the side of the triangle where f grows is to its left
    N = np.cross(P[F[t, 1]] - P[F[t, 0]], P[F[t, 2]] - P[F[t, 0]])
    grow = P[a2] - P[a0]
    turn = np.sign(np.einsum("ij,ij->i", np.cross(N, Y - X), grow))
    A = 0.5 * np.cross(X - middle[seg], Y - middle[seg]) * turn[:, None]
    area = np.stack([np.bincount(seg, weights=A[:, c], minlength=count_r) for c in range(3)], 1)
    ring_level = np.zeros(count_r, int)
    ring_level[seg] = k
    # who hangs from whom: strips of surface between two levels, found from the points inside them
    band = np.floor(f / h).astype(int)
    a, b = F.reshape(-1), np.roll(F, -1, 1).reshape(-1)
    same = band[a] == band[b]
    strips, strip = connected_components(coo_matrix((np.ones(same.sum(), bool), (a[same], b[same])), shape=(n, n)), directed=False)
    node_ring = np.zeros(len(ids), int)
    node_ring[i], node_ring[j] = seg, seg
    e = ids // span
    kk = (ids % span).astype(int)
    p, q = (e // n).astype(int), (e % n).astype(int)
    swap = f[p] > f[q]
    p, q = np.where(swap, q, p), np.where(swap, p, q)        # f grows from p to q
    parent = np.full(count_r, -1)
    straight = band[p] < kk - 1                              # the edge jumped a whole band: the ring before is on it
    if straight.any():
        want = e[straight] * span + kk[straight] - 1
        at = np.searchsorted(ids, want)
        ok = (at < len(ids)) & (ids[np.minimum(at, len(ids) - 1)] == want)
        parent[node_ring[straight][ok]] = node_ring[at[ok]]
    upper = {}                                               # strip -> the ring that opens it
    into = band[q] == kk
    for s, r in zip(strip[q[into]].tolist(), node_ring[into].tolist()):
        upper.setdefault(s, set()).add(r)
    below = band[p] == kk - 1
    several = np.zeros(count_r, bool)
    for r, s in set(zip(node_ring[below].tolist(), strip[p[below]].tolist())):
        opens = upper.get(s)
        if opens:
            several[r] |= len(opens) > 1                     # two limbs meet again here (a hand on a hip)
            if parent[r] < 0:
                parent[r] = min(opens)
    return {"level": ring_level, "length": length, "middle": middle, "area": area, "parent": parent, "meets": several}


def suggest(body, *, light_body=None, progress: Optional[Callable[[float], None]] = None, smallest: float = 0.004) -> list[dict[str, Any]]:
    """Cuts worth making, best first: ``{point, normal, area, neck, volume, share}``. ``neck`` is how much thinner the place is
    than what it joins (0 to 1) and ``share`` how much of the figure comes off."""
    base = light_body if light_body is not None else body
    u = unpack(base)
    P, F = u["P"], u["F"]
    extent = float(np.ptp(P, axis=0).max())
    P, F = _split_long(P, F, extent / 45)
    heart, radius = _heart(P, F)
    near = np.linalg.norm(P - heart, axis=1)
    a, b = F.reshape(-1), np.roll(F, -1, 1).reshape(-1)
    w = np.linalg.norm(P[a] - P[b], axis=1) + 1e-9
    graph = coo_matrix((w, (a, b)), shape=(len(P), len(P))).tocsr()
    graph = graph.maximum(graph.T)
    seeds = np.flatnonzero(near <= max(radius * 1.25, float(near.min()) * 1.05))
    f = dijkstra(graph, directed=False, indices=seeds, min_only=True)
    f[~np.isfinite(f)] = 0
    for _ in range(3):                                       # the graph walks in steps: soften them
        deg = np.asarray((graph > 0).sum(1)).ravel()
        f = 0.5 * f + 0.5 * np.asarray((graph > 0).astype(float) @ f).ravel() / np.maximum(deg, 1)
    h = max(extent / 170, 0.35)
    rings = _rings(P, F, f, h)
    if progress:
        progress(0.35)
    count = len(rings["level"])
    if not count:
        return []
    size = np.linalg.norm(rings["area"], axis=1)
    parent = rings["parent"]
    order = np.argsort(rings["level"], kind="stable")
    children = [[] for _ in range(count)]
    for r in order:
        if parent[r] >= 0:
            children[parent[r]].append(int(r))
    # biggest section and reach of everything that hangs from each ring
    top, reach = size.copy(), np.zeros(count)
    for r in order[::-1]:
        for c in children[r]:
            top[r] = max(top[r], top[c])
            reach[r] = max(reach[r], reach[c] + h)
    total = float(body.volume())
    found: list[dict[str, Any]] = []
    floor = np.pi * (extent * 0.004) ** 2
    for r in order:
        kids = [c for c in children[r] if reach[c] > extent * 0.03]
        starts = kids if (len(kids) > 1 or parent[r] < 0) else []
        if parent[r] < 0 and not kids:
            continue
        if parent[r] < 0 and len(kids) <= 1:
            starts = [int(r)]
        for s in starts:                                     # one limb: a chain of rings until it branches or ends
            chain = [s]
            while True:
                nxt = [c for c in children[chain[-1]] if reach[c] > extent * 0.02 or len(children[chain[-1]]) == 1]
                if len(nxt) != 1:
                    break
                chain.append(nxt[0])
            A = ndimage.median_filter(size[chain], 3, mode="nearest") if len(chain) > 2 else size[chain]
            A = ndimage.gaussian_filter1d(A, 1.0, mode="nearest")
            beyond = max([top[c] for c in children[chain[-1]]], default=0.0)
            before = float(size[r]) if parent[r] >= 0 else float(A.max())
            left = np.maximum.accumulate(np.r_[before if len(kids) > 1 else A[0], A])[1:]
            right = np.maximum.accumulate(np.r_[beyond, A[::-1]])[1:][::-1]
            depth = 1 - A / np.maximum(np.minimum(left, right), 1e-9)
            picks = []
            for k in range(len(chain)):
                lo, hi = max(k - 3, 0), min(k + 4, len(chain))
                if A[k] <= A[lo:hi].min() + 1e-9 and depth[k] > 0.22 and A[k] > floor:
                    picks.append((k, float(depth[k]), "neck"))
            if len(kids) > 1 or parent[r] < 0:               # the root of the limb
                k = min(2, len(chain) - 1)
                ratio = 1 - A[k] / max(before, 1e-9)
                if ratio > 0.3 and A[k] > floor and reach[s] > 1.1 * np.sqrt(A[k] / np.pi):
                    picks.append((k, float(ratio) * 0.8, "root"))
            kept: list[tuple[int, float, str]] = []          # along a straight rod every ring is "thin": one is enough
            for k, neck, why in sorted(picks, key=lambda p: (-p[1] if p[2] == "neck" else 0, A[p[0]])):
                if all(A[min(k, o):max(k, o) + 1].max() > 1.35 * max(A[k], A[o]) or max(A[k], A[o]) > 1.6 * min(A[k], A[o]) for o, _, _ in kept):
                    kept.append((k, neck, why))
            for k, neck, why in kept:
                ring = chain[k]
                normal = rings["area"][ring] / max(size[ring], 1e-9)
                found.append({"point": rings["middle"][ring], "normal": normal, "neck": neck, "why": why, "ring": int(ring),
                              "reach": float(reach[ring]), "meets": bool(rings["meets"][ring])})
    out: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []                          # good places that do not come apart on their own
    for n, c in enumerate(sorted(found, key=lambda c: -c["neck"])):
        if progress:
            progress(0.35 + 0.65 * n / max(len(found), 1))
        r = np.sqrt(np.linalg.norm(size[c["ring"]]) / np.pi)
        try:
            frame, region = section.thinnest(base, c["point"], c["normal"], reach=max(0.6 * r, h), tilt=28)
        except ValueError:
            continue
        if any(np.linalg.norm(frame.o - o["point"]) < 0.9 * np.sqrt(max(region.area, o["area"]) / np.pi) + h for o in out + held):
            continue
        one = {"point": frame.o, "normal": frame.n, "area": region.area, "neck": c["neck"], "why": c["why"], "reach": c["reach"]}
        blade = _blade(base, frame, region)
        cut = _apart(base, [(frame, region, blade)])
        if cut is None:
            held.append({**one, "_blade": (frame, region, blade)})
            continue
        less, more = cut
        share = less / max(less + more, 1e-9)
        if share >= smallest:
            out.append({**one, "volume": share * total, "share": share, "with": []})
    return out + _together(base, held, total, smallest)


def _together(base, held: list[dict[str, Any]], total: float, smallest: float) -> list[dict[str, Any]]:
    """Two feet on one base, both hands on a sword: places that only come apart when they are cut at the same time."""
    out: list[dict[str, Any]] = []
    left = list(held)
    while len(left) > 1:
        if _apart(base, [c["_blade"] for c in left]) is None:
            break
        group = list(left)
        for c in sorted(left, key=lambda c: c["neck"]):      # drop the ones that are not needed, the worst first
            rest = [o for o in group if o is not c]
            if len(rest) > 1 and _apart(base, [o["_blade"] for o in rest]) is not None:
                group = rest
        less, more = _apart(base, [c["_blade"] for c in group])
        share = less / max(less + more, 1e-9)
        if share >= smallest:
            lead = {k: v for k, v in group[0].items() if k != "_blade"}
            out.append({**lead, "neck": float(np.mean([c["neck"] for c in group])), "volume": share * total, "share": share,
                        "with": [{k: v for k, v in c.items() if k != "_blade"} for c in group[1:]]})
        left = [c for c in left if not any(c is o for o in group)]
    return out


def _blade(base, frame, region):
    from .cutters import local_blade
    others = [r for r in section.regions(base, frame) if np.linalg.norm(r.centre - region.centre) > 1e-6]
    return local_blade(frame, region, others)


def _apart(base, cuts: list[tuple]) -> Optional[tuple[float, float]]:
    """The volumes on the two sides of the first cut once all are made, or None when something still holds them together."""
    from .solid import kernel
    m3 = kernel()
    frame, region, _ = cuts[0]
    parts = m3.Manifold.batch_boolean([base] + [c[2] for c in cuts], m3.OpType.Subtract).decompose()
    sizes = sorted((p.volume() for p in parts), reverse=True)
    before = len(base.decompose())
    if len(sizes) <= before or len(sizes) < 2:
        return None
    side = [p for p in parts if p.volume() > 0]
    room = section.Room(region.polygons).widest()[0]
    at = frame.lift([room])[0]
    a = next((p for p in side if section.holds(p, at + 0.3 * frame.n)[0]), None)
    b = next((p for p in side if section.holds(p, at - 0.3 * frame.n)[0]), None)
    if a is None or b is None:
        return sizes[1], sizes[0]
    va, vb = a.volume(), b.volume()
    return (min(va, vb), max(va, vb))
