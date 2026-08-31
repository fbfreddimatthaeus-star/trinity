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
from backend.services.proactive_agent import ProactiveAgentService
from backend.services.focus_mode import FocusModeService
from backend.services.routine_service import RoutineService
from backend.services.hand_tracking import HandTrackingService
from backend.services.graph_state_service import GraphStateService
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
        # Punkt 4D: proaktives Verhalten. Muss vor BudgetGuard stehen, der
        # optional hineinreicht (Budget-Warnung -> naechster Turn erwaehnt sie).
        self.proactive = ProactiveAgentService()
        self.budget_guard = BudgetGuard(telegram=self.telegram, proactive=self.proactive, notify=self.notify)
        # Deep Work Modus + Predictive Context (Basis): reine In-Memory/Datei-
        # Buchhaltung, siehe focus_mode.py/routine_service.py.
        self.focus = FocusModeService()
        self.routine = RoutineService()
        # TrinityOS Phase E: Hand-Gesten via MediaPipe/Webcam (siehe hand_tracking.py).
        # on_gesture-Callback laeuft aus dem Kamera-Thread heraus.
        self.hand_tracking = HandTrackingService(on_gesture=self._handle_hand_gesture)
        # Fist-Geste ("stop") beendet den laufenden Gespraechs-Modus vorzeitig,
        # siehe _run_followup_listening weiter unten.
        self._followup_stop_requested = False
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
        self.cost_report = CostReportService(telegram=self.telegram, notify=self.notify, panel_broadcast=self.broadcast)
        self.audio_cues = AudioCueService()
        self.alpaca = AlpacaService()
        # Alle Agenten/Services bekommen den Router statt direkt LLMService — lokales
        # Modell ist damit ueberall der Standard, Claude nur die Eskalation.
        self.email_agent = EmailAgent(self.router, self.gmail, memory=self.memory)
        self.briefing_agent = BriefingAgent(self.router, self.memory, self.gmail)
        self.orchestrator = Orchestrator(
            self.router, self.tts, self.memory, self.self_optimize,
            self.email_agent, self.briefing_agent,
            on_new_facts=self._broadcast_new_facts,
            windows_agent=self.windows_agent,
            # Punkt 3: Bild-Vision braucht direkten Claude-Zugriff (self.llm,
            # nicht den Router — lokale Modelle koennen kein Vision), Video-
            # Verarbeitung nutzt STTService fuer lokale Dateien.
            vision_llm=self.llm,
            stt=self.stt,
            routine=self.routine,
        )

        # Trinity Interface Redesign Phase 3: Live-Node-Graph fuer den Builder-
        # Modus. Liest nur (siehe graph_state_service.py Docstring), braucht
        # daher die fertig aufgebaute TrinityCore-Instanz erst am Ende von
        # __init__, nicht einzelne Services vorher.
        self.graph_state = GraphStateService(self)
        # Steuert die Broadcast-Kadenz (siehe start_graph_broadcast_thread):
        # schneller waehrend jemand tatsaechlich im Builder-Modus zuschaut.
        self._builder_mode_active = False
        # Weckt den schlafenden Broadcast-Thread sofort auf, wenn der Renderer
        # gerade erst in den Builder-Modus gewechselt ist — sonst koennte der
        # Thread noch bis zu 60s (die "ambiente" Kadenz) in seinem alten Sleep
        # haengen, bevor die erste wirklich frische Aktualisierung kommt.
        self._graph_broadcast_wake = threading.Event()

        self._stop_background = False
        self._muted = False
        # Punkt 4D: verhindert, dass der Idle-Nudge-Thread (siehe
        # start_proactive_nudge_thread) waehrend eines echten Turns dazwischenredet.
        self._turn_active = False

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

        self._turn_active = True
        self.proactive.note_interaction()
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

        # Deep Work Modus: muss VOR der Antwort behandelt werden (nicht im
        # Action-Dispatch-Block weiter unten, der erst NACH dem Sprechen
        # laeuft) — beim Beenden soll die gepufferte Zusammenfassung Teil der
        # gesprochenen Antwort sein, kein zweiter, nachgeschobener Turn.
        focus_action = result.get("action")
        if focus_action == "focus_start":
            self.focus.start()
        elif focus_action == "focus_stop":
            duration_minutes, buffered = self.focus.stop()
            result["response"] = self._build_focus_summary(
                result.get("response", ""), duration_minutes, buffered
            )
            if buffered:
                result["panel"] = {
                    "title": "Während Deep Work gepuffert",
                    "fields": [(title, body) for title, body in buffered],
                }

        response = result.get("response", "")
        panel = result.get("panel")

        # Punkt 4D: eine wartende proaktive Nachricht (Self-Optimize-Vorschlag/
        # Budget-Warnung/neue Fakten) wird VOR die eigentliche Antwort gehaengt —
        # unterbricht dadurch nie einen laufenden Turn, kommt aber trotzdem
        # zeitnah beim naechsten echten Kontakt an.
        notice = self.proactive.pop_pending_notice()
        if notice and response:
            response = f"{notice} {response}"
        elif notice:
            response = notice

        self.memory.log_message("Trinity", response, llm=self.router)
        self.self_optimize.log_interaction(user_text, response)

        if speak and not self._muted:
            self.broadcast({"type": "state", "state": "speaking"})
            self.tts.speak(response)
        self.broadcast({"type": "response", "text": response})
        if panel:
            self.broadcast({"type": "panel", "data": panel})
        action = result.get("action")
        if action == "open_builder":
            # Punkt 2 (2026-08-30): Builder ist ein Panel im Hauptfenster
            # (kein eigenes Fenster mehr) — Electron togglet es per WS-Signal.
            self.broadcast({"type": "builder", "state": "open"})
        elif action == "close_builder":
            self.broadcast({"type": "builder", "state": "close"})
        elif action == "project":
            # Punkt 3: Webseite/Bild/Video im Hauptfenster anzeigen/schliessen.
            self.broadcast({"type": "project", **result.get("project", {})})
        elif action == "stage":
            # Ambient Display §8: Bild/Datei/URL/Notiz auf Bildschirm 2 zeigen.
            self.broadcast({"type": "stage", **result.get("stage", {})})
        self.broadcast({"type": "state", "state": "idle"})
        self._turn_active = False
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

        self._followup_stop_requested = False
        deadline = time.monotonic() + window_seconds
        while (
            time.monotonic() < deadline
            and not self._stop_background
            and not self._followup_stop_requested
        ):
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

    def _handle_hand_gesture(self, action: str):
        """Callback fuer HandTrackingService (Phase E), laeuft aus dem
        Kamera-Thread heraus. Drei Aktionen, siehe hand_tracking.py:
          'open_builder' -> gleiches Panel-Signal wie der Sprachbefehl
          'listen'       -> wie Win+J/Wake-Word: einen kompletten Turn starten
          'stop'         -> laufenden Gespraechs-Modus (siehe
                             _run_followup_listening) sofort beenden. Bewusst
                             begrenzter Umfang: es gibt aktuell keinen
                             generischen Mechanismus, um eine bereits
                             laufende TTS-Ausgabe oder einen LLM-Call
                             mitten drin abzubrechen (Regel 4 gilt fuer
                             Fehler, nicht fuer Interrupts) — das waere eine
                             eigene, groessere Erweiterung. 'stop' wirkt daher
                             gezielt auf den Gespraechs-Modus, nicht auf jede
                             beliebige laufende Aktion."""
        logger.info(f"Hand-Geste ausgeloest: {action}")
        if action == "open_builder":
            self.broadcast({"type": "builder", "state": "open"})
        elif action == "listen":
            threading.Thread(target=self.handle_wake, daemon=True, name="gesture-listen").start()
        elif action == "stop":
            self._followup_stop_requested = True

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
        # Punkt 4D: zusaetzlich zum Panel bestaetigt Trinity das kurz im
        # naechsten Sprach-Turn ("Uebrigens, ich habe mir gemerkt: ...").
        self.proactive.note_new_facts(new_facts)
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

    def notify(self, title: str, body: str, level: str = "info"):
        """Windows-Toast + In-App-Toast im Electron-Fenster (Trinity Interface
        Redesign Phase 5), unabhaengig davon ob das HUD gerade sichtbar ist.
        Ergaenzt Telegram als zweiten, lokal sichtbaren Kanal (siehe MVP-Plan
        Abschnitt 2.1 'Benachrichtigung').

        `level`: 'info'|'warning'|'critical'|'ok' — steuert nur die Optik der
        In-App-Toast-Karte (Randfarbe/Icon, siehe app.js showToast()), keine
        Verhaltensaenderung. Default 'info' fuer alle bisherigen Aufrufstellen
        (Self-Optimize-Vorschlag, Kosten-Report) — beide bleiben unveraendert
        rein informativ. BudgetGuard ruft zusaetzlich mit 'warning'/'critical'
        auf (siehe budget_guard.py _send_warning()).

        Deep Work Modus: waehrend Fokus.is_active gepuffert statt sofort
        angezeigt (siehe focus_mode.py) — einziger Aufrufpunkt fuer Toasts,
        daher reicht diese eine Weiche fuer die komplette "Benachrichtigungen
        puffern"-Anforderung. Level geht beim Puffern bewusst verloren (die
        gepufferte Zusammenfassung landet ohnehin als normales Panel, nicht
        als Toast, siehe handle_user_text/_build_focus_summary)."""
        if self.focus.buffer_notice(title, body):
            return
        self.broadcast({"type": "notify", "title": title, "body": body, "level": level})

    @staticmethod
    def _build_focus_summary(base_response: str, duration_minutes: float, buffered: list) -> str:
        """Baut die gesprochene Zusammenfassung beim Beenden des Deep Work
        Modus — 'ehrliche Auswertung' laut Vision, hier bewusst schlicht auf
        Dauer + Anzahl gepufferter Benachrichtigungen begrenzt (keine
        Aktivitaets-Analyse, siehe focus_mode.py Docstring)."""
        minutes = round(duration_minutes)
        duration_text = f"{minutes} Minute{'n' if minutes != 1 else ''}"
        if not buffered:
            notice_text = "Es kam nichts Neues rein."
        else:
            notice_text = (
                f"{len(buffered)} Benachrichtigung{'en' if len(buffered) != 1 else ''} "
                "haben gewartet, du siehst sie im Panel."
            )
        return f"{base_response} {duration_text} fokussiert. {notice_text}".strip()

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

    def start_hand_tracking_thread(self):
        """TrinityOS Phase E. Gleiches Muster wie start_wake_word_thread:
        HandTrackingService.start() blockiert bis stop_flag() True liefert.
        No-Op (kein Thread) wenn hand_tracking.enabled=false oder
        mediapipe/opencv fehlen — bereits in HandTrackingService.__init__
        geprueft und geloggt."""
        if not self.hand_tracking.enabled:
            return None

        def run():
            try:
                self.hand_tracking.start(stop_flag=lambda: self._stop_background)
            except Exception as e:
                logger.error(f"Hand-Tracking-Thread beendet mit Fehler: {e}")

        thread = threading.Thread(target=run, daemon=True, name="hand-tracking")
        thread.start()
        return thread

    def start_proactive_nudge_thread(self):
        """Punkt 4D, einziger wirklich unaufgeforderter Ausloeser: prueft
        periodisch ob seit `proactive.idle_nudge_hours` nichts mehr passiert
        ist und meldet sich dann kurz selbst — aber nur wenn gerade kein
        echter Turn laeuft (self._turn_active) und Trinity nicht stumm ist."""
        if not self.proactive.enabled:
            return None

        def run():
            while not self._stop_background:
                time.sleep(60)
                if self._turn_active or self._muted or self.focus.is_active:
                    continue
                nudge = self.proactive.check_idle_nudge()
                if not nudge:
                    continue
                logger.info(f"Proaktiver Nudge: {nudge!r}")
                self.memory.log_message("Trinity (proaktiv)", nudge, llm=self.router)
                self.broadcast({"type": "state", "state": "speaking"})
                self.tts.speak(nudge)
                self.broadcast({"type": "response", "text": nudge})
                self.broadcast({"type": "state", "state": "idle"})

        thread = threading.Thread(target=run, daemon=True, name="proactive-nudge")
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

    def start_routine_hint_thread(self):
        """Predictive Context (Basis + erweitert): prueft periodisch ob fuer die
        aktuelle Uhrzeit/Wochentag ein wiederkehrendes Intent-Muster erkennbar
        ist (RoutineService.get_predictive_hint: woechentliches Muster inkl.
        Wochen-Streak, sonst monatliches Muster) und reiht einen Hinweis in die
        proaktive Warteschlange ein (kommt beim naechsten echten Kontakt,
        gleiches Prinzip wie Self-Optimize-Vorschlaege/neue Fakten). Laeuft
        nicht waehrend eines aktiven Deep Work Modus (gleiche Begruendung wie
        beim Idle-Nudge: nicht dazwischenreden)."""
        if not self.routine.enabled:
            return None

        def run():
            while not self._stop_background:
                time.sleep(900)  # alle 15 Minuten pruefen
                if self.focus.is_active:
                    continue
                try:
                    hint = self.routine.get_predictive_hint()
                except Exception as e:
                    logger.error(f"Routine-Hinweis-Check fehlgeschlagen: {e}")
                    continue
                if hint:
                    logger.info(f"Predictive Context: Routine-Hinweis erkannt: {hint!r}")
                    self.proactive.note_routine_hint(hint)

        thread = threading.Thread(target=run, daemon=True, name="routine-hint")
        thread.start()
        return thread

    def start_health_check_thread(self):
        """Echter Live-Healthcheck fuer Whisper/Wake-Word/Ollama im Ambient
        Display (bisher reiner Platzhalter, siehe STATUS.md 'Service-Status-
        Punkte'). Broadcastet periodisch {type:'service_status', whisper,
        wake_word, ollama} — display.js zeigt damit echte Zustaende statt nur
        'ok sobald Backend verbunden'. Erster Check laeuft sofort beim Start
        (kein 5-Minuten-Warten auf die erste echte Anzeige)."""
        def run():
            while not self._stop_background:
                whisper_ok = self.stt.health_check()
                wake_word_ok = self.wake_word.health_check()
                ollama_ok = self.local_llm.is_reachable() if self.local_llm.enabled else None
                self.broadcast({
                    "type": "service_status",
                    "whisper": whisper_ok,
                    "wake_word": wake_word_ok,
                    "ollama": ollama_ok,
                })
                time.sleep(300)  # alle 5 Minuten erneut pruefen

        thread = threading.Thread(target=run, daemon=True, name="health-check")
        thread.start()
        return thread

    def set_builder_mode_active(self, active: bool):
        """Renderer meldet einmalig beim Betreten/Verlassen des Builder-Modus
        (WS 'builder_mode'), damit start_graph_broadcast_thread schneller
        senden kann waehrend jemand den Graphen tatsaechlich anschaut. Weckt
        den Broadcast-Thread beim Aktivieren sofort auf (siehe
        _graph_broadcast_wake) statt bis zu 60s im alten Sleep-Intervall
        haengenzubleiben — sonst saehe der Nutzer den Graphen erst mit
        spuerbarer Verzoegerung nach dem Umschalten."""
        self._builder_mode_active = active
        if active:
            self._graph_broadcast_wake.set()

    def start_graph_broadcast_thread(self):
        """Trinity Interface Redesign Phase 3: broadcastet periodisch den
        Live-Node-Graph fuer den Builder-Modus (siehe graph_state_service.py).
        Kadenz haengt von _builder_mode_active ab: alle 12s waehrend der
        Builder-Modus offen ist (fuehlt sich 'live' an), sonst alle 60s (haelt
        die Voice-Mode-Statuspunkte ONLINE/OBSIDIAN/LLM einigermassen frisch,
        ohne bei niemandem hinschauen unnoetig oft Ollama/den Vault abzufragen).
        Erster Broadcast sofort beim Start, gleiches Muster wie
        start_health_check_thread. wait() statt sleep(): set_builder_mode_active
        kann den Thread vorzeitig aufwecken, sobald der Renderer in den
        Builder-Modus wechselt, statt den alten 60s-Sleep zu Ende laufen zu
        lassen."""
        def run():
            while not self._stop_background:
                snapshot = self.graph_state.snapshot()
                self.broadcast(snapshot)
                self._graph_broadcast_wake.wait(timeout=12 if self._builder_mode_active else 60)
                self._graph_broadcast_wake.clear()

        thread = threading.Thread(target=run, daemon=True, name="graph-broadcast")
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
            elif msg_type == "builder_mode":
                # Trinity Interface Redesign Phase 3: Renderer betritt/verlaesst
                # den Builder-Modus -> Graph-Broadcast-Kadenz anpassen.
                core.set_builder_mode_active(bool(msg.get("active", False)))
    finally:
        core.unregister(ws)
        logger.info("Electron-Client getrennt.")


async def main_async():
    settings = load_settings()
    port = settings.get("app", {}).get("websocket_port", 8765)

    loop = asyncio.get_event_loop()
    core = TrinityCore(loop)

    scheduler = BackgroundScheduler()
    core.self_optimize.register_nightly_job(
        scheduler, llm=core.router, telegram=core.telegram, notify=core.notify, proactive=core.proactive,
    )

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
    core.start_hand_tracking_thread()
    core.start_telegram_thread()
    core.start_alpaca_polling_thread()
    core.start_proactive_nudge_thread()
    core.start_routine_hint_thread()
    core.start_health_check_thread()
    core.start_graph_broadcast_thread()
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
