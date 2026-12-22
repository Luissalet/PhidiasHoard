"""What an agent can do with scans. The page uses the same handlers."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from ..engine import preview
from ..errors import PhidiasError
from ..hoard_link.agentkit import Empty, Tool, ann
from . import files, geom, out, pipeline

UNIT = Literal["", "mm", "cm", "m", "in"]
UP = Literal["", "+X", "-X", "+Y", "-Y", "+Z", "-Z"]
COINS = {"1 €": 23.25, "2 €": 25.75, "50 cent": 24.25, "20 cent": 22.25, "10 cent": 19.75, "5 cent": 21.25, "2 cent": 18.75, "1 cent": 16.25}


class ScanId(BaseModel):
    scan_id: str = Field(..., min_length=1, max_length=40)


class OpenArgs(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000, description="Scan on this PC: PLY, OBJ, GLB, STL, 3MF, XYZ, or a ZIP with one inside. Meshes and point clouds.")
    name: str = Field("", max_length=120)
    unit: UNIT = Field("", description="Unit of the file when it is known. Empty: what the file says, or worked out from its size.")
    up: UP = Field("", description="Axis that points up. Empty: what the file says; the table settles it when there is one.")
    source_uri: str = Field("", max_length=400, description="Family address it comes from.")
    source_revision: str = Field("", max_length=120)
    wait: bool = Field(False, description="Answer when the piece is finished instead of at once.")


class StepsArgs(ScanId):
    steps: dict[str, dict[str, Any]] = Field(default_factory=dict, description="Per step, what changes. Every step takes on (true or false). " + "; ".join(
        f"{s.key}: " + (", ".join(f"{c.key} ({c.kind})" for c in s.controls) or "no controls") for s in pipeline.STEPS)
        + ". Lengths are real millimetres; null is automatic. picks: [{at: [x, y, z], keep: bool}] on the mesh the step receives.")
    name: Optional[str] = Field(None, max_length=120)
    unit: Optional[UNIT] = None
    up: Optional[UP] = None
    wait: bool = False


class MeasureArgs(ScanId):
    real_mm: Optional[float] = Field(None, gt=0, le=100_000, description="The distance on the real object.")
    coin: Optional[Literal[tuple(COINS)]] = Field(None, description="Instead of real_mm: the points are opposite ends of this coin.")  # type: ignore[valid-type]
    points: Optional[list[list[float]]] = Field(None, min_length=2, max_length=2, description="Two points of the piece as it is now, in millimetres.")
    measured_mm: Optional[float] = Field(None, gt=0, description="Instead of points: what that distance measures now on the piece, such as its height.")
    wait: bool = False


class LookArgs(ScanId):
    step: str = Field("", description="Mesh after this step (scan is what was read). Empty: the finished piece.")
    difference: bool = Field(False, description="Next to the mesh the step received, with what it moved in colour.")
    view: Literal[tuple(preview.VIEWS)] = "iso"  # type: ignore[valid-type]
    yaw: Optional[float] = Field(None, ge=-360, le=360)
    pitch: Optional[float] = Field(None, ge=-89, le=89)
    size: int = Field(800, ge=200, le=2000)


class ExportArgs(ScanId):
    format: Literal[out.FORMATS] = "3mf"  # type: ignore[valid-type]
    folder: str = Field("", max_length=1000, description="Where to leave it. Empty: the app's exports folder.")


def _d(first: str, detail: str = "", synonyms: str = "") -> str:
    return "\n".join(filter(None, [first, detail, "Sinónimos: " + synonyms if synonyms else ""]))


def _short(scan: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "uri", "name", "state", "error", "came_as", "scale", "result", "up_to_date", "working", "origin", "updated")
    return {k: scan[k] for k in keep if scan.get(k) not in (None, "")}


def _told(scan: dict[str, Any]) -> dict[str, Any]:
    """The scan with what each step did, without the long lists."""
    steps = [{k: v for k, v in r.items() if k not in ("list", "check")} for r in scan.get("reports", [])]
    return {**_short(scan), "read": scan.get("read"), "steps": scan["steps"], "did": steps}


def _go(svc, sid: str, wait: bool) -> dict[str, Any]:
    scan = svc.scans.request(sid)
    return _told(svc.scans.wait(sid)) if wait else _short(scan)


def _open(svc, a: OpenArgs) -> dict[str, Any]:
    origin = {"uri": a.source_uri, **({"revision": a.source_revision} if a.source_revision else {})} if a.source_uri else None
    scan = svc.scans.create(a.path, a.name, a.unit, a.up, origin)
    return _go(svc, scan["id"], a.wait)


def _set(svc, a: StepsArgs) -> dict[str, Any]:
    svc.scans.change(a.scan_id, name=a.name, steps=a.steps, unit=a.unit, up=a.up)
    return _go(svc, a.scan_id, a.wait)


def _measure(svc, a: MeasureArgs) -> dict[str, Any]:
    real = COINS[a.coin] if a.coin else a.real_mm
    if not real:
        raise PhidiasError("invalid", "Falta la medida real. / The real measure is missing.")
    svc.scans.measure(a.scan_id, real, a.points, a.measured_mm, "coin" if a.coin else "measure")
    return _go(svc, a.scan_id, a.wait)


def _look(svc, a: LookArgs) -> dict[str, Any]:
    import base64
    scan, stages = svc.scans.stages(a.scan_id)
    at = len(stages) - 1 if not a.step else next((i for i, s in enumerate(stages) if s.key == a.step), None)
    if at is None:
        raise PhidiasError("not_found", "Ese paso está apagado. / That step is off.")
    yaw, pitch = preview.VIEWS[a.view]
    yaw, pitch = yaw if a.yaw is None else a.yaw, pitch if a.pitch is None else a.pitch
    draw = lambda s: preview.render(s.P, s.F, yaw=yaw, pitch=pitch, size=a.size)
    picture = draw(stages[at])
    if a.difference and at:
        before, now = stages[at - 1], stages[at]
        T = now.ctx["move"] @ _inv(before.ctx["move"])
        moved = pipeline.Stage(before.key, before.P @ T[:3, :3].T + T[:3, 3], before.F, {})
        picture = preview.side_by_side([draw(moved), picture], [before.key, now.key])
    k = scan["scale"]["factor"]
    return {"scan_id": a.scan_id, "step": stages[at].key, "triangles": int(len(stages[at].F)), "size_mm": [round(float(v) * k, 2) for v in (stages[at].P.max(0) - stages[at].P.min(0))],
            "_image": {"data": base64.b64encode(preview.png(picture)).decode(), "mime": "image/png"}}


def _inv(M):
    import numpy as np
    return np.linalg.inv(M)


def _export(svc, a: ExportArgs) -> dict[str, Any]:
    file = svc.scans.export(a.scan_id, a.format)
    scan = svc.scans.get(a.scan_id)
    folder = Path(a.folder).expanduser() if a.folder else svc.config.data_dir / "exports" / "scans"
    folder.mkdir(parents=True, exist_ok=True)
    name = "".join(c if c.isalnum() or c in " -_()" else " " for c in scan["name"]).strip()[:80] or "scan"
    target = folder / f"{name}.{a.format}"
    shutil.copyfile(file, target)
    return {"path": str(target), "bytes": target.stat().st_size, **svc.scans.passport(scan)}


def to_project(svc, sid: str, name: str = "") -> dict[str, Any]:
    """Open the finished piece as a sculpting project at its real size, tied to the revision it came from."""
    file = svc.scans.export(sid, "glb")
    scan = svc.scans.get(sid)
    project = svc.create_project(str(file), name=name or scan["name"], scan_handoff={"file": {"uri": f"hoard://phidias/scan/{sid}", "revision": scan["result"]["revision"]},
                                                                                   "unit": "m", "up": "+Y", "handedness": "right"})
    return project


def _to_project(svc, a: ScanId) -> dict[str, Any]:
    project = to_project(svc, a.scan_id)
    return {"id": project["id"], "uri": f"hoard://phidias/project/{project['id']}", "name": project["name"], "size_mm": project["settings"]["size_mm"]}


TOOLS: list[Tool] = [
    Tool("scan_open", _d("Open a 3D scan of a real object and turn it into a clean, closed solid for printing at its real size.",
                         "Takes the table away, drops loose pieces, smooths the noise without rounding edges, completes by symmetry, closes holes, flattens the base, makes it watertight and lightens it. "
                         "Works in the background: scan_get says how it goes and what each step did.", "escaneo, escanear objeto, fotogrametría, nube de puntos, limpiar escaneo"),
         OpenArgs, ann(draft_safe=True), _open, timeout_s=900),
    Tool("scan_list", _d("List the scans with their size and state.", synonyms="escaneos"), Empty, ann(read_only=True), lambda s, a: {"scans": [_short(s.scans.public(x)) for x in s.scans.list()]}),
    Tool("scan_get", _d("A scan: its steps, what each one did in millimetres, the scale and the finished piece."), ScanId, ann(read_only=True), lambda s, a: _told(s.scans.public(s.scans.get(a.scan_id)))),
    Tool("scan_set", _d("Switch cleaning steps on or off or adjust them, rename the scan, or correct its unit or upright axis. Only what comes after the change is worked out again.",
                        synonyms="ajustar escaneo, quitar paso, alisar menos"), StepsArgs, ann(draft_safe=True, idempotent=True), _set, timeout_s=900),
    Tool("scan_measure", _d("Fix the real scale of a scan from one known distance: two points of the piece, or its height, and what they measure on the real object. A coin works too.",
                            synonyms="escala, medida real, moneda"), MeasureArgs, ann(draft_safe=True, idempotent=False), _measure, timeout_s=900),
    Tool("scan_look", _d("See a scan after any step, alone or next to how it was before that step.", synonyms="ver escaneo, antes y después"),
         LookArgs, ann(read_only=True), _look, timeout_s=300, capped=False),
    Tool("scan_export", _d("Write the finished piece as 3MF, STL, GLB (with the scan's colours) or PLY, in real size.", synonyms="exportar escaneo"), ExportArgs, ann(draft_safe=True), _export, timeout_s=300),
    Tool("scan_sculpt", _d("Open the finished piece of a scan as a sculpting project, at its real size.", synonyms="esculpir escaneo"), ScanId, ann(draft_safe=True), _to_project, timeout_s=300),
    Tool("scan_delete", _d("Delete a scan and what was worked out from it. The file it came from is not touched."), ScanId, ann(destructive=True), lambda s, a: s.scans.delete(a.scan_id)),
]
