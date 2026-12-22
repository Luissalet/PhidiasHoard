"""Routes for the bundled studio. Whatever the buttons do is also an agent tool (``POST /api/ui/call`` runs those
handlers); the rest are the files the page shows: meshes for the 3-D view, pictures and the STL download."""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .. import relief
from ..agent_tools import TOOLS_BY_NAME
from ..errors import PhidiasError
from .deps import services, tool

router = APIRouter()
NO_CACHE = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}


class CallBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    arguments: Optional[dict[str, Any]] = None


@router.post("/api/ui/call")
def ui_call(request: Request, body: CallBody):
    if body.name not in TOOLS_BY_NAME:
        raise PhidiasError("not_found", f"No existe la herramienta {body.name}.")
    result = tool(request, body.name, body.arguments or {})
    if isinstance(result, dict):
        result.pop("_image", None)
    return result


@router.get("/api/status")
def status(request: Request):
    return services(request).status()


@router.get("/api/projects/{pid}/mesh/{which}.bin")
def mesh(request: Request, pid: str, which: str):
    if which not in ("before", "sculpt", "closed", "remodel", "remodel_edges", "asset"):
        raise PhidiasError("not_found", "No existe esa malla.")
    path = services(request).store.dir(pid) / f"{which}.bin"
    if not path.is_file():
        raise PhidiasError("not_found", "Esa malla todavía no existe.")
    return FileResponse(path, media_type="application/octet-stream", headers=NO_CACHE)


class ReliefBody(BaseModel):
    proposal: str = Field("", max_length=60)
    only: Optional[list[str]] = Field(None, max_length=400)
    zone: Optional[dict[str, Any]] = None


class PicksBody(BaseModel):
    picks: list[dict[str, Any]] = Field(..., max_length=60)


@router.post("/api/projects/{pid}/relief")
def relief_view(request: Request, pid: str, body: ReliefBody):
    """What the recipes and the zones do, or what waits over them: measures, grams and the mesh with how far it goes."""
    svc = services(request)
    zone = None
    if body.zone:
        try:
            zone = {"id": str(body.zone.get("id") or "trial"), "name": str(body.zone.get("name") or "Zona"),
                    "picks": [relief.zones.clean_pick(p) for p in body.zone.get("picks") or []], "detail": relief.zones.clean_detail(body.zone.get("detail"))}
        except (ValueError, TypeError) as exc:
            raise PhidiasError("invalid", str(exc)) from exc
    return relief.view(svc, pid, proposal=body.proposal, only=body.only, zone=zone)


@router.get("/api/projects/{pid}/relief/{ident}.bin")
def relief_mesh(request: Request, pid: str, ident: str):
    return Response(relief.mesh(services(request), ident), media_type="application/octet-stream", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/api/projects/{pid}/faces")
def picked_faces(request: Request, pid: str, body: PicksBody):
    svc = services(request)
    found = relief.faces_of(svc, svc.store.get(pid), body.picks)
    return {"count": found["count"], "area_mm2": found["area_mm2"], "ids": relief.ids_text(found["ids"])}


@router.post("/api/projects/{pid}/image")
async def keep_image(request: Request, pid: str):
    """A picture dropped on the model: kept in the project, ready to be the detail of a zone."""
    import asyncio
    import tempfile
    from pathlib import Path

    data = await request.body()
    if not data or len(data) > 40_000_000:
        raise PhidiasError("invalid", "La imagen está vacía o pasa de 40 MB.")
    svc = services(request)
    svc.store.get(pid)
    with tempfile.TemporaryDirectory(prefix="phidias-image-") as folder:
        path = Path(folder) / "image"
        path.write_bytes(data)
        return {"image": await asyncio.to_thread(relief.keep_picture, svc, pid, str(path))}


@router.get("/api/patterns/{name}.png")
def pattern_swatch(name: str):
    """What a pattern looks like carved, lit from the side."""
    return Response(relief.swatch(name), media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/api/upload")
async def upload(request: Request, name: str):
    """A model dropped on the studio: kept in the data folder, where its project reads it."""
    import asyncio
    import hashlib
    from pathlib import Path

    from ..engine import meshio

    clean = Path(name.replace("\\", "/")).name[:150]
    if Path(clean).suffix.lower() not in (*meshio.MODEL_EXTS, ".zip"):
        raise PhidiasError("invalid", f"Formato no admitido: {Path(clean).suffix or clean}.", "Formatos: STL, 3MF, OBJ, GLB, glTF, DAE, FBX, .blend y ZIP.")
    data = await request.body()
    if not data:
        raise PhidiasError("invalid", "El archivo está vacío.")
    folder = services(request).config.data_dir / "received" / hashlib.sha256(data).hexdigest()[:12]
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread((folder / clean).write_bytes, data)
    return {"path": str(folder / clean)}


@router.get("/api/projects/{pid}/image/{name}")
def image(request: Request, pid: str, name: str):
    path = services(request).store.dir(pid) / "images" / name
    if path.name != name or not path.is_file():
        raise PhidiasError("not_found", "Esa imagen ya no está.")
    return FileResponse(path, media_type="image/png", headers=NO_CACHE)


@router.get("/api/projects/{pid}/picture/{which}.png")
def picture(request: Request, pid: str, which: str):
    if which not in ("before", "sculpt", "closed", "remodel", "asset"):
        raise PhidiasError("not_found", "No existe esa imagen.")
    path = services(request).store.dir(pid) / f"{which}.png"
    if not path.is_file():
        raise PhidiasError("not_found", "Esa imagen todavía no existe.")
    return FileResponse(path, media_type="image/png", headers=NO_CACHE)


@router.get("/api/projects/{pid}/materials/thumb")
def material_thumb(request: Request, pid: str, name: str):
    return Response(services(request).material_thumb(pid, name), media_type="image/png", headers={"Cache-Control": "max-age=3600"})


@router.get("/api/projects/{pid}/materials/sheet")
def material_sheet(request: Request, pid: str, name: str, recipe: Optional[str] = None):
    return Response(services(request).material_sheet(pid, name, recipe), media_type="image/png", headers=NO_CACHE)


@router.get("/api/projects/{pid}/look.png")
def look(request: Request, pid: str, result: str = "sculpt", view: str = "iso", yaw: Optional[float] = None,
         pitch: Optional[float] = None, size: int = 900, compare: bool = False):
    data = services(request).look(pid, result, view, yaw, pitch, size, None, compare)
    return Response(data, media_type="image/png", headers=NO_CACHE)


@router.get("/api/projects/{pid}/compare.png")
def compare(request: Request, pid: str, other_id: str, result: str = "before", other_result: str = "before"):
    _, picture = services(request).compare_projects(pid, other_id, result, other_result, image=True)
    return Response(picture, media_type="image/png", headers=NO_CACHE)


@router.get("/api/projects/{pid}/download/remodel.{ext}")
def download_remodel(request: Request, pid: str, ext: str):
    svc = services(request)
    project = svc.store.get(pid)
    path = svc.store.dir(pid) / "remodel" / f"remodel.{ext}"
    if ext not in ("blend", "obj") or not path.is_file():
        raise PhidiasError("not_found", "Todavía no hay remodelado.")
    name = f"{project['name']} remodelado.{ext}"
    return FileResponse(path, media_type="application/octet-stream",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", **NO_CACHE})


@router.get("/api/projects/{pid}/asset/{filename}")
def asset_download(request: Request, pid: str, filename: str):
    svc = services(request)
    project = svc.store.get(pid)
    path = svc.asset_file(pid, filename)
    mime = {".glb": "model/gltf-binary", ".png": "image/png"}.get(path.suffix, "application/octet-stream")
    return FileResponse(path, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(project['name'] + ' ' + path.name)}", **NO_CACHE})


@router.get("/api/projects/{pid}/download/{which}.stl")
def download(request: Request, pid: str, which: str):
    svc = services(request)
    project = svc.store.get(pid)
    path = svc.store.dir(pid) / f"{which}.stl"
    if which not in ("sculpt", "closed") or not path.is_file():
        raise PhidiasError("not_found", "Ese resultado todavía no existe.")
    size = int(round(float(project["settings"].get("size_mm", 0))))
    name = f"{project['name']} {size}mm{' cerrado' if which == 'closed' else ''}.stl"
    return FileResponse(path, media_type="model/stl",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", **NO_CACHE})


@router.get("/api/projects/{pid}/print/{filename}")
def print_download(request: Request, pid: str, filename: str):
    svc = services(request)
    project = svc.store.get(pid)
    path = svc.print_file(pid, filename)
    name = f"{project['name']} {path.name}"
    mime = "model/3mf" if path.suffix == ".3mf" else "model/stl"
    return FileResponse(path, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", **NO_CACHE})
