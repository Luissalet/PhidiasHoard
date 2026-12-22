"""From a scan to a printable piece, measured against an object whose exact surface is known."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient

from phidias_hoard.config import Config
from phidias_hoard.main import create_app
from phidias_hoard.scan import files, geom, patch, reduce

from . import scan_lab as lab


def ply(P, F, C) -> bytes:
    v = np.zeros(len(P), [("p", "<f4", 3), ("c", "u1", 3)])
    v["p"], v["c"] = P, C
    f = np.zeros(len(F), [("n", "u1"), ("v", "<i4", 3)])
    f["n"], f["v"] = 3, F
    head = (f"ply\nformat binary_little_endian 1.0\nelement vertex {len(P)}\nproperty float x\nproperty float y\nproperty float z\n"
            f"property uchar red\nproperty uchar green\nproperty uchar blue\nelement face {len(F)}\nproperty list uchar int vertex_indices\nend_header\n")
    return head.encode() + v.tobytes() + f.tobytes()


@pytest.fixture(scope="module")
def studio(tmp_path_factory):
    folder = tmp_path_factory.mktemp("scan")
    app = create_app(Config(data_dir=folder / "data", background=False))
    with TestClient(app, base_url="http://127.0.0.1:5251") as client:
        P, F, C, back = lab.quick("dog")
        scan = client.post("/api/scans", files=[("files", ("dog.ply", ply(P, F, C)))]).json()
        assert scan["state"] == "ready", scan
        yield client, app.state.services, scan, back


def in_place(services, sid, stage, back):
    """A stage of the chain where the exact object is, in millimetres."""
    first = services.scans.stages(sid)[1][0]
    T = back @ np.linalg.inv(first.ctx["file"]) @ np.linalg.inv(stage.ctx["move"])
    return stage.P @ T[:3, :3].T + T[:3, 3]


def test_every_step_leaves_the_piece_closer_to_the_object(studio):
    _, services, scan, back = studio
    stages = services.scans.stages(scan["id"])[1]
    judge = lab.Judge("dog", 1.2, 20_000)
    seen = {s.key: judge.of(in_place(services, scan["id"], s, back), s.F) for s in stages}
    assert seen["scan"]["mean"] > 10                        # the table and the clutter
    assert seen["loose"]["mean"] < 0.25                     # nothing but the object is left
    assert seen["smooth"]["mean"] < seen["loose"]["mean"]
    end = seen["lighten"]
    assert end["mean"] < 0.2 and end["missing_mean"] < 0.2 and end["covered"] > 0.98
    assert end["missing_mean"] < seen["loose"]["missing_mean"]
    assert seen["lighten"]["mean"] < seen["solid"]["mean"] + 0.03


def test_the_piece_is_closed_stands_flat_and_keeps_its_size(studio):
    client, services, scan, _ = studio
    result = scan["result"]
    P, F, C = services.scans.piece(scan["id"])
    exact, faces = lab.truth("dog", 1.2)
    assert result["closed"] and geom.check(P, F)["closed"] and result["pieces"] == 1
    assert abs(P[:, 2].min()) < 1e-3 and (P[F].max(1)[:, 2] < 1e-3).any()
    assert abs(np.ptp(P[:, 2]) - np.ptp(exact[:, 2])) < 0.8
    assert abs(result["volume_cm3"] * 1000 / geom.volume(exact, faces) - 1) < 0.03
    assert C is not None and len(C) == len(P)
    for kind in ("3mf", "stl", "glb", "ply"):
        assert client.get(f"/api/scans/{scan['id']}/download/{kind}").status_code == 200
    raw = files.read(services.scans.export(scan["id"], "glb"))
    assert raw.unit == "m" and np.allclose(np.sort(np.ptp(raw.P, axis=0) * 1000), np.sort(np.ptp(P, axis=0)), atol=0.01)


def test_one_measure_fixes_the_scale_everywhere(studio):
    client, services, scan, _ = studio
    sid, size = scan["id"], np.array(scan["result"]["size_mm"])
    client.patch(f"/api/scans/{sid}", json={"steps": {"smooth": {"limit": 0.4}}})
    half = client.post(f"/api/scans/{sid}/measure", json={"points": [[0, 0, 0], [0, 0, 10]], "real_mm": 5}).json()
    assert half["scale"]["how"] == "measure" and np.allclose(half["result"]["size_mm"], size / 2, rtol=0.02)
    assert half["steps"]["smooth"]["limit"] == pytest.approx(0.2)              # the same place on the object
    piece = np.ptp(services.scans.piece(sid)[0], axis=0)
    project = client.post(f"/api/scans/{sid}/sculpt").json()
    record = services.store.get(project["id"])
    assert np.allclose(record["source"]["extents"], piece, atol=0.01) and record["settings"]["size_mm"] == pytest.approx(piece.max(), abs=0.01)
    assert record["source"]["scan_handoff"]["file"] == {"uri": f"hoard://phidias/scan/{sid}", "revision": half["result"]["revision"]}
    full = client.post(f"/api/scans/{sid}/measure", json={"factor": 1}).json()
    assert np.allclose(full["result"]["size_mm"], size, rtol=0.02) and full["result"]["revision"] != half["result"]["revision"]


def test_a_step_can_be_switched_off_and_comes_back_the_same(studio):
    client, _, scan, _ = studio
    sid = scan["id"]
    client.patch(f"/api/scans/{sid}", json={"steps": {"smooth": {"limit": None}}})
    before = client.get(f"/api/scans/{sid}").json()["result"]["revision"]
    off = client.patch(f"/api/scans/{sid}", json={"steps": {"lighten": {"on": False}}}).json()
    assert off["result"]["triangles"] > scan["result"]["triangles"] and "lighten" not in [r["key"] for r in off["reports"]]
    assert client.get(f"/api/scans/{sid}/change/lighten.bin").status_code == 404
    on = client.patch(f"/api/scans/{sid}", json={"steps": {"lighten": {"on": True}}}).json()
    assert on["result"]["revision"] == before
    renamed = client.patch(f"/api/scans/{sid}", json={"name": "Perro"}).json()
    assert renamed["name"] == "Perro" and renamed["result"]["revision"] == before
    assert client.patch(f"/api/scans/{sid}", json={"steps": {"polish": {"on": True}}}).status_code == 400
    for kind, step in (("mesh", "piece"), ("before", "piece"), ("before", "holes"), ("change", "smooth")):
        assert client.get(f"/api/scans/{sid}/{kind}/{step}.bin").status_code == 200


def test_reads_what_scanners_write(tmp_path):
    text = "ply\nformat ascii 1.0\nelement vertex 4\nproperty float x\nproperty float y\nproperty float z\nelement face 1\nproperty list uchar int vertex_indices\nend_header\n"
    (tmp_path / "a.ply").write_text(text + "0 0 0\n1 0 0\n1 1 0\n0 1 0\n4 0 1 2 3\n")
    assert files.read(tmp_path / "a.ply").F.tolist() == [[0, 1, 2], [0, 2, 3]]
    (tmp_path / "b.obj").write_text("v 0 0 0 1 0 0\nv 1 0 0 0 1 0\nv 0 1 0 0 0 1\nf 1 2 3\n")
    assert files.read(tmp_path / "b.obj").C.tolist() == [[255, 0, 0], [0, 255, 0], [0, 0, 255]]
    (tmp_path / "c.xyz").write_text("0 0 0 10 20 30\n1 2 3 40 50 60\n")
    assert files.read(tmp_path / "c.xyz").F is None and files.read(tmp_path / "c.xyz").C[1].tolist() == [40, 50, 60]
    with pytest.raises(ValueError):
        files.read(tmp_path / "d.doc")


def test_kernels():
    P, F = lab.truth("bracket", 2.0)
    small, light = reduce.reduce(P, F, error=0.05)
    assert geom.check(small, light)["closed"] and len(light) < 0.1 * len(F)
    d = geom.Closest(small, light).query(geom.sample(P, F, 8000)[0])[0]
    assert np.quantile(d, 0.99) < 0.08
    c = P[F].mean(1)
    Q, G, _ = geom.compact(P, F[np.linalg.norm(c - [30, 14, 12], axis=1) > 6])      # a hole on a flat top closes flat
    X, H, new, report = patch.close_loops(Q, G, geom.boundary_loops(G, len(Q)))
    assert geom.check(X, H)["closed"] and len(report) == 1 and np.abs(X[H[new]][..., 2] - 12).max() < 0.7
    soup = P[F].reshape(-1, 3)
    order = np.random.default_rng(0).random(len(F)) < 0.3
    faces = np.arange(len(soup)).reshape(-1, 3)
    faces[order] = faces[order][:, ::-1]
    assert geom.check(*geom.tidy(soup, faces))["closed"]


def test_the_family_sees_the_piece(studio):
    client, services, scan, _ = studio
    head = {"Authorization": f"Bearer {services.token}"}
    now = client.get(f"/api/scans/{scan['id']}").json()
    rows = client.get("/api/family/things", params={"kind": "scan"}, headers=head).json()["things"]
    assert [(r["uri"], r["revision"]) for r in rows] == [(scan["uri"], now["result"]["revision"])]
    preview = client.get("/api/family/things/preview", params={"uri": scan["uri"]}, headers=head).json()
    assert preview["blocks"][0]["as"] == "mesh" and preview["blocks"][0]["size_mm"] == pytest.approx(now["result"]["size_mm"], abs=0.02)
    for kind in ("mesh/glb", "mesh/3mf", "mesh/stl", "mesh/ply", "image/png"):
        answer = client.get("/api/family/material", params={"uri": scan["uri"], "type": kind}, headers=head).json()
        assert answer["ok"] and answer["type"] == kind and answer["bytes"] > 1000
