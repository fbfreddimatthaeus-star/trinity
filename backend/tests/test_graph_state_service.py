"""Tests für GraphStateService — bisher nur real per Playwright/Electron-
Screenshot verifiziert (siehe STATUS.md Block 4), hier erstmals als reiner
Unit-Test. Fokus auf die Phase-8-Ergänzungen (vorher unsichtbare, aber real
existierende Nodes: proactive_agent/self_dev/voice_loop/game_mode/
control_service) — nicht auf eine erschöpfende Neuabdeckung der schon
vorher bestehenden Nodes."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from backend.services import graph_state_service as graph_state_module
from backend.services.graph_state_service import GraphStateService


@pytest.fixture(autouse=True)
def no_real_ollama_requests():
    """_ollama_pulled_models() macht sonst einen echten HTTP-Request gegen
    core.local.base_url — hier unterbunden, damit die Tests nicht von einer
    zufällig laufenden echten Ollama-Instanz abhängen (Hermetik)."""
    with patch("requests.get", side_effect=requests.ConnectionError("kein echtes Ollama in Tests")):
        yield


def _fake_core(**overrides):
    core = MagicMock()
    core.llm.configured = False
    core.local.enabled = True
    core.local.is_reachable.return_value = True
    core.local.base_url = "http://localhost:11434"
    core.telegram.configured = False
    core.budget_guard.spent_today.return_value = 0.0
    core.budget_guard.daily_limit = 2.0
    core.memory.vault_path = None
    core.wake_word.enabled = True
    core.voice_loop_enabled = True
    core.proactive_agent.enabled = True
    core.self_dev.enabled = False
    core.game_mode.enabled = True
    core.game_mode.process_list = ["steam.exe", "cs2.exe"]
    for key, value in overrides.items():
        setattr(core, key, value)
    return core


def _patch_settings(monkeypatch):
    monkeypatch.setattr(
        graph_state_module, "load_settings",
        lambda: {"local_llm": {"primary_model": "qwen2.5:14b", "fallback_model": "deepseek-r1:14b", "code_model": None}},
    )


def test_snapshot_does_not_crash_with_minimal_fake_core(monkeypatch):
    _patch_settings(monkeypatch)
    svc = GraphStateService(_fake_core())
    snapshot = svc.snapshot()
    assert snapshot["type"] == "graph_state"
    assert isinstance(snapshot["nodes"], list)
    assert isinstance(snapshot["edges"], list)


def test_new_phase8_nodes_are_present_with_correct_types(monkeypatch):
    _patch_settings(monkeypatch)
    svc = GraphStateService(_fake_core())
    nodes = {n["id"]: n for n in svc.snapshot()["nodes"]}

    assert nodes["proactive_agent"]["type"] == "agent"
    assert nodes["self_dev"]["type"] == "agent"
    assert nodes["voice_loop"]["type"] == "service"
    assert nodes["game_mode"]["type"] == "service"
    assert nodes["control_service"]["type"] == "service"


def test_new_nodes_state_reflects_enabled_flag(monkeypatch):
    _patch_settings(monkeypatch)
    core = _fake_core(voice_loop_enabled=False)
    core.self_dev.enabled = True
    core.game_mode.enabled = False
    svc = GraphStateService(core)
    nodes = {n["id"]: n for n in svc.snapshot()["nodes"]}

    assert nodes["voice_loop"]["state"] == "idle"
    assert nodes["self_dev"]["state"] == "active"
    assert nodes["game_mode"]["state"] == "idle"


def test_new_nodes_have_edges_to_the_rest_of_the_graph(monkeypatch):
    _patch_settings(monkeypatch)
    svc = GraphStateService(_fake_core())
    edges = svc.snapshot()["edges"]
    edge_pairs = {(e["from"], e["to"]) for e in edges}

    assert ("orchestrator", "proactive_agent") in edge_pairs
    assert ("orchestrator", "self_dev") in edge_pairs
    assert ("orchestrator", "control_service") in edge_pairs
    assert ("control_service", "windows_agent") in edge_pairs


def test_a_broken_node_check_does_not_prevent_the_whole_snapshot(monkeypatch):
    """Regel 4 (_safe()) — hier künstlich kaputt gemacht, indem
    budget_guard.spent_today() wirft."""
    _patch_settings(monkeypatch)
    core = _fake_core()
    core.budget_guard.spent_today.side_effect = RuntimeError("boom")
    svc = GraphStateService(core)
    snapshot = svc.snapshot()  # darf nicht crashen
    assert any(n["id"] == "voice_loop" for n in snapshot["nodes"])
