"""
FocusModeService — "Deep Work Modus" (Capabilities-Tracker, Phase 2, Punkt 2).

Bewusst schlanke Umsetzung der Vision-Beschreibung ("Trinity erkennt
Flow-Zustaende und schuetzt sie aktiv"): eine echte automatische
Flow-Erkennung braucht Signale (Tastatur-/Maus-Aktivitaet, offene Fenster,
Tageszeit-Muster), die Trinity aktuell nicht zuverlaessig auswerten kann.
Statt das zu simulieren, ist der Modus manuell per Sprachbefehl an/aus
schaltbar ("Fokus-Modus starten"/"...beenden") — das erfuellt den
eigentlichen Kern der Anforderung (Benachrichtigungen puffern statt
loeschen/unterbrechen, ehrliche Auswertung danach) ohne unzuverlaessige
Heuristiken vorzutaeuschen.

Architektur-Regel 4: reine In-Memory-Buchhaltung, kein externer Call, kann
nicht abstuerzen. focus_mode.enabled=false schaltet das Feature komplett ab
(Orchestrator-Intent bleibt dann unerreichbar, siehe orchestrator.py).

Bewusst NICHT umgesetzt (aus der Vision-Beschreibung, aber ausserhalb des
aktuellen Umfangs): "nur echte Krisen kommen durch" waehrend Deep Work. Eine
zuverlaessige Dringlichkeits-Einschaetzung braucht mehr Kontext als ein
Titel/Text-Paar liefert — lieber ALLES puffern (keine falsche Sicherheit
vortaeuschen) als eine unzuverlaessige Heuristik "wichtig" markieren zu
lassen, wenn es das nicht ist.
"""
import threading
import time
from typing import List, Optional, Tuple

from .config import load_settings
from .logger import get_logger

logger = get_logger("focus_mode")


class FocusModeService:
    def __init__(self):
        settings = load_settings()
        cfg = settings.get("focus_mode", {})
        self.enabled = cfg.get("enabled", True)

        self._lock = threading.Lock()
        self._active = False
        self._started_at: Optional[float] = None
        self._buffered: List[Tuple[str, str]] = []  # (title, body)

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active

    def start(self):
        with self._lock:
            self._active = True
            self._started_at = time.monotonic()
            self._buffered = []
        logger.info("Fokus-Modus gestartet — Benachrichtigungen werden bis zum Beenden gepuffert.")

    def buffer_notice(self, title: str, body: str) -> bool:
        """Wird von TrinityCore.notify() aufgerufen. Gibt True zurueck wenn die
        Nachricht gepuffert wurde (Fokus-Modus aktiv), False wenn sie normal
        durchgereicht werden soll."""
        with self._lock:
            if not self._active:
                return False
            self._buffered.append((title, body))
            return True

    def stop(self) -> Tuple[float, List[Tuple[str, str]]]:
        """Beendet den Fokus-Modus. Gibt (Dauer in Minuten, gepufferte Nachrichten)
        zurueck. Aufruf bei bereits inaktivem Modus liefert (0.0, [])."""
        with self._lock:
            if not self._active or self._started_at is None:
                return 0.0, []
            duration_minutes = (time.monotonic() - self._started_at) / 60
            buffered = self._buffered
            self._active = False
            self._started_at = None
            self._buffered = []
        logger.info(
            f"Fokus-Modus beendet nach {duration_minutes:.1f} Min. "
            f"({len(buffered)} gepufferte Benachrichtigung(en))."
        )
        return duration_minutes, buffered


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.focus_mode
    svc = FocusModeService()
    assert not svc.is_active

    # Vor dem Start: Nachrichten werden nicht gepuffert, sollen normal durchgehen.
    assert svc.buffer_notice("Test", "vor Start") is False

    svc.start()
    assert svc.is_active
    assert svc.buffer_notice("Self-Optimize", "Vorschlag X") is True
    assert svc.buffer_notice("Budget", "80% erreicht") is True

    duration, buffered = svc.stop()
    assert not svc.is_active
    assert len(buffered) == 2
    print(f"OK: {duration:.4f} Min., gepuffert: {buffered}")

    # Erneutes Stoppen ohne aktiven Modus: sauber (0.0, []), kein Fehler.
    duration2, buffered2 = svc.stop()
    assert duration2 == 0.0 and buffered2 == []
    print("OK: stop() bei inaktivem Modus liefert (0.0, [])")
