"""Linie S, S1.8 — Wirkungs-Rückfrage nach einem Deploy: "Hat es getan, was du wolltest?" (Telegram-Attrappe)."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from backend.agents.self_dev_orchestrator import SelfDevOrchestrator
from backend.services import self_optimize

NOW = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def isolated_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(self_optimize, "INTERACTIONS_PATH", tmp_path / "interactions.json")
    monkeypatch.setattr(self_optimize, "OPTIMIZE_QUEUE_PATH", tmp_path / "optimize_queue.json")


def deployed(suggestion_id="sd-1", hours_ago=25.0, auto=False, **extra):
    entry = {"id": suggestion_id, "status": "deployed", "description": "Pegel-Befehl ergänzen",
             "target_files": ["backend/agents/orchestrator.py"],
             "deploy": {"deployed_at": (NOW - timedelta(hours=hours_ago)).isoformat(), "commit_sha": "abcdef1234567",
                        "auto_approved": auto}, **extra}
    queue = self_optimize._read_optimize_queue() + [entry]
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps(queue), encoding="utf-8")
    return entry


def orchestrator(settings=None, configured=True):
    telegram = MagicMock(configured=configured)
    telegram.send_inline_buttons.return_value = "m-7"
    orch = SelfDevOrchestrator(settings or {"self_dev": {"enabled": True}}, MagicMock(), telegram, MagicMock(),
                               MagicMock(), MagicMock(), MagicMock(), MagicMock())
    return orch, telegram


def callback(data, cid="cb-1"):
    return {"callback_query": {"id": cid, "data": data, "message": {"message_id": 5}}}


def test_asks_once_after_a_day_with_yes_no_buttons():
    deployed()
    orch, telegram = orchestrator()
    assert orch.ask_effect_questions(now=NOW) == 1
    text, buttons = telegram.send_inline_buttons.call_args.args
    assert "Hat es getan, was du wolltest?" in text and "Pegel-Befehl ergänzen" in text and "abcdef12" in text
    assert buttons == [("👍 Ja", "sd:effect:yes:sd-1"), ("👎 Nein", "sd:effect:no:sd-1")]
    entry = self_optimize.get_suggestion_by_id("sd-1")
    assert entry["effect_asked_at"] == NOW.isoformat() and entry["effect_confirmed"] is None
    assert orch.ask_effect_questions(now=NOW + timedelta(hours=1)) == 0          # idempotent
    assert telegram.send_inline_buttons.call_count == 1


def test_not_before_the_waiting_time_and_never_for_canary_deploys():
    deployed("frisch", hours_ago=2)
    deployed("kanarienvogel", hours_ago=48, auto=True)
    orch, telegram = orchestrator()
    assert orch.ask_effect_questions(now=NOW) == 0
    telegram.send_inline_buttons.assert_not_called()


def test_waiting_time_is_configurable():
    deployed(hours_ago=2)
    orch, _ = orchestrator({"self_dev": {"enabled": True, "effect_check_hours": 1}})
    assert orch.ask_effect_questions(now=NOW) == 1


def test_silent_without_telegram_and_retries_later():
    deployed()
    orch, telegram = orchestrator(configured=False)
    assert orch.ask_effect_questions(now=NOW) == 0
    telegram.send_inline_buttons.assert_not_called()
    orch, telegram = orchestrator()
    telegram.send_inline_buttons.return_value = None                              # Telegram gerade nicht erreichbar
    assert orch.ask_effect_questions(now=NOW) == 0
    assert "effect_asked_at" not in self_optimize.get_suggestion_by_id("sd-1")


def test_answer_is_stored_once_and_only_the_first_counts():
    deployed(effect_asked_at=NOW.isoformat(), effect_message_id="m-7", effect_confirmed=None)
    orch, telegram = orchestrator()
    orch.handle_telegram_update(callback("sd:effect:yes:sd-1"))
    entry = self_optimize.get_suggestion_by_id("sd-1")
    assert entry["effect_confirmed"] is True and entry["confirmed_at"]
    telegram.clear_approval_buttons.assert_called_once_with("m-7")
    telegram.answer_callback_query.assert_called_with("cb-1", "Notiert, danke.")
    orch.handle_telegram_update(callback("sd:effect:no:sd-1", cid="cb-2"))     # doppelt/später geklickt
    assert self_optimize.get_suggestion_by_id("sd-1")["effect_confirmed"] is True
    telegram.answer_callback_query.assert_called_with("cb-2", "Schon notiert.")


def test_effect_answer_never_reaches_the_approval_flow():
    deployed(effect_asked_at=NOW.isoformat(), effect_confirmed=None)
    orch, telegram = orchestrator()
    orch.handle_decision = MagicMock()
    orch.handle_telegram_update(callback("sd:effect:no:sd-1"))
    orch.handle_decision.assert_not_called()
    assert self_optimize.get_suggestion_by_id("sd-1")["effect_confirmed"] is False


def test_answer_without_a_question_changes_nothing():
    deployed()
    orch, _ = orchestrator()
    assert orch.handle_effect_callback(callback("sd:effect:yes:sd-1")) is True
    assert "effect_confirmed" not in self_optimize.get_suggestion_by_id("sd-1")
    assert orch.handle_effect_callback(callback("sd:approve:sd-1")) is False
    assert orch.handle_effect_callback({"message": {"text": "hallo"}}) is False


def test_effect_summary_is_the_real_effect_metric():
    deployed("a", effect_asked_at="x", effect_confirmed=True)
    deployed("b", effect_asked_at="x", effect_confirmed=False)
    deployed("c", effect_asked_at="x", effect_confirmed=None)
    deployed("d")
    deployed("kanarienvogel", auto=True)
    assert SelfDevOrchestrator.effect_summary() == {"deployed": 4, "asked": 3, "yes": 1, "no": 1, "open": 1}


def test_the_ten_minute_sweep_also_asks_for_the_effect(monkeypatch):
    from backend import main as main_module

    core = MagicMock()
    core.self_dev.enabled = True

    class Stop(Exception):
        pass

    async def stop_sleep(_seconds):
        raise Stop

    monkeypatch.setattr(main_module.asyncio, "sleep", stop_sleep)
    with pytest.raises(Stop):
        asyncio.run(main_module._self_dev_expiry_loop(core))
    core.self_dev.expire_stale_approvals.assert_called_once()
    core.self_dev.ask_effect_questions.assert_called_once()
