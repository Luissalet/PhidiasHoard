"""What Phidias holds, takes and gives for the rest of the family (docs/commons/materials.md of the Hub): its projects, each
with the best mesh it has in the format asked for."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np

from .engine import weight
from .errors import PhidiasError
from .family_related import project_uri
from .hoard_link import fam_materials as fm
from .scan import family as scan_shelf

NAMES = {"closed": ("Sólido cerrado", "Closed solid"), "sculpt": ("Esculpido", "Sculpt"), "remodel": ("Remodelado", "Remodelled"),
         "asset": ("Asset de juego", "Game asset"), "before": ("Original", "Original")}
PRINT = ("closed", "sculpt")


def _day(ts: Any) -> Optional[str]:
    try:
        return datetime.fromtimestamp(float(ts), timezone.utc).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _size(values: Any) -> str:
    return " × ".join(f"{float(v):.1f}".removesuffix(".0").replace(".", ",") for v in values or []) + " mm" if values else ""


class Projects:
    def __init__(self, services):
        self._services = services

    @property
    def svc(self):
        return self._services()

    @staticmethod
    def best(project: dict) -> str:
        return next((k for k in ("closed", "sculpt", "remodel", "asset") if k in project.get("results", {})), "before")

    def formats(self, project: dict) -> list[str]:
        results, out = project.get("results", {}), ["mesh/stl", "mesh/glb"]
        if "remodel" in results:
            out.append("mesh/obj")
        if "sculpt" in results:
            out.append("mesh/3mf")
        return [*out, "image/png"]

    def size(self, project: dict) -> list[float]:
        found = project.get("results", {}).get(self.best(project), {}).get("size_mm")
        if found:
            return found
        ext = project["source"].get("extents") or [0, 0, 0]
        scale = float(project["settings"].get("size_mm", 0)) / max(max(ext), 1e-9)
        return [round(v * scale, 1) for v in ext]

    def row(self, project: dict, matched: bool = False) -> dict:
        best = self.best(project)
        words = [NAMES[best][0] if best != "before" else "Sin esculpir", _size(self.size(project)),
                 f"{len(project['zones'])} zonas" if len(project.get("zones") or []) > 1 else "1 zona" if project.get("zones") else ""]
        # What it looks like and what it would give: a new sculpt is another revision, renaming it too.
        stamp = hashlib.sha256(f"{project['id']}|{project.get('updated')}".encode()).hexdigest()[:16]
        return fm.thing("project", project["id"], project["name"], updated=_day(project.get("updated")), created=_day(project.get("created")),
                        revision="r-" + stamp, summary=", ".join(w for w in words if w), matched=matched, formats=self.formats(project))

    def things(self, query) -> list[dict]:
        if not query.wants("project"):
            return []
        if query.id is not None:
            project = self.get(query.id)
            return [self.row(project)] if project else []
        words = fm._fold(query.text or "").split()
        rows = []
        for project in self.svc.store.list():
            if words and not all(w in fm._fold(f"{project['name']} {project['source'].get('path', '')}") for w in words):
                continue
            if query.since is not None and float(project.get("updated", 0)) < query.since.timestamp():
                continue
            rows.append(self.row(project, matched=bool(words)))
        return rows[:query.limit]

    def get(self, ident: Any) -> Optional[dict]:
        try:
            return self.svc.store.get(str(ident))
        except PhidiasError:
            return None

    # ---- the files
    def _light(self, project: dict, which: str) -> tuple[np.ndarray, np.ndarray]:
        """The mesh of the 3-D view: what a preview needs and no more."""
        raw = (self.svc.store.dir(project["id"]) / f"{which}.bin").read_bytes()
        points, faces = (int(v) for v in np.frombuffer(raw, "<u4", 2))
        return (np.frombuffer(raw, "<f4", points * 3, 8).reshape(-1, 3).astype(float),
                np.frombuffer(raw, "<u4", faces * 3, 8 + 12 * points).reshape(-1, 3).astype(np.int32))

    def _out(self, project: dict, which: str, suffix: str) -> Path:
        folder = self.svc.config.data_dir / "exports" / "family"
        folder.mkdir(parents=True, exist_ok=True)
        stem = re.sub(r"[^\w-]+", "-", project["name"]).strip("-")[:60] or "model"
        when = project.get("results", {}).get(which, {}).get("at") or project.get("updated")
        key = hashlib.sha256(f"{project['id']}|{which}|{when}".encode()).hexdigest()[:10]
        return folder / f"{stem}-{key}.{suffix}"

    def _stl(self, project: dict, which: str) -> Path:
        from .engine import export

        ready = self.svc.store.dir(project["id"]) / f"{which}.stl"
        if which in PRINT and ready.is_file():
            return ready
        target = self._out(project, which, "stl")
        if not target.is_file():
            P, F = self.svc.mesh(project["id"], which)
            export.write_stl(target, P - P.min(0), F, project["name"])
        return target

    def preview(self, ref) -> Optional[list]:
        project = self.get(ref.id)
        if project is None:
            return None
        best = self.best(project)
        folder = self.svc.store.dir(project["id"])
        image = folder / f"{best}.png"
        size = self.size(project)
        info = project.get("results", {}).get(best, {})
        light = self._out(project, best, "preview.stl")
        if not light.is_file() and (folder / f"{best}.bin").is_file():
            from .engine import export

            P, F = self._light(project, best)
            export.write_stl(light, P, F, project["name"])
        grams = None
        if best != "asset" and (folder / f"{best}.bin").is_file() and (best != "before" or project["source"].get("format") in ("stl", "3mf")):
            P, F = self._light(project, best)
            grams = weight.measures(P, F, {k: self.svc.settings[k] for k in ("filament", "infill", "walls")})["weight"]
        zones = project.get("zones") or []
        blocks = [fm.mesh(light, size_mm=size, image=image if image.is_file() else None) if light.is_file() else image.is_file() and fm.image(image, project["name"]),
                  fm.facts([(("Estado", "State"), NAMES[best][0]), (("Medidas", "Size"), _size(size)),
                            (("Peso impreso", "Printed weight"), grams and f"≈ {grams['grams']:.0f} g {grams['filament'].upper()}"),
                            (("Triángulos", "Triangles"), info.get("triangles_total") or project["source"].get("triangles")),
                            (("Malla", "Mesh"), "" if info.get("open_edges") is None else "cerrada" if info["open_edges"] == 0 else f"{info['open_edges']} bordes abiertos"),
                            (("Zonas", "Zones"), ", ".join(z["name"] for z in zones)), (("Origen", "Source"), Path(project["source"].get("path", "")).name)])]
        return [b for b in blocks if b]

    def material(self, ref, type_: str):
        project = self.get(ref.id)
        if project is None:
            return None
        results, folder = project.get("results", {}), self.svc.store.dir(project["id"])
        best, name = self.best(project), project["name"]
        if type_ == "image/png":
            return fm.file(folder / f"{best}.png", type_, name=f"{name}.png") if (folder / f"{best}.png").is_file() else None
        if type_ == "mesh/obj":
            path = folder / "remodel" / "remodel.obj"
            return fm.file(path, type_, name=f"{name}.obj") if "remodel" in results and path.is_file() else None
        if type_ == "mesh/3mf":
            return fm.file(self.svc.print_file(project["id"], "sculpt.3mf"), type_, name=f"{name}.3mf") if "sculpt" in results else None
        if type_ == "mesh/stl":
            which = next((k for k in PRINT if k in results), "remodel" if "remodel" in results else "before")
            return fm.file(self._stl(project, which), type_, name=f"{name}.stl")
        if type_ == "mesh/glb":
            ready = folder / "asset" / "asset.glb"
            if "asset" in results and ready.is_file():
                return fm.file(ready, type_, name=f"{name}.glb")
            path = self._out(project, best, "glb")
            if not path.is_file():
                from .engine import export

                P, F = self._light(project, best) if (folder / f"{best}.bin").is_file() else self.svc.mesh(project["id"], best)
                export.write_glb(path, P, F, name)
            return fm.file(path, type_, name=f"{name}.glb")
        return None


def install(app: Any, services) -> None:
    from .cut.family import Figures
    from .cut.tools import cuts_of

    home, figures, scans = Projects(services), Figures(lambda: cuts_of(services())), scan_shelf.Shelf(services, fm)

    def whose(ref):
        return {"cut": figures, scan_shelf.KIND: scans}.get(ref.kind, home)

    fm.install_fastapi(app, "phidias", things=lambda q: [*home.things(q), *figures.things(q), *scans.things(q)],
                       preview=lambda ref: whose(ref).preview(ref), material=lambda ref, type_: whose(ref).material(ref, type_))


__all__ = ["install", "Projects", "project_uri"]
