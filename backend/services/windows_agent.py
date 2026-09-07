"""
WindowsAgentService — Windows-Steuerung für den `windows`-Intent.

Sicherheitsregel (CLAUDE.md, nie brechen): keine destruktiven Aktionen
(löschen, formatieren) ohne Panel-Bestätigung. Konsequenz hier: es gibt in
dieser Klasse schlicht KEINE `delete_*`/`format_*`-Methode — nicht "prüft
vor dem Löschen", sondern die Fähigkeit existiert im Code gar nicht. Alle
Methoden fangen ihre eigenen Fehler ab und geben `False`/leere Werte statt
Exceptions zurück (Regel 4/10) — ein fehlendes zweites Fenster oder ein
falscher App-Name darf Trinity nie zum Absturz bringen.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

logger = logging.getLogger("trinity.windows_agent")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Ein paar geläufige Kurznamen -> tatsächlicher Windows-Befehl. os.startfile()
# kennt registrierte App-Namen nicht direkt (nur Dateipfade/URL-Handler) —
# diese Zuordnung deckt die häufigsten Sprachbefehle ab, alles andere läuft
# über den allgemeinen `start`-Fallback.
KNOWN_APPS = {
    "notepad": "notepad.exe",
    "editor": "notepad.exe",
    "rechner": "calc.exe",
    "taschenrechner": "calc.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "explorer": "explorer.exe",
    "dateimanager": "explorer.exe",
    "task-manager": "taskmgr.exe",
    "taskmanager": "taskmgr.exe",
    "paint": "mspaint.exe",
}


class WindowsAgentService:
    # ------------------------------------------------------------------
    # Apps öffnen
    # ------------------------------------------------------------------
    def open_app(self, name: str) -> bool:
        target = KNOWN_APPS.get(name.strip().lower(), name.strip())
        try:
            os.startfile(target)  # noqa: S606 — bewusst, das ist der Zweck dieser Methode
            logger.info("App geöffnet: %s", target)
            return True
        except OSError as exc:
            logger.warning("os.startfile('%s') fehlgeschlagen (%s) — versuche 'start'-Fallback", target, exc)
            try:
                # WICHTIG (real beobachtet): `start` meldet bei GUI-Apps quasi
                # immer Erfolg, selbst wenn der Zielname gar nicht existiert
                # (fire-and-forget, Windows prüft das nicht synchron) — ein
                # `True` hier ist deshalb "Befehl wurde abgeschickt", KEINE
                # Garantie dass die App wirklich läuft. Für bekannte Namen
                # (KNOWN_APPS) ist das kein Problem, echte .exe-Namen sind
                # zuverlässig; bei frei erratenen Namen (z.B. vom LLM
                # übersetzt) kann das optimistisch sein.
                subprocess.Popen(["cmd", "/c", "start", "", target], shell=False)
                return True
            except OSError as exc2:
                logger.error("App konnte nicht geöffnet werden: %s (%s)", target, exc2)
                return False

    # ------------------------------------------------------------------
    # Fenster steuern
    # ------------------------------------------------------------------
    def list_windows(self) -> list[str]:
        try:
            import pygetwindow as gw

            return [t for t in gw.getAllTitles() if t.strip()]
        except Exception as exc:  # noqa: BLE001
            logger.warning("Fensterliste nicht verfügbar: %s", exc)
            return []

    def switch_to_window(self, title_substring: str) -> bool:
        try:
            import pygetwindow as gw

            needle = title_substring.strip().lower()
            for title in gw.getAllTitles():
                if needle and needle in title.lower():
                    win = gw.getWindowsWithTitle(title)[0]
                    if win.isMinimized:
                        win.restore()
                    win.activate()
                    logger.info("Zu Fenster gewechselt: %s", title)
                    return True
            logger.info("Kein Fenster mit '%s' im Titel gefunden", title_substring)
            return False
        except Exception as exc:  # noqa: BLE001
            logger.warning("Fensterwechsel fehlgeschlagen: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Dateien — bewusst nur kopieren/verschieben, kein delete_*
    # ------------------------------------------------------------------
    def copy_file(self, src: str, dst: str) -> bool:
        try:
            shutil.copy2(src, dst)
            logger.info("Datei kopiert: %s -> %s", src, dst)
            return True
        except OSError as exc:
            logger.warning("Kopieren fehlgeschlagen (%s -> %s): %s", src, dst, exc)
            return False

    def move_file(self, src: str, dst: str) -> bool:
        try:
            shutil.move(src, dst)
            logger.info("Datei verschoben: %s -> %s", src, dst)
            return True
        except OSError as exc:
            logger.warning("Verschieben fehlgeschlagen (%s -> %s): %s", src, dst, exc)
            return False

    # ------------------------------------------------------------------
    # Zwischenablage
    # ------------------------------------------------------------------
    def get_clipboard(self) -> str:
        try:
            import pyperclip

            return pyperclip.paste()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Zwischenablage nicht lesbar: %s", exc)
            return ""

    def set_clipboard(self, text: str) -> bool:
        try:
            import pyperclip

            pyperclip.copy(text)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Zwischenablage nicht beschreibbar: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Browser (Playwright) — eigenes, sichtbares, von Trinity gesteuertes
    # Chromium-Fenster (nicht der Standardbrowser des Nutzers). Bleibt offen
    # zurück (kein page.close()/browser.close() am Ende) — der Nutzer soll
    # das Ergebnis sehen können, nicht ein sofort wieder verschwindendes
    # Fenster.
    # ------------------------------------------------------------------
    def open_browser(self, url: str) -> bool:
        try:
            from playwright.sync_api import sync_playwright

            if not url.startswith(("http://", "https://")):
                url = "https://" + url

            playwright = sync_playwright().start()
            browser = playwright.chromium.launch(headless=False)
            page = browser.new_page()
            page.goto(url, timeout=15000)
            logger.info("Browser geöffnet: %s", url)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Browser konnte nicht geöffnet werden (%s): %s", url, exc)
            return False
