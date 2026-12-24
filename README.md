# Phidias's Hoard

Sculpting studio for 3D printing: it puts real detail on any part and turns low-poly game scenery into high-resolution models. [Español](README.es.md)

![Phidias's Hoard](app-icon.png)

## What it is

Sculpting studio of the Hoard family. It opens the parts you print (STL, 3MF) and sculpts on the faces you choose a
material or a picture, with depths in millimetres and without touching the faces that have to fit. It also opens
low-poly scenery taken from games and turns it into a high-resolution model: the relief that the game only draws in its textures (cracks, joints between blocks, steps,
the lines of a column, roof tiles) is carved into the mesh, at the size you are going to print and in millimetres.

## What it does

- **Zones on any part.** Click a face of an STL, a 3MF or a textured model and sculpt wood, stone, brick, scales or another of the twelve patterns there. You choose the size, the depth, the turn, the edge and whether it goes inwards (the outside measures do not change), outwards or both. On a part that goes round, the pattern follows it and closes without a seam. A smooth zone protects what has to fit. On screen they are the **Zones** card of the open project.
- **Pictures in relief.** Drop a drawing, a logo or a height map on the part and it comes out in relief, at its size in millimetres. It can go round the part, and the pattern that was there goes on around it. **Add a picture** in a zone does the same without dropping.
- **The relief before sculpting.** **Relief** shows in seconds what is raised and what is carved over the part, with its measures, volume and printed weight before and after.
- **Proposals.** What an agent proposes is seen over the part and kept, discarded or undone change by change. They wait in **Proposed changes**, above the zones. **Open a file** in the library opens a model from this computer, and **Cut** and **Scans** in the top bar open their pages.
- **Figures of a character, a place or an object.** When sculpting or remodelling with AI, **Choose from the world** writes how somebody or something of a world of the family looks at the moment of the story you pick. Under the viewer, **What it shows** says it of the part, and warns when a later chapter leaves it behind.
- **Cut for printing.** Opens a figure (STL, 3MF, OBJ, PLY, GLB, glTF or DAE) and proposes where to cut it: necks, wrists, tails, the root of each limb and whatever does not fit the bed, with the support each cut removes.
  - Add your own cuts with the **ring**, which goes to the thinnest place of the limb you click, or with a **line** that follows the creases of the surface. A cut moves and tilts on the figure itself and affects only its limb or the whole figure.
  - Each cut has its joint: peg, loose dowel, magnet, 1.75 mm filament, ball joint or glue. Phidias measures the room there is, chooses size and shape, leaves the clearance, engraves a number on both faces and checks that the parts go in without touching.
  - The parts are seen opened, together or on their beds, lying the way that needs least support. You get a 3MF per bed, an STL per part and an assembly page, or they go to the family's print queue. The colours of the file stay.
- **Project variants.** Fork the open project in **Results** to try other recipes, piece choices or print settings. The variant opens immediately, starts with its own results and links back to its source project.
- **Mesh comparison.** Use **Compare** to view the current mesh and another project's mesh, or the original, in the same isometric frame. The report lists X, Y and Z dimensions in millimetres and highlights recipe differences.
- **Mesh inspection.** Use **Inspect mesh** before exporting to see dimensions, vertex and triangle counts, boundary edges, non-manifold edges, winding conflicts and degenerate triangles.
- **Project navigation.** Filter the project list by name. Family addresses load the requested project first, and the studio puts the 3D view first on narrow screens.

- **Scans** (`/scan.html`): open the scan of a real object (PLY, OBJ, GLB, STL, 3MF or an XYZ point cloud, also inside a ZIP) and
  get a closed piece at its real size. The steps are removing the table, removing loose pieces, smoothing the noise without rounding
  edges, completing by symmetry, closing holes, a flat base, a watertight mesh and reducing triangles. Each step can be switched off
  or adjusted, says in millimetres what it did, and shows on the model with before and after on either side of a curtain or with what
  it moved painted on. If it picks the wrong table, mark three points; pieces are removed or kept by clicking them.
  - **Scale**: two points of the piece and what they really measure, or a coin, set the size for every step and every file.
  - What the scanner did not see is closed following the surface around it, with a limit on how far it may swell, and from the other
    half of the object when it is symmetrical.
  - The piece downloads as 3MF, STL, GLB or PLY (the last two with the scan's colours) or opens as a project to sculpt.
- **Remodelling** (the main way of working): the game model is taken apart into its pieces and each one is built
  again with Blender modelling operations, aiming for quads and using the original as the reference for sizes and
  positions. Hipped roofs get real half-round tiles, hip ridges, a concave slope and upturned eaves. Storeys get
  posts, beams and a recessed panel, lattice or door in each bay. Turned pieces (spires, columns) are lathed from
  the piece's own profile, as a round, as a prism with the sides the piece has
  or as a ring with its hole. Slabs and plinths follow their profile with bevels. Beams and hip ridges follow their
  own line, straight or curved. Stairs get real steps. Other pieces can be kept and cleaned up. A roof with curved
  eaves can be rebuilt to that measured curve and completed underneath. A roof with a platform or hatch can keep
  its shape and get tiles along its slopes. Retained pieces and tiled roofs can close an outer side when its border forms a simple, flat and wide loop (covering at least 80 % of the piece on both axes of that plane); a retained piece with an explicit thickness skips it. Set **Completar lado ausente** to 0 in the piece controls or use
  `cap: 0` in `remodel_set` to leave the border open. Selected builders model
  what the textures draw (panels, frames, bands, joints) into the faces. On aligned quads, the grid follows the texels
  where the height changes, raised and sunk in steps. Triangles and turned mappings can use a fine grid of quads
  (crowns, brackets, ornaments). Figures the game made of flat facets (statues, animals) can be rounded into a
  surface of small quads carrying feathers, eyes and folds drawn in the texture. Shape checks restrict builders
  such as blocks, hipped roofs and turned pieces to suitable pieces. The family's
  vision model can choose what each type is and its parameters, look at the result next to the original and correct it
  (**Remodelar con IA**). Pieces of the same shape are one type. You choose what each type is and its parameters
  (tiles per side, bays, bars, segments). When a tiled texture has a clear repeat, Phidias
  uses its mapping to suggest how many tiles, bays and bars to build. The result is a `.blend` with separate objects
  and live bevel modifiers, and an OBJ with the modifiers applied. The studio reports quads, triangles and n-gons.
  The 3D view and pictures can show the remodelled mesh's own edges.
- **Library**: point it at the folders where you keep game models. It lists OBJ (with its MTL and textures),
  Collada (`.dae`), GLB, glTF, FBX and `.blend` files, including those in ZIP archives, grouped by folder. Loose files are grouped by library group, folder and base name, and the files inside each ZIP by their inner folder and base name; a folder named `OBJ` (any letter case) counts as its parent folder in both cases. A loose file hides any archived entry of the same group with the same base name, even from another folder. The format
  priority is GLB, glTF, Collada, OBJ, FBX, then `.blend`.
- **Project**: opening a model reads its geometry and materials and guesses a recipe for each material. For a ZIP,
  Phidias extracts the folder containing the selected model, including its subfolders, into the project. If that path
  ends in `/obj` (case-insensitive), it extracts the parent folder. If the model is at the ZIP root, it extracts the
  whole archive. Entries that would escape the extraction directory are skipped. Loose sources stay where they are.
- **Recipes per material**
  - *Normal map*: when the game ships a usable one, the relief is integrated from it on the mesh itself, so it works with
    tiling textures, mirrored halves and baked atlases alike.
  - *Relief*: what the texture draws darker than its surroundings is carved (joints, cracks, flutes) and its light
    and dark areas become soft bumps. Small tiling textures are enlarged so a one-pixel line becomes a groove with
    sloped walls. Baked atlases keep their original resolution and use local contrast.
  - *Estimated relief* (`depth`): estimate relative relief from colour with a local Depth Anything V2 model.
    It processes up to 24 regions, largest first, and skips very small ones. The material's depth sets the amplitude.
  - *Lines only*, *flat* (water, glass, plain colours) and *remove* (shadow planes, flames, glows).
  - *Steps*: a ramp whose texture draws steps becomes real steps, with level treads and risers, as many as the
    texture draws (or the number you give).
  - *Solid crown*: trees and bushes drawn on flat or crossed sheets become closed volumes with the outline of their
    sheets and leaf-sized bumps. The result gives their volume, says whether they are closed and which ones nothing
    holds up.
  - *Cut out by transparency*: fences, railings, grass and grilles lose what the texture leaves see-through and
    the remaining sheets can be thickened for printing.
  - Depth in millimetres, inversion and smoothing per material where the recipe supports them. The material
    preview shows the texture, normal map and the recipe's estimated height map.
- **Added detail**: a retained material can take sculpted detail its texture does not hold, laid by real
  size in millimetres whatever the UVs are: rock, cracks, cobbles, bricks, planks, roof tiles, bark, ripples and
  column flutes, carved wood, scales and moss. Flutes follow the shaft and tiles follow the roof slope.
- **Directed by the model**: one button hands the sculpt to the family's vision model. It looks at every material and
  says what it is, chooses recipe, depth, cut-outs and added detail, and compares each test with the original and
  the previous trial. It can ask for close-ups of a material or an area before deciding whether to redo the sculpt.
  You can tell it in words what you want. What it decided and why stays with the project.
- **Sculpting** (the other way: displacement on a dense triangle mesh): the mesh is refined only where the relief needs it, down to the finest detail you ask for (0.2 to
  0.3 mm for filament, 0.1 mm for resin), inside a triangle budget. When the detail does not fit, it coarsens evenly
  and reports the achieved detail. Refinement shares cuts along neighbouring edges to avoid opening seams.
  Use **Cancelar trabajo** in the progress bar to stop a sculpt or directed sculpt at its next checkpoint.
  Phidias keeps the last finished sculpt.
- **Ground block**: the faces that look up with nothing below them can be closed into a block with a solid base.
  Use Blender to engrave a name on a rectangular or round plinth and to cut a circular figure recess with the
  diameter and depth you set in millimetres.
- **Watertight solid** (**Cerrar malla**) takes the sculpt. With no open edge, its bodies join in seconds and every
  detail stays. Otherwise it uses Blender in the background to thicken loose
  sheets, remesh by voxels and count open edges. It fills sealed cavities by default and keeps passages that open to the outside. Turn off
  **Rellenar cavidades al cerrar** to leave the cavities. Disconnected bodies can remain separate. Use
  `close_start` with a positive `bridge_gap_mm` to join nearby bodies with 2 mm bridges and inspect the reported spans.
- **Game asset**: turns the high-resolution result (the closed solid when there is one, else the sculpt) into a
  light mesh for a game engine, with Blender in the background. It uses QuadriFlow for quads and falls back to
  edge-collapse decimation, which you can also select. It generates UVs and bakes a tangent-space normal map and
  an ambient-occlusion map. Choose the sculpt or closed solid as the source, the target face count, map resolution,
  occlusion samples and size. Export GLB (both maps included), FBX or both, in metres with the base on the floor.
  The maps are also saved as PNG.
  In **Compare surfaces**, inspect distances in both directions between the source (A) and the reduced mesh (B),
  changes in dimensions and triangles with invalid, collapsed or out-of-range UVs. The downloadable comparison
  map uses millimetres before the game export scale. Its circles mark the largest sampled distances. Small details
  can fall between samples.
- **3D view and pictures**: view the original, remodel, sculpt, closed solid and game asset in the browser.
  `model_look` returns a picture shaded from the geometry, from a chosen angle, zoomed on a spot or alongside the
  original.
- **STL** in millimetres with the base at z = 0. Download it or save it in the export folder (`export_dir` in
  `settings_set`). The default is `Phidias` next to the source for local files and `exports/` under the data
  directory for Hub pose handoffs.
- **Print files**: the studio downloads a 3MF with the sculpt's saved face materials. A watertight solid splits in
  seconds on an X, Y or Z plane, with optional mating pegs where there is room and adjustable clearance. Download both STL parts or a 3MF
  with the two parts laid out separately. The agent API also exports a one-colour 3MF of the closed solid.

## Connection with Faustus and Hoard Hub

**Family addresses.** Projects, library sources, materials and results have stable addresses in `faustus-plugin.json`. Copy the address from the project heading, result bar or material preview. A family link opens and highlights the exact item, with a way back to the list if it is missing. **Related across the family** uses the stored project name to look for related items in central memory. The model direction log also opens family links through the shared opener.

The manifest's `x-knowledge` block tells the family's central memory what this app knows: the kinds it writes (`project`, `export`); the events it emits (`phidias.export.completed`). See the Hub's docs/KNOWLEDGE.md.

Use **Publish to central memory** to share the project title and links to its available results. The studio reports which entries were published and which are queued.

Use **Import from the family** to open an OBJ or GLB from a family file address. Select the model's unit, up axis and handedness to keep its physical size and orientation in the studio. The resulting editable project keeps a link to the source file.

Use **Send to the family** on a result, or **Send parts to the family** for split pieces, to publish the file to a family file project. The studio keeps an **Open sent file** link with the result.

The plugin declares production handoffs for remodelled scenery and closed figure meshes. The checks cover views,
orientation, dimensions and print contacts. The **Faustus** button opens the shared copilot panel. Set
`HOARD_COPILOT=0` to hide the panel and launcher.

`faustus-plugin.json` (id `phidias`) registers the app as a Faustus plugin. Hoard Hub starts it on demand, using
port 5251 by default, and checks `GET /api/health`. The stdio MCP bridge (`mcp_server.py`) reads
`GET /api/agent/tools` and sends Bearer-authenticated requests to `POST /api/agent/call` with `name` and `arguments`.
`material_look` and `model_look`
return pictures as MCP images. Use `GET /api/status` for the library folders, Blender availability,
and the status of jobs and the vision model.

For print handoffs, supply a frozen GLB to `print_import` by `piece_id` or by absolute `source` path with `source_ref`.
Supply `source_sha256`, `pose`, `size_mm` and `solid_base` in either case. The station reads piece IDs with its own
credential registered at the order Hub (`HOARD_HUB_URL`). `print_import_undo` withdraws or restores the import.
`print_check` takes the `path` of an exported 3MF and reports open and non-manifold edges, winding conflicts
and degenerate triangles.

| Group | Tools |
| --- | --- |
| Scans | `scan_open`, `scan_list`, `scan_get`, `scan_set`, `scan_measure`, `scan_look`, `scan_export`, `scan_sculpt`, `scan_delete` |
| Library and projects | `status`, `library_scan`, `project_list`, `project_create`, `project_get`, `project_set`, `project_delete` |
| Zones and relief | `zone_set`, `zone_remove`, `relief_look`, `part_detail`, `image_on_part` |
| Materials | `material_look`, `material_set` |
| Sculpting and remodelling | `sculpt_start`, `remodel_plan`, `remodel_set`, `remodel_start`, `direct_start` |
| Solid, asset and print files | `print_import`, `print_import_undo`, `print_check`, `close_start`, `split_start`, `asset_start`, `result_export` |
| Cut for printing | `cut_open`, `cut_list`, `cut_get`, `cut_size`, `cut_suggest`, `cut_ring`, `cut_path`, `cut_change`, `cut_make`, `cut_look`, `cut_export`, `cut_print`, `cut_printers`, `cut_undo`, `cut_job`, `cut_delete` |
| Jobs and views | `job_status`, `job_cancel`, `model_look` |
| Settings | `settings_get`, `settings_set` |

Phidias carries the family procedures its work needs (remodelling game scenery, Blender asset production, 3D for the web, verifying a result). When Phidias has local copies of its family skills, they appear in the agent instructions and as MCP prompts. Use
`skills_list` and `skill_read` to list and read them, `skills_refresh` to update the copies, and `skills_library` and
`skills_assign` to search the library or change which skills Phidias carries. The **Skills** button opens the
management page at `/api/agent/skills/page`, where you can also write a new skill.

Remodel also offers `rock`: quad subdivision preserving the original hard facets and open terrain borders
(`level` 1-4; `emboss: 0` disables painted relief). Explicit rock/stone/iwa/terrain material words keep irregular
rocks out of figure smoothing. Saved choices take precedence. In the studio piece controls or `remodel_set`,
`organic`, `rock` and `keep` accept `thickness_mm` (0-5 mm, default 0): centred shells with quad rims for open pieces.
Folded tips use bounded normal offsets and branching fans get separate rims. The thickness step leaves closed
pieces alone. It follows the source geometry and leaves separate parts and intersecting shells in place.

## Run

Use Python 3.11 or later.

Windows:

```powershell
git clone https://github.com/Luissalet/PhidiasHoard.git
cd PhidiasHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m phidias_hoard   # http://127.0.0.1:5251
```

Linux and macOS:

```sh
git clone https://github.com/Luissalet/PhidiasHoard.git
cd PhidiasHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m phidias_hoard   # http://127.0.0.1:5251
```

Open http://127.0.0.1:5251 for the studio in Spanish. The launcher prints the actual address and leaves the
browser closed by default. Use `--browser` to open it, `--no-browser` to keep it closed and `--host` to change the
bind address.

- `PHIDIAS_PORT` or `--port` selects the preferred port. If another program occupies it, the launcher tries a free
  port unless `PORT_STRICT=1`.
- `PHIDIAS_DATA_DIR` or `--data-dir` moves the data from `data/`. `PHIDIAS_ALLOWED_HOSTS` adds a comma-separated
  list of allowed hosts.
- Blender is detected automatically. Set its executable in **Ajustes** or with `PHIDIAS_BLENDER` (`BLENDER` is also
  supported). Remodelling can also use an available `bpy` module.
- For a custom MCP setup, `PHIDIAS_URL` selects the local HTTP endpoint and `PHIDIAS_TOKEN_FILE` or `PHIDIAS_TOKEN`
  supplies Phidias's credential. Set `PHIDIAS_BRIDGE_AUTOSTART=0` to stop the bridge from launching the app.
- Install the `dev` extra with `.venv\Scripts\pip install ".[dev]"` to get pytest. Run
  `.venv\Scripts\python -m pytest`.

For **Estimated relief**, put the [Depth Anything V2 Small weights](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf)
in a local folder and select it in **Ajustes**. Install the optional `depth` dependencies with `.venv\Scripts\pip install ".[depth]"`
or specify an existing Python with Torch and Transformers in **Ajustes**. `PHIDIAS_DEPTH_MODEL` and
`PHIDIAS_DEPTH_PYTHON` supply defaults when those settings are blank. Inference runs locally on CPU.

## Limits

- USDZ scans are not read: export them as GLB, OBJ or PLY. Loose photos of an object are not either: a mesh or a point cloud is needed.
- The bottom of a deep hollow the scanner did not see (the inside of a jug) is closed where the data end.
- Opening an FBX or `.blend` requires Blender. Phidias converts the scene to GLB in the background and keeps it in the
  project folder so it can reopen without conversion. The original is left unchanged.
- Texture-based relief depends on the source texture. Plain colours give no relief in the `relief` recipe, and a
  baked atlas without normal maps can give less detail than the original textures.
- A sculpt with open edges loses detail finer than the voxel size when it is closed. Check supports and printability in the slicer.
- The game asset has no colour map: it uses a neutral grey material. The FBX embeds the normal map. The occlusion map travels in the glTF
  and as a PNG.
- Leaves and tree cards stay sheets, with thickness when enabled.

## Project layout

| Path | Contents |
| --- | --- |
| `phidias_hoard/engine/` | Relief, sculpting, refinement, ground block, watertight solid, split, game asset and STL/3MF export |
| `phidias_hoard/cut/` | Taking figures apart: solid, sections, proposals, joints, beds and assembly page |
| `phidias_hoard/scan/` | Reading scans, cleaning steps, scale and their page |
| `phidias_hoard/remodel/` | Piece detection and Blender rebuild into quads |
| `phidias_hoard/api/`, `phidias_hoard/agent_tools.py`, `phidias_hoard/static/` | Web API, agent tools and the interface |
| `phidias_hoard/hoard_link/` | Shared Hoard family code |
| `mcp_server.py`, `faustus-plugin.json` | MCP bridge and plugin manifest |
| `tests/` | Test suite |
| `data/` | Projects, results and the MCP token |

## Licence

MIT, see `LICENSE`. Third-party notices are in `THIRD_PARTY_NOTICES.md`.

The read-only `phidias_link_health` tool returns the app ID and its HTTP status with an authenticated, argument-free call without consulting project files or rendering engines.
