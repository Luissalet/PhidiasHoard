"""Trees on crossed sheets become solid crowns: closed, with the outline and the size the sheets had."""

import numpy as np
import pytest
from PIL import Image

from phidias_hoard.engine import foliage, meshio, recipes
from phidias_hoard.engine import sculpt as S


def leaves(folder, name="leaf.png", size=128):
    """A round, ragged crown painted on a see-through picture."""
    y, x = np.mgrid[0:size, 0:size]
    a = np.arctan2(y - size / 2, x - size / 2)
    r = np.hypot(y - size / 2, x - size / 2)
    inside = r < size * (0.45 + 0.025 * np.sin(11 * a))
    rgba = np.zeros((size, size, 4), np.uint8)
    rgba[inside] = (60, 140, 50, 255)
    Image.fromarray(rgba).save(folder / name)


def tree(folder, places=((0, 0),), sheets=2, trunk=True, leaf="leaf"):
    """OBJ trees (Y up): a square trunk of 1 x 4 and a crown of 6 x 6 on vertical sheets around the same axis."""
    leaves(folder)
    Image.new("RGB", (16, 16), (110, 80, 50)).save(folder / "bark.png")
    (folder / "tree.mtl").write_text(f"newmtl {leaf}\nmap_Kd leaf.png\nnewmtl trunk\nmap_Kd bark.png\n")
    v, f = [], []
    for x0, z0 in places:
        f.append(f"usemtl {leaf}")
        for k in range(sheets):
            t = np.pi * k / sheets
            dx, dz = 3 * np.cos(t), 3 * np.sin(t)
            n = len(v)
            v += [(x0 - dx, 3, z0 - dz), (x0 + dx, 3, z0 + dz), (x0 + dx, 9, z0 + dz), (x0 - dx, 9, z0 - dz)]
            f += [f"f {n + 1}/1 {n + 2}/2 {n + 3}/3", f"f {n + 1}/1 {n + 3}/3 {n + 4}/4"]
        if trunk:
            f.append("usemtl trunk")
            n = len(v)
            v += [(x0 + sx * .5, y, z0 + sz * .5) for y in (0, 4) for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            for a, b, c, d in ((1, 2, 3, 4), (8, 7, 6, 5), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 8, 4), (4, 8, 5, 1)):
                f += [f"f {n + a}/1 {n + b}/2 {n + c}/3", f"f {n + a}/1 {n + c}/3 {n + d}/4"]
    text = "mtllib tree.mtl\n" + "".join("v %f %f %f\n" % p for p in v) + "vt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\n" + "\n".join(f) + "\n"
    (folder / "tree.obj").write_text(text)
    return meshio.load_model(folder / "tree.obj")


def sculpted(scene, **options):
    settings = S.SculptSettings(size_mm=90, min_edge_mm=0.6, max_faces=400_000, ground=False, **options)
    guess = {m.name: S.MaterialRecipe.from_dict(recipes.guess(m, 0.5)) for m in scene.materials}
    return S.sculpt(scene, guess, settings)


def test_crossed_sheets_become_one_closed_crown_with_their_outline(tmp_path):
    scene = tree(tmp_path)
    assert recipes.guess(next(m for m in scene.materials if m.name == "leaf"), 0.5)["recipe"] == "crown"
    out = sculpted(scene)
    info = out.info["crowns"]
    assert info["crowns"] == 1 and info["closed"] and info["open_edges"] == 0 and info["non_manifold_edges"] == 0
    leaf = next(i for i, m in enumerate(scene.materials) if m.name == "leaf")
    F = out.F[out.M == leaf]
    crown = out.P[np.unique(F)]
    radius = 0.45 * 60.0                                   # the painted circle, at 10 mm per unit
    size = np.ptp(crown, axis=0)
    assert np.allclose(size, 2 * radius, rtol=0.09)         # as deep as it is wide: it was two sheets of no depth
    ball = 4 / 3 * np.pi * radius ** 3
    assert 0.85 < info["volume_mm3"] / ball < 1.1
    report = foliage.topology(out.P, F)
    assert report["closed"] and abs(report["volume_mm3"] - info["volume_mm3"]) < 1
    assert info["items"][0]["held"]                         # the trunk goes into it
    assert np.allclose(crown.mean(0)[:2], out.P[np.unique(out.F[out.M != leaf])].mean(0)[:2], atol=1.5)


@pytest.mark.parametrize("sheets", [1, 3])
def test_a_single_billboard_and_three_sheets_also_get_a_round_crown(tmp_path, sheets):
    info = sculpted(tree(tmp_path, sheets=sheets)).info["crowns"]
    assert info["closed"] and info["crowns"] == 1
    size = info["items"][0]["size_mm"]
    assert min(size) > 0.85 * max(size)


def test_trees_stay_apart_and_a_crown_in_the_air_is_reported(tmp_path):
    two = sculpted(tree(tmp_path, places=((0, 0), (9, 0)))).info["crowns"]
    assert two["crowns"] == 2 and two["closed"] and all(i["held"] for i in two["items"])
    loose = sculpted(tree(tmp_path, trunk=False)).info["crowns"]
    assert loose["closed"] and [i["held"] for i in loose["items"]] == [False]


def test_many_triangles_are_traded_for_larger_cells(tmp_path):
    scene = tree(tmp_path)
    settings = S.SculptSettings(size_mm=90, min_edge_mm=0.4, max_faces=40_000, ground=False)
    guess = {m.name: S.MaterialRecipe.from_dict(recipes.guess(m, 0.5)) for m in scene.materials}
    info = S.sculpt(scene, guess, settings).info["crowns"]
    assert info["triangles"] <= 20_000 and info["closed"] and info["voxel_mm"] > 0.4


def test_grass_and_trunks_keep_their_recipe(tmp_path):
    scene = tree(tmp_path, leaf="grass")
    kinds = {m.name: recipes.guess(m, 0.5) for m in scene.materials}
    assert kinds["grass"]["recipe"] != "crown" and kinds["grass"]["cutout"] and kinds["trunk"]["recipe"] != "crown"


def test_surface_of_a_random_field_is_always_closed():
    rng = np.random.default_rng(1)
    V = np.zeros((14, 13, 12))
    V[1:-1, 1:-1, 1:-1] = rng.random((12, 11, 10))
    P, F = foliage.isosurface(V)
    assert foliage.topology(P, F)["closed"] and foliage.topology(P, F)["volume_mm3"] > 0
