"""Höflicher HTTP-Client: robots.txt, Pausen pro Host, Größenlimit, Retries."""
from __future__ import annotations

import random
import time
import urllib.robotparser
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import USER_AGENT

MAX_BYTES = 8 * 1024 * 1024


class BlockedByRobots(Exception):
    pass


class Client:
    def __init__(self, delay: tuple[float, float] = (2.0, 4.0), timeout: int = 30):
        self.delay = delay
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "de,en;q=0.8"})
        # allowed_methods=None: auch POST wiederholen (nur lesende Abfragen, z. B. Workday-Suche)
        retry = Retry(total=3, backoff_factor=5, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=None, respect_retry_after_header=True)
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.mount("http://", HTTPAdapter(max_retries=retry))
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def _wait(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            gap = random.uniform(*self.delay)
            sleep = last + gap - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
        self._last[host] = time.monotonic()

    def pause(self, url: str) -> None:
        """Wartezeit pro Host einhalten (für Abrufe, die nicht über get() laufen, z. B. Browser)."""
        self._wait(urlparse(url).netloc)

    def allowed(self, url: str) -> bool:
        p = urlparse(url)
        host = p.netloc
        if host not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            robots_url = f"{p.scheme}://{host}/robots.txt"
            try:
                self._wait(host)
                r = self.session.get(robots_url, timeout=self.timeout)
                if r.status_code >= 500:
                    rp = None          # Server kaputt: vorsichtshalber nicht abrufen
                elif r.status_code >= 400:
                    rp.parse([])       # keine robots.txt: alles erlaubt
                else:
                    rp.parse(r.text.splitlines())
            except requests.RequestException:
                rp = None
            self._robots[host] = rp
        rp = self._robots[host]
        return bool(rp and rp.can_fetch(USER_AGENT, url))

    def get(self, url: str, check_robots: bool = True, **kw) -> requests.Response:
        return self._request("GET", url, check_robots, **kw)

    def post_json(self, url: str, payload: dict, check_robots: bool = False) -> requests.Response:
        """POST mit JSON-Körper (für öffentliche Stellen-APIs wie Workday)."""
        return self._request("POST", url, check_robots, json=payload)

    def _request(self, method: str, url: str, check_robots: bool, **kw) -> requests.Response:
        if check_robots and not self.allowed(url):
            raise BlockedByRobots(f"robots.txt verbietet oder verhindert Abruf: {url}")
        self._wait(urlparse(url).netloc)
        r = self.session.request(method, url, timeout=self.timeout, stream=True, **kw)
        r.raise_for_status()
        buf = bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf) > MAX_BYTES:
                raise ValueError("Antwort zu groß (>8 MB)")
        r._content = bytes(buf)
        if "charset" not in r.headers.get("content-type", "").lower():
            try:                       # ohne Angabe nimmt requests Latin-1 an, das zerlegt Umlaute
                r._content.decode("utf-8")
                r.encoding = "utf-8"
            except UnicodeDecodeError:
                pass
        return r
