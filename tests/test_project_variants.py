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

    variant = call(client, "project_variant", project_id=pid, name="Low relief")

    assert variant["id"] != pid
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
