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
import threading
import time
from typing import Callable

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.wake_word")

# Nach einer Erkennung ignoriert der Listener weitere Treffer für diese Zeit
# (Sekunden) — real beobachtet: ein einzelnes gesprochenes "Hey Jarvis" hält
# den Score oft über mehrere aufeinanderfolgende 80ms-Frames > 0.5, ohne
# Cooldown würde on_wake() für EIN Wort mehrfach hintereinander feuern.
REARM_SECONDS = 2.0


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

        try:
            import openwakeword  # noqa: F401
        except ImportError:
            logger.warning(
                "openwakeword nicht installiert — gesprochenes Wake-Word deaktiviert, "
                "Win+J bleibt der zuverlässige Einstieg (kein Absturz, Regel 10)"
            )
            return

        with self._lock:
            if self._running:
                logger.debug("Wake-Word-Listener läuft bereits — start() übersprungen")
                return
            self._stop_event = threading.Event()
            self._running = True
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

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
