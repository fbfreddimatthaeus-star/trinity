"""
TRINITY Backend Entry Point.
Startet den WebSocket-Server (localhost:8765), die Wake-Word-Ueberwachung im
Hintergrund und den APScheduler fuer den naechtlichen Self-Optimize-Job.

Electron verbindet sich als WebSocket-Client und bekommt State-Updates
(idle/listening/speaking) fuer die Waveform-Animation sowie Text-Antworten.
"""
import asyncio
import json
import threading
from typing import Optional, Set

import websockets
from apscheduler.schedulers.background import BackgroundScheduler

from backend.services.config import load_settings
from backend.services.logger import get_logger
from backend.services.llm_service import LLMService
from backend.services.tts_service import TTSService
from backend.services.stt_service import STTService
from backend.services.wake_word import WakeWordService
from backend.services.memory_service import MemoryService
from backend.services.self_optimize import SelfOptimizeService

logger = get_logger("main")


class TrinityCore:
    """Buendelt einen kompletten Voice-Turn: Zuhoeren -> Denken -> Sprechen -> Merken."""

    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.clients: Set[websockets.WebSocketServerProtocol] = set()
        self._clients_lock = threading.Lock()

        self.llm = LLMService()
        self.tts = TTSService()
        self.stt = STTService()
        self.memory = MemoryService()
        self.self_optimize = SelfOptimizeService()
        self.wake_word = WakeWordService()

        self._stop_wake_word = False

    # --- Client-Verwaltung -----------------------------------------------------
    def register(self, ws):
        with self._clients_lock:
            self.clients.add(ws)

    def unregister(self, ws):
        with self._clients_lock:
            self.clients.discard(ws)

    def broadcast(self, message: dict):
        payload = json.dumps(message, ensure_ascii=False)
        with self._clients_lock:
            targets = list(self.clients)
        for ws in targets:
            asyncio.run_coroutine_threadsafe(self._safe_send(ws, payload), self.loop)

    @staticmethod
    async def _safe_send(ws, payload: str):
        try:
            await ws.send(payload)
        except websockets.ConnectionClosed:
            pass

    # --- Kernlogik ---------------------------------------------------------------
    def handle_user_text(self, user_text: str) -> str:
        """Ein kompletter Turn ausgehend von bereits transkribiertem/getipptem Text."""
        if not user_text.strip():
            return ""

        self.memory.log_message("User", user_text)
        context = self.memory.get_context()
        system_prompt = (
            "Du bist Trinity, ein persoenlicher KI-Assistent. Antworte kurz, direkt "
            "und auf Deutsch. Hier ist dein aktueller Kontext:\n\n" + context
        )
        response = self.llm.ask(user_text, system=system_prompt, max_tokens=400)

        self.memory.log_message("Trinity", response)
        self.self_optimize.log_interaction(user_text, response)

        self.broadcast({"type": "state", "state": "speaking"})
        self.tts.speak(response)
        self.broadcast({"type": "response", "text": response})
        self.broadcast({"type": "state", "state": "idle"})
        return response

    def handle_wake(self):
        """Callback fuer WakeWordService: Aufnahme -> Transkription -> Turn."""
        self.broadcast({"type": "state", "state": "listening"})
        text = self.stt.record_and_transcribe(duration_seconds=5.0)
        if not text:
            logger.info("Keine Sprache erkannt.")
            self.broadcast({"type": "state", "state": "idle"})
            return
        logger.info(f"Erkannt: {text}")
        self.handle_user_text(text)

    def start_wake_word_thread(self):
        def run():
            try:
                self.wake_word.listen(
                    on_wake=self.handle_wake, stop_flag=lambda: self._stop_wake_word
                )
            except Exception as e:
                logger.error(f"Wake-Word-Thread beendet mit Fehler: {e}")

        thread = threading.Thread(target=run, daemon=True, name="wake-word-listener")
        thread.start()
        return thread

    def stop(self):
        self._stop_wake_word = True


async def ws_handler(ws, core: TrinityCore):
    core.register(ws)
    logger.info("Electron-Client verbunden.")
    try:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            msg_type = msg.get("type")
            if msg_type == "text_input":
                # Manuelle Texteingabe (Tests, Fallback ohne Mikrofon)
                await asyncio.get_event_loop().run_in_executor(
                    None, core.handle_user_text, msg.get("text", "")
                )
            elif msg_type == "activate":
                # Win+J Hotkey aus Electron -> gleiches Verhalten wie Wake-Word
                await asyncio.get_event_loop().run_in_executor(None, core.handle_wake)
            elif msg_type == "ping":
                await ws.send(json.dumps({"type": "pong"}))
    finally:
        core.unregister(ws)
        logger.info("Electron-Client getrennt.")


async def main_async():
    settings = load_settings()
    port = settings.get("app", {}).get("websocket_port", 8765)

    loop = asyncio.get_event_loop()
    core = TrinityCore(loop)

    scheduler = BackgroundScheduler()
    core.self_optimize.register_nightly_job(scheduler)
    scheduler.start()

    core.start_wake_word_thread()

    async def handler(ws):
        await ws_handler(ws, core)

    async with websockets.serve(handler, "localhost", port):
        logger.info(f"TRINITY WebSocket-Server laeuft auf ws://localhost:{port}")
        await asyncio.Future()  # laeuft fuer immer


def main():
    try:
        asyncio.run(main_async())
    except KeyboardInterrupt:
        logger.info("TRINITY wird beendet.")


if __name__ == "__main__":
    main()
