"""Build-Toolbar (2026-09-23): "Gespeichert vor X Min" braucht echte Daten —
graph_state trägt `saved_at`, und `save_node_position` wird mit
`builder_saved` bestätigt (nur an das anfragende Fenster)."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

from backend.main import TrinityCore
from backend.services import builder_service
from backend.services.builder_service import BuilderService


def fake_core():
    core = MagicMock()
    core.graph_state.snapshot.return_value = {"type": "graph_state", "nodes": [{"id": "a", "label": "A"}], "edges": []}
    return core


def test_saved_at_is_none_before_the_first_save_and_iso_afterwards():
    svc = BuilderService(fake_core())
    assert svc.get_graph()["saved_at"] is None
    assert svc.save_graph({"a": {"x": 1, "y": 2, "z": 3}}) is True
    saved_at = svc.get_graph()["saved_at"]
    assert datetime.fromisoformat(saved_at).tzinfo is not None
    assert svc.saved_at() == saved_at


def make_core():
    core = TrinityCore({
        "local_llm": {"enabled": False}, "anthropic": {"api_key": "sk-ant-DEIN-KEY"},
        "telegram": {"bot_token": ""}, "memory": {"vault_path": ""}, "voice_loop": {"enabled": False},
        "wake_word": {"enabled": False}, "self_dev": {"enabled": False}, "tts": {"engine": "pyttsx3"},
        "onboarding": {"completed": True},
    })
    core.broadcast = MagicMock()
    return core


def send(core, payload):
    ws = MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return [json.loads(c.args[0]) for c in ws.send.call_args_list]


def test_save_node_position_is_confirmed_to_the_sender_only():
    core = make_core()
    replies = send(core, {"type": "save_node_position", "positions": {"n1": {"x": 1, "y": 2, "z": 3}, "n2": {"x": 4, "y": 5}}})
    assert len(replies) == 1
    reply = replies[0]
    assert reply["type"] == "builder_saved" and reply["ok"] is True and reply["count"] == 2
    assert reply["saved_at"] == core.builder_service.saved_at()
    assert json.loads(builder_service.GRAPH_STATE_PATH.read_text(encoding="utf-8"))["positions"]["n1"] == {"x": 1, "y": 2, "z": 3}
    core.broadcast.assert_not_called()


def test_failed_save_is_reported_not_hidden():
    core = make_core()
    core.builder_service.save_graph = MagicMock(return_value=False)
    reply = send(core, {"type": "save_node_position", "positions": {"n1": {"x": 1, "y": 2}}})[0]
    assert reply == {"type": "builder_saved", "ok": False, "count": 1, "saved_at": None}


def test_empty_or_invalid_positions_get_no_reply():
    core = make_core()
    assert send(core, {"type": "save_node_position", "positions": {}}) == []
    assert send(core, {"type": "save_node_position", "positions": "kaputt"}) == []
