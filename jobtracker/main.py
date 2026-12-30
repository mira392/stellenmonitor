"""Kommandozeile: `python -m jobtracker run | rescore | report | guard`."""
from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import yaml

from .browser import Browser
from .companies import load_companies
from . import details
from .config import APPLICATIONS_DIR, COMPANIES_FILE, DATA_DIR, REPORT_DIR, SITE_DIR, load_yaml
from .fetch import fetch_company
from .gehalt import Gehalt
from .geo import Locator
from .http import Client
from .report import applications, company_regions, write_report
from .scoring import Scorer
from .store import job_id, load_json, merge_company, open_count, save_json, strip_search_term, today_str

MAX_DETAILS = 300     # Anzeigen pro Lauf; neue zuerst, der Rest folgt in späteren Läufen
JOBS = DATA_DIR / "jobs.json"
STATUS = DATA_DIR / "status.json"
SCHEDULE_HOURS = {7, 8, 14, 15}   # Berliner Ortszeit (+1 h Cron-Verzögerung)
MIN_GAP_HOURS = 5


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def gha_output(key: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{key}={value}\n")


def cmd_guard(force: bool) -> int:
    """Entscheidet, ob ein geplanter Lauf wirklich stattfinden soll (Sommer-/Winterzeit, Duplikate)."""
    local = now_utc().astimezone(ZoneInfo("Europe/Berlin"))
    status = load_json(STATUS, {})
    last = status.get("_meta", {}).get("last_run")
    recent = bool(last) and now_utc() - datetime.fromisoformat(last) < timedelta(hours=MIN_GAP_HOURS)
    run = force or (local.hour in SCHEDULE_HOURS and not recent)
    print(f"Berlin {local:%H:%M}, letzter Lauf {last}, -> {'LAUF' if run else 'ÜBERSPRUNGEN'}")
    gha_output("run", "true" if run else "false")
    return 0


def enrich(job: dict, scorer: Scorer, locator: Locator, hint: str, gehalt: Gehalt | None = None) -> dict | None:
    """Berechnet Passung und Ortsstufe; None, wenn der Titel ausgeschlossen ist."""
    if scorer.is_excluded(job["title"]):
        return None
    desc = job.get("desc") or {}
    points, fit, hits = scorer.score(job["title"], desc.get("bonus", 0), desc.get("profil", ""))
    hits = hits + [f"Anzeige: {h}" for h in desc.get("hits", [])]
    label = {"studium": "Studium + Berufserfahrung", "ausbildung": "nur Ausbildung verlangt"}.get(desc.get("profil"))
    if label:
        hits.append(f"Anzeige: {label}")
    loc = locator.analyze(job["location"], job["title"], hint)
    # Alter ab Veröffentlichung; nennt die Quelle kein Datum, ab dem ersten Fund
    since = job.get("posted") or job.get("first_seen")
    old = bool(scorer.max_alter and since and (date.today() - date.fromisoformat(since)).days > scorer.max_alter)
    if old:
        fit, hits = "niedrig", hits + ["älter als 2 Monate"]
    pay = None
    if gehalt and fit != "niedrig":
        pay = gehalt.fuer(job["title"], job["location"].strip() or hint, bool(loc.cities),
                           job.get("gehalt_anzeige", ""), job["company"])
    return {
        **job, **({"gehalt": pay} if pay else {}),
        "score": points, "fit": fit, "hits": hits, "old": old,
        "rollen": scorer.roles(job["title"]),
        "loc_tier": loc.tier, "remote": loc.remote, "loc_known": loc.known,
        "distance_km": loc.distance_km,
    }


_DACH = re.compile(r"germany|deutschland|austria|österreich|oesterreich|switzerland|schweiz|suisse", re.I)
_MULTI = re.compile(r"mehrere standorte|multiple locations|various locations", re.I)


def relevant_unresolved(text: str) -> bool:
    """Nur Orte melden, die in D/A/CH liegen könnten (oder ohne Länderangabe sind)."""
    if not text or _MULTI.search(text):
        return False
    return bool(_DACH.search(text)) or "," not in text


def write_outputs(store: dict, status: dict, scorer: Scorer, locator: Locator, hints: dict[str, str]) -> None:
    gehalt = Gehalt(load_yaml("gehalt.yml"))
    jobs = []
    unresolved: dict[str, int] = {}
    for jid, j in store.items():
        e = enrich({"id": jid, **j}, scorer, locator, hints.get(j["company"], ""), gehalt)
        if e:
            jobs.append(e)
            if j["status"] == "offen" and e["loc_known"] and not e["remote"] and e["distance_km"] is None:
                text = j["location"].strip() or hints.get(j["company"], "")
                if relevant_unresolved(text) and not locator.is_ignored(text):
                    unresolved[text] = unresolved.get(text, 0) + 1
    # Orte, die nicht in config/locations.yml stehen (dort ergänzen, damit der Umkreis stimmt)
    meta = dict(status.get("_meta", {}))
    meta["unresolved_locations"] = dict(sorted(unresolved.items(), key=lambda kv: -kv[1])[:40])
    status = {**status, "_meta": meta}
    jobs.sort(key=lambda j: (j["first_seen"], j["id"]), reverse=True)
    out = {"generated_at": now_utc().isoformat(timespec="seconds"),
           "radius_km": round(locator.radius), "jobs": jobs,
           "synonyme": {name: [r.label for r in rules] for name, (_, rules) in scorer.rollen.items()}}
    save_json(JOBS, store)
    (SITE_DIR / "data").mkdir(parents=True, exist_ok=True)
    save_json(SITE_DIR / "data" / "jobs.json", out)
    save_json(STATUS, status)
    save_json(SITE_DIR / "data" / "status.json", status)


def manual_firms(entries: list[dict], status: dict) -> list[tuple[str, str, str]]:
    """(Firma, Link, Grund) für alles, was das Tool nicht oder zuletzt erfolglos abgerufen hat."""
    out = []
    for e in entries:
        inactive = str(e.get("aktiv", "ja")).lower() in ("nein", "false")
        if not inactive and not status.get(e["name"], {}).get("error"):
            continue
        url = e.get("karriereseite_url") or e.get("feed_url") or ""
        url = url[0] if isinstance(url, list) else url
        if not url and e.get("ats_typ") == "workday":
            tenant, wd, site = str(e["ats_kennung"]).split("?")[0].split("/")[:3]
            url = f"https://{tenant}.{wd}.myworkdayjobs.com/{site}"
        why = (e.get("notiz") or "wird nicht abgerufen") if inactive else "letzter Abruf fehlgeschlagen"
        out.append((e["name"], url, why))
    return out


def cmd_report() -> int:
    """Schreibt Karte und Regionsseiten in den Ordner Stellenangebote, ohne Abruf."""
    data = load_json(SITE_DIR / "data" / "jobs.json", None)
    if not data:
        print("Keine Daten vorhanden - erst 'run' ausführen.")
        return 1
    # auch inaktive Firmen: ihre Stellen können noch im Bestand sein
    firmen = COMPANIES_FILE.read_text(encoding="utf-8-sig")
    entries = yaml.safe_load(firmen)["firmen"]
    hints = {e["name"]: e.get("standort_hinweis") or "" for e in entries}
    n = write_report(REPORT_DIR, data, load_yaml("regions.yml")["regionen"],
                     Locator(load_yaml("locations.yml")), hints, company_regions(firmen),
                     manual_firms(entries, load_json(STATUS, {})), applications(APPLICATIONS_DIR))
    print(f"{n} offene Stellen nach Regionen in {REPORT_DIR} geschrieben.")
    return 0


def cmd_run(only: str | None, no_browser: bool) -> int:
    scorer = Scorer(load_yaml("keywords.yml"), load_yaml("exclusions.yml"), load_yaml("synonyme.yml"))
    locator = Locator(load_yaml("locations.yml"))
    companies, warnings = load_companies(COMPANIES_FILE)
    for w in warnings:
        print("WARNUNG:", w)
    hints = {c.name: c.standort_hinweis for c in companies}
    if only:
        companies = [c for c in companies if c.name.lower() == only.lower()]
    store = load_json(JOBS, {})
    status = load_json(STATUS, {})
    today = today_str()

    client = Client()
    ok = failed = 0
    with Browser(enabled=not no_browser) as browser:
        for c in companies:
            print(f"-> {c.name}", flush=True)
            res = fetch_company(c, client, browser)
            entry = status.get(c.name, {})
            entry.update(last_run=now_utc().isoformat(timespec="seconds"), method=res.method,
                         error="; ".join(res.errors)[:500], warning="")
            if not res.ok:
                failed += 1
                entry["error"] = entry["error"] or "Kein Abrufweg verfügbar"
                entry["count"] = None   # keine veraltete Anzahl anzeigen
                print("   FEHLER:", entry["error"])
            else:
                found = []
                for r in res.jobs:
                    if scorer.is_excluded(r.title):
                        continue
                    found.append({"id": job_id(c.name, r.url), "title": r.title,
                                  "location": r.location, "url": strip_search_term(r.url), "posted": r.posted})
                previously_open = open_count(store, c.name)
                if not found and previously_open:
                    entry["warning"] = (f"0 Stellen gefunden, vorher {previously_open} offen - "
                                        "nichts geschlossen (Seite geändert?)")
                    print("   WARNUNG:", entry["warning"])
                else:
                    baseline = "last_success" not in entry
                    stats = merge_company(store, c.name, found, today, baseline)
                    print(f"   {len(found)} Stellen ({res.method}), neu {stats['new']}, geschlossen {stats['closed']}")
                entry["last_success"] = now_utc().isoformat(timespec="seconds")
                entry["count"] = len(found)
                ok += 1
            status[c.name] = entry
            # Zwischenstand sichern, falls der Lauf später abbricht
            write_outputs(store, {**status, "_meta": status.get("_meta", {})}, scorer, locator, hints)

        ids = details.candidates(store, scorer, locator, hints, alle=True)
        if only:
            ids = [i for i in ids if store[i]["company"].lower() == only.lower()]
        ids.sort(key=lambda i: bool(store[i].get("baseline")))
        ids = ids[:MAX_DETAILS]
        if ids:
            read, unread = details.check(store, ids, scorer, client, browser)
            print(f"Beschreibungen: {read} gelesen, {unread} nicht geöffnet")

    status["_meta"] = {"last_run": now_utc().isoformat(timespec="seconds"), "ok": ok, "failed": failed}
    write_outputs(store, status, scorer, locator, hints)
    print(f"Fertig: {ok} Firmen ok, {failed} mit Fehler, {len(store)} Stellen im Bestand.")
    cmd_report()
    return 0


def cmd_details(alle: bool, limit: int | None, no_browser: bool) -> int:
    """Lädt Beschreibungen nach (ohne neuen Stellenabruf) und bewertet neu."""
    scorer = Scorer(load_yaml("keywords.yml"), load_yaml("exclusions.yml"), load_yaml("synonyme.yml"))
    locator = Locator(load_yaml("locations.yml"))
    companies, _ = load_companies(COMPANIES_FILE)
    hints = {c.name: c.standort_hinweis for c in companies}
    store = load_json(JOBS, {})
    ids = details.candidates(store, scorer, locator, hints, alle)[:limit]
    print(f"{len(ids)} Anzeigen werden geprüft ...", flush=True)
    with Browser(enabled=not no_browser) as browser:
        read, unread = details.check(store, ids, scorer, Client(), browser)
    print(f"Beschreibungen: {read} gelesen, {unread} nicht geöffnet")
    write_outputs(store, load_json(STATUS, {}), scorer, locator, hints)
    return cmd_report()


def cmd_rescore() -> int:
    """Berechnet Passung/Ortsstufe neu (z. B. nach Änderung der Konfiguration), ohne Abruf."""
    scorer = Scorer(load_yaml("keywords.yml"), load_yaml("exclusions.yml"), load_yaml("synonyme.yml"))
    locator = Locator(load_yaml("locations.yml"))
    companies, _ = load_companies(COMPANIES_FILE)
    write_outputs(load_json(JOBS, {}), load_json(STATUS, {}), scorer, locator,
                  {c.name: c.standort_hinweis for c in companies})
    print("Neu berechnet.")
    cmd_report()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jobtracker")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="Karriereseiten abrufen und Website-Daten schreiben")
    r.add_argument("--only", help="nur diese Firma (Name wie in firmen.yml)")
    r.add_argument("--no-browser", action="store_true", help="Playwright nicht verwenden")
    g = sub.add_parser("guard", help="Prüft, ob ein geplanter Lauf stattfinden soll")
    g.add_argument("--force", action="store_true")
    sub.add_parser("rescore", help="Passung neu berechnen, ohne Abruf")
    sub.add_parser("report", help="Karte und Regionsseiten in Stellenangebote/ schreiben")
    d = sub.add_parser("details", help="Stellenbeschreibungen der Wunschregionen prüfen")
    d.add_argument("--alle", action="store_true", help="auch ältere Stellen, nicht nur neue")
    d.add_argument("--limit", type=int, help="höchstens so viele Anzeigen")
    d.add_argument("--no-browser", action="store_true", help="Playwright nicht verwenden")
    a = ap.parse_args(argv)
    if a.cmd == "details":
        return cmd_details(a.alle, a.limit, a.no_browser)
    if a.cmd == "guard":
        return cmd_guard(a.force)
    if a.cmd == "rescore":
        return cmd_rescore()
    if a.cmd == "report":
        return cmd_report()
    return cmd_run(a.only, a.no_browser)


if __name__ == "__main__":
    sys.exit(main())

