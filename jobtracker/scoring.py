"""Ausschlussfilter und Stichwort-Scoring auf dem Stellentitel."""
from __future__ import annotations

import re
from dataclasses import dataclass

_WORD = "a-z0-9äöüß"
_STUDIUM = re.compile(r"studium|hochschulabschluss|universitätsabschluss|fachhochschul|masterabschluss|bachelorabschluss"
                      r"|master of|bachelor of|(?:master|bachelor)['’]?s? degree|university degree|degree in")
_ERFAHRUNG = re.compile(r"berufserfahrung|mehrjährige[rn]? [\wäöüß ,-]{0,40}erfahrung|years[^.]{0,30}experience"
                        r"|professional experience|work experience")
_AUSBILDUNG = re.compile(r"abgeschlossene[rn]? (?:[\wäöüß-]+ ){0,3}(?:berufs)?ausbildung|berufsausbildung als"
                         r"|vocational training|apprenticeship")


@dataclass
class Rule:
    label: str
    weight: int
    pattern: re.Pattern


def _compile_rule(key: str, weight: int) -> Rule:
    key = str(key).strip().lower()
    exact = key.endswith("!")
    infix = key.startswith("*")
    term = key.strip("!*").strip()
    pat = re.escape(term)
    if not infix:
        pat = rf"(?<![{_WORD}])" + pat
    if exact:
        pat += rf"(?![{_WORD}])"
    return Rule(label=term, weight=int(weight), pattern=re.compile(pat))


class Scorer:
    def __init__(self, keywords: dict, exclusions: dict, synonyme: dict | None = None):
        # Rolle -> (Mindestpunkte, Regeln für gleichwertige Titel), siehe config/synonyme.yml
        self.rollen = {
            name: (int(r["gewicht"]), [_compile_rule(b, 0) for b in r["begriffe"]])
            for name, r in ((synonyme or {}).get("rollen") or {}).items()
        }
        self.rules = [
            _compile_rule(k, w)
            for section in ("plus", "minus")
            for k, w in (keywords.get(section) or {}).items()
        ]
        th = keywords.get("thresholds") or {}
        self.t_hoch = int(th.get("hoch", 4))
        self.t_mittel = int(th.get("mittel", 1))
        self.max_alter = int(th.get("max_alter_tage", 0))   # ältere Stellen: Passung "niedrig" (0 = aus)
        self.excl = [re.compile(p, re.I) for p in exclusions.get("title_patterns", [])]
        desc = keywords.get("beschreibung") or {}
        self.max_bonus = int(desc.get("max_bonus", 0))
        self.merkmale = [_compile_rule(k, w) for k, w in (desc.get("merkmale") or {}).items()]

    def score_description(self, text: str) -> tuple[int, list[str]]:
        """Zusatzpunkte für Merkmale in der Beschreibung, gedeckelt auf max_bonus."""
        t = text.lower()
        found = [r for r in self.merkmale if r.pattern.search(t)]
        return min(sum(r.weight for r in found), self.max_bonus), [r.label for r in found]

    def roles(self, title: str) -> list[str]:
        """Rollen, zu deren gleichwertigen Titeln dieser Titel gehört."""
        t = title.lower()
        return [name for name, (_, rules) in self.rollen.items() if any(r.pattern.search(t) for r in rules)]

    def is_excluded(self, title: str) -> bool:
        return any(p.search(title) for p in self.excl)

    @staticmethod
    def profile(text: str) -> str:
        """"studium" = Studium und Berufserfahrung verlangt, "ausbildung" = Ausbildung ohne Studium."""
        t = text.lower()
        if _STUDIUM.search(t):
            return "studium" if _ERFAHRUNG.search(t) else ""
        return "ausbildung" if _AUSBILDUNG.search(t) else ""

    def score(self, title: str, bonus: int = 0, profil: str = "") -> tuple[int, str, list[str]]:
        """Gibt (Punkte, Stufe, Treffer) zurück. Stufe: hoch | mittel | niedrig."""
        t = title.lower()
        total = plus = 0
        hits: list[str] = []
        for r in self.rules:
            if r.pattern.search(t):
                total += r.weight
                hits.append(f"{r.label} {r.weight:+d}")
                plus += max(r.weight, 0)
        # gleichwertige Titel: mindestens das Gewicht der Rolle, aber nicht zusätzlich zu den Stichwörtern
        for name in self.roles(title):
            extra = self.rollen[name][0] - plus
            if extra > 0:
                total += extra
                plus += extra
                hits.append(f"Rolle {name} {extra:+d}")
        if total >= 0:          # unerwünschte Titel wertet die Beschreibung nicht auf
            total += bonus
        if profil == "studium" and total > 0:      # allein macht es keine Stelle passend
            total += 1
        elif profil == "ausbildung":
            total -= 3
        if total >= self.t_hoch:
            fit = "hoch"
        elif total >= self.t_mittel:
            fit = "mittel"
        else:
            fit = "niedrig"
        return total, fit, hits
