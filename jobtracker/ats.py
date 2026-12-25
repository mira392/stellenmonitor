"""Bekannte Bewerbersysteme mit öffentlicher Stellen-Schnittstelle."""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qsl, quote, unquote

from . import extract
from .http import Client
from .models import RawJob

TOKEN_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
WORKDAY_RE = re.compile(r"^([A-Za-z0-9_-]{1,60})/(wd\d{1,3})/([A-Za-z0-9_-]{1,80})$")
SUPPORTED = ("greenhouse", "lever", "personio", "smartrecruiters", "recruitee", "workday", "successfactors-sitemap", "phenom", "b-ite")
WORKDAY_PAGE = 20      # Workday liefert höchstens 20 pro Anfrage
WORKDAY_MAX = 3000


def _workday(client: Client, token: str) -> list[RawJob]:
    """token = 'mandant/wdN/seite', z. B. 'datev/wd3/Datev_Careers'; optional mit Suchtext '...?q=Haßfurt'."""
    token, _, search = token.partition("?q=")
    m = WORKDAY_RE.match(token)
    if not m:
        raise ValueError("Workday-Kennung muss 'mandant/wdN/seite' lauten, z. B. datev/wd3/Datev_Careers")
    tenant, wd, site = m.groups()
    base = f"https://{tenant}.{wd}.myworkdayjobs.com"
    out: list[RawJob] = []
    offset, total = 0, None
    while True:
        data = client.post_json(
            f"{base}/wday/cxs/{tenant}/{site}/jobs",
            {"appliedFacets": {}, "limit": WORKDAY_PAGE, "offset": offset, "searchText": search},
        ).json()
        if total is None:
            total = int(data.get("total", 0))   # nur auf der ersten Seite gesetzt
        postings = data.get("jobPostings", [])
        for p in postings:
            if p.get("title") and p.get("externalPath"):
                loc = extract._clean(p.get("locationsText"))
                if re.fullmatch(r"\d+ (Standorte|Locations)", loc):   # dann den Hauptort aus dem Pfad '/job/Ort/...' nehmen
                    parts = p["externalPath"].split("/")
                    loc = f"{unquote(parts[2]).replace('-', ' ')} ({loc})" if len(parts) > 3 else loc
                out.append(RawJob(extract._clean(p["title"]), loc, f"{base}/de-DE/{site}{p['externalPath']}"))
        offset += WORKDAY_PAGE
        if not postings or offset >= total or offset >= WORKDAY_MAX:
            return out


_PLZ_END = re.compile(r"^(.*)-(\d{4,5})$")
_CITY_PREFIX = {"Bad", "St_", "Sankt", "Neu", "Alt", "Groß", "Klein", "Ober", "Unter"}


def parse_sf_slug(slug: str) -> tuple[str, str]:
    """SuccessFactors-Sitemap-Pfad 'Stadt-Titel-mit-Bindestrichen-PLZ' -> (Titel, Ort).

    Lossy: Leerzeichen und Bindestriche im Titel sind im Pfad nicht unterscheidbar,
    daher werden alle Bindestriche zu Leerzeichen. Ort nur, wenn eine PLZ am Ende steht.
    """
    slug = unquote(slug)
    m = _PLZ_END.match(slug)
    if m and not (len(m.group(2)) == 4 and 2020 <= int(m.group(2)) <= 2040):  # 4 Ziffern: PLZ (AT/CH) oder Jahr
        rest, _plz = m.groups()
        parts = rest.split("-")
        n = 2 if parts[0] in _CITY_PREFIX and len(parts) > 2 else 1   # "Bad-Hersfeld", "St_-Pölten"
        city, title = " ".join(parts[:n]).replace("_", "."), "-".join(parts[n:])
        if title:
            return extract._clean(title.replace("-", " ").replace("_", " ")), city.replace("..", ".")
    title = slug.replace("-", " ").replace("_", " ")
    loc = re.search(r"(?:am Standort|based in|in)\s+([A-ZÄÖÜ][\wäöüß]+)", title)
    return extract._clean(title), loc.group(1) if loc else ""


def _sf_sitemap(client: Client, host: str) -> list[RawJob]:
    """Stellen aus der sitemap.xml einer SuccessFactors-Karriereseite (host = 'jobs.firma.de').

    Mit 'jobs.firma.de/Germany' nur Stellen unter diesem Länderpfad.
    """
    host, _, country = host.partition("/")
    root = extract.ET.fromstring(client.get(f"https://{host}/sitemap.xml", check_robots=False).content)
    prefix = re.escape(country) + "/" if country else ""
    seen: set[str] = set()
    out: list[RawJob] = []
    for el in root.iter():
        if not (isinstance(el.tag, str) and el.tag.endswith("loc") and el.text):
            continue
        url = el.text.strip()
        m = re.match(rf"^https://{re.escape(host)}/{prefix}job/([^/]+)/([^/]+)/?$", url)
        if not m or m.group(2) in seen:
            continue
        seen.add(m.group(2))
        title, loc = parse_sf_slug(m.group(1))
        out.append(RawJob(title, loc, url))
    return out


BITE_RE = re.compile(r"^[0-9a-f]{40}$")


def _bite(client: Client, key: str) -> list[RawJob]:
    """b-ite-Stellenliste; key = 40-stelliger Schlüssel, den die Karriereseite mitschickt."""
    if not BITE_RE.match(key):
        raise ValueError("b-ite-Kennung muss aus 40 Hex-Zeichen bestehen")
    data = client.post_json("https://jobs.b-ite.com/api/v1/postings/search",
                            {"key": key, "channel": 0, "locale": "de", "page": {"offset": 0, "num": 1000}, "filter": {}}).json()
    return [RawJob(extract._clean(p["title"]), extract._clean(p.get("jobSite")), p["url"], extract.date_from(p))
            for p in data.get("jobPostings", []) if p.get("title") and str(p.get("url", "")).startswith("https://")]


PHENOM_RE = re.compile(r"^[A-Za-z0-9.-]{1,80}(/[A-Za-z]{2,10}){2}$")
PHENOM_MARK = '"eagerLoadRefineSearch":'
PHENOM_MAX = 3000


def _phenom_jobs(postings: list, base: str) -> list[RawJob]:
    out = []
    for p in postings:
        if p.get("title") and p.get("jobId"):
            loc = "; ".join(p.get("multi_location") or []) or p.get("location")
            out.append(RawJob(extract._clean(p["title"]), extract._clean(loc), f"{base}/job/{p['jobId']}", extract.date_from(p)))
    return out


def parse_phenom(html: str, base: str) -> tuple[list[RawJob], int, int]:
    """Stellen aus den in die Suchseite eingebetteten Daten -> (Stellen, Anzahl auf der Seite, Gesamtzahl)."""
    i = html.find(PHENOM_MARK)
    if i < 0:
        raise ValueError("Keine Stellendaten in der Seite gefunden (Aufbau geändert?)")
    data, _ = json.JSONDecoder().raw_decode(html[i + len(PHENOM_MARK):].lstrip())
    postings = data["data"]["jobs"]
    return _phenom_jobs(postings, base), len(postings), int(data.get("totalHits", 0))


def _phenom_country(client: Client, base: str, country: str) -> list[RawJob]:
    """Nur ein Land: Such-Schnittstelle der Seite mit Länderfilter, 100 Stellen pro Anfrage."""
    host = base.split("/")[2]
    land, sprache = base.split("/")[3:5]
    out: list[RawJob] = []
    offset = 0
    while True:
        payload = {"ddoKey": "refineSearch", "pageName": "search-results", "lang": f"{sprache}_{land}",
                   "country": land, "from": offset, "size": 100, "jobs": True, "counts": True,
                   "keywords": "", "global": True, "selected_fields": {"country": [country]}}
        res = client.post_json(f"https://{host}/widgets", payload, check_robots=True).json()["refineSearch"]
        postings = res["data"]["jobs"]
        out += _phenom_jobs(postings, base)
        offset += len(postings)
        if not postings or offset >= int(res.get("totalHits", 0)) or offset >= PHENOM_MAX:
            return extract.dedupe(out)


def _phenom(client: Client, token: str) -> list[RawJob]:
    """token = 'host/land/sprache', optional mit Länderfilter: '.../global/en?country=Germany'."""
    token, _, country = token.partition("?country=")
    if not PHENOM_RE.match(token):
        raise ValueError("Phenom-Kennung muss 'host/land/sprache' lauten")
    base = f"https://{token}"
    if country:
        return _phenom_country(client, base, country)
    out: list[RawJob] = []
    offset = 0
    while True:
        jobs, count, total = parse_phenom(client.get(f"{base}/search-results?from={offset}&s=1").text, base)
        out += jobs
        offset += count
        if not count or offset >= total or offset >= PHENOM_MAX:
            return extract.dedupe(out)


def fetch_ats(client: Client, typ: str, token: str) -> list[RawJob]:
    if typ not in SUPPORTED:
        raise ValueError(f"ats_typ '{typ}' unbekannt (erlaubt: {', '.join(SUPPORTED)})")
    if typ == "workday":
        return _workday(client, token)
    if typ == "b-ite":
        return _bite(client, token)
    if typ == "phenom":
        return _phenom(client, token)
    query = ""
    if typ == "smartrecruiters":   # optionaler Filter: 'Firma?country=de&city=Nürnberg'
        token, _, filt = token.partition("?")
        query = "".join(f"&{k}={quote(v)}" for k, v in parse_qsl(filt) if k in ("country", "city"))
    if typ == "successfactors-sitemap":
        host, _, country = token.partition("/")
        if not TOKEN_RE.match(host) or (country and not TOKEN_RE.match(country)):
            raise ValueError(f"ats_kennung '{token}' ungültig")
        return _sf_sitemap(client, token)
    if not TOKEN_RE.match(token):
        raise ValueError(f"ats_kennung '{token}' ungültig")
    # Öffentliche API-Endpunkte der Anbieter: kein robots-Check nötig (keine HTML-Seiten)
    get = lambda url: client.get(url, check_robots=False)

    if typ == "greenhouse":
        data = get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs").json()
        return [RawJob(extract._clean(j.get("title")), extract._loc_str(j.get("location")), j["absolute_url"],
                       extract.date_from(j))
                for j in data.get("jobs", []) if j.get("absolute_url") and j.get("title")]

    if typ == "lever":
        data = get(f"https://api.lever.co/v0/postings/{token}?mode=json").json()
        return [RawJob(extract._clean(j.get("text")), extract._loc_str((j.get("categories") or {}).get("location")),
                       j["hostedUrl"], extract.date_from(j)) for j in data if j.get("hostedUrl") and j.get("text")]

    if typ == "recruitee":
        data = get(f"https://{token}.recruitee.com/api/offers/").json()
        out = []
        for j in data.get("offers", []):
            loc = ", ".join(x for x in (j.get("city"), j.get("country")) if x)
            if j.get("careers_url") and j.get("title"):
                out.append(RawJob(extract._clean(j["title"]), loc, j["careers_url"], extract.date_from(j)))
        return out

    if typ == "personio":
        xml = get(f"https://{token}.jobs.personio.de/xml").content   # Bytes, sonst Umlautfehler
        root = extract.ET.fromstring(xml)
        out = []
        for pos in root.iter("position"):
            f = {extract._tag(c): extract._clean(c.text) for c in pos}
            if f.get("id") and f.get("name"):
                out.append(RawJob(f["name"], f.get("office", ""), f"https://{token}.jobs.personio.de/job/{f['id']}",
                                  extract.date_from(f)))
        return out

    # smartrecruiters (paginiert)
    out, offset = [], 0
    while True:
        data = get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100&offset={offset}{query}").json()
        for j in data.get("content", []):
            loc = extract._loc_str(j.get("location"))
            out.append(RawJob(extract._clean(j.get("name")), loc, f"https://jobs.smartrecruiters.com/{token}/{j['id']}",
                              extract.date_from(j)))
        offset += 100
        if offset >= int(data.get("totalFound", 0)) or offset > 2000:
            break
    return out
