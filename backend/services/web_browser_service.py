"""
WebBrowserService — Trinitys eigener, unsichtbarer Recherche-Browser
(Feature 1 für WebResearchAgent, siehe web_research_agent.py).

Playwright-Chromium im headless-Modus: ein komplett separater Chromium-
Prozess — NICHT der echte Desktop-Browser des Nutzers, und NICHT
WindowsAgentService.open_browser() (das dort startet BEWUSST ein
sichtbares, nicht-headless Chromium für Demos/Automatisierung, siehe
dortige Docstring). Trinity surft hier im Hintergrund, ohne den Desktop
des Nutzers zu berühren oder zu stören — für Login-Sessions/Anti-Bot-
Umgehung gibt es stattdessen den "echten PC-Modus" (windows_agent.py
take_screenshot/mouse_click/keyboard_type, nur nach expliziter
Nutzer-Freigabe).

Eine Instanz = eine Browser-Session (ein Playwright-Prozess + eine
Chromium-Instanz + eine Seite), lazy gestartet beim ersten navigate().
NICHT thread-sicher (Playwright sync API) — WebResearchAgent erzeugt pro
research()-Aufruf eine eigene, kurzlebige Instanz statt eine geteilte
(siehe dortige Docstring).

Kein Absturz bei fehlendem/kaputtem Playwright oder Netzwerkfehlern
(Regel 4/10) — jede Methode gibt False/""/None statt einer Exception
zurück, `last_error` sagt grob warum.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("trinity.web_browser_service")

DEFAULT_TIMEOUT_MS = 15000


class WebBrowserService:
    def __init__(self, headless: bool = True, timeout_ms: int = DEFAULT_TIMEOUT_MS, request_filter=None):
        self.headless = headless
        self.timeout_ms = timeout_ms
        # Optional (2026-10-29, Display-Screenshots): Callable[[url], bool] — jede Anfrage der Seite (Dokument,
        # Bilder, Skripte), für die er False liefert, wird abgebrochen (z. B. Ziele im Heimnetz).
        self.request_filter = request_filter
        self._playwright = None
        self._browser = None
        self._page = None
        # Warum die letzte Aktion nichts lieferte: "deps_missing" | "launch_failed" |
        # "navigate_failed" | None (kein Fehler bisher). Rein informativ für Logs/Tests.
        self.last_error: str | None = None

    @property
    def is_open(self) -> bool:
        return self._page is not None

    # ------------------------------------------------------------------
    def _ensure_started(self) -> bool:
        if self._page is not None:
            return True
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            self.last_error = "deps_missing"
            logger.warning("Playwright nicht installiert — Recherche-Browser nicht verfügbar: %s", exc)
            return False
        try:
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=self.headless)
            self._page = self._browser.new_page()
            self._page.set_default_timeout(self.timeout_ms)
            if self.request_filter is not None:
                allowed = self.request_filter
                self._page.route("**/*", lambda route: route.continue_() if allowed(route.request.url) else route.abort())
            self.last_error = None
            return True
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein kaputter Start darf Trinity nie crashen
            self.last_error = "launch_failed"
            logger.warning("Recherche-Browser konnte nicht gestartet werden: %s", exc)
            self.close()
            return False

    # ------------------------------------------------------------------
    def navigate(self, url: str) -> bool:
        if not url or not url.strip():
            return False
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        if not self._ensure_started():
            return False
        try:
            self._page.goto(url, timeout=self.timeout_ms)
            logger.info("Recherche-Browser: %s", url)
            self.last_error = None
            return True
        except Exception as exc:  # noqa: BLE001
            self.last_error = "navigate_failed"
            logger.warning("Konnte %s nicht öffnen: %s", url, exc)
            return False

    def screenshot(self) -> bytes | None:
        if self._page is None:
            return None
        try:
            return self._page.screenshot(type="png")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Screenshot fehlgeschlagen: %s", exc)
            return None

    def click(self, x: float, y: float) -> bool:
        if self._page is None:
            return False
        try:
            self._page.mouse.click(x, y)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Klick auf (%s, %s) fehlgeschlagen: %s", x, y, exc)
            return False

    def type_text(self, text: str) -> bool:
        """Auftrag nennt diese Methode `type()` — in Python bewusst als
        `type_text()` umgesetzt: `type` ist ein eingebauter Name (das
        Typ-Objekt), eine Methode gleichen Namens würde ihn im Klassen-
        Namespace nur verdecken, ohne echten Vorteil."""
        if self._page is None or not text:
            return False
        try:
            self._page.keyboard.type(text)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Texteingabe fehlgeschlagen: %s", exc)
            return False

    def scroll(self, direction: str = "down", amount: int = 800) -> bool:
        if self._page is None:
            return False
        dy = amount if direction != "up" else -amount
        try:
            self._page.mouse.wheel(0, dy)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Scrollen fehlgeschlagen: %s", exc)
            return False

    def get_text(self) -> str:
        """Sichtbarer Text der Seite, ohne HTML-Tags (Playwrights eigenes
        `inner_text` — kein zusätzlicher HTML-Parser nötig)."""
        if self._page is None:
            return ""
        try:
            return self._page.inner_text("body")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Seitentext konnte nicht gelesen werden: %s", exc)
            return ""

    def get_links(self) -> list[dict]:
        """[{'text', 'href'}, ...] aller Links auf der Seite. Nicht im
        Auftrag der ursprünglichen 6 Methoden gelistet, aber notwendig
        ergänzt: `get_text()` liefert nur sichtbaren Fließtext OHNE
        `href`-Attribute — WebResearchAgent.research() (Auftrag Schritt 2,
        "extrahiere die Top-3-Links aus den Suchergebnissen") kann echte
        URLs sonst gar nicht bekommen."""
        if self._page is None:
            return []
        try:
            return self._page.eval_on_selector_all(
                "a[href]", "els => els.map(e => ({text: e.innerText, href: e.href}))"
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Links konnten nicht gelesen werden: %s", exc)
            return []

    def current_url(self) -> str:
        if self._page is None:
            return ""
        try:
            return self._page.url
        except Exception as exc:  # noqa: BLE001
            logger.debug("Aktuelle URL nicht lesbar: %s", exc)
            return ""

    # ------------------------------------------------------------------
    def close(self) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Browser-Schließen fehlgeschlagen: %s", exc)
        try:
            if self._playwright is not None:
                self._playwright.stop()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Playwright-Stop fehlgeschlagen: %s", exc)
        self._browser = None
        self._playwright = None
        self._page = None
