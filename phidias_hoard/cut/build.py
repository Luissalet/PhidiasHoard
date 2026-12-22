"""From the figure and a list of cuts to the parts: made in one go, joined by what each cut asks for, checked."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import numpy as np

from . import cutters, joints, section
from .section import Frame, Region, Room
from .solid import Solid, kernel, light, note, unpack


@dataclass
class Part:
    id: str
    name: str
    body: Any
    cuts: list[str] = field(default_factory=list)
    faces: list[np.ndarray] = field(default_factory=list)   # which way its cut faces look
    at: Optional[np.ndarray] = None                          # a point deep inside, to know it again
    loose: bool = False
    info: dict[str, Any] = field(default_factory=dict)
    shift: np.ndarray = field(default_factory=lambda: np.zeros(3))
    _mid: Any = None
    _small: Any = None

    @property
    def mid(self):
        """The part with fewer triangles, for what does not need them all."""
        if self._mid is None:
            self._mid = light(self.body, 40_000)
        return self._mid

    @property
    def small(self):
        if self._small is None:
            self._small = light(self.mid, 6_000)
        return self._small


@dataclass
class Result:
    parts: list[Part]
    cuts: list[dict[str, Any]]
    notes: list[dict[str, Any]]


def _seam(solid: Solid, cut: dict[str, Any], surface: dict[str, np.ndarray]):
    L = np.asarray(cut["line"], float).reshape(-1, 3)
    if len(L) < 6:
        raise ValueError("La línea es demasiado corta.")
    length = float(np.linalg.norm(np.roll(L, -1, 0) - L, axis=1).sum())
    L = cutters.resample(L, int(np.clip(length / 0.9, 48, 260)))
    L = cutters.smooth_loop(L, int(cut.get("smooth") or 0))
    L = cutters.flatten(L, float(cut.get("flatness") or 0))
    out = cutters.outward_at(L, surface["P"], surface["F"])
    frame = cutters.loop_frame(L)
    sag = float(np.abs(frame.height(L)).max())
    margin = float(np.clip(0.02 * length, 0.8, 2.5))
    blade = cutters.seam_blade(L, out, float(cut.get("gap") or cutters.GAP), margin)
    flat = frame.flat(L)
    region = Region([flat if section._area(flat) > 0 else flat[::-1]], abs(section._area(flat)), flat.mean(0))
    # the skin where the joint will go is not at the height of the plane: the frame moves to it
    P, _ = cutters.membrane(L)
    q, _ = Room(region.polygons).widest()
    near = np.argsort(np.linalg.norm(frame.flat(P) - q, axis=1))[:6]
    lift = float(frame.height(P[near]).mean())
    frame = Frame(frame.o + lift * frame.n, frame.n, frame.u, frame.v)
    reach = Room(region.polygons).widest()[1]
    close = np.linalg.norm(frame.flat(P) - q, axis=1) < reach
    sag = float(np.abs(frame.height(P[close])).max()) if close.any() else sag
    return frame, region, blade, min(sag, 0.6 * reach)


def _plane(solid: Solid, cut: dict[str, Any]):
    frame = Frame.of(cut["point"], cut["normal"])
    found = section.regions(solid.body, frame)
    if not found:
        raise ValueError("El plano no toca la figura.")
    gap = float(cut.get("gap") or cutters.GAP)
    if cut.get("scope") == "through":
        lo, hi = solid.bounds
        reach = float(np.linalg.norm(hi - lo))
        return frame, found[0], cutters.through_blade(frame, reach, gap), 0.0, found
    region = section.region_at(found, (0, 0))
    return frame, region, cutters.local_blade(frame, region, [r for r in found if r is not region], gap), 0.0, [region]


def build(solid: Solid, cuts: list[dict[str, Any]], *, clearance: float = joints.CLEARANCE, marks: bool = True, wall: float = joints.WALL,
          names: Optional[list[dict[str, Any]]] = None, progress: Optional[Callable[[str, float], None]] = None) -> Result:
    m3 = kernel()
    say = progress or (lambda *_: None)
    notes: list[dict[str, Any]] = []
    made: list[dict[str, Any]] = []
    surface: Optional[dict[str, np.ndarray]] = None
    active = [c for c in cuts if c.get("on", True)]
    for n, cut in enumerate(active, 1):
        report = {"id": cut["id"], "state": "ok", "number": n, "warnings": []}
        made.append(report)
        try:
            if cut.get("kind") == "seam":
                if surface is None:
                    surface = unpack(solid.body)
                frame, region, blade, sag = _seam(solid, cut, surface)
                report["_"] = (frame, [region], blade, sag)
            else:
                frame, region, blade, sag, all_ = _plane(solid, cut)
                report["_"] = (frame, all_, blade, sag)
        except ValueError as exc:
            report.update(state="miss", reason=str(exc))
    say("cortando", 0.1)
    good = [r for r in made if "_" in r]
    whole = solid.body if not good else m3.Manifold.batch_boolean([solid.body] + [r["_"][2] for r in good], m3.OpType.Subtract)
    pieces = whole.decompose()
    volumes = [p.volume() for p in pieces]
    total = sum(volumes)
    crumb = max(1.0, 2e-5 * total)
    dust = [v for v in volumes if v < crumb]
    pieces = [p for p, v in zip(pieces, volumes) if v >= crumb]
    if dust:
        notes.append(note("crumbs", f"{len(dust)} migas de menos de {crumb:.0f} mm³ se han quitado.", f"{len(dust)} crumbs under {crumb:.0f} mm³ were removed.", n=len(dust)))
    pieces.sort(key=lambda p: -p.volume())
    parts = [Part(f"p{k + 1}", f"{k + 1}", p) for k, p in enumerate(pieces)]
    boxes = [np.asarray(p.body.bounding_box(), float).reshape(2, 3) for p in parts]

    def whose(point: np.ndarray) -> Optional[int]:
        for k, p in enumerate(parts):
            if (point >= boxes[k][0] - 1e-6).all() and (point <= boxes[k][1] + 1e-6).all() and section.holds(p.body, point)[0]:
                return k
        return None

    add: dict[int, list] = {k: [] for k in range(len(parts))}
    cut_: dict[int, list] = {k: [] for k in range(len(parts))}
    loose: list[Part] = []
    links: list[tuple[int, int, np.ndarray, str]] = []
    by_id = {c["id"]: c for c in active}
    for n, report in enumerate(good):
        say("poniendo las uniones", 0.25 + 0.4 * n / max(len(good), 1))
        frame, all_, _, sag = report["_"]
        cut = by_id[report["id"]]
        spec = cut.get("joint") or {}
        gap = float(cut.get("gap") or cutters.GAP)
        report["joints"] = []
        sides = []
        for region in all_:
            middle, _ = Room(region.polygons).widest()
            step = sag + gap + 0.12
            a, b = whose(frame.lift([middle], -step)[0]), whose(frame.lift([middle], step)[0])
            if a is None or b is None:                       # a very thin or very curved place: look a little further
                a = a if a is not None else whose(frame.lift([middle], -3 * step)[0])
                b = b if b is not None else whose(frame.lift([middle], 3 * step)[0])
            if a is None or b is None or a == b:
                continue
            sides.append((region, a, b))
        if not sides:
            report["state"] = "held"
            report["reason"] = "Sigue unido por otro sitio: hace falta otro corte."
            continue
        for region, a, b in sides:
            heavier = "a" if parts[a].body.volume() >= parts[b].body.volume() else "b"
            joint = joints.plan(solid.body, frame, region, spec, clearance=clearance, wall=wall, sag=sag, heavier=heavier)
            solids = joints.make(joint, frame, region, report["number"], marks)
            add[a] += solids["add_a"]
            add[b] += solids["add_b"]
            cut_[a] += solids["cut_a"]
            cut_[b] += solids["cut_b"]
            for extra in solids["loose"]:
                loose.append(Part(f"d{len(loose) + 1}", extra["name"], extra["solid"], [cut["id"]], loose=True,
                                  info={"d": extra["d"], "length": round(extra["length"], 2), "shape": extra["shape"], "axis": extra["axis"].tolist(), "between": [parts[a].id, parts[b].id]}))
            for k, sign in ((a, 1.0), (b, -1.0)):
                if cut["id"] not in parts[k].cuts:
                    parts[k].cuts.append(cut["id"])
                parts[k].faces.append(sign * frame.n)
            links.append((a, b, frame.n, cut["id"]))
            report["warnings"] += joint.pop("warnings")
            report["joints"].append({**joint, "a": parts[a].id, "b": parts[b].id, "area": round(region.area, 1),
                                     "at": [[round(float(v), 3) for v in p] for p in (frame.lift(joint["places"]) if joint["places"] else frame.lift([Room(region.polygons).widest()[0]]))]})
        report["frame"] = {"o": [round(float(v), 4) for v in frame.o], "n": [round(float(v), 5) for v in frame.n],
                           "u": [round(float(v), 5) for v in frame.u], "v": [round(float(v), 5) for v in frame.v]}
        report["ring"] = [[round(float(v), 2) for v in p] for r in all_ for p in frame.lift(cutters_thin(r.outline))][:600]
    say("abriendo los encajes", 0.7)
    for k, p in enumerate(parts):
        body = p.body
        if add[k]:
            body = m3.Manifold.batch_boolean([body] + add[k], m3.OpType.Add)
        if cut_[k]:
            body = m3.Manifold.batch_boolean([body] + cut_[k], m3.OpType.Subtract)
        if add[k] or cut_[k]:
            bits = sorted(body.decompose(), key=lambda b: -b.volume())
            if len(bits) > 1:
                lost = [b for b in bits[1:] if b.volume() >= crumb]
                if lost:
                    notes.append(note("broken", f"Un encaje rompe la pieza {p.name}: hazlo más pequeño.", f"A joint breaks part {p.name}: make it smaller.", part=p.id))
                body = bits[0]
        p.body = body
    say("comprobando que encajan", 0.85)
    for report in good:
        if report["state"] != "ok":
            continue
        for j in report["joints"]:
            a, b = (next(p for p in parts if p.id == j[s]) for s in ("a", "b"))
            clash = (a.body ^ b.body).volume()
            if clash > 0.4:
                report["warnings"].append(note("clash", f"Las dos piezas se pisan {clash:.1f} mm³ al montarlas.", f"The two parts overlap by {clash:.1f} mm³ once together.", mm3=round(clash, 2)))
            blocked = _slide(a.mid, b.mid, np.asarray(report["_"][0].n), j, add_clear=clash)
            if blocked:
                report["warnings"].append(blocked)
    names = names or []
    for p in parts:
        p.at = _deep_point(p.small)
        p.info["volume_mm3"] = round(p.body.volume(), 1)
    for given in names:
        k = whose_now(parts, np.asarray(given["at"], float))
        if k is not None:
            parts[k].name = given["name"]
    _explode(parts, links)
    for d in loose:
        a, b = (next(p for p in parts if p.id == i) for i in d.info["between"])
        d.shift = 0.5 * (a.shift + b.shift)
        d.info["volume_mm3"] = round(d.body.volume(), 1)
    for r in made:
        r.pop("_", None)
    return Result(parts + loose, made, notes)


def cutters_thin(outline: np.ndarray, most: int = 160) -> np.ndarray:
    return outline[:: max(1, len(outline) // most)]


def whose_now(parts: list[Part], point: np.ndarray) -> Optional[int]:
    for k, p in enumerate(parts):
        if not p.loose and section.holds(p.body, point)[0]:
            return k
    return None


def _deep_point(body) -> np.ndarray:
    """A point well inside, found on a coarse grid."""
    from scipy import ndimage
    from .solid import winding_grid
    u = unpack(body)
    voxel = max(float(np.ptp(u["P"], axis=0).max()) / 40, 0.05)
    grid, lo = winding_grid(u["P"], u["F"], voxel, pad=2)
    if not grid.any():
        return u["P"].mean(0)
    d = ndimage.distance_transform_edt(grid)
    return lo + (np.asarray(np.unravel_index(int(np.argmax(d)), d.shape)) + 0.5) * voxel


def _slide(a, b, axis: np.ndarray, joint: dict[str, Any], add_clear: float) -> Optional[dict[str, Any]]:
    """Part B comes in along the joint: whether something of A is in its way."""
    if joint["kind"] in ("none", "ball"):
        return None
    deep = max(joint["depth_a"], joint["depth_b"], 2.0) + 1.0
    for k in (0.5, 1.0, 1.8):
        move = axis * deep * k
        hit = (a ^ b.translate(tuple(move))).volume()
        if hit > add_clear + 2.0:
            return note("blocked", f"Al meterla, la pieza choca con la otra ({hit:.0f} mm³) a {deep * k:.0f} mm. Inclina el corte o usa una unión más corta.",
                        f"On its way in the part hits the other one ({hit:.0f} mm³) at {deep * k:.0f} mm. Tilt the cut or use a shorter joint.", mm3=round(hit, 1))
    return None


def _explode(parts: list[Part], links: list[tuple[int, int, np.ndarray, str]]) -> None:
    """Which way each part goes when the figure is opened: away from the one it hangs from, starting at the largest."""
    seen = {0} if parts else set()
    front = [0] if parts else []
    while front:
        k = front.pop(0)
        for a, b, n, _ in links:
            for x, y, way in ((a, b, n), (b, a, -n)):
                if x == k and y not in seen:
                    size = float(np.ptp(np.asarray(parts[y].body.bounding_box(), float).reshape(2, 3), axis=0).max())
                    parts[y].shift = parts[x].shift + way * (0.25 * size + 8.0)
                    seen.add(y)
                    front.append(y)
