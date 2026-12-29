"""Zustand: Stellenbestand mit Verlauf (erstmals/zuletzt gesehen, geschlossen)."""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def strip_search_term(url: str) -> str:
    """Entfernt das Suchwort (?keyword=...) aus dem Stellenlink, sonst zählt jede Suche als eigene Stelle."""
    p = urlsplit(url)
    query = parse_qsl(p.query, keep_blank_values=True)
    if not any(k == "keyword" for k, _ in query):
        return url
    return urlunsplit(p._replace(query=urlencode([(k, v) for k, v in query if k != "keyword"])))


def job_id(company: str, url: str) -> str:
    p = urlsplit(strip_search_term(url))
    canon = urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), p.query, ""))
    return hashlib.sha1(f"{company.lower()}|{canon}".encode()).hexdigest()[:16]


def load_json(path: Path, default):
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def merge_company(store: dict, company: str, found: list[dict], today: str, baseline: bool) -> dict:
    """Führt die gefundenen Stellen einer Firma in den Bestand ein.

    found: Dicts mit id, title, location, url. Gibt Zähler zurück.
    baseline: erster Lauf der Firma -> Stellen gelten nicht als "neu".
    """
    stats = {"new": 0, "closed": 0, "reopened": 0}
    seen_ids = set()
    for f in found:
        jid = f["id"]
        seen_ids.add(jid)
        cur = store.get(jid)
        if cur is None:
            store[jid] = {
                "company": company, "title": f["title"], "location": f["location"], "url": f["url"],
                "first_seen": today, "last_seen": today, "status": "offen", "baseline": baseline,
            }
            if f.get("posted"):
                store[jid]["posted"] = f["posted"]
            stats["new"] += 1
        else:
            cur.update(title=f["title"], location=f["location"], url=f["url"], last_seen=today)
            if f.get("posted"):
                cur["posted"] = f["posted"]
            if cur["status"] == "geschlossen":
                cur["status"] = "offen"
                cur.pop("closed_at", None)
                stats["reopened"] += 1
    for jid, j in store.items():
        if j["company"] == company and j["status"] == "offen" and jid not in seen_ids:
            j["status"] = "geschlossen"
            j["closed_at"] = today
            stats["closed"] += 1
    return stats


def open_count(store: dict, company: str) -> int:
    return sum(1 for j in store.values() if j["company"] == company and j["status"] == "offen")


def today_str(tz: str = "Europe/Berlin") -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(tz)).date().isoformat()
