"""Entwicklermodus (Zieldatei 6.4, Regel ②, 2026-11-10): ohne ihn ändert die Selbstentwicklung den Kern nie."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.services import config, dev_mode, self_optimize
from backend.tests.test_main_panels import ask, make_core
from backend.tests.test_self_dev_orchestrator import make_orchestrator, make_suggestion

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


def test_only_the_fixed_sentence_and_a_fixed_duration_switch_it_on():
    assert dev_mode.enable_patch("ja", 60, NOW)[0] is None
    assert dev_mode.SENTENCE in dev_mode.enable_patch("ich erlaube trinity änderungen am kern", 60, NOW)[1]
    assert dev_mode.enable_patch(dev_mode.SENTENCE, 9999, NOW)[0] is None
    patch, message = dev_mode.enable_patch(f"  {dev_mode.SENTENCE}. ", 30, NOW)     # Leerzeichen und Punkt egal
    assert patch["dev_mode"]["until"] == (NOW + timedelta(minutes=30)).isoformat() and "bis" in message
    assert dev_mode.disable_patch() == {"dev_mode": {"until": None}}


def test_it_ends_by_itself_after_the_period():
    settings = dev_mode.enable_patch(dev_mode.SENTENCE, 60, NOW)[0]
    assert dev_mode.active(settings, NOW + timedelta(minutes=59))
    assert not dev_mode.active(settings, NOW + timedelta(minutes=60))
    info = dev_mode.info(settings, NOW + timedelta(minutes=20))
    assert info["active"] and info["minutes_left"] == 40 and info["sentence"] == dev_mode.SENTENCE
    assert not dev_mode.info(settings, NOW + timedelta(hours=2))["active"]
    for broken in ({}, {"dev_mode": {"until": None}}, {"dev_mode": {"until": "morgen"}},
                   {"dev_mode": {"until": "2999-01-01T00:00:00"}}):          # ohne Zeitzone gilt nicht
        assert not dev_mode.active(broken, NOW), broken


def test_trinity_may_never_change_the_switch_itself():
    assert "backend/services/dev_mode.py" in self_optimize.SELF_DEV_PROTECTED_PATHS
    assert "config/settings.json" in self_optimize.SELF_DEV_PROTECTED_PATHS


def test_without_dev_mode_a_core_change_stops_before_any_worktree_or_codegen():
    make_suggestion()
    orch, telegram, code_gen, _, git_ws, broadcast, _ = make_orchestrator()
    orch._settings["dev_mode"] = {"until": None}
    orch._run_pipeline("sd-test-1")
    entry = self_optimize.get_suggestion_by_id("sd-test-1")
    assert entry["status"] == "needs_dev_mode"
    git_ws.create_worktree.assert_not_called()
    code_gen.generate_patch.assert_not_called()
    assert "Entwicklermodus" in telegram.send_message_sync.call_args.args[0]
    assert "Entwicklermodus" in broadcast.call_args.args[0]["text"]


def test_an_approval_after_the_period_is_not_deployed():
    make_suggestion(status="awaiting_approval", approval={"telegram_message_id": "m-1"})
    orch, telegram, _, _, git_ws, _, restart = make_orchestrator()
    orch._settings["dev_mode"] = {"until": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}
    orch.handle_decision("sd-test-1", "approve")
    assert self_optimize.get_suggestion_by_id("sd-test-1")["status"] == "needs_dev_mode"
    git_ws.deploy_target_files.assert_not_called()
    restart.assert_not_called()
    git_ws.discard_worktree.assert_called_once_with("sd-test-1")


def test_hud_switches_it_on_and_off_and_the_pipeline_sees_it_without_restart():
    core = make_core()
    assert ask(core, {"type": "dev_mode_get"})[0]["active"] is False
    wrong = ask(core, {"type": "dev_mode_enable", "sentence": "mach mal", "minutes": 60})[0]
    assert wrong["type"] == "dev_mode_result" and wrong["ok"] is False
    assert not dev_mode.active(core.self_dev._settings)
    ok = ask(core, {"type": "dev_mode_enable", "sentence": dev_mode.SENTENCE, "minutes": 60})[0]
    assert ok["ok"] is True
    assert dev_mode.active(core.self_dev._settings)            # dasselbe Dict wie TrinityCore
    saved = json.loads(Path(config.SETTINGS_PATH).read_text(encoding="utf-8"))
    assert dev_mode.active(saved)
    assert ask(core, {"type": "dev_mode_disable"})[0]["ok"] is True
    assert not dev_mode.active(core.self_dev._settings)
    # der allgemeine Settings-Weg kann den Modus nicht setzen
    reply = ask(core, {"type": "settings_update", "key": "dev_mode.until", "value": "2999-01-01T00:00:00+00:00"})[0]
    assert reply["ok"] is False
