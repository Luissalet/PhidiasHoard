"""Volume and printed weight of a mesh in millimetres: the walls follow the skin and the rest is filled at the infill."""

from __future__ import annotations

from typing import Any

import numpy as np

#: g/cm3 of the usual filaments and resins.
DENSITY = {"pla": 1.24, "petg": 1.27, "abs": 1.04, "asa": 1.07, "tpu": 1.21, "pa": 1.14, "pc": 1.20, "pla-cf": 1.29, "petg-cf": 1.30, "resin": 1.18}
LINE_MM = 0.42


def skin(P: np.ndarray, F: np.ndarray) -> float:
    return float(np.linalg.norm(np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]), axis=1).sum()) / 2.0


def measures(P: np.ndarray, F: np.ndarray, use: dict[str, Any], *, walled: float | None = None) -> dict[str, Any]:
    """``walled``: the skin under the relief, in mm2. The inner walls run along it and not along every groove."""
    a, b, c = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    cross = np.cross(b - a, c - a)
    volume = abs(float((a * cross).sum()) / 6.0)
    surface = float(np.linalg.norm(cross, axis=1).sum()) / 2.0
    shell = min(volume, (walled or surface) * use["walls"] * LINE_MM)
    grams = (shell + (volume - shell) * use["infill"]) * DENSITY[use["filament"]] / 1000.0
    return {"bbox_mm": [round(float(v), 2) for v in (P.max(0) - P.min(0))] if len(P) else [0, 0, 0], "volume_mm3": round(volume, 1), "surface_mm2": round(surface, 1),
            "weight": {"grams": round(grams, 2), "filament": use["filament"], "infill": use["infill"], "walls": use["walls"]}}
