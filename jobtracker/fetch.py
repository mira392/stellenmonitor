"""Abruf pro Firma: Feed -> ATS -> HTML -> Browser (erste Methode mit Treffern gewinnt)."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import extract
from .ats import fetch_ats
from .browser import Browser
from .http import Client
from .models import Company, RawJob


@dataclass
class FetchResult:
    jobs: list[RawJob] = field(default_factory=list)
    method: str = ""
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Mindestens eine Methode lief ohne Fehler durch (auch bei 0 Treffern)."""
        return bool(self.method)


def _crawl(c: Company, get_html) -> list[RawJob]:
    """Alle URLs der Firma, je URL bis zu max_seiten Seiten (über weiter_selektor)."""
    sel = (c.css_selektor, c.css_titel, c.css_ort)
    jobs: list[RawJob] = []
    for start in c.urls:
        url, seen = start, set()
        for _ in range(c.max_seiten):
            if not url or url in seen:
                break
            seen.add(url)
            html = get_html(url)
            jobs += extract.parse_html(html, url, *sel)
            url = extract.next_page_url(html, url, c.weiter_selektor) if c.weiter_selektor else ""
    return extract.dedupe(jobs)


def fetch_company(c: Company, client: Client, browser: Browser) -> FetchResult:
    res = FetchResult()
    clean_run = False  # eine Methode lief fehlerfrei, lieferte aber evtl. 0

    def attempt(name: str, fn) -> bool:
        nonlocal clean_run
        try:
            jobs = fn()
        except Exception as e:  # Netzwerk, Parser, robots ...
            res.errors.append(f"{name}: {type(e).__name__}: {e}"[:300])
            return False
        clean_run = True
        if jobs:
            res.jobs, res.method = jobs, name
            return True
        return False

    if c.feed_url and attempt("feed", lambda: extract.parse_feed(client.get(c.feed_url).text, c.feed_url)):
        return res
    if c.ats_typ and c.ats_kennung and attempt(f"ats:{c.ats_typ}", lambda: fetch_ats(client, c.ats_typ, c.ats_kennung)):
        return res
    if c.urls:
        if c.browser != "ja" and not c.klick_selektor and attempt("html", lambda: _crawl(c, lambda u: client.get(u).text)):
            return res

        if c.browser != "nein":
            def render(u: str) -> str:
                if not client.allowed(u):
                    raise PermissionError(f"robots.txt verbietet Abruf: {u}")
                client.pause(u)
                return browser.render(u)
            def klicken() -> list[RawJob]:
                jobs: list[RawJob] = []
                for u in c.urls:
                    if not client.allowed(u):
                        raise PermissionError(f"robots.txt verbietet Abruf: {u}")
                    client.pause(u)
                    for html in browser.render_klick(u, c.klick_selektor, c.max_seiten):
                        jobs += extract.parse_html(html, u, c.css_selektor, c.css_titel, c.css_ort)
                return extract.dedupe(jobs)
            if attempt("browser", klicken if c.klick_selektor else lambda: _crawl(c, render)):
                return res
    if clean_run:
        res.method = "leer"
    return res
