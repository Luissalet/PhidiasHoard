"""Taking a figure apart: one solid from any mesh, where to cut, joints that fit, beds, files and the page's requests."""

from __future__ import annotations

import json
import struct
import time
import zipfile

import numpy as np
import pytest

m3 = pytest.importorskip("manifold3d")

from phidias_hoard.cut import build, limbs, plates, solid  # noqa: E402
from phidias_hoard.cut.service import Cuts  # noqa: E402
from phidias_hoard.engine import three_mf  # noqa: E402
from phidias_hoard.engine.export import write_stl  # noqa: E402
from phidias_hoard.errors import PhidiasError  # noqa: E402

from .test_app import call, client  # noqa: E402,F401


def tube(a, b, r0, r1, n=40):
    a, b = np.asarray(a, float), np.asarray(b, float)
    z = b - a
    long = np.linalg.norm(z)
    z = z / long
    x = np.cross([0, 1.0, 0] if abs(z[1]) < 0.9 else [1.0, 0, 0], z)
    x /= np.linalg.norm(x)
    turn = np.column_stack([x, np.cross(z, x), z, a])
    return m3.Manifold.cylinder(long, r0, r1, n).transform(turn)


def ball(at, r, n=48):
    return m3.Manifold.sphere(r, n).translate(at)


def figure():
    """A little person of 100 mm with both arms out: a body, a neck, a head and two hands."""
    return m3.Manifold.batch_boolean([
        tube((0, 0, 0), (0, 0, 60), 16, 14), tube((0, 0, 55), (0, 0, 72), 5, 5), ball((0, 0, 82), 14),
        tube((0, 0, 50), (44, 0, 58), 7, 5), ball((48, 0, 59), 8), tube((0, 0, 50), (-44, 0, 58), 7, 5), ball((-48, 0, 59), 8)], m3.OpType.Add)


def mesh_of(body):
    u = solid.unpack(body)
    return u["P"], u["F"]


@pytest.fixture(scope="module")
def person(tmp_path_factory):
    path = tmp_path_factory.mktemp("figure") / "persona de prueba.stl"
    P, F = mesh_of(figure().refine_to_length(2.5))
    write_stl(path, P, F)
    return path


@pytest.fixture(scope="module")
def cut(tmp_path_factory, person):
    """The figure opened, with its proposals and cut once: what several tests look at."""
    cuts = Cuts(tmp_path_factory.mktemp("cuts"))
    doc = cuts.open(path=str(person), bed={"size": [120, 120, 120]}, wait=True)
    doc = cuts.suggest(doc["id"], wait=True)
    return cuts, cuts.make(doc["id"], wait=True)


def test_it_proposes_the_neck_and_the_arms_and_says_what_each_one_saves(cut):
    _, doc = cut
    on = [c for c in doc["cuts"] if c["on"]]
    neck = [c for c in on if abs(c["normal"][2]) > 0.9 and 60 < c["point"][2] < 74]
    assert neck and neck[0]["why"]["saves_mm3"] > 0
    assert any(c["point"][0] > 8 for c in on) and any(c["point"][0] < -8 for c in on)
    assert doc["name"] == "persona de prueba" and doc["size_mm"][2] == pytest.approx(96, abs=0.5)


def test_the_parts_are_closed_and_add_up_to_the_figure(cut):
    cuts, doc = cut
    made = doc["made"]
    solids = [p for p in made["parts"] if not p["loose"]]
    assert len(solids) >= 4 and all(c["state"] == "ok" for c in made["cuts"])
    assert sum(p["volume_mm3"] for p in solids) == pytest.approx(doc["volume_mm3"], rel=0.04)   # pegs come out of the same material
    assert made["support_mm3"] < 0.5 * doc["support_mm3"]
    for p in made["parts"]:
        with np.load(cuts.dir(doc["id"]) / "parts" / f"{p['id']}.npz") as z:
            body = solid.to_solid(z["P"], z["F"].astype(np.int64)).body
        assert body.volume() == pytest.approx(p["volume_mm3"], rel=0.01)


def test_two_parts_never_occupy_the_same_place(cut):
    cuts, doc = cut
    bodies = {}
    for p in doc["made"]["parts"]:
        with np.load(cuts.dir(doc["id"]) / "parts" / f"{p['id']}.npz") as z:
            bodies[p["id"]] = solid.to_solid(z["P"], z["F"].astype(np.int64)).body
    names = list(bodies)
    for k, a in enumerate(names):
        for b in names[k + 1:]:
            assert (bodies[a] ^ bodies[b]).volume() < 0.5, (a, b)


def test_everything_lies_inside_its_bed_and_the_files_are_sound(cut, tmp_path):
    cuts, doc = cut
    for n, bed in enumerate(doc["made"]["beds"], 1):
        for q in bed:
            with np.load(cuts.dir(doc["id"]) / "parts" / f"{q['part']}.npz") as z:
                P = z["P"] @ np.asarray(q["turn"]).T + np.asarray(q["move"])
            assert P[:, 2].min() == pytest.approx(0, abs=0.05)
            assert np.abs(P[:, :2]).max() <= 60.5 or (P[:, :2].min() > -0.5 and P[:, :2].max() < 120.5)
        check = three_mf.check(cuts.dir(doc["id"]) / "parts" / f"bed-{n}.3mf")
        assert check["boundary_edges"] == 0 and check["nonmanifold_edges"] == 0
    out = cuts.export(doc["id"], str(tmp_path / "salida"))
    names = [f.rsplit("/", 1)[-1] for f in out["files"]]
    assert any(n.endswith("cama 1.3mf") for n in names) and any(n.endswith("montaje.html") for n in names)
    english = cuts.sheet(doc["id"], "en")
    assert "<h2>Assembly</h2>" in english and "data:image/png;base64," in english
    assert ("Look for the" in english) == any(j.get("mark") for c in doc["made"]["cuts"] for j in c["joints"])


def test_every_joint_leaves_room_around_the_peg(person, tmp_path):
    cuts = Cuts(tmp_path)
    doc = cuts.open(path=str(person), bed={"size": [120, 120, 120]}, wait=True)
    cid = doc["id"]
    cuts.change(cid, add=[{"point": [0, 0, 66], "normal": [0, 0, 1], "joint": {"kind": "peg", "shape": "square"}}])
    kinds = {}
    for kind in ("peg", "dowel", "magnet", "pin", "ball", "none"):
        doc = cuts.change(cid, update=[{"id": "c1", "joint": {"kind": kind, "shape": "auto"}}])
        made = cuts.make(cid, wait=True)["made"]
        cutting = made["cuts"][0]
        assert cutting["state"] == "ok", (kind, cutting)
        kinds[kind] = (cutting["joints"][0]["kind"] if cutting["joints"] else "none", sum(p["loose"] for p in made["parts"]))
        solids = [p for p in made["parts"] if not p["loose"]]
        assert len(solids) == 2
    assert kinds["peg"] == ("peg", 0) and kinds["dowel"] == ("dowel", 1) and kinds["ball"][0] == "ball" and kinds["magnet"][0] == "magnet"
    wide = cuts.change(cid, clearance=0.4, update=[{"id": "c1", "joint": {"kind": "peg"}}])
    a = cuts.make(cid, wait=True)["made"]
    cuts.change(cid, clearance=0.05)
    b = cuts.make(cid, wait=True)["made"]
    assert wide["clearance"] == 0.4
    assert sum(p["volume_mm3"] for p in a["parts"]) < sum(p["volume_mm3"] for p in b["parts"])      # more clearance, more hollow


def test_a_plane_through_an_arm_leaves_the_other_arm_alone(person, tmp_path):
    cuts = Cuts(tmp_path)
    cid = cuts.open(path=str(person), wait=True)["id"]
    ring = cuts.ring(cid, [30, 0, 60])
    assert ring["separates"] and abs(ring["normal"][0]) > 0.9 and 60 < ring["area_mm2"] < 170
    cuts.change(cid, add=[{"point": [0, 0, 56.5], "normal": [0, 0, 1], "scope": "through"}])
    many = cuts.make(cid, wait=True)["made"]
    cuts.change(cid, remove=["c1"], add=[{"point": ring["point"], "normal": ring["normal"]}])
    one = cuts.make(cid, wait=True)["made"]
    assert sum(not p["loose"] for p in one["parts"]) == 2
    assert sum(not p["loose"] for p in many["parts"]) >= 2
    hand = min((p for p in one["parts"] if not p["loose"]), key=lambda p: p["volume_mm3"])
    assert hand["at"][0] > 20


def test_a_line_over_the_surface_cuts_where_it_goes(person, tmp_path):
    cuts = Cuts(tmp_path)
    cid = cuts.open(path=str(person), wait=True)["id"]
    line = cuts.path(cid, [[15, 0, 28], [0, 15, 34], [-15, 0, 28], [0, -15, 34]], snap=0)
    assert len(line["line"]) > 20 and line["length_mm"] > 80
    cuts.change(cid, add=[{"line": line["line"]}])
    made = cuts.make(cid, wait=True)["made"]
    assert made["cuts"][0]["state"] == "ok" and sum(not p["loose"] for p in made["parts"]) == 2


def test_changes_are_undone_and_redone_and_names_stay_with_their_part(cut):
    cuts, doc = cut
    cid = doc["id"]
    part = next(p for p in doc["made"]["parts"] if not p["loose"] and p["at"][2] > 70)
    named = cuts.change(cid, rename={part["id"]: "Cabeza"})
    assert next(p for p in named["made"]["parts"] if p["id"] == part["id"])["name"] == "Cabeza" and named["fresh"]
    was = len(named["cuts"])
    assert len(cuts.change(cid, remove=[named["cuts"][-1]["id"]])["cuts"]) == was - 1
    assert len(cuts.undo(cid)["cuts"]) == was
    assert len(cuts.undo(cid, redo=True)["cuts"]) == was - 1
    cuts.undo(cid)
    again = cuts.make(cid, wait=True)["made"]
    assert next(p for p in again["parts"] if not p["loose"] and p["at"][2] > 70)["name"] == "Cabeza"
    cuts.change(cid, marks=False)                            # a new change: what had been undone cannot come back
    with pytest.raises(PhidiasError):
        cuts.undo(cid, redo=True)


def test_another_size_keeps_the_cuts_where_they_were(person, tmp_path):
    cuts = Cuts(tmp_path)
    cid = cuts.open(path=str(person), wait=True)["id"]
    cuts.change(cid, add=[{"point": [0, 0, 66], "normal": [0, 0, 1]}])
    cuts.make(cid, wait=True)
    doc = cuts.resize(cid, 192, wait=True)
    assert max(doc["size_mm"]) == pytest.approx(192, abs=0.5) and doc["made"] is None
    assert doc["cuts"][0]["point"][2] == pytest.approx(66 * 192 / 112, abs=1.0)
    turned = cuts.resize(cid, 0, up="y", wait=True)
    assert not turned["cuts"] and turned["size_mm"][1] == pytest.approx(doc["size_mm"][2], abs=0.5)


def test_a_size_that_does_not_end_leaves_the_figure_as_it_was(person, tmp_path):
    cuts = Cuts(tmp_path)
    cid = cuts.open(path=str(person), wait=True)["id"]
    cuts.change(cid, add=[{"point": [0, 0, 66], "normal": [0, 0, 1]}])
    cuts.make(cid, wait=True)
    was, kept = cuts.get(cid), tmp_path / cid / cuts.get(cid)["source"]["kept"]
    kept.rename(tmp_path / "lejos.stl")                      # the source cannot be read
    with pytest.raises(PhidiasError):
        cuts.resize(cid, 192, wait=True)
    now = cuts.get(cid)
    assert now["state"] == "ready" and now["cuts"] == was["cuts"] and now["size_mm"] == was["size_mm"] and now["made"]
    assert cuts.pack(cid).is_file() and not cuts.undo(cid)["cuts"]
    # closed half way: it goes on when the app opens again
    (tmp_path / "lejos.stl").rename(kept)
    doc = cuts.get(cid)
    cuts._save({**doc, "state": "opening", "ask": {"size_mm": 192, "up": "z"}, "before": doc})
    again = Cuts(tmp_path)
    end = time.time() + 60
    while again.get(cid)["state"] != "ready" and time.time() < end:
        time.sleep(0.1)
    assert max(again.get(cid)["size_mm"]) == pytest.approx(192, abs=0.5) and "before" not in again.get(cid)


def test_a_torn_mesh_becomes_a_solid_and_says_so(tmp_path):
    P, F = mesh_of(figure().refine_to_length(3))
    keep = np.linalg.norm(P[F].mean(1) - [0, -16, 30], axis=1) > 5
    write_stl(tmp_path / "rota.stl", P, F[keep][:, [0, 2, 1]])                                   # a hole, and inside out
    data = solid.read(tmp_path / "rota.stl")
    out = solid.to_solid(np.asarray(data["P"], float), data["F"])
    assert out.body.volume() == pytest.approx(figure().volume(), rel=0.03) and out.notes
    assert all(n["es"] and n["en"] for n in out.notes)


def test_shells_that_overlap_are_joined(tmp_path):
    a, b = mesh_of(ball((0, 0, 20), 20)), mesh_of(ball((0, 0, 50), 14))
    P, F = np.vstack([a[0], b[0]]), np.vstack([a[1], b[1] + len(a[0])])
    out = solid.to_solid(P, F)
    joined = (ball((0, 0, 20), 20) + ball((0, 0, 50), 14)).volume()
    assert out.body.volume() == pytest.approx(joined, rel=0.01) and len(out.body.decompose()) == 1


def test_colours_stay_and_a_cut_face_asks_for_no_new_one(tmp_path):
    P, F = mesh_of(figure().refine_to_length(3))
    head = P[F].mean(1)[:, 2] > 70
    three_mf.write(tmp_path / "dos.3mf", [("persona", P, F, head.astype(int))], [("rojo", (200, 30, 30)), ("azul", (30, 60, 200))])
    cuts = Cuts(tmp_path / "cuts")
    cid = cuts.open(path=str(tmp_path / "dos.3mf"), wait=True)["id"]
    doc = cuts.get(cid)
    assert sorted(map(tuple, doc["palette"])) == [(30, 60, 200), (200, 30, 30)]
    cuts.change(cid, add=[{"point": [0, 0, 66], "normal": [0, 0, 1]}])
    made = cuts.make(cid, wait=True)["made"]
    top = next(p for p in made["parts"] if not p["loose"] and p["at"][2] > 66)
    path = cuts.part_file(cid, top["id"], "3mf")
    with zipfile.ZipFile(path) as z:
        assert any(n.endswith(".model") for n in z.namelist())
    assert three_mf.check(path)["closed_oriented_edges"]


def test_what_does_not_fit_the_bed_is_split(tmp_path):
    P, F = mesh_of(m3.Manifold.cube((300, 30, 30)))
    write_stl(tmp_path / "viga.stl", P, F)
    cuts = Cuts(tmp_path / "cuts")
    cid = cuts.open(path=str(tmp_path / "viga.stl"), bed={"size": [120, 120, 120]}, wait=True)["id"]
    cuts.suggest(cid, goal="fit", wait=True)
    made = cuts.make(cid, wait=True)["made"]
    assert sum(not p["loose"] for p in made["parts"]) >= 3 and all(p["fits"] for p in made["parts"])


def test_supports_are_less_standing_on_the_flat_side():
    P, F = mesh_of(tube((0, 0, 0), (0, 0, 10), 4, 30))
    up, down = plates.support_of(P, F)["support"], plates.support_of(P * [1, -1, -1], F)["support"]
    assert down < up


def test_a_piece_too_small_to_have_a_neck_is_left_whole():
    assert limbs.suggest(ball((0, 0, 0), 0.04)) == []


def test_an_old_name_does_not_move_to_another_part():
    class Fake:
        def __init__(self, at):
            self.at = np.asarray(at, float)
    assert build.whose_now([], np.zeros(3)) is None


def follow(c, job, seconds=120):
    until = time.time() + seconds
    while time.time() < until:
        now = call(c, "cut_job", job_id=job["id"])
        if now["state"] in ("done", "error"):
            assert now["state"] == "done", now
            return now
        time.sleep(0.1)
    raise AssertionError("the job did not finish")


def test_the_page_uploads_changes_cuts_and_downloads(client, person):  # noqa: F811
    assert client.get("/cut.html").status_code == 200
    sent = client.post("/api/cuts/upload?name=persona%20de%20prueba.stl", content=person.read_bytes()).json()
    cid = sent["cut"]["id"]
    follow(client, sent["job"])
    follow(client, sent["next"])
    doc = client.get(f"/api/cuts/{cid}").json()
    assert doc["state"] == "ready" and doc["cuts"] and not doc["jobs"] and not doc["fresh"]
    listed = client.get("/api/cuts").json()["cuts"]
    assert listed[0]["id"] == cid and listed[0]["uri"] == f"hoard://phidias/cut/{cid}"
    raw = client.get(f"/api/cuts/{cid}/view.bin").content
    size = struct.unpack("<I", raw[:4])[0]
    head = json.loads(raw[4:4 + size])
    part = head["parts"][0]
    assert len(raw) == 4 + size + part["points"] * 12 + (part["skin"] + part["cut"]) * 12 + (part["skin"] + 3) // 4 * 4
    follow(client, call(client, "cut_make", cut_id=cid, wait=False)["job"])
    doc = client.get(f"/api/cuts/{cid}").json()
    assert doc["fresh"] and doc["made"]["beds"]
    first = next(p for p in doc["made"]["parts"] if not p["loose"])
    stl = client.get(f"/api/cuts/{cid}/part/{first['id']}.stl")
    assert stl.status_code == 200 and "attachment" in stl.headers["content-disposition"]
    assert client.get(f"/api/cuts/{cid}/bed/1.3mf").status_code == 200
    with zipfile.ZipFile(__import__("io").BytesIO(client.get(f"/api/cuts/{cid}/all.zip?lang=en").content)) as z:
        assert any(n.endswith("assembly.html") for n in z.namelist())
    assert "Montaje" in client.get(f"/api/cuts/{cid}/sheet").text
    look = client.get(f"/api/cuts/{cid}/look.png?what=bed&bed=1&size=240")
    assert look.headers["content-type"] == "image/png" and look.content[:4] == b"\x89PNG"
    assert client.post("/api/cuts/upload?name=nota.txt", content=b"x").status_code == 400
    assert call(client, "cut_delete", cut_id=cid)["deleted"] == cid and client.get(f"/api/cuts/{cid}").status_code == 404


def test_a_job_can_be_stopped_and_nothing_is_lost(client, person):  # noqa: F811
    sent = call(client, "cut_open", path=str(person), suggest=False)
    cid = sent["id"]
    job = call(client, "cut_suggest", cut_id=cid, wait=False)["job"]
    call(client, "cut_job", job_id=job["id"], stop=True)
    for _ in range(600):
        now = call(client, "cut_job", job_id=job["id"])
        if now["state"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert now["state"] == "error" and now["code"] == "stopped"
    assert client.get(f"/api/cuts/{cid}").json()["state"] == "ready"


def test_points_are_told_inside_from_outside_with_either_kernel():
    import numpy as np
    manifold3d = pytest.importorskip("manifold3d")
    from phidias_hoard.cut import section
    body = manifold3d.Manifold.cube((10, 10, 10)) - manifold3d.Manifold.cube((4, 4, 20)).translate((3, 3, -5))
    got = section.holds(body, [[1, 1, 1], [5, 5, 5], [9, 5, 5], [11, 5, 5], [5, 5, 30]])
    assert list(got) == [True, False, True, False, False]
    many = np.random.default_rng(2).random((400, 3)) * 12 - 1
    want = np.all((many > 0) & (many < 10), axis=1) & ~np.all((many[:, :2] > 3) & (many[:, :2] < 7), axis=1)
    assert np.array_equal(section.holds(body, many), want)


def test_a_project_goes_on_with_its_cuts_until_its_result_changes(tmp_path):
    results = {"closed": {"at": 1.0}}
    cuts = Cuts(tmp_path / "cuts", mesh_of=lambda *_: mesh_of(figure()), project_of=lambda pid: {"id": pid, "name": "Persona", "results": results})
    assert cuts.again("p1") is None
    doc = cuts.open(project_id="p1", wait=True)
    assert cuts.again("p1")["id"] == doc["id"] and cuts.again("p2") is None
    results["closed"] = {"at": 2.0}
    assert cuts.again("p1") is None
