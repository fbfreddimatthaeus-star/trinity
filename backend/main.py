"""
Trinity Backend — WebSocket-Server (localhost:8765) + TrinityCore.

Startet den dauerhaften Gesprächsmodus (Voice Loop, siehe CLAUDE.md):
    listening -> (Stille erkannt) -> thinking -> speaking -> tts_done -> listening -> ...
Jeder State-Übergang wird geloggt und per WebSocket an Electron gebroadcastet.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
import uuid

from backend.agents.orchestrator import Orchestrator, classify_intent, classify_task_type
from backend.agents.self_dev_orchestrator import SelfDevOrchestrator
from backend.services import self_optimize, token_log
from backend.services.budget_guard import BudgetGuard
from backend.services.builder_service import BuilderService
from backend.services.code_gen_service import CodeGenService
from backend.services.config import get as cfg_get
from backend.services.config import load_settings
from backend.services.control_service import ControlService
from backend.services.game_mode_service import GameModeService
from backend.services.git_workspace_service import GitWorkspaceService
from backend.services.graph_state_service import GraphStateService
from backend.services.image_gen_service import ImageGenService
from backend.services.llm_service import LLMService
from backend.services.local_llm_service import LocalLLMError, LocalLLMService
from backend.services.logger import setup_logging
from backend.services.memory_service import MemoryService
from backend.services.model_router import ModelRouter
from backend.services.proactive_agent import ProactiveAgent
from backend.services.self_test_service import SelfTestService
from backend.services.stt_service import STTService
from backend.services.telegram_service import TelegramService
from backend.services.tts_service import TTSService
from backend.services.vision_service import VisionService
from backend.services.wake_word import WakeWordService
from backend.services.windows_agent import WindowsAgentService

logger = logging.getLogger("trinity.main")

# Von run_supervised.py erkannt: dieser Exit-Code bedeutet "kontrollierter
# Neustart nach einem genehmigten Selbstentwicklungs-Deploy", kein Crash
# (siehe TrinityCore.request_restart() und run_supervised.py Kopfkommentar).
RESTART_EXIT_CODE = 75

# Nur Fallback, falls der Obsidian-Vault (noch) nicht erreichbar ist (Regel 10)
# — im Normalfall liefert MemoryService.get_context() identity.md + Fakten +
# Session-Kontext als System-Prompt (siehe CLAUDE.md "Kontext-Aufbau").
SYSTEM_PROMPT_DEFAULT = (
    "Du bist Trinity, ein intelligenter Freund, kein foermlicher Assistent. "
    "Kurze Saetze, direkt zur Sache, maximal 3-4 Saetze ausser explizit mehr "
    "gewuenscht. Kein 'Gerne!', kein 'Natuerlich!', kein 'Selbstverstaendlich'. "
    "Du darfst widersprechen und eine eigene Meinung haben, du stimmst nicht "
    "automatisch zu."
)

# IMMER angehängt, unabhängig vom Vault-Kontext: die Antwort wird von
# TTSService laut vorgelesen, nicht gelesen. Ohne diese Regel neigen gerade
# lokale Modelle bei "strukturiert antworten" dazu, Markdown (Überschriften,
# Aufzählungen) zu produzieren — real beobachtet bei einer Two-Stage-
# Vollantwort. TTSService filtert übrig gebliebenes Markdown zusätzlich
# defensiv heraus (siehe tts_service._strip_markdown_for_speech), aber die
# Antwort soll erst gar nicht so generiert werden.
VOICE_STYLE_INSTRUCTION = (
    " WICHTIG: Deine Antwort wird laut vorgelesen (Text-zu-Sprache), niemand "
    "liest sie. Schreibe deshalb reinen Fließtext ohne Markdown — keine "
    "Überschriften (#), keine Aufzählungszeichen (-, *), keine nummerierten "
    "Listen, keine Code-Blöcke, keine Sternchen für Betonung."
)


class TrinityCore:
    def __init__(self, settings: dict):
        self.settings = settings
        self.voice_loop_enabled = cfg_get(settings, "voice_loop.enabled", True)
        # Zieldatei 10.1.4 GET /api/status ("Uptime", "aktives Modell") —
        # started_at real ab Prozessstart, last_source wird am Ende jedes
        # process_turn()-Aufrufs aktualisiert (siehe dort).
        self.started_at = time.time()
        self.last_source: str | None = None

        self.telegram = TelegramService(settings)
        self.budget_guard = BudgetGuard(settings, telegram_service=self.telegram)
        self.llm = LLMService(settings, budget_guard=self.budget_guard)
        self.local = LocalLLMService(settings)
        self.router = ModelRouter(settings, self.llm, self.local)
        # local_llm_service für VRAM-Management (Phase 7.2.8) — TTSService
        # weicht auf CPU aus solange Ollama ein Modell geladen hat.
        self.tts = TTSService(settings, local_llm_service=self.local)
        self.stt = STTService(settings)
        self.memory = MemoryService(settings)
        self.windows_agent = WindowsAgentService()
        # Zieldatei 8.4 (GATE) — App-Start/Fenster-Fokus/Datei-/URL-öffnen
        # für den `windows`-Intent, siehe control_service.py Moduldoc dafür
        # warum das eine dünne Ergänzung um WindowsAgentService ist statt
        # einer zweiten, parallelen Implementierung.
        self.control_service = ControlService(self.windows_agent)
        # Block C1 — Bild-Analyse (LLaVA via Ollama, siehe vision_service.py).
        # Eigener Service statt über ModelRouter/LocalLLMService (Regel-1-
        # Ausnahme gilt nur für Claude — für lokale Ollama-Aufrufe ist der
        # etablierte Präzedenzfall TTSService/GameModeService: Services mit
        # eigenem, andersartigem Ollama-Aufruf UND eigenem VRAM-Lebenszyklus
        # dürfen lokal direkt sprechen, siehe vision_service.py Moduldoc).
        self.vision = VisionService(settings, self.local)
        # Langzeit-Ziel "Bild-Generierung" — gleicher Lebenszyklus-
        # Präzedenzfall wie VisionService (eigener, lokaler Modell-Aufruf,
        # kein ModelRouter — siehe image_gen_service.py Moduldoc).
        self.image_gen = ImageGenService(settings, self.local)
        self.orchestrator = Orchestrator(
            self.router, self.memory, self.windows_agent, self.control_service,
            self.vision, self.image_gen,
        )
        self.proactive_agent = ProactiveAgent(settings, self.budget_guard, memory_service=self.memory)

        # Selbstentwicklung (Zieldatei Block 5) — self_dev.enabled=false
        # per Default, siehe settings.example.json. Services werden trotzdem
        # immer konstruiert (billig, kein Netzwerk-Call im Konstruktor) —
        # nur die tatsächliche Nutzung (Telegram-Polling, manueller Trigger,
        # Expiry-Sweep) ist gated, siehe main_async()/trigger_self_dev_cycle().
        # Kein automatischer 03:30-Job mehr (Nutzer-Anweisung 2026-09-08) —
        # Selbstentwicklung läuft ausschließlich auf Befehl.
        self.code_gen = CodeGenService(self.router)
        self.self_test = SelfTestService()
        self.git_workspace = GitWorkspaceService()
        self.self_dev = SelfDevOrchestrator(
            settings, self.router, self.telegram, self.code_gen, self.self_test,
            self.git_workspace, self.broadcast, self.request_restart,
        )
        self.wake_word = WakeWordService(settings, on_wake=self._on_manual_wake)

        # Phase 7.3 — Game Modus: siehe _enter_game_mode()/_exit_game_mode()
        # weiter unten und _game_mode_loop() ganz unten in dieser Datei.
        # threading.Event statt bool, weil sowohl der Voice-Loop-Thread als
        # auch der asyncio-Game-Modus-Task (über run_in_executor) drauf
        # zugreifen.
        self.game_mode = GameModeService(settings)
        self._game_mode_active = threading.Event()

        # TrinityOS Builder — zweiter Modus im Haupt-HUD-Fenster (Zieldatei
        # Block 8, KERN; kein eigenes Electron-Fenster mehr, siehe
        # electron/renderer/app.js), Node-Graph via vis-network. Siehe
        # _graph_state_loop weiter unten. graph_state_active/_graph_wake
        # steuern den Broadcast-Zyklus (5s aktiv/60s idle, Zieldatei 8.3.12).
        self.graph_state = GraphStateService(self)
        self.builder_service = BuilderService(self)
        self.graph_state_active = False
        self._graph_wake = asyncio.Event()

        self.two_stage_enabled = cfg_get(settings, "response.two_stage_enabled", True)
        self.two_stage_word_threshold = cfg_get(settings, "response.two_stage_word_threshold", 8)

        # Block A1 — Token-Streaming in die UI. Code-Default bewusst False
        # (nicht wie in settings.example.json/settings.json dokumentiert
        # True) — jeder Test/Aufrufer, der TrinityCore mit einem minimalen
        # Settings-Dict ohne diesen Schlüssel konstruiert, verhält sich damit
        # exakt wie vor Block A (kein on_chunk, keine stream_id in Broadcasts,
        # keine bestehende exact-match-Assertion bricht). Auf der echten
        # Maschine steht es über settings.json explizit auf True.
        self.streaming_enabled = cfg_get(settings, "llm.streaming_enabled", False)

        # Block A2 — Reflex-Modell für Stufe 1. Gleicher Grund für den
        # False-Code-Default wie oben; zusätzlich real riskant, es ungefragt
        # per Default an einzuschalten, so lange qwen2.5:0.5b nicht
        # garantiert gepullt ist (LocalLLMError fängt das zwar sauber ab,
        # siehe _generate_quick_reply(), aber "einfach an" ohne Modell wäre
        # bei jeder einzigen Stufe-1-Anfrage ein sinnloser Netzwerk-Roundtrip).
        self.reflex_enabled = cfg_get(settings, "response.reflex_enabled", False)
        self.reflex_model = cfg_get(settings, "response.reflex_model", "qwen2.5:0.5b")

        self.clients: set = set()
        self.state = "idle"
        self._event_loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None
        self._loop_running = False

    # ------------------------------------------------------------------
    # WebSocket Transport
    # ------------------------------------------------------------------
    def bind_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._event_loop = loop

    async def register(self, ws) -> None:
        self.clients.add(ws)
        await ws.send(json.dumps({"type": "state", "state": self.state}))

    async def unregister(self, ws) -> None:
        self.clients.discard(ws)

    async def _broadcast_async(self, message: dict) -> None:
        if not self.clients:
            return
        payload = json.dumps(message)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send(payload)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def broadcast(self, message: dict) -> None:
        """Thread-sichere Broadcast-Methode — vom Voice-Loop-Thread aufrufbar."""
        if self._event_loop is None:
            return
        try:
            asyncio.run_coroutine_threadsafe(self._broadcast_async(message), self._event_loop)
        except RuntimeError as exc:
            logger.debug("Broadcast übersprungen (Event-Loop nicht bereit): %s", exc)

    def _wake_graph_loop(self) -> None:
        """Thread-sicherer Weckruf für _graph_state_loop. asyncio.Event.set()
        ist NICHT thread-safe, wenn — wie bei _handle_toggle_node() — aus
        einem Hintergrund-Thread statt dem Event-Loop-Thread selbst
        aufgerufen (real beobachtet: ohne call_soon_threadsafe() kam der
        frische Snapshot trotzdem an, aber erst nach dem regulären
        5s-Timeout statt sofort — der direkte .set()-Aufruf über Thread-
        Grenzen hinweg wird vom Event Loop einfach nicht zuverlässig
        bemerkt). Über call_soon_threadsafe() auch vom Event-Loop-Thread
        selbst aus gefahrlos aufrufbar (siehe handle_ws_message
        'builder_mode'), deshalb hier einheitlich statt an zwei Stellen
        unterschiedlich zu handhaben."""
        if self._event_loop is None:
            return
        try:
            self._event_loop.call_soon_threadsafe(self._graph_wake.set)
        except RuntimeError as exc:
            logger.debug("Graph-Wake übersprungen (Event-Loop nicht bereit): %s", exc)

    # ------------------------------------------------------------------
    # State-Maschine
    # ------------------------------------------------------------------
    def _set_state(self, state: str) -> None:
        self.state = state
        self_optimize.log_state_transition(state)
        self.broadcast({"type": "state", "state": state})

    # ------------------------------------------------------------------
    # Block A1 — Token-Streaming: WS-Contract `stream_chunk: {stream_id,
    # text, done}` (`text` ist bei done=false immer ein Delta, bei done=true
    # ein leerer String — nur ein Ende-Signal). Ergänzt, ersetzt NICHT den
    # bestehenden `message`-Broadcast: der bleibt die einzige Quelle für
    # Logging/Speicher/nicht-streamende Clients und trägt bei einer
    # gestreamten Antwort zusätzlich dieselbe `stream_id`, damit app.js die
    # Live-Bubble beim endgültigen Text finalisiert statt eine zweite
    # anzulegen (siehe electron/renderer/app.js).
    # ------------------------------------------------------------------
    def _stream_id(self) -> str:
        return uuid.uuid4().hex[:12]

    def _make_stream_broadcaster(self, stream_id: str, abandon_event: threading.Event | None = None):
        """`abandon_event` (nur Stufe 2 im reflex-parallelen Pfad, siehe
        _run_two_stage_turn): wird gesetzt, wenn der Nutzer Stufe 1
        unterbrochen hat und die im Hintergrund weiterlaufende Stufe-2-
        Berechnung verworfen wird — ohne diese Bremse würde der bereits
        laufende Hintergrund-Thread munter weiter in den NÄCHSTEN Turn hinein
        broadcasten (anders als vorher: früher hing das Ergebnis nur
        ungenutzt im `stage2`-Dict, jetzt broadcastet schon `handle_user_text`
        selbst währenddessen, siehe Docstring dort)."""
        def _on_chunk(delta: str) -> None:
            if abandon_event is not None and abandon_event.is_set():
                return
            self.broadcast({"type": "stream_chunk", "stream_id": stream_id, "text": delta, "done": False})
        return _on_chunk

    def _broadcast_trinity_message(self, text: str, stream_id: str | None = None) -> None:
        msg = {"type": "message", "role": "trinity", "text": text}
        if stream_id:
            msg["stream_id"] = stream_id
        self.broadcast(msg)

    def notify(self, text: str, level: str = "info") -> None:
        """
        HUD-Benachrichtigung (TrinityOS Shell zeigt das als Overlay statt
        eines Windows-Toasts, siehe CLAUDE.md "TrinityOS Shell"). `level`:
        info | warning | critical | ok. Rein visuell — ersetzt nicht das
        gesprochene Wort, ProactiveAgent/BudgetGuard rufen das zusätzlich
        zum Sprechen auf.
        """
        self.broadcast({"type": "notify", "text": text, "level": level})

    def request_restart(self, reason: str) -> None:
        """
        Zieldatei Block 5 — an SelfDevOrchestrator als `restart_fn`
        übergeben, thread-sicher aufrufbar (der Aufrufer sitzt im
        Telegram-Poll-Thread, nicht im Event-Loop-Thread, siehe
        telegram_service.py start_polling()).

        Broadcastet eine kurze Vorwarnung, wartet kurz damit verbundene
        Clients sie noch empfangen (Electron zeigt sie als notify-Overlay/
        Chat-Nachricht), beendet den Prozess dann mit RESTART_EXIT_CODE.
        `run_supervised.py` erkennt genau diesen Code als "kontrollierter
        Neustart, kein Crash" und startet sofort neu. `app.js` verbindet
        sich ohnehin automatisch alle 2s neu (kein Code-Change nötig).
        """
        logger.info("Kontrollierter Neustart angefordert: %s", reason)
        try:
            self.notify("Trinity deployt eine genehmigte Änderung und startet kurz neu…", level="info")
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine fehlgeschlagene Vorwarnung darf
            # den eigentlichen Neustart nie verhindern (gleiche Überlegung wie
            # self_dev_orchestrator._safe_broadcast(), 2026-09-20).
            logger.warning("Neustart-Vorwarnung fehlgeschlagen (Neustart läuft trotzdem): %s", exc)

        def _delayed_exit():
            time.sleep(1.5)
            os._exit(RESTART_EXIT_CODE)  # sofortiger Prozess-Exit, kein Cleanup nötig

        threading.Thread(target=_delayed_exit, daemon=True).start()

    # ------------------------------------------------------------------
    # Turn-Verarbeitung
    # ------------------------------------------------------------------
    def handle_user_text(self, text: str, task_type: str = "chat", on_chunk=None) -> dict:
        """`on_chunk` (Block A1): None (Standard, unverändert) oder ein
        Callable[[str], None] — siehe ModelRouter.ask()/_run_two_stage_turn()
        für die Streaming-Verdrahtung. WICHTIG (anders als vorher): ist
        `on_chunk` gesetzt, broadcastet dieser Aufruf schon WÄHREND der
        Generierung (über den Callback), nicht erst wenn diese Methode
        zurückkehrt — ein Aufrufer, der das Ergebnis danach verwirft (siehe
        `_make_stream_broadcaster` abandon_event), muss das selbst abfangen."""
        context = self.memory.get_context(current_message=text, model_router=self.router)
        system_prompt = (context["combined"] or SYSTEM_PROMPT_DEFAULT) + VOICE_STYLE_INSTRUCTION

        kwargs = {"task_type": task_type}
        if on_chunk is not None:
            kwargs["on_chunk"] = on_chunk
        result = self.router.ask(system_prompt, [{"role": "user", "content": text}], **kwargs)

        self_optimize.log_interaction(text, result["text"], intent=task_type, source=result["source"])
        self.memory.log_message("user", text)
        self.memory.log_message("trinity", result["text"])
        self.memory.maybe_compress_session(model_router=self.router)
        return result

    def _speak_with_interrupt(self, text: str, speak: bool = True) -> bool:
        """`speak=False` (Zieldatei 10.1.4 POST /api/chat, siehe
        process_turn()): Text erscheint weiterhin per broadcast() im
        Chat-Verlauf (HUD/Dashboard sehen dieselbe Konversation), aber
        TRINITY BLEIBT STUMM auf dem Haupt-PC — wer über das Dashboard vom
        Handy aus tippt, will nicht dass der PC-Lautsprecher plötzlich
        anfängt zu reden. Rührt auch den State (idle/listening/speaking)
        nicht an, damit ein Dashboard-Chat den parallel laufenden Voice
        Loop nicht durcheinanderbringt."""
        if not speak:
            return True
        self._set_state("speaking")
        stop_monitor = threading.Event()
        interrupt_event = self.stt.monitor_for_interrupt(stop_monitor)
        completed = self.tts.speak(text, interrupt_event=interrupt_event)
        stop_monitor.set()
        self.broadcast({"type": "tts_done", "interrupted": not completed})
        return completed

    # ------------------------------------------------------------------
    # Two-Stage-Antworten (siehe CLAUDE.md "Antwort-Verhalten")
    # ------------------------------------------------------------------
    def _should_two_stage(self, text: str, intent: str) -> bool:
        if not self.two_stage_enabled:
            return False
        # Deterministische Intents (Phase 3: windows/remember/...) haben keine
        # offene, "denkende" Antwort — zweistufig wäre dort sinnlos.
        if intent in ("windows", "remember"):
            return False
        # Zieldatei Block 1 (KERN): "Erste kurze Antwort in <2s" gilt für JEDE
        # Chat-Nachricht, nicht nur ab einer Wortzahl — real gegen das laufende
        # Ollama gemessen: selbst eine kurze Antwort dauert bei warmem
        # qwen2.5:14b auf der RX 6800 XT ~3s (Time-to-first-Token ~2.4s), eine
        # ungefragt lange Antwort entsprechend mehr. Ohne Two-Stage würde eine
        # kurze Nachricht ("Wie spät ist es?") also genauso lang auf die erste
        # sichtbare Reaktion warten wie eine lange — die alte Wortzahl-Schwelle
        # (>8 Wörter) widersprach damit der eigentlichen Absicht der Regel.
        # `two_stage_word_threshold` bleibt aus Kompatibilität in den Settings,
        # wird hier aber nicht mehr zum Gaten verwendet.
        #
        # Zieldatei Block 9 (real gegen die echte Hardware gefunden, siehe
        # STATUS.md Phase 9): diese Maschine hat nur Platz für EIN 14B-Modell
        # gleichzeitig im VRAM (16GB Karte, ~15GB pro Modell, real gemessen).
        # Stufe 1 läuft immer über das primäre Modell (Qwen, task_type=
        # "quick", siehe _generate_quick_reply). Für reasoning/decision/
        # research/complex braucht Stufe 2 ein ANDERES Modell (DeepSeek/
        # Claude) — Stufe 1 verdrängt es dann aus dem VRAM, bevor Stufe 2
        # es überhaupt anfordert, und erzwingt dort real reproduziert einen
        # Kaltstart, der lokal >40s dauert. Zwei Stufen wären damit LANGSAMER
        # als eine einzelne, korrekt geroutete Antwort — hier deshalb
        # übersprungen. "default"/"quick"-Fragen (der Normalfall) bleiben
        # zweistufig, die brauchen kein anderes Modell für Stufe 2.
        if classify_task_type(text) != "default":
            return False
        return True

    _QUICK_REPLY_SYSTEM_PROMPT = (
        "Antworte in GENAU EINEM sehr kurzen Satz, kein 'Gerne'/'Natürlich'/"
        "'Selbstverständlich'. Das ist nur eine kurze Sofort-Reaktion — eine "
        "ausführlichere Antwort folgt direkt danach, wiederhole dich später nicht."
        + VOICE_STYLE_INSTRUCTION
    )

    def _generate_quick_reply(self, text: str, stream_id: str | None = None) -> str:
        """
        Schneller Ein-Satz-Reflex — bewusst NICHT über handle_user_text()/
        vollen Vault-Kontext, das wäre für einen reinen Sofort-Satz unnötig
        langsam. Kein Absturz bei Fehler (Regel 4) — leerer String löst in
        _run_two_stage_turn() einen sauberen Fallback auf die normale
        Einzelantwort aus (identisch zu "wenn es ausfällt, Stufe 1
        überspringen", Zieldatei Block A2).

        Block A2 — Reflex-Modell (`response.reflex_enabled`): läuft dann
        DIREKT über LocalLLMService mit `response.reflex_model` (Standard
        qwen2.5:0.5b) — bewusst OHNE ModelRouter/Fallback-Kette (Auftrag:
        "kein Routing, kein Fallback nötig — wenn es ausfällt einfach Stufe 1
        überspringen"). Deaktiviert (Standard, siehe __init__): alter Pfad
        über ModelRouter mit task_type="quick" (Zieldatei 9.1) IMMER,
        unabhängig vom Inhalt der Frage — die Stufe-1-Antwort soll immer
        schnell/lokal bleiben (Qwen), auch wenn die eigentliche Frage später
        als "reasoning"/"research"/"complex" eingestuft wird (siehe
        classify_task_type() in orchestrator.py, das läuft nur für die
        Stufe-2-Vollantwort)."""
        on_chunk = self._make_stream_broadcaster(stream_id) if (self.streaming_enabled and stream_id) else None

        if self.reflex_enabled:
            try:
                kwargs = {"task_type": "quick"}
                if on_chunk is not None:
                    kwargs["on_chunk"] = on_chunk
                reply = self.local.ask(
                    self.reflex_model, self._QUICK_REPLY_SYSTEM_PROMPT, [{"role": "user", "content": text}], **kwargs
                )
                return reply.strip()
            except LocalLLMError as exc:
                logger.warning(
                    "Reflex-Modell '%s' fehlgeschlagen, überspringe Stufe 1: %s", self.reflex_model, exc
                )
                return ""
            except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
                logger.warning("Stufe-1-Reflex unerwartet fehlgeschlagen, überspringe Stufe 1: %s", exc)
                return ""

        try:
            kwargs = {"task_type": "quick"}
            if on_chunk is not None:
                kwargs["on_chunk"] = on_chunk
            result = self.router.ask(self._QUICK_REPLY_SYSTEM_PROMPT, [{"role": "user", "content": text}], **kwargs)
            return result["text"].strip()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Stufe-1-Sofortantwort fehlgeschlagen, falle auf Einzelantwort zurück: %s", exc)
            return ""

    def _run_two_stage_turn(self, text: str, task_type: str, speak: bool = True) -> dict:
        stage2: dict = {}
        stage2_done = threading.Event()
        # Block A1: wird gesetzt, wenn Stufe 1 unterbrochen wurde und die im
        # Hintergrund weiterlaufende Stufe-2-Berechnung verworfen wird — ohne
        # das würde ihr Streaming-Callback noch in den NÄCHSTEN Turn hinein
        # broadcasten (siehe _make_stream_broadcaster-Docstring).
        abandon_stage2_stream = threading.Event()
        stage1_stream_id = self._stream_id() if self.streaming_enabled else None
        stage2_stream_id = self._stream_id() if self.streaming_enabled else None

        def _compute_stage2():
            kwargs = {"task_type": task_type}
            if stage2_stream_id:
                kwargs["on_chunk"] = self._make_stream_broadcaster(
                    stage2_stream_id, abandon_event=abandon_stage2_stream
                )
            stage2.update(self.handle_user_text(text, **kwargs))
            stage2_done.set()

        if self.reflex_enabled:
            # Block A2: das Reflex-Modell (response.reflex_model) ist ein
            # eigenes, kleines Modell, komplett getrennt vom Ollama-Modell,
            # das Stufe 2 nutzt — anders als im else-Zweig unten gibt es hier
            # KEINE gemeinsame Ressource, um die beide Stufen konkurrieren
            # könnten. Stufe 2 darf deshalb sofort parallel starten, statt
            # (wie vorher zwingend) auf Stufe 1 zu warten.
            threading.Thread(target=_compute_stage2, daemon=True).start()
            stage1_text = self._generate_quick_reply(text, stream_id=stage1_stream_id)
        else:
            # Reihenfolge ist wichtig, real reproduziert (STATUS.md Phase 1):
            # ohne eigenes Reflex-Modell laufen beide Stufen über denselben
            # ModelRouter -> dasselbe lokale Ollama-Modell, das Requests an
            # sich selbst nicht parallelisiert. Startet der (große) Stufe-2-
            # Call zuerst, gewinnt er das Rennen um Ollama und die eigentlich
            # kurze/schnelle Stufe-1-Antwort hängt dahinter fest — die volle
            # Antwort war dann teils schon fertig, BEVOR Stufe 1 überhaupt zu
            # sprechen anfing (~1 Minute zusätzliche Verzögerung statt der
            # vorgesehenen 2-4s). Deshalb: erst Stufe 1 synchron abschicken,
            # ERST DANACH den Stufe-2-Thread starten.
            stage1_text = self._generate_quick_reply(text, stream_id=stage1_stream_id)
            threading.Thread(target=_compute_stage2, daemon=True).start()

        if not stage1_text:
            # Stufe 1 fehlgeschlagen/übersprungen -> sauberer Fallback auf
            # normale Einzelantwort (Block A2: "wenn es ausfällt einfach
            # Stufe 1 überspringen" — identisches Verhalten, ob der Reflex
            # fehlschlug oder Stufe 1 grundsätzlich deaktiviert ist).
            stage2_done.wait(timeout=45)
            reply = stage2.get("text", "")
            if stage2_stream_id:
                self.broadcast({"type": "stream_chunk", "stream_id": stage2_stream_id, "text": "", "done": True})
            self._broadcast_trinity_message(reply, stream_id=stage2_stream_id)
            completed = self._speak_with_interrupt(reply, speak=speak)
            return {"reply": reply, "source": stage2.get("source", ""), "interrupted": not completed}

        # Text sofort anzeigen, NICHT erst nach der (bei XTTS ggf. sehr
        # langsamen, siehe Phase-1-Notizen) Sprachausgabe warten. Bei
        # aktivem Streaming lief der Text schon während der Generierung
        # Wort-für-Wort per stream_chunk raus — dieser 'message'-Broadcast
        # ist dann die abschließende, autoritative Fassung (Absicherung
        # gegen einzelne verlorene Chunks), keine Dopplung: app.js
        # finalisiert die bestehende Stream-Bubble anhand der stream_id
        # statt eine zweite anzulegen.
        if stage1_stream_id:
            self.broadcast({"type": "stream_chunk", "stream_id": stage1_stream_id, "text": "", "done": True})
        self._broadcast_trinity_message(stage1_text, stream_id=stage1_stream_id)
        completed = self._speak_with_interrupt(stage1_text, speak=speak)
        if not completed:
            # Nutzer redet schon dazwischen -> Stufe 2 NICHT mehr nachschieben,
            # die gesprochene/geloggte Antwort bleibt bewusst auf Stufe 1
            # begrenzt. Der Stufe-2-Hintergrund-Thread läuft (Reflex-Fall)
            # unter Umständen weiter — sein Streaming-Callback wird ab jetzt
            # stillgelegt (siehe abandon_stage2_stream oben).
            abandon_stage2_stream.set()
            return {"reply": stage1_text, "source": "quick", "interrupted": True}

        stage2_done.wait(timeout=45)
        stage2_text = stage2.get("text", "").strip()
        if stage2_stream_id:
            self.broadcast({"type": "stream_chunk", "stream_id": stage2_stream_id, "text": "", "done": True})
        if not stage2_text or stage2_text == stage1_text:
            return {"reply": stage1_text, "source": stage2.get("source", "quick"), "interrupted": False}

        self._broadcast_trinity_message(stage2_text, stream_id=stage2_stream_id)
        final_completed = self._speak_with_interrupt(stage2_text, speak=speak)
        return {
            "reply": f"{stage1_text} {stage2_text}",
            "source": stage2.get("source", ""),
            "interrupted": not final_completed,
        }

    def _handle_orchestrated_intent(self, text: str, intent: str) -> dict:
        """
        Gibt IMMER mindestens {'chat': str, 'speech': str} zurück, plus
        optionale Zusatzfelder einzelner Handler (aktuell nur `handle_builder`
        -> 'action': 'open'|'close', siehe process_turn()). Die meisten
        Handler geben nur einen einzelnen String zurück (chat == speech, die
        Antwort ist ohnehin schon kurz/sprechbar) — `handle_code()`/
        `handle_builder()` liefern bewusst ein dict (siehe deren Docstrings).
        """
        handler = {
            "remember": self.orchestrator.handle_remember,
            "code": self.orchestrator.handle_code,
            "builder": self.orchestrator.handle_builder,
            "self_dev": self.orchestrator.handle_self_dev,
            "vision": self.orchestrator.handle_vision,
            "image_gen": self.orchestrator.handle_image_gen,
            "windows": self.orchestrator.handle_windows,
            "email": self.orchestrator.handle_email,
            "briefing": self.orchestrator.handle_briefing,
            "stage": self.orchestrator.handle_stage,
        }.get(intent)
        if handler is None:
            text_reply = "Das habe ich nicht verstanden."
        else:
            try:
                text_reply = handler(text)
            except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
                logger.error("Orchestrator-Handler für Intent '%s' fehlgeschlagen: %s", intent, exc)
                text_reply = "Dabei ist etwas schiefgegangen."

        if isinstance(text_reply, dict):
            return {
                "chat": text_reply.get("chat", ""),
                "speech": text_reply.get("speech", ""),
                "action": text_reply.get("action"),
                "image": text_reply.get("image"),
                "stage": text_reply.get("stage"),
            }
        return {"chat": text_reply, "speech": text_reply, "action": None, "image": None, "stage": None}

    def process_turn(self, text: str, speak: bool = True) -> dict:
        """
        Gemeinsamer Pfad für Voice Loop + Text-Turn + Dashboard-Chat:
        klassifiziert den Intent (chat/remember/code/builder/windows/email/
        briefing/stage), routet deterministische Intents über den
        Orchestrator, `chat` läuft über ModelRouter (mit Two-Stage bei
        Bedarf). Gibt {'reply','source','interrupted'} zurück.

        `speak=False` (Zieldatei 10.1.4 POST /api/chat — "gleicher
        Orchestrator-Pfad"): identische Intent-Erkennung/Routing/Logging,
        aber Trinity bleibt stumm auf dem Haupt-PC (siehe
        _speak_with_interrupt-Docstring) — wer übers Dashboard/Handy tippt,
        will nicht dass der PC plötzlich laut antwortet. Text erscheint
        trotzdem im selben Broadcast-Strom (HUD zeigt Dashboard-Turns mit).

        Broadcastet Nutzer-Text sofort + Trinitys Antwort(en) als `type:
        'message'`, JEWEILS BEVOR gesprochen wird (nicht erst danach — bei
        XTTS inkl. Kaltstart-Modell-Laden real bis zu ~30s, das HUD soll den
        Text nicht so lange verzögert zeigen). Läuft egal ob der Turn per
        Mikrofon, Textzeile (WS `type:'text'`) oder Dashboard ausgelöst
        wurde, damit das HUD alle drei gleich anzeigen kann. Two-Stage-
        Antworten broadcasten ihre eigenen Nachrichten selbst (siehe
        `_run_two_stage_turn`), pro Sprech-Häppchen eine.
        """
        self.broadcast({"type": "message", "role": "user", "text": text})
        intent = classify_intent(text)

        if intent == "chat":
            # Zieldatei Block 2 (KERN): automatische Fakt-Extraktion, getrennt
            # vom expliziten "remember"-Intent. Läuft in einem Hintergrund-
            # Thread — ein zusätzlicher LLM-Call hier darf die eigentliche
            # Antwort nicht verzögern (siehe memory_service.maybe_extract_fact
            # Docstring). Fire-and-forget, kein Ergebnis wird hier gebraucht.
            threading.Thread(
                target=self.memory.maybe_extract_fact,
                args=(text,),
                kwargs={"model_router": self.router},
                daemon=True,
            ).start()

        if intent != "chat":
            outcome = self._handle_orchestrated_intent(text, intent)
            chat_reply, speech_reply = outcome["chat"], outcome["speech"]
            self_optimize.log_interaction(text, chat_reply, intent=intent, source="orchestrator")
            self.memory.log_message("user", text)
            self.memory.log_message("trinity", chat_reply)
            self.broadcast({"type": "message", "role": "trinity", "text": chat_reply})
            if intent == "builder":
                # Zieldatei Block 8 (KERN) "öffne/schließe Builder" — der
                # Orchestrator kennt Electron nicht, dieser Broadcast schaltet
                # den zweiten Modus im Haupt-HUD tatsächlich um (app.js).
                event = "close_builder" if outcome.get("action") == "close" else "open_builder"
                self.broadcast({"type": event})
            if intent == "self_dev":
                # Kein automatischer 03:30-Job mehr (Nutzer-Anweisung
                # 2026-09-08) — dies ist jetzt der einzige Weg (neben dem
                # rohen WS `type:'trigger_self_dev'`), einen Selbstent-
                # wicklungs-Zyklus auszulösen. Nicht-blockierend, identisch
                # zum WS-Pfad, siehe trigger_self_dev_cycle().
                threading.Thread(target=self.trigger_self_dev_cycle, daemon=True).start()
            if intent == "image_gen" and outcome.get("image") is not None:
                # Langzeit-Ziel "Bild-Generierung" — eigener Broadcast-Typ
                # statt das Bild in den Text zu quetschen (app.js rendert
                # ausschließlich textContent, siehe Sicherheits-Tests für
                # index.html/shell.html/display.html). Zusätzlich als
                # `stage`-Inhalt (Bildschirm 2, siehe Ambient Display) —
                # zeigt sich dort nur, wenn die Display tatsächlich läuft
                # und im stage-Modus ist, sonst folgenlos.
                image = outcome["image"]
                self.broadcast({
                    "type": "image", "role": "trinity",
                    "data_url": image.data_url, "prompt": image.prompt,
                })
                self.broadcast({
                    "type": "stage", "action": "show", "kind": "image",
                    "src": image.path, "title": image.prompt,
                })
            if intent == "stage" and outcome.get("stage") is not None:
                # Langzeit-Ziel Ambient Display, Modus "stage" (siehe
                # orchestrator.py handle_stage()) — URL/Vault-Notiz statt
                # eines generierten Bildes (das läuft über den image_gen-Fall
                # oben). Folgenlos, falls keine Display läuft (kein
                # verbundener Client hört auf `type:'stage'`).
                self.broadcast({"type": "stage", **outcome["stage"]})
            completed = self._speak_with_interrupt(speech_reply, speak=speak)
            result = {"reply": chat_reply, "source": "orchestrator", "interrupted": not completed}
        elif self._should_two_stage(text, intent):
            result = self._run_two_stage_turn(text, classify_task_type(text), speak=speak)
        else:
            # Block A1: auch der einstufige Pfad (reasoning/decision/research/
            # complex, siehe _should_two_stage()) streamt, wenn aktiviert —
            # dieselbe stream_id-Logik wie in _run_two_stage_turn(), hier
            # ohne Abbruch-Sonderfall nötig (rein synchron, kein Hintergrund-
            # Thread der weiterlaufen könnte).
            stream_id = self._stream_id() if self.streaming_enabled else None
            kwargs = {"task_type": classify_task_type(text)}
            if stream_id:
                kwargs["on_chunk"] = self._make_stream_broadcaster(stream_id)
            stage_result = self.handle_user_text(text, **kwargs)
            if stream_id:
                self.broadcast({"type": "stream_chunk", "stream_id": stream_id, "text": "", "done": True})
            self._broadcast_trinity_message(stage_result["text"], stream_id=stream_id)
            completed = self._speak_with_interrupt(stage_result["text"], speak=speak)
            result = {"reply": stage_result["text"], "source": stage_result["source"], "interrupted": not completed}

        self.last_source = result.get("source")
        return result

    def run_conversation_cycle(self, text_source=None) -> dict:
        """
        Ein einzelner Voice-Loop-Zyklus. `text_source` (optional): Callable
        ohne Argumente, das einen Text zurückgibt — ersetzt die echte
        Mikrofonaufnahme (für Tests ohne Mikrofon/Audio-Hardware, siehe
        Test-Suite). Ohne `text_source` läuft der echte Pfad über STTService.
        """
        self._set_state("listening")

        if text_source is not None:
            user_text = text_source()
            self._set_state("thinking")
        else:
            audio = self.stt.record_until_silence()
            if audio.size == 0:
                return {"skipped": True, "reason": "no_speech"}
            self._set_state("thinking")
            user_text = self.stt.transcribe(audio)

        if not user_text or not user_text.strip():
            self._set_state("idle")
            return {"skipped": True, "reason": "empty_transcript"}

        result = self.process_turn(user_text)
        self._set_state("idle")
        return {
            "skipped": False,
            "user_text": user_text,
            "reply": result["reply"],
            "source": result["source"],
            "interrupted": result["interrupted"],
        }

    def _maybe_speak_proactive_message(self) -> None:
        """Wird NUR zwischen zwei Voice-Loop-Zyklen aufgerufen (nie während
        ein Turn läuft, siehe ProactiveAgent-Docstring).

        Real beobachtet (2026-09-20): `notify()` broadcastet `type: notify`,
        das nur `trinity-shell.js` rendert — das normale Haupt-HUD (`app.js`,
        das Fenster das die meisten Nutzer tatsächlich offen haben) ignoriert
        diesen Typ komplett. Trinity sprach proaktive Nachrichten dadurch,
        ohne dass je ein sichtbarer Text im Chat-Transkript auftauchte. Fix:
        zusätzlicher `message`-Broadcast (gleiches Muster wie
        self_dev_orchestrator._request_approval()), damit die Nachricht auch
        dort erscheint, wo `app.js` tatsächlich hinschaut."""
        message = self.proactive_agent.maybe_get_message()
        if message:
            logger.info("Proaktive Nachricht: %s", message)
            level = "warning" if "Budget" in message or "budget" in message else "info"
            self.broadcast({"type": "message", "role": "trinity", "text": message})
            self.notify(message, level=level)
            self._speak_with_interrupt(message)
            self._set_state("idle")

    # ------------------------------------------------------------------
    def start_conversation_loop_thread(self) -> None:
        if not self.voice_loop_enabled:
            logger.info("voice_loop.enabled=false — kein Dauer-Gesprächsmodus, nur Win+J-Einstieg")
            return
        if self._loop_thread is not None:
            return

        def _loop():
            self._loop_running = True
            logger.info("Voice Loop gestartet — Endlosschleife listening -> thinking -> speaking -> ...")
            while True:
                try:
                    if self._game_mode_active.is_set():
                        # Phase 7.3: Game Modus pausiert den Dauer-Loop (kein
                        # STT/LLM/TTS-Overhead während gespielt wird) — nur
                        # Wake-Word (siehe _enter_game_mode) und Win+J bleiben
                        # als Einstieg aktiv, siehe _on_manual_wake().
                        time.sleep(1)
                        continue
                    self.run_conversation_cycle()
                    self._maybe_speak_proactive_message()
                except Exception as exc:  # noqa: BLE001 — Regel 4/kritische Regel: nie einfrieren
                    logger.error("Voice-Loop-Zyklus fehlgeschlagen, mache trotzdem weiter: %s", exc)
                    self._set_state("idle")
                    time.sleep(1)

        self._loop_thread = threading.Thread(target=_loop, daemon=True)
        self._loop_thread.start()
        self.wake_word.start(conversation_loop_active=True)

    def _on_manual_wake(self) -> None:
        # Game Modus pausiert den Dauer-Loop (_game_mode_active) ohne
        # _loop_running zurückzusetzen — ein Wake muss dann trotzdem einen
        # echten Zyklus auslösen, nicht nur ein stilles wake_ack senden.
        if self._loop_running and not self._game_mode_active.is_set():
            logger.info("Win+J: Dauer-Loop läuft bereits, keine zweite Aufnahme gestartet")
            self.broadcast({"type": "wake_ack"})
            return
        logger.info("Win+J/Wake-Word: starte einmaligen Zyklus (Voice Loop deaktiviert oder Game Modus pausiert)")
        threading.Thread(target=self.run_conversation_cycle, daemon=True).start()

    # ------------------------------------------------------------------
    # Game Modus (Zieldatei 7.3)
    # ------------------------------------------------------------------
    def _enter_game_mode(self, process_name: str) -> None:
        """Wird aus _game_mode_loop() in einem Executor-Thread aufgerufen,
        sobald GameModeService.check() erstmals ein bekanntes Spiel im
        Vordergrund meldet. Bekannter, dokumentierter Grenzfall: läuft der
        Voice Loop GERADE in record_until_silence() (wartet auf Mikro-Input),
        startet der Wake-Word-Mikro-Stream trotzdem sofort — für maximal
        stt.no_speech_timeout_seconds (Standard 30s) können dann kurz zwei
        InputStreams parallel laufen, bevor der pausierte Loop beim nächsten
        Schleifendurchlauf von selbst aufhört. Kein Crash-Risiko (sounddevice
        erlaubt mehrere Streams vom selben Prozess), nur unnötige Last für
        dieses kurze Fenster — als bewusster Kompromiss hier dokumentiert
        statt eines komplexeren Handshakes für einen so seltenen Fall."""
        logger.info(
            "Game Modus erkannt (%s) — entlade Ollama, pausiere Voice Loop, "
            "nur Wake-Word + kritische Telegram-Alerts bleiben aktiv", process_name,
        )
        self._game_mode_active.set()
        unloaded = self.local.unload_all()
        if unloaded:
            logger.info("Ollama-Modelle für Game Modus entladen: %s", unloaded)
        if self.voice_loop_enabled:
            # Ohne Dauer-Loop läuft der Wake-Word-Listener bereits seit dem
            # Backend-Start (siehe main_async) — nicht doppelt starten.
            self.wake_word.start(conversation_loop_active=False)
        self.notify("Game Modus aktiv.", level="info")
        self._speak_with_interrupt("Game Modus aktiv.")

    def _exit_game_mode(self) -> None:
        """Wird aufgerufen sobald GameModeService.check() wieder None meldet
        (Spiel geschlossen/nicht mehr im Vordergrund)."""
        logger.info("Spiel beendet — verlasse Game Modus, lade Modelle neu")
        self._game_mode_active.clear()
        if self.voice_loop_enabled:
            # Wake-Word war nur die Game-Modus-Übergangslösung — der Dauer-
            # Loop übernimmt jetzt wieder komplett, kein doppelter Mikro-Stream.
            self.wake_word.stop()
        primary_model = cfg_get(self.settings, "local_llm.primary_model", "qwen2.5:14b")
        threading.Thread(target=self.local.warm_up, args=(primary_model,), daemon=True).start()
        self.notify("Ich bin wieder da.", level="info")
        self._speak_with_interrupt("Ich bin wieder da.")

    # ------------------------------------------------------------------
    async def handle_ws_message(self, ws, raw: str) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return
        msg_type = data.get("type")
        if msg_type == "wake":
            self._on_manual_wake()
        elif msg_type == "text":
            # Text-Eingabe direkt vom Electron-UI (z.B. Debug/Tastatur-Fallback)
            text = data.get("text", "")
            if text.strip():
                threading.Thread(
                    target=lambda: self._handle_text_turn(text), daemon=True
                ).start()
        elif msg_type == "builder_mode":
            # TrinityOS Builder — Haupt-HUD meldet sich beim Öffnen/Schließen
            # des zweiten Modus an -> schneller 5s-Broadcast-Zyklus statt
            # 60s, siehe _graph_state_loop (Zieldatei 8.3.12). Weckt die Loop
            # sofort für einen frischen Snapshot statt bis zu 60s zu warten.
            self.graph_state_active = bool(data.get("active"))
            self._wake_graph_loop()
        elif msg_type == "toggle_node":
            # Zieldatei 8.2.9/8.3.11 — Klick auf den Toggle im Detail-Panel.
            # Nicht-blockierend (spricht die Bestätigung), siehe
            # _handle_toggle_node().
            node_id = data.get("node_id", "")
            if node_id:
                threading.Thread(target=self._handle_toggle_node, args=(node_id,), daemon=True).start()
        elif msg_type == "save_node_position":
            # Zieldatei 8.2.8/8.2.10 — Drag&Drop-Positionen persistent
            # speichern. Rein lokales Dateischreiben, blockiert den WS-
            # Handler nur kurz — kein eigener Thread nötig, aber Fehler
            # dürfen den Server nie mitreißen (Regel 4).
            positions = data.get("positions")
            if isinstance(positions, dict) and positions:
                try:
                    self.builder_service.save_graph(positions)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Node-Positionen konnten nicht gespeichert werden: %s", exc)
        elif msg_type == "trigger_self_dev":
            # Manueller Auslöser für Block 5 (Nutzer-Anweisung 2026-09-07,
            # "Selbstentwicklung scharf schalten"). Seit 2026-09-08 (Nutzer-
            # Anweisung) der EINZIGE automatisierte Weg neben dem gleich-
            # wertigen `self_dev`-Chat-/Sprach-Intent — es gibt keinen
            # nächtlichen 03:30-Job mehr. Nicht-blockierend, siehe
            # trigger_self_dev_cycle().
            threading.Thread(target=self.trigger_self_dev_cycle, daemon=True).start()

    def _handle_text_turn(self, text: str) -> None:
        self._set_state("thinking")
        self.process_turn(text)
        self._set_state("idle" if not self._loop_running else "listening")

    def _handle_toggle_node(self, node_id: str) -> None:
        """Zieldatei 8.3.11 "sendet Bestätigung per WebSocket" — hier zusätzlich
        auch gesprochen (Trinity soll den Toggle hörbar bestätigen, nicht nur
        still im Chat anzeigen), analog zu einem normalen Text-Turn."""
        result = self.builder_service.toggle_node(node_id)
        message = result.get("message", "Das hat nicht funktioniert.")
        self.broadcast({"type": "message", "role": "trinity", "text": message})
        if result.get("ok"):
            # Graph-Refresh VOR dem Sprechen auslösen — _speak_with_interrupt()
            # blockiert für die Dauer der Sprachausgabe, das Detail-Panel soll
            # den neuen Status aber sofort zeigen, nicht erst danach.
            self._wake_graph_loop()
            self._speak_with_interrupt(message)
        self._set_state("idle" if not self._loop_running else "listening")

    def trigger_self_dev_cycle(self) -> None:
        """Zieldatei Block 5 — der EINZIGE Weg, einen Selbstentwicklungs-
        Zyklus auszulösen (Nutzer-Anweisung 2026-09-08: kein automatischer
        03:30-Job mehr, ausschließlich auf Befehl). Gemeinsame Implementierung
        für den `self_dev`-Chat-/Sprach-Intent UND den rohen WS-Auslöser
        (`type: 'trigger_self_dev'`) — beide verhalten sich exakt gleich.

        Macht zwei Dinge, die früher der nächtliche Job erledigt hat:
        1. `run_nightly_analysis()` — die einfache Ein-Satz-Zusammenfassung
           für die ProactiveAgent-Sprachausgabe (läuft unabhängig von
           self_dev.enabled, kein sicherheitsrelevanter Vorschlag).
        2. Bei self_dev.enabled=true zusätzlich `generate_structured_
           suggestion()` + `advance_to_proof()` — die vollständige Block-5-
           Pipeline bis zur Telegram-Genehmigungsanfrage.
        Nie ein Absturz (Regel 4/5)."""
        try:
            self_optimize.run_nightly_analysis(model_router=self.router)
        except Exception as exc:  # noqa: BLE001
            logger.error("Self-Optimize-Analyse konnte nicht erzeugt werden: %s", exc)

        if not self.self_dev.enabled:
            logger.info("trigger_self_dev_cycle: self_dev.enabled ist false — keine strukturierte Pipeline")
            return
        try:
            suggestion = self_optimize.generate_structured_suggestion(model_router=self.router)
            if suggestion is not None:
                self.self_dev.advance_to_proof(suggestion["id"])
            else:
                logger.info("trigger_self_dev_cycle: kein Vorschlag erzeugt (keine Interaktionen oder LLM ohne konkrete Idee)")
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
            logger.error("Selbstentwicklungs-Vorschlag konnte nicht erzeugt werden: %s", exc)

    def send_weekly_cost_report(self) -> None:
        """Zieldatei 9.4.14 — freitags 18:00 über APScheduler ausgelöst
        (siehe _start_cost_report_scheduler() unten), unabhängig von
        self_dev/Selbstentwicklung: reiner, lesender Bericht über
        logs/tokens.json, kein Code-Change/Deploy wie beim (entfernten)
        03:30-Job. Kein Absturz falls Telegram nicht konfiguriert ist —
        TelegramService.send_message_sync() ist selbst schon ein sicherer
        No-Op ohne Token (Regel 4/9/10)."""
        try:
            report = token_log.weekly_report()
        except Exception as exc:  # noqa: BLE001
            logger.error("Wochenbericht konnte nicht berechnet werden: %s", exc)
            return
        logger.info("Wöchentlicher Kosten-Report: %s", report["message"])
        try:
            self.telegram.send_message_sync(report["message"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Wochenbericht konnte nicht per Telegram gesendet werden: %s", exc)


async def _run_dashboard_uvicorn(server, port: int) -> None:
    """Läuft als eigener asyncio.Task neben WebSocket-Server/Voice Loop.

    KRITISCH — echter Absturz-Bug, live in Phase 10 gefunden: uvicorn.
    Server.serve() ruft bei einem Bind-Fehler (Port belegt) intern
    sys.exit() auf. SystemExit ist eine BaseException, keine Exception —
    asyncio lässt sie bei einem Task NICHT wie eine normale "Task
    exception" verschwinden, sondern reißt beim nächsten Loop-Tick den
    KOMPLETTEN Event-Loop ab (run_forever() -> _run_once() -> Handle.
    _run() propagiert BaseException ungefangen nach oben). Ohne dieses
    try/except hier stirbt bei einem simplen Portkonflikt nicht nur das
    Dashboard, sondern der GESAMTE Trinity-Prozess — Voice Loop, WebSocket-
    Server (8765), Telegram-Polling, alles. Verstoß gegen Regel 4/10.
    Ein `except Exception` in _start_dashboard_server() reicht dafür NICHT:
    serve() läuft hier als separater Task, der Fehler passiert erst
    NACHDEM _start_dashboard_server() schon zurückgekehrt ist — muss also
    direkt an dieser Stelle abgefangen werden.
    Live reproduziert auf diesem Rechner: Port 8080 ist dauerhaft von
    einem fremden httpd.exe-Windows-Dienst belegt (siehe STATUS.md Phase
    10) — nicht Trinity-bezogen, aber genau der reale Fall, den Regel 4
    ("kein Absturz durch API-/Umgebungs-Ausfall") abdecken soll."""
    try:
        await server.serve()
    except SystemExit as exc:
        logger.warning(
            "Dashboard-Server (uvicorn) konnte Port %s nicht binden (sys.exit=%s) — "
            "Port vermutlich belegt. Restlicher Trinity-Prozess läuft unverändert weiter.",
            port, exc.code,
        )
    except Exception as exc:  # noqa: BLE001 — Regel 4/10
        logger.warning("Dashboard-Server (uvicorn) unerwartet beendet: %s", exc)


async def _start_dashboard_server(core: TrinityCore, settings: dict):
    """Zieldatei 10.1.5 "startet automatisch mit dem Backend" — als weiterer
    asyncio.Task auf demselben Event-Loop statt als zweiter OS-Thread (siehe
    backend/dashboard/server.py Moduldoc für die Begründung). Gibt die
    Zeroconf-Instanz zurück (oder None), damit main_async() sie beim
    Beenden sauber wieder freigeben kann. Regel 9: `dashboard.enabled`
    schaltet das komplette Feature ab, kein Absturz falls FastAPI/uvicorn/
    zeroconf aus irgendeinem Grund nicht importierbar wären (Regel 10).

    Wartet nach dem Start kurz auf `uvicorn_server.started`, BEVOR "läuft"
    geloggt und mDNS registriert wird — sonst bewirbt mDNS einen Port, der
    in Wahrheit nie gebunden werden konnte (siehe _run_dashboard_uvicorn())."""
    if not cfg_get(settings, "dashboard.enabled", True):
        logger.info("dashboard.enabled=false — kein Dashboard-Server")
        return None
    try:
        import uvicorn

        from backend.dashboard import mdns
        from backend.dashboard.server import create_app

        port = cfg_get(settings, "dashboard.port", 8080)
        app = create_app(core, port)
        config = uvicorn.Config(app, host="0.0.0.0", port=port, log_level="warning")
        uvicorn_server = uvicorn.Server(config)
        asyncio.create_task(_run_dashboard_uvicorn(uvicorn_server, port))

        for _ in range(30):  # bis zu ~3s auf erfolgreichen Bind warten
            if uvicorn_server.started:
                break
            await asyncio.sleep(0.1)

        if not uvicorn_server.started:
            logger.warning(
                "Dashboard-Server: Start nach 3s nicht bestätigt (Port %s evtl. belegt) — "
                "kein mDNS registriert, siehe vorherige Warnung.", port,
            )
            return None

        logger.info("Dashboard-Server läuft auf http://localhost:%s (und im LAN)", port)

        zc = None
        if cfg_get(settings, "dashboard.mdns_enabled", True):
            loop = asyncio.get_running_loop()
            zc = await loop.run_in_executor(None, mdns.register, port)
        return zc
    except Exception as exc:  # noqa: BLE001 — Regel 4/10: Voice Loop/WS-Server laufen auch ohne Dashboard weiter
        logger.error("Dashboard-Server konnte nicht gestartet werden: %s", exc)
        return None


def _start_cost_report_scheduler(core: TrinityCore) -> None:
    """Zieldatei 9.4.14 — jeden Freitag 18:00 Uhr TrinityCore.
    send_weekly_cost_report() auslösen. Bewusst NICHT dieselbe Kategorie wie
    der (auf Nutzer-Anweisung 2026-09-08 entfernte) nächtliche
    Selbstentwicklungs-Job: dieser Job verändert nie Code, deployt nichts,
    liest nur logs/tokens.json und verschickt eine Telegram-Nachricht — ein
    fundamental anderes Risikoprofil als der alte 03:30-Job. AsyncIOScheduler
    statt BackgroundScheduler, weil der Rest des Prozesses (WebSocket, Voice
    Loop) bereits auf demselben asyncio-Event-Loop läuft."""
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.cron import CronTrigger

    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        core.send_weekly_cost_report,
        CronTrigger(day_of_week="fri", hour=18, minute=0),
        id="weekly_cost_report",
    )
    scheduler.start()
    logger.info("Wöchentlicher Kosten-Report geplant: freitags 18:00 Uhr")


async def _service_status_loop(core: TrinityCore) -> None:
    """Periodischer Status-Broadcast für die TrinityOS Display (Backend/
    Ollama/Whisper-Ampel oben rechts, siehe CLAUDE.md "Ambient Display").
    Rein additiv — rührt den bestehenden Broadcast-Vertrag (state/message/
    notify/tts_done) nicht an. Kein Absturz bei Fehlern (Regel 4): ein
    fehlgeschlagener Zyklus überspringt nur diesen Durchlauf."""
    loop = asyncio.get_running_loop()
    while True:
        try:
            # is_reachable() macht einen blockierenden HTTP-Request -> im
            # Executor, damit der Event-Loop (Voice Loop/WS) nicht stockt.
            ollama_up = await loop.run_in_executor(None, core.local.is_reachable)
            core.broadcast({
                "type": "service_status",
                "backend": "up",
                "ollama": "up" if ollama_up else "down",
                "whisper": "loaded" if core.stt.is_model_loaded() else "idle",
            })
        except Exception as exc:  # noqa: BLE001
            logger.debug("Service-Status-Broadcast übersprungen: %s", exc)
        await asyncio.sleep(25)


async def _graph_state_loop(core: TrinityCore) -> None:
    """Periodischer graph_state-Broadcast für den TrinityOS-Builder-Modus im
    Haupt-HUD-Fenster (Zieldatei Block 8.3.12: "alle 5s wenn Builder offen").
    5s-Zyklus solange der Builder-Modus offen ist (meldet sich per WS
    `type:'builder_mode'`), sonst 60s — ein Snapshot kostet u.a. einen
    Ollama-Request, soll bei geschlossenem Builder nicht unnötig oft laufen.
    Nutzt BuilderService.get_graph() statt GraphStateService.snapshot()
    direkt, damit gespeicherte Node-Positionen + enabled/toggleable-Flags
    (siehe builder_service.py) im selben Broadcast mitkommen. Rein additiv,
    Regel 4: ein fehlgeschlagener Snapshot überspringt nur diesen Durchlauf."""
    loop = asyncio.get_running_loop()
    while True:
        try:
            snapshot = await loop.run_in_executor(None, core.builder_service.get_graph)
            core.broadcast(snapshot)
        except Exception as exc:  # noqa: BLE001
            logger.debug("graph_state-Broadcast übersprungen: %s", exc)
        try:
            await asyncio.wait_for(core._graph_wake.wait(), timeout=5 if core.graph_state_active else 60)
        except asyncio.TimeoutError:
            pass
        core._graph_wake.clear()


async def _game_mode_loop(core: TrinityCore) -> None:
    """Phase 7.3.9 — alle game_mode.check_interval_seconds (Standard 30s)
    prüfen, ob ein bekanntes Spiel im Vordergrund läuft (siehe
    GameModeService.check()), und bei einem Wechsel _enter_game_mode()/
    _exit_game_mode() auslösen. `enabled` wird JEDE Iteration frisch geprüft
    (nicht nur einmal vor der Schleife) — Phase 8 kann den Schalter über den
    Builder live umschalten (siehe builder_service.py _apply_live()), das
    muss ohne Neustart wirken. Rein additiv, Regel 4: ein fehlgeschlagener
    Check überspringt nur diesen Durchlauf."""
    loop = asyncio.get_running_loop()
    while True:
        if not core.game_mode.enabled:
            await asyncio.sleep(5)  # kurz warten, dann erneut prüfen (live togglebar)
            continue
        try:
            process_name = await loop.run_in_executor(None, core.game_mode.check)
            if process_name and not core._game_mode_active.is_set():
                await loop.run_in_executor(None, core._enter_game_mode, process_name)
            elif not process_name and core._game_mode_active.is_set():
                await loop.run_in_executor(None, core._exit_game_mode)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Game-Modus-Check übersprungen: %s", exc)
        await asyncio.sleep(core.game_mode.check_interval_seconds)


async def _self_dev_expiry_loop(core: TrinityCore) -> None:
    """Zieldatei Block 5, Regel ⑤ auf den Genehmigungsflow angewendet:
    eine nie beantwortete Telegram-Anfrage darf nie ewig hängen bleiben.
    Läuft nur, wenn self_dev.enabled — sonst gibt es ohnehin nie
    'awaiting_approval'-Einträge zu prüfen."""
    if not core.self_dev.enabled:
        return
    loop = asyncio.get_running_loop()
    while True:
        try:
            await loop.run_in_executor(None, core.self_dev.expire_stale_approvals)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Genehmigungs-Timeout-Sweep übersprungen: %s", exc)
        await asyncio.sleep(600)  # alle 10 Minuten reicht — Timeout ist ohnehin in Stunden bemessen


async def _ws_handler(core: TrinityCore, websocket) -> None:
    await core.register(websocket)
    try:
        async for message in websocket:
            await core.handle_ws_message(websocket, message)
    finally:
        await core.unregister(websocket)


async def main_async() -> None:
    setup_logging()
    settings = load_settings()
    core = TrinityCore(settings)

    import websockets

    host = cfg_get(settings, "websocket.host", "localhost")
    port = cfg_get(settings, "websocket.port", 8765)

    loop = asyncio.get_running_loop()
    core.bind_event_loop(loop)

    async def handler(websocket):
        await _ws_handler(core, websocket)

    server = await websockets.serve(handler, host, port)
    logger.info("WebSocket-Server läuft auf ws://%s:%s", host, port)

    core.start_conversation_loop_thread()
    if not core.voice_loop_enabled:
        core.wake_word.start(conversation_loop_active=False)

    asyncio.create_task(_service_status_loop(core))
    asyncio.create_task(_graph_state_loop(core))
    asyncio.create_task(_game_mode_loop(core))
    asyncio.create_task(_self_dev_expiry_loop(core))

    # Telegram-Polling startet immer beim Backend-Start, unabhängig von
    # self_dev.enabled (Nutzer-Anweisung 2026-09-07): start_polling() ist
    # selbst ein No-Op ohne konfigurierten bot_token (siehe telegram_
    # service.py), also kein Risiko wenn Telegram noch nicht eingerichtet
    # ist. Aktuell einziger Konsument ist der Block-5-Genehmigungsflow
    # (handle_telegram_update ignoriert alles außer 'sd:approve/reject:*'-
    # Callbacks still) — mit self_dev.enabled=false laufen echte
    # Nachrichten also einfach leer durch, ohne Seiteneffekt.
    core.telegram.start_polling(core.self_dev.handle_telegram_update)

    # Kein Nightly-Selbstentwicklungs-Job mehr (Nutzer-Anweisung 2026-09-08):
    # Selbstentwicklung/Self-Optimize läuft weiterhin ausschließlich auf
    # Befehl, siehe TrinityCore.trigger_self_dev_cycle(). Der EINZIGE
    # wiederkehrende Scheduler-Job ist jetzt der rein lesende
    # Wochen-Kosten-Report (Zieldatei 9.4) — siehe _start_cost_report_
    # scheduler()-Docstring für die Abgrenzung.
    _start_cost_report_scheduler(core)

    dashboard_zeroconf = await _start_dashboard_server(core, settings)

    try:
        await server.wait_closed()
    finally:
        core.telegram.stop_polling()
        if dashboard_zeroconf is not None:
            from backend.dashboard import mdns
            mdns.unregister(dashboard_zeroconf)


def main() -> None:
    try:
        asyncio.run(main_async())
    except KeyboardInterrupt:
        logging.getLogger("trinity.main").info("Backend beendet (Strg+C)")


if __name__ == "__main__":
    main()
