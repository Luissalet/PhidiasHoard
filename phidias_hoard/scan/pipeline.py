"""The chain of steps over a scan. The scan itself is never touched: every step can be switched off or adjusted, and only
what comes after it is worked out again. Lengths go in and out in real millimetres; inside, the mesh stays in the size it
was read at and one number says how many real millimetres each of its millimetres is worth, so fixing the scale cannot
lose anything on the way."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np
from scipy.spatial import cKDTree

from ..hoard_link.atomic import replace_with_retry
from . import geom, steps, surface

VERSION = 1


@dataclass(frozen=True)
class Control:
    key: str
    kind: str                                                # mm, share, count, bool, picks, plane
    default: Any = None
    low: float = 0.0
    high: float = 1.0
    label: tuple[str, str] = ("", "")
    empty: tuple[str, str] = ("", "")                        # what "nothing given" means


@dataclass(frozen=True)
class Step:
    key: str
    label: tuple[str, str]
    run: Callable[..., Any]
    controls: tuple[Control, ...] = ()
    on: bool = True


AUTO = ("Automático", "Automatic")
STEPS: tuple[Step, ...] = (
    Step("table", ("Quitar la mesa", "Remove the table"), steps.table, (
        Control("extra", "mm", 0.0, 0, 10, ("Cortar más arriba", "Cut higher")),
        Control("plane", "plane", None, label=("Tres puntos de la mesa", "Three points on the table")))),
    Step("loose", ("Quitar lo suelto", "Remove loose pieces"), steps.loose, (
        Control("share", "share", 0.02, 0, 0.5, ("Tamaño mínimo", "Smallest kept")),
        Control("picks", "picks", None, label=("Trozos elegidos", "Chosen pieces")))),
    Step("smooth", ("Alisar el ruido", "Smooth the noise"), steps.smooth, (
        Control("strength", "share", 0.5, 0, 1, ("Fuerza", "Strength")),
        Control("limit", "mm", None, 0, 5, ("Movimiento máximo", "Furthest move"), AUTO))),
    Step("symmetry", ("Completar por simetría", "Complete by symmetry"), steps.symmetry, (
        Control("share", "share", 0.72, 0.4, 1, ("Parecido necesario", "Match needed")),
        Control("even", "bool", False, label=("Igualar las dos mitades", "Even out both halves")))),
    Step("holes", ("Cerrar agujeros", "Close holes"), steps.holes, (
        Control("swell", "share", 0.5, 0, 1, ("Curvatura", "Curvature")),
        Control("fringe", "count", 1, 0, 6, ("Recortar el borde roto", "Trim the torn edge")),
        Control("largest", "mm", None, 0, 500, ("Diámetro máximo", "Largest opening"), ("Todos", "All")))),
    Step("base", ("Base plana", "Flat base"), steps.base, (
        Control("cut", "mm", None, 0, 100, ("Rebanar por abajo", "Slice off the bottom"), AUTO),)),
    Step("solid", ("Dejarlo estanco", "Make it watertight"), steps.solid),
    Step("lighten", ("Reducir triángulos", "Reduce triangles"), steps.lighten, (
        Control("error", "mm", None, 0, 2, ("Desviación máxima", "Largest deviation"), AUTO),
        Control("faces", "count", 0, 0, 5_000_000, ("Triángulos", "Triangles"), ("Los que hagan falta", "As many as needed")))),
)
BY_KEY = {s.key: s for s in STEPS}


def defaults() -> dict[str, dict[str, Any]]:
    return {s.key: {"on": s.on, **{c.key: c.default for c in s.controls}} for s in STEPS}


def schema() -> list[dict[str, Any]]:
    two = lambda t: {"es": t[0], "en": t[1]}
    return [{"key": s.key, "label": two(s.label), "on": s.on,
             "controls": [{"key": c.key, "kind": c.kind, "default": c.default, "low": c.low, "high": c.high, "label": two(c.label), "empty": two(c.empty)}
                          for c in s.controls]} for s in STEPS]


def settle(wanted: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Validated settings of every step."""
    out = defaults()
    for key, values in (wanted or {}).items():
        if key not in BY_KEY:
            raise ValueError(f"Unknown step: {key}. Steps: {', '.join(BY_KEY)}")
        known = {c.key: c for c in BY_KEY[key].controls}
        for name, value in dict(values).items():
            if name == "on":
                out[key]["on"] = bool(value)
                continue
            if name not in known:
                raise ValueError(f"Step {key} has no control {name}. It has: on, {', '.join(known)}")
            c = known[name]
            if c.kind == "bool":
                value = bool(value)
            elif c.kind in ("mm", "share", "count") and value is not None:
                value = float(np.clip(float(value), c.low, c.high))
                value = int(value) if c.kind == "count" else value
            elif c.kind in ("mm", "share", "count") and c.default is not None and c.kind != "mm":
                value = c.default
            out[key][name] = value
    return out


# ------------------------------------------------------------------------------------------------------------ results
@dataclass
class Stage:
    key: str                                                 # name of the step; "scan" for what was read
    P: np.ndarray
    F: np.ndarray
    ctx: dict[str, Any]
    report: dict[str, Any] = field(default_factory=dict)


def _pack(ctx) -> str:
    def plain(v):
        if isinstance(v, np.ndarray):
            return {"$a": v.tolist()}
        if isinstance(v, dict):
            return {k: plain(x) for k, x in v.items()}
        if isinstance(v, (tuple, list)):
            return [plain(x) for x in v]
        return v.item() if isinstance(v, np.generic) else v
    return json.dumps(plain(ctx))


def _unpack(text) -> Any:
    return json.loads(text, object_hook=lambda d: np.array(d["$a"]) if set(d) == {"$a"} else d)


class Chain:
    """Runs the steps of one scan and keeps each result on disk under a name that depends on everything before it."""

    def __init__(self, folder: Path, keep: int = 48):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.keep = keep

    def _file(self, name: str) -> Path:
        return self.folder / f"{name}.npz"

    def load(self, name: str) -> Stage | None:
        path = self._file(name)
        try:
            with np.load(path, allow_pickle=False) as z:
                meta = _unpack(str(z["meta"]))
                stage = Stage(meta["key"], z["P"].astype(np.float64), z["F"].astype(np.int64), meta["ctx"], meta["report"])
            path.touch()
            return stage
        except (OSError, KeyError, ValueError):
            return None

    def save(self, name: str, stage: Stage) -> None:
        temp = self._file(name + ".part")
        np.savez(temp, P=stage.P, F=stage.F.astype(np.int32), meta=_pack({"key": stage.key, "ctx": stage.ctx, "report": stage.report}))
        replace_with_retry(temp, self._file(name))
        old = sorted((f for f in self.folder.glob("*.npz") if not f.name.startswith("scan")), key=lambda f: -f.stat().st_mtime)
        for f in old[self.keep:]:
            f.unlink(missing_ok=True)

    def plan(self, seed: str, settings: dict[str, dict[str, Any]], scale: float) -> list[tuple[Step, dict[str, Any], str]]:
        """The steps that are on, what each gets (in the mesh's own millimetres) and the name of its result."""
        out, name = [], seed
        for step in STEPS:
            values = settings[step.key]
            if not values["on"]:
                continue
            given = {}
            for c in step.controls:
                v = values[c.key]
                if v is None:
                    continue
                if c.kind == "mm":
                    v = v / scale
                elif c.kind == "plane":
                    v = (np.asarray(v, float) / scale).round(9).tolist()
                elif c.kind == "picks":
                    v = [{"at": (np.asarray(p["at"], float) / scale).round(9).tolist(), "keep": bool(p.get("keep"))} for p in v]
                given[c.key] = round(v, 9) if isinstance(v, float) else v
            name = hashlib.sha1(json.dumps([VERSION, name, step.key, given], sort_keys=True).encode()).hexdigest()[:20]
            out.append((step, given, name))
        return out

    def run(self, first: Stage, plan, say: Callable[[str, float], None] | None = None) -> list[Stage]:
        stages, current, seen = [], first, None
        for i, (step, given, name) in enumerate(plan):
            if step.key not in ("table", "loose") and seen is None:
                seen = (geom.sample(current.P, current.F, 30_000)[0], np.linalg.inv(current.ctx["move"]))
            done = self.load(name)
            if done is None:
                if say:
                    say(step.key, i / len(plan))
                ctx = dict(current.ctx)
                tell = (lambda x, i=i, key=step.key: say(key, (i + min(x, 1)) / len(plan))) if say else None
                P, F, report = step.run(current.P, current.F, ctx, say=tell, **given)
                if not len(F):                               # a step that leaves nothing is a wrong guess, not a result
                    P, F, ctx, report = current.P, current.F, dict(current.ctx), {**report, "skipped": "empty"}
                report["triangles"] = int(len(F))
                if seen is not None:
                    report["drift"] = drift(seen, P, F, ctx["move"])
                done = Stage(step.key, P, F, ctx, report)
                self.save(name, done)
            stages.append(done)
            current = done
        return stages


def drift(seen, P, F, move) -> dict[str, float]:
    """How far the result is from what the scanner saw of the object: nothing may wander off along the way."""
    Q, back = seen
    T = move @ back
    d, _, _ = geom.Closest(P, F, most=300_000).query(Q @ T[:3, :3].T + T[:3, 3])
    return {"mean": float(d.mean()), "p95": float(np.quantile(d, 0.95)), "max": float(d.max())}


def first_stage(P, F, move: np.ndarray) -> Stage:
    P, F = geom.tidy(P, F)
    if not len(F):
        raise ValueError("the scan has no surface")
    noise = steps.roughness(P, F)
    return Stage("scan", P, F, {"move": move, "noise": noise}, {"triangles": int(len(F)), "noise": noise, "check": geom.check(P, F)})


def paint(P, F, ctx, cloud, colours) -> np.ndarray | None:
    """A colour per point of a result, taken from the scan. What the scanner did not see takes it from the mirrored half,
    or from the nearest place it saw."""
    if cloud is None or colours is None or not len(cloud):
        return None
    move = ctx["move"]
    Q = cloud @ move[:3, :3].T + move[:3, 3]
    if ctx.get("table"):                                    # the colour of the table is not the object's
        keep = Q[:, 2] > ctx["table"]["cut"] * 1.2 + (float(P[:, 2].min()) if ctx.get("flat") else 0.0)
        Q, colours = Q[keep], colours[keep]
        if not len(Q):
            return None
    tree = cKDTree(Q)
    d, idx = tree.query(P, k=6, workers=-1)
    if ctx.get("mirror") is not None:
        n, o = ctx["mirror"]
        n = np.asarray(n)
        far = d[:, 0] > 3 * max(np.median(d[:, 0]), geom.edge_length(P, F, 0.25))
        if far.any():
            d2, idx2 = tree.query(steps._mirror(P[far], n, o), k=6, workers=-1)
            better = d2[:, 0] < 0.5 * d[far, 0]
            rows = np.flatnonzero(far)[better]
            d[rows], idx[rows] = d2[better], idx2[better]
    w = 1 / (d + 0.25 * np.median(d) + 1e-9) ** 2
    c = np.einsum("nk,nkj->nj", w, colours[idx].astype(float)) / w.sum(1, keepdims=True)
    return np.clip(np.round(c), 0, 255).astype(np.uint8)


def from_cloud(P, N, say=None):
    P0 = P
    odd = surface.lonely(P)
    P, N = P[~odd], None if N is None else N[~odd]
    V, F, report = surface.from_points(P, N, say=say)
    return V, F, {**report, "points_read": len(P0), "stray": int(odd.sum())}
