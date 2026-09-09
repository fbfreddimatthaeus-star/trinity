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
Methode, genau wie WindowsAgentService.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger("trinity.control_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APPS_CONFIG_PATH = PROJECT_ROOT / "config" / "apps.json"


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
    def __init__(self, windows_agent):
        self.windows_agent = windows_agent
        self._apps = _load_apps_config()

    # ------------------------------------------------------------------
    def open_browser(self, url: str) -> bool:
        """Öffnet `url` im Standard-Browser des Nutzers (siehe Moduldoc —
        nicht zu verwechseln mit WindowsAgentService.open_browser())."""
        if not url or not url.strip():
            return False
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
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
        target = self._apps.get(key)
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
        return self.windows_agent.open_app(name)

    # ------------------------------------------------------------------
    def focus_window(self, name: str) -> bool:
        """Dünne Weiterleitung — keine zweite pygetwindow-Logik pflegen."""
        return self.windows_agent.switch_to_window(name)
