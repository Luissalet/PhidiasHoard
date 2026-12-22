"""The blades: thin solids that, taken away from the figure, leave it in two at one place and touch nothing else.

A plane that crossed the whole figure would also cut the hand that hangs next to the thigh. Each blade covers only the
part of the section that belongs to the limb (``local_blade``), or follows a line drawn on the surface and closes it with
the smoothest skin that spans it (``seam_blade``)."""

from __future__ import annotations

from typing import Optional

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu

from .section import Frame, Region, _area
from .solid import kernel

GAP = 0.04          # mm between the two faces of a cut: enough for the solid to come apart, nothing on paper


def local_blade(frame: Frame, region: Region, others: list[Region], gap: float = GAP, margin: float = 0.6):
    m3 = kernel()
    CS = m3.CrossSection
    around = min([float(np.linalg.norm(region.outline[:, None] - o.outline[None, ::max(1, len(o.outline) // 200)], axis=2).min())
                  for o in others if len(o.outline)] + [9e9]) if others else 9e9
    grow = min(margin, max(0.45 * around, 0.02))
    outline = region.outline if _area(region.outline) > 0 else region.outline[::-1]
    flat = CS([outline]).offset(grow, m3.JoinType.Round, 2.0, 24)
    for o in others:
        flat = flat - CS([o.outline if _area(o.outline) > 0 else o.outline[::-1]]).offset(min(0.2, 0.4 * around), m3.JoinType.Round, 2.0, 16)
    thick = max(gap, 0.01)
    return m3.Manifold.extrude(flat, thick).translate((0, 0, -thick / 2)).transform(frame.back).as_original()


def through_blade(frame: Frame, reach: float, gap: float = GAP):
    m3 = kernel()
    thick = max(gap, 0.01)
    return m3.Manifold.cube((2 * reach, 2 * reach, thick), True).transform(frame.back).as_original()


# seams ---------------------------------------------------------------------------------------------------------------

def resample(L: np.ndarray, count: int) -> np.ndarray:
    """A closed line with its points at equal distances."""
    closed = np.vstack([L, L[:1]])
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))]
    t = np.linspace(0, d[-1], count + 1)[:-1]
    return np.stack([np.interp(t, d, closed[:, k]) for k in range(3)], 1)


def smooth_loop(L: np.ndarray, times: int) -> np.ndarray:
    for _ in range(times):
        L = 0.5 * L + 0.25 * (np.roll(L, 1, 0) + np.roll(L, -1, 0))
    return L


def loop_frame(L: np.ndarray) -> Frame:
    """The plane that fits a closed line best; its normal follows the way the line turns."""
    c = L.mean(0)
    area = 0.5 * np.cross(L - c, np.roll(L, -1, 0) - c).sum(0)
    if np.linalg.norm(area) < 1e-9:
        area = np.linalg.svd(L - c)[2][2]
    return Frame.of(c, area)


def flatten(L: np.ndarray, amount: float) -> np.ndarray:
    """The line brought towards its plane: 0 as drawn, 1 flat."""
    fr = loop_frame(L)
    return L - np.clip(amount, 0, 1) * fr.height(L)[:, None] * fr.n


def membrane(L: np.ndarray, rings: int = 10) -> tuple[np.ndarray, np.ndarray]:
    """The smoothest skin that spans a closed line: every inner point is the mean of its neighbours. Points and triangles."""
    n = len(L)
    c = L.mean(0)
    total = n * rings + 1                                    # ring 0 is the line, the last point is the middle
    P = np.zeros((total, 3))
    for r in range(rings):
        P[r * n:(r + 1) * n] = L + (c - L) * (r / rings)
    P[-1] = c
    idx = lambda r, k: r * n + (k % n)                        # noqa: E731
    F = []
    k = np.arange(n)
    for r in range(rings - 1):
        a, b = idx(r, k), idx(r, k + 1)
        d, e = idx(r + 1, k), idx(r + 1, k + 1)
        F += [np.stack([a, b, e], 1), np.stack([a, e, d], 1)]
    F.append(np.stack([idx(rings - 1, k), idx(rings - 1, k + 1), np.full(n, total - 1)], 1))
    F = np.concatenate(F)
    # cotangent weights on the starting cone would be nicer; ring weights by length are enough and never negative
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    e = np.unique(np.sort(e, 1), axis=0)
    w = 1.0 / np.maximum(np.linalg.norm(P[e[:, 0]] - P[e[:, 1]], axis=1), 1e-6)
    A = sparse.coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(total, total)).tocsr()
    lap = sparse.diags(np.asarray(A.sum(1)).ravel()) - A
    free = np.arange(n, total)
    P[free] = splu(lap[free][:, free].tocsc()).solve(-(lap[free][:, :n] @ P[:n]))
    return P, F


def seam_blade(L: np.ndarray, outward: np.ndarray, gap: float = GAP, margin: float = 1.0):
    """The blade for a line drawn on the surface. ``outward`` is the way out of the solid at each point: the skin goes on
    a little past the surface so nothing stays joined."""
    m3 = kernel()
    n = len(L)
    P, F = membrane(L)
    T = np.roll(L, -1, 0) - np.roll(L, 1, 0)
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-9)
    out = outward - (outward * T).sum(1, keepdims=True) * T
    skin = L - P[n:2 * n] if len(P) > 2 * n else L - L.mean(0)   # the way the skin itself leaves the body
    skin -= (skin * T).sum(1, keepdims=True) * T
    unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)   # noqa: E731
    way = unit(0.5 * unit(out) + 0.5 * unit(skin))
    way = unit(smooth_loop(way, 6))
    rim = L + way * margin
    P = np.vstack([P, rim])
    k = np.arange(n)
    a, b, d, e = k, (k + 1) % n, len(P) - n + k, len(P) - n + (k + 1) % n
    F = np.vstack([F, np.stack([d, e, b], 1), np.stack([d, b, a], 1)])
    N = np.zeros_like(P)
    face = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    for c in range(3):
        np.add.at(N, F[:, c], face)
    N = unit(N)
    half = max(gap, 0.02) / 2
    top, bottom = P + N * half, P - N * half
    m = len(P)
    side = np.vstack([np.stack([d + m, e + m, e], 1), np.stack([d + m, e, d], 1)])
    V = np.vstack([top, bottom])
    T_ = np.vstack([F, F[:, ::-1] + m, side])
    blade = m3.Manifold(m3.Mesh(vert_properties=V.astype(np.float32), tri_verts=T_.astype(np.uint32)))
    if blade.status() != m3.Error.NoError:
        raise ValueError("La línea se cruza consigo misma: dibújala con menos vueltas.")
    if blade.volume() < 0:
        blade = m3.Manifold(m3.Mesh(vert_properties=V.astype(np.float32), tri_verts=T_[:, ::-1].astype(np.uint32)))
    return blade.as_original()


def outward_at(points: np.ndarray, P: np.ndarray, F: np.ndarray, near: Optional[int] = None) -> np.ndarray:
    """The surface normal at the nearest triangles to each point, averaged."""
    from scipy.spatial import cKDTree
    face = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    d, k = cKDTree(P[F].mean(1)).query(points, k=min(near or 12, len(F)), workers=-1)
    n = face[k].sum(1)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
