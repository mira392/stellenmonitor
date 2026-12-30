"""Jahresgehalt: Angabe aus der Anzeige oder Marktspanne aus config/gehalt.yml."""
from __future__ import annotations

import re

from .geo import normalize
from .scoring import _compile_rule

_ZAHL = r"(?<!\d)\d{2,3}[.,'’ ]?\d{3}(?!\d)(?:[.,](?:\d\d|-{1,2}))?"
_WAEHRUNG = r"(?:€|EUR|Euro|CHF)"
_BETRAG = re.compile(rf"(?:(?P<w1>{_WAEHRUNG})\s?)?(?P<a>{_ZAHL})\s?(?P<w2>{_WAEHRUNG}(?!\s?\d))?"
                     rf"(?:\s?(?:-|–|—|bis|to|und)\s?(?:{_WAEHRUNG}\s?)?(?P<b>{_ZAHL})\s?(?P<w3>{_WAEHRUNG}(?!\s?\d))?)?", re.I)
# Kurzform "54-75 000 Euro" = 54.000 bis 75.000
_KURZ = re.compile(rf"(?<!\d)(\d{{2,3}})\s?(?:-|–|bis)\s?(\d{{2,3}}[.,'’ ]\d{{3}})(?=\s?{_WAEHRUNG})", re.I)
# Schreibweisen bei Siemens: "71.900 EUR Annual bis €100.000", "EUR 60,500 to USD 96,800" (Stelle in Deutschland)
_ANNUAL = re.compile(r"(EUR|€)\s+Annual\b", re.I)
_USD = re.compile(rf"(EUR\s?{_ZAHL}\s?(?:to|bis|-|–)\s?)USD(?=\s?\d)", re.I)
_MINDEST = re.compile(r"start from|mindest|grundgehalt|grundentgelt|minimum", re.I)
_KONTEXT = re.compile(r"gehalt|vergütung|salary|entgelt|\blohn|verdien|compensation|jahresbrutto|brutto|per year|p\. ?a\.", re.I)
_FREMD = re.compile(r"umsatz|revenue|prämie|budget|zuschuss|bonus von|million|mio", re.I)


def _wert(s: str) -> int:
    return int(re.sub(r"\D", "", re.sub(r"[.,](?:\d\d|-{1,2})$", "", s)))


def aus_anzeige(text: str) -> str:
    """Genanntes Jahresgehalt, z. B. "65.000–80.000 €"; leer, wenn die Anzeige keines nennt."""
    text = _KURZ.sub(r"\1.000 - \2", text)
    text = _USD.sub(r"\1EUR", _ANNUAL.sub(r"\1", text))
    for m in _BETRAG.finditer(text):
        w = m["w1"] or m["w2"] or m["w3"]
        umfeld = text[max(0, m.start() - 120):m.end() + 60]
        if not w or not _KONTEXT.search(umfeld) or _FREMD.search(umfeld):
            continue
        werte = [_wert(x) for x in (m["a"], m["b"]) if x]
        if all(30_000 <= v <= 250_000 for v in werte) and werte == sorted(werte):
            ab = "ab " if len(werte) == 1 and _MINDEST.search(text[max(0, m.start() - 120):m.start()]) else ""
            return ab + format_spanne(werte, "CHF" if w.upper() == "CHF" else "€")
    return ""


def format_spanne(werte: list[int], waehrung: str) -> str:
    return "–".join(f"{v:,}".replace(",", ".") for v in werte) + f" {waehrung}"


class Gehalt:
    def __init__(self, cfg: dict):
        self.spannen = [([_compile_rule(b, 0) for b in s["begriffe"]], s) for s in cfg.get("spannen", [])]
        tarif = cfg.get("tarif", {})
        self.tariffirmen = set(tarif.get("firmen", []))
        self.stufen = [([_compile_rule(b, 0) for b in s.get("begriffe", [])], s) for s in tarif.get("stufen", [])]
        self.firmenwerte = {f: (w["land"], [([_compile_rule(b, 0) for b in r["begriffe"]], r) for r in w["rollen"]])
                            for f, w in cfg.get("firmenwerte", {}).items()}
        self.ohne = [_compile_rule(b, 0) for b in cfg.get("ohne_schaetzung", [])]
        self.orte = {land: re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(normalize(o)) for o in cfg.get(key, []))
                                      + r")(?![a-z0-9])")
                     for land, key in (("CH", "schweiz"), ("DE", "deutschland"), ("", "ausland")) if cfg.get(key)}

    def land(self, ort: str, stadt_bekannt: bool) -> str:
        """"DE", "CH" oder leer, wenn das Land unklar oder ein anderes ist."""
        text = normalize(ort)
        for land, rx in self.orte.items():
            if rx.search(text):
                return land
        return "DE" if stadt_bekannt else ""

    def schaetze(self, titel: str, land: str, firma: str = "") -> dict | None:
        t = titel.lower()
        if any(r.pattern.search(t) for r in self.ohne):
            return None
        firmenland, rollen = self.firmenwerte.get(firma, ("", []))
        for regeln, r in rollen if land and land == firmenland else []:
            if any(x.pattern.search(t) for x in regeln):
                zahl = f', {r["angaben"]} Angaben' if r.get("angaben") else ""
                return {"art": "schaetzung", "quelle": f"kununu 2026, Durchschnitt bei {firma}{zahl}",
                        "text": "Ø " + format_spanne([r["schnitt"]], "CHF" if land == "CH" else "€"),
                        "hinweis": f"kununu, Firma{zahl}"}
        for rules, s in self.spannen:
            if any(r.pattern.search(t) for r in rules):
                werte = s.get(land)
                if not werte:
                    return None
                if land == "DE" and firma in self.tariffirmen:
                    werte = next((st for regeln, st in self.stufen
                                  if not regeln or any(r.pattern.search(t) for r in regeln)), werte)
                return {"art": "schaetzung", "quelle": werte["quelle"],
                        "text": format_spanne([werte["von"], werte["bis"]], "CHF" if land == "CH" else "€")}
        return None

    def fuer(self, titel: str, ort: str, stadt_bekannt: bool, anzeige: str = "", firma: str = "") -> dict | None:
        if anzeige:
            return {"art": "anzeige", "text": anzeige, "quelle": "Stellenanzeige"}
        return self.schaetze(titel, self.land(ort, stadt_bekannt), firma)
