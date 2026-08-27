"""
TRINITY Backend Entry Point.
Startet den WebSocket-Server (localhost:8765), die Wake-Word-Ueberwachung,
den Telegram-Listener und den APScheduler fuer den naechtlichen Self-Optimize-Job.

Electron verbindet sich als WebSocket-Client und bekommt State-Updates
(idle/listening/speaking), Text-Antworten und strukturierte Panel-Daten.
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
from backend.services.telegram_service import TelegramService
from backend.agents.orchestrator import Orchestrator

logger = get_logger("main")


class TrinityCore:
    """Buendelt einen kompletten Turn: Zuhoeren/Lesen -> Orchestrator -> Sprechen -> Merken."""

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
        self.telegram = TelegramService()
        self.orchestrator = Orchestrator(self.llm, self.tts, self.memory, self.self_optimize)

        self._stop_background = False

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
    def handle_user_text(self, user_text: str, speak: bool = True) -> str:
        """Ein kompletter Turn ausgehend von bereits transkribiertem/getipptem/
        per Telegram empfangenem Text. Laeuft komplett ueber den Orchestrator."""
        if not user_text.strip():
            return ""

        self.memory.log_message("User", user_text, llm=self.llm)
        result = self.orchestrator.route_and_handle(user_text)
        response = result.get("response", "")
        panel = result.get("panel")

        self.memory.log_message("Trinity", response, llm=self.llm)
        self.self_optimize.log_interaction(user_text, response)

        if speak:
            self.broadcast({"type": "state", "state": "speaking"})
            self.tts.speak(response)
        self.broadcast({"type": "response", "text": response})
        if panel:
            self.broadcast({"type": "panel", "data": panel})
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
        self.handle_user_text(text, speak=True)

    def handle_telegram_message(self, text: str, chat_id: str):
        """Telegram-Nachrichten laufen durch denselben Orchestrator, sprechen aber
        nicht lokal (der Nutzer ist ggf. nicht am Rechner)."""
        logger.info(f"Telegram-Nachricht von {chat_id}: {text}")
        self.memory.log_message("User (Telegram)", text, llm=self.llm)
        result = self.orchestrator.route_and_handle(text)
        response = result.get("response", "")
        self.memory.log_message("Trinity", response, llm=self.llm)
        self.self_optimize.log_interaction(text, response, meta={"channel": "telegram"})
        self.telegram.send_message(response, chat_id=chat_id)

    def start_wake_word_thread(self):
        def run():
            try:
                self.wake_word.listen(
                    on_wake=self.handle_wake, stop_flag=lambda: self._stop_background
                )
            except Exception as e:
                logger.error(f"Wake-Word-Thread beendet mit Fehler: {e}")

        thread = threading.Thread(target=run, daemon=True, name="wake-word-listener")
        thread.start()
        return thread

    def start_telegram_thread(self):
        if not self.telegram.configured:
            logger.info("Telegram-Listener nicht gestartet: kein Bot-Token konfiguriert.")
            return None

        def run():
            try:
                self.telegram.listen(
                    on_message=self.handle_telegram_message,
                    stop_flag=lambda: self._stop_background,
                )
            except Exception as e:
                logger.error(f"Telegram-Thread beendet mit Fehler: {e}")

        thread = threading.Thread(target=run, daemon=True, name="telegram-listener")
        thread.start()
        return thread

    def stop(self):
        self._stop_background = True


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
    core.start_telegram_thread()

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
