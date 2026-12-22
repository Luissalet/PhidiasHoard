"""Scans on disk and what can be done with them. A scan keeps the file as it came, the steps chosen for it, and one
number for its scale; its revision changes when the piece that comes out changes, and only then."""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import numpy as np

from ..engine import preview
from ..errors import PhidiasError
from ..hoard_link.atomic import read_json, write_json_atomic
from . import files, geom, out, pipeline

log = logging.getLogger("phidias.scan")
Say = Callable[[str, float], None]
_quiet: Say = lambda stage, share: None


class _Newer(Exception):
    """The settings changed while they were being applied."""


def _two(es: str, en: str) -> str:
    return f"{es} / {en}"


class Scans:
    def __init__(self, root: Path, background: bool = True):
        self.root = Path(root)
        self._lock = threading.RLock()
        self._working: dict[str, threading.Lock] = {}
        self._last: dict[str, tuple[str, list[pipeline.Stage]]] = {}
        self._rows: dict[str, tuple[int, dict[str, Any]]] = {}
        self.background = background
        self.progress: dict[str, dict[str, Any]] = {}
        self._line: list[str] = []
        self._wake = threading.Condition()
        self._thread: threading.Thread | None = None

    # ----------------------------------------------------------------------------------------------- the worker
    def request(self, sid: str) -> dict[str, Any]:
        """Ask for the piece to be brought up to date. Asking again while it is being worked out starts it over with the
        new settings; what did not change is taken from disk."""
        scan = self.get(sid)
        if not self.background:
            return self.work(sid)
        with self._wake:
            if sid in self._line:
                self._line.remove(sid)
            self._line.append(sid)
            self.progress[sid] = {"stage": "waiting", "share": 0.0, **({"again": True} if sid in self.progress else {})}
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="phidias-scans", daemon=True)
                self._thread.start()
            self._wake.notify()
        return self.public(scan)

    def _loop(self) -> None:
        while True:
            with self._wake:
                while not self._line:
                    if not self._wake.wait(timeout=60):
                        self._thread = None
                        return
                sid = self._line.pop(0)
                self.progress[sid] = {"stage": "read", "share": 0.0}

            def say(stage: str, share: float) -> None:
                if sid in self._line:
                    raise _Newer()
                self.progress[sid] = {"stage": stage, "share": round(float(share), 3)}

            try:
                self.work(sid, say)
            except _Newer:
                continue
            except PhidiasError as exc:
                log.info("scan %s: %s", sid, exc)
            except Exception as exc:                         # the scan says so; the worker goes on with the next
                log.exception("scan %s", sid)
                self._fail(sid, f"{type(exc).__name__}: {exc}")
            with self._wake:
                if sid not in self._line:
                    self.progress.pop(sid, None)

    def _fail(self, sid: str, text: str) -> None:
        try:
            scan = self.get(sid)
            scan.update(state="failed", error=text)
            self._save(scan)
        except PhidiasError:
            pass

    def busy(self) -> bool:
        return bool(self.progress)

    def wait(self, sid: str, seconds: float = 600) -> dict[str, Any]:
        """The scan once nothing is left to do on it."""
        end = time.time() + seconds
        while sid in self.progress and time.time() < end:
            time.sleep(0.1)
        return self.public(self.get(sid))

    # -------------------------------------------------------------------------------------------------- records
    def dir(self, sid: str) -> Path:
        if not sid or not str(sid).isalnum():
            raise PhidiasError("not_found", _two("No hay ningún escaneo con ese id.", "There is no scan with that id."))
        return self.root / sid

    def get(self, sid: str) -> dict[str, Any]:
        file = self.dir(sid) / "scan.json"
        try:
            when = file.stat().st_mtime_ns
        except OSError:
            raise PhidiasError("not_found", _two("No hay ningún escaneo con ese id.", "There is no scan with that id.")) from None
        kept = self._rows.get(sid)
        if kept is None or kept[0] != when:
            data = read_json(file, default=None)
            if not isinstance(data, dict):
                raise PhidiasError("not_found", _two("No se puede leer ese escaneo.", "That scan cannot be read."))
            kept = self._rows[sid] = (when, data)
        return json.loads(json.dumps(kept[1]))

    def _save(self, scan: dict[str, Any]) -> dict[str, Any]:
        scan["updated"] = time.time()
        write_json_atomic(self.dir(scan["id"]) / "scan.json", scan)
        return scan

    def list(self) -> list[dict[str, Any]]:
        rows = []
        for d in self.root.iterdir() if self.root.is_dir() else []:
            if (d / "scan.json").is_file():
                try:
                    rows.append(self.get(d.name))
                except PhidiasError:
                    continue
        return sorted(rows, key=lambda s: -s["updated"])

    def delete(self, sid: str) -> dict[str, Any]:
        self.get(sid)
        with self._hold(sid):
            shutil.rmtree(self.dir(sid), ignore_errors=True)
            self._last.pop(sid, None)
            self._rows.pop(sid, None)
        return {"deleted": sid}

    def _hold(self, sid: str) -> threading.Lock:
        with self._lock:
            return self._working.setdefault(sid, threading.Lock())

    # --------------------------------------------------------------------------------------------------- arrival
    def create(self, source: str, name: str = "", unit: str = "", up: str = "", origin: dict[str, Any] | None = None) -> dict[str, Any]:
        """Register a file as a scan. Reading it is left to :meth:`work`."""
        path = Path(source).expanduser()
        if not path.is_file():
            raise PhidiasError("not_found", _two(f"No existe el archivo {path}.", f"The file {path} does not exist."))
        if path.suffix.lower() not in files.READS:
            raise PhidiasError("invalid", _two(f"No sé leer {path.suffix or 'ese archivo'}.", f"{path.suffix or 'That file'} cannot be read."),
                               "PLY, OBJ, GLB, STL, 3MF, XYZ")
        if unit and unit not in files.UNITS or up and up not in files.UPS:
            raise PhidiasError("invalid", _two("Unidad o eje desconocido.", "Unknown unit or axis."), "mm, cm, m, in · +X -X +Y -Y +Z -Z")
        sid = uuid.uuid4().hex[:10]
        folder = self.dir(sid)
        (folder / "source").mkdir(parents=True)
        try:
            kept = self._copy(path, folder / "source")
        except (OSError, ValueError) as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise PhidiasError("invalid", str(exc)) from exc
        scan = {"id": sid, "name": (name or path.stem).replace("_", " ").strip()[:120] or "Escaneo", "created": time.time(), "updated": time.time(),
                "file": kept, "came_as": path.name, "unit": unit, "up": up, "origin": origin or None,
                "scale": {"factor": 1.0, "how": "file"}, "steps": pipeline.defaults(), "state": "new", "result": None}
        return self._save(scan)

    @staticmethod
    def _copy(path: Path, folder: Path) -> str:
        """The file, with the pictures and materials it names beside it; packages are opened."""
        from ..engine import meshio
        if path.suffix.lower() == ".zip":
            meshio.extract_zip(path, folder)
            inside = [f for f in folder.rglob("*") if f.suffix.lower() in files.READS and f.suffix.lower() != ".zip" and not f.name.startswith(".")]
            if not inside:
                raise ValueError(_two("Ese ZIP no trae ningún escaneo.", "That ZIP holds no scan."))
            rank = {".glb": 0, ".gltf": 1, ".obj": 2, ".ply": 3}
            best = min(inside, key=lambda f: (rank.get(f.suffix.lower(), 9), -f.stat().st_size))
            return best.relative_to(folder).as_posix()
        shutil.copyfile(path, folder / path.name)
        if path.suffix.lower() == ".obj":
            for mtl in {*path.parent.glob(path.stem + "*.mtl"), *([m for m in path.parent.glob("*.mtl")] if len(list(path.parent.glob("*.mtl"))) == 1 else [])}:
                shutil.copyfile(mtl, folder / mtl.name)
                for info in meshio._read_mtl(mtl).values():
                    picture = meshio._find_file(path.parent, info["albedo"]) if info.get("albedo") else None
                    if picture:
                        shutil.copyfile(picture, folder / picture.name)
        elif path.suffix.lower() == ".gltf":
            for side in path.parent.iterdir():
                if side.suffix.lower() in (".bin", *meshio.IMAGE_EXTS) and side.is_file():
                    shutil.copyfile(side, folder / side.name)
        return path.name

    # ------------------------------------------------------------------------------------------------------ work
    def chain(self, sid: str) -> pipeline.Chain:
        return pipeline.Chain(self.dir(sid) / "steps")

    def _seed(self, scan: dict[str, Any]) -> str:
        return "scan-" + hashlib.sha1(json.dumps([pipeline.VERSION, scan["file"], scan["unit"], scan["up"]]).encode()).hexdigest()[:16]

    def _read(self, scan: dict[str, Any], say: Say) -> pipeline.Stage:
        chain, seed = self.chain(scan["id"]), self._seed(scan)
        stage = chain.load(seed)
        if stage is not None:
            return stage
        say("read", 0.02)
        folder = self.dir(scan["id"])
        try:
            raw = files.read(folder / "source" / scan["file"])
        except PhidiasError:
            raise
        except Exception as exc:
            raise PhidiasError("invalid", _two(f"No se puede leer el escaneo: {exc}", f"The scan cannot be read: {exc}")) from exc
        unit, up = files.guess(raw)
        unit, up = scan["unit"] or unit, scan["up"] or up
        R = files.basis(up) * files.UNITS[unit]
        P = raw.P @ R.T
        shift = -np.array([*(0.5 * (P.min(0) + P.max(0)))[:2], P[:, 2].min()])
        move = np.eye(4)
        move[:3, :3], move[:3, 3] = R, shift
        P = P + shift
        F = raw.F
        report: dict[str, Any] = {}
        cloud = files.colour_points(raw, P, F)
        if F is None:
            if len(P) < 100:
                raise PhidiasError("invalid", _two(f"La nube solo tiene {len(P)} puntos: no hay superficie que sacar.", f"The cloud has only {len(P)} points: there is no surface to find."))
            say("surface", 0.1)
            N = None if raw.N is None else geom.unit(raw.N @ files.basis(up).T)
            P, F, report = pipeline.from_cloud(P, N, lambda x: say("surface", 0.1 + 0.4 * x))
        stage = pipeline.first_stage(P, F, np.eye(4))
        stage.report.update(report, cloud=raw.F is None, unit=unit, up=up, unit_said=bool(raw.unit), colours=cloud[0] is not None, size=np.ptp(stage.P, axis=0).tolist())
        stage.ctx["file"] = move
        if cloud[0] is not None:
            np.savez(folder / "colour.npz", P=cloud[0].astype(np.float32), C=cloud[1])
        chain.save(seed, stage)
        return stage

    def stages(self, sid: str, say: Say = _quiet) -> tuple[dict[str, Any], list[pipeline.Stage]]:
        """Everything from the scan to the piece, working out what is missing."""
        with self._hold(sid):
            scan = self.get(sid)
            first = self._read(scan, say)
            settings = pipeline.settle(scan["steps"])
            plan = self.chain(sid).plan(self._seed(scan), settings, scan["scale"]["factor"])
            last = plan[-1][2] if plan else self._seed(scan)
            kept = self._last.get(sid)
            if kept and kept[0] == last:
                return scan, kept[1]
            stages = [first, *self.chain(sid).run(first, plan, say)]
            self._last = {sid: (last, stages)}               # one scan at a time in memory
            return scan, stages

    def work(self, sid: str, say: Say = _quiet) -> dict[str, Any]:
        """Bring the piece up to date and write what is shown of it."""
        try:
            scan, stages = self.stages(sid, say)
        except PhidiasError as exc:
            with self._hold(sid):
                scan = self.get(sid)
                scan.update(state="failed", error=str(exc))
                self._save(scan)
            raise
        k = scan["scale"]["factor"]
        end = stages[-1]
        P = end.P * k
        colours = self._colours(sid, end)
        folder = self.dir(sid)
        revision = self._revision(end, k, colours)
        say("save", 0.97)
        with self._hold(sid):
            fresh = self.get(sid)
            if fresh["steps"] != scan["steps"] or fresh["scale"] != scan["scale"]:
                return self.public(fresh)                   # changed while working: the next job brings it up to date
            state = geom.check(P, end.F)
            result = {"revision": revision, "size_mm": np.ptp(P, axis=0).round(3).tolist(), "volume_cm3": round(abs(state["volume"]) / 1000, 3),
                      "area_cm2": round(float(geom.face_areas(P, end.F).sum()) / 100, 2), "triangles": int(len(end.F)), "closed": state["closed"],
                      "open_edges": state["open_edges"], "pieces": state["pieces"], "coloured": colours is not None, "at": time.time()}
            old = fresh.get("result") or {}
            if old.get("revision") != revision:
                shutil.rmtree(folder / "files", ignore_errors=True)
                (folder / "files").mkdir(exist_ok=True)
                np.savez(folder / "files" / "piece.npz", P=P.astype(np.float32), F=end.F.astype(np.int32), **({"C": colours} if colours is not None else {}))
                preview.render(P, end.F, size=640).save(folder / "files" / "piece.png")
                (folder / "files" / "piece.bin").write_bytes(out.viewer(P, end.F, colours))
                if colours is not None:                      # few triangles hold the shape but smear its colours: they go on the full mesh
                    full = stages[-2] if end.key == "lighten" and len(stages) > 1 else end
                    dense = colours if full is end else self._colours(sid, full)
                    np.savez(folder / "files" / "coloured.npz", P=(full.P * k).astype(np.float32), F=full.F.astype(np.int32), C=dense)
                    (folder / "files" / "colour.bin").write_bytes(out.viewer(full.P * k, full.F, dense))
            else:
                result["at"] = old.get("at", result["at"])
            fresh.update(state="ready", result=result, error="", reports=self._reports(stages, k), built=self._wanted(fresh))
            fresh["read"] = {x: stages[0].report.get(x) for x in ("unit", "up", "unit_said", "colours", "cloud", "points_read", "stray")}
            self._save(fresh)
        return self.public(fresh)

    @staticmethod
    def _revision(stage: pipeline.Stage, k: float, colours) -> str:
        h = hashlib.sha1(np.round(stage.P * k, 4).astype("<f4").tobytes())
        h.update(stage.F.astype("<i4").tobytes())
        if colours is not None:
            h.update(colours.tobytes())
        return "s-" + h.hexdigest()[:16]

    def _colours(self, sid: str, stage: pipeline.Stage):
        file = self.dir(sid) / "colour.npz"
        if not file.is_file():
            return None
        with np.load(file) as z:
            return pipeline.paint(stage.P, stage.F, stage.ctx, z["P"].astype(np.float64), z["C"])

    @staticmethod
    def _reports(stages, k) -> list[dict[str, Any]]:
        def real(v, key=""):
            if isinstance(v, dict):
                return {x: real(y, "_mm" if x == "drift" or key == "drift" else x) if x != "check" else y for x, y in v.items()}
            if isinstance(v, list):
                return [real(x, key) for x in v]
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                power = 2 if key.endswith("_mm2") or key == "area" else 1 if key.endswith("_mm") or key in ("noise", "radius", "rise", "at", "gap", "size", "offset") else 0
                return round(v * k ** power, 4) if isinstance(v, float) else v
            return v
        return [{"key": s.key, **real({x: y for x, y in s.report.items()})} for s in stages]

    # ---------------------------------------------------------------------------------------------------- reading
    def public(self, scan: dict[str, Any]) -> dict[str, Any]:
        return {**scan, "uri": f"hoard://phidias/scan/{scan['id']}", "up_to_date": self._fresh(scan), "working": self.progress.get(scan["id"])}

    def _fresh(self, scan) -> bool:
        return scan["state"] == "ready" and bool(scan.get("result")) and scan.get("built") == self._wanted(scan)

    @staticmethod
    def _wanted(scan) -> str:
        return hashlib.sha1(json.dumps([scan["steps"], scan["scale"]["factor"], scan["unit"], scan["up"]], sort_keys=True).encode()).hexdigest()[:16]

    def mesh(self, sid: str, step: str = "") -> bytes:
        """The mesh after a step for the viewer, in real millimetres, with how far each point is from the scan."""
        if step in ("", "piece", "colour"):
            file = self.dir(sid) / "files" / f"{step or 'piece'}.bin"
            if file.is_file():
                return file.read_bytes()
        scan, stages = self.stages(sid)
        stage = next((s for s in stages if s.key == step), None) if step not in ("", "piece", "colour") else stages[-1]
        if stage is None:
            raise PhidiasError("not_found", _two("Ese paso está apagado.", "That step is off."))
        k = scan["scale"]["factor"]
        return out.viewer(stage.P * k, stage.F, self._colours(sid, stage))

    def compare(self, sid: str, step: str) -> bytes:
        """The mesh a step gives, each point with its distance to the mesh the step was given."""
        scan, stages = self.stages(sid)
        at = next((i for i, s in enumerate(stages) if s.key == step), None)
        if not at:
            raise PhidiasError("not_found", _two("Ese paso está apagado.", "That step is off."))
        now, before, k = stages[at], stages[at - 1], scan["scale"]["factor"]
        T = now.ctx["move"] @ np.linalg.inv(before.ctx["move"])
        B = before.P @ T[:3, :3].T + T[:3, 3]
        d, near, face = geom.Closest(B, before.F, most=400_000).query(now.P)
        side = np.sign(((now.P - near) * geom.face_normals(B, before.F)[face]).sum(1))
        return out.viewer(now.P * k, now.F, None, d * np.where(side == 0, 1, side) * k)

    def before(self, sid: str, step: str) -> bytes:
        """What a step was given, stood where its result stands; for the piece, the scan as it was read."""
        scan, stages = self.stages(sid)
        at = len(stages) - 1 if step == "piece" else next((i for i, s in enumerate(stages) if s.key == step), None)
        if not at:
            raise PhidiasError("not_found", _two("Ese paso está apagado.", "That step is off."))
        now, was, k = stages[at], stages[0 if step == "piece" else at - 1], scan["scale"]["factor"]
        T = now.ctx["move"] @ np.linalg.inv(was.ctx["move"])
        P, F = was.P @ T[:3, :3].T + T[:3, 3], was.F
        if step == "piece":                                  # a table much larger than the object would only push it away
            low, high = now.P.min(0), now.P.max(0)
            pad = 0.18 * (high - low).max()
            F = F[((P[F] > low - pad) & (P[F] < high + pad)).all((1, 2))]
            P, F, _ = geom.compact(P, F)
        return out.viewer(P * k, F, self._colours(sid, pipeline.Stage(was.key, P, F, now.ctx)))

    def piece(self, sid: str, coloured: bool = False):
        """The finished mesh in millimetres: points, faces, colours. ``coloured`` is the one that holds the colours best."""
        if not self._ready(self.get(sid)):
            self.work(sid)
        file = self.dir(sid) / "files" / "coloured.npz"
        with np.load(file if coloured and file.is_file() else file.with_name("piece.npz")) as z:
            return z["P"].astype(np.float64), z["F"].astype(np.int64), z["C"] if "C" in z.files else None

    def _ready(self, scan) -> bool:
        return self._fresh(scan) and (self.dir(scan["id"]) / "files" / "piece.npz").is_file()

    def export(self, sid: str, kind: str = "3mf") -> Path:
        if kind not in out.FORMATS:
            raise PhidiasError("invalid", _two(f"No sé escribir {kind}.", f"{kind} cannot be written."), ", ".join(out.FORMATS))
        P, F, C = self.piece(sid, coloured=kind in ("glb", "ply"))
        scan = self.get(sid)
        file = self.dir(sid) / "files" / f"piece.{kind}"
        if not file.is_file():
            out.write(file, kind, P, F, C, scan["name"], self.passport(scan))
        return file

    def passport(self, scan: dict[str, Any]) -> dict[str, Any]:
        """What travels with the piece: where it came from, how it was measured, how it stands."""
        return {"uri": f"hoard://phidias/scan/{scan['id']}", "revision": (scan.get("result") or {}).get("revision"), "unit": "mm", "up": "+Z",
                "size_mm": (scan.get("result") or {}).get("size_mm"), "scale": scan["scale"], "source": scan["came_as"], "origin": scan.get("origin")}

    # --------------------------------------------------------------------------------------------------- changing
    def change(self, sid: str, *, name: str | None = None, steps: dict[str, Any] | None = None, unit: str | None = None, up: str | None = None) -> dict[str, Any]:
        with self._lock:
            scan = self.get(sid)
            if name is not None and name.strip():
                scan["name"] = name.strip()[:120]
            if unit is not None and unit != scan["unit"]:
                if unit and unit not in files.UNITS:
                    raise PhidiasError("invalid", _two("Unidad desconocida.", "Unknown unit."), "mm, cm, m, in")
                scan["unit"] = unit
                if scan["scale"]["how"] != "file":          # a measured scale answers for the size, whatever the unit was
                    scan["scale"] = {"factor": 1.0, "how": "file"}
            if up is not None:
                if up and up not in files.UPS:
                    raise PhidiasError("invalid", _two("Eje desconocido.", "Unknown axis."), " ".join(files.UPS))
                scan["up"] = up
            if steps:
                merged = {k: dict(v) for k, v in scan["steps"].items()}
                for key, values in steps.items():
                    if key not in pipeline.BY_KEY or not isinstance(values, dict):
                        raise PhidiasError("invalid", _two(f"No existe el paso {key}.", f"There is no step {key}."), ", ".join(pipeline.BY_KEY))
                    merged.setdefault(key, {}).update(values)
                try:
                    scan["steps"] = pipeline.settle(merged)
                except (ValueError, TypeError) as exc:
                    raise PhidiasError("invalid", str(exc)) from exc
            return self.public(self._save(scan))

    def measure(self, sid: str, real_mm: float, points: list[list[float]] | None = None, measured_mm: float | None = None, how: str = "measure") -> dict[str, Any]:
        """Fix the scale: two points of the piece as shown now and the distance between them on the real object. The
        lengths already set in the steps keep their place on the object."""
        with self._lock:
            scan = self.get(sid)
            if points:
                a, b = np.asarray(points, float).reshape(-1, 3)[:2]
                measured_mm = float(np.linalg.norm(a - b))
            if not measured_mm or measured_mm <= 0 or not real_mm or real_mm <= 0:
                raise PhidiasError("invalid", _two("Marca dos puntos separados y escribe la distancia real.", "Mark two separate points and write the real distance."))
            ratio = float(real_mm) / float(measured_mm)
            if not 1e-4 < ratio * scan["scale"]["factor"] < 1e4:
                raise PhidiasError("invalid", _two("Esa medida no cuadra con el escaneo.", "That measure does not fit the scan."))
            return self.public(self._save(self._rescale(scan, ratio, {"how": how, "real_mm": float(real_mm), "measured_mm": round(float(measured_mm), 4)})))

    def rescale(self, sid: str, factor: float) -> dict[str, Any]:
        with self._lock:
            scan = self.get(sid)
            return self.public(self._save(self._rescale(scan, float(factor) / scan["scale"]["factor"], {"how": "typed" if factor != 1 else "file"})))

    @staticmethod
    def _rescale(scan, ratio: float, note: dict[str, Any]) -> dict[str, Any]:
        for step in pipeline.STEPS:                          # a length on the object is still the same place on it
            values = scan["steps"].get(step.key, {})
            for c in step.controls:
                v = values.get(c.key)
                if v is None:
                    continue
                if c.kind == "mm" and v:
                    values[c.key] = v * ratio
                elif c.kind == "plane":
                    values[c.key] = (np.asarray(v, float) * ratio).tolist()
                elif c.kind == "picks":
                    values[c.key] = [{**p, "at": (np.asarray(p["at"], float) * ratio).tolist()} for p in v]
        scan["scale"] = {"factor": scan["scale"]["factor"] * ratio, **note}
        return scan
