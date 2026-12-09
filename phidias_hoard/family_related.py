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
from typing import Any, Callable, Optional
from urllib.parse import quote, unquote

from .hoard_link import fam_related

APP = "phidias"
SCOPE = {"sphere": "personal"}
URI_PREFIX = "hoard://phidias/project/"
OPEN_PATH = "/#/project/{id}"
TITLE_CHARS = 120


def project_uri(pid: Any) -> str:
    return URI_PREFIX + quote(str(pid), safe="")


def project_id_of(uri: Any) -> Optional[str]:
    text = str(uri or "").strip().split("#", 1)[0]
    if not text.startswith(URI_PREFIX):
        return None
    ident = unquote(text[len(URI_PREFIX):]).strip()
    return ident if ident and "/" not in ident else None


def _clip(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit].rstrip()


def question_for(lookup: Callable[[str], Optional[dict[str, Any]]], uri: Any) -> dict[str, Any]:
    """``{"uri", "title", "text"}`` asked for this project: its name. Nothing for an unknown one."""
    ident = project_id_of(uri)
    project = None
    if ident:
        try:
            project = lookup(ident)
        except Exception:  # noqa: BLE001 - an unknown or malformed id asks nothing
            project = None
    if not isinstance(project, dict) or not project.get("id"):
        return {"uri": None, "title": None, "text": None}
    return {"uri": project_uri(project["id"]), "title": _clip(project.get("name"), TITLE_CHARS) or None, "text": None}


def install(app: Any) -> dict[str, Any]:
    """The shared routes (open, element) plus this app's own ``GET /api/family/related`` ahead of the shared one."""
    from starlette.responses import JSONResponse

    installed = fam_related.install_fastapi(app, scope=SCOPE, exclude_app=APP)

    async def related_route(request: Any) -> Any:
        q = request.query_params
        try:
            limit = int(q.get("limit") or fam_related.DEFAULT_LIMIT)
        except ValueError:
            limit = fam_related.DEFAULT_LIMIT
        store = request.app.state.services.store
        asked = await asyncio.to_thread(question_for, store.get, q.get("uri"))
        body = await asyncio.to_thread(fam_related.related, uri=asked["uri"], title=asked["title"], text=asked["text"],
                                       scope=SCOPE, exclude_app=APP, limit=limit)
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    routes = app.router.routes
    before = len(routes)
    app.add_route(fam_related.RELATED_PATH, related_route, methods=["GET"], include_in_schema=False)
    ours = routes[before:]
    del routes[before:]
    routes[0:0] = ours                  # ahead of the shared route of the same path (and of the SPA catch-all)
    return {**installed, "question": "project name", "scope": SCOPE}