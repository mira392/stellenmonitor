"""Einlesen der Firmenliste (firmen.yml)."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import yaml

from .models import Company

TRUE = {"ja", "j", "yes", "y", "true", "1", "x"}
FIELDS = {
    "name", "aktiv", "karriereseite_url", "feed_url", "ats_typ", "ats_kennung",
    "css_selektor", "css_titel", "css_ort", "weiter_selektor", "klick_selektor", "max_seiten", "browser",
    "standort_hinweis", "notiz",
}
MAX_PAGES_LIMIT = 50


def _valid_url(u: str) -> bool:
    p = urlparse(u)
    return p.scheme in ("http", "https") and bool(p.netloc)


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def load_companies(path: Path) -> tuple[list[Company], list[str]]:
    """Gibt (aktive Firmen, Warnungen) zurück."""
    warnings: list[str] = []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    except yaml.YAMLError as e:
        raise SystemExit(f"{path.name} ist kein gültiges YAML (Einrückung prüfen?): {e}")
    entries = data.get("firmen") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise SystemExit(f"{path.name}: erwartet wird eine Liste unter 'firmen:'")

    out: list[Company] = []
    for n, row in enumerate(entries, start=1):
        if not isinstance(row, dict) or not _s(row.get("name")):
            warnings.append(f"Eintrag {n}: ohne 'name' - übersprungen")
            continue
        name = _s(row["name"])
        for k in row:
            if k not in FIELDS:
                warnings.append(f"{name}: unbekanntes Feld '{k}' (Tippfehler?)")
        aktiv = row.get("aktiv", "ja")
        if not (aktiv is True or _s(aktiv).lower() in TRUE):
            continue
        raw_urls = row.get("karriereseite_url")
        url_list = [_s(u) for u in (raw_urls if isinstance(raw_urls, list) else [raw_urls]) if _s(u)]
        good = [u for u in url_list if _valid_url(u)]
        for u in url_list:
            if u not in good:
                warnings.append(f"{name}: ungültige URL '{u}' ignoriert")
        try:
            pages = max(1, min(MAX_PAGES_LIMIT, int(row.get("max_seiten") or 1)))
        except (TypeError, ValueError):
            warnings.append(f"{name}: max_seiten muss eine Zahl sein, verwende 1")
            pages = 1
        c = Company(
            name=name,
            url=good[0] if good else "",
            urls=good,
            weiter_selektor=_s(row.get("weiter_selektor")),
            klick_selektor=_s(row.get("klick_selektor")),
            max_seiten=pages,
            feed_url=_s(row.get("feed_url")),
            ats_typ=_s(row.get("ats_typ")).lower(),
            ats_kennung=_s(row.get("ats_kennung")),
            css_selektor=_s(row.get("css_selektor")),
            css_titel=_s(row.get("css_titel")),
            css_ort=_s(row.get("css_ort")),
            browser=_s(row.get("browser")).lower() or "auto",
            standort_hinweis=_s(row.get("standort_hinweis")),
            notiz=_s(row.get("notiz")),
        )
        if c.feed_url and not _valid_url(c.feed_url):
            warnings.append(f"{name}: ungültige URL '{c.feed_url}' ignoriert")
            c.feed_url = ""
        if c.browser not in ("auto", "ja", "nein"):
            warnings.append(f"{name}: browser='{c.browser}' ungültig, verwende auto")
            c.browser = "auto"
        if not (c.url or c.feed_url or (c.ats_typ and c.ats_kennung)):
            warnings.append(f"{name}: keine URL, kein Feed, keine ATS-Kennung - übersprungen")
            continue
        out.append(c)
    return out, warnings
