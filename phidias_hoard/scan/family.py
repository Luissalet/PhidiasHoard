"""Scans for the rest of the family (docs/commons/materials.md of the Hub)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Optional

from ..errors import PhidiasError

KIND = "scan"


def _day(ts) -> str:
    return datetime.fromtimestamp(float(ts), timezone.utc).isoformat()


def _measures(size) -> str:
    return " × ".join(f"{v:.1f}".removesuffix(".0").replace(".", ",") for v in size) + " mm"


class Shelf:
    """The three questions of the contract, answered for scans; the app's own shelf asks here for this kind."""

    def __init__(self, services: Callable[[], Any], fm):
        self.services, self.fm = services, fm

    @property
    def home(self):
        return self.services().scans

    def _scan(self, sid: Any) -> Optional[dict[str, Any]]:
        try:
            return self.home.get(str(sid))
        except PhidiasError:
            return None

    def row(self, scan: dict[str, Any]) -> dict[str, Any]:
        r = scan.get("result")
        if r:
            said = _measures(r["size_mm"]) + (", cerrado" if r["closed"] else f", {r['open_edges']} bordes abiertos")
        else:
            said = "No se pudo leer" if scan["state"] == "failed" else "Sin limpiar"
        formats = (["mesh/3mf", "mesh/stl", "mesh/glb", "mesh/ply", "image/png"] if r["coloured"] is False else ["mesh/glb", "mesh/3mf", "mesh/stl", "mesh/ply", "image/png"]) if r else []
        # the piece as it is: neither the name nor looking at it make it another revision
        return self.fm.thing(KIND, scan["id"], scan["name"], updated=_day((r or {}).get("at") or scan["updated"]), created=_day(scan["created"]),
                             revision=(r or {}).get("revision") or "s-new", summary=said, formats=formats)

    def things(self, query) -> list[dict[str, Any]]:
        if not query.wants(KIND):
            return []
        if query.id is not None:
            scan = self._scan(query.id)
            return [self.row(scan)] if scan else []
        return [self.row(s) for s in self.home.list()[:max(query.limit, 100)]]

    def preview(self, ref):
        scan = self._scan(ref.id)
        if scan is None:
            return None
        fm, r = self.fm, scan.get("result")
        if not r:
            return [fm.facts([(("Archivo", "File"), scan["came_as"]), (("Estado", "State"), scan.get("error") or "Sin limpiar")])]
        folder = self.home.dir(scan["id"]) / "files"
        how = {"measure": ("Medida a mano", "Measured by hand"), "coin": ("Con una moneda", "With a coin"), "typed": ("Escrita", "Typed"), "file": ("La del archivo", "From the file")}[scan["scale"]["how"]]
        return [fm.mesh(self.home.export(scan["id"], "glb"), size_mm=r["size_mm"], image=folder / "piece.png"),
                fm.facts([(("Medidas", "Size"), _measures(r["size_mm"])), (("Volumen", "Volume"), f"{r['volume_cm3']:.1f} cm³".replace(".", ",")),
                          (("Escala", "Scale"), how[0]), (("Malla", "Mesh"), "Cerrada" if r["closed"] else f"{r['open_edges']} bordes abiertos"),
                          (("Triángulos", "Triangles"), f"{r['triangles']:,}".replace(",", ".")), (("Archivo", "File"), scan["came_as"])])]

    def material(self, ref, kind: str):
        scan = self._scan(ref.id)
        if scan is None or not scan.get("result"):
            return None
        fm, name = self.fm, scan["name"]
        if kind == "image/png":
            return fm.file(self.home.dir(scan["id"]) / "files" / "piece.png", kind, name=f"{name}.png", title=name)
        ext = kind.partition("/")[2]
        return fm.file(self.home.export(scan["id"], ext), kind, name=f"{name}.{ext}", title=name)
