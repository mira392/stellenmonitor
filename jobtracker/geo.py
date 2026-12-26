"""Ortsanalyse: Umkreis um das Zentrum, Wunschstädte, Remote, unbekannt."""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field


def normalize(s: str) -> str:
    s = s.lower().replace("ß", "ss")
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s)


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


@dataclass
class LocInfo:
    tier: int = 0            # 1 = im Umkreis, 2 = Wunschstadt oder nahe dabei, 0 = sonst
    remote: bool = False
    known: bool = False      # Ort angegeben
    cities: list[str] = field(default_factory=list)
    distance_km: int | None = None


class Locator:
    def __init__(self, cfg: dict):
        c = cfg["center"]
        self.center = (float(c["lat"]), float(c["lon"]))
        self.radius = float(cfg.get("radius_km", 200))
        self.coords = {normalize(n): tuple(v) for n, v in cfg["cities"].items()}
        self.display = {normalize(n): n for n in cfg["cities"]}
        self.wish = {normalize(n) for n in cfg.get("wish_cities", [])}
        self.wish_radius = float(cfg.get("wish_radius_km", 0))
        alias = {normalize(a): normalize(t) for a, t in (cfg.get("aliases") or {}).items()}
        names = {**{n: n for n in self.coords}, **alias}
        # längste Namen zuerst, damit "Frankfurt am Main" vor "Frankfurt" greift
        ordered = sorted(names, key=len, reverse=True)
        self._names = names
        self._rx = re.compile(
            r"(?<![a-z0-9])(" + "|".join(re.escape(n) for n in ordered) + r")(?![a-z0-9])"
        )
        self.remote_terms = [normalize(t) for t in cfg.get("remote_terms", [])]
        self.ignore = [normalize(t) for t in cfg.get("ignore_locations", [])]

    def city_coords(self):
        """(Anzeigename, Koordinaten) aller bekannten Städte."""
        return ((self.display[n], v) for n, v in self.coords.items())

    def _near_wish(self, city: str) -> bool:
        return city in self.wish or any(
            haversine_km(*self.coords[city], *self.coords[w]) <= self.wish_radius for w in self.wish
        )

    def is_ignored(self, location: str) -> bool:
        """Bekannt irrelevante Orte (z. B. Ausland): nicht als 'ohne Koordinaten' melden."""
        n = normalize(location)
        return any(t in n for t in self.ignore)

    def analyze(self, location: str, title: str = "", hint: str = "") -> LocInfo:
        text = location.strip() or hint.strip()
        info = LocInfo(known=bool(text))
        norm = normalize(text)
        info.remote = any(t in norm for t in self.remote_terms) or bool(
            re.search(r"\bremote\b", normalize(title))
        )
        found: list[str] = []
        for m in self._rx.finditer(norm):
            canon = self._names[m.group(1)]
            if canon not in found:
                found.append(canon)
        info.cities = [self.display[c] for c in found]
        if found:
            dists = [haversine_km(*self.center, *self.coords[c]) for c in found]
            info.distance_km = round(min(dists))
            if min(dists) <= self.radius:
                info.tier = 1
            elif any(self._near_wish(c) for c in found):
                info.tier = 2
        return info
