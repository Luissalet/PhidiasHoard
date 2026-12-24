"""The cleaning steps, one function each: they take a mesh and say what they did. Lengths are millimetres of the mesh as
it comes; ``ctx`` carries what a later step needs to know (the plane of the table, the mirror)."""

from __future__ import annotations

from typing import Any, Callable

import numpy as np
from scipy.sparse import csr_matrix, diags
from scipy.spatial import ConvexHull, QhullError, cKDTree

from ..errors import PhidiasError
from . import geom, patch
from .reduce import reduce as collapse

Say = Callable[[float], None]


# ---------------------------------------------------------------------------------------------------------- estimates
def roughness(P, F, count: int = 1500, k: int = 40, seed: int = 3) -> float:
    """Typical height of the noise: what is left over a smooth patch fitted to the neighbours of many points."""
    if len(P) < 3 * k:
        return 0.0
    rng = np.random.default_rng(seed)
    at = rng.choice(len(P), min(count, len(P)), replace=False)
    idx = cKDTree(P).query(P[at], k=k, workers=-1)[1]
    Q = P[idx]
    C = Q - Q.mean(1, keepdims=True)
    _, axes = np.linalg.eigh(np.einsum("nki,nkj->nij", C, C))
    local = np.einsum("nki,nij->nkj", C, axes)
    x, y, z = local[..., 1], local[..., 2], local[..., 0]
    size = np.maximum(np.abs(local[..., 1:]).max((1, 2)), 1e-12)[:, None]
    x, y = x / size, y / size
    A = np.stack([x * x, x * y, y * y, x, y, np.ones_like(x)], -1)
    M = np.einsum("nki,nkj->nij", A, A) + 1e-9 * np.eye(6)
    c = np.linalg.solve(M, np.einsum("nki,nk->ni", A, z)[..., None])[..., 0]
    left = z - np.einsum("nki,ni->nk", A, c)
    return float(np.median(np.sqrt((left ** 2).sum(1) / (k - 6))))


# -------------------------------------------------------------------------------------------------------------- table
def _hull_area(Q) -> float:
    try:
        return float(ConvexHull(Q).volume)
    except (QhullError, ValueError):
        return 0.0


def _frame(n):
    x = geom.unit(np.cross(n, [0, 0, 1.0] if abs(n[2]) < 0.9 else [1.0, 0, 0]))
    return np.stack([x, np.cross(n, x), n])


def find_table(P, F, noise: float, seed: int = 11) -> dict[str, Any] | None:
    """The plane the object stands on: large, with everything else on one side, and reaching beyond the object."""
    rng = np.random.default_rng(seed)
    area = geom.face_areas(P, F)
    pick = rng.choice(len(F), min(len(F), 40_000), p=area / area.sum())
    c, n = P[F[pick]].mean(1), geom.face_normals(P, F[pick])
    near = max(3 * noise, 0.004 * geom.diagonal(P))
    best: list[tuple[float, np.ndarray, float]] = []
    for i in rng.choice(len(pick), min(400, len(pick)), replace=False):
        h = (c - c[i]) @ n[i]
        on = (np.abs(h) < near) & (n @ n[i] > 0.85)
        best.append((float(on.mean()), n[i], float(c[i] @ n[i])))
    best.sort(key=lambda b: -b[0])
    tried: list[np.ndarray] = []
    for share, normal, offset in best[:60]:
        if share < 0.04 or len(tried) >= 6:
            break
        if any(np.dot(normal, t[:3]) > 0.97 and abs(offset - t[3]) < 4 * near for t in tried):
            continue
        for _ in range(4):                                  # settle on the points of the plane alone
            on = (np.abs(c @ normal - offset) < near) & (n @ normal > 0.85)
            if on.sum() < 50:
                break
            q = c[on]
            _, _, vt = np.linalg.svd(q - q.mean(0), full_matrices=False)
            normal = vt[2] * (1 if vt[2] @ normal > 0 else -1)
            offset = float(q.mean(0) @ normal)
        tried.append(np.r_[normal, offset])
        h = c @ normal - offset
        on = (np.abs(h) < near) & (n @ normal > 0.85)
        above, below = h > 2 * near, h < -2 * near
        if below.mean() > 0.02 or above.sum() < 50:
            continue
        B = _frame(normal)[:2]
        tall = float(np.quantile(h[above], 0.995))
        low = above & (h < max(0.2 * tall, 4 * near))
        foot = _hull_area(c[low] @ B.T) if low.sum() > 10 else 0.0
        reach = _hull_area(c[on] @ B.T)
        if reach > 1.25 * foot and reach > 0:
            return {"normal": normal.tolist(), "offset": offset, "share": float(on.mean()), "near": near}
    return None


def clip(P, F, height, *, snap: float = 0.25):
    """Keep what has ``height >= 0`` and cut the triangles in between. Points almost on the cut move onto it so that no
    splinters appear. ``height`` must be linear (a distance to a plane) and come with its unit direction."""
    h, up = height
    P, h = P.copy(), h.copy()
    e, _, _ = geom.edge_table(F, len(P))
    span = h[e[:, 0]] - h[e[:, 1]]
    cross = (h[e[:, 0]] > 0) != (h[e[:, 1]] > 0)
    for i, j in ((0, 1), (1, 0)):
        rows = cross & (np.abs(h[e[:, i]]) < snap * np.abs(span))
        P[e[rows, i]] -= h[e[rows, i], None] * up
        h[e[rows, i]] = 0
    keep = h >= 0
    e, inverse, _ = geom.edge_table(F, len(P))
    m = len(F)
    count = keep[F].sum(1)
    cutting = (keep[e[:, 0]] != keep[e[:, 1]])
    t = np.zeros(len(e))
    a, b = e[cutting, 0], e[cutting, 1]
    t[cutting] = h[a] / (h[a] - h[b])
    extra = P[e[:, 0]] + (P[e[:, 1]] - P[e[:, 0]]) * t[:, None]
    new_id = np.full(len(e), -1)
    new_id[cutting] = len(P) + np.arange(cutting.sum())
    of = inverse.reshape(3, m).T                            # edge between corners k and k+1 of each face
    faces = [F[count == 3]]
    for want in (1, 2):
        rows = np.flatnonzero(count == want)
        k = (keep[F[rows]] == (want == 1)).argmax(1)       # the corner that is alone on its side
        i0, i1, i2 = F[rows, k], F[rows, (k + 1) % 3], F[rows, (k + 2) % 3]
        near_, far_ = new_id[of[rows, k]], new_id[of[rows, (k + 2) % 3]]
        if want == 1:
            faces.append(np.stack([i0, near_, far_], 1))
        else:
            faces += [np.stack([near_, i1, i2], 1), np.stack([near_, i2, far_], 1)]
    P2 = np.concatenate([P, extra[cutting]])
    h2 = np.concatenate([h, np.zeros(int(cutting.sum()))])
    G = np.concatenate(faces)
    G = G[(G[:, 0] != G[:, 1]) & (G[:, 1] != G[:, 2]) & (G[:, 2] != G[:, 0]) & (h2[G].max(1) > 0)]
    P2, G, ids = geom.compact(P2, G)
    return P2, G


def table(P, F, ctx, *, extra: float = 0.0, plane: list[list[float]] | None = None, say: Say | None = None):
    """Take away the plane underneath and stand the object on z = 0."""
    if plane:                                               # three points of the table, picked by hand
        a, b, c = np.asarray(plane, float)[:3]
        n = geom.unit(np.cross(b - a, c - a))
        if ((P - a) @ n > 0).mean() < 0.5:
            n = -n
        found = {"normal": n.tolist(), "offset": float(a @ n), "near": max(3 * ctx["noise"], 0.004 * geom.diagonal(P)), "share": None}
    else:
        found = find_table(P, F, ctx["noise"])
    if found is None:
        return P, F, {"found": False}
    n, near = np.asarray(found["normal"]), found["near"]
    up = _frame(n)
    if abs(n[2]) > 0.999:
        up = np.diag([1.0, 1.0 if n[2] > 0 else -1.0, np.sign(n[2])])
    P = P @ up.T - [0, 0, found["offset"]]
    on = (np.abs(P[F].mean(1)[:, 2]) < near) & (geom.face_normals(P, F)[:, 2] > 0.85)
    flat = P[np.unique(F[on])][:, 2]
    sheet = float(np.quantile(np.abs(flat - np.median(flat)), 0.95)) if len(flat) else near
    cut = max(sheet, 0.6 * geom.edge_length(P, F)) * 1.4 + extra
    before = float(geom.face_areas(P, F).sum())
    # the sheet itself and the lip that climbs from it to the object: faces that still look up, reached from the plane
    low = P[:, 2] < cut
    lying = (geom.face_normals(P, F)[:, 2] > 0.75) & (P[F].max(1)[:, 2] < 4 * cut)
    lip = low.copy()
    for _ in range(6):
        grow = lying & lip[F].any(1)
        if lip[F[grow]].all():
            break
        lip[F[grow]] = True
    F = F[~(lip[F].all(1) & (lying | low[F].all(1)))]
    P, F, _ = geom.compact(P, F)
    P, F = clip(P, F, (P[:, 2] - cut, np.array([0, 0, 1.0])))
    if not len(F):
        return P, F, {"found": True, "empty": True}
    P, F = geom.tidy(P, F)
    move = np.eye(4)
    move[:3, :3] = up
    move[2, 3] = -found["offset"]
    ctx["move"] = move @ ctx["move"]
    ctx["table"] = {"cut": cut, "plane": found}
    return P, F, {"found": True, "cut_mm": cut, "removed_share": 1 - float(geom.face_areas(P, F).sum()) / before}


# ------------------------------------------------------------------------------------------------------- loose pieces
def pieces(P, F) -> list[dict[str, Any]]:
    count, label = geom.face_components(F, len(P))
    area = np.bincount(label, geom.face_areas(P, F), minlength=count)
    order = np.argsort(-area)
    centre = P[F].mean(1)
    w = geom.face_areas(P, F)
    mid = np.stack([np.bincount(label, w * centre[:, k], minlength=count) for k in range(3)], 1) / np.maximum(area, 1e-300)[:, None]
    return [{"label": int(k), "area": float(area[k]), "at": mid[k].tolist()} for k in order], label


def loose(P, F, ctx, *, share: float = 0.02, gap: float | None = None, picks: list[dict[str, Any]] | None = None, say: Say | None = None):
    """Leave the object alone: the largest piece, and those that are part of it: big enough, and next to it or inside."""
    rows, label = pieces(P, F)
    if not rows:
        return P, F, {"pieces": 0, "removed": 0}
    main = rows[0]
    count = len(rows)
    points = [None] * count
    order = np.argsort(label, kind="stable")
    ends = np.cumsum(np.bincount(label, minlength=count))
    body = P[np.unique(F[label == main["label"]])]
    tree = cKDTree(body)
    size = geom.diagonal(body)
    gap = gap if gap is not None else max(0.015 * size, 3 * geom.edge_length(P, F))
    try:
        planes = ConvexHull(body[np.random.default_rng(1).choice(len(body), min(len(body), 20_000), replace=False)]).equations
    except QhullError:
        planes = np.zeros((0, 4))
    keep = np.zeros(count, bool)
    keep[main["label"]] = True
    for row in rows[1:]:
        if row["area"] < share * main["area"]:
            continue
        k = row["label"]
        faces = order[ends[k - 1] if k else 0:ends[k]]
        own = P[np.unique(F[faces])]
        d = float(tree.query(own, workers=-1)[0].min())
        row["gap"] = d
        inside = len(planes) and ((own @ planes[:, :3].T + planes[:, 3]).max(1) < 0.002 * size).mean() > 0.95
        keep[k] = d <= (0.15 * size if inside else gap)     # the floor of a jug is loose too, but within its walls
    centre = P[F].mean(1)
    for pick in picks or []:                                # pieces the person pointed at
        k = label[int(np.argmin(((centre - np.asarray(pick["at"], float)) ** 2).sum(1)))]
        keep[k] = bool(pick.get("keep"))
    for row in rows:
        row["kept"] = bool(keep[row["label"]])
    F = F[keep[label]]
    P, F, _ = geom.compact(P, F)
    return P, F, {"pieces": count, "removed": int((~keep).sum()), "list": [{k: v for k, v in r.items() if k != "label"} for r in rows[:40]]}


# ------------------------------------------------------------------------------------------------------------ smoothing
def smooth(P, F, ctx, *, strength: float = 0.5, limit: float | None = None, say: Say | None = None):
    """Take the noise off and leave edges and creases: face directions are averaged only with neighbours that look the
    same way, and the points follow the directions. No point travels further than a few times the noise."""
    noise = ctx["noise"]
    limit = limit if limit is not None else max(noise * (2.5 + 3 * strength), 1e-9)
    n, m = len(P), len(F)
    B = csr_matrix((np.ones(3 * m), (np.repeat(np.arange(m), 3), F.reshape(-1))), shape=(m, n))
    N2 = (B @ B.T).tocsr()
    N2.sort_indices()
    rows = np.repeat(np.arange(m), np.diff(N2.indptr))
    cols = N2.indices
    start, X = P.copy(), P.copy()
    edge = geom.edge_length(P, F)
    share = min(noise / max(edge, 1e-12), 1.0)
    outer = 1 + int(round(2 * strength + 2 * share))
    inner = 3 + int(round(9 * strength))
    width = 0.28 + 0.35 * strength * min(1.0, 2.5 * share + 0.4)
    weight_of = np.asarray(B.sum(0)).reshape(-1)
    for turn in range(outer):
        c = X[F].mean(1)
        area = geom.face_areas(X, F)
        d2 = ((c[rows] - c[cols]) ** 2).sum(1)
        near = np.exp(-d2 / (2 * max(d2.mean(), 1e-300) * 1.0)) * area[cols]
        normal = geom.face_normals(X, F)
        for step in range(inner):
            guide = normal
            if step < 2:                                    # the first looks compare averages: single faces are too noisy
                W = csr_matrix((near, cols, N2.indptr), shape=(m, m))
                guide = geom.unit(W @ normal)
            diff = ((guide[rows] - guide[cols]) ** 2).sum(1)
            W = csr_matrix((near * np.exp(-diff / (2 * width * width)), cols, N2.indptr), shape=(m, m))
            normal = geom.unit(W @ normal)
        for _ in range(8):
            c = X[F].mean(1)
            off = np.zeros_like(X)
            for k in range(3):
                push = normal * ((c - X[F[:, k]]) * normal).sum(1, keepdims=True)
                for axis in range(3):
                    off[:, axis] += np.bincount(F[:, k], push[:, axis], minlength=n)
            X = X + off / np.maximum(weight_of, 1)[:, None]
            move = X - start
            far = np.linalg.norm(move, axis=1)
            X = start + move * np.minimum(1, limit / np.maximum(far, 1e-300))[:, None]
        if say:
            say((turn + 1) / outer)
    far = np.linalg.norm(X - start, axis=1)
    return X, F, {"moved_mean_mm": float(far.mean()), "moved_max_mm": float(far.max()), "limit_mm": limit, "noise_after_mm": roughness(X, F)}


# ------------------------------------------------------------------------------------------------------------- symmetry
def _mirror(Q, n, d):
    return Q - 2 * ((Q @ n) - d)[:, None] * n


def find_mirror(P, F, tol: float, upright: bool, seed: int = 5) -> dict[str, Any] | None:
    """The plane that best sends the surface onto itself, with the share of the surface that agrees."""
    Q, face, _ = geom.sample(P, F, 6000, seed)
    N = geom.face_normals(P, F)[face]
    dense, dface, _ = geom.sample(P, F, 60_000, seed + 1)
    dn = geom.face_normals(P, F)[dface]
    tree = cKDTree(dense)
    mid = 0.5 * (Q.max(0) + Q.min(0))
    starts = [np.array([np.cos(a), np.sin(a), 0]) for a in np.arange(0, np.pi, np.pi / 30)]
    if not upright:
        k = np.arange(120) + 0.5
        z, t = 1 - k / 120, np.pi * (1 + 5 ** 0.5) * k
        r = np.sqrt(1 - z * z)
        starts = list(np.stack([r * np.cos(t), r * np.sin(t), z], 1))
    size = geom.diagonal(Q)

    def score(n, d, reach):
        M = _mirror(Q, n, d)
        dist, idx = tree.query(M, distance_upper_bound=reach, workers=-1)
        hit = np.isfinite(dist)
        MN = N - 2 * (N @ n)[:, None] * n
        hit[hit] &= (MN[hit] * dn[idx[hit]]).sum(1) > 0.5
        return hit, idx, dist, M

    first = []
    for n in starts:
        for shift in (0.0,):
            d = float(np.median(Q @ n)) if shift else float(mid @ n)
            hit, *_ = score(n, d, size * 0.06)
            first.append((hit.mean(), tuple(n), d))
    first.sort(key=lambda s: -s[0])
    best = None
    for _, n, d in first[:8]:
        n = np.asarray(n)
        for reach in np.geomspace(size * 0.08, max(3 * tol, size * 0.006), 14):
            hit, idx, dist, M = score(n, d, reach)
            if hit.sum() < 50:
                break
            p, q = Q[hit], dense[idx[hit]]
            pc, qc = p.mean(0), q.mean(0)
            S = (p - pc).T @ (q - qc)
            w, v = np.linalg.eigh(S + S.T)
            n = v[:, 0]
            if upright:
                n = geom.unit(n * [1, 1, 0])
            d = float(n @ (pc + qc) / 2)
        hit, idx, dist, _ = score(n, d, max(2.5 * tol, size * 0.008))
        if best is None or hit.mean() > best["share"]:
            best = {"normal": n.tolist(), "offset": d, "share": float(hit.mean()), "mean_mm": float(dist[hit].mean()) if hit.any() else None}
    return best


def symmetry(P, F, ctx, *, share: float = 0.72, even: bool = False, plane: dict[str, Any] | None = None, say: Say | None = None):
    """Find the mirror of the object. The closing step then copies from the other half what the scanner did not see;
    ``even`` also brings both halves to their middle."""
    tol = max(ctx["noise"], 0.25 * geom.edge_length(P, F))
    found = plane or find_mirror(P, F, tol, ctx.get("table") is not None)
    if not found or found["share"] < share:
        return P, F, {"found": False, "share": found["share"] if found else 0.0}
    n, d = geom.unit(np.asarray(found["normal"], float)), float(found["offset"])
    moved = 0.0
    if even:
        other = geom.Closest(_mirror(P, n, d), F[:, ::-1])
        dist, near, face = other.query(P, limit=4 * tol)
        same = np.isfinite(dist) & ((other.normals[face] * geom.vertex_normals(P, F)).sum(1) > 0.7)
        rim = geom.spread(F, ~same, 3)
        w = np.where(same & ~rim, 0.5, 0.0)
        P = P + (near - P) * w[:, None]
        moved = float((dist[w > 0] * 0.5).mean()) if (w > 0).any() else 0.0
    ctx["mirror"] = (n, d)
    return P, F, {"found": True, "share": found["share"], "normal": n.tolist(), "offset": d, "evened_mm": moved}


# ---------------------------------------------------------------------------------------------------------------- holes
def _ground_loops(P, F, ctx, loops):
    """Split the borders in those that run along the cut above the table (they go down to the base) and the rest. A
    border that leaves the cut and comes back is parted in two by a curve along the table."""
    cut = ctx["table"]["cut"]
    edge = geom.edge_length(P, F)
    low_limit = cut + max(1.2 * edge, 2 * ctx["noise"])
    near = cut + max(0.09 * float(P[:, 2].max()), 4 * edge)
    ground, rest = [], []
    for loop in loops:
        if np.quantile(P[loop, 2], 0.9) < near and patch.loop_normal(P[loop] - P[loop].mean(0))[2] < -0.6:
            ground.append(loop)                             # an underside the scanner never saw: it goes down to the table
            continue
        low = P[loop, 2] < low_limit
        if low.all():
            ground.append(loop)
            continue
        if low.mean() < 0.02 or low.sum() < 6:
            rest.append(loop)
            continue
        # keep the long stretches along the table and take short dips for part of the wall above
        k = int(np.argmin(low))
        ring, on = np.roll(loop, -k), np.roll(low, -k)
        cuts = np.flatnonzero(np.diff(np.r_[False, on, False].astype(int)))
        runs = [(a, b) for a, b in cuts.reshape(-1, 2) if np.linalg.norm(np.diff(P[ring[a:b]], axis=0), axis=1).sum() > 8 * edge]
        if not runs:
            rest.append(loop)
            continue
        high, at = [], 0
        for a, b in runs:                                   # each stretch closes along the table by itself
            chain = ring[a:b]
            p, q = P[chain[-1]], P[chain[0]]
            span = np.linalg.norm(q - p)
            many = max(int(span / max(edge, 1e-9)), 2)
            back = min(6, len(chain) - 1)
            tp, tq = geom.unit(P[chain[-1]] - P[chain[-1 - back]]), geom.unit(P[chain[back]] - P[chain[0]])
            t = np.linspace(0, 1, many + 1)[1:-1, None]
            pull = 0.9 * span
            curve = ((2 * t ** 3 - 3 * t ** 2 + 1) * p + (t ** 3 - 2 * t ** 2 + t) * pull * tp
                     + (3 * t ** 2 - 2 * t ** 3) * q + (t ** 3 - t ** 2) * pull * tq)
            curve[:, 2] = p[2] + (q[2] - p[2]) * t[:, 0]
            ids = len(P) + np.arange(len(curve))
            P = np.concatenate([P, curve])
            ground.append(np.concatenate([chain, ids]))
            high.append(ring[at:a])
            high.append(np.concatenate([chain[:1], ids[::-1], chain[-1:]]))
            at = b
        high.append(ring[at:])
        rest.append(np.concatenate(high))
    return P, ground, rest


def trim(P, F, rings: int):
    """Take the torn fringe off every border: the last triangles a scanner gives are the worst."""
    for _ in range(rings):
        e, inverse, count = geom.edge_table(F, len(P))
        rim = np.zeros(len(P), bool)
        rim[e[count == 1]] = True
        G = F[~rim[F].any(1)]
        if len(G) < 0.8 * len(F):                           # hardly anything but border: leave it
            break
        F = G
    P, F, _ = geom.compact(P, F)
    P, F = geom.tidy(P, F)
    count, label = geom.face_components(F, len(P))
    if count > 1:                                           # crumbs it leaves
        area = np.bincount(label, geom.face_areas(P, F), minlength=count)
        F = F[(area > 0.002 * area.max())[label]]
        P, F, _ = geom.compact(P, F)
    return P, F


def _soften(Q, step: float, reach: float):
    """A closed outline without its teeth: averaged along its length over ``reach``."""
    n = len(Q)
    turns = int(np.clip((reach / max(step, 1e-9)) ** 2 / 2, 1, 400))
    for _ in range(turns):
        Q = Q + 0.5 * (0.5 * (np.roll(Q, 1, 0) + np.roll(Q, -1, 0)) - Q)
    return Q


def _plain(P, loop, whole: float) -> bool:
    """A border a lid can close: small for the object, or flat and without turns over itself."""
    Q = P[loop] - P[loop].mean(0)
    radius = float(np.linalg.norm(Q, axis=1).max())
    if len(loop) < 24 or radius < 0.03 * whole:
        return True
    if radius > 0.16 * whole or len(loop) > 900:
        return False
    B = _frame(patch.loop_normal(Q))
    if np.sqrt(((Q @ B[2]) ** 2).mean()) > 0.22 * radius:
        return False
    a = Q @ B[:2].T
    b = np.roll(a, -1, 0)
    side = lambda p, q, r: (q[..., 0] - p[..., 0]) * (r[..., 1] - p[..., 1]) - (q[..., 1] - p[..., 1]) * (r[..., 0] - p[..., 0])
    A, B_ = a[:, None], b[:, None]
    crossing = (side(A, B_, a[None]) * side(A, B_, b[None]) < 0) & (side(a[None], b[None], A) * side(a[None], b[None], B_) < 0)
    return not crossing.any()


def _within(Q, polygons) -> np.ndarray:
    """Points inside an odd number of outlines."""
    inside = np.zeros(len(Q), bool)
    for poly in polygons:
        a, b = poly, np.roll(poly, -1, 0)
        for s in range(0, len(Q), 20_000):
            q = Q[s:s + 20_000]
            rows = (a[None, :, 1] > q[:, None, 1]) != (b[None, :, 1] > q[:, None, 1])
            with np.errstate(divide="ignore", invalid="ignore"):
                x = a[None, :, 0] + (q[:, None, 1] - a[None, :, 1]) * (b - a)[None, :, 0] / (b - a)[None, :, 1]
            inside[s:s + 20_000] ^= ((rows & (x > q[:, None, 0])).sum(1) % 2).astype(bool)
    return inside


def _other_half(P, F, mirror, step, loops, Q, on_table: bool):
    """Directed points of the mirrored half where the scan stops, and whether something stands well over an opening there
    (the tip of an ear), which a lid cannot give back. Only past a border: a second arm is not invented."""
    M, side = _mirror(P, *mirror), F[:, ::-1]
    count = int(np.clip(2.5 * float(geom.face_areas(P, F).sum()) / step ** 2, 20_000, 1_500_000))
    q, face, _ = geom.sample(M, side, count)
    n = geom.face_normals(M, side)[face]
    e, _, times = geom.edge_table(F, len(P))
    rim = np.zeros(len(P), bool)
    rim[e[times == 1]] = True
    at_rim = geom.spread(F, rim, 1)[F].any(1)
    d, near, at = geom.Closest(P, F).query(q)
    use = at_rim[at] & (d > 1.2 * step)
    if on_table:
        use &= q[:, 2] > 0
    size = np.concatenate([np.full(len(l), np.linalg.norm(Q[l] - np.roll(Q[l], -1, 0), axis=1).sum() / (2 * np.pi)) for l in loops])
    far, which = cKDTree(np.concatenate([Q[l] for l in loops])).query(near[use], workers=-1)
    tall = (d[use] > 1.1 * size[which]) & (far < 2 * step) & (size[which] > 1.2 * step)
    return (q[use], n[use]), bool(tall.sum() > 4)


def _restrain(P, F, new, swell: float):
    """Patches of a remade surface may not rise over the tightest lid by more than ``swell`` radii."""
    made = new > 0.999
    free = made & ~geom.spread(F, ~made, 1)
    faces = made[F].all(1)
    if not free.any():
        return P, []
    count, label = geom.face_components(F[faces], len(P))
    piece = np.full(len(P), -1)
    piece[F[faces]] = label[:, None]
    flat = patch.fair(P, F, free, False)
    rise = np.linalg.norm(P - flat, axis=1)
    out, report = P.copy(), []
    area = np.bincount(label, geom.face_areas(P, F[faces]), minlength=count)
    order = np.argsort(piece, kind="stable")
    ends = np.searchsorted(piece[order], np.arange(count + 1))
    for k in range(count):
        rows = order[ends[k]:ends[k + 1]]
        rows = rows[free[rows]]
        radius = float(np.sqrt(area[k] / np.pi))
        if not len(rows):
            continue
        top = float(rise[rows].max())
        part = min(1.0, 2 * swell * radius / max(top, 1e-12))
        out[rows] = flat[rows] + (P[rows] - flat[rows]) * part
        report.append({"radius": radius, "rise": top * part, "held": bool(part < 0.999), "mirrored": 0.0, "at": P[rows].mean(0).tolist()})
    return out, report


def holes(P, F, ctx, *, swell: float = 0.5, fringe: int = 1, largest: float | None = None, say: Say | None = None):
    """Close what the scanner did not see. Small openings get a lid that follows the surface around it; when there is a
    large or winding one, the object is closed as a whole from everything that was seen, its mirrored half and the
    table included. Nothing may rise more than ``swell`` radii of its opening."""
    if fringe:
        P, F = trim(P, F, int(fringe))
    loops = geom.boundary_loops(F, len(P))
    before, whole, edge = float(geom.face_areas(P, F).sum()), geom.diagonal(P), geom.edge_length(P, F)
    Q, ground = P, []
    if ctx.get("table"):
        Q, ground, loops = _ground_loops(P, F, ctx, loops)
    parted = len(Q) > len(P)
    skipped = 0
    if largest is not None:
        size = [np.linalg.norm(Q[l] - np.roll(Q[l], -1, 0), axis=1).sum() / np.pi for l in loops]
        skipped = sum(s > largest for s in size)
        loops = [l for l, s in zip(loops, size) if s <= largest]
    mirror = ctx.get("mirror")
    step = max(2.3 * float(np.sqrt(before / len(F))), whole / 420)
    beyond, tall = (_other_half(P, F, mirror, step, loops, Q, bool(ctx.get("table"))) if mirror is not None and loops else (None, False))
    as_whole = not skipped and (parted or tall or any(not _plain(Q, l, whole) for l in loops))
    if not as_whole:
        guide = None
        if mirror is not None and loops:
            guide = geom.Closest(_mirror(P, *mirror), F[:, ::-1])
        P, F, new, report = patch.close_loops(P, F, loops, swell=swell, guide=guide)
        added = float(geom.face_areas(P, F[new]).sum())
        mirrored = sum(r["mirrored"] > 0.3 for r in report)
        P, F, _ = geom.compact(P, F)
    else:
        from .surface import remake
        extra, mirrored = [beyond] if beyond else [], len(beyond[0]) if beyond else 0
        if ground:                                          # the foot, a little under the table so that it can be cut flat
            outlines = [_soften(Q[g], edge, 5 * edge)[:, :2] for g in ground]
            low, high = np.min([o.min(0) for o in outlines], 0), np.max([o.max(0) for o in outlines], 0)
            grid = np.stack(np.meshgrid(*[np.arange(low[k], high[k] + step, 0.8 * step) for k in (0, 1)], indexing="ij"), -1).reshape(-1, 2)
            grid = grid[_within(grid, outlines)]
            under = -1.5 * step
            sole = np.column_stack([grid, np.full(len(grid), under)])
            extra.append((sole, np.tile([0, 0, -1.0], (len(sole), 1))))
            for o in outlines:                              # and the wall from the border to it, looking away from the object
                along = np.roll(o, -1, 0) - o
                extra.append((np.column_stack([o, np.full(len(o), 0.5 * under)]), geom.unit(np.column_stack([-along[:, 1], along[:, 0], np.zeros(len(o))]))))
        P, F, new = remake(P, F, step=step, extra=extra, say=say)
        P, report = _restrain(P, F, new, swell)
        rows, label = pieces(P, F)
        F = F[np.isin(label, [r["label"] for r in rows if r["area"] > 0.004 * rows[0]["area"]])]
        used = new > 0.5
        added = float(geom.face_areas(P, F[used[F].all(1)]).sum())
        P, F, _ = geom.compact(P, F)
        ctx["below"] = bool(ground)
    report.sort(key=lambda r: -r["radius"])
    return P, F, {"closed": len(report), "left_open": skipped, "to_base": len(ground), "added_share": added / max(float(geom.face_areas(P, F).sum()), 1e-300),
                  "held_back": sum(r["held"] for r in report), "mirrored": mirrored, "as_a_whole": bool(as_whole), "list": report[:40]}


# ----------------------------------------------------------------------------------------------------------------- base
def base(P, F, ctx, *, cut: float | None = None, say: Say | None = None):
    """A flat foot to stand and print on. Over a table the wall goes down to where the table was; without one, or with
    ``cut``, the lowest millimetres are sliced off."""
    low = float(P[:, 2].min())
    edge = geom.edge_length(P, F)
    walls = 0
    level = low
    if ctx.get("below") and not cut:                        # the closing step went under the table on purpose
        level = 0.0
        P, F = clip(P, F, (P[:, 2], np.array([0, 0, 1.0])))
        walls = 1
    elif ctx.get("table") and not cut:
        level = 0.0
        Q, ground, _ = _ground_loops(P, F, ctx, geom.boundary_loops(F, len(P)))
        ground = [g for g in ground if (g < len(P)).all()]
        for loop in ground:                                 # straight down from the border to the table
            foot = _soften(P[loop], edge, 6 * edge)
            foot[:, 2] = 0.0
            P, F, _ = patch.skirt(P, F, loop, foot, step=edge)
            walls += 1
        if not ground:                                      # nothing touches the table: slice as without one
            ctx = {**ctx, "table": None}
    if cut or not (ctx.get("table") or ctx.get("below")):
        height = float(np.ptp(P[:, 2]))
        if cut is None:                                     # as little as gives a foot of its own
            facing = geom.face_normals(P, F)[:, 2] < -0.95
            cut = max(1.5 * ctx["noise"], 0.35 * edge) if facing.any() else 0.01 * height
        level = low + min(cut, 0.6 * height)
        P, F = clip(P, F, (P[:, 2] - level, np.array([0, 0, 1.0])))
        P, F = geom.tidy(P, F)
    loops = [l for l in geom.boundary_loops(F, len(P)) if np.abs(P[l, 2] - level).max() < 1e-6 * max(1.0, geom.diagonal(P)) + 1e-9]
    if not loops:
        return P, F, {"flat": False}
    # seen from below: turn the outlines so that the caps look down
    under = P[:, :2] * [1, -1]
    faces = patch.cap(under, loops)
    F = np.concatenate([F, faces])
    area = float(geom.face_areas(P, faces).sum())
    F = orient_out(P, F)
    move = np.eye(4)
    move[2, 3] = -level
    P = P - [0, 0, level]
    ctx["move"] = move @ ctx["move"]
    ctx["flat"] = True
    return P, F, {"flat": True, "feet": len(loops), "area_mm2": area, "sliced_mm": 0.0 if walls else float(cut or 0), "walls": walls}


def orient_out(P, F):
    """Closed pieces look outwards."""
    F = geom.orient(P, F)
    count, label = geom.face_components(F, len(P))
    o = P.mean(0)
    a, b, c = P[F[:, 0]] - o, P[F[:, 1]] - o, P[F[:, 2]] - o
    v = np.bincount(label, np.einsum("ij,ij->i", a, np.cross(b, c)), minlength=count)
    return np.where((v < 0)[label][:, None], F[:, ::-1], F)


# ------------------------------------------------------------------------------------------------------------- solid
def solid(P, F, ctx, *, say: Say | None = None):
    """One closed body whatever happened before: what is open or crowded gets mended, and if that is not enough the
    surface is taken again from a grid and drawn back onto the original."""
    state = geom.check(P, F)
    if not state["closed"]:
        P, F = geom.tidy(P, F)
        if not len(F):                                        # nothing with a surface is left to close
            raise PhidiasError("invalid", "El escaneo no tiene superficie suficiente para cerrar una pieza. / "
                                          "The scan has not enough surface to close a part.")
        state = geom.check(P, F)
    mended = 0
    if not state["closed"]:
        loops = geom.boundary_loops(F, len(P))
        mended = len(loops)
        P, F, _, _ = patch.close_loops(P, F, loops, swell=0.3)
        P, F = geom.tidy(P, F)
        F = orient_out(P, F)
        state = geom.check(P, F)
    regrid = False
    if not state["closed"]:
        from .surface import remake
        P, F, _ = remake(P, F)
        regrid = True
        state = geom.check(P, F)
    if state["pieces"] > 1:                                 # crumbs a repair can leave
        rows, label = pieces(P, F)
        keep = np.zeros(len(rows), bool)
        for r in rows:
            keep[r["label"]] = r["area"] > 0.004 * rows[0]["area"]
        F = F[keep[label]]
        P, F, _ = geom.compact(P, F)
        F = orient_out(P, F)
        state = geom.check(P, F)
    return P, F, {**state, "mended": mended, "remade": regrid}


def lighten(P, F, ctx, *, error: float | None = None, faces: int = 0, say: Say | None = None):
    """Fewer triangles where the shape does not need them, never further than ``error`` from the surface."""
    error = error if error is not None else max(0.05, 0.15 * ctx["noise"])
    before = len(F)
    P, F = collapse(P, F, error=error, faces=faces, progress=say)
    return P, F, {"triangles_before": before, "triangles": len(F), "error_mm": error}
