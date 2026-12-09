"""A project's family address: the manifest patterns checked by the Hub's own resolver, the page route that opens a
project by id, and "Related across the family" asking a minimal, scoped question. The memory is a fake (no hub)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from phidias_hoard import family_related
from phidias_hoard.hoard_link import fam_related

from .test_app import call, client  # noqa: F401 - the app fixture

ROOT = Path(__file__).resolve().parent.parent
HUB = Path(os.environ.get("HOARD_HUB_DIR") or ROOT.parent / "Hoard Hub")
STATIC = ROOT / "phidias_hoard" / "static"

# (uri, locator, path expected under the app's address)
CASES = [
    ("hoard://phidias/project/ab12cd34ef", None, "/#/project/ab12cd34ef"),
    ("hoard://phidias/export/ab12cd34ef", None, "/#/project/ab12cd34ef"),
    ("hoard://phidias/project/ab12cd34ef#anything", None, "/#/project/ab12cd34ef"),
]
NOT_LINKED = ["hoard://phidias/material/p1", "hoard://phidias/project/a/b"]

RESOLVER = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from hoard_link.hub.open_uri import declared_patterns, resolve
data = json.loads(sys.stdin.read())
family = data["manifest"].get("x-family") or {}
patterns, errors = declared_patterns(family)
apps = [{"id": data["manifest"]["id"], "name": data["manifest"]["name"], "url": "http://app.test", "state": "running",
         "launchable": True, "family": family}]
print(json.dumps({"patterns": len(patterns), "errors": errors,
                  "results": [resolve(c[0], c[1], apps) for c in data["cases"]]}))
"""


def _manifest() -> dict:
    return json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))


def _hub_resolve(tmp_path: Path, cases: list) -> dict:
    python = next((HUB / rel for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe",
                                         "venv/bin/python") if (HUB / rel).is_file()), None)
    if python is None or not (HUB / "hoard_link" / "hub" / "open_uri.py").is_file():
        pytest.skip("the Hub repository (with its venv) is not next to this one; set HOARD_HUB_DIR")
    script = tmp_path / "resolve_with_hub.py"
    script.write_text(RESOLVER, encoding="utf-8")
    out = subprocess.run([str(python), str(script), str(HUB)], input=json.dumps({"manifest": _manifest(), "cases": cases}),
                         capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def hit(uri, title, scope=None):
    return {"uri": uri, "title": title, "kind": uri.split("/")[3], "by_app": uri.split("/")[2], "snippet": "An invented passage",
            "scope": scope or {"sphere": "personal", "project": None, "world": None}, "score": 0.5, "source": {}}


@pytest.fixture
def memory(monkeypatch):
    """Replaces the central memory: records each recall and answers invented hits."""
    calls = []
    hits = [hit("hoard://links/link/l1", "Reference notes for an invented tower"),
            hit("hoard://phidias/project/other", "Another project of this app"),
            hit("hoard://talos/minutes/m1", "Work meeting", scope={"sphere": "work"})]

    def recall(query, scope=None, **kw):
        calls.append({"query": query, "scope": scope, **kw})
        return {"ok": True, "result": {"hits": hits}}

    monkeypatch.setattr(fam_related._know, "recall", recall)
    monkeypatch.setattr(fam_related, "_apps", lambda timeout: {"links": {"name": "Links Hoard", "url": "http://127.0.0.1:9"}})
    fam_related.forget()
    yield calls
    fam_related.forget()


def test_open_patterns_are_valid_for_the_hub(tmp_path):
    declared = _manifest()["x-family"]["open"]
    answer = _hub_resolve(tmp_path, [])
    assert answer["errors"] == [] and answer["patterns"] == len(declared) == 2
    assert declared[0] == {"uri": family_related.URI_PREFIX + "{id}", "path": family_related.OPEN_PATH}


def test_each_uri_opens_the_exact_page(tmp_path):
    answer = _hub_resolve(tmp_path, [[u, loc] for u, loc, _ in CASES] + [[u, None] for u in NOT_LINKED])
    results = answer["results"]
    for (uri, locator, path), res in zip(CASES, results):
        assert res["ok"] and res["exact"], (uri, res)
        assert res["url"] == "http://app.test" + path, (uri, locator, res["url"])
    for uri, res in zip(NOT_LINKED, results[len(CASES):]):
        assert res["exact"] is False and res["url"] == "http://app.test/", uri


def _project(client):
    entry = next(e for e in call(client, "library_scan")["entries"] if not e["inner"])
    return call(client, "project_create", source=entry["path"], inner=entry["inner"]), entry


def test_the_route_exists_in_the_interface(client):
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "/^#\\/project\\/([A-Za-z0-9]+)$/.exec(location.hash)" in app           # the address is read...
    assert "const wanted = routeProject();" in app and "addEventListener('hashchange'" in app   # ...at start and on change
    assert "setRoute(p ? p.id : null); drawRelated(p);" in app                     # ...and written when a project opens
    page = client.get("/")
    assert page.status_code == 200 and '<hoard-related id="related"' in page.text
    assert '<script type="module" src="/api/family/related.js"></script>' in page.text
    script = client.get("/api/family/related.js")
    assert script.status_code == 200 and "customElements.define" in script.text
    project, _ = _project(client)
    assert project["id"].isalnum()                                                  # what the route's pattern accepts
    assert call(client, "project_get", project_id=project["id"])["name"] == project["name"]


def test_related_asks_the_project_name_in_the_personal_scope(client, memory):
    project, entry = _project(client)
    uri = family_related.project_uri(project["id"])
    r = client.get("/api/family/related", params={"uri": uri, "title": "Page title ignored", "scope": "work",
                                                  "text": "secret words from the page " + entry["path"]})
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True and r.headers["cache-control"] == "no-store"
    [asked] = memory
    assert asked["query"] == project["name"]
    assert asked["scope"] == {"sphere": "personal"}
    assert [item["uri"] for item in body["items"]] == ["hoard://links/link/l1"]     # no own items, no other sphere


def test_an_unknown_project_asks_nothing(client, memory):
    for uri in ("hoard://phidias/project/nope", "hoard://phidias/project/..%2Fx", "hoard://links/link/l1", ""):
        body = client.get("/api/family/related", params={"uri": uri, "title": "A page title", "text": "page text"}).json()
        assert body["reason"] == "no_query" and body["items"] == []
    assert memory == []