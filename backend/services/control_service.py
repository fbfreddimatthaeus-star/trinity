"""
ControlService — PC-Steuerung für den `windows`-Intent (Zieldatei Block 8.4,
GATE). Ergänzt WindowsAgentService um zwei neue Fähigkeiten (Datei/Ordner
öffnen, Standard-Browser mit URL) und bündelt App-Start/Fenster-Fokus über
eine vom Nutzer editierbare `config/apps.json` statt eines hartkodierten
Dicts — neue App-Namen brauchen keine Code-Änderung (analog zu
pronunciation_map.json).

Bewusst KEINE zweite pygetwindow-Implementierung: focus_window() leitet an
WindowsAgentService.switch_to_window() weiter, start_app() fällt auf dessen
open_app() zurück wenn der Name nicht in apps.json steht.

Unterschied zu WindowsAgentService.open_browser(): das dort öffnet einen von
Trinity per Playwright FERNGESTEUERTEN, sichtbaren Chromium-Prozess (für
Demos/Automatisierung, siehe dortige Docstring) — NICHT den Standard-Browser
des Nutzers. open_browser() HIER öffnet die URL im tatsächlichen
Standard-Browser (os.startfile), für den einfachen Fall "mach mir das kurz
auf".

Sicherheitsregel bleibt (CLAUDE.md): keine destruktiven Aktionen ohne
Panel-Bestätigung — diese Klasse hat entsprechend keine delete_*/format_*-
Methode, genau wie WindowsAgentService. Auch close_app() (Beta 3.4) beendet
nie einen Prozess mit Gewalt (kein taskkill /F): es bittet die Fenster der App
höflich zu schließen (WM_CLOSE) — die App darf nachfragen, ob gespeichert werden
soll, und Trinity meldet ehrlich, was daraus wurde.

Browser (Beta 3.5): `apps.browser` in settings.json (Name oder Pfad) hat Vorrang,
sonst Chrome, dann Brave, dann Edge. Das gilt für "öffne den Browser"; URLs
gehen weiter an den Standard-Browser des Nutzers, außer `apps.browser` ist gesetzt.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import time
import urllib.parse
from pathlib import Path

from backend.services.config import get as cfg_get
from backend.services.windows_agent import KNOWN_APPS, app_aliases, resolve_user_path

logger = logging.getLogger("trinity.control_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APPS_CONFIG_PATH = PROJECT_ROOT / "config" / "apps.json"

# ---- Browser (Beta 3.5) ----
BROWSER_ORDER = ("chrome", "brave", "edge")
# Wörter, mit denen Nutzer "irgendeinen Browser" meinen (klein geschrieben verglichen).
BROWSER_ALIASES = {"browser", "webbrowser", "web-browser", "internet", "internetbrowser", "standardbrowser"}
BROWSER_EXE = {"chrome": "chrome.exe", "brave": "brave.exe", "edge": "msedge.exe"}
_BROWSER_SUBPATH = {
    "chrome": r"Google\Chrome\Application\chrome.exe",
    "brave": r"BraveSoftware\Brave-Browser\Application\brave.exe",
    "edge": r"Microsoft\Edge\Application\msedge.exe",
}

# ---- Apps schließen (Beta 3.4) ----
CLOSED = "closed"
NOT_RUNNING = "not_running"
STILL_OPEN = "still_open"
PROTECTED = "protected"
UNAVAILABLE = "unavailable"
# Diese Programme schließt Trinity nie von sich aus: die Windows-Oberfläche, Konsolen (im Backend-Fenster
# läuft Trinity selbst) und Trinitys eigene Prozesse.
PROTECTED_PROCESSES = frozenset({
    "explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe",
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe",
    "python.exe", "pythonw.exe", "py.exe", "node.exe", "electron.exe", "trinity.exe",
})
CLOSE_WAIT_SECONDS = 3.0
# Fähigkeiten-Test 2026-10-28 (echt): Store-Apps (Rechner, Einstellungen, Fotos …) zeigen ihr Fenster über diesen
# Rahmenprozess, nicht über calc.exe — close_app fand den offenen Rechner nicht („läuft gerade nicht“)
STORE_APP_FRAME = "applicationframehost.exe"

# ---- Seitennamen statt Adressen (2026-09-26) ----
# "Mach mal YouTube in meinem Browser auf" -> das Modell liefert url "YouTube", und aus
# "https://YouTube" wird keine Seite. Bekannte Namen (klein, ohne Leer-/Bindestriche)
# bekommen ihre Adresse, alles andere ohne Punkt wird eine Websuche.
KNOWN_SITES = {
    "youtube": "https://www.youtube.com",
    "youtubemusic": "https://music.youtube.com",
    "netflix": "https://www.netflix.com",
    "primevideo": "https://www.primevideo.com",
    "amazonprime": "https://www.primevideo.com",
    "disneyplus": "https://www.disneyplus.com",
    "disney+": "https://www.disneyplus.com",
    "twitch": "https://www.twitch.tv",
    "spotify": "https://open.spotify.com",
    "google": "https://www.google.com",
    "googlemaps": "https://maps.google.com",
    "gmail": "https://mail.google.com",
    "wikipedia": "https://de.wikipedia.org",
    "github": "https://github.com",
    "reddit": "https://www.reddit.com",
    "amazon": "https://www.amazon.de",
    "ebay": "https://www.ebay.de",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "twitter": "https://x.com",
    "linkedin": "https://www.linkedin.com",
    "whatsapp": "https://web.whatsapp.com",
    "chatgpt": "https://chatgpt.com",
}
SEARCH_URL = "https://duckduckgo.com/?q={query}"


def normalize_url(url: str, search_url: str = SEARCH_URL) -> str:
    """Macht aus dem, was das Sprachmodell als Adresse liefert, eine ladbare http(s)-Adresse.
    Echte Adressen ("youtube.com", "https://x.de/pfad", "localhost:8090") bleiben wie bisher
    (fehlendes https:// wird ergänzt). Ein Name ohne Punkt ("YouTube", auch "https://YouTube")
    wird über KNOWN_SITES aufgelöst, sonst zu einer Websuche. Andere Schemata (file:, ms-settings:,
    javascript:) werden nie durchgereicht -- sie landen als Suchbegriff in der Websuche."""
    url = (url or "").strip()
    if not url:
        return ""
    scheme = re.match(r"(?i)^(https?)://", url)
    rest = url[scheme.end():] if scheme else url
    host = re.split(r"[/?#\s]", rest, maxsplit=1)[0]
    hostname = host.rsplit("@", 1)[-1].split(":", 1)[0]
    if "." in hostname or hostname.lower() == "localhost" or hostname.startswith("["):
        return url if scheme else "https://" + url
    name = rest.strip().rstrip("/")
    key = re.sub(r"[\s_-]+", "", name.lower())
    if key in KNOWN_SITES:
        return KNOWN_SITES[key]
    if "{query}" not in (search_url or "") or not search_url.startswith(("https://", "http://")):
        search_url = SEARCH_URL
    return search_url.replace("{query}", urllib.parse.quote_plus(name))


def _safe_for_command_line(url: str) -> bool:
    """Eine Adresse geht nur dann als ARGUMENT an einen festgelegten Browser, wenn sie keine Leerzeichen,
    Steuerzeichen oder Anführungszeichen enthält. Die Adresse stammt oft aus einer Sprachmodell-Antwort:
    "https://x.de --kiosk" würde sonst als zusätzliche Browser-Option ausgeführt."""
    return not any(ch.isspace() or ord(ch) < 32 or ch == '"' for ch in url)


def _load_apps_config() -> dict[str, str]:
    try:
        return json.loads(APPS_CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "config/apps.json konnte nicht geladen werden (%s) — "
            "start_app() fällt für jeden Namen auf WindowsAgentService zurück", exc,
        )
        return {}


class ControlService:
    def __init__(self, windows_agent, settings: dict | None = None):
        self.windows_agent = windows_agent
        self._apps = _load_apps_config()
        self._settings = settings or {}
        self.close_wait_seconds = CLOSE_WAIT_SECONDS
        # 2026-11-12: „Schließe den Rechner“ direkt nach „Öffne“ — das Fenster einer Store-App ist dann noch nicht da
        self.start_grace_seconds = 8.0
        self._started: dict[str, float] = {}

    # ------------------------------------------------------------------
    def open_browser(self, url: str) -> bool:
        """Öffnet `url` im Standard-Browser des Nutzers (siehe Moduldoc —
        nicht zu verwechseln mit WindowsAgentService.open_browser())."""
        url = normalize_url(url, str(cfg_get(self._settings, "apps.search_url", "") or SEARCH_URL))
        if not url:
            return False
        configured = self._configured_browser()
        if configured and not _safe_for_command_line(url):
            logger.warning("Adresse enthält Leer-/Steuer-/Anführungszeichen — nicht als Argument an %s, nutze den Standard-Browser", configured[0])
            configured = None
        if configured:
            name, path = configured
            try:
                os.startfile(path, arguments=url)  # noqa: S606
                logger.info("Browser %s (apps.browser) geöffnet: %s", name, url)
                return True
            except OSError as exc:
                logger.warning("apps.browser=%s konnte nicht starten (%s) — nutze den Standard-Browser", path, exc)
        try:
            os.startfile(url)  # noqa: S606 — bewusst, das ist der Zweck dieser Methode
            logger.info("Standard-Browser geöffnet: %s", url)
            return True
        except OSError as exc:
            logger.warning("Standard-Browser konnte '%s' nicht öffnen: %s", url, exc)
            return False

    # ------------------------------------------------------------------
    def open_file(self, path: str) -> bool:
        """Öffnet eine Datei ODER einen Ordner mit der verknüpften
        Standard-Anwendung (Explorer bei Ordnern)."""
        if not path or not path.strip():
            return False
        path = resolve_user_path(path)   # 2026-10-28: „Desktop\notizen.txt“, %username% (windows_agent)
        try:
            os.startfile(path)  # noqa: S606
            logger.info("Geöffnet: %s", path)
            return True
        except OSError as exc:
            logger.warning("Konnte '%s' nicht öffnen: %s", path, exc)
            return False

    # ------------------------------------------------------------------
    def start_app(self, name: str) -> bool:
        """Schaut zuerst in config/apps.json (nutzer-editierbar), fällt
        sonst auf WindowsAgentService.open_app() zurück (dessen eigene
        KNOWN_APPS + roher Name als letzter Versuch)."""
        key = name.strip().lower()
        self._started[key] = time.monotonic()
        target = self._apps.get(key)
        if not target and key in BROWSER_ALIASES:
            return self.start_browser()
        if target:
            try:
                os.startfile(target)  # noqa: S606
                logger.info("App gestartet (config/apps.json): %s -> %s", name, target)
                return True
            except OSError as exc:
                logger.warning(
                    "config/apps.json-Eintrag für '%s' (%s) fehlgeschlagen (%s) — "
                    "versuche WindowsAgentService-Fallback", name, target, exc,
                )
        if self.windows_agent.open_app(name):
            return True
        # 2026-10-23: „VS Code“ -> code.exe steht nicht in App Paths, VS Code liegt aber als `code` im Suchpfad —
        # WindowsAgentService sucht seit dem Ende des `start`-Auswegs nur, was wirklich da ist (find_app)
        program = Path(str(target or "")).stem
        return bool(program) and program.lower() != key and self.windows_agent.open_app(program)

    def knows_app(self, name: str) -> bool:
        """Steht der Name in config/apps.json oder in KNOWN_APPS? (Fähigkeiten-Test 2026-10-28: „Schließe den Rechner“
        wird dann ohne Modell-Parser erkannt.)"""
        return str(name or "").strip().lower() in {**KNOWN_APPS, **self._apps}

    def app_aliases(self, name: str) -> set[str]:
        """Alle Namen, unter denen config/apps.json und WindowsAgentService dasselbe Programm kennen."""
        return app_aliases(name, self._apps)

    # ------------------------------------------------------------------
    def focus_window(self, name: str) -> bool:
        """Dünne Weiterleitung — keine zweite pygetwindow-Logik pflegen."""
        return self.windows_agent.switch_to_window(name)

    # ------------------------------------------------------------------
    # Browser (Beta 3.5)
    # ------------------------------------------------------------------
    def _installed_browser_path(self, name: str) -> str | None:
        """Pfad zur .exe von "chrome"/"brave"/"edge" — erst die Windows-Registrierung (App Paths),
        dann die üblichen Installationsordner. None, wenn nicht installiert."""
        exe = BROWSER_EXE.get(name)
        if not exe:
            return None
        if sys.platform == "win32":
            try:
                import winreg

                for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                    try:
                        with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as key:
                            value, _ = winreg.QueryValueEx(key, "")
                            if value and os.path.isfile(value):
                                return value
                    except OSError:
                        continue
            except ImportError:
                pass
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(variable)
            if base:
                candidate = os.path.join(base, _BROWSER_SUBPATH[name])
                if os.path.isfile(candidate):
                    return candidate
        return None

    def _configured_browser(self) -> tuple[str, str] | None:
        """`apps.browser` aus settings.json: leer = nichts festgelegt; sonst ein Name (chrome/brave/edge,
        oder ein Programmname im PATH) oder der volle Pfad zur .exe. (name, pfad) oder None, wenn
        nichts festgelegt ist ODER der Eintrag nicht auffindbar war (dann greift die Reihenfolge)."""
        value = cfg_get(self._settings, "apps.browser", "")
        value = value.strip().strip('"') if isinstance(value, str) else ""
        if not value:
            return None
        if os.path.isfile(value):
            return Path(value).stem.lower(), value
        lowered = value.lower()
        path = self._installed_browser_path(lowered) or shutil.which(value)
        if path:
            return lowered, path
        logger.warning("apps.browser=%r nicht gefunden — nutze Chrome/Brave/Edge oder den Standard-Browser", value)
        return None

    def resolve_browser(self) -> tuple[str, str] | None:
        """Welcher Browser für "öffne den Browser"? Erst `apps.browser`, dann Chrome, Brave, Edge.
        (name, pfad) oder None, wenn keiner gefunden wurde."""
        configured = self._configured_browser()
        if configured:
            return configured
        for name in BROWSER_ORDER:
            path = self._installed_browser_path(name)
            if path:
                return name, path
        return None

    def start_browser(self) -> bool:
        """"Öffne den Browser" ohne Adresse: startet den nach resolve_browser() gewählten."""
        found = self.resolve_browser()
        if not found:
            logger.warning("Kein Browser gefunden (apps.browser leer, Chrome/Brave/Edge nicht installiert)")
            return False
        name, path = found
        try:
            os.startfile(path)  # noqa: S606
            logger.info("Browser gestartet: %s (%s)", name, path)
            return True
        except OSError as exc:
            logger.warning("Browser %s konnte nicht starten: %s", path, exc)
            return False

    # ------------------------------------------------------------------
    # Apps schließen (Beta 3.4)
    # ------------------------------------------------------------------
    def _executables_for(self, key: str) -> list[str]:
        """Mögliche Prozessnamen (klein, mit .exe) für einen gesprochenen App-Namen."""
        names: list[str] = []

        def add(exe: str | None) -> None:
            if exe:
                exe = exe.strip().lower()
                if exe and exe not in names:
                    names.append(exe)

        if key in BROWSER_ALIASES:
            configured = self._configured_browser()
            if configured:
                add(os.path.basename(configured[1]))
            for browser in BROWSER_ORDER:
                add(BROWSER_EXE[browser])
            add("firefox.exe")
            return names
        target = self._apps.get(key)
        if target:
            base = os.path.basename(str(target)).strip()
            add(base if base.lower().endswith(".exe") else base + ".exe")
        add(BROWSER_EXE.get(key))
        compact = key.replace(" ", "")
        add(compact + ".exe")
        add(key + ".exe")
        return names

    def _app_windows(self, executables: list[str], titles=()) -> list[tuple[int, str]]:
        """Sichtbare Top-Level-Fenster (hwnd, Prozessname) der genannten Programme — dazu Store-App-Fenster
        (STORE_APP_FRAME), deren Titel genau einer der `titles` ist. Nur Windows; wirft bei einem Fehler
        (Aufrufer meldet dann ehrlich "kann ich nicht")."""
        if sys.platform != "win32":
            raise OSError("nur unter Windows")
        import ctypes
        from ctypes import wintypes

        import psutil

        user32 = ctypes.windll.user32
        wanted = {exe.lower() for exe in executables}
        wanted_titles = {str(title).strip().lower() for title in titles if str(title).strip()}
        found: list[tuple[int, str]] = []
        names: dict[int, str] = {}

        def process_name(pid: int) -> str:
            if pid not in names:
                try:
                    names[pid] = psutil.Process(pid).name().lower()
                except (psutil.Error, OSError):
                    names[pid] = ""
            return names[pid]

        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def callback(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                name = process_name(int(pid.value))
                if int(pid.value) == os.getpid():
                    return True
                if name in wanted:
                    found.append((int(hwnd), name))
                elif name == STORE_APP_FRAME and wanted_titles:
                    buffer = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(hwnd) + 1)
                    user32.GetWindowTextW(hwnd, buffer, len(buffer))
                    if buffer.value.strip().lower() in wanted_titles:
                        found.append((int(hwnd), name))
            return True

        user32.EnumWindows(enum_proc(callback), 0)
        return found

    def _post_close(self, hwnd: int) -> bool:
        """Bittet ein Fenster höflich, sich zu schließen (WM_CLOSE) — kein Beenden mit Gewalt."""
        import ctypes

        return bool(ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0))

    def close_app(self, name: str) -> str:
        """Schließt die Fenster einer App höflich und meldet EHRLICH, was daraus wurde:
        closed (alle Fenster sind weg) | not_running (kein sichtbares Fenster) |
        still_open (Fenster wurden gebeten, sind aber noch da — z.B. "Speichern?"-Rückfrage) |
        protected (Windows-Oberfläche, Konsole, Trinity selbst) | unavailable (Name unbekannt
        oder die Windows-Funktion fehlt). Nie ein Beenden mit Gewalt (siehe Moduldoc)."""
        key = (name or "").strip().lower()
        if not key:
            return UNAVAILABLE
        executables = self._executables_for(key)
        titles = self.app_aliases(key) | {key}
        if any(exe in PROTECTED_PROCESSES for exe in executables):
            logger.info("close_app(%s): geschützt, wird nicht geschlossen", name)
            return PROTECTED
        try:
            windows = self._app_windows(executables, titles=titles)
            started = max((at for app, at in self._started.items() if app in titles), default=None)
            while not windows and started is not None and time.monotonic() - started < self.start_grace_seconds:
                time.sleep(0.25)                 # eben selbst gestartet: kurz auf das Fenster warten
                windows = self._app_windows(executables, titles=titles)
        except Exception as exc:  # noqa: BLE001 — Regel 4/10: nie crashen, ehrlich "kann ich nicht"
            logger.warning("close_app(%s): Fenster konnten nicht ermittelt werden: %s", name, exc)
            return UNAVAILABLE
        if not windows:
            return NOT_RUNNING
        asked = 0
        for hwnd, process in windows:
            if process in PROTECTED_PROCESSES:
                continue
            try:
                if self._post_close(hwnd):
                    asked += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("close_app(%s): Fenster %s ließ sich nicht ansprechen: %s", name, hwnd, exc)
        if asked == 0:
            return UNAVAILABLE
        deadline = time.monotonic() + self.close_wait_seconds
        while time.monotonic() < deadline:
            time.sleep(0.25)
            try:
                if not self._app_windows(executables, titles=titles):
                    logger.info("close_app(%s): %d Fenster geschlossen", name, asked)
                    return CLOSED
            except Exception as exc:  # noqa: BLE001
                logger.warning("close_app(%s): Kontrolle fehlgeschlagen: %s", name, exc)
                return UNAVAILABLE
        logger.info("close_app(%s): %d Fenster gebeten, aber noch offen", name, asked)
        return STILL_OPEN
