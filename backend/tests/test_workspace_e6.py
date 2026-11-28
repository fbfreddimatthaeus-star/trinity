"""Workspace im HUD nach Zieldatei Anhang E.6 (2026-11-14): der HUD meldet sich mit workspace_ready an und zeigt
Projektionen in Modulen, nur Typen ohne Fremdinhalt. Bei einem eigenen 3D-Modell wechselt der Workspace angekündigt
ins 3D-Modul. Seit 2026-11-28 ist der Workspace der einzige Empfänger (Ambient Display entfernt)."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.agents.orchestrator import Orchestrator
from backend.services.projection_service import ProjectionService
from backend.tests.test_main import make_core
from backend.tests.test_main_projection import ask

GLB = b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 24


def service(workspace=True, **kwargs):
    sent = []
    return ProjectionService({}, send_fn=lambda m: sent.append(m) or True, has_workspace_fn=lambda: workspace,
                             **kwargs), sent


def client():
    ws = MagicMock()
    ws.send = AsyncMock()
    return ws


def received(ws):
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


# ---- ProjectionService ------------------------------------------------------
def test_connected():
    s, _ = service()
    assert s.display_connected()
    s, _ = service(workspace=False)
    assert not s.display_connected()


def test_broken_workspace_check_counts_as_absent():
    s = ProjectionService({}, has_workspace_fn=MagicMock(side_effect=RuntimeError("weg")))
    assert s.display_connected() is False


def test_own_content_reaches_the_workspace(tmp_path):
    s, sent = service()
    assert s.project("markdown", "# Plan")["content_type"] == "markdown"
    assert s.project("chart", {"mark": "bar", "data": {"values": [{"a": 1}]}})
    model = tmp_path / "auto.glb"
    model.write_bytes(GLB)
    assert s.project("model_3d", str(model))["data"]["format"] == "glb"
    assert [m["content_type"] for m in sent if m["type"] == "projection"] == ["markdown", "chart", "model_3d"]


# ---- Orchestrator -----------------------------------------------------------
def test_orchestrator_names_the_workspace(tmp_path):
    s, _ = service()
    o = Orchestrator(MagicMock(), MagicMock(), MagicMock(), projection_service=s)
    model = tmp_path / "auto.glb"
    model.write_bytes(GLB)
    assert o.handle_project(f"Öffne {model}")["chat"] == "auto.glb liegt im Workspace."
    o.remember_answer("Kurze Antwort.")
    assert o.handle_project("Zeig das auf dem Bildschirm")["chat"] == "Liegt im Workspace."


# ---- TrinityCore (WebSocket) ------------------------------------------------
def test_workspace_ready_registers_and_sends_the_current_state():
    core = make_core()
    core.projection.project("markdown", "# Stand")   # ohne Empfänger: nur gemerkt
    ws = MagicMock()
    replies = ask(core, {"type": "workspace_ready"}, ws)
    assert ws in core._workspace_clients
    assert [r["type"] for r in replies] == ["projection", "projection_queue"]
    assert core.projection.display_connected()
    asyncio.run(core.unregister(ws))
    assert not core._workspace_clients and not core.projection.display_connected()


def test_workspace_can_be_switched_off():
    core = make_core(workspace={"enabled": False})
    ws = MagicMock()
    assert ask(core, {"type": "workspace_ready"}, ws) == []
    assert not core._workspace_clients


def test_projection_reaches_the_workspace_and_drops_dead_windows():
    core = make_core()
    hud, broken, other = client(), client(), client()
    broken.send = AsyncMock(side_effect=ConnectionError("weg"))
    core._workspace_clients |= {hud, broken}
    core.clients |= {hud, broken, other}
    asyncio.run(core._send_display_async({"type": "projection", "content_type": "markdown", "data": "x"}))
    assert [m["type"] for m in received(hud)] == ["projection"]
    other.send.assert_not_called()   # ein Fenster ohne Anmeldung bekommt keine großen Inhalte
    assert broken not in core._workspace_clients


def glb_message(**extra):
    return {"type": "projection", "content_type": "model_3d", "title": "Auto",
            "data": {"format": "glb", "data": "AAAA", "name": "auto.glb"}, "projection_id": "p1", **extra}


def test_own_3d_model_switches_the_workspace_with_an_announcement(monkeypatch):
    events = []
    monkeypatch.setattr("backend.main.self_optimize.log_event", lambda kind, **f: events.append((kind, f)))
    core = make_core()
    hud = client()
    core._workspace_clients.add(hud)
    asyncio.run(core._send_display_async(glb_message()))
    assert received(hud)[1] == {"type": "workspace_module", "module": "3d", "projection_id": "p1",
                                "reason": "Trinity zeigt ein 3D-Modell: Auto"}
    assert events == [("workspace_module", {"module": "3d", "projection_id": "p1"})]


@pytest.mark.parametrize("case", ["no_format", "markdown", "toggle"])
def test_no_switch_when_not_wanted(case):
    core = make_core(workspace={"auto_switch": case != "toggle"})
    hud = client()
    core._workspace_clients.add(hud)
    message = glb_message()
    if case == "no_format":
        message["data"] = {"name": "Elefant"}
    elif case == "markdown":
        message = {"type": "projection", "content_type": "markdown", "data": "x"}
    asyncio.run(core._send_display_async(message))
    assert [m["type"] for m in received(hud)] == ["projection"]
