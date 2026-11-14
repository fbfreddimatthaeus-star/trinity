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
import re
import threading
import time
from collections import deque
from typing import Optional

from backend.services.config import DEFAULT_FALLBACK_MODEL, DEFAULT_PRIMARY_MODEL, load_settings

logger = logging.getLogger("trinity.graph_state_service")

# Zieldatei Block 4 (GATE) "Memory-Graph sichtbar — Obsidian-Struktur als
# Graph": Ordner exakt nach CLAUDE.md "Obsidian Vault Struktur".
VAULT_TOP_FOLDERS = ["Fakten", "Sessions", "Projekte", "Entscheidungen", "FAQs"]
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)")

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

        # Phase 8 (Zieldatei Block 8, KERN "Graph zeigt alle echten
        # Services") — vorher unsichtbar im Graphen, obwohl real existierende
        # Agenten/Services mit eigenem settings.json-Schalter. state spiegelt
        # direkt den .enabled-Wert der laufenden Instanz (kein extra
        # Erreichbarkeits-Check nötig, das IST hier der ganze Status).
        add("proactive_agent", "AGENTEN", "agent", "ProactiveAgent",
            "active" if core.proactive_agent.enabled else "idle",
            "proaktive Meldungen", connections=["orchestrator"])

        add("self_dev", "AGENTEN", "agent", "Selbstentwicklung",
            "active" if core.self_dev.enabled else "idle",
            "auf Befehl (kein Nightly-Job)", connections=["orchestrator", "budget_guard"])

        # 2026-09-25 — Langzeit-Ziele (Goal Engine, Fugu, Jev, Colibri). getattr,
        # weil ältere Test-Kerne diese Dienste nicht haben.
        goal_agent = getattr(core, "goal_agent", None)
        if goal_agent is not None:
            goals = _safe(lambda: goal_agent.list_goals(include_closed=False), [])
            add("goal_agent", "AGENTEN", "agent", "Goal Engine",
                "active" if goal_agent.enabled else "idle",
                f"{len(goals)} offene Ziele", connections=["model_router", "memory_vault", "decision_engine"])
        fugu = getattr(core, "fugu", None)
        if fugu is not None:
            add("fugu_coordinator", "AGENTEN", "agent", "Fugu-Koordinator",
                "active" if fugu.enabled else "idle",
                f"Thinker {fugu.thinker} · Worker/Verifier", connections=["model_router", "fugu_router"])

        # --- SERVICES --------------------------------------------------------
        claude_ok = _safe(lambda: core.llm.configured, False)
        add("llm_service", "SERVICES", "service", "LLMService (Claude)",
            "active" if claude_ok else "idle", "cloud", connections=["model_router"])

        local_enabled = core.local.enabled
        # EIN /api/tags-Call für Erreichbarkeit UND gepullte Modelle (siehe
        # _fetch_ollama_tags()-Docstring weiter unten) statt zwei getrennter
        # Requests — auf dieser Maschine real ~2,2s JEDER Aufruf gemessen,
        # zusammen fast 4,5s zusätzliche Latenz bei jedem Snapshot (Phase 8:
        # ein Toggle-Klick im Builder soll zeitnah sichtbar werden, nicht
        # erst nach ~4s spürbar verzögert).
        tags_response = _safe(lambda: self._fetch_ollama_tags(local_enabled), None)
        local_ok = (tags_response is not None) if local_enabled else None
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

        add("voice_loop", "SERVICES", "service", "Voice Loop",
            "active" if core.voice_loop_enabled else "idle",
            "listening→thinking→speaking", connections=["stt_service", "tts_service"])

        add("game_mode", "SERVICES", "service", "Game Modus",
            "active" if core.game_mode.enabled else "idle",
            f"{len(core.game_mode.process_list)} bekannte Prozesse",
            connections=["local_llm_service", "wake_word_service"])

        add("windows_agent", "SERVICES", "service", "WindowsAgentService", "active",
            "App-/Fenstersteuerung", connections=["orchestrator"])

        add("control_service", "SERVICES", "service", "ControlService", "active",
            "App-Start/Fokus/Datei/URL", connections=["orchestrator", "windows_agent"])

        tg_configured = _safe(lambda: core.telegram.configured, False)
        add("telegram_service", "SERVICES", "service", "TelegramService",
            "active" if tg_configured else "idle",
            "verbunden" if tg_configured else "kein Token")

        add("self_optimize", "SERVICES", "service", "SelfOptimizeService", "active",
            "auf Befehl", connections=["orchestrator"])

        spend = _safe(core.budget_guard.spent_today, 0.0)
        daily_limit = core.budget_guard.daily_limit
        budget_error = daily_limit > 0 and spend >= daily_limit
        add("budget_guard", "SERVICES", "service", "BudgetGuard",
            "error" if budget_error else "active",
            f"${spend:.2f} / ${daily_limit:.2f} heute", connections=["model_router"])

        add("memory_service", "SERVICES", "service", "MemoryService", "active",
            "Markdown/Dateisystem, kein MCP-Protokoll", connections=["memory_vault", "orchestrator"])

        decision_engine = getattr(core, "decision_engine", None)
        if decision_engine is not None:
            add("decision_engine", "SERVICES", "service", "DecisionEngine (Jev)",
                "active" if decision_engine.enabled else "idle",
                f"Entscheidungen · {decision_engine.decision_model}", connections=["orchestrator", "local_llm_service"])
        fugu_router = getattr(core, "fugu_router", None)
        if fugu_router is not None:
            router_stats = _safe(fugu_router.stats, {})
            add("fugu_router", "SERVICES", "service", "Fugu-Router (gelernt)",
                "idle" if fugu_router.mode == "off" else "active",
                f"{fugu_router.mode} · {router_stats.get('samples', 0)} Beispiele", connections=["model_router"])

        # --- MODELLE -------------------------------------------------------
        pulled_models = (
            {m.get("name", "") for m in tags_response.get("models", [])}
            if tags_response is not None else None
        )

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
        primary = cfg_local.get("primary_model", DEFAULT_PRIMARY_MODEL)
        fallback = cfg_local.get("fallback_model", DEFAULT_FALLBACK_MODEL)
        code_model = cfg_local.get("code_model")
        add(primary, "MODELLE", "model", primary, model_state(primary), "lokal · standard")
        add(fallback, "MODELLE", "model", fallback, model_state(fallback), "lokal · fallback")
        if code_model:
            add(code_model, "MODELLE", "model", code_model, model_state(code_model), "lokal · code")
        colibri = getattr(core, "colibri", None)
        if colibri is not None:
            # Kein Netzwerk-Check pro Snapshot (alle 5 s im Builder) — der Zustand
            # kommt aus dem letzten echten Aufruf.
            colibri_state = "idle" if not colibri.enabled else ("error" if colibri.last_error else "active")
            add("colibri", "MODELLE", "model", f"{colibri.model} (Colibri)", colibri_state,
                "SSD-Streaming" if colibri.enabled else "deaktiviert",
                config=[["Endpunkt", colibri.base_url]])

        # --- SPEICHER --------------------------------------------------------
        vault_state, vault_meta = _safe(self._vault_meta, ("error", "Check fehlgeschlagen"))
        add("memory_vault", "SPEICHER", "store", "Obsidian Vault", vault_state, vault_meta,
            config=[["Pfad", str(core.memory.vault_path or "nicht konfiguriert")]],
            connections=["memory_service"])

        return nodes

    def _fetch_ollama_tags(self, local_enabled: bool) -> Optional[dict]:
        """Ein gemeinsamer /api/tags-Call, wiederverwendet für sowohl den
        Erreichbarkeits-Check (local_ok) als auch die Liste gepullter
        Modelle (pulled_models) — vorher zwei separate Requests an denselben
        Endpunkt (is_reachable() + die frühere _ollama_pulled_models()
        einzeln). None bei jedem Fehler (Regel 4) — beide Aufrufer
        behandeln das bereits als "nicht erreichbar/unbekannt", kein
        Verhaltensunterschied zu vorher, nur einmal statt zweimal gefragt."""
        if not local_enabled:
            return None
        import requests

        try:
            resp = requests.get(f"{self.core.local.base_url}/api/tags", timeout=3)
            if resp.status_code != 200:
                return None
            return resp.json()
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
        # Phase 8 — vorher unsichtbare, aber real existierende Nodes (siehe
        # _nodes() oben) mit dem Rest des Graphen verbunden.
        ("orchestrator", "proactive_agent"), ("orchestrator", "self_dev"),
        ("self_dev", "budget_guard"),
        ("voice_loop", "stt_service"), ("voice_loop", "tts_service"),
        ("game_mode", "local_llm_service"), ("game_mode", "wake_word_service"),
        ("orchestrator", "control_service"), ("control_service", "windows_agent"),
        # 2026-09-25 — Langzeit-Ziele
        ("orchestrator", "goal_agent"), ("goal_agent", "memory_vault"), ("goal_agent", "decision_engine"),
        ("orchestrator", "decision_engine"), ("orchestrator", "fugu_coordinator"),
        ("fugu_coordinator", "fugu_router"), ("model_router", "fugu_router"), ("model_router", "colibri"),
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

    # ------------------------------------------------------------------
    # Memory-Graph (Zieldatei Block 4, GATE) — echte Vault-Struktur statt
    # nur des einen SPEICHER-Sammel-Knotens oben. Eigener Snapshot-Typ
    # ('vault_graph'), damit das Builder-Fenster zwischen "Services" und
    # "Memory" umschalten kann, ohne dass beide Graphen sich vermischen
    # (siehe electron/renderer/builder.js — Toggle-Button, electron/
    # renderer/builder3d.js — eigene VAULT-Spalte im Layout).
    # ------------------------------------------------------------------
    def vault_snapshot(self) -> dict:
        nodes, path_by_id = _safe(self._vault_nodes, ([], {}))
        edges = _safe(lambda: self._vault_edges(nodes, path_by_id), [])
        return {
            "type": "vault_graph",
            "nodes": nodes,
            "edges": edges,
            "generated_at": time.time(),
        }

    def _vault_nodes(self, max_files: int = 150) -> tuple:
        """
        Gibt (nodes, path_by_id) zurück — path_by_id wird nur intern für die
        Wikilink-Kanten gebraucht (_vault_edges), nicht Teil des Broadcasts.
        Gedeckelt (max_files) und nach Änderungsdatum sortiert (neueste
        zuerst je Ordner), damit ein großer Vault den 3D-Graphen nicht
        unbrauchbar überladen macht.
        """
        vault_path = self.core.memory.vault_path
        nodes: list = []
        path_by_id: dict = {}
        if vault_path is None or not vault_path.exists():
            return nodes, path_by_id

        def add(id_, type_, label, meta, connections=None, path=None):
            nodes.append({
                "id": id_, "bucket": "VAULT", "type": type_, "label": label,
                "state": "active", "meta": meta,
                "config": [], "connections": connections or [], "log": [],
            })
            if path is not None:
                path_by_id[id_] = path

        add("vault_root", "store", "Obsidian Vault", str(vault_path))

        identity_path = vault_path / "identity.md"
        if identity_path.exists():
            add("vault:identity.md", "note", "identity.md", "nie komprimiert",
                connections=["vault_root"], path=identity_path)

        remaining = max_files
        for folder_name in VAULT_TOP_FOLDERS:
            folder_path = vault_path / folder_name
            if not folder_path.exists() or not folder_path.is_dir():
                continue
            folder_id = f"vault:{folder_name}"
            try:
                files = sorted(folder_path.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
            except OSError:
                files = []
            add(folder_id, "folder", folder_name, f"{len(files)} Datei(en)", connections=["vault_root"])
            for f in files:
                if remaining <= 0:
                    break
                add(f"vault:{folder_name}/{f.name}", "note", f.name, folder_name,
                    connections=[folder_id], path=f)
                remaining -= 1

        return nodes, path_by_id

    def _vault_edges(self, nodes: list, path_by_id: dict) -> list:
        """Enthaltungs-Kanten (vault_root -> Ordner -> Datei) aus den bereits
        gesetzten `connections` + zusätzlich echte Obsidian-[[Wikilinks]]
        zwischen gescannten Dateien ("Verbindungen", siehe Zieldatei)."""
        by_id = {n["id"]: n for n in nodes}
        edges = []
        seen = set()

        for n in nodes:
            for target in n.get("connections", []):
                key = (n["id"], target)
                if target in by_id and key not in seen:
                    edges.append({"from": n["id"], "to": target, "state": "active"})
                    seen.add(key)

        # Wikilinks: [[Notiz-Name]] -> Datei mit passendem Stem, egal in
        # welchem Ordner. Gedeckelte, best-effort Textsuche — eine defekte/
        # unlesbare Datei darf die restlichen Kanten nicht verhindern.
        stem_to_id = {by_id[i]["label"].rsplit(".", 1)[0]: i for i in path_by_id}
        for node_id, path in path_by_id.items():
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")[:20000]
            except OSError:
                continue
            for match in _WIKILINK_RE.finditer(text):
                target_stem = match.group(1).strip()
                target_id = stem_to_id.get(target_stem)
                if target_id and target_id != node_id:
                    key = (node_id, target_id)
                    if key not in seen:
                        edges.append({"from": node_id, "to": target_id, "state": "active"})
                        seen.add(key)

        return edges
