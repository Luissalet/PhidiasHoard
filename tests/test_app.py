"""The whole app over HTTP: library, a project from a zip, materials, a sculpt, pictures, export and the agent tools."""

from __future__ import annotations

from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import struct
import subprocess
import threading
import time
import zipfile

import pytest

from phidias_hoard.engine import meshio

from .test_engine import write_wall


@pytest.fixture
def client(tmp_path):
    from fastapi.testclient import TestClient

    from phidias_hoard.config import Config
    from phidias_hoard.main import create_app
    from phidias_hoard.services import Services

    lib = tmp_path / "lib" / "Torre"
    lib.mkdir(parents=True)
    write_wall(lib)
    with zipfile.ZipFile(tmp_path / "lib" / "pack.zip", "w") as z:
        for f in lib.iterdir():
            z.write(f, f"Pack/{f.name}")
    svc = Services(Config(data_dir=tmp_path / "data", background=False))
    svc.settings.update({"library_dirs": [str(tmp_path / "lib")], "size_mm": 80, "min_edge_mm": 0.8, "max_faces": 200_000})
    with TestClient(create_app(services=svc), base_url="http://127.0.0.1") as c:
        c.svc = svc
        yield c


def call(c, name, **arguments):
    r = c.post("/api/ui/call", json={"name": name, "arguments": arguments})
    assert r.status_code == 200, r.text
    return r.json()


def test_health_and_catalogue(client):
    assert client.get("/api/health").json()["service"] == "phidias-hoard"
    tools = client.get("/api/agent/tools").json()["tools"]
    names = {t["name"] for t in tools}
    assert {"library_scan", "project_create", "material_look", "material_set", "sculpt_start", "model_look", "result_export"} <= names
    assert client.post("/api/agent/call", json={"name": "status"}).status_code in (401, 403)
    r = client.post("/api/agent/call", json={"name": "status", "arguments": {}}, headers={"Authorization": f"Bearer {client.svc.token}"})
    assert r.status_code == 200 and "can_close" in r.text


@pytest.mark.parametrize("by_piece", [False, True])
def test_print_handoff_pins_pose_keeps_solid_base_and_checks_export(client, tmp_path, monkeypatch, by_piece, request):
    source = tmp_path / "pose.glb"
    vertices = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    doc = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(vertices)}],
           "bufferViews": [{"buffer": 0, "byteLength": len(vertices)}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
           "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0}
    def write_document(document):
        chunk = json.dumps(document).encode()
        chunk += b" " * (-len(chunk) % 4)
        data = (struct.pack("<4sII", b"glTF", 2, 28 + len(chunk) + len(vertices))
                + struct.pack("<I4s", len(chunk), b"JSON") + chunk
                + struct.pack("<I4s", len(vertices), b"BIN\0") + vertices)
        source.write_bytes(data)
        return data

    data = write_document(doc)
    if by_piece:
        class PieceServer(BaseHTTPRequestHandler):
            def do_GET(self):
                assert self.path == "/api/agora/piece_file/24"
                if self.headers.get("Authorization") != f"Bearer {client.svc.token}":
                    self.send_error(401)
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(source.read_bytes())

        server = ThreadingHTTPServer(("127.0.0.1", 0), PieceServer)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setenv("HOARD_HUB_URL", f"http://127.0.0.1:{server.server_port}")
        request.addfinalizer(server.server_close)
        request.addfinalizer(server.shutdown)
    entry = {"piece_id": 24} if by_piece else {"source": str(source), "source_ref": "hoard://vulcan/pose/1"}
    args = dict(**entry, source_sha256=sha256(data).hexdigest(), pose="turned", size_mm=216, solid_base=True)
    stale = client.post("/api/ui/call", json={"name": "print_import", "arguments": {**args, "source_sha256": "0" * 64}})
    assert stale.status_code == 409 and not call(client, "project_list")["projects"]
    animated = write_document({**doc, "animations": [{"channels": [], "samplers": []}]})
    rejected = client.post("/api/ui/call", json={"name": "print_import",
                           "arguments": {**args, "source_sha256": sha256(animated).hexdigest()}})
    assert rejected.status_code == 400 and "Freeze the GLB" in rejected.text
    assert not call(client, "project_list")["projects"]
    source.write_bytes(data)
    project = call(client, "print_import", **args)
    assert project["source"]["print_handoff"]["pose"] == "turned"
    if by_piece:
        assert project["source"]["print_handoff"]["piece_id"] == 24
    assert project["settings"]["ground"] is False and project["settings"]["size_mm"] == 216
    pid = project["id"]
    withdrawn = call(client, "print_import_undo", **project["undo"])
    assert withdrawn["archived"] and not call(client, "project_list")["projects"]
    source.write_bytes(b"changed")
    call(client, "print_import_undo", **withdrawn["undo"])
    assert (client.svc.store.dir(pid) / "posed.glb").read_bytes() == data
    job = call(client, "sculpt_start", project_id=pid)
    assert job["state"] == "done", job
    export = call(client, "result_export", project_id=pid, result="sculpt", format="3mf", folder=str(tmp_path / "exports"))
    check = call(client, "print_check", path=export["path"])
    assert export["topology"] == check
    assert check["boundary_edges"] > 0 and not check["closed_oriented_edges"]


def test_print_check_counts_three_faces_on_an_edge(client, tmp_path):
    from phidias_hoard.engine import three_mf

    path = tmp_path / "branch.3mf"
    points = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1)]
    faces = [(0, 1, 2), (1, 0, 3), (0, 1, 4)]
    three_mf.write(path, [("branch", points, faces, None)], [("neutral", (110, 110, 110))])
    report = call(client, "print_check", path=str(path))
    assert report["sha256"] == sha256(path.read_bytes()).hexdigest()
    assert report["nonmanifold_edges"] == 1 and report["boundary_edges"] == 6
    assert report["winding_conflicts"] == report["degenerate_triangles"] == 0


def test_bridge_spans_leave_distant_parts_separate():
    import numpy as np

    from phidias_hoard.engine.finish import bridge_spans

    points = np.array([[0, 0, 0], [0, 1, 0], [0, 0, 1],
                       [2, 0, 0], [3, 1, 0], [3, 0, 1],
                       [8, 0, 0], [8, 1, 0], [8, 0, 1]], dtype=float)
    faces = np.arange(9).reshape(3, 3)
    assert bridge_spans(points, faces, 1.5) == ([], 3)
    assert bridge_spans(points, faces, 2.5) == ([[[0., 0., 0.], [2., 0., 0.]]], 3)


def test_library_lists_models_and_zips(client):
    lib = call(client, "library_scan")
    kinds = sorted((e["format"], bool(e["inner"])) for e in lib["entries"])
    assert kinds == [("obj", False), ("obj", True)]
    assert call(client, "library_scan", query="pack")["count"] == 1
    assert lib["groups"] == {"Torre": 1, "lib": 1}
    assert call(client, "library_scan", group="torre", limit=1)["entries"][0]["format"] == "obj"


def test_import_blender_models(client, tmp_path):
    from phidias_hoard.engine.finish import find_blender

    blender = find_blender()
    if not blender:
        pytest.skip("Blender is not installed")
    blend = tmp_path / "lib" / "room.blend"
    fbx = tmp_path / "arch.fbx"
    script = tmp_path / "make_models.py"
    script.write_text(
        "import bpy\n"
        "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
        "bpy.ops.mesh.primitive_cube_add()\n"
        "mat = bpy.data.materials.new('Stone')\n"
        "bpy.context.object.data.materials.append(mat)\n"
        f"bpy.ops.wm.save_as_mainfile(filepath={str(blend)!r})\n"
        f"bpy.ops.export_scene.fbx(filepath={str(fbx)!r})\n",
        encoding="utf-8",
    )
    run = subprocess.run([blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script)],
                         capture_output=True, text=True, errors="replace", timeout=90)
    assert run.returncode == 0, run.stdout + run.stderr
    pack = tmp_path / "lib" / "fbx-only.zip"
    with zipfile.ZipFile(pack, "w") as z:
        z.write(fbx, "game/arch.fbx")
    before = {path: path.read_bytes() for path in (blend, pack)}
    entries = {e["format"]: e for e in call(client, "library_scan")["entries"]}
    for fmt, source, inner in (("blend", blend, ""), ("fbx", pack, "game/arch.fbx")):
        entry = entries[fmt]
        assert (entry["path"], entry["inner"]) == (str(source), inner)
        p = call(client, "project_create", source=entry["path"], inner=entry["inner"])
        assert p["source"]["format"] == fmt and p["source"]["triangles"] == 12
        assert p["source"]["path"] == str(source) and p["source"]["inner"] == inner
        assert p["materials"]["Stone"]["triangles"] == 12
        assert client.get(f"/api/projects/{p['id']}/mesh/before.bin").status_code == 200
        client.svc._scenes.clear()
        assert len(client.svc.scene(p["id"]).F) == 12
        assert source.read_bytes() == before[source]


def test_blender_import_without_blender_leaves_no_project(client, tmp_path, monkeypatch):
    source = tmp_path / "lib" / "room.blend"
    source.write_bytes(b"source")
    monkeypatch.setattr("phidias_hoard.engine.finish.find_blender", lambda _: None)
    response = client.post("/api/ui/call", json={"name": "project_create", "arguments": {"source": str(source)}})
    assert response.status_code == 503 and "Blender" in response.json()["error"]
    assert not list(client.svc.config.projects_dir.iterdir())
    assert source.read_bytes() == b"source"


def test_project_from_zip_to_stl(client, tmp_path):
    entry = next(e for e in call(client, "library_scan")["entries"] if e["inner"])
    p = call(client, "project_create", source=entry["path"], inner=entry["inner"])
    pid = p["id"]
    assert p["materials"]["h_kage"]["recipe"] == "drop" and p["materials"]["brick"]["recipe"] == "relief"
    assert p["source"]["triangles"] == 6
    assert call(client, "library_scan", refresh=True)["entries"][1]["project_id"] == pid or \
        any(e["project_id"] == pid for e in call(client, "library_scan")["entries"])
    assert client.get(f"/api/projects/{pid}/mesh/before.bin").status_code == 200
    assert client.get(f"/api/projects/{pid}/materials/thumb", params={"name": "brick"}).headers["content-type"] == "image/png"
    sheet = client.get(f"/api/projects/{pid}/materials/sheet", params={"name": "brick", "recipe": "lines"})
    assert sheet.status_code == 200 and sheet.content[:4] == b"\x89PNG"

    call(client, "material_set", project_id=pid, materials={"brick": {"recipe": "lines", "depth_mm": 0.8}})
    p = call(client, "project_set", project_id=pid, size_mm=60, plinth="rect")
    assert p["settings"]["size_mm"] == 60 and p["materials"]["brick"]["depth_mm"] == 0.8

    job = call(client, "sculpt_start", project_id=pid)        # runs inline in tests
    done = call(client, "job_status", job_id=job["id"])
    assert done["state"] == "done", done
    res = done["result"]
    assert res["size_mm"][0] == pytest.approx(60, abs=0.5) and res["triangles_total"] > 5000
    assert 0.5 < res["max_relief_mm"] <= 0.8 + 1e-6
    for path in (f"/api/projects/{pid}/mesh/sculpt.bin", f"/api/projects/{pid}/picture/sculpt.png", f"/api/projects/{pid}/download/sculpt.stl"):
        assert client.get(path).status_code == 200, path
    look = client.get(f"/api/projects/{pid}/look.png", params={"result": "sculpt", "size": 300, "compare": True})
    assert look.status_code == 200 and look.content[:4] == b"\x89PNG"

    out = call(client, "result_export", project_id=pid, folder=str(tmp_path / "stl"))
    assert out["path"].endswith("60mm.stl") and (tmp_path / "stl").is_dir()
    assert call(client, "project_list")["projects"][0]["results"]["sculpt"]["triangles"] == res["triangles_total"]
    import io
    import xml.etree.ElementTree as ET

    response = client.get(f"/api/projects/{pid}/print/sculpt.3mf")
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as package:
        model = ET.fromstring(package.read("3D/3dmodel.model"))
    bases = {base.attrib["name"] for base in model.findall(".//{*}base")}
    assigned = {face.attrib.get("p1") for face in model.findall(".//{*}triangle")}
    assert {"brick", "grass"} <= bases and len(assigned) >= 2
    call(client, "project_delete", project_id=pid)
    assert call(client, "project_list")["projects"] == []


def test_errors_are_explained(client):
    r = client.post("/api/ui/call", json={"name": "project_get", "arguments": {"project_id": "nope"}})
    assert r.status_code == 404 and "proyecto" in r.json()["error"]
    r = client.post("/api/ui/call", json={"name": "project_create", "arguments": {"source": "C:/no/such.obj"}})
    assert r.status_code == 404
    lib = call(client, "library_scan")
    p = call(client, "project_create", source=lib["entries"][0]["path"])
    r = client.post("/api/ui/call", json={"name": "close_start", "arguments": {"project_id": p["id"]}})
    assert r.status_code == 400 and "esculpir" in r.json()["error"]
    r = client.post("/api/ui/call", json={"name": "material_set", "arguments": {"project_id": p["id"], "materials": {"nada": {"recipe": "flat"}}}})
    assert r.status_code == 404


def _wait_job(client, job_id):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = call(client, "job_status", job_id=job_id)
        if job["state"] in ("done", "cancelled", "error"):
            return job
        time.sleep(0.02)
    pytest.fail(f"Job {job_id} did not reach a terminal state")


def test_cancelling_running_and_queued_sculpts_preserves_last_result(client, monkeypatch):
    from phidias_hoard.engine import preview

    entry = call(client, "library_scan")["entries"][0]
    a = call(client, "project_create", source=entry["path"], inner=entry["inner"])
    b = call(client, "project_create", source=entry["path"], inner=entry["inner"])
    assert call(client, "sculpt_start", project_id=a["id"])["state"] == "done"
    previous = client.get(f"/api/projects/{a['id']}/download/sculpt.stl").content
    render = preview.render
    entered, release = threading.Event(), threading.Event()

    def slow_preview(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return render(*args, **kwargs)

    monkeypatch.setattr(preview, "render", slow_preview)
    client.svc.config.background = True
    client.svc.start()
    try:
        active = call(client, "sculpt_start", project_id=a["id"])
        assert entered.wait(5)
        queued = call(client, "sculpt_start", project_id=b["id"])
        assert call(client, "job_cancel", job_id=queued["id"])["state"] == "cancelled"
        cancellation = call(client, "job_cancel", job_id=active["id"])
        assert cancellation["cancel_requested"] and cancellation["state"] == "running"
    finally:
        release.set()
    assert _wait_job(client, active["id"])["state"] == "cancelled"
    assert _wait_job(client, queued["id"])["state"] == "cancelled"
    assert client.get(f"/api/projects/{a['id']}/download/sculpt.stl").content == previous
    assert not list(client.svc.store.dir(a["id"]).glob("sculpt-*"))
    assert not call(client, "project_get", project_id=b["id"])["results"]


class FakeModel:
    """Answers like the vision model would: first the materials, then one redo, then ok."""

    def __init__(self):
        self.calls = []

    def status(self):
        return {"available": True, "model": "fake"}

    def ask(self, system, user, images, max_tokens=6000, timeout=None):
        self.calls.append((user, len(images)))
        assert images and all(i[:4] == b"\x89PNG" for i in images)
        if len(self.calls) == 1:
            return {"scene": "a brick wall on a lawn", "materials": {
                "brick": {"what": "brick wall", "recipe": "lines", "depth_mm": 0.7, "cutout": False, "enrich": None},
                "grass": {"what": "lawn", "recipe": "flat", "enrich": {"pattern": "rock", "size_mm": 3, "depth_mm": 0.2}},
                "h_kage": {"what": "shadow", "recipe": "drop"}, "ghost": {"recipe": "flat"}}}
        if len(self.calls) == 2:
            return {"verdict": "redo", "notes": "The joints are too shallow.", "materials": {"brick": {"depth_mm": 5, "recipe": "normal"}}}
        return {"verdict": "ok", "notes": "Reads well now.", "materials": {}}


def test_the_model_directs_looks_and_redoes(client):
    lib = call(client, "library_scan")
    p = call(client, "project_create", source=lib["entries"][0]["path"])
    pid = p["id"]
    fake = FakeModel()
    client.svc.llm = fake
    job = call(client, "direct_start", project_id=pid, rounds=3, wish="juntas marcadas")
    done = call(client, "job_status", job_id=job["id"])
    assert done["state"] == "done", done
    assert done["result"]["director"] == {"rounds": 2, "verdict": "ok", "notes": "Reads well now."}
    assert len(fake.calls) == 3 and "juntas marcadas" in fake.calls[0][0] and fake.calls[1][1] >= 2
    p = call(client, "project_get", project_id=pid)
    brick, grass = p["materials"]["brick"], p["materials"]["grass"]
    assert brick["depth_mm"] == 2.0                           # clamped: the model asked for 5
    assert brick["recipe"] == "relief"                        # it asked for normal, but there is no normal map
    assert grass["enrich"] == {"pattern": "rock", "size_mm": 3.0, "depth_mm": 0.2} and grass["what"] == "lawn"
    assert [s["step"] for s in p["director"]["log"]] == ["materiales", "prueba 1", "prueba 2"]
    assert p["results"]["sculpt"]["enriched_materials"] == 1
    # by hand: an enrichment set and removed
    call(client, "material_set", project_id=pid, materials={"brick": {"enrich": {"pattern": "cracks", "size_mm": 2, "depth_mm": 0.3}}})
    assert call(client, "project_get", project_id=pid)["materials"]["brick"]["enrich"]["pattern"] == "cracks"
    call(client, "material_set", project_id=pid, materials={"brick": {"no_enrich": True}})
    assert call(client, "project_get", project_id=pid)["materials"]["brick"]["enrich"] is None


def test_director_gets_requested_closeups_and_compares_trials(client):
    import io

    from PIL import Image

    class ReviewModel(FakeModel):
        def ask(self, system, user, images, max_tokens=6000, timeout=None):
            self.calls.append((user, [Image.open(io.BytesIO(img)).width for img in images]))
            return [
                {},
                {"closeups": ["brick", {"center": [0.5, 0.5, 0.5], "radius": 0.15}, {"center": [1, 0, 9]}]},
                {"verdict": "redo", "materials": {"brick": {"depth_mm": 1.1}}},
                {"verdict": "ok", "notes": "La segunda prueba tiene juntas más claras."},
            ][len(self.calls) - 1]

    entry = call(client, "library_scan")["entries"][0]
    project = call(client, "project_create", source=entry["path"], inner=entry["inner"])
    model = ReviewModel()
    client.svc.llm = model
    result = call(client, "direct_start", project_id=project["id"], rounds=2)
    assert result["state"] == "done" and result["result"]["director"]["rounds"] == 2
    assert "requested close-ups" in model.calls[2][0]
    assert len(model.calls[2][1]) == len(model.calls[1][1]) + 1
    assert "Compare the previous and current trials" in model.calls[3][0]
    assert model.calls[3][1][0] > model.calls[1][1][0]
    saved = call(client, "project_get", project_id=project["id"])["director"]["log"]
    assert [spot["label"] for spot in saved[1]["closeups"]] == ["brick", "requested region"]
    assert saved[2]["notes"] == "La segunda prueba tiene juntas más claras."


def test_answers_with_thinking_or_fences_are_read():
    from phidias_hoard.llm import extract_json

    assert extract_json('<think>hmm {"a": 0}</think>\nSure:\n```json\n{"verdict": "ok"}\n```') == {"verdict": "ok"}
    assert extract_json('text {"a": {"b": 1}} trailing') == {"a": {"b": 1}}


def test_remodel_rebuilds_the_pieces_in_quads(client, tmp_path):
    from phidias_hoard.engine import finish
    from phidias_hoard.remodel import build

    if not (finish.find_blender("") or build.has_bpy()):
        pytest.skip("needs Blender")
    # a little pagoda: plinth, body, roof
    obj, base = [], 1

    def ring_box(levels):
        nonlocal base
        lines, rings = [], []
        for z, s in levels:
            rings.append(base + len(rings) * 4)
            lines += [f"v {-s} {z} {s}", f"v {s} {z} {s}", f"v {s} {z} {-s}", f"v {-s} {z} {-s}"]
        for a, b in zip(rings, rings[1:]):
            for i in range(4):
                j = (i + 1) % 4
                lines += [f"f {a + i} {a + j} {b + j}", f"f {a + i} {b + j} {b + i}"]
        base += len(rings) * 4
        return lines

    obj += ring_box([(0, 10), (1, 9)]) + ring_box([(1, 6), (7, 6)]) + ring_box([(7, 11), (8, 11), (12, 5)])
    (tmp_path / "lib" / "pagoda.obj").write_text("\n".join(obj) + "\n")
    p = call(client, "project_create", source=str(tmp_path / "lib" / "pagoda.obj"))
    pid = p["id"]
    plan = call(client, "remodel_plan", project_id=pid)
    assert [t["kind"] for t in plan["types"]] == ["block", "body", "roof"]
    roof = plan["types"][2]["type"]
    plan = call(client, "remodel_set", project_id=pid, types={str(roof): {"params": {"tiles": 8, "rows": 4}}, str(plan["types"][1]["type"]): {"params": {"bays_x": 2, "zones": ["lattice"], "door_bay": 0}}})
    assert plan["types"][2]["params"]["tiles"] == 8 and plan["types"][2]["chosen"]
    job = call(client, "remodel_start", project_id=pid)
    done = call(client, "job_status", job_id=job["id"])
    assert done["state"] == "done", done
    r = done["result"]
    assert r["quads"] > 400 and r["ngons"] == 0 and r["tris"] <= 4 * 8 + 4 and r["kinds"] == {"block": 1, "body": 1, "roof": 1}
    assert client.get(f"/api/projects/{pid}/mesh/remodel.bin").status_code == 200
    assert client.get(f"/api/projects/{pid}/mesh/remodel_edges.bin").status_code == 200
    assert len(client.get(f"/api/projects/{pid}/download/remodel.blend").content) > 2000
    look = client.get(f"/api/projects/{pid}/look.png", params={"result": "remodel", "size": 300})
    assert look.status_code == 200
    # the model decides the pieces, looks at the build and corrects it; what a piece cannot be is refused
    class PieceModel:
        calls = 0

        def status(self):
            return {"available": True, "model": "fake"}

        def ask(self, system, user, images, max_tokens=6000, timeout=None):
            PieceModel.calls += 1
            assert images and "allowed:" in user
            if PieceModel.calls == 1:
                return {"scene": "una pagoda", "types": {str(roof): {"what": "tejado", "kind": "roof", "params": {"tiles": 500, "corner_lift": 0.6}},
                                                           "type 1": {"kind": "spaceship"}, "99": {"kind": "block"}}}
            if PieceModel.calls == 2:
                return {"verdict": "redo", "notes": "Faltan celosías.", "types": {str(plan["types"][1]["type"]): {"params": {"zones": ["lattice"], "bars": 4}}}}
            return {"verdict": "ok", "notes": "Bien.", "types": {}}

    client.svc.llm = PieceModel()
    job = call(client, "remodel_start", project_id=pid, direct=True, rounds=3)
    done = call(client, "job_status", job_id=job["id"])
    assert done["state"] == "done", done
    assert done["result"]["director"] == {"rounds": 3, "verdict": "ok", "notes": "Bien."}
    plan2 = call(client, "remodel_plan", project_id=pid)
    assert plan2["types"][2]["params"]["tiles"] == 60 and plan2["types"][2]["params"]["corner_lift"] == 0.6   # clamped
    assert plan2["types"][0]["kind"] == "block"               # a builder that does not exist is refused: it stayed what it was
    assert plan2["types"][1]["params"]["bars"] == 4
    assert [s["step"] for s in call(client, "project_get", project_id=pid)["remodel_director"]["log"]] == ["piezas", "construcción 1", "construcción 2"]
    r = call(client, "remodel_set", project_id=pid, types={str(roof): {"params": {"tiles": 8}}})
    out = call(client, "result_export", project_id=pid, folder=str(tmp_path / "out"))
    assert out["result"] == "remodel" and out["paths"][0].endswith("remodelado.blend") and (tmp_path / "out").is_dir()


def _library(tmp_path):
    lib = tmp_path / "faustus" / "skills" / "library"
    for slug, tags, body in (("game-scenery-remodel", "[3d, blender]", "Step one."), ("blender-asset-production", "[blender]", "Model it."),
                             ("fastapi-patterns", "[python, api]", "Routers."), ("mesh-lods", "[3d, mesh]", "Levels of detail.")):
        (lib / slug / "references").mkdir(parents=True)
        (lib / slug / "SKILL.md").write_text(f"---\nname: {slug}\ndescription: About {slug}. Use when needed.\nversion: 1.0.0\n"
                                             f"category: engineering\ntags: {tags}\nstatus: published\n---\n\n## Procedure\n\n{body}\n", encoding="utf-8")
        (lib / slug / "references" / "example.md").write_text("An example.", encoding="utf-8")
    return lib


def test_agents_get_the_skills_the_app_asks_the_library_for(client, tmp_path):
    from phidias_hoard.api import agent as agent_api
    from phidias_hoard.hoard_link import skills as family_skills

    lib = _library(tmp_path)
    shelf = agent_api.SHELF
    old = (shelf.library, shelf.wants, shelf._checked)
    shelf.library, shelf._checked = str(lib), 0.0
    shelf.wants = {"slugs": ["game-scenery-remodel", "blender-asset-production", "not-there"], "tags": ["3d", "mesh"], "limit": 8}
    try:
        c, svc = client, client.svc
        assert c.post("/api/agent/skills/refresh").json()["skills"] == 3
        listing = c.get("/api/agent/tools").json()
        names = [t["name"] for t in listing["tools"]]
        assert {"skills_list", "skill_read", "skills_refresh", "skills_library", "skills_assign"} <= set(names) and "remodel_start" in names
        slugs = [s["slug"] for s in listing["skills"]]
        assert slugs == ["game-scenery-remodel", "blender-asset-production", "mesh-lods"]      # named first, then by shared tags
        assert "game-scenery-remodel: About game-scenery-remodel" in listing["instructions"]
        auth = {"Authorization": "Bearer " + svc.token}
        read = c.post("/api/agent/call", json={"name": "skill_read", "arguments": {"slug": "game-scenery-remodel"}}, headers=auth).json()
        assert "Step one." in read["text"] and read["files"] == ["references/example.md"]
        ref = c.post("/api/agent/call", json={"name": "skill_read", "arguments": {"slug": "mesh-lods", "file": "references/example.md"}}, headers=auth).json()
        assert ref["text"] == "An example."
        assert c.post("/api/agent/call", json={"name": "skill_read", "arguments": {"slug": "fastapi-patterns"}}, headers=auth).status_code == 404
        # the library improves a skill and drops another: the copy follows
        (lib / "mesh-lods" / "SKILL.md").write_text((lib / "mesh-lods" / "SKILL.md").read_text(encoding="utf-8").replace("Levels of detail.", "Better."), encoding="utf-8")
        (lib / "blender-asset-production" / "SKILL.md").unlink()
        again = c.post("/api/agent/call", json={"name": "skills_refresh", "arguments": {}}, headers=auth).json()
        assert again["updated"] == ["mesh-lods"] and again["removed"] == ["blender-asset-production"]
        assert "Better." in c.get("/api/agent/skills/read/mesh-lods").json()["text"]
        # the person (or an agent) adds one the manifest does not ask for and takes one away
        found = c.post("/api/agent/call", json={"name": "skills_library", "arguments": {"query": "python api"}}, headers=auth).json()
        assert [s["slug"] for s in found["skills"]] == ["fastapi-patterns"] and found["skills"][0]["on"] is False
        added = c.post("/api/agent/call", json={"name": "skills_assign", "arguments": {"slug": "fastapi-patterns"}}, headers=auth).json()
        assert "fastapi-patterns" in [s["slug"] for s in added["shelf"]]
        off = c.post("/api/agent/skills/assign", json={"slug": "mesh-lods", "on": False}).json()
        assert [s["slug"] for s in off["shelf"]] == ["game-scenery-remodel", "fastapi-patterns"]
        assert c.post("/api/agent/skills/assign", json={"slug": "nope"}).status_code == 404
        page = c.get("/api/agent/skills/page")
        assert page.status_code == 200 and "Biblioteca" in page.text and '"/api/agent/skills"' in page.text
        made = c.post("/api/agent/skills/create", json={"slug": "Check Mesh", "description": "Checks a mesh before printing it. Use when a model is about to be sliced.",
                                                         "tags": "3d, mesh", "when": "Before printing.", "procedure": "1. Look.", "pitfalls": "- None.", "verification": "- Seen.",
                                                         "only_this_app": True})
        assert made.status_code == 200 and made.json()["slug"] == "check-mesh" and (lib / "check-mesh" / "SKILL.md").read_text(encoding="utf-8").count("## ") == 4
        assert "apps: [phidias]" in (lib / "check-mesh" / "SKILL.md").read_text(encoding="utf-8")
        assert c.post("/api/agent/skills/create", json={"slug": "x", "description": "too short"}).status_code == 400
        state = c.get("/api/agent/skills").json()
        assert [s["slug"] for s in state["shelf"]] == ["game-scenery-remodel", "fastapi-patterns", "check-mesh"] and state["choices"]["remove"] == ["mesh-lods"]
        # with the library gone the agents still have the copy
        shelf.library, shelf._checked = str(tmp_path / "nowhere"), 0.0
        import phidias_hoard.hoard_link.fam_mail as fam_mail
        real, fam_mail.faustus_dir = fam_mail.faustus_dir, lambda *a, **k: None
        try:
            assert [s["slug"] for s in c.get("/api/agent/skills").json()["shelf"]] == ["game-scenery-remodel", "fastapi-patterns", "check-mesh"]
        finally:
            fam_mail.faustus_dir = real
    finally:
        shelf.library, shelf.wants, shelf._checked = old
    assert family_skills.parse("no front matter")[0] == {}


def test_zip_import_rejects_excessive_expanded_size_and_removes_project(client, tmp_path, monkeypatch):
    folder = tmp_path / "lib" / "Torre"
    pack = tmp_path / "large.zip"
    members = [(name, (folder / name).read_bytes()) for name in ("wall.obj", "wall.mtl", "brick.png")]
    with zipfile.ZipFile(pack, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in members:
            archive.writestr(f"Scene/{name}", content)
        archive.writestr("Unrelated/unused.png", b" " * 2048)
    expanded_bytes = sum(len(content) for _, content in members)
    monkeypatch.setattr(meshio, "MAX_EXTRACTED_ZIP_BYTES", expanded_bytes - 1, raising=False)

    response = client.post("/api/ui/call", json={"name": "project_create", "arguments": {"source": str(pack)}})

    assert response.status_code == 413, response.text
    assert response.json()["code"] == "too_big"
    assert call(client, "project_list")["projects"] == []
    assert list(client.svc.config.projects_dir.iterdir()) == []

    monkeypatch.setattr(meshio, "MAX_EXTRACTED_ZIP_BYTES", expanded_bytes)
    result = call(client, "project_create", source=str(pack))
    assert result["source"]["inner"] == "Scene/wall.obj"
