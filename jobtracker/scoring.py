"""Ausschlussfilter und Stichwort-Scoring auf dem Stellentitel."""
from __future__ import annotations

import re
from dataclasses import dataclass

_WORD = "a-z0-9äöüß"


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
    def __init__(self, keywords: dict, exclusions: dict):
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

    def is_excluded(self, title: str) -> bool:
        return any(p.search(title) for p in self.excl)

    def score(self, title: str) -> tuple[int, str, list[str]]:
        """Gibt (Punkte, Stufe, Treffer) zurück. Stufe: hoch | mittel | niedrig."""
        t = title.lower()
        total = 0
        hits: list[str] = []
        for r in self.rules:
            if r.pattern.search(t):
                total += r.weight
                hits.append(f"{r.label} {r.weight:+d}")
        if total >= self.t_hoch:
            fit = "hoch"
        elif total >= self.t_mittel:
            fit = "mittel"
        else:
            fit = "niedrig"
        return total, fit, hits
