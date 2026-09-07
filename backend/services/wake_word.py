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
"""
from __future__ import annotations

import logging
import threading
from typing import Callable

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.wake_word")


class WakeWordService:
    def __init__(self, settings: dict, on_wake: Callable[[], None]):
        self.enabled = cfg_get(settings, "wake_word.enabled", True)
        self.model_name = cfg_get(settings, "wake_word.model", "hey_jarvis")
        self.on_wake = on_wake
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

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

        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _run(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
            from openwakeword.model import Model

            oww = Model(wakeword_models=[self.model_name])
            logger.info("Wake-Word-Listener aktiv (Modell: %s)", self.model_name)

            chunk = 1280  # openWakeWord erwartet 80ms bei 16kHz
            with sd.InputStream(samplerate=16000, channels=1, dtype="int16") as stream:
                while not self._stop_event.is_set():
                    audio, _ = stream.read(chunk)
                    scores = oww.predict(audio[:, 0].astype(np.int16))
                    if any(score > 0.5 for score in scores.values()):
                        logger.info("Wake-Word erkannt")
                        self.on_wake()
        except Exception as exc:  # noqa: BLE001 — Regel 10: nie crashen
            logger.error("Wake-Word-Listener beendet sich wegen Fehler: %s", exc)

    def handle_manual_wake(self) -> None:
        """Wird vom Win+J-Hotkey (über WS-Nachricht von Electron) aufgerufen."""
        logger.info("Manueller Wake (Win+J) ausgelöst")
        self.on_wake()
