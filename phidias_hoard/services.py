"""Everything the app runs, built once per process: settings, the project store, the library of game models and the
worker that sculpts and closes meshes one job at a time."""

from __future__ import annotations

import logging
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from hashlib import file_digest
from pathlib import Path
from typing import Any, Optional
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import numpy as np

from . import __version__
from .config import Config, Settings
from . import director, relief
from .mesh_exchange import load_scan
from .engine import asset as asset_pipeline, export, finish, heights, learned_relief, meshio, patterns, plinth_detail, preview, print_split, recipes, three_mf
from .llm import ModelClient
from .remodel import build as remodel_build
from .remodel import pieces as remodel_pieces
from .engine import sculpt as sculpting
from .errors import PhidiasError
from .scan.studio import Scans
from .hoard_link._hubclient import NoRedirect, hub_url
from .hoard_link.atomic import write_json_atomic
from .hoard_link.tokens import read_or_create_token
from .store import Store

log = logging.getLogger("phidias")

SKIP_DIRS = {"trabajo", "originales", "herramientas", "node_modules", ".git", "__pycache__", "phidias"}
PROJECT_SETTINGS = ("size_mm", "min_edge_mm", "tolerance_mm", "max_faces", "ground", "base_mm", "plinth", "plinth_margin_mm",
                    "plinth_name", "plinth_socket_mm", "plinth_socket_depth_mm",
                    "normal_cutoff_mm", "sheet_mm")
RESULTS = ("sculpt", "closed", "remodel", "asset")
CANCELLABLE_JOBS = {"sculpt", "direct"}


class _JobCancelled(Exception):
    pass


class Services:
    def __init__(self, config: Config):
        self.config = config
        config.paths.ensure()
        config.projects_dir.mkdir(parents=True, exist_ok=True)
        self.settings = Settings(config.settings_path)
        self.token = read_or_create_token(config.token_path)
        self.store = Store(config.projects_dir)
        self.scans = Scans(config.data_dir / "scans", background=config.background)
        self.llm = ModelClient(self.settings)
        self.started = time.time()
        self.jobs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self._queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._depth_lock = threading.Lock()
        self._print_lock = threading.Lock()
        self._receive_lock = threading.Lock()
        self._scenes: "OrderedDict[str, meshio.Scene]" = OrderedDict()
        self._library: Optional[dict[str, Any]] = None

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self.config.background and self._worker is None:
            self._worker = threading.Thread(target=self._run, name="phidias-worker", daemon=True)
            self._worker.start()

    def stop(self) -> None:
        if self._worker is not None:
            self._queue.put(None)
            self._worker = None

    def health(self) -> dict[str, Any]:
        projects = len(self.store.list())
        with self._lock:
            return {"projects": projects, "jobs_running": sum(1 for j in self.jobs.values() if j["state"] == "running"),
                    "busy": self.scans.busy() or any(j["state"] in ("queued", "running") for j in self.jobs.values())}

    def status(self) -> dict[str, Any]:
        blender = finish.find_blender(self.settings["blender"])
        status = {"version": __version__, "projects": len(self.store.list()), "library_dirs": self.settings["library_dirs"],
                  "blender": blender or "", "can_close": bool(blender), "patterns": list(patterns.PATTERNS),
                  "pattern_labels": patterns.LABELS, "model": self.llm.status()}
        with self._lock:
            status["jobs"] = [self._job_public(j) for j in self.jobs.values() if j["state"] in ("queued", "running")]
        return status

    # ------------------------------------------------------------------ library
    def library(self, refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            if self._library is not None and not refresh:
                return self._library
        used = {str(p.get("source", {}).get("path", "")).lower() + "|" + str(p.get("source", {}).get("inner", "")).lower(): p["id"]
                for p in self.store.list()}
        entries: list[dict[str, Any]] = []
        missing: list[str] = []
        for root in self.settings["library_dirs"]:
            base = Path(root)
            if not base.is_dir():
                missing.append(root)
                continue
            for dirpath, dirs, files in os.walk(base):
                rel = Path(dirpath).relative_to(base)
                dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith("."))
                if len(rel.parts) >= 7:
                    dirs[:] = []
                for f in sorted(files):
                    low = f.lower()
                    full = Path(dirpath) / f
                    group = rel.parts[0] if rel.parts else base.name
                    if low.endswith(meshio.MODEL_EXTS):
                        entries.append(self._entry(full, "", group, used))
                    elif low.endswith(".zip"):
                        try:
                            if full.stat().st_size > 2_000_000_000:
                                continue
                        except OSError:
                            continue
                        for inner in meshio.distinct_models(meshio.zip_models(full))[:60]:
                            entries.append(self._entry(full, inner, group, used))
                    if len(entries) >= 4000:
                        break
        # a package and its unpacked copy side by side: keep the unpacked one; and one format per loose scene
        loose_best: dict[tuple[str, str, str], dict[str, Any]] = {}
        for e in entries:
            if e["inner"]:
                continue
            folder = Path(e["path"]).parent
            if folder.name.lower() == "obj":
                folder = folder.parent
            key = (e["group"], str(folder).lower(), Path(e["path"]).stem.lower())
            if key not in loose_best or meshio.MODEL_RANK["." + e["format"]] < meshio.MODEL_RANK["." + loose_best[key]["format"]]:
                loose_best[key] = e
        keep_loose = {id(e) for e in loose_best.values()}
        loose_names = {(e["group"], Path(e["path"]).stem.lower()) for e in loose_best.values()}
        entries = [e for e in entries if (id(e) in keep_loose) or (e["inner"] and (e["group"], Path(e["inner"]).stem.lower()) not in loose_names)]
        lib = {"entries": entries, "missing": missing, "scanned": time.time(), "dirs": self.settings["library_dirs"]}
        with self._lock:
            self._library = lib
        return lib

    @staticmethod
    def _entry(path: Path, inner: str, group: str, used: dict[str, str], models: int = 1) -> dict[str, Any]:
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        name = Path(inner).stem if inner else path.stem
        return {"path": str(path), "inner": inner, "name": name.replace("_", " "), "group": group, "bytes": size,
                "format": (Path(inner).suffix if inner else path.suffix).lower().lstrip("."), "models": models,
                "project_id": used.get(str(path).lower() + "|" + inner.lower(), "")}

    # ------------------------------------------------------------------ projects
    def _original_path(self, project: dict[str, Any]) -> Path:
        src = project.get("source", {})
        if src.get("scan_handoff"):
            return self.store.dir(project["id"]) / ("scan" + src["scan_extension"])
        if src.get("print_handoff"):
            return self.store.dir(project["id"]) / "posed.glb"
        if src.get("inner"):
            root = (self.store.dir(project["id"]) / "src").resolve()
            path = (root / src["inner"]).resolve()
            if not path.is_relative_to(root):
                raise PhidiasError("invalid", "El modelo del ZIP está fuera de la carpeta de extracción.")
            return path
        return Path(src.get("path", ""))

    def _model_path(self, project: dict[str, Any]) -> Path:
        if project["source"].get("converted"):
            return self.store.dir(project["id"]) / "source.glb"
        return self._original_path(project)

    def scene(self, pid: str) -> meshio.Scene:
        with self._lock:
            if pid in self._scenes:
                self._scenes.move_to_end(pid)
                return self._scenes[pid]
        project = self.store.get(pid)
        path = self._model_path(project)
        if not path.is_file():
            raise PhidiasError("not_found", f"El modelo de origen ya no está en {path}.", "Vuelve a crear el proyecto desde la biblioteca.")
        scan = project["source"].get("scan_handoff")
        scene = load_scan(path, scan) if scan else meshio.load_model(path)
        self._remember_scene(pid, scene)
        return scene

    def _remember_scene(self, pid: str, scene: meshio.Scene) -> None:
        with self._lock:
            self._scenes[pid] = scene
            while len(self._scenes) > 2:
                self._scenes.popitem(last=False)

    def _fetch_pose(self, piece_id: int, target: Path) -> None:
        url = hub_url()
        request = Request(f"{url}/api/agora/piece_file/{piece_id}",
                          headers={"Authorization": f"Bearer {self.token}"})
        opener = build_opener(ProxyHandler({}), NoRedirect())
        try:
            with opener.open(request, timeout=45) as response, target.open("wb") as stream:
                shutil.copyfileobj(response, stream)
        except HTTPError as exc:
            if exc.code in (401, 403):
                raise PhidiasError(
                    "unavailable",
                    f"The Hub refused the station credential for piece #{piece_id} (HTTP {exc.code}). / "
                    f"El Hub ha rechazado la credencial del puesto para la pieza #{piece_id} (HTTP {exc.code}).",
                    f"Check that the station is registered with its order's Hub at {url}. / "
                    f"Comprueba que el puesto está registrado en el Hub de la orden en {url}.",
                ) from exc
            raise

    def create_project(self, source: str, inner: str = "", name: str = "", *, print_handoff=None, scan_handoff=None) -> dict[str, Any]:
        piece_id = (print_handoff or {}).get("piece_id")
        path = (self.config.data_dir.resolve() / f"piece-{piece_id}.glb") if piece_id else Path(source).expanduser()
        if not piece_id and not path.is_file():
            raise PhidiasError("not_found", f"No existe el archivo {path}.", "Pasa la ruta del modelo o de un ZIP que lo contenga.")
        if print_handoff and (not path.is_absolute() or path.suffix.lower() != ".glb"):
            raise PhidiasError("invalid", "A print handoff requires an absolute GLB path. / El relevo de impresión requiere la ruta absoluta a un GLB.")
        pid = self.store.new_id()
        pdir = self.store.dir(pid)
        low = path.suffix.lower()
        if low in meshio.PRINT_EXTS:
            inner = ""
        elif low == ".zip":
            models = meshio.zip_models(path)
            if not models:
                raise PhidiasError("invalid", "Ese ZIP no trae ningún modelo OBJ, DAE, GLB, glTF, FBX o .blend.")
            inner = inner if inner in models else meshio.pick_model(models)
        elif low not in meshio.MODEL_EXTS:
            raise PhidiasError("invalid", f"Formato no admitido: {low}.", "Formatos: OBJ, DAE, GLB, glTF, FBX, .blend y ZIP.")
        else:
            inner = ""
        project = {"id": pid, "name": (name or (Path(inner).stem if inner else path.stem)).replace("_", " ").strip()[:120],
                   "created": time.time(), "source": {"path": str(path), "inner": inner}, "materials": {}, "results": {},
                   "settings": {k: self.settings[k] for k in ("size_mm", "min_edge_mm", "tolerance_mm", "max_faces", "base_mm", "plinth")}}
        project["settings"].update({"ground": True})
        if print_handoff:
            project["source"]["print_handoff"] = print_handoff
            project["settings"].update(size_mm=print_handoff["size_mm"], ground=not print_handoff["solid_base"])
            pdir.mkdir()
        elif scan_handoff:
            project["source"].update(scan_handoff=scan_handoff, scan_extension=low)
            project["settings"]["ground"] = False
            pdir.mkdir()
        else:
            self.store.save(project)
        try:
            original = self._original_path(project)
            if scan_handoff:
                shutil.copyfile(path, original)
                project["source"]["path"] = str(original)
            if print_handoff:
                if piece_id:
                    self._fetch_pose(piece_id, original)
                    project["source"]["path"] = str(original)
                    print_handoff["source_ref"] = print_handoff.get("source_ref") or f"Hub piece #{piece_id}"
                else:
                    shutil.copyfile(path, original)
                with original.open("rb") as stream:
                    digest = file_digest(stream, "sha256").hexdigest()
                if digest != print_handoff["source_sha256"].lower():
                    raise PhidiasError("conflict", "The pose revision changed. / Ha cambiado la revisión de la pose.")
            if inner:
                folder = inner.replace("\\", "/").rpartition("/")[0]
                if folder.lower().endswith("/obj"):        # textures of an OBJ folder may sit one level up
                    folder = folder[:-4]
                try:
                    meshio.extract_zip(path, pdir / "src", folder)
                except meshio.ZipTooLarge as exc:
                    raise PhidiasError("too_big", str(exc)) from exc
            if not original.is_file():
                raise PhidiasError("not_found", f"El ZIP no contiene el modelo {inner}.")
            model = original
            if original.suffix.lower() in meshio.BLENDER_EXTS:
                blender = finish.find_blender(self.settings["blender"])
                if not blender:
                    raise PhidiasError("unavailable", "Hace falta Blender para importar FBX o .blend.",
                                       "Indica la ruta de Blender en Ajustes.")
                model = pdir / "source.glb"
                try:
                    finish.import_model(blender, original, model)
                except subprocess.TimeoutExpired as exc:
                    raise PhidiasError("failed", "Blender tardó más de tres minutos en convertir el modelo.",
                                       "Exporta el modelo a GLB desde Blender e impórtalo de nuevo.") from exc
                project["source"]["converted"] = True
            if scan_handoff:
                scene = load_scan(model, scan_handoff)
                project["settings"]["size_mm"] = float(scene.extents.max())
            else:
                scene = meshio.mark_atlases(meshio.load_gltf(model, frozen=True)) if print_handoff else meshio.load_model(model)
        except PhidiasError:
            shutil.rmtree(pdir, ignore_errors=True)
            raise
        except Exception as exc:
            shutil.rmtree(pdir, ignore_errors=True)
            raise PhidiasError("invalid", f"No se pudo leer el modelo: {exc}") from exc
        if low in meshio.PRINT_EXTS or Path(inner).suffix.lower() in meshio.PRINT_EXTS:      # a part: its own size, and closed already
            project["settings"].update(size_mm=float(np.clip(scene.extents.max(), 10, 2000)), ground=False)
        areas = scene.face_areas()
        total = float(areas.sum()) or 1.0
        mats = {}
        for i, mat in enumerate(scene.materials):
            sel = scene.M == i
            if not sel.any():
                continue
            info = recipes.describe(mat)
            info.update(recipes.guess(mat, self.settings["depth_mm"]))
            info.update({"index": i, "triangles": int(sel.sum()), "share": round(float(areas[sel].sum()) / total, 4)})
            mats[mat.name] = info
        project["materials"] = mats
        ext = scene.extents
        project["source"].update({"triangles": int(len(scene.F)), "points": int(len(scene.P)),
                                  "extents": [round(float(v), 4) for v in ext], "format": original.suffix.lower().lstrip(".")})
        self.store.save(project)
        self._remember_scene(pid, scene)
        self._library = None
        try:
            self._write_before(project, scene)
        except Exception:                                  # a picture is never a reason to lose the project
            log.exception("before view")
        result = self.project(pid)
        if print_handoff:
            result["undo"] = {"project_id": pid}
        return result

    def undo_print_import(self, pid: str, restore: bool) -> dict[str, Any]:
        active = self.store.dir(pid)
        archive = self.config.projects_dir / ".print-withdrawn" / pid
        source, target = (archive, active) if restore else (active, archive)
        with self._lock:
            if any(j["project_id"] == pid and j["state"] in ("queued", "running") for j in self.jobs.values()):
                raise PhidiasError("busy", "The project has an active job. / El proyecto tiene un trabajo en marcha.")
            if not source.exists() and target.exists():
                return {"changed": False, "archived": not restore, "undo": {"project_id": pid, "restore": not restore}}
            if not restore and not self.store.get(pid)["source"].get("print_handoff"):
                raise PhidiasError("invalid", "Use a print handoff project. / Usa un proyecto importado por relevo de impresión.")
            if not source.exists() or target.exists():
                raise PhidiasError("conflict", "The handoff cannot be moved. / No se puede mover el relevo.")
            target.parent.mkdir(parents=True, exist_ok=True)
            source.rename(target)
            self._scenes.pop(pid, None)
            self._library = None
        return {"changed": True, "archived": not restore, "undo": {"project_id": pid, "restore": not restore}}

    def _settings_of(self, project: dict[str, Any]) -> sculpting.SculptSettings:
        settings = project.get("settings") or {}
        sculpt = sculpting.SculptSettings.from_dict(settings)
        if project.get("source", {}).get("scan_handoff") and settings.get("size_mm", 0) > 0:
            sculpt.size_mm = settings["size_mm"]
        return sculpt

    def _write_before(self, project: dict[str, Any], scene: meshio.Scene) -> None:
        st = self._settings_of(project)
        scale = st.size_mm / max(float(scene.extents.max()), 1e-9)
        P = (scene.P - scene.P.min(0)) * scale
        pdir = self.store.dir(project["id"])
        (pdir / "before.bin").write_bytes(export.viewer_buffers(P, scene.F))
        preview.render(P, scene.F, size=640).save(pdir / "before.png")

    def refresh_before(self, pid: str) -> None:
        try:
            self._write_before(self.store.get(pid), self.scene(pid))
        except Exception:
            log.exception("before view")

    def project(self, pid: str) -> dict[str, Any]:
        project = self.store.get(pid)
        with self._lock:
            project["job"] = next((self._job_public(j) for j in reversed(self.jobs.values())
                                   if j["project_id"] == pid and j["state"] in ("queued", "running")), None)
        return project

    def create_variant(self, pid: str, name: str = "") -> dict[str, Any]:
        original = self.store.get(pid)
        original_dir = self.store.dir(pid)
        if not self._model_path(original).is_file():
            raise PhidiasError("not_found", "El modelo de origen ya no está disponible. / The source model is no longer available.")

        variant_id = self.store.new_id()
        variant_dir = self.store.dir(variant_id)
        now = time.time()
        source = original["source"]
        if source.get("print_handoff") and Path(source["path"]) == original_dir / "posed.glb":
            source["path"] = str(variant_dir / "posed.glb")
        if source.get("scan_handoff"):
            source["path"] = str(variant_dir / ("scan" + source["scan_extension"]))
        variant = {
            "id": variant_id,
            "name": (name.strip() or f"{original['name'][:108]} (variante)")[:120],
            "created": now,
            "updated": now,
            "variant_of": pid,
            "source": source,
            "settings": original["settings"],
            "materials": original["materials"],
            "results": {},
        }
        if choices := (original.get("remodel") or {}).get("types"):
            variant["remodel"] = {"types": choices}
        if original.get("zones"):
            variant["zones"] = original["zones"]

        # Stage beside the project store so the new project appears only when all its inputs are ready.
        with tempfile.TemporaryDirectory(dir=self.config.projects_dir.parent, prefix=".variant-") as work:
            staged = Path(work) / variant_id
            staged.mkdir()
            if source.get("inner"):
                shutil.copytree(original_dir / "src", staged / "src")
            if (original_dir / "images").is_dir():
                shutil.copytree(original_dir / "images", staged / "images")
            if source.get("print_handoff"):
                shutil.copyfile(original_dir / "posed.glb", staged / "posed.glb")
            if source.get("converted"):
                shutil.copyfile(original_dir / "source.glb", staged / "source.glb")
            if source.get("scan_handoff"):
                scan_file = "scan" + source["scan_extension"]
                shutil.copyfile(original_dir / scan_file, staged / scan_file)
            for filename in ("before.bin", "before.png"):
                artifact = original_dir / filename
                if artifact.is_file():
                    shutil.copyfile(artifact, staged / filename)
            write_json_atomic(staged / "project.json", variant)
            staged.rename(variant_dir)

        return self.project(variant_id)

    def update_project(self, pid: str, name: Optional[str] = None, settings: Optional[dict[str, Any]] = None,
                       materials: Optional[dict[str, dict[str, Any]]] = None) -> dict[str, Any]:
        project = self.store.get(pid)
        resized = False
        if name:
            project["name"] = name.strip()[:120]
        if settings:
            unknown = [k for k in settings if k not in PROJECT_SETTINGS]
            if unknown:
                raise PhidiasError("invalid", f"Ajuste desconocido: {', '.join(unknown)}.", "Ajustes: " + ", ".join(PROJECT_SETTINGS))
            merged = {**project.get("settings", {}), **{k: v for k, v in settings.items() if v is not None}}
            if merged.get("plinth", "none") not in ("none", "rect", "round"):
                raise PhidiasError("invalid", "plinth debe ser none, rect o round.")
            st = self._settings_of({**project, "settings": merged})
            resized = st.size_mm != self._settings_of(project).size_mm
            project["settings"] = {k: getattr(st, k) for k in PROJECT_SETTINGS}
        if materials:
            for mname, change in materials.items():
                targets = list(project["materials"]) if mname == "*" else [mname]
                for target in targets:
                    if target not in project["materials"]:
                        raise PhidiasError("not_found", f"El proyecto no tiene el material «{target}».",
                                           "Materiales: " + ", ".join(list(project["materials"])[:40]))
                    cur = project["materials"][target]
                    if "recipe" in change and change["recipe"] is not None:
                        if change["recipe"] not in ("auto", "normal", "lines", "relief", "depth", "steps", "flat", "crown", "drop"):
                            raise PhidiasError("invalid", "recipe debe ser auto, normal, lines, relief, depth, steps, flat o drop.")
                        cur["recipe"] = change["recipe"]
                        cur["why"] = ""
                    if change.get("depth_mm") is not None:
                        cur["depth_mm"] = float(min(max(float(change["depth_mm"]), 0.0), 20.0))
                    if change.get("invert") is not None:
                        cur["invert"] = bool(change["invert"])
                    if change.get("cutout") is not None:
                        cur["cutout"] = bool(change["cutout"])
                    if "enrich" in change:
                        cur["enrich"] = sculpting.clean_enrich(change["enrich"])
                    if change.get("steps") is not None:
                        cur["steps"] = int(min(max(int(change["steps"]), 0), 200))
                    if change.get("smooth") is not None:
                        cur["smooth"] = float(min(max(float(change["smooth"]), 0.0), 8.0))
        self.store.save(project)
        if resized and not self.store.is_apart():
            self.refresh_before(pid)
        return self.project(pid)

    def delete_project(self, pid: str) -> dict[str, Any]:
        if any(j["project_id"] == pid and j["state"] in ("queued", "running") for j in self.jobs.values()):
            raise PhidiasError("busy", "Ese proyecto tiene un trabajo en marcha.", "Espera a que acabe.")
        self.store.delete(pid)
        self._scenes.pop(pid, None)
        self._library = None
        return {"deleted": pid}

    def material_sheet(self, pid: str, material: str, recipe: Optional[str] = None) -> bytes:
        project = self.store.get(pid)
        info = project["materials"].get(material)
        if info is None:
            raise PhidiasError("not_found", f"El proyecto no tiene el material «{material}».")
        scene = self.scene(pid)
        mat = scene.materials[info["index"]]
        chosen = recipe or info["recipe"]
        inferred = self._learned_height(pid, scene, info["index"]) if chosen == "depth" else None
        arr = recipes.sheet(mat, chosen, info.get("invert", False), info.get("smooth", 0.0), inferred=inferred)
        return meshio.texture_png(arr)

    def _learned_height(self, pid: str, scene: meshio.Scene, index: int) -> np.ndarray:
        model = self.settings["depth_model"] or os.environ.get("PHIDIAS_DEPTH_MODEL", "")
        python = self.settings["depth_python"] or os.environ.get("PHIDIAS_DEPTH_PYTHON", "")
        with self._depth_lock:
            return learned_relief.height_map(scene, index, model, python, self.store.dir(pid) / "depth-maps")

    def _learned_maps(self, pid, scene, materials, say):
        maps = {}
        for index, mat in enumerate(scene.materials):
            recipe = materials.get(mat.name)
            if recipe and recipe.recipe == "depth" and recipe.depth_mm > 0:
                say(f"estimando relieve: {mat.name}", 0.01)
                maps[index] = self._learned_height(pid, scene, index)
        return maps

    def material_thumb(self, pid: str, material: str) -> bytes:
        from PIL import Image
        project = self.store.get(pid)
        info = project["materials"].get(material)
        if info is None:
            raise PhidiasError("not_found", f"El proyecto no tiene el material «{material}».")
        mat = self.scene(pid).materials[info["index"]]
        if mat.albedo is None:
            arr = np.full((64, 64, 3), mat.color, np.uint8)
        else:
            img = Image.fromarray(mat.albedo[..., :3])
            arr = np.asarray(img.resize((64, 64), Image.NEAREST if max(img.size) <= 64 else Image.BILINEAR))
        return meshio.texture_png(arr)

    # ------------------------------------------------------------------ jobs
    # ------------------------------------------------------------------ remodel
    def remodel_plan(self, pid: str, full: bool = False) -> dict[str, Any]:
        """The model taken apart into pieces, each with what it will be built as (saved choices, else a guess)."""
        project = self.store.get(pid)
        scene = self.scene(pid)
        st = self._settings_of(project)
        scale = st.size_mm / max(float(scene.extents.max()), 1e-9)
        dropped = {n for n, m in project["materials"].items() if m.get("recipe") == "drop"}
        parts = remodel_pieces.split(scene, scale, dropped)
        saved = (project.get("remodel") or {}).get("types", {})
        types: dict[str, dict[str, Any]] = {}
        for p in parts:
            key = str(p["type"])
            choice = saved.get(key)
            if choice and choice.get("kind") in remodel_pieces.allowed(p):
                p["kind"], p["params"] = choice["kind"], dict(choice.get("params") or {})
            else:
                p["kind"], p["params"] = remodel_pieces.guess(p, st.size_mm)
            p["name"] = f'{p["id"]:03d} {p["kind"]}'
            t = types.setdefault(key, {"type": p["type"], "kind": p["kind"], "params": p["params"], "count": 0, "pieces": [],
                                       "size_mm": p["size"], "triangles": p["triangles_count"], "levels": len(p["profile"]),
                                       "materials": p["materials"], "what": (choice or {}).get("what", ""),
                                       "chosen": bool(choice), "allowed": remodel_pieces.allowed(p)})
            t["count"] += 1
            t["pieces"].append(p["id"])
        out: dict[str, Any] = {"project_id": pid, "pieces": len(parts), "types": list(types.values()), "kinds": list(remodel_pieces.KINDS)}
        if full:
            out["_parts"] = parts
            out["_textures"] = {}                          # what each texture draws, as height steps to model into the faces
            for name, info in project["materials"].items():
                mat = scene.materials[info["index"]]
                if info.get("recipe") in ("flat", "crown", "drop") or mat.atlas:
                    continue
                lv = heights.texel_levels(mat.albedo)
                if lv is not None:
                    out["_textures"][name] = {"levels": (-lv if info.get("invert") else lv).tolist(), "depth": float(info.get("depth_mm", 0.6))}
        return out

    def remodel_set(self, pid: str, changes: dict[str, dict[str, Any]]) -> dict[str, Any]:
        project = self.store.get(pid)
        plan = self.remodel_plan(pid)
        known = {str(t["type"]): t for t in plan["types"]}
        saved = project.setdefault("remodel", {}).setdefault("types", {})
        for key, change in changes.items():
            if key not in known:
                raise PhidiasError("not_found", f"No hay ningún tipo de pieza {key}.", "Tipos: " + ", ".join(known))
            cur = saved.get(key) or {"kind": known[key]["kind"], "params": dict(known[key]["params"])}
            kind = change.get("kind")
            if kind is not None:
                if kind not in known[key]["allowed"]:
                    raise PhidiasError("invalid", f"La pieza {key} no tiene forma de «{kind}».",
                                       "Para esta pieza valen: " + ", ".join(known[key]["allowed"]) + ".")
                if kind != cur["kind"]:
                    cur = {"kind": kind, "params": {}}
            if isinstance(change.get("params"), dict):
                cur["params"] = remodel_pieces.clean_params(cur["kind"], {**cur.get("params", {}), **change["params"]})
            if isinstance(change.get("what"), str):
                cur["what"] = change["what"][:160]
            saved[key] = cur
        self.store.save(project)
        return self.remodel_plan(pid)

    def piece_sheets(self, pid: str, types: list[dict[str, Any]], per_sheet: int = 6) -> list[bytes]:
        """Pictures of piece types: the original piece from two sides and the textures on it, with its number."""
        from PIL import Image, ImageDraw
        plan = self.remodel_plan(pid, full=True)
        parts = {p["type"]: p for p in reversed(plan["_parts"])}
        scene = self.scene(pid)
        by_name = {m.name: m for m in scene.materials}
        sheets = []
        for at in range(0, len(types), per_sheet):
            rows = []
            for t in types[at: at + per_sheet]:
                p = parts[t["type"]]
                P, F = np.asarray(p["points"], float), np.asarray(p["triangles"], np.int32)
                tiles = [preview.render(P, F, yaw=30, pitch=25, size=200), preview.render(P, F, yaw=120, pitch=12, size=200)]
                for name in list(p["materials"])[:2]:
                    mat = by_name.get(name)
                    if mat is not None and mat.albedo is not None:
                        img = Image.fromarray(mat.albedo[..., :3])
                        tiles.append(img.resize((200, 200), Image.NEAREST if max(img.size) < 200 else Image.BILINEAR))
                row = Image.new("RGB", (4 * 206, 220), (24, 22, 28))
                for i, tile in enumerate(tiles[:4]):
                    row.paste(tile, (i * 206, 20))
                ImageDraw.Draw(row).text((4, 4), f"type {t['type']}  x{t['count']}  {' x '.join(f'{v:.0f}' for v in t['size_mm'])} mm   (piece from two sides | its textures)", fill=(240, 230, 210))
                rows.append(row)
            sheet = Image.new("RGB", (rows[0].width, 220 * len(rows)), (24, 22, 28))
            for i, r in enumerate(rows):
                sheet.paste(r, (0, i * 220))
            sheets.append(preview.png(sheet))
        return sheets

    def start_remodel(self, pid: str, direct: bool = False, rounds: int = 0, wish: str = "") -> dict[str, Any]:
        if direct:
            status = self.llm.status()
            if not status.get("available"):
                raise PhidiasError("unavailable", status.get("reason") or "No hay modelo con visión disponible.",
                                   "Comprueba que Faustus y las Sparks están en marcha, o indica un servidor en Ajustes.")
            if not (finish.find_blender(self.settings["blender"]) or remodel_build.has_bpy()):
                raise PhidiasError("unavailable", "No encuentro Blender en este equipo.", "Instálalo o indica su ruta en Ajustes.")
            return self._enqueue("remodel_direct", pid, {"rounds": int(rounds or self.settings["director_rounds"]), "wish": wish})
        return self._start_remodel_plain(pid)

    def _start_remodel_plain(self, pid: str) -> dict[str, Any]:
        if not (finish.find_blender(self.settings["blender"]) or remodel_build.has_bpy()):
            raise PhidiasError("unavailable", "No encuentro Blender en este equipo.", "Instálalo o indica su ruta en Ajustes.")
        return self._enqueue("remodel", pid)

    def _do_remodel(self, pid: str, say) -> dict[str, Any]:
        t0 = time.time()
        say("separando piezas", 0.05)
        plan = self.remodel_plan(pid, full=True)
        parts = plan.pop("_parts")
        textures = plan.pop("_textures")
        pdir = self.store.dir(pid)
        say("Blender: construyendo las piezas", 0.2)
        try:
            stats = remodel_build.run({"pieces": parts, "textures": textures}, pdir / "remodel", finish.find_blender(self.settings["blender"]))
        except Exception as exc:
            raise PhidiasError("failed", str(exc)) from exc
        say("vista", 0.85)
        P, F, E = preview.read_polygons(pdir / "remodel" / "remodel.obj")
        np.save(pdir / "remodel_P.npy", P.astype(np.float32)); np.save(pdir / "remodel_F.npy", F); np.save(pdir / "remodel_E.npy", E)
        (pdir / "remodel.bin").write_bytes(export.viewer_buffers(P, F))
        (pdir / "remodel_edges.bin").write_bytes(np.array([len(E)], "<u4").tobytes() + P[E].astype("<f4").tobytes())
        preview.render(P, F, size=640, edges=E).save(pdir / "remodel.png")
        total = {k: int(sum(s[k] for s in stats["pieces"])) for k in ("verts", "quads", "tris", "ngons")}
        kinds: dict[str, int] = {}
        for p in parts:
            kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
        info = {**total, "objects": len(stats["pieces"]), "pieces": len(parts), "kinds": kinds, "triangles_total": int(len(F)),
                "completed_sides": sum(s.get("completed_sides", 0) for s in stats["pieces"]),
                "open_edges": None, "size_mm": [round(float(v), 2) for v in (P.max(0) - P.min(0))] if len(P) else [0, 0, 0],
                "file_bytes": (pdir / "remodel" / "remodel.obj").stat().st_size, "seconds": round(time.time() - t0, 1), "at": time.time(),
                "log": stats["log"]}
        project = self.store.get(pid)
        project.setdefault("results", {})["remodel"] = info
        self.store.save(project)
        return info

    def start_direct(self, pid: str, rounds: int = 0, wish: str = "") -> dict[str, Any]:
        status = self.llm.status()
        if not status.get("available"):
            raise PhidiasError("unavailable", status.get("reason") or "No hay modelo con visión disponible.",
                               "Comprueba que Faustus y las Sparks están en marcha, o indica un servidor en Ajustes.")
        return self._enqueue("direct", pid, {"rounds": int(rounds or self.settings["director_rounds"]), "wish": wish})

    def _do_direct(self, pid: str, say, params: dict[str, Any], begin_publish) -> dict[str, Any]:
        outcome = director.run(self, pid, params["rounds"], params["wish"], lambda stage, frac: say(stage, frac * 0.7))
        final = self._do_sculpt(pid, lambda stage, frac: say("esculpido final: " + stage, 0.7 + frac * 0.3), begin_publish)
        return {**final, "director": {k: outcome[k] for k in ("rounds", "verdict", "notes")}}

    def _job_public(self, job: dict[str, Any]) -> dict[str, Any]:
        return {k: job[k] for k in ("id", "kind", "project_id", "state", "stage", "progress", "error", "created",
                                    "finished", "result", "cancellable", "cancel_requested")}

    def job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise PhidiasError("not_found", "No hay ningún trabajo con ese id.")
            return self._job_public(job)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise PhidiasError("not_found", "No hay ningún trabajo con ese id.")
            if job["state"] == "cancelled" or job["cancel_requested"]:
                return self._job_public(job)
            if not job["cancellable"] or job["state"] not in ("queued", "running"):
                raise PhidiasError("conflict", "Ese trabajo ya no se puede cancelar.")
            job.update(cancel_requested=True, cancellable=False, stage="cancelando")
            if job["state"] == "queued":
                self._mark_cancelled(job)
            return self._job_public(job)

    @staticmethod
    def _mark_cancelled(job: dict[str, Any]) -> None:
        job.update(state="cancelled", stage="cancelado", finished=time.time(), cancellable=False)

    def _enqueue(self, kind: str, pid: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        with self._lock:
            self.store.get(pid)
            for j in self.jobs.values():
                if j["project_id"] == pid and j["state"] in ("queued", "running"):
                    raise PhidiasError("busy", "Ese proyecto ya tiene un trabajo en marcha.", "Consulta job_status y espera a que acabe.")
            job = {"id": uuid.uuid4().hex[:10], "kind": kind, "project_id": pid, "state": "queued", "stage": "en cola", "progress": 0.0,
                   "error": "", "created": time.time(), "finished": None, "result": None, "params": params or {},
                   "cancellable": kind in CANCELLABLE_JOBS, "cancel_requested": False}
            self.jobs[job["id"]] = job
            while len(self.jobs) > 60:
                expired = next((k for k, v in self.jobs.items() if v["state"] not in ("queued", "running")), None)
                if expired is None:
                    break
                self.jobs.pop(expired)
        if self.config.background and self._worker is not None:
            self._queue.put(job["id"])
        else:
            self._execute(job)
        return self._job_public(job)

    def start_sculpt(self, pid: str) -> dict[str, Any]:
        return self._enqueue("sculpt", pid)

    def start_close(self, pid: str, fill_interior: bool = True, bridge_gap_mm: float = 0, remesh: bool = False) -> dict[str, Any]:
        project = self.store.get(pid)
        if "sculpt" not in project.get("results", {}):
            raise PhidiasError("invalid", "Primero hay que esculpir el proyecto.", "Lanza sculpt_start y espera a que acabe.")
        if not finish.find_blender(self.settings["blender"]) and (remesh or bridge_gap_mm or project["results"]["sculpt"].get("open_edges")):
            raise PhidiasError("unavailable", "No encuentro Blender en este equipo.", "Instálalo o indica su ruta en el ajuste blender.")
        return self._enqueue("close", pid, {"fill_interior": fill_interior, "bridge_gap_mm": bridge_gap_mm, "remesh": remesh})

    def _run(self) -> None:
        while True:
            job_id = self._queue.get()
            if job_id is None:
                return
            job = self.jobs.get(job_id)
            if job is not None:
                self._execute(job)

    def _execute(self, job: dict[str, Any]) -> None:
        with self._lock:
            if job["state"] != "queued":
                return
            job["state"] = "running"

        def say(stage: str, frac: float) -> None:
            with self._lock:
                if job["cancel_requested"]:
                    raise _JobCancelled()
                job["stage"], job["progress"] = stage, round(float(frac), 3)

        def begin_publish() -> None:
            with self._lock:
                if job["cancel_requested"]:
                    raise _JobCancelled()
                job.update(cancellable=False, stage="guardando el resultado")

        try:
            if job["kind"] == "sculpt":
                job["result"] = self._do_sculpt(job["project_id"], say, begin_publish)
            elif job["kind"] == "remodel":
                job["result"] = self._do_remodel(job["project_id"], say)
            elif job["kind"] == "remodel_direct":
                job["result"] = director.run_remodel(self, job["project_id"], job["params"]["rounds"], job["params"]["wish"], say)
            elif job["kind"] == "direct":
                job["result"] = self._do_direct(job["project_id"], say, job["params"], begin_publish)
            elif job["kind"] == "split":
                job["result"] = self._do_split(job["project_id"], say, job["params"])
            elif job["kind"] == "asset":
                job["result"] = self._do_asset(job["project_id"], say, job["params"])
            else:
                job["result"] = self._do_close(job["project_id"], say, **job["params"])
            job["state"] = "done"
            job["stage"], job["progress"] = "hecho", 1.0
        except _JobCancelled:
            self._mark_cancelled(job)
        except PhidiasError as exc:
            job["state"], job["error"] = "error", str(exc)
        except MemoryError:
            job["state"], job["error"] = "error", "No hay memoria para tantos triángulos: baja el presupuesto o sube el detalle mínimo."
        except Exception as exc:
            log.exception("job %s", job["id"])
            job["state"], job["error"] = "error", f"{type(exc).__name__}: {exc}"
        with self._lock:
            job.update(cancellable=False, finished=job["finished"] or time.time())

    def _do_sculpt(self, pid: str, say, begin_publish) -> dict[str, Any]:
        project = self.store.get(pid)
        say("zonas", 0.01)
        scene, rec = relief.scene_of(self, project)
        st = self._settings_of(project)
        decorate = st.plinth != "none" and (st.plinth_name or st.plinth_socket_mm)
        blender = finish.find_blender(self.settings["blender"]) if decorate else None
        if decorate and not blender:
            raise PhidiasError("unavailable", "Hace falta Blender para grabar la peana o hacer el alojamiento.",
                               "Indica la ruta de Blender en Ajustes.")
        t0 = time.time()
        inferred = self._learned_maps(pid, scene, rec, say)
        result = sculpting.sculpt(scene, rec, st, lambda stage, frac: say(stage, frac * 0.8), inferred=inferred)
        say("cerrando el suelo", 0.82)
        pdir = self.store.dir(pid)
        plate = None
        if blender:
            say("grabando la peana", 0.84)
            plate = plinth_detail.decorate(result, st, blender, pdir)
        P, F = sculpting.assemble(result, st, plate=plate)
        with tempfile.TemporaryDirectory(prefix="sculpt-", dir=pdir) as scratch:
            draft = Path(scratch)
            say("escribiendo STL", 0.86)
            size = export.write_stl(draft / "sculpt.stl", P, F, project["name"])
            np.save(draft / "sculpt_P.npy", P.astype(np.float32))
            np.save(draft / "sculpt_F.npy", F)
            materials = np.zeros(len(F), dtype=np.uint16)
            materials[:len(result.M)] = result.M.astype(np.uint16) + 1
            np.save(draft / "sculpt_M.npy", materials)
            say("vista 3D", 0.9)
            limit = int(self.settings["preview_faces"])
            view = result
            if len(result.F) > limit:
                light = sculpting.SculptSettings.from_dict({**project["settings"], "max_faces": limit, "ground": bool(plate is not None and st.ground)})
                view = sculpting.sculpt(scene, rec, light, lambda stage, frac: say(f"vista 3D: {stage}", 0.9 + frac * 0.05),
                                        inferred=inferred)
            view_p, view_f = sculpting.assemble(view, st, plate=plate) if plate is not None else (view.P, view.F)
            (draft / "sculpt.bin").write_bytes(export.viewer_buffers(view_p, view_f))
            say("imagen", 0.95)
            preview.render(view_p, view_f, size=640).save(draft / "sculpt.png")
            info = {**result.info, "file_bytes": size, "triangles_total": int(len(F)), "open_edges": sculpting.open_edges(F, len(P)),
                    "seconds": round(time.time() - t0, 1), "at": time.time(), "settings": {k: getattr(st, k) for k in PROJECT_SETTINGS}}
            info["materials"] = [["Base", [205, 197, 182]]]
            for mat in scene.materials:
                rgb = mat.color if mat.albedo is None else np.median(mat.albedo[::8, ::8, :3].reshape(-1, 3), axis=0)
                info["materials"].append([mat.name, [int(channel) for channel in rgb]])
            begin_publish()
            for artifact in draft.iterdir():
                artifact.replace(pdir / artifact.name)
        project = self.store.get(pid)
        project.setdefault("results", {})["sculpt"] = info
        project["results"].pop("closed", None)
        self._clear_split(project, pdir)
        self._clear_asset(project, pdir)
        for stale in ("closed.stl", "closed.bin", "closed.png", "closed_P.npy", "closed_F.npy"):
            (pdir / stale).unlink(missing_ok=True)
        self.store.save(project)
        return info

    def _remesh(self, project, pdir, P, F, say, fill_interior, bridge_gap_mm, indexed, face_budget):
        """One solid out of open sheets and loose bodies, on a voxel grid in Blender."""
        blender = finish.find_blender(self.settings["blender"])
        if not blender:
            raise PhidiasError("unavailable", "No encuentro Blender en este equipo.", "Instálalo o indica su ruta en el ajuste blender.")
        voxel, shell = float(self.settings["voxel_mm"]), float(self.settings["shell_mm"])
        topology = None
        bridges = None
        with tempfile.TemporaryDirectory(prefix="close-", dir=pdir) as scratch:
            ply = Path(scratch) / "sculpt.ply"
            raw = Path(scratch) / ("closed.npz" if indexed else "closed.stl")
            export.write_ply(ply, P, F)

            def remesh(resolution, bridges, budget):
                say("Blender: fundiendo en un sólido", 0.15)
                raw.unlink(missing_ok=True)
                try:
                    run = finish.close_mesh(blender, ply, raw, resolution, shell, budget, bridges=bridges)
                    say("comprobando", 0.85)
                    if indexed:
                        with np.load(raw, allow_pickle=False) as data:
                            points, faces = data["points"].astype(np.float64), data["faces"]
                    else:
                        points, faces = finish.read_stl(raw)
                except Exception as exc:
                    raise PhidiasError("failed", str(exc)) from exc
                cavities = 0
                if fill_interior:
                    say("rellenando cavidades", 0.88)
                    points, faces, cavities = finish.fill_cavities(points, faces)
                return points, faces, cavities, run

            for resolution in (voxel, voxel * 1.25, voxel * 1.5) if indexed else (voxel,):
                if bridge_gap_mm and bridges is None:
                    # Find contacts before decimation removes vertices on flat surfaces.
                    CP, CF, cavities, run = remesh(resolution, (), 0)
                    bridges, _ = finish.bridge_spans(CP, CF, bridge_gap_mm)
                    if bridges or 0 < face_budget < len(CF):
                        CP, CF, cavities, run = remesh(resolution, bridges, face_budget)
                else:
                    CP, CF, cavities, run = remesh(resolution, bridges or (), face_budget)
                if not indexed:
                    break
                topology = three_mf._mesh_topology(np.round(CP - CP.min(0), 6), CF)
                if not any(value for key, value in topology.items() if key != "triangles"):
                    voxel = resolution
                    break
            else:
                raise PhidiasError("failed", f"Closing left topology defects. / El cierre conserva defectos de topología. {topology}")
        return CP, CF, cavities, run, topology, bridges, voxel

    def _do_close(self, pid: str, say, fill_interior: bool, bridge_gap_mm: float = 0, remesh: bool = False) -> dict[str, Any]:
        project = self.store.get(pid)
        pdir = self.store.dir(pid)
        t0 = time.time()
        say("preparando", 0.05)
        P, F = np.load(pdir / "sculpt_P.npy"), np.load(pdir / "sculpt_F.npy")
        voxel, shell = float(self.settings["voxel_mm"]), float(self.settings["shell_mm"])
        indexed = bool(project["source"].get("print_handoff") or bridge_gap_mm)
        face_budget = int(project["settings"].get("max_faces", 8_000_000))
        topology = None
        bridges = None
        exact = None if indexed or remesh else finish.already_solid(P, F, face_budget)
        if exact:                                            # it was closed: joining its bodies keeps every detail
            CP, CF = exact
            cavities, run = 0, {"log": ["exact"]}
            if fill_interior:
                CP, CF, cavities = finish.fill_cavities(CP, CF)
        else:
            CP, CF, cavities, run, topology, bridges, voxel = self._remesh(project, pdir, P, F, say, fill_interior, bridge_gap_mm, indexed, face_budget)
        CP = CP - CP.min(0)
        size = export.write_stl(pdir / "closed.stl", CP, CF, project["name"])
        np.save(pdir / "closed_P.npy", CP.astype(np.float32))
        np.save(pdir / "closed_F.npy", CF)
        if len(CF) <= int(self.settings["preview_faces"]) * 3:
            (pdir / "closed.bin").write_bytes(export.viewer_buffers(CP, CF))
        preview.render(CP, CF, size=640).save(pdir / "closed.png")
        info = {"triangles_total": int(len(CF)), "open_edges": sculpting.open_edges(CF, len(CP)), "file_bytes": size,
                "size_mm": [round(float(v), 2) for v in CP.max(0)], "exact": bool(exact), "voxel_mm": 0 if exact else voxel, "shell_mm": 0 if exact else shell,
                "seconds": round(time.time() - t0, 1), "at": time.time(), "log": run["log"],
                "fill_interior": fill_interior, "cavities_filled": cavities}
        info["watertight"] = info["open_edges"] == 0
        if topology is not None:
            info["topology"] = topology
        if bridge_gap_mm:
            info["bridges"] = {"gap_limit_mm": bridge_gap_mm, "diameter_mm": 2, "spans_mm": bridges}
        project = self.store.get(pid)
        self._clear_split(project, pdir)
        if project.get("results", {}).get("asset", {}).get("source") == "closed":
            self._clear_asset(project, pdir)
        project.setdefault("results", {})["closed"] = info
        self.store.save(project)
        return info

    def start_split(self, pid: str, spec: dict[str, Any]) -> dict[str, Any]:
        project = self.store.get(pid)
        if not project.get("results", {}).get("closed", {}).get("watertight"):
            raise PhidiasError("invalid", "Primero cierra la malla para obtener un sólido estanco.")
        return self._enqueue("split", pid, spec)

    def start_asset(self, pid: str, spec: dict[str, Any]) -> dict[str, Any]:
        project = self.store.get(pid)
        results = project.get("results", {})
        source = spec["source"] if spec["source"] != "auto" else ("closed" if "closed" in results else "sculpt")
        if source not in results:
            raise PhidiasError("invalid", "Primero hay que esculpir el proyecto." if source == "sculpt" else "Primero hay que cerrar la malla.",
                               "Lanza sculpt_start (y close_start si quieres partir del sólido cerrado) y espera a que acabe.")
        if not finish.find_blender(self.settings["blender"]):
            raise PhidiasError("unavailable", "No encuentro Blender en este equipo.", "Instálalo o indica su ruta en el ajuste blender.")
        return self._enqueue("asset", pid, {**spec, "source": source})

    @staticmethod
    def _clear_asset(project: dict[str, Any], pdir: Path) -> None:
        if project.get("results", {}).pop("asset", None) is not None:
            shutil.rmtree(pdir / "asset", ignore_errors=True)
            for stale in ("asset_P.npy", "asset_F.npy", "asset.bin", "asset.png", "asset_quality.png"):
                (pdir / stale).unlink(missing_ok=True)

    def _do_asset(self, pid: str, say, spec: dict[str, Any]) -> dict[str, Any]:
        project = self.store.get(pid)
        blender = finish.find_blender(self.settings["blender"])
        if not blender:
            raise PhidiasError("unavailable", "No encuentro Blender en este equipo.")
        pdir = self.store.dir(pid)
        t0 = time.time()
        say("preparando la malla de alta resolución", 0.05)
        P, F = self.mesh(pid, spec["source"])
        with tempfile.TemporaryDirectory(prefix="asset-", dir=pdir) as temp:
            folder = Path(temp)
            say("Blender: retopología, UV y horneado", 0.1)
            try:
                report = asset_pipeline.create(P, F, spec, folder, blender, project["name"])
            except ValueError as exc:
                raise PhidiasError("invalid", str(exc)) from exc
            except Exception as exc:
                raise PhidiasError("failed", str(exc)) from exc
            say("guardando el asset", 0.9)
            LP = np.load(folder / "low_P.npy").astype(np.float64)
            LF = np.load(folder / "low_F.npy")
            LP -= LP.min(0)
            for scratch in ("high.ply", "job.json", "report.json", "low_P.npy", "low_F.npy"):
                (folder / scratch).unlink(missing_ok=True)
            self._clear_asset(project, pdir)
            (pdir / "asset").mkdir(exist_ok=True)
            (folder / "asset_quality.png").replace(pdir / "asset_quality.png")
            for artifact in folder.iterdir():
                artifact.replace(pdir / "asset" / artifact.name)
        np.save(pdir / "asset_P.npy", LP.astype(np.float32))
        np.save(pdir / "asset_F.npy", LF)
        (pdir / "asset.bin").write_bytes(export.viewer_buffers(LP, LF))
        preview.render(LP, LF, size=640).save(pdir / "asset.png")
        info = {**report, "source": spec["source"], "triangles_total": int(len(LF)), "size_mm": [round(float(v), 2) for v in LP.max(0)],
                "seconds": round(time.time() - t0, 1), "at": time.time(),
                "files": sorted(path.name for path in (pdir / "asset").iterdir())}
        project = self.store.get(pid)
        project.setdefault("results", {})["asset"] = info
        self.store.save(project)
        return info

    def asset_file(self, pid: str, name: str) -> Path:
        root = self.store.dir(pid)
        path = root / name if name == "asset_quality.png" else root / "asset" / name
        if "asset" not in self.store.get(pid).get("results", {}) or path.name != name or not path.is_file():
            raise PhidiasError("not_found", "Ese archivo del asset todavía no existe.", "Lanza asset_start y espera a que acabe.")
        return path

    @staticmethod
    def _clear_split(project: dict[str, Any], pdir: Path) -> None:
        if project.get("results", {}).pop("split", None):
            for file in ("piece-a.stl", "piece-b.stl", "pieces.3mf"):
                try:
                    (pdir / file).unlink(missing_ok=True)
                except OSError:
                    log.warning("Could not remove obsolete print file %s", file)

    def _do_split(self, pid: str, say, spec: dict[str, Any]) -> dict[str, Any]:
        project = self.store.get(pid)
        blender = finish.find_blender(self.settings["blender"])
        P, F = self.mesh(pid, "closed")
        pdir = self.store.dir(pid)
        with tempfile.TemporaryDirectory(prefix="split-", dir=pdir) as temp:
            say("cortando y preparando encajes", 0.15)
            folder = Path(temp)
            try:
                info = print_split.create(P, F, spec, folder, blender)
            except ValueError as exc:
                raise PhidiasError("invalid", str(exc)) from exc
            say("guardando las piezas", 0.95)
            for name in ("piece-a.stl", "piece-b.stl", "pieces.3mf"):
                (folder / name).replace(pdir / name)
        project.setdefault("results", {})["split"] = info
        self.store.save(project)
        return info

    def print_file(self, pid: str, which: str) -> Path:
        project = self.store.get(pid)
        results = project.get("results", {})
        pdir = self.store.dir(pid)
        if which in ("piece-a.stl", "piece-b.stl", "pieces.3mf") and "split" in results and (pdir / which).is_file():
            return pdir / which
        if which not in ("sculpt.3mf", "closed.3mf") or which[:-4] not in results:
            raise PhidiasError("not_found", "Ese archivo de impresión todavía no existe.")
        source = which[:-4]
        with self._print_lock:
            return self._mesh_print_file(pid, project, pdir, source)

    def _mesh_print_file(self, pid, project, pdir, source):
        path = pdir / f"{source}.3mf"
        if path.is_file() and path.stat().st_mtime_ns >= (pdir / f"{source}.stl").stat().st_mtime_ns:
            return path
        P, F = self.mesh(pid, source)
        attrs = pdir / "sculpt_M.npy"
        materials = np.load(attrs, allow_pickle=False) if source == "sculpt" and attrs.is_file() else None
        palette = project["results"][source].get("materials") or [("Base", (205, 197, 182))]
        if materials is not None and (len(materials) != len(F) or (len(materials) and materials.max() >= len(palette))):
            materials = None
        with tempfile.TemporaryDirectory(prefix="3mf-", dir=pdir) as temp:
            draft = Path(temp) / path.name
            three_mf.write(draft, [(project["name"], P, F, materials)], palette)
            draft.replace(path)
        return path

    # ------------------------------------------------------------------ results
    def mesh(self, pid: str, which: str) -> tuple[np.ndarray, np.ndarray]:
        pdir = self.store.dir(pid)
        if which == "before":
            project = self.store.get(pid)
            scene = self.scene(pid)
            scale = self._settings_of(project).size_mm / max(float(scene.extents.max()), 1e-9)
            return (scene.P - scene.P.min(0)) * scale, scene.F
        if which not in RESULTS or not (pdir / f"{which}_P.npy").is_file():
            raise PhidiasError("not_found", "Ese resultado todavía no existe.", "Lanza sculpt_start (y close_start para el sólido cerrado).")
        return np.load(pdir / f"{which}_P.npy").astype(np.float64), np.load(pdir / f"{which}_F.npy")

    def look(self, pid: str, which: str = "sculpt", view: str = "iso", yaw: Optional[float] = None, pitch: Optional[float] = None,
             size: int = 900, region: Optional[list[float]] = None, compare: bool = False, wire: bool = True) -> bytes:
        y, p = preview.VIEWS.get(view, preview.VIEWS["iso"])
        y = y if yaw is None else yaw
        p = p if pitch is None else pitch
        size = int(min(max(size, 200), 2000))
        P, F = self.mesh(pid, which)
        edges = None
        if which == "remodel" and wire and (self.store.dir(pid) / "remodel_E.npy").is_file():
            edges = np.load(self.store.dir(pid) / "remodel_E.npy")
        img = preview.render(P, F, yaw=y, pitch=p, size=size, region=region, edges=edges)
        if compare and which != "before":
            BP, BF = self.mesh(pid, "before")
            if region is None:                             # the result sits on its base: line the original up with it
                BP = BP + np.array([0, 0, float(P[:, 2].max() - BP[:, 2].max())])
            img = preview.side_by_side([preview.render(BP, BF, yaw=y, pitch=p, size=size, region=region), img], ["original", "remodelado" if which == "remodel" else "esculpido"])
        return preview.png(img)

    def compare_projects(self, pid: str, other_id: str, result: str, other_result: str, image: bool = False):
        project, other = self.store.get(pid), self.store.get(other_id)
        first, second = self.mesh(pid, result), self.mesh(other_id, other_result)

        def describe(record, kind, mesh):
            points, faces = mesh
            return {"id": record["id"], "name": record["name"], "result": kind,
                    "dimensions_mm": np.ptp(points, axis=0).round(3).tolist(), "triangles": len(faces)}

        left, right = describe(project, result, first), describe(other, other_result, second)
        report = {"left": left, "right": right, "delta_mm": [
            round(a - b, 3) for a, b in zip(left["dimensions_mm"], right["dimensions_mm"])
        ]}
        left_materials, right_materials = project["materials"], other["materials"]
        keys = ("recipe", "depth_mm", "invert", "cutout", "enrich", "steps", "smooth")
        changes = {}
        for material in sorted(left_materials.keys() | right_materials.keys()):
            a = {key: left_materials.get(material, {}).get(key) for key in keys}
            b = {key: right_materials.get(material, {}).get(key) for key in keys}
            if a != b:
                changes[material] = {"left": a, "right": b}
        report["material_changes"] = changes
        if not image:
            return report, None

        low = np.minimum(first[0].min(axis=0), second[0].min(axis=0))
        high = np.maximum(first[0].max(axis=0), second[0].max(axis=0))
        region = [*((low + high) / 2), max(float(np.linalg.norm(high - low)) * 0.53, 1e-6)]
        pictures = [preview.render(points, faces, size=380, region=region) for points, faces in (first, second)]
        return report, preview.png(preview.side_by_side(pictures, ["", ""]))

    def inspect_mesh(self, pid: str, result: str) -> dict[str, Any]:
        points, faces = self.mesh(pid, result)
        used = points[np.unique(faces)]
        return {"result": result, "dimensions_mm": np.ptp(used, axis=0).round(3).tolist(),
                "vertices": len(used), **three_mf._mesh_topology(points, faces)}

    def _export_remodel(self, project: dict[str, Any], folder: str) -> dict[str, Any]:
        src = self.store.dir(project["id"]) / "remodel"
        if not (src / "remodel.obj").is_file():
            raise PhidiasError("not_found", "Todavía no hay remodelado.", "Lanza remodel_start y espera a que acabe.")
        dest = Path(folder).expanduser() if folder else (Path(self.settings["export_dir"]) if self.settings["export_dir"]
                                                         else Path(project["source"]["path"]).parent / "Phidias")
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError:
            dest = self.config.data_dir / "exports"
            dest.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in project["name"]).strip() or project["id"]
        size = int(round(float(project["settings"].get("size_mm", 0))))
        paths = []
        for ext in ("blend", "obj"):
            out = dest / f"{safe} {size}mm remodelado.{ext}"
            shutil.copyfile(src / f"remodel.{ext}", out)
            paths.append(str(out))
        r = project["results"]["remodel"]
        return {"path": paths[0], "paths": paths, "result": "remodel", "quads": r["quads"], "tris": r["tris"], "ngons": r["ngons"]}

    def _export_asset(self, project: dict[str, Any], folder: str) -> dict[str, Any]:
        info = project["results"]["asset"]
        src = self.store.dir(project["id"]) / "asset"
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in project["name"]).strip() or project["id"]
        if folder:
            base = Path(folder).expanduser()
        elif self.settings["export_dir"]:
            base = Path(self.settings["export_dir"])
        else:
            base = Path(project["source"]["path"]).parent / "Phidias"
        dest = base / f"{safe} asset"
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError:
            dest = self.config.data_dir / "exports" / f"{safe} asset"
            dest.mkdir(parents=True, exist_ok=True)
        paths = []
        for name in info["files"]:
            if (src / name).is_file():
                shutil.copyfile(src / name, dest / name)
                paths.append(str(dest / name))
        if not paths:
            raise PhidiasError("not_found", "Todavía no hay asset.", "Lanza asset_start y espera a que acabe.")
        return {"path": paths[0], "paths": paths, "folder": str(dest), "result": "asset", "triangles": info["triangles_total"],
                "bytes": sum(Path(p).stat().st_size for p in paths)}

    def export_result(self, pid: str, which: str = "", folder: str = "", fmt: str = "stl") -> dict[str, Any]:
        project = self.store.get(pid)
        results = project.get("results", {})
        if which == "asset":
            if "asset" not in results:
                raise PhidiasError("not_found", "Todavía no hay asset.", "Lanza asset_start y espera a que acabe.")
            return self._export_asset(project, folder)
        if not which:
            if fmt == "3mf":
                which = "split" if "split" in results else "sculpt"
            else:
                which = "remodel" if "remodel" in results else ("closed" if "closed" in results else "sculpt")
        if which == "remodel":
            if fmt == "3mf":
                raise PhidiasError("invalid", "Elige el esculpido, el sólido cerrado o las piezas para exportar 3MF.")
            return self._export_remodel(project, folder)
        if which == "split":
            files = ["pieces.3mf"] if fmt == "3mf" else ["piece-a.stl", "piece-b.stl", "pieces.3mf"]
            sources = [self.print_file(pid, name) for name in files]
        elif fmt == "3mf":
            sources = [self.print_file(pid, f"{which}.3mf")]
        else:
            sources = [self.store.dir(pid) / f"{which}.stl"]
        if which not in results or any(not src.is_file() for src in sources):
            raise PhidiasError("not_found", "Ese resultado todavía no existe.", "Lanza sculpt_start y espera a que acabe.")
        if folder:
            dest = Path(folder).expanduser()
        elif self.settings["export_dir"]:
            dest = Path(self.settings["export_dir"])
        elif project["source"].get("print_handoff", {}).get("piece_id"):
            dest = self.config.data_dir / "exports"
        else:
            dest = Path(project["source"]["path"]).parent / "Phidias"
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError:
            dest = self.config.data_dir / "exports"
            dest.mkdir(parents=True, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in project["name"]).strip() or project["id"]
        size = int(round(float(project["settings"].get("size_mm", 0))))
        paths = []
        for src in sources:
            suffix = f" {src.stem}" if which == "split" else (" cerrado" if which == "closed" else "")
            out = dest / f"{safe} {size}mm{suffix}{src.suffix}"
            shutil.copyfile(src, out)
            paths.append(out)
        report = {"path": str(paths[0]), "paths": [str(p) for p in paths], "bytes": sum(p.stat().st_size for p in paths),
                  "result": which, "triangles": results[which].get("triangles_total")}
        if fmt == "3mf" and project["source"].get("print_handoff"):
            report["topology"] = self.check_print(str(paths[0]))
        return report

    def check_print(self, path: str) -> dict[str, Any]:
        try:
            return three_mf.check(Path(path))
        except (OSError, ValueError) as exc:
            raise PhidiasError("invalid", f"Cannot inspect the 3MF. / No se puede comprobar el 3MF. {exc}") from exc
