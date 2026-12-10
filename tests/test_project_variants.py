from base64 import b64decode
from hashlib import sha256

from phidias_hoard import mesh_exchange

from .test_app import call, client


def test_variant_forks_settings_and_recipes_from_the_imported_model(client, tmp_path):
    source = tmp_path / "lib" / "pack.zip"
    original = call(client, "project_create", source=str(source))
    pid = original["id"]
    material = next(iter(original["materials"]))
    call(client, "project_set", project_id=pid, size_mm=96)
    call(client, "material_set", project_id=pid, materials={material: {"recipe": "flat"}})
    piece = call(client, "remodel_plan", project_id=pid)["types"][0]
    call(client, "remodel_set", project_id=pid, types={str(piece["type"]): {"kind": "keep"}})
    source.unlink()
    svc = client.svc
    before = svc.store.update(pid, results={"sculpt": {"face_count": 480}})
    (svc.store.dir(pid) / "sculpt.stl").write_bytes(b"synthetic result")

    response = client.post("/api/ui/call", json={"name": "project_variant", "arguments": {
        "project_id": pid, "name": "Low relief",
    }})
    assert response.status_code == 200
    variant = response.json()

    assert variant["id"] != pid
    assert variant["name"] == "Low relief"
    assert variant["variant_of"] == pid
    assert variant["settings"] == before["settings"]
    assert variant["materials"] == before["materials"]
    assert variant["remodel"] == {"types": before["remodel"]["types"]}
    assert variant["results"] == {}
    assert not (svc.store.dir(variant["id"]) / "sculpt.stl").exists()
    assert client.get(f"/api/projects/{variant['id']}/mesh/before.bin").status_code == 200
    assert len(svc.scene(variant["id"]).F) > 0
    svc.update_project(variant["id"], settings={"size_mm": 160})
    assert svc.store.get(pid) == before


def test_compare_measures_both_meshes_at_their_project_scale(client, tmp_path):
    source = tmp_path / "lib" / "Torre" / "wall.obj"
    original = call(client, "project_create", source=str(source))
    variant = call(client, "project_variant", project_id=original["id"])
    call(client, "project_set", project_id=variant["id"], size_mm=160)
    call(client, "material_set", project_id=variant["id"], materials={"*": {"recipe": "drop"}})
    pid, other = variant["id"], original["id"]

    compared = call(client, "project_compare", project_id=pid, other_id=other)

    assert max(compared["left"]["dimensions_mm"]) == 160
    assert max(compared["right"]["dimensions_mm"]) == 80
    assert max(compared["delta_mm"]) == 80
    assert compared["material_changes"]
    response = client.get(f"/api/projects/{pid}/compare.png", params={"other_id": other})
    assert response.status_code == 200 and response.content.startswith(b"\x89PNG")


def test_mesh_inspection_reports_an_open_original(client, tmp_path):
    original = call(client, "project_create", source=str(tmp_path / "lib" / "Torre" / "wall.obj"))

    report = call(client, "mesh_inspect", project_id=original["id"], result="before")

    assert max(report["dimensions_mm"]) == 80
    assert report["triangles"] == 6 and report["vertices"] == 12
    assert report["boundary_edges"] == 12 and report["nonmanifold_edges"] == 0


def test_family_scan_preserves_dimensions_and_receipt(client, monkeypatch):
    source = b"v 0 0 0\nv 2 0 0\nv 0 3 0\nv 0 0 4\nf 1 3 2\nf 1 2 4\nf 2 3 4\nf 3 1 4\n"
    ref = {"uri": "hoard://atlas/file/scan", "revision": "1"}
    calls = []

    def download(uri, revision, folder):
        calls.append((uri, revision))
        path = folder / "model.obj"
        path.write_bytes(source)
        return path, {"filename": "Scan.obj", "ref": ref}

    monkeypatch.setattr(mesh_exchange, "_download", download)
    request = {"v": 1, "request_id": "scan-1", "flow_id": "comparison",
               "origin": ref, "scope": {"sphere": "personal"},
               "project": {"uri": "hoard://atlas/project/demo", "revision": "1"},
               "payload": {"mesh": {"file": ref, "mime": "model/obj", "sha256": sha256(source).hexdigest(),
                                    "size_bytes": len(source)}, "unit": "cm", "up": "+Z", "handedness": "right"}}

    delivery = call(client, "remodel_mesh", **request)
    pid = delivery["result"]["uri"].rsplit("/", 1)[-1]
    client.svc._scenes.clear()
    assert call(client, "mesh_inspect", project_id=pid)["dimensions_mm"] == [20, 30, 40]
    assert delivery["details"]["dimensions_mm"] == [20, 30, 40]
    assert call(client, "remodel_mesh", **request) == delivery
    assert call(client, "family_delivery_get", request_id="scan-1") == delivery
    assert calls == [(ref["uri"], "1")]


def test_result_send_creates_an_openable_file_and_keeps_the_receipt(client, tmp_path, monkeypatch):
    source = tmp_path / "lib" / "Torre" / "wall.obj"
    project = call(client, "project_create", source=str(source))
    pid = project["id"]
    data = b"synthetic mesh" * 50_000
    (client.svc.store.dir(pid) / "sculpt.stl").write_bytes(data)
    client.svc.store.update(pid, results={"sculpt": {"triangles_total": 3}})
    sent = bytearray()
    keys = set()

    def upload(app, tool, args, **kwargs):
        assert (app, tool, args["project_id"]) == ("atlas", "atlas_file_upload", "demo")
        keys.add(args["upload_id"])
        if args["offset"] == len(sent):
            sent.extend(b64decode(args["data"]))
        response = {"written": len(sent)}
        if len(sent) == args["size"]:
            response["file"] = {"uri": "hoard://atlas/file/mesh", "revision": "1"}
        return {"ok": True, "data": response}

    monkeypatch.setattr(mesh_exchange, "call_tool", upload)
    args = {"project_id": pid, "result": "sculpt", "destination": "hoard://atlas/project/demo"}
    receipt = call(client, "result_send", **args)
    assert receipt["uri"] == "hoard://atlas/file/mesh"
    assert call(client, "result_send", **args) == receipt
    assert len(keys) == 1 and sent == data
    saved = call(client, "project_get", project_id=pid)["family_exports"]
    assert saved["sculpt"][args["destination"]] == receipt
