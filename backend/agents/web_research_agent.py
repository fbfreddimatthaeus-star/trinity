"""
WebResearchAgent — Feature 4 des WebResearchAgent-Auftrags. Trinity
navigiert eigenständig im Web (headless, siehe web_browser_service.py),
lässt Screenshots von VisionService (LLaVA) auswerten und schreibt
Erkenntnisse in den Vault (siehe memory_service.py save_research()).

Zwei Modi (Auftrag Feature 2):
- "virtual" (Standard): WebBrowserService — Playwright-Chromium headless,
  Trinity surft im Hintergrund, der Desktop des Nutzers bleibt unberührt.
- "real": WindowsAgentService' echter PC-Modus (take_screenshot/
  mouse_click/keyboard_type/focus_browser) — steuert den ECHTEN Desktop
  mit echten Login-Sessions/Anti-Bot-Umgehung. NUR wenn der Aufrufer
  (Orchestrator.handle_research(), siehe dort) im selben Turn eine
  explizite Zustimmung erkannt hat ("nutze meinen echten Browser") — diese
  Klasse selbst prüft das NICHT, sie vertraut dem übergebenen `mode`
  bedingungslos. Kein gespeicherter Zustand: jeder Aufruf ist für sich.

Real-Modus bewusst STARK vereinfacht gegenüber dem virtuellen: er tippt
die Such-URL in die Adresszeile (Strg+L) und wertet EINEN Screenshot aus —
kein automatisches Klicken auf einzelne Ergebnis-Links (das bräuchte
visuelle Koordinaten-Erkennung, die dieser Auftrag nicht vorsieht). Der
virtuelle Modus bleibt der vollständigere, empfohlene Standardweg.

Jede öffentliche Methode gibt IMMER einen String zurück, nie eine
Exception (Regel 4/10) — Fehlschläge (Google blockiert, kein Browser,
Vision nicht eingerichtet, ...) kommen als ehrliche, kurze Chat-Antwort
zurück statt als Absturz oder stiller Leerstring.
"""
from __future__ import annotations

import logging
import re
import time
import urllib.parse

from backend.services import policy_engine
from backend.services.config import get as cfg_get
from backend.services.web_browser_service import WebBrowserService

logger = logging.getLogger("trinity.web_research_agent")

# Anti-Bot-/Sperr-Hinweise, die Google/YouTube typischerweise zeigen, wenn
# automatisierter (Playwright-)Zugriff erkannt wird — Auftrag: "YouTube
# blockiert Playwright oft", das gilt real genauso oft für Google-Suche.
_BLOCK_SIGNALS = (
    "unusual traffic", "ungewöhnlichen datenverkehr", "ungewoehnlichen datenverkehr",
    "captcha", "detected unusual", "sign in to confirm", "bestätige, dass du kein roboter",
    "our systems have detected", "recaptcha",
)
# Links, die zwar auf einer Google-Suchergebnisseite stehen, aber selbst
# keine Recherche-Quelle sind (Google-eigene Seiten, Werbe-/Tracking-Domains).
_SKIP_LINK_FRAGMENTS = ("google.com", "google.de", "gstatic.com", "schema.org", "webcache.")

_URL_RE = re.compile(r"https?://\S+")

# Fähigkeiten-Test 2026-10-28 (echt): „Recherchiere im Web, wann der Eiffelturm eröffnet wurde“ -> „Google hat die
# automatisierte Suche blockiert“. Seitdem zuerst die Text-Quellen des Lernmodus (Wikipedia-API, DuckDuckGo —
# web_search_service), Google mit Bildschirmfotos nur noch, wenn die nichts Passendes liefern. Gesucht wird mit
# Stichwörtern: der ganze Satz fand bei Wikipedia einen völlig fremden Artikel.
TEXT_SEARCH_SECONDS = 30
SOURCE_CHARS = 2500
_QUERY_STOPWORDS = {
    "wann", "wie", "was", "wer", "wo", "warum", "wieso", "weshalb", "welche", "welcher", "welches", "woher", "wohin",
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "wurde", "wurden", "ist", "sind", "war",
    "hat", "haben", "und", "oder", "mir", "mal", "bitte", "über", "zum", "zur", "von", "im", "es", "man", "kann",
    "gibt", "aktuell", "aktuellen", "neuesten", "neue", "heute", "eigentlich", "genau", "alles", "etwas",
    "what", "when", "who", "where", "why", "how", "the", "is", "are", "was", "were", "about", "latest", "new",
}


def search_terms(topic: str) -> tuple[str, list[str]]:
    """(Suchanfrage, Kern-Stichwörter): erst die Substantive („Eiffelturm“), sonst alle Inhaltswörter."""
    words = [w for w in re.findall(r"[\wäöüßÄÖÜ-]+", topic or "") if len(w) > 2 and w.lower() not in _QUERY_STOPWORDS]
    nouns = [w for w in words if w[:1].isupper()]
    return " ".join(nouns or words), [w.lower() for w in words if len(w) >= 5]


def _relevant(source: dict, core: list[str]) -> bool:
    """Handelt die Quelle überhaupt vom Thema? (ein Kern-Stichwort in Titel oder Anfang, Wortstamm 6 Zeichen)"""
    text = f"{source.get('title', '')} {str(source.get('text', ''))[:1500]}".lower()
    return not core or any(word[:6] in text for word in core)


def _looks_blocked(text: str) -> bool:
    lowered = (text or "").lower()
    return any(signal in lowered for signal in _BLOCK_SIGNALS)


def extract_url(text: str) -> str | None:
    match = _URL_RE.search(text or "")
    return match.group(0) if match else None


class WebResearchAgent:
    def __init__(self, settings: dict, vision_service=None, memory_service=None, windows_agent=None, model_router=None,
                 web_search=None):
        # Regel 9 ("jedes Feature einzeln deaktivierbar") — Standard AUS wie
        # self_dev: autonome Web-Recherche ist neu/experimentell und macht
        # echte Netzwerk-Anfragen an Google, das soll niemand ungefragt
        # einschalten (anders als vision.enabled/image_gen.enabled, die rein
        # lokal bleiben).
        self.enabled = cfg_get(settings, "web_research.enabled", False)
        self.vision_service = vision_service
        self.memory_service = memory_service
        self.windows_agent = windows_agent
        self.model_router = model_router
        self.max_links = int(cfg_get(settings, "web_research.max_links", 3))
        self.real_mode_wait_seconds = float(cfg_get(settings, "web_research.real_mode_wait_seconds", 2.0))
        self.last_collect_blocked = False  # collect_sources(): DuckDuckGo-Captcha beim letzten Versuch
        self.web_search = web_search       # WebSearchService (main.py) — ohne: nur der Google-Weg wie bisher

    # ------------------------------------------------------------------
    def save_to_vault(self, topic: str, content: str, source_urls: list[str] | None = None) -> str | None:
        if self.memory_service is None:
            return None
        return self.memory_service.save_research(topic, content, source_urls=source_urls)

    def _summarize(self, topic: str, raw_findings: str, local_only: bool = False, meta: dict | None = None) -> str:
        """Auftrag Schritt 4 ("Erkenntnisse zusammenfassen") — ein kurzer,
        eigener LLM-Aufruf statt die rohen Vision-Beschreibungen 1:1
        weiterzureichen. Ohne model_router (z.B. ältere Tests/Aufrufer)
        bleiben die rohen Funde selbst die Zusammenfassung (Regel 4)."""
        if self.model_router is None or not raw_findings.strip():
            return raw_findings
        prompt = (
            f'Thema bzw. Frage: "{topic}". Ist es eine Frage, beantworte sie im ersten Satz; fasse danach die '
            "Recherche-Funde in 2-4 knappen Sätzen zusammen. Nutze NUR Informationen aus dem Text unten, erfinde "
            f"nichts dazu.\n\n{raw_findings}"
        )
        try:
            with policy_engine.agent_scope("research"):  # Vertrag (28.1)
                result = self.model_router.ask(
                    "Du fasst Web-Recherche-Ergebnisse präzise und knapp auf Deutsch zusammen.",
                    [{"role": "user", "content": prompt}],
                    task_type="chat",
                    local_only=local_only,
                )
            if meta is not None:
                meta["model"] = result.get("source") or ""
            return (result.get("text") or "").strip() or raw_findings
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Zusammenfassung darf die Recherche nie zum Absturz bringen
            logger.warning("Zusammenfassung der Recherche fehlgeschlagen: %s", exc)
            return raw_findings

    # ------------------------------------------------------------------
    def _search_links(self, browser: WebBrowserService, topic: str) -> list[str]:
        query = urllib.parse.quote_plus(topic)
        if not browser.navigate(f"https://www.google.com/search?q={query}"):
            return []
        results: list[str] = []
        for link in browser.get_links():
            href = (link.get("href") or "").strip()
            if not href.startswith("http") or href in results:
                continue
            if any(fragment in href for fragment in _SKIP_LINK_FRAGMENTS):
                continue
            results.append(href)
            if len(results) >= self.max_links:
                break
        return results

    # ------------------------------------------------------------------
    def research(self, topic: str, mode: str = "virtual", progress=None) -> str:
        """Auftrag Feature 4, Ablauf 1-5. Gibt IMMER eine kurze, für den
        Chat/die Sprachausgabe geeignete Zusammenfassung zurück — die
        vollständigen Funde landen im Vault (save_to_vault()), nicht in der
        Rückgabe hier. `progress(step, anteil)` (2026-10-31): Zwischenstand, wenn die Recherche als
        Hintergrund-Aufgabe läuft (TaskManager) — dort darf er auch pausieren oder abbrechen."""
        if not self.enabled:
            return "Web-Recherche ist auf dieser Instanz nicht eingerichtet (web_research.enabled)."
        if not topic or not topic.strip():
            return "Wozu genau soll ich recherchieren?"
        topic = topic.strip()
        if mode == "real":
            return self._research_real(topic)
        return self._research_virtual(topic, progress)

    @staticmethod
    def _step(progress, label: str, fraction: float) -> None:
        if progress is not None:
            progress(label, fraction)

    def find_and_summarize(self, topic: str, progress=None, local_only: bool = False) -> dict | None:
        """Wikipedia/DuckDuckGo als Text suchen und zusammenfassen, OHNE etwas zu speichern (Workflow-Pilot:
        ein Work-Ergebnis darf nie in den privaten Vault). {"summary", "raw", "sources": [{"title", "url"}],
        "model"} oder None, wenn es keine passende Quelle gibt."""
        if self.web_search is None:
            return None
        query, core = search_terms(topic)
        if not query:
            return None
        self._step(progress, "Suche Quellen (Wikipedia/DuckDuckGo)", 0.1)
        try:
            sources = self.web_search.gather(query, max_sources=self.max_links,
                                             deadline=time.monotonic() + TEXT_SEARCH_SECONDS)
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben der Google-Weg
            logger.warning("Text-Recherche fehlgeschlagen (%s) — versuche Google", exc)
            return None
        sources = [source for source in sources if _relevant(source, core)]
        if not sources:
            logger.info("Text-Recherche ohne passende Quelle für %r (Suche %r) — versuche Google", topic, query)
            return None
        raw = "\n\n".join(f"## {s['title']} ({s['url']})\n{str(s['text'])[:SOURCE_CHARS]}" for s in sources)
        self._step(progress, f"{len(sources)} Quelle{'n' if len(sources) != 1 else ''} gefunden — fasse zusammen", 0.5)
        meta: dict = {}
        summary = self._summarize(topic, raw, local_only=local_only, meta=meta)
        return {"summary": summary, "raw": raw, "model": meta.get("model", ""),
                "sources": [{"title": s["title"], "url": s["url"]} for s in sources]}

    def _research_text_sources(self, topic: str, progress=None) -> str | None:
        """Wikipedia/DuckDuckGo als Text — Antwort samt Vault-Notiz, oder None (dann der Google-Weg)."""
        found = self.find_and_summarize(topic, progress)
        if found is None:
            return None
        summary, raw, sources = found["summary"], found["raw"], found["sources"]
        urls = [s["url"] for s in sources]
        self._step(progress, "Speichere im Vault", 0.9)
        saved_path = self.save_to_vault(topic, f"## Zusammenfassung\n{summary}\n\n## Quellen im Detail\n{raw}",
                                        source_urls=urls)
        logger.info("Text-Recherche zu %r: %d Quellen (%s)", topic, len(sources), ", ".join(urls))
        reply = f'Recherche zu "{topic}": {summary}'
        return reply + (f" (gespeichert unter {saved_path})" if saved_path else "")

    def _research_virtual(self, topic: str, progress=None) -> str:
        answer = self._research_text_sources(topic, progress)
        if answer:
            return answer
        if self.vision_service is None or not self.vision_service.enabled:
            return "Recherche geht gerade nicht — Bild-Analyse (vision.enabled) ist nicht eingerichtet."
        browser = WebBrowserService(headless=True)
        try:
            self._step(progress, "Suche im Browser", 0.2)
            links = self._search_links(browser, topic)
            if not links:
                if _looks_blocked(browser.get_text()):
                    logger.info("Google-Suche blockiert (Anti-Bot) für Thema: %s", topic)
                    return (
                        "Google hat die automatisierte Suche blockiert (Anti-Bot-Schutz) — "
                        'versuch es gleich nochmal oder sag "nutze meinen echten Browser".'
                    )
                return "Ich konnte dazu keine brauchbaren Suchergebnisse finden."

            findings: list[str] = []
            for index, url in enumerate(links, start=1):
                self._step(progress, f"Lese Seite {index} von {len(links)}", 0.2 + 0.5 * index / max(1, len(links)))
                if not browser.navigate(url):
                    continue
                screenshot = browser.screenshot()
                if not screenshot:
                    continue
                description = self.vision_service.analyze_image_bytes(
                    screenshot, prompt="Was sind die wichtigsten Informationen auf dieser Seite?"
                )
                if description:
                    findings.append(f"## {url}\n{description}")

            if not findings:
                return "Ich habe Seiten gefunden, konnte sie aber nicht auswerten."

            raw = "\n\n".join(findings)
            summary = self._summarize(topic, raw)
            content = f"## Zusammenfassung\n{summary}\n\n## Quellen im Detail\n{raw}"
            saved_path = self.save_to_vault(topic, content, source_urls=links)

            reply = f'Recherche zu "{topic}": {summary}'
            if saved_path:
                reply += f" (gespeichert unter {saved_path})"
            return reply
        finally:
            browser.close()

    def _research_real(self, topic: str) -> str:
        """Stark vereinfachter Ablauf für den echten PC-Modus — siehe
        Moduldoc: kein Link-Folgen, nur ein Screenshot nach der Suche."""
        if self.windows_agent is None:
            return "Der echte PC-Modus ist auf dieser Instanz nicht eingerichtet."
        if not self.windows_agent.focus_browser():
            return "Ich finde gerade keinen laufenden Browser — bitte öffne einen und versuch's nochmal."

        time.sleep(0.5)
        self.windows_agent.press_keys("ctrl", "l")  # Adresszeile fokussieren (Standard in jedem Browser)
        time.sleep(0.2)
        query = urllib.parse.quote_plus(topic)
        self.windows_agent.keyboard_type(f"https://www.google.com/search?q={query}")
        self.windows_agent.press_keys("enter")
        time.sleep(self.real_mode_wait_seconds)

        if self.vision_service is None or not self.vision_service.enabled:
            return "Suche im echten Browser gestartet — für eine automatische Auswertung fehlt vision.enabled."
        screenshot = self.windows_agent.take_screenshot()
        if not screenshot:
            return "Suche im echten Browser gestartet, konnte aber keinen Screenshot zur Auswertung machen."
        description = self.vision_service.analyze_image_bytes(
            screenshot, prompt=f'Fasse zusammen, was zum Thema "{topic}" auf diesem Screenshot zu sehen ist.'
        )
        if not description:
            return "Suche im echten Browser gestartet, die Auswertung hat aber nichts geliefert."
        saved_path = self.save_to_vault(topic, description)
        reply = f'Recherche (echter Browser) zu "{topic}": {description}'
        if saved_path:
            reply += f" (gespeichert unter {saved_path})"
        return reply

    # ------------------------------------------------------------------
    def collect_sources(self, query: str, max_sources: int = 3, deadline: float | None = None) -> list[dict]:
        """Learn Mode (2026-09-23): Text-Quellen statt Screenshots — sucht über
        die DuckDuckGo-HTML-Seite im Headless-Browser und holt den Fließtext der
        Treffer (kein LLaVA, das wäre für zeitlich begrenztes Lernen zu langsam).
        Gibt [{title, url, text, origin, retrieved_at}] zurück, bei Captcha/
        Fehler/deaktiviertem Agent eine leere Liste — der LearnAgent macht dann
        mit der direkten API-Suche (web_search_service.py) weiter. Real geprüft
        am 2026-09-23: DuckDuckGo zeigt dem Headless-Browser von diesem Rechner
        aus eine Captcha-Seite -> leere Liste, `last_collect_blocked=True`."""
        from datetime import datetime

        from backend.services.web_search_service import decode_ddg_href, is_public_http_url

        self.last_collect_blocked = False
        if not self.enabled or not query or not query.strip():
            return []

        def out_of_time() -> bool:
            return deadline is not None and time.monotonic() >= deadline - 2.0

        browser = WebBrowserService(headless=True)
        sources: list[dict] = []
        try:
            if not browser.navigate(f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"):
                return []
            page_text = browser.get_text()
            if "bots use duckduckgo" in page_text.lower() or _looks_blocked(page_text):
                self.last_collect_blocked = True
                logger.info("DuckDuckGo blockiert den Headless-Browser (Captcha) — keine Browser-Quellen")
                return []
            urls: list[str] = []
            for link in browser.get_links():
                url = decode_ddg_href(link.get("href", ""))
                if url and url not in urls and is_public_http_url(url) and "duckduckgo.com" not in url:
                    urls.append(url)
            for url in urls[: max_sources * 2]:
                if len(sources) >= max_sources or out_of_time():
                    break
                if not browser.navigate(url):
                    continue
                text = browser.get_text().strip()
                if len(text) < 300 or _looks_blocked(text):
                    continue
                sources.append({
                    "title": url, "url": url, "text": text[:6000], "origin": "browser",
                    "retrieved_at": datetime.now().isoformat(timespec="seconds"),
                })
        except Exception as exc:  # noqa: BLE001 — Regel 4: Lernen läuft dann über die API-Quellen weiter
            logger.warning("Browser-Quellensuche fehlgeschlagen: %s", exc)
        finally:
            browser.close()
        return sources

    # ------------------------------------------------------------------
    def youtube_research(self, url: str, question: str = "Was passiert in diesem Video?", video_path: str | None = None) -> str:
        """Auftrag Feature 4. `video_path` (optional): nur gesetzt, wenn
        bereits eine lokale Video-Datei vorliegt (der Auftrag nennt kein
        Verfahren, YouTube-Videos selbst herunterzuladen — das baut diese
        Methode bewusst NICHT nach, siehe STATUS.md 'Bekannte Grenzen') —
        dann Audio-Transkription bevorzugt vor Frame-Analyse (Auftrag:
        "schneller und präziser... immer bevorzugen wenn Audio vorhanden")."""
        if not self.enabled:
            return "Web-Recherche ist auf dieser Instanz nicht eingerichtet (web_research.enabled)."
        if not url or not url.strip():
            return "Welches Video meinst du?"
        browser = WebBrowserService(headless=True)
        try:
            if not browser.navigate(url):
                return "Die Video-Seite konnte ich nicht öffnen."
            page_text = browser.get_text()
            if _looks_blocked(page_text) or not page_text.strip():
                logger.info("YouTube/Video-Seite blockiert automatisierten Zugriff: %s", url)
                return (
                    "Diese Seite blockiert den automatisierten Zugriff — "
                    'probier\'s mit "nutze meinen echten Browser".'
                )

            findings = [f"## Seite\n{page_text[:2000].strip()}"]

            if self.vision_service is not None and self.vision_service.enabled:
                screenshot = browser.screenshot()
                if screenshot:
                    thumb = self.vision_service.analyze_image_bytes(
                        screenshot, prompt="Was zeigt das Video-Vorschaubild bzw. der Titel dieser Seite?"
                    )
                    if thumb:
                        findings.append(f"## Vorschaubild\n{thumb}")

            if video_path and self.vision_service is not None:
                transcript = self.vision_service.transcribe_audio(video_path)
                if transcript:
                    findings.append(f"## Transkript (Audio)\n{transcript}")
                else:
                    frames = self.vision_service.analyze_video_frames(video_path, question)
                    if frames:
                        findings.append(f"## Bildanalyse (Einzelbilder)\n{frames}")

            content = "\n\n".join(findings)
            saved_path = self.save_to_vault(question or url, content, source_urls=[url])
            reply = "Video-Recherche abgeschlossen."
            if saved_path:
                reply += f" Gespeichert unter {saved_path}."
            return reply
        finally:
            browser.close()
