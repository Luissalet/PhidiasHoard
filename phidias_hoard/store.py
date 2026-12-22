"""Projects on disk: ``<data>/projects/<id>/project.json`` plus the files each one makes (extracted source, results,
pictures). A project points at its source model where it is; only zips are unpacked into the project."""

from __future__ import annotations

import contextlib
import contextvars
import copy
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .errors import PhidiasError
from .hoard_link.atomic import read_json, write_json_atomic


#: Projects changed inside :meth:`Store.apart`, by id: they are read back from here and never reach the disk.
_APART: contextvars.ContextVar[dict[str, dict[str, Any]] | None] = contextvars.ContextVar("phidias_apart", default=None)


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def new_id(self) -> str:
        return uuid.uuid4().hex[:10]

    def dir(self, pid: str) -> Path:
        if not pid or not pid.isalnum():
            raise PhidiasError("not_found", "No hay ningún proyecto con ese id.")
        return self.root / pid

    @contextlib.contextmanager
    def apart(self):
        """Whatever is saved inside stays inside: how a proposal is rehearsed and how a change is seen before it is kept."""
        kept: dict[str, dict[str, Any]] = {}
        token = _APART.set(kept)
        try:
            yield kept
        finally:
            _APART.reset(token)

    @staticmethod
    def is_apart() -> bool:
        return _APART.get() is not None

    def get(self, pid: str) -> dict[str, Any]:
        apart = _APART.get()
        if apart is not None and pid in apart:
            return copy.deepcopy(apart[pid])
        data = read_json(self.dir(pid) / "project.json", default=None)
        if not isinstance(data, dict):
            raise PhidiasError("not_found", "No hay ningún proyecto con ese id.", "Usa project_list para ver los que hay.")
        return data

    def save(self, project: dict[str, Any]) -> dict[str, Any]:
        apart = _APART.get()
        if apart is not None:
            apart[project["id"]] = copy.deepcopy(project)
            return project
        with self._lock:
            project["updated"] = time.time()
            d = self.dir(project["id"])
            d.mkdir(parents=True, exist_ok=True)
            write_json_atomic(d / "project.json", project)
        return project

    def update(self, pid: str, **changes: Any) -> dict[str, Any]:
        with self._lock:
            project = self.get(pid)
            project.update(changes)
            return self.save(project)

    def list(self) -> list[dict[str, Any]]:
        out = []
        for d in self.root.iterdir() if self.root.is_dir() else []:
            data = read_json(d / "project.json", default=None)
            if isinstance(data, dict) and data.get("id"):
                out.append(data)
        return sorted(out, key=lambda p: -float(p.get("updated", 0)))

    def delete(self, pid: str) -> None:
        d = self.dir(pid)
        with self._lock:
            self.get(pid)
            try:
                shutil.rmtree(d)
            except OSError as exc:
                raise PhidiasError("failed", "Could not delete the project. / No se pudo borrar el proyecto.") from exc
