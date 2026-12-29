"""Stellenbeschreibung laden und auf Merkmale prüfen (nur Wunschregionen).

Gespeichert werden nur Ergebnis, Treffer und ein genanntes Jahresgehalt, nie der Anzeigentext.
"""
from __future__ import annotations

import json
from itertools import zip_longest
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .gehalt import aus_anzeige

MIN_CHARS = 600       # weniger Text = Seite nicht richtig geladen (JavaScript, Cookie-Sperre)
MAX_VERSUCHE = 2


def _ld_description(soup: BeautifulSoup) -> str:
    """Beschreibung aus den strukturierten Daten (schema.org JobPosting), falls vorhanden."""
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except ValueError:
            continue
        todo = [data]
        while todo:
            d = todo.pop()
            if isinstance(d, list):
                todo += d
            elif isinstance(d, dict):
                if d.get("@type") == "JobPosting" and isinstance(d.get("description"), str):
                    return BeautifulSoup(d["description"], "html.parser").get_text(" ", strip=True)
                todo += list(d.values())
    return ""


def page_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    text = _ld_description(soup)
    if len(text) >= MIN_CHARS:
        return text
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "noscript"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article")
    text = main.get_text(" ", strip=True) if main else ""
    if len(text) < MIN_CHARS:
        text = (soup.body or soup).get_text(" ", strip=True)
    return text


def load_description(url: str, client, browser) -> str:
    """Text der Anzeige; wirft eine Ausnahme, wenn sie sich nicht öffnen lässt."""
    r = client.get(url)                      # hält robots.txt und Pausen ein
    text = page_text(r.text)
    if len(text) < MIN_CHARS and browser.enabled:
        client.pause(url)
        text = page_text(browser.render(url))
    if len(text) < MIN_CHARS:
        raise ValueError("Seite ohne lesbaren Text")
    return text


def candidates(store: dict, scorer, locator, hints: dict, alle: bool) -> list[str]:
    """Offene Stellen in den Wunschregionen ohne Ergebnis; ohne `alle` nur neue. Je Server abwechselnd."""
    hosts: dict[str, list[str]] = {}
    for jid, j in sorted(store.items(), key=lambda kv: kv[1]["first_seen"], reverse=True):
        desc = j.get("desc") or {}
        if (j["status"] != "offen" or desc.get("ok") or desc.get("versuche", 0) >= MAX_VERSUCHE
                or (j.get("baseline") and not alle) or scorer.is_excluded(j["title"])):
            continue
        if not locator.analyze(j["location"], j["title"], hints.get(j["company"], "")).tier:
            continue
        hosts.setdefault(urlsplit(j["url"]).netloc, []).append(jid)
    return [jid for group in zip_longest(*hosts.values()) for jid in group if jid]


def check(store: dict, ids: list[str], scorer, client, browser) -> tuple[int, int]:
    """Prüft die Stellen und trägt `desc` ein. Gibt (gelesen, nicht geöffnet) zurück."""
    ok = failed = 0
    blocked: set[str] = set()                # Server, die wegen zu vieler Anfragen abweisen
    for jid in ids:
        j = store[jid]
        host = urlsplit(j["url"]).netloc
        tries = (j.get("desc") or {}).get("versuche", 0)
        try:
            if host in blocked:
                j["desc"] = {"ok": False, "versuche": tries, "fehler": "Server gesperrt (429)"}
                failed += 1
                continue
            text = load_description(j["url"], client, browser)
            bonus, hits = scorer.score_description(text)
            j["desc"] = {"ok": True, "bonus": bonus, "hits": hits, "profil": scorer.profile(text)}
            if pay := aus_anzeige(text):
                j["gehalt_anzeige"] = pay
            ok += 1
        except Exception as e:               # eine kaputte Anzeige darf den Lauf nicht abbrechen
            if "429" in str(e):
                blocked.add(host)
            j["desc"] = {"ok": False, "versuche": tries + 1, "fehler": f"{type(e).__name__}: {e}"[:200]}
            failed += 1
    return ok, failed
