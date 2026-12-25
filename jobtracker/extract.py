"""Stellen aus JSON, XML/RSS und HTML extrahieren (nur Titel, Ort, Link)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import json
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET

from .models import RawJob

TITLE_KEYS = ("title", "name", "jobtitle", "job_title", "text", "position", "positiontitle")
URL_KEYS = ("absolute_url", "hostedurl", "applyurl", "url", "link", "joburl", "careers_url", "href", "positionuri")
LOC_KEYS = ("location", "locations", "city", "office", "joblocation", "standort", "ort", "positionlocation")


def _clean(s) -> str:
    # weiche Trennstriche u. Ä. entfernen, sonst greifen Stichworte nicht
    return re.sub(r"\s+", " ", re.sub("[\u00ad\u200b\ufeff]", "", str(s or ""))).strip()


def _http_url(u: str, base: str = "") -> str:
    u = _clean(u)
    if not u:
        return ""
    u = urljoin(base, u) if base else u
    return u.split("#", 1)[0] if urlparse(u).scheme in ("http", "https") else ""


def _loc_str(v) -> str:
    if isinstance(v, str):
        return _clean(v)
    if isinstance(v, dict):
        if isinstance(v.get("CityName"), str):   # milch & zucker (z. B. Lufthansa)
            return _clean(v["CityName"])
        parts = [v.get(k) for k in ("name", "city", "addresslocality", "region", "country")
                 if isinstance(v.get(k), str)]
        parts += [v[k] for k in v if k.lower() in ("city", "addresslocality") and isinstance(v[k], str)]
        seen: list[str] = []
        for p in parts:
            if p and p not in seen:
                seen.append(p)
        if not seen and isinstance(v.get("address"), dict):
            return _loc_str(v["address"])
        return _clean(", ".join(seen))
    if isinstance(v, list):
        return _clean("; ".join(x for x in (_loc_str(i) for i in v) if x))
    return ""


DATE_KEYS = ("dateposted", "publicationstartdate", "releaseddate", "createdat", "activatedon",
             "first_published", "published_at", "posteddate", "pubdate", "published")


def parse_date(v) -> str:
    """Datum der Veröffentlichung als JJJJ-MM-TT; leer, wenn nicht lesbar oder in der Zukunft."""
    d = None
    try:
        if isinstance(v, (int, float)):                       # Millisekunden seit 1970 (Lever)
            d = datetime.fromtimestamp(v / 1000, timezone.utc).date()
        elif isinstance(v, str) and v.strip():
            s = v.strip()
            if m := re.match(r"(\d{4})-(\d{2})-(\d{2})", s):
                d = date(*map(int, m.groups()))
            else:                                             # RSS: "Tue, 10 Nov 2026 10:00:00 GMT"
                d = parsedate_to_datetime(s).date()
    except (ValueError, TypeError, OverflowError, OSError):
        return ""
    return d.isoformat() if d and d <= date.today() else ""


def date_from(d: dict) -> str:
    low = {str(k).lower(): v for k, v in d.items()}
    return next((x for x in (parse_date(low.get(k)) for k in DATE_KEYS) if x), "")


# ---------------------------------------------------------------- JSON

def _walk_json(obj, base: str, out: list[RawJob]) -> None:
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict):
                for huelle in ("item", "MatchedObjectDescriptor"):   # Stelle steckt eine Ebene tiefer
                    if isinstance(item.get(huelle), dict):
                        item = item[huelle]
                low = {str(k).lower(): v for k, v in item.items()}
                title = next((_clean(low[k]) for k in TITLE_KEYS if isinstance(low.get(k), str) and low[k].strip()), "")
                url = next((_http_url(low[k], base) for k in URL_KEYS if isinstance(low.get(k), str) and _http_url(low[k], base)), "")
                if title and url:
                    loc = next((_loc_str(low[k]) for k in LOC_KEYS if k in low and _loc_str(low[k])), "")
                    out.append(RawJob(title, loc, url, date_from(low)))
                    continue
            _walk_json(item, base, out)
    elif isinstance(obj, dict):
        for v in obj.values():
            if isinstance(v, (list, dict)):
                _walk_json(v, base, out)


def parse_json(text: str, base: str = "") -> list[RawJob]:
    out: list[RawJob] = []
    _walk_json(json.loads(text), base, out)
    return dedupe(out)


# ---------------------------------------------------------------- XML

def _tag(el) -> str:
    return el.tag.split("}", 1)[-1].lower() if isinstance(el.tag, str) else ""


def parse_xml(text: str, base: str = "") -> list[RawJob]:
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    out: list[RawJob] = []
    for el in root.iter():
        if _tag(el) not in ("item", "entry", "job", "position"):
            continue
        fields: dict[str, str] = {}
        for ch in el:
            t = _tag(ch)
            val = _clean(ch.attrib.get("href") or ch.text or "") if t == "link" else _clean(ch.text)
            if val and t not in fields:
                fields[t] = val
        title = fields.get("title") or fields.get("name", "")
        url = _http_url(fields.get("link") or fields.get("url") or fields.get("guid", ""), base)
        loc = next((fields[k] for k in ("location", "city", "office", "standort") if k in fields), "")
        if title and url:
            out.append(RawJob(title, loc, url, date_from(fields)))
    return dedupe(out)


def parse_feed(text: str, base: str = "") -> list[RawJob]:
    """Erkennt automatisch JSON oder XML/RSS."""
    s = text.lstrip("﻿ \r\n\t")
    return parse_json(s, base) if s[:1] in "[{" else parse_xml(s, base)


# ---------------------------------------------------------------- HTML

JOB_HREF = re.compile(r"(job|stelle|stellenangebot|karriere|career|position|vacanc|opening|offer|posting)", re.I)
NOISE = re.compile(
    r"^(alle |all |mehr |more |zur |jobs?$|karriere$|careers?$|bewerben|jetzt bewerben|apply|"
    r"stellenangebote$|offene stellen$|zurück|back|login|impressum|datenschutz|cookie)", re.I)


def _jsonld_jobs(soup: BeautifulSoup, base: str) -> list[RawJob]:
    out: list[RawJob] = []

    def visit(o):
        if isinstance(o, list):
            for i in o:
                visit(i)
        elif isinstance(o, dict):
            t = o.get("@type")
            types = t if isinstance(t, list) else [t]
            if "JobPosting" in types:
                title = _clean(o.get("title"))
                url = _http_url(o.get("url") or "", base) or _http_url(base)
                loc = _loc_str(o.get("jobLocation"))
                if isinstance(o.get("jobLocation"), (dict, list)):
                    locs = o["jobLocation"] if isinstance(o["jobLocation"], list) else [o["jobLocation"]]
                    loc = "; ".join(x for x in (_loc_str((l or {}).get("address", {})) if isinstance(l, dict) else "" for l in locs) if x) or loc
                if title and url:
                    out.append(RawJob(title, loc, url, date_from(o)))
            for v in o.values():
                if isinstance(v, (list, dict)):
                    visit(v)

    for s in soup.find_all("script", type="application/ld+json"):
        try:
            visit(json.loads(s.string or s.get_text() or ""))
        except (json.JSONDecodeError, TypeError):
            continue
    return out


def _selector_jobs(soup: BeautifulSoup, base: str, sel: str, title_sel: str, loc_sel: str) -> list[RawJob]:
    out: list[RawJob] = []
    for el in soup.select(sel):
        a = el if el.name == "a" and el.get("href") else el.find("a", href=True)
        href = a["href"] if a else el.get("data-href")   # z. B. anklickbare Tabellenzeilen
        if not href:
            continue
        url = _http_url(href, base)
        for hidden in el.select("[class*=sr-only]"):   # "(öffnet in neuem Tab)" u. Ä.
            hidden.extract()
        t_el = el.select_one(title_sel) if title_sel else None
        title = _clean((t_el or a or el).get_text(" "))
        loc = _clean(el.select_one(loc_sel).get_text(" ")) if loc_sel and el.select_one(loc_sel) else ""
        if title and url:
            out.append(RawJob(title, loc, url))
    return out


SOCIAL_HOSTS = ("facebook.", "linkedin.", "twitter.", "x.com", "xing.", "whatsapp.", "instagram.",
                "youtube.", "wechat.", "weibo.", "kununu.", "glassdoor.")
SHARE_MARKS = ("share", "sharer", "display=popup", "%2f", "mailto")
TITLE_HINT = re.compile(r"\((m|f|w|d|x|gn)\s*[/|]\s*[mfwdx](\s*[/|]\s*[mfwdx])*\)|\b(m/w/d|w/m/d|f/m/d|all genders)\b", re.I)


def _heuristic_jobs(soup: BeautifulSoup, base: str) -> list[RawJob]:
    """Grobe Erkennung: Link mit stellentypischem Pfad UND Ziffer im Pfad (ID) bzw. Geschlechtsvermerk im Text.

    Für genaue Ergebnisse css_selektor in firmen.yml setzen.
    """
    out: list[RawJob] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        text = _clean(a.get_text(" "))
        if not (8 <= len(text) <= 140) or NOISE.match(text):
            continue
        url = _http_url(href, base)
        if not url or url.rstrip("/") == base.rstrip("/"):
            continue
        low = url.lower()
        if any(h in urlparse(low).netloc for h in SOCIAL_HOSTS) or any(m in low for m in SHARE_MARKS):
            continue
        path = urlparse(url).path
        if JOB_HREF.search(url) and (re.search(r"\d", path) or TITLE_HINT.search(text)):
            out.append(RawJob(text, "", url))
    return out


def next_page_url(html: str, base: str, selector: str) -> str:
    """URL des 'Weiter'-Links, leer wenn keiner da ist."""
    a = BeautifulSoup(html, "html.parser").select_one(selector)
    if a is None:
        return ""
    href = a.get("href") if a.name == "a" else (a.find("a", href=True) or {}).get("href")
    return _http_url(href or "", base)


def parse_html(html: str, base: str, css_selektor: str = "", css_titel: str = "", css_ort: str = "") -> list[RawJob]:
    soup = BeautifulSoup(html, "html.parser")
    if css_selektor:
        return dedupe(_selector_jobs(soup, base, css_selektor, css_titel, css_ort))
    jobs = _jsonld_jobs(soup, base)
    if jobs:
        return dedupe(jobs)
    return dedupe(_heuristic_jobs(soup, base))


def dedupe(jobs: list[RawJob]) -> list[RawJob]:
    seen: set[str] = set()
    out: list[RawJob] = []
    for j in jobs:
        if j.url not in seen:
            seen.add(j.url)
            out.append(j)
    return out
