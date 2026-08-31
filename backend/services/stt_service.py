"""
STTService — lokale Spracherkennung via faster-whisper.
Architektur-Regel 4: Try/Except mit Fallback, kein Absturz durch Fehler.
"""
import queue
import threading
from pathlib import Path
from typing import Optional

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

from .config import load_settings, get_root_dir
from .logger import get_logger

logger = get_logger("stt_service")

SAMPLE_RATE = 16000

# Silero-VAD-Parameter (in faster-whisper eingebaut, kein zusaetzliches Modell noetig).
# min_silence_duration_ms niedriger als Standard (2000ms), damit kurze Sprechpausen
# nicht faelschlich als Segmentende gewertet werden, aber Stille zuverlaessig erkannt wird.
VAD_PARAMETERS = dict(threshold=0.5, min_silence_duration_ms=500, speech_pad_ms=300)


class STTService:
    def __init__(self):
        settings = load_settings()
        whisper_cfg = settings.get("whisper", {})
        self._model_size = whisper_cfg.get("model", "small")
        self._language = whisper_cfg.get("language", "de")
        # Vokabular-Hint (faster-whisper initial_prompt): Whisper "haert" auf
        # den Prompt-Kontext und trifft Schreibweisen aus einer genannten Liste
        # deutlich zuverlaessiger, statt englische Fachbegriffe in Alltagsdeutsch
        # falsch zu verhoeren (getestet 2026-08-30: "Pull Request" -> "Polarikfest"
        # ohne Hint, korrekt MIT Hint — Sprache auf 'de' erzwingen oder auto-detect
        # machte dagegen keinen messbaren Unterschied, siehe STATUS.md).
        self._vocab_hint = whisper_cfg.get("vocab_hint", "") or None
        self._model: Optional[WhisperModel] = None
        # Schuetzt gegen gleichzeitiges Laden aus zwei Threads (z.B. eine echte
        # Transkription + der periodische Healthcheck, siehe main.py
        # start_health_check_thread) — beide riefen sonst parallel den
        # (langsamen) WhisperModel()-Konstruktor auf.
        self._model_lock = threading.Lock()

    def _ensure_model(self):
        if self._model is not None:
            return
        with self._model_lock:
            if self._model is not None:  # waehrend des Wartens auf den Lock geladen?
                return
            logger.info(f"Lade faster-whisper Modell '{self._model_size}' ...")
            # CPU by default (AMD GPU wird ueber ROCm/Ollama fuer das lokale LLM genutzt,
            # nicht fuer Whisper — int8 auf CPU ist fuer STT schnell genug).
            self._model = WhisperModel(self._model_size, device="cpu", compute_type="int8")

    def health_check(self) -> bool:
        """Ambient Display Service-Status (bisher Platzhalter, siehe STATUS.md):
        laedt das faster-whisper-Modell (falls noch nicht geschehen) und gibt
        True zurueck wenn das funktioniert hat. Testet bewusst NUR das Laden,
        keine echte Mikrofon-Aufnahme — waere sonst ein wiederkehrender
        Audio-Zugriff nur fuer eine Status-Anzeige, unnoetig invasiv. Einmal
        geladen bleibt das Modell im Speicher (self._model), jeder weitere
        Aufruf ist praktisch kostenlos."""
        try:
            self._ensure_model()
            return True
        except Exception as e:
            logger.warning(f"Whisper-Healthcheck fehlgeschlagen: {e}")
            return False

    def transcribe_file(self, path: str) -> str:
        """Transkribiert eine bestehende Audiodatei (wav/mp3/...)."""
        try:
            self._ensure_model()
            segments, _info = self._model.transcribe(
                path, language=self._language,
                vad_filter=True, vad_parameters=VAD_PARAMETERS,
                initial_prompt=self._vocab_hint,
            )
            text = " ".join(seg.text.strip() for seg in segments)
            return text.strip()
        except Exception as e:
            logger.error(f"Transkription fehlgeschlagen: {e}")
            return ""

    def record_and_transcribe(self, duration_seconds: float = 5.0) -> str:
        """Nimmt `duration_seconds` vom Standard-Mikrofon auf und transkribiert.
        Nutzt Whisper's eingebauten Silero-VAD-Filter (vad_filter=True), damit
        Stille/Rauschen erst gar nicht ans Sprachmodell geht — das verhindert die
        bekannten Whisper-Halluzinationen bei Stille (z.B. wiederholtes
        "Vielen Dank")."""
        try:
            logger.info(f"Nehme {duration_seconds}s Audio auf ...")
            audio = sd.rec(
                int(duration_seconds * SAMPLE_RATE),
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
            )
            sd.wait()
            self._ensure_model()
            segments, _info = self._model.transcribe(
                audio.flatten(), language=self._language,
                vad_filter=True, vad_parameters=VAD_PARAMETERS,
                initial_prompt=self._vocab_hint,
            )
            text = " ".join(seg.text.strip() for seg in segments)
            return text.strip()
        except Exception as e:
            logger.error(f"Aufnahme/Transkription fehlgeschlagen: {e}")
            return ""


if __name__ == "__main__":
    # Direkter Test ohne Mikrofon: erzeugt via pyttsx3 eine Test-WAV und transkribiert sie.
    import pyttsx3

    test_wav = get_root_dir() / "outputs" / "stt_test.wav"
    test_wav.parent.mkdir(parents=True, exist_ok=True)
    test_text = "Hallo Trinity, das ist ein Test der Spracherkennung."

    engine = pyttsx3.init()
    engine.save_to_file(test_text, str(test_wav))
    engine.runAndWait()

    svc = STTService()
    result = svc.transcribe_file(str(test_wav))
    print(f"Erwartet : {test_text}")
    print(f"Erkannt  : {result}")
