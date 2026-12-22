"""The page that goes with the parts: what each number is, which joint goes where, what to print and in which order to
put it together. One file, with its pictures inside, that opens anywhere and prints on paper."""

from __future__ import annotations

import base64
from html import escape
from typing import Any

WORDS = {
    "es": {"title": "montaje", "assembly": "Montaje", "parts": "Piezas", "beds": "Camas", "bed": "Cama", "part": "Pieza", "size": "Medidas (mm)", "weight": "Peso",
           "open": "La figura abierta", "in": "en", "of": " de ", "find": "Busca el {n} grabado en las dos caras.", "glue": "Pégala.",
           "summary": "{x} × {y} × {z} mm montada. {parts} en {beds}, unos {g} g.", "one_part": "1 pieza", "many_parts": "{n} piezas", "one_bed": "1 cama", "many_beds": "{n} camas",
           "pins": "Además, {list}. Se imprimen tumbados y entran a presión.", "pin": "{n} pasadores de {size} mm", "one_pin": "1 pasador de {size} mm",
           "filament": "Los taladros de 1,75 mm son para un trozo de filamento o de alambre.",
           "joint": {"peg": "espiga", "dowel": "pasador suelto", "magnet": "imán", "pin": "trozo de filamento o alambre", "ball": "rótula", "none": "pegamento"}},
    "en": {"title": "assembly", "assembly": "Assembly", "parts": "Parts", "beds": "Beds", "bed": "Bed", "part": "Part", "size": "Size (mm)", "weight": "Weight",
           "open": "The figure, opened", "in": "into", "of": ", ", "find": "Look for the {n} engraved on both faces.", "glue": "Glue it.",
           "summary": "{x} × {y} × {z} mm when assembled. {parts} on {beds}, about {g} g.", "one_part": "1 part", "many_parts": "{n} parts", "one_bed": "1 bed", "many_beds": "{n} beds",
           "pins": "Also, {list}. They print lying down and are a press fit.", "pin": "{n} dowels of {size} mm", "one_pin": "1 dowel of {size} mm",
           "filament": "The 1.75 mm holes are for a bit of filament or wire.",
           "joint": {"peg": "peg", "dowel": "loose dowel", "magnet": "magnet", "pin": "bit of filament or wire", "ball": "ball joint", "none": "glue"}},
}
STYLE = """body{font:15px/1.5 system-ui,sans-serif;color:#1d1c1a;background:#fff;max-width:860px;margin:32px auto;padding:0 20px}h1{font-size:22px;margin:0 0 4px}
h2{font-size:16px;margin:28px 0 8px}img{max-width:100%;display:block;border-radius:2px}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:5px 10px 5px 0;border-bottom:1px solid #ddd}
.n{text-align:right;font-variant-numeric:tabular-nums}.beds{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px}figure{margin:0}
figcaption{font-size:13px;color:#555;padding-top:4px}li{margin:0 0 6px}@media print{body{margin:0}h2{break-after:avoid}figure{break-inside:avoid}}"""


def _num(v: float, language: str, digits: int = 0) -> str:
    text = f"{v:,.{digits}f}"
    return text if language == "en" else text.replace(",", " ").replace(".", ",").replace(" ", ".")


def _img(data: bytes, alt: str) -> str:
    return f'<img alt="{escape(alt)}" src="data:image/png;base64,{base64.b64encode(data).decode()}">'


def order(made: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The joints from the largest part outwards: each one adds a part to what is already together."""
    parts = {p["id"]: p for p in made["parts"]}
    links = [(j, c) for c in made["cuts"] for j in c.get("joints", [])]
    solid = [p for p in made["parts"] if not p["loose"]]
    done = {max(solid, key=lambda p: p["volume_mm3"])["id"]} if solid else set()
    out = []
    while links:
        ready = [(j, c) for j, c in links if (j["a"] in done) != (j["b"] in done)] or links[:1]
        ready.sort(key=lambda x: -parts[x[0]["b"] if x[0]["a"] in done else x[0]["a"]]["volume_mm3"])
        out.append(ready[0])
        done |= {ready[0][0]["a"], ready[0][0]["b"]}
        links.remove(ready[0])
    return out


def sheet(doc: dict[str, Any], opened: bytes, beds: list[bytes], language: str = "es") -> str:
    w = WORDS[language]
    made = doc["made"]
    parts = {p["id"]: p for p in made["parts"]}

    def num(v: float, digits: int = 0) -> str:
        return _num(v, language, digits)

    def fit(v: float) -> str:
        return num(v, 0 if abs(v - round(v)) < 0.005 else 2 if abs(v * 10 - round(v * 10)) > 0.005 else 1)

    rows = []
    for p in made["parts"]:
        if p["loose"]:
            continue
        bed = next((k + 1 for k, b in enumerate(made["beds"]) if any(q["part"] == p["id"] for q in b)), "")
        size = " × ".join(num(v) for v in p["size_mm"])
        rows.append(f"<tr><td>{escape(p['name'])}</td><td class=n>{size}</td><td class=n>{num(p['grams'], 1)} g</td><td class=n>{bed}</td></tr>")
    pins: dict[str, int] = {}
    for p in made["parts"]:
        if p["loose"]:
            size = f"{fit(p['d'])} × {fit(p['length'])}"
            pins[size] = pins.get(size, 0) + 1
    steps = []
    filament = False
    for j, c in order(made):
        a, b = parts[j["a"]], parts[j["b"]]
        big, small = (a, b) if a["volume_mm3"] >= b["volume_mm3"] else (b, a)
        what = w["joint"].get(j["kind"], j["kind"])
        filament = filament or j["kind"] == "pin"
        if j["kind"] == "none":
            size = ""
        elif j["kind"] == "magnet":
            size = w["of"] + f"{fit(j['d'])} × {fit(j['h'])} mm"
        else:
            size = w["of"] + f"{fit(j['d'])} mm"
        many = "" if len(j["places"]) < 2 else f"{len(j['places'])} × "
        mark = " " + w["find"].format(n=c["number"]) if j.get("mark") else ""
        steps.append(f"<li><b>{escape(small['name'])}</b> {w['in']} <b>{escape(big['name'])}</b>: {many}{what}{size}.{mark}</li>")
    pictures = "".join(f"<figure>{_img(b, w['bed'] + ' ' + str(n))}<figcaption>{w['bed']} {n}</figcaption></figure>" for n, b in enumerate(beds, 1))
    named = ", ".join((w["one_pin"] if n == 1 else w["pin"]).format(n=n, size=k) for k, n in pins.items())
    loose = f"<p>{w['pins'].format(list=named)}</p>" if pins else ""
    loose += f"<p>{w['filament']}</p>" if filament else ""
    count = sum(not p["loose"] for p in made["parts"])
    summary = w["summary"].format(x=num(doc["size_mm"][0]), y=num(doc["size_mm"][1]), z=num(doc["size_mm"][2]), g=num(made["grams"]),
                                  parts=w["one_part"] if count == 1 else w["many_parts"].format(n=count),
                                  beds=w["one_bed"] if len(beds) == 1 else w["many_beds"].format(n=len(beds)))
    name = escape(doc["name"])
    return f"""<!doctype html><html lang="{language}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name}, {w['title']}</title>
<style>{STYLE}</style><h1>{name}</h1><p>{summary}</p>
{_img(opened, w['open'])}<h2>{w['assembly']}</h2><ol>{''.join(steps)}</ol>{loose}
<h2>{w['parts']}</h2><table><tr><th>{w['part']}</th><th class=n>{w['size']}</th><th class=n>{w['weight']}</th><th class=n>{w['bed']}</th></tr>{''.join(rows)}</table>
<h2>{w['beds']}</h2><div class="beds">{pictures}</div></html>"""
