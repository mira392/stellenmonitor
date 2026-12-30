"""Regionsseiten und Übersichtskarte als lokale HTML-Dateien im Ordner Stellenangebote."""
from __future__ import annotations

import json
import math
import re
from datetime import date, datetime
from html import escape
from pathlib import Path
from urllib.parse import quote, quote_plus
from zoneinfo import ZoneInfo

from .config import load_yaml
from .geo import Locator, haversine_km

OUTLINES = Path(__file__).with_name("laender.json")
MAP_FILE = "00_Karte.html"
NEW_DAYS = 3
# "Initiativbewerbung", "initiativ", aber nicht "Initiative ..."; ohne Angebote nur für Schüler/Studierende
_INITIATIV = re.compile(r"initiativ(?!e)|speculative application|unsolicited application", re.I)
_STUDENTS = re.compile(r"schüler|studentisch|studierende(?!.*professionals)", re.I)
FIT_RANK = {"hoch": 0, "mittel": 1, "niedrig": 2}
FRANKEN = (10.3, 11.9, 49.25, 50.45)      # Ausschnitt: West, Ost, Süd, Nord
GERMANY = (5.5, 15.3, 45.9, 55.2)


def company_regions(firmen_text: str) -> dict[str, int]:
    """Firma -> Regionsnummer laut den Überschriften '# ===== N. ...' in firmen.yml."""
    out, nr = {}, None
    for line in firmen_text.splitlines():
        head = re.match(r"\s*# =+ (\d+)\.", line)
        name = re.match(r"\s*- name:\s*(.+?)\s*$", line)
        if head:
            nr = int(head.group(1))
        elif name and nr:
            out[name.group(1).strip("\"'")] = nr
    return out


def applications(folder: Path) -> list[tuple[str, str, date]]:
    """(Firma, Kennziffer, Versanddatum) aus Ordnern '<Firma>/JJJJ-MM-TT_<Kennziffer>_<Stelle>'.

    Ordner ohne Datum sind Entwürfe und zählen nicht.
    """
    out = []
    for d in sorted(folder.glob("*/*")):
        m = re.match(r"(\d{4}-\d\d-\d\d)_([^_]*\d[^_]*)(?:_|$)", d.name)
        if d.is_dir() and m:
            out.append((d.parent.name, m.group(2), date.fromisoformat(m.group(1))))
    return out


def applied_on(job: dict, apps: list[tuple[str, str, date]]) -> date | None:
    """Versanddatum, wenn die Kennziffer im Link steht und das erste Wort des Firmennamens passt."""
    for firm, number, day in apps:
        if (re.split(r"[_\W]", firm)[0].lower() in job["company"].lower()
                and re.search(rf"(?<![a-z0-9]){re.escape(number)}(?![a-z0-9])", job["url"], re.I)):
            return day
    return None


def assign(job: dict, regions: list[dict], locator: Locator, hint: str, home: int | None) -> list[int]:
    """Regionen, zu denen der Arbeitsort gehört (mehrere Orte = mehrere Regionen)."""
    rest = [r["nr"] for r in regions if not r.get("anker")]
    found = set()
    for city in locator.analyze(job["location"], "", hint).cities:
        lat, lon = next(v for n, v in locator.city_coords() if n == city)
        hits = [(haversine_km(lat, lon, a, b), r["nr"])
                for r in regions for a, b, km in r.get("anker", [])
                if haversine_km(lat, lon, a, b) <= km]
        found.add(min(hits)[1] if hits else rest[0])
    if found:
        return sorted(found)
    # Seite nennt keinen Ort und der Firmenort ist unbekannt: Abschnitt der Firma
    if not job["location"].strip() and home:
        return [home]
    return rest


def _url(u: str) -> str:
    return escape(u) if re.match(r"https?://", u, re.I) else "#"


def _is_new(job: dict, today: date) -> bool:
    return not job.get("baseline") and (today - date.fromisoformat(job["first_seen"])).days < NEW_DAYS


CSS = """
:root{--bg:#f5f6f8;--card:#fff;--fg:#1c2230;--mu:#5d6676;--line:#dfe3ea;--land:#e7eaf0;--de:#fff;--dot:#2563b8;--app:#8b2fc9}
@media(prefers-color-scheme:dark){:root{--bg:#14171d;--card:#1e232c;--fg:#e8eaf0;--mu:#a0a8b8;--line:#323947;
--land:#1a1e26;--de:#262c37;--dot:#5b9bea;--app:#c084f5}}
body{font-family:system-ui,Segoe UI,sans-serif;background:var(--bg);color:var(--fg);max-width:1100px;margin:auto;padding:24px}
h2{margin-top:36px}a{color:var(--dot)}.mu,.card p{color:var(--mu)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}
.card{display:block;background:var(--card);border:1px solid var(--line);border-left:6px solid #9aa3b2;border-radius:10px;
padding:14px;color:inherit;text-decoration:none}.card:hover{box-shadow:0 4px 16px #0003}
.card.hoch{border-left-color:#1e8e4e}.card.mittel{border-left-color:#d68a00}
.card h3{margin:8px 0;font-size:1.02rem}.card p{margin:0;font-size:.9rem}
.tag{display:inline-block;font-size:.75rem;border-radius:99px;padding:2px 10px;margin-right:6px;background:#77808f;color:#fff}
.tag.hoch{background:#1e8e4e}.tag.mittel{background:#a96f00}.tag.neu{background:#2563b8}.tag.app{background:#8b2fc9}
.card.app{outline:3px solid var(--app)}tr.app td{border-block:2px solid var(--app)}
.self{background:var(--card);border:2px dashed var(--dot);border-radius:10px;padding:4px 18px;margin:18px 0}
.self h2{margin-top:12px}
table{width:100%;border-collapse:collapse;background:var(--card);font-size:.9rem}
th,td{border-bottom:1px solid var(--line);padding:7px 10px;text-align:left}summary{cursor:pointer;font-size:1.2rem;margin-top:30px}
.maps{display:flex;flex-wrap:wrap;gap:20px;align-items:flex-start}.maps figure{margin:0;flex:1 1 420px}
figcaption{color:var(--mu);margin-bottom:6px}
svg{width:100%;height:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
.land{fill:var(--land);stroke:var(--line)}.de{fill:var(--de);stroke:var(--mu)}
.ring{fill:none;stroke:var(--mu);stroke-dasharray:4 4}
.dot{fill:var(--dot);stroke:var(--card);stroke-width:2}svg a:hover .dot{stroke:var(--fg)}
.num{fill:#fff;font-weight:700;font-size:13px;text-anchor:middle}
.lbl{fill:var(--fg);font-size:12px;paint-order:stroke;stroke:var(--card);stroke-width:3px}
"""


def _page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(title)}</title><style>{CSS}</style></head><body>\n{body}\n</body></html>\n")


def _badges(job: dict, today: date) -> str:
    out = f'<span class="tag app">✓ Beworben am {job["beworben"]:%d.%m.%Y}</span>' if job.get("beworben") else ""
    out += f'<span class="tag {job["fit"]}">{job["fit"]}</span>'
    if _is_new(job, today):
        out += '<span class="tag neu">NEU</span>'
    if job.get("old"):
        out += '<span class="tag">älter als 2 Monate</span>'
    desc = job.get("desc")
    if desc:
        out += f'<span class="tag">{"Anzeige geprüft" if desc.get("ok") else "Anzeige nicht geöffnet"}</span>'
    if desc and desc.get("profil"):
        out += f'<span class="tag">{"Studium + Erfahrung" if desc["profil"] == "studium" else "nur Ausbildung"}</span>'
    return out


def _pay(job: dict) -> str:
    """Jahresgehalt als Zeile; Schätzungen sind als solche gekennzeichnet."""
    pay = job.get("gehalt")
    if not pay:
        return ""
    text = f'{pay["text"]} (laut Anzeige)' if pay["art"] == "anzeige" else f'ca. {pay["text"]} ({pay.get("hinweis", "geschätzt")})'
    return f'<br><span title="{escape(pay["quelle"])}">Jahresgehalt: {escape(text)}</span>'


def _place(job: dict, hint: str) -> str:
    return escape(job["location"] or (f"{hint} (laut Firma)" if hint else "Ort unbekannt"))


def _table(jobs: list[dict], hints: dict[str, str], today: date) -> str:
    rows = "".join(
        f'<tr{" class=app" if j.get("beworben") else ""}><td><a href="{_url(j["url"])}" target="_blank" rel="noopener">{escape(j["title"])}</a></td>'
        f'<td>{escape(j["company"])}</td><td>{_place(j, hints.get(j["company"], ""))}</td>'
        f"<td>{_badges(j, today)}</td></tr>" for j in jobs)
    return f"<table>{rows}</table>"


def search_terms() -> list[str]:
    """Suchwörter für die Portal-Links aus config/synonyme.yml, ohne Wiederholungen."""
    return list(dict.fromkeys(t for r in load_yaml("synonyme.yml")["rollen"].values() for t in r.get("portal", [])))


def portal_links(city: str, ch: bool) -> list[tuple[str, str]]:
    """Fertige Suchen auf Portalen, die das Tool nicht abruft."""
    out = []
    for term in search_terms():
        q, o = quote_plus(term), quote_plus(city)
        if ch:
            out += [(f"jobs.ch: {term}", f"https://www.jobs.ch/de/stellenangebote/?term={q}&location={o}"),
                    (f"Indeed: {term}", f"https://ch.indeed.com/jobs?q={q}&l={o}")]
        else:
            out += [(f"StepStone: {term}", f"https://www.stepstone.de/jobs/{quote(term.lower().replace(' ', '-'))}/in-{quote(city.lower())}"),
                    (f"Indeed: {term}", f"https://de.indeed.com/jobs?q={q}&l={o}"),
                    (f"Arbeitsagentur: {term}", f"https://www.arbeitsagentur.de/jobsuche/suche?was={q}&wo={o}&umkreis=25")]
    return out


def _self_check(region: dict, firms: list[tuple[str, str, str]]) -> str:
    """Kasten mit allem, was selbst zu sichten ist: Portal-Suchen und nicht abrufbare Firmen."""
    ch = bool({"Bern", "Zürich", "St. Gallen", "Basel"} & set(region.get("suche", [])))
    out = ""
    for city in region.get("suche", []):
        rows: dict[str, list[str]] = {}
        for label, u in portal_links(city, ch):
            portal, term = label.split(": ", 1)
            rows.setdefault(portal, []).append(f'<a href="{_url(u)}" target="_blank" rel="noopener">{escape(term)}</a>')
        out += f"<p><b>Portale {escape(city)}</b><br>" + "<br>".join(
            f"{portal}: {' · '.join(links)}" for portal, links in rows.items()) + "</p>"
    if region.get("suche") and not ch:
        out += ("<p><b>Öffentlicher Dienst</b><br>"
                '<a href="https://www.service.bund.de/Content/DE/Stellen/Suche/Formular.html" target="_blank" '
                'rel="noopener">service.bund.de</a> · <a href="https://interamt.de/" target="_blank" '
                'rel="noopener">Interamt</a></p>')
    if firms:
        items = "".join(f'<li><a href="{_url(u)}" target="_blank" rel="noopener">{escape(n)}</a>'
                        f' <span class="mu">{escape(why)}</span></li>' for n, u, why in firms)
        out += f"<p><b>Firmen, die das Tool nicht abruft ({len(firms)}):</b></p><ul>{items}</ul>"
    if not out:
        return ""
    return f'<div class="self" id="selbst"><h2>Selbst sichten</h2>{out}</div>'


def region_page(region: dict, jobs: list[dict], hints: dict[str, str], stand: str, today: date,
                firms: list = ()) -> str:
    title = f'Region {region["nr"]}: {region["name"]}'
    open_apps = [j for j in jobs if _INITIATIV.search(j["title"]) and not _STUDENTS.search(j["title"])]
    jobs = [j for j in jobs if not _INITIATIV.search(j["title"])]
    good = [j for j in jobs if j["fit"] != "niedrig"]
    body = [f'<p><a href="{MAP_FILE}">← Zur Karte</a></p><h1>{escape(title)}</h1>',
            f'<p class="mu">Stand {stand} · {len(jobs)} offene Stellen, davon {len(good)} passend · '
            f"Klick auf eine Karte öffnet die Anzeige</p>",
            '<p class="mu">Jahresgehalt (brutto, Vollzeit) bei Passung hoch und mittel. „Geschätzt“ ist die übliche Marktspanne '
            "für die Rolle, „kununu, Firma“ der Durchschnitt aus Selbstangaben von Beschäftigten dort, bei Firmen mit Metalltarif die Tarifspanne, keine Angabe der Firma; ohne brauchbare Quelle steht nichts da.</p>"]
    for fit in ("hoch", "mittel"):
        part = [j for j in jobs if j["fit"] == fit]
        if part:
            cards = "".join(
                f'<a class="card {fit}{" app" if j.get("beworben") else ""}" href="{_url(j["url"])}" target="_blank" rel="noopener">{_badges(j, today)}'
                f'<h3>{escape(j["title"])}</h3><p><b>{escape(j["company"])}</b><br>'
                f'{_place(j, hints.get(j["company"], ""))}{_pay(j)}</p></a>' for j in part)
            body.append(f'<h2>Passung {fit} ({len(part)})</h2><div class="grid">{cards}</div>')
    if open_apps:
        body.append(f"<h2>Initiativbewerbung möglich ({len(open_apps)})</h2>{_table(open_apps, hints, today)}")
    body.append(_self_check(region, list(firms)))
    unopened = [j for j in jobs if j["fit"] == "niedrig" and j.get("desc") and not j["desc"].get("ok")]
    low = [j for j in jobs if j["fit"] == "niedrig" and j not in unopened]
    if low:
        unchecked = sum(not j.get("desc") for j in low)
        body.append(f"<details><summary>Passung niedrig ({len(low)}), zum Selbst-Sichten</summary>"
                    f'<p class="mu">Davon {unchecked} nur nach Titel bewertet (Beschreibung nicht geprüft).</p>'
                    f"{_table(low, hints, today)}</details>")
    if unopened:
        body.append(f"<details><summary>Nicht geöffnet ({len(unopened)}): Beschreibung konnte nicht geladen werden"
                    f"</summary>{_table(unopened, hints, today)}</details>")
    if not jobs and not open_apps:
        body.append("<p>Zurzeit keine offenen Stellen.</p>")
    return _page(title, "\n".join(body))


class _Projection:
    def __init__(self, box: tuple, px_per_degree: float):
        self.west, east, south, self.north = box
        self.sy = px_per_degree
        self.sx = px_per_degree * math.cos(math.radians((south + self.north) / 2))
        self.width = round((east - self.west) * self.sx)
        self.height = round((self.north - south) * self.sy)

    def xy(self, lat: float, lon: float) -> tuple[float, float]:
        return round((lon - self.west) * self.sx, 1), round((self.north - lat) * self.sy, 1)


def _outlines(p: _Projection) -> str:
    data = json.loads(OUTLINES.read_text(encoding="utf-8"))
    out = []
    for code, rings in sorted(data.items(), key=lambda kv: kv[0] == "DEU"):   # Deutschland zuletzt
        d = "".join("M" + "L".join("{} {}".format(*p.xy(lat, lon)) for lon, lat in ring) + "Z" for ring in rings)
        out.append(f'<path class="{"de" if code == "DEU" else "land"}" d="{d}"/>')
    return "".join(out)


def _marker(p: _Projection, region: dict, count: int, most: int, left: bool) -> str:
    x, y = p.xy(*region["karte"])
    r = round(12 + 20 * math.sqrt(count / most), 1)
    tx, anchor = (x - r - 4, "end") if left else (x + r + 4, "start")
    short = region["name"].split(" (")[0]
    return (f'<a href="{_file(region)}"><title>{escape(region["name"])}: {count} passende Stellen</title>'
            f'<circle class="dot" cx="{x}" cy="{y}" r="{r}"/><text class="num" x="{x}" y="{y + 4.5}">{region["nr"]}</text>'
            f'<text class="lbl" x="{tx}" y="{y + 4}" text-anchor="{anchor}">{escape(short)} ({count})</text></a>')


def _file(region: dict) -> str:
    return f'{region["nr"]:02d}_{region["datei"]}.html'


def _in_box(region: dict, box: tuple) -> bool:
    lat, lon = region["karte"]
    return box[0] <= lon <= box[1] and box[2] <= lat <= box[3]


def map_page(regions: list[dict], by_region: dict, center: tuple, radius_km: float,
             stand: str, today: date, manual: dict = {}) -> str:
    counts = {r["nr"]: sum(j["fit"] != "niedrig" for j in by_region[r["nr"]]) for r in regions}
    placed = [r for r in regions if r.get("karte")]
    most = max([counts[r["nr"]] for r in placed] + [1])

    main = _Projection(GERMANY, 80)
    cx, cy = main.xy(*center)
    ring = f'<circle class="ring" cx="{cx}" cy="{cy}" r="{round(radius_km / 111 * main.sy)}"/>'
    x1, y1 = main.xy(FRANKEN[3], FRANKEN[0])
    x2, y2 = main.xy(FRANKEN[2], FRANKEN[1])
    frame = (f'<a href="#franken"><rect x="{x1}" y="{y1}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}" '
             f'fill="var(--dot)" fill-opacity=".15" stroke="var(--dot)"/>'
             f'<text class="lbl" x="{x2 + 4}" y="{y1 + 14}">Franken →</text></a>')
    marks = "".join(_marker(main, r, counts[r["nr"]], most, r["nr"] in (5, 6, 7))
                    for r in placed if not _in_box(r, FRANKEN))
    zoom = _Projection(FRANKEN, 500)
    zmarks = "".join(_marker(zoom, r, counts[r["nr"]], most, r["karte"][1] > 11.2)
                     for r in placed if _in_box(r, FRANKEN))

    rows = "".join(
        f'<tr><td>{r["nr"]}</td><td><a href="{_file(r)}">{escape(r["name"])}</a></td>'
        f'<td>{counts[r["nr"]]}</td><td>{sum(j["fit"] == "hoch" for j in by_region[r["nr"]])}</td>'
        f'<td>{sum(_is_new(j, today) for j in by_region[r["nr"]])}</td><td>{len(by_region[r["nr"]])}</td>'
        f'<td><a href="{_file(r)}#selbst">Portale + {len(manual.get(r["nr"], []))} Firmen</a></td></tr>'
        for r in regions)

    def svg(p: _Projection, inner: str, label: str) -> str:
        return (f'<svg viewBox="0 0 {p.width} {p.height}" role="img" aria-label="{label}">'
                f"{_outlines(p)}{inner}</svg>")

    body = (f'<h1>Stellenangebote nach Regionen</h1><p class="mu">Stand {stand} · Zahl in Klammern = passende '
            f"Stellen (hoch + mittel) · Klick auf einen Kreis öffnet die Region</p>"
            f'<div class="maps"><figure><figcaption>Überblick (gestrichelt: {round(radius_km)} km um Bamberg)'
            f'</figcaption>{svg(main, ring + frame + marks, "Karte der Regionen")}</figure>'
            f'<figure id="franken"><figcaption>Ausschnitt Franken</figcaption>'
            f'{svg(zoom, zmarks, "Karte Franken")}</figure></div>'
            f"<h2>Alle Regionen</h2><table><tr><th>Nr.</th><th>Region</th><th>passend</th><th>davon hoch</th>"
            f"<th>neu</th><th>offen gesamt</th><th>selbst sichten</th></tr>{rows}</table>")
    return _page("Stellenangebote: Karte der Regionen", body)


def write_report(out_dir: Path, data: dict, regions: list[dict], locator: Locator,
                 hints: dict[str, str], homes: dict[str, int], manual_firms: list = (),
                 apps: list = ()) -> int:
    """Schreibt Karte und Regionsseiten aus den Website-Daten; gibt die Zahl der offenen Stellen zurück."""
    generated = datetime.fromisoformat(data["generated_at"]).astimezone(ZoneInfo("Europe/Berlin"))
    stand, today = f"{generated:%d.%m.%Y %H:%M}", datetime.now(ZoneInfo("Europe/Berlin")).date()
    jobs = sorted(({**j, "beworben": applied_on(j, apps)} for j in data["jobs"] if j["status"] == "offen"),
                  key=lambda j: (FIT_RANK[j["fit"]], -j["score"], j["company"], j["title"]))
    by_region: dict[int, list] = {r["nr"]: [] for r in regions}
    for j in jobs:
        for nr in assign(j, regions, locator, hints.get(j["company"], ""), homes.get(j["company"])):
            by_region[nr].append(j)

    manual: dict[int, list] = {}
    for name, url, why in manual_firms:
        manual.setdefault(homes.get(name, next(r["nr"] for r in regions if not r.get("anker"))), []).append((name, url, why))
    out_dir.mkdir(parents=True, exist_ok=True)
    pages = {_file(r): region_page(r, by_region[r["nr"]], hints, stand, today, manual.get(r["nr"], [])) for r in regions}
    pages[MAP_FILE] = map_page(regions, by_region, locator.center, locator.radius, stand, today, manual)
    for name, html in pages.items():
        (out_dir / name).write_text(html, encoding="utf-8")
    return len(jobs)
