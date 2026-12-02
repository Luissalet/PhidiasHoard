from phidias_hoard.errors import PhidiasError
from .test_app import call, client


def test_failed_project_save_does_not_replace_original_view(client, tmp_path, monkeypatch):
    project = call(client, "project_create", source=str(tmp_path / "lib" / "Torre" / "wall.obj"))
    pid = project["id"]
    url = f"/api/projects/{pid}/mesh/before.bin"
    view = client.get(url)
    assert view.status_code == 200

    def fail_save(project):
        raise PhidiasError("failed", "Could not write the project")

    with monkeypatch.context() as patch:
        patch.setattr(client.svc.store, "save", fail_save)
        response = client.post("/api/ui/call", json={"name": "project_set", "arguments": {"project_id": pid, "size_mm": 160}})

    assert response.status_code == 500, response.text
    assert call(client, "project_get", project_id=pid)["settings"]["size_mm"] == 80
    assert client.get(url).content == view.content
    assert call(client, "project_set", project_id=pid, size_mm=160)["settings"]["size_mm"] == 160
    assert client.get(url).content != view.content
