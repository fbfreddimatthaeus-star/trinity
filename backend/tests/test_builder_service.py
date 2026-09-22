"""Tests für BuilderService — Zieldatei Block 8.3 (KERN). Nutzt echte
Temp-Dateien statt der echten config/settings.json bzw.
memory/builder_graph.json (monkeypatch auf die Modul-Pfade, siehe
test_proactive_agent.py für dasselbe Muster in diesem Repo)."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from backend.services import builder_service as builder_service_module
from backend.services.builder_service import BuilderService


@pytest.fixture(autouse=True)
def isolated_paths(tmp_path, monkeypatch):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({
        "local_llm": {"enabled": True}, "wake_word": {"enabled": True},
        "voice_loop": {"enabled": True}, "proactive": {"enabled": True},
        "self_dev": {"enabled": False}, "game_mode": {"enabled": True},
    }), encoding="utf-8")
    graph_state_path = tmp_path / "memory" / "builder_graph.json"

    monkeypatch.setattr(builder_service_module, "SETTINGS_PATH", settings_path)
    monkeypatch.setattr(builder_service_module, "GRAPH_STATE_PATH", graph_state_path)
    monkeypatch.setattr(
        builder_service_module, "load_settings",
        lambda: json.loads(settings_path.read_text(encoding="utf-8")),
    )
    yield settings_path, graph_state_path


def _fake_core(**overrides):
    core = MagicMock()
    core.graph_state.snapshot.return_value = {
        "type": "graph_state",
        "nodes": [
            {"id": "local_llm_service", "label": "LocalLLMService", "state": "active"},
            {"id": "game_mode", "label": "Game Modus", "state": "idle"},
            {"id": "orchestrator", "label": "Orchestrator", "state": "active"},
        ],
        "edges": [],
    }
    core._loop_running = True
    for key, value in overrides.items():
        setattr(core, key, value)
    return core


# ----------------------------------------------------------------------
# get_graph() / get_node_status()
# ----------------------------------------------------------------------
def test_get_graph_annotates_toggleable_and_enabled(isolated_paths):
    core = _fake_core()
    svc = BuilderService(core)
    graph = svc.get_graph()

    by_id = {n["id"]: n for n in graph["nodes"]}
    assert by_id["local_llm_service"]["toggleable"] is True
    assert by_id["local_llm_service"]["enabled"] is True
    assert by_id["game_mode"]["toggleable"] is True
    assert by_id["game_mode"]["enabled"] is True
    assert by_id["orchestrator"]["toggleable"] is False
    assert "enabled" not in by_id["orchestrator"]


def test_get_graph_overlays_saved_positions(isolated_paths):
    _settings_path, graph_state_path = isolated_paths
    graph_state_path.parent.mkdir(parents=True, exist_ok=True)
    graph_state_path.write_text(json.dumps({"positions": {"orchestrator": {"x": 12.5, "y": -3}}}), encoding="utf-8")

    core = _fake_core()
    graph = BuilderService(core).get_graph()
    by_id = {n["id"]: n for n in graph["nodes"]}
    assert by_id["orchestrator"]["x"] == 12.5
    assert by_id["orchestrator"]["y"] == -3
    assert "x" not in by_id["local_llm_service"]  # kein gespeicherter Wert -> unangetastet


def test_get_graph_overlays_saved_z_coordinate_when_present(isolated_paths):
    """2026-09-12 (3D-Umstellung, siehe builder-view.js): z ist optional —
    ältere/2D-only-Positionen ohne z bleiben gültig (siehe Test oben)."""
    _settings_path, graph_state_path = isolated_paths
    graph_state_path.parent.mkdir(parents=True, exist_ok=True)
    graph_state_path.write_text(
        json.dumps({"positions": {"orchestrator": {"x": 12.5, "y": -3, "z": 7.0}}}), encoding="utf-8"
    )

    core = _fake_core()
    graph = BuilderService(core).get_graph()
    by_id = {n["id"]: n for n in graph["nodes"]}
    assert by_id["orchestrator"]["z"] == 7.0


def test_get_node_status_returns_matching_node_or_none(isolated_paths):
    core = _fake_core()
    svc = BuilderService(core)
    assert svc.get_node_status("game_mode")["label"] == "Game Modus"
    assert svc.get_node_status("does_not_exist") is None


# ----------------------------------------------------------------------
# save_graph()
# ----------------------------------------------------------------------
def test_save_graph_creates_file_and_merges(isolated_paths):
    _settings_path, graph_state_path = isolated_paths
    core = _fake_core()
    svc = BuilderService(core)

    assert svc.save_graph({"a": {"x": 1, "y": 2}}) is True
    assert svc.save_graph({"b": {"x": 3, "y": 4}}) is True  # merge, nicht ersetzen

    saved = json.loads(graph_state_path.read_text(encoding="utf-8"))
    assert saved["positions"] == {"a": {"x": 1, "y": 2}, "b": {"x": 3, "y": 4}}


def test_save_graph_empty_positions_is_noop(isolated_paths):
    _settings_path, graph_state_path = isolated_paths
    core = _fake_core()
    assert BuilderService(core).save_graph({}) is True
    assert not graph_state_path.exists()


# ----------------------------------------------------------------------
# toggle_node()
# ----------------------------------------------------------------------
def test_toggle_node_unknown_id_returns_error():
    svc = BuilderService(_fake_core())
    result = svc.toggle_node("does_not_exist")
    assert result == {"ok": False, "message": "Diesen Service kann ich nicht umschalten."}


def test_toggle_node_flips_settings_json(isolated_paths):
    settings_path, _ = isolated_paths
    core = _fake_core()
    result = BuilderService(core).toggle_node("local_llm_service")

    assert result["ok"] is True
    assert result["enabled"] is False  # war True, jetzt umgeschaltet
    saved = json.loads(settings_path.read_text(encoding="utf-8"))
    assert saved["local_llm"]["enabled"] is False


def test_toggle_node_local_llm_requires_restart_message(isolated_paths):
    """local_llm_service/voice_loop sind NICHT in _LIVE_APPLICABLE (siehe
    Moduldoc — laufende Requests/Thread-Lifecycle, kein sicherer Live-Swap)."""
    core = _fake_core()
    result = BuilderService(core).toggle_node("local_llm_service")
    assert "Neustart" in result["message"]


def test_toggle_node_game_mode_applies_live_without_restart_wording(isolated_paths):
    core = _fake_core()
    core.game_mode.enabled = True
    result = BuilderService(core).toggle_node("game_mode")

    assert result["ok"] is True
    assert result["enabled"] is False
    assert "Neustart" not in result["message"]
    assert core.game_mode.enabled is False  # live auf der Instanz gesetzt


def test_toggle_node_proactive_agent_applies_live(isolated_paths):
    core = _fake_core()
    core.proactive_agent.enabled = True
    result = BuilderService(core).toggle_node("proactive_agent")
    assert core.proactive_agent.enabled is False
    assert "Neustart" not in result["message"]


def test_toggle_node_self_dev_applies_live(isolated_paths):
    core = _fake_core()
    core.self_dev.enabled = False
    result = BuilderService(core).toggle_node("self_dev")
    assert core.self_dev.enabled is True
    assert result["enabled"] is True


def test_toggle_node_wake_word_starts_when_enabling_and_loop_not_running(isolated_paths):
    settings_path, _ = isolated_paths
    # Ausgangszustand in der Datei auf False setzen -> toggle_node() flippt
    # auf True (nicht core.wake_word.enabled direkt setzen: das liest
    # _flip_settings_json() gar nicht, sondern immer frisch aus der Datei).
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    settings["wake_word"]["enabled"] = False
    settings_path.write_text(json.dumps(settings), encoding="utf-8")

    core = _fake_core()
    core.wake_word.is_running.return_value = False
    core._loop_running = False

    result = BuilderService(core).toggle_node("wake_word_service")

    assert result["enabled"] is True
    core.wake_word.start.assert_called_once_with(conversation_loop_active=False)
    core.wake_word.stop.assert_not_called()


def test_toggle_node_wake_word_stops_when_disabling(isolated_paths):
    core = _fake_core()
    core.wake_word.enabled = True

    result = BuilderService(core).toggle_node("wake_word_service")

    assert result["enabled"] is False
    core.wake_word.stop.assert_called_once()
    core.wake_word.start.assert_not_called()


def test_toggle_node_never_crashes_on_broken_settings_json(isolated_paths):
    settings_path, _ = isolated_paths
    settings_path.write_text("{not valid json", encoding="utf-8")
    core = _fake_core()
    result = BuilderService(core).toggle_node("game_mode")
    assert result == {"ok": False, "message": "Einstellungen konnte ich gerade nicht ändern."}


class _ExplodingEnabledFlag:
    """Simuliert einen Service, dessen .enabled-Attribut beim Setzen
    unerwartet crasht — reines Test-Double, KEIN MagicMock (Setzen einer
    property auf einer MagicMock-Klasse würde alle MagicMock-Instanzen
    prozessweit verseuchen)."""
    enabled = False

    def __setattr__(self, name, value):
        if name == "enabled":
            raise RuntimeError("boom")
        super().__setattr__(name, value)


def test_apply_live_failure_reports_restart_needed_not_crash(isolated_paths):
    """Regel 4: schlägt die Live-Anwendung unerwartet fehl (hier simuliert),
    bleibt toggle_node() trotzdem 'ok' (settings.json wurde ja geschrieben)
    und sagt ehrlich, dass ein Neustart nötig ist."""
    core = _fake_core()
    core.game_mode = _ExplodingEnabledFlag()
    result = BuilderService(core).toggle_node("game_mode")
    assert result["ok"] is True
    assert "Neustart" in result["message"]
