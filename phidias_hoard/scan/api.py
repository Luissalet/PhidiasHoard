"""Routes of the scan page: the files it drops, the meshes it draws and what its buttons do."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from ..errors import PhidiasError
from . import files, out, pipeline
from .tools import COINS, to_project

router = APIRouter()
FRESH = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
TYPES = {"glb": "model/gltf-binary", "stl": "model/stl", "3mf": "model/3mf", "ply": "application/octet-stream"}


def scans(request: Request):
    return request.app.state.services.scans


class Change(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    unit: Optional[str] = None
    up: Optional[str] = None
    steps: Optional[dict[str, dict[str, Any]]] = None


class Measure(BaseModel):
    real_mm: Optional[float] = Field(None, gt=0, le=100_000)
    coin: Optional[str] = None
    points: Optional[list[list[float]]] = None
    measured_mm: Optional[float] = Field(None, gt=0)
    factor: Optional[float] = Field(None, gt=0)


@router.get("/api/scans")
def listing(request: Request):
    home = scans(request)
    keep = ("id", "uri", "name", "state", "result", "working", "updated", "came_as", "error")
    return {"scans": [{k: s.get(k) for k in keep} for s in (home.public(x) for x in home.list())]}


@router.get("/api/scans/schema")
def schema():
    return {"steps": pipeline.schema(), "coins": COINS, "units": list(files.UNITS), "ups": list(files.UPS), "formats": list(out.FORMATS), "reads": list(files.READS)}


@router.post("/api/scans")
def upload(request: Request, files_: list[UploadFile] = File(..., alias="files"), name: str = Form(""), unit: str = Form(""), up: str = Form("")):
    """One scan: a file, or a model with its materials and pictures dropped together."""
    home = scans(request)
    with tempfile.TemporaryDirectory(prefix="scan-drop-", dir=home.root.parent) as work:
        kept = []
        for item in files_[:200]:
            target = Path(work) / Path(item.filename or "scan").name
            with target.open("wb") as fh:
                shutil.copyfileobj(item.file, fh, 1 << 20)
            kept.append(target)
        models = [p for p in kept if p.suffix.lower() in files.READS]
        if not models:
            raise PhidiasError("invalid", "Suelta un escaneo: PLY, OBJ, GLB, STL o una nube de puntos. / Drop a scan: PLY, OBJ, GLB, STL or a point cloud.")
        scan = home.create(str(models[0]), name, unit, up)
    return home.request(scan["id"])


@router.get("/api/scans/{sid}")
def one(request: Request, sid: str):
    home = scans(request)
    scan = home.public(home.get(sid))
    if home.background and not scan["up_to_date"] and not scan["working"] and scan["state"] != "failed":
        return home.request(sid)                             # the app was closed half way: it goes on now that somebody looks
    return scan


@router.patch("/api/scans/{sid}")
def change(request: Request, sid: str, body: Change):
    home = scans(request)
    said = body.model_dump(exclude_unset=True)
    changed = home.change(sid, **said)
    return changed if set(said) <= {"name"} and changed["up_to_date"] else home.request(sid)


@router.post("/api/scans/{sid}/retry")
def retry(request: Request, sid: str):
    return scans(request).request(sid)


@router.post("/api/scans/{sid}/measure")
def measure(request: Request, sid: str, body: Measure):
    home = scans(request)
    if body.factor:
        home.rescale(sid, body.factor)
    else:
        real = COINS.get(body.coin or "") or body.real_mm
        if not real:
            raise PhidiasError("invalid", "Escribe la medida real. / Write the real measure.")
        home.measure(sid, real, body.points, body.measured_mm, "coin" if body.coin else "measure")
    return home.request(sid)


@router.delete("/api/scans/{sid}")
def delete(request: Request, sid: str):
    return scans(request).delete(sid)


@router.get("/api/scans/{sid}/mesh/{step}.bin")
def mesh(request: Request, sid: str, step: str):
    return Response(scans(request).mesh(sid, step), media_type="application/octet-stream", headers=FRESH)


@router.get("/api/scans/{sid}/change/{step}.bin")
def difference(request: Request, sid: str, step: str):
    return Response(scans(request).compare(sid, step), media_type="application/octet-stream", headers=FRESH)


@router.get("/api/scans/{sid}/before/{step}.bin")
def before(request: Request, sid: str, step: str):
    return Response(scans(request).before(sid, step), media_type="application/octet-stream", headers=FRESH)


@router.get("/api/scans/{sid}/piece.png")
def picture(request: Request, sid: str):
    file = scans(request).dir(sid) / "files" / "piece.png"
    if not file.is_file():
        raise PhidiasError("not_found", "Todavía no hay imagen. / There is no picture yet.")
    return FileResponse(file, media_type="image/png", headers=FRESH)


@router.get("/api/scans/{sid}/download/{kind}")
def download(request: Request, sid: str, kind: str):
    file = scans(request).export(sid, kind)
    return FileResponse(file, media_type=TYPES[kind], filename=f"{scans(request).get(sid)['name']}.{kind}", headers=FRESH)


@router.post("/api/scans/{sid}/sculpt")
def sculpt(request: Request, sid: str):
    project = to_project(request.app.state.services, sid)
    return {"id": project["id"], "name": project["name"]}
