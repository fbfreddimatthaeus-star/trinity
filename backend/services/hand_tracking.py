"""
HandTrackingService — TrinityOS Phase E: Hand-Gesten via MediaPipe (ueber
Webcam). Das Interface stand bereits seit Phase D (siehe Docstring-Historie
unten) — dieser Batch (2026-08-31) implementiert die eigentliche
Erkennungsschleife.

Gesten -> Bedeutung:
  open_hand (MediaPipe "Open_Palm")  -> Trinity Builder oeffnen (wie Win+B / Sprachbefehl)
  fist (MediaPipe "Closed_Fist")     -> laufenden Gespraechs-Modus (Punkt "Zwischenmeldungen
                                         + Gespraechsmodus") sofort beenden
  index_up (MediaPipe "Pointing_Up") -> Trinity hoert zu (wie Win+J / Wake-Word)

Nutzt MediaPipes vortrainierten Gesture Recognizer (Tasks-API) statt eigener
Landmark-Geometrie — robuster und deutlich weniger Code als eine
handgeschriebene Klassifikation. Modell-Datei liegt unter
models/mediapipe/gesture_recognizer.task (nicht in Git, wie models/piper/):
  Download: https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/latest/gesture_recognizer.task

Architektur-Regel 4: kein Absturz, wenn mediapipe/opencv nicht installiert
sind, keine Webcam vorhanden ist, oder die Modell-Datei fehlt — enabled
faellt dann automatisch auf False zurueck bzw. die Kamera-Schleife beendet
sich sauber mit einer Log-Warnung, der Rest von Trinity startet normal.

WICHTIGER HINWEIS (2026-08-31): Die Kamera-Schleife selbst konnte in dieser
Sandbox NICHT mit einer echten Webcam getestet werden (keine Kamera
verfuegbar) — nur isoliert: mediapipe/opencv-Installation, Laden des
Gesture-Recognizer-Modells, ein synthetischer Aufruf mit einem leeren Bild
(liefert erwartungsgemaess keine Geste, kein Fehler). Bitte auf dem echten
PC mit einer echten Webcam gegenpruefen, bevor darauf vertraut wird.
"""
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from .config import load_settings, get_root_dir
from .logger import get_logger

logger = get_logger("hand_tracking")

GESTURE_ACTIONS = {
    "open_hand": "open_builder",
    "fist": "stop",
    "index_up": "listen",
}

# MediaPipes eingebaute Gesture-Recognizer-Kategorien -> unsere internen
# Gesten-Namen. Alle anderen erkannten Kategorien (Thumb_Up, Thumb_Down,
# Victory, ITSign, None) loesen bewusst nichts aus.
MEDIAPIPE_TO_GESTURE = {
    "Open_Palm": "open_hand",
    "Closed_Fist": "fist",
    "Pointing_Up": "index_up",
}

DEFAULT_MODEL_PATH = "models/mediapipe/gesture_recognizer.task"


class HandTrackingService:
    def __init__(self, on_gesture: Optional[Callable[[str], None]] = None):
        settings = load_settings()
        cfg = settings.get("hand_tracking", {})
        self.enabled = cfg.get("enabled", False)
        self.on_gesture = on_gesture
        self._camera_index = cfg.get("camera_index", 0)
        self._min_confidence = cfg.get("min_confidence", 0.6)
        self._consecutive_frames = cfg.get("consecutive_frames", 5)
        self._cooldown_seconds = cfg.get("cooldown_seconds", 2.0)
        self._model_path = cfg.get("model_path", DEFAULT_MODEL_PATH)
        self._mediapipe_available = self._check_mediapipe()

        if self.enabled and not self._mediapipe_available:
            logger.warning(
                "hand_tracking.enabled=true, aber 'mediapipe'/'opencv-python' sind "
                "nicht installiert (pip install mediapipe) — Feature bleibt inaktiv, "
                "kein Absturz."
            )
            self.enabled = False

    @staticmethod
    def _check_mediapipe() -> bool:
        try:
            import mediapipe  # noqa: F401
            import cv2  # noqa: F401
            return True
        except Exception:
            return False

    def start(self, stop_flag: Optional[Callable[[], bool]] = None):
        """Blockierend, gleiches Muster wie WakeWordService.listen(): laeuft
        bis stop_flag() True liefert. main.py startet das in einem eigenen
        Thread (siehe start_hand_tracking_thread)."""
        if not self.enabled:
            logger.info("Hand-Tracking deaktiviert (hand_tracking.enabled=false).")
            return
        try:
            self._run_camera_loop(stop_flag)
        except Exception as e:
            # Regel 4: die Kamera-Schleife darf nie den restlichen Backend-
            # Prozess mitreissen — nur dieses eine Feature faellt aus.
            logger.error(f"Hand-Tracking-Schleife mit Fehler beendet: {e}")

    def stop(self):
        """Bewusstes No-Op: die eigentliche Beendigung laeuft ueber den an
        start() uebergebenen stop_flag (main.py setzt _stop_background), wie
        beim Wake-Word-Listener. Diese Methode existiert nur fuer eine
        einheitliche Schnittstelle mit anderen Services."""
        pass

    def _run_camera_loop(self, stop_flag: Optional[Callable[[], bool]]):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision

        model_path = get_root_dir() / self._model_path
        if not model_path.exists():
            logger.warning(
                f"Gesture-Modell fehlt unter {model_path} — Hand-Tracking bleibt "
                "inaktiv. Download-URL siehe hand_tracking.py Docstring."
            )
            return

        cap = cv2.VideoCapture(self._camera_index)
        if not cap.isOpened():
            logger.warning(
                f"Konnte Kamera {self._camera_index} nicht oeffnen — Hand-Tracking "
                "bleibt inaktiv."
            )
            cap.release()
            return

        base_options = mp_python.BaseOptions(model_asset_path=str(model_path))
        options = mp_vision.GestureRecognizerOptions(
            base_options=base_options,
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=1,
        )
        recognizer = mp_vision.GestureRecognizer.create_from_options(options)
        logger.info(f"Hand-Tracking aktiv (Kamera {self._camera_index}).")

        # Debounce: eine Geste muss consecutive_frames Frames am Stueck ueber
        # min_confidence erkannt werden, bevor sie ausgeloest wird (verhindert
        # Fehltrigger durch einzelne Fehlerkennungen) — UND danach greift ein
        # cooldown_seconds-Abstand pro Geste (verhindert Dauerfeuer solange
        # die Hand in Position bleibt).
        consecutive_count = 0
        current_gesture = None
        last_triggered: dict = {}

        try:
            while True:
                if stop_flag and stop_flag():
                    break
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.1)
                    continue

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                timestamp_ms = int(time.monotonic() * 1000)
                result = recognizer.recognize_for_video(mp_image, timestamp_ms)

                detected = None
                if result.gestures and result.gestures[0]:
                    top = result.gestures[0][0]
                    if top.score >= self._min_confidence:
                        detected = MEDIAPIPE_TO_GESTURE.get(top.category_name)

                if detected == current_gesture and detected is not None:
                    consecutive_count += 1
                else:
                    current_gesture = detected
                    consecutive_count = 1 if detected else 0

                if detected and consecutive_count >= self._consecutive_frames:
                    now = time.monotonic()
                    if now - last_triggered.get(detected, 0) >= self._cooldown_seconds:
                        last_triggered[detected] = now
                        consecutive_count = 0
                        logger.info(f"Geste erkannt: {detected}")
                        self._handle_gesture(detected)
        finally:
            cap.release()
            recognizer.close()
            logger.info("Hand-Tracking-Schleife beendet.")

    def _handle_gesture(self, gesture: str):
        """Uebersetzt eine erkannte Geste in eine Aktion fuer den Callback
        (main.py._handle_hand_gesture)."""
        action = GESTURE_ACTIONS.get(gesture)
        if action and self.on_gesture:
            try:
                self.on_gesture(action)
            except Exception as e:
                logger.error(f"Gesten-Callback fuer '{gesture}' fehlgeschlagen: {e}")


if __name__ == "__main__":
    # Direkter Test ohne Kamera: python -m backend.services.hand_tracking
    # Prueft Installation + Modell-Laden + einen synthetischen Frame ohne Hand,
    # OHNE die Kamera-Schleife selbst zu starten (keine Kamera in der Sandbox).
    svc = HandTrackingService()
    print(f"enabled={svc.enabled}, mediapipe/opencv verfuegbar={svc._mediapipe_available}")

    if svc._mediapipe_available:
        import numpy as np
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision

        model_path = get_root_dir() / svc._model_path
        if model_path.exists():
            base_options = mp_python.BaseOptions(model_asset_path=str(model_path))
            options = mp_vision.GestureRecognizerOptions(
                base_options=base_options, running_mode=mp_vision.RunningMode.VIDEO, num_hands=1,
            )
            recognizer = mp_vision.GestureRecognizer.create_from_options(options)
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame)
            result = recognizer.recognize_for_video(mp_image, 0)
            recognizer.close()
            print(f"Modell geladen, Test-Frame ohne Hand -> gestures={result.gestures} (erwartet: [])")
            assert result.gestures == []
            print("OK: Modell-Pipeline funktioniert. Echte Webcam-Erkennung bitte auf dem echten PC testen.")
        else:
            print(f"Modell fehlt unter {model_path} — siehe Docstring fuer Download-URL.")

    # Callback-Test ohne Kamera: simuliert eine erkannte Geste direkt.
    received = []
    svc2 = HandTrackingService(on_gesture=received.append)
    svc2._handle_gesture("open_hand")
    svc2._handle_gesture("unbekannte_geste")  # sollte ignoriert werden, kein Fehler
    assert received == ["open_builder"], received
    print(f"OK: Gesten-Callback korrekt ({received}), unbekannte Geste sauber ignoriert.")
