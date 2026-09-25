"""
BuilderService — Backend für den TrinityOS Builder-Modus (Zieldatei Block 8,
KERN). Baut auf GraphStateService auf statt dessen Node-Ermittlung zu
duplizieren (GraphStateService bleibt die einzige Quelle für "was gibt es
wirklich, live geprüft" — siehe dortige Docstring "liest nur, mutiert nie
fremde Services"). Ergänzt drei Dinge, die GraphStateService bewusst NICHT
hat:

- get_graph(): GraphStateService-Snapshot + persistierte Node-Positionen aus
  memory/builder_graph.json überlagert (Drag&Drop-Layout übersteht einen
  Neustart) + enabled/toggleable-Flags für die Nodes, die einen echten
  settings.json-Schalter haben (TOGGLEABLE_NODES).
- save_graph(positions): schreibt Node-Positionen zurück — GEMERGT, nicht
  ersetzt (ein Neustart mit weniger sichtbaren Nodes soll alte Positionen
  nicht wegwerfen, falls der Node später wiederkommt).
- toggle_node(node_id): schreibt echt in config/settings.json (Regel 5: nie
  hardcoden, hier wird nur der eine Boolean-Pfad geändert) UND wendet die
  Änderung wo sicher möglich sofort auf die laufende TrinityCore-Instanz an
  (_apply_live) — sonst wäre "Toggle deaktiviert einen Service real" nur ein
  totes Bit im JSON bis zum nächsten Neustart. Für local_llm_service/
  voice_loop ist eine sichere Live-Anwendung nicht ohne größere
  Thread-Lifecycle-Änderungen möglich (laufende Requests/der Endlosloop-
  Thread selbst) — dort wirkt der Toggle ehrlich erst nach einem Neustart,
  die Bestätigung sagt das auch so.

Persistenz-Format memory/builder_graph.json: {"positions": {node_id: {"x":
float, "y": float, "z": float}}} — bewusst NUR Positionen, keine Kopie der
Node-Daten selbst (die kommen live von GraphStateService, sonst laufen beide
auseinander). `z` seit 2026-09-12 (Umstellung des Renderers auf einen echten
3D-Raum, siehe builder-view.js) — optional, ältere/2D-only-Einträge ohne `z`
bleiben gültig (get_graph() gibt dann einfach kein z-Feld zurück, der
Renderer lässt den Knoten in dem Fall frei von der Kraftsimulation platzieren).
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from backend.services.config import get as cfg_get
from backend.services.config import load_settings
from backend.services.decisions import BuilderValidation

logger = logging.getLogger("trinity.builder_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.json"
GRAPH_STATE_PATH = PROJECT_ROOT / "memory" / "builder_graph.json"
# Ein Snapshot, der länger dauert, bremst den 5-s-Takt des Builders spürbar.
HIGH_LATENCY_SECONDS = 3.0

TOGGLEABLE_NODES: dict[str, str] = {
    "local_llm_service": "local_llm.enabled",
    "wake_word_service": "wake_word.enabled",
    "voice_loop": "voice_loop.enabled",
    "proactive_agent": "proactive.enabled",
    "self_dev": "self_dev.enabled",
    "game_mode": "game_mode.enabled",
    # 2026-09-25 — Langzeit-Ziele
    "goal_agent": "goal_engine.enabled",
    "decision_engine": "jev.enabled",
    "fugu_coordinator": "fugu.ensemble.enabled",
    "colibri": "colibri.enabled",
}

# Nodes, für die _apply_live() die Änderung sicher sofort auf die laufende
# Instanz anwenden kann (siehe Moduldoc) — alles andere (local_llm_service,
# voice_loop) bleibt bewusst "wirkt erst nach Neustart".
_LIVE_APPLICABLE = {
    "wake_word_service", "proactive_agent", "self_dev", "game_mode", "goal_agent", "decision_engine", "fugu_coordinator",
}

_FRIENDLY_LABELS: dict[str, str] = {
    "local_llm_service": "LocalLLMService (Ollama)",
    "wake_word_service": "Wake-Word",
    "voice_loop": "Voice Loop",
    "proactive_agent": "Proaktive Nachrichten",
    "self_dev": "Selbstentwicklung",
    "game_mode": "Game Modus",
    "goal_agent": "Goal Engine",
    "decision_engine": "Jev-Entscheidungen",
    "fugu_coordinator": "Fugu-Koordinator",
    "colibri": "Colibri (GLM-5.2)",
}


def validate_graph(snapshot: dict, snapshot_seconds: float = 0.0) -> BuilderValidation:
    """Jev-BuilderValidation für den Bauplan: `valid` = kein Agent/Service im
    Fehlerzustand, `warnings` = maschinenlesbare Kürzel (fehlendes Modell,
    Dienst mit Fehler, langsamer Snapshot), `probability` = Anteil gesunder
    Bausteine. Rein lesend, nie eine Exception."""
    nodes = snapshot.get("nodes") or []
    warnings: list[str] = []
    service_error = False
    for node in nodes:
        if node.get("state") != "error":
            continue
        if node.get("type") == "model":
            warnings.append(f"model_missing:{node.get('id')}")
        else:
            warnings.append(f"service_error:{node.get('id')}")
            service_error = True
    if snapshot_seconds > HIGH_LATENCY_SECONDS:
        warnings.append("high_latency")
    healthy = sum(1 for node in nodes if node.get("state") != "error")
    return BuilderValidation(
        valid=not service_error, warnings=warnings, probability=(healthy / len(nodes)) if nodes else 1.0,
        checked=len(nodes),
    )


class BuilderService:
    def __init__(self, core):
        """`core` ist die TrinityCore-Instanz — für get_graph() nur über
        core.graph_state gebraucht, für toggle_node()s Live-Anwendung auch
        direkt (siehe _apply_live)."""
        self.core = core
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def _load_positions(self) -> dict:
        try:
            data = json.loads(GRAPH_STATE_PATH.read_text(encoding="utf-8"))
            return data.get("positions", {}) if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def get_graph(self) -> dict:
        started = time.monotonic()
        snapshot = self.core.graph_state.snapshot()
        snapshot_seconds = time.monotonic() - started
        positions = self._load_positions()
        settings = load_settings()

        for node in snapshot["nodes"]:
            pos = positions.get(node["id"])
            if pos:
                node["x"] = pos.get("x")
                node["y"] = pos.get("y")
                if "z" in pos:
                    node["z"] = pos.get("z")
                # 2026-09-23: der Build-Modus ist ein flacher Blueprint (kein 3D-
                # Raum mehr). "plane" sagt dem Frontend, ob x/y Blueprint-
                # Koordinaten sind — alte 3D-Positionen haben kein "plane" und
                # werden dort ignoriert statt Blöcke irgendwohin zu werfen.
                if pos.get("plane"):
                    node["plane"] = pos.get("plane")
            settings_path = TOGGLEABLE_NODES.get(node["id"])
            node["toggleable"] = settings_path is not None
            if settings_path:
                node["enabled"] = bool(cfg_get(settings, settings_path, False))

        # Build-Toolbar (2026-09-23): "Gespeichert vor X Min" — Zeitpunkt der
        # letzten Positions-Speicherung (Datei-mtime), None wenn noch nie gespeichert.
        snapshot["saved_at"] = self.saved_at()
        # Jev (2026-09-25): maschinenlesbare Prüfung des Bauplans.
        snapshot["validation"] = validate_graph(snapshot, snapshot_seconds).model_dump()
        return snapshot

    def saved_at(self) -> str | None:
        try:
            mtime = GRAPH_STATE_PATH.stat().st_mtime
        except OSError:
            return None
        return datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat(timespec="seconds")

    def get_node_status(self, node_id: str) -> dict | None:
        for node in self.get_graph()["nodes"]:
            if node["id"] == node_id:
                return node
        return None

    # ------------------------------------------------------------------
    def save_graph(self, positions: dict) -> bool:
        """`positions`: {node_id: {"x":.., "y":..}}. Merge statt Ersetzen
        (siehe Moduldoc). Kein Absturz bei Schreibfehler (Regel 4) —
        Rückgabewert zeigt Erfolg an, Aufrufer loggt/ignoriert."""
        if not positions:
            return True
        with self._lock:
            try:
                existing = self._load_positions()
                existing.update(positions)
                GRAPH_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
                GRAPH_STATE_PATH.write_text(
                    json.dumps({"positions": existing}, indent=2), encoding="utf-8"
                )
                return True
            except OSError as exc:
                logger.error("memory/builder_graph.json nicht schreibbar: %s", exc)
                return False

    # ------------------------------------------------------------------
    def toggle_node(self, node_id: str) -> dict:
        """Gibt IMMER {'ok': bool, ...} zurück (Regel 4) — nie eine
        Exception nach außen, auch nicht bei unbekannter/nicht-togglebarer
        node_id oder einem kaputten settings.json."""
        settings_path = TOGGLEABLE_NODES.get(node_id)
        if settings_path is None:
            return {"ok": False, "message": "Diesen Service kann ich nicht umschalten."}

        new_value = self._flip_settings_json(settings_path)
        if new_value is None:
            return {"ok": False, "message": "Einstellungen konnte ich gerade nicht ändern."}

        restart_needed = self._apply_live(node_id, new_value)

        label = _FRIENDLY_LABELS.get(node_id, node_id)
        state_word = "aktiviert" if new_value else "deaktiviert"
        suffix = " Wird erst beim nächsten Neustart wirksam." if restart_needed else ""
        logger.info(
            "Node '%s' via Builder %s (%s -> %s, live: %s)",
            node_id, state_word, settings_path, new_value, not restart_needed,
        )
        return {
            "ok": True, "node_id": node_id, "enabled": new_value,
            "message": f"{label} {state_word}.{suffix}",
        }

    def _flip_settings_json(self, dotted_path: str) -> bool | None:
        with self._lock:
            try:
                settings = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                logger.error("settings.json für toggle_node nicht lesbar: %s", exc)
                return None

            parts = dotted_path.split(".")
            node_settings = settings
            for part in parts[:-1]:
                node_settings = node_settings.setdefault(part, {})
            new_value = not bool(node_settings.get(parts[-1], False))
            node_settings[parts[-1]] = new_value

            try:
                SETTINGS_PATH.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
            except OSError as exc:
                logger.error("settings.json für toggle_node nicht schreibbar: %s", exc)
                return None
            return new_value

    def _apply_live(self, node_id: str, new_value: bool) -> bool:
        """True = Neustart nötig (Live-Anwendung nicht möglich/fehlgeschlagen),
        False = auf der laufenden Instanz bereits wirksam. Nie eine Exception
        nach außen (Regel 4) — ein Fehler hier bedeutet nur "sag ehrlich, dass
        ein Neustart nötig ist", nicht "Absturz"."""
        if node_id not in _LIVE_APPLICABLE or self.core is None:
            return True
        try:
            if node_id == "wake_word_service":
                self.core.wake_word.enabled = new_value
                if new_value:
                    if not self.core.wake_word.is_running() and not self.core._loop_running:
                        self.core.wake_word.start(conversation_loop_active=False)
                else:
                    self.core.wake_word.stop()
            elif node_id == "proactive_agent":
                self.core.proactive_agent.enabled = new_value
            elif node_id == "self_dev":
                self.core.self_dev.enabled = new_value
            elif node_id == "game_mode":
                self.core.game_mode.enabled = new_value
            elif node_id == "goal_agent":
                self.core.goal_agent.enabled = new_value
            elif node_id == "decision_engine":
                self.core.decision_engine.enabled = new_value
            elif node_id == "fugu_coordinator":
                self.core.fugu.enabled = new_value
            return False
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Live-Anwendung für '%s' fehlgeschlagen, wirkt erst nach Neustart: %s", node_id, exc)
            return True
