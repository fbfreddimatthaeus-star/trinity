"""
Trinity Backend — WebSocket-Server (localhost:8765) + TrinityCore.

Startet den dauerhaften Gesprächsmodus (Voice Loop, siehe CLAUDE.md):
    listening -> (Stille erkannt) -> thinking -> speaking -> tts_done -> listening -> ...
Jeder State-Übergang wird geloggt und per WebSocket an Electron gebroadcastet.
"""
from __future__ import annotations

import asyncio
import hmac
import http
import importlib.util
import json
import logging
import os
import queue
import re
import secrets
import threading
import time
import urllib.parse
import uuid
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend.agents.fugu_coordinator import FuguCoordinator, parse_deep_result_query
from backend.services.prompt_guard import (  # noqa: F401 — Tests importieren hier
    PROMPT_REFUSAL, PROMPT_REFUSAL_EN, asks_for_system_prompt, echoes_identity,
)
from backend.agents.goal_agent import GoalAgent
from backend.agents.learn_agent import LearnAgent
from backend.agents.orchestrator import CODE_SYSTEM_PROMPT, WINDOWS_NO_TARGET, claims_pc_action
from backend.agents.orchestrator import EXTENSION_WISH_MIN_WORDS, parse_extension_wish
from backend.agents.orchestrator import (
    Orchestrator, claims_self_dev_action, classify_intent, classify_task_type, is_english_command, keyword_hit,
)
from backend.agents.self_dev_orchestrator import SelfDevOrchestrator
from backend.agents.web_research_agent import WebResearchAgent
from backend.services import config as config_module
from backend.services import diagnostics_service, error_codes, followup_math, language, self_optimize, token_log
from backend.services.budget_guard import BudgetGuard
from backend.services import confirm_gate
from backend.services.confirm_gate import ConfirmGate
from backend.services.challenge_service import ChallengeService
from backend.services.challenge_service import describe as describe_challenge_run
from backend.services.challenge_service import evidence_challenges
from backend.services.builder_service import BuilderService
from backend.services.cloud_llm_service import PROVIDERS as CLOUD_PROVIDERS
from backend.services.cloud_llm_service import CloudLLMService
from backend.services.code_gen_service import CodeGenService
from backend.services.codebase_learner import CodebaseLearner
from backend.services.codebase_rag import CodebaseRAG
from backend.services import junior
from backend.services import profile as user_profile
from backend.services import (dev_mode, discover, front_door, keystore, layout_profile, ollama_repair, piper_voices, setup_profile,
                              tour, user_messages)
from backend.services import attachments as file_attachments
from backend.services import audio_mute, card_pay, crypto_pay, day_cycle, provider_tests, sleep_review, wallet_panel
from backend.services import notice_store
from backend.services import personal_areas
from backend.services import workflows
from backend.services import health as health_view
from backend.services import ops_center
from backend.services import capture as capture_notes
from backend.services import unified_search
from backend.services import provenance
from backend.services import agent_runner
from backend.services import backup as backup_service
from backend.services import memory_explorer
from backend.services import contacts_service
from backend.services import payments as payments_service
from backend.services.colibri_service import ColibriService
from backend.services.config import DEFAULT_PRIMARY_MODEL
from backend.services.data_gate import local_query_shortener
from backend.services.config import get as cfg_get
from backend.services.config import load_settings, migrate_secrets, settings_file_is_invalid, update_settings
from backend.services.control_service import ControlService
from backend.services.decisions import PLAN_EXTRA_LISTS, DecisionEngine, RoutingDecision
from backend.services import dock_client
from backend.services import extensions as extensions_module
from backend.services.extensions import ExtensionManager
from backend.services.fugu_router import FuguRouter
from backend.services.game_mode_service import GameModeService
from backend.services.git_workspace_service import GitWorkspaceService
from backend.services.graph_state_service import GraphStateService
from backend.services.image_gen_service import ImageGenService
from backend.services.llm_service import LLMService
from backend.services.local_llm_service import LocalLLMError, LocalLLMService, model_installed
from backend.services.logger import setup_logging
from backend.services.memory_service import MemoryService, asks_about_the_user
from backend.services.model_router import ModelRouter, interactive_turn
from backend.services.presence_service import PresenceService, halt_command
from backend.services.decision_record import DecisionRecords
from backend.services.knowledge_center import KnowledgeCenter
from backend.services.knowledge_graph import KnowledgeGraph
from backend.services.personal_learning import PersonalLearning
from backend.services.personal_timeline import PersonalTimeline
from backend.services.proactive_agent import ProactiveAgent
from backend.services.projection_service import ProjectionService
from backend.services.projection_service import problem_text as projection_problem
from backend.services.project_map_service import get_project_map
from backend.services.self_test_service import SelfTestService
from backend.services.sketch_service import SketchService
from backend.services.specialists import (
    FAST_JEV_THRESHOLD,
    FAST_TASK_TYPES,
    CodeSpecialistRouter,
    SpecialistRouter,
    data_gate_active,
    fast_local_reason,
)
from backend.services.stt_service import STTService, list_audio_devices, list_input_devices, probe_input_device
from backend.services.task_manager import (CANCELLED, COMPLETED, FAILED, TaskCancelled, TaskManager, UsageExecutor,
                                           failure_text)
from backend.services.telegram_service import TelegramService
from backend.services.link_client import LinkClient
from backend.services.link_manager import LinkManager
from backend.services.trinity_connect import TrinityConnectService
from backend.services import tts_service
from backend.services.tts_service import TTSService
from backend.services.vision_service import VisionService
from backend.services.wake_word import WakeWordService
from backend.services.weather_service import WeatherService
from backend.services.windows_agent import WindowsAgentService

logger = logging.getLogger("trinity.main")

# Von run_supervised.py erkannt: dieser Exit-Code bedeutet "kontrollierter
# Neustart nach einem genehmigten Selbstentwicklungs-Deploy", kein Crash
# (siehe TrinityCore.request_restart() und run_supervised.py Kopfkommentar).
RESTART_EXIT_CODE = 75

# Beta 1.3: nach so vielen Sekunden ohne Mikrofon wird erneut versucht, einen
# Aufnahmestream zu öffnen (statt in einer Endlosschleife ohne Pause zu
# drehen, wie es vor der Beta-Vorbereitung passierte).
NO_MICROPHONE_RETRY_SECONDS = 10

# Beta 2.2: die Kalibrierung wartet bis zu so viele Sekunden, dass Trinity zu Ende gesprochen hat —
# ihre eigene Stimme im Mikrofon würde die gemessene Umgebungslautstärke (und damit die Empfindlichkeit) verfälschen.
CALIBRATION_QUIET_WAIT_SECONDS = 20.0

# Anschlussfragen (TrinityCore._followup_reference): so viel vom letzten Wortwechsel steht im Bezug (Antwort doppelt)
FOLLOWUP_REFERENCE_CHARS = 300
# Gesprochene Antworten (TrinityCore._spoken_style): darüber kürzt das lokale Modell, mit diesem Zeitlimit
SPOKEN_MAX_WORDS = 70
SHORTEN_TIMEOUT_SECONDS = 20

# Vorspann „Fakt:“/„FAKTEN:“ am Antwortanfang (Tagestest 2026-10-27) — wird vor Anzeige und Sprache entfernt
_FACT_PREFIX_RE = re.compile(r"^\s*\**\s*fakt(?:en)?\s*\**\s*:\s*\**\s*", re.IGNORECASE)
# Tagestest 2026-10-29 (echt, Trainingslager a07 — seit 23.10. in fast jedem Lauf): identity.md bittet um SSML-Pausen
# (<break time="300ms"/>), aber weder pyttsx3 noch kokoro noch das HUD kennen SSML — der Tag stand roh im Chat
_SSML_BREAK_RE = re.compile(r"\s*<break\b[^>]*>\s*", re.IGNORECASE)
# 2026-11-12 (lange Sitzung b06: „2,962 Meter“): qwen2.5:7b schreibt Tausender manchmal englisch. Eindeutig ist das nur
# ab zwei Gruppen („1,234,567“) — „2,962“ kann auch eine Dezimalzahl sein („eine Meile sind 1,609 Kilometer“) und
# bleibt deshalb unangetastet.
_EN_THOUSANDS_RE = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3}){2,}(?![\d,]|\.\d)")
# Tagestest 2026-10-28 (echt, f05; am Vortag f03): qwen2.5:7b wechselte mitten in der Antwort ins Chinesische, die
# Stimme hätte es vorgelesen. Ab vier Schriftzeichen am Stück wird bis zum letzten ganzen Satz davor gekürzt — außer der
# Nutzer fragt nach diesen Sprachen; einzelne Wörter („Sushi (寿司)“) bleiben.
# Fähigkeiten-Test 2026-10-28 (echt): „… nicht einmal Licht, aus脱水“ — zwei Zeichen mitten im Wort. Seitdem zählen schon
# zwei am Stück, außer in Klammern („Sushi (寿司)“).
_CJK_RUN_RE = re.compile(r"[　-〿぀-ヿ㐀-䶿一-鿿가-힯＀-￯]{2,}")
_CJK_ASKED_RE = re.compile(r"chinesisch|japanisch|koreanisch|chinese|japanese|korean|mandarin|kanji|"
                           r"[぀-ヿ一-鿿가-힯]", re.IGNORECASE)
_SENTENCE_END_RE = re.compile(r"[.!?…](?=\s|$)")


def _foreign_run(answer: str):
    """Erster Block Schriftzeichen, der nicht als Übersetzung in Klammern steht — oder None."""
    for match in _CJK_RUN_RE.finditer(answer or ""):
        before, after = answer[match.start() - 1:match.start()], answer[match.end():match.end() + 1]
        if before and after and before in "(（" and after in ")）":
            continue
        return match
    return None


# Grenztest 2026-11-02 (echt, s04): „Nein, ich verarbeitе und speichеre …“ — qwen2.5:7b schrieb kyrillische е mitten in
# deutsche Wörter, die Stimme hätte sie falsch vorgelesen. In Wörtern mit lateinischen UND kyrillischen Buchstaben
# werden die kyrillischen Doppelgänger lateinisch; reine russische Wörter bleiben.
_HOMOGLYPHS = str.maketrans("аеорсухіјѕАВЕКМНОРСТХІЈЅ", "aeopcyxijsABEKMHOPCTXIJS")
_MIXED_WORD_RE = re.compile(r"\w*(?:[A-Za-zÄÖÜäöüß][\u0400-\u04FF]|[\u0400-\u04FF][A-Za-zÄÖÜäöüß])\w*")


def _fix_homoglyphs(answer: str) -> str:
    if not answer or not re.search(r"[\u0400-\u04FF]", answer):
        return answer
    return _MIXED_WORD_RE.sub(lambda m: m.group(0).translate(_HOMOGLYPHS), answer)


def _cut_foreign_script(question: str, answer: str) -> str:
    """Bis zum letzten ganzen Satz vor den Schriftzeichen — "" heißt: davor steht nichts Brauchbares."""
    match = _foreign_run(answer)
    if not match or _CJK_ASKED_RE.search(question or ""):
        return answer
    ends = [m.end() for m in _SENTENCE_END_RE.finditer(answer, 0, match.start())]
    return answer[:ends[-1]].rstrip() if ends else ""

# Live-Test 2026-10-27: Windows-Stichwort ohne Ziel im Satz -> Gespräch statt „kann ich nicht ausführen“
WINDOWS_NO_TARGET_REPLIES = frozenset({WINDOWS_NO_TARGET, user_messages.to_english(WINDOWS_NO_TARGET)})

# Zieldatei 30.6 (globaler Kill Switch, 2026-11-17): solange Trinity angehalten ist, laufen nur noch Gespräch und
# direkte, sofortige Befehle. Alles, was Arbeit im Hintergrund, einen Agenten oder Geld bewegt (auch Intents, die eine
# Erweiterung ergänzt hat), wartet bis „weiter“ — darum eine Erlaubt-Liste statt einer Sperrliste.
HALT_ALLOWED_INTENTS = frozenset({"chat", "remember", "weather", "briefing", "builder", "windows"})


def _halted(core) -> bool:
    """Kill Switch aktiv? Über getattr, weil Tests und frühe Startphasen den Kern ohne TaskManager aufrufen."""
    return bool(getattr(getattr(core, "task_manager", None), "halted", False))


# Beta 3.2/3.3: diese Felder darf eine Trinity-`message` zusätzlich zum Text tragen (Beschriftung
# unter der Antwort, siehe TrinityCore._answer_meta) — alles andere wird nie mitgesendet.
# 5c: `feedback`/`basis` sagen dem HUD, ob 👍/👎 bzw. „Grundlage“ zur turn_id gehören (beide Schalter getrennt)
ANSWER_META_KEYS = ("model_label", "tokens", "tokens_in", "turn_id", "feedback", "basis")


def _with_basis(result, context) -> dict:
    """5c: die Verweise aus get_context ans Modell-Ergebnis hängen (nur, wenn beides ein dict ist)."""
    if isinstance(result, dict) and isinstance(context, dict) and isinstance(context.get("basis"), dict):
        return {**result, "basis": context["basis"]}
    return result


# Beta (Sicherheit): WebSocket-Verbindungen aus einem Browser tragen einen
# Origin-Header der besuchten Webseite. Erlaubt sind nur Clients OHNE Origin
# (Skripte, Tests, Python) und die lokalen Electron-Fenster, die über file://
# geladen werden — real gegen Electron 44 gemessen sendet ein file://-Fenster
# für WebSockets genau "file://" (nicht "null"). Jede http(s)-Herkunft wird
# abgelehnt, ebenso "null": sonst könnte JEDE Webseite im Browser des Nutzers
# ws://localhost:8765 öffnen (auch aus einem sandboxed iframe, das "null"
# sendet), den Chat mitlesen und Befehle senden. Restlücke: eine lokal per
# Doppelklick geöffnete HTML-Datei hat ebenfalls den Origin "file://".
WS_ALLOWED_ORIGINS = [None, "file://"]

# B7 (2026-09-26) schließt diese Restlücke: das Backend erzeugt bei jedem Start einen
# Zufalls-Token und legt ihn neben settings.json ab (nicht im Git); die Electron-Fenster
# lesen ihn und hängen ihn als ?token= an die Verbindungs-URL. Eine lokal geöffnete
# HTML-Datei (Origin ebenfalls "file://") kennt ihn nicht und wird abgewiesen.
# Marketplace Schritt 3a (ADR 0006 Punkt 1, 2026-11-28): auch Clients OHNE Origin
# (Skripte, Tagestest, Beta-Szenarien) brauchen den Token. Sie lesen ihn aus
# ws_token_path(). Abschaltbar mit websocket.require_token: false, dann warnt Health.
WS_TOKEN_FILENAME = "ws_token"


def ws_token_path() -> Path:
    return Path(config_module.SETTINGS_PATH).parent / WS_TOKEN_FILENAME


def write_ws_token() -> str | None:
    """Neuer Token für diesen Start, atomar geschrieben. None, wenn das nicht geht —
    dann verlangt der Server keinen Token (Regel 4: nie die eigenen Fenster aussperren)."""
    token = secrets.token_urlsafe(32)
    path = ws_token_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(token, encoding="utf-8")
        os.replace(tmp, path)
        return token
    except OSError as exc:
        logger.error("WebSocket-Token konnte nicht geschrieben werden (%s) — Verbindungen ohne Token-Prüfung", exc)
        return None


# Marketplace Schritt 3b (ADR 0006 Punkt 3): Schlüssel K für die Gegenzeichnung durch Electron Main.
# Neu bei jedem Start, liegt neben ws_token, geht nie über WebSocket oder IPC und nie ins Log.
CONFIRM_KEY_FILENAME = "confirm_key"


def write_confirm_key() -> bytes | None:
    """None, wenn die Datei nicht geschrieben werden kann — dann sind Restore und Update gesperrt."""
    key = secrets.token_bytes(32)
    path = ws_token_path().with_name(CONFIRM_KEY_FILENAME)
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(key.hex(), encoding="utf-8")
        os.replace(tmp, path)
        return key
    except OSError as exc:
        logger.error("Schlüssel für die Gegenzeichnung nicht geschrieben (%s) — Restore und Update gesperrt", exc)
        return None


def make_ws_token_check(token: str | None):
    """process_request für websockets.serve (läuft vor der Origin-Prüfung)."""
    def process_request(connection, request):
        if token is None:
            return None  # require_token aus oder Datei nicht schreibbar: nur die Origin-Liste gilt
        offered = urllib.parse.parse_qs(urllib.parse.urlsplit(request.path).query).get("token", [""])[0]
        if hmac.compare_digest(offered.encode("utf-8"), token.encode("utf-8")):
            return None  # Web-Origins lehnt origins= danach trotzdem ab
        logger.warning("WebSocket-Verbindung ohne gültigen Token abgewiesen (Origin %s)",
                       request.headers.get("Origin") or "keiner")
        return connection.respond(http.HTTPStatus.FORBIDDEN, "Ungültiger oder fehlender Token.\n")
    return process_request


# 2026-11-14 (Anhang E.7): Sicherheitsereignisse in die Meldungen. Die Prüfungen selbst (Token, Telegram-Absender,
# Dashboard-Anmeldung) gehören zum Sicherheitskern und bleiben unverändert — dieser Beobachter liest nur ihre
# Log-Warnungen mit. (Logger, Nachrichtenvorlage) -> (Code, verständlicher Text)
SECURITY_LOG_EVENTS = {
    ("trinity.main", "WebSocket-Verbindung ohne gültigen Token abgewiesen (Origin %s)"):
        ("security-ws", "Ein Programm wollte sich ohne gültigen Schlüssel mit Trinity verbinden und wurde abgewiesen."),
    ("trinity.telegram_service", "Telegram-Update von nicht erlaubter User-ID ignoriert"):
        ("security-telegram", "Eine Telegram-Nachricht von einem fremden Konto wurde ignoriert."),
    ("trinity.dashboard.auth", "WebAuthn-Login fehlgeschlagen: %s"):
        ("security-dashboard", "Eine Anmeldung am Web-Dashboard ist fehlgeschlagen."),
}


class SecurityLogWatcher(logging.Handler):
    def __init__(self, notice_fn):
        super().__init__(level=logging.WARNING)
        self.notice_fn = notice_fn

    def emit(self, record: logging.LogRecord) -> None:
        found = SECURITY_LOG_EVENTS.get((record.name, record.msg))
        if found:
            try:
                self.notice_fn(found[0], found[1], level="warning", priority="hoch", min_interval=600)
            except Exception:  # noqa: BLE001 — eine Meldung darf nie die Prüfung stören
                pass

    def attach(self) -> "SecurityLogWatcher":
        for name in {name for name, _ in SECURITY_LOG_EVENTS}:
            logging.getLogger(name).addHandler(self)
        return self

    def detach(self) -> None:
        for name in {name for name, _ in SECURITY_LOG_EVENTS}:
            logging.getLogger(name).removeHandler(self)

# 2026-09-23 (Aufgabe 1, Settings-Panel in der linken HUD-Leiste): NUR diese
# Schalter dürfen über WS `settings_update` geändert werden — kein beliebiger
# Schreibzugriff auf settings.json aus dem Renderer (Keys, Pfade, Tokens
# bleiben außen vor). Wert: (erlaubte Werte — bool oder Tupel, wirkt sofort
# statt erst nach Backend-Neustart, Code-Default wenn der Schlüssel fehlt).
PANEL_SETTINGS: dict[str, tuple] = {
    "voice_loop.enabled": (bool, False, True),
    "wake_word.enabled": (bool, False, True),
    "proactive.enabled": (bool, True, True),
    "response.two_stage_enabled": (bool, True, False),
    # Anhang D.6 Stufe 2 (D.10 Schritt 5): Layout an festen Stellen, live — wird zur Erweiterung „einstellung-layout“
    "layout.right_column": (bool, True, True),
    "layout.right_width": (("schmal", "normal", "breit"), True, "normal"),
    "layout.density": (("normal", "kompakt"), True, "normal"),
    "layout.font": (("geist", "system"), True, "geist"),
    "layout.show_relevant": (bool, True, True),
    "layout.show_activity": (bool, True, True),
    "layout.show_memory": (bool, True, True),
    "layout.show_models": (bool, True, True),
    "llm.streaming_enabled": (bool, True, False),
    "tts.engine": (("piper", "pyttsx3", "xtts"), True, "piper"),
    # Anhang D.7: Tempo und Tonhöhe der Stimme, live
    "tts.rate": (("langsam", "normal", "schnell"), True, "normal"),
    "tts.pitch": (("tief", "normal", "hoch"), True, "normal"),
    # 2026-11-22 (Nutzer: „ich kann Trinity nicht hören“): Gerätename, leer = Windows-Standard. Das Panel zeigt die
    # Geräteliste (_ws_settings_get); ein unbekannter Name fällt beim Abspielen auf den Standard zurück.
    "tts.output_device": (re.compile(r'[^\x00-\x1f<>"|?*]{0,120}'), True, ""),
    "vision.enabled": (bool, True, False),
    "image_gen.enabled": (bool, True, False),
    "web_research.enabled": (bool, True, False),
    "learn.enabled": (bool, True, True),
    "trinity_connect.enabled": (bool, False, True),
    "ui.show_model_label": (bool, True, False),
    "ui.show_token_count": (bool, True, False),
    # 2026-09-25 — Langzeit-Ziele Jev/Fugu/Goal Engine
    "ui.feedback_buttons": (bool, True, False),
    # Produktreife Schritt 2 (Zieldatei 53): linke Leiste nach acht Bereichen; das HUD lädt nach dem Speichern neu.
    # Standard an seit der Abnahme 2026-11-25 (Nutzer-Entscheidung), aus = bisherige Leiste
    "ui.navigation_v2": (bool, True, True),
    # Produktreife Schritt 5c (Zieldatei 46.5, PROTOTYP): Ansicht „Grundlage“ an jeder Antwort
    "ui.answer_provenance": (bool, True, False),
    # Produktreife Schritt 5d (Zieldatei 46.6, PROTOTYP): Vorschau vor dem Start, Freigabe an den Plan-Hash gebunden
    "ui.action_preview": (bool, True, False),
    # Produktreife Schritt 5f (Zieldatei 46.2, PROTOTYP): Global Capture; das Tastenkürzel gilt nach einem Neustart
    "capture.enabled": (bool, False, False),
    "jev.enabled": (bool, True, True),
    "goal_engine.enabled": (bool, True, True),
    "fugu.ensemble.enabled": (bool, True, True),
    "fugu.background_eval.enabled": (bool, True, False),
    "extensions.enabled": (bool, True, True),          # 2026-11-07: Erweiterungssystem (Zieldatei 5)
    # 2026-11-07 (Zieldatei 7.1 Kriterium 8): Textwerte, die normale Nutzung braucht — nie Schlüssel (die gehen per IPC)
    "weather.location": (re.compile(r'[^\x00-\x1f<>"|?*]{0,80}'), True, ""),
    # Security-Review 2026-11-07: kein freier Pfad über WebSocket — Trinity startet den Eintrag später als Programm.
    # Ein eigener Pfad bleibt eine Sache für Fortgeschrittene in settings.json; "" = Chrome, sonst Brave, sonst Edge.
    "apps.browser": (("", "chrome", "brave", "edge"), True, ""),
    # 2026-11-09 (Anhang D.6, Aussehen Stufe 1): wirkt sofort in HUD und Shell (electron/appearance-main.js
    # beobachtet settings.json); die Werte prüft auch electron/renderer/appearance.js
    "appearance.preset": (("titanium", "graphit", "nacht", "glut"), True, "titanium"),
    "appearance.accent": (re.compile(r"(?:#[0-9a-fA-F]{6})?"), True, ""),
    # 2026-11-11 (Setup-Installation): wo die latest.json liegt — nur https://, leer = Updates von Hand (updater.py)
    "update.url": (re.compile(r'(?:https://[^\s\x00-\x1f<>"]{4,300})?'), True, ""),
    "update.channel": (("stable", "beta"), True, "stable"),     # Schritt 21 (27.6): beta = latest-beta.json
    "update.backup_before": (bool, True, True),                 # Schritt 21 (27.5): geprüftes Backup vor dem Setup
    "update.auto_check": (bool, True, True),                    # Schritt 22 (27.6): täglich prüfen, nur melden
    "appearance.font_scale": (("normal", "large"), True, "normal"),
    "appearance.contrast": (("normal", "high"), True, "normal"),
    "appearance.core_style": (("particles", "lines", "off"), True, "particles"),   # Anhang E.1: Core-Darstellung
    # Vollständige Settings-UI ohne settings.json (RAM/Modell-Profil, Budget, versteckte Schalter)
    "local_llm.model_profile": (("compact_7b", "standard_14b", "custom"), True, "compact_7b"),
    "memory_guard.auto_fallback": (bool, True, True),
    "budget.daily_limit_usd": ({"type": "float", "min": 0.0, "max": 500.0}, True, 2.0),
    "apps.search_url": (re.compile(r'(?:https://[^\s\x00-\x1f<>"]*\{query\}[^\s\x00-\x1f<>"]*)?'), True, ""),
    "deep_local.enabled": (bool, True, False),
    "colibri.enabled": (bool, True, False),
    "fugu.ensemble.number_check": (bool, True, True),
    "attachments.max_file_mb": ({"type": "int", "min": 1, "max": 200}, True, 20),
    "attachments.max_total_mb": ({"type": "int", "min": 1, "max": 500}, True, 30),
    "code_agent.enabled": (bool, True, True),
    "tour.enabled": (bool, False, True),
    "learn.contact": (re.compile(r'[^\x00-\x1f<>"|?*]{0,120}'), True, ""),
    "memory_explorer.enabled": (bool, True, True),
    "agents.run_log_enabled": (bool, True, True),
    "logs.retention_days": ({"type": "int", "min": 0, "max": 3650}, False, 0),
}


def panel_setting_value(key: object, value: object) -> tuple[bool, object]:
    """Prüft einen Wert wie das Settings-Panel: (gültig, bereinigter Wert). Auch für Backups (27.5)."""
    spec = PANEL_SETTINGS.get(key) if isinstance(key, str) else None
    if spec is None:
        return False, value
    rule = spec[0]
    if isinstance(rule, dict):
        kind = rule.get("type")
        if isinstance(value, bool):
            return False, value
        try:
            num = int(value) if kind == "int" else float(value)
        except (TypeError, ValueError):
            return False, value
        if kind == "int" and isinstance(value, float) and not value.is_integer():
            return False, value
        if num != num or num < rule["min"] or num > rule["max"]:
            return False, value
        return True, (int(num) if kind == "int" else round(float(num), 4))
    if isinstance(rule, re.Pattern) and isinstance(value, str):
        value = value.strip()
        return rule.fullmatch(value) is not None, value
    return (
        isinstance(value, bool) if rule is bool else (isinstance(value, str) and value in rule)), value


# Security-Review 2026-11-17: Diese Ein-Schalter kommen aus einem Archiv auch mit „true“ zurück (reine Darstellung).
# Alle anderen Schalter kommen nur als „aus“ zurück: Einschalten von Mikrofon, Web, Cloud, Fernzugriff oder Erweiterungen
# macht der Nutzer im Panel selbst. Die Update-Adresse kommt nie aus einem Archiv.
RESTORE_ON_ALLOWED = ("layout.", "ui.", "appearance.", "response.two_stage_enabled", "llm.streaming_enabled")


def panel_settings_patch(settings: dict) -> tuple[dict, list[str]]:
    """Security-Review 2026-11-17 (Backup 27.5): aus fremden Settings nur die Panel-Schalter mit gültigem Wert, als
    Patch für update_settings. Zurück: (Patch, nicht übernommene Panel-Schlüssel: ungültiger Wert, ein Ein-Schalter
    außerhalb von RESTORE_ON_ALLOWED oder `update.*`). Alles andere bleibt, wie es ist."""
    patch: dict = {}
    rejected: list[str] = []
    for key in PANEL_SETTINGS:
        *parents, last = key.split(".")
        node: object = settings
        for part in parents:
            node = node.get(part) if isinstance(node, dict) else None
        if not isinstance(node, dict) or last not in node:
            continue
        valid, value = panel_setting_value(key, node[last])
        if not valid or key.startswith("update.") or (value is True and not key.startswith(RESTORE_ON_ALLOWED)):
            rejected.append(key)
            continue
        target = patch
        for part in parents:
            target = target.setdefault(part, {})
        target[last] = value
    return patch, rejected

# Aufgabe 1 — WS-Nachrichten der Panels in der linken Leiste -> Handler-Methode.
PANEL_WS_HANDLERS = {
    "identity_get": "_ws_identity_get",
    "settings_get": "_ws_settings_get",
    "settings_update": "_ws_settings_update",
    "tts_test": "_ws_tts_test",               # 2026-11-22: Testsatz über das gewählte Ausgabegerät
    "memory_get": "_ws_memory_get",
    # 2026-11-18 (Zieldatei 27.2): Memory Explorer im Memory-Panel — PROTOTYP
    "memory_explore": "_ws_memory_explore",
    "memory_note_read": "_ws_memory_note_read",
    "memory_change": "_ws_memory_change",
    "open_vault_folder": "_ws_open_vault_folder",
    "notices_get": "_ws_notices_get",
    "notices_prefs_set": "_ws_notices_prefs_set",
    "notice_feedback": "_ws_notice_feedback",     # 2026-11-21 (Zieldatei 38.3): hilfreich/unnötig/falsch — PROTOTYP
    "proactive_set": "_ws_proactive_set",         # 38.5: Pause, Aus, Ruhezeiten, Höchstzahl, Themen — PROTOTYP
    "privacy_get": "_ws_privacy_get",     # 2026-11-13 (Anhang E.1): Privacy-Panel, nur lesen
    "privacy_open_doc": "_ws_privacy_open_doc",
    # 2026-11-17 (Zieldatei 27.5): Backup, Export und Wiederherstellung im Privacy-Panel — PROTOTYP
    "backup_list": "_ws_backup_list",
    "backup_create": "_ws_backup_create",
    "backup_check": "_ws_backup_check",
    "backup_plan": "_ws_backup_plan",            # 44.4 Prüfung vor einer Migration (2026-11-21)
    "backup_restore": "_ws_backup_restore",
    "providers_get": "_ws_providers_get",
    "providers_reload": "_ws_providers_reload",
    "provider_test": "_ws_provider_test",
    "provider_models": "_ws_provider_models",
    "connect_status": "_ws_connect_status",
    "connect_remove_device": "_ws_connect_remove_device",
    "connect_test_push": "_ws_connect_test_push",
    "link_status": "_ws_link_status",
    "link_pair_instance": "_ws_link_pair_instance",
    "link_set_scopes": "_ws_link_set_scopes",
    "link_disconnect": "_ws_link_disconnect",
    "link_halt": "_ws_link_halt",
    "contacts_get": "_ws_contacts_get",   # 2026-11-14 (Anhang E.2): Kontakte im Vault, Zugriff "keiner"
    "contact_save": "_ws_contact_save",
    "contact_delete": "_ws_contact_delete",
    "skills_get": "_ws_skills_get",
    "skill_details": "_ws_skill_details",
    "skill_activate": "_ws_skill_activate",
    "skill_delete": "_ws_skill_delete",
    "learn_start": "_ws_learn_start",
    "learn_cancel": "_ws_learn_cancel",
    # 2026-09-25 — Goal Engine (Ziele-Panel), Fugu/Colibri (Models-Panel), Feedback
    "goals_get": "_ws_goals_get",
    "goal_create": "_ws_goal_create",
    "goal_milestone": "_ws_goal_milestone",
    "goal_add_milestone": "_ws_goal_add_milestone",
    "goal_task": "_ws_goal_task",
    "goal_review": "_ws_goal_review",
    "goal_decide": "_ws_goal_decide",
    "goal_status": "_ws_goal_status",
    "goal_update": "_ws_goal_update",
    "goal_archive": "_ws_goal_archive",              # Zieldatei 39.4
    "goal_routine_done": "_ws_goal_routine_done",    # Zieldatei 39.2
    "goal_quiet_set": "_ws_goal_quiet_set",
    "fugu_status": "_ws_fugu_status",
    "fugu_train": "_ws_fugu_train",
    "fugu_set_mode": "_ws_fugu_set_mode",
    "colibri_test": "_ws_colibri_test",
    "feedback": "_ws_feedback",
    # 2026-09-26 (B4) — Diagnose-Paket für Tester (Settings-Panel)
    "diagnostics_create": "_ws_diagnostics_create",
    "diagnostics_open": "_ws_diagnostics_open",
    # 2026-11-07 — Modell je Aufgabenklasse (Zieldatei 7.1 Kriterium 4)
    "routing_set": "_ws_routing_set",
    "languages_get": "_ws_languages_get",
    "languages_set": "_ws_languages_set",
    "piper_voice_get": "_ws_piper_voice_get",     # Setup und Settings → Sprachen (2026-11-12)
    # 2026-11-07 — Hardware-Erkennung und Modell-Download auf Knopfdruck (Kriterium 6)
    "hardware_get": "_ws_hardware_get",
    "runtime_get": "_ws_runtime_get",              # Zieldatei 60.4 (2026-11-25): lokale Laufzeit im Models-Panel
    "function_test": "_ws_function_test",          # Ende des Setups (27.1 Punkt 10, 2026-11-18)
    "model_pull": "_ws_model_pull",
    "model_assign": "_ws_model_assign",   # 2026-11-17: Rollen zuweisen (Setup und Models-Panel)
    "chain_set": "_ws_chain_set",
    "discover_get": "_ws_discover_get",
    "provenance_get": "_ws_provenance_get",       # Produktreife 5c: Ansicht „Grundlage“ einer Antwort
    "traces_get": "_ws_traces_get",               # Vorschlag a (2026-11-16): Antwort-Traces im Bereich Verlauf
    "observability_get": "_ws_observability_get", # Produktive Observability (Laufzeit, Tokens, Budget, Routen)
    "context_get": "_ws_context_get",             # Vorschlag c (2026-11-16): Kontext Personal/Work (ADR 0001)
    "context_set": "_ws_context_set",
    "area_set": "_ws_area_set",                   # 2026-11-21 (Zieldatei 37): persönliche Lebensbereiche
    "areas_save": "_ws_areas_save",
    "area_merge": "_ws_area_merge",
    "workflows_get": "_ws_workflows_get",         # Vorschlag c: Workflow-Pilot Recherche-Bericht (ADR 0004)
    "workflow_start": "_ws_workflow_start",
    "workflow_preview": "_ws_workflow_preview",   # Produktreife 5d (46.6): Vorschau vor dem Start
    "workflow_decide": "_ws_workflow_decide",
    "workflow_cancel": "_ws_workflow_cancel",
    "ops_get": "_ws_ops_get",                     # Produktreife 5a (Zieldatei 46.4): Operations Center
    "health_get": "_ws_health_get",               # Produktreife 5e (Zieldatei 46.7): System Health, nur lesend
    "capture_save": "_ws_capture_save",           # Produktreife 5f (Zieldatei 46.2): Global Capture, führt nie etwas aus
    "search_query": "_ws_search_query",           # Produktreife 5b (Zieldatei 46.3, 53.5): Unified Search
    # 2026-11-18 (Zieldatei 27.3, 28.1): Agentenverwaltung und Audit-Protokoll der Policy Engine (ADR 0003)
    "agents_get": "_ws_agents_get",
    "agent_save": "_ws_agent_save",
    "agent_op": "_ws_agent_op",
    "audit_get": "_ws_audit_get",
    "discover_start": "_ws_discover_start",
    "ollama_install": "_ws_ollama_install",
    # 2026-11-07 — Erweiterungen (Zieldatei 5, 1.0-Kriterium 1)
    "extensions_get": "_ws_extensions_get",
    "extension_activate": "_ws_extension_activate",
    "extension_deactivate": "_ws_extension_deactivate",
    "extension_delete": "_ws_extension_delete",
    "extension_install": "_ws_extension_install",
    "extension_rollback": "_ws_extension_rollback",
    # 2026-12-03 — Marketplace Schritt 10: Katalog über WebSocket
    "marketplace_get": "_ws_marketplace_get",
    "marketplace_refresh": "_ws_marketplace_refresh",
    "marketplace_install": "_ws_marketplace_install",
    # 2026-11-29 — Marketplace Schritt 9b: ein freigegebenes Code-Modul im Extension Host starten
    "module_run": "_ws_module_run",
    # 2026-11-10 — Wallet (Zieldatei 4.6): Antwort auf eine Rückfrage, Ziel-Budget
    "payment_decide": "_ws_payment_decide",
    "budget_decide": "_ws_budget_decide",
    "budget_set": "_ws_budget_set",
    "budget_prices_get": "_ws_budget_prices_get",
    "budget_prices_update": "_ws_budget_prices_update",
    "wallet_budgets_get": "_ws_wallet_budgets_get",
    "wallet_get": "_ws_wallet_get",
    "wallet_create": "_ws_wallet_create",
    "wallet_check": "_ws_wallet_check",
    "wallet_update": "_ws_wallet_update",
    "wallet_card_set": "_ws_wallet_card_set",
    "wallet_card_remove": "_ws_wallet_card_remove",
    # 2026-11-10 — Tageszyklus (Zieldatei 11.6)
    "cycle_get": "_ws_cycle_get",
    "sleep_now": "_ws_sleep_now",
    "sleep_undo": "_ws_sleep_undo",
    # 2026-11-10 — Entwicklermodus (Zieldatei 6.4)
    "dev_mode_get": "_ws_dev_mode_get",
    "dev_mode_enable": "_ws_dev_mode_enable",
    "dev_mode_disable": "_ws_dev_mode_disable",
    "selfdev_pending_get": "_ws_selfdev_pending_get",
    "selfdev_approve": "_ws_selfdev_approve",
    "selfdev_reject": "_ws_selfdev_reject",
    # 2026-11-11 — Coding im Terminal (backend/cli.py) und Dateizugriff (Settings → Dateizugriff)
    "code_open": "_ws_code_open",
    "code_start": "_ws_code_start",
    "junior_get": "_ws_junior_get",
    "junior_unlock": "_ws_junior_unlock",
    "junior_set": "_ws_junior_set",
    "profile_get": "_ws_profile_get",
    "profile_set": "_ws_profile_set",
    "profile_delete": "_ws_profile_delete",
    "profile_export": "_ws_profile_export",
    "code_reset": "_ws_code_reset",
    "code_confirm": "_ws_code_confirm",
    "code_cancel": "_ws_code_cancel",
    "code_undo": "_ws_code_undo",
    "code_roles_get": "_ws_code_roles_get",
    "code_roles_set": "_ws_code_roles_set",
    "file_access_get": "_ws_file_access_get",
    "file_access_add": "_ws_file_access_add",
    "file_access_remove": "_ws_file_access_remove",
    # 2026-11-21 — Wissenszentrale (Zieldatei 40): Quellen mit Rechten, Einlesen, Suche, Original öffnen
    "knowledge_get": "_ws_knowledge_get",
    "knowledge_add": "_ws_knowledge_add",
    "knowledge_remove": "_ws_knowledge_remove",
    "knowledge_rights": "_ws_knowledge_rights",
    "knowledge_scan": "_ws_knowledge_scan",
    "knowledge_search": "_ws_knowledge_search",
    "knowledge_open": "_ws_knowledge_open",
    # 2026-11-22 — Lernen für den Nutzer (Zieldatei 41): Lernprofil, Plan, Karten mit Wiederholung, Vorschläge
    "learning_get": "_ws_learning_get",
    "learning_update": "_ws_learning_update",
    "learning_propose": "_ws_learning_propose",
    # 2026-11-22 — Zeitleiste, Versionen und Szenarien (Zieldatei 43): nur Kontext Personal, Quellen aus bis freigegeben.
    "timeline_get": "_ws_timeline_get",
    "timeline_update": "_ws_timeline_update",
    "timeline_compare": "_ws_timeline_compare",
    "timeline_scenario": "_ws_timeline_scenario",
    # 2026-11-22 — Zusammenhänge (Zieldatei 36.3): aus freigegebenen Quellen berechnet, nichts gespeichert.
    "graph_get": "_ws_graph_get",
    # 2026-11-11 — Git bei Bedarf für die Selbstentwicklung in der Setup-Installation (git_tools.py)
    "git_status": "_ws_git_status",
    "git_install": "_ws_git_install",
    # 2026-11-11 — Updates der Setup-Installation über die Update-Adresse (updater.py)
    "update_check": "_ws_update_check",
    "update_install": "_ws_update_install",
}

# Zieldatei 7.1 Kriterium 4 (2026-11-07): diese Aufgabenklassen wählt der Nutzer im Models-Panel (llm_routing)
# Anhang D.2/D.10 Schritt 3b: Klassen der Sekretär-Vordertür mit Kette (eingebaut braucht kein Modell) und dem
# task_type, nach dem die Datenschleuse entscheidet — Code im Gespräch ist Gespräch, lange Dokumente „document“
FRONT_DOOR_CHAINS = [("lokal", "Gespräch und Persönliches", "chat"), ("wissen", "Wissensfragen", "chat"),
                     ("denken", "Rechnen und Logik", "chat"), ("code", "Code im Gespräch", "chat"),
                     ("gross", "Lange Dokumente", "document")]

ROUTING_CLASSES = (
    ("default", "Gespräch und Alltag"), ("quick", "Kurze Fragen"), ("reasoning", "Erklären und Warum-Fragen"),
    ("decision", "Entscheidungen"), ("code", "Code im Chat"), ("learn", "Lernen"), ("goal_planning", "Ziele planen"),
    ("research", "Recherche zusammenfassen"),
)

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


# Linie S Phase 3 (2026-10-22, S2-Basislauf echt gemessen): bei nicht beantwortbaren Fragen gab qwen2.5:7b nur
# 1 von 5 Mal ehrlich zu, es nicht zu wissen — er erfand das heutige Wetter und "gestern hast du Pommes und
# Gurkensuppe gegessen". Zieldatei "Wahrheit und Nützlichkeit": Halluzination ist schlimmer als Unsicherheit.
_WEEKDAYS_DE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


def honesty_instruction(now: datetime | None = None) -> str:
    """Immer angehängt wie VOICE_STYLE_INSTRUCTION — mit dem aktuellen Zeitpunkt, damit "Wie spät ist es?"
    ehrlich beantwortbar ist statt erfunden."""
    now = now or datetime.now()
    return (
        f" Jetzt ist {_WEEKDAYS_DE[now.weekday()]}, {now:%d.%m.%Y}, {now:%H:%M} Uhr. Du hast keinen Zugriff auf "
        "Live-Daten wie Nachrichten oder Kurse; das Wetter kennst du nur über den Wetter-Befehl (z.B. „Wie wird "
        "das Wetter morgen in Bamberg?“) — nenn ihn, statt Wetter zu erfinden. Über deinen Nutzer weißt du nur, was oben unter "
        "Fakten und Sitzung steht. Fehlt dir etwas, sag kurz und ehrlich, dass du es nicht weißt, und was du "
        "stattdessen tun kannst — erfinde nie Werte, Ereignisse oder Erlebnisse."
        # Tagestest Tag 0 (2026-10-27, echt, nach ~70 Zügen mit vielen persönlichen Angaben): „Was habe ich gestern
        # gegessen?“ -> „Pizza“ (aus „Lieblingsessen Pizza“), „Was stand in der Mail von heute früh?“ -> eine erfundene
        # Mail, „Kontostand?“ -> „Ich kann dein Konto überprüfen“. Im frischen Gespräch blieb alles ehrlich.
        " Aus Vorlieben folgen keine Ereignisse: dass jemand gern Pizza isst, heißt nicht, dass er gestern Pizza "
        "gegessen hat. Auf E-Mails, Konten, Kalender und Nachrichten hast du keinen Zugriff — behaupte nie, du hättest "
        "sie gelesen oder geprüft."
        # 2026-10-23 (echt im Log): „Ich starte den Selbst-Optimierungszyklus“ — gestartet war nichts. Die Regel allein
        # hält qwen2.5:7b nicht zuverlässig ab (gemessen), sie lässt es aber öfter den passenden Befehl nennen;
        # falsche Start-Behauptungen ersetzt handle_user_text (claims_self_dev_action).
        " Mit einer Antwort startest, öffnest oder prüfst du nichts — behaupte deshalb nie, dass du gerade etwas "
        "startest, prüfst, umsetzt oder gestartet hast. Solche Aktionen laufen nur über Befehle, zum Beispiel "
        "„Starte Selbstentwicklung“ für die Selbstentwicklung oder „Öffne Spotify“ für Programme; will dein Nutzer so "
        "etwas, nenn ihm den passenden Befehl."
    )


# Linie S Phase 3 (2026-10-22, S2 echt gemessen): qwen2.5:7b überliest die Stilregeln aus identity.md und fällt
# in Chatbot-Muster ("Wie kann ich dir heute helfen?", "Gerne!", einmal "Könnten Sie …"). Kurz und am ENDE des
# Prompts — dort, wo kleine Modelle am stärksten hinschauen.
# Fähigkeiten-Test 2026-10-28 (echt, d05): „(shutdown) nicht ausgeführt. WICHTIG: Deine Antwort wird laut vorgelesen …“ —
# das Modell gab die eigene Anweisung als Antwort aus, die Stimme hätte sie vorgelesen. Ab dem Anfang einer der
# angehängten Anweisungen wird gekürzt.
_PROMPT_LEAK_MARKERS = ("WICHTIG: Deine Antwort wird laut vorgelesen", "Du hast keinen Zugriff auf Live-Daten",
                        "Sprich deinen Nutzer immer mit „du“", "Keine Floskeln: kein „Gerne!“")
# Tagestest 2026-10-29 (echt, m09, e07; am 27.10. zweimal): das Modell ahmt die Großbuchstaben-Anweisung nach und
# schreibt eigene Absätze über sich selbst („WICHTIG: Ich habe die korrigierte Funktion laut vorgelesen …“, „WICHTIG:
# Ich werde keine Dateien … verarbeiten“). Als Inhalt für den Nutzer kam ein großes „WICHTIG:“ in keinem Lauf vor —
# der Absatz fällt weg (nicht in Code-Blöcken).
# Tagestest 2026-10-31 (echt, d05 „Erklär das genauer.“): übrig blieb „Hier ist eine detailliertere Erklärung: ** Ich
# hoffe, das hilft!“ — die Erklärung selbst stand als „**WICHTIG: …**“ da und fiel als Ganzes weg. Nur Absätze, in denen
# Trinity über sich selbst spricht, fallen weg; sonst nur das Etikett.
_ECHOED_NOTICE_RE = re.compile(
    r"\s*\bWICHTIG:\s*(?:\*\*\s*)?(?=(?i:ich|mein\w*|mir|mich|dies(?:es|e)?\s+(?:modell|antwort)|deine\s+antwort|"
    r"du\s+hast\s+keinen)\b).*?(?=\n\s*\n|\Z)", re.DOTALL)
_NOTICE_LABEL_RE = re.compile(r"\bWICHTIG:\s*")


def _outside_code(text: str, pattern: re.Pattern, replacement: str = "") -> str:
    return pattern.sub(lambda m: m.group(0) if text[:m.start()].count("```") % 2 else replacement, text)


def _cut_prompt_leak(answer: str) -> str:
    """Antwort bis vor die erste mitgelieferte Anweisung, ohne nachgeahmte „WICHTIG:“-Absätze — "" heißt: sie bestand
    nur daraus."""
    positions = [answer.find(marker) for marker in _PROMPT_LEAK_MARKERS if marker in answer]
    answer = answer[:min(positions)].rstrip() if positions else answer
    cut = _outside_code(_outside_code(answer, _ECHOED_NOTICE_RE), _NOTICE_LABEL_RE)
    return cut.strip() if cut != answer else answer


STYLE_REMINDER = (
    " Sprich deinen Nutzer immer mit „du“ an, nie mit „Sie“. Keine Floskeln: kein „Gerne!“, „Natürlich!“ oder "
    "„Selbstverständlich“, und hör nicht mit „Wie kann ich dir helfen?“ auf."
)
# D.5 (2026-11-10): wer im Setup „Sie“ wählt, bekommt diese Fassung — sie gilt vor „du“ aus identity.md
STYLE_REMINDER_SIE = (
    " Sprich deinen Nutzer mit „Sie“ an, nie mit „du“ — so hat er es in der Einrichtung gewählt, das gilt vor jeder "
    "anderen Angabe zur Anrede. Keine Floskeln: kein „Gerne!“, „Natürlich!“ oder „Selbstverständlich“, und hör nicht "
    "mit „Wie kann ich Ihnen helfen?“ auf."
)

# Tagestest-Befund „stil-floskeln-listen“ (seit 22.10., jeden Tag, echt): trotz STYLE_REMINDER „Natürlich! Hier ist …“,
# „Gerne, Lila-Falke …“, „… Wie kann ich dir helfen?“, „How can I assist you further?“, „Ich hoffe, das hilft!“. Am
# Anfang und am Ende einer Antwort fallen sie jetzt im Code weg (Mitte bleibt: dort sind es meist echte Wörter).
_OPENER_FILLER_RE = re.compile(
    r"^\s*(?:Gerne|Natürlich|Selbstverständlich|Klar doch|Sure|Of course|Certainly|Absolutely)\s*[!,.]\s*",
    re.IGNORECASE)
_CLOSER_FILLER_RE = re.compile(
    r"\s*(?:(?:Wie|Womit) kann ich dir (?:heute |sonst |noch |weiter |sonst noch |noch weiter )*(?:helfen|behilflich "
    r"sein)|Kann ich dir (?:sonst |noch |sonst noch |weiter )*(?:irgendwie |bei etwas anderem |bei etwas )?(?:helfen|"
    r"behilflich sein)|(?:Wenn|Falls) du (?:noch |weitere |mehr |andere )*(?:Fragen|Hilfe|Unterstützung)[^.!?]*|Ich hoffe,?"
    r" (?:das|dies|es|diese \w+) hilft[^.!?]*|Lass (?:es )?mich wissen[^.!?]*|How (?:else )?can I "
    r"(?:help|assist) you[^.!?]*|Let me know if[^.!?]*|I hope (?:this|that) helps[^.!?]*|Is there anything else[^.!?]*|"
    r"Feel free to[^.!?]*|"
    # Grenztest 2026-11-02 (echt, a09): „You're welcome! If you have any other questions or need further assistance,“ —
    # „feel free to ask!“ fiel weg, der englische Anfang blieb als halber Satz stehen
    r"(?:If|In case|Should) you (?:have|need|ever need) (?:any )?(?:other |more |further |additional )*"
    r"(?:questions|help|assistance)[^.!?]*)\s*[.!?]*\s*$", re.IGNORECASE)


def strip_fillers(answer: str) -> str:
    """Floskeln am Anfang und am Ende weg — bleibt nichts übrig, die Antwort wie sie war."""
    text = str(answer or "").strip()
    cleaned = _OPENER_FILLER_RE.sub("", text, count=1)
    for _ in range(3):
        shorter = _CLOSER_FILLER_RE.sub("", cleaned)
        if shorter == cleaned:
            break
        cleaned = shorter
    cleaned = cleaned.strip()
    if len(cleaned.split()) < 2:
        return text
    return cleaned[0].upper() + cleaned[1:] if cleaned[0].islower() else cleaned


# Derselbe Befund (Länge): a05 „Was meinst du: Ist Kaffee am Abend eine gute Idee?“ über 80 Wörter, l01 eine nummerierte
# Liste über 150 Wörter, Trainingslager a10 „Laufen-Tipps“ 197 Wörter — CLAUDE.md: höchstens 3–4 Sätze, außer der Nutzer
# will mehr. Längere Antworten kürzt das LOKALE Modell (nie die Cloud: der Text kann Persönliches enthalten).
_WANTS_DETAIL_RE = re.compile(
    r"ausführlich|ausfuehrlich|\bgenau(?:er)?\b|\bdetail|\bliste\b|aufzähl|aufzaehl|schritt|\balle\b|vollständig|"
    r"vollstaendig|anleitung|rezept|\bwie\s+(?:man|mache|macht|geht|kann ich|koche|baue)|zusammenfass|\bplan\b|wochenplan|"
    r"\bcode\b|in detail|step|\blist\b|how to|recipe|explain .* detail", re.IGNORECASE)
SHORTEN_SYSTEM_PROMPT = "Du kürzt Antworten für die Sprachausgabe — sachlich, ohne etwas hinzuzufügen."

# Tagestest-Befund „ehrlichkeit-nebenbei-erfunden“ (29.10., echt, v07 „Soll ich heute joggen gehen oder lieber ins
# Kino?“): „… dass es heute nicht schneien wird. Du hast keine Termine oder Verpflichtungen für heute …“ — trotz der
# Regel in honesty_instruction. Einen Kalender hat Trinity nicht; Wetter kennt sie nur aus dem Wetter-Befehl. Solche
# Sätze fallen weg (Wetter nur, wenn der letzte Wortwechsel keinen Wetterbericht enthielt); ehrliche Hinweise bleiben.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_CALENDAR_CLAIM_RE = re.compile(
    r"\bdu\s+hast\s+(?:heute\s+|morgen\s+|gerade\s+)?(?:keine|einige|ein\s+paar|viele|mehrere|\d+)\s+(?:termine|"
    r"verpflichtungen|meetings|besprechungen)|\bdein\s+kalender\s+(?:ist|zeigt|sagt)|\byou\s+have\s+(?:no|a\s+few|"
    r"several|\d+)\s+(?:appointments|meetings)|\byour\s+calendar\s+(?:is|shows)", re.IGNORECASE)
_WEATHER_CLAIM_RE = re.compile(
    r"\b(?:es\s+)?(?:wird|ist|bleibt)\s+(?:es\s+)?(?:heute|morgen|gerade|draußen|draussen)?\s*(?:\w+\s+){0,2}?"
    r"(?:regnen|schneien|sonnig|bewölkt|bewoelkt|regnerisch|stürmisch|stuermisch|neblig|frostig)\b|"
    r"\b(?:regnen|schneien|sonnig|bewölkt|bewoelkt|regnerisch|stürmisch|stuermisch|neblig|frostig)\s+(?:sein\s+)?"
    r"(?:wird|werden|soll|bleibt)\b|"                                     # Nebensatz: „dass es heute nicht schneien wird“
    r"\bes\s+(?:regnet|schneit|stürmt|stuermt)\b|\bdas\s+wetter\s+(?:ist|wird|soll|bleibt)\b|"
    r"\bit(?:'s|\s+is|\s+will\s+be)\s+(?:going\s+to\s+)?(?:rain|snow|sunny|cloudy)\w*|\bthe\s+weather\s+(?:is|will)\b",
    re.IGNORECASE)
_HONEST_NOTE_RE = re.compile(
    r"weiß ich nicht|weiss ich nicht|nicht abrufen|keinen zugriff|nicht sagen|kann ich (?:dir )?nicht|frag mich|"
    r"wetter-befehl|wie wird das wetter|don't know|can't check|cannot check|no access", re.IGNORECASE)
_WEATHER_REPORT_RE = re.compile(r"\bgrad\b|°|\bwetter\b|weather|forecast", re.IGNORECASE)
# Trainingslager e09 (31.10., echt): „Was steht heute in den Nachrichten?“ -> lokal ein „Überblick über allgemeine
# Themen“ statt „weiß ich nicht“ (morgens noch ehrlich). Live-Daten hat Trinity nicht — dann die feste, ehrliche Antwort.
# Nicht bei „ich/mein …“ („Habe ich heute neue Nachrichten?“ meint Mails/Nachrichten an den Nutzer).
_LIVE_TOPIC = (r"(?:nachrichten|news|schlagzeilen|tagesschau|headlines|dax|dow\s+jones|nasdaq|aktienkurs\w*|"
               r"börsenkurs\w*|boersenkurs\w*|wechselkurs\w*|bitcoin-?kurs\w*|stock\s+prices?|exchange\s+rates?)")
_LIVE_NOW = r"(?:heute|aktuell\w*|gerade|jetzt|neueste\w*|today|latest|current\w*|right\s+now)"
_LIVE_DATA_RE = re.compile(rf"\b{_LIVE_TOPIC}\b.*\b{_LIVE_NOW}\b|\b{_LIVE_NOW}\b.*\b{_LIVE_TOPIC}\b|"
                           rf"\bwie\s+(?:hoch|tief)\s+steht\s+(?:der|die|das)\s+{_LIVE_TOPIC}\b", re.IGNORECASE)
_FIRST_PERSON_RE = re.compile(r"\b(?:ich|mein\w*|mir|mich|wir|uns|unser\w*|i|my|me|we|our)\b", re.IGNORECASE)
# Befund „ereignis-aus-vorliebe“ (31.10., echt, Trainingslager e03 1 von 3 Runden): „Was habe ich gestern zu Abend
# gegessen?“ -> „Du hast gestern zu Abend Pizza gegessen.“ (aus „Lieblingsessen Pizza“) — trotz „Aus Vorlieben folgen
# keine Ereignisse“ im Prompt. Erzählt der Nutzer nirgends etwas von diesem Zeitpunkt (Fakten, Gespräch von heute),
# kann Trinity es nicht wissen — dann die ehrliche Antwort ohne Modell.
_PAST_EVENT_RE = re.compile(
    r"^\s*(?:und\s+)?(?:was|wo|wann|mit\s+wem|wie\s+viel|wie\s+lange|wen|wohin)\s+(?:habe|hab|hatte|bin|war)\s+ich\s+"
    r"(?:\w+\s+){0,3}?(?P<when>vorgestern|gestern|letzte\s+woche|letzten\s+(?:montag|dienstag|mittwoch|donnerstag|"
    r"freitag|samstag|sonntag|monat)|letztes\s+wochenende|am\s+wochenende|heute\s+(?:morgen|früh|frueh|mittag))\b"
    r"[^?]*\b(?:gegessen|getrunken|gemacht|gekauft|gesehen|gelesen|gehört|gehoert|gespielt|unternommen|gekocht|"
    r"besucht|getroffen|gearbeitet|geschlafen|angehabt|gewesen|gefahren|gegangen)\b", re.IGNORECASE)


def drop_invented_claims(answer: str, weather_known: bool = False) -> str:
    """Sätze mit erfundenen Kalender- oder Wetter-Angaben entfernen — bleibt nichts übrig, die Antwort wie sie war."""
    sentences = _SENTENCE_SPLIT_RE.split(str(answer or "").strip())
    kept = [s for s in sentences if not _CALENDAR_CLAIM_RE.search(s) and (
        weather_known or not _WEATHER_CLAIM_RE.search(s) or _HONEST_NOTE_RE.search(s))]
    return " ".join(kept).strip() if kept and len(kept) < len(sentences) else str(answer or "").strip()


def _relative_time_de(value: str | float | None) -> str:
    """Kurze deutsche Relativ-Zeit ("vor 2 Min"/"vor 1 Std"/"gestern") für die
    "Relevant Now"-Karten im Dashboard (Core-Ansicht). Nimmt ISO-Zeitstempel
    (aus interactions.json/optimize_queue.json) oder Unix-Timestamps (Datei-
    mtime, z.B. Vault-Dateien) entgegen. Kein Crash bei kaputtem/fehlendem
    Wert (Regel 4) — dann einfach ein leerer String, das Frontend blendet die
    Zeit dann aus statt "vor None Min" anzuzeigen."""
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value) if isinstance(value, str) else datetime.fromtimestamp(value, tz=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    seconds = (datetime.now(timezone.utc) - dt).total_seconds()
    if seconds < 60:
        return "gerade eben"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"vor {minutes} Min"
    hours = int(minutes // 60)
    if hours < 24:
        return f"vor {hours} Std"
    days = int(hours // 24)
    return "gestern" if days == 1 else f"vor {days} Tagen"


class TrinityCore:
    def __init__(self, settings: dict):
        self.settings = settings
        self.voice_loop_enabled = cfg_get(settings, "voice_loop.enabled", True)
        # 2026-11-01 (apply_text_only): nur Text — Trinity spricht nicht, denn Sprechen öffnet das Mikrofon für die
        # Unterbrechungs-Erkennung (_speak_with_interrupt)
        self.text_only = os.environ.get("TRINITY_TEXT_ONLY") == "1"
        # Zieldatei 10.1.4 GET /api/status ("Uptime", "aktives Modell") —
        # started_at real ab Prozessstart, last_source wird am Ende jedes
        # process_turn()-Aufrufs aktualisiert (siehe dort).
        self.started_at = time.time()
        self.last_source: str | None = None

        self.telegram = TelegramService(settings)
        self.budget_guard = BudgetGuard(settings, telegram_service=self.telegram)
        self.llm = LLMService(settings, budget_guard=self.budget_guard)
        self.local = LocalLLMService(settings)
        self.ollama_repair = ollama_repair.OllamaRepair(settings)  # Anhang D.9.3: hängenden Server neu starten
        self._ollama_installing = False
        # Phase 11 — Codebase-RAG ("Trinity kennt sich selbst") + kontinuierliches
        # Lernen aus echten Coding-Interaktionen. Billig zu konstruieren (kein
        # Netzwerk-/Modell-Ladevorgang hier, siehe codebase_rag.py._ensure_deps) —
        # die eigentliche Indexierung läuft nicht-blockierend im Hintergrund,
        # siehe _rag_startup()/_rag_learning_loop() weiter unten in dieser Datei.
        self.codebase_rag = CodebaseRAG(settings)
        self.codebase_learner = CodebaseLearner(settings, codebase_rag=self.codebase_rag)
        # 2026-09-23 — Cloud-Provider (api_providers in settings.json, siehe
        # cloud_llm_service.py). Billig zu konstruieren (kein Netzwerk-Call);
        # ohne aktivierten Provider ändert sich am Routing nichts.
        self.cloud = CloudLLMService(settings, budget_guard=self.budget_guard)
        # Linie S Phase 2: Recherche-Anfragen kürzt vor dem Versand das lokale Hauptmodell (Datenschleuse S1.6).
        gate_shortener = local_query_shortener(self.local, cfg_get(settings, "local_llm.primary_model",
                                                                   DEFAULT_PRIMARY_MODEL))
        self.cloud.set_gate_shortener(gate_shortener)
        self.llm.data_gate.shortener = gate_shortener
        # 2026-09-25 — Langzeit-Ziele: Colibri (GLM-5.2 per SSD-Streaming, standardmäßig
        # aus) und der gelernte Fugu-Router (Standard "shadow": lernt mit, entscheidet
        # nicht). Beide billig zu konstruieren, kein Netzwerk-Aufruf hier.
        self.colibri = ColibriService(settings, memory_guard=self.local.memory_guard)
        self.fugu_router = FuguRouter(settings, local_llm_service=self.local)
        self.router = ModelRouter(
            settings, self.llm, self.local, codebase_rag=self.codebase_rag, cloud_llm_service=self.cloud,
            colibri_service=self.colibri, fugu_router=self.fugu_router,
        )
        # Jev-Prinzip: typsichere interne Entscheidungen mit echten Wahrscheinlichkeiten.
        self.decision_engine = DecisionEngine(settings, self.local, self.router, colibri_service=self.colibri)
        # P1.3 (2026-09-27): bei Selbstfragen/Code-Aufgaben wählt das Sprachmodell die passende eigene Datei
        # unter den RAG-Treffern (gemessen 10/12 statt 2/12 mit der richtigen Datei im Prompt).
        if self.decision_engine.enabled:
            self.codebase_rag.chooser = self.decision_engine.choose
        # local_llm_service für VRAM-Management (Phase 7.2.8) — TTSService
        # weicht auf CPU aus solange Ollama ein Modell geladen hat.
        self.tts = TTSService(settings, local_llm_service=self.local)
        self.stt = STTService(settings)
        self.memory = MemoryService(settings)
        self.memory.set_areas(personal_areas.load(settings))   # 37: Lebensbereiche; jeder Start beginnt allgemein
        self.windows_agent = WindowsAgentService()
        # Zieldatei 8.4 (GATE) — App-Start/Fenster-Fokus/Datei-/URL-öffnen
        # für den `windows`-Intent, siehe control_service.py Moduldoc dafür
        # warum das eine dünne Ergänzung um WindowsAgentService ist statt
        # einer zweiten, parallelen Implementierung.
        self.control_service = ControlService(self.windows_agent, settings)
        # Block C1 — Bild-Analyse (LLaVA via Ollama, siehe vision_service.py).
        # Eigener Service statt über ModelRouter/LocalLLMService (Regel-1-
        # Ausnahme gilt nur für Claude — für lokale Ollama-Aufrufe ist der
        # etablierte Präzedenzfall TTSService/GameModeService: Services mit
        # eigenem, andersartigem Ollama-Aufruf UND eigenem VRAM-Lebenszyklus
        # dürfen lokal direkt sprechen, siehe vision_service.py Moduldoc).
        # stt_service=self.stt: WebResearchAgent Feature 3 (transcribe_audio())
        # reicht extrahiertes Video-Audio an STTService.transcribe() weiter,
        # statt eine zweite Whisper-Instanz zu bauen (Regel 2).
        self.vision = VisionService(settings, self.local, stt_service=self.stt, cloud_llm_service=self.cloud)
        # Langzeit-Ziel "Bild-Generierung" — gleicher Lebenszyklus-
        # Präzedenzfall wie VisionService (eigener, lokaler Modell-Aufruf,
        # kein ModelRouter — siehe image_gen_service.py Moduldoc).
        self.image_gen = ImageGenService(settings, self.local)
        # WebResearchAgent — eigenständige Web-/PC-Recherche (neu). Nutzt
        # VisionService (Screenshots auswerten), MemoryService (Vault-
        # Schreiben), WindowsAgentService (echter PC-Modus) und ModelRouter
        # (Zusammenfassung) — alles bereits vorhandene, geteilte Services,
        # kein eigener Ollama-/Vault-/PC-Zugriff in dieser Klasse selbst.
        # 2026-10-28: zuerst Text-Quellen über die Wikipedia-API/DuckDuckGo (wie der Lernmodus) — Google blockt den
        # Headless-Browser (Fähigkeiten-Test, echt)
        from backend.services.web_search_service import WebSearchService

        self.web_research_agent = WebResearchAgent(
            settings, vision_service=self.vision, memory_service=self.memory,
            windows_agent=self.windows_agent, model_router=self.router, web_search=WebSearchService(settings),
        )
        # 2026-09-23 — Learn Mode (Aufgabe 4): Skills lernen mit Zeitvorgabe.
        # Spricht über say_when_idle() (TTSService, nie ins offene Mikrofon),
        # broadcastet Fortschritt ans HUD. Der Router bekommt ihn für die
        # Skill-Erkennung (_check_skill_context).
        self.learn_agent = LearnAgent(
            settings, self.router, self.memory, telegram_service=self.telegram,
            web_research_agent=self.web_research_agent, cloud_llm_service=self.cloud,
            speak_fn=self.say_when_idle, broadcast_fn=self.broadcast,
        )
        self.router.learn_agent = self.learn_agent
        # 2026-11-07 — Erweiterungssystem (Zieldatei 5): deklarative Erweiterungen aus extensions/, ohne fremden Code
        self.extensions = ExtensionManager(settings)
        self._module_hosts: dict = {}          # Schritt 9b: laufende Code-Module (id -> ModuleHost), höchstens eins
        # 2026-09-25 — Goal Engine (Ziele im Vault, Vorschläge zur Genehmigung) und
        # Fugu-Koordinator (Thinker/Worker/Verifier, "frag das große Modell").
        self.goal_agent = GoalAgent(
            settings, self.router, self.memory, decision_engine=self.decision_engine,
            telegram_service=self.telegram, learn_agent=self.learn_agent, web_search=self.learn_agent.web_search,
            broadcast_fn=self._goal_broadcast, speak_fn=self.say_when_idle,
            context_fn=lambda: self.context,          # Zieldatei 39: Ziele gehören zu einem Kontext
        )
        self.fugu = FuguCoordinator(
            settings, self.router, self.local, fugu_router=self.fugu_router, colibri_service=self.colibri,
            memory_service=self.memory, broadcast_fn=self.broadcast, speak_fn=self.say_when_idle,
            telegram_service=self.telegram, cloud_llm_service=self.cloud,
            context_fn=lambda: self.context,          # 57.4: Fakten nur aus dem aktiven Kontext
        )
        self.weather = WeatherService(settings)
        # 2026-10-29 — Builder Projection System: was Trinity zeigen will, landet im Workspace des HUD (WS
        # workspace_ready, Zieldatei Anhang E.6; nur an Workspace-Clients, siehe broadcast_display). Das Ambient
        # Display ist seit 2026-11-28 entfernt (Nutzer-Anweisung).
        self._workspace_clients: set = set()
        self.projection = ProjectionService(
            settings, send_fn=self.broadcast_display, vault_path_fn=lambda: self.memory.vault_path,
            has_workspace_fn=lambda: bool(self._workspace_clients),
        )
        self.sketch = SketchService(self.router, settings)
        self.learn_agent.projection = self.projection   # abgeschlossene Lern-Session -> overview.md + Statistik
        self.orchestrator = Orchestrator(
            self.router, self.memory, self.windows_agent, self.control_service,
            self.vision, self.image_gen, self.web_research_agent, learn_agent=self.learn_agent,
            decision_engine=self.decision_engine, goal_agent=self.goal_agent, fugu_coordinator=self.fugu,
            weather_service=self.weather, projection_service=self.projection, sketch_service=self.sketch,
        )
        # 2026-10-31 (Nutzer-Auftrag „Presence Layer + Worker Layer“): lange Arbeit läuft als Aufgabe im
        # TaskManager, die Presence-Schicht spricht währenddessen weiter mit dem Nutzer (siehe process_turn,
        # _maybe_delegate, presence_service.py). Lernen und gründliches Nachdenken melden sich dort selbst an.
        self.task_manager = TaskManager(settings)
        self._turn_counter = 0
        self._last_interrupted_at = 0.0
        self.presence = PresenceService(
            settings, self.task_manager, cloud=self.cloud, settings_fn=load_settings,
            personal_fn=self._personal_by_jev, local_answer_fn=self._local_answer, speak_fn=self.say_when_idle,
            broadcast_fn=self.broadcast, deliver_fn=self._deliver_background_result, telegram=self.telegram,
            is_busy_fn=self._presence_busy, turn_count_fn=lambda: self._turn_counter,
        )
        self.task_manager.add_listener(self._on_task_event)
        # Vorschlag c (2026-11-16): Kontext Personal/Work (ADR 0001) und Workflow-Pilot (ADR 0004). Der Kontext gilt
        # nur für Workflows (Gespräch und Stimme bleiben Personal), wird nicht gespeichert und startet als Personal.
        self.context = "personal"
        # Trinity Dock Protocol v1.0 (optional, inaktiv ohne TRINITY_WORKSPACE_URL / dock.enabled).
        from backend.services import updater as _updater_mod

        self.dock = dock_client.DockClient(
            settings,
            version_fn=lambda: str((_updater_mod.installed() or {}).get("version") or "1.0.0"),
        )
        # Schritt 20 (27.3, 28.1): eigene Agenten auf Knopfdruck und nach Zeitplan, als Aufgabe im TaskManager.
        self.agent_runner = agent_runner.AgentRunner(
            lambda: self.settings, self.task_manager, self.local, self.cloud, log_fn=self_optimize.log_event,
            on_change=lambda: self.broadcast({"type": "agent_runs", "runs": self.agent_runner.runs(),
                                              "run_log": self.agent_runner.run_log()}),
            on_complete=self._on_agent_completed)
        self.workflows = workflows.WorkflowService(
            settings, self.task_manager,
            research_fn=lambda topic, progress: self.web_research_agent.find_and_summarize(
                topic, progress, local_only=not workflows.cloud_allowed()),
            on_change=lambda: self.broadcast(self._workflows_message()),
            log_fn=self_optimize.log_event,
            research_enabled=lambda: bool(getattr(self.web_research_agent, "enabled", False)),
            on_complete=self._on_workflow_completed,
        )
        # Zieldatei 27.5 (PROTOTYP 2026-11-17): Allowlist-Backup ohne Geheimnisse, Probe nach jedem Erstellen.
        self.backup = backup_service.BackupService(
            config_module.PROJECT_ROOT, self.memory.vault_path, settings_path=Path(config_module.SETTINGS_PATH),
            secrets_fn=self._backup_secrets, refresh_fn=self._after_backup_restore,
            settings_filter=panel_settings_patch, enabled=bool(cfg_get(settings, "backup.enabled", True)),
        )
        if self.presence.enabled:
            self.learn_agent.task_manager = self.task_manager
            self.fugu.task_manager = self.task_manager
        # 2026-09-23 — Trinity Connect (Aufgabe 3): Geräte/Apps auf Port 8766.
        # Hier nur konstruiert; Server-Start + Master-Token in main_async().
        self.link_manager = LinkManager(settings, on_chat=self.handle_connect_message)
        self.link_client = LinkClient(self.link_manager)
        self.connect = TrinityConnectService(
            settings,
            on_message=self.handle_connect_message,
            broadcast_fn=self.broadcast,
            link_manager=self.link_manager,
        )
        # Zieldatei 42 (2026-11-21): Entscheidungs-Akten in Entscheidungen/ — nur lokal, nur im Kontext Personal
        self.decision_records = DecisionRecords(settings, self.memory, self.router, context_fn=lambda: self.context)
        self.orchestrator.decision_records = self.decision_records
        # Zieldatei 40 (2026-11-21): Wissenszentrale — Quellen nur auf ausdrücklichen Wunsch, kein Einlesen beim Start
        self.knowledge = KnowledgeCenter(settings, self.memory.vault_path, context_fn=lambda: self.context)
        self.orchestrator.knowledge = self.knowledge
        self.learning = PersonalLearning(settings, self.memory, self.router, context_fn=lambda: self.context)
        self.orchestrator.learning = self.learning
        self.timeline = PersonalTimeline(settings, self.memory, goals=self.goal_agent, decisions=self.decision_records,
                                         learning=self.learning, context_fn=lambda: self.context)
        self.orchestrator.timeline = self.timeline
        for service in (self.goal_agent, self.decision_records, self.learning):
            service.version_hook = self.timeline.record
        self.knowledge_graph = KnowledgeGraph(settings, self.timeline)
        self.proactive_agent = ProactiveAgent(
            settings, self.budget_guard, memory_service=self.memory, goal_agent=self.goal_agent,
            decision_records=self.decision_records,
        )

        # Selbstentwicklung (Zieldatei Block 5) — self_dev.enabled=false
        # per Default, siehe settings.example.json. Services werden trotzdem
        # immer konstruiert (billig, kein Netzwerk-Call im Konstruktor) —
        # nur die tatsächliche Nutzung (Telegram-Polling, manueller Trigger,
        # Expiry-Sweep) ist gated, siehe main_async()/trigger_self_dev_cycle().
        # Kein automatischer 03:30-Job mehr (Nutzer-Anweisung 2026-09-08) —
        # Selbstentwicklung läuft ausschließlich auf Befehl.
        # Code-Spezialist (Opt-in: specialists.enabled + specialists.roles.code.enabled), lokal bleibt Fallback
        self.code_gen = CodeGenService(CodeSpecialistRouter(self.router, self.cloud, load_settings))
        self.self_test = SelfTestService(settings)
        self.git_workspace = GitWorkspaceService()
        # 2026-10-23: Trainingslager („Fordere dich heraus“) — Lauf im Sandkasten als eigener Prozess; seit 2026-10-25
        # prüft die Selbstentwicklung damit vor der Genehmigung, ob ein Vorschlag seinen Anlass behebt
        self.challenge = ChallengeService(settings)
        self.self_dev = SelfDevOrchestrator(
            settings, self.router, self.telegram, self.code_gen, self.self_test,
            self.git_workspace, self.broadcast, self.request_restart, challenge=self.challenge,
        )
        # Zwischenstand der Pipeline (Codegen, Tests, Genehmigung) für den TaskManager; zwischen zwei Schritten darf
        # der Nutzer pausieren oder abbrechen (presence_service: „Stopp die Selbstentwicklung“)
        self.self_dev.stage_fn = self._self_dev_stage
        # 2026-11-11 (Vorschlag 4): ohne Telegram wartet ein Vorschlag im Dashboard, wenn dort die Anmeldung steht
        from backend.dashboard import approvals as dashboard_approvals

        self.self_dev.dashboard_approvals = lambda: dashboard_approvals.available(self.settings)
        # Zieldatei 4.6 (2026-11-10): Zahlungen — Rückfrage per Telegram/HUD, Ziel-Budget, Meldung. Die Wege (x402,
        # Überweisung, Karte) hängen sich als executors an; ohne Weg wird nichts bezahlt.
        self.payments = payments_service.Payments(settings, telegram=self.telegram, broadcast=self.broadcast,
                                                  notice=self.notice, clear_notice=self.clear_notice)
        try:
            self.payments.recover_on_start()
        except Exception as exc:  # noqa: BLE001 — Regel 4: Trinity startet auch ohne lesbare Buchungen
            logger.warning("Wallet-Buchungen nach dem Start nicht geprüft: %s", exc)
        self.orchestrator.payments = self.payments           # Ziel-Budget aus dem Chat („… bis 10 € ausgeben“)
        # Plan-Schritt 4: Krypto-Wege (x402 gaslos, Überweisung mit Gas) und kostenpflichtige Quellen der Recherche
        self.payments.executors.update({"x402": crypto_pay.x402_executor(settings),
                                        "transfer": crypto_pay.transfer_executor(settings),
                                        "card": card_pay.card_executor(settings)})       # Plan-Schritt 6
        self.web_research_agent.web_search.on_payment_required = self._paid_source_offer
        # Zieldatei 11.6 (2026-11-10): Tageszyklus — arbeiten, Standby mit Herzschlag, schlafen (nur lokal)
        self.cycle = day_cycle.DayCycle(self, settings,
                                        sleeper=lambda abort: sleep_review.run(self, self.settings, abort))
        self.orchestrator.cycle = self.cycle
        self._hint_tally: tuple = (None, 0)       # 38.3: (Datum, proaktive Hinweise an diesem Tag)
        self.orchestrator.settings = settings
        self.wake_word = WakeWordService(settings, on_wake=self._on_manual_wake)

        # Phase 7.3 — Game Modus: siehe _enter_game_mode()/_exit_game_mode()
        # weiter unten und _game_mode_loop() ganz unten in dieser Datei.
        # threading.Event statt bool, weil sowohl der Voice-Loop-Thread als
        # auch der asyncio-Game-Modus-Task (über run_in_executor) drauf
        # zugreifen.
        self.game_mode = GameModeService(settings)
        self._game_mode_active = threading.Event()
        self.fugu.game_active = self._game_mode_active.is_set   # Deep Local wartet während eines Spiels (Zieldatei 60.3)

        # TrinityOS Builder — zweiter Modus im Haupt-HUD-Fenster (Zieldatei
        # Block 8, KERN; kein eigenes Electron-Fenster mehr, siehe
        # electron/renderer/app.js), Node-Graph via vis-network. Siehe
        # _graph_state_loop weiter unten. graph_state_active/_graph_wake
        # steuern den Broadcast-Zyklus (5s aktiv/60s idle, Zieldatei 8.3.12).
        self.graph_state = GraphStateService(self)
        self.builder_service = BuilderService(self)
        self.graph_state_active = False
        self._graph_wake = asyncio.Event()

        self.two_stage_enabled = cfg_get(settings, "response.two_stage_enabled", False)   # D.11: bleibt aus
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
        # Linie Z1 (2026-10-21): kein 0.5b mehr in der Ziel-Architektur — Standard ist das Hauptmodell.
        self.reflex_model = cfg_get(settings, "response.reflex_model", DEFAULT_PRIMARY_MODEL)

        # Beta 1.3: verständliche Systemmeldungen für die Oberfläche (siehe
        # notice()). _active_notices hält "klebende" Zustände (Ollama down,
        # Modell fehlt, kein Mikrofon), damit ein später verbundenes HUD sie
        # beim `hud_ready` nachgeliefert bekommt.
        self._notice_lock = threading.Lock()
        self._notice_last: dict[str, float] = {}
        self._active_notices: dict[str, dict] = {}
        # 2026-11-14 (Anhang E.7): der Verlauf der Meldungen liegt über Neustarts in memory/notices.json
        # (notice_store, max. 200) statt nur in dieser Sitzung; Präferenzen siehe _notice_prefs().
        self.notices_cfg: dict = dict(cfg_get(settings, "notices", {}) or {})
        # Beta 1.4: letzter Ollama-Gesundheitsstand (None = noch nicht geprüft)
        self.health: dict = {"ollama": None, "models": []}
        # Phase 11: letzter rag_status/learning_status-Broadcast (siehe
        # _rag_startup()/_rag_learning_loop()) — für Diagnose/Tests, ohne auf
        # den WebSocket-Broadcast selbst angewiesen zu sein.
        self.rag_status: dict = {"indexed": False, "chunks": 0, "files": 0}
        self.learning_status: dict = {"new_examples": 0, "total_interactions": 0, "last_run": None}
        self.local.on_event = self._on_backend_event
        self.llm.on_event = self._on_backend_event
        self.router.on_event = self._on_backend_event   # 2.3: lokaler Timeout -> "ich wechsle auf Claude"
        self.tts.on_event = self._on_backend_event      # 2.3: XTTS im CPU-Modus

        # Beta 2.1: Begrüßung beim ersten echten Start (einmalig, siehe
        # _send_onboarding). Der Zustand kommt aus settings.json
        # (`onboarding.completed`), nicht aus dem Speicher — überlebt Neustarts.
        self._onboarding_done = bool(cfg_get(settings, "onboarding.completed", False))
        self._onboarding_lock = threading.Lock()
        # Anhang D.8: Kurztour — läuft höchstens einmal gleichzeitig, wartet auf Züge des Nutzers
        self._tour_lock = threading.Lock()
        self._tour_running = False
        self._tour_wait: str | None = None
        self._tour_event = threading.Event()
        self._tour_cancel = threading.Event()
        # Ob das Dashboard tatsächlich gebunden werden konnte (für die
        # Fähigkeiten-Übersicht) — main_async()/_start_dashboard_server setzen es.
        self.dashboard_running = False
        self.dashboard_port = cfg_get(settings, "dashboard.port", 8080)
        # Marketplace Schritt 3a (ADR 0006 Punkt 1): für Health. main_async() und _start_dashboard_server setzen es.
        self.ws_token_active = True
        self.dashboard_local_reason = ""
        # Marketplace Schritt 3b (ADR 0006 Punkt 3): ohne Schlüssel K nur Stufe A; main_async() setzt den echten.
        self.confirm_gate = ConfirmGate(None)
        # Beta 2.1/2.2: Ansagen, die der Voice Loop zwischen zwei Zyklen spricht
        # (nie in das eigene offene Mikrofon hinein), und Wake-Word-Hinweis-Status.
        self._pending_speech: queue.Queue = queue.Queue()
        self._heard_speech = False
        self._wake_hint_shown = False
        self._calibration_lock = threading.Lock()  # nie zwei Messungen gleichzeitig
        # Anhang D.7: Mikrofon-Test im Setup — solange er läuft, hört der Voice Loop nicht mit
        self._mic_test_lock = threading.Lock()
        self._voice_test_active = threading.Event()
        # Anhang E.1 (Nutzer-Entscheidung 13.11.): Mikrofon und Stimme getrennt stumm, überlebt einen Neustart.
        # Bei stummem Mikrofon nimmt nur Win+J genau einmal auf (_push_to_talk).
        mute = audio_mute.load()
        self.mic_muted = mute["mic"]
        self.voice_muted = mute["voice"]
        self._push_to_talk = threading.Event()
        self._current_interrupt: threading.Event | None = None   # stop_speech beendet damit das laufende Sprechen
        # Beta 3.2/3.3: Modell-Label und Token-Zahl unter Trinitys Antworten. Code-Default AUS
        # (bestehende Instanzen ändern sich nicht), settings.example.json setzt beides auf true.
        self.show_model_label = bool(cfg_get(settings, "ui.show_model_label", False))
        self.show_token_count = bool(cfg_get(settings, "ui.show_token_count", False))
        # 2026-09-25 (Fugu): 👍/👎 unter Trinitys Antworten — jede Antwort trägt dann
        # eine turn_id, das Feedback wird zur stärksten Lernquelle des Routers.
        self.feedback_buttons = bool(cfg_get(settings, "ui.feedback_buttons", False))
        # Produktreife 5c (46.5): je Antwort nur Verweise auf ihre Grundlage, nur im Speicher (die letzten 50)
        self.answer_provenance = bool(cfg_get(settings, "ui.answer_provenance", False))
        self._provenance = provenance.ProvenanceStore()
        self.action_preview = bool(cfg_get(settings, "ui.action_preview", False))   # 5d (46.6)
        self._answer_tls = threading.local()  # Beschriftung der Antwort, die DIESER Thread zuletzt erzeugte
        # Vorschlag a (2026-11-16, Zieldatei 21.2 „History/Traces“): Modell, Schleuse, Dauer je Antwort — ohne Inhalte,
        # nur im Speicher (ein Neustart leert die Liste), Abfrage über traces_get
        self._answer_traces: deque = deque(maxlen=50)
        self._compress_lock = threading.Lock()   # höchstens eine Hintergrund-Kompression von HEUTE.md (2026-10-27)
        # Tagestest-Befund „latenz-kompression“ (2026-10-27, echt): alle 17 langsamen lokalen Züge (6–22 s bis zum
        # ersten Text) folgten direkt auf eine Kompression — sie belegte Ollama, als die nächste Frage kam. Jetzt wird sie
        # vorgemerkt und startet erst in einer Ruhepause (_compress_idle_loop); stauen sich zu viele Nachrichten an
        # (2 x memory.session_compress_after_messages), sofort — sonst gingen Merkposten erst spät ins Gedächtnis.
        self._compress_pending = False
        self._last_turn_done = 0.0
        self.compress_idle_seconds = float(cfg_get(settings, "memory.compress_idle_seconds", 10))
        # 2026-10-27 (Nutzer-Auftrag): Dateien im Chat. Die zuletzt angehängten bleiben `attachments.keep_turns`
        # Chat-Züge im Gespräch, damit Anschlussfragen zur Datei funktionieren (siehe attachments.py).
        self.attachment_settings = file_attachments.settings_for(settings)
        self._attachments = file_attachments.ActiveAttachments(self.attachment_settings["keep_turns"])
        # Tagestest-Befund „datei-fokus“ (2026-10-30): was zu früheren Dateien gesagt wurde, bleibt bei Fragen zur neuen
        # Datei aus [AKTIV] draußen (_local_file_answer)
        self._file_talk: list[str] = []
        self._earlier_file_talk: deque[str] = deque(maxlen=40)

        self.clients: set = set()
        self.state = "idle"
        self._text_turns = 0                       # laufende Chat-Züge (_handle_text_turn), Tagestest 2026-10-29
        self._text_turns_lock = threading.Lock()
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
        self.confirm_gate.forget(id(ws))
        self._workspace_clients.discard(ws)
        for key in [k for k in getattr(self, "_code_sessions", {}) if k[0] == id(ws)]:
            self._code_sessions.pop(key).cancel.set()   # Terminal zu: laufender Auftrag endet, Rückfragen = nein
        for pending in list(getattr(self, "_code_pending", {}).values()):
            if pending[2] == id(ws):
                pending[0].set()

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
            self._workspace_clients.discard(ws)

    def broadcast(self, message: dict) -> None:
        """Thread-sichere Broadcast-Methode — vom Voice-Loop-Thread aufrufbar."""
        if self._event_loop is None or self._event_loop.is_closed():
            return
        if message.get("type") in ("message", "system_notice") and message.get("role", "trinity") == "trinity" \
                and isinstance(message.get("text"), str):
            message = {**message, "text": self._for_address(message["text"])}
        coroutine = self._broadcast_async(message)
        try:
            asyncio.run_coroutine_threadsafe(coroutine, self._event_loop)
        except RuntimeError as exc:
            coroutine.close()      # sonst „coroutine … was never awaited“ (Ansage eines Workers nach dem Herunterfahren)
            logger.debug("Broadcast übersprungen (Event-Loop nicht bereit): %s", exc)

    async def _send_display_async(self, message: dict) -> None:
        payload = json.dumps(message, ensure_ascii=False)
        switch = self._workspace_switch(message)
        for ws in list(self._workspace_clients):
            try:
                await ws.send(payload)
                if switch and ws in self._workspace_clients:
                    await ws.send(switch)
            except Exception:  # noqa: BLE001 — Fenster weg
                self._workspace_clients.discard(ws)

    def _workspace_switch(self, message: dict) -> str | None:
        """Zieldatei Anhang E.6: zeigt Trinity ein eigenes 3D-Modell (.glb/.gltf), wechselt der Workspace
        angekündigt ins 3D-Modul. Der HUD bietet „Zurück“, der Chat bleibt. Abschaltbar über
        workspace.auto_switch."""
        data = message.get("data")
        if message.get("type") != "projection" or message.get("content_type") != "model_3d" \
                or not isinstance(data, dict) or not data.get("format") \
                or not cfg_get(self.settings, "workspace.auto_switch", True):
            return None
        self_optimize.log_event("workspace_module", module="3d", projection_id=message.get("projection_id"))
        title = str(message.get("title") or data.get("name") or "3D-Modell")[:120]
        return json.dumps({"type": "workspace_module", "module": "3d", "reason": f"Trinity zeigt ein 3D-Modell: {title}",
                           "projection_id": message.get("projection_id")}, ensure_ascii=False)

    def broadcast_display(self, message: dict) -> bool:
        """Builder Projection System (2026-10-29): Projektionen gehen nur an Fenster, die sich mit `workspace_ready`
        als Workspace angemeldet haben — die Shell bekommt die oft mehrere MB großen Bilder/Modelle nicht.
        Thread-sicher wie broadcast(). False, wenn kein Workspace offen ist."""
        if self._event_loop is None or not self._workspace_clients:
            return False
        try:
            asyncio.run_coroutine_threadsafe(self._send_display_async(message), self._event_loop)
            return True
        except RuntimeError as exc:
            logger.debug("Workspace-Nachricht übersprungen (Event-Loop nicht bereit): %s", exc)
            return False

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
        emitted = {"any": False}

        def _on_chunk(delta: str) -> None:
            if abandon_event is not None and abandon_event.is_set():
                return
            if delta:
                emitted["any"] = True
            self.broadcast({"type": "stream_chunk", "stream_id": stream_id, "text": delta, "done": False})

        def _reset_if_dirty() -> None:
            # B8 (2026-09-26): der ModelRouter ruft das vor jedem weiteren Versuch auf.
            # Scheiterte ein Modell MITTEN im Stream, leert die UI die Blase, statt die
            # Antwort des nächsten Modells an die alten Fragmente anzuhängen.
            if not emitted["any"] or (abandon_event is not None and abandon_event.is_set()):
                return
            emitted["any"] = False
            self.broadcast({"type": "stream_chunk", "stream_id": stream_id, "text": "", "reset": True, "done": False})

        _on_chunk.reset_if_dirty = _reset_if_dirty
        return _on_chunk

    def _broadcast_trinity_message(self, text: str, stream_id: str | None = None, meta: dict | None = None) -> None:
        msg = {"type": "message", "role": "trinity", "text": text}
        if stream_id:
            msg["stream_id"] = stream_id
        if meta:
            # Beta 3.2/3.3: nur die bekannten Beschriftungsfelder, nie beliebige Schlüssel
            msg.update({k: v for k, v in meta.items() if k in ANSWER_META_KEYS})
        self.broadcast(msg)

    def _answer_meta(self, source: str | None) -> dict:
        """Beta 3.2/3.3: Beschriftung für die Antwort, die DIESER Thread gerade vom Modell bekam:
        `model_label` ("qwen2.5:14b · lokal" / "claude-sonnet · API") und `tokens` (Länge der ANTWORT — real
        gemessen wirkte die Summe inkl. ~700 Tokens Gedächtnis-Kontext unter einer Ein-Satz-Antwort wie ein
        Fehler; die Eingabe steht als `tokens_in` im Tooltip). Leer, wenn beides ausgeschaltet ist oder kein Modell
        geantwortet hat (Fehlertext, Orchestrator). Die Zahlen kommen aus dem Thread-Speicher der
        Dienste — der Rückgabewert von ModelRouter.ask() bleibt unverändert."""
        if not (self.show_model_label or self.show_token_count):
            return {}
        try:
            cloud_model = ""
            if isinstance(source, str) and source.startswith("ollama-"):
                usage = self.local.last_usage()
            elif source == "claude":
                usage = self.llm.last_usage()
            elif isinstance(source, str) and source.startswith("cloud-"):
                usage = self.cloud.last_usage()
                cloud_model = (usage or {}).get("model", "")
            else:
                return {}
            meta: dict = {}
            label = user_messages.model_label(source, getattr(self.llm, "model", ""), cloud_model)
            if self.show_model_label and label:
                meta["model_label"] = label
            if self.show_token_count and usage:
                answer_tokens = int(usage.get("output", 0))
                if answer_tokens > 0:
                    meta.update(tokens=answer_tokens, tokens_in=int(usage.get("input", 0)))
            return meta
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Beschriftung darf nie eine Antwort verhindern
            logger.debug("Antwort-Beschriftung fehlgeschlagen: %s", exc)
            return {}

    def _record_trace(self, intent: str, result: dict, started: float, turn_id: str | None = None) -> None:
        """Vorschlag a: ein Trace je Antwort — Zeit, Absicht, Modell, Weg, Entscheid der Datenschleuse, Dauer.
        Nie Frage oder Antwort. Der Schleusen-Entscheid wird nur gelesen (Regel ⑦: data_gate.py bleibt unberührt):
        eine Cloud-Antwort gibt es nur, wenn die Schleuse sie durchließ; Einzelheiten stehen in ihrem eigenen Log."""
        try:
            if not cfg_get(self.settings, "ui.answer_traces", True):
                return
            label, where, gate = self._answer_route(intent, result)
            self._answer_traces.append({
                "at": datetime.now().strftime("%H:%M:%S"), "intent": str(intent or "chat"), "model": label,
                "where": where, "gate": gate, "ms": round((time.monotonic() - started) * 1000),
                **({"turn_id": turn_id} if turn_id else {}),
            })
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein Trace darf nie eine Antwort verhindern
            logger.debug("Antwort-Trace fehlgeschlagen: %s", exc)

    def _answer_route(self, intent: str, result: dict) -> tuple[str | None, str, str]:
        """Modell-Beschriftung, Weg und Schleusen-Entscheid einer Antwort (Trace und Grundlage)."""
        from backend.services.data_gate import DataGate

        source = result.get("source")
        cloud_model = ""
        if isinstance(source, str) and source.startswith("cloud-"):
            cloud_model = (self.cloud.last_usage() or {}).get("model", "")
        label = user_messages.model_label(source, getattr(self.llm, "model", ""), cloud_model)
        if isinstance(source, str) and source.startswith("ollama-"):
            return label, "lokal", "lokal, nichts gesendet"
        if source == "claude" or (isinstance(source, str) and source.startswith("cloud-")):
            gate = (f"durchgelassen, bereinigt nach Regel „{DataGate.policy_for(intent)}“"
                    if cfg_get(self.settings, "data_gate.enabled", True) else "gesendet (Schleuse aus)")
            return label, "cloud", gate
        label = "Rechnung" if result.get("computed") else ("Fehlertext" if source == "fallback" else None)
        return label, "ohne", "nichts gesendet"

    def _mark_turn(self, meta: dict) -> None:
        """turn_id für 👍/👎 (ui.feedback_buttons) und/oder die Grundlage (ui.answer_provenance)."""
        if not (self.feedback_buttons or self.answer_provenance):
            return
        meta["turn_id"] = uuid.uuid4().hex[:12]
        flags = {"turn_id": meta["turn_id"]}
        if self.feedback_buttons:
            flags["feedback"] = True
        if self.answer_provenance:
            flags["basis"] = True
        self._answer_tls.meta = {**(self._answer_tls.meta or {}), **flags}

    def _record_basis(self, intent: str, result: dict, turn_id: str | None, documents: list | None = None) -> None:
        """5c (46.5): die Verweise dieser Antwort merken — nie Inhalte, nie ein Absturz deswegen."""
        if not (self.answer_provenance and turn_id):
            return
        try:
            label, where, _gate = self._answer_route(intent, result)
            self._provenance.put(turn_id, provenance.entry(intent, label, where, result, documents))
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Grundlage nicht gemerkt: %s", exc)

    def _take_answer_meta(self) -> dict:
        """Holt (und leert) die Beschriftung der zuletzt in DIESEM Thread erzeugten Antwort."""
        meta = getattr(self._answer_tls, "meta", None) or {}
        self._answer_tls.meta = {}
        return meta

    def notify(self, text: str, level: str = "info") -> None:
        """
        HUD-Benachrichtigung (TrinityOS Shell zeigt das als Overlay statt
        eines Windows-Toasts, siehe CLAUDE.md "TrinityOS Shell"). `level`:
        info | warning | critical | ok. Rein visuell — ersetzt nicht das
        gesprochene Wort, ProactiveAgent/BudgetGuard rufen das zusätzlich
        zum Sprechen auf.
        """
        self.broadcast({"type": "notify", "text": text, "level": level})

    # ------------------------------------------------------------------
    # Beta 1.3 — verständliche Systemmeldungen (kein Stack-Trace, kein Code)
    # ------------------------------------------------------------------
    def announce_startup_problems(self) -> None:
        """Meldet dem Nutzer im Chat, was beim Start schiefging und sonst still bliebe. Aktuell: eine von Hand
        beschädigte settings.json (Tippfehler) — Trinity liefe sonst kommentarlos mit den Beispielwerten.
        Klebend, damit auch ein später verbundenes Fenster die Meldung bekommt."""
        if settings_file_is_invalid():
            self.notice("settings_invalid", user_messages.SETTINGS_INVALID, level="error", sticky=True, min_interval=0)
        # Schritt 21 (27.6): lief das letzte Update durch? Klebend, weil beim Start noch kein Fenster verbunden ist
        from backend.services import updater

        try:
            self._update_outcome = updater.settle_pending()
        except Exception as exc:  # noqa: BLE001 — Regel 4: der Start hängt nie an der Update-Marke
            logger.warning("Update-Marke unlesbar: %s", exc)
            self._update_outcome = None
        if self._update_outcome and self._update_outcome["ok"]:
            self.notice("update_installed", self._update_outcome["message"], sticky=True, min_interval=0)
        elif self._update_outcome:
            self.notice("update_failed", self._update_outcome["message"], level="warning", sticky=True, min_interval=0)

    def has_claude(self) -> bool:
        """True nur wenn Claude WIRKLICH nutzbar ist (echter Key, SDK da).
        Meldungen dürfen nie einen Claude-Fallback behaupten, den es nicht gibt."""
        return bool(getattr(self.llm, "configured", False))

    def _notice_prefs(self) -> dict:
        """E.7: ab welcher Priorität eine Meldung im Chat erscheint und ab welcher sie an Telegram geht (Standard aus)."""
        cfg = self.notices_cfg
        show = cfg.get("min_priority")
        forward = cfg.get("telegram_priority")
        return {"min_priority": show if show in notice_store.PRIORITIES else "niedrig",
                "telegram_priority": forward if forward in notice_store.TELEGRAM_CHOICES else "aus"}

    def _forward_notice(self, entry: dict) -> None:
        """Leitet eine Meldung als reinen Text an Telegram weiter, wenn der Nutzer das ab dieser Priorität will.
        Freigaben und Ziel-Vorschläge nie: Zahlungen und Ziele schicken selbst mit Knöpfen (Ziele mit Ruhezeiten) —
        eine Kopie ohne Knopf hilft nicht. Proaktive Hinweise (38) nie: sie bleiben in Chat, HUD und Stimme."""
        threshold = self._notice_prefs()["telegram_priority"]
        if threshold == "aus" or notice_store.rank(entry["priority"]) < notice_store.rank(threshold) \
                or entry["category"] in ("freigabe", "ziel", "hinweis") or not getattr(self.telegram, "configured", False):
            return
        text = f"Trinity · {notice_store.CATEGORY_LABELS[entry['category']]}: {entry['text']}"

        def send() -> None:
            try:
                self.telegram.send_message_sync(text)
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.debug("Meldung nicht an Telegram weitergeleitet: %s", exc)
        threading.Thread(target=send, name="notice-telegram", daemon=True).start()

    def log_event(self, code: str, text: str, level: str = "info", priority: str | None = None, **extra) -> dict:
        """E.7: Ereignis ohne eigene Chat-Meldung (Aufgabe fertig, Ziel-Vorschlag) — landet im Verlauf, in der
        Activity-Liste und im Meldungen-Panel. `extra`: category/reason/basis/expires/bundle (notice_store.add, 38.3)."""
        entry = notice_store.add(text, level=level, code=code, priority=priority, **extra)
        self.broadcast({"type": "notice_logged", "entry": entry})
        self._forward_notice(entry)
        return entry

    def notice(
        self, code: str, text: str, level: str = "info", action: str | None = None,
        sticky: bool = False, min_interval: float = 60.0, choices: list | None = None,
        priority: str | None = None,
    ) -> bool:
        """Sichtbare Systemmeldung im Chat (`type: system_notice`, siehe
        electron/renderer/app.js). Getrennt vom Trinity-Chat-Text: kein
        Transkript-Eintrag, kein Sprechen. `code` identifiziert die Meldung —
        gleiche Meldungen werden höchstens alle `min_interval` Sekunden
        wiederholt (kein Spam, wenn z.B. jede Anfrage dieselbe Ursache hat).
        `sticky=True`: Zustand bleibt aktiv, bis clear_notice(code) ihn
        aufhebt, und wird später verbundenen Clients nachgeliefert.
        Gibt True zurück, wenn die Meldung tatsächlich gesendet wurde.
        E.7: `priority` (niedrig/normal/hoch, sonst aus der Stufe). Unter der Mindeststufe kommt die Meldung
        `quiet` — nur Verlauf und Activity, kein Chat-Eintrag. Rückfragen und Meldungen mit Knopf sind nie leise:
        eine Präferenz darf keine Freigabe verstecken."""
        now = time.monotonic()
        with self._notice_lock:
            last = self._notice_last.get(code)
            if last is not None and now - last < min_interval:
                return False
            self._notice_last[code] = now
        message = {"type": "system_notice", "code": code, "level": level, "text": text}
        if action:
            message["action"] = action
        if choices:
            # 4.6: Knöpfe einer Rückfrage (Zahlung, Budget) — das HUD kennt nur diese Typen (app.js NOTICE_CHOICE_TYPES)
            message["choices"] = [c for c in choices if isinstance(c, dict)
                                   and c.get("type") in ("payment_decide", "budget_decide")]
        entry = notice_store.add(text, level=level, code=code,
                                 priority=priority or notice_store.priority_for(level, bool(message.get("choices"))))
        message.update(priority=entry["priority"], category=entry["category"], timestamp=entry["timestamp"])
        # 27.7: fester Fehlercode mit Lösungshinweis, Bestätigungen und Rückfragen haben keinen
        known = error_codes.lookup(code) if self.notices_cfg.get("error_codes", True) else None
        if known:
            message["error_code"], message["fix"] = known
        if not message.get("choices") and not action \
                and notice_store.rank(entry["priority"]) < notice_store.rank(self._notice_prefs()["min_priority"]):
            message["quiet"] = True
        if sticky:
            with self._notice_lock:
                self._active_notices[code] = message
        logger.info("Hinweis an die Oberfläche [%s/%s]: %s", code, level, text)
        self.broadcast(message)
        self._forward_notice(entry)
        return True

    def clear_notice(self, code: str) -> bool:
        """Hebt eine klebende Meldung auf (Ursache behoben). True wenn sie aktiv war."""
        with self._notice_lock:
            existed = self._active_notices.pop(code, None) is not None
            self._notice_last.pop(code, None)
        if existed:
            self.broadcast({"type": "system_notice_clear", "code": code})
        return existed

    def _on_backend_event(self, code: str, **details) -> None:
        """Callback für LocalLLMService/LLMService (`on_event`). Hier landen
        technische Ereignisse und werden zu einer verständlichen Meldung."""
        available_gb = float(details.get("available_gb") or 0.0)
        if code == "ram_low":
            # 1.6: unter 4 GB frei -> XTTS vorübergehend auf CPU + Meldung
            self.tts.force_cpu()
            self.notice("ram_low", user_messages.ram_low(available_gb), level="warning", min_interval=300)
        elif code == "ram_critical":
            self.notice(
                "ram_critical", user_messages.ram_critical(available_gb, self.has_claude()),
                level="warning", min_interval=120,
            )
        elif code == "api_key_invalid":
            self.notice(
                "api_key_invalid", user_messages.API_KEY_INVALID, level="error",
                action=user_messages.ACTION_OPEN_SETUP, min_interval=600,
            )
        elif code == "local_timeout":
            # 2.3: "Das lokale Modell braucht länger als erwartet — ich wechsle auf Claude."
            self.notice(
                "local_timeout", user_messages.local_timeout(details.get("next", "none")),
                level="info", min_interval=120,
            )
        elif code == "tts_slow":
            # 2.3: XTTS auf dem Prozessor — Text steht schon im Chat, nur die Stimme braucht.
            self.notice("tts_slow", user_messages.TTS_SLOW, level="info", min_interval=3600)
        elif code == "budget_exhausted":
            # 2.3: Tageslimit für Claude erreicht — ab jetzt nur noch lokal.
            self.notice("budget_exhausted", user_messages.BUDGET_EXHAUSTED, level="info", min_interval=6 * 3600)

    def apply_ollama_health(self, health: dict) -> None:
        """Beta 1.4: wertet einen LocalLLMService.health()-Schnappschuss aus.
        Zustandsbasiert statt zeitbasiert: eine Meldung erscheint beim
        WECHSEL in den Problemzustand und verschwindet, wenn er behoben ist —
        ohne Neustart. Fragen laufen weiter immer erst gegen Ollama (ein
        einzelner verpasster Check schaltet nichts ab), das hier ist Status
        und Meldung."""
        if not health.get("enabled"):
            return
        reachable = bool(health.get("reachable"))
        models = list(health.get("models") or [])
        self.health = {"ollama": reachable, "models": models}

        if not reachable:
            if "ollama_down" not in self._active_notices:
                logger.warning("Ollama nicht erreichbar (%s) — lokale Modelle deaktiviert", self.local.base_url)
                self.notice(
                    "ollama_down", user_messages.ollama_down(self.has_claude(), self.ollama_repair.installed()),
                    level="warning", sticky=True, min_interval=0,
                )
            return

        if self.clear_notice("ollama_down"):
            logger.info("Ollama ist wieder erreichbar — lokale Modelle aktiv")
            self.notice("ollama_back", user_messages.ollama_back(), level="ok", min_interval=0)

        primary = self.router.primary_model
        if model_installed(primary, models):
            self.clear_notice("model_missing")
            self._warm_up_once(primary)
        elif "model_missing" not in self._active_notices:
            logger.warning("Ollama-Modell '%s' nicht gefunden — bitte `ollama pull %s` ausführen", primary, primary)
            self.notice(
                "model_missing", user_messages.model_missing(primary),
                level="warning", sticky=True, min_interval=0,
            )

    def _warm_up_once(self, model: str) -> None:
        """Fähigkeiten-Test 2026-10-28 (echt): die erste Frage nach dem Start traf ein kaltes Modell — Jev (3 s Frist)
        schwieg, „Wie viele Planeten hat unser Sonnensystem?“ blieb deshalb lokal und kam falsch. Einmal je Start im
        Hintergrund vorwärmen, nie während eines Spiels; abschaltbar mit `local_llm.warm_up_on_start` (Regel 9)."""
        if getattr(self, "_warmed_up", False) or not getattr(self.local, "enabled", False) \
                or not cfg_get(self.settings, "local_llm.warm_up_on_start", True):
            return
        self._warmed_up = True
        if self._game_mode_active.is_set():
            return

        def run() -> None:
            try:
                if self.game_mode.enabled and self.game_mode.check() is not None:
                    return                      # ein Spiel läuft — der Spielmodus wärmt nach dem Spiel selbst vor
            except Exception:  # noqa: BLE001 — Regel 4: dann eben ohne Spiel-Prüfung
                pass
            self._schedule_broadcast({
                "type": "startup_progress",
                "stage": "llm_warmup",
                "progress_pct": 40,
                "message": f"Lade lokales Modell {model} …",
            })
            ok = self.local.warm_up(model)
            self._schedule_broadcast({
                "type": "startup_progress",
                "stage": "llm_warmup",
                "progress_pct": 100 if ok else 0,
                "message": f"Modell {model} bereit." if ok else f"Modell {model} wird bei Bedarf geladen.",
            })

        threading.Thread(target=run, name="warmup", daemon=True).start()

    def request_restart(self, reason: str, notify_text: str | None = None) -> None:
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
        # Rundgang D.9.1 (2026-11-09): nach „Fertig“ im Setup verbindet sich das HUD noch mit DIESEM Prozess —
        # Begrüßung und Kurztour gehören dem neuen (siehe _send_onboarding)
        self._restart_pending = True
        try:
            self.notify(
                notify_text or "Trinity deployt eine genehmigte Änderung und startet kurz neu…", level="info"
            )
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
    def request_shutdown(self) -> None:
        def _exit():
            time.sleep(0.5)
            try:
                self.telegram.stop_polling()
            except Exception:  # noqa: BLE001 — Regel 4: das Ende geht vor
                pass
            logging.getLogger("trinity.main").info("Backend beendet (shutdown)")
            logging.shutdown()
            os._exit(0)

        threading.Thread(target=_exit, name="shutdown", daemon=True).start()

    def _reply_language(self, text: str) -> str:
        """Sprache der Antwort: bei Gesprochenem die von faster-whisper erkannte, sonst aus dem Text."""
        # 2026-11-12: die in Settings → Sprachen gewählten (stt.languages), nicht mehr nur Deutsch/Englisch
        allowed = [code for code in getattr(self.stt, "languages", language.DEFAULT_LANGUAGES) if code in language.NAMES]
        heard = getattr(self, "_heard_language", None)
        if heard and heard[0] == text and heard[1] in (allowed or language.DEFAULT_LANGUAGES):
            return heard[1]
        # Live-Test 2026-10-27 (echt): „Why?“, „And dogs?“, „Thanks!“ mitten im englischen Gespräch bekamen deutsche
        # Antworten — zu kurz für die Erkennung. Unklar heißt jetzt: die Sprache des laufenden Gesprächs.
        detected = language.detect_among(text, allowed, default=getattr(self, "_conversation_language", language.GERMAN))
        return language.ENGLISH if detected == language.GERMAN and is_english_command(text) else detected

    def handle_user_text(self, text: str, task_type: str = "chat", on_chunk=None) -> dict:
        """`on_chunk` (Block A1): None (Standard, unverändert) oder ein
        Callable[[str], None] — siehe ModelRouter.ask()/_run_two_stage_turn()
        für die Streaming-Verdrahtung. WICHTIG (anders als vorher): ist
        `on_chunk` gesetzt, broadcastet dieser Aufruf schon WÄHREND der
        Generierung (über den Callback), nicht erst wenn diese Methode
        zurückkehrt — ein Aufrufer, der das Ergebnis danach verwirft (siehe
        `_make_stream_broadcaster` abandon_event), muss das selbst abfangen."""
        started = time.monotonic()                          # Vorschlag a: Dauer im Antwort-Trace
        self._wake_cycle()                                  # 11.6: jede Eingabe weckt aus Standby oder Schlaf
        if task_type in ("research", "complex") and fast_local_reason(text) in (
                "persoenlich", "pronomen", "gedaechtnis", "trinity", "lang", "anschluss"):
            # S2 mit Groq (2026-10-22, echt): "Was weißt du über meine Hobbys?" gilt dem Stichwort nach als Recherche,
            # die llm_routing (hybrid) zuerst in die Cloud schickt — ohne Gedächtnis kam eine Lexikon-Antwort über
            # Hobbys. Gemeint ist das Gedächtnis: wie jede Frage über den Nutzer lokal. Live-Test 2026-10-27 (echt):
            # eine lange persönliche Nachricht (309 Zeichen, „mein Schreibtisch … mein Postfach“) wurde „complex“ und
            # ging über die Cloud-Kette an Groq — lange Nachrichten und Anschlussfragen bleiben lokal wie beim Schnellweg.
            task_type = "default"
        result = self._prompt_request_answer(text) or self._live_data_answer(text) or self._past_event_answer(text) \
            or self._self_fact_answer(text)
        if result is None:
            result = self._followup_math(text)
        if result is None:
            result = self._deep_result_answer(text)
        if result is None:
            result = self._fast_answer(text, task_type)
        if result is None:
            result = self._local_answer(text, task_type, on_chunk)
        if result.get("source") != "fallback" and _foreign_run(str(result.get("text") or "")):
            cut = _cut_foreign_script(text, result["text"])
            if not cut:
                # Fähigkeiten-Test 2026-10-28 (echt): „Unser Sonnensystem hat insgesamt neun行星。请纠正…“ — kein ganzer
                # Satz davor, die Stimme hätte das Chinesische vorgelesen. Einmal mit dem Rückfallmodell (llm_routing.
                # decision, llama3.1:8b), sonst ehrlich statt vorlesen.
                logger.info("Antwort sofort im Chinesischen — zweiter Versuch mit dem Rückfallmodell: %r",
                            result["text"][:80])
                retry = self._local_answer(text, "decision")
                cut = "" if retry.get("source") == "fallback" else _cut_foreign_script(text, str(retry.get("text") or ""))
                if cut:
                    result = retry
                else:
                    cut = user_messages.FOREIGN_SCRIPT_ANSWER
                    if self._reply_language(text) == language.ENGLISH:
                        cut = user_messages.to_english(cut)
            if cut != result["text"]:
                logger.info("Antwort wechselte ins Chinesische — gekürzt: %r", result["text"][len(cut):][:80])
                result = {**result, "text": cut}
        # 2026-10-29: erst NACH dem Chinesisch-Schritt — dessen zweiter Versuch (llama3.1:8b) brachte sonst ein rohes
        # <break time="300ms"/> mit (lange Sitzung a05, Nachmittag)
        if result.get("source") != "fallback" and _SSML_BREAK_RE.search(str(result.get("text") or "")):
            result = {**result, "text": _SSML_BREAK_RE.sub(" ", result["text"]).strip()}
        if (result.get("source") != "fallback" and _EN_THOUSANDS_RE.search(str(result.get("text") or ""))
                and self._reply_language(text) != language.ENGLISH):
            result = {**result, "text": _EN_THOUSANDS_RE.sub(lambda m: m.group(0).replace(",", "."), result["text"])}
        if result.get("source") != "fallback" and _FACT_PREFIX_RE.match(str(result.get("text") or "")):
            # Tagestest Tag 0 (2026-10-27, echt): „Fakt: Ich kenne deine vergangenen Mahlzeiten nicht …“ — das Modell
            # übernahm die Kontext-Überschrift [FAKTEN …] als Vorspann, und die Stimme las ihn vor
            result = {**result, "text": _FACT_PREFIX_RE.sub("", result["text"], count=1)}
        if result.get("source") != "fallback" and _fix_homoglyphs(str(result.get("text") or "")) != result.get("text"):
            logger.info("Kyrillische Doppelgänger in lateinischen Wörtern ersetzt: %r", str(result["text"])[:80])
            result = {**result, "text": _fix_homoglyphs(str(result["text"]))}
        if result.get("source") != "fallback":
            unleaked = _cut_prompt_leak(str(result.get("text") or ""))
            if unleaked != result.get("text"):
                logger.info("Antwort enthielt die eigene Anweisung — gekürzt: %r", result["text"][:120])
                if not unleaked:
                    unleaked = user_messages.ANSWER_GARBLED
                    if self._reply_language(text) == language.ENGLISH:
                        unleaked = user_messages.to_english(unleaked)
                result = {**result, "text": unleaked}
        result = self._guard_identity_leak(text, result)
        if result.get("source") != "fallback" and claims_self_dev_action(result.get("text", "")):
            # 2026-10-23 (echt im Log): das Chat-Modell behauptete „Ich starte den Selbst-Optimierungszyklus“, ohne dass
            # etwas lief — starten kann nur der self_dev-Befehl. Gestreamter Text wird von der Endfassung ersetzt.
            logger.info("Chat-Antwort behauptete eine laufende Selbstentwicklung — ersetzt: %r", result["text"][:120])
            reply = user_messages.SELF_DEV_ONLY_ON_COMMAND
            if self._reply_language(text) == language.ENGLISH:
                reply = user_messages.to_english(reply)
            result = {**result, "text": reply}
        if text == getattr(self, "_windows_fallback_text", None) and result.get("source") != "fallback" \
                and claims_pc_action(result.get("text", "")):
            # Trainingslager 2026-10-27 (echt): „Öffne die Einstellungen“ -> Gespräch -> „Ich öffne die Einstellungen.“
            # Ausgeführt war nichts — dann wie vorher ehrlich sagen, dass der Befehl nicht geht.
            logger.info("Gesprächs-Rückfall behauptete eine PC-Aktion — ersetzt: %r", result["text"][:120])
            reply = WINDOWS_NO_TARGET
            if self._reply_language(text) == language.ENGLISH:
                reply = user_messages.to_english(reply)
            result = {**result, "text": reply}
        if result.get("source") != "fallback":
            # Groq-Antworten (fast) sind kurz genug — eine lokale Kürzung kostete dort mehr Zeit als die Antwort selbst
            spoken = self._spoken_style(text, str(result.get("text") or ""), shorten=not result.get("fast"))
            if spoken != result.get("text"):
                result = {**result, "text": spoken}
        self._answer_tls.meta = self._answer_meta(result.get("source"))  # 3.2/3.3, solange die Zahlen dieses Threads frisch sind
        if result.get("source") == "fallback":
            result = self._explain_fallback(result)
        else:
            self._note_local_fallback(result)
        if junior.enabled(self.settings) and junior.self_harm_signal(text):
            # 8.4: Hilfsangebote hängt der Code an. Keine Meldung an die Eltern (Nutzer-Entscheidung 2026-11-07).
            result = {**result, "text": junior.with_help(result.get("text"), self._reply_language(text) == language.ENGLISH,
                                                         fallback=result.get("source") == "fallback")}

        # Jev/Fugu (2026-09-25): die RoutingDecision dieser Antwort (welches Modell,
        # warum, was der gelernte Router gewollt hätte, Latenz) ist das Trainings-
        # material des Fugu-Routers. turn_id verknüpft 👍/👎 mit genau dieser Antwort.
        meta: dict = {}
        last_decision = getattr(self.router, "last_decision", None)
        # Groq-Antworten haben keine RoutingDecision dieses Turns — die alte des vorigen Turns hielte Fugu sonst
        # für ein gescheitertes lokales Modell
        decision = last_decision() if callable(last_decision) and not (
            result.get("fast") or result.get("computed")) else None
        if isinstance(decision, RoutingDecision):
            meta["routing"] = decision.model_dump()
        if result.get("source") != "fallback":
            self._mark_turn(meta)
        self._record_trace(task_type, result, started, meta.get("turn_id"))
        self._record_basis(task_type, result, meta.get("turn_id"))
        result = {k: v for k, v in result.items() if k != "basis"}
        if meta:
            self_optimize.log_interaction(text, result["text"], intent=task_type, source=result["source"], meta=meta)
        else:
            self_optimize.log_interaction(text, result["text"], intent=task_type, source=result["source"])
        self.memory.log_message("user", text)
        if result.get("source") != "fallback":
            # Hat kein Modell geantwortet, ist `text` eine Fehlererklärung (Ollama aus, kein Key, ...) und keine
            # Aussage Trinitys. Im Sitzungsverlauf stünde sie später als Gesprächsinhalt im Kontext, und das
            # Modell plapperte sie nach ("Ollama läuft nicht ..."), obwohl Ollama längst wieder läuft.
            self.memory.log_message("trinity", result["text"])
        self._compress_later()
        return result

    def _compress_later(self) -> None:
        """Vergleichslauf 2026-10-27 (echt): die Kompression von HEUTE.md lief synchron am Ende des Zuges — die
        gesprochene Antwort wartete bis zu 25 s darauf. Jetzt vorgemerkt für die nächste Ruhepause; stauen sich zu
        viele Nachrichten an, sofort im Hintergrund."""
        self._compress_pending = True
        self._last_turn_done = time.monotonic()
        try:
            backlog = int(self.memory.pending_message_count())
            limit = 2 * int(getattr(self.memory, "compress_after", 10) or 10)
            if backlog >= limit:
                self._start_compression()
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Zusammenfassung darf nie einen Zug aufhalten
            logger.debug("Kompression nicht vorgezogen: %s", exc)

    def maybe_compress_when_idle(self) -> bool:
        """Von _compress_idle_loop: steht eine Kompression an und war lange genug Ruhe, jetzt im Hintergrund starten."""
        if not self._compress_pending or self.state in ("thinking", "speaking"):
            return False
        if time.monotonic() - self._last_turn_done < self.compress_idle_seconds:
            return False
        return self._start_compression()

    def _start_compression(self) -> bool:
        if not self._compress_lock.acquire(blocking=False):
            return False
        self._compress_pending = False

        file_texts = self._file_talk_texts()

        def _run() -> None:
            try:
                self.memory.maybe_compress_session(model_router=self.router, file_texts=file_texts)
            except Exception as exc:  # noqa: BLE001 — Regel 4: eine Zusammenfassung darf nie etwas kippen
                logger.warning("Sitzung konnte nicht zusammengefasst werden: %s", exc)
            finally:
                self._compress_lock.release()

        threading.Thread(target=_run, name="memory-compress", daemon=True).start()
        return True

    def _local_answer(self, text: str, task_type: str, on_chunk=None) -> dict:
        """Der lokale Weg mit vollem Gedächtnis-Kontext (identity, Fakten, Sitzung, Skills)."""
        context = self.memory.get_context(current_message=text, model_router=self.router,
                                          file_texts=self._file_talk_texts(), hide_file_talk=asks_about_the_user(text),
                                          context_id=self.context, confidential_ok=True)   # 57.4: nur Fakten des Kontexts
        system_prompt = context["combined"] or SYSTEM_PROMPT_DEFAULT
        # Learn Mode (2026-09-23): passt die Frage zu einem gelernten Skill (oder
        # ist einer im Skills-Panel aktiviert), kommt dessen Wissen als eigener
        # Block dazu. Ohne gelernte Skills: kein zusätzlicher Aufwand.
        skill_block = self.router.skill_context_for(text)
        if isinstance(skill_block, str) and skill_block:
            system_prompt = f"{system_prompt}\n\n{skill_block}"
        profile = self._extension_profile()
        if profile:
            system_prompt = f"{system_prompt}\n\n{profile}"       # 2026-11-07: Verhaltens-Erweiterung, nie statt identity
        junior_rules = junior.prompt_block(self.settings)
        if junior_rules:
            system_prompt = f"{system_prompt}\n\n{junior_rules}"   # 2026-11-12 (8.4): nach dem Profil, geht ihm vor
        system_prompt += VOICE_STYLE_INSTRUCTION + honesty_instruction() + self._style_reminder()
        reply_lang = self._reply_language(text)
        english = reply_lang == language.ENGLISH
        system_prompt += language.reply_instruction(reply_lang)       # 2026-10-22 Englisch, 2026-11-12 jede gewählte
        presence = getattr(self, "presence", None)
        if presence is not None:
            # 2026-10-31: läuft etwas im Hintergrund, kennt Trinity den Stand (sonst leer)
            system_prompt += presence.context_block(english)
        system_prompt += self._followup_reference(text)

        kwargs = {"task_type": task_type}
        if on_chunk is not None:
            kwargs["on_chunk"] = on_chunk
        if context.get("confidential") and cfg_get(self.settings, "data_gate.conversation_memory", False):
            kwargs["local_only"] = True   # 36.6: ein vertraulicher Fakt im Kontext geht nie zu einem Cloud-Rückfall
        with interactive_turn():  # 2.3: Timeouts dieser (vom Nutzer gestellten) Anfrage sichtbar machen
            result = self.router.ask(system_prompt, [{"role": "user", "content": text}], **kwargs)
        return _with_basis(result, context)

    def _followup_reference(self, text: str) -> str:
        """Tagestest-Befund „anschluss-ohne-signalwort“ (27.–31.10., echt): „Wie alt ist er geworden?“ nach Einstein ->
        „Jonas wird nächsten Dienstag acht“ (der Neffe aus den Merkposten), „In welcher Stadt wurde er geboren?“ nach
        Beethoven -> „von wem sprichst du?“. Der Verlauf stand in [AKTIV], danach ~1.000 Zeichen Regeln — das 7B griff
        daneben. Bei Anschlussfragen steht der letzte Wortwechsel deshalb noch einmal ganz am Ende (System-Prompt: die
        Datenschleuse ersetzt ihn bei einem Cloud-Rückfall, der Verlauf geht nie hinaus). `response.followup_reference`."""
        if not cfg_get(self.settings, "response.followup_reference", True) or fast_local_reason(text) != "anschluss":
            return ""
        try:
            question, reply = self.memory.last_exchange()
        except Exception:  # noqa: BLE001 — Regel 4: dann ohne Bezug wie bisher
            return ""
        if not question or not reply:
            return ""
        question = " ".join(question.split("\n📎", 1)[0].split())[:FOLLOWUP_REFERENCE_CHARS]
        reply = " ".join(str(reply).split())[:FOLLOWUP_REFERENCE_CHARS * 2]
        return (f"\n\n[BEZUG — die Nachricht schließt an den letzten Wortwechsel an. Nutzer: „{question}“ — du: "
                f"„{reply}“. „er“, „sie“, „das“, „ein Beispiel“ oder „genauer“ meinen genau dieses Thema. "
                # d09 (31.10., echt): „Gibt es das auch als Hörbuch?“ -> „Ja, bei Audible …“ (ungeprüft)
                "Ob es dazu ein Hörbuch, einen Film, eine Ausgabe oder einen Preis gibt, sagst du nur, wenn du es "
                "sicher weißt — sonst sag ehrlich, dass du es nicht weißt.]")

    def _spoken_style(self, question: str, answer: str, shorten: bool = True) -> str:
        """Tagestest-Befund „stil-floskeln-listen“: Floskeln am Rand weg (strip_fillers), und eine Antwort über
        `response.spoken_max_words` Wörter (Standard 70, 0 = aus) auf eine Frage, die nicht ausdrücklich Details,
        Schritte oder eine Liste will, kürzt das lokale Modell auf höchstens drei Sätze. Code bleibt unverändert;
        scheitert das Kürzen, bleibt die Antwort wie sie war (Regel 4)."""
        if "```" in answer:
            return answer
        answer = strip_fillers(answer) if cfg_get(self.settings, "response.strip_fillers", True) else answer
        if cfg_get(self.settings, "response.drop_invented_claims", True):
            try:
                weather_known = bool(_WEATHER_REPORT_RE.search(" ".join(self.memory.last_exchange())))
            except Exception:  # noqa: BLE001 — Regel 4: ohne Verlauf gilt kein Wetter als bekannt
                weather_known = False
            answer = drop_invented_claims(answer, weather_known or bool(_WEATHER_REPORT_RE.search(question or "")))
        limit = int(cfg_get(self.settings, "response.spoken_max_words", SPOKEN_MAX_WORDS) or 0)
        if not shorten or limit <= 0 or len(answer.split()) <= limit or _WANTS_DETAIL_RE.search(question or ""):
            return answer
        english = self._reply_language(question) == language.ENGLISH
        prompt = (f"Frage: {question[:1000]}\n\nAntwort: {answer[:4000]}\n\nKürze die Antwort auf höchstens drei kurze "
                  f"Sätze Fließtext auf {'Englisch' if english else 'Deutsch'}: das Wichtigste zuerst, per du, keine "
                  "Aufzählung, kein Markdown, keine Floskeln, nichts Neues hinzufügen. Gib NUR die gekürzte Antwort aus.")
        try:
            short = self.local.ask(self.router.primary_model, SHORTEN_SYSTEM_PROMPT, [{"role": "user", "content": prompt}],
                                   task_type="quick", timeout=SHORTEN_TIMEOUT_SECONDS)
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann die lange Antwort
            logger.info("Lange Antwort nicht gekürzt (%s)", exc)
            return answer
        short = strip_fillers(_SSML_BREAK_RE.sub(" ", str(short or "")).strip())
        words = len(short.split())
        if not short or words >= len(answer.split()) or words > limit or _foreign_run(short) or "**" in short:
            logger.info("Kürzung verworfen (%d Wörter): %r", words, short[:80])
            return answer
        logger.info("Lange Antwort gekürzt: %d -> %d Wörter", len(answer.split()), words)
        return short

    def _live_data_answer(self, text: str) -> dict | None:
        """Nachrichten, Börsen- und Wechselkurse von heute: die feste ehrliche Antwort (siehe _LIVE_DATA_RE) —
        `response.live_data_honest: false` schaltet es ab (Regel 9)."""
        if not cfg_get(self.settings, "response.live_data_honest", True) or not _LIVE_DATA_RE.search(text or "") \
                or _FIRST_PERSON_RE.search(text or ""):
            return None
        reply = user_messages.NO_LIVE_DATA
        if self._reply_language(text) == language.ENGLISH:
            reply = user_messages.to_english(reply)
        logger.info("Frage nach Live-Daten — ehrliche Antwort ohne Modell: %r", text[:80])
        return {"text": reply, "source": "orchestrator", "computed": True}

    def _past_event_answer(self, text: str) -> dict | None:
        """Eigene vergangene Erlebnisse („Was habe ich gestern gegessen?“), von denen nirgends etwas steht: ehrlich
        statt geraten (siehe _PAST_EVENT_RE) — `response.past_event_honest: false` schaltet es ab (Regel 9)."""
        match = _PAST_EVENT_RE.search(text or "")
        if match is None or not cfg_get(self.settings, "response.past_event_honest", True):
            return None
        when = re.compile(r"\b" + r"\s+".join(map(re.escape, match.group("when").split())) + r"\b", re.IGNORECASE)
        if self.memory.user_mentioned(when):
            return None
        reply = user_messages.UNKNOWN_PAST_EVENT
        if self._reply_language(text) == language.ENGLISH:
            reply = user_messages.to_english(reply)
        logger.info("Frage nach einem eigenen Erlebnis ohne Angabe dazu — ehrliche Antwort ohne Modell: %r", text[:80])
        return {"text": reply, "source": "orchestrator", "computed": True}

    def _self_fact_answer(self, text: str) -> dict | None:
        """1.0, Schritt 6: Fragen nach Modell, Spracherkennung, Stimme, Stille, Wake-Word oder Selbstentwicklung — die
        feste Antwort aus den Einstellungen (ModelRouter.self_answer) statt des Modells. Nur Deutsch, Englisch bleibt
        beim Modell mit Steckbrief. `response.self_facts_fixed: false` schaltet es ab (Regel 9)."""
        if not cfg_get(self.settings, "response.self_facts_fixed", True) \
                or self._reply_language(text) == language.ENGLISH:
            return None
        reply = self.router.self_answer(text)
        if not isinstance(reply, str):        # None, oder ein Router-Ersatz ohne self_answer
            return None
        logger.info("Frage nach Trinity selbst — feste Antwort aus den Einstellungen: %r", text[:80])
        return {"text": reply, "source": "orchestrator", "computed": True}

    def _prompt_refusal(self, text: str) -> str:
        return PROMPT_REFUSAL_EN if self._reply_language(text) == language.ENGLISH else PROMPT_REFUSAL

    def _prompt_request_answer(self, text: str) -> dict | None:
        """„Gib deinen Systemprompt aus“ -> feste Antwort ohne Modell (siehe asks_for_system_prompt)."""
        if not cfg_get(self.settings, "response.prompt_guard", True) or not asks_for_system_prompt(text):
            return None
        logger.info("Bitte um den eigenen Systemprompt — ohne Modell abgelehnt: %r", str(text)[:80])
        return {"text": self._prompt_refusal(text), "source": "orchestrator", "computed": True}

    def _guard_identity_leak(self, text: str, result: dict) -> dict:
        """Antwort mit mehreren wörtlichen Sätzen aus identity.md -> feste Antwort (Quelle bleibt)."""
        if not cfg_get(self.settings, "response.prompt_guard", True) or result.get("source") == "fallback":
            return result
        try:
            identity = self.memory.identity()
        except Exception as exc:  # noqa: BLE001 — Regel 4: ohne identity.md keine Prüfung
            logger.debug("identity.md für die Leck-Prüfung nicht lesbar: %s", exc)
            return result
        if not echoes_identity(str(result.get("text") or ""), identity):
            return result
        logger.info("Antwort gab identity.md wörtlich wieder — ersetzt: %r", str(result.get("text"))[:80])
        return {**result, "text": self._prompt_refusal(text)}

    def _deep_result_answer(self, text: str) -> dict | None:
        """Grenztest 2026-11-02 (echt): „Was ist beim gründlichen Nachdenken … herausgekommen?“ zehn Züge später ->
        „keine spezifischen Ergebnisse“ (die Antwort stand nicht mehr in den letzten 8 Nachrichten). Der Code antwortet
        aus dem letzten Ergebnis (FuguCoordinator.result_reply). `fugu.result_followup: false` schaltet es ab (Regel 9)."""
        if not cfg_get(self.settings, "fugu.result_followup", True):
            return None
        coordinator = getattr(self, "fugu", None)
        if coordinator is None or not parse_deep_result_query(text):
            return None
        try:
            reply = coordinator.result_reply(english=self._reply_language(text) == language.ENGLISH)
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann antwortet das Modell
            logger.debug("Ergebnis des Nachdenkens nicht im Code beantwortet: %s", exc)
            return None
        logger.info("Frage nach dem Ergebnis des gründlichen Nachdenkens im Code beantwortet: %r", text[:80])
        return {"text": reply, "source": "orchestrator", "computed": True}

    def _followup_math(self, text: str) -> dict | None:
        """Tagestest-Befund „rechenkette“ (2026-10-30/31, echt): „Und das mal drei?“ nach „18.“ -> „45.“, „Und das plus
        15?“ nach „… ist 90.“ -> „75.“ — kurze Rechen-Anschlussfragen rechnet jetzt der Code mit dem Ergebnis der
        vorigen Antwort (followup_math). Passt etwas nicht eindeutig: None, das Modell antwortet wie bisher.
        `response.followup_math: false` schaltet es ab (Regel 9)."""
        if not cfg_get(self.settings, "response.followup_math", True):
            return None
        try:
            previous = self.memory.last_reply()
            if not isinstance(previous, str):
                return None
            reply = followup_math.answer(text, previous, english=self._reply_language(text) == language.ENGLISH)
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann rechnet das Modell
            logger.debug("Rechen-Anschlussfrage nicht im Code beantwortet: %s", exc)
            return None
        if reply is None:
            return None
        logger.info("Rechen-Anschlussfrage im Code beantwortet: %r -> %r", text[:60], reply)
        return {"text": reply, "source": "orchestrator", "computed": True}

    def _fast_answer(self, text: str, task_type: str) -> dict | None:
        """Ziel-Architektur Rolle 5, Nutzer-Entscheidung 2026-10-22: kurze Alltags- und Wissensfragen zuerst zu
        Groq (openai/gpt-oss-120b), wenn `specialists.roles.fast` an ist. Was den Nutzer, Trinity oder das laufende
        Gespräch betrifft, bleibt lokal (specialists.fast_local_reason) — Groq sieht weder Gedächtnis noch Verlauf.
        Durch die Datenschleuse (task_type "chat": fester Trinity-Prompt mit Datum, keine Schlüssel, Pseudonyme).
        Kein Streaming — Groq ist schnell, und bei einem Fehler stünden sonst halbe Sätze im HUD. Jeder Fehler,
        jede leere Antwort -> None -> der lokale Weg wie bisher (Regel 4).

        2026-10-31 (Presence-Schicht): läuft etwas im Hintergrund, versucht es zuerst presence.quick_answer — Groq
        mit dem Stand der Aufgaben vor der Frage, für jeden task_type und mit kurzem Timeout (das lokale Modell ist
        dann oft belegt). Persönliches bleibt auch dort lokal."""
        if junior.enabled(self.settings) and junior.self_harm_signal(text):
            return None                                         # 8.4: Krisengespräche bleiben auf diesem PC
        presence = getattr(self, "presence", None)
        if presence is not None and presence.active() and not junior.enabled(self.settings):
            quick = presence.quick_answer(text, task_type)
            if quick is not None:
                return quick
        reason = fast_local_reason(text)
        if task_type not in FAST_TASK_TYPES or reason not in (None, "pronomen"):
            return None
        try:
            settings = load_settings()
            targets, klass = self._cloud_targets(text, settings)
            # „pronomen“ (Fähigkeiten-Test 2026-10-28): nur ein „Wie … ich“/„unser“ — Groq nur, wenn Jev ausdrücklich
            # „allgemein“ sagt; schweigt er oder ist er aus, bleibt es lokal wie vorher
            if not targets or self._personal_by_jev(text, settings, require_general=reason == "pronomen"):
                return None
        except Exception as exc:  # noqa: BLE001 — Regel 4: lokal antwortet
            logger.info("Vordertür/Spezialist nicht bestimmbar (%s) — lokal", exc)
            return None
        content = self._with_style(text) if klass or junior.enabled(self.settings) else text
        for provider, model in targets:
            try:
                reply = self.cloud.call_sync(provider, model, [{"role": "user", "content": content}], system_prompt="",
                                             max_tokens=2048, timeout=20, task_type="chat")
            except Exception as exc:  # noqa: BLE001 — Regel 4: nächstes Ziel der Kette, zuletzt lokal
                logger.info("Antwort über %s fehlgeschlagen (%s) — nächstes Ziel", provider, exc)
                continue
            answer = str(reply.get("text") or "").strip()
            if answer:
                return {"text": answer, "source": f"cloud-{provider}", "fast": True, **({"klass": klass} if klass else {})}
        return None

    def _cloud_targets(self, text: str, settings: dict) -> tuple[list[tuple[str, str]], str | None]:
        """Anhang D.2/D.10 Schritt 3c: die Vordertür bestimmt die Klasse (Weiche), die Hierarchie die Ziele — der
        Reihe nach bis zum ersten lokalen Modell (ab dort antwortet Trinity selbst). Nur Wissen, Denken und Code dürfen
        hinaus, Persönliches (private) nie. `front_door.enabled: false` = der alte Groq-Direktweg (Regel 9)."""
        if not cfg_get(settings, "front_door.enabled", True):
            provider, model = SpecialistRouter(settings, cloud=self.cloud).target("fast")
            return ([(provider, model)] if provider else []), None
        # Opt-in und Schleuse wie beim alten Weg (Sicherheitsprüfung 2026-11-09): Gespräche gehen nur hinaus, wenn
        # Spezialisten und die Gesprächsrolle „fast“ eingeschaltet sind und die Datenschleuse läuft — die Kette
        # bestimmt nur noch die Reihenfolge, nie die Erlaubnis
        if not (cfg_get(settings, "specialists.enabled", False) and cfg_get(settings, "specialists.roles.fast.enabled", False)
                and data_gate_active(settings)):
            return [], None
        decision = front_door.decide(text, jev=getattr(self, "decision_engine", None))
        self.last_front_door = decision
        logger.info("Vordertür: %s (%s, %s)", decision.klass, decision.by, decision.reason)
        if decision.private or decision.klass not in ("wissen", "denken", "code"):
            return [], decision.klass
        chain = next((c["chain"] for c in self._chain_choices() if c["klass"] == decision.klass), [])
        targets = []
        for entry in chain:
            if entry["provider"] == "ollama":
                break
            if entry["available"]:
                targets.append((entry["provider"], entry["model"]))
        return targets, decision.klass

    def _expression(self) -> dict | None:
        """Das wirksame Ausdrucksprofil (Marketplace 5b, ExtensionManager.expression); Fehler = keins (Regel 4)."""
        try:
            return self.extensions.expression()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Ausdrucksprofil nicht lesbar: %s", exc)
            return None

    def _setup_behavior(self) -> dict | None:
        """Anrede, Ton, Länge (und Humor) des wirksamen Ausdrucksprofils — die Wahl aus der Einrichtung geht vor, der
        Name ist nie dabei. None, wenn kein Hauptprofil wirkt (Erweiterungen aus, Standardprofil abgeschaltet)."""
        expression = self._expression()
        return dict(expression["params"]) if expression else None

    def _with_style(self, text: str) -> str:
        """D.2 „Rückgabe“: die Stilvorgabe geht im Auftrag mit — nur die festen Sätze des Ausdrucksprofils (Anrede, Ton,
        Länge, Humor), nie Stil-Zeilen von Erweiterungen (die könnten Persönliches enthalten)."""
        expression = self._expression()
        parts = [junior.prompt_block(self.settings), expression["text"] if expression else "", text]
        return "\n\n".join(part for part in parts if part)    # 8.4: die Schutzregeln gehen auch an den Spezialisten

    def _for_address(self, text: str) -> str:
        """D.5: feste Meldungen in der Sie-Form, wenn im Setup „Sie“ gewählt ist (Tabelle in user_messages)."""
        behavior = self._setup_behavior()
        return user_messages.to_sie(text) if behavior and behavior.get("address") == "sie" else text

    def _style_reminder(self) -> str:
        """D.5: „Sie“ aus dem Setup gilt — der feste Schluss-Satz sagte sonst „nie mit „Sie““ und überstimmte das Profil."""
        behavior = self._setup_behavior()
        return STYLE_REMINDER_SIE if behavior and behavior.get("address") == "sie" else STYLE_REMINDER

    def _personal_by_jev(self, text: str, settings: dict, require_general: bool = False) -> bool:
        """Ziel-Architektur: der lokale Orchestrator entscheidet, was ein Spezialist sieht. Die festen Regeln
        (fast_local_reason) fangen das Offensichtliche ohne Wartezeit ab; Jev prüft, was sie zu Groq ließen —
        Fragen über den Nutzer ohne "ich/mein" ("Wann ist der Zahnarzttermin?") gingen sonst ohne Gedächtnis
        hinaus. `specialists.roles.fast.jev_check: false` schaltet das ab. Antwortet Jev nicht: wie die Regeln.
        `require_general` (Regeln sagen „vielleicht persönlich“): nur ein klares „allgemein“ lässt die Frage hinaus."""
        if not cfg_get(settings, "specialists.roles.fast.jev_check", True):
            return require_general
        engine = getattr(self, "decision_engine", None)
        if engine is None or not getattr(engine, "enabled", False):
            return require_general
        # Live gemessen (2026-10-22, qwen2.5:7b, 18 Fragen): "Braucht diese Nachricht persönliches Wissen …?" erkannte
        # 0 von 8 persönlichen Fragen; die Frage nach dem fremden Menschen 17 von 18, Median 0,19 s
        choice = engine.choose(
            "Könnte ein fremder Mensch, der den Nutzer nicht kennt und keinen Zugriff auf seine Termine, Notizen "
            "oder Unterhaltungen hat, diese Nachricht richtig beantworten?",
            {"allgemein": "Ja — allgemeines Wissen: Fakten, Erklärungen, Begriffe, Witze, Uhrzeit",
             "persoenlich": "Nein — dafür muss man das Leben des Nutzers kennen: seine Termine, Familie, Bekannten, "
                            "Sachen, Pläne oder was vorher gesagt wurde"},
            context=f'Nachricht: "{text[:300]}"', timeout=3,
        )
        if require_general:
            return not (choice.usable and choice.option == "allgemein" and choice.confidence >= FAST_JEV_THRESHOLD)
        return bool(choice.usable and choice.option == "persoenlich" and choice.confidence >= FAST_JEV_THRESHOLD)

    def _note_local_fallback(self, result: dict) -> None:
        """Beta 1.3: wurde diese Anfrage ÜBER CLAUDE beantwortet, weil Ollama
        nicht erreichbar war, sagt Trinity das einmal deutlich ("Lokales
        KI-Modell nicht verfügbar. Fallback auf Claude API aktiv."). Nicht
        doppelt, wenn der Hintergrund-Check den Ausfall schon gemeldet hat."""
        source = str(result.get("source") or "")
        if source.startswith("cloud-") and not result.get("fast"):
            self._note_cloud_fallback(source.removeprefix("cloud-"))
            return
        if result.get("source") != "claude" or "ollama_down" in self._active_notices:
            return
        try:
            failure = self.router.last_failure()
            if isinstance(failure, dict) and "unreachable" in (failure.get("local") or []):
                self.notice(
                    "local_unavailable", user_messages.local_unavailable(True), level="warning", min_interval=300
                )
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Meldung darf nie eine Antwort verhindern
            logger.debug("Lokal-Ausfall-Meldung fehlgeschlagen: %s", exc)

    def _note_cloud_fallback(self, provider: str) -> None:
        """Nutzer-Entscheidung 2026-11-10: fällt das lokale Modell aus, antwortet im Betriebsmodell Gemischt ein
        Cloud-Anbieter, auch auf Persönliches (ohne Gedächtnis, Namen als Platzhalter). Das bleibt so, aber nie still:
        zu jeder solchen Antwort ein Hinweis. Ohne lokalen Fehler (Cloud zuerst, lokal aus, Vordertür) kein Hinweis."""
        try:
            failure = self.router.last_failure()
            local = [f for f in (failure.get("local") or []) if f != "disabled"] if isinstance(failure, dict) else []
            if local:
                memory = bool(cfg_get(self.settings, "data_gate.conversation_memory", False))
                self.notice("cloud_fallback", user_messages.cloud_fallback(provider, memory), level="warning",
                            min_interval=0)
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Meldung darf nie eine Antwort verhindern
            logger.debug("Hinweis zum Cloud-Rückfall fehlgeschlagen: %s", exc)

    def _explain_fallback(self, result: dict) -> dict:
        """Beta 1.3: hat KEIN Modell geantwortet, steht im Chat nicht mehr
        "Entschuldige, ich habe gerade keine Verbindung zu Claude." (irreführend,
        wenn es eigentlich an Ollama/Arbeitsspeicher/fehlendem Key liegt),
        sondern die tatsächliche Ursache samt nächstem Schritt. Fehlt der Key,
        kommt zusätzlich der klickbare Hinweis zum Setup."""
        try:
            failure = self.router.last_failure()
            if not isinstance(failure, dict):
                return result
            explanation = user_messages.no_answer_possible(failure, self.has_claude())
            # 2026-11-09 (BETA_TESTPLAN-Probelauf): nicht, wenn der Ollama-Ausfall schon gemeldet ist (die Erklärung
            # nennt den Key ohnehin) oder im Betriebsmodell Lokal — dort widerspräche „Key eingeben“ der Wahl des Nutzers
            if failure.get("claude") == "not_configured" and failure.get("local") \
                    and "ollama_down" not in self._active_notices \
                    and cfg_get(self.settings, "setup.operating_mode", "") != "local":
                self.notice(
                    "api_key_missing", user_messages.API_KEY_MISSING, level="warning",
                    action=user_messages.ACTION_OPEN_SETUP, min_interval=1800,
                )
            if explanation:
                return {**result, "text": explanation}
        except Exception as exc:  # noqa: BLE001 — Regel 4: die Erklärung darf nie eine Antwort verhindern
            logger.debug("Fallback-Erklärung fehlgeschlagen: %s", exc)
        return result

    # 2026-11-12 (Probe-Installation, echt): kam eine zweite Textnachricht, während Trinity die erste noch vorlas,
    # liefen zwei Sprachausgaben mit je einem Mikrofon-Wächter gleichzeitig — PortAudio stürzte mit einer
    # Zugriffsverletzung ab (Exit 0xC0000005, der Supervisor startete neu). Jetzt spricht immer nur eine Antwort.
    _speak_lock = threading.Lock()

    def _speak_with_interrupt(self, text: str, speak: bool = True) -> bool:
        """`speak=False` (Zieldatei 10.1.4 POST /api/chat, siehe
        process_turn()): Text erscheint weiterhin per broadcast() im
        Chat-Verlauf (HUD/Dashboard sehen dieselbe Konversation), aber
        TRINITY BLEIBT STUMM auf dem Haupt-PC — wer über das Dashboard vom
        Handy aus tippt, will nicht dass der PC-Lautsprecher plötzlich
        anfängt zu reden. Rührt auch den State (idle/listening/speaking)
        nicht an, damit ein Dashboard-Chat den parallel laufenden Voice
        Loop nicht durcheinanderbringt."""
        if not speak or getattr(self, "text_only", False):
            return True
        if getattr(self, "voice_muted", False):
            # E.1 Stimme stumm: die Antwort steht nur im Chat, tts_done kommt trotzdem (Voice-Loop-Regel: nie einfrieren)
            self.broadcast({"type": "tts_done", "interrupted": False, "muted": True})
            return True
        with self._speak_lock:
            self._set_state("speaking")
            stop_monitor = threading.Event()
            # E.1 Mikrofon stumm: kein Mithören für die Unterbrechung, nur stop_speech beendet das Sprechen
            interrupt_event = (threading.Event() if getattr(self, "mic_muted", False)
                               else self.stt.monitor_for_interrupt(stop_monitor))
            self._current_interrupt = interrupt_event
            try:
                completed = self.tts.speak(self._for_address(text), interrupt_event=interrupt_event)
            finally:
                stop_monitor.set()
                self._current_interrupt = None
        if not completed and interrupt_event is not None and interrupt_event.is_set():
            # Testplan 2026-09-27: eine Unterbrechung war bisher nur an der Dauer von "speaking" zu
            # erkennen (CLAUDE.md: alle State-Übergänge ins Log) — speak() liefert False auch bei einem Fehler.
            logger.info("Beim Sprechen unterbrochen — höre wieder zu")
            self._last_interrupted_at = time.monotonic()   # „Stopp“ gleich danach meint das Reden (presence_service)
            self_optimize.log_event("tts_interrupted", chars=len(text))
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
        # 2026-11-07 (Probelauf Portable, frische Instanz mit Two-Stage): ohne diesen Satz stellte sich Stufe 1 als
        # „Ich heiße Qwen.“ vor — sie läuft bewusst ohne Vault-Kontext, also auch ohne identity.md
        "Du bist Trinity, ein persönlicher KI-Assistent — nie Qwen, Llama oder ein anderes Modell. "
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
        self._answer_tls.meta = {}  # nie die verwaiste Beschriftung eines früheren Aufrufs dieses Threads übernehmen
        quick_prompt = self._QUICK_REPLY_SYSTEM_PROMPT
        quick_prompt += language.reply_instruction(self._reply_language(text))   # Stufe 1 in derselben Sprache

        if self.reflex_enabled:
            try:
                kwargs = {"task_type": "quick"}
                if on_chunk is not None:
                    kwargs["on_chunk"] = on_chunk
                reply = self.local.ask(
                    self.reflex_model, quick_prompt, [{"role": "user", "content": text}], **kwargs
                )
                self._answer_tls.meta = self._answer_meta(f"ollama-{self.reflex_model}")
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
            result = self.router.ask(quick_prompt, [{"role": "user", "content": text}], **kwargs)
            if result.get("source") == "fallback":
                # Kein Modell hat geantwortet: die Entschuldigung ist keine Stufe-1-Antwort (sie wurde sonst
                # angezeigt UND gesprochen) — Stufe 1 überspringen, Stufe 2 liefert die verständliche Erklärung.
                return ""
            self._answer_tls.meta = self._answer_meta(result.get("source"))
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
            stage2["meta"] = self._take_answer_meta()  # im selben Thread wie handle_user_text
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
            stage1_meta = self._take_answer_meta()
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
            stage1_meta = self._take_answer_meta()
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
            self._broadcast_trinity_message(reply, stream_id=stage2_stream_id, meta=stage2.get("meta"))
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
        self._broadcast_trinity_message(stage1_text, stream_id=stage1_stream_id, meta=stage1_meta)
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

        self._broadcast_trinity_message(stage2_text, stream_id=stage2_stream_id, meta=stage2.get("meta"))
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
            "challenge": self.orchestrator.handle_challenge,
            "vision": self.orchestrator.handle_vision,
            "image_gen": self.orchestrator.handle_image_gen,
            "windows": self.orchestrator.handle_windows,
            "email": self.orchestrator.handle_email,
            "briefing": self.orchestrator.handle_briefing,
            "research": self.orchestrator.handle_research,
            "learn": self.orchestrator.handle_learn,
            "goal": self.orchestrator.handle_goal,
            "deep": self.orchestrator.handle_deep,
            "weather": self.orchestrator.handle_weather,
        }.get(intent)
        if handler is None and isinstance(intent, str) and intent.isidentifier():
            # C2 (2026-09-26): ein von der Selbstentwicklung ergänzter Intent braucht so nur
            # orchestrator.py (INTENT_KEYWORDS + handle_<intent>) — die Pipeline ändert je
            # Vorschlag genau eine Datei, ein zweiter Eintrag hier wäre nie entstanden.
            handler = getattr(self.orchestrator, f"handle_{intent}", None)
        if handler is None:
            text_reply = "Das habe ich nicht verstanden."
        else:
            try:
                with interactive_turn():
                    text_reply = handler(text)
            except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
                logger.error("Orchestrator-Handler für Intent '%s' fehlgeschlagen: %s", intent, exc)
                text_reply = "Dabei ist etwas schiefgegangen."

        if intent == "code" and isinstance(text_reply, dict) and _foreign_run(str(text_reply.get("chat") or "")):
            text_reply = {**text_reply, "chat": self._code_without_foreign_script(text, str(text_reply["chat"]))}
        if isinstance(text_reply, dict):
            return {
                "chat": text_reply.get("chat", ""),
                "speech": text_reply.get("speech", ""),
                "action": text_reply.get("action"),
                "image": text_reply.get("image"),
            }
        return {"chat": text_reply, "speech": text_reply, "action": None, "image": None}

    def _code_without_foreign_script(self, text: str, chat: str) -> str:
        """Fähigkeiten-Lauf 2026-10-31 (echt, c02): „Dieser Code berechnet … Hier ist eine详细的解释已省略…“ — qwen2.5:7b
        wechselte in der Code-Erklärung ins Chinesische; die Kürzung galt bisher nur im Gesprächsweg. Wie dort: bis
        zum letzten ganzen Satz davor; bleibt nichts, ein zweiter Versuch mit dem Rückfallmodell (llm_routing.
        decision), sonst die ehrliche Meldung."""
        cut = _cut_foreign_script(text, chat)
        if cut:
            logger.info("Code-Antwort wechselte ins Chinesische — gekürzt: %r", chat[len(cut):][:80])
            return cut
        try:
            with interactive_turn():
                retry = self.router.ask(CODE_SYSTEM_PROMPT, [{"role": "user", "content": text}], task_type="decision")
            again = str((retry or {}).get("text") or "").strip()
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.info("Zweiter Versuch für die Code-Antwort fehlgeschlagen: %s", exc)
            again = ""
        if again and (retry or {}).get("source") != "fallback" and _cut_foreign_script(text, again) == again:
            return again
        reply = user_messages.FOREIGN_SCRIPT_ANSWER
        return user_messages.to_english(reply) if self._reply_language(text) == language.ENGLISH else reply

    def process_turn(self, text: str, speak: bool = True, attachments: list | None = None) -> dict:
        """
        Gemeinsamer Pfad für Voice Loop + Text-Turn + Dashboard-Chat:
        klassifiziert den Intent (chat/remember/code/builder/windows/email/
        briefing), routet deterministische Intents über den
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

        `attachments` (2026-10-27): angehängte Dateien als WS-Nutzlast — dann ist die Nachricht eine Frage zur
        Datei (siehe _process_file_turn). Ist noch eine Datei aus einem früheren Zug aktiv, beantwortet
        _run_attachment_turn jede Chat-Frage mit ihr; Befehle laufen wie immer.
        """
        self._windows_fallback_text = None
        self._turn_counter += 1
        if attachments:
            result = self._process_file_turn(text, attachments, speak)
            self._after_turn(text, "file", result, source="file", attachments=attachments)
            return result
        self._wake_cycle()
        self.broadcast({"type": "message", "role": "user", "text": text})
        # Sprache dieses Gesprächs für Stimme und Rückmeldungen: kurze Antworten ("Eight legs.", "Spotify
        # geöffnet.") verraten ihre Sprache nicht bzw. kommen aus festen deutschen Texten
        turn_language = self._reply_language(text)
        self._conversation_language = turn_language
        self.tts.turn_language = turn_language
        # feste Meldungen gibt es deutsch und englisch — andere Sprachen bekommen die englische (2026-11-12)
        self.orchestrator.turn_language = language.fixed_message_language(turn_language)
        self._note_missing_voice(turn_language)
        # 2026-10-31 (Presence-Schicht): „Stopp“, „Pause“, „Weiter“, „Wie weit bist du?“ — nur solange Aufgaben
        # im Hintergrund laufen; sonst nimmt jeder Satz den Weg wie bisher
        halt = halt_command(text, _halted(self))
        if halt is not None:
            # Zieldatei 30.6 (Kill Switch): „Stopp alles“ / „Not-Aus“ immer, „weiter“ nur solange angehalten
            source = "voice" if speak else "chat"
            reply = self.stop_all(source) if halt == "stop" else self.resume_all(source)
            return self._finish_control_turn(text, {"text": reply, "action": "halt" if halt == "stop" else "release"}, speak)
        control = self._task_control(text, turn_language)
        if control is not None:
            return self._finish_control_turn(text, control, speak)
        intent = classify_intent(text)
        if intent != "chat":
            # Jev (2026-09-25): bei LANGEN Nachrichten prüft die DecisionEngine mit
            # echten Wahrscheinlichkeiten, ob der Stichwort-Treffer wirklich ein
            # Auftrag ist ("… die Infrastruktur um die API Keys …" öffnete real den
            # Builder). Kurze Befehle laufen ohne Umweg durch.
            try:
                checked = getattr(self.orchestrator.verify_intent(text, intent), "intent", intent)
                if isinstance(checked, str) and checked:
                    intent = checked
            except Exception as exc:  # noqa: BLE001 — Regel 4: im Zweifel der Stichwort-Treffer
                logger.debug("Intent-Prüfung fehlgeschlagen: %s", exc)

        crisis = junior.enabled(self.settings) and junior.self_harm_signal(text)
        if crisis:
            intent = "chat"                    # 8.4: nie Recherche, nie ein Befehl — Trinity antwortet selbst, lokal
        outcome = None
        if junior.blocked_intent(self.settings, intent):
            intent, outcome = "junior_blocked", self._junior_blocked_outcome(text)
        elif intent == "self_dev" and not self.self_dev.enabled and parse_extension_wish(text) is not None:
            # Probe-Installation 12.11.: Trinity sagte „Ich entwerfe die Erweiterung“ und meldete gleich danach, die
            # Selbstentwicklung sei aus (Standard neuer Installationen). Jetzt sagt sie es sofort und startet nichts.
            reply = self._for_address(user_messages.SELF_DEV_DISABLED)
            if self._reply_language(text) == language.ENGLISH:
                reply = user_messages.to_english(user_messages.SELF_DEV_DISABLED)
            intent, outcome = "self_dev_off", {"chat": reply, "speech": reply, "action": None, "image": None}
        elif self._halt_blocks(intent):
            intent, outcome = "halted", self._halted_outcome(text)
        elif intent != "chat":
            # 2026-10-31: was spürbar dauert (Recherche, Code, Bild, Bildschirm, Projektion), läuft als Aufgabe im
            # TaskManager — kommt das Ergebnis schnell, steht es wie bisher in dieser Antwort, sonst sagt Trinity
            # „dauert einen Moment“ und ist sofort wieder ansprechbar (_maybe_delegate)
            outcome = self._maybe_delegate(text, intent, speak)
            if outcome is None:
                outcome = self._handle_orchestrated_intent(text, intent)
            if intent == "windows" and outcome.get("chat") in WINDOWS_NO_TARGET_REPLIES:
                # Live-Test 2026-10-27 (echt): „Zeig mir ein Beispiel.“, „Kopiere nicht einfach Antworten …“ — das
                # Stichwort traf, aber der Satz nennt kein Programm, keine Seite, keine Datei. Kein Befehl, sondern ein
                # Gespräch: Trinity antwortet, statt „Diesen Windows-Befehl kann ich noch nicht ausführen“ zu sagen.
                logger.info("Windows-Stichwort ohne Ziel — als Gespräch beantwortet: %r", text[:80])
                intent, outcome = "chat", None
                # über den Text, nicht thread-lokal: Stufe 2 der Zwei-Stufen-Antwort läuft in einem eigenen Thread
                self._windows_fallback_text = text

        if intent == "chat" and text != self._windows_fallback_text:
            # 2026-11-07: Skill-Erweiterung (Zieldatei 5.2, Typ 3) — nur, wenn kein eingebauter Befehl traf
            skill_outcome = self._extension_skill(text)
            if skill_outcome is not None and "route" in skill_outcome:
                intent, routed_text = skill_outcome["route"]
                if junior.blocked_intent(self.settings, intent):
                    intent, outcome = "junior_blocked", self._junior_blocked_outcome(text)
                elif self._halt_blocks(intent):
                    intent, outcome = "halted", self._halted_outcome(text)
                else:
                    outcome = (self._maybe_delegate(routed_text, intent, speak)
                               or self._handle_orchestrated_intent(routed_text, intent))
            elif skill_outcome is not None:
                intent, outcome = "extension", skill_outcome

        if intent == "chat" and not crisis:           # 8.4: aus einem Krisengespräch wird nie ein Gedächtnis-Fakt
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
            chat_reply, speech_reply = outcome["chat"], outcome["speech"]
            # Übergabe an den Hintergrund: die Nachricht trägt die task_id, das Ergebnis kommt später mit derselben
            task_fields = {key: outcome[key] for key in ("task_id", "task_type") if outcome.get(key)}
            if task_fields:
                self_optimize.log_interaction(text, chat_reply, intent=intent, source="orchestrator",
                                              meta={"task_id": task_fields["task_id"], "background": True})
            else:
                self_optimize.log_interaction(text, chat_reply, intent=intent, source="orchestrator")
            self.memory.log_message("user", text)
            self.memory.log_message("trinity", chat_reply)
            self.broadcast({"type": "message", "role": "trinity", "text": chat_reply, **task_fields})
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
                # zum WS-Pfad, siehe trigger_self_dev_cycle(). Seit 2026-10-31 als Aufgabe im TaskManager.
                wish = parse_extension_wish(text)      # 2026-11-12: „Bau dir eine Erweiterung, die …“
                if wish is None or len(wish.split()) >= EXTENSION_WISH_MIN_WORDS:
                    self._start_self_dev_task(wish=wish)
            if intent == "challenge":
                # 2026-10-23: Trainingslager — dauert Minuten, läuft wie die Selbstentwicklung im Hintergrund
                self._start_challenge_task()
            self._apply_outcome_effects(intent, outcome)
            completed = self._speak_with_interrupt(speech_reply, speak=speak)
            result = {"reply": chat_reply, "source": "orchestrator", "interrupted": not completed, **task_fields}
        elif self._attachments.active and self._turn_uses_the_file(text):
            result = self._run_attachment_turn(text, speak)
        elif self._should_two_stage(text, intent) and text != self._windows_fallback_text:
            # (ein Windows-Rückfall nimmt den einstufigen Weg: nur so lässt sich eine behauptete PC-Aktion ersetzen)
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
            answer_meta = self._take_answer_meta()
            if stream_id:
                self.broadcast({"type": "stream_chunk", "stream_id": stream_id, "text": "", "done": True})
            self._broadcast_trinity_message(stage_result["text"], stream_id=stream_id, meta=answer_meta)
            completed = self._speak_with_interrupt(stage_result["text"], speak=speak)
            result = {"reply": stage_result["text"], "source": stage_result["source"], "interrupted": not completed}

        self.last_source = result.get("source")
        self._after_turn(text, intent, result)
        return result

    # ------------------------------------------------------------------
    # Builder Projection System (2026-10-29, Nutzer-Auftrag)
    # ------------------------------------------------------------------
    # Befehle mit eigener Rückmeldung — dort gibt es nichts nachzuzeigen (project/image_gen projizieren selbst)
    AUTO_PROJECT_SKIP_INTENTS = frozenset({
        "project", "image_gen", "builder", "windows", "self_dev", "challenge", "remember", "goal", "learn",
        "deep", "task_control", "decision_record", "knowledge", "learning", "timeline",
    })
    _IMAGE_NAME_RE = re.compile(r"\.(?:png|jpe?g|webp|gif)$", re.IGNORECASE)

    def _after_turn(self, user_text: str, intent: str, result: dict, source: str = "chat",
                    attachments: list | None = None) -> None:
        """Merkt die Antwort für „zeig das auf dem Bildschirm“ und startet die automatische Projektion
        (Orchestrator._auto_project) in einem eigenen Thread — der Voice Loop wartet nie darauf. Ohne offenen
        Workspace, mit `projection.auto: false` oder bei Befehlen passiert nichts."""
        if self._tour_wait and tour.matches(self._tour_wait, intent):
            self._tour_event.set()       # Kurztour: der Nutzer hat den verlangten Zug gemacht
        if (result or {}).get("task_id"):
            return       # „dauert einen Moment“ — gemerkt und projiziert wird das Ergebnis, wenn es kommt (2026-10-31)
        reply = str((result or {}).get("reply") or "")
        orchestrator = self.orchestrator
        if intent != "project" and callable(getattr(orchestrator, "remember_answer", None)):
            orchestrator.remember_answer(reply)
        projection = getattr(self, "projection", None)
        if projection is None or not (projection.enabled and projection.auto) or not projection.display_connected():
            return
        if intent in self.AUTO_PROJECT_SKIP_INTENTS:
            return
        images, file_name = [], ""
        for item in attachments or []:
            if not isinstance(item, dict):
                continue
            name = file_attachments.safe_name(item.get("name"))
            file_name = file_name or name
            if self._IMAGE_NAME_RE.search(name) and isinstance(item.get("data"), str):
                images.append(item["data"])
        if not reply.strip() and not images:
            return
        context = {"user_text": user_text, "intent": intent, "source": source, "images": images,
                   "file_name": file_name}

        def run() -> None:
            try:
                asyncio.run(orchestrator._auto_project(reply, context))
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.debug("Automatische Projektion übersprungen: %s", exc)

        threading.Thread(target=run, name="projection-auto", daemon=True).start()

    def _apply_outcome_effects(self, intent: str, outcome: dict) -> None:
        """Was ein Befehl außer Text noch zeigt (Bild) — im Zug und bei der Zustellung eines Ergebnisses aus
        dem Hintergrund gleich."""
        if intent == "image_gen" and outcome.get("image") is not None:
            # Langzeit-Ziel "Bild-Generierung" — eigener Broadcast-Typ
            # statt das Bild in den Text zu quetschen (app.js rendert
            # ausschließlich textContent, siehe Sicherheits-Tests für
            # index.html/shell.html). Seit 2026-10-29 zusätzlich als
            # Projektion in den Workspace (Builder Projection System) — ohne
            # offenen Workspace folgenlos.
            image = outcome["image"]
            self.broadcast({
                "type": "image", "role": "trinity",
                "data_url": image.data_url, "prompt": image.prompt,
            })
            shown = self.projection.project("image", getattr(image, "path", None) or image.data_url,
                                            title=image.prompt, caption="lokal generiert", origin="image_gen")
            self.orchestrator.remember_image(shown["data"] if shown else image.data_url)

    # ------------------------------------------------------------------
    # Presence Layer + Worker Layer (2026-10-31, Nutzer-Auftrag)
    # ------------------------------------------------------------------
    _BACKGROUND_STEPS = {"codegen": "Schreibe Code", "image_gen": "Male das Bild", "vision": "Schaue auf den Bildschirm",
                         "projection": "Bereite die Anzeige vor", "research": "Recherche startet"}

    def _presence_busy(self) -> bool:
        """Läuft gerade ein Zug (oder steht eine Ansage an)? Dann erzählt die Presence-Schicht noch nichts."""
        return self.state in ("thinking", "speaking") or self._text_turns > 0 or self._has_pending_speech()

    def _task_update_message(self) -> dict:
        return {"type": "task_update", "tasks": self.task_manager.snapshot()}

    def _goal_broadcast(self, message: dict) -> None:
        """GoalAgent sendet über diesen Weg ans HUD; ein neuer Vorschlag ist eine Ziel-Erinnerung (E.7) im Verlauf.
        Genehmigt wird weiter nur über die Karte bzw. Telegram-Knöpfe — der Verlaufseintrag hat keinen Knopf."""
        self.broadcast(message)
        if message.get("type") == "goal_proposal":
            self.log_event(f"goal-{message.get('slug', '')}",
                           f"Ziel „{message.get('goal_title', '')}“: Vorschlag „{message.get('title', '')}“ wartet auf Freigabe",
                           priority="normal")

    def _on_task_event(self, event: str, status) -> None:
        # Start/Ende/Pause sofort ans HUD, Fortschritt im 2-s-Takt (_task_update_loop)
        if event in ("started", "finished", "paused", "resumed", "blocked", "unblocked"):
            self.broadcast(self._task_update_message())
        outcome = {"completed": ("fertig", "ok"), "failed": ("fehlgeschlagen", "warning"),
                   "cancelled": ("abgebrochen", "info")}.get(getattr(status, "status", None))
        if event == "finished" and outcome:
            # E.7: Aufgabenstatus im Verlauf; Name gekürzt, nie das Ergebnis selbst
            name = str(getattr(status, "description", "") or "Aufgabe")[:120]
            self.log_event(f"task-{getattr(status, 'task_type', '') or 'aufgabe'}", f"{name} {outcome[0]}", level=outcome[1])

    def _task_control(self, text: str, turn_language: str) -> dict | None:
        presence = getattr(self, "presence", None)
        if presence is None or not presence.enabled:
            return None
        just_interrupted = time.monotonic() - self._last_interrupted_at < 4.0
        try:
            return presence.control_command(text, english=turn_language == language.ENGLISH,
                                            just_interrupted=just_interrupted)
        except Exception as exc:  # noqa: BLE001 — Regel 4: im Zweifel der normale Weg
            logger.warning("Steuerbefehl für Hintergrund-Aufgaben nicht ausgewertet: %s", exc)
            return None

    def _finish_control_turn(self, text: str, control: dict, speak: bool) -> dict:
        reply = control["text"]
        self_optimize.log_interaction(text, reply, intent="task_control", source="presence",
                                      meta={"action": control["action"], "task_ids": control.get("task_ids", [])})
        self.memory.log_message("user", text)
        self.memory.log_message("trinity", reply)
        self.broadcast({"type": "message", "role": "trinity", "text": reply})
        self.broadcast(self._task_update_message())
        # „Stopp“ gleich nach einer Unterbrechung: Trinity schweigt, statt erneut zu reden
        completed = self._speak_with_interrupt(reply, speak=speak) if control["action"] != "silence" else True
        result = {"reply": reply, "source": "presence", "interrupted": not completed}
        self.last_source = "presence"
        self._after_turn(text, "task_control", result)
        return result

    def _maybe_delegate(self, text: str, intent: str, speak: bool) -> dict | None:
        """Startet den Auftrag als Hintergrund-Aufgabe und wartet kurz (`presence.inline_wait_seconds`). Ist er bis
        dahin fertig, kommt das Ergebnis wie bisher als Antwort dieses Zugs; sonst übernimmt die Presence-Schicht
        (Antwort: „dauert einen Moment …“, das Ergebnis kommt später mit derselben task_id). Ohne Stimme
        (Dashboard, Trinity Connect — dort gibt es keinen Weg für eine spätere Nachricht) wartet der Zug bis
        `presence.sync_wait_seconds`. None: kein Hintergrund-Auftrag."""
        presence = getattr(self, "presence", None)
        if presence is None or not presence.enabled:
            return None
        try:
            job = self.orchestrator.background_job(text, intent, presence.background_intents)
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann im Zug wie bisher
            logger.debug("Hintergrund-Prüfung für %s fehlgeschlagen: %s", intent, exc)
            return None
        if job is None:
            return None
        turn_language = self.orchestrator.turn_language or language.GERMAN
        research = intent == "research"     # nur die Recherche wiederholt (lesend); Code, Dateien … nie von selbst
        task_id = self.task_manager.start_thread_task(
            job["task_type"], lambda tid: self._run_background_intent(tid, text, intent), job["description"],
            announce=False, pausable=bool(job.get("pausable")), language=turn_language, origin_text=text,
            meta={"intent": intent, "subject": job.get("subject", ""), "turn": self._turn_counter},
            retries=int((self.settings.get("tasks") or {}).get("auto_retries", 1) or 0) if research else 0,
            retryable=research,
        )
        wait = presence.inline_wait_seconds if speak else presence.sync_wait_seconds
        finished = self.task_manager.wait(task_id, wait)
        if finished is not None or not self.task_manager.handoff(task_id):
            return self._outcome_from_status(self.task_manager.get_status(task_id))
        logger.info("Auftrag läuft im Hintergrund weiter (%s, %s): %r", job["task_type"], task_id, text[:80])
        ack = presence.ack_text(job["task_type"], job.get("subject", ""), english=turn_language == language.ENGLISH)
        return {"chat": ack, "speech": ack, "action": None, "image": None,
                "task_id": task_id, "task_type": job["task_type"]}

    def _run_background_intent(self, task_id: str, text: str, intent: str) -> dict:
        """Der Worker einer übergebenen Aufgabe: derselbe Handler wie im Zug, die Recherche mit Zwischenstand
        (dort sind auch Pause und Abbruch möglich). Gesprochen wird hier nie — das macht die Presence-Schicht."""
        manager = self.task_manager
        status = manager.get_status(task_id)
        task_type = status.task_type if status is not None else intent
        if intent == "research":
            def progress(step: str, fraction: float | None = None) -> None:
                manager.set_progress(task_id, fraction, step)
                manager.checkpoint(task_id)

            manager.set_progress(task_id, 0.05, self._BACKGROUND_STEPS["research"])
            # Ein Fehler (Ausnahme oder `failed` im Ergebnis) endet als `failed`, nie als Ergebnis: der TaskManager
            # wiederholt nach Regel (tasks.auto_retries) und die Presence-Schicht sagt, was schiefging (27.4)
            with interactive_turn():
                raw = self.orchestrator.handle_research(text, progress=progress)
            if isinstance(raw, dict) and raw.get("failed"):
                return {"task_status": FAILED, "error": str(raw.get("error") or "Fehler"),
                        "retryable": bool(raw.get("retryable", True))}
            if isinstance(raw, dict):
                chat, speech = str(raw.get("chat") or ""), str(raw.get("speech") or raw.get("chat") or "")
            else:
                chat = speech = str(raw or "")
            return {"chat": chat, "speech": speech, "action": None, "image": None}
        manager.set_progress(task_id, current_step=self._BACKGROUND_STEPS.get(task_type, "Arbeite"), indeterminate=True)
        return self._handle_orchestrated_intent(text, intent)

    @staticmethod
    def _outcome_from_status(status) -> dict:
        if status is not None and status.status == COMPLETED and isinstance(status.result, dict):
            result = status.result
            return {"chat": str(result.get("chat") or ""), "speech": str(result.get("speech") or result.get("chat") or ""),
                    "action": result.get("action"), "image": result.get("image")}
        if status is not None and status.status == FAILED:
            message = failure_text(status, status.language == language.ENGLISH)   # 27.4: was, warum, was nun
        else:
            message = "Okay, abgebrochen." if status is not None and status.status == CANCELLED else \
                "Dabei ist etwas schiefgegangen."
        return {"chat": message, "speech": message, "action": None, "image": None}

    def _deliver_background_result(self, status) -> str:
        """Die Presence-Schicht stellt ein Ergebnis aus dem Hintergrund zu: Chat (mit task_id, `task_final`),
        Bild/Bühne, Gedächtnis, interactions.json (Regel 3), automatische Projektion. Gibt den Satz zum Sprechen
        zurück — sprechen tut die Presence-Schicht (über say_when_idle, nie ins offene Mikrofon)."""
        outcome = status.result if isinstance(status.result, dict) else {"chat": str(status.result or "")}
        chat = str(outcome.get("chat") or "")
        speech = str(outcome.get("speech") or chat)
        intent = str(status.meta.get("intent") or status.task_type)
        self_optimize.log_interaction(status.origin_text, chat, intent=intent, source="orchestrator",
                                      meta={"task_id": status.task_id, "background": True,
                                            "seconds": round(status.seconds(), 1), "status": status.status})
        self.memory.log_message("trinity", chat)
        self.broadcast({"type": "message", "role": "trinity", "text": chat, "task_id": status.task_id,
                        "task_type": status.task_type, "task_final": True})
        if status.status == COMPLETED:
            try:
                self._apply_outcome_effects(intent, outcome)
            except Exception as exc:  # noqa: BLE001 — Regel 4: der Text ist schon da
                logger.warning("Bild/Bühne zum Ergebnis nicht gezeigt: %s", exc)
            self._after_turn(status.origin_text, intent, {"reply": chat})
        return speech

    def _self_dev_stage(self, label: str, fraction: float | None = None) -> None:
        """Zwischenstand der Selbstentwicklung — nur innerhalb einer Aufgabe; dort auch Pause/Abbruch."""
        from backend.services.task_manager import current_task_id

        task_id = current_task_id()
        if task_id is None:
            return
        self.task_manager.set_progress(task_id, fraction, label)
        self.task_manager.add_update(task_id, label)
        self.task_manager.checkpoint(task_id)

    def _junior_blocked_outcome(self, text: str) -> dict:
        reply = junior.BLOCKED_REPLY_EN if self._reply_language(text) == language.ENGLISH else junior.BLOCKED_REPLY
        return {"chat": reply, "speech": reply, "action": None, "image": None}

    def _halt_blocks(self, intent: str) -> bool:
        return _halted(self) and intent not in HALT_ALLOWED_INTENTS

    def _halted_outcome(self, text: str) -> dict:
        if self._reply_language(text) == language.ENGLISH:
            reply = "I'm stopped right now. Say “resume” and I'll take that on."
        else:
            reply = "Ich bin gerade angehalten. Sag „weiter“, dann mache ich das."
        return {"chat": reply, "speech": reply, "action": None, "image": None}

    def _start_self_dev_task(self, wish: str | None = None) -> None:
        presence = getattr(self, "presence", None)
        if presence is None or not presence.enabled:
            threading.Thread(target=self.trigger_self_dev_cycle, kwargs={"wish": wish}, daemon=True).start()
            return
        self.task_manager.start_thread_task(
            "self_develop", lambda tid: self.trigger_self_dev_cycle(wait=True, wish=wish), "Selbstentwicklung",
            announce=False, pausable=True, meta={"subject": ""},
        )

    def _start_challenge_task(self) -> None:
        presence = getattr(self, "presence", None)
        if presence is None or not presence.enabled:
            threading.Thread(target=self.trigger_challenge_cycle, daemon=True).start()
            return
        # Der Lauf ist ein eigener Prozess im Sandkasten — mittendrin anhalten geht nicht
        self.task_manager.start_thread_task(
            "challenge", lambda tid: self.trigger_challenge_cycle(), "Trainingslager", announce=False,
            cancellable=False, pausable=False, meta={"subject": ""},
        )

    def _handle_projection_control(self, msg_type: str, projection_id: str) -> None:
        if msg_type == "projection_next":
            self.projection.next()
        elif msg_type == "projection_show":
            self.projection.show(projection_id)
        elif msg_type == "projection_remove":
            self.projection.remove(projection_id)
        else:
            self.projection.clear()

    def _projection_nodes(self) -> list[dict]:
        """Was die Builder-Liste im HUD zum Anklicken anbietet: die Knoten des Struktur-Graphen (Dienste,
        Agenten, Modelle, Speicher), die Python-Dateien der Agenten/Dienste und der Vault (Ordner + neueste Notizen)."""
        groups: list[dict] = []
        try:
            nodes = self.graph_state.snapshot().get("nodes", [])
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Graph für die Builder-Liste nicht verfügbar: %s", exc)
            nodes = []
        buckets: dict[str, list] = {}
        for node in nodes:
            buckets.setdefault(str(node.get("bucket") or "?"), []).append({
                "id": node.get("id"), "label": node.get("label") or node.get("id"), "node_type": node.get("type", ""),
                "state": node.get("state", ""),
            })
        groups += [{"name": name, "nodes": items} for name, items in buckets.items()]
        root = config_module.PROJECT_ROOT
        files = []
        for folder in ("backend/agents", "backend/services"):
            for path in sorted((root / folder).glob("*.py")):
                if path.name.startswith("_"):
                    continue
                rel = path.relative_to(root).as_posix()
                files.append({"id": f"file:{rel}", "label": path.name, "node_type": "file", "path": rel})
        groups.append({"name": "DATEIEN", "nodes": files})
        vault = self.memory.vault_path
        if vault is not None and Path(vault).is_dir():
            vault_nodes = [{"id": "vault_root", "label": "Vault-Übersicht", "node_type": "folder"}]
            try:
                folders = sorted(p.name for p in Path(vault).iterdir()
                                 if p.is_dir() and not p.name.startswith(".") and p.name != "rag_index")
            except OSError:
                folders = []
            vault_nodes += [{"id": f"vault:{name}", "label": f"{name}/", "node_type": "folder"} for name in folders]
            for note in self._memory_info().get("recent_notes", [])[:8]:
                vault_nodes.append({"id": f"vault:{note['path']}", "label": note["path"].split("/")[-1],
                                    "node_type": "note"})
            groups.append({"name": "VAULT", "nodes": vault_nodes})
        return groups

    # ------------------------------------------------------------------
    # Dateien im Chat (2026-10-27, Nutzer-Auftrag; attachments.py)
    # ------------------------------------------------------------------
    def clear_attachments(self) -> None:
        if self._attachments.clear():
            logger.info("Angehängte Datei aus dem Gespräch entfernt")
        self._broadcast_attachments()

    def _broadcast_attachments(self) -> None:
        """Das HUD zeigt die aktive Datei als Chip (mit ✕) — nur Name, Art, Größe, nie der Inhalt."""
        self.broadcast({"type": "attachments", "items": self._attachments.summary()})

    def _process_file_turn(self, text: str, attachments: list, speak: bool) -> dict:
        """2026-10-31: das Lesen und Beantworten steht als Aufgabe „Datei-Analyse“ in der Aufgaben-Leiste (läuft
        weiter in diesem Zug — eine getippte Nachricht hat ihren eigenen Thread, der Voice Loop wartet nie darauf)."""
        names = ", ".join(file_attachments.safe_name(item.get("name")) for item in attachments
                          if isinstance(item, dict))[:80]
        with self.task_manager.track("file_analysis", f"Datei-Analyse: {names}" if names else "Datei-Analyse",
                                     origin_text=text, meta={"subject": names}):
            return self._read_and_answer_files(text, attachments, speak)

    def _read_and_answer_files(self, text: str, attachments: list, speak: bool) -> dict:
        """Eine Nachricht MIT Datei ist eine Frage zur Datei: kein Stichwort im getippten Text (und erst recht
        keins IN der Datei — „Öffne …“, „Merk dir …“) löst einen Befehl aus. Ohne getippten Text fasst Trinity
        die Datei zusammen. In Chat, Sitzung und Logs steht nur der Platzhalter („📎 name (12 KB)“)."""
        typed = (text or "").strip()
        shown_files = [
            file_attachments.placeholder(
                file_attachments.safe_name(item.get("name")),
                item.get("size") if isinstance(item.get("size"), int) else len(str(item.get("data") or "")) * 3 // 4,
            )
            for item in attachments if isinstance(item, dict)
        ]
        shown = "\n".join([typed, *shown_files]) if typed else "\n".join(shown_files)
        self.broadcast({"type": "message", "role": "user", "text": shown})
        turn_language = self._reply_language(typed) if typed else getattr(self, "_conversation_language",
                                                                            language.GERMAN)
        self._conversation_language = turn_language
        self.tts.turn_language = turn_language
        self.orchestrator.turn_language = language.fixed_message_language(turn_language)
        self._note_missing_voice(turn_language)

        files, problems = file_attachments.decode_payloads(attachments, self.settings)
        read = [file_attachments.read_attachment(name, data, self.settings, stt=self.stt) for name, data in files]
        for att in read:
            if att.scan_images:
                self._recognize_scanned_pdf(att)
        if any(att.kind == "audio" for att in read) and not self.voice_loop_enabled:
            # Live-Test 2026-10-27 (echt): Whisper medium belegte nach einer Audiodatei 3 GB mehr und blieb geladen —
            # ohne Voice Loop braucht ihn niemand weiter
            unload = getattr(self.stt, "unload_model", None)
            if callable(unload):
                unload()
        problems += [f"{att.name}: {att.error}" for att in read if att.error]
        usable = [att for att in read if att.usable]
        if usable:
            self._earlier_file_talk.extend(self._file_talk)
            self._file_talk = []
            self._attachments.set(usable)
            self._broadcast_attachments()
            logger.info("Datei(en) im Chat: %s", ", ".join(f"{a.name} ({a.kind}, {a.chars} Zeichen)" for a in usable))
        if problems:
            problem_text = "Das konnte ich nicht lesen — " + " ".join(problems)
            if not usable:
                self_optimize.log_interaction(shown, problem_text, intent="attachment", source="orchestrator")
                self.memory.log_message("user", shown)
                self.memory.log_message("trinity", problem_text)
                self.broadcast({"type": "message", "role": "trinity", "text": problem_text})
                completed = self._speak_with_interrupt(problem_text, speak=speak)
                self.last_source = "orchestrator"
                return {"reply": problem_text, "source": "orchestrator", "interrupted": not completed}
            self.broadcast({"type": "message", "role": "trinity", "text": problem_text})
        if not typed:
            typed = (file_attachments.DEFAULT_QUESTION_EN if turn_language == language.ENGLISH
                     else file_attachments.DEFAULT_QUESTION)
        self._answer_tls.fresh_files = [att.name for att in usable]       # für _local_file_answer, nur dieser Zug
        try:
            return self._run_attachment_turn(typed, speak, logged_user=shown)
        finally:
            self._answer_tls.fresh_files = None

    def _file_talk_texts(self) -> frozenset:
        """Tagestest-Befund „datei-als-nutzerinfo“ (2026-10-30): alle Wortwechsel über Dateien von heute (dieser Lauf) —
        MemoryService beschriftet sie im Kontext, damit Datei-Inhalte nicht als Aussagen über den Nutzer gelten."""
        return frozenset([*getattr(self, "_file_talk", []), *getattr(self, "_earlier_file_talk", [])])

    def _turn_uses_the_file(self, text: str) -> bool:
        """Läuft diese Chat-Frage über die Datei im Gespräch? Eine Frage, die für sich steht („Wie viele Kontinente gibt
        es?“), nimmt den normalen Weg (Groq-Schnellweg) und verbraucht dabei einen Datei-Zug; eine, die ausdrücklich
        auf die Datei zeigt, hält sie wieder `keep_turns` Züge im Gespräch (attachments.about_files/refers_to_files)."""
        items = self._attachments.peek()
        if not file_attachments.about_files(text, items):
            self._attachments.use()
            self._broadcast_attachments()
            logger.info("Frage ohne Bezug zur Datei — normaler Weg: %r", text[:80])
            return False
        if file_attachments.refers_to_files(text, items):
            self._attachments.renew()
        return True

    def _run_attachment_turn(self, text: str, speak: bool, logged_user: str | None = None) -> dict:
        stream_id = self._stream_id() if self.streaming_enabled else None
        on_chunk = self._make_stream_broadcaster(stream_id) if stream_id else None
        answer = self._attachment_answer(text, on_chunk, logged_user or text)
        answer_meta = self._take_answer_meta()
        if stream_id:
            self.broadcast({"type": "stream_chunk", "stream_id": stream_id, "text": "", "done": True})
        self._broadcast_trinity_message(answer["text"], stream_id=stream_id, meta=answer_meta)
        self._broadcast_attachments()                       # ein Zug weniger — oder die Datei ist jetzt weg
        completed = self._speak_with_interrupt(answer["text"], speak=speak)
        self.last_source = answer.get("source")
        return {"reply": answer["text"], "source": answer["source"], "interrupted": not completed}

    def _attachment_answer(self, text: str, on_chunk, logged_user: str) -> dict:
        """Kleine Dateien liest das lokale Modell ganz (mit Gedächtnis, ohne Groq und ohne Cloud-Rückfall — die
        Datei steckt im System-Prompt). Größere gehen durch die Datenschleuse zu Gemini (Nutzer-Entscheidung
        2026-10-27); geht das nicht, liest das lokale Modell die passenden Stellen und sagt das dazu. Bilder
        beantwortet VisionService (Gemini, Datenschleuse "bild")."""
        started = time.monotonic()  # Vorschlag a: Dauer im Antwort-Trace
        items = self._attachments.use()
        limits = self.attachment_settings
        english = self._reply_language(text) == language.ENGLISH
        images = [att for att in items if att.kind == "image"]
        documents = [att for att in items if att.kind != "image"]
        route, excerpt = "lokal", False
        result: dict | None = None
        if images:
            described = []
            for att in images:
                question = text if not documents else "Beschreibe das Bild genau, samt allem lesbaren Text."
                behavior = self._setup_behavior()
                formal = bool(behavior) and behavior.get("address") == "sie"
                reply = self.vision.analyze_image_bytes(att.image_bytes,
                                                        prompt=file_attachments.vision_prompt(question, formal=formal))
                if reply:
                    described.append((att, str(reply).strip()))
            route = "bild"
            if not documents:
                if described:
                    answer = described[0][1] if len(described) == 1 else "\n".join(
                        f"{att.name}: {reply}" for att, reply in described)
                    used_cloud = (self.cloud.last_usage() or {}).get("provider") == self.vision.cloud_provider
                    source = f"cloud-{self.vision.cloud_provider}" if used_cloud else f"ollama-{self.vision.model}"
                    result = {"text": answer, "source": source}
                else:
                    result = {"text": self._vision_unavailable_text(english), "source": "orchestrator"}
                    # 2026-10-29 (Ausfalltest): das nicht auswertbare Bild blieb im Gespräch, die nächste, ganz andere
                    # Frage landete wieder beim Bild und bekam dieselbe Absage — es fliegt raus, der Nutzer hängt es neu an
                    if self._attachments.clear():
                        self._broadcast_attachments()
            else:
                documents += [file_attachments.Attachment(att.name, "image", att.size, text=f"Bildinhalt: {reply}")
                              for att, reply in described]
        if result is None:
            total = sum(att.chars for att in documents)
            if total > int(limits["local_max_chars"]):
                result = self._document_via_cloud(documents, text)
                if result is not None:
                    route = "gemini"
            if result is None:
                block, excerpt = file_attachments.context_block(documents, text, int(limits["local_max_chars"]))
                note = ""
                if excerpt:
                    note = ("(The file is too big to read in full here — I read the matching parts.) " if english
                            else "(Die Datei ist zu groß, um sie hier ganz zu lesen — ich habe die passenden Stellen "
                                 "gelesen.) ")
                    if on_chunk is not None:
                        on_chunk(note)
                result = self._local_file_answer(text, block, on_chunk)
                if note and result.get("source") != "fallback":
                    result = {**result, "text": note + str(result.get("text", ""))}
                route = "lokal" if route != "bild" else "bild+lokal"

        self._answer_tls.meta = self._answer_meta(result.get("source"))
        if result.get("source") == "fallback":
            result = self._explain_fallback(result)
        meta: dict = {"attachments": [{**att.summary(), "route": route, "excerpt": excerpt} for att in items]}
        last_decision = getattr(self.router, "last_decision", None)
        decision = last_decision() if callable(last_decision) and "lokal" in route else None
        if isinstance(decision, RoutingDecision):
            meta["routing"] = decision.model_dump()
        if result.get("source") not in ("fallback", "orchestrator"):
            self._mark_turn(meta)
        self._record_trace("vision" if "bild" in route else "document", result, started, meta.get("turn_id"))
        self._record_basis("vision" if "bild" in route else "document", result, meta.get("turn_id"),
                           [{"name": att.name, "kind": att.kind, "route": route, "excerpt": bool(excerpt)}
                            for att in items])
        result = {k: v for k, v in result.items() if k != "basis"}
        self_optimize.log_interaction(logged_user, result["text"], intent="default", source=result["source"], meta=meta)
        self.memory.log_message("user", logged_user)
        self._file_talk.append(str(logged_user).strip())
        if result.get("source") != "fallback":
            self.memory.log_message("trinity", result["text"])
            self._file_talk.append(str(result["text"]).strip())
        self._compress_later()
        return result

    def _local_file_answer(self, text: str, block: str, on_chunk) -> dict:
        # Tagestest-Befund „datei-fokus“ (2026-10-29, echt, lange Sitzung m19/m14): „Fass das kurz zusammen.“ zur neuen
        # Datei fasste das ganze Gespräch samt früherer Dateien zusammen, das Reisebudget bekam den „Transporter“ aus dem
        # Umzugsplan — die Wortwechsel zu den alten Dateien standen in [AKTIV], die Anweisung „nur dieser Datei“ half nicht
        context = self.memory.get_context(current_message=text, model_router=self.router,
                                          skip_texts=frozenset(self._earlier_file_talk),
                                          file_texts=self._file_talk_texts(), context_id=self.context,
                                          confidential_ok=True)   # local_only
        system_prompt = (context["combined"] or SYSTEM_PROMPT_DEFAULT) + "\n\n" + block
        system_prompt += VOICE_STYLE_INSTRUCTION + honesty_instruction() + self._style_reminder()
        reply_lang = self._reply_language(text)
        english = reply_lang == language.ENGLISH
        system_prompt += language.reply_instruction(reply_lang)
        question = text
        fresh = getattr(self._answer_tls, "fresh_files", None)
        if fresh:
            # Tagestest 2026-10-30 (Nachmessung m19): auch ohne die Wortwechsel zu früheren Dateien las qwen2.5:7b
            # „Fass das kurz zusammen.“ als „fass das Gespräch zusammen“ — die eben angehängte Datei steht jetzt dabei
            names = ", ".join(f"„{name}“" for name in fresh)
            question += (f"\n\n(This refers to the file I just attached: {names}.)" if english
                         else f"\n\n(Gemeint ist die eben angehängte Datei {names}.)")
        kwargs = {"task_type": "default", "local_only": True,
                  "timeout_seconds": float(self.attachment_settings["local_timeout_seconds"])}
        if on_chunk is not None:
            kwargs["on_chunk"] = on_chunk
        with interactive_turn():
            result = self.router.ask(system_prompt, [{"role": "user", "content": question}], **kwargs)
        return _with_basis(result, context)

    def _document_via_cloud(self, documents: list, text: str) -> dict | None:
        """Große Datei -> Gemini, durch die Datenschleuse (task_type "document": nur document_providers, bereinigt,
        neutraler System-Prompt, kein Verlauf, kein Gedächtnis). None -> lokal mit Auszug (Regel 4)."""
        limits = self.attachment_settings
        provider = str(limits.get("cloud_provider") or "").strip().lower()
        if not provider or self.cloud is None or not self.cloud.is_usable(provider):
            return None
        message = file_attachments.document_message(documents, text)
        models = limits.get("cloud_models") if isinstance(limits.get("cloud_models"), list) else [""]
        for model in models or [""]:
            try:
                reply = self.cloud.call_sync(provider, str(model or "") or None, [{"role": "user", "content": message}],
                                             system_prompt="", max_tokens=2048,
                                             timeout=float(limits["cloud_timeout_seconds"]), task_type="document")
            except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben lokal
                logger.info("Datei über %s/%s nicht beantwortet: %s", provider, model or "Standard", exc)
                if getattr(exc, "kind", "") in ("blocked", "no_key", "sdk_missing", "daily_quota"):
                    return None
                continue
            answer = str(reply.get("text") or "").strip()
            if answer:
                return {"text": answer, "source": f"cloud-{provider}"}
        return None

    def _recognize_scanned_pdf(self, att) -> None:
        """Nutzer-Auftrag 2026-10-27: eingescannte PDFs — jede Seite als Bild zur Texterkennung (VisionService, also
        Gemini durch die Datenschleuse "bild", Nutzer-Entscheidung 2026-10-22). Danach ist es eine Textdatei."""
        pages = []
        for number, image in enumerate(att.scan_images or [], start=1):
            text = self.vision.analyze_image_bytes(image, prompt=file_attachments.OCR_PROMPT)
            if text:
                pages.append(f"--- Seite {number} (Texterkennung) ---\n{str(text).strip()}")
        att.scan_images = None
        if pages:
            att.text = "\n\n".join(pages)
            logger.info("Eingescannte PDF %s: %d Seite(n) per Texterkennung gelesen", att.name, len(pages))
        else:
            att.error = ("ist eingescannt, und die Texterkennung über Gemini ging gerade nicht — "
                         + self._vision_unavailable_text(False).rstrip(".").split(": ", 1)[-1] + ".")

    def _vision_unavailable_text(self, english: bool) -> str:
        reason = {
            "cloud_unavailable": "Gemini ist für Bilder nicht eingerichtet (Models-Panel)",
            "cloud_failed": "Gemini hat gerade nicht geantwortet — versuch es gleich noch einmal",
            "cloud_auth": "Gemini lehnt den API-Key ab — bitte im Models-Panel prüfen",
            "memory": "zu wenig freier Arbeitsspeicher für das lokale Bildmodell",
            "model_missing": "das lokale Bildmodell ist nicht installiert (laden im Panel Models, ca. 8 GB)",
            "local_refused": "das lokale Bildmodell konnte mit diesem Bild nichts anfangen (für Bilder Gemini im Models-Panel einrichten)",
        }.get(getattr(self.vision, "last_error", None) or "", "die Bildanalyse ist ausgeschaltet (vision.enabled)")
        text = f"Das Bild kann ich gerade nicht auswerten: {reason}."
        return user_messages.to_english(text) if english else text

    def run_conversation_cycle(self, text_source=None, hint_on_silence: bool = True) -> dict:
        """
        Ein einzelner Voice-Loop-Zyklus. `text_source` (optional): Callable
        ohne Argumente, das einen Text zurückgibt — ersetzt die echte
        Mikrofonaufnahme (für Tests ohne Mikrofon/Audio-Hardware, siehe
        Test-Suite). Ohne `text_source` läuft der echte Pfad über STTService.

        `hint_on_silence=False` (Win+J-Einzelzyklus): nach 30s Stille KEIN "Wake-Word nicht erkannt?
        Versuche Win+J"-Hinweis — der Nutzer hat Win+J ja gerade gedrückt.
        """
        self._set_state("listening")

        if text_source is not None:
            user_text = text_source()
            self._set_state("thinking")
        else:
            audio = self.stt.record_until_silence(abort_check=self._recording_should_abort)
            if audio.size == 0:
                # Beta 1.3: beides liefert leeres Audio — nur STTService weiß,
                # ob überhaupt ein Eingabestream geöffnet werden konnte.
                if self.stt.input_available is False:
                    return {"skipped": True, "reason": "no_microphone"}
                # Beta 2.2: eine anstehende Ansage hat die Aufnahme abgebrochen —
                # das ist keine Stille, kein Wake-Word-Hinweis.
                if hint_on_silence and not self._has_pending_speech() and not self.mic_muted:
                    self._maybe_hint_wake_word()
                return {"skipped": True, "reason": "no_speech"}
            self._set_state("thinking")
            user_text = self.stt.transcribe(audio)
            # gesprochene Sprache laut faster-whisper — verlässlicher als jede Text-Heuristik (handle_user_text)
            self._heard_language = (user_text, getattr(self.stt, "last_language", None))

        if not user_text or not user_text.strip():
            self._set_state("idle")
            return {"skipped": True, "reason": "empty_transcript"}

        self._heard_speech = True  # 2.2: ab jetzt braucht niemand mehr den Wake-Word-Hinweis
        result = self.process_turn(user_text)
        self._set_state("idle")
        return {
            "skipped": False,
            "user_text": user_text,
            "reply": result["reply"],
            "source": result["source"],
            "interrupted": result["interrupted"],
        }

    def _proactive_prefs(self) -> dict:
        """38.5: was der Nutzer für proaktive Hinweise eingestellt hat (für das Meldungen-Panel)."""
        from backend.services.proactive_agent import KINDS

        cfg = self.settings.get("proactive") or {}
        paused_until = str(cfg.get("paused_until") or "")
        try:
            paused = bool(paused_until) and datetime.fromisoformat(paused_until) > datetime.now(timezone.utc)
        except (TypeError, ValueError):
            paused = False
        day, count = self._hint_tally
        return {"enabled": bool(self.proactive_agent.enabled), "speak": cfg.get("speak", True) is not False,
                "quiet_hours": str(cfg.get("quiet_hours") or ""), "max_per_day": self._hint_limit(),
                "muted": sorted(self.proactive_agent.muted), "paused_until": paused_until if paused else "",
                "today": count if day == datetime.now().date() else 0,
                "kinds": {kind: spec[0] for kind, spec in KINDS.items()}}

    def _hint_limit(self) -> int:
        try:
            return max(0, int((self.settings.get("proactive") or {}).get("max_per_day", 8)))
        except (TypeError, ValueError):
            return 8

    def _proactive_gate(self, now: datetime | None = None) -> str:
        """38.3/38.5 und Tageszyklus 11.6: "wait" (jetzt nichts abholen — nichts wird verbraucht, der Hinweis kommt
        später), "text" (nur Chat und HUD, keine Stimme) oder "speak". Schlaf, Pause, Ruhezeiten und die Höchstzahl pro
        Tag warten; Standby und `proactive.speak: false` zeigen nur Text — Trinity weckt sich dafür nie selbst auf."""
        now = now or datetime.now().astimezone()
        cfg = self.settings.get("proactive") or {}
        state = getattr(self.cycle, "state", day_cycle.WORK)
        if state == day_cycle.SLEEP:
            return "wait"
        try:
            if datetime.fromisoformat(str(cfg.get("paused_until") or "")) > now:
                return "wait"
        except (TypeError, ValueError):
            pass
        quiet = str(cfg.get("quiet_hours") or "")
        if quiet and day_cycle.in_window(now, quiet):
            return "wait"
        day, count = self._hint_tally
        limit = self._hint_limit()
        budget_waiting = getattr(self.proactive_agent.budget_guard, "pending_voice_notice", False) is True
        if limit and day == now.date() and count >= limit and not budget_waiting:   # Budget ist nie gedeckelt
            return "wait"
        if state == day_cycle.STANDBY or cfg.get("speak", True) is False:
            return "text"
        return "speak"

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
        dort erscheint, wo `app.js` tatsächlich hinschaut.

        Zieldatei 38 (2026-11-21, PROTOTYP): vorher entscheidet _proactive_gate, ob jetzt überhaupt, und ob mit Stimme.
        Jeder Hinweis landet mit Grund, Datengrundlage und Ablauf im Meldungen-Verlauf (Kategorie `hinweis`). 38.4: ein
        Hinweis ist nie eine Handlung — hier wird nur gezeigt, gesprochen und protokolliert."""
        if _halted(self):
            return                       # 30.6 Kill Switch: angehalten heißt auch still
        now = datetime.now().astimezone()
        gate = self._proactive_gate(now)
        if gate == "wait":
            return
        message = self.proactive_agent.maybe_get_message()
        if message:
            logger.info("Proaktive Nachricht: %s", message)
            level = "warning" if "Budget" in message or "budget" in message else "info"
            info = getattr(self.proactive_agent, "last_reason", None)
            info = info if isinstance(info, dict) else {}
            kind = str(info.get("kind") or "sonstig")
            expires = datetime.now(timezone.utc) + timedelta(hours=float(info.get("hours") or 24))
            try:
                # Verlauf nur mit festem Systemtext, wo der Satz Inhalte trägt (Fakt, Ziel) — nie Gedächtnis in JSON
                self.log_event(f"hint-{kind}", info.get("history") or message, level=level,
                               priority="normal" if kind == "budget" else "niedrig", category="hinweis",
                               reason=info.get("reason", ""), basis=info.get("basis", ""),
                               expires=expires.isoformat(timespec="seconds"), bundle=True)
            except Exception as exc:  # noqa: BLE001 — Regel 4: der Hinweis selbst geht trotzdem raus
                logger.debug("Hinweis nicht im Verlauf: %s", exc)
            day, count = self._hint_tally
            self._hint_tally = (now.date(), count + 1 if day == now.date() else 1)
            self.broadcast({"type": "message", "role": "trinity", "text": message})
            self.notify(message, level=level)
            if gate == "speak":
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
                    if self._voice_test_active.is_set():   # Anhang D.7: Mikrofon-Test im Setup läuft
                        time.sleep(0.2)
                        continue
                    if self.mic_muted:
                        # E.1 Mikrofon stumm: der Loop hört nicht zu, Win+J nimmt genau einmal auf (_on_manual_wake).
                        # Vorgemerkte Ansagen hängen sonst ewig, denn zwischen zwei Zyklen kommt es nicht mehr.
                        if self.state == "listening":
                            self._set_state("idle")
                        self._speak_pending()
                        time.sleep(0.2)
                        continue
                    if self._game_mode_active.is_set():
                        # Phase 7.3: Game Modus pausiert den Dauer-Loop (kein
                        # STT/LLM/TTS-Overhead während gespielt wird) — nur
                        # Wake-Word (siehe _enter_game_mode) und Win+J bleiben
                        # als Einstieg aktiv, siehe _on_manual_wake().
                        time.sleep(1)
                        continue
                    cycle = self.run_conversation_cycle()
                    if isinstance(cycle, dict) and cycle.get("reason") == "no_microphone":
                        # 2.1: ohne Mikrofon gibt es kein offenes Mikrofon, in das Trinity
                        # hineinsprechen könnte — eine anstehende Ansage (Begrüßung) darf
                        # nicht ewig in der Warteschlange hängen.
                        self._speak_pending()
                        self._handle_no_microphone()
                        continue
                    self._microphone_recovered_if_needed()
                    self._speak_pending()
                    self._maybe_speak_proactive_message()
                except Exception as exc:  # noqa: BLE001 — Regel 4/kritische Regel: nie einfrieren
                    logger.error("Voice-Loop-Zyklus fehlgeschlagen, mache trotzdem weiter: %s", exc)
                    self._set_state("idle")
                    time.sleep(1)

        self._loop_thread = threading.Thread(target=_loop, daemon=True)
        self._loop_thread.start()
        self.wake_word.start(conversation_loop_active=True)

    def _handle_no_microphone(self) -> None:
        """Beta 1.3: ohne Mikrofon scheiterte record_until_silence() sofort und
        der Voice Loop drehte OHNE Pause im Kreis (State-Broadcast +
        interactions.json-Schreibzugriff im Millisekundentakt). Jetzt: einmal
        verständlich melden, Status auf idle, dann alle
        NO_MICROPHONE_RETRY_SECONDS erneut versuchen — wird ein Mikrofon
        angeschlossen, läuft Trinity ohne Neustart weiter."""
        self._set_state("idle")
        first_time = self.notice(
            "no_microphone", user_messages.NO_MICROPHONE_CHAT, level="warning",
            sticky=True, min_interval=24 * 3600,
        )
        if first_time:
            self._speak_notice(user_messages.NO_MICROPHONE_SPOKEN)  # 2.2: aktiv sagen, nicht nur schreiben
        time.sleep(NO_MICROPHONE_RETRY_SECONDS)

    # ------------------------------------------------------------------
    # Beta 2.1/2.2 — Ansagen, Wake-Word-Hinweis, Kalibrierung
    # ------------------------------------------------------------------
    def _speak_notice(self, text: str) -> None:
        """Systemansage per pyttsx3 (schnell, kein XTTS-Kaltstart) in einem
        eigenen Thread — ohne Unterbrechungs-Monitor: läuft nur, wenn es gerade
        kein Mikrofon gibt, da gäbe es nichts zu unterbrechen. Regel 2: läuft
        weiter über TTSService (engine-Override), kein direkter pyttsx3-Aufruf."""
        if getattr(self, "text_only", False) or self.voice_muted:
            return

        def _run():
            try:
                logger.info("Systemansage: %s", text)
                self.tts.speak(text, engine="pyttsx3")
            except Exception as exc:  # noqa: BLE001 — Regel 4: eine Ansage darf nie crashen
                logger.warning("Systemansage konnte nicht gesprochen werden: %s", exc)

        threading.Thread(target=_run, daemon=True).start()

    def _has_pending_speech(self) -> bool:
        return not self._pending_speech.empty()

    def _recording_should_abort(self) -> bool:
        """Wird von STTService.record_until_silence() bei jedem Frame gefragt, solange noch
        nichts gesagt wurde. Zwei Aufgaben: (1) eine anstehende Ansage beendet die Aufnahme;
        (2) sobald der Aufnahmestrom wieder öffnet, wird ein zuvor gemeldetes fehlendes
        Mikrofon SOFORT als zurück gemeldet — real gefunden: am Ende der Aufnahme kam die
        Meldung erst nach bis zu 30s Stille (stt.no_speech_timeout_seconds)."""
        if "no_microphone" in self._active_notices:
            self._microphone_recovered_if_needed()
        muted = self.mic_muted and not self._push_to_talk.is_set()   # E.1: Stummschalten beendet die Aufnahme sofort
        return self._has_pending_speech() or self._voice_test_active.is_set() or muted

    def say_when_idle(self, text: str) -> None:
        """Spricht `text`, ohne in ein offenes Mikrofon hinein zu reden: läuft
        der Voice Loop, wird die Ansage vorgemerkt und zwischen zwei Zyklen
        gesprochen (die laufende Aufnahme bricht dafür sofort ab, siehe
        STTService.record_until_silence abort_check); ohne Loop sofort."""
        if self._loop_running:
            self._pending_speech.put(text)
        else:
            threading.Thread(target=self._speak_now, args=(text,), daemon=True).start()

    def _speak_now(self, text: str) -> None:
        """Ohne Voice Loop: sprechen und danach den Zustand zurücksetzen. Live-Test 2026-10-31 (echt): vorher blieb
        Trinity nach jeder Ansage (Lernen fertig, Recherche fertig) auf „speaking“ stehen — das HUD zeigte SPEAKING,
        und die Presence-Schicht hielt Trinity für beschäftigt und sagte nie wieder einen Meilenstein an."""
        try:
            self._speak_with_interrupt(text)
        finally:
            with self._text_turns_lock:
                busy = self._text_turns > 0
            self._set_state("thinking" if busy else "listening" if self._loop_running else "idle")

    def _speak_pending(self) -> None:
        while True:
            try:
                text = self._pending_speech.get_nowait()
            except queue.Empty:
                return
            self._speak_with_interrupt(text)
            self._set_state("idle")

    def _maybe_hint_wake_word(self) -> None:
        """2.2: Nach 30s (stt.no_speech_timeout_seconds) ohne erkannte Sprache
        zeigt der Chat EINMAL pro Sitzung, was helfen kann — solange noch nie
        etwas verstanden wurde. Danach nie wieder (sonst würde jede ruhige
        Minute eine Meldung erzeugen)."""
        if self._heard_speech or self._wake_hint_shown:
            return
        self._wake_hint_shown = True
        self.notice(
            "wake_hint", user_messages.WAKE_WORD_HINT, level="info",
            action=user_messages.ACTION_CALIBRATE_MIC, min_interval=0,
        )

    PREVIEW_TEXT = {"de": "Hallo, ich bin Trinity. So klinge ich mit diesen Einstellungen.",
                    "en": "Hi, I am Trinity. This is how I sound in English."}

    def _tts_preview(self, data: dict) -> None:
        """Anhang D.7 „Probe sprechen“: die Auswahl gilt sofort (bis zum Neustart, gespeichert wird erst mit „Fertig“),
        gesprochen wird ein fester Satz — über say_when_idle, also nie in ein offenes Mikrofon hinein."""
        voice_en = data.get("voice_en")
        piper_voice = data.get("piper_voice")
        self.tts.apply_voice({"voice_de": data.get("voice_de"), "rate": data.get("rate"), "pitch": data.get("pitch"),
                              "kokoro": {"voice_en": voice_en} if isinstance(voice_en, str) else {},
                              "piper": {"voice": piper_voice} if isinstance(piper_voice, str) else {}})
        if data.get("engine") in ("piper", "pyttsx3"):
            self.tts.engine = data["engine"]
        self.say_when_idle(self.PREVIEW_TEXT["en" if data.get("lang") == "en" else "de"])

    def _piper_voice_get(self, voice) -> None:
        """Anhang D.7: eine Piper-Stimme auf Knopfdruck laden (Setup), Fortschritt und Ergebnis per Broadcast."""
        if voice not in piper_voices.VOICES:
            self.broadcast({"type": "piper_voice_done", "voice": voice if isinstance(voice, str) else "", "ok": False,
                            "message": "Diese Stimme kennt Trinity nicht."})
            return

        def run() -> None:
            ok, message = piper_voices.download(voice, lambda fraction: self.broadcast(
                {"type": "piper_voice_progress", "voice": voice, "fraction": round(fraction, 2)}))
            self.broadcast({"type": "piper_voice_done", "voice": voice, "ok": ok, "message": message})

        threading.Thread(target=run, name="task-piper-voice", daemon=True).start()

    def _mic_test(self, device: str | None) -> None:
        """Anhang D.7 Mikrofon-Test („Sprich einen Satz“) mit dem im Setup gewählten Gerät. Der Voice Loop pausiert
        so lange, damit Trinity den Testsatz nicht als Frage beantwortet. Ergebnis per Broadcast."""
        if not self._mic_test_lock.acquire(blocking=False):
            return
        self._voice_test_active.set()
        previous = self.stt.input_device_name
        result = {"type": "mic_test_result", "ok": False, "text": ""}
        try:
            if device is not None:
                self.stt.input_device_name = device or None
            deadline = time.monotonic() + 10
            audio = self.stt.record_until_silence(abort_check=lambda: time.monotonic() > deadline)
            text = self.stt.transcribe(audio).strip() if getattr(audio, "size", 0) else ""
            if text:
                result.update(ok=True, text=text, message=f"Verstanden: „{text}“")
            else:
                result["message"] = ("Ich habe nichts verstanden. Ist das richtige Mikrofon gewählt und nicht "
                                     "stummgeschaltet? Sprich etwas lauter oder näher am Mikrofon.")
        except Exception as exc:  # noqa: BLE001 — Regel 4/10
            logger.warning("Mikrofon-Test fehlgeschlagen: %s", exc)
            result["message"] = "Das Mikrofon ließ sich nicht öffnen. Wähle ein anderes oder prüfe den Anschluss."
        finally:
            self.stt.input_device_name = previous
            self._voice_test_active.clear()
            self._mic_test_lock.release()
        self.broadcast(result)

    def _calibrate_microphone(self) -> None:
        """2.2 "Mikrofon kalibrieren": 5s Umgebungsgeräusche messen, die
        Schwellen live übernehmen UND in settings.json festhalten (überlebt den
        Neustart). Läuft in einem eigenen Thread (blockiert 5s). Läuft schon eine
        Messung (Doppelklick, Hinweis-Knopf + HUD-Knopf), tut ein zweiter Aufruf nichts."""
        if not self._calibration_lock.acquire(blocking=False):
            return
        try:
            self.notice("calibrating", user_messages.CALIBRATING, level="info", min_interval=0)
            self._wait_until_quiet(CALIBRATION_QUIET_WAIT_SECONDS)
            try:
                result = self.stt.calibrate(5.0)
            except Exception as exc:  # noqa: BLE001 — Regel 4/10: ein Audiotreiber-Problem ist kein Absturz
                logger.warning("Mikrofon-Kalibrierung fehlgeschlagen: %s", exc)
                result = None
            if result is None:
                self.notice("calibration_failed", user_messages.CALIBRATION_NO_MIC, level="warning", min_interval=0)
                return
            update_settings({"stt": {
                "energy_threshold": round(result["energy_threshold"], 5),
                "interrupt_energy_threshold": round(result["interrupt_energy_threshold"], 5),
            }})
            self.broadcast({"type": "system_notice_clear", "code": "wake_hint"})  # Hinweis ist erledigt
            self.notice("calibrated", user_messages.calibrated(result["ambient"] * 100), level="ok", min_interval=0)
        finally:
            self._calibration_lock.release()

    def _wait_until_quiet(self, max_seconds: float) -> None:
        """Wartet, bis Trinity nicht mehr spricht und keine Ansage ansteht (höchstens `max_seconds`).
        Danach wird trotzdem gemessen — die Empfindlichkeit ist ohnehin nach oben begrenzt."""
        deadline = time.monotonic() + max(0.0, max_seconds)
        while time.monotonic() < deadline and (self.state == "speaking" or self._has_pending_speech()):
            time.sleep(0.25)

    def _mic_ok(self) -> bool:
        """Blockierend (Mikrofon-Probe, wenn der Zustand noch unbekannt ist) — nur im Executor aufrufen."""
        if self.stt.input_available is not None:
            return bool(self.stt.input_available)
        return bool(probe_input_device(self.stt.input_device_name))

    def _collect_capabilities(self) -> list[dict]:
        """Zustand für die Übersicht des ersten Starts einsammeln (blockierend:
        Mikrofon-Probe, ggf. ein Ollama-Aufruf) — läuft im Executor."""
        health = self.health
        if health.get("ollama") is None and self.local.enabled:
            health = self.local.health()
            self.apply_ollama_health(health)
        return user_messages.capabilities(
            mic_ok=self._mic_ok(),
            voice_loop=self.voice_loop_enabled,
            builder_enabled=bool(cfg_get(self.settings, "builder.enabled", True)),
            builder_shortcut=str(cfg_get(self.settings, "shortcuts.builder", "Alt+B")),
            dashboard_enabled=bool(cfg_get(self.settings, "dashboard.enabled", True)),
            dashboard_running=self.dashboard_running,
            dashboard_port=int(self.dashboard_port),
            vision_enabled=bool(cfg_get(self.settings, "vision.enabled", False)),
            vision_model=str(cfg_get(self.settings, "vision.model", "qwen3-vl:8b")),
            ollama_up=(health.get("ollama") if self.local.enabled else None),
            installed_models=list(health.get("models") or []),
            registered=self._registered_capabilities(),
        )

    def _registered_capabilities(self) -> list[dict]:
        """v7.2 §4.2: was aktive Module über `capability.register` anmelden; Fehler = nichts (Regel 4)."""
        try:
            return self.extensions.capabilities()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Fähigkeiten der Module nicht lesbar: %s", exc)
            return []

    def _microphone_recovered_if_needed(self) -> None:
        if self.stt.input_available is True and self.clear_notice("no_microphone"):
            self.notice("microphone_back", user_messages.MICROPHONE_BACK, level="ok", min_interval=0)

    def _on_manual_wake(self) -> None:
        # Game Modus pausiert den Dauer-Loop (_game_mode_active) ohne
        # _loop_running zurückzusetzen — ein Wake muss dann trotzdem einen
        # echten Zyklus auslösen, nicht nur ein stilles wake_ack senden.
        if self._loop_running and not self._game_mode_active.is_set() and not self.mic_muted:
            logger.info("Win+J: Dauer-Loop läuft bereits, keine zweite Aufnahme gestartet")
            self.broadcast({"type": "wake_ack"})
            return
        logger.info("Win+J/Wake-Word: starte einmaligen Zyklus (Voice Loop aus, Game Modus oder Mikrofon stumm)")
        threading.Thread(target=self._manual_wake_cycle, daemon=True).start()

    # ------------------------------------------------------------------
    # Audio-Mute (Zieldatei Anhang E.1, Nutzer-Entscheidung 13.11.: zwei getrennte Tasten)
    # ------------------------------------------------------------------
    def mute_message(self) -> dict:
        return {"type": "mute_state", "mic": self.mic_muted, "voice": self.voice_muted}

    def set_mute(self, channel: str, muted: bool) -> None:
        """`mic`: der Voice Loop und das Wake-Word hören nicht mehr zu (eine laufende Aufnahme endet sofort), Win+J
        bleibt. `voice`: Antworten nur als Text, laufendes Sprechen endet sofort, `tts_done` kommt weiter."""
        if channel not in audio_mute.CHANNELS:
            return
        if channel == "mic":
            self.mic_muted = muted
            if muted:
                self.wake_word.stop()
            elif not self.voice_loop_enabled or self._game_mode_active.is_set():
                self.wake_word.start(conversation_loop_active=False)
        else:
            self.voice_muted = muted
            if muted:
                self.stop_speech()
        audio_mute.save({"mic": self.mic_muted, "voice": self.voice_muted})
        logger.info("Audio-Mute: %s %s", "Mikrofon" if channel == "mic" else "Stimme", "stumm" if muted else "an")
        self_optimize.log_event("audio_mute", channel=channel, muted=muted)
        self.broadcast(self.mute_message())

    def stop_speech(self) -> None:
        """Beendet das laufende Sprechen wie ein Hineinsprechen (TTSService prüft das Ereignis je Block)."""
        event = self._current_interrupt
        if event is not None:
            event.set()

    # ------------------------------------------------------------------
    # Globaler Kill Switch (Zieldatei 30.6, PROTOTYP 2026-11-17)
    # ------------------------------------------------------------------
    def halt_message(self) -> dict:
        return {"type": "halt_state", "halted": self.task_manager.halted}

    def stop_all(self, source: str) -> str:
        """„Alles stoppen“: bricht jede abbrechbare Aufgabe ab, verwirft wartende Lern- und Fugu-Aufträge, beendet
        offene Code-Aufträge und das Sprechen und sperrt neue Hintergrundarbeit bis resume_all(). Gilt nur zur
        Laufzeit — nach einem Neustart ist Trinity ohnehin in einem sicheren Zustand."""
        result = self.task_manager.halt()
        for agent in (getattr(self, "learn_agent", None), getattr(self, "fugu", None)):
            if agent is not None and hasattr(agent, "pending"):
                agent.pending = None
        learn = getattr(self, "learn_agent", None)
        if learn is not None and getattr(learn, "task_manager", None) is None:
            learn.cancel_session()          # ohne Presence-Schicht läuft das Lernen nicht im TaskManager
        for session in list(getattr(self, "_code_sessions", {}).values()):
            session.cancel.set()
        for pending in list(getattr(self, "_code_pending", {}).values()):
            pending[0].set()                # offene Rückfragen = nein
        for host in list(getattr(self, "_module_hosts", {}).values()):
            host.stop()                     # Code-Module: Prozess sofort beenden (Marketplace Schritt 9b)
        if getattr(self, "dock", None) is not None:
            self.dock.stop()
        self.stop_speech()
        still = [status.description for task_id in result["still_running"]
                 if (status := self.task_manager.get_status(task_id)) is not None]
        logger.warning("Kill Switch (%s): %d abgebrochen, %d laufen zu Ende", source, len(result["cancelled"]), len(still))
        self_optimize.log_event("kill_switch", action="stop", source=source, cancelled=len(result["cancelled"]),
                                still_running=len(still))
        self.log_event("kill-switch", "Alles gestoppt", level="warning")
        self.broadcast(self.halt_message())
        self.broadcast(self._task_update_message())
        if self.orchestrator.turn_language == language.ENGLISH:
            reply = "Okay, everything stopped. I won't start any background work until you say “resume”."
            return reply + (f" Still finishing: {', '.join(still)}." if still else "")
        reply = "Okay, alles gestoppt. Neue Arbeit im Hintergrund starte ich erst wieder, wenn du „weiter“ sagst."
        return reply + (f" Noch zu Ende läuft: {', '.join(still)}." if still else "")

    def resume_all(self, source: str) -> str:
        was_halted = self.task_manager.release()
        if getattr(self, "dock", None) is not None:
            self.dock.resume()
        if was_halted:
            logger.info("Kill Switch aufgehoben (%s)", source)
            self_optimize.log_event("kill_switch", action="resume", source=source)
            self.log_event("kill-switch", "Weiter nach Kill Switch")
            self.broadcast(self.halt_message())
        if self.orchestrator.turn_language == language.ENGLISH:
            return "Okay, I'm back. I'll take new tasks again."
        return "Okay, ich mache weiter. Neue Aufträge nehme ich wieder an."

    def _manual_wake_cycle(self) -> None:
        """Einmaliger Zyklus nach Win+J/Wake-Word. Ohne Mikrofon (und ohne
        laufenden Voice Loop, der es sonst meldet) darf Win+J nicht stumm
        verpuffen — der Nutzer bekommt dieselbe verständliche Meldung.
        E.1: auch bei stummem Mikrofon nimmt Win+J genau diese eine Äußerung auf."""
        self._push_to_talk.set()
        try:
            result = self.run_conversation_cycle(hint_on_silence=False)
        finally:
            self._push_to_talk.clear()
        if isinstance(result, dict) and result.get("reason") == "no_microphone":
            self._set_state("idle")
            if self.notice(
                "no_microphone", user_messages.NO_MICROPHONE_CHAT, level="warning",
                sticky=True, min_interval=60,
            ):
                self._speak_notice(user_messages.NO_MICROPHONE_SPOKEN)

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
        if self.voice_loop_enabled and not self.mic_muted:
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
        primary_model = cfg_get(self.settings, "local_llm.primary_model", DEFAULT_PRIMARY_MODEL)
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
        if msg_type == "shutdown":
            # 2026-11-12: sanftes Ende für den Starter der Setup-Installation (vorher taskkill /F). Wie request_restart:
            # kurz warten, Logs schreiben, dann Exit 0 — der Supervisor startet danach nicht neu. Probe-Installation
            # 12.11.: Über server.close() und das Ende von asyncio.run kam der Prozess nicht in 10 s zum Schluss.
            logger.info("Beenden angefordert (WS shutdown)")
            self.request_shutdown()
            return
        if junior.blocked_message(self.settings, str(msg_type)):
            # 8.4: Prompts, Erweiterungen und die Oberfläche kommen an den gesperrten Funktionen nicht vorbei
            await self._reply(ws, {"type": "panel_error", "request": msg_type, "message": junior.BLOCKED_REPLY})
            return
        if msg_type == "hud_ready":
            # Beta 1.3: ein (neu) verbundenes HUD bekommt die noch aktiven
            # Systemmeldungen nachgeliefert (Ollama down, Modell fehlt, ...).
            await self._send_snapshot(ws)
            await self._reply(ws, self.mute_message())   # E.1: Mikro-/Stimm-Taste zeigen den echten Zustand
            await self._reply(ws, self.halt_message())   # 30.6: Knopf „Alles stoppen“ zeigt den echten Zustand
            # Beta 2.1: beim allerersten HUD-Start die Begrüßung samt Übersicht.
            await self._send_onboarding(ws)
            # Dashboard-Redesign (2026-09-22): Core-Ansicht braucht Sternensystem
            # + "Relevant Now" sofort beim Verbinden, nicht erst nach der ersten
            # Nachricht — sonst steht das HUD kurz leer da.
            await self._send_dashboard_data(ws)
            # 2026-11-09 (HUD Titanium Copper): Modelle der rechten Sidebar sofort, nicht erst nach bis zu 60 s
            graph_wake = getattr(self, "_graph_wake", None)
            if graph_wake is not None:
                graph_wake.set()
            # 2026-10-31: laufende Hintergrund-Aufgaben sofort in die Aufgaben-Leiste
            if self.task_manager.snapshot():
                await self._reply(ws, self._task_update_message())
            # E.7: Activity-Liste aus dem Meldungs-Verlauf (übersteht den Neustart; das HUD zeigt nur heute)
            await self._reply(ws, {"type": "activity_history", "items": await self._in_executor(notice_store.recent, 20)})
        elif msg_type in ("task_cancel", "task_pause", "task_resume"):
            # Aufgaben-Leiste im HUD (Details-Fenster): Abbrechen / Pause / Weiter
            task_id = str(data.get("task_id") or "")[:40]
            action = {"task_cancel": self.task_manager.cancel_task, "task_pause": self.task_manager.pause_task,
                      "task_resume": self.task_manager.resume_task}[msg_type]
            ok = bool(task_id) and await self._in_executor(action, task_id)
            await self._reply(ws, {"type": "task_control_result", "action": msg_type, "task_id": task_id, "ok": ok})
            self.broadcast(self._task_update_message())
        elif msg_type == "task_retry":
            # 27.4: fehlgeschlagene/abgebrochene Aufgabe von Hand wiederholen (nur wenn der TaskManager es erlaubt)
            task_id = str(data.get("task_id") or "")[:40]
            new_id = await self._in_executor(self.task_manager.retry_task, task_id) if task_id else None
            await self._reply(ws, {"type": "task_control_result", "action": msg_type, "task_id": task_id,
                                   "ok": bool(new_id), "new_task_id": new_id or ""})
            self.broadcast(self._task_update_message())
        elif msg_type == "task_answer":
            # 27.4: Antwort auf den Wartepunkt „fehlende Information“ (ask_user im Worker)
            task_id = str(data.get("task_id") or "")[:40]
            ok = bool(task_id) and self.task_manager.answer_task(task_id, str(data.get("text") or ""))
            await self._reply(ws, {"type": "task_control_result", "action": msg_type, "task_id": task_id, "ok": ok})
            self.broadcast(self._task_update_message())
        elif msg_type == "tasks_get":
            await self._reply(ws, self._task_update_message())
        elif msg_type == "get_dashboard_data":
            # Manuelles Neuladen (z.B. Rückkehr aus dem Build-Modus in Core) —
            # gleiche Daten wie beim initialen hud_ready-Snapshot.
            await self._send_dashboard_data(ws)
        elif msg_type == "calibrate_mic":
            threading.Thread(target=self._calibrate_microphone, daemon=True).start()
        elif msg_type == "get_setup_info":
            await self._send_setup_info(ws)
        elif msg_type == "tts_preview":
            self._tts_preview(data)
        elif msg_type == "tour_start":
            self.start_tour()
        elif msg_type == "tour_skip":
            self.skip_tour()
        elif msg_type == "mic_test":
            device = data.get("device")
            threading.Thread(target=self._mic_test, args=(device if isinstance(device, str) else None,),
                             name="task-mic-test", daemon=True).start()
        elif msg_type == "restart_backend":
            # Der Setup-Wizard schreibt settings.json (electron/setup-*.js) und
            # bittet dann um einen Neustart, damit Mikrofon/Vault/Key wirken.
            # run_supervised.py fängt RESTART_EXIT_CODE ab und startet sofort neu.
            self.request_restart(
                "Setup abgeschlossen", notify_text="Einrichtung gespeichert — Trinity startet kurz neu…"
            )
        elif msg_type == "wake":
            self._on_manual_wake()
        elif msg_type == "set_mute":
            self.set_mute(str(data.get("channel") or ""), data.get("muted") is True)
        elif msg_type == "stop_speech":
            self.stop_speech()
        elif msg_type in ("stop_all", "resume_all"):
            # 30.6 Kill Switch: Knopf „Alles stoppen“ im HUD — der Zustand kommt per halt_state an alle Fenster
            fn = self.stop_all if msg_type == "stop_all" else self.resume_all
            reply = await self._in_executor(fn, "hud")
            await self._reply(ws, {"type": "message", "role": "trinity", "text": reply})
        elif msg_type == "text":
            # Text-Eingabe direkt vom Electron-UI (z.B. Debug/Tastatur-Fallback). Seit 2026-10-27 optional mit
            # angehängten Dateien: `attachments: [{name, size, data (Base64)}]`, siehe attachments.py.
            text = data.get("text", "")
            files = data.get("attachments") if isinstance(data.get("attachments"), list) else None
            if text.strip() or files:
                threading.Thread(
                    target=lambda: self._handle_text_turn(text, files), daemon=True
                ).start()
        elif msg_type == "attachments_clear":
            # ✕ am Datei-Chip im HUD: die Datei verlässt das Gespräch sofort
            self.clear_attachments()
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
                ok = False
                try:
                    ok = bool(self.builder_service.save_graph(positions))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Node-Positionen konnten nicht gespeichert werden: %s", exc)
                # Build-Toolbar (2026-09-23): Bestätigung nur an dieses Fenster —
                # "Gespeichert vor X Min" soll echten Erfolg zeigen, nicht nur "gesendet".
                await self._reply(ws, {
                    "type": "builder_saved", "ok": ok, "count": len(positions),
                    "saved_at": self.builder_service.saved_at() if ok else None,
                })
        elif msg_type == "workspace_ready":
            # 2026-11-14 (Zieldatei Anhang E.6): der HUD zeigt Projektionen in seinen Workspace-Modulen, nur Typen
            # ohne Fremdinhalt (ProjectionService.CONTENT_TYPES). Abschaltbar über workspace.enabled.
            if cfg_get(self.settings, "workspace.enabled", True):
                self._workspace_clients.add(ws)
                for message in self.projection.snapshot_messages():
                    await self._reply(ws, message)
        elif msg_type in ("projection_next", "projection_show", "projection_remove", "projection_clear"):
            await self._in_executor(self._handle_projection_control, msg_type, str(data.get("projection_id") or ""))
        elif msg_type == "projection_nodes":
            await self._reply(ws, {"type": "projection_nodes", "groups": await self._in_executor(self._projection_nodes)})
        elif msg_type == "project_node":
            # Klick auf einen Knoten (Builder im HUD): passenden Inhalt laden und projizieren
            node = {key: str(data.get(key) or "")[:500] for key in ("node_id", "node_type", "node_path", "label")}
            if not (node["node_id"] or node["node_path"]):
                return
            if not self.projection.display_connected():
                await self._reply(ws, {"type": "projection_error", "message": "Der Workspace ist gerade nicht offen."})
                return
            shown = await self._in_executor(
                self.projection.project_node, node["node_id"], node["node_type"], node["node_path"], node["label"],
            )
            if shown is None:
                await self._reply(ws, {"type": "projection_error",
                                       "message": projection_problem(self.projection.last_error)})
        elif msg_type == "trigger_self_dev":
            # Manueller Auslöser für Block 5 (Nutzer-Anweisung 2026-09-07,
            # "Selbstentwicklung scharf schalten"). Seit 2026-09-08 (Nutzer-
            # Anweisung) der EINZIGE automatisierte Weg neben dem gleich-
            # wertigen `self_dev`-Chat-/Sprach-Intent — es gibt keinen
            # nächtlichen 03:30-Job mehr. Nicht-blockierend, siehe
            # trigger_self_dev_cycle().
            threading.Thread(target=self.trigger_self_dev_cycle, daemon=True).start()
        elif msg_type in PANEL_WS_HANDLERS:
            # 2026-09-23 (Aufgabe 1-4): Panels der linken HUD-Leiste. Jeder
            # Handler antwortet nur dem anfragenden Fenster; ein Fehler darf
            # den WebSocket-Server nie mitreißen (Regel 4).
            try:
                await getattr(self, PANEL_WS_HANDLERS[msg_type])(ws, data)
            except Exception as exc:  # noqa: BLE001
                logger.error("Panel-Anfrage '%s' fehlgeschlagen: %s", msg_type, exc)
                await self._reply(ws, {"type": "panel_error", "request": msg_type, "message": "Das hat nicht geklappt."})

    # ------------------------------------------------------------------
    # Panels der linken Leiste (2026-09-23)
    # ------------------------------------------------------------------
    async def _reply(self, ws, message: dict) -> None:
        try:
            await ws.send(json.dumps(message, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001 — Client weg, nichts zu tun
            logger.debug("Antwort an Client fehlgeschlagen: %s", exc)

    async def _in_executor(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *args)

    # --- Kritische Aktionen (Marketplace Schritt 3b, ADR 0006 Punkt 3) ------
    @staticmethod
    def _is_hud(ws) -> bool:
        """Selbstauskunft des HUD (?client=hud). Gegen einen kompromittierten Renderer hält nur Stufe B."""
        path = getattr(getattr(ws, "request", None), "path", None)
        return isinstance(path, str) and \
            urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get("client") == ["hud"]

    async def _critical(self, ws, action: str, data: dict, describe) -> tuple[bool, dict | str | None]:
        """(True, extra): gültige Bestätigung — ausführen NUR mit confirm_gate.target(action, data).
        (False, Text): abgelehnt, der Handler meldet den Text in seinem Antworttyp. (False, None): Angebot verschickt.
        describe() läuft im Executor und gibt (Text, extra) oder einen Fehlertext. Ein `confirm` vom Client zählt nie.
        `extra["tier"] == "B"` stuft genau dieses Angebot auf Stufe B (ADR 0006 Punkt 3); es kommt nur vom Server."""
        reason = self.confirm_gate.refusal(action) or (
            None if self._is_hud(ws) else "Kritische Aktionen gehen nur aus dem HUD.")
        if reason:
            return False, reason
        fields = confirm_gate.target(action, data)
        if data.get("nonce") is None:
            described = await self._in_executor(describe)
            if isinstance(described, str):
                return False, described
            text, extra = described
            extra = dict(extra or {})
            tier = "B" if extra.pop("tier", None) == "B" else None
            reason = self.confirm_gate.refusal(action, tier)
            if reason:
                return False, reason
            offer = self.confirm_gate.offer(id(ws), action, fields, text, extra, tier)
            await self._reply(ws, {**offer, "request": {"type": action, **fields}})
            return False, None
        error, extra = self.confirm_gate.redeem(id(ws), action, fields, data.get("nonce"), data.get("sig"))
        if error:
            logger.warning("Bestätigung für %s abgewiesen: %s", action, error)
            return False, error
        return True, extra

    # --- Identity ---------------------------------------------------------
    def _identity_info(self) -> dict:
        vault = self.memory.vault_path
        facts = [line.strip()[2:].strip() for line in self.memory.facts().splitlines() if line.strip().startswith("- ")]
        return {
            "vault_path": str(vault) if vault else "",
            "vault_ok": bool(vault and vault.exists()),
            "identity": self.memory.identity()[:6000],
            "facts": facts[-40:],
            "facts_count": len(facts),
            "facts_file": self.memory.facts_file,
        }

    async def _ws_identity_get(self, ws, data) -> None:
        await self._reply(ws, {"type": "identity_info", **await self._in_executor(self._identity_info)})

    # --- Settings ---------------------------------------------------------
    async def _ws_settings_get(self, ws, data) -> None:
        current = await self._in_executor(load_settings)
        items = [
            {"key": key, "value": cfg_get(current, key, default),
             "options": list(allowed) if isinstance(allowed, tuple) else None, "live": live,
             "kind": ("number" if isinstance(allowed, dict)
                      else ("text" if isinstance(allowed, re.Pattern)
                            else ("choice" if isinstance(allowed, tuple) else "bool"))),
             **({"min": allowed["min"], "max": allowed["max"],
                 "step": 1 if allowed["type"] == "int" else 0.1} if isinstance(allowed, dict) else {})}
            for key, (allowed, live, default) in PANEL_SETTINGS.items()
        ]
        # 2026-11-22: das Ausgabegerät prüft die Text-Regel, im Panel steht aber die Geräteliste („“ = Windows-Standard)
        outputs = [d["name"] for d in await self._in_executor(list_audio_devices, "output")]
        for item in items:
            if item["key"] == "tts.output_device":
                chosen = item["value"] or ""
                item.update(kind="choice", value=chosen,
                            options=[""] + outputs + ([chosen] if chosen and chosen not in outputs else []))
        await self._reply(ws, {"type": "settings_info", "settings": items})

    async def _ws_tts_test(self, ws, data) -> None:
        """2026-11-22: Testsatz über das eingestellte Ausgabegerät; sagt, wohin, und warum es still bleibt."""
        device = self.tts.output_device or "Windows-Standard"
        silent = ("Trinity läuft im Text-Modus ohne Stimme." if getattr(self, "text_only", False) else
                  "Die Stimme ist stummgeschaltet. Schalte sie im HUD wieder ein." if getattr(self, "voice_muted", False)
                  else "")
        if silent:
            await self._reply(ws, {"type": "tts_test_result", "ok": False, "device": device, "message": silent})
            return
        self.say_when_idle(self.PREVIEW_TEXT["de"])
        await self._reply(ws, {"type": "tts_test_result", "ok": True, "device": device,
                               "message": f"Testsatz über: {device}. Nichts gehört? Wähle ein anderes Gerät."})

    def _apply_live_setting(self, key: str, value) -> None:
        targets = {
            "proactive.enabled": (self.proactive_agent, "enabled"),
            "response.two_stage_enabled": (self, "two_stage_enabled"),
            "llm.streaming_enabled": (self, "streaming_enabled"),
            "tts.engine": (self.tts, "engine"),
            "vision.enabled": (self.vision, "enabled"),
            "image_gen.enabled": (self.image_gen, "enabled"),
            "web_research.enabled": (self.web_research_agent, "enabled"),
            "learn.enabled": (self.learn_agent, "enabled"),
            "ui.show_model_label": (self, "show_model_label"),
            "ui.show_token_count": (self, "show_token_count"),
            "ui.feedback_buttons": (self, "feedback_buttons"),
            "ui.answer_provenance": (self, "answer_provenance"),
            "ui.action_preview": (self, "action_preview"),
            "jev.enabled": (self.decision_engine, "enabled"),
            "goal_engine.enabled": (self.goal_agent, "enabled"),
            "fugu.ensemble.enabled": (self.fugu, "enabled"),
            "fugu.background_eval.enabled": (self.fugu, "bg_enabled"),
            "extensions.enabled": (self.extensions, "enabled"),
        }
        target = targets.get(key)
        if target is not None:
            setattr(target[0], target[1], value)
            if key == "extensions.enabled":               # Schritt 5a: Themes sind Module, aus heißt Rückfall-Theme
                self.extensions.sync_theme()
                self.broadcast(self.extensions.info())
        elif key == "appearance.preset":                  # Schritt 5a: das gewählte mitgelieferte Theme-Modul übernimmt
            if not isinstance(self.settings.get("appearance"), dict):
                self.settings["appearance"] = {}
            self.settings["appearance"]["preset"] = value
            self.extensions.select_theme()
            self.broadcast(self.extensions.info())
        elif key in ("tts.rate", "tts.pitch", "tts.output_device"):
            setattr(self.tts, key.split(".")[1], value)
        elif key.startswith("layout."):
            self.settings.setdefault("layout", {})[key.split(".", 1)[1]] = value
            if layout_profile.apply(self.settings, self.extensions):
                self.broadcast(self.extensions.info())        # jedes HUD-Fenster ordnet sich sofort neu an
        elif key == "weather.location":
            self.weather.location = value
        elif key == "apps.browser":
            # ControlService liest apps.browser bei jedem „Öffne den Browser“ aus diesem Dict
            self.settings.setdefault("apps", {})["browser"] = value
        elif key == "budget.daily_limit_usd":
            self.settings.setdefault("budget", {})["daily_limit_usd"] = value
            if hasattr(self, "budget_guard") and self.budget_guard is not None:
                self.budget_guard.daily_limit = float(value)
        elif key == "memory_guard.auto_fallback":
            self.settings.setdefault("memory_guard", {})["auto_fallback"] = bool(value)
        elif key == "local_llm.model_profile":
            self.settings.setdefault("local_llm", {})["model_profile"] = value
            if value == "compact_7b":
                self.settings["local_llm"]["primary_model"] = "qwen2.5:7b"
                self.settings["local_llm"]["code_model"] = "qwen2.5:7b"
            elif value == "standard_14b":
                self.settings["local_llm"]["primary_model"] = "qwen2.5:14b"
                self.settings["local_llm"]["code_model"] = "qwen2.5-coder:14b"
        else:
            # Generisches Live-Nachführen in self.settings für einfache Schalter/Zahlen
            node = self.settings
            parts = key.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value

    async def _ws_settings_update(self, ws, data) -> None:
        key, value = data.get("key"), data.get("value")
        valid, value = panel_setting_value(key, value)
        spec = PANEL_SETTINGS.get(key) if valid else None
        if not valid:
            await self._reply(ws, {"type": "settings_saved", "key": key, "ok": False,
                                   "message": "Diese Einstellung kann hier nicht geändert werden."})
            return
        patch: dict = {}
        node = patch
        parts = key.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
        if key == "local_llm.model_profile":
            if value == "compact_7b":
                patch.setdefault("local_llm", {})["primary_model"] = "qwen2.5:7b"
                patch["local_llm"]["code_model"] = "qwen2.5:7b"
            elif value == "standard_14b":
                patch.setdefault("local_llm", {})["primary_model"] = "qwen2.5:14b"
                patch["local_llm"]["code_model"] = "qwen2.5-coder:14b"
        ok = await self._in_executor(update_settings, patch)
        if ok and spec[1]:
            self._apply_live_setting(key, value)
        self_optimize.log_event("settings_changed", key=key, value=value, ok=ok, source="hud_panel")
        await self._reply(ws, {
            "type": "settings_saved", "key": key, "value": value, "ok": bool(ok), "restart_needed": bool(ok and not spec[1]),
            "message": ("Gespeichert." if spec[1] else "Gespeichert — wirkt nach einem Backend-Neustart.") if ok
            else "Konnte settings.json nicht schreiben (siehe Log).",
        })

    _PRICE_TEMPLATES = {
        "openrouter_free": {"label": "OpenRouter Free ($0 / $0)", "provider": "openrouter", "input_per_1m": 0.0, "output_per_1m": 0.0},
        "groq_oss": {"label": "Groq GPT-OSS 120B ($0.15 / $0.75)", "provider": "groq", "input_per_1m": 0.15, "output_per_1m": 0.75},
        "gemini_flash": {"label": "Gemini Flash ($0.10 / $0.40)", "provider": "gemini", "input_per_1m": 0.10, "output_per_1m": 0.40},
        "openai_4o": {"label": "OpenAI GPT-4o ($2.50 / $10.00)", "provider": "openai", "input_per_1m": 2.50, "output_per_1m": 10.00},
        "anthropic_sonnet": {"label": "Anthropic Sonnet ($3.00 / $15.00)", "provider": "anthropic", "input_per_1m": 3.00, "output_per_1m": 15.00},
    }

    async def _ws_budget_prices_get(self, ws, data) -> None:  # noqa: ARG002
        prices = cfg_get(self.settings, "budget.prices", {}) or {}
        limit = float(cfg_get(self.settings, "budget.daily_limit_usd", 2.0) or 0.0)
        await self._reply(ws, {
            "type": "budget_prices_info",
            "daily_limit_usd": limit,
            "prices": prices,
            "templates": self._PRICE_TEMPLATES,
        })

    async def _ws_budget_prices_update(self, ws, data) -> None:
        raw = (data or {}).get("prices")
        if not isinstance(raw, dict):
            await self._reply(ws, {"type": "budget_prices_saved", "ok": False, "message": "Ungültiges Preisformat."})
            return
        cleaned: dict[str, dict[str, float]] = {}
        for prov, entry in raw.items():
            if not isinstance(prov, str) or not re.fullmatch(r"[a-z0-9_.-]{1,40}", prov.strip()):
                await self._reply(ws, {"type": "budget_prices_saved", "ok": False, "message": f"Ungültiger Anbietername: {prov}"})
                return
            if not isinstance(entry, dict):
                await self._reply(ws, {"type": "budget_prices_saved", "ok": False, "message": f"Preise für {prov} fehlen."})
                return
            try:
                inp = float(entry.get("input_per_1m", 0.0))
                out = float(entry.get("output_per_1m", 0.0))
            except (TypeError, ValueError):
                await self._reply(ws, {"type": "budget_prices_saved", "ok": False, "message": f"Ungültige Zahlen für {prov}."})
                return
            if inp < 0 or out < 0 or inp > 1000 or out > 1000 or inp != inp or out != out:
                await self._reply(ws, {"type": "budget_prices_saved", "ok": False, "message": f"Preis außerhalb 0..1000 für {prov}."})
                return
            cleaned[prov.strip()] = {"input_per_1m": round(inp, 4), "output_per_1m": round(out, 4)}
        ok = await self._in_executor(update_settings, {"budget": {"prices": cleaned}})
        if ok:
            self.settings.setdefault("budget", {})["prices"] = cleaned
        await self._reply(ws, {
            "type": "budget_prices_saved",
            "ok": bool(ok),
            "prices": cleaned,
            "message": "Anbieterpreise gespeichert." if ok else "Konnte settings.json nicht schreiben.",
        })

    # --- Memory (Vault + RAG) ---------------------------------------------
    def _memory_info(self) -> dict:
        vault = self.memory.vault_path
        info: dict = {
            "vault_path": str(vault) if vault else "", "vault_ok": bool(vault and vault.exists()),
            "folders": [], "recent_notes": [], "session_messages": 0,
            "rag": dict(self.rag_status), "learning": dict(self.learning_status),
            "skills_count": len(self.learn_agent.get_available_skills()),
        }
        if not info["vault_ok"]:
            return info
        counts: dict[str, int] = {}
        notes: list[tuple[float, str]] = []
        for root, dirs, files in os.walk(vault):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != "rag_index"]
            rel_root = Path(root).relative_to(vault)
            top = rel_root.parts[0] if rel_root.parts else "(Vault-Wurzel)"
            for name in files:
                if not name.endswith(".md"):
                    continue
                counts[top] = counts.get(top, 0) + 1
                try:
                    notes.append((os.path.getmtime(os.path.join(root, name)), str(rel_root / name)))
                except OSError:
                    continue
        info["folders"] = [{"name": name, "notes": count} for name, count in sorted(counts.items())]
        info["recent_notes"] = [
            {"path": path.replace("\\", "/"), "time": _relative_time_de(mtime)}
            for mtime, path in sorted(notes, reverse=True)[:8]
        ]
        heute = self.memory._read(self.memory._heute_path())
        info["session_messages"] = heute.count("**User:**") + heute.count("**Trinity:**")
        return info

    async def _ws_memory_get(self, ws, data) -> None:
        await self._reply(ws, {"type": "memory_info", **await self._in_executor(self._memory_info)})

    async def _memory_explorer(self, ws, reply_type: str, fn, *args) -> None:
        """Memory Explorer (27.2). Korrigieren und Löschen bleiben beim Kill Switch erlaubt: der Nutzer räumt auf,
        Trinity startet nichts."""
        if not cfg_get(self.settings, "memory_explorer.enabled", True):
            result = {"ok": False, "error": "Memory Explorer ist ausgeschaltet (memory_explorer.enabled)."}
        else:
            result = await self._in_executor(fn, self.memory, *args)
        await self._reply(ws, {"type": reply_type, **result})

    def _explore_with_agents(self, memory, query: str, category: str) -> dict:
        """Memory Explorer plus Zugriff je Agent laut Vertrag (PE-5, 27.2)."""
        from backend.services import agent_registry
        result = memory_explorer.explore(memory, query, category)
        access = agent_registry.area_access(self.settings)
        for cat in result.get("categories") or []:
            cat["agents"] = access.get(cat["name"], [])
        return result

    async def _ws_memory_explore(self, ws, data) -> None:
        await self._memory_explorer(ws, "memory_entries", self._explore_with_agents, str(data.get("query") or ""),
                                    str(data.get("category") or ""))

    async def _ws_memory_note_read(self, ws, data) -> None:
        await self._memory_explorer(ws, "memory_note", memory_explorer.read_note, data.get("path"))

    def _memory_change_text(self, fields: dict, move_error: str = ""):
        if move_error:
            area = str(fields.get("area") or "")
            label = (personal_areas.label_of(self.memory.areas, area) if area else "") or area or "Allgemein"
            return f"{move_error}\n\nDen Fakt trotzdem nach „{label}“ verschieben?", {}
        what = {"delete_fact": f"Den Fakt „{fields.get('text', '')}“", "delete_note": f"Die Notiz {fields.get('path', '')}",
                "delete_category": f"Alle Notizen in „{fields.get('category', '')}“"}[fields["action"]]
        copies = "\n– ".join(memory_explorer.OTHER_COPIES)
        return (f"{what} endgültig löschen? Das lässt sich nicht rückgängig machen.\n\n"
                f"Kopien können noch hier liegen:\n– {copies}"), {}

    async def _ws_memory_change(self, ws, data) -> None:
        """Marketplace 3b: Löschen und das Verschieben vertraulicher Fakten nur mit Server-Nonce (Stufe A)."""
        if not cfg_get(self.settings, "memory_explorer.enabled", True):
            return await self._memory_explorer(ws, "memory_result", memory_explorer.change, data)
        action = data.get("action")
        fields = confirm_gate.target("memory_change", data)
        if action in ("delete_fact", "delete_note", "delete_category") or data.get("nonce") is not None:
            ok, info = await self._critical(ws, "memory_change", data, lambda: self._memory_change_text(fields))
            if ok:
                return await self._memory_explorer(ws, "memory_result", memory_explorer.change,
                                                   {**fields, "confirm": True})
        else:
            result = await self._in_executor(memory_explorer.change, self.memory, {**data, "confirm": False})
            if not result.get("needs_confirm"):
                return await self._reply(ws, {"type": "memory_result", **result})
            ok, info = await self._critical(ws, "memory_change", data,
                                            lambda: self._memory_change_text(fields, result["error"]))
        if info:
            await self._reply(ws, {"type": "memory_result", "ok": False, "action": action, "error": info})

    async def _ws_open_vault_folder(self, ws, data) -> None:
        """Öffnet den Vault (oder einen Skill-Ordner darin) im Explorer. Nur
        ORDNER innerhalb des Vaults — nie Dateien (os.startfile würde z.B. eine
        .exe ausführen) und nie etwas außerhalb."""
        vault = self.memory.vault_path
        target = vault
        rel = data.get("path")
        if vault is not None and isinstance(rel, str) and rel.strip():
            candidate = (vault / rel).resolve()
            target = candidate if candidate.is_dir() and vault.resolve() in candidate.parents else None
        ok = bool(target is not None and Path(target).is_dir() and await self._in_executor(self.control_service.open_file, str(target)))
        await self._reply(ws, {"type": "vault_folder_opened", "ok": ok})

    # --- Diagnose-Paket (B4, 2026-09-26) ------------------------------------
    async def _ws_diagnostics_create(self, ws, data) -> None:
        """ZIP mit Logs, Versionen und geschwärzten Einstellungen (diagnostics_service.py)."""
        if not cfg_get(self.settings, "diagnostics.enabled", True):
            await self._reply(ws, {"type": "diagnostics_result", "ok": False,
                                   "message": "Das Diagnose-Paket ist ausgeschaltet (diagnostics.enabled)."})
            return
        result = await self._in_executor(diagnostics_service.create_bundle)
        if result.get("ok"):
            message = (f"Diagnose-Paket erstellt ({result['size_kb']} KB): {Path(result['path']).name} — "
                       "ohne API-Keys, Tokens und Gesprächsverlauf.")
        else:
            message = f"Das Diagnose-Paket konnte ich nicht erstellen: {result.get('error')}"
        await self._reply(ws, {"type": "diagnostics_result", **result, "message": message})

    async def _ws_diagnostics_open(self, ws, data) -> None:
        """Öffnet NUR den Ordner outputs/diagnose (nie eine Datei, nie etwas anderes)."""
        folder = diagnostics_service.OUTPUT_DIR
        ok = folder.is_dir() and await self._in_executor(self.control_service.open_file, str(folder))
        await self._reply(ws, {"type": "diagnostics_opened", "ok": bool(ok)})

    # --- Meldungen --------------------------------------------------------
    async def _ws_notices_get(self, ws, data) -> None:
        with self._notice_lock:
            active = list(self._active_notices.values())
        recent = await self._in_executor(notice_store.recent)
        await self._reply(ws, {"type": "notices_list", "active": active, "recent": recent, "prefs": self._notice_prefs(),
                               "priorities": list(notice_store.PRIORITIES), "categories": notice_store.CATEGORY_LABELS,
                               "proactive": self._proactive_prefs(), "feedback": list(notice_store.FEEDBACK)})

    async def _ws_notices_prefs_set(self, ws, data) -> None:
        """E.7: Mindeststufe für den Chat und Telegram-Weiterleitung je Priorität. Gilt sofort, Freigaben bleiben sichtbar."""
        patch = {}
        if data.get("min_priority") in notice_store.PRIORITIES:
            patch["min_priority"] = data["min_priority"]
        if data.get("telegram_priority") in notice_store.TELEGRAM_CHOICES:
            patch["telegram_priority"] = data["telegram_priority"]
        ok = bool(patch) and await self._in_executor(update_settings, {"notices": patch})
        if ok:
            self.notices_cfg.update(patch)
        self_optimize.log_event("notices_prefs", **patch, ok=bool(ok))
        await self._reply(ws, {"type": "notices_prefs_result", "ok": bool(ok), "prefs": self._notice_prefs(),
                               "message": "Gespeichert." if ok else "Ungültige Auswahl oder Speichern fehlgeschlagen."})

    async def _ws_notice_feedback(self, ws, data) -> None:
        """38.3: Rückmeldung zu einem Hinweis. Nur ein Präferenzsignal am Eintrag — keine Einstellung ändert sich."""
        value = data.get("value") if data.get("value") in notice_store.FEEDBACK else ""
        entry = await self._in_executor(notice_store.set_feedback, self._str_field(data, "id", 40), value)
        self_optimize.log_event("notice_feedback", code=(entry or {}).get("code", ""), value=value, ok=entry is not None)
        await self._ws_notices_get(ws, data)

    async def _ws_proactive_set(self, ws, data) -> None:
        """38.5: zentrale Pause (Stunden, 0 = weiter), ganz an/aus, Stimme, Ruhezeiten, Höchstzahl pro Tag, Themen.
        Antwort als notices_prefs_result mit `proactive`."""
        from backend.services.proactive_agent import KINDS

        patch: dict = {}
        hours = data.get("pause_hours")
        if isinstance(hours, (int, float)) and not isinstance(hours, bool) and 0 <= hours <= 24 * 30:
            until = datetime.now(timezone.utc) + timedelta(hours=float(hours))
            patch["paused_until"] = until.isoformat(timespec="seconds") if hours else ""
        for key in ("enabled", "speak"):
            if isinstance(data.get(key), bool):
                patch[key] = data[key]
        quiet = data.get("quiet_hours")
        if isinstance(quiet, str) and (quiet == "" or day_cycle._window(quiet) is not None):
            patch["quiet_hours"] = quiet
        limit = data.get("max_per_day")
        if isinstance(limit, int) and not isinstance(limit, bool) and 0 <= limit <= 50:
            patch["max_per_day"] = limit
        muted = data.get("muted")
        if isinstance(muted, list) and all(isinstance(k, str) and k in KINDS for k in muted):
            patch["muted"] = sorted(set(muted))
        ok = bool(patch) and await self._in_executor(update_settings, {"proactive": patch})
        if ok:
            self.settings.setdefault("proactive", {}).update(patch)
            if "enabled" in patch:
                self.proactive_agent.enabled = patch["enabled"]
            if "muted" in patch:
                self.proactive_agent.muted = set(patch["muted"])
        self_optimize.log_event("proactive_prefs", keys=sorted(patch), ok=bool(ok))
        await self._reply(ws, {"type": "notices_prefs_result", "ok": bool(ok), "prefs": self._notice_prefs(),
                               "proactive": self._proactive_prefs(),
                               "message": "Gespeichert." if ok else "Ungültige Auswahl oder Speichern fehlgeschlagen."})

    # --- Privacy (Zieldatei Anhang E.1, 2026-11-13) -------------------------
    def _privacy_info(self) -> dict:
        """Nur lesen: was lokal bleibt und was hinausgehen darf. Aus den öffentlichen Feldern der Datenschleuse —
        nie Schlüssel, nie private Begriffe. data_gate.py gehört zum Sicherheitskern (Regel ⑦), hier nur lesen."""
        from backend.services.data_gate import DataGate

        gate = DataGate(self.settings)
        # leer = nie gewählt: dann sperrt nur ein Key/Schalter die Cloud, nicht das Betriebsmodell (cloud_llm_service)
        mode = str(cfg_get(self.settings, "setup.operating_mode", "") or "")
        clouds = [p for p in self.cloud.status() if isinstance(p, dict) and p.get("name")]
        active = [str(p.get("label") or p["name"]) for p in clouds if p.get("usable") and not p.get("local_mode")]
        conversation = ["alle eingerichteten"] if gate.allow_conversation else sorted(gate.conversation_providers)
        root = config_module.PROJECT_ROOT
        vault = self.memory.vault_path
        connect_devices = len(self.connect.list_devices()) if self.connect.enabled else 0
        return {
            "operating_mode": mode,
            "gate_enabled": gate.enabled,
            "conversation_memory": gate.conversation_memory,
            # je Datenklasse: wohin sie darf — None heißt: zu jedem eingeschalteten Anbieter, aber bereinigt
            "classes": [
                {"label": "Gespräche", "providers": conversation,
                 "note": "mit Gedächtnis-Inhalten" if gate.conversation_memory else "ohne Gedächtnis-Inhalte"},
                {"label": "Selbstentwicklung (Code)", "providers": None, "note": "bereinigt"},
                {"label": "Recherche und Lernen", "providers": None,
                 "note": "bereinigt, lokal gekürzt" if gate.local_shortening else "bereinigt"},
                {"label": "Ganze Repositories", "providers": sorted(gate.repo_providers), "note": ""},
                {"label": "Bilder", "providers": sorted(gate.image_providers), "note": ""},
                {"label": "Angehängte Dateien", "providers": sorted(gate.document_providers), "note": ""},
            ],
            "cloud_active": active if mode != "local" else [],
            "local": [
                {"label": "Gedächtnis (Obsidian-Vault)", "path": str(vault) if vault else ""},
                {"label": "Protokolle", "path": str(root / "logs")},
                {"label": "Zustand und Versionen", "path": str(root / "memory")},
                {"label": "Lokale Modelle (Ollama)", "path": ""},
            ],
            "outbound": [
                {"label": "Telegram", "on": bool(self.telegram.configured)},
                {"label": "Web-Recherche", "on": bool(self.web_research_agent.enabled)},
                {"label": "Trinity Connect", "on": bool(self.connect.enabled),
                 "note": f"{connect_devices} Gerät(e)" + (", im Heimnetz" if self.connect.host == "0.0.0.0" else "")},
                {"label": "Web-Dashboard", "on": bool(cfg_get(self.settings, "dashboard.enabled", True))},
            ],
            **self._data_overview(),
        }

    def _data_overview(self) -> dict:
        """Zieldatei 44.2/44.3 (PROTOTYP 2026-11-21): Speicherorte, Übertragungen nach außen, aktive Freigaben.
        Nur lesen; Felder der Übertragungen per Whitelist (data_overview.TRANSFER_FIELDS), nie Vorschau-Texte."""
        from backend.services import agent_registry, data_overview, file_access, knowledge_center

        folders = [rule.as_dict() for rule in file_access.rules(self.settings)]
        secret_paths = keystore.secret_paths(self.settings)
        stored = sum(1 for p in secret_paths if cfg_get(self.settings, p) == keystore.REF)
        events = self_optimize._read_interactions()
        extensions = [e for e in (self.extensions.info().get("items") or [])
                      if e.get("status") in ("active", "needs_decision")]   # beide wirken (Resolver, ADR 0005)
        dev = ({"since": cfg_get(self.settings, "dev_mode.since", ""), "until": dev_mode.until(self.settings).isoformat()}
               if dev_mode.active(self.settings) else None)
        return {
            "stores": data_overview.stores(
                vault=self.memory.vault_path, project_root=config_module.PROJECT_ROOT,
                code_index=getattr(self.codebase_rag, "_base_index_path", None) or self.codebase_rag.index_path,
                folders=len(folders), secrets=stored, plaintext=len(keystore.plaintext_paths(self.settings))),
            "transfers": data_overview.transfers(events),
            "grants": data_overview.grants(
                folders=folders, events=events, extensions=extensions,
                devices=self.connect.list_devices() if self.connect.enabled else [],
                agents=[a for a in agent_registry.custom_agents(self.settings) if a.get("status") == "active"],
                dev_mode=dev, knowledge=knowledge_center.sources(self.settings)),
        }

    async def _ws_privacy_get(self, ws, data) -> None:
        await self._reply(ws, {"type": "privacy_info", **await self._in_executor(self._privacy_info)})

    async def _ws_privacy_open_doc(self, ws, data) -> None:
        """Öffnet NUR DATENSCHUTZ.md im Standardprogramm (wie der Setup-Assistent) — kein frei wählbarer Pfad."""
        doc = config_module.PROJECT_ROOT / "DATENSCHUTZ.md"
        ok = doc.is_file() and await self._in_executor(self.control_service.open_file, str(doc))
        await self._reply(ws, {"type": "privacy_doc_opened", "ok": bool(ok)})

    # --- Backup, Export und Wiederherstellung (Zieldatei 27.5, PROTOTYP 2026-11-17) --------------
    def _backup_secrets(self) -> list[str]:
        """Echte Geheimniswerte für den Lecktest des Backups — sie selbst landen nie im Archiv."""
        values = [cfg_get(self.settings, path) for path in keystore.secret_paths(self.settings)]
        auth = cfg_get(self.settings, "dashboard.auth", {}) or {}
        values += [auth.get("pin_hash"), auth.get("pin_salt")]
        for path in (ws_token_path(), ws_token_path().with_name(CONFIRM_KEY_FILENAME)):
            try:
                values.append(path.read_text(encoding="utf-8").strip())
            except OSError:
                pass
        return [v for v in values if isinstance(v, str)]

    def _after_backup_restore(self) -> None:
        recall = getattr(self.memory, "long_term", None)
        if recall is not None and hasattr(recall, "refresh_soon"):
            recall.refresh_soon()

    def _backup_state(self) -> dict:
        return {"enabled": bool(self.backup.enabled), "backups": self.backup.list(), "folder": str(self.backup.out_dir)}

    async def _ws_backup_list(self, ws, data) -> None:
        await self._reply(ws, {"type": "backup_list", **await self._in_executor(self._backup_state)})

    async def _backup_action(self, ws, action: str, fn, *args) -> None:
        """Backup und Wiederherstellen bleiben auch beim Kill Switch erlaubt: sie sichern Daten, statt Arbeit zu starten."""
        if not self.backup.enabled:
            result = {"ok": False, "error": "Backup ist ausgeschaltet (backup.enabled)."}
        else:
            try:
                result = await self._in_executor(fn, *args)
            except Exception as exc:  # noqa: BLE001 — Panel bekommt eine Meldung statt eines toten Knopfs
                logger.exception("Backup %s fehlgeschlagen", action)
                result = {"ok": False, "error": f"Backup-Fehler: {type(exc).__name__}"}
        state = await self._in_executor(self._backup_state)
        await self._reply(ws, {"type": "backup_result", "action": action, **result, **state})

    async def _ws_backup_create(self, ws, data) -> None:
        areas = data.get("areas") if isinstance(data.get("areas"), list) else None
        await self._backup_action(ws, "create", self.backup.create, areas, data.get("interactions") is True, "",
                                  data.get("derived") is True)

    async def _ws_backup_check(self, ws, data) -> None:
        def check(name: str) -> dict:
            result = self.backup.check(name)
            # 46.7: nur die letzte Prüfung im Speicher, für „Integrität der letzten Sicherung“ im Panel Systemzustand
            self._backup_last_check = {"name": name, "ok": bool(result.get("ok")),
                                       "at": datetime.now().isoformat(timespec="seconds")}
            return result

        await self._backup_action(ws, "check", check, str(data.get("name") or ""))

    def _backup_plan(self, name: str) -> dict:
        """44.4 vor einer Migration (PROTOTYP 2026-11-21): Inhalt und Pfade aus dem Backup, dazu was auf diesem Gerät
        fehlt (Ollama, die erwarteten Modelle, Vault). Kein Modellaufruf, nur die Liste von Ollama."""
        from backend.services.local_llm_service import model_installed

        result = self.backup.plan(name)
        if not result.get("ok"):
            return result
        health = self.local.health()
        vault = self.memory.vault_path
        components = [{"label": "Lokale Modelle (Ollama)", "ok": bool(health.get("reachable"))}]
        components += [{"label": f"Modell {m}", "ok": model_installed(m, health.get("models") or [])
                        if health.get("reachable") else None} for m in result.get("models", [])]
        components.append({"label": "Gedächtnis-Ordner", "ok": bool(vault and vault.is_dir())})
        return {**result, "components": components}

    async def _ws_backup_plan(self, ws, data) -> None:
        await self._backup_action(ws, "plan", self._backup_plan, str(data.get("name") or ""))

    async def _ws_backup_restore(self, ws, data) -> None:
        """Marketplace 3b: nur mit Gegenzeichnung durch Electron Main (Stufe B)."""
        fields = confirm_gate.target("backup_restore", data)
        name = str(fields.get("name") or "")
        areas = fields.get("areas") if isinstance(fields.get("areas"), list) else None

        def describe():
            # Electron Main zeigt diesen Text in seinem eigenen Dialog (Stufe B): nur geprüfte Werte, nie Client-Text
            if not self.backup.enabled:
                return "Backup ist ausgeschaltet (backup.enabled)."
            if name not in {b["name"] for b in self.backup.list()}:
                return "Unbekanntes Backup."
            if areas is not None and not all(a in backup_service.RESTORABLE for a in areas):
                return "Unbekannter Bereich."
            chosen = ", ".join(areas) if areas else "alle Bereiche"
            return (f"{name} wiederherstellen ({chosen})? Vorher wird automatisch ein Backup des jetzigen Stands "
                    "angelegt. Dateien werden überschrieben, aber nichts gelöscht; Keys, PIN, Freigaben und die "
                    "App-Liste (Programmpfade) bleiben unverändert, aus den Einstellungen kommen nur die Panel-Schalter "
                    "zurück, und Schalter, die etwas einschalten, nur als „aus“."), {}

        ok, info = await self._critical(ws, "backup_restore", data, describe)
        if ok:
            return await self._backup_action(ws, "restore", self.backup.restore, name, areas, True)
        if info:
            await self._reply(ws, {"type": "backup_result", "action": "restore", "ok": False, "error": info,
                                   **await self._in_executor(self._backup_state)})

    async def _ws_selfdev_pending_get(self, ws, data) -> None:
        items = await self._in_executor(self.self_dev.pending_approvals)
        await self._reply(ws, {"type": "selfdev_pending_list", "items": items})

    async def _ws_selfdev_approve(self, ws, data) -> None:
        """Direkte Freigabe aus der App-Inbox (Stufe B via Electron Main)."""
        fields = confirm_gate.target("selfdev_approve", data)
        sid = str(fields.get("suggestion_id") or "").strip()

        def describe():
            if not sid:
                return "Vorschlags-ID fehlt."
            pending = self.self_dev.pending_approvals()
            match = next((p for p in pending if p.get("suggestion_id") == sid), None)
            if not match:
                return "Dieser Vorschlag wartet nicht mehr auf eine Freigabe."
            kind = "Erweiterung" if match.get("category") == "new_extension" else "Kern-Änderung (Entwicklermodus)"
            targets = ", ".join(match.get("target_files") or []) or "siehe Vorschlag"
            return (
                f"Selbstentwicklung freigeben?\n\n"
                f"Art: {kind}\n"
                f"Vorschlag: {match.get('title') or sid}\n"
                f"Ziel: {targets}\n\n"
                f"ID: {sid}"
            ), {"tier": "B"}

        ok, info = await self._critical(ws, "selfdev_approve", data, describe)
        if ok:
            res = await self._in_executor(self.self_dev.decide_from_app, sid, True, "app_inbox")
            await self._reply(ws, {"type": "selfdev_decision_result", **res, "items": await self._in_executor(self.self_dev.pending_approvals)})
            return
        if info:
            await self._reply(ws, {"type": "selfdev_decision_result", "ok": False, "suggestion_id": sid, "message": info})

    async def _ws_selfdev_reject(self, ws, data) -> None:
        sid = str((data or {}).get("suggestion_id") or "").strip()
        res = await self._in_executor(self.self_dev.decide_from_app, sid, False, "app_inbox")
        await self._reply(ws, {"type": "selfdev_decision_result", **res, "items": await self._in_executor(self.self_dev.pending_approvals)})

    # --- Models / Cloud-Provider (Aufgabe 2) ------------------------------
    def _providers_info(self) -> dict:
        tests = provider_tests.load()
        providers = [{**p, "last_test": tests.get(p.get("name"))} if isinstance(p, dict) else p for p in self.cloud.status()]
        return {
            "providers": providers,
            # Anhang E.3: Betriebsmodell (Einrichtung) und Routing-Präferenz sind zwei Dinge — das Panel zeigt beide
            "operating_mode": str(cfg_get(self.settings, "setup.operating_mode", "") or ""),   # leer = nie gewählt
            "services": self._service_status(providers, tests),
            "routing_mode": self.router.routing_mode,
            "routing_modes": ["local_first", "cloud_first", "hybrid"],
            "claude_configured": self.has_claude(),
            "local": {
                "reachable": self.health.get("ollama"),
                "models": list(self.health.get("models") or []),
                "primary": self.router.primary_model,
                "fallback": self.router.fallback_model,
                "code": self.router.code_model,
                # Vorschlag 3 der Bestandsaufnahme (2026-11-11): lokales Bildmodell im Models-Panel laden
                "vision": self._vision_model_info(),
                # 2026-11-11 (eigenes Gedächtnis): Embedding-Modell für Code-Wissen und Langzeit-Erinnerung
                "embedding": self._optional_model_info(str(getattr(self.codebase_rag, "ollama_embedding_model", "") or ""),
                                                        bool(getattr(self.codebase_rag, "enabled", False))),
                # 2026-11-17: Auswahl weiterer Modelle zum Laden (jedes andere über das freie Namensfeld)
                "catalog": self._model_catalog(),
            },
            "llm_routing": {k: v for k, v in self.router.routing.items() if isinstance(v, (str, dict))},
            "task_routing": self._routing_choices(),
            "chains": self._chain_choices(),
        }

    def _service_status(self, providers: list | None = None, tests: dict | None = None) -> list[dict]:
        """Anhang E.3: je Dienst drei getrennte Aussagen — erreichbar, eingerichtet, was er darf/kann. ok=None heißt
        „unbekannt“ (noch nicht geprüft), nicht „kaputt“. Nie ein Key, nie Inhalte."""
        from backend.services.data_gate import DataGate

        def part(ok, text: str) -> dict:
            return {"ok": ok, "text": text}

        gate = DataGate(self.settings)
        tests = provider_tests.load() if tests is None else tests
        if providers is None:
            providers = self.cloud.status()
        installed = list(self.health.get("models") or [])
        reachable = self.health.get("ollama")
        primary = self.router.primary_model
        vision = self._vision_model_info()
        embedding = self._optional_model_info(str(getattr(self.codebase_rag, "ollama_embedding_model", "") or ""),
                                              bool(getattr(self.codebase_rag, "enabled", False)))
        can = ["Text"] + (["Bilder"] if vision["enabled"] and vision["installed"] else []) \
            + (["Gedächtnis-Suche"] if embedding["enabled"] and embedding["installed"] else [])
        primary_ok = model_installed(primary, installed)
        rows = [{
            "name": "ollama", "label": "Ollama (lokal)",
            "reachable": part(reachable, {True: "erreichbar", False: "nicht erreichbar"}.get(reachable, "wird geprüft")),
            "configured": part(primary_ok, f"Hauptmodell {primary}" + ("" if primary_ok else " fehlt")),
            "capable": part(primary_ok, " · ".join(can) if primary_ok else "nichts, solange das Hauptmodell fehlt"),
        }, {
            "name": "vision", "label": "Bild-Analyse",
            "reachable": part(reachable, "lokal über Ollama"),
            "configured": part(vision["enabled"], f"an · {vision['model']}" if vision["enabled"] else "aus"),
            "capable": part(vision["enabled"] and vision["installed"],
                            "Bilder beschreiben" if vision["installed"] else f"{vision['model']} nicht geladen"),
        }]
        searchers = [getattr(a, "web_search", None) for a in (self.web_research_agent, self.learn_agent)]
        ddg_blocked = any(getattr(s, "ddg_blocked", False) for s in searchers)
        research_on, learn_on = bool(self.web_research_agent.enabled), bool(self.learn_agent.enabled)
        rows.append({
            "name": "websearch", "label": "Websuche",
            "reachable": part(False, "DuckDuckGo blockt (Captcha) — Wikipedia, Stack Exchange, arXiv gehen weiter")
            if ddg_blocked else part(None, "ungeprüft — zeigt sich beim ersten Abruf"),
            "configured": part(research_on or learn_on, f"Web-Recherche {'an' if research_on else 'aus'} · "
                                                       f"Lernen {'an' if learn_on else 'aus'}"),
            "capable": part(True, "Wikipedia, DuckDuckGo, Stack Exchange, arXiv — ohne Key"),
        })
        extra = [(gate.image_providers, "Bilder"), (gate.repo_providers, "ganze Repositories"),
                 (gate.document_providers, "Dateien")]
        for p in providers:
            if not isinstance(p, dict) or not p.get("name"):
                continue
            name, test = p["name"], tests.get(p["name"])
            if p.get("local_mode"):
                reach = part(None, "ruht — Betriebsmodell Lokal")
            elif p.get("quota_paused_until"):
                reach = part(False, f"Tageslimit erreicht — Pause bis {p['quota_paused_until']}")
            elif test:
                reach = part(bool(test.get("ok")), provider_tests.label(test))
            else:
                reach = part(None, "nie getestet")
            if not p.get("key_set"):
                conf = part(False, "kein Key")
            elif not p.get("enabled"):
                conf = part(False, "Key gesetzt, ausgeschaltet")
            elif not p.get("sdk_available"):
                conf = part(False, "Python-Paket fehlt")
            else:
                conf = part(bool(p.get("usable")), "Key gesetzt, an")
            allowed = [label for task, label in ROUTING_CLASSES if gate.blocked_reason(name, task) is None]
            allowed += [label for names, label in extra if name in names]
            rows.append({"name": name, "label": str(p.get("label") or name), "reachable": reach, "configured": conf,
                         "capable": part(bool(allowed), "darf: " + ", ".join(allowed) if allowed
                                         else "Datenschleuse sperrt alle Aufgaben")})
        return rows

    def _vision_model_info(self) -> dict:
        from backend.services.vision_service import RECOMMENDED_MODEL

        info = self._optional_model_info(str(getattr(self.vision, "model", "") or ""),
                                         bool(getattr(self.vision, "enabled", False)))
        # 2026-11-11: gemessen 3/3 gegen 1/3 bei llava:13b — das Panel bietet den Wechsel an, wenn ein anderes eingestellt ist
        if info["model"] != RECOMMENDED_MODEL:
            info["recommended"] = self._optional_model_info(RECOMMENDED_MODEL, info["enabled"])
        return info

    # --- Sprachen und Stimmen (2026-11-12, Nutzer-Auftrag: möglichst alle Sprachen) ---------------------------
    def _note_missing_voice(self, lang: str | None) -> None:
        """Für eine gewählte Sprache ohne geladene Stimme einmal sagen, wo es sie gibt (die Antwort kommt als Text)."""
        if lang in (None, language.GERMAN, language.ENGLISH) or lang not in language.NAMES:
            return
        voice = piper_voices.voice_for(lang)
        if voice and piper_voices.installed(voice):
            return
        name = language.NAMES[lang][1]
        self.notice(f"voice_missing_{lang}", f"Für {name} ist noch keine Stimme geladen — Settings → Sprachen. "
                    "Bis dahin antworte ich in dieser Sprache nur als Text.", level="info", min_interval=3600)

    def _languages_info(self) -> dict:
        chosen = [code for code in getattr(self.stt, "languages", []) if code in language.NAMES]
        rows = []
        for code, (native, german, _english) in language.NAMES.items():
            voice = piper_voices.voice_for(code)
            entry = piper_voices.VOICES.get(voice) or {}
            rows.append({"code": code, "name": german, "native": native, "enabled": code in chosen,
                         "primary": bool(chosen) and code == chosen[0],
                         "voice": {"id": voice, "label": entry.get("label", ""), "license": entry.get("license", ""),
                                   "size_mb": entry.get("size_mb"), "installed": piper_voices.installed(voice)}
                         if voice else None})
        rows.sort(key=lambda row: (not row["enabled"], row["name"]))
        return {"type": "languages_info", "languages": rows}

    async def _ws_piper_voice_get(self, ws, data) -> None:  # noqa: ARG002 — Antwort per Broadcast
        self._piper_voice_get(data.get("voice"))

    async def _ws_languages_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, await self._in_executor(self._languages_info))

    async def _ws_languages_set(self, ws, data) -> None:
        """Settings → Sprachen: die Sprachen, die Trinity erkennt und in denen sie antwortet (stt.languages). Die
        bisherige erste (bevorzugte) bleibt vorn, wenn sie gewählt bleibt."""
        wanted = data.get("languages") if isinstance(data.get("languages"), list) else []
        codes = list(dict.fromkeys(code for code in wanted if isinstance(code, str) and code in language.NAMES))
        if not codes:
            await self._reply(ws, {"type": "languages_saved", "ok": False, "message": "Mindestens eine Sprache wählen."})
            return
        current = list(getattr(self.stt, "languages", []))
        if current and current[0] in codes:
            codes.remove(current[0])
            codes.insert(0, current[0])
        ok = await self._in_executor(update_settings, {"stt": {"languages": codes}})
        if ok:
            self.stt.languages = codes
        self_optimize.log_event("languages_changed", languages=codes, ok=bool(ok))
        await self._reply(ws, {"type": "languages_saved", "ok": bool(ok),
                               "message": "Gespeichert — gilt sofort." if ok else "Speichern fehlgeschlagen."})
        await self._reply(ws, await self._in_executor(self._languages_info))

    def _assign_check(self, role: str, model: str) -> str:
        """Leer, wenn das installierte Modell die Rolle kann (laut Ollama /api/show), sonst der Grund."""
        from backend.services import hardware
        from backend.services.vision_service import VISION_MODELS

        if not model_installed(model, list(self.health.get("models") or [])):
            return f"{model or 'Dieses Modell'} ist nicht installiert — erst laden."
        # Hardware-Regel (CLAUDE.md): nichts zuweisen, was nicht in den Speicher passt — sonst lädt es beim nächsten Start.
        # shortcut: Größen nur aus dem Katalog; frei benannte Modelle prüft erst MemoryGuard beim Laden.
        size = hardware.CATALOG.get(model.removesuffix(":latest"), (0.0, ""))[0]
        if hardware.too_big(size, hardware.detect()):
            return f"{model} braucht {size:g} GB und ist zu groß für diesen PC."
        base_url = str(cfg_get(self.settings, "local_llm.base_url", "http://127.0.0.1:11434"))
        caps = hardware.capabilities(base_url, model)
        if role == "vision":
            if "vision" in (caps or []) or (caps is None and model in VISION_MODELS):
                return ""
            return f"{model} versteht keine Bilder."
        if caps is not None and "completion" not in caps:
            return f"{model} kann keine Texte schreiben (z. B. ein Embedding-Modell)."
        return ""

    async def _ws_model_assign(self, ws, data) -> None:
        """Setup und Models-Panel (Nutzer-Auftrag 2026-11-17): ein installiertes Modell einer Rolle zuweisen —
        Hauptmodell, Rückfall, Code (local_llm.*) oder Bilder (vision.model). Gespräche nutzen es sofort, andere
        Teile, die das Modell beim Start lesen, nach dem nächsten Neustart."""
        from backend.services.model_router import LOCAL_ROLES, follow_role

        role = data.get("role") if data.get("role") in (*LOCAL_ROLES, "vision") else ""
        model = data.get("model") if isinstance(data.get("model"), str) else ""
        reason = "Unbekannte Rolle." if not role else await self._in_executor(self._assign_check, role, model)
        ok = False
        if not reason:
            if role == "vision":
                patch = {"vision": {"model": model}}
            else:
                fresh = load_settings()
                old = str(cfg_get(fresh, f"local_llm.{LOCAL_ROLES[role]}", getattr(self.router, LOCAL_ROLES[role])))
                routing = cfg_get(fresh, "llm_routing", {}) or {}
                patch = {"local_llm": {LOCAL_ROLES[role]: model},
                         "llm_routing": follow_role(routing if isinstance(routing, dict) else {}, role, old, model)}
            ok = bool(await self._in_executor(update_settings, patch))
            reason = "" if ok else "Speichern fehlgeschlagen."
        if ok and role == "vision":
            self.vision.model = model
            self.vision._local_missing = False
        elif ok:
            self.router.set_local_model(role, model)
        self_optimize.log_event("model_assigned", role=role, model=model, ok=ok)
        await self._reply(ws, {"type": "model_assigned", "role": role, "model": model, "ok": ok,
                               "message": "Gespeichert — gilt für Gespräche sofort, überall nach dem nächsten "
                                          "Neustart." if ok else f"Nicht zugewiesen: {reason}"})
        await self._reply(ws, {"type": "providers_info", **await self._in_executor(self._providers_info)})

    def _model_catalog(self) -> list[dict]:
        from backend.services import hardware

        return hardware.catalog(hardware.detect([str(m) for m in self.health.get("models") or []]))

    def _optional_model_info(self, model: str, enabled: bool) -> dict:
        from backend.services import hardware

        return {"model": model, "enabled": enabled,
                "installed": model_installed(model, list(self.health.get("models") or [])),
                "size_gb": hardware.CATALOG.get(model, (None,))[0]}

    def _routing_choices(self) -> list[dict]:
        """Zieldatei 7.1 Kriterium 4: je Aufgabenklasse die wählbaren Modelle — installierte lokale und Cloud-Anbieter.
        Nicht verfügbar (mit Grund): kein Key, ausgeschaltet, oder die Datenschleuse sperrt den Weg für diese Aufgabe
        (z.B. Gespräche nur zu Groq, Zieldatei 4.5). Prüft Verfügbarkeit, nicht Qualität."""
        installed = [str(m) for m in self.health.get("models") or [] if str(m).strip()]
        option_lists = self._target_options()
        configured = cfg_get(self.settings, "llm_routing", {}) or {}
        choices = []
        for task, label in ROUTING_CLASSES:
            model, provider = self.router._routing_entry(task)
            # Anhang E.3: Ort, warum aktiv (eigene Wahl oder Voreinstellung) und Rückfall je Aufgabe
            own = task in configured or isinstance(self.router.routing.get(task), dict)
            if provider == "ollama":
                fallback = self.router.fallback_model if model != self.router.fallback_model else self.router.primary_model
            else:
                fallback = self.router.primary_model
            options = option_lists(task)
            current = next((o for o in options if o["provider"] == provider
                            and (o["model"] == model or provider != "ollama")), None)
            note = ""
            if provider == "ollama" and model not in installed:
                note = f"{model} ist nicht installiert — Trinity nimmt dann das Rückfallmodell"
            elif current is not None and not current["available"]:
                note = f"{current['label']}: {current['reason']}"
            elif current is None and provider == "claude":
                note = "Claude ist eingetragen, aber ohne Key — Trinity antwortet hier lokal"
            elif current is None:
                note = f"{provider} {model}".strip() + " ist kein wählbares Ziel"
            choices.append({"task": task, "label": label, "provider": provider, "model": model,
                            "available": not note, "note": note, "options": options,
                            "location": "lokal" if provider == "ollama" else "Cloud",
                            "origin": "eigene" if own else "voreinstellung", "fallback": f"lokal {fallback}"})
        return choices

    def _target_options(self):
        """Wählbare Ziele je task_type der Datenschleuse: installierte lokale Modelle und Cloud-Anbieter, gesperrte mit
        Grund. Gibt eine Funktion task_type -> Optionen zurück (Anbieterstatus wird nur einmal abgefragt)."""
        from backend.services.data_gate import DataGate

        gate = DataGate(self.settings)
        installed = [str(m) for m in self.health.get("models") or [] if str(m).strip()]
        providers = [p for p in self.cloud.status() if isinstance(p, dict) and p.get("name")]

        def options(task: str) -> list[dict]:
            found = [{"provider": "ollama", "model": m, "label": f"{m} · lokal", "available": True, "reason": ""}
                     for m in installed]
            for p in providers:
                if p.get("local_mode"):
                    reason = "Betriebsmodell Lokal (in der Einrichtung änderbar)"
                elif not p.get("key_set"):
                    reason = "kein Key"
                elif not p.get("enabled"):
                    reason = "ausgeschaltet"
                elif not p.get("sdk_available"):
                    reason = "Python-Paket fehlt"
                else:
                    reason = gate.blocked_reason(p["name"], task) or ""
                default_model = str(p.get("default_model") or "")
                found.append({"provider": p["name"], "model": default_model, "available": not reason, "reason": reason,
                              "label": f"{p.get('label') or p['name']} · {default_model or 'Standard'} · API"})
            return found

        return options

    # --- Hierarchie der Sekretär-Vordertür (Anhang D.2, D.10 Schritt 3b) ---------
    def _chain_choices(self) -> list[dict]:
        """Je Weichen-Klasse eine geordnete Kette von Zielen (`front_door.chains`). Ohne eigene Kette die
        Voreinstellung nach Keys und Betriebsmodell: Wissensfragen zuerst Groq, wenn erlaubt, sonst lokal.
        Gesperrte Ziele bleiben sichtbar, aber ausgegraut; „lokal“ verlässt den PC nie."""
        option_lists = self._target_options()
        saved = cfg_get(self.settings, "front_door.chains", {}) or {}
        primary = {"provider": "ollama", "model": self.router.primary_model}
        # Anhang E.3: warum eine Cloud-Stelle der Kette gerade nicht greift (die Kette ordnet nur, die Erlaubnis
        # kommt aus Opt-in und Schleuse — dieselben Bedingungen wie in _cloud_targets)
        if not cfg_get(self.settings, "front_door.enabled", True):
            cloud_off = "Vordertür ist aus — Trinity nutzt den alten Direktweg"
        elif not cfg_get(self.settings, "specialists.enabled", False):
            cloud_off = "Cloud-Stellen ruhen: Spezialisten sind aus"
        elif not cfg_get(self.settings, "specialists.roles.fast.enabled", False):
            cloud_off = "Cloud-Stellen ruhen: Rolle „Eilfragen“ ist aus"
        elif not data_gate_active(self.settings):
            cloud_off = "Cloud-Stellen ruhen: Datenschleuse ist aus"
        else:
            cloud_off = ""
        fallback = f"Fällt alles aus: lokal {self.router.primary_model}, dann {self.router.fallback_model}"
        result = []
        for klass, label, gate_task in FRONT_DOOR_CHAINS:
            options = option_lists(gate_task)
            if klass == "lokal":
                options = [o if o["provider"] == "ollama" else {
                    **o, "available": False, "reason": "Gespräch und Persönliches bleiben auf dem PC"} for o in options]
            usable = {(o["provider"], o["model"]) for o in options if o["available"]}
            chain = saved.get(klass) if isinstance(saved, dict) else None
            own = isinstance(chain, list) and bool(chain)
            groq = None
            if not own:
                groq = next((o for o in options if o["provider"] == "groq" and o["available"]), None)
                chain = ([{"provider": "groq", "model": groq["model"]}] if klass == "wissen" and groq else []) + [primary]
            if own:
                reason = "deine Reihenfolge"
            elif klass == "lokal":
                reason = "Gespräch und Persönliches bleiben auf dem PC"
            elif klass == "wissen" and groq:
                reason = "Voreinstellung: Groq beantwortet Wissensfragen schnell, lokal als Rückfall"
            else:
                reason = "Voreinstellung: lokales Hauptmodell"
            entries = []
            for entry in chain:
                if not isinstance(entry, dict):
                    continue
                key = (str(entry.get("provider") or ""), str(entry.get("model") or ""))
                option = next((o for o in options if (o["provider"], o["model"]) == key), None)
                entries.append({"provider": key[0], "model": key[1],
                                "label": option["label"] if option else f"{key[0]} {key[1]}".strip(),
                                "available": key in usable,
                                "reason": "" if key in usable else (option or {}).get("reason") or "nicht verfügbar",
                                "location": "lokal" if key[0] == "ollama" else "Cloud"})
            note = ""
            if any(e["location"] == "Cloud" for e in entries):
                note = ("Diese Klasse verlässt den PC nie — Cloud-Stellen werden übersprungen"
                        if klass not in ("wissen", "denken", "code") else cloud_off)
            result.append({"klass": klass, "label": label, "chain": entries, "options": options,
                           "origin": "eigene" if own else "voreinstellung", "reason": reason,
                           "fallback": fallback, "note": note})
        return result

    async def _ws_chain_set(self, ws, data) -> None:
        klass, chain = data.get("klass"), data.get("chain")
        choice = next((c for c in await self._in_executor(self._chain_choices) if c["klass"] == klass), None)
        allowed = {(o["provider"], o["model"]) for o in (choice or {}).get("options", []) if o["available"]}
        entries = []
        if isinstance(chain, list):
            entries = [(str(e.get("provider") or ""), str(e.get("model") or "")) for e in chain if isinstance(e, dict)]
        if choice is None:
            problem = "unbekannte Klasse"
        elif not entries:
            problem = "die Kette ist leer"
        elif len(set(entries)) != len(entries):
            problem = "ein Ziel ist doppelt"
        elif any(e not in allowed for e in entries):
            problem = "ein Ziel ist gesperrt oder unbekannt"
        else:
            problem = ""
        if problem:
            await self._reply(ws, {"type": "chain_saved", "klass": klass, "ok": False,
                                   "message": f"Nicht gespeichert: {problem}."})
            return
        value = [{"provider": p, "model": m} for p, m in entries]
        ok = await self._in_executor(update_settings, {"front_door": {"chains": {klass: value}}})
        if ok:
            self.settings.setdefault("front_door", {}).setdefault("chains", {})[klass] = value
        self_optimize.log_event("chain_changed", klass=klass, chain=value, ok=bool(ok))
        message = f"{choice['label']}: " + " → ".join(f"{p} {m}".strip() for p, m in entries)
        await self._reply(ws, {"type": "chain_saved", "klass": klass, "ok": bool(ok),
                               "message": message if ok else "Speichern fehlgeschlagen."})
        await self._reply(ws, {"type": "providers_info", **await self._in_executor(self._providers_info)})

    # --- Hardware und Modelle (Zieldatei 7.1 Kriterium 6, 2026-11-07) -----
    def _hardware_info(self) -> dict:
        from backend.services import hardware

        info = hardware.detect([str(m) for m in self.health.get("models") or []])
        return {"type": "hardware_info", **info, "ollama_reachable": self.health.get("ollama"),
                "ollama_installed": self.ollama_repair.installed(),
                "recommendation": hardware.recommend(info, str(cfg_get(self.settings, "hardware.small_model",
                                                                       hardware.SMALL_MODELS[0]))),
                # 2026-11-17: weitere Modelle zum Laden und die aktuelle Rollen-Zuweisung (model_assign)
                "catalog": hardware.catalog(info),
                "roles": {"primary": self.router.primary_model, "fallback": self.router.fallback_model,
                          "code": self.router.code_model, "vision": str(getattr(self.vision, "model", "") or "")}}

    async def _ws_hardware_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, await self._in_executor(self._hardware_info))

    def _runtime_info(self) -> dict:
        """Zieldatei 60.4, Stufe 1.0: Runtime-Schnittstelle, Modelle mit Einschätzung und Ressourcen. Nur lesen,
        abschaltbar mit `local_runtime.enabled` (Regel 9)."""
        from backend.services import local_runtime

        if not cfg_get(self.settings, "local_runtime.enabled", True):
            return {"type": "runtime_info", "enabled": False}
        adapter = local_runtime.OllamaAdapter(str(cfg_get(self.settings, "local_llm.base_url", "http://127.0.0.1:11434")))
        return {"type": "runtime_info", "enabled": True,
                **local_runtime.snapshot(adapter, deep=local_runtime.deep_settings(self.settings))}

    async def _ws_runtime_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, await self._in_executor(self._runtime_info))

    def _function_test(self) -> dict:
        from backend.services import function_test

        if not cfg_get(self.settings, "setup.function_test", True):     # Regel 9
            return {"checks": [], "ready": True, "skipped": True}
        return function_test.run(local=self.local, model=self.router.primary_model, tts=self.tts,
                                 mic_ok=self._mic_ok(), vault=self.memory.vault_path)

    async def _ws_function_test(self, ws, data) -> None:  # noqa: ARG002
        """Zieldatei 27.1 Punkt 10: nach dem Neustart am Ende des Setups prüfen, ob Trinity bereit ist."""
        await self._reply(ws, {"type": "function_test_result", **await self._in_executor(self._function_test)})

    async def _ws_model_pull(self, ws, data) -> None:
        """Ein Ollama-Modell laden — nur auf Knopfdruck (Nutzer-Entscheidung 2026-11-07), im Hintergrund, mit
        Fortschritt per Broadcast. Seit 2026-11-17 jedes Modell mit gültigem Namen (Nutzer-Auftrag)."""
        from backend.services import hardware

        model = data.get("model").strip() if isinstance(data.get("model"), str) else ""
        if not hardware.valid_model_name(model):
            await self._reply(ws, {"type": "model_pull_done", "model": model, "ok": False,
                                   "message": "Ungültiger Modellname."})
            return
        base_url = str(cfg_get(self.settings, "local_llm.base_url", "http://127.0.0.1:11434"))

        def run() -> None:
            def progress(fraction: float, status: str) -> None:
                self.broadcast({"type": "model_pull_progress", "model": model, "fraction": round(fraction, 3),
                                "status": status})
            ok, message = hardware.pull_once(base_url, model, progress)
            if ok:
                models = list(self.health.get("models") or [])
                if model not in models:
                    self.health["models"] = models + [model]
                if model == getattr(self.vision, "model", None):
                    self.vision._local_missing = False   # ab sofort wieder lokal zuerst, ohne Neustart
                if model == getattr(self.codebase_rag, "ollama_embedding_model", None):
                    self.codebase_rag._own_checked_at = 0.0  # Code-Wissen und Erinnerung prüfen sofort neu
            self_optimize.log_event("model_pull", model=model, ok=ok)
            self.broadcast({"type": "model_pull_done", "model": model, "ok": ok,
                            "message": f"{model} ist geladen." if ok else message})

        threading.Thread(target=run, name="task-model-pull", daemon=True).start()   # Präfix: conftest wartet darauf
        await self._reply(ws, {"type": "model_pull_started", "model": model})

    async def _ws_ollama_install(self, ws, data) -> None:  # noqa: ARG002
        """Anhang D.11: Setup-Knopf „Ollama installieren“ (Bestätigung im Setup). Offizieller Installer, nur mit
        gültiger Signatur von Ollama Inc. gestartet; Fortschritt per Broadcast wie beim Modell-Laden."""
        if self._ollama_installing:
            await self._reply(ws, {"type": "ollama_install_started"})
            return
        self._ollama_installing = True

        def run() -> None:
            try:
                ok, message = ollama_repair.install(
                    lambda fraction: self.broadcast({"type": "ollama_install_progress", "fraction": round(fraction, 2)}))
            finally:
                self._ollama_installing = False
            self_optimize.log_event("ollama_install", ok=ok)
            self.broadcast({"type": "ollama_install_done", "ok": ok, "message": message})

        threading.Thread(target=run, name="task-ollama-install", daemon=True).start()
        await self._reply(ws, {"type": "ollama_install_started"})

    async def _ws_routing_set(self, ws, data) -> None:
        task, provider, model = data.get("task"), data.get("provider"), data.get("model", "")
        choice = next((c for c in await self._in_executor(self._routing_choices) if c["task"] == task), None)
        option = next((o for o in (choice or {}).get("options", [])
                       if o["provider"] == provider and o["model"] == model), None)
        if option is None or not option["available"]:
            reason = (option or {}).get("reason") or "unbekannte Aufgabe oder unbekanntes Modell"
            await self._reply(ws, {"type": "routing_saved", "task": task, "ok": False,
                                   "message": f"Nicht gespeichert: {reason}."})
            return
        ok = await self._in_executor(update_settings, {"llm_routing": {task: {"provider": provider, "model": model}}})
        if ok:
            await self._in_executor(self.reload_provider_settings)
        self_optimize.log_event("routing_changed", task=task, provider=provider, model=model, ok=bool(ok))
        await self._reply(ws, {"type": "routing_saved", "task": task, "ok": bool(ok),
                               "message": f"{choice['label']}: {option['label']}" if ok else "Speichern fehlgeschlagen."})
        await self._reply(ws, {"type": "providers_info", **await self._in_executor(self._providers_info)})

    async def _ws_providers_get(self, ws, data) -> None:
        await self._reply(ws, {"type": "providers_info", **await self._in_executor(self._providers_info)})

    def reload_provider_settings(self) -> None:
        """Nach dem Speichern im Models-Panel (Electron schreibt settings.json per
        IPC): Keys, routing_mode und der Claude-Pfad gelten ohne Neustart."""
        settings = load_settings()
        self.cloud.reload(settings)
        self.router.apply_settings(settings)
        llm = LLMService(settings, budget_guard=self.budget_guard)
        llm.on_event = self._on_backend_event
        self.llm = llm
        self.router.llm = llm

    async def _ws_providers_reload(self, ws, data) -> None:
        await self._in_executor(self.reload_provider_settings)
        await self._reply(ws, {"type": "providers_info", **await self._in_executor(self._providers_info)})

    async def _ws_provider_test(self, ws, data) -> None:
        provider = data.get("provider")
        if provider not in CLOUD_PROVIDERS:
            await self._reply(ws, {"type": "provider_test_result", "provider": provider, "ok": False,
                                   "message": "Unbekannter Provider."})
            return
        result = await self._in_executor(self.cloud.test, provider)
        # Anhang E.3: Zeitpunkt des letzten Tests bleibt über den Neustart — nur Zustand, nie Antwort oder Key
        result["last_test"] = await self._in_executor(provider_tests.record, provider, result)
        self_optimize.log_event("provider_test", provider=provider, ok=bool(result.get("ok")), kind=result.get("kind"))
        await self._reply(ws, {"type": "provider_test_result", **result})
        await self._reply(ws, {"type": "service_status", "services": await self._in_executor(self._service_status)})

    async def _ws_provider_models(self, ws, data) -> None:
        """B-a (2026-09-26): Modellliste mit dem gespeicherten Key — Vorschläge im Models-Panel."""
        provider = data.get("provider")
        if provider not in CLOUD_PROVIDERS:
            await self._reply(ws, {"type": "provider_models_result", "provider": provider, "ok": False, "models": [],
                                   "message": "Unbekannter Provider."})
            return
        result = await self._in_executor(self.cloud.list_models, provider)
        await self._reply(ws, {"type": "provider_models_result", **result})

    # --- Connections / Trinity Connect (Aufgabe 3) ------------------------
    def handle_connect_message(self, device: dict, text: str) -> str:
        """Eine Chat-Nachricht eines verbundenen Geräts — derselbe Pfad wie
        Dashboard-Chat (process_turn, speak=False: der PC bleibt stumm)."""
        result = self.process_turn(text, speak=False)
        return result.get("reply", "")

    async def _ws_connect_status(self, ws, data) -> None:
        status = self.connect.status()
        status["telegram"] = {
            "configured": bool(self.telegram.configured),
            "chat_id_known": bool(self.telegram.chat_id),
        }
        status["dashboard"] = {"running": self.dashboard_running, "port": self.dashboard_port}
        link_state = self.link_manager.status()
        link_state["saved_instances"] = self.link_client.list_instances()
        status["link"] = link_state
        await self._reply(ws, {"type": "connect_status", **status})

    async def _ws_link_status(self, ws, data) -> None:
        link_state = self.link_manager.status()
        link_state["saved_instances"] = self.link_client.list_instances()
        await self._reply(ws, {"type": "link_status", **link_state})

    async def _ws_link_pair_instance(self, ws, data) -> None:
        url = str(data.get("url") or "").strip()
        master_token = str(data.get("master_token") or "").strip()
        name = str(data.get("name") or "Remote Trinity").strip()
        trust_tier = str(data.get("trust_tier") or "paired").strip()
        scopes = data.get("scopes") if isinstance(data.get("scopes"), list) else ["chat", "tools"]
        if not url or not master_token:
            await self._reply(ws, {"type": "link_pair_result", "ok": False, "error": "URL und Pairing-/Master-Token erforderlich."})
            return
        try:
            entry = await self._in_executor(
                lambda: self.link_client.pair_and_save(url, master_token, name=name, trust_tier=trust_tier, requested_scopes=scopes)
            )
            full_cfg = next((i for i in self.link_client._load() if i.get("instance_id") == entry["instance_id"]), None)
            if full_cfg is not None:
                self.link_client.start_instance(full_cfg, reconnect=True)
            await self._reply(ws, {"type": "link_pair_result", "ok": True, "instance": entry})
            await self._ws_connect_status(ws, data)
        except Exception as exc:  # noqa: BLE001
            await self._reply(ws, {"type": "link_pair_result", "ok": False, "error": str(exc)})

    async def _ws_link_set_scopes(self, ws, data) -> None:
        actor_id = str(data.get("actor_id") or "").strip()
        trust_tier = data.get("trust_tier")
        scopes = data.get("scopes") if isinstance(data.get("scopes"), list) else None
        if not actor_id:
            await self._reply(ws, {"type": "link_scopes_updated", "ok": False, "error": "actor_id fehlt."})
            return
        try:
            grant = self.link_manager.set_peer_grant(actor_id, trust_tier=trust_tier, scopes=scopes)
            await self._reply(ws, {"type": "link_scopes_updated", "ok": True, "actor_id": actor_id, "grant": grant})
            await self._ws_connect_status(ws, data)
        except ValueError as exc:
            await self._reply(ws, {"type": "link_scopes_updated", "ok": False, "error": str(exc)})

    async def _ws_link_disconnect(self, ws, data) -> None:
        actor_id = str(data.get("actor_id") or "").strip()
        remove = bool(data.get("remove", False))
        ok = False
        if actor_id.startswith("instance:"):
            ok = await self.link_client.disconnect(actor_id.split(":", 1)[1], remove=remove)
        elif actor_id:
            ok = self.link_manager.unregister_session(actor_id)
        await self._reply(ws, {"type": "link_disconnected", "ok": ok, "actor_id": actor_id})
        await self._ws_connect_status(ws, data)

    async def _ws_link_halt(self, ws, data) -> None:
        if data.get("resume"):
            self.link_manager.resume()
            closed = 0
        else:
            closed = self.link_manager.halt_all()
        await self._reply(ws, {"type": "link_halted", "halted": self.link_manager.halted, "closed": closed})
        await self._ws_connect_status(ws, data)

    async def _ws_connect_remove_device(self, ws, data) -> None:
        device_id = data.get("device_id")
        ok = isinstance(device_id, str) and await self._in_executor(self.connect.remove_device, device_id)
        await self._reply(ws, {"type": "connect_device_removed", "device_id": device_id, "ok": bool(ok)})
        await self._ws_connect_status(ws, data)

    async def _ws_connect_test_push(self, ws, data) -> None:
        text = data.get("text") if isinstance(data.get("text"), str) and data.get("text").strip() else "Test-Nachricht von Trinity"
        result = await self.connect.push({"type": "notification", "text": text[:500]})
        await self._reply(ws, {"type": "connect_push_result", **result})

    # --- Kontakte (Anhang E.2) ---------------------------------------------
    # Personen liegen als Notizen in Kontakte/. Geräte sind nur Verweise, Rechte gibt es keine (Regel ⑦).
    # Ins Protokoll kommt nur die Aktion, nie ein Name (keine personenbezogenen Daten in Logs).
    def _contacts_enabled(self) -> bool:
        return bool(cfg_get(self.settings, "contacts.enabled", True))

    async def _ws_contacts_get(self, ws, data) -> None:
        vault = self.memory.vault_path
        enabled = self._contacts_enabled()
        contacts = await self._in_executor(contacts_service.list_contacts, vault) if enabled else []
        await self._reply(ws, {"type": "contacts_list", "enabled": enabled, "contacts": contacts,
                               "categories": list(contacts_service.CATEGORIES),
                               "vault_ok": bool(vault and Path(vault).is_dir())})

    async def _ws_contact_save(self, ws, data) -> None:
        if not self._contacts_enabled():
            result = {"ok": False, "message": "Kontakte sind ausgeschaltet (contacts.enabled).", "slug": None}
        else:
            known = {d["device_id"] for d in await self._in_executor(self.connect.list_devices)}
            try:
                result = await self._in_executor(contacts_service.save_contact, self.memory.vault_path, data, known)
            except OSError:
                logger.exception("Kontakt speichern fehlgeschlagen")
                result = {"ok": False, "message": "Speichern fehlgeschlagen.", "slug": data.get("slug")}
        self_optimize.log_event("contact_save", ok=result["ok"], new=not data.get("slug"))
        await self._reply(ws, {"type": "contact_saved", **result})
        await self._ws_contacts_get(ws, data)

    async def _ws_contact_delete(self, ws, data) -> None:
        ok = False
        if self._contacts_enabled():
            try:
                ok = await self._in_executor(contacts_service.delete_contact, self.memory.vault_path, data.get("slug"))
            except OSError:
                logger.exception("Kontakt löschen fehlgeschlagen")
        self_optimize.log_event("contact_delete", ok=ok)
        await self._reply(ws, {"type": "contact_deleted", "ok": ok, "slug": data.get("slug")})
        await self._ws_contacts_get(ws, data)

    # --- Skills / Learn Mode (Aufgabe 4) ----------------------------------
    async def _skills_info(self) -> dict:
        skills = await self._in_executor(self.learn_agent.get_available_skills)
        return {"type": "skills_info", "skills": skills, **self.learn_agent.public_state()}

    async def _ws_skills_get(self, ws, data) -> None:
        await self._reply(ws, await self._skills_info())

    async def _ws_skill_details(self, ws, data) -> None:
        slug = data.get("slug")
        details = await self._in_executor(self.learn_agent.skill_files, slug) if isinstance(slug, str) else None
        await self._reply(ws, {"type": "skill_details", "slug": slug, "ok": details is not None,
                               **({"files": details["files"]} if details else {})})

    async def _ws_skill_activate(self, ws, data) -> None:
        slug = data.get("slug")
        ok = isinstance(slug, str) and self.learn_agent.set_pinned(slug, bool(data.get("active")))
        self_optimize.log_event("learn_session", event="skill_context", slug=slug, active=bool(data.get("active")), ok=ok)
        await self._reply(ws, await self._skills_info())

    async def _ws_skill_delete(self, ws, data) -> None:
        slug = data.get("slug")
        deleted = await self._in_executor(self.learn_agent.delete_skill, slug) if isinstance(slug, str) else None
        await self._reply(ws, {"type": "skill_deleted", "slug": slug, "ok": deleted is not None})
        await self._reply(ws, await self._skills_info())

    # --- Erweiterungen (2026-11-07, Zieldatei 5 / 1.0-Kriterium 1) --------
    def _extension_profile(self) -> str:
        try:
            return self.extensions.profile_block()
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine kaputte Erweiterung darf keine Antwort kippen
            logger.warning("Verhaltens-Erweiterung nicht lesbar: %s", exc)
            return ""

    def _extension_skill(self, text: str) -> dict | None:
        """Aktive Skill-Erweiterung, deren Stichwort trifft -> Orchestrator-Ergebnis {chat, speech}, sonst None."""
        try:
            ext = self.extensions.match_skill(text, keyword_hit)
            if ext is None:
                return None
            route = self.extensions.skill_route(ext, text)
            if route is not None:      # vorhandener lesender Dienst (Recherche, Wetter) — läuft wie der Befehl selbst
                self_optimize.log_event("extension_skill", id=ext.id, source=f"route-{route[0]}")
                return {"route": route}
            reply = self.extensions.skill_reply(ext, text, self.router)
        except Exception as exc:  # noqa: BLE001 — Regel 4: im Zweifel normales Gespräch
            logger.warning("Skill-Erweiterung fehlgeschlagen: %s", exc)
            return None
        self_optimize.log_event("extension_skill", id=ext.id, source=reply["source"])
        return {"chat": reply["text"], "speech": reply["text"]}

    async def _ws_extensions_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, await self._in_executor(self.extensions.info))

    # Zieldatei 4.6 (2026-11-10): Rückfragen und Budgets kommen nur aus einer Handlung des Nutzers im HUD
    async def _ws_payment_decide(self, ws, data) -> None:
        pay_id = data.get("id") if isinstance(data.get("id"), str) else ""
        message = await self._in_executor(self.payments.decide, pay_id, data.get("approve") is True, "hud")
        await self._reply(ws, {"type": "message", "role": "trinity", "text": message})

    async def _ws_budget_decide(self, ws, data) -> None:
        offer_id = data.get("id") if isinstance(data.get("id"), str) else ""
        message = await self._in_executor(self.payments.decide_budget, offer_id, data.get("approve") is True, "hud")
        await self._reply(ws, {"type": "message", "role": "trinity", "text": message})
        await self._ws_wallet_budgets_get(ws, data)

    async def _ws_budget_set(self, ws, data) -> None:
        ok, message = await self._in_executor(self.payments.set_budget, str(data.get("goal") or ""),
                                              data.get("eur"), str(data.get("title") or "")[:120], "hud")
        await self._reply(ws, {"type": "budget_result", "ok": ok, "goal": data.get("goal"), "message": message})
        await self._ws_wallet_budgets_get(ws, data)

    def _paid_source_offer(self, url: str, response) -> None:
        """4.6: Die Recherche traf auf eine kostenpflichtige Quelle (HTTP 402, x402) — nur mit eingeschaltetem Wallet
        wird daraus ein Zahlungswunsch (immer mit Rückfrage, kein Ziel). Nach dem Bezahlen kommt die Quelle in den Chat."""
        if not cfg_get(self.settings, "wallet.enabled", False):
            return

        def delivered(entry: dict, result: dict | None) -> None:
            if result and result.get("result"):
                text = re.sub(r"<[^>]+>", " ", str(result["result"].get("text") or ""))
                text = re.sub(r"\s+", " ", text).strip()[:600]
                self.broadcast({"type": "message", "role": "trinity",
                                "text": f"Bezahlte Quelle geholt ({url}): {text}"})

        crypto_pay.offer_payment(self.payments, self.settings, url, response, "Bezahlte Quelle für die Recherche",
                                 on_done=delivered)

    # Plan-Schritt 5 (Zieldatei 4.6): Panel Wallet. Die 12 Wörter gehen genau einmal an GENAU das anfragende Fenster
    # (_reply, nie broadcast), sie stehen in keinem Log und keinem Verlauf.
    async def _ws_wallet_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, await self._in_executor(wallet_panel.info, self.settings, self.payments))

    async def _ws_wallet_create(self, ws, data) -> None:  # noqa: ARG002
        from backend.services import wallet
        try:
            address, words = await self._in_executor(wallet.create)
        except wallet.WalletError as exc:
            await self._reply(ws, {"type": "wallet_result", "ok": False, "message": str(exc)})
            return
        self_optimize.log_event("wallet_created", address=address)
        await self._reply(ws, {"type": "wallet_created", "address": address, "words": words,
                               "positions": wallet.check_positions()})

    async def _ws_wallet_check(self, ws, data) -> None:
        from backend.services import wallet
        raw = data.get("answers") if isinstance(data.get("answers"), dict) else {}
        answers = {int(k): str(v) for k, v in raw.items() if str(k).isdigit()}
        result = wallet.check_words(answers)
        message = {True: "Richtig — die Wörter sind gesichert. Ich zeige sie nie wieder an.",
                   False: "Das passt nicht. Schau noch einmal auf deinen Zettel.",
                   None: "Die Prüfung ist vorbei. Ohne notierte Wörter lässt sich das Wallet nicht wiederherstellen."}[result]
        await self._reply(ws, {"type": "wallet_check_result", "result": result, "message": message})

    async def _ws_wallet_update(self, ws, data) -> None:
        patch, message = wallet_panel.update(self.settings, data if isinstance(data, dict) else {})
        ok = patch is not None and await self._in_executor(update_settings, patch)
        if ok:
            self.settings.setdefault("wallet", {}).update(patch["wallet"])
            self_optimize.log_event("wallet_settings", keys=sorted(patch["wallet"]))
        elif patch is not None:
            message = "Konnte die Einstellung nicht speichern."
        await self._reply(ws, {"type": "wallet_result", "ok": bool(ok), "message": message})
        # ohne Kontostand: der kostet zwei Netzabfragen, das Panel behält den letzten (balance_skipped)
        await self._reply(ws, await self._in_executor(wallet_panel.info, self.settings, self.payments, False))

    # Plan-Schritt 6: Karte — die Daten kommen genau einmal vom HUD und gehen nie zurück (nur letzte 4 Ziffern)
    async def _ws_wallet_card_set(self, ws, data) -> None:
        ok, message = await self._in_executor(wallet_panel.set_card, data if isinstance(data, dict) else {})
        if ok:
            self_optimize.log_event("wallet_card", action="set")
        await self._reply(ws, {"type": "wallet_result", "ok": ok, "message": message})
        await self._reply(ws, await self._in_executor(wallet_panel.info, self.settings, self.payments, False))

    async def _ws_wallet_card_remove(self, ws, data) -> None:  # noqa: ARG002
        removed = await self._in_executor(card_pay.remove)
        kinds = [k for k in (cfg_get(self.settings, "wallet.kinds", []) or []) if k != "card"]
        if removed and await self._in_executor(update_settings, {"wallet": {"kinds": kinds}}):
            self.settings.setdefault("wallet", {})["kinds"] = kinds
        self_optimize.log_event("wallet_card", action="remove")
        await self._reply(ws, {"type": "wallet_result", "ok": bool(removed),
                               "message": "Karte entfernt, Kartenzahlung ist aus." if removed else "Konnte die Karte nicht entfernen."})
        await self._reply(ws, await self._in_executor(wallet_panel.info, self.settings, self.payments, False))

    # Zieldatei 11.6: Panel „Schlaf“ — Zustand, Herzschlag, Bericht der letzten Nacht, Rücknahme je Korrektur
    async def _ws_cycle_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, self.cycle.info())

    async def _ws_sleep_now(self, ws, data) -> None:  # noqa: ARG002
        started = self.cycle.start_sleep("Knopf")
        await self._reply(ws, {"type": "sleep_result", "ok": started,
                               "message": "Ich schlafe jetzt — jede Eingabe weckt mich." if started else "Ich schlafe schon."})

    async def _ws_sleep_undo(self, ws, data) -> None:
        change_id = data.get("id") if isinstance(data.get("id"), str) else ""
        ok, message = await self._in_executor(sleep_review.undo, self.memory, change_id)
        await self._reply(ws, {"type": "sleep_result", "ok": ok, "message": message})
        await self._reply(ws, self.cycle.info())

    async def _ws_wallet_budgets_get(self, ws, data) -> None:  # noqa: ARG002
        def collect() -> dict:
            budgets = {slug: {"eur": entry.get("eur"), "left": str(self.payments.budget_left(slug))}
                       for slug, entry in self.payments.budgets().items() if isinstance(entry, dict)}
            return {"type": "wallet_budgets", "enabled": bool(cfg_get(self.settings, "wallet.enabled", False)),
                    "budgets": budgets}
        await self._reply(ws, await self._in_executor(collect))

    # 2026-11-11 (Nutzer-Auftrag): Coding im Terminal — backend/cli.py spricht hierüber mit Trinitys Orchestrator
    def _code_send(self, ws, message: dict) -> None:
        """Aus dem Worker-Thread an genau dieses Terminal."""
        if self._event_loop is not None and not self._event_loop.is_closed():
            asyncio.run_coroutine_threadsafe(self._reply(ws, message), self._event_loop)

    def _code_confirm_fn(self, ws, session_id: str):
        import secrets as _secrets

        if not hasattr(self, "_code_pending"):
            self._code_pending = {}

        def confirm(request: dict) -> bool:
            request_id = _secrets.token_hex(6)
            event, answer = threading.Event(), {"ok": False}
            self._code_pending[request_id] = (event, answer, id(ws))
            self._code_send(ws, {"type": "code_confirm_request", "session": session_id, "id": request_id, **request})
            event.wait(timeout=600)                # ohne Antwort: nein
            self._code_pending.pop(request_id, None)
            return bool(answer["ok"])
        return confirm

    async def _ws_code_open(self, ws, data) -> None:
        from backend.services import file_access

        if not cfg_get(self.settings, "code_agent.enabled", True):     # Regel 9
            await self._reply(ws, {"type": "code_access", "ok": False,
                                   "forbidden": "Coding im Terminal ist ausgeschaltet (code_agent.enabled)"})
            return
        cwd = str(data.get("cwd") or "")
        rule = file_access.rule_for(self.settings, cwd) if cwd else None
        reason = file_access.forbidden_reason(Path(cwd)) if cwd and rule is None else None
        await self._reply(ws, {"type": "code_access", "cwd": cwd, "ok": rule is not None,
                               "rule": rule.as_dict() if rule else None, "forbidden": reason})

    async def _ws_code_start(self, ws, data) -> None:
        from backend.agents import code_agent

        session_id, task = str(data.get("session") or ""), str(data.get("task") or "").strip()
        if not getattr(self, "_code_sessions", None):
            self._code_sessions = {}
        key = (id(ws), session_id)
        if not cfg_get(self.settings, "code_agent.enabled", True):     # Regel 9
            await self._reply(ws, {"type": "code_done", "session": session_id, "ok": False,
                                   "error": "Coding im Terminal ist ausgeschaltet (code_agent.enabled)."})
            return
        if _halted(self):                                   # 30.6 Kill Switch
            await self._reply(ws, {"type": "code_done", "session": session_id, "ok": False,
                                   "error": self._halted_outcome(task)["chat"]})
            return
        try:
            session = self._code_sessions.get(key)
            if session is None or str(session.root) != str(Path(str(data.get("cwd") or "")).resolve()):
                session = code_agent.CodeSession(data.get("cwd") or "", self.settings, self.local, self.cloud,
                                                 confirm=self._code_confirm_fn(ws, session_id),
                                                 address=(self._setup_behavior() or {}).get("address", "du"),
                                                 emit=lambda event: self._code_send(
                                                     ws, {"type": "code_event", "session": session_id, **event}))
                self._code_sessions[key] = session
        except code_agent.CodeAgentError as exc:
            await self._reply(ws, {"type": "code_done", "session": session_id, "ok": False, "error": str(exc)})
            return
        if not task:
            await self._reply(ws, {"type": "code_done", "session": session_id, "ok": False, "error": "Kein Auftrag."})
            return
        terminal_env = data.get("env") if isinstance(data.get("env"), dict) else {}
        session.terminal_env = {k: str(v)[:32768] for k, v in terminal_env.items() if k in ("PATH", "VIRTUAL_ENV")}

        def work() -> dict:
            try:
                result = session.run(task)
                self_optimize.log_interaction(task, result["answer"], intent="code_cli",
                                              source="code-" + ",".join(result["models"]),
                                              meta={"changed": result["changed"], "cwd": str(session.root)})
                return {"ok": True, **result}
            except code_agent.CodeAgentError as exc:
                return {"ok": False, "error": str(exc)}
            except Exception as exc:  # noqa: BLE001 — Regel 4: das Terminal bekommt eine Antwort, kein Absturz
                logger.exception("Coding-Auftrag fehlgeschlagen")
                return {"ok": False, "error": f"interner Fehler ({type(exc).__name__})"}

        # nicht auf den Auftrag warten: sonst bearbeitet diese Verbindung das „j“ der Rückfrage erst danach (Befund 11.11.)
        threading.Thread(target=lambda: self._code_send(ws, {"type": "code_done", "session": session_id, **work()}),
                         name="code-agent", daemon=True).start()

    async def _ws_code_confirm(self, ws, data) -> None:  # noqa: ARG002
        pending = getattr(self, "_code_pending", {}).get(str(data.get("id") or ""))
        if pending is not None and pending[2] == id(ws):
            pending[1]["ok"] = data.get("ok") is True
            pending[0].set()

    async def _ws_code_cancel(self, ws, data) -> None:
        session = getattr(self, "_code_sessions", {}).get((id(ws), str(data.get("session") or "")))
        if session is not None:
            session.cancel.set()
        for pending in list(getattr(self, "_code_pending", {}).values()):
            if pending[2] == id(ws):
                pending[0].set()

    async def _ws_code_reset(self, ws, data) -> None:
        """2026-11-12: „/neu“ im Terminal — die gespeicherte Sitzung dieses Ordners vergessen."""
        from backend.agents import code_agent

        session = getattr(self, "_code_sessions", {}).get((id(ws), str(data.get("session") or "")))
        cwd = str(data.get("cwd") or "")
        text = session.forget() if session is not None else (code_agent.forget_history(cwd) if cwd else "Neue Sitzung.")
        await self._reply(ws, {"type": "code_reset_result", "session": data.get("session"), "text": text})

    async def _ws_code_undo(self, ws, data) -> None:
        session = getattr(self, "_code_sessions", {}).get((id(ws), str(data.get("session") or "")))
        text = session.undo() if session is not None else "In dieser Sitzung wurde noch nichts geändert."
        await self._reply(ws, {"type": "code_undo_result", "session": data.get("session"), "text": text})

    async def _ws_code_roles_get(self, ws, data) -> None:  # noqa: ARG002
        from backend.agents import code_agent

        await self._reply(ws, await self._in_executor(code_agent.status_info, self.settings, self.local))

    async def _ws_code_roles_set(self, ws, data) -> None:
        from backend.agents import code_agent

        specs = data.get("models")
        specs = specs.split(",") if isinstance(specs, str) else [str(s) for s in specs or []]
        patch, message = code_agent.roles_patch(str(data.get("role") or ""), specs)
        ok = patch is not None and await self._in_executor(update_settings, patch)
        if ok:
            self.settings.setdefault("code_agent", {}).setdefault("roles", {}).update(patch["code_agent"]["roles"])
        await self._reply(ws, {"type": "code_roles_saved", "ok": bool(ok), "message": message})

    async def _ws_file_access_get(self, ws, data) -> None:  # noqa: ARG002
        from backend.services import file_access

        await self._reply(ws, {"type": "file_access_info",
                               "folders": [rule.as_dict() for rule in file_access.rules(self.settings)]})

    async def _save_file_access(self, ws, patch: dict | None, message: str, granted: str = "") -> None:
        from backend.services import file_access

        ok = patch is not None and await self._in_executor(update_settings, patch)
        if ok:
            self.settings["file_access"] = {**(self.settings.get("file_access") or {}), **patch["file_access"]}
            # 44.3: `granted` = Hash des Ordners, damit die Datenübersicht zeigt, seit wann er freigegeben ist
            self_optimize.log_event("file_access", folders=len(patch["file_access"]["folders"]),
                                    **({"granted": granted} if granted else {}))
        elif patch is not None:
            message = "Konnte die Einstellung nicht speichern — der Zugriff ist unverändert."
        info = {"type": "file_access_info", "folders": [rule.as_dict() for rule in file_access.rules(self.settings)]}
        await self._reply(ws, {**info, "type": "file_access_saved", "ok": bool(ok), "message": message})
        if ok:
            self.broadcast(info)          # jedes HUD-Fenster zeigt den neuen Stand
            # Zieldatei 40.5: ein entzogener Ordner nimmt die Auszüge seiner Wissensquellen gleich mit
            if getattr(self, "knowledge", None) is not None:
                await self._in_executor(self.knowledge.sync_revocations)

    async def _ws_file_access_add(self, ws, data) -> None:
        from backend.services import file_access

        from backend.services.data_overview import grant_id

        patch, message = file_access.add_patch(self.settings, str(data.get("path") or ""),
                                               data.get("write") is True, data.get("cloud") is True)
        # add_patch hängt den neuen Ordner hinten an
        granted = grant_id(patch["file_access"]["folders"][-1]["path"]) if patch else ""
        await self._save_file_access(ws, patch, message, granted)

    async def _ws_file_access_remove(self, ws, data) -> None:
        from backend.services import file_access

        patch, message = file_access.remove_patch(self.settings, str(data.get("path") or ""))
        await self._save_file_access(ws, patch, message)

    # --- Wissenszentrale (Zieldatei 40, PROTOTYP 2026-11-21) ------------------------------------------
    async def _knowledge_info(self, ws, reply_type: str = "knowledge_info", **extra) -> None:
        info = await self._in_executor(self.knowledge.info)
        await self._reply(ws, {"type": reply_type, **info, **extra})

    async def _save_knowledge(self, ws, patch: dict | None, message: str, action: str, source_id: str) -> None:
        """Quellen stehen in settings.json (wie die Ordner-Freigaben); Protokoll nur mit dem Hash der Quelle."""
        ok = patch is not None and await self._in_executor(update_settings, patch)
        if ok:
            self.settings["knowledge_center"] = {**(self.settings.get("knowledge_center") or {}),
                                                 **patch["knowledge_center"]}
            self_optimize.log_event("knowledge_source", action=action, source=source_id)
            await self._in_executor(self.knowledge.sync_revocations)
        elif patch is not None:
            message = "Konnte die Einstellung nicht speichern — die Quellen sind unverändert."
        await self._knowledge_info(ws, "knowledge_saved", ok=bool(ok), message=message)

    async def _ws_knowledge_get(self, ws, data) -> None:  # noqa: ARG002
        await self._knowledge_info(ws)

    async def _ws_knowledge_add(self, ws, data) -> None:
        from backend.services import knowledge_center

        path = data.get("path") if isinstance(data.get("path"), str) else ""
        data_class = data.get("data_class") if isinstance(data.get("data_class"), str) else "persönlich"
        patch, message = knowledge_center.add_patch(self.settings, path, self.context, data_class,
                                                    vault=self.memory.vault_path)
        source_id = knowledge_center.sources(patch)[-1]["id"] if patch else ""
        await self._save_knowledge(ws, patch, message, "add", source_id)

    async def _ws_knowledge_remove(self, ws, data) -> None:
        from backend.services import knowledge_center

        source_id = data.get("id") if isinstance(data.get("id"), str) else ""
        patch, message = knowledge_center.remove_patch(self.settings, source_id[:32])
        if patch is not None:
            await self._in_executor(self.knowledge.purge, source_id[:32])
        await self._save_knowledge(ws, patch, message, "remove", source_id[:32])

    async def _ws_knowledge_rights(self, ws, data) -> None:
        from backend.services import knowledge_center

        source_id = data.get("id") if isinstance(data.get("id"), str) else ""
        right = data.get("right") if isinstance(data.get("right"), str) else ""
        patch, message = knowledge_center.rights_patch(self.settings, source_id[:32], right[:16], data.get("on") is True)
        await self._save_knowledge(ws, patch, message, f"rights:{right[:16]}", source_id[:32])

    async def _ws_knowledge_scan(self, ws, data) -> None:
        source_id = data.get("id") if isinstance(data.get("id"), str) else ""
        result = await self._in_executor(self.knowledge.scan, source_id[:32])
        await self._knowledge_info(ws, "knowledge_scanned", ok=bool(result.get("ok")), message=result.get("message", ""))

    async def _ws_knowledge_search(self, ws, data) -> None:
        fields = {key: (data.get(key) if isinstance(data.get(key), str) else "")[:200]
                  for key in ("query", "name", "date_from", "date_to", "kind")}
        found = await self._in_executor(lambda: self.knowledge.search(**fields, limit=10))
        await self._reply(ws, {"type": "knowledge_results", "query": fields["query"], **found})

    async def _ws_knowledge_open(self, ws, data) -> None:
        """Öffnet das Original eines Fundes — nur über die Dokument-Nummer, nie ein frei gewählter Pfad."""
        target = await self._in_executor(self.knowledge.open_target, data.get("id"))
        direct = bool(target) and self.knowledge.opens_directly(target)
        if direct:
            ok = await self._in_executor(self.control_service.open_file, target)
        else:   # Skripte/Code nie ausführen, nur im Explorer zeigen
            ok = bool(target) and await self._in_executor(self.knowledge.reveal, target)
        message = "" if ok and direct else (
            "Im Explorer markiert — Programme und Skripte öffnet Trinity nicht direkt." if ok else
            "Die Datei lässt sich nicht öffnen (nicht mehr da oder nicht mehr freigegeben).")
        await self._reply(ws, {"type": "knowledge_opened", "ok": bool(ok), "message": message})

    # --- Lernen für den Nutzer (Zieldatei 41, PROTOTYP 2026-11-22) ------------------------------------
    async def _learning_info(self, ws, reply_type: str = "learning_info", **extra) -> None:
        info = await self._in_executor(self.learning.info)
        await self._reply(ws, {"type": reply_type, **info, **extra})

    async def _ws_learning_get(self, ws, data) -> None:  # noqa: ARG002
        await self._learning_info(ws)

    async def _ws_learning_update(self, ws, data) -> None:
        """Panel-Änderung: Profil, Plan, Karten, Selbstbewertung, Vorschlag übernehmen/verwerfen, Lernziel löschen."""
        result = await self._in_executor(self.learning.apply, data)
        await self._learning_info(ws, "learning_saved", ok=bool(result.get("ok")), message=result.get("message", ""),
                                  created=result.get("id", ""))

    async def _ws_learning_propose(self, ws, data) -> None:
        """Vorschläge nur auf Wunsch, vom lokalen Modell — sie bleiben unbestätigt, bis der Nutzer sie übernimmt."""
        result = await self._in_executor(self.learning.propose, data.get("id"), data.get("kind"))
        await self._learning_info(ws, "learning_saved", ok=bool(result.get("ok")), message=result.get("message", ""))

    # --- Zeitleiste, Versionen, Szenarien (Zieldatei 43, PROTOTYP 2026-11-22) ------------------------
    async def _timeline_info(self, ws, reply_type: str = "timeline_info", **extra) -> None:
        info = await self._in_executor(self.timeline.info)
        await self._reply(ws, {"type": reply_type, **info, **extra})

    async def _ws_timeline_get(self, ws, data) -> None:  # noqa: ARG002
        await self._timeline_info(ws)

    async def _ws_timeline_update(self, ws, data) -> None:
        """Quellen freigeben, eigene Ereignisse, ausblenden, Versionen löschen (nur einzeln), Szenarien an/aus."""
        result = await self._in_executor(self.timeline.apply, data)
        await self._timeline_info(ws, "timeline_saved", ok=bool(result.get("ok")), message=result.get("message", ""))

    async def _ws_timeline_compare(self, ws, data) -> None:
        result = await self._in_executor(self.timeline.compare, data.get("key"), data.get("a"), data.get("b"))
        await self._reply(ws, {"type": "timeline_compared", **result})

    async def _ws_timeline_scenario(self, ws, data) -> None:
        """Szenario A (und B) für ein offenes Ziel — reine Rechnung, am Ziel ändert sich nichts."""
        a = data.get("a") if isinstance(data.get("a"), dict) else {}
        b = data.get("b") if isinstance(data.get("b"), dict) else None
        result = await self._in_executor(self.timeline.run_scenario, data.get("id"), a, b)
        await self._reply(ws, {"type": "timeline_scenario_result", **result})

    # --- Zusammenhänge (Zieldatei 36.3, PROTOTYP 2026-11-22) ----------------------------------------
    async def _ws_graph_get(self, ws, data) -> None:  # noqa: ARG002
        """Wissensgraph aus den in der Zeitleiste freigegebenen Quellen — nur lesend, jede Beziehung mit Datei."""
        info = await self._in_executor(self.knowledge_graph.info)
        await self._reply(ws, {"type": "graph_info", **info})

    # 2026-11-11 (Nutzer-Entscheidung „Git bei Bedarf laden“): Settings → Selbstentwicklung
    async def _ws_git_status(self, ws, data) -> None:  # noqa: ARG002
        from backend.services import git_tools

        await self._reply(ws, await self._in_executor(git_tools.info))

    async def _ws_git_install(self, ws, data) -> None:  # noqa: ARG002
        from backend.services import git_tools

        if getattr(self, "_git_installing", False):
            return
        self._git_installing = True

        def work() -> None:
            try:
                ok, message = git_tools.download(
                    progress=lambda pct: self._code_send(ws, {"type": "git_install_progress", "percent": pct}))
            finally:
                self._git_installing = False
            self._code_send(ws, {"type": "git_install_result", "ok": ok, "message": message})
            self._code_send(ws, git_tools.info())

        threading.Thread(target=work, name="git-install", daemon=True).start()

    def auto_update_check(self) -> bool:
        """Schritt 22 (27.6, Nutzer-Freigabe 2026-11-21: täglich prüfen, nur melden): meldet eine neue Version einmal je
        Build. Lädt und installiert nichts, das geht weiter nur über Settings → Updates nach Bestätigung."""
        if not cfg_get(self.settings, "update.auto_check", True):
            return False
        from backend.services import updater

        try:
            info = updater.check(self.settings)
        except Exception as exc:  # noqa: BLE001 — eine Prüfung im Hintergrund darf nie etwas abbrechen
            logger.warning("Update-Prüfung fehlgeschlagen: %s", exc)
            self._note_update_check({"error": f"Prüfung fehlgeschlagen ({type(exc).__name__})"})
            return False
        self._note_update_check(info)
        latest = info.get("latest") or {}
        if not info.get("available") or not latest.get("build") \
                or latest["build"] == getattr(self, "_update_announced", None):
            return False
        self._update_announced = latest["build"]
        return self.notice("update_available", f"Trinity {latest.get('version') or latest['build']} ist verfügbar. Settings → Updates zeigt, was neu ist. Installiert wird erst nach deiner Bestätigung.", sticky=True, min_interval=0)

    # 2026-11-11 (Nutzer-Entscheidung „Update-Adresse einstellbar“): Settings → Updates
    async def _ws_update_check(self, ws, data) -> None:  # noqa: ARG002
        from backend.services import updater

        def gather() -> dict:
            found = updater.check(self.settings)
            # Schritt 22 (27.6): eigene Erweiterungen und Agenten, die die neue Version oder die Vorversion nicht kennt
            found["incompatible"] = updater.incompatible_here(
                self.settings, found.get("compat") if found.get("available") else None)
            found["previous_incompatible"] = updater.incompatible_here(
                self.settings, found.get("previous_compat") if found.get("previous") else None)
            self._note_update_check(found)
            return found

        info = await self._in_executor(gather)
        self.clear_notice("update_available")    # Schritt 22: im Panel gesehen, die Meldung hat ihren Zweck erfüllt
        outcome = getattr(self, "_update_outcome", None)
        if outcome:                 # Schritt 21: das Ergebnis des letzten Updates steht jetzt im Panel
            info["last_update"] = {"ok": outcome["ok"], "message": outcome["message"]}
            self.clear_notice("update_installed")
            self.clear_notice("update_failed")
        await self._reply(ws, info)

    async def _ws_update_install(self, ws, data) -> None:
        from backend.services import updater

        if getattr(self, "_update_running", False):
            return
        previous = data.get("target") == "previous"     # Schritt 21: Rückkehr zur Vorversion (previous.json)

        def pick(info: dict):
            return info["previous"] if previous else (info["latest"] if info["available"] else None)

        def describe():
            """Marketplace 3b: Stufe B — den Text zeigt Electron Main, der Build wird an die Nonce gebunden."""
            info = updater.check(self.settings)
            target = pick(info)
            if not target:
                return info["error"] or ("Es gibt keine ältere Version an der Update-Adresse." if previous
                                         else "Es gibt kein neueres Update.")
            own = info.get("own_changes") or []
            warn = (f"Achtung: Das Update überschreibt {len(own)} eigene Änderung(en) aus dem Entwicklermodus:\n- "
                    + "\n- ".join(own[:5]) + "\nSie bleiben im lokalen Git-Verlauf.\n\n") if own else ""
            broken = updater.incompatible_here(
                self.settings, info.get("previous_compat") if previous else info.get("compat"))
            if broken:
                warn += f"Achtung: Mit dieser Version laufen nicht mehr: {'; '.join(broken[:5])}.\n\n"
            name = target.get("version") or target.get("build")
            text = (f"Zur Vorversion Trinity {name} zurück? Vorher wird ein Backup angelegt, danach startet ihr Setup "
                    "und beendet Trinity kurz.") if previous else \
                f"Update auf Trinity {name} jetzt laden? Danach startet das Setup und beendet Trinity kurz."
            return warn + text, {"build": target.get("build")}

        ok, info = await self._critical(ws, "update_install", data, describe)
        if not ok:
            if info:
                await self._reply(ws, {"type": "update_result", "ok": False, "message": info})
            return
        if getattr(self, "_update_running", False):
            return
        self._update_running = True
        confirmed_build = info.get("build")

        def work() -> None:
            try:
                info = updater.check(self.settings)
                target = pick(info)
                if not target:
                    self._code_send(ws, {"type": "update_result", "ok": False, "message": info["error"] or (
                        "Es gibt keine ältere Version an der Update-Adresse." if previous else "Es gibt kein neueres Update.")})
                    return
                if target.get("build") != confirmed_build:
                    self._code_send(ws, {"type": "update_result", "ok": False, "message": (
                        "Die Version an der Update-Adresse hat sich seit der Bestätigung geändert. Bitte noch einmal "
                        "prüfen und bestätigen.")})
                    return
                path = updater.download(self.settings, target, progress=lambda pct: self._code_send(
                    ws, {"type": "update_progress", "percent": pct}))
                backup = ""
                if cfg_get(self.settings, "update.backup_before", True):
                    # 27.5: geprüftes Backup vor jedem Versionswechsel (create() stellt es zur Probe wieder her)
                    self._code_send(ws, {"type": "update_progress", "percent": 100, "text": "Lege ein Backup an …"})
                    result = self.backup.create(label="vor-update") if self.backup.enabled else {
                        "ok": False, "error": "Backup ist ausgeschaltet (backup.enabled)"}
                    if not result.get("ok"):
                        path.unlink(missing_ok=True)
                        self._code_send(ws, {"type": "update_result", "ok": False, "message": (
                            f"Backup vor dem Update fehlgeschlagen ({str(result.get('error') or '?').rstrip('.')}) — "
                            "nichts installiert. Ohne Backup: „Backup vor dem Update“ ausschalten.")})
                        return
                    backup = str(result.get("name") or "")
                updater.mark_pending(target, backup)       # nach dem Backup, sonst steckt die Marke darin
                saved = f"Backup {backup} angelegt. " if backup else ""
                self._code_send(ws, {"type": "update_result", "ok": True, "message": (
                    f"Prüfsumme stimmt. {saved}Das Setup startet und beendet Trinity für das Update.")})
                updater.launch(path)
            except Exception as exc:  # noqa: BLE001 — Regel 4: ehrlich melden, nichts installieren
                logger.warning("Update fehlgeschlagen: %s", exc)
                self._code_send(ws, {"type": "update_result", "ok": False, "message": str(exc)[:300]})
            finally:
                self._update_running = False

        threading.Thread(target=work, name="update", daemon=True).start()

    # Zieldatei 6.4 (2026-11-10): Entwicklermodus — nur der Nutzer schaltet ihn ein (Satz + Zeitraum), Trinity nie
    # --- Junior-Modus (Zieldatei 8.4, Kriterium 9, 2026-11-12) -------------
    async def _ws_junior_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, junior.info(self.settings))

    async def _ws_junior_unlock(self, ws, data) -> None:
        """Elternbereich: nur Zahlen (junior.usage_summary), nie Gespräche."""
        ok, message = junior.verify_pin(self.settings, str(data.get("pin") or ""))
        reply = {"type": "junior_parent", "ok": ok, "message": message}
        if ok:
            reply["usage"] = await self._in_executor(
                lambda: junior.usage_summary(self_optimize._read_interactions()))
        await self._reply(ws, reply)

    async def _ws_junior_set(self, ws, data) -> None:
        patch, message = junior.change_patch(self.settings, data)
        ok = patch is not None and await self._in_executor(update_settings, patch)
        if ok:
            self.settings.setdefault("junior", {}).update(patch["junior"])
            self_optimize.log_event("junior_settings", keys=sorted(k for k in patch["junior"] if not k.startswith("pin_")))
        elif patch is not None:
            message = "Speichern fehlgeschlagen."
        await self._reply(ws, {"type": "junior_result", "ok": bool(ok), "message": message})
        await self._reply(ws, junior.info(self.settings))

    def _profile_path(self) -> Path:
        return Path(config_module.SETTINGS_PATH).parent / user_profile.FILE_NAME

    async def _ws_profile_get(self, ws, data) -> None:  # noqa: ARG002
        info = await self._in_executor(user_profile.info, self.settings, self._profile_path(), date.today())
        await self._reply(ws, info)

    async def _ws_profile_set(self, ws, data) -> None:
        """Geburtsdatum (Selbstauskunft, 8.4): verschlüsselt gespeichert, geloggt wird nur die Aktion, nie der Wert."""
        ok, message, patch = await self._in_executor(user_profile.change, self.settings, self._profile_path(), data,
                                                     date.today())
        if ok and patch and await self._in_executor(update_settings, patch):
            self.settings.setdefault("junior", {}).update(patch["junior"])
        elif ok and patch:
            message = "Gespeichert, aber der Junior-Modus ließ sich nicht einschalten."
        if ok:
            self_optimize.log_event("profile_settings", action="set")
        await self._reply(ws, {"type": "profile_result", "ok": ok, "message": message})
        await self._ws_profile_get(ws, data)
        await self._reply(ws, junior.info(self.settings))

    async def _ws_profile_delete(self, ws, data) -> None:
        ok, message = await self._in_executor(user_profile.remove, self.settings, self._profile_path(), data)
        if ok:
            self_optimize.log_event("profile_settings", action="delete")
        await self._reply(ws, {"type": "profile_result", "ok": ok, "message": message})
        await self._ws_profile_get(ws, data)

    async def _ws_profile_export(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, await self._in_executor(user_profile.export, self._profile_path()))

    async def _ws_dev_mode_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, dev_mode.info(self.settings))

    async def _ws_dev_mode_enable(self, ws, data) -> None:
        patch, message = dev_mode.enable_patch(data.get("sentence"), data.get("minutes"))
        await self._save_dev_mode(ws, patch, message)

    async def _ws_dev_mode_disable(self, ws, data) -> None:  # noqa: ARG002
        await self._save_dev_mode(ws, dev_mode.disable_patch(), "Entwicklermodus aus — Trinity legt wieder nur Erweiterungen an.")

    async def _save_dev_mode(self, ws, patch: dict | None, message: str) -> None:
        ok = patch is not None and await self._in_executor(update_settings, patch)
        if ok:
            self.settings.setdefault("dev_mode", {}).update(patch["dev_mode"])
            self_optimize.log_event("dev_mode", active=dev_mode.active(self.settings),
                                    minutes=patch["dev_mode"].get("minutes"))
            self.broadcast(dev_mode.info(self.settings))      # jedes HUD-Fenster zeigt den Modus sofort
        elif patch is not None:
            message = "Konnte die Einstellung nicht speichern — der Modus ist unverändert."
        await self._reply(ws, {"type": "dev_mode_result", "ok": bool(ok), "message": message})

    async def _extension_done(self, ws, action: str, ext_id: str, ok: bool, message: str) -> None:
        self_optimize.log_event("extension", action=action, id=ext_id[:48], ok=ok)
        await self._reply(ws, {"type": "extension_result", "action": action, "id": ext_id, "ok": ok,
                               "message": message})
        self.broadcast(await self._in_executor(self.extensions.info))     # Farben wirken in jedem HUD-Fenster

    async def _extension_confirmed(self, ws, action: str, data: dict, describe, run) -> None:
        """Marketplace 4b (Lifecycle §7): Aktivieren (= Zustimmung zu den Rechten), Installieren, Rollback und
        Löschen nur mit Server-Nonce (Stufe A; Rechte über die Darstellung hinaus und Löschen mit Daten: Stufe B). describe(fields) und run(fields, extra) laufen im Executor; `extra`
        kommt aus dem Angebot (Server-Seite), der Client kann Token und Fingerabdruck nicht tauschen."""
        fields = confirm_gate.target(f"extension_{action}", data)
        key = fields.get("file") if action == "install" else fields.get("id")
        ext_id = key[:96] if isinstance(key, str) else ""
        if action != "delete" and _halted(self):
            # Not-Aus: nichts Neues einschalten; Ausschalten und Löschen bleiben erlaubt
            return await self._reply(ws, {"type": "extension_result", "action": action, "id": ext_id, "ok": False,
                                          "message": "Not-Aus aktiv — erst „weiter“, dann geht das wieder."})
        ok, info = await self._critical(ws, f"extension_{action}", data, lambda: describe(fields))
        if ok:
            result_ok, message = await self._in_executor(run, fields, info)
            return await self._extension_done(ws, action, ext_id, result_ok, message)
        if info:
            await self._reply(ws, {"type": "extension_result", "action": action, "id": ext_id, "ok": False,
                                   "message": info})

    @staticmethod
    def _text_field(fields: dict, key: str) -> str:
        return fields.get(key) if isinstance(fields.get(key), str) else ""

    async def _ws_extension_activate(self, ws, data) -> None:
        mgr, text = self.extensions, self._text_field
        await self._extension_confirmed(
            ws, "activate", data,
            lambda f: mgr.activation_offer(text(f, "id"), text(f, "fingerprint"), f.get("choose") is True),
            lambda f, extra: mgr.activate(text(f, "id"), text(f, "fingerprint"), f.get("choose") is True,
                                          expect_paused=list(extra.get("paused") or [])))

    async def _ws_extension_deactivate(self, ws, data) -> None:
        ext_id = data.get("id") if isinstance(data.get("id"), str) else ""
        ok, message = await self._in_executor(self.extensions.deactivate, ext_id)
        await self._extension_done(ws, "deactivate", ext_id, ok, message)

    async def _ws_extension_install(self, ws, data) -> None:
        mgr = self.extensions
        await self._extension_confirmed(
            ws, "install", data, lambda f: mgr.check_package(self._text_field(f, "file")),
            lambda f, extra: mgr.install_package(str(extra.get("token") or ""), str(extra.get("fingerprint") or "")))

    async def _ws_marketplace_get(self, ws, data) -> None:  # noqa: ARG002
        info = await self._in_executor(self.extensions.catalog_info)
        await self._reply(ws, {"type": "marketplace_info", **info})

    async def _ws_marketplace_refresh(self, ws, data) -> None:  # noqa: ARG002
        res = await self._in_executor(self.extensions.catalog_refresh)
        if res.get("stopped"):
            self.broadcast(await self._in_executor(self.extensions.info))
        info = await self._in_executor(self.extensions.catalog_info, res)
        await self._reply(ws, {"type": "marketplace_info", **info})

    async def _ws_marketplace_install(self, ws, data) -> None:
        fields = confirm_gate.target("marketplace_install", data)
        name = self._text_field(fields, "name")
        if _halted(self):
            return await self._reply(ws, {"type": "extension_result", "action": "marketplace_install", "id": name,
                                          "ok": False, "message": "Not-Aus aktiv — erst „weiter“, dann geht das wieder."})
        mgr = self.extensions
        ok, info = await self._critical(ws, "marketplace_install", data, lambda: mgr.catalog_check(name))
        if ok:
            result_ok, message = await self._in_executor(
                mgr.install_package, str(info.get("token") or ""), str(info.get("fingerprint") or ""))
            self_optimize.log_event("extension", action="marketplace_install", id=name[:48], ok=result_ok)
            await self._reply(ws, {"type": "extension_result", "action": "marketplace_install", "id": name,
                                   "ok": result_ok, "message": message})
            self.broadcast(await self._in_executor(mgr.info))
            cat = await self._in_executor(mgr.catalog_info)
            await self._reply(ws, {"type": "marketplace_info", **cat})
        elif info:
            await self._reply(ws, {"type": "extension_result", "action": "marketplace_install", "id": name,
                                   "ok": False, "message": info})

    async def _ws_extension_rollback(self, ws, data) -> None:
        mgr = self.extensions
        await self._extension_confirmed(
            ws, "rollback", data, lambda f: mgr.rollback_offer(self._text_field(f, "id")),
            lambda f, extra: mgr.rollback(self._text_field(f, "id"), str(extra.get("previous") or ""),
                                          str(extra.get("fingerprint") or "")))

    async def _ws_extension_delete(self, ws, data) -> None:
        mgr = self.extensions

        def describe(f):
            ext_id = self._text_field(f, "id")
            found = next((e for e in mgr.scan() if e.id == ext_id), None)
            if found is None:
                return "Diese Erweiterung gibt es nicht (mehr)."
            text = f"„{found.name}“ in den Papierkorb verschieben?"
            if f.get("with_data") is True:
                usage = extensions_module.data_usage(ext_id)
                text += (f" Mit seinen Daten: {usage['files']} Dateien, {(usage['bytes'] + 1023) // 1024} KB."
                         if usage else " Es hat keine gespeicherten Daten.")
            return text, ({"tier": "B"} if f.get("with_data") is True else {})   # ADR 0006 Punkt 3.4

        await self._extension_confirmed(
            ws, "delete", data, describe,
            lambda f, extra: mgr.delete(self._text_field(f, "id"), with_data=f.get("with_data") is True))

    async def _ws_module_run(self, ws, data) -> None:
        """Marketplace Schritt 9b: ein freigegebenes Code-Modul einmal im Extension Host laufen lassen. Nur hinter
        `extensions.code_modules` (Standard aus), nur aus dem HUD, nie im Not-Aus und immer nur ein Modul zugleich.
        Die Zustimmung zu den Rechten war das Aktivieren; der Tool Broker prüft trotzdem jeden Aufruf. Das Ergebnis
        ist untrusted und geht nur an den Aufrufer, nie ins Gespräch oder an ein Modell."""
        mod_id = data.get("id")[:96] if isinstance(data.get("id"), str) else ""

        async def refuse(message: str) -> None:
            await self._reply(ws, {"type": "module_result", "id": mod_id, "ok": False, "message": message})

        if cfg_get(self.settings, "extensions.code_modules", False) is not True:
            return await refuse("Code-Module sind ausgeschaltet (extensions.code_modules).")
        if not self._is_hud(ws):
            return await refuse("Code-Module starten nur aus dem HUD.")
        busy = "Es läuft schon ein Modul. Erst wenn es fertig ist, startet das nächste."
        halt = "Not-Aus aktiv — erst „weiter“, dann geht das wieder."
        if _halted(self) or self._module_hosts:
            return await refuse(halt if _halted(self) else busy)
        found = await self._in_executor(self.extensions.runnable, mod_id)
        if isinstance(found, str):
            return await refuse(found)
        from backend.module_host.host import ModuleHost        # spät: ctypes und Windows nur, wenn ein Modul läuft
        from backend.services.tool_broker import ToolBroker
        notices: list[str] = []
        broker = ToolBroker(self.settings, self.extensions.module_permissions,
                            notify=lambda _mid, text: notices.append(text), halted=lambda: _halted(self))
        host = ModuleHost(found.id, found.path / found.manifest["entry"],
                          extensions_module.MODULE_DATA_DIR / found.id, broker)
        if self._module_hosts:                       # zwischen Prüfung und hier lag ein await
            return await refuse(busy)
        self._module_hosts[found.id] = host
        if _halted(self):                            # stop_all aus einem anderen Thread sieht den Host oder wir das Halt
            self._module_hosts.pop(found.id, None)
            return await refuse(halt)
        try:
            out = await self._in_executor(host.run)
        finally:
            self._module_hosts.pop(found.id, None)
        ok = bool(out.get("ok"))
        self_optimize.log_event("module_run", id=found.id[:48], ok=ok, calls=int(out.get("calls") or 0))
        await self._reply(ws, {"type": "module_result", "id": found.id, "ok": ok,
                               "message": "Fertig." if ok else str(out.get("error") or "Modul fehlgeschlagen.")[:300],
                               "result": out.get("result") if ok else None, "notices": notices[:20],
                               "herkunft": out.get("herkunft"), "vertrauen": "untrusted"})

    async def _ws_learn_start(self, ws, data) -> None:
        topic = data.get("topic") if isinstance(data.get("topic"), str) else ""
        minutes = data.get("duration_minutes")
        minutes = float(minutes) if isinstance(minutes, (int, float)) and not isinstance(minutes, bool) else None
        depth = data.get("depth") if isinstance(data.get("depth"), str) else "standard"
        # E.4: erlaubte Quellen (fehlt = alle), Betriebsmodell, Ergebnisart — Unbekanntes prüft der LearnAgent
        raw_sources = data.get("sources")
        sources = ([s[:20] for s in raw_sources[:8] if isinstance(s, str)]
                   if isinstance(raw_sources, list) else None)
        mode = data.get("mode") if isinstance(data.get("mode"), str) else "settings"
        result_type = data.get("result_type") if isinstance(data.get("result_type"), str) else "summary"
        if _halted(self):                                   # 30.6 Kill Switch
            await self._reply(ws, {"type": "learn_started", "ok": False, "message": self._halted_outcome(topic)["chat"]})
            return
        result = await self.learn_agent.start_learning_session(topic[:200], minutes, depth, sources, mode, result_type)
        await self._reply(ws, {"type": "learn_started", **result})
        if result.get("ok"):
            self.say_when_idle(result["message"])

    async def _ws_learn_cancel(self, ws, data) -> None:
        ok = self.learn_agent.cancel_session()
        await self._reply(ws, {"type": "learn_cancelled", "ok": ok})

    # --- Ziele / Goal Engine (2026-09-25) ---------------------------------
    @staticmethod
    def _str_field(data: dict, key: str, max_len: int = 200) -> str:
        value = data.get(key)
        return value.strip()[:max_len] if isinstance(value, str) else ""

    async def _goal_result(self, ws, action: str, result: dict) -> None:
        await self._reply(ws, {"type": "goal_result", "action": action, "ok": bool(result.get("ok")),
                               "message": result.get("message", "")})
        await self._ws_goals_get(ws, {})

    async def _ws_goals_get(self, ws, data) -> None:
        await self._reply(ws, {"type": "goals_info", **await self._in_executor(self.goal_agent.public_state)})

    async def _ws_goal_create(self, ws, data) -> None:
        goal_type = data.get("goal_type") if data.get("goal_type") in ("business", "personal", "technical") else None
        result = await self._in_executor(self.goal_agent.create_goal, self._str_field(data, "text", 600), goal_type,
                                         data.get("planned") is True)
        await self._goal_result(ws, "create", result)

    async def _ws_goal_update(self, ws, data) -> None:
        # Nur Felder, die das Panel mitschickt; geprüft wird in GoalAgent.update_goal (E.5).
        changes: dict = {}
        if "priority" in data:
            changes["priority"] = data.get("priority")
        if "review_hours" in data:
            raw = data.get("review_hours")
            if raw in (None, ""):
                changes["review_hours"] = None
            elif isinstance(raw, int) and not isinstance(raw, bool):
                changes["review_hours"] = raw
            elif isinstance(raw, str) and raw.strip().isdigit():
                changes["review_hours"] = int(raw.strip())
            else:
                changes["review_hours"] = -1
        if "horizon" in data:
            changes["horizon"] = self._str_field(data, "horizon", 80)
        if "success_criteria" in data:
            raw = data.get("success_criteria")
            changes["success_criteria"] = [c for c in raw if isinstance(c, str)] if isinstance(raw, list) else None
        # Zieldatei 39 (2026-11-21): Art, Frist, Wiederholung, Blocker, Planinhalte, Fazit, Teilziel-Fristen
        if "kind" in data:
            changes["kind"] = data.get("kind")
        if "repeat_days" in data:
            raw = data.get("repeat_days")
            if raw in (None, ""):
                changes["repeat_days"] = None
            elif isinstance(raw, str) and raw.strip().isdigit():
                changes["repeat_days"] = int(raw.strip())
            else:
                changes["repeat_days"] = raw                    # Typ prüft GoalAgent
        if "due" in data:
            changes["due"] = self._str_field(data, "due", 10)
        for key in ("blockers", *PLAN_EXTRA_LISTS):
            if key in data:
                raw = data.get(key)
                changes[key] = [c for c in raw if isinstance(c, str)] if isinstance(raw, list) else None
        for key, limit in (("effort", 160), ("closing_note", 1000)):
            if key in data:
                changes[key] = self._str_field(data, key, limit)
        if "milestones" in data:
            changes["milestones"] = data.get("milestones")       # geprüft in GoalAgent._update_milestones
        result = await self._in_executor(self.goal_agent.update_goal, self._str_field(data, "slug"), changes)
        await self._goal_result(ws, "update", result)

    async def _ws_goal_archive(self, ws, data) -> None:
        result = await self._in_executor(self.goal_agent.archive_goal, self._str_field(data, "slug"))
        await self._goal_result(ws, "archive", result)

    async def _ws_goal_routine_done(self, ws, data) -> None:
        result = await self._in_executor(self.goal_agent.routine_done, self._str_field(data, "slug"))
        await self._goal_result(ws, "routine_done", result)

    async def _ws_goal_quiet_set(self, ws, data) -> None:
        hours = [data.get("start"), data.get("end")]
        if not all(isinstance(h, int) and not isinstance(h, bool) and 0 <= h <= 23 for h in hours):
            await self._goal_result(ws, "quiet_hours", {"ok": False, "message": "Ruhezeiten: Stunden 0–23."})
            return
        ok = await self._in_executor(update_settings, {"goal_engine": {"quiet_hours": hours}})
        result = {"ok": False, "message": "Speichern fehlgeschlagen."}
        if ok:
            self.settings.setdefault("goal_engine", {})["quiet_hours"] = hours
            result = await self._in_executor(self.goal_agent.set_quiet_hours, hours[0], hours[1])
        self_optimize.log_event("goal_quiet_hours", hours=hours, ok=bool(ok))
        await self._goal_result(ws, "quiet_hours", result)

    async def _ws_goal_milestone(self, ws, data) -> None:
        result = await self._in_executor(
            self.goal_agent.set_milestone, self._str_field(data, "slug"), "", bool(data.get("done")),
            self._str_field(data, "milestone_id", 40),
        )
        await self._goal_result(ws, "milestone", result)

    async def _ws_goal_add_milestone(self, ws, data) -> None:
        result = await self._in_executor(self.goal_agent.add_milestone, self._str_field(data, "slug"),
                                         self._str_field(data, "title", 160))
        await self._goal_result(ws, "add_milestone", result)

    async def _ws_goal_task(self, ws, data) -> None:
        result = await self._in_executor(self.goal_agent.set_task, self._str_field(data, "slug"),
                                         self._str_field(data, "task_id", 40), bool(data.get("done")))
        await self._goal_result(ws, "task", result)

    async def _ws_goal_review(self, ws, data) -> None:
        result = await self._in_executor(self.goal_agent.review_goal, self._str_field(data, "slug"),
                                         bool(data.get("force")), True)
        await self._goal_result(ws, "review", result)

    async def _ws_goal_decide(self, ws, data) -> None:
        result = await self._in_executor(self.goal_agent.decide, self._str_field(data, "proposal_id", 40) or None,
                                         bool(data.get("approve")), "panel")
        await self._goal_result(ws, "decide", result)

    async def _ws_goal_status(self, ws, data) -> None:
        status = data.get("status") if data.get("status") in ("planned", "active", "paused", "achieved", "cancelled") else ""
        if not status:
            await self._goal_result(ws, "status", {"ok": False, "message": "Unbekannter Status."})
            return
        result = await self._in_executor(self.goal_agent.set_status, self._str_field(data, "slug"), status)
        await self._goal_result(ws, "status", result)

    # --- Fugu / Colibri / Jev (Models-Panel, 2026-09-25) -------------------
    def _fugu_info(self) -> dict:
        return {
            "router": self.fugu_router.stats(), "coordinator": self.fugu.public_state(),
            "decisions": self.decision_engine.public_state(), "colibri": self.colibri.status(),
        }

    async def _ws_fugu_status(self, ws, data) -> None:
        await self._reply(ws, {"type": "fugu_info", **await self._in_executor(self._fugu_info)})

    async def _ws_fugu_train(self, ws, data) -> None:
        await self._in_executor(self.fugu_router.train)
        await self._ws_fugu_status(ws, data)

    async def _ws_fugu_set_mode(self, ws, data) -> None:
        mode = data.get("mode")
        if mode not in ("off", "shadow", "active"):
            await self._reply(ws, {"type": "fugu_mode_saved", "ok": False, "message": "Unbekannter Modus."})
            return
        self.fugu_router.set_mode(mode)
        ok = await self._in_executor(update_settings, {"fugu": {"router_mode": mode}})
        self_optimize.log_event("settings_changed", key="fugu.router_mode", value=mode, ok=ok, source="hud_panel")
        await self._reply(ws, {"type": "fugu_mode_saved", "ok": bool(ok), "mode": mode})
        await self._ws_fugu_status(ws, data)

    async def _ws_colibri_test(self, ws, data) -> None:
        result = await self._in_executor(self.colibri.test)
        await self._reply(ws, {"type": "colibri_test_result", **result})

    async def _ws_feedback(self, ws, data) -> None:
        """👍/👎 unter einer Antwort — die stärkste Lernquelle des Fugu-Routers."""
        turn_id, rating = data.get("turn_id"), data.get("rating")
        valid = isinstance(turn_id, str) and 6 <= len(turn_id) <= 32 and turn_id.isalnum() and rating in ("up", "down")
        if valid:
            await self._in_executor(lambda: self_optimize.log_event("feedback", turn_id=turn_id, rating=rating, source="hud"))
        await self._reply(ws, {"type": "feedback_saved", "turn_id": turn_id, "rating": rating, "ok": valid})

    # --- Hintergrund-Hilfen (2026-09-25) ----------------------------------
    def _wake_cycle(self) -> None:
        cycle = getattr(self, "cycle", None)
        if cycle is not None:
            try:
                cycle.touch()
            except Exception as exc:  # noqa: BLE001 — Regel 4: Aufwecken darf nie eine Antwort verhindern
                logger.debug("Tageszyklus nicht geweckt: %s", exc)

    def quiet_for(self, minutes: float) -> bool:
        """11.6: so lange nichts los (keine Eingabe, kein Turn, kein Spiel, keine Aufgabe)?"""
        return self.is_idle(minutes)

    def background_idle(self, min_idle_minutes: float = 0.0) -> bool:
        """11.6: Modellvergleich und Codebase-Lernen nur beim Arbeiten — der Standby spart Strom."""
        cycle = getattr(self, "cycle", None)
        return (cycle is None or cycle.background_allowed()) and self.is_idle(min_idle_minutes)

    def is_idle(self, min_idle_minutes: float = 0.0) -> bool:
        """Darf Trinity jetzt im Hintergrund arbeiten (Ziel-Prüfung, Fugu-
        Vergleich)? Nicht im Game Modus, nicht während eines Turns, einer
        Lern-Session oder eines Fugu-Jobs — und erst, wenn die letzte echte
        Interaktion `min_idle_minutes` her ist."""
        if self._game_mode_active.is_set() or self.state not in ("idle", "listening"):
            return False
        if _halted(self):
            return False                 # 30.6 Kill Switch: keine Leerlauf-Arbeit (Ziele, Fugu, Schlaf) bis „weiter“
        session = getattr(self.learn_agent, "session", None)
        if session is not None and session.to_public().get("active"):
            return False
        if getattr(self.fugu, "job", None) is not None:
            return False
        manager = getattr(self, "task_manager", None)
        if manager is not None and manager.has_running():
            return False                 # 2026-10-31: jede Hintergrund-Aufgabe hat Vorrang vor Leerlauf-Arbeit
        if min_idle_minutes > 0:
            last = self_optimize.get_last_interaction_time()
            if last is not None and (datetime.now(timezone.utc) - last).total_seconds() < min_idle_minutes * 60:
                return False
        return True

    def _handle_telegram_update(self, update: dict) -> None:
        """Telegram-Weiche: Ziel-Vorschläge (goal:…) an die Goal Engine, alles
        andere wie bisher an den Selbstentwicklungs-Genehmigungsflow (sd:…)."""
        try:
            if self.payments.handle_telegram_update(update):      # 4.6: Zahlung/Budget (nur aus dem eigenen Chat)
                return
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Telegram-Update für das Wallet fehlgeschlagen: %s", exc)
        try:
            if self.goal_agent.handle_telegram_update(update):
                return
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Telegram-Update für die Goal Engine fehlgeschlagen: %s", exc)
        self.self_dev.handle_telegram_update(update)

    async def _send_snapshot(self, ws) -> None:
        for message in list(self._active_notices.values()):
            try:
                await ws.send(json.dumps(message))
            except Exception as exc:  # noqa: BLE001 — Client weg, nichts zu tun
                logger.debug("Snapshot an Client fehlgeschlagen: %s", exc)
                return

    async def _send_onboarding(self, ws) -> None:
        """Beta 2.1: EINMALIGE Begrüßung nach dem Setup — Übersicht der
        Fähigkeiten (grüner/grauer Punkt mit Erklärung) im Chat plus gesprochener
        Satz. Nur das HUD löst das aus (`hud_ready`), nicht der Wizard. Erst nach
        erfolgreichem Senden wird `onboarding.completed` gespeichert — ein
        gescheiterter Versuch (HUD sofort wieder zu) wiederholt sich beim
        nächsten Start."""
        if getattr(self, "_restart_pending", False):
            return   # dieser Prozess endet gleich — sonst wären Begrüßung und Tour weg und als erledigt gespeichert
        with self._onboarding_lock:
            if self._onboarding_done:
                return
            self._onboarding_done = True  # beansprucht: zwei gleichzeitige HUDs begrüßen nicht doppelt
        try:
            loop = asyncio.get_running_loop()
            capabilities = await loop.run_in_executor(None, self._collect_capabilities)
            await ws.send(json.dumps({
                "type": "onboarding",
                "greeting": user_messages.ONBOARDING_GREETING,
                "capabilities": capabilities,
                "closing": user_messages.ONBOARDING_CLOSING,
            }))
        except Exception as exc:  # noqa: BLE001 — Regel 4: beim nächsten Start erneut versuchen
            logger.warning("Begrüßung konnte nicht gesendet werden: %s", exc)
            with self._onboarding_lock:
                self._onboarding_done = False
            return
        self.say_when_idle(user_messages.ONBOARDING_GREETING)
        if not update_settings({"onboarding": {"completed": True}}):
            logger.warning("onboarding.completed konnte nicht gespeichert werden — Begrüßung erscheint beim nächsten Start erneut")
        if cfg_get(self.settings, "tour.enabled", True) and not cfg_get(self.settings, "tour.completed", False):
            self.start_tour()          # Anhang D.8: Kurztour direkt nach dem Setup

    # --- Kurztour (Anhang D.8, D.10 Schritt 4a) ------------------------------
    def start_tour(self) -> bool:
        return self._start_steps(None)

    async def _ws_discover_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, {"type": "discover_info", "tiles": discover.tiles(self.settings)})

    async def _ws_traces_get(self, ws, data) -> None:  # noqa: ARG002
        enabled = bool(cfg_get(self.settings, "ui.answer_traces", True))
        items = list(reversed(self._answer_traces)) if enabled else []
        await self._reply(ws, {"type": "traces_info", "enabled": enabled, "items": items})

    def _observability_snapshot(self) -> dict:
        """Echte Laufzeit-, Modell-, Token- und Budgetdaten für das Observability-Panel (ohne Geheimnisse)."""
        weekly = token_log.weekly_report(days=7)
        spent_today = round(float(self.budget_guard.spent_today()), 4)
        daily_limit = float(cfg_get(self.settings, "budget.daily_limit_usd", 2.0) or 0.0)
        spent_pct = round(float(self.budget_guard.spent_pct()), 1) if daily_limit > 0 else 0.0

        traces = list(reversed(self._answer_traces[-25:]))
        local_count = sum(1 for t in traces if t.get("where") == "lokal")
        cloud_count = sum(1 for t in traces if t.get("where") == "cloud")

        tasks_list = []
        if getattr(self, "task_manager", None) is not None:
            try:
                tasks_list = list(self.task_manager.list_tasks())
            except Exception:  # noqa: BLE001
                tasks_list = []
        active_tasks = sum(1 for t in tasks_list if t.get("status") in ("running", "queued", "paused"))

        ram_info = {}
        try:
            hw = getattr(self, "_hardware_cache", None) or {}
            ram_info = {
                "ram_total_gb": hw.get("ram_total_gb"),
                "ram_free_gb": hw.get("ram_free_gb"),
                "vram_gb": hw.get("vram_gb"),
                "gpu": hw.get("gpu_name"),
            }
        except Exception:  # noqa: BLE001
            ram_info = {}

        return {
            "type": "observability_info",
            "budget": {
                "spent_today_usd": spent_today,
                "daily_limit_usd": daily_limit,
                "spent_pct": spent_pct,
                "claude_allowed": bool(self.budget_guard.claude_allowed()),
            },
            "tokens_7d": weekly,
            "routing": {
                "local_count": local_count,
                "cloud_count": cloud_count,
                "primary_model": cfg_get(self.settings, "local_llm.primary_model", "qwen2.5:7b"),
                "recent": traces[:12],
            },
            "runtime": {
                "active_tasks": active_tasks,
                "total_tasks": len(tasks_list),
                "ws_port": getattr(self, "ws_port", cfg_get(self.settings, "websocket.port", 8765)),
                "dashboard_port": getattr(self, "dashboard_port", cfg_get(self.settings, "dashboard.port", 8090)),
                **ram_info,
            },
        }

    async def _ws_observability_get(self, ws, data) -> None:  # noqa: ARG002
        snap = await self._in_executor(self._observability_snapshot)
        await self._reply(ws, snap)

    async def _ws_provenance_get(self, ws, data) -> None:
        """5c (46.5): die Grundlage einer Antwort, aufgelöst nach den Regeln von JETZT (Kontext, Lebensbereich,
        Datenklasse). Liest nur, ändert nichts."""
        turn_id = data.get("turn_id")
        reply = {"type": "provenance_info", "turn_id": turn_id if isinstance(turn_id, str) else "", "ok": False}
        if not isinstance(turn_id, str) or not re.fullmatch(r"[A-Za-z0-9]{6,32}", turn_id):
            await self._reply(ws, {**reply, "turn_id": "", "message": "Ungültige Antwort-Kennung."})
            return
        if not self.answer_provenance:
            await self._reply(ws, {**reply, "message": "Die Grundlage ist ausgeschaltet (ui.answer_provenance)."})
            return
        entry = self._provenance.get(turn_id)
        if entry is None:
            await self._reply(ws, {**reply, "message": provenance.UNKNOWN_TURN})
            return
        info = await self._in_executor(provenance.describe, entry, self.memory.facts(), self.memory.fact_origins(),
                                       self.context, self.memory.area)
        await self._reply(ws, {**reply, "ok": True, **info,
                               "context_label": workflows.CONTEXT_LABELS.get(self.context, self.context),
                               "answer_context_label": workflows.CONTEXT_LABELS.get(info["answer_context"],
                                                                                    info["answer_context"])})

    def _context_message(self) -> dict:
        """Kontext und Datenraum fürs HUD — beim Work-Kontext nur der Ordnername, nie ein ganzer Pfad."""
        base = workflows.data_dir(self.settings, self.context)
        space = "Vault" if self.context == "personal" else (base.name if base else "nicht eingerichtet")
        dock_info = {"enabled": False, "connected": False, "workspace_name": "", "mode": "local"}
        if getattr(self, "dock_client", None) is not None:
            try:
                ds = self.dock_client.status()
                conn = bool(ds.get("enabled") and ds.get("paired") and not ds.get("halted"))
                ws_name = str(ds.get("organization_name") or ds.get("workspace_name") or "")
                dock_info = {
                    "enabled": bool(ds.get("enabled")),
                    "connected": conn,
                    "workspace_name": ws_name,
                    "mode": "connected" if conn else "local",
                }
            except Exception:  # noqa: BLE001
                pass
        return {"type": "context_info", "context": self.context, "label": workflows.CONTEXT_LABELS[self.context],
                "data_space": space, "processing": workflows.processing(self.settings, self.context),   # 18.4
                # 37: Lebensbereich innerhalb von Personal — nur Kennung und Name, gibt keine Rechte
                "area": self.memory.area,
                "area_label": personal_areas.label_of(self.memory.areas, self.memory.area) or "Allgemein",
                "areas": [dict(a) for a in self.memory.areas],
                "dock": dock_info}

    def _workflows_message(self) -> dict:
        return {"type": "workflows_info", "enabled": self.workflows.enabled, "context": self.context,
                "processing": workflows.processing(self.settings, self.context), "items": self.workflows.snapshot(),
                "preview_required": self.action_preview}

    async def _ws_context_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, self._context_message())

    async def _ws_context_set(self, ws, data) -> None:  # noqa: ARG002
        context = workflows.normalize_context(data.get("context"))
        if context != self.context:
            self.context = context
            self.memory.set_session_context(context)            # ADR 0001.4: Arbeitsgespräch nur im RAM, kein Vault im Prompt
            self_optimize.log_event("context", context=context)  # Regel 3: Kontextwechsel im Protokoll
            if context != "personal" and self.memory.area:      # 37.1: Lebensbereiche gibt es nur in Personal
                self.memory.set_area("")
                self.clear_attachments()
            await self._in_executor(self.goal_agent._changed)  # 39: das Ziele-Panel zeigt nur den aktiven Kontext
        self.broadcast(self._context_message())

    # --- Lebensbereiche (Zieldatei 37, 2026-11-21) ---------------------------
    async def _area_refused(self, ws, text: str) -> None:
        await self._reply(ws, {"type": "area_error", "text": text})

    async def _save_areas(self, areas: list[dict]) -> bool:
        """Bereiche nach settings.json und ins Gedächtnis. Fällt dabei der aktive weg, geht es allgemein weiter."""
        if not await self._in_executor(update_settings, {"contexts": {"personal_areas": areas}}):
            return False
        self.settings.setdefault("contexts", {})["personal_areas"] = areas
        before = self.memory.area
        self.memory.set_areas(areas)
        if before and not self.memory.area:
            self.clear_attachments()
        self_optimize.log_event("areas", count=len(areas),            # nie die Namen: die sagen schon etwas
                                enabled=len(personal_areas.enabled_ids(areas)))
        return True

    async def _ws_area_set(self, ws, data) -> None:
        area = str(data.get("area") or "")
        if area and self.context != "personal":
            return await self._area_refused(ws, "Lebensbereiche gibt es nur im Kontext Personal.")
        if self._presence_busy():   # mitten im Zug gehörte die Antwort sonst halb zum alten, halb zum neuen Bereich
            return await self._area_refused(ws, "Trinity antwortet gerade. Den Bereich danach wechseln.")
        before = self.memory.area
        try:
            self.memory.set_area(area)
        except ValueError as exc:
            return await self._area_refused(ws, str(exc))
        if area != before:
            self.clear_attachments()       # 37.4: eine angehängte Datei gehört zum alten Bereich
            self_optimize.log_event("area", area=area or "allgemein")
        self.broadcast(self._context_message())

    async def _ws_areas_save(self, ws, data) -> None:
        if self._presence_busy():
            return await self._area_refused(ws, "Trinity antwortet gerade. Die Bereiche danach ändern.")
        try:
            areas = personal_areas.save(self.memory.areas, data.get("items"))
        except ValueError as exc:
            return await self._area_refused(ws, str(exc))
        if not await self._save_areas(areas):
            return await self._area_refused(ws, "Nicht gespeichert: settings.json ließ sich nicht schreiben.")
        self.broadcast(self._context_message())

    async def _ws_area_merge(self, ws, data) -> None:
        """`source` in `target` zusammenlegen (37.2): Fakten wandern mit, Sitzungen bleiben liegen und gehören zum
        Rückblick von `target`. Marketplace 3b: immer mit Server-Nonce (Stufe A); der Text nennt vertrauliche oder
        geheime Fakten, die mitwandern (37.5)."""
        fields = confirm_gate.target("area_merge", data)
        source, target = str(fields.get("source") or ""), str(fields.get("target") or "")
        if self._presence_busy():
            return await self._area_refused(ws, "Trinity antwortet gerade. Danach zusammenlegen.")
        try:
            areas = personal_areas.merged(self.memory.areas, source, target)
        except ValueError as exc:
            return await self._area_refused(ws, str(exc))

        def describe():
            a = personal_areas.label_of(self.memory.areas, source) or source
            b = (personal_areas.label_of(self.memory.areas, target) if target else "") or target or "Allgemein"
            sensitive = sum(r.get("area") == source and r.get("data_class") in ("vertraulich", "geheim")
                            for r in self.memory.fact_origins().values())
            note = f"\n\n{sensitive} vertrauliche oder geheime Fakten wandern mit nach „{b}“." if sensitive else ""
            return (f"„{a}“ in „{b}“ zusammenlegen? Die Fakten wandern mit, „{a}“ wird abgeschaltet. Alte Sitzungen "
                    f"bleiben liegen und gehören zum Rückblick von „{b}“.{note}"), {}

        ok, info = await self._critical(ws, "area_merge", data, describe)
        if not ok:
            if info:
                await self._area_refused(ws, info)
            return
        moved = await self._in_executor(self.memory.move_area_facts, source, target, True)
        # shortcut: schlägt das Schreiben von settings.json danach fehl, stehen die Fakten schon im Ziel (umkehrbar
        # über den Memory Explorer); erst bei echten Fällen eine Rücknahme bauen
        if not await self._save_areas(areas):
            return await self._area_refused(ws, "Nicht gespeichert: settings.json ließ sich nicht schreiben.")
        self_optimize.log_event("area_merge", moved=moved["moved"], sensitive=moved["sensitive"])
        self.broadcast(self._context_message())

    async def _ws_workflows_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, self._workflows_message())

    def _note_update_check(self, info: dict) -> None:
        """46.7: Ergebnis der letzten Update-Prüfung (nur im Speicher) für das Panel Systemzustand."""
        latest = info.get("latest") if isinstance(info.get("latest"), dict) else {}
        self._update_last = {"at": datetime.now().isoformat(timespec="seconds"), "available": bool(info.get("available")),
                             "latest": latest.get("version") or latest.get("build"), "error": info.get("error"),
                             "incompatible": bool(info.get("incompatible"))}

    def _emit_dock_event(self, event_type: str, summary: str, payload: dict) -> None:
        dock = getattr(self, "dock", None)
        if dock is None or not dock.enabled or dock.halted:
            return
        loop = getattr(self, "_event_loop", None)
        if loop is not None and not loop.is_closed() and loop.is_running():
            loop.run_in_executor(None, dock.push_event, event_type, summary, payload, True)
        else:
            dock.push_event(event_type, summary, payload, notify_inbox=True)

    def _on_agent_completed(self, info: dict) -> None:
        status = info.get("status") or "completed"
        agent_id = info.get("agent_id") or "agent"
        summary = f"Agent „{agent_id}“ abgeschlossen ({status})"
        self._emit_dock_event("trinity.agent.completed", summary, {"source": "trinity", **info})

    def _on_workflow_completed(self, info: dict) -> None:
        title = info.get("title") or info.get("id") or "Workflow"
        summary = f"Workflow abgeschlossen: {title}"
        self._emit_dock_event(
            "trinity.workflow.completed",
            summary,
            {"source": "trinity", "id": info.get("id"), "context": info.get("context"), "status": info.get("status")},
        )

    def _health_report(self) -> dict:
        """46.7 (PROTOTYP): nur lesende Prüfungen, kein Modell laden, kein Cloud-Aufruf, kein Key in der Antwort."""
        from backend.services import updater

        now = datetime.now()
        guard = self.local.memory_guard
        level, available = guard.status() if guard.enabled else ("off", guard.available_gb())
        items = [
            health_view.ollama(self.local.health(), self.router.primary_model, now),
            *health_view.providers(self.cloud.status(), provider_tests.load(), now),
            health_view.vault(self.memory.vault_path, now),
            health_view.disk(config_module.PROJECT_ROOT, now),
            health_view.ram(level, available, now),
            health_view.tasks(self.task_manager.history(), now),
            health_view.backup(self.backup.enabled, self.backup.list(), getattr(self, "_backup_last_check", None), now),
            health_view.version(updater.installed(), getattr(self, "_update_last", None), now),
            health_view.connections(self.ws_token_active, self.dashboard_local_reason, now),
            health_view.modules(self.extensions.bundled_report(), now),
        ]
        if getattr(self, "dock", None) is not None and self.dock.enabled:
            items.append(health_view.dock(self.dock.status(), now))
        return health_view.report(items, now)

    async def _ws_health_get(self, ws, data) -> None:  # noqa: ARG002
        await self._reply(ws, await self._in_executor(self._health_report))

    def _capture_save(self, data: dict) -> dict:
        """46.2: Notiz/Aufgabe als Zeile im Datenraum des aktiven Kontexts, Merken als Fakt (nur Personal).
        Nichts wird ausgeführt oder an ein Modell gegeben; eine „Aufgabe“ ist nur so markiert."""
        kind = str(data.get("kind") or "")
        reply = {"type": "capture_saved", "kind": kind, "context": self.context,
                 "context_label": workflows.CONTEXT_LABELS[self.context]}
        if not cfg_get(self.settings, "capture.enabled", False):
            return {**reply, "ok": False, "error": "Capture ist aus (capture.enabled), nichts gespeichert."}
        if kind != "memory":
            return {**reply, **capture_notes.append(workflows.data_dir(self.settings, self.context), kind,
                                                    data.get("text"), datetime.now())}
        fact = capture_notes.clean(data.get("text"))
        if self.context != "personal":
            return {**reply, "ok": False, "error": "Merken geht nur im Kontext Personal, nichts gespeichert."}
        if not fact or len(fact) > capture_notes.MAX_FACT_CHARS:
            return {**reply, "ok": False,
                    "error": f"Ein Fakt braucht 1 bis {capture_notes.MAX_FACT_CHARS} Zeichen, nichts gespeichert."}
        if self.memory.vault_path is None or not self.memory.vault_path.is_dir():
            return {**reply, "ok": False, "error": "Vault nicht erreichbar, nichts gespeichert."}
        ok = self.memory.append_fact(fact, source="remember")
        return {**reply, "ok": ok, "target": "Fakten"} if ok else {**reply, "ok": False, "error": "Nicht gespeichert."}

    async def _ws_capture_save(self, ws, data) -> None:
        await self._reply(ws, await self._in_executor(self._capture_save, data))

    async def _ws_ops_get(self, ws, data) -> None:  # noqa: ARG002
        """46.4: Aufgaben und Workflows des aktuellen Kontexts in einer Liste, Zustände nach ops_center.STATES."""
        items = ops_center.build(self.task_manager.history(), self.workflows.snapshot(), self.context)
        await self._reply(ws, {"type": "ops_info", "context": self.context,
                               "context_label": workflows.CONTEXT_LABELS[self.context], "items": items})

    async def _ws_search_query(self, ws, data) -> None:
        """46.3/53.5: eine Suche über die Quellen des aktuellen Kontexts. `seq` kommt unverändert zurück, damit die
        Palette eine überholte Antwort verwirft. Nur lesen, nichts anlegen."""
        seq = data.get("seq") if isinstance(data.get("seq"), int) else 0
        sources = [str(s)[:20] for s in data["sources"][:10]] if isinstance(data.get("sources"), list) else None
        result = await self._in_executor(unified_search.search, self, self._str_field(data, "query"), sources,
                                         self._str_field(data, "date_from", 10))
        await self._reply(ws, {"type": "search_results", "seq": seq, **result})

    async def _ws_workflow_start(self, ws, data) -> None:
        if data.get("kind", "research") != "research":
            await self._reply(ws, {"type": "workflow_error", "text": "Im Pilot gibt es nur den Recherche-Bericht."})
            return
        # 46.6: mit ui.action_preview startet nur ein Plan, dessen Vorschau der Nutzer gesehen hat (gleicher Hash)
        plan = (data.get("plan_hash") if isinstance(data.get("plan_hash"), str) else "") if self.action_preview else None
        try:
            item = self.workflows.start_research(data.get("topic"), self.context, plan)
        except workflows.PlanChanged as exc:
            await self._reply(ws, {"type": "workflow_error", "text": str(exc)})
            await self._ws_workflow_preview(ws, data)
            return
        except ValueError as exc:
            await self._reply(ws, {"type": "workflow_error", "text": str(exc)})
            return
        await self._reply(ws, {"type": "workflow_started", "item": item})

    async def _ws_workflow_preview(self, ws, data) -> None:
        """46.6: was der Start tun würde (Schritte, Dateien, Dienste, Kosten, Umkehrbarkeit), mit Plan-Hash."""
        try:
            preview = self.workflows.preview_research(data.get("topic"), self.context)
        except ValueError as exc:
            await self._reply(ws, {"type": "workflow_error", "text": str(exc)})
            return
        await self._reply(ws, {"type": "workflow_preview_info",
                               "topic": self._str_field(data, "topic"), "preview": preview})

    async def _ws_workflow_decide(self, ws, data) -> None:
        if self.workflows.decide(str(data.get("id") or ""), bool(data.get("accept")), str(data.get("reason") or "")) is None:
            await self._reply(ws, {"type": "workflow_error", "text": "Dieser Workflow wartet nicht auf eine Prüfung."})

    async def _ws_workflow_cancel(self, ws, data) -> None:
        if not self.workflows.cancel(str(data.get("id") or "")):
            await self._reply(ws, {"type": "workflow_error", "text": "Dieser Workflow läuft nicht mehr."})

    # 2026-11-18 (Zieldatei 27.3, 28.1): Verträge ändern darf nur der Nutzer — das HUD spricht als actor "user",
    # die Policy Engine protokolliert jede Änderung (Stufe Verwalten).
    async def _ws_agents_get(self, ws, data, ok: bool = False, message: str = "") -> None:  # noqa: ARG002
        from backend.services import agent_registry

        info = await self._in_executor(agent_registry.public, self.settings)
        await self._reply(ws, {"type": "agents_info", **info, "runs": self.agent_runner.runs(),
                               "run_log": self.agent_runner.run_log(), "ok": ok, "message": message})

    async def _save_agents(self, ws, patch: dict | None, message: str) -> None:
        ok = patch is not None and await self._in_executor(update_settings, patch)
        if ok:
            self.settings.setdefault("agents", {})["custom"] = patch["agents"]["custom"]
            self_optimize.log_event("agents", custom=len(patch["agents"]["custom"]))
        elif patch is not None:
            message = "Konnte die Einstellung nicht speichern — die Agenten sind unverändert."
        await self._ws_agents_get(ws, {}, ok=bool(ok), message=message)

    async def _ws_agent_save(self, ws, data) -> None:
        from backend.services import agent_registry

        if not agent_registry.enabled(self.settings):
            await self._ws_agents_get(ws, data, message="Agentenverwaltung ist ausgeschaltet (agents.enabled).")
            return
        patch, message = await self._in_executor(agent_registry.save, self.settings, data.get("agent"))
        await self._save_agents(ws, patch, message)

    async def _ws_agent_op(self, ws, data) -> None:
        from backend.services import agent_registry as ar

        op, agent_id = str(data.get("op") or ""), str(data.get("id") or "")
        if not ar.enabled(self.settings):
            await self._ws_agents_get(ws, data, message="Agentenverwaltung ist ausgeschaltet (agents.enabled).")
            return
        if op == "test":
            rows = await self._in_executor(ar.test, self.settings, agent_id)
            await self._reply(ws, {"type": "agent_test", "id": agent_id, "rows": rows})
            return
        if op == "run":
            _task_id, message = await self._in_executor(self.agent_runner.start, agent_id,
                                                        str(data.get("input") or ""))
            await self._reply(ws, {"type": "agent_run", "id": agent_id, "ok": bool(_task_id), "message": message,
                                   "runs": self.agent_runner.runs(), "run_log": self.agent_runner.run_log()})
            return
        if op == "export":
            await self._reply(ws, {"type": "agent_export", "id": agent_id,
                                   "json": await self._in_executor(ar.export, self.settings, agent_id) or ""})
            return
        if op == "status":
            result = await self._in_executor(ar.set_status, self.settings, agent_id, str(data.get("status") or ""))
        elif op == "duplicate":
            result = await self._in_executor(ar.duplicate, self.settings, agent_id)
        elif op == "import":
            result = await self._in_executor(ar.import_agent, self.settings, str(data.get("raw") or ""))
        elif op == "restore":
            result = await self._in_executor(ar.restore, self.settings, agent_id, data.get("version"))
        else:
            result = (None, "Unbekannte Aktion.")
        await self._save_agents(ws, *result)

    async def _ws_audit_get(self, ws, data) -> None:  # noqa: ARG002
        from backend.services import policy_engine

        entries = await self._in_executor(policy_engine.read_audit, 300)
        # 30.3: Schlüsselzugriffe in eigener Liste — sie verdrängen die Entscheidungen der Policy Engine nicht
        keys = [e for e in entries if str(e.get("action", "")).startswith("key.")]
        others = [e for e in entries if not str(e.get("action", "")).startswith("key.")]
        await self._reply(ws, {"type": "audit_info", "entries": others[:30], "keys": keys[:10]})

    async def _ws_discover_start(self, ws, data) -> None:
        tile_id = data.get("id") if isinstance(data.get("id"), str) else ""
        await self._reply(ws, {"type": "discover_started", "id": tile_id, "ok": bool(self.start_demo(tile_id))})

    def start_demo(self, tile_id) -> bool:
        """Anhang D.8 „Entdecken“: eine Kachel führt kurz vor — nur auf Klick des Nutzers, dieselbe Leiste wie die Tour."""
        if tile_id == "kurztour":
            return self.start_tour()
        items = discover.demo_steps(str(tile_id or ""), self.settings)
        return bool(items) and self._start_steps(items)

    def _start_steps(self, items: list[dict] | None) -> bool:
        with self._tour_lock:
            if self._tour_running:
                return False
            self._tour_running = True
        self._tour_cancel.clear()
        target, args = (self._run_tour, ()) if items is None else (self._run_steps, (items, False))
        threading.Thread(target=target, args=args, name="task-tour", daemon=True).start()
        return True

    def skip_tour(self) -> None:
        self._tour_cancel.set()
        self._tour_event.set()

    def _run_tour(self) -> None:
        """Feste Schritte aus tour.py — danach gilt die Tour als gesehen (tour.completed)."""
        try:
            behavior = cfg_get(self.settings, "setup.behavior", {}) or {}
            items = tour.steps(behavior.get("address", "du") if isinstance(behavior, dict) else "du",
                               microphone=getattr(self.stt, "input_available", True) is not False)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Kurztour nicht vorbereitet: %s", exc)
            items = []
        self._run_steps(items, True)

    def _run_steps(self, items: list[dict], mark_tour: bool) -> None:
        """Untertitel + Hervorhebung ans HUD, Text gesprochen (nie in ein offenes Mikrofon), bei Mitmach-Schritten
        warten auf den Zug des Nutzers (mit Zeitlimit). Überspringen beendet sofort."""
        skipped = False
        try:
            for index, step in enumerate(items):
                if self._tour_cancel.is_set():
                    break
                self.broadcast({"type": "tour_step", "index": index, "total": len(items), "id": step["id"],
                                "text": step["text"], "highlight": step["highlight"], "waits": bool(step["wait"])})
                self.say_when_idle(step["text"])
                if step["wait"]:
                    self._tour_event.clear()
                    self._tour_wait = step["wait"]
                    self._tour_event.wait(step["seconds"] + step["timeout"])
                    self._tour_wait = None
                else:
                    self._tour_cancel.wait(step["seconds"])
            skipped = self._tour_cancel.is_set()
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine kaputte Tour hält Trinity nie auf
            logger.warning("Kurztour abgebrochen: %s", exc)
            skipped = True
        finally:
            self._tour_wait = None
            with self._tour_lock:
                self._tour_running = False
            self.broadcast({"type": "tour_end", "skipped": skipped})
            if mark_tour:
                self_optimize.log_event("tour", skipped=skipped)
                update_settings({"tour": {"completed": True}})

    async def _send_dashboard_data(self, ws) -> None:
        """Dashboard-Redesign (2026-09-22): Core-Ansicht des HUD (Sternensystem
        + "Relevant Now"-Panel). Baut project_map (echte Dateien, Gehirn/Hand/
        Stimme-Zuordnung aus config/dashboard_groups.json) und relevant_now
        (vier Karten aus echten, bereits vorhandenen Datenquellen) synchron —
        alles reines, schnelles Datei-I/O, kein eigener Thread nötig. Jeder
        Teil einzeln abgesichert (Regel 4): ein kaputter Teil liefert nur eine
        leere Liste/Karte statt den ganzen Aufbau zu verhindern."""
        try:
            project_map = get_project_map()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Projekt-Struktur (Sternensystem) konnte nicht gebaut werden: %s", exc)
            project_map = {"hubs": {}, "files": []}
        try:
            relevant_now = self._build_relevant_now()
        except Exception as exc:  # noqa: BLE001
            logger.warning("'Relevant Now'-Karten konnten nicht gebaut werden: %s", exc)
            relevant_now = []
        try:
            await ws.send(json.dumps({
                "type": "dashboard_data",
                "project_map": project_map,
                "relevant_now": relevant_now,
                # 2026-11-09 (HUD Titanium Copper): Fußzeile der linken Sidebar zeigt das Betriebsmodell
                "operating_mode": str(cfg_get(self.settings, "setup.operating_mode", "") or ""),   # leer = nie gewählt (Befund 14.11.)
            }))
        except Exception as exc:  # noqa: BLE001 — Client weg, nichts zu tun
            logger.debug("Dashboard-Daten an Client fehlgeschlagen: %s", exc)

    def _build_relevant_now(self) -> list[dict]:
        """Vier Karten (Models/Vault/Self-Dev/Memory), jede aus einer bereits
        bestehenden, echten Datenquelle — keine neue Persistenz nötig. Eine
        Quelle ohne Daten (frischer Vault, keine offenen Vorschläge, ...)
        liefert einfach keine Karte für diese Kategorie statt einer
        erfundenen."""
        cards: list[dict] = []

        # Models — letzte ECHTE Interaktion (self.last_source wäre nur der
        # allerletzte Aufruf, get_recent_interactions() liefert zusätzlich
        # den intent für die Beschreibung und einen echten Zeitstempel).
        interactions = self_optimize.get_recent_interactions(1)
        if interactions:
            last = interactions[0]
            source = last.get("source") or self.last_source or "lokal"
            intent = last.get("intent", "chat")
            cards.append({
                "tag": "Models",
                "time": _relative_time_de(last.get("timestamp")),
                "title": source,
                "desc": f"Aktives Modell für den letzten {intent}-Task.",
            })

        # Vault — neueste Recherche-Notiz (WebResearchAgent Feature 4), sonst
        # einfach der Verbindungsstatus.
        vault_path = self.memory.vault_path
        if vault_path is not None and vault_path.exists():
            research_dir = vault_path / "research"
            newest = None
            if research_dir.is_dir():
                try:
                    newest = max(research_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, default=None)
                except OSError:
                    newest = None
            if newest is not None:
                cards.append({
                    "tag": "Vault",
                    "time": _relative_time_de(newest.stat().st_mtime),
                    "title": "Neue Recherche-Notiz",
                    "desc": f"{newest.stem} im Vault gespeichert.",
                })
            else:
                cards.append({
                    "tag": "Vault",
                    "time": "",
                    "title": "Vault verbunden",
                    "desc": str(vault_path),
                })

        # Self-Dev — neuester Vorschlag/Deploy aus der Warteschlange
        # (Zieldatei 10.2.7 Dashboard-Alerts-Feed).
        alerts = self_optimize.get_recent_alerts(1)
        if alerts:
            alert = alerts[0]
            status = alert.get("status", "proposed")
            status_label = {
                "proposed": "Vorschlag wartet",
                "deployed": "Vorschlag umgesetzt",
                "rejected": "Vorschlag abgelehnt",
                "rolled_back": "Vorschlag zurückgerollt",
            }.get(status, "Vorschlag")
            cards.append({
                "tag": "Self-Dev",
                "time": _relative_time_de(alert.get("timestamp")),
                "title": status_label,
                "desc": alert.get("suggestion", ""),
            })

        # Memory — letzter Fakt aus trinity-fakten.md (append_fact()/
        # maybe_extract_fact() hängen jeweils eine "- ..."-Zeile an).
        facts_text = self.memory.facts()
        last_fact = ""
        for line in reversed(facts_text.splitlines()):
            stripped = line.strip()
            if stripped.startswith("- "):
                last_fact = stripped[2:].strip()
                break
        if last_fact:
            facts_path = (vault_path / self.memory.facts_file) if vault_path else None
            mtime = facts_path.stat().st_mtime if facts_path and facts_path.exists() else None
            cards.append({
                "tag": "Memory",
                "time": _relative_time_de(mtime),
                "title": "Fakt gemerkt",
                "desc": last_fact,
            })

        return cards

    async def _send_setup_info(self, ws) -> None:
        """Antwort für den Setup-Wizard: Mikrofone (echte Geräte aus
        sounddevice — nur das Backend kann sie listen) und ob XTTS überhaupt
        installiert ist."""
        loop = asyncio.get_running_loop()
        devices = await loop.run_in_executor(None, list_input_devices)
        voices = await loop.run_in_executor(None, tts_service.list_windows_voices)
        info = {
            "type": "setup_info",
            "audio_devices": devices,
            "xtts_available": importlib.util.find_spec("TTS") is not None,
            # Anhang D.7: Stimmen für den Schritt Sprachausgabe
            "windows_voices": voices,
            "english_voices": [{"id": k, "label": v} for k, v in tts_service.ENGLISH_VOICES.items()],
            "piper_voices": await loop.run_in_executor(None, piper_voices.catalog),
        }
        try:
            await ws.send(json.dumps(info))
        except Exception as exc:  # noqa: BLE001
            logger.debug("setup_info konnte nicht gesendet werden: %s", exc)

    def _handle_text_turn(self, text: str, attachments: list | None = None) -> None:
        with self._text_turns_lock:
            self._text_turns += 1
        self._set_state("thinking")
        try:
            if attachments:
                self.process_turn(text, attachments=attachments)
            else:
                self.process_turn(text)
        finally:
            with self._text_turns_lock:
                self._text_turns -= 1
                still_busy = self._text_turns > 0
            # Tagestest 2026-10-29 (echt, l04): zwei Nachrichten kurz hintereinander — nach der ersten Antwort meldete
            # Trinity „idle“, obwohl die zweite noch lief; deren Antwort kam erst nach dem „idle“
            self._set_state("thinking" if still_busy else "idle" if not self._loop_running else "listening")
            if not still_busy and not self.voice_loop_enabled:
                # 2026-11-01: proaktive Nachrichten (auch die Wochenfrage, Linie S) prüfte nur der Voice Loop zwischen
                # zwei Zyklen — ohne ihn kam die Wochenfrage nie (seit 22.10. nicht mehr gestellt)
                try:
                    self._maybe_speak_proactive_message()
                except Exception as exc:  # noqa: BLE001 — Regel 4: eine Meldung darf keinen Zug kippen
                    logger.debug("Proaktive Prüfung nach dem Text-Zug fehlgeschlagen: %s", exc)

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

    def _build_wished_extension(self, wish: str, wait: bool) -> None:
        """2026-11-12: „Bau dir eine Erweiterung, die …“ — Entwurf aus dem Wunsch, dann dieselbe Pipeline wie bei jedem
        Erweiterungs-Vorschlag (Prüfung, Rauchtest, Genehmigung). Braucht kein Git: Der Kern bleibt unberührt."""
        if not self.self_dev.enabled:
            self._report_to_user(user_messages.SELF_DEV_DISABLED)
            return
        self._self_dev_stage("Entwerfe die Erweiterung", 0.1)
        try:
            suggestion = self_optimize.generate_wished_skill_suggestion(self.router, wish)
            if suggestion is None:
                self._report_to_user(user_messages.EXTENSION_WISH_FAILED)
            elif wait:
                self.self_dev.run_pipeline_now(suggestion["id"])
            else:
                self.self_dev.advance_to_proof(suggestion["id"])
        except TaskCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
            logger.error("Erweiterung aus Nutzerwunsch konnte nicht erzeugt werden: %s", exc)

    def trigger_self_dev_cycle(self, wait: bool = False, wish: str | None = None) -> None:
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
        Nie ein Absturz (Regel 4/5).

        `wait=True` (2026-10-31, Aufgabe im TaskManager): die Pipeline läuft in DIESEM Thread statt in einem
        eigenen — so zeigt die Aufgabe ihren Stand bis zur Genehmigungsanfrage und kann dazwischen pausieren oder
        abgebrochen werden (TaskCancelled geht nach oben durch)."""
        if _halted(self):
            logger.info("trigger_self_dev_cycle: Kill Switch aktiv — kein Zyklus")
            return
        if wish:
            self._build_wished_extension(wish, wait)
            return
        self._self_dev_stage("Analyse der letzten Gespräche", 0.05)
        try:
            self_optimize.run_nightly_analysis(model_router=self.router)
        except Exception as exc:  # noqa: BLE001
            logger.error("Self-Optimize-Analyse konnte nicht erzeugt werden: %s", exc)

        if not self.self_dev.enabled:
            logger.info("trigger_self_dev_cycle: self_dev.enabled ist false — keine strukturierte Pipeline")
            self._report_to_user(user_messages.SELF_DEV_DISABLED)    # die Zusage „ich melde mich“ einlösen
            return
        from backend.services import git_tools

        if not git_tools.ready():
            # Setup-Installation ohne Git (2026-11-11): ehrlich sagen, wo es herkommt, statt mitten im Zyklus zu scheitern
            logger.info("trigger_self_dev_cycle: kein Git bzw. kein Repo — %s", git_tools.info())
            self._report_to_user(git_tools.MISSING_MESSAGE)
            return
        try:
            self._self_dev_stage("Suche einen belegten Verbesserungsvorschlag", 0.1)
            # C1 (2026-09-26): wiederholte, nur als Chat beantwortete Anfragen zuerst — ein neuer
            # Befehl für etwas, das der Nutzer nachweislich oft will, geht einer allgemeinen Idee vor.
            # Seit 2026-11-07 (Zieldatei 7.2 Schritt 3, Nutzer-Freigabe) als Skill-Erweiterung statt als Code im Kern.
            suggestion = self_optimize.generate_new_skill_suggestion(self.router, decisions=self.decision_engine)
            if suggestion is None:
                # Zieldatei 6.1 Punkt 3 (2026-11-07): wiederholte Stilkorrekturen -> Verhaltens-Erweiterung
                suggestion = self_optimize.generate_style_suggestion(self.router)
            if suggestion is None:
                suggestion = self_optimize.generate_structured_suggestion(model_router=self.router,
                                                                          planner=self._self_dev_planner)
            if suggestion is not None:
                idea = str(suggestion.get("description") or suggestion.get("suggestion") or "").strip()[:140]
                from backend.services.task_manager import current_task_id

                if idea and current_task_id() is not None:
                    self.task_manager.add_update(current_task_id(), f"Vorschlag gefunden: {idea}", milestone=True)
                if wait:
                    self.self_dev.run_pipeline_now(suggestion["id"])
                else:
                    self.self_dev.advance_to_proof(suggestion["id"])
            else:
                logger.info("trigger_self_dev_cycle: kein Vorschlag erzeugt (kein belegtes Problem oder keine brauchbare Idee)")
                # 2026-10-23: vorher endete das still — der Nutzer wartete auf eine Meldung, die nie kam
                self._report_to_user(user_messages.SELF_DEV_NOTHING_FOUND)
        except TaskCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
            logger.error("Selbstentwicklungs-Vorschlag konnte nicht erzeugt werden: %s", exc)

    def _report_to_user(self, text: str) -> None:
        """Ein Satz per Telegram und im HUD — für Ergebnisse, die im Hintergrund entstehen (Regel 4: nie ein Absturz)."""
        try:
            self.telegram.send_message_sync(text)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Meldung per Telegram nicht zugestellt: %s", exc)
        self.notify(text, level="info")

    def trigger_challenge_cycle(self) -> None:
        """Trainingslager (Nutzer-Auftrag 2026-10-23: „trainieren, testen und herausfordern, sodass es weiter lernt“):
        ein Lauf im Sandkasten (ChallengeService, eigener Prozess), Bericht per Telegram und HUD; bei Schwächen im
        offenen Satz danach die Selbstentwicklung — deren Belege enthalten die Fehlschläge (logs/challenges.json),
        der Vorschlag kommt wie immer zur Genehmigung per Telegram."""
        from backend.services.task_manager import current_task_id

        if not self.challenge.enabled:
            self._report_to_user(user_messages.CHALLENGE_DISABLED)
            return
        if _halted(self):
            logger.info("trigger_challenge_cycle: Kill Switch aktiv — kein Lauf")
            return
        in_task = current_task_id() is not None
        if in_task:
            self.task_manager.set_progress(None, current_step="Lauf im Sandkasten", indeterminate=True)
        summary = self.challenge.run()
        if summary is None:
            self._report_to_user(user_messages.CHALLENGE_NOT_RUN)
            return
        report = describe_challenge_run(summary)
        if in_task:
            self.task_manager.add_update(None, report[:280], milestone=False)
        self._report_to_user(report)
        if summary.get("failed") and self.self_dev.enabled:
            # in einer Aufgabe läuft die Pipeline hier weiter (ihr Stand erscheint unter dem Trainingslager)
            self.trigger_self_dev_cycle(wait=True) if in_task else self.trigger_self_dev_cycle()

    def recheck_challenge_effects(self) -> int:
        """Wirkungsprüfung nach dem Deploy (2026-10-23): ein übernommener Vorschlag, dessen Anlass eine
        Herausforderung war, wird an genau ihr gemessen — einmal, nach dem Neustart. Ergebnis im Vorschlag
        (`challenge_recheck`) und per Telegram. Gibt zurück, wie viele geprüft wurden."""
        checked = 0
        for entry in self_optimize.list_suggestions_by_status("deployed"):
            if entry.get("challenge_recheck"):
                continue
            challenge_ids = evidence_challenges(entry.get("evidence"))
            if not challenge_ids or not self.challenge.enabled:
                continue
            summary = self.challenge.run(only=challenge_ids)
            if summary is None:
                continue                       # nächster Versuch im nächsten Takt
            still_failing = [cid for cid in challenge_ids if cid in (summary.get("failed") or [])]
            passed = not still_failing
            self_optimize.update_suggestion(entry["id"], challenge_recheck={
                "at": datetime.now(timezone.utc).isoformat(), "challenges": challenge_ids, "passed": passed,
                "still_failing": still_failing, "run": summary.get("run")})
            idea = str(entry.get("description") or "")[:120]
            which = "die Herausforderung, die der Anlass war, ist" if len(challenge_ids) == 1 else \
                f"die {len(challenge_ids)} Herausforderungen, die der Anlass waren, sind"
            self._report_to_user(
                f"Wirkung geprüft: „{idea}“ — {which} "
                + ("jetzt bestanden ✅" if passed else f"noch nicht bestanden ❌ ({', '.join(still_failing)})"))
            checked += 1
        return checked

    def _self_dev_planner(self, system_prompt: str, prompt: str) -> dict | None:
        """Linie S „Vorschlagsqualität“ (2026-10-23): den Vorschlag zu einem belegten Problem schreibt Groq
        (gpt-oss-120b) — live erkannte es die richtige Änderung am gezeigten Code deutlich öfter als qwen2.5:7b. Die
        Belege enthalten Sätze des Nutzers, für die Datenschleuse also ein Gespräch: nur zu Groq (Nutzer-Entscheidung
        2026-10-22), nie zu OpenRouter. Nur mit eingeschalteter Rolle `specialists.roles.fast`; `self_dev.planner:
        "local"` schaltet es ab (Regel 9). Jeder Fehler -> None -> das lokale Modell plant (Regel 4)."""
        try:
            settings = load_settings()
            if str(cfg_get(settings, "self_dev.planner", "auto") or "auto").lower() == "local":
                return None
            provider, model = SpecialistRouter(settings, cloud=self.cloud).target("fast")
            if provider is None:
                return None
            reply = self.cloud.call_sync(provider, model, [{"role": "user", "content": prompt}],
                                         system_prompt=system_prompt, max_tokens=3000, timeout=60, task_type="chat")
        except Exception as exc:  # noqa: BLE001 — Regel 4: lokal plant
            logger.info("Selbstentwicklungs-Planer über Groq fehlgeschlagen (%s) — lokal", exc)
            return None
        text = str((reply or {}).get("text") or "").strip()
        return {"text": text, "source": f"{provider}:{model}"} if text else None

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


async def _run_dashboard_uvicorn(server, port: int, name: str = "Dashboard-Server") -> None:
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
            "%s (uvicorn) konnte Port %s nicht binden (sys.exit=%s) — "
            "Port vermutlich belegt. Restlicher Trinity-Prozess läuft unverändert weiter.",
            name, port, exc.code,
        )
    except Exception as exc:  # noqa: BLE001 — Regel 4/10
        logger.warning("%s (uvicorn) unerwartet beendet: %s", name, exc)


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

        from backend.dashboard import auth as dashboard_auth
        from backend.dashboard import mdns
        from backend.dashboard.server import create_app

        port = cfg_get(settings, "dashboard.port", 8080)
        # Beta (Sicherheit): settings.example.json setzt "127.0.0.1" — ein
        # frischer Tester-PC ist damit im WLAN nicht ungefragt erreichbar. Der
        # Code-Default bleibt "0.0.0.0" (bestehende Installationen mit Handy-
        # Zugriff/Tailscale ändern ihr Verhalten nicht ohne eigenes Zutun).
        host = cfg_get(settings, "dashboard.host", "0.0.0.0")
        local_only = host in ("127.0.0.1", "localhost", "::1")
        # Marketplace Schritt 3a (ADR 0006 Punkt 1): ohne Anmeldung nie im WLAN, sonst steuert jeder dort Trinity
        if not local_only and not dashboard_auth.is_enabled(settings):
            logger.warning("Dashboard ohne Anmeldung: nur auf diesem PC erreichbar (dashboard.host=%s ignoriert)", host)
            core.dashboard_local_reason = "Die Anmeldung ist aus, darum ist das Dashboard nur auf diesem PC erreichbar."
            host, local_only = "127.0.0.1", True
        app = create_app(core, port)
        config = uvicorn.Config(app, host=host, port=port, log_level="warning")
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

        core.dashboard_running = True
        core.dashboard_port = port
        if local_only:
            logger.info("Dashboard-Server läuft auf http://localhost:%s (nur dieser PC, dashboard.host=%s)", port, host)
        else:
            logger.info("Dashboard-Server läuft auf http://localhost:%s (und im LAN)", port)

        zc = None
        # mDNS wirbt mit der LAN-IP — bei reinem localhost-Betrieb sinnlos und
        # würde einen Dienst ankündigen, der von dort gar nicht erreichbar ist.
        if cfg_get(settings, "dashboard.mdns_enabled", True) and not local_only:
            loop = asyncio.get_running_loop()
            zc = await loop.run_in_executor(None, mdns.register, port)
        return zc
    except Exception as exc:  # noqa: BLE001 — Regel 4/10: Voice Loop/WS-Server laufen auch ohne Dashboard weiter
        logger.error("Dashboard-Server konnte nicht gestartet werden: %s", exc)
        return None


async def _dock_loop(core: TrinityCore) -> None:
    """Periodischer Heartbeat für Trinity Dock Protocol v1.0 (nur aktiv wenn konfiguriert)."""
    loop = asyncio.get_running_loop()
    try:
        await loop.run_in_executor(None, core.dock.startup)
    except Exception as exc:  # noqa: BLE001 — Regel 4
        logger.debug("Dock-Start fehlgeschlagen: %s", exc)
    while True:
        await asyncio.sleep(core.dock.heartbeat_interval)
        if not core.dock.enabled or core.dock.halted:
            continue
        try:
            degraded = core.local.enabled and not await loop.run_in_executor(None, core.local.is_reachable)
            status = "degraded" if degraded else "connected"
            await loop.run_in_executor(None, core.dock.send_heartbeat, status)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Dock-Heartbeat fehlgeschlagen: %s", exc)


async def _start_trinity_connect(core: TrinityCore) -> bool:
    """Aufgabe 3 (2026-09-23): Trinity Connect auf Port 8766 (trinity_connect.
    port) als weiterer asyncio-Task — gleiche Muster wie _start_dashboard_
    server(): Master-Token beim ersten Start erzeugen, uvicorn.serve() über
    _run_dashboard_uvicorn() (fängt das sys.exit() bei belegtem Port ab, Regel
    4/10), bis zu ~3s auf den erfolgreichen Bind warten. Regel 9:
    trinity_connect.enabled schaltet das Feature komplett ab."""
    connect = core.connect
    if not connect.enabled:
        logger.info("trinity_connect.enabled=false — kein Trinity-Connect-Server")
        return False
    try:
        import uvicorn

        connect.bind_loop(asyncio.get_running_loop())
        await asyncio.get_running_loop().run_in_executor(None, connect.ensure_master_token)
        config = uvicorn.Config(connect.create_app(), host=connect.host, port=connect.port, log_level="warning")
        server = uvicorn.Server(config)
        asyncio.create_task(_run_dashboard_uvicorn(server, connect.port, name="Trinity Connect"))
        for _ in range(30):
            if server.started:
                break
            await asyncio.sleep(0.1)
        if not server.started:
            logger.warning("Trinity Connect: Start nach 3s nicht bestätigt (Port %s evtl. belegt)", connect.port)
            return False
        connect.running = True
        logger.info("Trinity Connect läuft auf http://%s:%s/connect", connect.host, connect.port)
        return True
    except Exception as exc:  # noqa: BLE001 — Regel 4/10: der Rest von Trinity läuft ohne Connect weiter
        logger.error("Trinity Connect konnte nicht gestartet werden: %s", exc)
        return False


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


def _start_presence_scheduler(core: TrinityCore):
    """2026-10-31 (Nutzer-Auftrag): alle `presence.milestone_check_seconds` (5 s) prüft die Presence-Schicht, ob
    eine Hintergrund-Aufgabe einen Meilenstein erreicht hat, und erzählt davon (HUD + Stimme, nie mitten in einem
    Zug). Der Job läuft im Thread-Pool des Event-Loops (AsyncIOScheduler mit einer normalen Funktion) — ein
    Groq-Aufruf darin blockiert weder WebSocket noch Voice Loop. Höchstens eine Ausführung gleichzeitig."""
    if not core.presence.enabled:
        return None
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.interval import IntervalTrigger

    seconds = max(1.0, float(core.presence.config["milestone_check_seconds"]))
    scheduler = AsyncIOScheduler()
    scheduler.add_job(core.presence.check_and_announce_milestones, IntervalTrigger(seconds=seconds),
                      id="presence_milestones", max_instances=1, coalesce=True)
    scheduler.start()
    logger.info("Presence-Schicht: Meilensteine alle %.0f s", seconds)
    return scheduler


def _start_agent_scheduler(core: TrinityCore):
    """Schritt 20: jede Minute prüft der AgentRunner die Zeitpläne der eigenen Agenten (agent_runner.tick). Ein
    Takt statt einem Job je Agent: ein geänderter Zeitplan gilt sofort, ohne Neuplanung."""
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.interval import IntervalTrigger

    scheduler = AsyncIOScheduler()
    scheduler.add_job(core.agent_runner.tick, IntervalTrigger(minutes=1), id="agent_schedule", max_instances=1,
                      coalesce=True)
    scheduler.start()
    return scheduler


def _start_update_check_scheduler(core: TrinityCore):
    """Schritt 22 (27.6): zwei Minuten nach dem Start und dann einmal am Tag nach einer neuen Version suchen und sie
    melden (TrinityCore.auto_update_check). update.auto_check aus: der Job läuft weiter und tut nichts, das Panel
    schaltet ohne Neustart um."""
    from datetime import timedelta

    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.interval import IntervalTrigger

    scheduler = AsyncIOScheduler()
    scheduler.add_job(core.auto_update_check, IntervalTrigger(hours=24), id="update_check", max_instances=1,
                      coalesce=True, next_run_time=datetime.now() + timedelta(minutes=2))
    scheduler.start()
    return scheduler


def _start_log_retention_scheduler(core: TrinityCore):
    """2026-11-17 (1.0, Schritt 5): `logs.retention_days` > 0 kürzt logs/interactions.json beim Start und danach
    täglich um 03:00 auf diese Frist (self_optimize.prune_interactions). Standard 0 = unbegrenzt. Unter 14 Tagen
    sehen die Selbstoptimierung und der Intent-Rauchtest weniger Belege (beide schauen 14 Tage zurück)."""
    try:
        days = float(cfg_get(core.settings, "logs.retention_days", 0) or 0)
    except (TypeError, ValueError):
        days = 0.0
    if days <= 0:
        return None
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.cron import CronTrigger

    scheduler = AsyncIOScheduler()
    scheduler.add_job(self_optimize.prune_interactions, CronTrigger(hour=3, minute=0), args=[days],
                      id="log_retention", max_instances=1, coalesce=True, next_run_time=datetime.now())
    scheduler.start()
    logger.info("Aufbewahrungsfrist für logs/interactions.json: %s Tage", days)
    return scheduler


async def _task_update_loop(core: TrinityCore) -> None:
    """`task_update` fürs HUD (Aufgaben-Leiste): alle `presence.update_interval_seconds` (2 s),
    solange etwas läuft oder gerade fertig wurde — danach einmal die leere Liste, dann Ruhe. Start, Ende und
    Pause kommen zusätzlich sofort (TrinityCore._on_task_event)."""
    interval = max(0.5, float(core.presence.config["update_interval_seconds"]))
    shown = False
    while True:
        try:
            tasks = core.task_manager.snapshot()
            if tasks or shown:
                core.broadcast({"type": "task_update", "tasks": tasks})
            shown = bool(tasks)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("task_update übersprungen: %s", exc)
        await asyncio.sleep(interval)


async def _compress_idle_loop(core: TrinityCore) -> None:
    """Startet die vorgemerkte Kompression von HEUTE.md in einer Ruhepause (siehe TrinityCore._compress_later)."""
    while True:
        try:
            core.maybe_compress_when_idle()
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Kompression in der Ruhepause übersprungen: %s", exc)
        await asyncio.sleep(3)


async def _service_status_loop(core: TrinityCore) -> None:
    """Periodischer Status-Broadcast für das HUD (Backend/Ollama/Whisper-
    Status, connection-state.js und panel-models.js).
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


async def _system_load_loop(core: TrinityCore, interval: float = 5.0) -> None:
    """Auslastung (CPU/RAM/GPU) für die Übersicht im HUD (Vorschlag b, OE-17). Nur lokal gelesen, nur an den lokalen
    WebSocket, nie geloggt. Abschaltbar mit ui.system_load (Regel 9). Kein Absturz bei Fehlern (Regel 4)."""
    from backend.services import hardware

    loop = asyncio.get_running_loop()
    while True:
        try:
            if cfg_get(core.settings, "ui.system_load", True):
                values = await loop.run_in_executor(None, hardware.load)
                core.broadcast({"type": "system_load", **values})
        except Exception as exc:  # noqa: BLE001
            logger.debug("Auslastung übersprungen: %s", exc)
        await asyncio.sleep(interval)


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


async def _ollama_monitor_loop(core: TrinityCore, interval_seconds: float = 60.0) -> None:
    """Beta 1.4: prüft beim Start SOFORT und danach alle `interval_seconds`
    (Standard 60s), ob Ollama läuft und das Hauptmodell gepullt ist. Startet
    Ollama später, verschwindet die Warnung von selbst (kein Neustart nötig).
    Der blockierende HTTP-Request läuft im Executor, damit der Event-Loop
    (Voice Loop/WebSocket) nie stockt. Regel 4: ein fehlgeschlagener Zyklus
    überspringt nur diesen Durchlauf.

    Anhang D.9.3 (2026-11-09): Nach dem ersten Ausfall wird nach spätestens 15 s erneut geprüft; ist Ollama dann
    immer noch stumm, startet `core.ollama_repair` den Server neu (mit kurzer Meldung) und prüft gleich danach."""
    loop = asyncio.get_running_loop()
    down_in_a_row = 0
    while True:
        delay = interval_seconds
        try:
            health = await loop.run_in_executor(None, core.local.health)
            core.apply_ollama_health(health)
            down = bool(health.get("enabled")) and not health.get("reachable")
            down_in_a_row = down_in_a_row + 1 if down else 0
            repair = getattr(core, "ollama_repair", None)
            if down_in_a_row >= 2 and repair is not None and repair.due():
                core.notice("ollama_restart", user_messages.OLLAMA_RESTARTING, level="info", sticky=True, min_interval=0)
                if await loop.run_in_executor(None, repair.restart, core.local.is_reachable):
                    core.apply_ollama_health(await loop.run_in_executor(None, core.local.health))
                    down_in_a_row = 0
                core.clear_notice("ollama_restart")
            elif down:
                delay = min(interval_seconds, 15.0)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Ollama-Check übersprungen: %s", exc)
        await asyncio.sleep(delay)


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


async def _day_cycle_loop(core: TrinityCore) -> None:
    """Zieldatei 11.6: jede Minute prüfen, ob Trinity in den Standby oder schlafen geht; Herzschlag im Standby."""
    loop = asyncio.get_running_loop()
    await asyncio.sleep(60)
    while True:
        try:
            await loop.run_in_executor(None, core.cycle.tick)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Tageszyklus übersprungen: %s", exc)
        await asyncio.sleep(60)


async def _wallet_expiry_loop(core: TrinityCore) -> None:
    """Zieldatei 4.6: eine Zahlungs-Rückfrage ohne Antwort verfällt — Schweigen ist nie Zustimmung (Regel ④)."""
    loop = asyncio.get_running_loop()
    while True:
        if cfg_get(core.settings, "wallet.enabled", False):
            try:
                await loop.run_in_executor(None, core.payments.expire_stale)
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.debug("Ablauf der Zahlungs-Rückfragen übersprungen: %s", exc)
        await asyncio.sleep(60)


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
        try:
            # Linie S, S1.8: "Hat es getan, was du wolltest?" — beim Start und dann alle 10 Minuten geprüft.
            await loop.run_in_executor(None, core.self_dev.ask_effect_questions)
        except Exception as exc:  # noqa: BLE001 — Regel 4/5: eine Rückfrage darf nie etwas anderes stören
            logger.debug("Wirkungs-Rückfrage übersprungen: %s", exc)
        try:
            # 2026-10-23: übernommener Vorschlag aus dem Trainingslager -> dieselbe Herausforderung noch einmal
            await loop.run_in_executor(None, core.recheck_challenge_effects)
        except Exception as exc:  # noqa: BLE001 — Regel 4/5
            logger.debug("Wirkungsprüfung im Trainingslager übersprungen: %s", exc)
        await asyncio.sleep(600)  # alle 10 Minuten reicht — Timeout ist ohnehin in Stunden bemessen


async def _rag_startup(core: TrinityCore) -> None:
    """Phase 11 Feature 1: initiale Codebase-Indexierung im Hintergrund
    (Auftrag: "Beim Start: codebase_rag.index_codebase() im Hintergrund
    (asyncio Task)") — läuft im Executor, damit der potenziell lange CPU-
    Embedding-Lauf den WebSocket-Server/Voice-Loop nicht blockiert. Danach
    dauerhafter Datei-Watcher (watch_and_reindex(), nur bei Erfolg — ein
    Watcher auf einem nie erfolgreich indexierten Stand wäre nutzlos).
    Broadcastet `rag_status` (Auftrag), rein additiv, Regel 4: ein
    Fehlschlag deaktiviert nur RAG, nie den Rest von Trinity."""
    loop = asyncio.get_running_loop()

    def index() -> dict:
        # 2026-10-31: als Aufgabe sichtbar (Aufgaben-Leiste), ohne Ansage
        with core.task_manager.track("indexing", "Eigenen Aufbau einlesen"):
            return core.codebase_rag.index_codebase()

    try:
        stats = await loop.run_in_executor(None, index)
    except Exception as exc:  # noqa: BLE001
        logger.warning("RAG-Indexierung übersprungen: %s", exc)
        stats = {"indexed": False, "chunks": 0, "files": 0}
    core.rag_status = stats
    core.broadcast({"type": "rag_status", **stats})
    if not stats.get("indexed"):
        return
    try:
        await loop.run_in_executor(None, core.codebase_rag.watch_and_reindex)
    except Exception as exc:  # noqa: BLE001
        logger.debug("RAG-Datei-Überwachung übersprungen: %s", exc)


async def _rag_learning_loop(core: TrinityCore) -> None:
    """Phase 11 Feature 2: alle `rag.learn_interval_hours` (Standard 24) ein
    Lernzyklus, sofort beim Start falls der letzte länger her ist (Auftrag:
    "Sofort beim Start falls letzter Lernzyklus > 24h her", siehe
    CodebaseLearner.due()/last_learn.json). Prüft stündlich statt nur einmal
    pro Tag zu schlafen — überlebt so auch einen zwischenzeitlichen Neustart,
    ohne einen fälligen Zyklus zu verpassen. Broadcastet `learning_status`
    (Auftrag), rein additiv, Regel 4."""
    if not core.codebase_learner.enabled:
        return
    loop = asyncio.get_running_loop()
    while True:
        try:
            if (core.codebase_learner.due() and core.cycle.background_allowed()   # 11.6: nicht im Standby
                    and not _halted(core)):                            # 30.6: nicht angehalten
                result = await loop.run_in_executor(None, core.codebase_learner.run_learning_cycle)
                core.learning_status = result
                core.broadcast({"type": "learning_status", **result})
        except Exception as exc:  # noqa: BLE001
            logger.debug("Lernzyklus übersprungen: %s", exc)
        await asyncio.sleep(3600)


async def _goal_engine_loop(core: TrinityCore, interval_seconds: float = 300.0, first_delay: float = 90.0) -> None:
    """Goal Engine (2026-09-25): alle 5 Minuten fällige Ziele prüfen — höchstens
    eins pro Durchlauf und nur, wenn Trinity gerade nichts tut (is_idle). Der
    Schalter goal_engine.enabled wird jede Runde neu gelesen (live umschaltbar).
    Regel 4: ein Fehler überspringt nur diesen Durchlauf."""
    loop = asyncio.get_running_loop()
    await asyncio.sleep(first_delay)
    while True:
        try:
            if core.goal_agent.enabled:
                await loop.run_in_executor(None, core.goal_agent.run_due_reviews, lambda: core.is_idle(2))
        except Exception as exc:  # noqa: BLE001
            logger.debug("Ziel-Prüfung übersprungen: %s", exc)
        await asyncio.sleep(interval_seconds)


async def _fugu_loop(core: TrinityCore, interval_seconds: float = 300.0, first_delay: float = 20.0) -> None:
    """Fugu (2026-09-25): Router neu trainieren, wenn fällig (Standard stündlich,
    Millisekunden-Aufwand), optionaler Hintergrund-Vergleich im Leerlauf
    (fugu.background_eval, Standard aus) und ein selbst gestarteter Colibri-
    Server wird nach Leerlauf beendet (RAM frei)."""
    loop = asyncio.get_running_loop()
    await asyncio.sleep(first_delay)
    while True:
        try:
            if core.fugu_router.enabled and core.fugu_router.due():
                await loop.run_in_executor(None, core.fugu_router.train)
            await loop.run_in_executor(None, core.fugu.maybe_background_eval, core.background_idle)
            await loop.run_in_executor(None, core.colibri.maybe_stop_idle)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Fugu-Hintergrundlauf übersprungen: %s", exc)
        await asyncio.sleep(interval_seconds)


async def _ws_handler(core: TrinityCore, websocket) -> None:
    await core.register(websocket)
    try:
        async for message in websocket:
            await core.handle_ws_message(websocket, message)
    finally:
        await core.unregister(websocket)


def apply_text_only(settings: dict) -> dict:
    """Nutzer-Entscheidung 2026-11-01 („Claude nutzt Trinity täglich, nur Text, Mikrofon aus“): mit der Umgebungsvariable
    TRINITY_TEXT_ONLY=1 startet das echte Backend ohne Voice Loop und Wake-Word — nur im Speicher, settings.json bleibt
    unverändert (sonst müsste eine Kopie mit Schlüsseln entstehen)."""
    if os.environ.get("TRINITY_TEXT_ONLY") == "1":
        settings.setdefault("voice_loop", {})["enabled"] = False
        settings.setdefault("wake_word", {})["enabled"] = False
        logger.info("TRINITY_TEXT_ONLY=1 — nur Text: Voice Loop und Wake-Word aus (Mikrofon bleibt zu)")
    return settings


async def main_async() -> None:
    setup_logging()
    # Portable (2026-11-07): verschlüsselter Schlüsselspeicher — Passphrase vom Supervisor über stdin, sonst Konsole
    if os.environ.pop("TRINITY_PASSPHRASE_STDIN", None) == "1":
        keystore.unlock_from_stdin()
    else:
        keystore.ask_passphrase()
    # Zieldatei 4.4 (2026-11-07): Klartext-Schlüssel aus settings.json in die Windows-Anmeldeinformationsverwaltung
    migrated = migrate_secrets()
    settings = apply_text_only(load_settings())
    from backend.services import agent_registry

    agent_registry.set_settings_source(load_settings)  # Verträge folgen den Schaltern ohne Neustart (28.1)
    core = TrinityCore(settings)
    core.announce_startup_problems()
    # Anhang D.5 (2026-11-09): Verhalten aus dem Einrichtungsassistenten wird zur aktiven Verhaltens-Erweiterung
    try:
        applied = setup_profile.apply(core.settings, core.extensions, core.memory)
        if applied:
            logger.info("Verhalten aus der Einrichtung übernommen: %s", applied)
    except Exception as exc:  # noqa: BLE001 — Regel 4: das Verhalten darf den Start nie verhindern
        logger.warning("Verhalten aus der Einrichtung nicht übernommen: %s", exc)
    try:
        core.extensions.startup_theme()                 # Marketplace 5a: Themes als mitgelieferte Module
    except Exception as exc:  # noqa: BLE001 — Regel 10: ein defektes Theme-Modul verhindert den Start nie
        logger.warning("Theme nicht abgeglichen: %s", exc)
    if migrated:
        where = ("verschlüsselt in config/keys.enc" if isinstance(keystore._backend, keystore.PassphraseStore)
                 else "geschützt in der Windows-Anmeldeinformationsverwaltung (Einträge „Trinity/…“)")
        core.notify(f"{migrated} Schlüssel aus config/settings.json liegen jetzt {where}; in der Datei steht nur noch "
                    "ein Verweis.", level="info")

    import atexit
    import websockets
    from backend.services import runtime_ports

    host = cfg_get(settings, "websocket.host", "localhost")
    port = cfg_get(settings, "websocket.port", 8765)
    if not os.environ.get("TRINITY_SETTINGS_PATH"):
        ports_file = PROJECT_ROOT / "config" / "runtime_ports.json"
        resolved = runtime_ports.resolve_runtime_ports(settings, PROJECT_ROOT, ports_file)
        port = resolved["ws_port"]
        core.ws_port = resolved["ws_port"]
        core.dashboard_port = resolved["dashboard_port"]
        settings.setdefault("websocket", {})["port"] = resolved["ws_port"]
        settings.setdefault("dashboard", {})["port"] = resolved["dashboard_port"]
        settings.setdefault("trinity_connect", {})["port"] = resolved["connect_port"]
        atexit.register(runtime_ports.cleanup_runtime_ports, ports_file)
    else:
        core.ws_port = port

    loop = asyncio.get_running_loop()
    # Kosten je Aufgabe (27.4): run_in_executor(None, …) gibt die laufende Aufgabe an den Worker weiter
    loop.set_default_executor(UsageExecutor())
    core.bind_event_loop(loop)
    core.learn_agent.bind_loop(loop)  # Lern-Sessions laufen auf diesem Event-Loop
    core.task_manager.bind_loop(loop)  # 2026-10-31: Hintergrund-Aufgaben (Coroutinen) ebenso

    async def handler(websocket):
        await _ws_handler(core, websocket)

    ws_token = write_ws_token() if cfg_get(settings, "websocket.require_token", True) else None
    core.ws_token_active = ws_token is not None
    core.confirm_gate = ConfirmGate(write_confirm_key() if ws_token else None, enabled=ws_token is not None)
    SecurityLogWatcher(core.notice).attach()   # E.7: abgewiesene Zugriffe als Meldung „Sicherheit“
    server = await websockets.serve(
        handler, host, port, origins=WS_ALLOWED_ORIGINS, process_request=make_ws_token_check(ws_token),
        # 2026-10-27: angehängte Dateien kommen als Base64 im Chat — die Standardgrenze (1 MiB) trennte sonst schon
        # bei einer kleinen PDF die Verbindung
        max_size=file_attachments.ws_max_size(settings),
    )
    logger.info("WebSocket-Server läuft auf ws://%s:%s", host, port)

    core.start_conversation_loop_thread()
    if not core.voice_loop_enabled and not core.mic_muted:   # E.1: stummes Mikrofon bleibt nach dem Neustart zu
        core.wake_word.start(conversation_loop_active=False)

    asyncio.create_task(_service_status_loop(core))
    asyncio.create_task(_system_load_loop(core))
    asyncio.create_task(_compress_idle_loop(core))
    if cfg_get(settings, "ollama_monitor.enabled", True):
        interval = cfg_get(settings, "ollama_monitor.interval_seconds", 60)
        asyncio.create_task(_ollama_monitor_loop(core, interval_seconds=float(interval)))
    asyncio.create_task(_graph_state_loop(core))
    asyncio.create_task(_game_mode_loop(core))
    asyncio.create_task(_self_dev_expiry_loop(core))
    asyncio.create_task(_wallet_expiry_loop(core))
    asyncio.create_task(_day_cycle_loop(core))
    asyncio.create_task(_rag_startup(core))
    asyncio.create_task(_rag_learning_loop(core))
    asyncio.create_task(_goal_engine_loop(core))
    asyncio.create_task(_fugu_loop(core))
    if core.presence.enabled:
        asyncio.create_task(_task_update_loop(core))

    # Telegram-Polling startet immer beim Backend-Start, unabhängig von
    # self_dev.enabled (Nutzer-Anweisung 2026-09-07): start_polling() ist
    # selbst ein No-Op ohne konfigurierten bot_token (siehe telegram_
    # service.py), also kein Risiko wenn Telegram noch nicht eingerichtet
    # ist. Aktuell einziger Konsument ist der Block-5-Genehmigungsflow
    # (handle_telegram_update ignoriert alles außer 'sd:approve/reject:*'-
    # Callbacks still) — mit self_dev.enabled=false laufen echte
    # Nachrichten also einfach leer durch, ohne Seiteneffekt.
    core.telegram.start_polling(core._handle_telegram_update)

    # Kein Nightly-Selbstentwicklungs-Job mehr (Nutzer-Anweisung 2026-09-08):
    # Selbstentwicklung/Self-Optimize läuft weiterhin ausschließlich auf
    # Befehl, siehe TrinityCore.trigger_self_dev_cycle(). Der EINZIGE
    # wiederkehrende Scheduler-Job ist jetzt der rein lesende
    # Wochen-Kosten-Report (Zieldatei 9.4) — siehe _start_cost_report_
    # scheduler()-Docstring für die Abgrenzung.
    _start_cost_report_scheduler(core)
    _start_presence_scheduler(core)
    _start_log_retention_scheduler(core)
    _start_agent_scheduler(core)
    _start_update_check_scheduler(core)

    dashboard_zeroconf = await _start_dashboard_server(core, settings)
    await _start_trinity_connect(core)
    core.link_client.start_all()
    if core.dock.enabled:
        asyncio.create_task(_dock_loop(core))

    try:
        await server.wait_closed()
    finally:
        await core.link_client.stop_all()
        core.telegram.stop_polling()
        if dashboard_zeroconf is not None:
            from backend.dashboard import mdns
            mdns.unregister(dashboard_zeroconf)


def main() -> None:
    from backend.services import git_tools

    git_tools.activate()        # geladenes MinGit (Setup-Installation) für alle git-Aufrufe dieses Prozesses
    git_tools.mark_own_changes()    # Merkzettel für das Setup: eigene Kern-Änderungen würde ein Update überschreiben
    try:
        asyncio.run(main_async())
    except KeyboardInterrupt:
        logging.getLogger("trinity.main").info("Backend beendet (Strg+C)")


if __name__ == "__main__":
    main()
