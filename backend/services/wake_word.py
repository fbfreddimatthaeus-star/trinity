"""
WakeWordService — optionaler gesprochener Wake-Word-Listener (openWakeWord,
Modell "hey_jarvis" — kein vortrainiertes "Hey Trinity" verfügbar, siehe
CLAUDE.md). Win+J ist der zuverlässige Alternativweg und läuft unabhängig
davon direkt über den WebSocket-Handler in main.py.

Bewusste Architekturentscheidung (übernommen aus der Vorgänger-Session,
siehe STATUS.md-Historie): läuft bereits der dauerhafte Gesprächsmodus
(Voice Loop), wird KEIN zweiter Mikro-Stream für Wake-Word gestartet — zwei
parallele `sd.InputStream`s auf demselben Mikrofon sind unnötige Last und
ein reales Risiko für Audiotreiber ohne zuverlässiges Mehrfach-Streaming.
Kein Absturz falls openwakeword nicht installiert ist (Regel 10) — dann ist
Win+J der einzige Einstieg, was laut CLAUDE.md ausdrücklich vorgesehen ist.

Phase 7.1.2 (real live getestet): `start(conversation_loop_active=False)`
läuft jetzt auch, wenn der Dauer-Loop gerade wegen Game Modus pausiert ist
(siehe TrinityCore._enter_game_mode/_exit_game_mode in main.py) — deshalb
muss diese Klasse sauber mehrfach start()/stop() zyklisch durchlaufen können,
nicht nur einmal beim Backend-Start. `_running`/`_lock` verhindern einen
doppelten Mikro-Stream, falls start() versehentlich zweimal aufgerufen wird.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from typing import Callable

import numpy as np

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.wake_word")

# Nach einer Erkennung ignoriert der Listener weitere Treffer für diese Zeit
# (Sekunden) — real beobachtet: ein einzelnes gesprochenes "Hey Jarvis" hält
# den Score oft über mehrere aufeinanderfolgende 80ms-Frames > 0.5, ohne
# Cooldown würde on_wake() für EIN Wort mehrfach hintereinander feuern.
REARM_SECONDS = 2.0

# 2026-11-11 (Auftrag „nur noch Ollama“, Zieldatei 5.6): eigenes Wake-Word „Trinity“ statt openWakeWord — dessen
# Modelle sind nur nicht kommerziell nutzbar (CC BY-NC-SA), und ein „Hey Trinity“ gab es dort nie. Whisper schreibt
# nur kurze Sprach-Stücke mit (Energie-Schwelle wie STTService), ein fester Ausdruck sucht den Namen. Varianten sind
# echte Mitschriften aus der Messung (STATUS.md 2026-11-11).
WAKE_PHRASE_RE = re.compile(r"\btr[iy]n+[ie]?t[iy]e?\b|\btrinität\b|\btrinidi\b|\btrinni\b", re.IGNORECASE)
FRAME_SAMPLES = 1280                 # 80 ms bei 16 kHz
SAMPLE_RATE = 16000


class PhraseSpotter:
    """Schneidet Sprach-Stücke aus dem Mikrofon-Strom (Energie über der Schwelle, Ende nach `silence_seconds` Stille)
    und prüft jedes mit `transcribe` auf den Namen. Stille kostet nichts; zu lange Stücke (normales Reden im Raum)
    werden verworfen, ohne sie mitzuschreiben — ein Wake-Word ist kurz."""

    def __init__(self, transcribe: Callable[[np.ndarray], str], energy_threshold: float = 0.01,
                 silence_seconds: float = 0.5, min_seconds: float = 0.3, max_seconds: float = 3.0):
        self.transcribe = transcribe
        self.energy_threshold = float(energy_threshold)
        self.silence_frames = max(1, round(silence_seconds * SAMPLE_RATE / FRAME_SAMPLES))
        self.min_frames = max(1, round(min_seconds * SAMPLE_RATE / FRAME_SAMPLES))
        self.max_frames = max(self.min_frames + 1, round(max_seconds * SAMPLE_RATE / FRAME_SAMPLES))
        self._frames: list[np.ndarray] = []
        self._voiced = 0
        self._silent = 0
        self._too_long = False
        self.last_text = ""

    def feed(self, frame: np.ndarray) -> bool:
        """Ein Frame (float32, -1..1). True, wenn gerade ein Stück mit dem Namen zu Ende ging."""
        energy = float(np.sqrt(np.mean(np.square(frame, dtype=np.float64)))) if frame.size else 0.0
        if energy >= self.energy_threshold:
            self._voiced += 1
            self._silent = 0
            if not self._too_long:
                self._frames.append(frame)
            if len(self._frames) > self.max_frames:
                self._too_long, self._frames = True, []
            return False
        if not self._voiced:
            return False
        self._silent += 1
        if not self._too_long:
            self._frames.append(frame)
        if self._silent < self.silence_frames:
            return False
        frames, voiced, too_long = self._frames, self._voiced, self._too_long
        self._frames, self._voiced, self._silent, self._too_long = [], 0, 0, False
        if too_long or voiced < self.min_frames:
            return False
        try:
            self.last_text = str(self.transcribe(np.concatenate(frames)) or "")
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein Fehler beim Mitschreiben ist kein Wake
            logger.debug("Wake-Word-Mitschrift fehlgeschlagen: %s", exc)
            return False
        return bool(WAKE_PHRASE_RE.search(self.last_text))


class WakeWordService:
    def __init__(self, settings: dict, on_wake: Callable[[], None]):
        self.enabled = cfg_get(settings, "wake_word.enabled", True)
        self.model_name = cfg_get(settings, "wake_word.model", "hey_jarvis")
        # Score-Schwelle für "Wake-Word erkannt" — openWakeWord liefert pro
        # Frame einen Wert zwischen 0 und 1 je Modell. 0.5 ist der in der
        # openWakeWord-Doku empfohlene Standardwert für "hey_jarvis" & Co.,
        # real gegen echtes Mikrofon bestätigt (siehe STATUS.md Phase 7).
        self.threshold = cfg_get(settings, "wake_word.threshold", 0.5)
        # Beta 1.2: dasselbe Mikrofon wie STTService (im Setup-Wizard gewählt).
        self.input_device_name = cfg_get(settings, "stt.input_device", None)
        self.on_wake = on_wake
        # 2026-11-11: "trinity" = eigener Erkenner (PhraseSpotter, Whisper), "openwakeword" = der alte Weg mit hey_jarvis
        self.engine = str(cfg_get(settings, "wake_word.engine", "trinity") or "trinity").strip().lower()
        self.whisper_model = str(cfg_get(settings, "wake_word.whisper_model", "small"))
        self.energy_threshold = float(cfg_get(settings, "wake_word.energy_threshold",
                                              cfg_get(settings, "stt.energy_threshold", 0.01)))
        # Feste Sprache: die Spracherkennung kostete je Stück ~1 s (gemessen 2,45 s statt 1,4 s mit Whisper small) —
        # für einen Namen unnötig. Bei stt.language "auto" Deutsch; „Hey Trinity“ englischer Stimmen kommt so auch an.
        language = str(cfg_get(settings, "stt.language", "auto") or "auto").strip().lower()
        self.language = "de" if language == "auto" else language

        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._running = False
        self._lock = threading.Lock()

    def start(self, conversation_loop_active: bool) -> None:
        if not self.enabled:
            logger.info("wake_word.enabled=false — nur Win+J als Einstieg verfügbar")
            return
        if conversation_loop_active:
            logger.info(
                "Dauer-Gesprächsmodus läuft bereits — kein zusätzlicher "
                "Wake-Word-Mikro-Stream (Mikro-Konflikt vermeiden). Win+J bleibt "
                "sofort funktionsfähig."
            )
            return

        package = "faster_whisper" if self.engine == "trinity" else "openwakeword"
        try:
            __import__(package)
        except ImportError:
            logger.warning(
                "%s nicht installiert — gesprochenes Wake-Word deaktiviert, "
                "Win+J bleibt der zuverlässige Einstieg (kein Absturz, Regel 10)", package
            )
            return

        with self._lock:
            if self._running:
                logger.debug("Wake-Word-Listener läuft bereits — start() übersprungen")
                return
            self._stop_event = threading.Event()
            self._running = True
            target = self._run_trinity if self.engine == "trinity" else self._run
            self._thread = threading.Thread(target=target, daemon=True)
            self._thread.start()

    def make_spotter(self) -> PhraseSpotter:
        """Whisper (klein, Prozessor, int8) für kurze Stücke, „Trinity“ als Hotword vorgeschlagen."""
        from faster_whisper import WhisperModel

        model = WhisperModel(self.whisper_model, device="cpu", compute_type="int8")

        def transcribe(audio: np.ndarray) -> str:
            segments, _info = model.transcribe(audio.astype(np.float32), language=self.language, beam_size=1,
                                               vad_filter=False, condition_on_previous_text=False,
                                               without_timestamps=True, hotwords="Trinity")
            return " ".join(s.text for s in segments).strip()

        return PhraseSpotter(transcribe, energy_threshold=self.energy_threshold)

    def _run_trinity(self) -> None:
        try:
            import sounddevice as sd

            from backend.services.stt_service import resolve_input_device

            spotter = self.make_spotter()
            logger.info("Wake-Word-Listener aktiv (eigener Erkenner „Trinity“, Whisper %s)", self.whisper_model)
            last_trigger = 0.0
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                device=resolve_input_device(self.input_device_name)) as stream:
                while not self._stop_event.is_set():
                    frame, _ = stream.read(FRAME_SAMPLES)
                    if spotter.feed(frame[:, 0]) and time.monotonic() - last_trigger >= REARM_SECONDS:
                        last_trigger = time.monotonic()
                        logger.info("Wake-Word erkannt: „%s“", spotter.last_text[:80])
                        self.on_wake()
        except Exception as exc:  # noqa: BLE001 — Regel 10: nie crashen
            logger.error("Wake-Word-Listener beendet sich wegen Fehler: %s", exc)
        finally:
            with self._lock:
                self._running = False

    def stop(self) -> None:
        with self._lock:
            self._stop_event.set()
            self._running = False

    def is_running(self) -> bool:
        return self._running

    def _run(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
            from openwakeword.model import Model
            from openwakeword.utils import download_models

            # Idempotent (prüft pro Datei erst auf Existenz, siehe
            # openwakeword.utils.download_models-Quelle) — kein Netzwerk-Call
            # mehr sobald die Modelle einmal lokal liegen, analog zu XTTS'
            # "lädt beim ersten Start herunter" (CLAUDE.md).
            try:
                download_models(model_names=[self.model_name])
            except Exception as exc:  # noqa: BLE001 — Regel 10: fehlender Download darf nicht crashen
                logger.warning(
                    "openWakeWord-Modell-Download fehlgeschlagen (%s) — "
                    "falls das Modell schon lokal vorhanden ist, läuft es trotzdem", exc,
                )

            # WICHTIG (real reproduziert, Phase 7): ohne explizites
            # inference_framework="onnx" versucht Model() zuerst tflite_runtime
            # zu importieren — das Paket ist unter Windows/Python 3.11 nicht
            # zuverlässig verfügbar und hier nicht installiert. onnxruntime
            # ist bereits Teil des Stacks (openwakeword-Abhängigkeit,
            # außerdem von faster-whisper/coqui-tts mitgenutzt), die ONNX-
            # Modelldateien werden von download_models() mitgeladen.
            oww = Model(wakeword_models=[self.model_name], inference_framework="onnx")
            logger.info("Wake-Word-Listener aktiv (Modell: %s, Schwelle: %.2f)", self.model_name, self.threshold)

            from backend.services.stt_service import resolve_input_device

            chunk = 1280  # openWakeWord erwartet 80ms bei 16kHz
            last_trigger = 0.0
            with sd.InputStream(
                samplerate=16000, channels=1, dtype="int16", device=resolve_input_device(self.input_device_name)
            ) as stream:
                while not self._stop_event.is_set():
                    audio, _ = stream.read(chunk)
                    scores = oww.predict(audio[:, 0].astype(np.int16))
                    now = time.monotonic()
                    if now - last_trigger < REARM_SECONDS:
                        continue
                    if any(score > self.threshold for score in scores.values()):
                        last_trigger = now
                        logger.info("Wake-Word erkannt (Score-Details: %s)", scores)
                        self.on_wake()
        except Exception as exc:  # noqa: BLE001 — Regel 10: nie crashen
            logger.error("Wake-Word-Listener beendet sich wegen Fehler: %s", exc)
        finally:
            with self._lock:
                self._running = False

    def handle_manual_wake(self) -> None:
        """Wird vom Win+J-Hotkey (über WS-Nachricht von Electron) aufgerufen."""
        logger.info("Manueller Wake (Win+J) ausgelöst")
        self.on_wake()
