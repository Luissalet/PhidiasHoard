"""Directional mesh measurements in the shared millimetre frame, before game export."""

from __future__ import annotations

import numpy as np


def uv_stats(triangles):
    finite = np.isfinite(triangles).all(axis=(1, 2))
    outside = ((triangles < -1e-6) | (triangles > 1.000001)).any(axis=(1, 2))
    a, b, c = triangles[finite].transpose(1, 0, 2)
    twice_area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    return {"triangles": len(triangles), "outside": int((finite & outside).sum()),
            "degenerate": int((np.abs(twice_area) < 2e-12).sum()), "invalid": int((~finite).sum())}


def _positions(mesh):
    """Keep sharp vertices and cover the interiors of large faces in physical area order."""
    for index in np.linspace(0, len(mesh.vertices) - 1, min(len(mesh.vertices), 8192), dtype=int):
        yield mesh.vertices[int(index)].co
    mesh.calc_loop_triangles()
    triangles = mesh.loop_triangles
    areas = np.empty(len(triangles), dtype=np.float32)
    triangles.foreach_get("area", areas)
    cumulative = np.cumsum(areas, dtype=np.float64)
    if not len(cumulative) or cumulative[-1] <= 0:
        raise ValueError("An asset surface cannot be empty.")
    # Stratify by area, then use a fixed low-discrepancy sequence in barycentric coordinates.
    n = np.arange(8192) + 0.5
    indices = np.searchsorted(cumulative, n * (cumulative[-1] / len(n)), side="right")
    roots = np.sqrt((n * 0.7548776662) % 1)
    fractions = (n * 0.5698402910) % 1
    for i, u, v in zip(indices, roots, fractions):
        a, b, c = (mesh.vertices[int(j)].co for j in triangles[int(i)].vertices)
        yield a * float(1 - u) + b * float(u * (1 - v)) + c * float(u * v)


def _sample(source, target, graph):
    """Query the closest point on the target triangles, not the closest target vertex."""
    from mathutils.bvhtree import BVHTree

    tree = BVHTree.FromObject(target, graph, deform=False)
    rows = []
    for position in _positions(source.data):
        nearest, _, _, distance = tree.find_nearest(position)
        if nearest is None:
            raise ValueError("No matching surface in asset comparison.")
        rows.append((*position, distance))
    return np.asarray(rows, dtype=np.float64)


def describe(samples):
    distances = samples[:, 3]
    peak = samples[np.argmax(distances)]
    return {"samples": len(samples), "mean_mm": round(float(distances.mean()), 6),
            "p95_mm": round(float(np.percentile(distances, 95)), 6),
            "max_mm": round(float(peak[3]), 6), "peak_xyz_mm": peak[:3].round(5).tolist()}


def measure(high, low, graph, uv, root):
    original = _sample(high, low, graph)
    reduced = _sample(low, high, graph)
    np.savez(root / "deviation.npz", original=original, reduced=reduced)
    before, after = np.asarray(high.dimensions), np.asarray(low.dimensions)
    return {"high_to_low": describe(original), "low_to_high": describe(reduced),
            "sampling": "up to 8192 vertices plus 8192 area-stratified points on each mesh",
            "high_mm": before.round(5).tolist(), "low_mm": after.round(5).tolist(),
            "delta_mm": (after - before).round(5).tolist(), "uv": uv_stats(uv)}


def plot(folder, report):
    """Two rows and three orthogonal projections, on a common linear distance scale."""
    from PIL import Image, ImageDraw, ImageFont

    path = folder / "deviation.npz"
    with np.load(path) as data:
        rows = [data["original"], data["reduced"]]
    path.unlink()
    image = Image.new("RGB", (1080, 800), "#121a20")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default(size=18)
    except TypeError:
        font = ImageFont.load_default()
    label = "#e7f2ef"
    maximum = max(report[key]["max_mm"] for key in ("high_to_low", "low_to_high"))
    palette = np.array([[45, 122, 161], [56, 199, 183], [255, 210, 96], [255, 98, 68]])
    colors = np.array([np.interp(np.linspace(0, 3, 256), range(4), channel) for channel in palette.T]).T.astype(int).tolist()
    draw.text((24, 21), "0 mm", label, font=font)
    for i, color in enumerate(colors):
        draw.rectangle((115 + 3*i, 22, 117 + 3*i, 39), fill=tuple(color))
    draw.text((906, 21), f"{maximum:.5g} mm", label, font=font)
    all_points = np.vstack(rows)[:, :3]
    centre = (all_points.min(0) + all_points.max(0)) / 2
    scale = 275 / max(1e-9, np.ptp(all_points, axis=0).max())
    for i, samples in enumerate(rows):
        samples = samples[np.argsort(samples[:, 3])]
        xyz = (samples[:, :3] - centre) * scale
        indices = np.clip(samples[:, 3] * 255 / maximum, 0, 255).astype(int) if maximum else np.zeros(len(samples), int)
        caption = "A > B" if not i else "B > A"
        top = 60 + i * 365
        for j, (x, y) in enumerate(((0, 2), (0, 1), (1, 2))):
            left = 18 + j * 352
            draw.rounded_rectangle((left, top, left + 340, top + 350), 10, "#1c2933")
            draw.text((left + 14, top + 11), caption + "      " + "XYZ"[x] + " / " + "XYZ"[y], label, font=font)
            for u, v, index in zip(left + 170 + xyz[:, x], top + 189 - xyz[:, y], indices):
                draw.ellipse((u-2, v-2, u+2, v+2), fill=tuple(colors[index]))
            if indices[-1] > 0:
                draw.ellipse((u-7, v-7, u+7, v+7), outline=label, width=2)
    image.save(folder / "asset_quality.png")
