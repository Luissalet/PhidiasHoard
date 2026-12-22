# Phidias's Hoard — what it can and cannot do

App id `phidias`, service `phidias-hoard`, port 5251, MCP stdio bridge `mcp_server.py` (`material_look` and
`model_look` return MCP images). Connector preset: its own `faustus-plugin.json`.

## Can

- Crear una variante con `project_variant` a partir de `project_id` y un nombre opcional. Conserva el modelo, la escala, las recetas y las decisiones por pieza. Devuelve un nuevo proyecto con `variant_of` y direcciones de familia.
- Comparar dos mallas con `project_compare`. Elige `result`, `other_result` y, si pertenece a otro proyecto, `other_id`. La respuesta da las dimensiones de ambos lados en milímetros, la diferencia por eje, el recuento de triángulos y los cambios de materiales. Con `image: true` también devuelve una vista con encuadre común.
- Medir una malla del proyecto con `mesh_inspect` antes de exportar. Devuelve dimensiones, recuentos, bordes abiertos, aristas con más de dos caras, conflictos de orientación y triángulos degenerados. La calidad de los apoyos y las paredes finas se comprueba en el laminador.

- Skills shelf (`hoard_link/skills.py`, wired in `api/agent.py`): the `skills` block of `faustus-plugin.json` names the
  library skills this app wants (slugs `game-scenery-remodel`, `blender-asset-production`, `web-3d-asset-pipeline`,
  `verification-loop`, `studio-phidias-scenery` and `studio-figure-print-and-slice`, up to six). They are copied
  to `data/skills/`, appended to the agent instructions, served by `skills_list`, `skill_read` (slug, optional
  reference file), `skills_refresh`, `skills_library`
  (search the whole library) and `skills_assign` (put one on the shelf or take it off), returned as `skills` by
  `GET /api/agent/tools`, and offered as MCP prompts `skill-<slug>`. The button "Skills" opens the skills page
  (`/api/agent/skills/page`: what the app carries and why, the library with search, add, take away, read, refresh, and
  a form that writes a new skill into the library); choices live in `data/skills/choices.json`. Works from the copy
  with Faustus closed.
  `game-scenery-remodel` covers scenery. The posed-figure handoff uses `studio-figure-print-and-slice`.
  It leads from the closed mesh to a painted `orca` 3MF and a deposition check for multicolour slicing,
  with a standard one-colour 3MF for single-filament prints.
- Remodel (`remodel_plan`, `remodel_set`, `remodel_start`): split the model into connected pieces (position, size,
  profile = outline size at every height with corners, materials and texture repeats; equal shapes are one type),
  guess what each is, and build each in Blender (`remodel/blender_build.py`, with the Blender found or the `bpy`
  module) as quads: `roof` (fascia, concave slope, corner lift, half-round tiles shortened at the hips, hip ridges,
  quad soffit; params tiles, rows, concave, corner_lift, tile_radius, bevel), `body` (posts, beams at every level,
  one recessed panel per bay and band; zones panel/lattice/plain, bars, door_bay, post_section, post, beam,
  panel_depth, bays_x, bays_y), `block` (loft of the profile, bevel), `lathe` (profile revolved; segments, flutes,
  sides = prism with the piece's own corners and phase, a ring keeps its hole), `sweep` (box sections along the
  piece's long side, smooth = sections added on a curve), `tiled` (the piece kept, half-round tiles laid down the
  sloped faces of its tile material, cut where those faces end), `stairs` (steps, axis, flip), `keep` (original
  welded, triangles joined to quads, bevel), `drop`. The `keep` and `tiled` builders complete broad planar outer
  borders that look like a missing face. Set `cap: 0` to keep the original border. A piece whose builder fails falls back to `keep`.
- Fit before build (`remodel/pieces.py`): each piece is measured in its own frame (tightest yaw) and gets `fits`
  {rect, round, shell, sweep, tiled}; `allowed` only lists builders whose shape it has. `rect` also needs every face
  on the loft of its outlines (ground with relief is not a block). A square piece missing the sides the game culled
  is completed by symmetry (`completed`). `polar` = sides, phase, radii, hole; `sections` = sweep stations; `roof` =
  measured eaves (lift, level stretch, fascia, slope line) used by the roof builder unless concave or corner_lift
  are given. `tiled` is only guessed for a piece that sheds outward, stands above the ground and has a tiling
  texture. When the mapping and texture have clear horizontal repeats, the proposed roof and wall parameters
  use them to count tiles, bays and lattice bars. Saved choices take precedence.
- Texture into topology: `heights.texel_levels` turns each texture into a few height steps per texel; `keep`,
  `tiled`, `sweep` and two-level `block` pieces replace every quad whose UVs lie square on the texture with a quad
  grid cut where the height changes (cuts doubled for a sloped wall, texels merged below 0.22 mm, face borders stay
  at zero, bevel limited by weight to the piece's own corners). `emboss: 0` turns it off per type; materials with
  recipe flat or drop and baked atlases are left out; depth is the material's depth_mm.
- `organic` (a figure: irregular piece with one texture of its own, not an atlas, 40+ triangles; always allowed from
  12 triangles): one plain subdivision, then Catmull-Clark (`level` 1-4, by edge length, capped at 60k faces), every
  triangle ends as quads, vertices moved along their normal by the texture's height blended between texels (depth
  limited to 3 % of the piece's size). `keep` pieces whose drawn surface is mostly triangles or turned mappings use
  the same fine grid without the rounding.
- Rock and terrain (`rock`): SIMPLE subdivision converts triangles into quads without rounding original ridges or
  capping terrain borders. `level` 1-4, `emboss` 0 disables painted relief. Irregular pieces with explicit material
  words rock/stone/iwa/terrain are proposed as rock before the figure heuristic; saved choices take precedence.
- Wing/sheet thickness: `thickness_mm` 0-5 (default 0) for `organic`, `rock` and `keep`, in both the studio and
  `remodel_set`. Open pieces receive a centred shell and quad rims after subdivision/relief; closed pieces stay
  unchanged. Normal offsets stay bounded at folded tips; branching edges are split into separate surface fans.
  Explicit thickness bypasses automatic exterior caps. `remodel.json` records thickness, boundary and remaining
  branching-edge counts. Folded or intersecting source surfaces can still leave branching junctions.
- Remodel direction (`remodel_start` with `direct`, `rounds`, `wish`): the vision model sees contact sheets of the
  piece types and their textures, chooses kind and params per type (only allowed kinds, params clamped), the remodel
  is built, it looks at it next to the original and may redo; its log is `project.remodel_director`. Output in `data/projects/<id>/remodel/`: `remodel.blend` (object per piece in
  collections by kind, bevel modifiers live), `remodel.obj` (modifiers applied, quads), `remodel.json` (verts,
  quads, tris, n-gons per object). `model_look` with `result: remodel` draws the edges (`wire`); `result_export`
  copies the .blend and .obj.

- List the game models in the library folders (`library_scan`: OBJ, Collada, GLB, glTF, FBX and `.blend`, loose or inside zips; one
  entry per scene, richest format first; `query`, `group`, `limit`, `offset`; `groups` counts per top folder).
- Open a model as a project (`project_create`): geometry welded and turned Z up, materials with their pictures, a
  recipe guessed per material (shadow planes, flames and glows removed; water and glass flat; normal map when there is
  one; steps for stair textures; relief for everything else; cut-out for textures with see-through parts).
  - OBJ: MTL found even when `mtllib` names a file that is not there; texture paths with backslashes or in subfolders;
    materials named after their picture.
  - Collada: scene transforms, `triangles`/`polylist`/`polygons`, effect → sampler → surface → image chains, Y or Z up.
  - glTF/GLB: node transforms, the UV set each texture names (baked scenes keep the atlas in `TEXCOORD_1`/`_2`), base
    colour and normal pictures embedded or beside the file.
  - Baked atlases are recognised (a texture on a secondary UV set, or a big picture mostly empty with every UV inside
    it) and never read as tiling textures.
- Show a material (`material_look`): texture, normal map and the height map a recipe would carve.
- Recipes (`material_set`; `"*"` = every material): `normal`, `relief`, `depth`, `lines`, `steps`, `flat`, `crown`, `drop`, `auto`;
  `depth_mm`, `invert`, `smooth`, `cutout`, `steps` (edges per tile, 0 = counted from the texture).
- Solid crowns (`crown`, `engine/foliage.py`): leaves drawn on flat or crossed sheets. Groups the sheets that stand
  around one axis into a crown, reads from their painted part how far it reaches in every direction at every height
  (directions no sheet shows are filled from their neighbours), fills that volume and takes its closed surface, with
  leaf-sized bumps `depth_mm` deep. It is the first guess for see-through materials named like leaves, trees or bushes.
  `results.sculpt.crowns` gives volume, size and open or non-manifold edges, and `held` false for a crown that no
  other part reaches.
- Estimated relief (`depth`) uses the local model folder `depth_model` and optional `depth_python` for Torch and
  Transformers. It runs on CPU and saves the estimated map in the project's `depth-maps` folder.
- Added detail (`material_set` with `enrich: {pattern, size_mm, depth_mm}`, `no_enrich` removes it): rock, cracks,
  cobble, bricks, planks, tiles, bark, ripples, flutes, carved wood, scales and moss, at real size in millimetres.
  Flutes follow the shaft and tiles follow the slope,
  on top of any recipe; the mesh is refined enough to draw the pattern.
- Direction by the vision model (`direct_start` with optional `rounds` and `wish`): reads the materials from pictures,
  sets recipe, depth, cut-out, steps and enrich per material, sculpts a test inside `director_faces`, looks at it
  next to the original and the previous trial. It can request close-ups by material or coordinates before giving
  its verdict, and redoes the trial up to `director_rounds` before the final sculpt. Its
  answers are clamped (depths, sizes, no normal recipe without a normal map, no cut-out on atlases). The project keeps
  `director` (model, wish and the log of each step with verdict, notes and changes) and `what` per material.
  `job_cancel` cancels a queued sculpt or directed sculpt or stops it at the next checkpoint. The last completed
  sculpt stays available.
  Model: the family's vision model through Hoard Link, or `llm_url`/`llm_model` in settings.
- Print settings (`project_set`): `size_mm` (longest side), `min_edge_mm`, `tolerance_mm`, `max_faces`, `ground`,
  `base_mm`, `plinth` (none, rect, round), `plinth_margin_mm`, `plinth_name`, `plinth_socket_mm`,
  `plinth_socket_depth_mm`, `normal_cutoff_mm`, `sheet_mm`. Blender cuts the inscription and circular recess
  on a plinth extension outside the model's footprint.
- Sculpt in the background (`sculpt_start`, `job_status`): adaptive refinement that never opens the mesh, triangle
  budget shared evenly (longest edges first), relief from height maps or from normal maps integrated on the mesh,
  stairs, cut-outs with thickness, ground block and plinth. Result: STL in millimetres, a mesh for the 3D view, a
  picture, measures, triangle counts and open-edge count.
- Fuse the sculpt into one watertight solid (`close_start`): with no open edge its bodies join in seconds and keep every
  detail; otherwise Blender does it, with thickness for loose sheets, voxel remesh,
  sealed cavities filled by default (`fill_interior`, `cavities_filled` in the result) and open edges counted afterwards.
- Game asset (`asset_start`, then `job_status`): from the closed solid (else the sculpt) Blender builds a light mesh,
  unwraps it and bakes the maps. Retopology `method` `quadriflow` (clean quads, `target_faces` of them; a mesh over 400k
  triangles is first collapsed to that for speed; when QuadriFlow fails the job falls back to `decimate` and says so in
  `notes`) or `decimate` (edge collapse to triangles). UVs: Smart UV Project (`uv_angle`, default 66 degrees). Bake:
  Cycles on the CPU, a tangent-space normal map and an ambient-occlusion map (`texture_px` 256-8192, `ao_samples`),
  looking for the high mesh within `cage_pct` of the size above the low one. Output in `data/projects/<id>/asset/`:
  `asset.glb` (glTF binary, both maps inside, occlusion read from the standard slot), `asset.fbx` (normal map embedded)
  and `asset_normal.png`, `asset_ao.png` (`formats` picks glb/fbx). Longest side `size_m` metres (default 1), base at
  z = 0, centred. The report has faces, quads, triangles, method, UV coverage, occlusion range and `size_m`. `model_look`
  with `result: asset` draws it; `result_export` with `result: asset` copies the files into a `<name> asset` folder.
  `asset_quality` returns the comparison PNG and the figures in `results.asset.quality`. Before baking, Blender
  samples up to 8192 vertices plus 8192 points distributed by triangle area in each direction and measures
  the distance to the nearest point on the other surface. A is the source and B is the reduced mesh. The map
  and mean, 95th percentile, peak coordinates, maximum and size changes use source millimetres before scaling.
  These estimates can miss small features. UV counts flag collapsed, invalid and out-of-range triangles.
  `GET /api/projects/{pid}/asset/asset_quality.png` downloads the comparison separately from the game files.
  A new sculpt (or a new close, when the asset came from it) discards the asset. The studio has the Asset de juego view,
  the Preparar asset form and the downloads.
- Take a figure apart for printing (`cut_*`, page `/cut.html`, code in `phidias_hoard/cut/`). `cut_open` makes one clean
  solid of any mesh (welds, turns, closes holes, joins overlapping shells and, when that is not enough, rebuilds the surface
  from its winding number; `notes` says what it did) and runs `cut_suggest`: geodesic rings from the thickest place find
  necks and roots of limbs, places that only come apart together share a `group`, and each says the support it saves.
  A cut is a plane (`scope` limb or through) or a closed line on the surface (`cut_path` follows creases; `flatness`).
  `cut_ring` measures a place without changing anything. `cut_change` adds, moves, turns off and removes cuts and sets
  joints (peg, dowel, magnet, pin of 1.75 filament, ball, none), bed, clearance, marks and names; `cut_undo` goes back.
  `cut_make` cuts, checks that the parts slide in without touching, turns each one to need least support and packs the beds:
  in `made.cuts`, `held` means that it is still joined somewhere else and `miss` that it does not touch the figure.
  `cut_look` shows the figure, the parts or a bed; `cut_export` writes a 3MF per bed, an STL per part and the assembly page;
  `cut_print` sends the beds to the family's print queue. Needs the `manifold3d` package.
- Look at any result (`model_look`): `before`, `sculpt`, `closed` or `asset`; named views or any yaw/pitch; `region`
  `[x, y, z, radius]` in print millimetres; `compare` puts the original next to it.
- Export (`result_export`): the STL into a `Phidias` folder next to the source model, or the folder given.
- Print handoff (`print_import`): snapshot a frozen GLB by Hub `piece_id` or local path, verify its SHA-256, retain its source reference and pose name, set the print size and keep an already-solid base. Freeze animated or skinned inputs before import. `print_import_undo` withdraws or restores that project and its results. Closing retains the remesher's indexed vertices and checks edge incidence, winding and degenerate faces before publishing. Set `bridge_gap_mm` on `close_start` to join nearby detached bodies to the main solid with 2 mm bridges. Check the reported spans and inspect the resulting silhouette. `print_check` reports the topology measurements on the exported 3MF. Use the slicer and physical checks for supports and printability.
  `format: "3mf"` retains per-face materials in new sculpts. `split_start` cuts a watertight solid on a plane
  with optional peg diameter, depth and clearance. Export `result: "split"` for the two STL parts and their 3MF.
- Studio UI with the same handlers: library, projects, 3D view of the three results, material list with thumbnails,
  recipe and depth per material, the picture of each recipe, job progress, download and save buttons, settings.

## Cannot

- Invent a new rock shape or an anatomical wing volume: `rock` subdivides the original facets, and thickness is a shell.
  It does not fuse intersecting shells or disconnected parts, or guarantee a printable solid.
- Model a texture into pieces rebuilt by `roof`, `body`, `lathe` and `stairs`. The steps come from how light each
  texel is, so painted shading reads as relief.
- Infer missing faces with an irregular border or where the remaining geometry does not identify an exterior side.

- Read FBX, `.blend`, `.smd` or engine-native formats (they have to be converted to one of the four formats).
- Invent relief a texture does not hold: plain colours stay flat; a baked atlas without normal maps gives coarser
  relief than the original textures would.
- Rebuild the inside of buildings. Solid crowns are for the sculpt: the remodel by pieces keeps the sheets.
- Keep detail finer than the voxel size in the watertight solid.
- Recognise stairs by shape: the steps recipe is chosen by material name, by the model or by hand.
- Direct a sculpt without a reachable vision model.
- Calculate how strong a joint is: the cutter only looks at the room there is and at whether the parts go in.
- Add supports or slice. The 3MF assigns materials to faces. It cannot derive separate material volumes from a surface.
- Undo a sculpt: each sculpt replaces the previous result of the project.
- Bake colour: the game asset has a neutral grey material with a normal map and an occlusion map. The FBX carries only
  the normal map (the occlusion map is a PNG beside it). It does not fix a mesh's open borders or make several materials.

## Where things are

- `phidias_hoard/engine/`: `meshio.py` (loaders, atlas detection, zips), `heights.py` (height maps from textures,
  step patterns, sampling, detail pyramids), `surface.py` (normal maps integrated on the mesh), `refine.py` (adaptive
  refinement), `sculpt.py` (the pipeline, ground block, sheets, plinth), `recipes.py` (guesses and the material
  picture), `patterns.py` (added detail), `preview.py` (pictures), `export.py` (STL, PLY, viewer buffers), `finish.py` + `blender_close.py` (the
  watertight solid), `asset.py` + `blender_asset.py` (the game asset).
- `phidias_hoard/director.py` (the model's direction), `llm.py` (the vision model client).
- `phidias_hoard/services.py` (library, projects, the job worker), `agent_tools.py` (the catalogue), `api/` (routes),
  `static/` (the studio), `store.py` (projects on disk).
- Data: `data/settings.json`, `data/projects/<id>/` (`project.json`, unpacked zip in `src/`, `sculpt.stl`,
  `closed.stl`, viewer meshes and pictures), `data/mcp-token`.
- Tests: `tests/test_engine.py`, `tests/test_app.py`, `tests/test_asset.py`.

## App Dock

La guarda de peticiones es la común de la familia, con la regla del App Dock: una navegación enmarcada (`iframe`/`frame`, solo GET) desde un origen de Faustus conocido pasa; los orígenes ajenos y los marcos `embed`/`object` se rechazan.

Las direcciones de familia abren proyectos, entradas de biblioteca, materiales y resultados concretos. `library_scan` devuelve `uri` e `id` por entrada y permite buscar por `entry_id`. `project_get` devuelve las direcciones en `addresses`; `result_export` devuelve la dirección del resultado. El estudio muestra elementos relacionados en la memoria central a partir del nombre guardado del proyecto.

`project_publish_memory` guarda en la memoria central el nombre y dirección del proyecto y las direcciones de los resultados disponibles. Devuelve las entradas publicadas, pendientes de envío y rechazadas.

`import_family_mesh` abre un OBJ o GLB por dirección de familia. `remodel_mesh` recibe un activo con revisión, unidad, eje vertical y orientación de ejes, lo convierte a milímetros con Z vertical y devuelve la referencia del proyecto editable. `family_delivery_get` recupera el resultado por identificador de entrega.

`result_send` envía un STL, OBJ, GLB, FBX o 3MF disponible al proyecto de archivos indicado en `destination`. Devuelve la dirección y revisión del archivo. `project_get` conserva el recibo en `family_exports`.

## Detalle en cualquier pieza

`part_detail` abre un STL, 3MF, OBJ o GLB, cubre sus lados con un dibujo y lanza el esculpido. Para elegir dónde: `project_create`, `zone_set` y `relief_look`. Las zonas se dicen con `picks`: un punto `at` en milímetros de la pieza (su esquina más baja es 0, 0, 0) con `mode` `surface`, `plane`, `facing` o `body`, o un lado con `{"mode": "side", "side": "front"}`. `way: "in"` talla sin cambiar las medidas de fuera. `smooth: true` deja lisa una zona que tiene que encajar. `image` pone una imagen en relieve; `image_on_part` lo hace en un paso: sin `size_mm` elige el tamaño que cabe, y con `side: "sides"` la imagen rodea la pieza, centrada delante.

Cuando una zona da toda la vuelta (`side: "sides"` en una maceta, un pomo o una caja), el dibujo sigue el contorno y cierra sin costura. Una imagen puesta sobre una zona con dibujo no lo borra: el dibujo sigue alrededor.

`relief_look` devuelve en segundos la imagen (ámbar lo que sale, rojo lo que se talla), los milímetros y los gramos, sin escribir nada. Míralo antes de `sculpt_start`.

En modo propuesta, `zone_set`, `zone_remove`, `material_set`, `project_set` y `remodel_set` esperan sobre la pieza hasta que la persona los conserva o los descarta.
