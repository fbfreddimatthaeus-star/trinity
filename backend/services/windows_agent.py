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
import re
import shutil
import sys
import time
from pathlib import Path

logger = logging.getLogger("trinity.windows_agent")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Ein paar geläufige Kurznamen -> tatsächlicher Windows-Befehl. os.startfile()
# kennt registrierte App-Namen nicht direkt (nur Dateipfade/URL-Handler) —
# diese Zuordnung deckt die häufigsten Sprachbefehle ab, alles andere sucht
# find_app() im Suchpfad und im Startmenü.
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
    # 2026-10-23 (live gemessen): der Parser übersetzt „Einstellungen“ zu „Settings“ und „Eingabeaufforderung“ zu
    # „cmd“/„Command Prompt“ — so finden open_app und der Namensabgleich im Orchestrator (app_named_in) beide
    "einstellungen": "ms-settings:",
    "settings": "ms-settings:",
    "eingabeaufforderung": "cmd.exe",
    "kommandozeile": "cmd.exe",
    "command prompt": "cmd.exe",
    "cmd": "cmd.exe",
}


def app_aliases(name: str, extra: dict | None = None) -> set[str]:
    """Alle Namen desselben Programms („Calculator“ -> rechner, taschenrechner, calc …) aus KNOWN_APPS und `extra`
    (config/apps.json). Ein unbekannter Name ist nur er selbst."""
    key = str(name or "").strip().lower()
    table = {**KNOWN_APPS, **(extra or {})}
    target = str(table.get(key) or "").lower()
    if not target:
        return {key} if key else set()
    return {alias for alias, exe in table.items() if str(exe).lower() == target}


# Fähigkeiten-Test 2026-10-28 (echt): „Verschiebe bericht.txt vom Desktop in den Ordner Dokumente“ -> der Parser
# lieferte C:\Users\%username%\Dokumente — %username% wurde nie aufgelöst, und der Ordner heißt in Wahrheit
# Documents (oder liegt bei OneDrive). Gesprochener Name -> (Windows-KNOWNFOLDERID, Ordner unter dem Profil).
_KNOWN_FOLDERS = {
    "desktop": ("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "Desktop"),
    "dokumente": ("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}", "Documents"),
    "downloads": ("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
    "bilder": ("{33E28130-4E1E-4676-835A-98395C3BC3BB}", "Pictures"),
    "musik": ("{4BD8D571-6D19-48D3-BE97-422220080E43}", "Music"),
    "videos": ("{18989B1D-99B5-455B-841C-AB7C74E4DDFC}", "Videos"),
}
_FOLDER_NAMES = {"desktop": "desktop", "schreibtisch": "desktop", "dokumente": "dokumente", "documents": "dokumente",
                 "eigene dateien": "dokumente", "downloads": "downloads", "bilder": "bilder", "pictures": "bilder",
                 "musik": "musik", "music": "musik", "videos": "videos"}


def known_folder(name: str) -> Path | None:
    """Echter Ort eines Benutzerordners („Dokumente“ -> …\\Documents, auch bei OneDrive) oder None."""
    key = _FOLDER_NAMES.get(str(name or "").strip().lower())
    if key is None:
        return None
    folder_id, english = _KNOWN_FOLDERS[key]
    if sys.platform == "win32":
        try:
            import ctypes
            import uuid
            from ctypes import wintypes

            guid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(folder_id).bytes_le)
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
                path = out.value
                ctypes.windll.ole32.CoTaskMemFree(ctypes.cast(out, wintypes.LPVOID))
                if path:
                    return Path(path)
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann der übliche Ort unter dem Profil
            logger.debug("SHGetKnownFolderPath(%s) fehlgeschlagen: %s", key, exc)
    return Path.home() / english


def resolve_user_path(raw: str) -> str:
    """Pfad, wie ihn der Parser liefert -> wirklicher Pfad: %VARIABLEN% auflösen; existiert er dann nicht, einen
    gesprochenen Benutzerordner („C:\\Users\\%username%\\Dokumente\\x“, „Desktop\\x“, „~/Downloads“) auf seinen echten
    Ort umbiegen. Ein existierender Pfad bleibt, wie er ist."""
    path = os.path.expandvars(str(raw or "").strip().strip('"'))
    if not path or os.path.exists(path):
        return path
    parts = [part for part in re.split(r"[\\/]+", path) if part]
    start = None
    if len(parts) >= 3 and re.fullmatch(r"[a-zA-Z]:", parts[0]) and parts[1].lower() in ("users", "benutzer"):
        start = 3                                      # C:\Users\<wer auch immer>\<Ordner>\…
    elif parts and parts[0] == "~":
        start = 1
    elif parts and not re.fullmatch(r"[a-zA-Z]:", parts[0]):
        start = 0                                      # Desktop\bericht.txt
    if start is None or start >= len(parts):
        return path
    base = known_folder(parts[start])
    if base is None:
        return path
    candidate = base.joinpath(*parts[start + 1:])
    return str(candidate) if candidate.exists() or candidate.parent.exists() else path


def _start_menu_dirs() -> list[Path]:
    """Startmenü-Programme für alle Nutzer und für den Nutzer, unter dem Trinity läuft."""
    return [Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            for base in (os.environ.get("ProgramData"), os.environ.get("APPDATA")) if base]


START_MENU_DIRS = _start_menu_dirs()
_UNINSTALL_WORDS = ("uninstall", "deinstall", "entfern", "remove")


def find_app(name: str) -> str | None:
    """Wo liegt ein Programm, das os.startfile unter seinem Namen nicht findet? Erst der Suchpfad (mit .exe, .cmd …),
    dann eine Verknüpfung im Startmenü — Steam oder Discord tragen sich nur dort ein. Eine Verknüpfung „Outlook
    (classic)“ gilt für „Outlook“, Deinstallations-Verknüpfungen nie. None: auf diesem PC nicht zu finden."""
    name = str(name or "").strip()
    if not name:
        return None
    found = shutil.which(name)
    if found:
        return found
    wanted = name.casefold()
    close = None
    for root in START_MENU_DIRS:
        try:
            links = sorted(Path(root).rglob("*.lnk"))
        except OSError:
            continue
        for link in links:
            stem = link.stem.casefold()
            if any(word in stem for word in _UNINSTALL_WORDS):
                continue
            if stem == wanted:
                return str(link)
            if close is None and stem.startswith(f"{wanted} "):
                close = str(link)
    return close


class WindowsAgentService:
    # keyboard_type(): so lange bekommt die Ziel-App für Strg+V, bevor die alte
    # Zwischenablage zurückkommt (zu früh -> sie fügt den ALTEN Inhalt ein).
    clipboard_restore_delay = 0.5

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
            # 2026-10-23 (echt im Log): hier lief früher `cmd /c start` — das meldet auch bei Namen Erfolg, die Windows
            # gar nicht findet („Obsidian geöffnet.“, Obsidian war für diesen Nutzer nirgends installiert; Steam und
            # Discord, nur im Startmenü eingetragen, fand es ebenso wenig). Gestartet wird nur noch, was find_app findet.
            found = find_app(target)
            if not found:
                logger.warning("App '%s' nicht gefunden — weder os.startfile (%s) noch Suchpfad oder Startmenü", target, exc)
                return False
            try:
                os.startfile(found)  # noqa: S606
                logger.info("App geöffnet: %s -> %s", target, found)
                return True
            except OSError as exc2:
                logger.error("App konnte nicht geöffnet werden: %s (%s)", found, exc2)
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
        src, dst = resolve_user_path(src), resolve_user_path(dst)
        try:
            shutil.copy2(src, dst)
            logger.info("Datei kopiert: %s -> %s", src, dst)
            return True
        except OSError as exc:
            logger.warning("Kopieren fehlgeschlagen (%s -> %s): %s", src, dst, exc)
            return False

    def move_file(self, src: str, dst: str) -> bool:
        src, dst = resolve_user_path(src), resolve_user_path(dst)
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

            from backend.services.control_service import normalize_url

            url = normalize_url(url)  # "YouTube" -> echte Adresse statt https://YouTube
            if not url:
                return False

            playwright = sync_playwright().start()
            browser = playwright.chromium.launch(headless=False)
            page = browser.new_page()
            page.goto(url, timeout=15000)
            logger.info("Browser geöffnet: %s", url)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Browser konnte nicht geöffnet werden (%s): %s", url, exc)
            return False

    # ------------------------------------------------------------------
    # Echter PC-Modus (WebResearchAgent Feature 2) — steuert den ECHTEN
    # Desktop mit seinen echten Login-Sessions, für Anti-Bot-Schutz oder
    # Seiten, die im headless-Recherche-Browser (web_browser_service.py)
    # nicht funktionieren. Kontrolliert echte Maus/Tastatur — darf laut
    # Auftrag NUR nach expliziter Zustimmung im selben Turn aufgerufen
    # werden ("nutze meinen echten Browser"), nie selbstinitiiert und nie
    # als gespeicherter Zustand — siehe web_research_agent.py.research()
    # für die einzige Stelle, die diese Freigabe auswertet.
    # ------------------------------------------------------------------
    def take_screenshot(self) -> bytes | None:
        """Screenshot des gesamten (virtuellen, alle Monitore) Desktops als
        PNG-Bytes. Auftrag nennt 'win32api/mss' — hier bewusst PIL.ImageGrab
        (bereits Projekt-Abhängigkeit, siehe vision_service.py) statt eines
        weiteren, redundanten Screenshot-Pakets nur für denselben Zweck."""
        try:
            import io

            from PIL import ImageGrab

            image = ImageGrab.grab(all_screens=True)
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            return buf.getvalue()
        except Exception as exc:  # noqa: BLE001 — Regel 4: z.B. keine Anzeige verfügbar
            logger.warning("Screenshot des echten Desktops fehlgeschlagen: %s", exc)
            return None

    def mouse_click(self, x: int, y: int) -> bool:
        try:
            import pyautogui

            pyautogui.click(x, y)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Echter Mausklick auf (%s, %s) fehlgeschlagen: %s", x, y, exc)
            return False

    def keyboard_type(self, text: str) -> bool:
        """Tippt echten Text in das aktuell fokussierte Fenster. Bewusst
        NICHT über `pyautogui.typewrite()` (das simuliert einzelne
        Tastendrücke über eine feste Tastatur-Zuordnung und behandelt
        Umlaute/Unicode unzuverlässig — real relevant, Trinity ist
        deutschsprachig) — stattdessen über die Zwischenablage + Strg+V
        (`pyperclip` ist bereits Projekt-Abhängigkeit, siehe
        get_clipboard/set_clipboard oben), das funktioniert für jeden
        Unicode-Text zuverlässig. Seit 2026-09-26 wird ein vorheriger TEXT in
        der Zwischenablage danach wiederhergestellt (nach einer kurzen Pause,
        weil die Ziel-App Strg+V asynchron verarbeitet); Bilder/Dateien kann
        pyperclip nicht lesen — die bleiben wie bisher überschrieben."""
        if not text:
            return False
        try:
            import pyautogui
            import pyperclip

            try:
                previous = pyperclip.paste()
            except Exception:  # noqa: BLE001 — nicht lesbar: dann eben nicht wiederherstellen
                previous = None
            pyperclip.copy(text)
            pyautogui.hotkey("ctrl", "v")
            if previous:
                time.sleep(self.clipboard_restore_delay)
                try:
                    pyperclip.copy(previous)
                except Exception as exc:  # noqa: BLE001 — der Text ist trotzdem getippt
                    logger.debug("Zwischenablage nicht wiederhergestellt: %s", exc)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Echte Texteingabe fehlgeschlagen: %s", exc)
            return False

    def press_keys(self, *keys: str) -> bool:
        """Simuliert eine Tastenkombination (z.B. `press_keys('ctrl','l')`
        oder ein einzelnes `press_keys('enter')`) im echten PC-Modus. Reine
        Steuertasten — die Unicode-Einschränkung aus keyboard_type()s
        Docstring gilt hier nicht, deshalb bewusst eine eigene, einfachere
        Methode statt beides in eine zu quetschen."""
        if not keys:
            return False
        try:
            import pyautogui

            pyautogui.hotkey(*keys)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Tastenkombination %s fehlgeschlagen: %s", keys, exc)
            return False

    def focus_browser(self) -> bool:
        """Bringt einen bereits laufenden echten Browser in den Vordergrund
        — probiert gängige Browser-Fenstertitel-Fragmente der Reihe nach
        (dieselbe switch_to_window()-Logik wie überall sonst, keine zweite
        Fenster-Erkennung). True beim ersten Treffer, False wenn keiner der
        gängigen Browser gerade ein sichtbares Fenster hat."""
        for needle in ("Chrome", "Brave", "Edge", "Firefox"):
            if self.switch_to_window(needle):
                return True
        return False
