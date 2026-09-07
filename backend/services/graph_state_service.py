"""
GraphStateService — Live-Zustand der Backend-Services als Node-Graph fürs
TrinityOS Builder-Fenster (electron/trinity-builder.js, Three.js-Rendering in
electron/renderer/builder3d.js).

Neu geschrieben gegen den heutigen, tatsächlichen Service-Bestand (siehe
backend/main.py TrinityCore.__init__) — die ursprüngliche Version (Commit
36c8a10) referenzierte mehrere inzwischen entfernte Services (Gmail, E-Mail-/
Briefing-Agent, Alpaca, Fokus-Modus, Routine-Service, Hand-Tracking). Statt
Platzhalter-Knoten für nicht mehr existierende Services zu erfinden, zeigt
dieser Graph nur, was wirklich läuft.

Liefert reine Daten (id/bucket/type/state/meta/config/connections/log) —
KEINE Canvas-Koordinaten, Layout ist Frontend-Sache (builder3d.js).

Zustands-Semantik, einheitlich für jeden Node:
  'active' — aktiviert/relevant UND (soweit prüfbar) erreichbar/funktionsfähig
  'idle'   — deaktiviert/nicht konfiguriert (kein Fehler, einfach aus)
  'error'  — aktiviert/konfiguriert, aber gerade nachweislich kaputt

Architektur-Regel 4: jede Node-Herleitung läuft über _safe() — ein kaputter
Einzel-Check darf nie den kompletten Snapshot verhindern.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from typing import Optional

from backend.services.config import load_settings

logger = logging.getLogger("trinity.graph_state_service")

# Leichter In-Memory-Ringpuffer fürs "letzte Ereignisse"-Feld im Inspector —
# bewusst kein Anschluss an die echte Logging-Pipeline, nur Zierde für den
# Builder-Graph. Aktuell nicht befüllt (kein Aufrufer schreibt hinein) —
# Inspector zeigt dann einfach keine Log-Zeilen, kein Fehler.
_EVENT_LOG = deque(maxlen=50)
_EVENT_LOG_LOCK = threading.Lock()


def log_event(node_id: str, text: str) -> None:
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
    """ok=None (kein Check gelaufen/anwendbar) zählt wie Erfolg — vermeidet
    falsche Fehleranzeigen für Services ohne echten Erreichbarkeits-Check."""
    if not configured:
        return "idle"
    return "active" if ok is not False else "error"


def _safe(fn, default):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 — Regel 4
        logger.warning("graph_state: Check fehlgeschlagen (%s): %s", fn, exc)
        return default


class GraphStateService:
    def __init__(self, core):
        """`core` ist die TrinityCore-Instanz — GraphStateService liest nur,
        mutiert nie fremde Services."""
        self.core = core

    def _nodes(self) -> list:
        core = self.core
        settings = load_settings()
        nodes: list = []

        def add(id_, bucket, type_, label, state, meta, config=None, connections=None):
            nodes.append({
                "id": id_, "bucket": bucket, "type": type_, "label": label,
                "state": state, "meta": meta,
                "config": config or [], "connections": connections or [],
                "log": _recent_log(id_),
            })

        # --- AGENTEN -------------------------------------------------------
        add("orchestrator", "AGENTEN", "agent", "Orchestrator", "active", "core",
            config=[["Routing", "lokal zuerst, Claude als Eskalation"]],
            connections=["model_router", "memory_service", "tts_service", "windows_agent"])

        # --- SERVICES --------------------------------------------------------
        claude_ok = _safe(lambda: core.llm.configured, False)
        add("llm_service", "SERVICES", "service", "LLMService (Claude)",
            "active" if claude_ok else "idle", "cloud", connections=["model_router"])

        local_enabled = core.local.enabled
        local_ok = _safe(core.local.is_reachable, False) if local_enabled else None
        add("local_llm_service", "SERVICES", "service", "LocalLLMService (Ollama)",
            _state(local_enabled, local_ok), "lokal" if local_enabled else "deaktiviert",
            connections=["model_router"])

        router_any_ok = claude_ok or (local_enabled and local_ok)
        add("model_router", "SERVICES", "service", "ModelRouter",
            "active" if router_any_ok else "error",
            "lokal+cloud" if (claude_ok and local_enabled) else ("nur lokal" if local_enabled else "nur cloud"),
            connections=["llm_service", "local_llm_service", "budget_guard"])

        # TTS/STT/WindowsAgent/SelfOptimize/MemoryService haben (wie schon im
        # Original) keinen echten Erreichbarkeits-Check — statisch "active",
        # ehrlich weil ungeprüft, nicht weil besonders vertrauenswürdig.
        add("tts_service", "SERVICES", "service", "TTSService", "active",
            "Fallback-Kette endet offline (pyttsx3)", connections=["orchestrator"])
        add("stt_service", "SERVICES", "service", "STTService", "active", "faster-whisper")

        ww_enabled = core.wake_word.enabled
        add("wake_word_service", "SERVICES", "service", "WakeWordService",
            "active" if ww_enabled else "idle", "openWakeWord")

        add("windows_agent", "SERVICES", "service", "WindowsAgentService", "active",
            "App-/Fenstersteuerung", connections=["orchestrator"])

        tg_configured = _safe(lambda: core.telegram.configured, False)
        add("telegram_service", "SERVICES", "service", "TelegramService",
            "active" if tg_configured else "idle",
            "verbunden" if tg_configured else "kein Token")

        add("self_optimize", "SERVICES", "service", "SelfOptimizeService", "active",
            "nightly 03:30", connections=["orchestrator"])

        spend = _safe(core.budget_guard.spent_today, 0.0)
        daily_limit = core.budget_guard.daily_limit
        budget_error = daily_limit > 0 and spend >= daily_limit
        add("budget_guard", "SERVICES", "service", "BudgetGuard",
            "error" if budget_error else "active",
            f"${spend:.2f} / ${daily_limit:.2f} heute", connections=["model_router"])

        add("memory_service", "SERVICES", "service", "MemoryService", "active",
            "Markdown/Dateisystem, kein MCP-Protokoll", connections=["memory_vault", "orchestrator"])

        # --- MODELLE -------------------------------------------------------
        pulled_models = _safe(lambda: self._ollama_pulled_models(local_enabled), None)

        def model_state(name: str) -> str:
            if not local_enabled:
                return "idle"
            if not local_ok:
                return "error"
            if pulled_models is None:
                return "active"  # Ollama erreichbar, /api/tags-Check selbst aber fehlgeschlagen -> nicht raten
            return "active" if name in pulled_models else "error"

        add("claude-sonnet-4-6", "MODELLE", "model", "Claude Sonnet 4.6",
            "active" if claude_ok else "idle", "cloud")

        cfg_local = settings.get("local_llm", {})
        primary = cfg_local.get("primary_model", "qwen2.5:14b")
        fallback = cfg_local.get("fallback_model", "deepseek-r1:14b")
        code_model = cfg_local.get("code_model")
        add(primary, "MODELLE", "model", primary, model_state(primary), "lokal · standard")
        add(fallback, "MODELLE", "model", fallback, model_state(fallback), "lokal · fallback")
        if code_model:
            add(code_model, "MODELLE", "model", code_model, model_state(code_model), "lokal · code")

        # --- SPEICHER --------------------------------------------------------
        vault_state, vault_meta = _safe(self._vault_meta, ("error", "Check fehlgeschlagen"))
        add("memory_vault", "SPEICHER", "store", "Obsidian Vault", vault_state, vault_meta,
            config=[["Pfad", str(core.memory.vault_path or "nicht konfiguriert")]],
            connections=["memory_service"])

        return nodes

    def _ollama_pulled_models(self, local_enabled: bool) -> Optional[set]:
        if not local_enabled:
            return None
        import requests

        try:
            resp = requests.get(f"{self.core.local.base_url}/api/tags", timeout=3)
            if resp.status_code != 200:
                return None
            return {m.get("name", "") for m in resp.json().get("models", [])}
        except requests.RequestException:
            return None

    def _vault_meta(self) -> tuple:
        """(state, meta_label). Gedeckelter Scan (max. 5000 Dateien), damit
        ein sehr großer Vault den Broadcast nicht blockiert."""
        vault_path = self.core.memory.vault_path
        if vault_path is None:
            return "idle", "kein Pfad konfiguriert"
        if not vault_path.exists():
            return "error", "Pfad nicht gefunden"
        count = 0
        for _ in vault_path.rglob("*.md"):
            count += 1
            if count >= 5000:
                return "active", "5000+ Dateien"
        return "active", f"{count} Dateien"

    _EDGES = [
        ("orchestrator", "model_router"), ("orchestrator", "memory_service"),
        ("orchestrator", "tts_service"), ("orchestrator", "stt_service"),
        ("orchestrator", "wake_word_service"), ("orchestrator", "windows_agent"),
        ("orchestrator", "self_optimize"),
        ("model_router", "llm_service"), ("model_router", "local_llm_service"),
        ("model_router", "budget_guard"),
        ("memory_service", "memory_vault"),
        ("telegram_service", "orchestrator"),
        ("self_optimize", "budget_guard"),
    ]

    def _edges(self, nodes: list) -> list:
        by_id = {n["id"]: n for n in nodes}
        edges = []
        for a, b in self._EDGES:
            na, nb = by_id.get(a), by_id.get(b)
            if not na or not nb:
                continue
            if na["state"] == "error" or nb["state"] == "error":
                state = "error"
            elif na["state"] == "active" and nb["state"] == "active":
                state = "active"
            else:
                state = "idle"
            edges.append({"from": a, "to": b, "state": state})
        return edges

    def snapshot(self) -> dict:
        nodes = _safe(self._nodes, [])
        edges = _safe(lambda: self._edges(nodes), [])
        return {
            "type": "graph_state",
            "nodes": nodes,
            "edges": edges,
            "latest_event": _latest_log_line(),
            "generated_at": time.time(),
        }
