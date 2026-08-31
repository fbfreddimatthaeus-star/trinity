"""
WakeWordService — "Hey Trinity" Aktivierung via openWakeWord (kostenlos, lokal, kein Account).

Hinweis / Abweichung vom Plan:
openWakeWord liefert keine vortrainierte Stimme fuer "Hey Trinity". Ein eigenes
Modell zu trainieren braucht ein gelabeltes Audio-Sample-Set und Trainingszeit.
Als Interims-Loesung nutzen wir das mitgelieferte "hey_jarvis"-Modell als
Wake-Word (in config/settings.json bereits so hinterlegt: wake_word.model =
"hey_jarvis"). Der Hotkey Win+J bleibt der zuverlaessige Alternativweg.
Ein eigenes "Hey Trinity"-Modell kann spaeter nachtrainiert und hier per
`custom_model_path` eingehaengt werden, ohne den Rest des Codes zu aendern.
"""
import threading
from typing import Callable, Optional

import numpy as np

from .config import load_settings
from .logger import get_logger

logger = get_logger("wake_word")

FRAME_SAMPLES = 1280  # openWakeWord erwartet 80ms Frames @ 16kHz


class WakeWordService:
    def __init__(self):
        settings = load_settings()
        self._cfg = settings.get("wake_word", {})
        self._model_name = self._cfg.get("model", "hey_jarvis")
        self._sensitivity = float(self._cfg.get("sensitivity", 0.5))
        self._custom_path = self._cfg.get("custom_model_path", "")
        self._oww_model = None
        # Schuetzt gegen gleichzeitiges Laden aus zwei Threads (Wake-Word-Listener
        # + der neue periodische Healthcheck, siehe main.py start_health_check_thread) —
        # ohne Lock koennten beide parallel openwakeword.utils.download_models()
        # aufrufen (doppelte Arbeit, im schlechtesten Fall kollidierende Downloads).
        self._model_lock = threading.Lock()
        # "Gespraechs-Modus" (siehe main.py._run_followup_listening): nach einer
        # Interaktion bleibt Trinity fuer diese Anzahl Sekunden im aktiven
        # Zuhoer-Modus, ohne dass das Wake-Word erneut noetig ist. <=0 = aus,
        # dann bleibt das alte Verhalten (immer Wake-Word noetig).
        self.follow_up_window_seconds = float(self._cfg.get("follow_up_window_seconds", 20))

    def _ensure_model(self):
        if self._oww_model is not None:
            return
        with self._model_lock:
            if self._oww_model is not None:  # doppelt geprueft: waehrend des Wartens auf den Lock geladen?
                return
            from openwakeword.model import Model
            from openwakeword import utils

            try:
                utils.download_models()
            except Exception as e:
                logger.warning(f"Konnte Modelle nicht (neu) herunterladen: {e}")

            wakeword_models = [self._custom_path] if self._custom_path else [self._model_name]
            self._oww_model = Model(wakeword_models=wakeword_models, inference_framework="onnx")
            logger.info(f"openWakeWord geladen mit Modell(en): {wakeword_models}")

    def health_check(self) -> bool:
        """Ambient Display Service-Status (bisher Platzhalter, siehe STATUS.md):
        laedt das openWakeWord-Modell (falls noch nicht geschehen) und gibt
        True zurueck wenn das funktioniert hat. Testet das Modell-Laden, NICHT
        den Mikrofon-Zugriff selbst (der laeuft ohnehin dauerhaft im
        start_wake_word_thread-Listener, siehe main.py) — ausreichend, um
        z.B. eine fehlende openwakeword-Installation oder einen kaputten
        custom_model_path zuverlaessig anzuzeigen."""
        try:
            self._ensure_model()
            return True
        except Exception as e:
            logger.warning(f"Wake-Word-Healthcheck fehlgeschlagen: {e}")
            return False

    def score_frame(self, pcm_frame: np.ndarray) -> float:
        """Gibt den Aktivierungs-Score fuer einen 80ms/16kHz int16 Mono-Frame zurueck."""
        self._ensure_model()
        prediction = self._oww_model.predict(pcm_frame)
        return max(prediction.values()) if prediction else 0.0

    def listen(self, on_wake: Callable[[], None], stop_flag: Optional[Callable[[], bool]] = None):
        """Blockierende Dauerueberwachung des Mikrofons. Ruft on_wake() bei Aktivierung auf.

        on_wake() laeuft in einem eigenen Thread, NICHT in dieser Schleife: ein
        kompletter Turn (Aufnahme -> LLM -> Sprechen) kann 10-60s dauern, und
        wenn die Erkennungs-Schleife solange blockiert waere, wuerde sie in der
        Zwischenzeit gar nicht mehr "zuhoeren" — der Mikro-Puffer liefe
        ungeleert weiter (Overflow/veraltete Daten). Stattdessen wird der
        Stream durchgehend weiter ausgelesen; waehrend ein Turn laeuft (busy)
        wird nur nicht neu erkannt, damit sich Anfragen nicht ueberlappen."""
        import sounddevice as sd

        self._ensure_model()
        logger.info(f"Wake-Word-Ueberwachung aktiv (Schwelle={self._sensitivity}) ...")

        busy = threading.Event()

        def run_handler():
            try:
                on_wake()
            except Exception as e:
                logger.error(f"Fehler im Wake-Handler: {e}")
            finally:
                busy.clear()

        with sd.InputStream(
            samplerate=16000, channels=1, dtype="int16", blocksize=FRAME_SAMPLES
        ) as stream:
            while True:
                if stop_flag and stop_flag():
                    break
                frame, _overflow = stream.read(FRAME_SAMPLES)
                if busy.is_set():
                    continue  # Puffer weiter leeren, aber waehrend eines laufenden Turns nicht neu erkennen
                score = self.score_frame(frame.flatten())
                if score >= self._sensitivity:
                    logger.info(f"Wake-Word erkannt (Score={score:.2f})")
                    busy.set()
                    self._oww_model.reset()
                    threading.Thread(target=run_handler, daemon=True, name="wake-handler").start()


if __name__ == "__main__":
    # Selbsttest ohne Mikrofon: Modell laden + Inferenz auf Stille pruefen (kein Crash).
    svc = WakeWordService()
    silence = np.zeros(FRAME_SAMPLES, dtype=np.int16)
    score = svc.score_frame(silence)
    print(f"Modell '{svc._model_name}' geladen. Score auf Stille: {score:.4f} (erwartet: nahe 0)")
