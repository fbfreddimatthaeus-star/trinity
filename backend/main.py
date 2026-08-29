"""
TRINITY Backend Entry Point.
Startet den WebSocket-Server (localhost:8765), die Wake-Word-Ueberwachung,
den Telegram-Listener und den APScheduler fuer den naechtlichen Self-Optimize-Job.

Electron verbindet sich als WebSocket-Client und bekommt State-Updates
(idle/listening/speaking), Text-Antworten und strukturierte Panel-Daten.
"""
import asyncio
import json
import random
import threading
import time
from typing import Optional, Set

import websockets
from apscheduler.schedulers.background import BackgroundScheduler

from backend.services.config import load_settings
from backend.services.logger import get_logger
from backend.services.llm_service import LLMService
from backend.services.local_llm_service import LocalLLMService
from backend.services.model_router import ModelRouter
from backend.services.tts_service import TTSService
from backend.services.stt_service import STTService
from backend.services.wake_word import WakeWordService
from backend.services.memory_service import MemoryService
from backend.services.self_optimize import SelfOptimizeService
from backend.services.telegram_service import TelegramService
from backend.services.gmail_service import GmailService
from backend.services.windows_agent import WindowsAgentService
from backend.services.cost_report import CostReportService
from backend.services.audio_cues import AudioCueService
from backend.services.alpaca_service import AlpacaService
from backend.services.budget_guard import BudgetGuard
from backend.agents.orchestrator import Orchestrator
from backend.agents.email_agent import EmailAgent
from backend.agents.briefing_agent import BriefingAgent

logger = get_logger("main")

# Nutzerwunsch: "muss fuer normale Fragen schneller werden oder sowas sagen
# wie 'ich pruefe das kurz'". Statt schweigend auf eine langsamere Antwort
# (Claude-Eskalation, kaltes lokales Modell) zu warten, sagt Trinity nach
# FILLER_DELAY_SECONDS eine kurze Zwischenmeldung — schnelle lokale Antworten
# bleiben davon unberuehrt (Timer wird schlicht nie faellig).
FILLER_DELAY_SECONDS = 1.4
FILLER_PHRASES = [
    "Ich prüfe das kurz.",
    "Einen Moment.",
    "Sekunde, ich schau nach.",
    "Ich bin dran.",
]


class TrinityCore:
    """Buendelt einen kompletten Turn: Zuhoeren/Lesen -> Orchestrator -> Sprechen -> Merken."""

    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.clients: Set[websockets.WebSocketServerProtocol] = set()
        self._clients_lock = threading.Lock()

        # self.llm bleibt bestehen: ModelRouter braucht ihn intern fuer Eskalationen,
        # und Architektur-Regel 1 ("Claude nur ueber LLMService") bleibt so strikt gewahrt.
        self.llm = LLMService()
        self.local_llm = LocalLLMService()
        self.telegram = TelegramService()
        self.budget_guard = BudgetGuard(telegram=self.telegram)
        coder_model = load_settings().get("local_llm", {}).get("coder_model")
        self.router = ModelRouter(
            self.local_llm, self.llm, budget_guard=self.budget_guard, coder_model=coder_model,
        )

        self.tts = TTSService()
        self.stt = STTService()
        self.memory = MemoryService()
        self.self_optimize = SelfOptimizeService()
        self.wake_word = WakeWordService()
        self.gmail = GmailService()
        self.windows_agent = WindowsAgentService()
        self.cost_report = CostReportService(telegram=self.telegram, notify=self.notify)
        self.audio_cues = AudioCueService()
        self.alpaca = AlpacaService()
        # Alle Agenten/Services bekommen den Router statt direkt LLMService — lokales
        # Modell ist damit ueberall der Standard, Claude nur die Eskalation.
        self.email_agent = EmailAgent(self.router, self.gmail)
        self.briefing_agent = BriefingAgent(self.router, self.memory, self.gmail)
        self.orchestrator = Orchestrator(
            self.router, self.tts, self.memory, self.self_optimize,
            self.email_agent, self.briefing_agent,
            on_new_facts=self._broadcast_new_facts,
            windows_agent=self.windows_agent,
        )

        self._stop_background = False
        self._muted = False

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

        self.memory.log_message("User", user_text, llm=self.router)

        result_holder = {}
        done = threading.Event()

        def run_orchestrator():
            try:
                result_holder["result"] = self.orchestrator.route_and_handle(user_text)
            except Exception as e:
                logger.error(f"Orchestrator-Fehler: {e}")
                result_holder["result"] = {
                    "response": "Entschuldige, da ist etwas schiefgelaufen.",
                    "panel": None,
                }
            finally:
                done.set()

        threading.Thread(target=run_orchestrator, daemon=True, name="orchestrator-turn").start()

        # Zwischenmeldung bei Verzoegerung (siehe FILLER_DELAY_SECONDS oben) —
        # nur wenn ohnehin gesprochen wird, ein reiner Text-/Telegram-Turn
        # bleibt unveraendert stumm und wartet direkt auf das Ergebnis.
        if speak and not self._muted:
            answered_in_time = done.wait(timeout=FILLER_DELAY_SECONDS)
            if not answered_in_time:
                filler = random.choice(FILLER_PHRASES)
                self.broadcast({"type": "state", "state": "speaking"})
                self.tts.speak(filler)
                done.wait()
        else:
            done.wait()

        result = result_holder.get("result", {})
        response = result.get("response", "")
        panel = result.get("panel")

        self.memory.log_message("Trinity", response, llm=self.router)
        self.self_optimize.log_interaction(user_text, response)

        if speak and not self._muted:
            self.broadcast({"type": "state", "state": "speaking"})
            self.tts.speak(response)
        self.broadcast({"type": "response", "text": response})
        if panel:
            self.broadcast({"type": "panel", "data": panel})
        if result.get("action") == "open_builder":
            # TrinityOS Phase D: Sprachbefehl "Trinity Builder" -> Electron
            # (main.js) oeffnet das Builder-Fenster. Reiner Signal-Broadcast,
            # kein eigener Zustand hier im Backend noetig.
            self.broadcast({"type": "open_builder"})
        elif result.get("action") == "stage":
            # Ambient Display §8: Bild/Datei/URL/Notiz auf Bildschirm 2 zeigen.
            self.broadcast({"type": "stage", **result.get("stage", {})})
        self.broadcast({"type": "state", "state": "idle"})
        return response

    def handle_wake(self):
        """Callback fuer WakeWordService: Aufnahme -> Transkription -> Turn.
        Zwei akustische Signale, damit der Nutzer auch ohne Bildschirmblick weiss
        was passiert: activation ("ich hoere zu") beim Start der Aufnahme,
        thinking ("ich verarbeite das") sobald Sprache erkannt wurde."""
        if not self._muted:
            self.audio_cues.play_activation()
        self.broadcast({"type": "state", "state": "listening"})
        text = self.stt.record_and_transcribe(duration_seconds=5.0)
        if not text:
            logger.info("Keine Sprache erkannt.")
            self.broadcast({"type": "state", "state": "idle"})
            return
        logger.info(f"Erkannt: {text}")
        if not self._muted:
            self.audio_cues.play_thinking()
        self.handle_user_text(text, speak=True)
        self._run_followup_listening()

    def _run_followup_listening(self):
        """'Gespraechs-Modus': nach einer Interaktion bleibt Trinity fuer
        wake_word.follow_up_window_seconds im aktiven Zuhoer-Modus, OHNE dass
        das Wake-Word erneut gesagt werden muss ("muss immer zuhoeren").
        Jede per VAD erkannte Sprache in diesem Fenster wird transkribiert;
        _is_addressed_to_trinity() entscheidet aus dem Kontext, ob sie
        wirklich an Trinity gerichtet ist ("dem Kontext nach erschliessen ob
        ich mit ihr rede") oder eher Hintergrundgespraech/mit einer anderen
        Person — nur im ersten Fall wird tatsaechlich geantwortet. Jede echte
        Interaktion verlaengert das Fenster, echte Stille laesst es ablaufen
        und Trinity faellt zurueck auf reines Wake-Word-Hoeren."""
        window_seconds = self.wake_word.follow_up_window_seconds
        if window_seconds <= 0:
            return

        deadline = time.monotonic() + window_seconds
        while time.monotonic() < deadline and not self._stop_background:
            remaining = deadline - time.monotonic()
            listen_for = min(4.0, max(1.5, remaining))
            self.broadcast({"type": "state", "state": "listening"})
            text = self.stt.record_and_transcribe(duration_seconds=listen_for)
            if not text:
                continue  # Stille/Rauschen (VAD-gefiltert) -> Fenster laeuft einfach weiter

            if self._is_addressed_to_trinity(text):
                logger.info(f"Gespraechs-Modus: {text!r} (an Trinity gerichtet)")
                if not self._muted:
                    self.audio_cues.play_thinking()
                self.handle_user_text(text, speak=True)
                deadline = time.monotonic() + window_seconds
            else:
                logger.info(f"Gespraechs-Modus: {text!r} ignoriert (nicht an Trinity gerichtet)")

        self.broadcast({"type": "state", "state": "idle"})

    def _is_addressed_to_trinity(self, text: str) -> bool:
        """Kontext-Check fuer den Gespraechs-Modus. Schneller Pfad ohne
        LLM-Aufruf: wird sie beim Namen genannt, gilt der Satz als sicher an
        sie gerichtet. Sonst entscheidet ein kurzer, guenstiger
        Klassifikations-Call ueber den ModelRouter (laeuft lokal, kein
        Claude-Aufruf fuer diese einfache Ja/Nein-Einschaetzung noetig)."""
        if "trinity" in text.lower():
            return True
        try:
            classification = self.router.ask(
                f'Satz (direkt nach einem Gespraech mit einem Sprachassistenten '
                f'aufgenommen): "{text}"\n\n'
                "Ist dieser Satz inhaltlich eine Frage oder Anweisung AN den "
                "Assistenten, oder eher Hintergrundgespraech/Selbstgespraech/mit "
                "einer anderen Person? Antworte NUR mit 'JA' oder 'NEIN'.",
                max_tokens=5,
            )
            return classification.strip().upper().startswith("JA")
        except Exception as e:
            logger.warning(
                f"Kontext-Check fehlgeschlagen ({e}) — werte sicherheitshalber "
                "als 'an Trinity gerichtet', um niemanden ins Leere reden zu lassen."
            )
            return True

    def handle_telegram_message(self, text: str, chat_id: str):
        """Telegram-Nachrichten laufen durch denselben Orchestrator, sprechen aber
        nicht lokal (der Nutzer ist ggf. nicht am Rechner)."""
        logger.info(f"Telegram-Nachricht von {chat_id}: {text}")
        self.memory.log_message("User (Telegram)", text, llm=self.router)
        result = self.orchestrator.route_and_handle(text)
        response = result.get("response", "")
        self.memory.log_message("Trinity", response, llm=self.router)
        self.self_optimize.log_interaction(text, response, meta={"channel": "telegram"})
        self.telegram.send_message(response, chat_id=chat_id)

    def _broadcast_new_facts(self, new_facts: list):
        """Callback fuer Orchestrator: kommt aus einem Hintergrund-Thread, sobald die
        asynchrone Fakt-Extraktion fertig ist (siehe orchestrator.py)."""
        self.broadcast({
            "type": "panel",
            "data": {
                "title": "Neue Fakten gemerkt",
                "fields": [(f"Fakt {i+1}", f) for i, f in enumerate(new_facts)],
            },
        })

    def set_muted(self, muted: bool):
        """Stumm-Schaltung ueber das Tray-Menue: unterdrueckt TTS + Signaltoene,
        Trinity bleibt aber voll funktionsfaehig (Panel/Text/Logging laufen weiter)."""
        self._muted = muted
        logger.info(f"Stumm geschaltet: {muted}")

    def notify(self, title: str, body: str):
        """Windows-Toast im Electron-Fenster, unabhaengig davon ob das HUD gerade
        sichtbar ist. Ergaenzt Telegram als zweiten, lokal sichtbaren Kanal
        (siehe MVP-Plan Abschnitt 2.1 'Benachrichtigung')."""
        self.broadcast({"type": "notify", "title": title, "body": body})

    def handle_telegram_callback(self, data: str, chat_id: str, callback_query_id: str):
        """Reagiert auf Genehmigen/Ablehnen-Buttons unter Self-Optimize-Vorschlaegen."""
        result = self.self_optimize.handle_telegram_decision(data)
        if result is None:
            self.telegram.answer_callback_query(callback_query_id, "Unbekannte Aktion.")
            return
        self.telegram.answer_callback_query(callback_query_id, "Erledigt.")
        self.telegram.send_message(result, chat_id=chat_id)

    def run_daily_briefing(self):
        """Vom APScheduler taeglich (Standard 07:00) aufgerufen. Spricht das Briefing
        lokal (ElevenLabs/pyttsx3), schickt es per Telegram und zeigt es im Panel —
        alle drei Kanaele gleichzeitig, wie in CLAUDE.md Phase 3 gefordert."""
        logger.info("Starte Daily Briefing ...")
        try:
            result = self.briefing_agent.generate()
        except Exception as e:
            logger.error(f"Daily Briefing fehlgeschlagen: {e}")
            return

        text = result.get("response", "")
        panel = result.get("panel")
        if not text:
            return

        if not self._muted:
            self.broadcast({"type": "state", "state": "speaking"})
            self.tts.speak(text)
        self.broadcast({"type": "response", "text": text})
        if panel:
            self.broadcast({"type": "panel", "data": panel})
        self.broadcast({"type": "state", "state": "idle"})

        if self.telegram.configured and self.telegram.chat_id:
            self.telegram.send_message(f"Daily Briefing:\n\n{text}")
        else:
            logger.warning("Telegram nicht konfiguriert/keine Chat-ID — Briefing nur lokal + Panel.")

        self.memory.log_message("Trinity (Briefing)", text, llm=self.router)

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

    def start_alpaca_polling_thread(self):
        """Sendet in regelmaessigen Abstaenden (alpaca.poll_seconds) einen
        'finance'-WS-Broadcast fuer die Ambient-Display-Anzeige. No-Op wenn
        Alpaca nicht konfiguriert ist (kein Thread wird gestartet)."""
        if not self.alpaca.enabled:
            return None

        def run():
            while not self._stop_background:
                snapshot = self.alpaca.get_snapshot()
                if snapshot:
                    self.broadcast({"type": "finance", **snapshot})
                time.sleep(max(5, self.alpaca.poll_seconds))

        thread = threading.Thread(target=run, daemon=True, name="alpaca-poll")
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
                    on_callback=self.handle_telegram_callback,
                    stop_flag=lambda: self._stop_background,
                )
            except Exception as e:
                logger.error(f"Telegram-Thread beendet mit Fehler: {e}")

        thread = threading.Thread(target=run, daemon=True, name="telegram-listener")
        thread.start()
        return thread

    def warmup_local_llm(self):
        """Laedt das lokale Modell direkt beim Start ins VRAM (statt erst bei der
        ersten echten Anfrage). Ohne Warmup wuerde der allererste Request nach
        Backend-Start durch die Ladezeit leicht den ModelRouter-Timeout reissen
        und unnoetig an Claude eskalieren. Laeuft in einem eigenen Thread, damit
        der Server-Start nicht blockiert."""
        if not self.local_llm.enabled:
            return

        def run():
            try:
                if not self.local_llm.is_reachable():
                    logger.info("Ollama nicht erreichbar — Warmup uebersprungen.")
                    return
                self.local_llm.ask("Hallo", max_tokens=10)
                logger.info("Lokales Modell vorgewaermt (im VRAM geladen).")
            except Exception as e:
                logger.warning(f"Warmup des lokalen Modells fehlgeschlagen: {e}")

        threading.Thread(target=run, daemon=True, name="local-llm-warmup").start()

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
            elif msg_type == "mute":
                core.set_muted(bool(msg.get("muted", False)))
    finally:
        core.unregister(ws)
        logger.info("Electron-Client getrennt.")


async def main_async():
    settings = load_settings()
    port = settings.get("app", {}).get("websocket_port", 8765)

    loop = asyncio.get_event_loop()
    core = TrinityCore(loop)

    scheduler = BackgroundScheduler()
    core.self_optimize.register_nightly_job(scheduler, llm=core.router, telegram=core.telegram, notify=core.notify)

    briefing_cfg = settings.get("briefing", {})
    if briefing_cfg.get("enabled", True):
        time_str = briefing_cfg.get("time", "07:00")
        hour, minute = (int(p) for p in time_str.split(":"))
        scheduler.add_job(
            core.run_daily_briefing, "cron", hour=hour, minute=minute,
            id="daily_briefing", replace_existing=True,
        )
        logger.info(f"Daily Briefing Job registriert fuer {time_str} Uhr.")

    core.cost_report.register_weekly_job(scheduler)

    scheduler.start()

    core.start_wake_word_thread()
    core.start_telegram_thread()
    core.start_alpaca_polling_thread()
    core.warmup_local_llm()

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
