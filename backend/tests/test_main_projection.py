"""Builder Projection System in TrinityCore (2026-10-29): Display-Anmeldung, WS-Nachrichten, automatische
Projektion nach einem Zug — und ein Ende-zu-Ende-Test über einen echten WebSocket-Server."""
from __future__ import annotations

import asyncio
import json
import socket
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import backend.main as main_module
from backend.agents.learn_agent import LearnAgent
from backend.tests.test_main import make_core


def ask(core, payload, ws=None):
    ws = ws or MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


def test_core_builds_projection_and_sketch_services_and_wires_them():
    core = make_core()
    assert core.orchestrator.projection_service is core.projection
    assert core.orchestrator.sketch_service is core.sketch
    assert core.learn_agent.projection is core.projection
    assert core.orchestrator.weather_service is core.weather
    assert core.projection.display_connected() is False


def test_display_ready_registers_the_window_and_sends_the_current_state():
    core = make_core()
    core.projection.project("markdown", "# Stand")
    ws = MagicMock()
    replies = ask(core, {"type": "display_ready"}, ws)
    assert ws in core._display_clients and core.projection.display_connected()
    assert [r["type"] for r in replies] == ["projection", "projection_queue"]
    assert replies[0]["data"] == "# Stand"
    asyncio.run(core.unregister(ws))
    assert not core._display_clients


def test_projections_only_reach_display_windows():
    core = make_core()
    display, broken, hud = MagicMock(), MagicMock(), MagicMock()
    display.send, hud.send = AsyncMock(), AsyncMock()
    broken.send = AsyncMock(side_effect=ConnectionError("weg"))
    core.clients |= {display, broken, hud}
    core._display_clients |= {display, broken}
    asyncio.run(core._send_display_async({"type": "projection", "content_type": "markdown", "data": "x"}))
    assert json.loads(display.send.call_args.args[0])["type"] == "projection"
    hud.send.assert_not_called()
    assert broken not in core._display_clients
    assert core.broadcast_display({"type": "projection"}) is False     # ohne Event-Loop: nichts


def test_project_node_needs_a_display_and_reports_problems():
    core = make_core()
    assert ask(core, {"type": "project_node", "node_id": "tts_service"}) == [
        {"type": "projection_error", "message": "Das Display läuft gerade nicht."}]
    ws = MagicMock()
    core._display_clients.add(ws)
    core.projection.project_node = MagicMock(return_value=None)
    core.projection.last_error = "not_allowed"
    replies = ask(core, {"type": "project_node", "node_id": "", "node_type": "file", "node_path": "config/settings.json"},
                  ws)
    assert replies == [{"type": "projection_error", "message": "Das zeige ich nicht auf dem Display."}]
    assert core.projection.project_node.call_args.args == ("", "file", "config/settings.json", "")
    core.projection.project_node = MagicMock(return_value={"type": "projection"})
    assert ask(core, {"type": "project_node", "node_id": "tts_service", "node_type": "service"}, ws) == []
    assert ask(core, {"type": "project_node"}, ws) == []


def test_queue_controls_from_the_display():
    core = make_core()
    core.projection.project("markdown", "eins")
    second = core.projection.queue_projection("markdown", "zwei")
    third = core.projection.queue_projection("markdown", "drei")
    ask(core, {"type": "projection_next"})
    assert core.projection.current() == second
    ask(core, {"type": "projection_remove", "projection_id": third["projection_id"]})
    assert core.projection.get_queue() == []
    core.projection.queue_projection("markdown", "vier")
    ask(core, {"type": "projection_clear"})
    assert core.projection.current() is None and core.projection.get_queue() == []


def test_projection_nodes_lists_graph_files_and_vault(tmp_path):
    (tmp_path / "Projekte").mkdir()
    (tmp_path / "Projekte" / "plan.md").write_text("# Plan", encoding="utf-8")
    core = make_core(memory={"vault_path": str(tmp_path)})
    core.graph_state.snapshot = MagicMock(return_value={"nodes": [
        {"id": "tts_service", "bucket": "SERVICES", "type": "service", "label": "TTSService", "state": "active"}]})
    groups = {g["name"]: g["nodes"] for g in ask(core, {"type": "projection_nodes"})[0]["groups"]}
    assert groups["SERVICES"] == [{"id": "tts_service", "label": "TTSService", "node_type": "service",
                                   "state": "active"}]
    files = {n["path"] for n in groups["DATEIEN"]}
    assert "backend/services/projection_service.py" in files and "backend/agents/orchestrator.py" in files
    assert all(not p.split("/")[-1].startswith("_") for p in files)
    vault_ids = [n["id"] for n in groups["VAULT"]]
    assert vault_ids[:2] == ["vault_root", "vault:Projekte"] and "vault:Projekte/plan.md" in vault_ids


def test_image_gen_result_is_projected_and_remembered():
    core = make_core()
    image = MagicMock(data_url="data:image/png;base64,abc", prompt="ein Fuchs", path="outputs/images/x.png")
    core.orchestrator.handle_image_gen = MagicMock(return_value={"chat": "Bild erzeugt.", "speech": "Fertig.",
                                                                 "image": image})
    core.projection.project = MagicMock(return_value={"data": "data:image/png;base64,xyz"})
    core.broadcast = MagicMock()
    core.process_turn("Mal mir einen Fuchs.")
    assert core.projection.project.call_args.args == ("image", "outputs/images/x.png")
    assert core.projection.project.call_args.kwargs["title"] == "ein Fuchs"
    assert core.orchestrator.last_image == "data:image/png;base64,xyz"
    assert not [c for c in core.broadcast.call_args_list if c.args[0].get("type") == "stage"]


def _run_after_turn(core, *args, **kwargs):
    before = set(threading.enumerate())
    core._after_turn(*args, **kwargs)
    for thread in set(threading.enumerate()) - before:
        thread.join(5)
        assert thread.name == "projection-auto"


def test_after_turn_remembers_the_answer_and_projects_in_the_background():
    core = make_core()
    core.orchestrator._auto_project = AsyncMock(return_value=["chart"])
    _run_after_turn(core, "Wie viele?", "chat", {"reply": "| a | 1 |"})
    assert core.orchestrator.last_answer == "| a | 1 |"
    core.orchestrator._auto_project.assert_not_called()               # kein Display -> nichts

    core._display_clients.add(MagicMock())
    _run_after_turn(core, "Wie viele?", "chat", {"reply": "Antwort"})
    args = core.orchestrator._auto_project.call_args.args
    assert args[0] == "Antwort" and args[1]["user_text"] == "Wie viele?" and args[1]["source"] == "chat"

    core.orchestrator._auto_project.reset_mock()
    for intent in ("project", "stage", "windows", "image_gen", "remember"):
        _run_after_turn(core, "x", intent, {"reply": "Antwort"})
    core.orchestrator._auto_project.assert_not_called()
    _run_after_turn(core, "", "file", {"reply": "Zusammenfassung"}, source="file",
                    attachments=[{"name": "hund.png", "data": "QUJD"}, {"name": "brief.pdf", "data": "UERG"}])
    context = core.orchestrator._auto_project.call_args.args[1]
    assert context["images"] == ["QUJD"] and context["file_name"] == "hund.png" and context["source"] == "file"


def test_after_turn_respects_projection_auto_false():
    core = make_core(projection={"auto": False})
    core._display_clients.add(MagicMock())
    core.orchestrator._auto_project = AsyncMock()
    _run_after_turn(core, "x", "chat", {"reply": "Antwort"})
    core.orchestrator._auto_project.assert_not_called()


def test_finished_learn_session_projects_overview_and_statistics(tmp_path):
    (tmp_path / "rust").mkdir()
    (tmp_path / "rust" / "overview.md").write_text("# Rust\n\nÜberblick", encoding="utf-8")
    projection = MagicMock(enabled=True, auto=True)
    projection.display_connected.return_value = True
    agent = SimpleNamespace(projection=projection, _skill_dir=lambda slug: tmp_path / slug)
    metadata = {"slug": "rust", "sources_count": 5, "tokens": {"input": 1200, "output": 300, "llm_calls": 7},
                "subtopics": [{"name": "Ownership", "sources": 3}, {"name": "Traits", "sources": 2}]}
    LearnAgent._project_skill(agent, "Rust", metadata)
    markdown = projection.project.call_args
    assert markdown.args[:2] == ("markdown", "# Rust\n\nÜberblick") and markdown.kwargs["title"] == "Gelernt: Rust"
    assert markdown.kwargs["caption"] == "2 Unterthemen · 5 Quellen · 1200 + 300 Token · 7 Modellaufrufe"
    chart = projection.queue_projection.call_args
    assert chart.args[0] == "chart"
    assert [r["value"] for r in chart.args[1]["data"]["values"]] == [3.0, 2.0]
    projection.display_connected.return_value = False
    projection.reset_mock()
    LearnAgent._project_skill(agent, "Rust", metadata)
    projection.project.assert_not_called()


# ----------------------------------------------------------------------------
# Ende-zu-Ende: echter WebSocket-Server, echter Produktions-Handler, echte Projektion
# ----------------------------------------------------------------------------
def test_projection_over_a_real_websocket_chart_and_markdown():
    import websockets

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    core = make_core()

    async def collect(ws, until_type, seconds=8.0):
        seen = []
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        while loop.time() < deadline:
            try:
                message = json.loads(await asyncio.wait_for(ws.recv(), timeout=deadline - loop.time()))
            except asyncio.TimeoutError:
                break
            seen.append(message)
            if message.get("type") == until_type:
                break
        return seen

    async def drain(ws, seconds=0.5):
        seen = []
        try:
            while True:
                seen.append(json.loads(await asyncio.wait_for(ws.recv(), timeout=seconds)))
        except asyncio.TimeoutError:
            return seen

    async def scenario():
        loop = asyncio.get_running_loop()
        core.bind_event_loop(loop)
        headers = {"Origin": "file://"}
        async with websockets.serve(lambda ws: main_module._ws_handler(core, ws), "localhost", port,
                                    origins=main_module.WS_ALLOWED_ORIGINS):
            async with websockets.connect(f"ws://localhost:{port}", additional_headers=headers) as display, \
                    websockets.connect(f"ws://localhost:{port}", additional_headers=headers) as hud:
                await display.send(json.dumps({"type": "display_ready"}))
                await collect(display, "projection_queue")
                await drain(hud)

                # 1) Balkendiagramm mit drei Werten — über den echten Zug (Intent project, kein Modell nötig)
                result = await loop.run_in_executor(None, core.process_turn, "Visualisiere Äpfel 3, Birnen 5, Kirschen 7")
                chart = [m for m in await collect(display, "projection") if m.get("type") == "projection"]

                # 2) Markdown — „zeig das auf dem Bildschirm“ nach einer Antwort
                core.orchestrator.remember_answer("# Wochenplan\n\n- Montag: Sport\n- Dienstag: Lesen")
                await loop.run_in_executor(None, core.process_turn, "Zeig das auf dem Bildschirm")
                markdown = [m for m in await collect(display, "projection") if m.get("type") == "projection"]
                hud_seen = await drain(hud)

                # ein neu verbundenes Display bekommt den aktuellen Stand
                async with websockets.connect(f"ws://localhost:{port}", additional_headers=headers) as late:
                    await late.send(json.dumps({"type": "display_ready"}))
                    late_seen = await collect(late, "projection_queue")
        return result, chart, markdown, hud_seen, late_seen

    result, chart, markdown, hud_seen, late_seen = asyncio.run(scenario())
    assert result["reply"] == "Hier ist das Diagramm." and result["source"] == "orchestrator"
    assert len(chart) == 1 and chart[0]["content_type"] == "chart"
    spec = chart[0]["data"]
    assert spec["mark"]["type"] == "bar"
    assert [(r["label"], r["value"]) for r in spec["data"]["values"]] == [("Äpfel", 3.0), ("Birnen", 5.0),
                                                                          ("Kirschen", 7.0)]
    assert len(markdown) == 1 and markdown[0]["content_type"] == "markdown"
    assert markdown[0]["data"].startswith("# Wochenplan")
    assert not [m for m in hud_seen if m.get("type", "").startswith("projection")]   # HUD bekommt keine Projektion
    assert [m.get("type") for m in hud_seen].count("message") >= 2                   # aber die Chat-Nachrichten
    assert [m["type"] for m in late_seen if m["type"].startswith("projection")] == ["projection", "projection_queue"]
    assert late_seen[-2]["projection_id"] == markdown[0]["projection_id"]
