"""Family address and "Related across the family" for a project (the scenery being sculpted).

A project is ``hoard://phidias/project/<id>`` and the studio opens it at ``/#/project/<id>`` (``x-family.open`` in
``faustus-plugin.json``). On top of the shared routes (:func:`fam_related.install_fastapi`) this app keeps three rules:

* **The question is built here, from the stored project**: its name and nothing else, never what the page sends.
  ``title`` and ``text`` from the browser are ignored, and no file path, material name or model answer travels.
* **A URI that names no project of this app asks nothing** (``reason: no_query``).
* **The scope is imposed**: sculpts live in the personal sphere, whatever the page's ``scope`` parameter says, and
  this app's own items are left out.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any, Callable, Optional
from urllib.parse import quote, unquote

from .errors import PhidiasError
from .hoard_link import fam_know, fam_open, fam_related

APP = "phidias"
SCOPE = {"sphere": "personal"}
URI_PREFIX = "hoard://phidias/project/"
OPEN_PATH = "/#/project/{id}"
TITLE_CHARS = 120
RELATED_TIMEOUT_S = 3.5
RESULTS = frozenset({"remodel", "sculpt", "closed", "asset", "split"})


def project_uri(pid: Any) -> str:
    return URI_PREFIX + quote(str(pid), safe="")


def export_uri(pid: str, result: str) -> str:
    return f"hoard://{APP}/export/{quote(pid, safe='')}/{quote(result, safe='')}"


def source_id(path: str, inner: str) -> str:
    # Preserve case in archive members and on case-sensitive filesystems.
    key = json.dumps([path, inner], ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(key).hexdigest()[:24]


def source_uri(ident: str) -> str:
    return f"hoard://{APP}/source/{ident}"


def project_addresses(project: dict[str, Any]) -> dict[str, Any]:
    pid = project["id"]
    return {
        "project": project_uri(pid),
        "results": {kind: export_uri(pid, kind) for kind in project.get("results", {}) if kind in RESULTS},
        "materials": {
            name: f"hoard://{APP}/material/{quote(pid, safe='')}/{hashlib.sha256(name.encode('utf-8')).hexdigest()[:24]}"
            for name in project.get("materials", {})
        },
    }


def publish_project(project: dict[str, Any]) -> dict[str, Any]:
    addresses = project_addresses(project)
    title = project["name"]
    labels = {"sculpt": "Esculpido", "closed": "Sólido cerrado", "remodel": "Remodelado",
              "asset": "Asset de juego", "split": "Piezas de impresión"}
    entries = [(addresses["project"], "project", title)] + [
        (uri, "export", f"{title} · {labels[kind]}") for kind, uri in addresses["results"].items()
    ]
    report = {"published": [], "queued": [], "failed": []}
    for uri, kind, name in entries:
        source = {"app": APP, "uri": uri, "project": addresses["project"]}
        item = {"uri": uri, "kind": kind, "title": name, "scope": SCOPE, "source": source}
        revision = hashlib.sha256(f"{uri}:{project['updated']}:{name}".encode()).hexdigest()
        answer = fam_know.remember(item, idempotency_key=revision, timeout_s=3)
        if answer.get("ok"):
            report["published"].append(uri)
        elif answer.get("queued"):
            report["queued"].append(uri)
        else:
            report["failed"].append({"uri": uri, "kind": answer.get("kind")})
    return report


def project_id_of(uri: Any) -> Optional[str]:
    text = str(uri or "").strip().split("#", 1)[0]
    if not text.startswith(URI_PREFIX):
        return None
    ident = unquote(text[len(URI_PREFIX):]).strip()
    return ident if ident.isascii() and ident.isalnum() and len(ident) <= 64 else None


def _clip(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit].rstrip()


def question_for(lookup: Callable[[str], Optional[dict[str, Any]]], uri: Any) -> dict[str, Any]:
    """``{"uri", "title", "text"}`` asked for this project: its name. Nothing for an unknown one."""
    ident = project_id_of(uri)
    project = None
    if ident:
        try:
            project = lookup(ident)
        except PhidiasError as exc:
            if exc.code != "not_found":
                raise
            project = None
    if not isinstance(project, dict) or not project.get("id"):
        return {"uri": None, "title": None, "text": None}
    if project.get("private") or project.get("archived") or project.get("job"):
        return fam_related.declined("private" if project.get("private") or project.get("archived") else "draft")
    title = _clip(project.get("name"), TITLE_CHARS)
    return {"uri": project_uri(project["id"]) if title else None, "title": title or None, "text": None}


def install(app: Any) -> dict[str, Any]:
    """The shared routes (open, element) plus this app's own ``GET /api/family/related`` ahead of the shared one."""
    from starlette.responses import JSONResponse

    fam_open.install_fastapi(app)
    installed = fam_related.install_fastapi(app, scope=fam_related.DECLINE, exclude_app=APP,
                                             timeout_s=RELATED_TIMEOUT_S)

    async def related_route(request: Any) -> Any:
        q = request.query_params
        try:
            limit = int(q.get("limit") or fam_related.DEFAULT_LIMIT)
        except ValueError:
            limit = fam_related.DEFAULT_LIMIT
        services = request.app.state.services
        asked = await asyncio.to_thread(question_for, services.project, q.get("uri"))
        if asked.get("reason") == "declined":
            body = asked
        else:
            body = await asyncio.to_thread(fam_related.related, uri=asked["uri"], title=asked["title"], text=None,
                                           scope=SCOPE, exclude_app=APP, limit=limit, timeout_s=RELATED_TIMEOUT_S)
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    routes = app.router.routes
    before = len(routes)
    app.add_route(fam_related.RELATED_PATH, related_route, methods=["GET"], include_in_schema=False)
    ours = routes[before:]
    del routes[before:]
    routes[0:0] = ours                  # ahead of the shared route of the same path (and of the SPA catch-all)
    return {**installed, "question": "project name", "scope": SCOPE}
