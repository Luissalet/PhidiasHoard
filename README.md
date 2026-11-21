# Phidias's Hoard

Sculpting studio that turns low-poly game scenery into high-resolution models for 3D printing. [Español](README.es.md)

![Phidias's Hoard](app-icon.png)

## What it is

Sculpting studio of the Hoard family. It opens low-poly scenery taken from games and turns it into a high-resolution
model for 3D printing: the relief that the game only draws in its textures (cracks, joints between blocks, steps,
the lines of a column, roof tiles) is carved into the mesh, at the size you are going to print and in millimetres.

## What it does

- **Remodelling** (the main way of working): the game model is taken apart into its pieces and each one is built
  again in Blender with modelling operations, in clean quads, using the original only as the reference for sizes and
  positions. Hipped roofs get real half-round tiles, hip ridges, a concave slope and upturned eaves; storeys get
  posts, beams and a recessed panel, lattice or door in every bay; turned pieces (spires, columns) are lathed from
  the piece's own profile, as a round, as a prism with the sides the piece has (a hexagonal ring stays hexagonal)
  or as a ring with its hole; slabs and plinths follow their profile with bevels; beams and hip ridges follow their
  own line, straight or curved; stairs get real steps; anything else is kept as the original piece cleaned into
  quads. A roof whose eaves are curved in the game model is rebuilt with that curve, measured, and whole even when
  the game left out the sides nobody sees; a roof with more to it than four slopes (a platform, a hatch) keeps its
  shape and gets the tiles laid down its slopes. Retained pieces and tiled roofs can complete a missing planar outer
  side when its border spans the piece. What the textures draw (panels, frames, bands, joints) is modelled
  into the faces: each quad becomes a grid that follows the texels where the height changes, raised and sunk in
  steps; on triangles and on textures that sit turned on the face it goes in on a fine grid of quads instead
  (crowns, brackets, ornaments). Figures the game made of flat facets (statues, animals) are rounded into a soft
  surface of small quads that carries what their texture draws: feathers, eyes, folds. A piece is only offered the builders its shape really fits, so sloping ground is never turned into a
  block or a roof. The family's vision model can choose what each type is and its parameters, look at the result
  next to the original and correct it ("Remodelar con IA"). Pieces of the same shape are one type: you choose what each type
  is and its parameters (tiles per side, bays, bars, segments). When a tiled texture has a clear repeat, Phidias
  uses its mapping to suggest how many tiles, bays and bars to build. The result is a `.blend` with one object per piece
  and the bevels as live modifiers, and an OBJ in quads. The 3D view and the pictures draw the mesh's own edges.
- **Library**: point it at the folders where you keep game models. It lists OBJ (with its MTL and textures),
  Collada (`.dae`), GLB, glTF, FBX and `.blend` files, including those in ZIP archives, grouped by folder. A scene that comes in several formats
  appears once, in the richest one.
- **Project**: opening a model reads its geometry and materials and guesses a recipe for each material. Zips are
  unpacked inside the project; everything else is read where it is.
- **Recipes per material**
  - *Normal map*: when the game ships one, the relief is integrated from it on the mesh itself, so it works with
    tiling textures, mirrored halves and baked atlases alike.
  - *Relief*: what the texture draws darker than its surroundings is carved (joints, cracks, flutes) and its light
    and dark areas become soft bumps. Pixel-art textures of 8 to 128 pixels are enlarged first so a one-pixel line
    becomes a groove with sloped walls. Baked atlases are read island by island.
  - *Estimated relief* (`depth`): estimate relative relief from color with a local Depth Anything V2 model.
    Each atlas island is processed separately and the material's depth sets the amplitude.
  - *Lines only*, *flat* (water, glass, plain colours) and *remove* (shadow planes, flames, glows).
  - *Steps*: a ramp whose texture draws steps becomes real steps, with level treads and risers, as many as the
    texture draws (or the number you give).
  - *Cut out by transparency*: fences, railings, leaves and tree cards lose what the texture leaves see-through and
    the rest gets thickness so it prints.
  - Depth in millimetres, inversion and smoothing per material. A picture shows the texture, the normal map and the
    height map each recipe would carve before you sculpt.
- **Added detail**: on top of any recipe a material can take sculpted detail its texture does not hold, laid by real
  size in millimetres whatever the UVs are: rock, cracks, cobbles, bricks, planks, roof tiles, bark, ripples and
  column flutes, carved wood, scales and moss. Flutes follow the shaft and tiles follow the roof slope.
- **Directed by the model**: one button hands the sculpt to the family's vision model. It looks at every material and
  says what it is, chooses recipe, depth, cut-outs and added detail, and compares each test with the original and
  the previous trial. It can ask for close-ups of a material or an area before deciding whether to redo the sculpt.
  You can tell it in words what you want. What it decided and why stays with the project.
- **Sculpting** (the other way: displacement on a dense triangle mesh): the mesh is refined only where the relief needs it, down to the finest detail you ask for (0.2 to
  0.3 mm for filament, 0.1 mm for resin), inside a triangle budget; when the detail does not fit, it coarsens evenly
  and says so. Neighbouring triangles always agree on their cuts, so the surface never opens.
  Use **Cancel job** in the progress bar to stop a sculpt or directed sculpt at its next checkpoint.
  Phidias keeps the last finished sculpt.
- **Ground block**: the faces that look up with nothing below them are closed into a solid block down to a base, so
  terrain prints without supports underneath. A rectangular or round plinth can have an engraved name and a
  circular figure recess with the diameter and depth you set in millimetres. Engraving and the recess use Blender.
- **Watertight solid**: one button fuses everything into a single closed solid with Blender in the background
  (thickness for loose sheets, voxel remesh) and checks that no edge is left open. It fills sealed cavities left
  by the remesh while keeping passages that are open to the outside. Disable **Fill cavities** to keep the raw remesh.
- **Game asset**: turns the high-resolution result (the closed solid when there is one, else the sculpt) into a
  light mesh for a game engine, with Blender in the background. Retopology with QuadriFlow (clean quads; edge-collapse
  decimation when it cannot, or when you choose it), automatic UVs, and a tangent-space normal map and an
  ambient-occlusion map baked from the high mesh. It writes glTF (`.glb`, both maps inside) and FBX in metres with
  the base on the floor, plus the maps as PNG. You set the face count, map resolution, occlusion samples and size.
- **3D view and pictures**: original, sculpt, closed solid and game asset in the browser; pictures shaded from the geometry
  itself, from any angle, zoomed on a spot, or next to the original.
- **STL** in millimetres with the base at z = 0, downloaded or saved in a `Phidias` folder next to the source model.
- **Print files**: import a pinned pose with its print size and solid base, and check the topology of the exported 3MF. Export a 3MF with the sculpt's material assignments. Split a watertight solid on an X, Y or Z
  plane, optionally with mating pegs. Download both STL parts or a 3MF with the two parts laid out separately.

## Connection with Faustus and Hoard Hub

Declares production handoffs for remodelled scenery and closed figure meshes. The checks cover views, orientation, dimensions and print contacts.

`faustus-plugin.json` (id `phidias`) registers the app as a Faustus plugin: Hoard Hub starts it on demand on port 5251 and checks `/api/health`. The same operations the buttons use are available to assistants through MCP (`mcp_server.py`, stdio), with pictures of materials and models so they can judge the relief they ask for. Tools by group:

For print handoffs, `print_import` accepts a piece ID or a local GLB path, with its SHA-256. The station reads piece IDs with its own credential registered at the order Hub (`HOARD_HUB_URL`).

| Group | Tools |
| --- | --- |
| Library and projects | `status`, `library_scan`, `project_list`, `project_create`, `project_get`, `project_set`, `project_delete` |
| Materials | `material_look`, `material_set` |
| Sculpting and remodelling | `sculpt_start`, `remodel_plan`, `remodel_set`, `remodel_start`, `direct_start` |
| Solid, asset and print files | `print_import`, `print_import_undo`, `close_start`, `split_start`, `asset_start`, `result_export` |
| Jobs and views | `job_status`, `job_cancel`, `model_look` |
| Settings | `settings_get`, `settings_set` |

Phidias also takes from the family's skill library the procedures its work needs (remodelling game scenery, Blender asset production, 3D for the web, verifying a result) and hands them to connecting agents: they are named in what the agent reads on connecting, read with `skills_list` and `skill_read`, and offered as prompts. They are copies kept with the app. The **Skills** button opens the page where you choose them, search the library, add or remove skills, and write a new one.

Remodel also offers `rock`: quad subdivision preserving the original hard facets and open terrain borders
(`level` 1-4; `emboss: 0` disables painted relief). Explicit rock/stone/iwa/terrain material words keep irregular
rocks out of figure smoothing. Saved choices take precedence. In the studio piece controls or `remodel_set`,
`organic`, `rock` and `keep` accept `thickness_mm` (0-5 mm, default 0): centred shells with quad rims for open pieces.
Folded tips use bounded normal offsets, branching fans get separate rims, and closed pieces are unchanged.
This retains the source shape; it does not generate new edge flow, fuse parts or resolve shell intersections.

## Run

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m phidias_hoard
```

It listens on http://127.0.0.1:5251. Data lives in `data/` (`PHIDIAS_DATA_DIR` to move it). Blender is found by itself
(or set its path in Ajustes). Tests: `python -m pytest`.

For **Estimated relief**, put the [Depth Anything V2 Small weights](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf)
in a local folder and select it in Settings. Install the optional `depth` dependencies with `pip install ".[depth]"`
or point Settings at an existing Python with Torch and Transformers. Inference runs locally on CPU.

## Limits

- Opening an FBX or `.blend` requires Blender. Phidias converts the scene to GLB in the background and keeps it in the
  project folder so it can reopen without conversion. The original is left unchanged.
- The relief comes from what the textures hold. A flat colour gives nothing, and a baked atlas without normal maps
  gives less than the game's original textures would.
- The watertight solid loses detail finer than its voxel size.
- The game asset carries a normal map and an occlusion map, not a colour map: the material is a neutral grey.
  The FBX embeds the normal map; the occlusion map travels in the glTF and as a PNG.
- Leaves and tree cards stay flat sheets with thickness: they are not turned into volumes.

## Project layout

| Path | Contents |
| --- | --- |
| `phidias_hoard/engine/` | Relief, sculpting, refinement, ground block, watertight solid, split, game asset and STL/3MF export |
| `phidias_hoard/remodel/` | Piece detection and Blender rebuild into quads |
| `phidias_hoard/api/`, `static/` | Web API, agent tools and the interface |
| `phidias_hoard/hoard_link/` | Shared Hoard family code |
| `mcp_server.py`, `faustus-plugin.json` | MCP bridge and plugin manifest |
| `tests/` | Test suite |
| `data/` | Projects, results and the MCP token |

## Licence

MIT, see `LICENSE`. Third-party notices are in `THIRD_PARTY_NOTICES.md`.
