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

    def _ensure_model(self):
        if self._oww_model is not None:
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

    def score_frame(self, pcm_frame: np.ndarray) -> float:
        """Gibt den Aktivierungs-Score fuer einen 80ms/16kHz int16 Mono-Frame zurueck."""
        self._ensure_model()
        prediction = self._oww_model.predict(pcm_frame)
        return max(prediction.values()) if prediction else 0.0

    def listen(self, on_wake: Callable[[], None], stop_flag: Optional[Callable[[], bool]] = None):
        """Blockierende Dauerueberwachung des Mikrofons. Ruft on_wake() bei Aktivierung auf."""
        import sounddevice as sd

        self._ensure_model()
        logger.info(f"Wake-Word-Ueberwachung aktiv (Schwelle={self._sensitivity}) ...")

        with sd.InputStream(
            samplerate=16000, channels=1, dtype="int16", blocksize=FRAME_SAMPLES
        ) as stream:
            while True:
                if stop_flag and stop_flag():
                    break
                frame, _overflow = stream.read(FRAME_SAMPLES)
                score = self.score_frame(frame.flatten())
                if score >= self._sensitivity:
                    logger.info(f"Wake-Word erkannt (Score={score:.2f})")
                    on_wake()
                    self._oww_model.reset()


if __name__ == "__main__":
    # Selbsttest ohne Mikrofon: Modell laden + Inferenz auf Stille pruefen (kein Crash).
    svc = WakeWordService()
    silence = np.zeros(FRAME_SAMPLES, dtype=np.int16)
    score = svc.score_frame(silence)
    print(f"Modell '{svc._model_name}' geladen. Score auf Stille: {score:.4f} (erwartet: nahe 0)")
