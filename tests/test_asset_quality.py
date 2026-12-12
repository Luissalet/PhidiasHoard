import base64
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from phidias_hoard.engine import asset_quality
from .test_app import call, client
from .test_asset import BLENDER, SMALL, needs_blender


def test_uv_diagnostics_do_not_mix_invalid_and_degenerate():
    uv = np.array([[[0, 0], [1, 0], [1, 1]], [[0, 0], [0, 0], [0, 1]],
                   [[1.1, 0], [0, 1], [1, 1]], [[np.nan, 0], [0, 0], [0, 1]]])
    assert asset_quality.uv_stats(uv) == {"triangles": 4, "outside": 1, "degenerate": 1, "invalid": 1}


@needs_blender
def test_same_surface_and_local_relief_on_differently_triangulated_plane(tmp_path):
    script = tmp_path / "compare.py"
    script.write_text("""
import bpy, json, numpy as np, sys
from pathlib import Path
sys.path.insert(0,sys.argv[-1])
import asset_quality
folder = Path(__file__).parent
bpy.ops.wm.read_factory_settings(use_empty=True)
def surface(name, height):
    points = [(0,0,0),(10,0,0),(10,10,0),(0,10,0)]
    faces = [(0,1,2),(2,3,0)]
    if height is not None:
        points.append((5,5,height))
        faces = [(0,1,4),(1,2,4),(2,3,4),(3,0,4)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points,[],faces)
    mesh.update()
    obj = bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(obj)
    return obj
low, flat, relief = surface("low",None),surface("flat",0),surface("relief",0.4)
bpy.context.view_layer.update()
graph = bpy.context.evaluated_depsgraph_get()
uv = np.array([[[0.,0.],[1,0],[1,1]],[[1,1],[0,1],[0,0]]])
results = [asset_quality.measure(high,low,graph,uv,folder) for high in (flat,relief)]
(folder/"measured.json").write_text(json.dumps(results))
""", encoding="utf-8")
    subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script),
                    "--", str(Path(asset_quality.__file__).parent)], check=True, timeout=90, capture_output=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    control, measured = json.loads((tmp_path / "measured.json").read_text())
    for direction in ("high_to_low", "low_to_high"):
        assert control[direction]["max_mm"] < 1e-5
    assert measured["high_to_low"]["max_mm"] == pytest.approx(0.4)
    assert measured["high_to_low"]["peak_xyz_mm"] == [5, 5, 0.4]
    assert 0 < measured["low_to_high"]["max_mm"] < 0.4
    assert measured["delta_mm"] == [0, 0, -0.4]
    asset_quality.plot(tmp_path, measured)
    with Image.open(tmp_path / "asset_quality.png") as picture:
        assert picture.size == (1080, 800)


@needs_blender
def test_result_quality_picture_matches_http_and_expires(client):
    entry = call(client, "library_scan")["entries"][0]
    pid = call(client, "project_create", source=entry["path"], inner=entry["inner"])["id"]
    call(client, "sculpt_start", project_id=pid)
    before = client.svc.mesh(pid, "sculpt")[0].copy()
    job = call(client, "asset_start", project_id=pid, method="decimate", formats=["glb"], **SMALL)
    finished = call(client, "job_status", job_id=job["id"])
    assert finished["state"] == "done", finished
    asset = finished["result"]
    quality = asset["quality"]
    assert quality["uv"]["triangles"] == asset["low_tris"]
    assert quality["high_to_low"]["samples"] <= 16384
    assert 0 <= quality["low_to_high"]["p95_mm"] <= quality["low_to_high"]["max_mm"]
    assert np.array_equal(client.svc.mesh(pid, "sculpt")[0], before)
    assert "asset_quality.png" not in asset["files"]
    route = f"/api/projects/{pid}/asset/asset_quality.png"
    response = client.get(route)
    assert response.status_code == 200 and response.content.startswith(b"\x89PNG")
    tool = client.post("/api/agent/call", headers={"Authorization": f"Bearer {client.svc.token}"},
                       json={"name": "asset_quality", "arguments": {"project_id": pid}})
    assert tool.status_code == 200
    assert tool.json()["quality"] == quality
    assert base64.b64decode(tool.json()["_image"]["data"]) == response.content
    call(client, "sculpt_start", project_id=pid)
    assert client.get(route).status_code == 404
