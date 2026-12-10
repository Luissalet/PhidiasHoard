"""Editable geometry received through family file addresses."""

from __future__ import annotations

import base64
import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import unquote, urljoin
from urllib.request import ProxyHandler, Request, build_opener

import numpy as np

from .engine import meshio
from .errors import PhidiasError
from .family_related import project_addresses
from .hoard_link import fam_open
from .hoard_link._famsvc import call_tool

SCAN_EXTENSIONS = (".obj", ".glb")
UNITS = {"mm": 1, "cm": 10, "m": 1000}


def atlas_id(uri: str, kind: str) -> str:
    prefix = f"hoard://atlas/{kind}/"
    if not uri.startswith(prefix) or not uri[len(prefix):]:
        raise PhidiasError("invalid", f"Usa una dirección de {kind} de la familia. / Use a family {kind} address.")
    return unquote(uri[len(prefix):])


def load_scan(path: Path, handoff: dict) -> meshio.Scene:
    scene = meshio.load_model(path)
    points = scene.P[:, [0, 2, 1]] * [1, 1, -1]  # The OBJ and GLB readers rotate +Y up to +Z.
    direction = handoff["up"]
    basis = np.eye(3)
    up = basis["XYZ".index(direction[1])] * (1 if direction[0] == "+" else -1)
    right = basis[1] if direction[1] == "X" else basis[0]
    forward = np.cross(up, right)
    if handoff["handedness"] == "left":
        forward = -forward
        scene.F = scene.F[:, [0, 2, 1]]
        scene.UV = scene.UV[:, [0, 2, 1]]
    scene.P = points @ np.column_stack((right, forward, up)) * UNITS[handoff["unit"]]
    return scene


def _download(uri: str, revision: str | None, folder: Path) -> tuple[Path, dict]:
    args = {"file_id": atlas_id(uri, "file")}
    if revision:
        args["revision"] = revision
    response = call_tool("atlas", "atlas_file_download", args)
    if not response["ok"]:
        raise PhidiasError("unavailable", "No se pudo obtener el modelo de la familia. / Could not retrieve the family model.")
    item = response["data"]
    if not item.get("download_url"):
        raise PhidiasError("not_found", "Esa revisión del modelo ya no está disponible. / This model revision is unavailable.")
    suffix = Path(item["filename"]).suffix.lower()
    if suffix not in SCAN_EXTENSIONS:
        raise PhidiasError("invalid", "El modelo debe ser OBJ o GLB. / Use an OBJ or GLB model.")
    app_url = fam_open.apps().get("atlas", {}).get("url")
    if not app_url:
        raise PhidiasError("unavailable", "El gestor de archivos no está disponible. / The file manager is unavailable.")
    path = folder / ("model" + suffix)
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(Request(urljoin(app_url + "/", item["download_url"])), timeout=90) as stream, path.open("wb") as file:
            shutil.copyfileobj(stream, file)
    except OSError as exc:
        raise PhidiasError("unavailable", "No se pudo descargar el modelo. / Could not download the model.") from exc
    return path, item


def import_scan(svc, uri: str, revision: str | None, *, unit: str, up: str, handedness: str,
                name: str = "", receipt: dict | None = None, expected: dict | None = None):
    with tempfile.TemporaryDirectory(dir=svc.config.data_dir, prefix="mesh-receive-") as work:
        folder = Path(work)
        path, item = _download(uri, revision, folder)
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if expected and (path.stat().st_size != expected["size_bytes"] or digest != expected["sha256"].lower()):
            raise PhidiasError("conflict", "Los bytes no corresponden a esa revisión del modelo. / The bytes do not match that revision.")
        stored_ref = {**(item.get("ref") or {"uri": uri}), "sha256": digest}
        handoff = {"file": stored_ref, "unit": unit, "up": up, "handedness": handedness}
        if receipt is not None:
            handoff["receipt"] = receipt
        project = svc.create_project(str(path), name=name or Path(item["filename"]).stem, scan_handoff=handoff)
        return {**project, "addresses": project_addresses(project)}


def receive_mesh(svc, envelope: dict):
    request_id = envelope["request_id"]
    source = envelope["origin"]["uri"]
    with svc._receive_lock:
        for project in svc.store.list():
            saved = (project["source"].get("scan_handoff") or {}).get("receipt") or {}
            if project.get("variant_of") or saved.get("request_id") != request_id or saved.get("origin", {}).get("uri") != source:
                continue
            if saved != envelope:
                return {"status": "failed", "request_id": request_id, "code": "request_mismatch", "retryable": False}
            break
        else:
            payload = envelope["payload"]
            mesh = payload["mesh"]
            project = import_scan(svc, mesh["file"]["uri"], mesh["file"]["revision"], unit=payload["unit"],
                                  up=payload["up"], handedness=payload["handedness"], receipt=envelope, expected=mesh)
        return delivery(project)


def delivery(project: dict) -> dict:
    request_id = project["source"]["scan_handoff"]["receipt"]["request_id"]
    return {"status": "done", "request_id": request_id,
            "result": {"uri": project_addresses(project)["project"], "revision": str(project["created"])},
            "outputs": [], "details": {"dimensions_mm": project["source"]["extents"]}}


def receipt_for(svc, request_id: str) -> dict:
    for project in svc.store.list():
        receipt = (project["source"].get("scan_handoff") or {}).get("receipt") or {}
        if not project.get("variant_of") and receipt.get("request_id") == request_id:
            return delivery(project)
    return {"status": "missing", "request_id": request_id}


EXPORT_FILES = {"sculpt": ("sculpt.stl",), "closed": ("closed.stl",),
                "remodel": ("remodel/remodel.obj",), "asset": ("asset/asset.glb", "asset/asset.fbx"),
                "split": ("pieces.3mf",)}


def send_result(svc, pid: str, result: str, target: str) -> dict:
    project_id = atlas_id(target, "project")
    project = svc.store.get(pid)
    root = svc.store.dir(pid)
    candidates = (root / name for name in EXPORT_FILES.get(result, ()))
    path = next((candidate for candidate in candidates if candidate.is_file()), None)
    if path is None or result not in project.get("results", {}):
        raise PhidiasError("not_found", "El resultado todavía no está disponible. / The result is not available yet.")
    stem = re.sub(r'[<>:"/\\|?*]', " ", project["name"]).strip()[:100] or "Mesh"
    name = f"{stem} - {result}{path.suffix}"
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        size = stream.seek(0, 2)
        upload_id = hashlib.sha256(f"{pid}:{target}:{name}:{digest}".encode()).hexdigest()
        stream.seek(0)
        written = 0
        while written < size:
            data = base64.b64encode(stream.read(512 * 1024)).decode()
            answer = call_tool("atlas", "atlas_file_upload",
                               {"project_id": project_id, "upload_id": upload_id, "name": name,
                                "size": size, "offset": written, "data": data}, timeout_s=30)
            if not answer["ok"]:
                raise PhidiasError("unavailable", "No se pudo enviar el archivo. / The file could not be sent.")
            response = answer["data"]
            if file := response.get("file"):
                break
            next_offset = response.get("written", 0)
            if not written < next_offset < size:
                raise PhidiasError("failed", "El destino no devolvió un archivo. / The destination did not return a file.")
            written = next_offset
            stream.seek(written)
        else:
            raise PhidiasError("failed", "El destino no devolvió un archivo. / The destination did not return a file.")
    sent = {"uri": file["uri"], "revision": file["revision"], "name": name, "destination": target}
    with svc.store._lock:
        record = svc.store.get(pid)
        record.setdefault("family_exports", {}).setdefault(result, {})[target] = sent
        svc.store.save(record)
    return sent
