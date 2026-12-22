"""Closing openings: a first triangulation of the border, refined to the density around it and faired so that it follows
the surface without swelling; and the flat caps of a base."""

from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

from . import geom


# ------------------------------------------------------------------------------------------------------ triangulating
def loop_normal(Q: np.ndarray) -> np.ndarray:
    return geom.unit(np.cross(Q, np.roll(Q, -1, 0)).sum(0)) if len(Q) else np.zeros(3)


def join_rims(P: np.ndarray, loops: list[np.ndarray], reach: float = 0.6) -> list[np.ndarray]:
    """Two borders that face each other across a narrow gap (the shaft and the crown of a tower, both sides of a groove)
    are one opening in the shape of a ring, not two lids: tie them into a single border with a bridge between them."""
    loops = sorted(loops, key=len, reverse=True)
    size = lambda l: np.linalg.norm(P[l] - np.roll(P[l], -1, 0), axis=1).sum() / (2 * np.pi)
    facts = [(size(l), loop_normal(P[l] - P[l].mean(0)), cKDTree(P[l])) if len(l) >= 12 else None for l in loops]
    gone, out = set(), []
    for i, a in enumerate(loops):
        if i in gone:
            continue
        for j in range(i + 1, len(loops)):
            if j in gone or facts[i] is None or facts[j] is None:
                continue
            (ra, na, ta), (rb, nb, tb) = facts[i], facts[j]
            if na @ nb > -0.3 or min(ra, rb) < 0.35 * max(ra, rb):
                continue
            da, ia = tb.query(P[loops[i]])
            db, _ = ta.query(P[loops[j]])
            if max(da.mean(), db.mean()) > reach * min(ra, rb):
                continue
            k = int(np.argmin(da))
            first, second = np.roll(loops[i], -k), np.roll(loops[j], -int(ia[k]))
            a = np.concatenate([first, first[:1], second, second[:1]])
            gone.add(j)
            break
        out.append(a)
    return out


def ears(Q: np.ndarray, taken: set[tuple[int, int]] | None = None, ids: np.ndarray | None = None) -> np.ndarray:
    """Close a border in space with a disc of triangles, cutting the ear with the shortest diagonal first. ``taken`` are
    pairs that already share an edge outside and may not be joined again."""
    n = len(Q)
    normal = loop_normal(Q - Q.mean(0))
    before, after = np.roll(np.arange(n), 1), np.roll(np.arange(n), -1)
    alive = n
    cost = np.empty(n)

    def price(i):
        p, q = before[i], after[i]
        length = np.linalg.norm(Q[p] - Q[q])
        turn = np.cross(Q[i] - Q[p], Q[q] - Q[i]) @ normal
        size = np.linalg.norm(Q[i] - Q[p]) * np.linalg.norm(Q[q] - Q[i]) + 1e-300
        cost[i] = length * (1.0 if turn / size > -0.05 else 50.0)
        if alive > 3 and ((ids is not None and ids[p] == ids[q]) or (taken and (min(p, q), max(p, q)) in taken)):
            cost[i] = 1e200

    for i in range(n):
        price(i)
    out = []
    while alive > 2:
        i = int(np.argmin(cost))
        p, q = before[i], after[i]
        out.append((p, i, q))
        after[p], before[q] = q, p
        cost[i] = np.inf
        alive -= 1
        if alive == 2:
            break
        price(p)
        price(q)
    return np.asarray(out, np.int64).reshape(-1, 3)


def _area2(p, q, r):
    return (q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1]) - (q[..., 1] - p[..., 1]) * (r[..., 0] - p[..., 0])


def cap(Q: np.ndarray, loops: list[np.ndarray]) -> np.ndarray:
    """Fill flat outlines, counter-clockwise ones as areas and the clockwise ones inside them as holes."""
    area = [0.5 * np.sum(Q[l, 0] * np.roll(Q[l, 1], -1) - np.roll(Q[l, 0], -1) * Q[l, 1]) for l in loops]
    outer = sorted((k for k in range(len(loops)) if area[k] > 0), key=lambda k: area[k])
    inner: dict[int, list[np.ndarray]] = {k: [] for k in outer}
    for k in range(len(loops)):
        if area[k] < 0:
            home = next((o for o in outer if area[o] > -area[k] and _inside(Q[loops[o]], Q[loops[k][0]])), None)
            if home is not None:
                inner[home].append(loops[k])
    out = []
    for k in outer:
        ring = loops[k]
        for hole in sorted(inner[k], key=lambda h: -Q[h, 0].max()):
            ring = _bridge(Q, ring, hole)
        out.append(_clip_ears(Q, ring))
    return np.concatenate(out) if out else geom.EMPTY_F


def _inside(poly, point) -> bool:
    a, b = poly, np.roll(poly, -1, 0)
    rows = (a[:, 1] > point[1]) != (b[:, 1] > point[1])
    x = a[rows, 0] + (point[1] - a[rows, 1]) * (b[rows, 0] - a[rows, 0]) / (b[rows, 1] - a[rows, 1])
    return bool((x > point[0]).sum() % 2)


def _bridge(Q, ring, hole):
    start = int(np.argmax(Q[hole, 0]))
    m = Q[hole[start]]
    order = np.argsort(np.linalg.norm(Q[ring] - m, axis=1))
    a, b = Q[ring], Q[np.roll(ring, -1)]
    pick = int(order[0])
    for k in order[:400]:                                   # the nearest point of the outline that the hole can see
        t = Q[ring[k]]
        s1, s2 = _area2(m, t, a), _area2(m, t, b)
        s3, s4 = _area2(a, b, m), _area2(a, b, t)
        if not ((s1 * s2 < 0) & (s3 * s4 < 0)).any():
            pick = int(k)
            break
    return np.concatenate([ring[:pick + 1], np.roll(hole, -start), hole[start:start + 1], ring[pick:]])


def _clip_ears(Q, ring):
    n = len(ring)
    X = Q[ring]
    before, after = np.roll(np.arange(n), 1), np.roll(np.arange(n), -1)
    live = np.ones(n, bool)
    turn = _area2(X[before], X, X[after])
    out, at, tries, left = [], 0, 0, n
    while left > 3:
        p, q = before[at], after[at]
        ok = turn[at] > 0
        if ok:
            rest = np.flatnonzero(live & (turn <= 0))
            rest = rest[(rest != p) & (rest != q) & (rest != at)]
            if len(rest):
                R = X[rest]
                hit = (_area2(X[p], X[at], R) >= 0) & (_area2(X[at], X[q], R) >= 0) & (_area2(X[q], X[p], R) >= 0)
                same = (R == X[p]).all(1) | (R == X[q]).all(1) | (R == X[at]).all(1)
                ok = not (hit & ~same).any()
        if ok or tries > left:                              # nothing clean is left: cut the flattest and go on
            if not ok:
                alive = np.flatnonzero(live)
                at = int(alive[np.argmin(np.abs(turn[alive]))])
                p, q = before[at], after[at]
            out.append((ring[p], ring[at], ring[q]))
            live[at] = False
            left -= 1
            after[p], before[q] = q, p
            turn[p] = _area2(X[before[p]], X[p], X[after[p]])
            turn[q] = _area2(X[before[q]], X[q], X[after[q]])
            at, tries = q, 0
        else:
            at, tries = q, tries + 1
    at = int(np.flatnonzero(live)[0])
    out.append((ring[before[at]], ring[at], ring[after[at]]))
    return np.asarray(out, np.int64)


# ----------------------------------------------------------------------------------------------------------- refining
def split_long(P, F, longest: float, rounds: int = 60):
    """Halve edges longer than ``longest`` between two faces until none is left. The border stays as it is."""
    for _ in range(rounds):
        m = len(F)
        _, _, _, a, b = geom.face_pairs(F, len(P))
        fa, ka, fb, kb = a % m, a // m, b % m, b // m
        u, v = F[fa, ka], F[fa, (ka + 1) % 3]
        length = np.linalg.norm(P[u] - P[v], axis=1)
        far = length > longest
        if not far.any():
            break
        fa, ka, fb, kb, u, v, length = (x[far] for x in (fa, ka, fb, kb, u, v, length))
        rank = np.empty(len(length))
        rank[np.argsort(length, kind="stable")] = np.arange(len(length))
        top = np.full(m, -1.0)
        np.maximum.at(top, fa, rank)
        np.maximum.at(top, fb, rank)
        go = (top[fa] == rank) & (top[fb] == rank)
        fa, ka, fb, kb, u, v = (x[go] for x in (fa, ka, fb, kb, u, v))
        mid = len(P) + np.arange(len(u))
        P = np.concatenate([P, 0.5 * (P[u] + P[v])])
        ca, cb = F[fa, (ka + 2) % 3], F[fb, (kb + 2) % 3]
        F = F.copy()
        F[fa] = np.stack([u, mid, ca], 1)
        F[fb] = np.stack([v, mid, cb], 1)
        F = np.concatenate([F, np.stack([mid, v, ca], 1), np.stack([mid, u, cb], 1)])
    return P, F


def flip_edges(P, F, around, rounds: int = 12):
    """Turn edges between two faces whose opposite angles add up to more than half a turn. ``around`` are the faces
    outside, whose edges may not be made twice."""
    F = F.copy()
    n = len(P)
    e, _, _ = geom.edge_table(around, n)
    outside = e[:, 0] * n + e[:, 1]
    for _ in range(rounds):
        m = len(F)
        _, _, _, a, b = geom.face_pairs(F, n)
        fa, ka, fb, kb = a % m, a // m, b % m, b // m
        u, v, c, d = F[fa, ka], F[fa, (ka + 1) % 3], F[fa, (ka + 2) % 3], F[fb, (kb + 2) % 3]

        def angle(x):
            e, g = geom.unit(P[u] - P[x]), geom.unit(P[v] - P[x])
            return np.arccos(np.clip((e * g).sum(1), -1, 1))

        excess = angle(c) + angle(d) - np.pi
        good = (excess > 1e-3) & (c != d)
        if not good.any():
            break
        e, _, _ = geom.edge_table(F, n)
        have = np.r_[outside, e[:, 0] * n + e[:, 1]]
        want = np.minimum(c, d) * n + np.maximum(c, d)
        good &= ~np.isin(want, have)
        rank = np.where(good, excess, -1.0) + np.arange(len(excess)) * 1e-12
        top = np.full(m, -2.0)
        np.maximum.at(top, fa, rank)
        np.maximum.at(top, fb, rank)
        go = good & (top[fa] == rank) & (top[fb] == rank)
        _, once = np.unique(want[go], return_index=True)    # two flips may not make the same edge
        rows = np.flatnonzero(go)[once]
        if not len(rows):
            break
        F[fa[rows]] = np.stack([c[rows], u[rows], d[rows]], 1)
        F[fb[rows]] = np.stack([d[rows], v[rows], c[rows]], 1)
    return F


# ------------------------------------------------------------------------------------------------------------- fairing
def laplacian(P, F, n):
    """Edge weights that do not depend on how dense the mesh is (one over the length), rows adding up to one."""
    e, _, _ = geom.edge_table(F, n)
    w = 1 / np.maximum(np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1), 1e-9 + 1e-3 * geom.diagonal(P) / max(np.sqrt(len(P)), 1))
    W = coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    total = np.asarray(W.sum(1)).reshape(-1)
    return diags(1 / np.maximum(total, 1e-300)) @ W - diags((total > 0).astype(float))


def fair(P, F, free: np.ndarray, plate: bool, target=None, pull: float = 0.0):
    """Positions of the ``free`` points of least stretch (or of least bending, following the surface around them).
    ``target`` with ``pull`` per free point draws them towards given places."""
    ids = np.flatnonzero(free)
    if not len(ids):
        return P
    near = geom.spread(F, free, 2)
    rows = F[near[F].any(1)]
    L = laplacian(P, rows, len(P))
    use = np.flatnonzero(geom.spread(F, free, 1)) if plate else ids
    A = L[use]
    inner = A[:, ids].tocsc()
    fixed = np.where(free[:, None], 0, P)
    right = -(A @ fixed)
    M, b = ((inner.T @ inner).tocsc(), inner.T @ right) if plate else (-inner, -right)
    if target is not None:
        M = M + diags(np.asarray(pull, float))
        b = b + np.asarray(pull, float)[:, None] * target
    x = spsolve(M.tocsc(), b)
    out = P.copy()
    if np.isfinite(x).all():
        out[ids] = x.reshape(len(ids), 3)
    return out


def _surroundings(P, F, rims):
    """The rims and two rings of faces around them as a small mesh of its own: point ids, faces, and the way there."""
    rim = np.zeros(len(P), bool)
    for loop in rims:
        rim[loop] = True
    near = geom.spread(F, rim, 2)
    around = F[near[F].all(1)]
    ids = np.unique(np.concatenate([around.reshape(-1), *rims]))
    to = np.full(len(P), -1)
    to[ids] = np.arange(len(ids))
    return ids, to[around], to, rim


def _relax(X, R, S, step: float, *, held: int, swell: float, guide=None):
    """Refine a raw patch ``S`` to edges of about ``step`` and let its points settle. The first ``held`` points stay."""
    def fairly(X, S, plate, **more):
        return fair(X, np.concatenate([R, S]), np.arange(len(X)) >= held, plate, **more)

    for _ in range(3):
        S = flip_edges(X, S, R)
        X, S = split_long(X, S, step * 1.45)
        S = flip_edges(X, S, R)
        X = fairly(X, S, False)
    bent = fairly(X, S, True)
    for _ in range(2):
        S = flip_edges(bent, S, R)
        bent = fairly(bent, S, True)
    flat = fairly(bent, S, False)
    count, label = geom.face_components(S, len(X))
    piece = np.full(len(X), -1)
    piece[S] = label[:, None]
    piece[:held] = -1
    # what the other half shows, wherever it shows something; the rest of the patch bends to meet it
    known = np.zeros(len(X), bool)
    inner = np.arange(held, len(X))
    radius = np.sqrt(np.bincount(label, geom.face_areas(flat, S), minlength=count) / np.pi)
    shape = bent
    if guide is not None and len(inner):
        shape, normals = bent.copy(), geom.vertex_normals(bent, S)
        reach = np.maximum(0.8 * radius, 3 * step)[piece[inner]]
        for _ in range(6):
            d, there, face = guide.query(shape[inner])
            good = (d < reach) & ((guide.normals[face] * normals[inner]).sum(1) > 0.2)
            if not good.any():
                break
            shape = fairly(shape, S, False, target=there, pull=np.where(good, 3.0, 0.0))
            normals = geom.vertex_normals(shape, S)
        known[inner] = good & (guide.query(shape[inner])[0] < 2 * step)
    out, report = flat.copy(), []
    for k in range(count):
        rows, faces = piece == k, S[label == k]
        same = float(known[rows].mean()) if rows.any() else 0.0
        goal, most = (shape, 1.3) if same > 0.3 else (bent, swell)
        top = float(np.linalg.norm(goal[rows] - flat[rows], axis=1).max()) if rows.any() else 0.0
        part = min(1.0, most * radius[k] / max(top, 1e-12))
        out[rows] = flat[rows] + (goal[rows] - flat[rows]) * part
        report.append({"radius": float(radius[k]), "faces": int(len(faces)), "rise": top * part, "held": bool(part < 0.999), "mirrored": round(same, 3),
                       "at": X[np.unique(faces)].mean(0).tolist()})
    return out, S, report


def _put_back(P, F, ids, held, X, S):
    back = np.r_[ids, len(P) + np.arange(len(X) - held)]
    return np.concatenate([P, X[held:]]), np.concatenate([F, back[S]]), np.r_[np.zeros(len(F), bool), np.ones(len(S), bool)]


def close_loops(P, F, loops, *, swell: float = 0.5, guide=None, most: int = 24_000):
    """Close borders. ``swell`` bounds how far a patch may rise over the tightest one, in radii of its opening.
    ``guide`` is a :class:`geom.Closest` of a surface to follow where it exists (the mirrored half of the object).
    Returns the mesh, a boolean per face that is new, and a report per opening."""
    if not loops:
        return P, F, np.zeros(len(F), bool), []
    loops = join_rims(P, loops)
    ids, R, to, rim = _surroundings(P, F, loops)
    X = P[ids]
    e, _, _ = geom.edge_table(R, len(X))
    edges_of: dict[int, set[int]] = {}
    for u, v in e[rim[ids][e].all(1)].tolist():
        edges_of.setdefault(u, set()).add(v)
    parts, sizes = [], []
    for loop in loops:
        loop = to[loop]
        place = {int(v): k for k, v in enumerate(loop)}
        taken = {(min(i, place[w]), max(i, place[w])) for v, i in place.items() for w in edges_of.get(v, ()) if w in place}
        parts.append(loop[ears(X[loop], taken, loop)])
        sizes.append(np.linalg.norm(X[loop] - np.roll(X[loop], -1, 0), axis=1))
    S = np.concatenate(parts)
    step = float(np.median(np.concatenate(sizes)))
    step = max(step, np.sqrt(geom.face_areas(X, S).sum() / most / 0.5))
    out, S, report = _relax(X, R, S, step, held=len(X), swell=swell, guide=guide)
    P, F, new = _put_back(P, F, ids, len(X), out, S)
    return P, F, new, report


def skirt(P, F, loop, foot, *, step: float):
    """A wall from a border down to ``foot`` (as many points, in the same order), settled so that a ragged border fades
    into it. Returns the mesh and the ids of the foot."""
    ids, R, to, _ = _surroundings(P, F, [loop])
    n = len(ids)
    X = np.concatenate([P[ids], foot])
    a, c = to[loop], n + np.arange(len(loop))
    b, d = np.roll(a, -1), np.roll(c, -1)
    S = np.concatenate([np.stack([a, b, d], 1), np.stack([a, d, c], 1)])
    out, S, _ = _relax(X, R, S, step, held=len(X), swell=0.15)
    at = len(P)
    P, F, _ = _put_back(P, F, ids, n, out, S)
    return P, F, at + np.arange(len(loop))
