"""Figures being taken apart: ``<data>/cuts/<id>/``.

What the person decides (cuts, joints, bed, names) is a small document, ``cut.json``, and every change of it is a revision
that can be undone. The parts are always rebuilt from the original solid and that document."""

from __future__ import annotations

import copy
import json
import logging
import shutil
import struct
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from ..engine import export, preview, three_mf
from ..errors import PhidiasError
from ..hoard_link.atomic import read_json, write_json_atomic
from . import build as building
from . import cutters, joints, limbs, plates, section, solid

log = logging.getLogger("phidias.cut")
DENSITY = {"PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "resina": 1.12}
UNDO = 200
PLAN = ("cuts", "names", "bed", "clearance", "marks", "wall", "material")
VIEW_TRIANGLES = 260_000
NEUTRAL = (196, 192, 184)


class Cuts:
    def __init__(self, root: Path, mesh_of: Optional[Callable[[str, str], tuple]] = None, project_of: Optional[Callable[[str], dict]] = None):
        self.root = Path(root)
        self.mesh_of, self.project_of = mesh_of, project_of
        self.jobs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="phidias-cut")
        self._lock = threading.RLock()
        self._cache: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        for doc in self.list():                              # the app was closed while these were being opened
            if doc.get("state") == "opening":
                self._start("open", doc["id"], self._do_open)

    # the documents --------------------------------------------------------------------------------------------------
    def dir(self, cid: str) -> Path:
        if not cid or not str(cid).isalnum():
            raise PhidiasError("not_found", "No hay ningún corte con ese id.", "cut_list enseña los que hay.")
        return self.root / str(cid)

    def get(self, cid: str) -> dict[str, Any]:
        data = read_json(self.dir(cid) / "cut.json", default=None)
        if not isinstance(data, dict):
            raise PhidiasError("not_found", "No hay ningún corte con ese id.", "cut_list enseña los que hay.")
        return data

    def list(self) -> list[dict[str, Any]]:
        out = []
        for d in self.root.iterdir() if self.root.is_dir() else []:
            data = read_json(d / "cut.json", default=None)
            if isinstance(data, dict) and data.get("id"):
                out.append(data)
        return sorted(out, key=lambda c: -float(c.get("updated", 0)))

    def _save(self, doc: dict[str, Any], touch: bool = True) -> dict[str, Any]:
        if touch:
            doc["updated"] = time.time()
        write_json_atomic(self.dir(doc["id"]) / "cut.json", doc)
        return doc

    def _step(self, doc: dict[str, Any], what: str) -> None:
        """Keep the plan as it was, to undo; what had been undone is gone."""
        folder = self.dir(doc["id"]) / "history"
        folder.mkdir(exist_ok=True)
        n = int(doc.get("revision", 0))
        write_json_atomic(folder / f"{n:06d}.json", {"what": what, "at": time.time(), "plan": {k: doc.get(k) for k in PLAN}})
        for f in folder.glob("*.json"):
            k = int(f.stem)
            if k > n or k < n - UNDO:
                f.unlink(missing_ok=True)
        doc["revision"] = n + 1
        doc["top"] = n + 1

    def undo(self, cid: str, redo: bool = False) -> dict[str, Any]:
        with self._lock:
            doc = self.get(cid)
            folder = self.dir(cid) / "history"
            n = int(doc.get("revision", 0))
            to = n + 1 if redo else n - 1
            saved = read_json(folder / f"{to:06d}.json", default=None)
            if not saved or to < 0 or to > int(doc.get("top", n)):
                raise PhidiasError("invalid", "No hay nada que rehacer." if redo else "No hay nada que deshacer.")
            here = folder / f"{n:06d}.json"
            if not here.is_file():
                write_json_atomic(here, {"what": "", "at": time.time(), "plan": {k: doc.get(k) for k in PLAN}})
            doc.update(saved["plan"])
            doc["revision"] = to
            return self._save(doc)

    # opening --------------------------------------------------------------------------------------------------------
    def again(self, project_id: str) -> Optional[dict[str, Any]]:
        """The figure already opened from what that project has now, to go on with its cuts."""
        results = self.project_of(project_id).get("results", {}) if self.project_of else {}
        result = next((r for r in ("closed", "sculpt") if r in results), "")
        now = {"project": project_id, "result": result, "made_at": (results.get(result) or {}).get("at")}
        if not now["made_at"]:
            return None
        found = next((d for d in self.list() if d.get("state") == "ready" and all(d["source"].get(k) == v for k, v in now.items())), None)
        return self._save(found) if found else None

    def open(self, *, path: str = "", project_id: str = "", result: str = "", name: str = "", size_mm: float = 0, uri: str = "",
             bed: Optional[dict[str, Any]] = None, up: str = "", wait: bool = False) -> dict[str, Any]:
        solid.kernel()
        source: dict[str, Any] = {"uri": uri or None}
        if project_id:
            if not self.project_of:
                raise PhidiasError("invalid", "Aquí no hay proyectos.")
            project = self.project_of(project_id)
            result = result or next((r for r in ("closed", "sculpt") if r in project.get("results", {})), "")
            if not result:
                raise PhidiasError("invalid", "Ese proyecto todavía no tiene un resultado que cortar.", "Esculpe y cierra la malla antes.")
            made_at = (project.get("results", {}).get(result) or {}).get("at")
            source.update(project=project_id, result=result, uri=f"hoard://phidias/project/{project_id}", made_at=made_at)
            name = name or project["name"]
        else:
            file = Path(path).expanduser()
            if not path or not file.is_file():
                raise PhidiasError("not_found", f"No existe el fichero {path or '(vacío)'}.")
            if file.suffix.lower() not in solid.MESH_TYPES:
                raise PhidiasError("invalid", f"No sé abrir «{file.suffix or file.name}».", "Vale STL, 3MF, OBJ, PLY, GLB, glTF y DAE.")
            source["path"] = str(file)
            name = name or file.stem.replace("_", " ")
        up = up or ("y" if Path(source.get("path") or "").suffix.lower() in (".glb", ".gltf") else "z")
        cid = uuid.uuid4().hex[:10]
        folder = self.root / cid
        folder.mkdir(parents=True, exist_ok=True)
        if source.get("path"):                               # the figure stays the same if the file moves or changes
            kept = folder / ("source" + Path(source["path"]).suffix.lower())
            shutil.copyfile(source["path"], kept)
            source["kept"] = kept.name
        doc = {"id": cid, "name": name.strip()[:120] or "Figura", "created": time.time(), "source": source, "state": "opening",
               "revision": 0, "top": 0, "cuts": [], "names": [], "bed": bed or {"id": "", "name": "", "size": list(plates.BED)}, "clearance": joints.CLEARANCE,
               "marks": True, "wall": joints.WALL, "material": "PLA", "made": None, "ask": {"size_mm": size_mm, "up": up}}
        self._save(doc)
        job = self._start("open", cid, self._do_open)
        return self._wait(job) if wait else {"cut": self.public(self.get(cid)), "job": job}

    def _do_open(self, cid: str, say) -> dict[str, Any]:
        doc = self.get(cid)
        folder = self.dir(cid)
        try:
            say("leyendo la malla", 0.05)
            src = doc["source"]
            if src.get("project"):
                P, F = self.mesh_of(src["project"], src["result"])
                data = {"P": P, "F": F, "colours": None, "palette": [], "mm": 1.0}
            else:
                data = solid.read(folder / src["kept"])
            P = np.asarray(data["P"], float) * data["mm"]
            if doc["ask"].get("up") == "y":
                P = np.stack([P[:, 0], -P[:, 2], P[:, 1]], 1)
            size = float(np.ptp(P, axis=0).max()) if len(P) else 0
            notes = []
            want = float(doc["ask"].get("size_mm") or 0)
            if want > 0:
                P = P * (want / max(size, 1e-9))
            elif size < 4 or size > 3000:
                notes.append(solid.note("scale", f"El fichero mide {size:.3g} mm de lado mayor: di qué tamaño quieres.",
                                        f"The file is {size:.3g} mm across: say what size you want.", size_mm=round(size, 3)))
            P = P - np.r_[0.5 * (P[:, :2].min(0) + P[:, :2].max(0)), P[:, 2].min()]
            say("haciendo un sólido", 0.2)
            made = solid.to_solid(P, data["F"], data["colours"], data["palette"])
            u = solid.unpack(made.body)
            np.savez(folder / "solid.new.npz", P=u["P"].astype(np.float32), F=u["F"].astype(np.uint32), C=u["colour"].astype(np.uint16),
                     palette=np.asarray(made.palette, np.uint8).reshape(-1, 3))
            say("preparando la vista", 0.65)
            if "before" in doc:                              # another size: the steps back and the parts were of the old one
                shutil.rmtree(folder / "history", ignore_errors=True)
                shutil.rmtree(folder / "parts", ignore_errors=True)
            (folder / "solid.new.npz").replace(folder / "solid.npz")
            say("preparando la vista", 0.7)
            self._remember(cid, made)
            (folder / "view.bin").write_bytes(self._view([("figure", self._live(cid)["view"], None)], made))
            self._picture(u["P"], u["F"], folder / "figure.png")
            stand = plates.support_of(*(lambda v: (v["P"], v["F"]))(solid.unpack(self._live(cid)["light"])))
            doc = self.get(cid)
            doc.pop("before", None)
            doc.update(state="ready", size_mm=[round(float(v), 2) for v in made.size], volume_mm3=round(made.body.volume(), 1),
                       triangles=int(made.body.num_tri()), shells=made.shells, notes=made.notes + notes,
                       palette=[list(map(int, c)) for c in made.palette], support_mm3=round(stand["support"], 1))
            self._save(doc)
            return self.public(doc)
        except Exception as exc:
            if getattr(exc, "code", "") == "stopped" and not (folder / "solid.npz").is_file():
                shutil.rmtree(folder, ignore_errors=True)
                raise
            doc = self.get(cid)
            before = doc.get("before")
            (folder / "solid.new.npz").unlink(missing_ok=True)
            if before:                                       # stopped, or its source is gone: the figure stays as it was
                self._cache.pop(cid, None)
                self._save(before)
            else:
                doc.update(state="failed", error=str(exc))
                self._save(doc)
            raise

    def resize(self, cid: str, size_mm: float = 0, up: str = "", wait: bool = False) -> dict[str, Any]:
        """The same figure at another size, with its cuts where they were; or standing on another axis, without them."""
        doc = self.get(cid)
        if doc.get("state") == "opening":
            raise PhidiasError("busy", "La figura se está abriendo todavía.")
        was = float(max(doc.get("size_mm") or [0]))
        ask = doc.setdefault("ask", {})
        turned = bool(up) and up != ask.get("up", "z")
        want = float(size_mm or was or ask.get("size_mm") or 0)
        if not turned and was and abs(want - was) < 1e-6:
            return self.public(doc) if wait else {"cut": self.public(doc), "job": None}
        with self._lock:
            before = copy.deepcopy(doc) if doc.get("state") == "ready" else None
            k = want / was if was else 1.0
            ask.update(size_mm=want, up=up or ask.get("up", "z"))
            if turned:
                doc["cuts"], doc["names"] = [], []
            for c in doc["cuts"]:
                for key in ("point", "line", "points"):
                    if c.get(key):
                        c[key] = (np.asarray(c[key], float) * k).round(4).tolist()
            for n in doc["names"]:
                n["at"] = _r(np.asarray(n["at"], float) * k, 2)
            doc.update(state="opening", made=None, revision=0, top=0, **({"before": before} if before else {}))
            self._cache.pop(cid, None)
            self._save(doc)
        job = self._start("open", cid, self._do_open)
        return self._wait(job) if wait else {"cut": self.public(self.get(cid)), "job": job}

    # the solid in memory --------------------------------------------------------------------------------------------
    def _remember(self, cid: str, made: solid.Solid) -> dict[str, Any]:
        live = {"solid": made, "light": solid.light(made.body, 40_000)}
        live["view"] = solid.light(made.body, VIEW_TRIANGLES)
        with self._lock:
            self._cache[cid] = live
            while len(self._cache) > 2:
                self._cache.popitem(last=False)
        return live

    def _live(self, cid: str) -> dict[str, Any]:
        with self._lock:
            if cid in self._cache:
                self._cache.move_to_end(cid)
                return self._cache[cid]
        doc = self.get(cid)
        file = self.dir(cid) / "solid.npz"
        if doc.get("state") != "ready" or not file.is_file():
            raise PhidiasError("busy" if doc.get("state") == "opening" else "invalid",
                               "La figura se está abriendo todavía." if doc.get("state") == "opening" else (doc.get("error") or "La figura no se pudo abrir."))
        with np.load(file) as z:
            palette = [tuple(int(v) for v in c) for c in z["palette"]]
            made = solid.to_solid(z["P"], z["F"].astype(np.int64), z["C"].astype(np.int64) if palette else None, palette)
        return self._remember(cid, made)

    # what the page asks while it is being used ------------------------------------------------------------------------
    def ring(self, cid: str, point: list[float], normal: Optional[list[float]] = None, thin: bool = True, reach: float = 0) -> dict[str, Any]:
        """The cut a plane would make at a place: its outline, how much it crosses and what would come off."""
        live = self._live(cid)
        body = live["light"]
        p = np.asarray(point, float)
        if normal is None:
            normal = self._limb_direction(live, p)
        try:
            if thin:
                frame, region = section.thinnest(body, p, normal, reach=reach or float(live["solid"].size.max()) * 0.02, tilt=25)
            else:
                frame = section.Frame.of(p, normal)
                found = section.regions(body, frame)
                region = section.region_at(found, (0, 0))
                if region is None:
                    raise ValueError("El plano no toca la figura.")
        except ValueError as exc:
            raise PhidiasError("invalid", str(exc)) from exc
        blade = limbs._blade(body, frame, region)
        apart = limbs._apart(body, [(frame, region, blade)])
        middle, widest = section.Room(region.polygons).widest()
        return {"point": _r(frame.o), "normal": _r(frame.n, 5), "ring": [_r(q, 2) for q in frame.lift(building.cutters_thin(region.outline, 220))],
                "area_mm2": round(region.area, 1), "room_mm": round(2 * widest, 1), "separates": apart is not None,
                "share": round(apart[0] / max(sum(apart), 1e-9), 4) if apart else 0.0}

    def _limb_direction(self, live, p: np.ndarray) -> np.ndarray:
        """Which way the limb runs at a point of its surface: across the direction in which the surface around it turns."""
        if "surface" not in live:
            u = solid.unpack(live["light"])
            P, F = u["P"], u["F"]
            N = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
            live["surface"] = (P[F].mean(1), N)
        c, N = live["surface"]
        size = float(live["solid"].size.max())
        for r in (0.05, 0.09, 0.16):
            near = np.linalg.norm(c - p, axis=1) < r * size
            if near.sum() > 40:
                n = N[near] / np.maximum(np.linalg.norm(N[near], axis=1, keepdims=True), 1e-9)
                w, V = np.linalg.eigh((n * np.linalg.norm(N[near], axis=1, keepdims=True)).T @ n)
                if w[1] > 3.0 * w[0]:                         # normals fan out in a plane: the limb runs across it
                    return V[:, 0]
        return V[:, 0] if near.any() else np.array([0, 0, 1.0])

    def path(self, cid: str, points: list[list[float]], snap: float = 0.6, closed: bool = True, flatness: float = 0.0) -> dict[str, Any]:
        """A line over the surface through the given points; with ``snap`` it prefers the creases on its way."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import dijkstra
        from scipy.spatial import cKDTree
        live = self._live(cid)
        if "walk" not in live:
            u = solid.unpack(live["view"] if live["view"].num_tri() < 160_000 else solid.light(live["view"], 140_000))
            P, F = u["P"], u["F"]
            a, b = F.reshape(-1), np.roll(F, -1, 1).reshape(-1)
            N = np.zeros_like(P)
            face = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
            for k in range(3):
                np.add.at(N, F[:, k], face)
            N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
            size = np.linalg.norm(P[a] - P[b], axis=1) + 1e-6
            bend = np.bincount(a, weights=np.einsum("ij,ij->i", P[b] - P[a], N[a]) / size, minlength=len(P)) / np.maximum(np.bincount(a, minlength=len(P)), 1)
            g = coo_matrix((np.ones(len(a)), (a, b)), shape=(len(P), len(P))).tocsr()
            deg = np.maximum(np.asarray(g.sum(1)).ravel(), 1)
            for _ in range(2):
                bend = 0.5 * bend + 0.5 * (g @ bend) / deg
            crease = np.clip(bend / max(float(np.percentile(np.abs(bend), 97)), 1e-6), 0, 1)
            live["walk"] = {"P": P, "a": a, "b": b, "size": size, "crease": crease, "tree": cKDTree(P), "F": F}
        w = live["walk"]
        P = w["P"]
        at = w["tree"].query(np.asarray(points, float))[1]
        cost = w["size"] * (1 - 0.85 * float(np.clip(snap, 0, 1)) * 0.5 * (w["crease"][w["a"]] + w["crease"][w["b"]]))
        g = coo_matrix((cost, (w["a"], w["b"])), shape=(len(P), len(P))).tocsr()
        order = list(at) + ([at[0]] if closed and len(at) > 2 else [])
        line: list[int] = []
        for s, t in zip(order[:-1], order[1:]):
            if s == t:
                continue
            far = float(np.linalg.norm(P[s] - P[t]))
            _, before = dijkstra(g, directed=False, indices=int(s), return_predecessors=True, limit=6 * far + 40)
            step, k = [], int(t)
            while k != s and k >= 0:
                step.append(k)
                k = int(before[k])
            if k < 0:
                raise PhidiasError("invalid", "No hay camino por la superficie entre dos de los puntos.")
            line += [int(s)] + step[::-1][:-1]
        L = P[line] if line else P[at]
        if len(L) > 5 and closed:
            count = int(np.clip(np.linalg.norm(np.roll(L, -1, 0) - L, axis=1).sum() / 1.0, 24, 220))
            L = cutters.resample(L, count)
            tree = cKDTree(P[w["F"]].mean(1)) if "faces" not in w else w["faces"]
            w["faces"] = tree
            for _ in range(3):
                L = cutters.smooth_loop(L, 3)
                k = tree.query(L, k=4)[1]
                L = 0.4 * L + 0.6 * P[w["F"][k]].mean((1, 2))
            L = cutters.flatten(cutters.smooth_loop(L, 2), flatness)
        return {"line": [_r(q, 3) for q in L], "length_mm": round(float(np.linalg.norm(np.diff(L, axis=0), axis=1).sum()), 1)}

    # proposals of where to cut -----------------------------------------------------------------------------------------
    def suggest(self, cid: str, goal: str = "all", most: int = 10, replace: bool = False, wait: bool = False) -> dict[str, Any]:
        self._live_ready(cid)
        job = self._start("suggest", cid, lambda c, say: self._do_suggest(c, say, goal, most, replace))
        return self._wait(job) if wait else {"job": job}

    def _do_suggest(self, cid: str, say, goal: str, most: int, replace: bool) -> dict[str, Any]:
        live = self._live(cid)
        doc = self.get(cid)
        bed = doc["bed"]["size"]
        body, lite = live["solid"].body, live["light"]
        say("buscando por dónde", 0.05)
        found = [] if goal == "fit" else limbs.suggest(body, light_body=lite, progress=lambda f: say("buscando por dónde", 0.05 + 0.5 * f))
        kept = [] if replace else [c for c in doc["cuts"]]
        whole = plates.support_of(*_pf(solid.light(lite, 9000)))
        new: list[dict[str, Any]] = []
        for n, s in enumerate(found):
            say("mirando qué ahorra cada uno", 0.55 + 0.35 * n / max(len(found), 1))
            group = [s] + s["with"]
            if any(np.linalg.norm(np.asarray(c["point"], float) - s["point"]) < 0.8 * np.sqrt(s["area"] / np.pi) for c in kept if c.get("point")):
                continue
            saves = self._saving(lite, group, whole["support"])
            tag = uuid.uuid4().hex[:6] if len(group) > 1 else ""
            for g in group:
                new.append({"id": "", "kind": "plane", "scope": "limb", "point": _r(g["point"]), "normal": _r(g["normal"], 5), "joint": {"kind": "auto"}, "by": "suggest",
                            "group": tag, "why": {"place": g["why"], "neck": round(g["neck"], 2), "share": round(s["share"], 4), "saves_mm3": round(saves, 0), "area_mm2": round(g["area"], 1)}, "on": True})
        base = max(whole["support"], 1.0)
        order = sorted({c["group"] or id(c) for c in new}, key=lambda k: -max(c["why"]["saves_mm3"] for c in new if (c["group"] or id(c)) == k))
        useful = 0
        for k in order:
            mine = [c for c in new if (c["group"] or id(c)) == k]
            good = mine[0]["why"]["saves_mm3"] > max(0.06 * base, 400) and useful + len(mine) <= most
            useful += len(mine) if good else 0
            for c in mine:
                c["on"] = good
        if goal != "supports":                               # and whatever is still too big for the bed
            say("ajustando a la cama", 0.92)
            blades = [limbs._blade(lite, *_frame_region(lite, c)) for c in kept + new if c["on"] and c.get("kind") != "seam" and c.get("scope") != "through"]
            m3 = solid.kernel()
            pieces = m3.Manifold.batch_boolean([lite] + blades, m3.OpType.Subtract).decompose() if blades else [lite]
            for p in pieces:
                for f in plates.planes_to_fit(p, bed):
                    region = section.region_at(section.regions(p, section.Frame.of(f["point"], f["normal"])), (0, 0))
                    middle = section.Frame.of(f["point"], f["normal"]).lift([region.centre])[0] if region is not None else f["point"]
                    new.append({"id": "", "kind": "plane", "scope": "limb" if len(section.regions(p, section.Frame.of(f["point"], f["normal"]))) == 1 else "through",
                                "point": _r(middle), "normal": _r(f["normal"], 5), "joint": {"kind": "auto"}, "by": "fit", "group": "",
                                "why": {"place": "bed", "area_mm2": round(f["area"], 1), "neck": 0, "share": 0, "saves_mm3": 0}, "on": True})
        with self._lock:
            doc = self.get(cid)
            self._step(doc, "suggest")
            if replace:
                doc["cuts"] = []
            for c in new:
                doc["cuts"].append({**c, "id": self._cut_id(doc)})
            self._save(doc)
        return {**self.public(doc), "found": len(new), "chosen": sum(c["on"] for c in new), "support_mm3": round(whole["support"], 1)}

    def _saving(self, lite, group: list[dict[str, Any]], whole: float) -> float:
        """Support the figure would no longer need with that part printed on its own cut."""
        m3 = solid.kernel()
        blades = [limbs._blade(lite, *_frame_region(lite, g)) for g in group]
        parts = sorted(m3.Manifold.batch_boolean([lite] + blades, m3.OpType.Subtract).decompose(), key=lambda p: -p.volume())
        need = 0.0
        for k, p in enumerate(parts):
            small = solid.light(p, 6000)
            P, F = _pf(small)
            asis = plates.support_of(P, F, 60)["support"]
            if k == 0:
                need += asis
                continue
            best = asis
            for sign in (1, -1):
                best = min(best, plates.support_of(P @ plates.turn_down(sign * np.asarray(group[0]["normal"], float)).T, F, 60)["support"])
            need += best
        return max(whole - need, 0.0)

    # changing the plan -----------------------------------------------------------------------------------------------
    @staticmethod
    def _cut_id(doc: dict[str, Any]) -> str:
        used = [int(c["id"][1:]) for c in doc["cuts"] if str(c.get("id", ""))[1:].isdigit()]
        doc["last"] = max(used + [int(doc.get("last", 0))]) + 1
        return f"c{doc['last']}"

    def change(self, cid: str, *, add: Optional[list[dict[str, Any]]] = None, update: Optional[list[dict[str, Any]]] = None, remove: Optional[list[str]] = None,
               bed: Optional[dict[str, Any]] = None, clearance: Optional[float] = None, marks: Optional[bool] = None, wall: Optional[float] = None,
               material: Optional[str] = None, name: Optional[str] = None, rename: Optional[dict[str, str]] = None) -> dict[str, Any]:
        with self._lock:
            doc = self.get(cid)
            self._step(doc, "change")
            for c in add or []:
                doc["cuts"].append({**self._clean(c), "id": self._cut_id(doc), "by": c.get("by") or "person"})
            for c in update or []:
                old = next((k for k in doc["cuts"] if k["id"] == c.get("id")), None)
                if old is None:
                    raise PhidiasError("not_found", f"No hay ningún corte «{c.get('id')}».")
                merged = {**old, **{k: v for k, v in c.items() if k != "joint"}}
                if "joint" in c:
                    merged["joint"] = {k: v for k, v in {**(old.get("joint") or {}), **(c["joint"] or {})}.items() if v is not None}
                old.update(self._clean(merged))
                if old.get("group") and "on" in c:           # places that only come apart together go on and off together
                    for k in doc["cuts"]:
                        if k.get("group") == old["group"]:
                            k["on"] = old["on"]
            if remove:
                gone = set(remove)
                doc["cuts"] = [c for c in doc["cuts"] if c["id"] not in gone]
            if bed is not None:
                size = [float(v) for v in (bed.get("size") or doc["bed"]["size"])]
                if len(size) != 3 or min(size) < 20:
                    raise PhidiasError("invalid", "La cama necesita ancho, fondo y alto en milímetros.")
                doc["bed"] = {"id": str(bed.get("id") or ""), "name": str(bed.get("name") or ""), "size": size}
            for key, value in (("clearance", clearance), ("marks", marks), ("wall", wall), ("material", material)):
                if value is not None:
                    doc[key] = value
            if name:
                doc["name"] = name.strip()[:120]
            for pid, text in (rename or {}).items():
                part = next((p for p in (doc.get("made") or {}).get("parts", []) if p["id"] == pid), None)
                if part is None:
                    raise PhidiasError("not_found", f"No hay ninguna pieza «{pid}».", "Corta antes la figura.")
                doc["names"] = [n for n in doc["names"] if n["at"] != part["at"]] + ([{"at": part["at"], "name": text.strip()[:60]}] if text.strip() else [])
                part["name"] = text.strip()[:60] or part["id"][1:]
            return self.public(self._save(doc))

    @staticmethod
    def _clean(c: dict[str, Any]) -> dict[str, Any]:
        kind = c.get("kind") or ("seam" if c.get("line") else "plane")
        out = {k: v for k, v in c.items() if k in ("id", "by", "group", "why", "name")}
        out.update(kind=kind, on=bool(c.get("on", True)), gap=float(c.get("gap") or 0), joint=c.get("joint") or {"kind": "auto"})
        if out["joint"].get("kind") not in (None, *joints.KINDS):
            raise PhidiasError("invalid", f"No existe la unión «{out['joint'].get('kind')}».", "Hay: " + ", ".join(joints.KINDS))
        if kind == "seam":
            line = [[float(v) for v in q] for q in c.get("line") or []]
            if len(line) < 6:
                raise PhidiasError("invalid", "La línea necesita al menos seis puntos.")
            out.update(line=line, flatness=float(np.clip(c.get("flatness") or 0, 0, 1)), points=c.get("points"), point=_r(np.mean(line, axis=0)))
        else:
            if c.get("point") is None or c.get("normal") is None:
                raise PhidiasError("invalid", "Un corte necesita un punto y hacia dónde mira.")
            n = np.asarray(c["normal"], float)
            if np.linalg.norm(n) < 1e-9:
                raise PhidiasError("invalid", "Hacia dónde mira el corte no puede ser cero.")
            out.update(point=_r(c["point"]), normal=_r(n / np.linalg.norm(n), 5), scope=c.get("scope") if c.get("scope") in ("limb", "through") else "limb")
        return out

    # cutting ----------------------------------------------------------------------------------------------------------
    def make(self, cid: str, wait: bool = False) -> dict[str, Any]:
        self._live_ready(cid)
        job = self._start("make", cid, self._do_make)
        return self._wait(job) if wait else {"job": job}

    def _do_make(self, cid: str, say) -> dict[str, Any]:
        started = time.time()
        live = self._live(cid)
        doc = self.get(cid)
        whole: solid.Solid = live["solid"]
        out = building.build(whole, doc["cuts"], clearance=float(doc["clearance"]), marks=bool(doc["marks"]), wall=float(doc["wall"]), names=doc["names"],
                             progress=lambda what, f: say(what, 0.02 + 0.5 * f))
        bed = [float(v) for v in doc["bed"]["size"]]
        rows, ways = [], []
        for n, p in enumerate(out.parts):
            say("cómo se imprime cada una", 0.55 + 0.25 * n / max(len(out.parts), 1))
            if p.loose:                                      # a pin lies down: its layers run along it
                axis = np.asarray(p.info["axis"], float)
                side = np.cross(axis, [0, 0, 1.0] if abs(axis[2]) < 0.9 else [1.0, 0, 0])
                st = plates.stand(p.small, [side], bed)
            else:
                st = plates.stand(p.small, p.faces, bed)
            ways.append({"body": p.small, "turn": st["turn"]})
            size = np.ptp(np.asarray(p.body.bounding_box(), float).reshape(2, 3), axis=0)
            rows.append({"id": p.id, "name": p.name if not p.loose else "Pasador " + p.name, "loose": p.loose, "cuts": p.cuts, "size_mm": [round(float(v), 1) for v in size],
                         "volume_mm3": p.info["volume_mm3"], "grams": _grams(p.body, doc["material"]), "triangles": int(p.body.num_tri()),
                         "support_mm3": st["support_mm3"], "height_mm": st["height"], "fits": st["fits"], "stands_on": st["on"], "shift": _r(p.shift, 2),
                         "at": _r(p.at, 2) if p.at is not None else None, **({"d": p.info["d"], "length": p.info["length"], "between": p.info["between"]} if p.loose else {})})
        say("repartiendo en camas", 0.82)
        beds = plates.pack(ways, bed)
        folder = self.dir(cid)
        fresh = folder / "parts.new"
        shutil.rmtree(fresh, ignore_errors=True)
        fresh.mkdir()
        say("guardando las piezas", 0.88)
        views, palette = [], [(f"{k + 1}", tuple(c)) for k, c in enumerate(whole.palette)] or [("Material", NEUTRAL)]
        budget = 300_000 / max(sum(np.sqrt(r["triangles"]) for r in rows), 1)
        for p, r in zip(out.parts, rows):
            u = solid.unpack(p.body, whole.own if not p.loose else None)
            np.savez(fresh / f"{p.id}.npz", P=u["P"].astype(np.float32), F=u["F"].astype(np.uint32), C=u["colour"].astype(np.uint16), cut=u["cut"])
            views.append((p.id, solid.light(p.body, int(max(4000, budget * np.sqrt(r["triangles"])))), p))
        (fresh / "view.bin").write_bytes(self._view(views, whole))
        placed = [[{"part": rows[q["index"]]["id"], "turn": [_r(v, 6) for v in q["turn"]], "move": _r(q["move"], 4), "over": bool(q.get("over"))} for q in b] for b in beds]
        for n, b in enumerate(placed, 1):
            items = []
            for q in b:
                with np.load(fresh / f"{q['part']}.npz") as z:
                    row = next(r for r in rows if r["id"] == q["part"])
                    items.append((row["name"], z["P"] @ np.asarray(q["turn"]).T + np.asarray(q["move"]), z["F"], _colours(z["C"], z["cut"], z["F"], len(palette)) if whole.palette else None))
            three_mf.write(fresh / f"bed-{n}.3mf", items, palette)
        self._opened_picture(out.parts, fresh / "parts.png")
        with self._lock:
            old = folder / "parts"
            shutil.rmtree(folder / "parts.old", ignore_errors=True)
            if old.exists():
                old.rename(folder / "parts.old")
            fresh.rename(old)
            shutil.rmtree(folder / "parts.old", ignore_errors=True)
            doc = self.get(cid)
            doc["made"] = {"revision": doc["revision"], "plan": _plan_key(doc), "at": time.time(), "seconds": round(time.time() - started, 1), "parts": rows, "cuts": out.cuts, "notes": out.notes, "beds": placed,
                           "support_mm3": round(sum(r["support_mm3"] for r in rows), 1), "grams": round(sum(r["grams"] for r in rows), 1)}
            self._save(doc)
        return self.public(doc)

    # pictures and views -------------------------------------------------------------------------------------------------
    @staticmethod
    def _view(items: list[tuple[str, Any, Any]], whole: solid.Solid) -> bytes:
        """``uint32 length, JSON, buffers``: points, then the skin and the cut faces of each part as separate indices."""
        head: dict[str, Any] = {"palette": [list(map(int, c)) for c in whole.palette], "parts": []}
        blobs: list[bytes] = []
        for pid, body, p in items:
            u = solid.unpack(body, whole.own if not (p is not None and p.loose) else None)
            skin, cut = u["F"][~u["cut"]], u["F"][u["cut"]]
            colour = np.minimum(u["colour"][~u["cut"]], 255).astype(np.uint8)
            head["parts"].append({"id": pid, "points": len(u["P"]), "skin": len(skin), "cut": len(cut)})
            blobs += [u["P"].astype("<f4").tobytes(), skin.astype("<u4").tobytes(), cut.astype("<u4").tobytes(), colour.tobytes().ljust((len(colour) + 3) // 4 * 4, b"\0")]
        text = json.dumps(head).encode()
        text = text.ljust((len(text) + 3) // 4 * 4, b" ")
        return struct.pack("<I", len(text)) + text + b"".join(blobs)

    @staticmethod
    def _picture(P: np.ndarray, F: np.ndarray, path: Path, **k: Any) -> None:
        try:
            preview.render(P, F, size=640, yaw=k.get("yaw", 25), pitch=k.get("pitch", 14)).save(path)
        except Exception:                                    # a picture is never a reason to lose the work
            log.exception("cut picture")

    def _opened_picture(self, parts: list[building.Part], path: Path) -> None:
        P, F = _gather([(p.mid, p.shift) for p in parts])
        self._picture(P, F, path)

    def look(self, cid: str, what: str = "parts", opened: float = 1.0, bed: int = 1, yaw: float = 25, pitch: float = 14, size: int = 900) -> bytes:
        doc = self.get(cid)
        folder = self.dir(cid)
        if what == "figure" or not doc.get("made"):
            with np.load(folder / "solid.npz") as z:
                P, F = z["P"].astype(float), z["F"].astype(np.int64)
        else:
            items = []
            made = doc["made"]
            if what == "bed":
                if not 1 <= bed <= len(made["beds"]):
                    raise PhidiasError("not_found", f"Hay {len(made['beds'])} camas.")
                for q in made["beds"][bed - 1]:
                    with np.load(folder / "parts" / f"{q['part']}.npz") as z:
                        items.append((z["P"] @ np.asarray(q["turn"]).T + np.asarray(q["move"]), z["F"].astype(np.int64)))
            else:
                for r in made["parts"]:
                    with np.load(folder / "parts" / f"{r['id']}.npz") as z:
                        items.append((z["P"] + float(opened) * np.asarray(r["shift"]), z["F"].astype(np.int64)))
            P, F = _stack(items)
        return preview.png(preview.render(P, F, yaw=yaw, pitch=pitch, size=int(np.clip(size, 200, 1600))))

    # out ----------------------------------------------------------------------------------------------------------------
    def part_file(self, cid: str, pid: str, fmt: str = "stl") -> Path:
        """One part as STL or 3MF, lying the way it prints best."""
        doc = self._made(cid)
        row = next((r for r in doc["made"]["parts"] if r["id"] == pid), None)
        if row is None:
            raise PhidiasError("not_found", f"No hay ninguna pieza «{pid}».")
        folder = self.dir(cid) / "parts"
        path = folder / f"{pid}.{fmt}"
        if not path.is_file():
            turn = next((np.asarray(q["turn"]) for b in doc["made"]["beds"] for q in b if q["part"] == pid), np.eye(3))
            with np.load(folder / f"{pid}.npz") as z:
                P = z["P"] @ turn.T
                P = P - np.r_[0.5 * (P[:, :2].min(0) + P[:, :2].max(0)), P[:, 2].min()]
                palette = [(str(k + 1), tuple(c)) for k, c in enumerate(doc.get("palette") or [])]
                if fmt == "3mf":
                    three_mf.write(path, [(row["name"], P, z["F"], _colours(z["C"], z["cut"], z["F"], len(palette)) if palette else None)], palette or [("Material", NEUTRAL)])
                else:
                    export.write_stl(path, P, z["F"].astype(np.int64), row["name"])
        return path

    def export(self, cid: str, folder: str = "", formats: Optional[list[str]] = None, language: str = "es") -> dict[str, Any]:
        """Everything a printer needs in one folder: a 3MF per bed, an STL per part and a sheet that says what goes where."""
        doc = self._made(cid)
        base = Path(folder).expanduser() if folder else self._default_folder(doc)
        base.mkdir(parents=True, exist_ok=True)
        formats = formats or ["3mf", "stl", "sheet"]
        files: list[str] = []

        def put(source: Path, name: str) -> None:
            shutil.copyfile(source, base / name)
            files.append(str(base / name))

        title = _file_name(doc["name"])
        bed_word, sheet_word = ("bed", "assembly") if language == "en" else ("cama", "montaje")
        if "3mf" in formats:
            for n in range(1, len(doc["made"]["beds"]) + 1):
                put(self.dir(cid) / "parts" / f"bed-{n}.3mf", f"{title} {bed_word} {n}.3mf")
        if "stl" in formats:
            for r in doc["made"]["parts"]:
                put(self.part_file(cid, r["id"]), f"{title} {_file_name(part_name(r, language))}{'' if not r['loose'] else ' ' + r['id']}.stl")
        if "sheet" in formats:
            page = base / f"{title} {sheet_word}.html"
            page.write_text(self.sheet(cid, language), encoding="utf-8")
            files.append(str(page))
        return {"folder": str(base), "files": files, "beds": len(doc["made"]["beds"]), "parts": sum(not r["loose"] for r in doc["made"]["parts"])}

    def pack(self, cid: str, language: str = "es") -> Path:
        """Everything in one ZIP. It is kept until the figure is cut again or something changes its name."""
        import tempfile
        import zipfile
        doc = self._made(cid)
        key = json.dumps([doc["name"], [p["name"] for p in doc["made"]["parts"]], language])
        path = self.dir(cid) / "parts" / f"all-{uuid.uuid5(uuid.NAMESPACE_URL, key).hex[:10]}.zip"
        if not path.is_file():
            with tempfile.TemporaryDirectory(prefix="cut-", dir=self.root) as temp:
                out = self.export(cid, temp, language=language)
                fresh = path.with_suffix(".new")
                with zipfile.ZipFile(fresh, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
                    for f in out["files"]:
                        z.write(f, Path(f).name)
                fresh.replace(path)
        return path

    def _default_folder(self, doc: dict[str, Any]) -> Path:
        src = doc["source"].get("path")
        here = Path(src).parent if src and Path(src).parent.is_dir() and not str(src).startswith(str(self.root)) else self.root.parent / "exports"
        return here / f"{_file_name(doc['name'])} en piezas"

    def sheet(self, cid: str, language: str = "es") -> str:
        from .sheet import sheet
        doc = self._made(cid)
        beds = [self.look(cid, "bed", bed=n + 1, yaw=0, pitch=62, size=620) for n in range(len(doc["made"]["beds"]))]
        return sheet(doc, self.look(cid, "parts", 1.0, size=1100), beds, "en" if language == "en" else "es")

    def _made(self, cid: str) -> dict[str, Any]:
        doc = self.get(cid)
        if not doc.get("made"):
            raise PhidiasError("invalid", "La figura no está cortada todavía.", "Llama antes a cut_make.")
        return doc

    def delete(self, cid: str) -> dict[str, Any]:
        doc = self.get(cid)
        with self._lock:
            self._cache.pop(cid, None)
            shutil.rmtree(self.dir(cid))
        return {"deleted": cid, "name": doc["name"]}

    # jobs ----------------------------------------------------------------------------------------------------------------
    def _live_ready(self, cid: str) -> None:
        solid.kernel()
        doc = self.get(cid)
        if doc.get("state") == "failed":
            raise PhidiasError("invalid", doc.get("error") or "La figura no se pudo abrir.")

    def busy(self) -> bool:
        with self._lock:
            return any(j["state"] in ("queued", "running") for j in self.jobs.values())

    def job(self, jid: str) -> dict[str, Any]:
        with self._lock:
            j = self.jobs.get(jid)
            if j is None:
                raise PhidiasError("not_found", "No hay ningún trabajo con ese id.")
            return {k: v for k, v in j.items() if k not in ("done", "stop")}

    def stop(self, jid: str) -> dict[str, Any]:
        """Ask a job to stop; it does at its next step, and what there was before stays."""
        self.job(jid)
        with self._lock:
            j = self.jobs[jid]
            if j["state"] in ("queued", "running"):
                j["stop"] = True
        return self.job(jid)

    def _wait(self, job: dict[str, Any]) -> dict[str, Any]:
        self.jobs[job["id"]]["done"].wait()
        j = self.job(job["id"])
        if j["state"] == "error":
            raise PhidiasError(j.get("code") or "failed", j["error"])
        return j["result"]

    def _start(self, kind: str, cid: str, run: Callable[[str, Callable], dict[str, Any]]) -> dict[str, Any]:
        jid = uuid.uuid4().hex[:10]
        job = {"id": jid, "kind": kind, "cut_id": cid, "state": "queued", "stage": "en cola", "progress": 0.0, "done": threading.Event(), "at": time.time()}

        def say(stage: str, progress: float) -> None:
            if job.get("stop"):
                raise PhidiasError("stopped", "Parado.")
            job.update(stage=stage, progress=round(float(progress), 3))

        def work() -> None:
            job.update(state="running", stage="empezando")
            try:
                say("empezando", 0.0)
                job.update(result=run(cid, say), state="done", stage="hecho", progress=1.0)
            except PhidiasError as exc:
                job.update(state="error", error=str(exc), code=getattr(exc, "code", "failed"))
            except Exception as exc:
                log.exception("cut job %s", kind)
                job.update(state="error", error=str(exc) or type(exc).__name__, code="failed")
            finally:
                job["done"].set()

        with self._lock:
            self.jobs[jid] = job
            while len(self.jobs) > 60:
                self.jobs.popitem(last=False)
        self._pool.submit(work)
        return self.job(jid)

    # what everybody sees ----------------------------------------------------------------------------------------------------
    @staticmethod
    def public(doc: dict[str, Any], brief: bool = False) -> dict[str, Any]:
        made = doc.get("made")
        out = {k: v for k, v in doc.items() if k not in ("ask", "last", "top", "before")}
        out["up"] = (doc.get("ask") or {}).get("up", "z")
        out["can"] = {"undo": int(doc.get("revision", 0)) > 0, "redo": int(doc.get("revision", 0)) < int(doc.get("top", 0))}
        out["uri"] = f"hoard://phidias/cut/{doc['id']}"
        out["fresh"] = bool(made) and made.get("plan") == _plan_key(doc)
        if brief:
            return {"id": doc["id"], "uri": out["uri"], "name": doc["name"], "state": doc.get("state"), "size_mm": doc.get("size_mm"), "cuts": sum(c.get("on", True) for c in doc["cuts"]),
                    "parts": sum(not r["loose"] for r in made["parts"]) if made else 0, "beds": len(made["beds"]) if made else 0, "updated": doc.get("updated"), "fresh": out["fresh"]}
        return out


def part_name(row: dict[str, Any], language: str = "es") -> str:
    """A loose pin is called by what it is in the language of whoever reads."""
    return row["name"].replace("Pasador ", "Dowel ", 1) if language == "en" and row.get("loose") else row["name"]


def _r(v: Any, n: int = 4) -> list[float]:
    return [round(float(x), n) for x in np.asarray(v, float)]


def _pf(body) -> tuple[np.ndarray, np.ndarray]:
    u = solid.unpack(body)
    return u["P"], u["F"]


def _frame_region(body, c: dict[str, Any]):
    frame = section.Frame.of(c["point"], c["normal"])
    region = section.region_at(section.regions(body, frame), (0, 0))
    if region is None:
        raise ValueError("El plano no toca la figura.")
    return frame, region


def _plan_key(doc: dict[str, Any]) -> str:
    import hashlib
    keep = {"cuts": [{k: c.get(k) for k in ("kind", "scope", "point", "normal", "line", "flatness", "gap", "joint")} for c in doc["cuts"] if c.get("on", True)],
            "bed": doc["bed"]["size"], **{k: doc.get(k) for k in ("clearance", "marks", "wall", "material")}}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:16]


def _grams(body, material: str) -> float:
    v, s = body.volume(), body.surface_area()
    skin = min(v, 0.9 * s)                                   # two walls; the rest at 15 %
    return round(DENSITY.get(material, 1.24) * 1e-3 * (skin + 0.15 * (v - skin)), 1)


def _colours(colour: np.ndarray, cut: np.ndarray, F: np.ndarray, count: int) -> np.ndarray:
    """A cut face takes the most common colour of the part, so it asks for no extra change of filament."""
    out = np.minimum(colour.astype(np.int64), max(count - 1, 0))
    skin = out[~cut] if len(cut) == len(out) else out
    if len(skin) and len(cut) == len(out):
        out[cut] = int(np.bincount(skin).argmax())
    return out


def _stack(items: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    Ps, Fs, n = [], [], 0
    for P, F in items:
        Ps.append(P)
        Fs.append(F + n)
        n += len(P)
    return np.vstack(Ps), np.vstack(Fs)


def _gather(items: list[tuple[Any, np.ndarray]], triangles: int = 60_000) -> tuple[np.ndarray, np.ndarray]:
    return _stack([(lambda u: (u["P"] + shift, u["F"]))(solid.unpack(solid.light(b, triangles))) for b, shift in items])


def _file_name(text: str) -> str:
    keep = "".join(c if c not in '<>:"/\\|?*' and ord(c) >= 32 else " " for c in str(text))
    return " ".join(keep.split()).strip(". ")[:80] or "pieza"
