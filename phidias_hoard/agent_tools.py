"""Tools for assistants. One catalogue drives ``/api/agent/*`` (the MCP bridge), the web UI (``/api/ui/call``) and
``mcp_server.py``. ``material_look`` and ``model_look`` return pictures (MCP images) so an assistant can judge the
relief it is asking for before and after sculpting."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from .config import DEFAULT_SETTINGS
from .engine.preview import VIEWS
from .family_related import export_uri, project_addresses, project_uri, publish_project, source_id, source_uri
from . import mesh_exchange, relief
from .cut.tools import TOOLS as CUT_TOOLS
from .engine import patterns, zones
from .hoard_link.agentkit import Empty, Tool, ann
from .hoard_link.agentkit import call_tool as _call_tool
from .hoard_link.agentkit import tool_catalog as _catalog
from .hoard_link.agentkit import uncapped  # noqa: F401 - re-exported for the UI routes
from .scan.tools import TOOLS as SCAN_TOOLS
from .services import PROJECT_SETTINGS, Services

AGENT_INSTRUCTIONS = """Phidias's Hoard turns low-poly game scenery (OBJ, DAE, GLB/glTF, FBX, .blend or ZIP) into high-resolution models for 3D printing: the relief the textures only draw (cracks, joints between blocks, steps, the lines of a column, roof tiles) is sculpted into the mesh.
Two ways of working. Remodel (the main one): remodel_plan takes the model apart into pieces and says what each will be rebuilt as; remodel_set corrects it; remodel_start rebuilds everything in Blender with modelling operations (real roof tiles, posts and panels, turned spires) in clean quads, as a .blend and an OBJ; model_look with result remodel shows it with its edges. Sculpt (displacement, dense triangles): the rest of the tools.
Flow: library_scan lists the game models in the user's folders; project_create opens one (it reads the materials and guesses a recipe for each); material_look shows a material's texture, its normal map and the height map a recipe would carve; material_set changes recipes and depths; project_set changes the print size and detail; sculpt_start sculpts in the background (job_status); model_look shows the result, alone or next to the original, from any angle or zoomed on a region; close_start fuses it into one watertight solid with Blender; result_export writes the STL in millimetres. asset_start turns the high-resolution result into a game asset (clean low-poly mesh by retopology, automatic UVs, normal and occlusion maps baked from the high mesh, glTF and FBX files) and result_export with result asset writes them.
Recipes: normal (relief from the normal map, when there is one: the best source), relief (dark lines carved plus soft bumps from light and shade), lines (only what the texture draws darker: joints, cracks, flutes), steps (a ramp whose texture draws steps becomes real steps: flat treads and risers, as many as the texture draws or the number given in steps), flat (leave the surface as it is: water, glass, plain colours), crown (leaves drawn on flat or crossed sheets, as games draw trees and bushes: each crown becomes a closed solid with the outline of its sheets and leaf-sized bumps of depth_mm; the result says volume, whether it is closed and which crowns nothing holds up), drop (remove it: shadow planes, flames, glows, sky), auto. depth_mm is how deep the relief goes at print size (0.3-1.0 reads well on a 150 mm model). invert swaps carved and raised. enrich adds sculpted detail the texture does not hold (rock, cracks, cobble, bricks, planks, tiles, bark, ripples, flutes, carved_wood, scales, moss) at a real size in millimetres, on top of any recipe. direct_start hands the whole decision to the vision model, which sculpts, looks and redoes. cutout cuts away what the texture leaves see-through (fences, railings, leaves, tree cards) and gives the rest thickness (sheet_mm).
Zones: zone_set takes any faces, by a point in millimetres or by side, and gives them a detail of their own or keeps them smooth, so parts without textures (STL, 3MF) can be sculpted too. relief_look shows what any recipe or zone does in seconds, with millimetres and grams, before sculpt_start.
Scans of real objects have their own way in: scan_open cleans a scan step by step into a closed solid, scan_get says what each step did, scan_set adjusts or switches off a step, scan_measure fixes the real size from one known distance, and scan_export or scan_sculpt take the piece on.
The ground of the scene (faces looking up with nothing below) is closed into a solid block down to a base so it prints without supports under the terrain."""

RECIPE = Literal["auto", "normal", "lines", "relief", "depth", "steps", "flat", "crown", "drop"]


def _d(first: str, detail: str = "", synonyms: str = "") -> str:
    parts = [first]
    if detail:
        parts.append(detail)
    if synonyms:
        parts.append("Sinónimos: " + synonyms)
    return "\n".join(parts)


def _img(data: bytes) -> dict[str, str]:
    return {"data": base64.b64encode(data).decode(), "mime": "image/png"}


class ProjectId(BaseModel):
    project_id: str = Field(..., min_length=1, max_length=64)


class VariantArgs(ProjectId):
    name: str = Field("", description="Name for the new variant. Defaults to the source name with a variant suffix.")


class CompareArgs(ProjectId):
    other_id: str = Field("", description="Another project. Defaults to this project.")
    result: Literal["before", "sculpt", "closed", "remodel", "asset"] = "before"
    other_result: Literal["before", "sculpt", "closed", "remodel", "asset"] = "before"
    image: bool = Field(False, description="Include a side-by-side image with one scale and viewpoint.")


class InspectArgs(ProjectId):
    result: Literal["before", "sculpt", "closed", "remodel", "asset"] = "before"


class ScanAxes(BaseModel):
    unit: Literal["mm", "cm", "m"] = "m"
    up: Literal["+X", "-X", "+Y", "-Y", "+Z", "-Z"] = "+Y"
    handedness: Literal["right", "left"] = "right"


class ImportMeshArgs(ScanAxes):
    uri: str
    revision: str | None = None
    name: str = ""


class FamilyRef(BaseModel):
    uri: str
    revision: str
    locator: str | None = None


class FamilyAsset(BaseModel):
    file: FamilyRef
    mime: str
    sha256: str
    size_bytes: int


class ReceiveMeshPayload(ScanAxes):
    mesh: FamilyAsset


class ReceiveMeshArgs(BaseModel):
    v: Literal[1] = 1
    request_id: str
    flow_id: str
    origin: FamilyRef
    scope: dict[str, Any]
    project: FamilyRef
    payload: ReceiveMeshPayload


class DeliveryArgs(BaseModel):
    request_id: str


class SendMeshArgs(ProjectId):
    result: Literal["sculpt", "closed", "remodel", "asset", "split"]
    destination: str = Field(description="Family address of the destination file project.")


class CloseArgs(ProjectId):
    fill_interior: bool = Field(True, description="Fill sealed cavities remaining after remeshing.")
    bridge_gap_mm: float = Field(0, ge=0, le=20, description="Bridge nearby shells up to this gap in mm (0 keeps separate shells). / Une cuerpos cercanos hasta esta separación en mm (0 los deja separados).")
    remesh: bool = Field(False, description="Rebuild the surface on a voxel grid even when the sculpt is already closed.")


class ScanArgs(BaseModel):
    refresh: bool = Field(False, description="Walk the folders again instead of using the last listing.")
    entry_id: str = Field("", pattern=r"^(?:[0-9a-f]{24})?$", description="Find a source by its family address ID.")
    query: str = Field("", max_length=120, description="Only entries whose name, group or path contains this text.")
    group: str = Field("", max_length=200, description="Only entries of this group (the top folder inside a library folder).")
    limit: int = Field(80, ge=1, le=400)
    offset: int = Field(0, ge=0)


class CreateArgs(BaseModel):
    source: str = Field(..., min_length=1, max_length=1000, description="Path on this PC of a part or a model: .stl, .3mf, .obj, .glb, .gltf, .fbx, .blend, or a .zip that contains them.")
    inner: str = Field("", max_length=500, description="For a zip with several models: the one to open (as library_scan lists it).")
    name: str = Field("", max_length=120)


class PrintImportArgs(BaseModel):
    source: str = Field("", max_length=1000)
    piece_id: int | None = Field(None, ge=1, description="Hub piece ID of a static GLB. / ID de pieza del Hub para un GLB estático.")
    source_sha256: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    source_ref: str = Field("", max_length=500)
    pose: str = Field(min_length=1, max_length=120)
    solid_base: bool = Field(description="The source already contains a solid base. / El origen ya contiene una peana sólida.")
    size_mm: float = Field(ge=10, le=2000)
    name: str = Field("", max_length=120)


    @model_validator(mode="after")
    def check_source(self):
        if bool(self.source) == bool(self.piece_id) or (self.source and not self.source_ref):
            raise ValueError("Supply piece_id or source with source_ref. / Indica piece_id o source con source_ref.")
        return self

class PrintUndoArgs(ProjectId):
    restore: bool = False


class PrintCheckArgs(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class SetArgs(ProjectId):
    name: Optional[str] = Field(None, max_length=120)
    size_mm: Optional[float] = Field(None, ge=10, le=2000, description="Longest side of the print in millimetres.")
    min_edge_mm: Optional[float] = Field(None, ge=0.05, le=20, description="Finest triangle edge (the detail the printer shows; 0.2-0.3 for FDM, 0.1 for resin).")
    tolerance_mm: Optional[float] = Field(None, ge=0.005, le=2, description="Relief below this inside a triangle gets no more triangles.")
    max_faces: Optional[int] = Field(None, ge=10_000, le=60_000_000, description="Triangle budget; when the detail asked does not fit, the finest edge grows evenly.")
    ground: Optional[bool] = Field(None, description="Close the ground into a solid block down to the base.")
    base_mm: Optional[float] = Field(None, ge=0, le=100, description="Solid thickness under the lowest point of the ground.")
    plinth: Optional[Literal["none", "rect", "round"]] = Field(None, description="A plate under the whole scene.")
    plinth_margin_mm: Optional[float] = Field(None, ge=0, le=100)
    plinth_name: Optional[str] = Field(None, max_length=60, description="Engrave this name on the front of a rectangular or round plinth.")
    plinth_socket_mm: Optional[float] = Field(None, ge=0, le=120, description="Figure recess diameter in millimetres, or 0 for none.")
    plinth_socket_depth_mm: Optional[float] = Field(None, ge=0.4, le=10, description="Figure recess depth in millimetres.")
    normal_cutoff_mm: Optional[float] = Field(None, ge=0.5, le=200, description="Relief from normal maps keeps features up to this size.")
    sheet_mm: Optional[float] = Field(None, ge=0, le=20, description="Thickness given to cut-out sheets (fences, leaves) so they print; 0 leaves a single surface.")


class MaterialChange(BaseModel):
    recipe: Optional[RECIPE] = None
    depth_mm: Optional[float] = Field(None, ge=0, le=20)
    invert: Optional[bool] = None
    smooth: Optional[float] = Field(None, ge=0, le=8)
    steps: Optional[int] = Field(None, ge=0, le=200, description="Recipe steps: step edges per texture tile; 0 counts them from the texture.")
    enrich: Optional[EnrichArgs] = Field(None, description="Sculpted detail the texture does not hold, laid by real size. Send no_enrich=true to remove it.")
    no_enrich: Optional[bool] = Field(None, description="true removes the enrich of the material.")
    cutout: Optional[bool] = Field(None, description="Cut away what the texture leaves see-through (fences, leaves, railings) and give the rest thickness.")


class EnrichArgs(BaseModel):
    pattern: Literal["rock", "cracks", "cobble", "bricks", "planks", "tiles", "bark", "ripples", "flutes", "carved_wood", "scales", "moss"]
    size_mm: float = Field(2.0, ge=0.3, le=60, description="Size of one feature (a stone, a brick course, a plank) on the print.")
    depth_mm: float = Field(0.3, ge=0, le=10)


class DirectArgs(ProjectId):
    rounds: int = Field(0, ge=0, le=6, description="Test sculpts the model may look at and redo (0 = the setting director_rounds).")
    wish: str = Field("", max_length=500, description='What the user wants from this sculpt, in words ("more worn stone", "keep the floor smooth").')


class PieceChange(BaseModel):
    kind: Optional[Literal["roof", "tiled", "body", "block", "lathe", "sweep", "stairs", "organic", "rock", "keep", "drop"]] = None
    params: Optional[dict[str, Any]] = Field(None, description="roof: tiles (ribs per side), rows, concave (1-2), corner_lift (0-0.8), tile_radius, bevel. "
                                             "lathe also flutes (channels of a fluted shaft). body: bays_x, bays_y, zones (per band bottom to top: panel, lattice or plain), bars, door_bay (bay of the front, or null), "
                                             "post_section (square, round), post, beam, panel_depth. block: bevel. lathe: segments, sides (flat sides of a prism, 0 round), bevel. tiled: tiles. sweep: smooth. stairs: steps, axis (x, y), flip. "
                                             "keep, tiled, sweep, block: emboss (0 leaves out what the textures draw). "
                                             "keep and tiled: cap (0 keeps the original borders). organic and rock: level (1-4), emboss (0/1). "
                                             "organic, rock and keep: thickness_mm (0-5, default 0; centred shell with quad rims on open pieces; closed pieces unchanged, no union). "
                                             "rock preserves the original facets and terrain borders in subdivided quads. Sizes in mm.")
    what: Optional[str] = Field(None, max_length=160)


class RemodelStartArgs(ProjectId):
    direct: bool = Field(False, description="Let the vision model decide what every type of piece is and its parameters from pictures of the pieces and their textures, look at the build next to the original and redo it.")
    rounds: int = Field(0, ge=0, le=6, description="With direct: builds the model may look at and redo (0 = the setting director_rounds).")
    wish: str = Field("", max_length=500, description="With direct: what the user wants, in words.")


class RemodelSetArgs(ProjectId):
    types: dict[str, PieceChange] = Field(..., description='Piece type (the number remodel_plan gives) -> what to build it as. Example: {"4": {"kind": "roof", "params": {"tiles": 20, "corner_lift": 0.5}}}')


class MaterialSetArgs(ProjectId):
    materials: dict[str, MaterialChange] = Field(..., description='Material name -> changes; the name "*" applies to every material. '
                                                                  'Example: {"roof_tou01": {"recipe": "lines", "depth_mm": 0.8}, "h_kage": {"recipe": "drop"}}')


class MaterialLookArgs(ProjectId):
    material: str = Field(..., min_length=1, max_length=300)
    recipe: Optional[RECIPE] = Field(None, description="Preview this recipe instead of the saved one.")


class LookArgs(ProjectId):
    result: Literal["before", "sculpt", "closed", "remodel", "asset"] = Field("sculpt", description="before = the game model as it came; remodel = the model rebuilt in quads (drawn with its edges); sculpt = the displaced mesh; closed = the watertight solid; asset = the low-poly game asset.")
    wire: bool = Field(True, description="For remodel: draw the edges of the mesh, to judge the topology.")
    view: Literal[tuple(VIEWS)] = Field("iso")  # type: ignore[valid-type]
    yaw: Optional[float] = Field(None, ge=-360, le=360, description="Degrees around the model (0 = from the front, 90 = from the left side).")
    pitch: Optional[float] = Field(None, ge=-89, le=89, description="Degrees above the horizon.")
    size: int = Field(900, ge=200, le=2000)
    region: Optional[list[float]] = Field(None, min_length=4, max_length=4, description="[x, y, z, radius] in millimetres of the print: zoom on that spot.")
    compare: bool = Field(False, description="Put the original next to the result from the same camera.")


class ExportArgs(ProjectId):
    result: Optional[Literal["remodel", "sculpt", "closed", "split", "asset"]] = Field(None, description="Default: remodel, then closed solid, then sculpt. asset writes a folder with the glTF/FBX models and the baked maps.")
    folder: str = Field("", max_length=1000, description="Where to write it; default: a Phidias folder next to the source model.")
    format: Literal["stl", "3mf"] = Field("stl", description="3MF keeps sculpt material assignments or all split parts.")


class SplitArgs(ProjectId):
    axis: Literal["x", "y", "z"] = "x"
    position_mm: Optional[float] = Field(None, gt=0, description="Distance along the axis from the minimum extent, or the midpoint.")
    pins: int = Field(2, ge=0, le=2)
    diameter_mm: float = Field(4, ge=1, le=20)
    depth_mm: float = Field(3, ge=0.5, le=15)
    clearance_mm: float = Field(0.25, ge=0, le=2, description="Radial and depth clearance between each peg and recess.")


class AssetArgs(ProjectId):
    source: Literal["auto", "closed", "sculpt"] = Field("auto", description="High-resolution mesh to bake from: the closed solid when there is one, else the sculpt.")
    method: Literal["quadriflow", "decimate"] = Field("quadriflow", description="Retopology: quadriflow = clean quads (falls back to decimate when the mesh is open); decimate = edge collapse to triangles.")
    target_faces: int = Field(5000, ge=100, le=500_000, description="Faces of the low-poly mesh (quads with quadriflow, triangles with decimate).")
    texture_px: int = Field(1024, ge=256, le=8192, description="Side of the baked normal and occlusion maps in pixels.")
    ao_samples: int = Field(32, ge=1, le=512, description="Samples of the occlusion bake (more = less noise).")
    size_m: float = Field(1.0, gt=0, le=10_000, description="Longest side of the asset in metres; the base sits on the floor, centred.")
    cage_pct: float = Field(3.0, gt=0, le=25, description="How far, as a percentage of the size, the bake looks for the high mesh above the low one.")
    uv_angle: float = Field(66.0, ge=1, le=89, description="Smart UV angle limit in degrees: lower gives more, flatter islands.")
    formats: list[Literal["glb", "fbx"]] = Field(["glb", "fbx"], min_length=1, description="glb = glTF binary with both maps inside; fbx = FBX with the normal map embedded. The maps are also written as PNG.")


class Pick(BaseModel):
    mode: Literal["surface", "plane", "body", "facing", "side", "all"] = Field("surface", description="surface: what is reached from the point without crossing an edge sharper than angle. plane: only the flat face. "
                                                                               "body: the whole loose body. facing: every face looking the same way. side: a side of the model. all: everything.")
    at: Optional[list[float]] = Field(None, min_length=3, max_length=3, description="[x, y, z] in millimetres of the print; its lowest corner is 0, 0, 0.")
    direction: Optional[list[float]] = Field(None, min_length=3, max_length=3, description="The way out of the surface at that point, to tell the two sides of a thin wall apart.")
    face: Optional[int] = Field(None, ge=0, description="Triangle of the original, instead of at.")
    angle: Optional[float] = Field(None, ge=1, le=179, description="Degrees an edge may bend before the zone stops there.")
    side: Optional[Literal["top", "bottom", "front", "back", "left", "right", "sides"]] = None
    op: Literal["add", "remove"] = Field("add", description="remove takes those faces out of the zone.")

    @model_validator(mode="before")
    @classmethod
    def _what_it_says(cls, value):
        """``{"side": "top"}`` already says that it is a side."""
        if isinstance(value, dict) and "mode" not in value and value.get("side") and value.get("at") is None and value.get("face") is None:
            return {**value, "mode": "side"}
        return value


class Detail(BaseModel):
    pattern: Optional[Literal[tuple(patterns.PATTERNS)]] = Field(None, description="What is sculpted: " + ", ".join(patterns.PATTERNS))  # type: ignore[valid-type]
    size_mm: Optional[float] = Field(None, ge=0.3, le=400, description="Size of one stone, plank or scale; with a picture, its longest side.")
    depth_mm: Optional[float] = Field(None, ge=0, le=10)
    way: Optional[Literal["both", "in", "out"]] = Field(None, description="in only carves, so the outside measures stay. out only raises.")
    fade_mm: Optional[float] = Field(None, ge=0, le=30, description="Width over which it dies out at the border of the zone.")
    turn: Optional[float] = Field(None, ge=-360, le=360, description="Degrees the drawing turns on the surface.")
    shift: Optional[list[float]] = Field(None, min_length=2, max_length=2, description="With a picture: millimetres it moves to the right and up from the middle of the zone.")
    invert: Optional[bool] = Field(None, description="With a picture: the background instead of the drawing.")


class ZoneArgs(ProjectId):
    zone: str = Field("", max_length=60, description="Id or name of a zone to change. Empty makes a new one.")
    name: str = Field("", max_length=60, description="What it is: handle, wall, base...")
    picks: Optional[list[Pick]] = Field(None, max_length=40, description="The faces of the zone, one pick after another. Replaces the ones it had.")
    add: Optional[list[Pick]] = Field(None, max_length=40, description="More picks over the ones it has (op remove takes faces away).")
    detail: Optional[Detail] = None
    image: str = Field("", max_length=1000, description="Path of a picture to put in relief on the zone: a logo, a drawing, a height map.")
    image_name: str = Field("", max_length=80, description="A picture the project already has, by the name its zones give.")
    smooth: bool = Field(False, description="Leave the zone smooth, whatever its material draws: a seat, a hole, a face that has to fit.")


class ZoneRemoveArgs(ProjectId):
    zone: str = Field(..., min_length=1, max_length=60)


class ReliefArgs(ProjectId):
    proposal: str = Field("", max_length=60, description="Only what this proposal changes. By default, everything that waits.")
    image: bool = Field(True, description="Return the picture: what rises in amber, what is carved in red.")
    view: Literal[tuple(VIEWS)] = Field("iso")  # type: ignore[valid-type]
    yaw: Optional[float] = Field(None, ge=-360, le=360)
    pitch: Optional[float] = Field(None, ge=-89, le=89)
    size: int = Field(800, ge=200, le=2000)
    region: Optional[list[float]] = Field(None, min_length=4, max_length=4, description="[x, y, z, radius] in millimetres: zoom on that spot.")


class DetailPartArgs(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000, description="STL, 3MF, OBJ or GLB on this PC.")
    pattern: Literal[tuple(patterns.PATTERNS)] = Field("rock")  # type: ignore[valid-type]
    side: Literal["all", "top", "front", "back", "left", "right", "sides"] = Field("sides", description="Where it goes. The bottom stays flat to print.")
    size_mm: float = Field(4.0, ge=0.3, le=60)
    depth_mm: float = Field(0.6, ge=0.05, le=10)
    way: Literal["both", "in", "out"] = "in"
    name: str = Field("", max_length=120)
    source_uri: str = Field("", max_length=400, description="Family address the part comes from.")


class ImagePartArgs(ProjectId):
    path: str = Field(..., min_length=1, max_length=1000, description="PNG, JPEG or WebP on this PC.")
    side: Literal["top", "front", "back", "left", "right", "sides"] = Field("front", description="sides: it goes round the part, centred at the front.")
    size_mm: Optional[float] = Field(None, ge=1, le=2000, description="Longest side of the picture on the part. Without it, the size that fits.")
    depth_mm: float = Field(0.8, ge=0.05, le=10)
    way: Literal["in", "out"] = "out"
    name: str = Field("", max_length=60)


class JobId(BaseModel):
    job_id: str = Field(..., min_length=1, max_length=64)


class SettingsArgs(BaseModel):
    changes: dict[str, Any] = Field(..., description="Keys: " + ", ".join(DEFAULT_SETTINGS))


def _scan(svc: Services, a: ScanArgs) -> dict[str, Any]:
    lib = svc.library(a.refresh)
    entries = lib["entries"]
    groups: dict[str, int] = {}
    for e in entries:
        groups[e["group"]] = groups.get(e["group"], 0) + 1
    if a.query:
        q = a.query.lower()
        entries = [e for e in entries if q in e["name"].lower() or q in e["group"].lower() or q in (e["path"] + "|" + e["inner"]).lower()]
    if a.group:
        entries = [e for e in entries if e["group"].lower() == a.group.lower()]
    if a.entry_id:
        entries = [e for e in entries if source_id(e["path"], e["inner"]) == a.entry_id]
    page = []
    for entry in entries[a.offset: a.offset + a.limit]:
        ident = source_id(entry["path"], entry["inner"])
        page.append({**entry, "id": ident, "uri": source_uri(ident)})
    return {"dirs": lib["dirs"], "missing": lib["missing"], "groups": groups, "count": len(entries), "offset": a.offset, "entries": page}


def _addressed_project(p: dict[str, Any]) -> dict[str, Any]:
    return {**p, "addresses": project_addresses(p)}


def _summary(p: dict[str, Any]) -> dict[str, Any]:
    return {"id": p["id"], "uri": project_uri(p["id"]), "name": p["name"], "source": p["source"].get("path"), "triangles": p["source"].get("triangles"),
            "materials": len(p.get("materials", {})), "size_mm": p.get("settings", {}).get("size_mm"),
            "results": {k: {"triangles": v.get("triangles_total"), "open_edges": v.get("open_edges")} for k, v in p.get("results", {}).items()}}


def _export(svc: Services, a: ExportArgs) -> dict[str, Any]:
    report = svc.export_result(a.project_id, a.result or "", a.folder, a.format)
    return {**report, "uri": export_uri(a.project_id, report["result"])}


def _compare(svc: Services, a: CompareArgs) -> dict[str, Any]:
    report, picture = svc.compare_projects(a.project_id, a.other_id or a.project_id, a.result, a.other_result, a.image)
    if picture is not None:
        report["_image"] = _img(picture)
    return report


def _set(svc: Services, a: SetArgs) -> dict[str, Any]:
    changes = {k: getattr(a, k) for k in PROJECT_SETTINGS if getattr(a, k, None) is not None}
    return _addressed_project(svc.update_project(a.project_id, name=a.name, settings=changes or None))


def _material_set(svc: Services, a: MaterialSetArgs) -> dict[str, Any]:
    changes = {}
    for k, v in a.materials.items():
        c = v.model_dump(exclude_none=True)
        if c.pop("no_enrich", False):
            c["enrich"] = None
        changes[k] = c
    p = svc.update_project(a.project_id, materials=changes)
    return {"id": p["id"], "materials": {k: {x: v[x] for x in ("recipe", "depth_mm", "invert", "smooth", "cutout", "steps", "enrich") if x in v} for k, v in p["materials"].items()}}


def _material_look(svc: Services, a: MaterialLookArgs) -> dict[str, Any]:
    info = svc.store.get(a.project_id)["materials"].get(a.material, {})
    return {"material": a.material, "panels": "texture | normal map | height map (white = raised, black = carved)",
            **{k: info.get(k) for k in ("recipe", "depth_mm", "texture", "normal_map", "atlas", "transparent", "share")},
            "_image": _img(svc.material_sheet(a.project_id, a.material, a.recipe))}


def _asset_quality(svc: Services, a: ProjectId) -> dict[str, Any]:
    path = svc.asset_file(a.project_id, "asset_quality.png")
    asset = svc.store.get(a.project_id)["results"]["asset"]
    return {"project_id": a.project_id, "source": asset["source"], "quality": asset["quality"],
            "map": "A = source, B = reduced. From left to right XZ, XY and YZ. Millimetres before export scaling.",
            "_image": _img(path.read_bytes())}


def _zone_set(svc: Services, a: ZoneArgs) -> dict[str, Any]:
    dump = lambda items: [p.model_dump(exclude_none=True) for p in items] if items else None
    zone = relief.set_zone(svc, a.project_id, ident=a.zone, name=a.name, picks=dump(a.picks), add=dump(a.add),
                           detail=a.detail.model_dump(exclude_none=True) if a.detail else None, smooth=a.smooth, image=a.image, image_name=a.image_name)
    return {"project_id": a.project_id, "zone": zone, "zones": [{"id": z["id"], "name": z["name"]} for z in svc.store.get(a.project_id)["zones"]]}


def _relief(svc: Services, a: ReliefArgs) -> dict[str, Any]:
    out = relief.view(svc, a.project_id, proposal=a.proposal)
    if a.image:
        yaw, pitch = VIEWS.get(a.view, VIEWS["iso"])
        out["_image"] = _img(relief.picture(svc, out["digest"], yaw=yaw if a.yaw is None else a.yaw, pitch=pitch if a.pitch is None else a.pitch,
                                            size=a.size, region=a.region))
    return out


def _detail_part(svc: Services, a: DetailPartArgs) -> dict[str, Any]:
    project = svc.create_project(a.path, name=a.name)
    if a.source_uri:
        record = svc.store.get(project["id"])
        record["source"]["uri"] = a.source_uri
        svc.store.save(record)
    picks = [{"mode": "side", "side": a.side, "angle": 50}] if a.side != "all" else [{"mode": "all"}, {"mode": "side", "side": "bottom", "angle": 20, "op": "remove"}]
    zone = relief.set_zone(svc, project["id"], name=patterns.LABELS[a.pattern].capitalize(), picks=picks,
                           detail={"pattern": a.pattern, "size_mm": a.size_mm, "depth_mm": a.depth_mm, "way": a.way})
    job = svc.start_sculpt(project["id"])
    return {"id": project["id"], "uri": project_uri(project["id"]), "name": project["name"], "zone": zone, "job_id": job["id"], "state": job["state"]}


def _image_part(svc: Services, a: ImagePartArgs) -> dict[str, Any]:
    zone = relief.set_zone(svc, a.project_id, name=a.name or Path(a.path).stem[:60], picks=[{"mode": "side", "side": a.side, "angle": 25}], image=a.path,
                           detail={**({"size_mm": a.size_mm} if a.size_mm else {}), "depth_mm": a.depth_mm, "way": a.way, "fade_mm": 0})
    return {"id": a.project_id, "zone": zone}


def _look(svc: Services, a: LookArgs) -> dict[str, Any]:
    data = svc.look(a.project_id, a.result, a.view, a.yaw, a.pitch, a.size, a.region, a.compare, a.wire)
    return {"project_id": a.project_id, "result": a.result, "view": a.view, "_image": _img(data)}


LINK_HEALTH = "phidias_link_health"

TOOLS: list[Tool] = [
    Tool(LINK_HEALTH, _d("Check the HTTP tool connection. Comprobar la conexión HTTP de herramientas.",
                         synonyms="sonda HTTP, salud del enlace"),
         Empty, ann(read_only=True), lambda svc, args: {"ok": True, "app": "phidias", "status": "ready"}),
    Tool("status", _d("What Phidias has: projects, library folders, whether Blender is available and the jobs running.", synonyms="estado"),
         Empty, ann(read_only=True), lambda s, a: s.status()),
    Tool("library_scan", _d("List the game models found in the library folders (and inside their zips), with the project already made from each.",
                            synonyms="biblioteca, modelos de juego, dioramas"), ScanArgs, ann(read_only=True), _scan, timeout_s=120, capped=False),
    Tool("project_list", _d("List sculpting projects, newest first.", synonyms="proyectos"), Empty, ann(read_only=True),
         lambda s, a: {"projects": [_summary(p) for p in s.store.list()]}),
    Tool("project_create", _d("Open a part to print or a game model as a project: reads its geometry and materials and guesses a recipe for each material.",
                              "A ZIP is unpacked inside the project. FBX and .blend are converted locally to GLB with Blender; the source stays unchanged.", "nuevo proyecto, importar modelo"),
         CreateArgs, ann(draft_safe=True), lambda s, a: _addressed_project(s.create_project(a.source, a.inner, a.name)), timeout_s=300),
    Tool("print_import", "Import a static pose by piece ID or path. Importa una pose estática por ID de pieza o ruta.\n"
         "Supply its hash and print size. Indica su huella y tamaño. Undo / Deshacer: print_import_undo.",
         PrintImportArgs, ann(draft_safe=True), lambda s, a: s.create_project(
             a.source, name=a.name, print_handoff=a.model_dump(exclude={"source", "name"}, exclude_none=True)), timeout_s=300),
    Tool("print_import_undo", "Withdraw or restore a print handoff. Retira o restaura un relevo de impresión.",
         PrintUndoArgs, ann(idempotent=True), lambda s, a: s.undo_print_import(a.project_id, a.restore)),
    Tool("print_check", "Measure edge incidence in the exported 3MF. Comprueba las aristas del 3MF exportado.",
         PrintCheckArgs, ann(read_only=True), lambda s, a: s.check_print(a.path), timeout_s=120),
    Tool("project_get", _d("A project: source, print settings, every material with its recipe and what its texture holds, and the results."),
         ProjectId, ann(read_only=True), lambda s, a: _addressed_project(s.project(a.project_id))),
    Tool("project_variant", _d("Fork a project with its model, print settings, material recipes and piece choices. The new project starts with fresh results.",
                               synonyms="crear variante de proyecto"),
         VariantArgs, ann(draft_safe=True), lambda s, a: _addressed_project(s.create_variant(a.project_id, a.name)), timeout_s=120),
    Tool("project_compare", _d("Compare two project meshes at a shared scale. Returns X, Y and Z dimensions in millimetres, triangle counts and recipe differences.",
                                synonyms="comparar variantes, comparar dimensiones"),
         CompareArgs, ann(read_only=True), _compare, timeout_s=120, capped=False),
    Tool("mesh_inspect", _d("Measure a project mesh before export: dimensions, vertices, triangles, boundary edges, non-manifold edges, winding conflicts and degenerate triangles.",
                             synonyms="inspeccionar malla, revisar antes de exportar"),
         InspectArgs, ann(read_only=True), lambda s, a: s.inspect_mesh(a.project_id, a.result), timeout_s=120),
    Tool("project_publish_memory", _d("Publish the project's title and existing result references to central memory.",
                                       "Returns the addresses published, queued, or refused.", "publicar proyecto en memoria"),
         ProjectId, ann(draft_safe=True, idempotent=True), lambda s, a: publish_project(s.project(a.project_id)), timeout_s=30),
    Tool("import_family_mesh", _d("Import an OBJ or GLB from a family file address as an editable project. The specified unit and orientation are retained as provenance.",
                                  synonyms="importar malla de la familia, abrir escaneo"),
         ImportMeshArgs, ann(draft_safe=True), lambda s, a: mesh_exchange.import_scan(s, **a.model_dump()), timeout_s=180),
    Tool("remodel_mesh", _d("Receive a mesh asset from a family app. Pins the asset revision and converts the geometry to millimetres and Z up."),
         ReceiveMeshArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: mesh_exchange.receive_mesh(s, a.model_dump(exclude_none=True)), timeout_s=180),
    Tool("family_delivery_get", _d("Recover a mesh receipt by its request ID."), DeliveryArgs, ann(read_only=True),
         lambda s, a: mesh_exchange.receipt_for(s, a.request_id)),
    Tool("result_send", _d("Send a mesh result directly to a family file project. Returns the new file address and keeps it with the result.",
                           synonyms="enviar malla, enviar resultado a la familia"),
         SendMeshArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: mesh_exchange.send_result(s, a.project_id, a.result, a.destination), timeout_s=300),
    Tool("project_set", _d("Change a project's name, print size, detail, triangle budget, ground block or plinth.", synonyms="tamaño, detalle, peana"),
         SetArgs, ann(draft_safe=True, idempotent=True), _set),
    Tool("material_look", _d("See a material: its texture, its normal map and the height map its recipe would carve (a picture).",
                             synonyms="ver material, mapa de alturas"), MaterialLookArgs, ann(read_only=True), _material_look, timeout_s=300, capped=False),
    Tool("material_set", _d("Change the recipe, depth, inversion or smoothing of one or more materials.", synonyms="receta, profundidad, relieve"),
         MaterialSetArgs, ann(draft_safe=True, idempotent=True), _material_set),
    Tool("zone_set", _d("Choose faces of the model by where they are and sculpt a detail on them, or leave them smooth.",
                        "Works on any part, textured or not. Picks take a point in millimetres, a flat face, a loose body or a side. "
                        "Use smooth for what has to fit. Look at it with relief_look before sculpt_start.",
                        "zona, textura en el mango, proteger una cara, grabar un logotipo"),
         ZoneArgs, ann(draft_safe=True, idempotent=False), _zone_set, timeout_s=120),
    Tool("zone_remove", _d("Take a zone away. Its faces go back to what their material says.", synonyms="quitar zona"),
         ZoneRemoveArgs, ann(draft_safe=True, idempotent=True), lambda s, a: relief.remove_zone(s, a.project_id, a.zone)),
    Tool("relief_look", _d("See the relief before sculpting it: millimetres out and in, size, volume and grams before and after.",
                           "With changes waiting in a proposal it shows only what they change. Takes seconds; nothing is written.",
                           "ver el relieve, prueba rápida, cuánto pesa"),
         ReliefArgs, ann(read_only=True), _relief, timeout_s=180, capped=False),
    Tool("part_detail", _d("Sculpt a pattern on a part for printing in one go: opens the file, covers its sides and starts the sculpt.",
                           "Returns the project and the job for job_status.", "poner textura de madera a una pieza, dar piedra"),
         DetailPartArgs, ann(draft_safe=True), _detail_part, timeout_s=300),
    Tool("image_on_part", _d("Put a picture in relief on a side of the model of a project.", synonyms="grabar un logotipo en una pieza, imagen en relieve"),
         ImagePartArgs, ann(draft_safe=True), _image_part, timeout_s=120),
    Tool("sculpt_start", _d("Sculpt the project in the background with its current recipes and settings. Returns a job id for job_status.",
                            "Replaces the previous sculpt of the project.", "esculpir, generar alta resolución"),
         ProjectId, ann(draft_safe=True), lambda s, a: s.start_sculpt(a.project_id)),
    Tool("remodel_plan", _d("The model taken apart into its pieces: each type of piece with how many there are, its size, its materials and what it will be rebuilt as.",
                            "Kinds: roof (hipped roof with real tiles, hip ridges and upturned eaves), body (a storey: posts, beams, recessed panels, lattices, a door), "
                            "block (bevelled slab or plinth following the piece's profile), lathe (turned piece from its profile: spires, columns), stairs, "
                            "organic (rounded figure), rock (quad subdivision preserving hard facets and terrain borders), "
                            "keep (the original piece cleaned into quads), drop.", "piezas, despiece"), ProjectId, ann(read_only=True), lambda s, a: s.remodel_plan(a.project_id)),
    Tool("remodel_set", _d("Choose what a type of piece is rebuilt as and with which parameters.", synonyms="cambiar pieza, tejas, vanos"),
         RemodelSetArgs, ann(draft_safe=True, idempotent=True), lambda s, a: s.remodel_set(a.project_id, {k: v.model_dump(exclude_none=True) for k, v in a.types.items()})),
    Tool("remodel_start", _d("Rebuild the model piece by piece in Blender with modelling operations and clean quads, using the game model only as the reference "
                             "for sizes and positions. Returns a job id. Result: a .blend (one object per piece, bevels as live modifiers) and an OBJ in quads.",
                             synonyms="remodelar, topología limpia, reconstruir"), RemodelStartArgs, ann(draft_safe=True), lambda s, a: s.start_remodel(a.project_id, a.direct, a.rounds, a.wish)),
    Tool("direct_start", _d("Let the family's vision model direct the sculpt: it looks at every material, decides recipe, depth, cut-outs and enrichment, "
                            "compares test sculpts with the original and the previous trial, and can request close-ups before deciding what to change. Returns a job id.",
                            "What it decided and why is kept in the project (director). Needs the vision model reachable (status.model).", "dirigir con IA, que lo decida el modelo, rehacer"),
         DirectArgs, ann(draft_safe=True), lambda s, a: s.start_direct(a.project_id, a.rounds, a.wish)),
    Tool("close_start", _d("Fuse the sculpt into one watertight solid. Returns a job id.",
                           "A sculpt with no open edge keeps every detail. Otherwise Blender thickens its loose sheets and remeshes it: detail finer than voxel_mm is lost. The sculpt stays available.", "cerrar malla, estanco, manifold"),
         CloseArgs, ann(draft_safe=True), lambda s, a: s.start_close(a.project_id, a.fill_interior, a.bridge_gap_mm, a.remesh)),
    Tool("split_start", _d("Cut the watertight solid into two printable parts. Set the plane and optional mating pegs. Returns a job id.",
                           synonyms="partir malla, dividir para imprimir, encajes"),
         SplitArgs, ann(draft_safe=True), lambda s, a: s.start_split(a.project_id, a.model_dump(exclude={"project_id"}))),
    Tool("asset_quality", _d("Inspect sampled distances in both directions, scale changes and UV problems on a prepared game asset.",
                             "The map and statistics are in source millimetres before baking. Not an exhaustive surface bound.",
                             "comparar mallas, pérdida de relieve, desviación"),
         ProjectId, ann(read_only=True), _asset_quality, capped=False),
    Tool("asset_start", _d("Turn the high-resolution result into a game asset with Blender: retopology to a clean low-poly mesh, automatic UVs, a tangent-space normal map "
                           "and an ambient-occlusion map baked from the high mesh, and glTF (.glb) and FBX files in metres with the base on the floor. Returns a job id.",
                           "Needs a sculpt (and the closed solid for the cleanest bake). The result is in result asset: model_look draws it, result_export writes the folder.",
                           "retopología, UV, bake, normales, oclusión, malla de juego, glTF, FBX, exportar a motor"),
         AssetArgs, ann(draft_safe=True), lambda s, a: s.start_asset(a.project_id, a.model_dump(exclude={"project_id"}))),
    Tool("job_status", _d("State of a job: queued, running (stage and progress), done (with result), cancelled or error."), JobId, ann(read_only=True),
         lambda s, a: s.job(a.job_id)),
    Tool("job_cancel", _d("Cancel a queued or running sculpt or directed sculpt. A running job stops at its next checkpoint and keeps the last completed sculpt."),
         JobId, ann(draft_safe=True), lambda s, a: s.cancel_job(a.job_id)),
    Tool("model_look", _d("See the model: the original, the sculpt or the closed solid, from any angle, zoomed on a region, or next to the original.",
                          "The picture is shaded from the geometry itself, so it shows what will be printed.", "ver modelo, render, comparar"),
         LookArgs, ann(read_only=True), _look, timeout_s=180, capped=False),
    Tool("result_export", _d("Write the STL (millimetres, base at z = 0) to a folder; by default a Phidias folder next to the source model.",
                             synonyms="exportar, STL, 3MF, guardar"), ExportArgs, ann(draft_safe=True),
         _export,
         timeout_s=300),
    Tool("project_delete", _d("Delete a project and its results (the source model is not touched)."), ProjectId, ann(destructive=True),
         lambda s, a: s.delete_project(a.project_id)),
    Tool("settings_get", _d("Defaults for new projects, the library folders and the Blender options."), Empty, ann(read_only=True),
         lambda s, a: s.settings.get()),
    Tool("settings_set", _d("Change settings (library_dirs is the list of folders with game models)."), SettingsArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: (s.settings.update(a.changes), setattr(s, "_library", None), s.settings.get())[2]),
    *SCAN_TOOLS,
]

TOOLS += CUT_TOOLS
TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def tool_catalog() -> list[dict[str, Any]]:
    return _catalog(TOOLS)


def call_tool(svc: Services, name: str, arguments: Optional[dict[str, Any]], caller: str = "agent") -> Any:
    return _call_tool(TOOLS_BY_NAME, svc, name, arguments)
