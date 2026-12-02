import errno

from phidias_hoard import store

from .test_app import call, client


def test_project_delete_reports_filesystem_failure_and_can_be_retried(client, tmp_path, monkeypatch):
    project = call(client, "project_create", source=str(tmp_path / "lib" / "Torre" / "wall.obj"))
    pid = project["id"]
    requests = {"name": "project_delete", "arguments": {"project_id": pid}}
    real_rmtree = store.shutil.rmtree

    def locked_folder(path, ignore_errors=False, **kwargs):
        if path != client.svc.store.dir(pid):
            return real_rmtree(path, ignore_errors=ignore_errors, **kwargs)
        if not ignore_errors:
            raise OSError(errno.EACCES, "project folder in use")

    with monkeypatch.context() as patch:
        patch.setattr(store.shutil, "rmtree", locked_folder)
        response = client.post("/api/ui/call", json=requests)

    assert response.status_code == 500, response.text
    assert response.json()["code"] == "failed"
    assert call(client, "project_get", project_id=pid)["id"] == pid
    assert call(client, "project_delete", project_id=pid)["deleted"] == pid
    assert call(client, "project_list")["projects"] == []
