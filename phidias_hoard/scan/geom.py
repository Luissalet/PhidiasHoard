"""Triangle-mesh kernels on plain arrays: ``P`` (n, 3) positions and ``F`` (m, 3) triangles. Only numpy and scipy."""

from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import breadth_first_order, connected_components
from scipy.spatial import cKDTree

EMPTY_F = np.zeros((0, 3), np.int64)


# ---------------------------------------------------------------------------------------------------------- measures
def cross_of(P: np.ndarray, F: np.ndarray) -> np.ndarray:
    a = P[F[:, 0]]
    return np.cross(P[F[:, 1]] - a, P[F[:, 2]] - a)


def unit(v: np.ndarray) -> np.ndarray:
    length = np.linalg.norm(v, axis=-1, keepdims=True)
    return np.divide(v, length, out=np.zeros_like(v), where=length > 1e-300)


def face_normals(P, F) -> np.ndarray:
    return unit(cross_of(P, F))


def face_areas(P, F) -> np.ndarray:
    return 0.5 * np.linalg.norm(cross_of(P, F), axis=1)


def vertex_normals(P, F) -> np.ndarray:
    c = cross_of(P, F)
    out = np.zeros_like(P)
    for k in range(3):
        for axis in range(3):
            out[:, axis] += np.bincount(F[:, k], c[:, axis], minlength=len(P))
    return unit(out)


def volume(P, F) -> float:
    if not len(F):
        return 0.0
    o = P.mean(0)
    a, b, c = P[F[:, 0]] - o, P[F[:, 1]] - o, P[F[:, 2]] - o
    return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6)


def diagonal(P) -> float:
    return float(np.linalg.norm(P.max(0) - P.min(0))) if len(P) else 0.0


def edge_table(F: np.ndarray, n: int):
    """Unique undirected edges, the edge of each half edge (order: 01, 12, 20 of every face) and its face count."""
    half = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    key = np.minimum(half[:, 0], half[:, 1]).astype(np.int64) * n + np.maximum(half[:, 0], half[:, 1])
    uniq, inverse, count = np.unique(key, return_inverse=True, return_counts=True)
    return np.stack([uniq // n, uniq % n], 1), inverse.reshape(-1), count


def edge_length(P, F, share: float = 0.5) -> float:
    e, _, _ = edge_table(F, len(P))
    return float(np.quantile(np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1), share)) if len(e) else 0.0


def check(P, F) -> dict:
    """What a slicer minds: open edges, edges with more than two faces, faces that disagree on which side is out."""
    if not len(F):
        return {"closed": False, "open_edges": 0, "crowded_edges": 0, "flipped_edges": 0, "volume": 0.0, "pieces": 0}
    half = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]).astype(np.int64)
    _, _, count = edge_table(F, len(P))
    directed = np.unique(half[:, 0] * len(P) + half[:, 1], return_counts=True)[1]
    out = {"open_edges": int((count == 1).sum()), "crowded_edges": int((count > 2).sum()), "flipped_edges": int((directed > 1).sum()),
           "volume": volume(P, F), "pieces": int(face_components(F, len(P))[0])}
    out["closed"] = not (out["open_edges"] or out["crowded_edges"] or out["flipped_edges"]) and out["volume"] > 0
    return out


# ---------------------------------------------------------------------------------------------------------- topology
def compact(P, F):
    """Drop points no face uses. Returns the points, the faces and the old index of each point kept."""
    used = np.zeros(len(P), bool)
    used[F] = True
    keep = np.flatnonzero(used)
    remap = np.full(len(P), -1, np.int64)
    remap[keep] = np.arange(len(keep))
    return P[keep], remap[F], keep


def face_pairs(F, n):
    """Pairs of faces that share an edge used by exactly two, with +1 when they agree on orientation and -1 when not."""
    _, inverse, count = edge_table(F, n)
    m = len(F)
    order = np.argsort(inverse, kind="stable")
    first = np.cumsum(count) - count
    two = first[count == 2]
    a, b = order[two], order[two + 1]
    start = np.concatenate([F[:, 0], F[:, 1], F[:, 2]])
    return a % m, b % m, np.where(start[a] != start[b], 1, -1), a, b


def face_components(F, n):
    a, b, *_ = face_pairs(F, n)
    return connected_components(coo_matrix((np.ones(len(a), bool), (a, b)), shape=(len(F), len(F))), directed=False)


def tree_signs(parent: np.ndarray, sign: np.ndarray) -> np.ndarray:
    """Multiply signs from every node up to its root (``parent[root] == root``, whose sign is +1) by pointer jumping."""
    parent, sign = parent.copy(), sign.copy()
    while True:
        up = parent[parent]
        if np.array_equal(up, parent):
            return sign
        sign = sign * np.where(parent == np.arange(len(parent)), 1, sign[parent])
        parent = up


def orient(P, F):
    """Turn faces so that neighbours agree; the side most of the surface already showed stays outside."""
    m = len(F)
    if not m:
        return F
    a, b, agree, *_ = face_pairs(F, len(P))
    if not (agree < 0).any():
        return F
    shape = (m, m)
    graph = csr_matrix((np.ones(2 * len(a)), (np.r_[a, b], np.r_[b, a])), shape=shape)
    relation = csr_matrix((np.r_[agree, agree].astype(float), (np.r_[a, b], np.r_[b, a])), shape=shape)
    count, label = connected_components(graph, directed=False)
    parent, sign = np.arange(m), np.ones(m, int)
    for root in np.unique(label, return_index=True)[1]:
        order, pred = breadth_first_order(graph, root, directed=False)
        rest = order[1:]
        if len(rest):
            parent[rest] = pred[rest]
            sign[rest] = np.where(np.asarray(relation[rest, pred[rest]]).reshape(-1) < 0, -1, 1)
    sign = tree_signs(parent, sign)
    kept = np.bincount(label, face_areas(P, F) * sign, minlength=count)
    sign = np.where(kept[label] < 0, -sign, sign)
    return np.where(sign[:, None] < 0, F[:, ::-1], F)


def _part_crowded(P, F, n):
    """Half edges to join where four or more faces meet in one edge: each with the next around it that looks back."""
    m = len(F)
    half = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    e, inverse, count = edge_table(F, n)
    a, b = [], []
    rows = np.flatnonzero(count[inverse] > 2)
    groups: dict[int, list[int]] = {}
    for r in rows.tolist():
        groups.setdefault(int(inverse[r]), []).append(r)
    for edge, members in groups.items():
        u, v = e[edge]
        along = unit(P[v] - P[u])
        x = unit(np.cross(along, [1.0, 0, 0] if abs(along[0]) < 0.8 else [0, 1.0, 0]))
        y = np.cross(along, x)
        tip = np.array([F[r % m, (r // m + 2) % 3] for r in members])
        d = P[tip] - P[u]
        order = np.argsort(np.arctan2(d @ y, d @ x))
        ring = [(members[k], half[members[k], 0] == u) for k in order]
        for start in range(2):                              # turn until the first pair closes a wedge of solid
            turned = ring[start:] + ring[:start]
            pairs = [(turned[k], turned[k + 1]) for k in range(0, len(turned) - 1, 2)]
            if len(ring) % 2 == 0 and all(p[1] != q[1] for p, q in pairs) and (start == 1 or not pairs[0][0][1]):
                a += [p[0] for p, _ in pairs]
                b += [q[0] for _, q in pairs]
                break
    return np.asarray(a, np.int64), np.asarray(b, np.int64)


def split_corners(F, n, P=None):
    """Give every fan of faces its own point: afterwards no edge has three faces and no point joins two sheets."""
    m = len(F)
    *_, a, b = face_pairs(F, n)
    if P is not None:
        more = _part_crowded(P, F, n)
        a, b = np.r_[a, more[0]], np.r_[b, more[1]]
    # half edge k of face f runs from corner k to corner k+1
    fa, ka, fb, kb = a % m, a // m, b % m, b // m
    a0, a1, b0, b1 = fa * 3 + ka, fa * 3 + (ka + 1) % 3, fb * 3 + kb, fb * 3 + (kb + 1) % 3
    same = F[fa, ka] == F[fb, kb]
    left = np.r_[a0, a1]
    right = np.r_[np.where(same, b0, b1), np.where(same, b1, b0)]
    _, label = connected_components(coo_matrix((np.ones(len(left), bool), (left, right)), shape=(3 * m, 3 * m)), directed=False)
    owner = np.zeros(int(label.max()) + 1 if len(label) else 0, np.int64)
    owner[label] = F.reshape(-1)
    return label.reshape(-1, 3).astype(np.int64), owner


def weld(P, tol):
    q = np.round(P / tol).astype(np.int64)
    q -= q.min(0)
    span = q.max(0) + 1
    if float(span[0]) * float(span[1]) * float(span[2]) < 9e18:
        key = (q[:, 0] * span[1] + q[:, 1]) * span[2] + q[:, 2]
        _, first, inverse = np.unique(key, return_index=True, return_inverse=True)
    else:
        _, first, inverse = np.unique(q, axis=0, return_index=True, return_inverse=True)
    return first, inverse.reshape(-1)


def tidy(P, F, tol: float | None = None):
    """Weld, drop empty and repeated faces, agree on orientation and separate what only touches."""
    P, F = np.asarray(P, np.float64), np.asarray(F, np.int64)
    if not len(F):
        return P[:0], EMPTY_F
    first, inverse = weld(P, tol if tol is not None else max(diagonal(P), 1e-9) * 1e-7)
    P, F = P[first], inverse[F]
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0])]
    if not len(F):
        return P[:0], EMPTY_F
    # the same three points twice is a flap folded onto itself: both go, or the hole left would be real
    _, first, times = np.unique(np.sort(F, 1), axis=0, return_index=True, return_counts=True)
    F = orient(P, F[np.sort(first[times % 2 == 1])])
    F, owner = split_corners(F, len(P), P)
    P, F, _ = compact(P[owner], F)
    return P, F


def boundary_loops(F, n) -> list[np.ndarray]:
    """Open borders as ordered point lists, in the direction a patch that closes them has to follow."""
    half = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    _, inverse, count = edge_table(F, n)
    border = half[count[inverse] == 1]
    following: dict[int, list[int]] = {}
    for u, v in border[:, ::-1].tolist():                  # against the faces that are there
        following.setdefault(u, []).append(v)
    loops = []
    while following:
        start = next(iter(following))
        loop, at = [], start
        while at in following:
            loop.append(at)
            nxt = following[at].pop()
            if not following[at]:
                del following[at]
            at = nxt
            if at == start:
                break
        if len(loop) >= 3 and at == start:
            loops.append(np.asarray(loop))
    return loops


# ----------------------------------------------------------------------------------------------------------- sampling
def sample(P, F, count: int, seed: int = 7):
    """Points spread evenly over the surface: positions, the face of each and its weights on the corners."""
    area = face_areas(P, F)
    total = area.sum()
    rng = np.random.default_rng(seed)
    if total <= 0:
        face = np.zeros(count, np.int64)
    else:                                                   # stratified: far less uneven than independent draws
        at = (np.arange(count) + rng.random(count)) / count * total
        face = np.minimum(np.searchsorted(np.cumsum(area), at), len(F) - 1)
    r1, r2 = np.sqrt(rng.random(count)), rng.random(count)
    w = np.stack([1 - r1, r1 * (1 - r2), r1 * r2], 1)
    return np.einsum("ij,ijk->ik", w, P[F[face]]), face, w


def closest_on_triangles(q, a, b, c):
    """Closest point of triangle (a, b, c) to q, row by row."""
    dot = lambda x, y: np.einsum("ij,ij->i", x, y)
    safe = lambda x: np.where(np.abs(x) < 1e-300, 1.0, x)
    ab, ac, aq, bq, cq = b - a, c - a, q - a, q - b, q - c
    d1, d2, d3, d4, d5, d6 = dot(ab, aq), dot(ac, aq), dot(ab, bq), dot(ac, bq), dot(ab, cq), dot(ac, cq)
    vc, vb, va = d1 * d4 - d3 * d2, d5 * d2 - d1 * d6, d3 * d6 - d5 * d4
    total = safe(va + vb + vc)
    out = a + ab * (vb / total)[:, None] + ac * (vc / total)[:, None]
    pick = lambda rows, value: np.where(rows[:, None], value, out)
    out = pick((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + ab * np.clip(d1 / safe(d1 - d3), 0, 1)[:, None])
    out = pick((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + ac * np.clip(d2 / safe(d2 - d6), 0, 1)[:, None])
    out = pick((va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0), b + (c - b) * np.clip((d4 - d3) / safe((d4 - d3) + (d5 - d6)), 0, 1)[:, None])
    out = pick((d1 <= 0) & (d2 <= 0), a)
    out = pick((d3 >= 0) & (d4 <= d3), b)
    return pick((d6 >= 0) & (d5 <= d6), c)


class Closest:
    """Nearest surface point of a mesh, exact on the triangles around the nearest samples."""

    def __init__(self, P, F, k: int = 6, most: int = 1_500_000):
        self.P, self.F, self.k = P, F, k
        area = face_areas(P, F)
        mean = max(float(area.mean()), 1e-300)
        extra, owner, _ = sample(P, F, int(min(max(area.sum() / mean, 250_000), most)))
        self.owner = np.concatenate([np.arange(len(F)), owner])
        self.tree = cKDTree(np.concatenate([P[F].mean(1), extra]))
        self.normals = face_normals(P, F)

    def query(self, Q, limit: float = np.inf, chunk: int = 200_000):
        """Distance, closest point and face of every query point; distance is inf beyond ``limit``."""
        Q = np.asarray(Q, np.float64)
        dist, near, face = np.full(len(Q), np.inf), Q.copy(), np.zeros(len(Q), np.int64)
        reach = limit * 1.5 if np.isfinite(limit) else np.inf
        for s in range(0, len(Q), chunk):
            q = Q[s:s + chunk]
            idx = self.tree.query(q, k=self.k, distance_upper_bound=reach, workers=-1)[1]
            best, bn, bf = np.full(len(q), np.inf), q.copy(), np.zeros(len(q), np.int64)
            for j in range(self.k):
                ok = np.flatnonzero(idx[:, j] < len(self.owner))
                f = self.owner[idx[ok, j]]
                t = self.P[self.F[f]]
                c = closest_on_triangles(q[ok], t[:, 0], t[:, 1], t[:, 2])
                d = np.linalg.norm(c - q[ok], axis=1)
                win = d < best[ok]
                w = ok[win]
                best[w], bn[w], bf[w] = d[win], c[win], f[win]
            best[best > limit] = np.inf
            dist[s:s + chunk], near[s:s + chunk], face[s:s + chunk] = best, bn, bf
        return dist, near, face


# ------------------------------------------------------------------------------------------------------------ sparse
def adjacency(F, n) -> csr_matrix:
    e, _, _ = edge_table(F, n)
    return csr_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n))


def spread(F, seeds: np.ndarray, rings: int) -> np.ndarray:
    """The points within ``rings`` edges of the seeds (a boolean per point)."""
    mark = seeds.copy()
    for _ in range(rings):
        mark[F[mark[F].any(1)]] = True
    return mark


# ------------------------------------------------------------------------------------------------------- grid surface
_CUBE = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]])
_TETS = np.array([[0, 1, 3, 7], [0, 3, 2, 7], [0, 2, 6, 7], [0, 6, 4, 7], [0, 4, 5, 7], [0, 5, 1, 7]])


def iso_surface(field: np.ndarray, level: float = 0.0, where: np.ndarray | None = None):
    """The surface ``field == level`` by marching tetrahedra: closed and without crossings by construction. Higher values
    are inside. ``where`` limits it to some cells (and leaves borders there). Points come in grid coordinates."""
    v = np.asarray(field, np.float64) - level
    v = np.where(np.abs(v) < 1e-9, 1e-9, v)
    shape = np.array(v.shape)
    inside = v > 0
    n0, n1, n2 = shape - 1
    lo = inside[:-1, :-1, :-1]
    mixed = np.zeros((n0, n1, n2), bool)
    for x, y, z in _CUBE[1:]:
        mixed |= inside[x:n0 + x, y:n1 + y, z:n2 + z] != lo
    if where is not None:
        mixed &= where
    cells = np.argwhere(mixed)
    if not len(cells):
        return np.zeros((0, 3)), EMPTY_F
    stride = np.array([shape[1] * shape[2], shape[2], 1])
    corner = (cells @ stride)[:, None] + (_CUBE @ stride)[None]
    tets = corner[:, _TETS].reshape(-1, 4)
    flat, ins = v.reshape(-1), inside.reshape(-1)
    s = ins[tets]
    n_in = s.sum(1)
    busy = (n_in > 0) & (n_in < 4)
    tets, s, n_in = tets[busy], s[busy], n_in[busy]
    order = np.argsort(~s, axis=1, kind="stable")          # inside corners first; the parity keeps the orientation
    parity = np.zeros(len(tets), int)
    for i in range(4):
        for j in range(i + 1, 4):
            parity += order[:, i] > order[:, j]
    T = np.take_along_axis(tets, order, 1)
    odd = parity % 2 == 1
    tris = []

    def put(rows, *corners):
        t = np.stack([np.stack([T[rows, i], T[rows, j]], 1) for i, j in corners], 1)
        flip = odd[rows]
        t[flip] = t[flip][:, ::-1]
        tris.append(t)

    one, two, three = n_in == 1, n_in == 2, n_in == 3
    put(one, (0, 1), (0, 2), (0, 3))
    put(three, (0, 3), (1, 3), (2, 3))
    put(two, (0, 2), (0, 3), (1, 3))
    put(two, (0, 2), (1, 3), (1, 2))
    ends = np.sort(np.concatenate(tris).reshape(-1, 2), 1)
    total = int(shape.prod())
    key, inv = np.unique(ends[:, 0] * total + ends[:, 1], return_inverse=True)
    a, b = key // total, key % total
    t = np.clip(flat[a] / (flat[a] - flat[b]), 1e-3, 1 - 1e-3)
    pa = np.stack(np.unravel_index(a, v.shape), 1).astype(float)
    pb = np.stack(np.unravel_index(b, v.shape), 1).astype(float)
    return pa + (pb - pa) * t[:, None], inv.reshape(-1, 3).astype(np.int64)
