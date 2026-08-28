"""
HandTrackingService — Platzhalter fuer TrinityOS Phase E (Hand-Gesten via
MediaPipe, ueber Webcam). In Phase D noch NICHT aktiv: definiert nur die
Schnittstelle, damit Phase E sie spaeter ohne Architektur-Aenderung
aktivieren kann (config.hand_tracking.enabled: true).

Gesten -> Bedeutung (siehe Phasenplan):
  open_hand  -> Trinity Builder oeffnen (Alternative zu Win+B / Sprachbefehl)
  fist       -> Trinity stoppt die aktuelle Aktion
  index_up   -> Trinity hoert zu (Alternative zum Wake-Word)

Architektur-Regel 3: kein Absturz, wenn mediapipe nicht installiert ist oder
keine Webcam vorhanden ist — enabled faellt dann automatisch auf False
zurueck statt eine Exception zu werfen, der Rest von Trinity startet normal.
"""
from typing import Callable, Optional

from .config import load_settings
from .logger import get_logger

logger = get_logger("hand_tracking")

GESTURE_ACTIONS = {
    "open_hand": "open_builder",
    "fist": "stop",
    "index_up": "listen",
}


class HandTrackingService:
    def __init__(self, on_gesture: Optional[Callable[[str], None]] = None):
        settings = load_settings()
        cfg = settings.get("hand_tracking", {})
        self.enabled = cfg.get("enabled", False)
        self.on_gesture = on_gesture
        self._mediapipe_available = self._check_mediapipe()

        if self.enabled and not self._mediapipe_available:
            logger.warning(
                "hand_tracking.enabled=true, aber 'mediapipe' ist nicht installiert "
                "(pip install mediapipe) — Feature bleibt inaktiv, kein Absturz."
            )
            self.enabled = False

    @staticmethod
    def _check_mediapipe() -> bool:
        try:
            import mediapipe  # noqa: F401
            return True
        except Exception:
            return False

    def start(self):
        """Startet die Kamera-Erkennungsschleife. In Phase D ein sicheres No-Op
        (Interface steht, die eigentliche MediaPipe-Verarbeitung kommt in
        Phase E) — Aufruf ist unabhaengig vom enabled-Status niemals ein
        Fehler."""
        if not self.enabled:
            logger.info("Hand-Tracking deaktiviert (Phase E noch nicht aktiviert).")
            return
        logger.warning(
            "Hand-Tracking-Interface ist vorbereitet, die eigentliche "
            "MediaPipe-Erkennungsschleife folgt erst in Phase E."
        )

    def stop(self):
        pass

    def _handle_gesture(self, gesture: str):
        """Wird ab Phase E pro erkannter Geste aus der Kamera-Schleife heraus
        aufgerufen und uebersetzt die Geste in eine Aktion fuer den Callback."""
        action = GESTURE_ACTIONS.get(gesture)
        if action and self.on_gesture:
            self.on_gesture(action)


if __name__ == "__main__":
    # Direkter Test ohne Kamera/Backend: python -m backend.services.hand_tracking
    svc = HandTrackingService()
    print(f"enabled={svc.enabled}, mediapipe verfuegbar={svc._mediapipe_available}")
    svc.start()
    print("Kein Absturz, auch ohne mediapipe/Webcam.")
