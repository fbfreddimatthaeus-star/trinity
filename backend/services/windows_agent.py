"""
WindowsAgentService — steuert Windows auf Zuruf: Apps oeffnen, aktives Fenster
wechseln, Dateien kopieren/verschieben, Browser steuern (Playwright),
Zwischenablage lesen/schreiben.

Architektur-Regel 4: Try/Except mit Fallback, kein Absturz durch fehlende
Hardware/Software (z.B. wenn eine App nicht installiert ist oder Playwright
keinen Browser findet) — jede Methode gibt eine Statusmeldung zurueck statt
eine Exception nach aussen zu werfen.

Sicherheitsregel (Phase B): Keine destruktiven Aktionen ohne explizite
Bestaetigung. Dieser Service bietet bewusst KEINE Methode zum Loeschen oder
Formatieren an — das ist technisch nicht moeglich, nicht nur eine
Verhaltensregel (gleiches Prinzip wie beim fehlenden gmail.send-Scope in
GmailService).
"""
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from .config import load_settings
from .logger import get_logger

logger = get_logger("windows_agent")

# Bekannte App-Namen -> Startbefehl. Erweiterbar per config.windows_agent.app_aliases,
# ohne Code-Aenderung. Startbefehl muss im PATH liegen oder ein Windows-Standardbefehl sein.
DEFAULT_APP_ALIASES = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "firefox": "firefox",
    "edge": "msedge",
    "opera": "opera",
    "explorer": "explorer",
    "dateien": "explorer",
    "obsidian": "obsidian",
    "notepad": "notepad",
    "editor": "notepad",
    "notizen": "notepad",
    "taschenrechner": "calc",
    "rechner": "calc",
    "calc": "calc",
    "vscode": "code",
    "vs code": "code",
    "visual studio code": "code",
}


class WindowsAgentService:
    def __init__(self):
        settings = load_settings()
        cfg = settings.get("windows_agent", {})
        self.enabled = cfg.get("enabled", True)
        aliases = dict(DEFAULT_APP_ALIASES)
        aliases.update(cfg.get("app_aliases", {}))
        self._app_aliases = aliases
        # Playwright-Browser wird lazy gestartet (erst beim ersten Browser-Befehl),
        # damit ein normaler Sprachbefehl ("oeffne Rechner") keinen Browser-Prozess
        # mitstartet.
        self._playwright = None
        self._browser = None
        self._page = None

    # --- Apps oeffnen ------------------------------------------------------------
    def open_app(self, name: str) -> str:
        """Oeffnet eine Anwendung per Name (Alias oder direkter Befehl)."""
        key = name.strip().lower()
        command = self._app_aliases.get(key, name.strip())
        try:
            subprocess.Popen(command, shell=True)
            logger.info(f"App gestartet: '{command}' (angefragt: '{name}')")
            return f"{name} wird geöffnet."
        except Exception as e:
            logger.error(f"Konnte '{command}' nicht starten: {e}")
            return f"Ich konnte {name} nicht öffnen — ist die App installiert und im PATH?"

    # --- Aktives Fenster wechseln --------------------------------------------------
    @staticmethod
    def _unlock_foreground_switch():
        """Windows verhindert standardmaessig, dass Hintergrundprozesse den
        Fokus stehlen (Anti-Focus-Stealing). Ein kurzer, unschaedlicher
        Alt-Tastendruck zaehlt als 'letzte Nutzereingabe' und schaltet
        SetForegroundWindow() fuer den naechsten Aufruf frei — Standard-Workaround."""
        try:
            import win32api
            import win32con

            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        except Exception:
            pass  # kein pywin32/keine Wirkung -> activate() versucht es trotzdem

    def switch_to_window(self, title_contains: str) -> str:
        """Bringt das erste Fenster, dessen Titel `title_contains` enthaelt, in
        den Vordergrund. Erfordert pygetwindow (Windows-only, keine Wirkung wenn
        das Paket/Feature nicht verfuegbar ist — dann sauberer Fehlertext)."""
        try:
            import pygetwindow as gw

            matches = [
                t for t in gw.getAllTitles()
                if t.strip() and title_contains.lower() in t.lower()
            ]
            if not matches:
                return f"Ich habe kein offenes Fenster mit '{title_contains}' im Titel gefunden."
            win = gw.getWindowsWithTitle(matches[0])[0]
            if win.isMinimized:
                win.restore()
            self._unlock_foreground_switch()
            win.activate()
            logger.info(f"Fenster aktiviert: {matches[0]}")
            return f"{matches[0]} ist jetzt im Vordergrund."
        except Exception as e:
            logger.error(f"Fensterwechsel zu '{title_contains}' fehlgeschlagen: {e}")
            return f"Ich konnte nicht zu '{title_contains}' wechseln: {e}"

    def list_open_windows(self) -> list:
        try:
            import pygetwindow as gw
            return [t for t in gw.getAllTitles() if t.strip()]
        except Exception as e:
            logger.error(f"Fensterliste nicht verfuegbar: {e}")
            return []

    # --- Dateien kopieren/verschieben (NIEMALS loeschen) --------------------------
    def copy_file(self, src: str, dst: str) -> str:
        try:
            shutil.copy2(src, dst)
            logger.info(f"Kopiert: {src} -> {dst}")
            return f"Kopiert nach {dst}."
        except Exception as e:
            logger.error(f"Kopieren '{src}' -> '{dst}' fehlgeschlagen: {e}")
            return f"Kopieren fehlgeschlagen: {e}"

    def move_file(self, src: str, dst: str) -> str:
        try:
            shutil.move(src, dst)
            logger.info(f"Verschoben: {src} -> {dst}")
            return f"Verschoben nach {dst}."
        except Exception as e:
            logger.error(f"Verschieben '{src}' -> '{dst}' fehlgeschlagen: {e}")
            return f"Verschieben fehlgeschlagen: {e}"

    # --- Zwischenablage --------------------------------------------------------------
    def read_clipboard(self) -> str:
        try:
            import pyperclip
            return pyperclip.paste()
        except Exception as e:
            logger.error(f"Zwischenablage lesen fehlgeschlagen: {e}")
            return ""

    def write_clipboard(self, text: str) -> bool:
        try:
            import pyperclip
            pyperclip.copy(text)
            return True
        except Exception as e:
            logger.error(f"Zwischenablage schreiben fehlgeschlagen: {e}")
            return False

    # --- Browser (Playwright) -----------------------------------------------------
    def _ensure_browser(self):
        if self._page is not None:
            return
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        # Bevorzugt sichtbar (headless=False) starten, damit Trinity als Operator
        # erkennbar bleibt (Nutzer soll sehen was passiert). Manche Umgebungen
        # (z.B. eingeschraenkte/Remote-Sessions ohne vollen Desktop-Prozesszugriff)
        # koennen den vollen chrome.exe-Prozess nicht spawnen ("spawn UNKNOWN") —
        # dann faellt dieser Service automatisch auf headless zurueck statt
        # abzustuerzen (Architektur-Regel 4).
        try:
            self._browser = self._playwright.chromium.launch(headless=False)
            logger.info("Playwright-Browser gestartet (sichtbar).")
        except Exception as e:
            logger.warning(f"Sichtbarer Browser-Start fehlgeschlagen ({e}), Fallback auf headless.")
            self._browser = self._playwright.chromium.launch(headless=True)
            logger.info("Playwright-Browser gestartet (headless-Fallback).")
        self._page = self._browser.new_page()

    def browser_open_url(self, url: str) -> str:
        try:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            self._ensure_browser()
            self._page.goto(url, timeout=15000)
            logger.info(f"Browser-Tab geoeffnet: {url}")
            return f"Seite geöffnet: {url}"
        except Exception as e:
            logger.error(f"Browser-Navigation zu '{url}' fehlgeschlagen: {e}")
            return f"Konnte {url} nicht öffnen: {e}"

    def browser_read_text(self, max_chars: int = 2000) -> str:
        try:
            if self._page is None:
                return "Kein Browser-Tab offen."
            return self._page.inner_text("body")[:max_chars]
        except Exception as e:
            logger.error(f"Seiteninhalt lesen fehlgeschlagen: {e}")
            return ""

    def close_browser(self):
        try:
            if self._browser:
                self._browser.close()
            if self._playwright:
                self._playwright.stop()
        except Exception as e:
            logger.warning(f"Browser-Schliessen fehlgeschlagen: {e}")
        finally:
            self._page = None
            self._browser = None
            self._playwright = None


if __name__ == "__main__":
    # Direkter Test ohne Mikrofon/Orchestrator: python -m backend.services.windows_agent
    svc = WindowsAgentService()

    print("=== App oeffnen (Rechner) ===")
    print(svc.open_app("Rechner"))

    print("\n=== Offene Fenster ===")
    for t in svc.list_open_windows()[:10]:
        print(" -", t)

    print("\n=== Zwischenablage ===")
    svc.write_clipboard("Trinity Windows-Agent Test")
    print("Geschrieben + gelesen:", svc.read_clipboard())
