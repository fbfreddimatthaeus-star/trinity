"""
WebSearchService — schlanke, direkte Web-Suche ohne Browser und ohne API-Key
(2026-09-23, Learn Mode: "Nutzt WebResearchAgent falls vorhanden, sonst
direkte Web-Suche").

Warum nicht einfach WebResearchAgent.research()? Der ist auf Screenshots +
LLaVA ausgelegt (~17s pro Seite auf dieser Hardware) und nutzt die Google-
Suche, die automatisierten Zugriff real blockiert (STATUS.md 2026-09-22). Für
zeitlich begrenztes Lernen braucht es TEXT, und zwar schnell:

- Wikipedia (de + en) über die offizielle MediaWiki-API — zuverlässig,
  kein Bot-Block, liefert direkt Klartext (explaintext).
- Stack Overflow (offizielle Stack-Exchange-API) für Technik-Themen, arXiv
  (offizielle Export-API) für wissenschaftliche Themen.
- DuckDuckGo-HTML-Suche für beliebige Webseiten — REAL GEPRÜFT (2026-09-23):
  DuckDuckGo zeigt von diesem Rechner aus sowohl reinen HTTP-Anfragen als
  auch dem Headless-Browser eine Captcha-Seite ("bots use DuckDuckGo too").
  Das wird erkannt und für den Rest der Session übersprungen (`ddg_blocked`)
  — kein Umgehungsversuch (kein vorgetäuschter Browser-User-Agent). Eine
  freie Websuche ohne API-Key gibt es damit hier nicht; mit aktiviertem
  Perplexity-Key recherchiert der LearnAgent zusätzlich über Perplexity.

Jede Methode gibt bei Fehlern eine leere Liste/einen leeren String zurück,
nie eine Exception (Regel 4). Seiten auf lokalen/privaten Adressen werden nie
abgerufen — ein Suchergebnis darf Trinity nicht ins eigene Netz schicken.
"""
from __future__ import annotations

import html
import ipaddress
import logging
import re
import time
import urllib.parse
import xml.etree.ElementTree as ElementTree
from datetime import datetime
from html.parser import HTMLParser

import requests

from backend.services import task_manager
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.web_search")

USER_AGENT = "TrinityLearn/1.0 (persoenlicher Assistent; lokale Lern-Recherche)"
# Wikimedia drosselt User-Agents ohne Kontaktangabe sehr eng (live 2026-09-26:
# HTTP 429 schon nach ~10 schnellen Anfragen, Retry-After 1 s). Bei 429 wird
# kurz gewartet und erneut gefragt — höchstens so lange, wie hier steht.
MAX_RATE_LIMIT_WAIT_SECONDS = 3.0
RATE_LIMIT_RETRIES = 2
DDG_HTML_URL = "https://html.duckduckgo.com/html/"
MAX_DOWNLOAD_BYTES = 2_000_000

_SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form", "button", "iframe"}
_BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "pre", "section", "article", "blockquote"}
_DDG_RESULT_RE = re.compile(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_BLOCKED_HOSTS = {"localhost", "localhost.localdomain"}


class _TextExtractor(HTMLParser):
    """HTML -> Fließtext. Überspringt Navigation/Skripte, trennt Blöcke mit Zeilenumbrüchen."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self.parts: list[str] = []
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):  # noqa: ARG002
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip_depth == 0:
            self.parts.append(data)


def html_to_text(raw_html: str, max_chars: int = 12000) -> tuple[str, str]:
    """(title, text) — Absätze bleiben erhalten, Leerraum wird zusammengefasst,
    sehr kurze Zeilen (Menüreste, "Teilen", ...) fallen weg."""
    parser = _TextExtractor()
    try:
        parser.feed(raw_html)
        parser.close()
    except Exception as exc:  # noqa: BLE001 — kaputtes HTML liefert dann eben weniger Text
        logger.debug("HTML-Parser abgebrochen: %s", exc)
    lines = []
    for line in "".join(parser.parts).split("\n"):
        line = _WS_RE.sub(" ", line).strip()
        if len(line) >= 40 or (line.endswith((".", ":", "?", "!")) and len(line) >= 20):
            lines.append(line)
    text = "\n".join(lines)
    return _WS_RE.sub(" ", parser.title).strip(), text[:max_chars]


def is_public_http_url(url: str) -> bool:
    """Nur http(s) und keine lokalen/privaten Ziele (localhost, 10.x, 192.168.x, ...)."""
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return True  # Domainname — wird nicht aufgelöst, reicht für Suchergebnisse
    return address.is_global


def _markup_to_text(markup: str) -> str:
    """Kurzes HTML (Stack-Overflow-Antworten) -> Text, OHNE kurze Zeilen zu
    verwerfen — Code-Zeilen sind oft kurz und hier gerade das Wichtige."""
    text = re.sub(r"(?i)<br\s*/?>|</(p|pre|li|h\d|blockquote)>", "\n", markup or "")
    text = html.unescape(_TAG_RE.sub("", text))
    lines = [line.rstrip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def decode_ddg_href(href: str) -> str | None:
    """DuckDuckGo verlinkt Treffer über //duckduckgo.com/l/?uddg=<Ziel>. Gibt das
    echte Ziel zurück (oder den Link selbst, wenn er schon direkt ist)."""
    href = html.unescape(href or "").strip()
    if href.startswith("//"):
        href = "https:" + href
    parsed = urllib.parse.urlparse(href)
    if parsed.netloc.endswith("duckduckgo.com") and parsed.path.startswith("/l/"):
        target = urllib.parse.parse_qs(parsed.query).get("uddg", [""])[0]
        return target or None
    if parsed.netloc.endswith("duckduckgo.com"):
        return None  # interne Links (Einstellungen, Werbung über y.js, ...)
    return href if parsed.scheme in ("http", "https") else None


class WebSearchService:
    def __init__(self, settings: dict | None = None):
        settings = settings or {}
        self.languages = cfg_get(settings, "learn.wikipedia_languages", ["de", "en"]) or ["de", "en"]
        self.request_timeout = float(cfg_get(settings, "learn.request_timeout_seconds", 10))
        self._session = requests.Session()
        # Format nach der Wikimedia-User-Agent-Richtlinie: Name/Version (Kontakt) Bibliothek/Version.
        # `learn.contact` (URL oder E-Mail) ist freiwillig — ohne sie gehen keine persönlichen Daten raus.
        contact = str(cfg_get(settings, "learn.contact", "") or "").strip()[:120]
        self.user_agent = (
            f"{USER_AGENT.split(' (')[0]} ({contact or 'persoenlicher Assistent; lokale Lern-Recherche'}) "
            f"python-requests/{requests.__version__}"
        )
        self._session.headers.update({"User-Agent": self.user_agent, "Accept-Language": "de,en;q=0.8"})
        # Einmal als Bot erkannt (Captcha-Seite) -> für diese Instanz nicht erneut versuchen.
        self.ddg_blocked = False
        self.on_payment_required = None   # 4.6: Rückruf (url, response) bei HTTP 402 — setzt TrinityCore, wenn es ein Wallet gibt

    # ------------------------------------------------------------------
    def _timeout(self, deadline: float | None) -> float:
        if deadline is None:
            return self.request_timeout
        return max(1.0, min(self.request_timeout, deadline - time.monotonic()))

    def _api_get(self, url: str, params: dict, deadline: float | None = None):
        """GET an eine offizielle API; bei HTTP 429 kurz warten (Retry-After,
        höchstens MAX_RATE_LIMIT_WAIT_SECONDS und nie über die Deadline) und
        erneut versuchen. Wirft wie requests (raise_for_status)."""
        for attempt in range(RATE_LIMIT_RETRIES + 1):
            r = self._session.get(url, params=params, timeout=self._timeout(deadline))
            if r.status_code != 429 or attempt == RATE_LIMIT_RETRIES:
                break
            try:
                wait = float(r.headers.get("Retry-After") or 1.0)
            except (TypeError, ValueError):
                wait = 1.0
            wait = min(max(wait, 0.5), MAX_RATE_LIMIT_WAIT_SECONDS)
            if deadline is not None and time.monotonic() + wait >= deadline - 1.0:
                break
            host = urllib.parse.urlparse(url).hostname
            logger.info("Rate-Limit (429) von %s — warte %.1f s", host, wait)
            with task_manager.blocked(f"Rate-Limit von {host}, warte {wait:.0f} s"):   # 27.4: im HUD „blockiert“
                time.sleep(wait)
        r.raise_for_status()
        return r

    def wikipedia_search(self, query: str, lang: str = "de", limit: int = 2, deadline: float | None = None) -> list[dict]:
        try:
            r = self._api_get(
                f"https://{lang}.wikipedia.org/w/api.php",
                {"action": "query", "list": "search", "srsearch": query, "srlimit": limit, "format": "json"},
                deadline,
            )
            hits = r.json().get("query", {}).get("search", [])
        except (requests.RequestException, ValueError) as exc:
            logger.debug("Wikipedia-Suche (%s) fehlgeschlagen: %s", lang, exc)
            return []
        results = []
        for hit in hits[:limit]:
            title = hit.get("title", "")
            if not title:
                continue
            results.append({
                "title": title,
                "url": f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                "snippet": html.unescape(_TAG_RE.sub("", hit.get("snippet", ""))),
                "origin": f"wikipedia-{lang}",
                "lang": lang,
            })
        return results

    def wikipedia_extract(self, title: str, lang: str = "de", max_chars: int = 8000, deadline: float | None = None) -> str:
        try:
            r = self._api_get(
                f"https://{lang}.wikipedia.org/w/api.php",
                {
                    "action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1,
                    "titles": title, "format": "json",
                },
                deadline,
            )
            pages = r.json().get("query", {}).get("pages", {})
        except (requests.RequestException, ValueError) as exc:
            logger.debug("Wikipedia-Artikel '%s' nicht abrufbar: %s", title, exc)
            return ""
        for page in pages.values():
            text = (page.get("extract") or "").strip()
            if text:
                text = re.sub(r"\n={2,}\s*(Einzelnachweise|Weblinks|Literatur|References|External links|See also|Siehe auch)\s*={2,}.*",
                              "", text, flags=re.S)
                return text[:max_chars]
        return ""

    def wikipedia_image(self, query: str, lang: str = "de", max_bytes: int = 8_000_000,
                        deadline: float | None = None) -> dict | None:
        """Titelbild des besten Wikipedia-Treffers (Builder Projection System, 2026-10-29): {'title', 'url',
        'image_url', 'content_type', 'bytes'} oder None. Nimmt das Vorschaubild (PNG/JPEG, höchstens 1600 px) statt
        des Originals — Originale sind oft SVG oder sehr groß. Kein Schlüssel nötig, dieselbe API wie die Recherche."""
        for hit in self.wikipedia_search(query, lang=lang, limit=3, deadline=deadline):
            try:
                r = self._api_get(
                    f"https://{lang}.wikipedia.org/w/api.php",
                    {"action": "query", "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": 1600,
                     "redirects": 1, "titles": hit["title"], "format": "json"},
                    deadline,
                )
                pages = r.json().get("query", {}).get("pages", {})
            except (requests.RequestException, ValueError) as exc:
                logger.debug("Wikipedia-Bild zu '%s' nicht abrufbar: %s", hit["title"], exc)
                continue
            image_url = next((page.get("thumbnail", {}).get("source") for page in pages.values()
                              if page.get("thumbnail", {}).get("source")), None)
            # 2026-10-29 (Live-Test): Vorschaubilder kommen inzwischen von thumb.wikimedia.org
            if not image_url or not image_url.startswith(("https://upload.wikimedia.org/",
                                                          "https://thumb.wikimedia.org/")):
                continue
            try:
                with self._session.get(image_url, timeout=self._timeout(deadline), stream=True) as resp:
                    resp.raise_for_status()
                    content_type = resp.headers.get("Content-Type", "").split(";")[0].strip()
                    data = b""
                    for chunk in resp.iter_content(65536):
                        data += chunk
                        if len(data) > max_bytes:
                            raise ValueError("Bild zu groß")
            except (requests.RequestException, ValueError) as exc:
                logger.debug("Wikipedia-Bild %s nicht ladbar: %s", image_url, exc)
                continue
            if data:
                return {"title": hit["title"], "url": hit["url"], "image_url": image_url,
                        "content_type": content_type, "bytes": data}
        return None

    def duckduckgo_search(self, query: str, limit: int = 5, deadline: float | None = None) -> list[dict]:
        try:
            r = self._session.post(DDG_HTML_URL, data={"q": query, "kl": "de-de"}, timeout=self._timeout(deadline))
            r.raise_for_status()
            body = r.text
        except requests.RequestException as exc:
            logger.debug("DuckDuckGo-Suche fehlgeschlagen: %s", exc)
            return []
        if r.status_code == 202 or ("anomaly" in body.lower() and "result__a" not in body):
            self.ddg_blocked = True
            logger.info("DuckDuckGo hat die Suche als automatisiert eingestuft (Captcha) — nur API-Quellen")
            return []
        results, seen = [], set()
        for href, title_html in _DDG_RESULT_RE.findall(body):
            url = decode_ddg_href(href)
            if not url or url in seen or not is_public_http_url(url):
                continue
            seen.add(url)
            results.append({
                "title": html.unescape(_TAG_RE.sub("", title_html)).strip(),
                "url": url,
                "snippet": "",
                "origin": "duckduckgo",
            })
            if len(results) >= limit:
                break
        return results

    def fetch_text(self, url: str, max_chars: int = 8000, deadline: float | None = None) -> tuple[str, str]:
        """(title, text) einer Webseite, leer bei Fehler/Nicht-HTML/privater Adresse."""
        if not is_public_http_url(url):
            return "", ""
        try:
            with self._session.get(url, timeout=self._timeout(deadline), stream=True, allow_redirects=True) as r:
                if r.status_code == 402 and self.on_payment_required is not None and is_public_http_url(r.url):
                    # Zieldatei 4.6: kostenpflichtige Quelle (x402) — wird ein Zahlungswunsch mit Rückfrage, die
                    # Recherche läuft ohne sie weiter; nach dem Bezahlen kommt die Quelle über den Rückruf
                    try:
                        self.on_payment_required(r.url, r)
                    except Exception as exc:  # noqa: BLE001 — Regel 4
                        logger.debug("Zahlungswunsch für %s nicht gestellt: %s", url, exc)
                    return "", ""
                r.raise_for_status()
                if not is_public_http_url(r.url):
                    return "", ""
                content_type = r.headers.get("Content-Type", "")
                if "html" not in content_type and "text/plain" not in content_type:
                    return "", ""
                chunks, size = [], 0
                for chunk in r.iter_content(chunk_size=65536):
                    chunks.append(chunk)
                    size += len(chunk)
                    if size >= MAX_DOWNLOAD_BYTES or (deadline is not None and time.monotonic() > deadline):
                        break
                raw = b"".join(chunks).decode(r.encoding or r.apparent_encoding or "utf-8", errors="replace")
        except requests.RequestException as exc:
            logger.debug("Seite %s nicht abrufbar: %s", url, exc)
            return "", ""
        if "text/plain" in content_type:
            return "", raw[:max_chars]
        return html_to_text(raw, max_chars=max_chars)

    # ------------------------------------------------------------------
    # Weitere schlüsselfreie, offizielle APIs
    # ------------------------------------------------------------------
    def stackexchange_answers(self, query: str, limit: int = 2, deadline: float | None = None) -> list[dict]:
        """Stack Overflow: die relevantesten Fragen + jeweils die beste Antwort
        (offizielle API, ohne Key ~300 Anfragen/Tag pro IP — reicht für Lern-Sessions)."""
        try:
            r = self._api_get(
                "https://api.stackexchange.com/2.3/search/advanced",
                {
                    "q": query, "site": "stackoverflow", "order": "desc", "sort": "relevance",
                    "pagesize": limit, "accepted": "True", "filter": "withbody",
                },
                deadline,
            )
            questions = r.json().get("items", [])[:limit]
            if not questions:
                return []
            ids = ";".join(str(q["question_id"]) for q in questions)
            r = self._api_get(
                f"https://api.stackexchange.com/2.3/questions/{ids}/answers",
                {"site": "stackoverflow", "order": "desc", "sort": "votes", "filter": "withbody", "pagesize": 10},
                deadline,
            )
            answers = r.json().get("items", [])
        except (requests.RequestException, ValueError, KeyError) as exc:
            logger.debug("Stack-Exchange-Suche fehlgeschlagen: %s", exc)
            return []
        best: dict[int, dict] = {}
        for answer in answers:
            qid = answer.get("question_id")
            if qid not in best or answer.get("score", 0) > best[qid].get("score", 0):
                best[qid] = answer
        results = []
        for question in questions:
            answer = best.get(question["question_id"])
            if not answer:
                continue
            text = (
                f"Frage: {html.unescape(question.get('title', ''))}\n{_markup_to_text(question.get('body', ''))[:1500]}\n\n"
                f"Beste Antwort ({answer.get('score', 0)} Stimmen):\n{_markup_to_text(answer.get('body', ''))}"
            )
            results.append(self._source(html.unescape(question.get("title", "")), question.get("link", ""), text, "stackoverflow"))
        return results

    def arxiv_search(self, query: str, limit: int = 2, deadline: float | None = None) -> list[dict]:
        """arXiv-Abstracts (offizielle Export-API) — für wissenschaftliche Themen."""
        try:
            r = self._api_get(
                "https://export.arxiv.org/api/query",
                {"search_query": f"all:{query}", "start": 0, "max_results": limit, "sortBy": "relevance"},
                deadline,
            )
            root = ElementTree.fromstring(r.content)
        except (requests.RequestException, ElementTree.ParseError) as exc:
            logger.debug("arXiv-Suche fehlgeschlagen: %s", exc)
            return []
        ns = {"a": "http://www.w3.org/2005/Atom"}
        results = []
        for entry in root.findall("a:entry", ns)[:limit]:
            title = _WS_RE.sub(" ", (entry.findtext("a:title", "", ns) or "").replace("\n", " ")).strip()
            summary = _WS_RE.sub(" ", (entry.findtext("a:summary", "", ns) or "").replace("\n", " ")).strip()
            url = (entry.findtext("a:id", "", ns) or "").strip()
            if title and len(summary) >= 200 and url:
                results.append(self._source(title, url, f"{title}\n\nAbstract: {summary}", "arxiv"))
        return results

    # ------------------------------------------------------------------
    def gather(
        self,
        query: str,
        max_sources: int = 3,
        deadline: float | None = None,
        max_chars: int = 6000,
        english_query: str | None = None,
        domain: str = "allgemein",
        exclude_urls: set[str] | None = None,
        allowed: frozenset[str] | None = None,
    ) -> list[dict]:
        """Sammelt bis zu `max_sources` Text-Quellen für EINE Suchanfrage:
        Wikipedia (je Sprache der beste, noch nicht genutzte Treffer), dann —
        je nach `domain` — Stack Overflow (technik) bzw. arXiv (wissenschaft),
        zuletzt DuckDuckGo-Treffer (nur solange DDG nicht als Bot blockt).
        `exclude_urls`: schon in dieser Lern-Session genutzte Quellen.
        `allowed`: erlaubte Quellenarten ("wikipedia", "fach", "web"; None = alle) —
        sind nur Fachquellen erlaubt, werden beide unabhängig von `domain` befragt.
        Bricht ab, sobald die Deadline (time.monotonic()) erreicht ist."""
        sources: list[dict] = []
        used = set(exclude_urls or ())
        en_query = (english_query or query).strip()
        allow = frozenset(("wikipedia", "fach", "web")) if allowed is None else frozenset(allowed)
        fach_only = allow == {"fach"}

        def out_of_time() -> bool:
            return deadline is not None and time.monotonic() >= deadline - 1.0

        def full() -> bool:
            return len(sources) >= max_sources or out_of_time()

        def add(source: dict) -> None:
            if source["url"] and source["url"] not in used and len(source["text"]) >= 200:
                used.add(source["url"])
                sources.append(source)

        for lang in self.languages if "wikipedia" in allow else ():
            if full():
                break
            search_query = query if lang == "de" else en_query
            for hit in self.wikipedia_search(search_query, lang=lang, limit=3, deadline=deadline):
                if hit["url"] in used:
                    continue
                text = self.wikipedia_extract(hit["title"], lang=lang, max_chars=max_chars, deadline=deadline)
                if len(text) >= 200:
                    add(self._source(hit["title"], hit["url"], text, hit["origin"]))
                    break

        if not full() and "fach" in allow and (domain == "technik" or fach_only):
            for source in self.stackexchange_answers(en_query, limit=2, deadline=deadline):
                if full():
                    break
                source["text"] = source["text"][:max_chars]
                add(source)

        if not full() and "fach" in allow and (domain == "wissenschaft" or fach_only):
            for source in self.arxiv_search(en_query, limit=2, deadline=deadline):
                if full():
                    break
                add(source)

        if not full() and "web" in allow and not self.ddg_blocked:
            for hit in self.duckduckgo_search(en_query, limit=max_sources * 2, deadline=deadline):
                if full():
                    break
                if hit["url"] in used or "wikipedia.org" in hit["url"]:
                    continue
                title, text = self.fetch_text(hit["url"], max_chars=max_chars, deadline=deadline)
                if len(text) >= 300:
                    add(self._source(title or hit["title"], hit["url"], text, hit["origin"]))
        return sources

    @staticmethod
    def _source(title: str, url: str, text: str, origin: str) -> dict:
        return {
            "title": title or url,
            "url": url,
            "text": text,
            "origin": origin,
            "retrieved_at": datetime.now().isoformat(timespec="seconds"),
        }
