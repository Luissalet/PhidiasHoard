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
