from concurrent.futures import ThreadPoolExecutor
import threading

import pytest

from .test_app import call, client


@pytest.mark.parametrize("route", ["health", "status", "project"])
def test_job_reads_tolerate_concurrent_registration(client, tmp_path, monkeypatch, route):
    project = call(client, "project_create", source=str(tmp_path / "lib" / "Torre" / "wall.obj"))
    service = client.svc
    monkeypatch.setattr(service.llm, "status", lambda: {"available": False})
    reading = threading.Event()
    release = threading.Event()

    class PausingJob(dict):
        def __getitem__(self, key):
            if key == "state" and not reading.is_set():
                reading.set()
                if not release.wait(5):
                    raise RuntimeError("The test did not release the reader")
            return super().__getitem__(key)

    completed = {"project_id": project["id"], "state": "done"}
    service.jobs["before"] = completed
    service.jobs["original"] = PausingJob(completed)
    service.jobs["after"] = completed

    def get():
        if route == "project":
            return call(client, "project_get", project_id=project["id"])
        response = client.get(f"/api/{route}")
        assert response.status_code == 200, response.text
        return response.json()

    with ThreadPoolExecutor(max_workers=1) as pool:
        request = pool.submit(get)
        try:
            assert reading.wait(5), "The endpoint did not read the active job list"
            if service._lock.acquire(blocking=False):
                try:
                    service.jobs["other"] = {"project_id": project["id"], "state": "done"}
                finally:
                    service._lock.release()
        finally:
            release.set()
        result = request.result(timeout=5)

    if route == "health":
        assert result["jobs_running"] == 0
        assert "health_error" not in result
    elif route == "status":
        assert result["jobs"] == []
    else:
        assert result["job"] is None
