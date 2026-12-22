"""A drawing that goes round a part: along its outline and up its profile, closed without a seam.

Seen from the sides (``patterns.triplanar``) a round part mixes two drawings where they meet. Here the drawing follows the
part: the distance along its outline is one coordinate, the distance up its profile the other, and a whole number of tiles
closes the turn. It holds for pots, knobs, columns and boxes alike; a part that does not go round once keeps the other way."""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from . import heights, patterns

ANGLES, LEVELS = 240, 72


def around(points: np.ndarray, faces: np.ndarray, normals: np.ndarray, areas: np.ndarray) -> Optional[dict[str, Any]]:
    """The outline and the profile of some triangles that go round the vertical, or None when they do not.
    ``normals`` and ``areas`` are those of ``faces``; the points are in millimetres."""
    upright = np.abs(normals[:, 2]) < 0.93
    if not upright.any() or areas[upright].sum() < 0.4 * areas.sum():
        return None
    faces, areas = faces[upright], areas[upright]
    rng = np.random.default_rng(7)
    owner = rng.choice(len(faces), 40_000, p=areas / areas.sum())
    a, b = np.sqrt(rng.random(len(owner)))[:, None], rng.random(len(owner))[:, None]
    corner = points[faces[owner]]
    at = corner[:, 0] * (1 - a) + corner[:, 1] * (a * (1 - b)) + corner[:, 2] * (a * b)
    centre = (at[:, :2].min(0) + at[:, :2].max(0)) / 2
    x, y, z = at[:, 0] - centre[0], at[:, 1] - centre[1], at[:, 2]
    r, turn = np.hypot(x, y), np.arctan2(x, -y)                       # nothing at the front, half a turn at the back
    low, high = float(z.min()), float(z.max())
    if high - low < 1e-6 or r.mean() < 1e-6:
        return None
    slot = np.minimum(((turn + np.pi) / (2 * np.pi) * ANGLES).astype(int), ANGLES - 1)
    if np.count_nonzero(np.bincount(slot // 4, minlength=ANGLES // 4)) < 0.97 * (ANGLES // 4):
        return None
    level = np.minimum(((z - low) / (high - low) * LEVELS).astype(int), LEVELS - 1)
    n = np.bincount(level, minlength=LEVELS)
    levels = low + (np.arange(LEVELS) + 0.5) * (high - low) / LEVELS
    radius = np.interp(levels, levels[n > 0], (np.bincount(level, weights=r, minlength=LEVELS)[n > 0] / n[n > 0]))
    share = r / np.maximum(np.interp(z, levels, radius), 1e-9)
    order = np.lexsort((share, slot))
    counts = np.bincount(slot, minlength=ANGLES)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    angles = -np.pi + (np.arange(ANGLES) + 0.5) * 2 * np.pi / ANGLES
    has = counts > 0
    middle = share[order][np.minimum(starts + counts // 2, len(share) - 1)]
    outline = np.interp(angles, angles[has], middle[has], period=2 * np.pi)
    off = np.abs(share / np.maximum(np.interp(turn, angles, outline, period=2 * np.pi), 1e-9) - 1)
    if np.percentile(off, 80) > 0.12:                                  # two walls at the same angle, or a part with arms
        return None
    grid = np.linspace(-np.pi, np.pi, ANGLES * 2 + 1)
    rim = np.interp(grid, angles, outline, period=2 * np.pi)
    edge = np.stack([rim * np.sin(grid), -rim * np.cos(grid)], 1)
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(edge, axis=0), axis=1))])
    up = np.concatenate([[0], np.cumsum(np.hypot(np.diff(levels), np.diff(radius)))])
    return {"centre": centre, "turn": grid, "along": along / along[-1], "levels": levels, "up": up, "radius": radius,
            "mean": float(np.interp(z, levels, radius).mean()), "length": float(along[-1] * np.interp(z, levels, radius).mean()),
            "middle": float((up[0] + up[-1]) / 2)}


def place(points: np.ndarray, way: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """How far round (-0.5..0.5 of a turn, 0 at the front) and how far up (millimetres) each point is."""
    x, y = points[:, 0] - way["centre"][0], points[:, 1] - way["centre"][1]
    z = points[:, 2]
    up = np.interp(z, way["levels"], way["up"]) + np.minimum(z - way["levels"][0], 0) + np.maximum(z - way["levels"][-1], 0)
    return np.interp(np.arctan2(x, -y), way["turn"], way["along"]) - 0.5, up


def height(name: str, points: np.ndarray, normals: np.ndarray, size_mm: float, way: dict[str, Any], turn: float = 0.0) -> np.ndarray:
    """The pattern's height (-1..1) at each point, its rows level and closed round the part. The tops take it seen from above."""
    tile, period = patterns.pattern(name), max(size_mm, 0.05) * patterns.CELLS[name]
    tiles = max(1, round(way["length"] / period))
    round_, up = place(points, way)
    u, v = round_ * tiles, up * tiles / way["length"]
    cos, sin = np.cos(np.radians(turn)), np.sin(np.radians(turn))

    def seen(s, t):
        return heights.sample(tile, np.stack([s * cos + t * sin, t * cos - s * sin], 1) if turn else np.stack([s, t], 1))

    narrow = np.interp(points[:, 2], way["levels"], way["radius"]) / way["mean"]
    flat = np.maximum(np.clip((np.abs(normals[:, 2]) - 0.8) / 0.15, 0, 1), np.clip((0.45 - narrow) / 0.2, 0, 1))
    flat = flat * flat * (3 - 2 * flat)
    return (seen(u, v) * (1 - flat) + seen(points[:, 0] / period, points[:, 1] / period) * flat).astype(np.float32)
