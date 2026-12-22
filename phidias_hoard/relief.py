"""The relief before it is sculpted: what the recipes and the zones of a project do to its surface, in millimetres and
grams, in a second or two. The same code shows what a proposal changes and keeps or takes back each of its changes."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Optional

import numpy as np
from PIL import Image

from .engine import export, heights, preview, sculpt as sculpting, weight, zones
from .errors import PhidiasError
from .hoard_link import fam_proposals
from .hoard_link.fam_proposals import MISSING
from .hoard_link.ids import new_ulid

FACES = 260_000                              # triangles of a trial: enough to see the relief, quick enough to try things
MATERIAL = ("recipe", "depth_mm", "invert", "smooth", "cutout", "steps", "enrich")
OUT, IN, STILL = (236, 160, 60), (206, 84, 74), (222, 205, 180)
SETTING_NAMES = {"size_mm": "Lado mayor", "min_edge_mm": "Detalle más fino", "tolerance_mm": "Tolerancia", "max_faces": "Presupuesto de triángulos",
                 "ground": "Suelo macizo", "base_mm": "Grosor bajo el suelo", "plinth": "Peana", "plinth_margin_mm": "Margen de la peana",
                 "plinth_name": "Nombre grabado", "plinth_socket_mm": "Alojamiento", "plinth_socket_depth_mm": "Fondo del alojamiento",
                 "normal_cutoff_mm": "Corte del mapa de normales", "sheet_mm": "Grosor de láminas"}
KEY_NAMES = {"recipe": "receta", "depth_mm": "profundidad", "invert": "invertir", "smooth": "suavizado", "cutout": "recorte", "steps": "escalones",
             "enrich": "detalle añadido", "detail": "detalle", "name": "nombre", "picks": "forma", "pattern": "dibujo", "size_mm": "tamaño", "way": "sentido",
             "fade_mm": "borde", "turn": "giro", "kind": "construcción", "params": "parámetros", "image": "imagen"}


# ---------------------------------------------------------------------------------------------------- the document
def document(svc, pid: str) -> Optional[dict[str, Any]]:
    try:
        project = svc.store.get(pid)
    except PhidiasError:
        return None
    given = project.get("settings") or {}
    settings = {**{k: v for k, v in vars(sculpting.SculptSettings.from_dict(given)).items()}, **given}       # what is not said is its default
    return {"name": project["name"], "settings": settings,
            "materials": {name: {k: m.get(k) for k in MATERIAL if m.get(k) is not None} for name, m in project.get("materials", {}).items()},
            "pieces": {key: {k: v for k, v in t.items()} for key, t in ((project.get("remodel") or {}).get("types") or {}).items()},
            "zones": copy.deepcopy(project.get("zones") or [])}


def _into(target: dict, parts: tuple[str, ...], value: Any) -> None:
    for part in parts[:-1]:
        target = target.setdefault(part, {})
    if value is MISSING:
        target.pop(parts[-1], None)
    else:
        target[parts[-1]] = value


def apply(svc, ref, value) -> None:
    project, parts = svc.store.get(ref.id), ref.parts
    head, rest = parts[0], parts[1:]
    if head == "name" and not rest:
        project["name"] = str(value or project["name"])
    elif head == "settings" and len(rest) == 1:
        _into(project.setdefault("settings", {}), rest, value)
    elif head == "materials" and len(rest) >= 2:
        if rest[0] not in project["materials"]:
            raise LookupError(f"The project has no material «{rest[0]}».")
        _into(project["materials"][rest[0]], rest[1:], value)
    elif head == "pieces" and rest:
        _into(project.setdefault("remodel", {}).setdefault("types", {}), rest, value)
    elif head == "zones":
        listed = project.setdefault("zones", [])
        if not rest:
            project["zones"] = [] if value is MISSING else value
        else:
            at = next((i for i, z in enumerate(listed) if z["id"] == rest[0]), None)
            if len(rest) > 1:
                if at is None:
                    raise LookupError(f"The project has no zone {rest[0]}.")
                if rest[1:] == ("@after",):
                    zone = listed.pop(at)
                    after = next((i + 1 for i, z in enumerate(listed) if z["id"] == value), 0)
                    listed.insert(after, zone)
                else:
                    _into(listed[at], rest[1:], value)
                    listed[at].setdefault("detail", None)
            elif value is MISSING:
                if at is not None:
                    listed.pop(at)
            elif at is not None:
                listed[at] = {**value, "id": rest[0]}
            else:
                after = next((i + 1 for i, z in enumerate(listed) if z["id"] == ref.after), 0 if ref.after is None else len(listed))
                listed.insert(after, {**value, "id": rest[0]})
    else:
        raise ValueError(f"{ref.path} cannot be changed.")
    svc.store.save(project)
    if parts == ("settings", "size_mm") and not fam_proposals.rehearsing() and not svc.store.is_apart():
        svc.refresh_before(ref.id)


def label(doc: Any, path: str) -> str:
    parts = fam_proposals.split_path(path)
    if parts[0] == "settings":
        return SETTING_NAMES.get(parts[1] if len(parts) > 1 else "", "Ajustes de impresión")
    if parts[0] == "materials" and len(parts) > 1:
        return f"{parts[1]}, {KEY_NAMES.get(parts[2], parts[2])}" if len(parts) > 2 else parts[1]
    if parts[0] == "pieces" and len(parts) > 1:
        return f"Piezas de tipo {parts[1]}"
    if parts[0] == "zones":
        zone = next((z for z in (doc or {}).get("zones") or [] if len(parts) > 1 and z["id"] == parts[1]), None)
        name = f"Zona «{zone['name']}»" if zone else "Zona"
        return f"{name}, {KEY_NAMES.get(parts[-1], parts[-1])}" if len(parts) > 2 else name
    return {"name": "Nombre"}.get(parts[0], parts[0])


def proposals(data_dir, services, tools, call) -> fam_proposals.Proposals:
    store = fam_proposals.Proposals(data_dir, app="phidias", ctx=services, sandbox=lambda svc: svc.store.apart())
    store.kind("project", load=document, apply=apply, label=label, title=lambda svc, pid: svc.store.get(pid)["name"], url=lambda pid, path: f"/#/project/{pid}")

    def things(name, arguments, result):
        return [f"hoard://phidias/project/{arguments['project_id']}"] if arguments.get("project_id") else []

    store.tools(tools, call=call, things=things,
                rehearse={"project_set", "material_set", "remodel_set", "zone_set", "zone_remove", "project_get", "remodel_plan", "relief_look"})
    return store


# ---------------------------------------------------------------------------------------------------- zones
def zone_of(project: dict, ident: str) -> Optional[dict]:
    return next((z for z in project.get("zones") or [] if z["id"] == ident or z["name"].casefold() == ident.casefold()), None)


def keep_picture(svc, pid: str, path: str) -> str:
    """Copy a picture into the project and return its name there."""
    from PIL import Image

    source = Path(path).expanduser()
    if not source.is_file():
        raise PhidiasError("not_found", f"No existe la imagen {path}.")
    raw = source.read_bytes()
    name = hashlib.sha256(raw).hexdigest()[:20] + ".png"
    target = svc.store.dir(pid) / "images" / name
    if not target.is_file():
        try:
            image = Image.open(source)
            image.load()
        except Exception as exc:
            raise PhidiasError("invalid", f"No se pudo leer la imagen: {exc}", "Usa PNG, JPEG o WebP.") from exc
        image.thumbnail((1600, 1600))
        target.parent.mkdir(exist_ok=True)
        image.convert("RGBA").save(target)
    return name


def picture_heights(path: Path, invert: bool = False) -> np.ndarray:
    """0..1 per pixel. A drawing over a plain background gives the drawing; a photograph or a height map gives its light."""
    from PIL import Image
    from scipy import ndimage

    px = np.asarray(Image.open(path).convert("RGBA"), np.float32) / 255
    alpha, light = px[..., 3], px[..., :3] @ np.array([0.299, 0.587, 0.114], np.float32)
    rim = np.concatenate([alpha[0], alpha[-1], alpha[:, 0], alpha[:, -1]])
    edge = np.concatenate([light[0], light[-1], light[:, 0], light[:, -1]])
    if (rim < 0.5).mean() > 0.5:
        h = alpha
    elif (np.abs(edge - np.median(edge)) < 0.06).mean() > 0.7:            # plain background, whatever its colour
        h = np.abs(light - np.median(edge))
        h = np.clip(h / max(float(np.percentile(h, 99.5)), 0.05), 0, 1)
    else:
        h = light * alpha
    h = ndimage.gaussian_filter(1 - h if invert else h, 0.8)
    return np.clip(h, 0, 1).astype(np.float32)


def _picture_size(svc, project: dict, picks: list, image: str) -> float:
    surface = surface_of(svc, project)
    scale = _scale(svc, project, surface.scene)
    sel = surface.faces_of(picks, scale)
    if not sel.any():
        raise ValueError("no face of the part matches those picks")
    with Image.open(svc.store.dir(project["id"]) / "images" / image) as drawing:
        wide, tall = drawing.size
    return zones.fitting(zones.lie(surface, sel, (surface.scene.P - surface.scene.P.min(0)) * scale, surface.scene.face_areas())["room"], wide, tall)


def set_zone(svc, pid: str, *, ident: str = "", name: str = "", picks: Optional[list] = None, add: Optional[list] = None, detail: Any = None,
             smooth: bool = False, image: str = "", image_name: str = "") -> dict[str, Any]:
    project = svc.store.get(pid)
    listed = project.setdefault("zones", [])
    zone = zone_of(project, ident) if ident else None
    if ident and zone is None:
        raise PhidiasError("not_found", f"No hay ninguna zona «{ident}».", "Zonas: " + (", ".join(z["name"] for z in listed) or "ninguna"))
    try:
        if zone is None:
            if not picks:
                raise ValueError("a new zone needs picks, for example [{\"mode\": \"side\", \"side\": \"front\"}]")
            zone = {"id": new_ulid(), "name": "", "picks": [], "detail": None}
            listed.append(zone)
        if picks:
            zone["picks"] = [zones.clean_pick(p) for p in picks]
        zone["picks"] = zone["picks"] + [zones.clean_pick(p) for p in add or []]
        if name or not zone["name"]:
            zone["name"] = " ".join((name or f"Zona {len(listed)}").split())[:60]
        if image or image_name:
            if image_name and not (svc.store.dir(pid) / "images" / Path(image_name).name).is_file():
                raise ValueError("that picture is not in the project")
            old = zone.get("detail") or {}
            detail = {**(old if old.get("pattern") == "image" else {}), **(detail or {}), "pattern": "image",
                      "image": Path(image_name).name if image_name else keep_picture(svc, pid, image)}
        if detail:
            old = zone.get("detail") or {}
            base = old if detail.get("pattern", old.get("pattern")) == old.get("pattern") else {}
            if detail.get("pattern") == "image" and not (detail.get("size_mm") or base.get("size_mm")):
                detail = {**detail, "size_mm": _picture_size(svc, project, zone["picks"], detail["image"])}
            zone["detail"] = zones.clean_detail({**base, **detail})
        elif smooth:
            zone["detail"] = None
        picked = faces_of(svc, project, zone["picks"])
    except ValueError as exc:
        raise PhidiasError("invalid", str(exc)) from exc
    if not picked["count"]:
        raise PhidiasError("invalid", "Ahí no hay ninguna cara.", "Elige otro punto u otro lado.")
    svc.store.save(project)
    return {**zone, "area_mm2": picked["area_mm2"], "triangles": picked["count"]}


def remove_zone(svc, pid: str, ident: str) -> dict[str, Any]:
    project = svc.store.get(pid)
    zone = zone_of(project, ident)
    if zone is None:
        raise PhidiasError("not_found", f"No hay ninguna zona «{ident}».")
    project["zones"] = [z for z in project["zones"] if z is not zone]
    svc.store.save(project)
    return {"removed": zone}


def surface_of(svc, project: dict) -> zones.Surface:
    cache = svc.__dict__.setdefault("_surfaces", OrderedDict())
    pid = project["id"]
    scene = svc.scene(pid)
    found = cache.get(pid)
    if found is None or found.scene is not scene:
        found = cache[pid] = zones.Surface(scene)
        while len(cache) > 3:
            cache.popitem(last=False)
    return found


def _scale(svc, project: dict, scene) -> float:
    return svc._settings_of(project).size_mm / max(float(scene.extents.max()), 1e-9)


def faces_of(svc, project: dict, picks: Iterable[dict]) -> dict[str, Any]:
    surface = surface_of(svc, project)
    scale = _scale(svc, project, surface.scene)
    try:
        sel = surface.faces_of([zones.clean_pick(p) for p in picks], scale)
    except ValueError as exc:
        raise PhidiasError("invalid", str(exc)) from exc
    ids = np.nonzero(sel)[0].astype("<u4")
    return {"count": int(len(ids)), "area_mm2": round(float(surface.scene.face_areas()[sel].sum()) * scale * scale, 1), "ids": ids}


def scene_of(svc, project: dict):
    """The scene with its zones painted and the recipe of every material: what the sculpt takes."""
    listed = project.get("zones") or []
    recipes = {name: sculpting.MaterialRecipe.from_dict(m) for name, m in project["materials"].items()}
    if not listed:
        return svc.scene(project["id"]), recipes
    surface = surface_of(svc, project)
    folder = svc.store.dir(project["id"]) / "images"
    details = {z["detail"]["image"]: z["detail"].get("invert", False) for z in listed if (z.get("detail") or {}).get("pattern") == "image"}

    def picture(name: str):
        path = folder / Path(name).name
        return picture_heights(path, details.get(name, False)) if path.is_file() else None

    scene, found = zones.painted(surface, listed, _scale(svc, project, surface.scene), picture)
    for mat in scene.materials[len(surface.scene.materials):]:
        recipes[mat.name] = sculpting.MaterialRecipe(recipe="flat", enrich=found.get(mat.name))
    return scene, recipes


# ---------------------------------------------------------------------------------------------------- the trial
def _trial(svc, project: dict, faces: int) -> dict[str, Any]:
    kept = svc.__dict__.setdefault("_trials", OrderedDict())
    doc = [project["source"], project["settings"], {n: {k: m.get(k) for k in MATERIAL} for n, m in project["materials"].items()}, project.get("zones") or [], faces]
    key = hashlib.sha256(json.dumps([project["id"], doc], sort_keys=True, default=str).encode()).hexdigest()[:20]
    if key in kept:
        kept.move_to_end(key)
        return kept[key]
    st = sculpting.SculptSettings.from_dict({**project["settings"], "max_faces": min(faces, int(project["settings"].get("max_faces", faces)))})
    st.size_mm = svc._settings_of(project).size_mm
    scene, recipes = scene_of(svc, project)
    for recipe in recipes.values():                        # the estimated relief takes minutes: a trial draws the usual one
        if recipe.recipe == "depth":
            recipe.recipe = "relief"
    made = sculpting.sculpt(scene, recipes, st)
    P, F = sculpting.assemble(made, st, moved=False)
    kept[key] = {"key": key, "base": made.base, "moved": made.moved, "P": P, "F": F, "info": made.info}
    while len(kept) > 6:
        kept.popitem(last=False)
    return kept[key]


def pending(svc, pid: str, proposal: str = "") -> list[dict[str, Any]]:
    store = getattr(svc, "proposals", None)
    if store is None:
        return []
    ids = [proposal] if proposal else [p["id"] for p in store.list(uri=f"hoard://phidias/project/{pid}")["proposals"]]
    return [c for i in ids for c in store.get(i)["changes"] if c["status"] == "pending" and c["op"] != "call"]


def _changed(svc, pid: str, changes: list[dict]) -> dict[str, Any]:
    with svc.store.apart():
        for c in changes:
            ref = fam_proposals.Ref(c["uri"], "project", pid, c["path"], c["op"], (c.get("position") or {}).get("after"), c)
            try:
                apply(svc, ref, MISSING if c["op"] == "delete" else c["after"])
            except (LookupError, ValueError):
                continue
        return svc.store.get(pid)


def view(svc, pid: str, *, proposal: str = "", only: Optional[list[str]] = None, zone: Optional[dict] = None, faces: int = FACES) -> dict[str, Any]:
    """The relief of a project, or what waits over it: measures and grams before and after, and the mesh with how far each
    point goes. ``only`` keeps some of the waiting changes; ``zone`` is a zone being tried out, not kept anywhere."""
    from scipy.spatial import cKDTree

    now = svc.store.get(pid)
    waiting = pending(svc, pid, proposal)
    shown = [c for c in waiting if only is None or c["id"] in only]
    then = _changed(svc, pid, shown) if shown else now
    if zone:
        then = copy.deepcopy(then)
        listed = then.setdefault("zones", [])
        at = next((i for i, z in enumerate(listed) if z["id"] == zone["id"]), None)
        if at is None:
            listed.append(zone)
        else:
            listed[at] = zone
    after = _trial(svc, then, faces)
    use = {k: svc.settings[k] for k in ("filament", "infill", "walls")}
    delta = after["moved"]
    comparing = then is not now
    if comparing:
        before = _trial(svc, now, faces)
        ratio = 1.0
        if len(before["base"]) and len(delta):
            wide = np.ptp(after["base"], axis=0).max(), np.ptp(before["base"], axis=0).max()
            ratio = float(wide[1] / max(wide[0], 1e-9))      # another print size: the same place of the model
            delta = delta - before["moved"][cKDTree(before["base"]).query(after["base"] * ratio)[1]]
        flat = before["P"].copy()
        flat[:len(before["base"])] = before["base"]
        first = weight.measures(before["P"], before["F"], use, walled=weight.skin(flat, before["F"]))
    base = after["P"].copy()
    base[:len(after["base"])] = after["base"]
    if not comparing:
        first = weight.measures(base, after["F"], use)
    second = weight.measures(after["P"], after["F"], use, walled=weight.skin(base, after["F"]))
    full = np.zeros(len(after["P"]), np.float32)
    full[:len(delta)] = delta
    full[np.abs(full) < 1e-3] = 0
    F, P = after["F"], after["P"]
    corner = np.abs(full[F]).max(axis=1) > 0.01 if len(F) else np.zeros(0, bool)
    cross = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]) if len(F) else np.zeros((0, 3))
    ident = hashlib.sha256(f"{after['key']}|{hashlib.sha256(full.tobytes()).hexdigest()}".encode()).hexdigest()[:20]
    meshes = svc.__dict__.setdefault("_reliefs", OrderedDict())
    meshes[ident] = (P, F, full)
    while len(meshes) > 6:
        meshes.popitem(last=False)
    return {"project_id": pid, "digest": ident, "mesh": f"/api/projects/{pid}/relief/{ident}.bin", "comparing": comparing, "shown": [c["id"] for c in shown], "pending": len(waiting),
            "out_mm": round(max(float(full.max(initial=0)), 0.0), 3), "in_mm": round(max(float(-full.min(initial=0)), 0.0), 3),
            "area_mm2": round(float(np.linalg.norm(cross[corner], axis=1).sum()) / 2, 1), "before": first, "after": second,
            "weight_change_g": round(second["weight"]["grams"] - first["weight"]["grams"], 2), "edge_mm": after["info"].get("edge_mm"), "triangles": int(len(F))}


def mesh(svc, ident: str) -> bytes:
    found = svc.__dict__.get("_reliefs", {}).get(ident)
    if found is None:
        raise PhidiasError("not_found", "Esa vista ya no está. Pídela otra vez.")
    P, F, delta = found
    return export.viewer_buffers(P, F) + delta.astype("<f4").tobytes()


def picture(svc, ident: str, *, yaw: float, pitch: float, size: int, region=None) -> bytes:
    P, F, delta = svc.__dict__["_reliefs"][ident]
    d = delta[F].mean(axis=1)
    top = max(float(np.abs(d).max(initial=0)), 1e-6)
    share = np.clip(np.abs(d) / top * 1.6, 0, 1)[:, None]
    tint = np.array(STILL) * (1 - share) + np.where(d[:, None] > 0, np.array(OUT), np.array(IN)) * share
    return preview.png(preview.render(P, F, yaw=yaw, pitch=pitch, size=size, region=region, tint=tint))


@lru_cache(maxsize=32)
def swatch(name: str) -> bytes:
    from PIL import Image

    from .engine import patterns

    if name not in patterns.PATTERNS:
        raise PhidiasError("not_found", "No existe ese dibujo.")
    h = patterns.pattern(name)
    h = h[: h.shape[0] * 3 // 4, : h.shape[1] * 3 // 4]
    gy, gx = np.gradient(h)
    n = np.stack([-gx * 14, gy * 14, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    light = np.array([-0.5, 0.6, 0.62]) / np.linalg.norm([-0.5, 0.6, 0.62])
    shade = 0.24 + 0.72 * np.clip(n @ light, 0, 1) + 0.06 * h
    image = Image.fromarray(np.clip(shade[..., None] * np.array([222, 216, 205]), 0, 255).astype(np.uint8))
    return preview.png(image.resize((144, 144), Image.LANCZOS))


def ids_text(ids: np.ndarray) -> str:
    return base64.b64encode(ids.tobytes()).decode()
