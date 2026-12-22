"""Zones and the trial relief: any printable part takes detail where it is told, its other faces do not move, and what an
agent proposes is seen in millimetres and grams before it is kept."""
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from phidias_hoard.config import Config
from phidias_hoard.engine import export, meshio, sculpt
from phidias_hoard.main import create_app
from phidias_hoard.services import Services

CUBE_P = np.array([[x, y, z] for z in (0, 40) for y in (0, 30) for x in (0, 60)], float)
CUBE_F = np.array([[0, 2, 1], [1, 2, 3], [4, 5, 6], [5, 7, 6], [0, 1, 4], [1, 5, 4], [2, 6, 3], [3, 6, 7], [0, 4, 2], [2, 4, 6], [1, 3, 5], [3, 7, 5]], np.int32)


@pytest.fixture
def client(tmp_path):
    export.write_stl(tmp_path / "taco.stl", CUBE_P, CUBE_F, "taco")
    svc = Services(Config(data_dir=tmp_path / "data", background=False))
    svc.settings.update({"min_edge_mm": 0.8, "max_faces": 200_000})
    with TestClient(create_app(services=svc), base_url="http://127.0.0.1") as c:
        c.svc, c.part = svc, tmp_path / "taco.stl"
        c.headers["Authorization"] = "Bearer " + svc.token
        yield c


def call(c, tool, _status=200, _headers=None, **arguments):
    r = c.post("/api/agent/call", json={"name": tool, "arguments": arguments}, headers=_headers)
    assert r.status_code == _status, r.text
    return r.json().get("result", r.json())


def test_a_printable_part_keeps_its_size_and_only_the_zone_moves(client):
    project = call(client, "project_create", source=str(client.part))
    pid = project["id"]
    assert project["settings"]["size_mm"] == 60 and project["settings"]["ground"] is False
    zone = call(client, "zone_set", project_id=pid, name="Frente", picks=[{"mode": "plane", "at": [30, 0, 20], "direction": [0, -1, 0]}],
                detail={"pattern": "bricks", "size_mm": 6, "depth_mm": 1, "way": "in", "fade_mm": 2})["zone"]
    assert zone["area_mm2"] == pytest.approx(60 * 40) and zone["triangles"] == 2
    seen = client.post(f"/api/projects/{pid}/relief", json={}).json()
    assert seen["out_mm"] == 0 and 0.6 < seen["in_mm"] <= 1.0 and seen["weight_change_g"] != 0
    assert seen["after"]["volume_mm3"] < seen["before"]["volume_mm3"] == pytest.approx(60 * 30 * 40, rel=1e-3)
    assert client.get(seen["mesh"]).status_code == 200
    call(client, "sculpt_start", project_id=pid)
    P, F = client.svc.mesh(pid, "sculpt")
    assert sculpt.open_edges(F, len(P)) == 0 and np.allclose(P.max(0) - P.min(0), [60, 30, 40], atol=1e-3)
    front = P[:, 1] < 1.5
    assert P[front, 1].max() > 0.5                                  # carved into the front
    others = P[~front]
    assert set(np.round(others[:, 1][(others[:, 0] > 1e-3) & (others[:, 0] < 59.99) & (others[:, 2] > 1e-3) & (others[:, 2] < 39.99)], 3)) <= {30.0}
    assert client.get(f"/api/projects/{pid}/print/sculpt.3mf").status_code == 200


def test_a_picture_goes_in_relief_the_right_way_round(client, tmp_path):
    drawing = Image.new("RGB", (200, 100), "white")
    ImageDraw.Draw(drawing).rectangle([0, 10, 60, 90], fill="black")          # only on the left
    drawing.save(tmp_path / "logo.png")
    pid = call(client, "project_create", source=str(client.part))["id"]
    call(client, "image_on_part", project_id=pid, path=str(tmp_path / "logo.png"), side="front", size_mm=40, depth_mm=1.2)
    call(client, "sculpt_start", project_id=pid)
    P, _ = client.svc.mesh(pid, "sculpt")
    raised = P[P[:, 1] < P[:, 1].min() + 0.2]
    assert 9 < raised[:, 0].min() < 12 and 20 < raised[:, 0].max() < 24        # seen from the front, left is x low
    assert P[:, 1].max() - P[:, 1].min() == pytest.approx(31.2, abs=0.05)


def test_an_agent_proposes_zones_and_the_person_keeps_some(client):
    pid = call(client, "project_create", source=str(client.part))["id"]
    apart = {"X-Hoard-Mode": "propose", "X-Agent-Session": "s1", "X-Agent": "faustus"}
    call(client, "zone_set", _headers=apart, project_id=pid, name="Lados", picks=[{"mode": "side", "side": "sides"}], detail={"pattern": "planks", "size_mm": 5, "depth_mm": 0.8, "way": "in"})
    out = call(client, "zone_set", _headers=apart, project_id=pid, name="Tapa", picks=[{"mode": "side", "side": "top"}], detail={"pattern": "rock", "size_mm": 5, "depth_mm": 0.8, "way": "in"})
    call(client, "project_set", _headers=apart, project_id=pid, min_edge_mm=0.5)
    assert not client.svc.store.get(pid).get("zones") and client.svc.store.get(pid)["settings"]["min_edge_mm"] == 0.8
    proposal = client.get(f"/api/family/proposals/{out['proposal']['id']}").json()
    assert [c["label"] for c in proposal["changes"]] == ["Zona «Lados»", "Zona «Tapa»", "Detalle más fino"], json.dumps(proposal["changes"], ensure_ascii=False)[:900]
    whole = client.post(f"/api/projects/{pid}/relief", json={}).json()
    sides, top, edge = (c["id"] for c in proposal["changes"])
    one = client.post(f"/api/projects/{pid}/relief", json={"only": [top]}).json()
    assert whole["comparing"] and whole["pending"] == 3 and one["shown"] == [top] and one["area_mm2"] < whole["area_mm2"]
    client.post(f"/api/family/proposals/{proposal['id']}/decide", json={"keep": [top], "discard": [sides, edge]})
    assert [z["name"] for z in client.svc.store.get(pid)["zones"]] == ["Tapa"]
    client.post(f"/api/family/proposals/{proposal['id']}/undo", json={"changes": [top]})
    assert client.svc.store.get(pid)["zones"] == []


def test_smooth_zones_protect_what_the_material_would_carve(client):
    pid = call(client, "project_create", source=str(client.part))["id"]
    call(client, "material_set", project_id=pid, materials={"Pieza": {"enrich": {"pattern": "rock", "size_mm": 5, "depth_mm": 1}}})
    call(client, "zone_set", project_id=pid, name="Asiento", picks=[{"mode": "side", "side": "bottom"}], smooth=True)
    call(client, "zone_set", _status=404, project_id=pid, zone="nada", smooth=True)
    call(client, "zone_set", _status=400, project_id=pid, picks=[{"mode": "plane"}])
    call(client, "sculpt_start", project_id=pid)
    P, F = client.svc.mesh(pid, "sculpt")
    inner = P[(P[:, 0] > 4) & (P[:, 0] < P[:, 0].max() - 4) & (P[:, 1] > 4) & (P[:, 1] < P[:, 1].max() - 4) & (P[:, 2] < 5)]
    assert not len(inner) or np.ptp(inner[:, 2]) < 1e-3          # flat: not even split


def test_the_family_sees_projects_and_gets_them_in_its_formats(client):
    made = call(client, "part_detail", path=str(client.part), pattern="bark", side="sides", size_mm=5, depth_mm=0.5)
    uri = made["uri"]
    rows = client.get("/api/family/things").json()["things"]
    assert rows[0]["uri"] == uri and "Esculpido" in rows[0]["summary"] and rows[0]["type"] == "mesh"
    shown = client.get("/api/family/things/preview", params={"uri": uri}).json()
    assert len(shown["blocks"]) == 2, shown
    for wanted, check in (("mesh/stl", meshio.load_stl), ("mesh/3mf", meshio.load_3mf), ("mesh/glb", meshio.load_gltf)):
        got = client.get("/api/family/material", params={"uri": uri, "type": wanted})
        assert got.status_code == 200, got.text
        scene = check(__import__("pathlib").Path(got.json()["path"]))
        assert len(scene.F) > 1000
        if wanted != "mesh/glb":
            assert np.allclose(scene.extents, client.svc.store.get(made["id"])["results"]["sculpt"]["size_mm"], atol=0.02)


def test_a_side_is_the_outside_and_not_the_walls_of_a_pocket():
    from phidias_hoard.engine import zones

    outer, inner = CUBE_P, np.array([30, 15, 24]) + (CUBE_P - [30, 15, 20]) * [0.8, 0.8, 0.9]           # an open box: its pocket looks inwards
    lid = [2, 3]
    P = np.concatenate([outer, inner])
    F = np.concatenate([np.delete(CUBE_F, lid, 0), np.delete(CUBE_F, lid, 0)[:, ::-1] + 8])
    scene = meshio.Scene(P.astype(float), F.astype(np.int32), np.zeros((len(F), 3, 2)), np.zeros(len(F), np.int16), [meshio.Material("Pieza")])
    surface = zones.Surface(scene)
    front = np.nonzero(surface.pick(zones.clean_pick({"mode": "side", "side": "front"}), 1.0))[0]
    around = np.nonzero(surface.pick(zones.clean_pick({"mode": "side", "side": "sides"}), 1.0))[0]
    assert len(front) == 2 and np.allclose(P[F[front]][..., 1], 0)
    assert len(around) == 8 and around.max() < 10


def face_normals_areas(P, F):
    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    size = np.linalg.norm(n, axis=1)
    return n / size[:, None], size / 2


def pot(sides=48, low=30.0, high=40.0, tall=60.0):
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    rings = [np.stack([r * np.cos(a), r * np.sin(a), np.full(sides, z)], 1) for r, z in ((low, 0.0), (high, tall))]
    P = np.concatenate([*rings, [[0, 0, 0], [0, 0, tall]]]) + [50, 50, 0]
    k = np.arange(sides); n = (k + 1) % sides
    F = np.concatenate([np.stack([k, n, k + sides], 1), np.stack([n, n + sides, k + sides], 1), np.stack([n, k, np.full(sides, 2 * sides)], 1),
                        np.stack([k + sides, n + sides, np.full(sides, 2 * sides + 1)], 1)])
    return P, F.astype(np.int32)


def test_a_drawing_goes_round_a_part_and_closes_round_the_back(client, tmp_path):
    from phidias_hoard.engine import wrap

    P, F = pot()
    normals, areas = face_normals_areas(P, F)
    way = wrap.around(P, F, normals, areas)
    assert way["length"] == pytest.approx(2 * np.pi * 35, rel=0.02)
    back = np.array([[50 + s * 0.02, 50 + 35, 30.0] for s in (-1, 1)])
    seen = wrap.height("bricks", back, np.array([[0, 1, 0.0]] * 2), 8, way)
    assert abs(seen[0] - seen[1]) < 0.02
    assert wrap.around(CUBE_P.astype(float), CUBE_F[4:6], *(v[4:6] for v in face_normals_areas(CUBE_P.astype(float), CUBE_F))) is None          # one face goes round nothing
    box = wrap.around(CUBE_P.astype(float), CUBE_F, *face_normals_areas(CUBE_P.astype(float), CUBE_F))
    assert box["length"] == pytest.approx(2 * (60 + 30), rel=0.02)                    # a box has its corners

    export.write_stl(tmp_path / "maceta.stl", P, F, "maceta")
    drawing = Image.new("RGB", (300, 100), "white")
    ImageDraw.Draw(drawing).rectangle([20, 20, 280, 80], fill="black")
    drawing.save(tmp_path / "cartel.png")
    pid = call(client, "project_create", source=str(tmp_path / "maceta.stl"))["id"]
    call(client, "image_on_part", project_id=pid, path=str(tmp_path / "cartel.png"), side="sides", depth_mm=1)
    size = client.svc.store.get(pid)["zones"][0]["detail"]["size_mm"]
    assert 60 < size < 80                                                            # as wide as what is seen from the front
    seen = client.post(f"/api/projects/{pid}/relief", json={}).json()
    assert seen["out_mm"] == pytest.approx(1, abs=0.05) and seen["in_mm"] == 0


def test_a_pattern_goes_on_around_a_picture(client, tmp_path):
    drawing = Image.new("RGB", (100, 100), "white")
    ImageDraw.Draw(drawing).rectangle([10, 10, 90, 90], fill="black")
    drawing.save(tmp_path / "sello.png")
    pid = call(client, "project_create", source=str(client.part))["id"]
    call(client, "zone_set", project_id=pid, name="Frente", picks=[{"mode": "side", "side": "front"}], detail={"pattern": "rock", "size_mm": 5, "depth_mm": 1, "way": "in", "fade_mm": 1})
    call(client, "image_on_part", project_id=pid, path=str(tmp_path / "sello.png"), side="front", size_mm=15, depth_mm=1)
    call(client, "sculpt_start", project_id=pid)
    P, F = client.svc.mesh(pid, "sculpt")
    P = P - [0, P[:, 1].max() - 30, 0]
    near = P[(P[:, 0] > 2) & (P[:, 0] < 58) & (P[:, 2] > 2) & (P[:, 2] < 38) & (P[:, 1] < 5)]
    middle = (np.abs(near[:, 0] - 30) < 5) & (np.abs(near[:, 2] - 20) < 5)
    away = (np.abs(near[:, 0] - 30) > 10)
    assert np.allclose(near[middle, 1], -1, atol=0.02)                               # the seal, flat and raised
    assert near[away, 1].max() > 0.6 and near[away, 1].min() > -0.01                 # and the rock beside it, cut
    assert sculpt.open_edges(F, len(P)) == 0


def test_a_pick_with_a_side_already_says_it_is_one():
    from phidias_hoard.agent_tools import Pick
    assert Pick(side="top").mode == "side" and Pick(at=[1, 2, 3]).mode == "surface" and Pick(mode="facing", side="top", face=2).mode == "facing"
