"""Playwright (Headless-Chromium) für Seiten, die per JavaScript laden."""
from __future__ import annotations

from . import USER_AGENT


class Browser:
    """Startet Chromium erst beim ersten Gebrauch; mit `with` verwenden."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._pw = None
        self._browser = None
        self.unavailable_reason = ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    def _start(self) -> bool:
        if self._browser:
            return True
        if self.unavailable_reason:
            return False
        try:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch()
            return True
        except Exception as e:  # Playwright/Chromium nicht installiert
            self.unavailable_reason = f"Browser nicht verfügbar: {e}"
            return False

    def render(self, url: str) -> str:
        if not self.enabled:
            raise RuntimeError("Browser-Abruf deaktiviert (--no-browser)")
        if not self._start():
            raise RuntimeError(self.unavailable_reason)
        ctx = self._browser.new_context(user_agent=USER_AGENT, locale="de-DE")
        try:
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:  # manche Seiten (z. B. db.jobs) werden nie ruhig
                pass
            page.wait_for_timeout(1500)
            return page.content()
        finally:
            ctx.close()
