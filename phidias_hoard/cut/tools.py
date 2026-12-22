"""The cutter for assistants, and for its own page (the buttons call these same handlers)."""

from __future__ import annotations

import base64
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from ..hoard_link.agentkit import Empty, Tool, ann
from . import plates
from .service import Cuts

Vec = list[float]


def cuts_of(svc) -> Cuts:
    """The cutter of a running app; it is made the first time somebody uses it."""
    found = getattr(svc, "_cuts", None)
    if found is None:
        found = Cuts(svc.config.data_dir / "cuts", mesh_of=svc.mesh, project_of=svc.store.get)
        svc._cuts = found
    return found


def busy(svc) -> bool:
    found = getattr(svc, "_cuts", None)
    return bool(found and found.busy())


class CutId(BaseModel):
    cut_id: str = Field(..., min_length=1, max_length=64)


class OpenArgs(BaseModel):
    path: str = Field("", max_length=2000, description="A mesh file: STL, 3MF, OBJ, PLY, GLB, glTF or DAE.")
    project_id: str = Field("", max_length=64, description="Or a Phidias project: its closed solid (or its sculpt) is cut.")
    name: str = Field("", max_length=120)
    size_mm: float = Field(0, ge=0, le=5000, description="Longest side wanted. 0 keeps the size of the file.")
    up: Literal["", "z", "y"] = Field("", description="Which axis of the file points up. Default: y in GLB and glTF, z in the rest.")
    uri: str = Field("", max_length=500, description="Address of the thing it comes from, to keep the link.")
    suggest: bool = Field(True, description="Also propose where to cut.")
    bed_mm: Optional[Vec] = Field(None, min_length=3, max_length=3, description="Width, depth and height of the printer. Default: the last one used, or 220 x 220 x 250.")
    wait: bool = Field(True, description="Answer when it is ready. false gives a job for cut_job.")


class SizeArgs(CutId):
    size_mm: float = Field(0, ge=0, le=5000, description="Longest side wanted. 0 leaves the one it has.")
    up: Literal["", "z", "y"] = Field("", description="Which axis of the file points up. Another axis starts without cuts.")
    wait: bool = True


class SuggestArgs(CutId):
    goal: Literal["all", "supports", "fit"] = Field("all", description="supports = limbs whose own print saves support; fit = only what the bed needs; all = both.")
    most: int = Field(10, ge=1, le=40, description="Most cuts to turn on. The rest are left in the list, off.")
    replace: bool = Field(False, description="Forget the cuts there are.")
    wait: bool = True


class Joint(BaseModel):
    kind: Optional[Literal["auto", "peg", "dowel", "magnet", "pin", "ball", "none"]] = Field(None, description="peg = grows from one part; dowel = loose pin printed lying down (stronger); magnet = a pocket each side; "
                                                                                         "pin = hole for 1.75 mm filament or wire; ball = posable joint; none = glue.")
    shape: Optional[Literal["auto", "round", "d", "square", "hex"]] = Field(None, description="d, square and hex keep the part from turning.")
    d: Optional[float] = Field(None, ge=0, le=60, description="Width in mm. 0 = from the room there is.")
    depth: Optional[float] = Field(None, ge=0, le=80, description="Depth on each side in mm. 0 = automatic.")
    count: Optional[int] = Field(None, ge=0, le=6)
    turn: Optional[float] = Field(None, ge=-360, le=360)
    male: Optional[Literal["a", "b", "auto"]] = Field(None, description="Which side has the peg or the ball. a is behind the normal of the cut, b in front.")
    clearance: Optional[float] = Field(None, ge=0, le=2)
    h: Optional[float] = Field(None, ge=0, le=20, description="Height of the magnet.")
    places: Optional[list[Vec]] = Field(None, max_length=6, description="Where the joints go, in the axes of the cut (mm from its centre).")


class CutSpec(BaseModel):
    id: Optional[str] = Field(None, max_length=16, description="Only to change one there is.")
    point: Optional[Vec] = Field(None, min_length=3, max_length=3, description="Where it goes through, in mm of the figure.")
    normal: Optional[Vec] = Field(None, min_length=3, max_length=3, description="Which way the plane looks.")
    scope: Optional[Literal["limb", "through"]] = Field(None, description="limb = only that limb; through = the whole figure.")
    line: Optional[list[Vec]] = Field(None, max_length=400, description="A closed line on the surface instead of a plane, from cut_path.")
    flatness: Optional[float] = Field(None, ge=0, le=1, description="For a line: 0 as drawn, 1 flat.")
    gap: Optional[float] = Field(None, ge=0, le=5, description="Millimetres left between the two faces.")
    on: Optional[bool] = None
    joint: Optional[Joint] = None


class ChangeArgs(CutId):
    add: Optional[list[CutSpec]] = Field(None, max_length=60)
    update: Optional[list[CutSpec]] = Field(None, max_length=60, description="Changes to cuts that exist, by id. Only what is given changes.")
    remove: Optional[list[str]] = Field(None, max_length=60)
    bed_mm: Optional[Vec] = Field(None, min_length=3, max_length=3)
    bed_name: Optional[str] = Field(None, max_length=80)
    bed_id: Optional[str] = Field(None, max_length=80, description="Id of the printer, from cut_printers.")
    clearance: Optional[float] = Field(None, ge=0, le=2, description="Millimetres around each peg, for all the joints. 0.1 resin, 0.15 to 0.25 filament.")
    marks: Optional[bool] = Field(None, description="Engrave a number on the two faces of each cut.")
    wall: Optional[float] = Field(None, ge=0.4, le=6)
    material: Optional[str] = Field(None, max_length=20)
    name: Optional[str] = Field(None, max_length=120)
    rename: Optional[dict[str, str]] = Field(None, description="Names for the parts: {p2: 'Right arm'}.")


class RingArgs(CutId):
    point: Vec = Field(..., min_length=3, max_length=3)
    normal: Optional[Vec] = Field(None, min_length=3, max_length=3, description="Without it, across the limb.")
    thin: bool = Field(True, description="Move and tilt to the thinnest place nearby.")


class PathArgs(CutId):
    points: list[Vec] = Field(..., min_length=2, max_length=200)
    snap: float = Field(0.6, ge=0, le=1, description="How much the line prefers creases.")
    closed: bool = True
    flatness: float = Field(0, ge=0, le=1)


class MakeArgs(CutId):
    wait: bool = True


class LookArgs(CutId):
    what: Literal["figure", "parts", "bed"] = "parts"
    opened: float = Field(1, ge=0, le=3, description="0 = put together, 1 = opened.")
    bed: int = Field(1, ge=1, le=200)
    yaw: float = Field(25, ge=-360, le=360)
    pitch: float = Field(14, ge=-90, le=90)
    size: int = Field(900, ge=200, le=1600)


class ExportArgs(CutId):
    folder: str = Field("", max_length=1000, description="Default: a folder next to the original file.")
    formats: Optional[list[Literal["3mf", "stl", "sheet"]]] = Field(None, description="3mf = one per bed, stl = one per part, sheet = page with the assembly. Default: all.")
    language: Literal["es", "en"] = Field("es", description="Of the names and of the assembly page.")


class PrintArgs(CutId):
    beds: Optional[list[int]] = Field(None, max_length=60, description="Which beds. Default: all.")
    due: str = Field("", max_length=40)


class JobArgs(BaseModel):
    job_id: str = Field(..., min_length=1, max_length=64)
    stop: bool = Field(False, description="Stop it at its next step. What there was before stays.")


class UndoArgs(CutId):
    redo: bool = False


def _open(svc, a: OpenArgs) -> dict[str, Any]:
    cuts = cuts_of(svc)
    if a.project_id and not (a.size_mm or a.up or a.bed_mm or a.name):
        same = cuts.again(a.project_id)
        if same:
            return _short(cuts.public(same)) if a.wait else {"cut": cuts.public(same), "job": None}
    last = next((c["bed"] for c in cuts.list() if c.get("bed")), None)
    bed = {"id": "", "name": "", "size": a.bed_mm} if a.bed_mm else last
    out = cuts.open(path=a.path, project_id=a.project_id, name=a.name, size_mm=a.size_mm, uri=a.uri, bed=bed, up=a.up, wait=a.wait)
    cid = out["id"] if a.wait else out["cut"]["id"]
    if a.suggest:
        more = cuts.suggest(cid, wait=a.wait)
        out = more if a.wait else {**out, "next": more["job"]}
    return _short(out) if a.wait else out


def _short(doc: dict[str, Any]) -> dict[str, Any]:
    """The document without what only a page needs."""
    out = {k: v for k, v in doc.items() if k not in ("source", "names", "group", "revision", "created", "updated", "ask")}
    out["cuts"] = [{k: v for k, v in c.items() if k not in ("line", "points", "by")} for c in doc.get("cuts", [])]
    made = doc.get("made")
    if made:
        out["made"] = {**{k: v for k, v in made.items() if k not in ("plan", "beds", "at", "revision")}, "beds": [[q["part"] for q in b] for b in made["beds"]],
                       "cuts": [{k: v for k, v in c.items() if k not in ("ring", "frame")} for c in made["cuts"]],
                       "parts": [{k: v for k, v in p.items() if k not in ("shift", "at", "triangles")} for p in made["parts"]]}
    return out


def _change(svc, a: ChangeArgs) -> dict[str, Any]:
    dump = lambda cs: [{**c.model_dump(exclude_none=True), **({"joint": c.joint.model_dump(exclude_none=True)} if c.joint else {})} for c in cs] if cs else None   # noqa: E731
    bed = {"size": a.bed_mm, "name": a.bed_name or "", "id": a.bed_id or ""} if a.bed_mm else None
    return _short(cuts_of(svc).change(a.cut_id, add=dump(a.add), update=dump(a.update), remove=a.remove, bed=bed, clearance=a.clearance, marks=a.marks, wall=a.wall,
                                      material=a.material, name=a.name, rename=a.rename))


def _look(svc, a: LookArgs) -> dict[str, Any]:
    data = cuts_of(svc).look(a.cut_id, a.what, a.opened, a.bed, a.yaw, a.pitch, a.size)
    return {"cut_id": a.cut_id, "what": a.what, "_image": {"data": base64.b64encode(data).decode(), "mime": "image/png"}}


def printers() -> dict[str, Any]:
    """The printers of the family's print queue, to cut for a bed that exists."""
    from ..hoard_link import family
    out: list[dict[str, Any]] = []
    try:
        answer = family.call("vulcan", "print_printers", {}, timeout=6)
        found = (answer.get("result") if isinstance(answer.get("result"), dict) else answer) or {}
        for p in found.get("printers") or []:
            size = p.get("bed_mm") or []
            if len(size) == 3:
                out.append({"id": p.get("id"), "name": p.get("name"), "size": [float(v) for v in size]})
    except Exception:                                        # the queue may be closed: the usual sizes are enough
        pass
    return {"printers": out, "usual": [{"name": "180 × 180 × 180", "size": [180, 180, 180]}, {"name": "220 × 220 × 250", "size": [220, 220, 250]},
                                       {"name": "256 × 256 × 256", "size": [256, 256, 256]}, {"name": "300 × 300 × 300", "size": [300, 300, 300]},
                                       {"name": "350 × 350 × 350", "size": [350, 350, 350]}, {"name": "143 × 89 × 175", "size": [143, 89, 175]}], "default": list(plates.BED)}


def _print(svc, a: PrintArgs) -> dict[str, Any]:
    """Each bed goes to the print queue of the family as one 3MF."""
    from ..hoard_link import family
    cuts = cuts_of(svc)
    doc = cuts._made(a.cut_id)
    folder = cuts.root.parent / "exports" / a.cut_id
    out = cuts.export(a.cut_id, str(folder), ["3mf"])
    sent = []
    for n, file in enumerate(out["files"], 1):
        if a.beds and n not in a.beds:
            continue
        args = {"path": file, "uri": f"hoard://phidias/cut/{a.cut_id}", "title": f"{doc['name']}, cama {n}", "copies": 1, "material": doc["material"],
                **({"due": a.due} if a.due else {})}
        sent.append(family.call("vulcan", "print_queue_add", args, timeout=60))
    return {"sent": len(sent), "answers": sent}


TOOLS: list[Tool] = [
    Tool("cut_open", "Open a figure to take it apart for printing: makes one clean solid of the mesh and proposes where to cut it (necks, wrists, tails, the root of each limb, and what does not fit the bed), "
         "with the support each cut saves.\nThen look with cut_look, change what you want with cut_change and cut with cut_make.\nSinónimos: partir figura, cortar modelo, separar en piezas, pasadores, encajes, imprimir por partes",
         OpenArgs, ann(draft_safe=True), _open, timeout_s=900, capped=False),
    Tool("cut_list", "The figures being taken apart, newest first.\nSinónimos: cortes, figuras partidas", Empty, ann(read_only=True),
         lambda s, a: {"cuts": [Cuts.public(c, brief=True) for c in cuts_of(s).list()]}),
    Tool("cut_get", "A figure and its cuts: where each one is, its joint, whether the parts are up to date, and the parts with size, weight, support and bed.", CutId, ann(read_only=True),
         lambda s, a: _short(cuts_of(s).public(cuts_of(s).get(a.cut_id))), capped=False),
    Tool("cut_suggest", "Propose cuts for an open figure and add them to its list. The useful ones come turned on.\nSinónimos: por dónde cortar, ahorrar soportes, que quepa en la cama",
         SuggestArgs, ann(draft_safe=True), lambda s, a: (lambda r: _short(r) if a.wait else r)(cuts_of(s).suggest(a.cut_id, a.goal, a.most, a.replace, a.wait)), timeout_s=600, capped=False),
    Tool("cut_ring", "What a plane would cut at a place: its outline, how much material it crosses, the room for a joint and how much comes off. Changes nothing.",
         RingArgs, ann(read_only=True), lambda s, a: cuts_of(s).ring(a.cut_id, a.point, a.normal, a.thin), timeout_s=60),
    Tool("cut_path", "A closed line over the surface through some points, following the creases on its way (the edge of a glove, a belt, the hairline). Pass its line to cut_change to cut along it.",
         PathArgs, ann(read_only=True), lambda s, a: cuts_of(s).path(a.cut_id, a.points, a.snap, a.closed, a.flatness), timeout_s=60, capped=False),
    Tool("cut_change", "Add, change, turn off or remove cuts, choose the joint of each one (peg, loose dowel, magnet, filament pin, ball joint or glue), the bed, the clearance, the numbers on the faces and the names of the parts. "
         "Undo: cut_undo.\nSinónimos: mover corte, cambiar pasador, imán, rótula, holgura", ChangeArgs, ann(draft_safe=True), _change, capped=False),
    Tool("cut_size", "Another size for an open figure, or another side up. Its cuts stay where they were.\nSinónimos: tamaño de la figura, escalar, más grande", SizeArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: (lambda r: _short(r) if a.wait else r)(cuts_of(s).resize(a.cut_id, a.size_mm, a.up, a.wait)), timeout_s=600, capped=False),
    Tool("cut_make", "Cut the figure: makes the parts with their joints, checks that they go together without hitting each other, finds how each one prints with least support and shares them out in beds. "
         "Read warnings and state in made.cuts: held = still joined somewhere else.", MakeArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: (lambda r: _short(r) if a.wait else r)(cuts_of(s).make(a.cut_id, a.wait)), timeout_s=900, capped=False),
    Tool("cut_look", "A picture of the figure, of its parts (opened or put together) or of a bed.", LookArgs, ann(read_only=True), _look, timeout_s=180, capped=False),
    Tool("cut_export", "Write the parts to a folder: a 3MF per bed, an STL per part lying the way it prints, and a page with the assembly.\nSinónimos: exportar piezas, hoja de montaje",
         ExportArgs, ann(draft_safe=True), lambda s, a: cuts_of(s).export(a.cut_id, a.folder, a.formats, a.language), timeout_s=300),
    Tool("cut_print", "Send the beds to the family's print queue.\nSinónimos: mandar a imprimir", PrintArgs, ann(), _print, timeout_s=300),
    Tool("cut_printers", "Beds to cut for: the family's printers and the usual sizes.", Empty, ann(read_only=True), lambda s, a: printers(), timeout_s=15),
    Tool("cut_undo", "Undo the last change of a figure's cuts, or redo it.", UndoArgs, ann(draft_safe=True), lambda s, a: _short(cuts_of(s).undo(a.cut_id, a.redo)), capped=False),
    Tool("cut_job", "State of an opening, a proposal or a cut started with wait false. It can also stop it.", JobArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: cuts_of(s).stop(a.job_id) if a.stop else cuts_of(s).job(a.job_id), capped=False),
    Tool("cut_delete", "Delete an open figure and its parts. The original file and what was exported stay.", CutId, ann(destructive=True), lambda s, a: cuts_of(s).delete(a.cut_id)),
]
