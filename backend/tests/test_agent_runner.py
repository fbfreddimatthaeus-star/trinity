"""Eigene Agenten auf Knopfdruck und zeitgesteuert (27.3, 28.1, Schritt 20): ein Lauf ist eine Aufgabe, die Policy
Engine entscheidet mit dem Vertrag, eine Freigabe gilt nur nach „ja“ und nur für diesen Aufruf, die Cloud nur durch
die Datenschleuse."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from backend.services import agent_registry as ar
from backend.services import policy_engine as pe
from backend.services.agent_runner import AgentRunner
from backend.services.cloud_llm_service import CloudLLMService
from backend.services.task_manager import TaskManager

LOCAL = "ollama/qwen2.5:7b"
CLOUD = "openrouter/x:free"
MONDAY = datetime(2026, 11, 16, 7, 0)       # ein Montag


@pytest.fixture(autouse=True)
def no_live_settings(monkeypatch):
    monkeypatch.setattr(ar, "_settings_source", None)      # nie die echte settings.json


def agent(**extra):
    base = {"id": "leser", "name": "Leser", "status": "active", "levels": ["read"], "models": [LOCAL],
            "goal": "Fasse den Text zusammen.", "retries": 0}
    return {**base, **extra}


def settings(*agents, **extra):
    return {"agents": {"enabled": True, "custom": list(agents) or [agent()]}, **extra}


def runner(config, local=None, cloud=None, manager=None):
    manager = manager or TaskManager(log_fn=lambda *a, **k: None)
    local = local or SimpleNamespace(ask=MagicMock(return_value="Kurz gesagt: alles gut."))
    cloud = cloud or SimpleNamespace(is_usable=lambda provider: False, call_sync=MagicMock())
    return AgentRunner(lambda: config, manager, local, cloud, log_fn=lambda *a, **k: None), manager, local


def finish(manager, task_id):
    status = manager.wait(task_id, timeout=10)
    assert status is not None and not status.active
    return status


def wait_for(predicate, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def audit_lines():
    path = Path(pe.AUDIT_PATH)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] \
        if path.exists() else []


def test_a_local_agent_runs_as_a_task_and_keeps_its_result():
    run, manager, local = runner(settings())
    task_id, message = run.start("leser", "Bitte kurz.")
    assert task_id and "läuft" in message
    status = finish(manager, task_id)
    assert status.status == "completed" and status.task_type == "agent"
    assert local.ask.call_args.args[0] == "qwen2.5:7b" and local.ask.call_args.kwargs["task_type"] == "agent"
    assert local.ask.call_args.args[2] == [{"role": "user", "content": "Bitte kurz."}]
    assert "Fasse den Text zusammen." in local.ask.call_args.args[1]
    assert wait_for(lambda: run.runs().get("leser", {}).get("text") == "Kurz gesagt: alles gut.")
    assert run.runs()["leser"]["model"] == LOCAL and run.runs()["leser"]["origin"] == "Knopfdruck"
    entry = [e for e in audit_lines() if e.get("action") == "model.local"][-1]
    assert entry["actor"] == "agent:leser" and entry["decision"] == "allow" and entry["resource"] == LOCAL


def test_without_input_the_goal_is_the_task():
    run, manager, local = runner(settings())
    finish(manager, run.start("leser")[0])
    assert local.ask.call_args.args[2][0]["content"] == "Fasse den Text zusammen."


@pytest.mark.parametrize("config, expected", [
    (settings(agent(status="paused")), "nicht aktiv"),
    (settings(agent(models=[])), "kein Modell"),
    (settings(agent(models=["ollama/riesig:70b"])), "kein Modell"),          # nur LOCAL_MODELS
    ({"agents": {"enabled": True, "runs_enabled": False, "custom": [agent()]}}, "runs_enabled"),
    ({"agents": {"enabled": False, "custom": [agent()]}}, "runs_enabled"),
])
def test_a_run_needs_an_active_agent_with_a_model_and_switched_on_runs(config, expected):
    run, _manager, local = runner(config)
    task_id, message = run.start("leser")
    assert task_id is None and expected in message
    local.ask.assert_not_called()


def test_builtin_and_unknown_agents_do_not_run_here():
    run, _manager, _local = runner(settings())
    assert run.start("research") == (None, "Eingebaute Agenten laufen über ihre eigene Funktion.")
    assert run.start("gibtsnicht") == (None, "Diesen Agenten gibt es nicht.")


def test_nothing_runs_while_trinity_is_halted():
    run, manager, local = runner(settings())
    manager.halt()
    task_id, message = run.start("leser")
    assert task_id is None and "angehalten" in message
    local.ask.assert_not_called()


def test_one_run_per_agent():
    release = threading.Event()

    def slow(*_args, **_kwargs):
        release.wait(5)
        return "fertig"

    run, manager, _local = runner(settings(), local=SimpleNamespace(ask=slow))
    first, _ = run.start("leser")
    assert wait_for(lambda: manager.get_status(first).status == "running")
    second, message = run.start("leser")
    assert second is None and "läuft schon" in message
    release.set()
    assert finish(manager, first).status == "completed"


def test_cancel_ends_as_cancelled_not_as_failure():
    def until_cancelled(*_args, cancel=None, **_kwargs):
        assert wait_for(cancel, timeout=5)
        return ""

    run, manager, _local = runner(settings(), local=SimpleNamespace(ask=until_cancelled))
    task_id, _ = run.start("leser")
    assert wait_for(lambda: manager.get_status(task_id).status == "running")
    manager.cancel_task(task_id)
    assert finish(manager, task_id).status == "cancelled"


def test_approval_only_after_yes_and_only_for_this_call():
    run, manager, local = runner(settings(agent(approvals=["read"])))
    task_id, _ = run.start("leser")
    assert wait_for(lambda: manager.get_status(task_id).status == "blocked")
    assert "ja oder nein" in manager.get_status(task_id).question
    local.ask.assert_not_called()
    manager.answer_task(task_id, "Ja.")
    assert finish(manager, task_id).status == "completed"
    entry = [e for e in audit_lines() if e.get("action") == "model.local"][-1]
    assert entry["approval"] == "erteilt" and entry["decision"] == "allow"
    # die Freigabe überdauert den Lauf nie: dieselbe Frage fragt wieder
    assert run.decide(run.runnable(run._current(), "leser")[0], LOCAL).rule_id == "agent.approval"


@pytest.mark.parametrize("answer", ["nein", "jaein", "ok"])
def test_anything_but_yes_is_no_approval(answer):
    run, manager, local = runner(settings(agent(approvals=["read"])))
    task_id, _ = run.start("leser")
    assert wait_for(lambda: manager.get_status(task_id).status == "blocked")
    manager.answer_task(task_id, answer)
    status = finish(manager, task_id)
    assert status.status == "failed" and "keine Freigabe" in status.error
    local.ask.assert_not_called()


def test_a_grant_lifts_only_the_contract_approval_of_this_agent():
    contract = {**agent(approvals=["external"], levels=["external"], models=[CLOUD]), "builtin": False}
    request = pe.PolicyRequest("personal", "agent:leser", "external", "model.call", CLOUD, provider="openrouter")
    assert pe.decide(request, agent=contract).rule_id == "agent.approval"
    wallet = lambda _r: (pe.ASK, "Wallet fragt selbst.", "wallet.ask")  # noqa: E731
    with pe.grant_scope("leser", ["external"]):
        assert pe.decide(request, agent=contract).action == pe.ALLOW
        assert pe.decide(request, agent=contract, checks=(wallet,)).action == pe.ASK      # Prüfschritte bleiben
        other = pe.PolicyRequest("personal", "agent:andere", "external", "model.call", CLOUD, provider="openrouter")
        assert pe.decide(other, agent={**contract, "id": "andere"}).rule_id == "agent.approval"
    with pe.grant_scope("leser", ["read"]):                                                  # falsche Stufe
        assert pe.decide(request, agent=contract).rule_id == "agent.approval"
    assert pe.decide(request, agent=contract).rule_id == "agent.approval"


def test_the_contract_test_and_the_run_give_the_same_answer_per_model():
    config = settings(agent(models=[LOCAL, CLOUD]))
    run, _manager, _local = runner(config)
    rows = {r["what"]: r["decision"] for r in ar.test(config, "leser")}
    contract = run.runnable(config, "leser")[0]
    assert rows[f"Modell {LOCAL}"] == run.decide(contract, LOCAL).action == "allow"
    assert rows[f"Modell {CLOUD}"] == run.decide(contract, CLOUD).action == "deny"     # Stufe nach außen fehlt


def test_the_cost_limit_stops_the_next_start():
    run, manager, _local = runner(settings(agent(limits={"cost_eur_per_day": 0.5})))
    run._on_task("finished", SimpleNamespace(
        task_type="agent", meta={"agent_id": "leser", "origin": "Zeitplan"}, result={"text": "x", "model": CLOUD},
        cost_usd=1.0, status="completed", finished_at=None, error="", task_id="t0", seconds=lambda: 1.0))
    assert run.spent_today("leser") == pytest.approx(0.92)
    task_id, message = run.start("leser")
    assert task_id is None and "Kosten" in message
    free, _ = runner(settings())[0].start("leser")                  # Grenze 0 ohne Kosten: läuft
    assert free


def cloud_service(config, **gate):
    return CloudLLMService({**config, "api_providers": {"openrouter": {"enabled": True,
                                                                        "api_key": "sk-or-v1-dienst-0000"}},
                            "data_gate": {"local_shortening": False, **gate}})


def test_a_cloud_model_goes_through_the_data_gate_as_the_agent():
    config = settings(agent(levels=["external"], models=[CLOUD]))
    service = cloud_service(config, allow_conversation=True)
    with patch.object(CloudLLMService, "_call_openai_compatible", return_value=("Aus der Cloud.", (1, 1))) as call:
        run, manager, local = runner(config, cloud=service)
        status = finish(manager, run.start("leser")[0])
    assert status.status == "completed" and status.result["text"] == "Aus der Cloud." and call.called
    local.ask.assert_not_called()
    entry = [e for e in audit_lines() if e.get("action") == "model.call"][-1]
    assert entry["actor"] == "agent:leser" and entry["resource"] == CLOUD and entry["decision"] == "allow"


def test_the_data_gate_still_blocks_a_cloud_agent():
    config = settings(agent(levels=["external"], models=[CLOUD]))
    with patch.object(CloudLLMService, "_call_openai_compatible") as call:
        run, manager, _local = runner(config, cloud=cloud_service(config))      # Gespräch nicht freigegeben
        status = finish(manager, run.start("leser")[0])
    assert status.status == "failed" and "Kein Modell erlaubt" in status.error and not call.called


def test_schedule_is_validated():
    assert ar.validate(agent(schedule={"time": "7:00"}))[0]["schedule"] is None
    assert ar.validate(agent(schedule={"time": "24:00"}))[0]["schedule"] is None
    assert ar.validate(agent(schedule={"time": "07:30", "days": ["mon", "xx"]}))[0]["schedule"] == {
        "time": "07:30", "days": ["mon"]}
    assert ar.validate(agent(schedule={"time": "07:30", "days": []}))[0]["schedule"]["days"] == list(ar.DAYS)


def test_tick_starts_once_per_slot_and_never_catches_up():
    run, _manager, _local = runner(settings(agent(schedule={"time": "07:00", "days": ["mon"]})))
    run.start = MagicMock(return_value=("t1", ""))
    assert run.tick(MONDAY.replace(minute=2)) == ["t1"]
    run.start.assert_called_once_with("leser", origin="Zeitplan")
    assert run.tick(MONDAY.replace(minute=3)) == []                         # derselbe Termin nur einmal
    later, _m, _l = runner(settings(agent(schedule={"time": "07:00", "days": ["mon"]})))
    later.start = MagicMock(return_value=("t2", ""))
    assert later.tick(MONDAY.replace(minute=6)) == []                       # zu spät: nicht nachholen
    assert later.tick(MONDAY.replace(hour=6, minute=59)) == []              # zu früh
    assert later.tick(MONDAY.replace(day=17, minute=1)) == []               # Dienstag
    later.start.assert_not_called()


def test_tick_skips_paused_agents_and_logs_a_refused_start():
    paused, _m, _l = runner(settings(agent(status="paused", schedule={"time": "07:00"})))
    paused.start = MagicMock()
    assert paused.tick(MONDAY) == []
    paused.start.assert_not_called()
    events = []
    run = AgentRunner(lambda: settings(agent(schedule={"time": "07:00"})), TaskManager(log_fn=lambda *a, **k: None),
                      None, None, log_fn=lambda event, **fields: events.append((event, fields)))
    run.tasks.halt()
    assert run.tick(MONDAY) == []
    assert events == [("agent_run_skipped", {"agent": "leser", "reason": "Trinity ist angehalten."})]
