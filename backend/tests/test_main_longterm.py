"""TrinityCore-Verdrahtung der Langzeit-Ziele (2026-09-25): Intent-Prüfung im
Turn, Routing-Meta + turn_id im Interaktions-Log, 👍/👎, WS-Handler für das
Ziele-Panel und Fugu/Colibri, Telegram-Weiche, Leerlauf-Erkennung."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

from backend import main as main_module
from backend.main import PANEL_SETTINGS, PANEL_WS_HANDLERS, TrinityCore
from backend.services import config, self_optimize
from backend.services.decisions import IntentDecision, RoutingDecision, GoalPlan


def make_core(tmp_path=None, **overrides):
    vault = str(tmp_path / "vault") if tmp_path else str(Path(config.SETTINGS_PATH).parent / "kein-vault")
    settings = {
        "local_llm": {"enabled": False},
        "anthropic": {"api_key": "sk-ant-DEIN-KEY"},
        "telegram": {"bot_token": "", "chat_id": "", "allowed_user_id": ""},
        "memory": {"vault_path": vault},
        "voice_loop": {"enabled": False},
        "wake_word": {"enabled": False},
        "self_dev": {"enabled": False},
        "tts": {"engine": "pyttsx3"},
        "onboarding": {"completed": True},
    }
    settings.update(overrides)
    core = TrinityCore(settings)
    core._speak_with_interrupt = MagicMock(return_value=True)
    core.wake_word = MagicMock()
    core.broadcast = MagicMock()
    return core


def ask(core, payload):
    ws = MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


def test_services_are_wired_into_router_and_orchestrator():
    core = make_core()
    assert core.router.colibri is core.colibri and core.router.fugu is core.fugu_router
    assert core.orchestrator.decision_engine is core.decision_engine
    assert core.orchestrator.goal_agent is core.goal_agent and core.orchestrator.fugu is core.fugu
    assert core.proactive_agent.goal_agent is core.goal_agent
    assert core.colibri.enabled is False and core.fugu_router.mode == "shadow"   # sichere Standardwerte
    for msg_type, method in PANEL_WS_HANDLERS.items():
        assert callable(getattr(core, method, None)), f"{msg_type} -> {method} fehlt"


# ---------------------------------------------------------------------------
# Turn-Pfad
# ---------------------------------------------------------------------------
def test_process_turn_asks_jev_before_running_a_keyword_intent(monkeypatch):
    core = make_core()
    core.orchestrator.verify_intent = MagicMock(return_value=IntentDecision(intent="chat", overridden_from="builder"))
    core.handle_user_text = MagicMock(return_value={"text": "Klar, so geht das.", "source": "ollama-qwen2.5:14b"})
    core.two_stage_enabled = False
    core._take_answer_meta = MagicMock(return_value={})
    text = "Du musst die Infrastruktur um die API Keys ein bisschen verändern, damit Gemini auch geht, oder?"
    assert main_module.classify_intent(text) == "chat"          # schon am Wortanfang-Fix gescheitert …
    result = core.process_turn("Zeig mir bitte wie der Builder intern aufgebaut ist und warum er so lange lädt")
    core.orchestrator.verify_intent.assert_called_once()
    assert result["reply"] == "Klar, so geht das."                # … und hier von Jev zum Chat gemacht


def test_process_turn_survives_a_broken_intent_check():
    core = make_core()
    core.orchestrator.verify_intent = MagicMock(side_effect=RuntimeError("kaputt"))
    core.orchestrator.handle_builder = MagicMock(return_value={"chat": "Öffne den Builder.", "speech": "x", "action": "open"})
    assert core.process_turn("Öffne den Builder.")["reply"] == "Öffne den Builder."


def test_handle_user_text_logs_the_routing_decision_and_a_turn_id():
    core = make_core(ui={"feedback_buttons": True})
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Antwort", "source": "ollama-qwen2.5:14b"}
    core.router.skill_context_for.return_value = None
    core.router.last_decision.return_value = RoutingDecision(task_type="default", model="qwen2.5:14b",
                                                              outcome_source="ollama-qwen2.5:14b", latency_ms=1234)
    core.memory.get_context = MagicMock(return_value={"combined": "ctx"})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    core.handle_user_text("Hallo", task_type="default")
    entry = [e for e in self_optimize._read_interactions() if e.get("type") == "interaction"][-1]
    assert entry["meta"]["routing"]["model"] == "qwen2.5:14b" and entry["meta"]["routing"]["latency_ms"] == 1234
    turn_id = entry["meta"]["turn_id"]
    assert core._take_answer_meta()["turn_id"] == turn_id


def test_handle_user_text_without_feedback_buttons_has_no_turn_id_and_tolerates_mock_routers():
    core = make_core()
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Antwort", "source": "ollama-qwen2.5:14b"}
    core.router.skill_context_for.return_value = None
    core.memory.get_context = MagicMock(return_value={"combined": "ctx"})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    core.handle_user_text("Hallo")                             # last_decision() ist hier ein MagicMock
    entry = [e for e in self_optimize._read_interactions() if e.get("type") == "interaction"][-1]
    assert entry["meta"] == {}


def test_turn_id_is_a_permitted_message_field():
    core = make_core()
    core._broadcast_trinity_message("Hi", meta={"turn_id": "abc123def456", "geheim": 1})
    assert core.broadcast.call_args.args[0] == {"type": "message", "role": "trinity", "text": "Hi", "turn_id": "abc123def456"}


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------
def test_feedback_is_logged_and_validated():
    core = make_core()
    reply = ask(core, {"type": "feedback", "turn_id": "abc123def456", "rating": "down"})[0]
    assert reply == {"type": "feedback_saved", "turn_id": "abc123def456", "rating": "down", "ok": True}
    events = [e for e in self_optimize._read_interactions() if e.get("type") == "feedback"]
    assert events[-1]["turn_id"] == "abc123def456" and events[-1]["rating"] == "down"
    for bad in ({"turn_id": "../x", "rating": "up"}, {"turn_id": "abc123def456", "rating": "meh"}, {"rating": "up"}):
        assert ask(core, {"type": "feedback", **bad})[0]["ok"] is False


# ---------------------------------------------------------------------------
# Ziele-Panel
# ---------------------------------------------------------------------------
def test_goal_panel_round_trip(tmp_path):
    (tmp_path / "vault").mkdir()
    core = make_core(tmp_path)
    core.decision_engine.structured = MagicMock(side_effect=lambda cls, *a, **k: GoalPlan(
        title="Spanisch B1", goal_type="personal", milestones=["A2 abschließen", "B1-Kurs"]) if cls is GoalPlan else None)
    replies = ask(core, {"type": "goal_create", "text": "Bis Juni Spanisch B1 sprechen", "goal_type": "personal"})
    assert replies[0]["type"] == "goal_result" and replies[0]["ok"] is True
    info = replies[1]
    assert info["type"] == "goals_info" and info["goals"][0]["title"] == "Spanisch B1"
    goal = info["goals"][0]
    milestone = goal["milestones"][0]
    replies = ask(core, {"type": "goal_milestone", "slug": goal["slug"], "milestone_id": milestone["id"], "done": True})
    assert replies[1]["goals"][0]["milestones"][0]["done"] is True
    replies = ask(core, {"type": "goal_add_milestone", "slug": goal["slug"], "title": "Tandempartner finden"})
    assert replies[1]["goals"][0]["milestones"][-1]["title"] == "Tandempartner finden"
    replies = ask(core, {"type": "goal_status", "slug": goal["slug"], "status": "paused"})
    assert replies[1]["goals"][0]["status"] == "paused"
    assert ask(core, {"type": "goal_status", "slug": goal["slug"], "status": "gelöscht"})[0]["ok"] is False
    assert ask(core, {"type": "goal_decide", "approve": True})[0]["ok"] is False   # kein offener Vorschlag


def test_goal_handlers_with_bad_input_do_not_crash():
    core = make_core()
    for payload in ({"type": "goal_create", "text": 5}, {"type": "goal_milestone"}, {"type": "goal_task", "slug": None},
                    {"type": "goal_review", "slug": ["x"]}, {"type": "goal_decide", "proposal_id": {}}):
        replies = ask(core, payload)
        assert replies and replies[0]["type"] in ("goal_result", "panel_error")


# ---------------------------------------------------------------------------
# Fugu / Colibri im Models-Panel
# ---------------------------------------------------------------------------
def test_fugu_status_train_and_mode(monkeypatch):
    core = make_core()
    self_optimize.log_interaction("Warum ist der Himmel blau", "Streuung.", intent="reasoning", source="ollama-deepseek-r1:14b")
    info = ask(core, {"type": "fugu_train"})[0]
    assert info["type"] == "fugu_info" and info["router"]["samples"] == 1
    assert info["colibri"]["enabled"] is False and info["coordinator"]["roles"]["thinker"] == config.DEFAULT_FALLBACK_MODEL
    replies = ask(core, {"type": "fugu_set_mode", "mode": "active"})
    assert replies[0] == {"type": "fugu_mode_saved", "ok": True, "mode": "active"}
    assert core.fugu_router.mode == "active"
    assert json.loads(Path(config.SETTINGS_PATH).read_text(encoding="utf-8"))["fugu"]["router_mode"] == "active"
    assert ask(core, {"type": "fugu_set_mode", "mode": "turbo"})[0]["ok"] is False


def test_colibri_test_without_colibri_is_honest():
    reply = ask(make_core(), {"type": "colibri_test"})[0]
    assert reply["type"] == "colibri_test_result" and reply["ok"] is False and "deaktiviert" in reply["message"]


def test_new_panel_settings_apply_live():
    core = make_core()
    for key, attr_owner, attr in (("jev.enabled", core.decision_engine, "enabled"),
                                  ("goal_engine.enabled", core.goal_agent, "enabled"),
                                  ("fugu.background_eval.enabled", core.fugu, "bg_enabled"),
                                  ("ui.feedback_buttons", core, "feedback_buttons")):
        assert key in PANEL_SETTINGS
        reply = ask(core, {"type": "settings_update", "key": key, "value": not getattr(attr_owner, attr)})[0]
        assert reply["ok"] is True
        assert getattr(attr_owner, attr) == reply["value"]


# ---------------------------------------------------------------------------
# Telegram-Weiche + Leerlauf
# ---------------------------------------------------------------------------
def test_telegram_updates_go_to_the_goal_engine_first_then_self_dev():
    core = make_core()
    core.goal_agent.handle_telegram_update = MagicMock(return_value=True)
    core.self_dev.handle_telegram_update = MagicMock()
    core._handle_telegram_update({"callback_query": {"data": "goal:approve:p-1"}})
    core.self_dev.handle_telegram_update.assert_not_called()
    core.goal_agent.handle_telegram_update = MagicMock(return_value=False)
    core._handle_telegram_update({"callback_query": {"data": "sd:approve:x"}})
    core.self_dev.handle_telegram_update.assert_called_once()
    core.goal_agent.handle_telegram_update = MagicMock(side_effect=RuntimeError("kaputt"))
    core._handle_telegram_update({"callback_query": {"data": "sd:reject:x"}})
    assert core.self_dev.handle_telegram_update.call_count == 2


def test_is_idle_respects_turns_game_mode_jobs_and_recent_activity():
    core = make_core()
    core.state = "idle"
    assert core.is_idle() is True
    core.state = "thinking"
    assert core.is_idle() is False
    core.state = "listening"
    core._game_mode_active.set()
    assert core.is_idle() is False
    core._game_mode_active.clear()
    core.fugu.job = {"id": "x"}
    assert core.is_idle() is False
    core.fugu.job = None
    self_optimize.log_interaction("gerade eben", "ok")
    assert core.is_idle(min_idle_minutes=5) is False and core.is_idle() is True


def test_background_loops_run_one_round_without_crashing(monkeypatch):
    core = make_core()
    core.goal_agent.run_due_reviews = MagicMock(return_value=[])
    core.fugu_router.train = MagicMock()
    core.fugu.maybe_background_eval = MagicMock()
    core.colibri.maybe_stop_idle = MagicMock()

    async def one_round(coro_fn):
        task = asyncio.create_task(coro_fn(core, interval_seconds=3600, first_delay=0))
        await asyncio.sleep(0.2)
        task.cancel()

    asyncio.run(one_round(main_module._goal_engine_loop))
    asyncio.run(one_round(main_module._fugu_loop))
    core.goal_agent.run_due_reviews.assert_called_once()
    core.fugu_router.train.assert_called_once()
    core.fugu.maybe_background_eval.assert_called_once_with(core.background_idle)   # 11.6: nicht im Standby
    core.colibri.maybe_stop_idle.assert_called_once()
