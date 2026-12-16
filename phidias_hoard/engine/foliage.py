"""Trees that games draw on crossed sheets, made solid.

A crown in a game is a handful of flat cards with leaves painted on them and the rest see-through: nothing a printer can
make. ``solidify`` takes the cards, keeps what their texture paints, finds which cards make each crown, reads from them
how wide the crown is in every direction at every height and fills that volume; the surface that comes out is closed,
carries the outline the cards had and gets leaf-sized bumps."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
from scipy import ndimage, sparse
from scipy.sparse import csgraph
from scipy.spatial import cKDTree

from . import heights

TURN = 48                   # directions a crown is measured in
MAX_VOXELS = 60_000_000
# a cube cut into six tetrahedra around its diagonal: neighbouring cubes agree on every face
CORNERS = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]])
TETS = np.array([[0, 5, 1, 6], [0, 1, 2, 6], [0, 2, 3, 6], [0, 3, 7, 6], [0, 7, 4, 6], [0, 4, 5, 6]])


def isosurface(V: np.ndarray, level: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
    """The closed surface where the field crosses ``level`` (in cells), facing away from the high side. Every edge has
    exactly two triangles as long as the border of the grid is below the level."""
    inside = V > level
    nx, ny, nz = V.shape
    some = np.zeros((nx - 1, ny - 1, nz - 1), bool)
    every = np.ones_like(some)
    for dx, dy, dz in CORNERS:
        part = inside[dx:nx - 1 + dx, dy:ny - 1 + dy, dz:nz - 1 + dz]
        some |= part
        every &= part
    cells = np.argwhere(some & ~every)
    if not len(cells):
        return np.zeros((0, 3)), np.zeros((0, 3), np.int32)
    stride = np.array([ny * nz, nz, 1])
    ids = ((cells[:, None] + CORNERS[None]) @ stride)                       # (cells, 8) grid points
    tet = ids[:, TETS].reshape(-1, 4)
    flat, high = V.reshape(-1), inside.reshape(-1)
    state = high[tet]
    count = state.sum(1)
    a_side, b_side = [], []                                                 # for each triangle corner: the grid points of its edge
    for lonely, want in ((True, 1), (False, 3)):                            # one corner apart from the other three
        t, s = tet[count == want], state[count == want]
        if len(t):
            k = np.argmax(s if lonely else ~s, axis=1)
            r = np.arange(len(t))
            rest = np.stack([(k + 1) % 4, (k + 2) % 4, (k + 3) % 4], 1)
            a_side.append(np.repeat(t[r, k][:, None], 3, 1))
            b_side.append(t[r[:, None], rest])
    t, s = tet[count == 2], state[count == 2]
    if len(t):                                                              # two and two: a quadrilateral
        order = np.argsort(~s, axis=1, kind="stable")
        q = np.take_along_axis(t, order, 1)
        i0, i1, o0, o1 = q.T
        a_side += [np.stack([i0, i0, i1], 1), np.stack([i0, i1, i1], 1)]
        b_side += [np.stack([o0, o1, o1], 1), np.stack([o0, o1, o0], 1)]
    A, B = np.concatenate(a_side), np.concatenate(b_side)
    lo, hi = np.minimum(A, B), np.maximum(A, B)
    key, where = np.unique(lo.reshape(-1) * np.int64(V.size) + hi.reshape(-1), return_inverse=True)
    u, v = key // V.size, key % V.size
    t = np.clip((level - flat[u]) / np.where(np.abs(flat[v] - flat[u]) < 1e-12, 1.0, flat[v] - flat[u]), 0.04, 0.96)
    pu = np.stack(np.unravel_index(u, V.shape), 1).astype(np.float64)
    pv = np.stack(np.unravel_index(v, V.shape), 1).astype(np.float64)
    P = pu * (1 - t)[:, None] + pv * t[:, None]
    F = where.reshape(-1, 3)
    grid = lambda g: np.stack(np.unravel_index(g, V.shape), -1).astype(np.float64)  # noqa: E731
    out = (np.where(high[A][..., None], grid(B) - grid(A), grid(A) - grid(B))).sum(1)
    normal = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    turn = np.einsum("ij,ij->i", normal, out) < 0
    F[turn] = F[turn][:, ::-1]
    return P, F.astype(np.int32)


def _opaque_points(P, F, UV, M, alphas: dict[int, np.ndarray], step: float, seed: int = 11) -> tuple[np.ndarray, np.ndarray]:
    """Points spread over the painted part of the cards, and the card face each comes from."""
    a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    count = np.clip(np.ceil(area / (step * step) * 2.0).astype(np.int64), 1, 2_000_000)
    if count.sum() > 12_000_000:
        count = np.maximum((count * (12_000_000 / count.sum())).astype(np.int64), 1)
    owner = np.repeat(np.arange(len(F)), count)
    rng = np.random.default_rng(seed)
    r1, r2 = np.sqrt(rng.random(len(owner))), rng.random(len(owner))
    w = np.stack([1 - r1, r1 * (1 - r2), r1 * r2], 1)
    pts = a[owner] * w[:, :1] + b[owner] * w[:, 1:2] + c[owner] * w[:, 2:]
    keep = np.ones(len(owner), bool)
    for m, alpha in alphas.items():
        sel = np.flatnonzero(M[owner] == m)
        if len(sel):
            uv = np.einsum("ij,ijk->ik", w[sel], UV[owner[sel]])
            keep[sel] = heights.sample(alpha, uv.astype(np.float32)) >= 0.5
    return pts[keep], owner[keep]


def crowns_of(P: np.ndarray, F: np.ndarray) -> np.ndarray:
    """Which crown each card face belongs to: sheets that touch, or that stand around the same axis at the same height."""
    ext = float(np.ptp(P[np.unique(F)], axis=0).max()) or 1.0
    q = np.unique(np.round(P[F].reshape(-1, 3) / (ext * 1e-5)).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1, 3)
    n = int(q.max()) + 1
    g = sparse.coo_matrix((np.ones(2 * len(q), np.int8), (np.r_[q[:, 0], q[:, 1]], np.r_[q[:, 1], q[:, 2]])), shape=(n, n))
    comp = np.unique(csgraph.connected_components(g, directed=False)[1][q[:, 0]], return_inverse=True)[1].reshape(-1)
    k = int(comp.max()) + 1
    lo, hi = np.full((k, 3), np.inf), np.full((k, 3), -np.inf)
    for c in range(3):
        np.minimum.at(lo, comp, P[F[:, c]])
        np.maximum.at(hi, comp, P[F[:, c]])
    mid, size = 0.5 * (lo + hi), hi - lo
    wide = np.linalg.norm(size[:, :2], axis=1)
    pairs = cKDTree(mid[:, :2]).query_pairs(0.35 * float(wide.max() or 1.0), output_type="ndarray")
    if len(pairs):
        i, j = pairs.T
        near = np.linalg.norm(mid[i, :2] - mid[j, :2], axis=1) <= 0.3 * np.minimum(wide[i], wide[j])
        both = np.minimum(hi[i, 2], hi[j, 2]) - np.maximum(lo[i, 2], lo[j, 2])
        same = near & (both >= 0.3 * np.maximum(np.minimum(size[i, 2], size[j, 2]), 1e-9))
        i, j = i[same], j[same]
        g = sparse.coo_matrix((np.ones(len(i), np.int8), (i, j)), shape=(k, k))
        return csgraph.connected_components(g, directed=False)[1][comp]
    return comp


def _profile(pts: np.ndarray, zs: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    """For every height: the middle of the crown there and how far it reaches in each direction. Directions no card
    shows are filled in from the ones beside them, never further than the crown is tall or wide."""
    tall = float(np.ptp(pts[:, 2])) or step
    width = float(np.ptp(pts[:, :2], axis=0).max()) or step
    cap = 0.6 * min(tall, width)
    order = np.argsort(pts[:, 2])
    pts = pts[order]
    half = max(1.5 * step, 0.02 * tall)
    middle = np.full((len(zs), 2), np.nan)
    reach = np.full((len(zs), TURN), np.nan)
    for k, z in enumerate(zs):
        i, j = np.searchsorted(pts[:, 2], [z - max(half, 0.1 * tall), z + max(half, 0.1 * tall)])
        if j > i:
            middle[k] = 0.5 * (pts[i:j, :2].min(0) + pts[i:j, :2].max(0))
    seen = ~np.isnan(middle[:, 0])
    for c in range(2):
        middle[:, c] = ndimage.gaussian_filter1d(np.interp(zs, zs[seen], middle[seen, c]), max(0.08 * tall / step, 1.0), mode="nearest")
    angles = (np.arange(TURN) + 0.5) * 2 * np.pi / TURN
    for k, z in enumerate(zs):
        i, j = np.searchsorted(pts[:, 2], [z - half, z + half])
        if j - i < 3:
            continue
        d = pts[i:j, :2] - middle[k]
        far = np.linalg.norm(d, axis=1)
        slot = (np.arctan2(d[:, 1], d[:, 0]) % (2 * np.pi) / (2 * np.pi) * TURN).astype(np.int64) % TURN
        r = np.zeros(TURN)
        np.maximum.at(r, slot, far)
        known = r >= 0.4 * r.max()
        guess = np.minimum(np.interp(angles, angles[known], r[known], period=2 * np.pi), cap)
        reach[k] = ndimage.gaussian_filter1d(np.where(known, r, np.maximum(r, guess)), 0.8, mode="wrap")
    got = ~np.isnan(reach[:, 0])
    inner = (zs >= zs[got].min()) & (zs <= zs[got].max()) if got.any() else got
    for t in range(TURN):
        reach[:, t] = np.where(inner, np.interp(zs, zs[got], reach[got, t]), 0.0) if got.any() else 0.0
    return middle, reach


def _bumps(P: np.ndarray, F: np.ndarray, size: float, depth: float, seed: int = 5) -> np.ndarray:
    """Leaf-sized bumps: every point rises towards the middle of the tuft it belongs to."""
    a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    fn = np.cross(b - a, c - a)
    normal = np.zeros_like(P)
    for k in range(3):
        for axis in range(3):
            normal[:, axis] += np.bincount(F[:, k], weights=fn[:, axis], minlength=len(P))
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    rng = np.random.default_rng(seed)
    cell = np.floor(P / (size * 0.8)).astype(np.int64)
    first = np.unique(cell[(shuffle := rng.permutation(len(P)))], axis=0, return_index=True)[1]
    centres = P[shuffle[first]]
    d = cKDTree(centres).query(P, workers=-1)[0] / size
    return P + normal * (depth * (np.clip(1.0 - d * d, 0.0, 1.0) - 0.45))[:, None]


def solidify(P: np.ndarray, F: np.ndarray, UV: np.ndarray, M: np.ndarray, alphas: dict[int, np.ndarray], *, voxel: float, leaf_depth: float = 0.5,
             rest: Optional[np.ndarray] = None, max_faces: int = 0) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Closed crowns from the cards (P, F) in millimetres. ``alphas``: for each material the share painted at each texel.
    ``rest``: points of the remaining scene, to say which crowns nothing holds up. ``max_faces`` makes the cells larger
    until the surface fits in that many triangles."""
    empty = np.zeros((0, 3)), np.zeros((0, 3), np.int32), {"crowns": 0, "items": []}
    if not len(F):
        return empty
    crown = crowns_of(P, F)
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for g in np.unique(crown):                              # a single sheet has no depth of its own: leave it room
        own = P[np.unique(F[crown == g])]
        low, high = own.min(0), own.max(0)
        room = 0.55 * float((high - low)[:2].max())
        mid = 0.5 * (low + high)
        lo = np.minimum(lo, np.minimum(low, [mid[0] - room, mid[1] - room, low[2]]))
        hi = np.maximum(hi, np.maximum(high, [mid[0] + room, mid[1] + room, high[2]]))
    pad = 4
    while np.prod(np.ceil((hi - lo) / voxel) + 2 * pad + 1) > MAX_VOXELS:
        voxel *= 1.15
    shape = (np.ceil((hi - lo) / voxel) + 2 * pad + 1).astype(int)
    origin = lo - pad * voxel
    pts, owner = _opaque_points(P, F, UV, M, alphas, voxel * 0.7)
    if not len(pts):
        return empty
    solid = np.zeros(shape, bool)
    group = crown[owner]
    sizes = []
    for g in np.unique(group):
        mine = pts[group == g]
        if len(mine) < 12:
            continue
        z0, z1 = mine[:, 2].min(), mine[:, 2].max()
        ks = np.arange(int(np.floor((z0 - origin[2]) / voxel)), int(np.ceil((z1 - origin[2]) / voxel)) + 1)
        zs = origin[2] + ks * voxel
        middle, reach = _profile(mine, zs, voxel)
        reach = ndimage.gaussian_filter1d(reach, max(0.02 * (z1 - z0) / voxel, 0.6), axis=0, mode="constant")
        r_max = float(reach.max()) + voxel
        centre = 0.5 * (middle.min(0) + middle.max(0))
        spread = 0.5 * float(np.ptp(middle, axis=0).max()) + r_max
        i0 = np.maximum(np.floor((centre - spread - origin[:2]) / voxel).astype(int), 0)
        i1 = np.minimum(np.ceil((centre + spread - origin[:2]) / voxel).astype(int) + 1, shape[:2])
        X, Y = np.meshgrid(origin[0] + np.arange(i0[0], i1[0]) * voxel, origin[1] + np.arange(i0[1], i1[1]) * voxel, indexing="ij")
        for k, m, r in zip(ks, middle, reach):
            if not 0 <= k < shape[2] or r.max() < voxel:
                continue
            dx, dy = X - m[0], Y - m[1]
            turn = (np.arctan2(dy, dx) % (2 * np.pi)) / (2 * np.pi) * TURN - 0.5
            at = np.floor(turn).astype(int)
            w = turn - at
            limit = r[at % TURN] * (1 - w) + r[(at + 1) % TURN] * w
            solid[i0[0]:i1[0], i0[1]:i1[1], k] |= dx * dx + dy * dy <= limit * limit
        sizes.append(float(min(z1 - z0, 2 * r_max)))
    if not sizes:
        return empty
    parts, n = ndimage.label(solid)
    volume = np.bincount(parts.reshape(-1), minlength=n + 1)
    volume[0] = 0
    solid &= (volume >= max(0.01 * volume.max(), 27))[parts]                # crumbs a printer would drop
    soft = ndimage.gaussian_filter(solid.astype(np.float32), max(1.0, 0.02 * float(np.median(sizes)) / voxel))
    soft[[0, -1]] = 0
    soft[:, [0, -1]] = 0
    soft[:, :, [0, -1]] = 0
    Q, T = isosurface(soft)
    if not len(T):
        return empty
    if 0 < max_faces < len(T):
        return solidify(P, F, UV, M, alphas, voxel=voxel * 1.04 * (len(T) / max_faces) ** 0.5, leaf_depth=leaf_depth, rest=rest, max_faces=max_faces)
    Q = Q * voxel + origin
    tuft = float(np.clip(0.11 * np.median(sizes), 3 * voxel, 8.0))
    if leaf_depth > 0:
        Q = _bumps(Q, T, tuft, min(leaf_depth, 0.35 * tuft))
    parts, n = ndimage.label(soft > 0.5)
    held = np.zeros(n + 1, bool)
    if rest is not None and len(rest):
        near = ndimage.grey_dilation(parts, size=(5, 5, 5))
        cell = np.round((rest - origin) / voxel).astype(int)
        ok = ((cell >= 0) & (cell < shape)).all(1)
        held[np.unique(near[tuple(cell[ok].T)])] = True
    g = sparse.coo_matrix((np.ones(2 * len(T), np.int8), (np.r_[T[:, 0], T[:, 1]], np.r_[T[:, 1], T[:, 2]])), shape=(len(Q), len(Q)))
    shell = csgraph.connected_components(g, directed=False)[1]
    a, b, c = Q[T[:, 0]], Q[T[:, 1]], Q[T[:, 2]]
    inside = np.bincount(shell[T[:, 0]], np.einsum("ij,ij->i", a, np.cross(b, c)) / 6.0)
    items = []
    for s in np.argsort(-inside):
        own = Q[shell == s]
        if inside[s] <= 0:                                                  # the wall of a hollow inside a crown
            continue
        cell = np.clip(np.round((own[:: max(len(own) // 50, 1)] - origin) / voxel).astype(int), 0, shape - 1)
        names = np.unique(ndimage.grey_dilation(parts, size=(3, 3, 3))[tuple(cell.T)]) if n < 4 else np.unique(parts[tuple(cell.T)])
        items.append({"size_mm": [round(float(v), 2) for v in np.ptp(own, axis=0)], "volume_mm3": round(float(inside[s]), 2),
                      "bottom_mm": round(float(own[:, 2].min()), 2), "held": bool(held[names[names > 0]].any())})
    return Q, T, {"crowns": len(items), "cards": int(len(np.unique(crown))), "voxel_mm": round(voxel, 3), "tuft_mm": round(tuft, 2),
                  "volume_mm3": round(float(inside.sum()), 2), "triangles": int(len(T)), "items": items[:40]}


def topology(P: np.ndarray, F: np.ndarray) -> dict[str, Any]:
    """Is it a closed, outward-facing surface: edges with one face, with more than two, walked twice the same way."""
    a, b = F.reshape(-1).astype(np.int64), F[:, [1, 2, 0]].reshape(-1).astype(np.int64)
    n = len(P)
    _, count = np.unique(np.minimum(a, b) * n + np.maximum(a, b), return_counts=True)
    _, way = np.unique(a * n + b, return_counts=True)
    volume = float(np.einsum("ij,ij->i", P[F[:, 0]], np.cross(P[F[:, 1]], P[F[:, 2]])).sum() / 6.0)
    return {"open_edges": int((count == 1).sum()), "non_manifold_edges": int((count > 2).sum()), "repeated_directions": int((way > 1).sum()),
            "volume_mm3": round(volume, 2), "closed": bool((count == 2).all() and (way == 1).all())}
