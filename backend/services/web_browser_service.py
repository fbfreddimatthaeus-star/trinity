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

import ipaddress
import logging
import socket
import threading
import urllib.parse

logger = logging.getLogger("trinity.web_browser_service")

DEFAULT_TIMEOUT_MS = 15000
PROXY_PORTS = frozenset({80, 443, 8080, 8443})
# Im Proxy-Modus darf nichts am Proxy vorbei: WebRTC schickt UDP direkt (ICE-Prüfungen erreichen sonst Geräte im
# Heimnetz), DNS-Vorabauflösung fragt Namen selbst auf (Sicherheitsprüfung 2026-10-29). Die Startparameter sperren
# es im Netzwerk-Stack, das Init-Skript entfernt WebRTC zusätzlich aus jeder Seite, bevor deren Skripte laufen.
ISOLATION_ARGS = (
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--dns-prefetch-disable",
)
NO_WEBRTC_SCRIPT = (
    "for (const name of ['RTCPeerConnection', 'webkitRTCPeerConnection', 'RTCDataChannel', 'RTCRtpSender', "
    "'RTCRtpReceiver', 'RTCIceCandidate', 'RTCSessionDescription']) { try { delete window[name]; } catch (e) {} }"
)


def resolve_public_address(host: str) -> str | None:
    """Adresse für `host`, wenn ALLE Auflösungen öffentlich sind — eine einzige private reicht zum Ablehnen (sonst
    wählt das System womöglich genau die). None: privat, lokal oder nicht auflösbar."""
    host = str(host or "").strip().strip("[]").rstrip(".").lower()
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return None
    try:
        addresses = [info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
        if not addresses or not all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
            return None
    except (OSError, UnicodeError, ValueError):
        return None
    ipv4 = [a for a in addresses if ":" not in a]
    return (ipv4 or addresses)[0]


class PublicOnlyProxy:
    """Lokaler HTTP-Proxy für den Screenshot-Browser (Sicherheitsprüfung 2026-10-29). Chromium geht für JEDE
    Verbindung hierüber — Seite, Weiterleitungen, Unteranfragen, WebSockets, auch Loopback (`<-loopback>`). Der Proxy
    löst den Namen selbst auf, lässt nur öffentliche Adressen auf PROXY_PORTS zu und verbindet sich mit genau der
    geprüften Adresse: kein DNS-Rebinding zwischen Prüfung und Verbindung, kein Weg ins Heimnetz oder zu Trinity."""

    def __init__(self, timeout: float = 15.0):
        self.timeout = timeout
        self.ports = set(PROXY_PORTS)
        self.blocked: list[str] = []
        self._closed = False
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(64)
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._accept_loop, name="browser-proxy", daemon=True).start()

    @property
    def server(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        self._closed = True
        try:
            self._server.close()
        except OSError:
            pass

    def _accept_loop(self) -> None:
        while not self._closed:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), name="browser-proxy-conn", daemon=True).start()

    def _handle(self, conn: socket.socket) -> None:
        upstream = None
        try:
            conn.settimeout(self.timeout)
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = conn.recv(65536)
                if not chunk or len(head) > 65536:
                    return
                head += chunk
            head, _, rest = head.partition(b"\r\n\r\n")
            lines = head.decode("latin-1").split("\r\n")
            method, target, version = (lines[0].split(" ") + ["", "", ""])[:3]
            if method.upper() == "CONNECT":
                host, _, port = target.rpartition(":")
                payload = rest
            else:
                parsed = urllib.parse.urlsplit(target)
                if parsed.scheme not in ("http", "ws"):
                    return
                host, port = parsed.hostname or "", parsed.port or 80
                path = urllib.parse.urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
                headers = [line for line in lines[1:]
                           if not line.lower().startswith(("proxy-connection:", "connection:", "keep-alive:"))]
                upgrade = any(line.lower().startswith("upgrade:") for line in headers)
                # pro Verbindung genau eine Anfrage: die nächste (anderes Ziel) muss wieder durch die Prüfung
                headers.append("Connection: Upgrade" if upgrade else "Connection: close")
                payload = ("\r\n".join([f"{method} {path} {version}", *headers]) + "\r\n\r\n").encode("latin-1") + rest
            port = int(port)
            address = resolve_public_address(host) if port in self.ports else None
            if address is None:
                self.blocked.append(f"{host}:{port}")
                logger.info("Screenshot-Browser: Verbindung zu %s:%s gesperrt (nicht öffentlich)", host, port)
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            upstream = socket.create_connection((address, port), timeout=self.timeout)
            if method.upper() == "CONNECT":
                conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            if payload:
                upstream.sendall(payload)
            self._pipe(conn, upstream)
        except (OSError, ValueError):
            pass
        finally:
            for sock in (conn, upstream):
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

    @staticmethod
    def _pipe(a: socket.socket, b: socket.socket) -> None:
        def copy(src: socket.socket, dst: socket.socket) -> None:
            try:
                while True:
                    data = src.recv(65536)
                    if not data:
                        break
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    dst.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        a.settimeout(60)
        b.settimeout(60)
        back = threading.Thread(target=copy, args=(b, a), name="browser-proxy-pipe", daemon=True)
        back.start()
        copy(a, b)
        back.join(60)


class WebBrowserService:
    def __init__(self, headless: bool = True, timeout_ms: int = DEFAULT_TIMEOUT_MS, request_filter=None,
                 proxy_server: str | None = None):
        self.headless = headless
        self.timeout_ms = timeout_ms
        # Optional (2026-10-29): alle Verbindungen über diesen Proxy (PublicOnlyProxy) — auch Loopback
        self.proxy_server = proxy_server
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
            launch_options = {"headless": self.headless}
            if self.proxy_server:
                launch_options["proxy"] = {"server": self.proxy_server, "bypass": "<-loopback>"}
                launch_options["args"] = list(ISOLATION_ARGS)
            self._browser = self._playwright.chromium.launch(**launch_options)
            self._page = self._browser.new_page()
            self._page.set_default_timeout(self.timeout_ms)
            if self.proxy_server:
                self._page.add_init_script(NO_WEBRTC_SCRIPT)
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
