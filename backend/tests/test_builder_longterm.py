"""Builder-Bauplan mit den Langzeit-Zielen (2026-09-25): neue Bausteine, Schalter,
Jev-BuilderValidation."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from backend.services import builder_service, config
from backend.services.builder_service import BuilderService, validate_graph
from backend.tests.test_main_longterm import make_core


def test_validation_flags_errors_models_and_latency():
    snapshot = {"nodes": [
        {"id": "a", "type": "service", "state": "active"},
        {"id": "qwen2.5-coder:14b", "type": "model", "state": "error"},
        {"id": "b", "type": "agent", "state": "idle"},
    ]}
    result = validate_graph(snapshot, snapshot_seconds=4.0)
    assert result.valid is True                                  # ein fehlendes Modell ist nur eine Warnung
    assert result.warnings == ["model_missing:qwen2.5-coder:14b", "high_latency"]
    assert abs(result.probability - 2 / 3) < 1e-9 and result.checked == 3
    snapshot["nodes"].append({"id": "model_router", "type": "service", "state": "error"})
    assert validate_graph(snapshot).valid is False
    assert validate_graph({"nodes": []}).probability == 1.0


def test_graph_contains_the_new_blocks_toggles_and_validation(monkeypatch):
    core = make_core()
    core.graph_state._fetch_ollama_tags = MagicMock(return_value=None)
    graph = BuilderService(core).get_graph()
    by_id = {node["id"]: node for node in graph["nodes"]}
    for node_id in ("goal_agent", "fugu_coordinator", "decision_engine", "fugu_router", "colibri"):
        assert node_id in by_id, node_id
    assert by_id["colibri"]["state"] == "idle" and by_id["colibri"]["toggleable"] is True
    assert by_id["fugu_router"]["meta"].startswith("shadow")
    assert by_id["goal_agent"]["toggleable"] is True
    edges = {(e["from"], e["to"]) for e in graph["edges"]}
    assert ("model_router", "fugu_router") in edges and ("orchestrator", "goal_agent") in edges
    assert set(graph["validation"]) == {"valid", "warnings", "probability", "checked"}


def test_new_toggles_apply_live(monkeypatch):
    core = make_core()
    Path(config.SETTINGS_PATH).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(builder_service, "SETTINGS_PATH", config.SETTINGS_PATH)
    svc = BuilderService(core)
    core.goal_agent.enabled = False
    result = svc.toggle_node("goal_agent")
    assert result["ok"] and result["enabled"] is True and core.goal_agent.enabled is True
    assert "Neustart" not in result["message"]
    result = svc.toggle_node("colibri")
    assert result["ok"] and "Neustart" in result["message"]      # Colibri wirkt erst nach Neustart
