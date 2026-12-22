"""What the cutting page asks for while it is used. Everything it changes goes through the same tools an assistant has."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, unquote

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, Response

from ..cut import solid
from ..cut.tools import cuts_of
from ..errors import PhidiasError
from .deps import services

router = APIRouter()
NO_CACHE = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}


@router.get("/api/cuts")
def listing(request: Request) -> dict[str, Any]:
    cuts = cuts_of(services(request))
    return {"cuts": [cuts.public(c, brief=True) for c in cuts.list()], "ready": solid.available()}


@router.get("/api/cuts/{cid}")
def one(request: Request, cid: str) -> dict[str, Any]:
    cuts = cuts_of(services(request))
    doc = cuts.public(cuts.get(cid))
    doc["jobs"] = [cuts.job(j) for j in list(cuts.jobs) if cuts.jobs[j]["cut_id"] == cid and cuts.jobs[j]["state"] in ("queued", "running")]
    for j in doc["jobs"]:
        j.pop("result", None)
    return doc


@router.post("/api/cuts/upload")
async def upload(request: Request, name: str = "", size_mm: float = 0, up: str = ""):
    """The body is the file as it is; its name comes in the query."""
    name = unquote(name).replace("\\", "/").rpartition("/")[2] or "figura.stl"
    suffix = "." + name.rpartition(".")[2].lower()
    if suffix not in solid.MESH_TYPES:
        raise PhidiasError("invalid", f"No sé abrir «{suffix}».", "Vale STL, 3MF, OBJ, PLY, GLB, glTF y DAE.")
    cuts = cuts_of(services(request))
    folder = cuts.root / "incoming"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w .-]", " ", name)[:100].strip() or "figura" + suffix
    path = folder / safe
    with open(path, "wb") as fh:
        async for chunk in request.stream():
            fh.write(chunk)
    try:
        last = next((c["bed"] for c in cuts.list() if c.get("bed")), None)
        out = cuts.open(path=str(path), size_mm=size_mm, up=up, bed=last)
        out["next"] = cuts.suggest(out["cut"]["id"])["job"]
        return out
    finally:
        path.unlink(missing_ok=True)


@router.get("/api/cuts/{cid}/view.bin")
def view(request: Request, cid: str, what: str = "figure"):
    base = cuts_of(services(request)).dir(cid)
    path = base / "view.bin" if what == "figure" else base / "parts" / "view.bin"
    if not path.is_file():
        raise PhidiasError("not_found", "Esa vista todavía no existe.")
    return FileResponse(path, media_type="application/octet-stream", headers=NO_CACHE)


@router.get("/api/cuts/{cid}/picture/{which}.png")
def picture(request: Request, cid: str, which: str):
    base = cuts_of(services(request)).dir(cid)
    path = base / "parts" / "parts.png" if which == "parts" and (base / "parts" / "parts.png").is_file() else base / "figure.png"
    if not path.is_file():
        raise PhidiasError("not_found", "Esa imagen todavía no existe.")
    return FileResponse(path, media_type="image/png", headers=NO_CACHE)


def _attach(name: str) -> dict[str, str]:
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", **NO_CACHE}


@router.get("/api/cuts/{cid}/part/{pid}.{fmt}")
def part(request: Request, cid: str, pid: str, fmt: str):
    if fmt not in ("stl", "3mf"):
        raise PhidiasError("invalid", "Vale stl o 3mf.")
    cuts = cuts_of(services(request))
    doc = cuts.get(cid)
    path = cuts.part_file(cid, pid, fmt)
    row = next(r for r in doc["made"]["parts"] if r["id"] == pid)
    return FileResponse(path, media_type=f"model/{fmt}", headers=_attach(f"{doc['name']} {row['name']}.{fmt}"))


@router.get("/api/cuts/{cid}/bed/{n}.3mf")
def bed(request: Request, cid: str, n: int):
    cuts = cuts_of(services(request))
    path = cuts.dir(cid) / "parts" / f"bed-{int(n)}.3mf"
    if not path.is_file():
        raise PhidiasError("not_found", "Esa cama no existe.")
    return FileResponse(path, media_type="model/3mf", headers=_attach(f"{cuts.get(cid)['name']} cama {int(n)}.3mf"))


@router.get("/api/cuts/{cid}/all.zip")
def everything(request: Request, cid: str, lang: str = "es"):
    cuts = cuts_of(services(request))
    path = cuts.pack(cid, "en" if lang == "en" else "es")
    name = cuts.get(cid)["name"] + (" in parts.zip" if lang == "en" else " en piezas.zip")
    return FileResponse(path, media_type="application/zip", headers=_attach(name))


@router.get("/api/cuts/{cid}/sheet", response_class=HTMLResponse)
def sheet(request: Request, cid: str, lang: str = "es"):
    return HTMLResponse(cuts_of(services(request)).sheet(cid, lang), headers=NO_CACHE)


@router.get("/api/cuts/{cid}/look.png")
def look(request: Request, cid: str, what: str = "parts", opened: float = 1, bed: int = 1, yaw: float = 25, pitch: float = 14, size: int = 700):
    return Response(cuts_of(services(request)).look(cid, what, opened, bed, yaw, pitch, size), media_type="image/png", headers=NO_CACHE)
