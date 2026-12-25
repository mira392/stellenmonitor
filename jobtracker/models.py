from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RawJob:
    """Eine vom Abruf gelieferte Stelle (Titel, Ort, Link, wenn bekannt Veröffentlichungsdatum)."""
    title: str
    location: str
    url: str
    posted: str = field(default="", compare=False)   # JJJJ-MM-TT, leer = Quelle nennt keines


@dataclass
class Company:
    name: str
    url: str = ""
    feed_url: str = ""
    ats_typ: str = ""
    ats_kennung: str = ""
    css_selektor: str = ""
    css_titel: str = ""
    css_ort: str = ""
    urls: list = field(default_factory=list)   # alle Karriereseiten-URLs (url = erste)
    weiter_selektor: str = ""                  # CSS-Selektor des "Weiter"-Links (Seitenblättern)
    klick_selektor: str = ""                   # Button, den der Browser zum Blättern/Nachladen klickt
    max_seiten: int = 1                        # höchstens so viele Seiten pro URL
    browser: str = "auto"  # ja | nein | auto
    standort_hinweis: str = ""
    aktiv: bool = True
    notiz: str = ""
