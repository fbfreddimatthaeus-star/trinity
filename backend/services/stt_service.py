"""
STTService — der EINZIGE Ort im Projekt, der Mikrofon-Aufnahme/Transkription
macht (analog Regel 1/2, hier für Spracheingabe).

- `record_until_silence()`: nimmt auf bis `silence_seconds` Stille erkannt
  wird (einfache RMS-Energie-Schwellwert-Erkennung, kein zusätzliches
  VAD-Modell nur für den Aufnahme-Stopp nötig). `max_utterance_seconds` als
  Sicherheitsnetz, `no_speech_timeout_seconds` lässt die Funktion mit ""
  zurückkehren wenn niemand redet (Voice Loop hört einfach weiter zu).
- `transcribe()`: faster-whisper mit `vad_filter=True` (Silero-VAD) gegen
  Halluzinationen bei Stille/Rauschen.
- `monitor_for_interrupt()`: paralleler, reiner Energie-Check (kein Whisper)
  während Trinity spricht, für Barge-in.

Kein Absturz wenn kein Mikrofon vorhanden ist (Regel 10) — alle Methoden
fangen `sounddevice`-Fehler ab und geben leere/neutrale Ergebnisse zurück.
"""
from __future__ import annotations

import logging
import threading
import time

import numpy as np

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.stt_service")

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = int(SAMPLE_RATE * FRAME_MS / 1000)


class STTService:
    def __init__(self, settings: dict):
        self.model_size = cfg_get(settings, "stt.model", "medium")
        self.device = cfg_get(settings, "stt.device", "cpu")
        self.silence_seconds = cfg_get(settings, "stt.silence_seconds", 1.5)
        self.max_utterance_seconds = cfg_get(settings, "stt.max_utterance_seconds", 20)
        self.no_speech_timeout_seconds = cfg_get(settings, "stt.no_speech_timeout_seconds", 30)
        self.energy_threshold = cfg_get(settings, "stt.energy_threshold", 0.02)
        self.interrupt_energy_threshold = cfg_get(settings, "stt.interrupt_energy_threshold", 0.035)
        # Silero-VAD-Schwelle (0-1) für faster-whisper's internen vad_filter
        # (Phase 7.1.3) — getrennt von energy_threshold oben: energy_threshold
        # entscheidet auf rohem RMS-Pegel, WANN record_until_silence() die
        # Aufnahme beendet; vad_threshold entscheidet, welche der
        # aufgenommenen Frames Whisper beim Transkribieren als "Sprache"
        # zählt (gegen Halluzinationen bei Restrauschen). 0.5 ist
        # faster-whisper/Silero's eigener Standardwert (VadOptions()).
        self.vad_threshold = cfg_get(settings, "stt.vad_threshold", 0.5)

        self._whisper_model = None
        self._whisper_lock = threading.Lock()

    # ------------------------------------------------------------------
    def is_model_loaded(self) -> bool:
        """Für den Service-Status-Broadcast der TrinityOS Display (Whisper-
        Statuszeile) — rein lesend, lädt das Modell nicht selbst nach."""
        return self._whisper_model is not None

    def _ensure_model_loaded(self):
        if self._whisper_model is not None:
            return self._whisper_model
        with self._whisper_lock:
            if self._whisper_model is None:
                from faster_whisper import WhisperModel

                logger.info("Lade faster-whisper Modell '%s' (Gerät: %s)...", self.model_size, self.device)
                self._whisper_model = WhisperModel(self.model_size, device=self.device)
            return self._whisper_model

    @staticmethod
    def _rms(frame: np.ndarray) -> float:
        if frame.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(np.square(frame))))

    # ------------------------------------------------------------------
    def record_until_silence(self) -> np.ndarray:
        """
        Nimmt Audio auf bis silence_seconds Stille NACH erkannter Sprache
        auftritt. Gibt ein float32-Array zurück (leer, falls nie Sprache
        erkannt wurde -> Aufrufer interpretiert das als "nichts gesagt").
        """
        try:
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001
            logger.error("sounddevice nicht verfügbar (%s) — kein Mikrofonzugriff", exc)
            return np.zeros(0, dtype="float32")

        frames: list[np.ndarray] = []
        speech_started = False
        silence_run = 0.0
        elapsed = 0.0
        start_time = time.monotonic()

        try:
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
                while True:
                    frame, _ = stream.read(FRAME_SAMPLES)
                    frame = frame[:, 0]
                    energy = self._rms(frame)
                    elapsed = time.monotonic() - start_time

                    if energy >= self.energy_threshold:
                        speech_started = True
                        silence_run = 0.0
                        frames.append(frame)
                    elif speech_started:
                        silence_run += FRAME_MS / 1000
                        frames.append(frame)
                        if silence_run >= self.silence_seconds:
                            break
                    else:
                        # noch keine Sprache erkannt
                        if elapsed >= self.no_speech_timeout_seconds:
                            return np.zeros(0, dtype="float32")

                    if speech_started and elapsed >= self.max_utterance_seconds:
                        logger.info("max_utterance_seconds erreicht — Aufnahme wird beendet")
                        break
        except Exception as exc:  # noqa: BLE001
            logger.error("Aufnahmefehler (kein Mikrofon?): %s", exc)
            return np.zeros(0, dtype="float32")

        if not frames:
            return np.zeros(0, dtype="float32")
        return np.concatenate(frames)

    # ------------------------------------------------------------------
    def transcribe(self, audio: np.ndarray) -> str:
        if audio.size == 0:
            return ""
        try:
            model = self._ensure_model_loaded()
            segments, _info = model.transcribe(
                audio, language="de", vad_filter=True,
                vad_parameters={"threshold": self.vad_threshold},
            )
            text = " ".join(seg.text.strip() for seg in segments).strip()
            return text
        except Exception as exc:  # noqa: BLE001
            logger.error("Transkription fehlgeschlagen: %s", exc)
            return ""

    # ------------------------------------------------------------------
    def monitor_for_interrupt(self, stop_event: threading.Event) -> threading.Event:
        """
        Startet im Hintergrund einen zweiten Mikro-Stream (nur Energie, kein
        Whisper), der `interrupt_event` setzt sobald 5 aufeinanderfolgende
        laute Frames (~150ms) erkannt werden. `stop_event` beendet den
        Monitor sauber (z.B. wenn Trinity fertig gesprochen hat).
        """
        interrupt_event = threading.Event()

        def _run():
            try:
                import sounddevice as sd
            except Exception as exc:  # noqa: BLE001
                logger.debug("Interrupt-Monitor: sounddevice nicht verfügbar: %s", exc)
                return

            loud_streak = 0
            try:
                with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
                    while not stop_event.is_set():
                        frame, _ = stream.read(FRAME_SAMPLES)
                        energy = self._rms(frame[:, 0])
                        if energy >= self.interrupt_energy_threshold:
                            loud_streak += 1
                            if loud_streak >= 5:
                                interrupt_event.set()
                                return
                        else:
                            loud_streak = 0
            except Exception as exc:  # noqa: BLE001
                logger.debug("Interrupt-Monitor beendet: %s", exc)

        threading.Thread(target=_run, daemon=True).start()
        return interrupt_event
