"""Figures taken apart, for the rest of the family (docs/commons/materials.md of the Hub): what they look like and their files."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Optional

from ..errors import PhidiasError
from ..hoard_link import fam_materials as fm
from .service import Cuts, _file_name

READY = ["mesh/3mf", "document/html", "data/zip", "image/png"]


def _day(ts: Any) -> Optional[str]:
    return datetime.fromtimestamp(float(ts), timezone.utc).isoformat() if ts else None


def _count(n: int, one: str, many: str) -> str:
    return f"1 {one}" if n == 1 else f"{n} {many}"


class Figures:
    """``cuts`` gives the cutter of the running app."""

    def __init__(self, cuts):
        self._cuts = cuts

    @property
    def cuts(self) -> Cuts:
        return self._cuts()

    def _get(self, ident: Any) -> Optional[dict[str, Any]]:
        try:
            return self.cuts.get(str(ident))
        except PhidiasError:
            return None

    @staticmethod
    def _summary(doc: dict[str, Any]) -> str:
        made = doc.get("made")
        if made:
            parts = sum(not p["loose"] for p in made["parts"])
            return f"{_count(parts, 'pieza', 'piezas')} en {_count(len(made['beds']), 'cama', 'camas')}, {made['grams']:.0f} g"
        return f"Sin cortar, {max(doc['size_mm']):.0f} mm" if doc.get("size_mm") else "Sin cortar"

    def row(self, doc: dict[str, Any], matched: bool = False) -> dict[str, Any]:
        stamp = hashlib.sha256(f"{doc['id']}|{doc.get('updated')}".encode()).hexdigest()[:16]
        return fm.thing("cut", doc["id"], doc["name"], updated=_day(doc.get("updated")), created=_day(doc.get("created")), revision="r-" + stamp,
                        summary=self._summary(doc), matched=matched, formats=READY if doc.get("made") else ["image/png"])

    def things(self, query) -> list[dict[str, Any]]:
        if not query.wants("cut"):
            return []
        if query.id is not None:
            doc = self._get(query.id)
            return [self.row(doc)] if doc else []
        found = [d for d in self.cuts.list() if d.get("state") == "ready"]
        if query.since is not None:
            found = [d for d in found if float(d.get("updated", 0)) >= query.since.timestamp()]
        return [self.row(d) for d in found[:query.limit]]

    def preview(self, ref) -> Optional[list]:
        doc = self._get(ref.id)
        if doc is None:
            return None
        folder, made = self.cuts.dir(doc["id"]), doc.get("made")
        pictures = [(folder / "parts" / "parts.png", "Las piezas")] if made else []
        pictures = [(p, alt) for p, alt in [*pictures, (folder / "figure.png", doc["name"])] if p.is_file()]
        size = " × ".join(f"{v:.0f}" for v in doc.get("size_mm") or [])
        facts = [(("Medidas", "Size"), f"{size} mm" if size else ""), (("Piezas", "Parts"), self._summary(doc) if made else ""),
                 (("Soporte", "Support"), f"{made['support_mm3'] / 1000:.1f} cm³".replace(".", ",") if made else ""), (("Material", "Material"), doc.get("material"))]
        return [*([fm.gallery([fm.image(p, alt=alt) for p, alt in pictures], total=len(pictures))] if len(pictures) > 1 else [fm.image(p, alt=alt) for p, alt in pictures]), fm.facts(facts)]

    def material(self, ref, type_: str):
        doc = self._get(ref.id)
        if doc is None:
            return None
        folder, name = self.cuts.dir(doc["id"]), _file_name(doc["name"])
        if type_ == "image/png":
            path = folder / "parts" / "parts.png" if doc.get("made") else folder / "figure.png"
            return fm.file(path, type_, name=f"{name}.png") if path.is_file() else None
        if not doc.get("made"):
            return None
        if type_ == "mesh/3mf":                              # the first bed; the zip has them all
            return fm.file(folder / "parts" / "bed-1.3mf", type_, name=f"{name} cama 1.3mf")
        if type_ == "document/html":
            return fm.content(self.cuts.sheet(doc["id"]))
        if type_ == "data/zip":
            return fm.file(self.cuts.pack(doc["id"]), type_, name=f"{name} en piezas.zip")
        return None
