"""
GameModeService — Phase 7.3: erkennt ein laufendes Vollbild-Spiel und
entlastet dann VRAM + Voice Loop, damit Trinity das Spiel nicht ausbremst.

Erkennung (Prozessliste + Fenster-State, siehe Zieldatei 7.3.9): ein Prozess
aus game_mode.process_list läuft NICHT nur irgendwo im Hintergrund, sondern
ist gerade das Vordergrundfenster (GetForegroundWindow). Das deckt sowohl
klassisches Exclusive-Fullscreen als auch das heute überwiegende Borderless-
Fullscreen ab, ohne auf pixelgenaue Fenstergrößen-Vergleiche angewiesen zu
sein (die bei Multi-Monitor-Setups/DPI-Skalierung leicht falsch-negativ
werden). is_fullscreen() liefert zusätzlich einen best-effort Hinweis fürs
Logging/den Inspector, ist aber NICHT Voraussetzung für die Erkennung.

Kein Absturz wenn pywin32 fehlt oder kein Fenster im Vordergrund ist
(Regel 10) — dann erkennt Trinity einfach nie ein Spiel, arbeitet aber
völlig normal weiter.

Dieser Service liest nur und entscheidet "ist gerade ein Spiel aktiv?" —
was beim Rein-/Rauswechseln tatsächlich passiert (Ollama entladen, Wake-Word
an/aus, Sprachansage) steht bewusst in TrinityCore._enter_game_mode()/
_exit_game_mode() (main.py), damit dieser Service wie die anderen reine
Business-Logik bleibt und nichts von WebSockets/TTS weiß (siehe z.B.
graph_state_service.py für denselben Stil).
"""
from __future__ import annotations

import logging

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.game_mode")

# Erweiterbare Startauswahl bekannter Spiele-Prozesse (Zieldatei 7.3.12) —
# bewusst eine kleine, ehrliche Liste statt einer erfundenen "vollständigen"
# Abdeckung. Per settings.json (game_mode.process_list) frei erweiterbar,
# ohne Code-Änderung.
DEFAULT_PROCESS_LIST = [
    "steam.exe",
    "eldenring.exe",
    "cs2.exe",
    "valorant.exe",
    "valorant-win64-shipping.exe",
    "league of legends.exe",
    "leagueclient.exe",
    "fortniteclient-win64-shipping.exe",
    "cyberpunk2077.exe",
    # War Thunder — hat den Voice Loop in Phase 8 real während einer echten
    # Partie gestört (Fokus-Klau durch App-Start-/Fokus-Tests, siehe
    # STATUS.md "8.4 — PC-Steuerung"). Stand damals noch nicht auf der
    # Liste, genau das Szenario soll Game Modus verhindern.
    "aces.exe",
]


class GameModeService:
    def __init__(self, settings: dict):
        self.enabled = cfg_get(settings, "game_mode.enabled", True)
        self.check_interval_seconds = cfg_get(settings, "game_mode.check_interval_seconds", 30)
        configured = cfg_get(settings, "game_mode.process_list", None)
        process_list = configured if configured else DEFAULT_PROCESS_LIST
        self.process_list = {p.strip().lower() for p in process_list if p.strip()}

    # ------------------------------------------------------------------
    def _foreground_process_name(self) -> str | None:
        try:
            import psutil
            import win32gui
            import win32process

            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return None
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if not pid:
                return None
            return psutil.Process(pid).name().lower()
        except Exception as exc:  # noqa: BLE001 — Regel 10: nie crashen
            logger.debug("Vordergrundfenster-Prozess nicht ermittelbar: %s", exc)
            return None

    def is_fullscreen(self) -> bool | None:
        """Best-effort Zusatzinfo (Logging/Inspector) — vergleicht das
        Vordergrundfenster mit seiner Monitor-Auflösung. None wenn nicht
        ermittelbar (kein Fehler, siehe Moduldoc). NICHT Teil der
        eigentlichen check()-Entscheidung, siehe dortige Begründung."""
        try:
            import win32api
            import win32gui

            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return None
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            monitor = win32api.MonitorFromWindow(hwnd)
            mon_left, mon_top, mon_right, mon_bottom = win32api.GetMonitorInfo(monitor)["Monitor"]
            return left <= mon_left and top <= mon_top and right >= mon_right and bottom >= mon_bottom
        except Exception as exc:  # noqa: BLE001
            logger.debug("Fullscreen-Check nicht möglich: %s", exc)
            return None

    def check(self) -> str | None:
        """Gibt den erkannten Spiel-Prozessnamen zurück, oder None wenn
        gerade kein bekanntes Spiel im Vordergrund läuft. enabled=false ->
        immer None (Regel 9: jedes Feature einzeln abschaltbar)."""
        if not self.enabled:
            return None
        name = self._foreground_process_name()
        if name and name in self.process_list:
            return name
        return None
