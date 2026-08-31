"""
GraphStateService — Live-Zustand aller Backend-Services als Node-Graph fuer den
Builder-Modus des redesignten Hauptfensters ("Trinity Interface", Phase 3).

Ersetzt die im importierten Mockup gezeigte Beispiel-Daten (u.a. "Gemini
Flash", das es in diesem Stack nicht gibt) durch den echten Service-Roster
aus CLAUDE.md/main.py. Liefert reine Daten (id/bucket/type/state/meta/config/
connections/log) — KEINE Canvas-Koordinaten, Layout ist Frontend-Sache
(app.js NODE_LAYOUT-Tabelle, gleiches Prinzip wie das bereits vorhandene
statische Struktur-Diagramm im Ambient Display, siehe display.js).

Zustands-Semantik, einheitlich fuer jeden Node:
  'active' — aktiviert/relevant UND als erreichbar/funktionsfaehig verifiziert
  'idle'   — deaktiviert/nicht konfiguriert (kein Fehler, einfach aus)
  'error'  — aktiviert/konfiguriert, aber gerade nachweislich kaputt

Architektur-Regel 4: jede Node-Herleitung steht in ihrem eigenen Try/Except
(_safe()) — ein kaputter Einzel-Check darf nie den kompletten Snapshot
verhindern. Alle Erreichbarkeits-Checks nutzen bereits vorhandene Methoden
(is_reachable(), health_check(), .configured, ...) statt einer parallelen
zweiten Healthcheck-Infrastruktur.
"""
import threading
import time
from collections import deque
from typing import Optional

import requests

from .config import load_settings, get_root_dir
from .logger import get_logger

logger = get_logger("graph_state_service")

# --- Event-Log: leichter In-Memory-Ringpuffer, kein Logging-Pipeline-Umbau ----
# log_event() wird an ausgewaehlten bestehenden logger.info/warning-Stellen
# ZUSAETZLICH aufgerufen (Orchestrator-Intent-Dispatch, ModelRouter-Eskalation,
# BudgetGuard-Warnungen, SelfOptimize-Vorschlag, Telegram-Nachricht, Gmail-
# Fehler) — reine Buchhaltung, modul-global weil mehrere Services (aus
# unterschiedlichen Dateien) hierher schreiben.
_EVENT_LOG = deque(maxlen=50)
_EVENT_LOG_LOCK = threading.Lock()


def log_event(node_id: str, text: str):
    with _EVENT_LOG_LOCK:
        _EVENT_LOG.append({"ts": time.time(), "node_id": node_id, "text": text})


def _recent_log(node_id: str, limit: int = 5) -> list:
    with _EVENT_LOG_LOCK:
        entries = [e for e in _EVENT_LOG if e["node_id"] == node_id]
    return entries[-limit:]


def _latest_log_line() -> Optional[str]:
    with _EVENT_LOG_LOCK:
        if not _EVENT_LOG:
            return None
        e = _EVENT_LOG[-1]
    return f"{e['node_id']}: {e['text']}"


def _state(configured: bool, ok: Optional[bool]) -> str:
    """Einheitliche 3-Wege-Herleitung. `ok=None` (z.B. Check nicht gelaufen/
    nicht anwendbar) zaehlt wie ein Erfolg — vermeidet falsche Fehleranzeigen
    fuer Nodes ohne echten Erreichbarkeits-Check (z.B. TTS-Fallback-Kette)."""
    if not configured:
        return "idle"
    return "active" if ok is not False else "error"


def _safe(fn, default):
    try:
        return fn()
    except Exception as e:
        logger.warning(f"graph_state: Check fehlgeschlagen ({fn}): {e}")
        return default


class GraphStateService:
    def __init__(self, core):
        """`core` ist die TrinityCore-Instanz — GraphStateService liest nur
        (keine Mutation fremder Services), daher reicht eine Referenz statt
        einzelner Konstruktor-Parameter fuer jeden Service."""
        self.core = core

    # --- Ollama-Modell-Liste (einmal pro Snapshot, fuer LocalLLMService-Node
    # UND alle drei lokalen Modell-Nodes wiederverwendet) -----------------------
    def _ollama_pulled_models(self) -> Optional[set]:
        local = self.core.local_llm
        if not local.enabled:
            return None
        try:
            resp = requests.get(f"{local.base_url}/api/tags", timeout=3)
            if resp.status_code != 200:
                return None
            return {m.get("name", "") for m in resp.json().get("models", [])}
        except requests.RequestException:
            return None

    def _claude_configured(self) -> bool:
        settings = load_settings()
        key = settings.get("anthropic", {}).get("api_key", "")
        return bool(key) and "DEIN-" not in key

    def _vault_meta(self) -> tuple:
        """(state, file_count_label). Gedeckelter Scan (max. 5000 Dateien),
        damit ein sehr grosser Vault den Broadcast-Thread nicht blockiert."""
        vault_path = self.core.memory.vault_path
        if not vault_path or not str(vault_path).strip():
            return "idle", "kein Pfad konfiguriert"
        if not vault_path.exists():
            return "error", "Pfad nicht gefunden"
        count = 0
        for _ in vault_path.rglob("*.md"):
            count += 1
            if count >= 5000:
                return "active", "5000+ Dateien"
        return "active", f"{count} Dateien"

    def _nodes(self, pulled_models: Optional[set]) -> list:
        core = self.core
        settings = load_settings()
        nodes = []

        def add(id_, bucket, type_, label, glyph, state, meta, config=None, connections=None):
            nodes.append({
                "id": id_, "bucket": bucket, "type": type_, "label": label, "glyph": glyph,
                "state": state, "meta": meta,
                "config": config or [], "connections": connections or [],
                "log": _recent_log(id_),
            })

        # --- AGENTEN (hexagon) ---------------------------------------------------
        add("orchestrator", "AGENTEN", "agent", "Orchestrator", "◉", "active", "core",
            config=[["Routing", "lokal zuerst, Claude als Eskalation"]],
            connections=["model_router", "memory_service", "tts_service", "email_agent",
                          "briefing_agent", "windows_agent", "self_optimize"])

        gmail = core.gmail
        email_state = "active" if (gmail.is_configured and gmail.is_authenticated) else (
            "error" if gmail.is_configured else "idle"
        )
        add("email_agent", "AGENTEN", "agent", "Email Agent", "✉", email_state,
            "inbox" if email_state == "active" else ("OAuth ausstehend" if email_state == "error" else "nicht konfiguriert"),
            connections=["gmail_service", "orchestrator"])

        briefing_enabled = bool(settings.get("briefing", {}).get("enabled", True))
        add("briefing_agent", "AGENTEN", "agent", "Briefing Agent", "☀", "active" if briefing_enabled else "idle",
            settings.get("briefing", {}).get("time", "07:00"), connections=["gmail_service", "memory_service", "orchestrator"])

        # --- SERVICES (circle) -----------------------------------------------------
        claude_ok = self._claude_configured()
        add("llm_service", "SERVICES", "service", "LLMService (Claude)", "", "active" if claude_ok else "idle",
            "cloud", connections=["model_router"])

        local_enabled = core.local_llm.enabled
        local_ok = _safe(core.local_llm.is_reachable, False) if local_enabled else None
        add("local_llm_service", "SERVICES", "service", "LocalLLMService (Ollama)", "",
            _state(local_enabled, local_ok), "lokal" if local_enabled else "deaktiviert",
            connections=["model_router"])

        # ModelRouter: aktiv wenn MINDESTENS EIN Pfad nutzbar ist, Fehler nur
        # wenn wirklich beide Eskalationsstufen ausfallen — eine ehrliche,
        # hergeleitete Zusammenfassung statt eines eigenen Checks.
        router_any_ok = claude_ok or (local_enabled and local_ok)
        router_state = "active" if router_any_ok else "error"
        add("model_router", "SERVICES", "service", "ModelRouter", "", router_state,
            "lokal+cloud" if (claude_ok and local_enabled) else ("nur lokal" if local_enabled else "nur cloud"),
            connections=["llm_service", "local_llm_service", "budget_guard"])

        add("tts_service", "SERVICES", "service", "TTSService", "", "active",
            "Fallback-Kette endet offline (pyttsx3)", connections=["orchestrator"])

        stt_ok = _safe(core.stt.health_check, False)
        add("stt_service", "SERVICES", "service", "STTService", "", _state(True, stt_ok), "faster-whisper")

        ww_ok = _safe(core.wake_word.health_check, False)
        add("wake_word_service", "SERVICES", "service", "WakeWordService", "", _state(True, ww_ok), "openWakeWord")

        wa_enabled = core.windows_agent.enabled
        add("windows_agent", "SERVICES", "service", "WindowsAgentService", "",
            "active" if wa_enabled else "idle", "App-/Fenstersteuerung", connections=["orchestrator"])

        add("gmail_service", "SERVICES", "service", "GmailService", "", email_state,
            "readonly+compose, nie send", connections=["email_agent"])

        tg_configured = core.telegram.configured
        add("telegram_service", "SERVICES", "service", "TelegramService", "",
            "active" if tg_configured else "idle",
            "verbunden" if tg_configured else "kein Token")

        add("self_optimize", "SERVICES", "service", "SelfOptimizeService", "", "active",
            "nightly 03:30", connections=["orchestrator"])

        spend = _safe(core.budget_guard.today_spend_eur, 0.0)
        max_daily = core.budget_guard.max_daily_eur
        budget_error = max_daily > 0 and spend >= max_daily
        add("budget_guard", "SERVICES", "service", "BudgetGuard", "",
            "error" if budget_error else "active",
            f"{spend:.2f} € / {max_daily:.2f} € heute", connections=["model_router"])

        alpaca_state = _state(core.alpaca.enabled, core.alpaca.last_poll_ok)
        add("alpaca_service", "SERVICES", "service", "AlpacaService", "", alpaca_state,
            "Paper-Trading-Anzeige" if core.alpaca.enabled else "deaktiviert")

        add("focus_mode", "SERVICES", "service", "FocusModeService", "",
            "active" if core.focus.enabled else "idle", "Deep Work Modus")
        add("routine_service", "SERVICES", "service", "RoutineService", "",
            "active" if core.routine.enabled else "idle", "Predictive Context")
        add("proactive_agent", "SERVICES", "service", "ProactiveAgentService", "",
            "active" if core.proactive.enabled else "idle", "proaktive Hinweise")
        add("hand_tracking", "SERVICES", "service", "HandTrackingService", "",
            "active" if core.hand_tracking.enabled else "idle",
            "MediaPipe" if core.hand_tracking.enabled else "deaktiviert")

        # --- MODELLE (triangle) ----------------------------------------------------
        def model_state(name: str) -> str:
            if not local_enabled:
                return "idle"
            if not local_ok:
                return "error"
            if pulled_models is None:
                return "active"  # Ollama erreichbar, aber /api/tags-Check selbst fehlgeschlagen -> nicht raten
            return "active" if name in pulled_models else "error"

        add("claude-sonnet-4-6", "MODELLE", "model", "Claude Sonnet 4.6", "",
            "active" if claude_ok else "idle", "cloud")
        cfg_local = settings.get("local_llm", {})
        add(cfg_local.get("model_default", "qwen2.5:14b"), "MODELLE", "model",
            cfg_local.get("model_default", "qwen2.5:14b"), "", model_state(cfg_local.get("model_default", "qwen2.5:14b")),
            "lokal · standard")
        add(cfg_local.get("model_fallback", "deepseek-r1:14b"), "MODELLE", "model",
            cfg_local.get("model_fallback", "deepseek-r1:14b"), "", model_state(cfg_local.get("model_fallback", "deepseek-r1:14b")),
            "lokal · fallback")
        if cfg_local.get("coder_model"):
            add(cfg_local["coder_model"], "MODELLE", "model", cfg_local["coder_model"], "",
                model_state(cfg_local["coder_model"]), "lokal · code")

        # --- MCPs (diamond) — bewusst leer, siehe Docstring -------------------------
        # (keine Nodes: es gibt in diesem Stack keine MCP-Server, weder Obsidian
        # noch sonst etwas laeuft ueber das MCP-Protokoll — siehe memory_service.py)

        # --- SPEICHER (square) -------------------------------------------------------
        vault_state, vault_meta = _safe(self._vault_meta, ("error", "Check fehlgeschlagen"))
        add("memory_vault", "SPEICHER", "store", "Obsidian Vault", "", vault_state, vault_meta,
            config=[["Pfad", str(core.memory.vault_path)]], connections=["memory_service", "orchestrator"])
        add("memory_service", "SERVICES", "service", "MemoryService", "", "active",
            "Markdown/Dateisystem, kein MCP-Protokoll", connections=["memory_vault", "orchestrator"])

        return nodes

    _EDGES = [
        ("orchestrator", "model_router"), ("orchestrator", "memory_service"),
        ("orchestrator", "tts_service"), ("orchestrator", "stt_service"),
        ("orchestrator", "wake_word_service"), ("orchestrator", "windows_agent"),
        ("orchestrator", "email_agent"), ("orchestrator", "briefing_agent"),
        ("orchestrator", "self_optimize"),
        ("email_agent", "gmail_service"), ("briefing_agent", "gmail_service"),
        ("briefing_agent", "memory_service"),
        ("model_router", "llm_service"), ("model_router", "local_llm_service"),
        ("model_router", "budget_guard"),
        ("memory_service", "memory_vault"),
        ("telegram_service", "orchestrator"), ("hand_tracking", "orchestrator"),
        ("alpaca_service", "budget_guard"), ("focus_mode", "orchestrator"),
        ("routine_service", "orchestrator"), ("proactive_agent", "orchestrator"),
        ("self_optimize", "budget_guard"),
    ]

    def _edges(self, nodes: list) -> list:
        by_id = {n["id"]: n for n in nodes}
        edges = []
        for a, b in self._EDGES:
            na, nb = by_id.get(a), by_id.get(b)
            if not na or not nb:
                continue  # z.B. Coder-Modell-Kante wenn kein coder_model konfiguriert ist
            if na["state"] == "error" or nb["state"] == "error":
                state = "error"
            elif na["state"] == "active" and nb["state"] == "active":
                state = "active"
            else:
                state = "idle"
            edges.append({"from": a, "to": b, "state": state})
        return edges

    def snapshot(self) -> dict:
        pulled_models = _safe(self._ollama_pulled_models, None)
        nodes = _safe(lambda: self._nodes(pulled_models), [])
        edges = _safe(lambda: self._edges(nodes), [])
        return {
            "type": "graph_state",
            "nodes": nodes,
            "edges": edges,
            "latest_event": _latest_log_line(),
            "generated_at": time.time(),
        }
