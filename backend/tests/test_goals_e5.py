"""Ziele nach Zieldatei E.5 (2026-11-14): Status „geplant“, Priorität, Erinnerungs-Takt,
Ruhezeiten, messbares Ergebnis und letzte Aktivität — Agent und WS-Handler."""
from __future__ import annotations

import json
from datetime import timedelta
from unittest.mock import MagicMock

from backend.agents import goal_agent as goal_module
from backend.services import config, self_optimize
from backend.services.decisions import GoalPlan
from backend.tests.test_goal_agent import make_agent
from backend.tests.test_main_longterm import ask, make_core


def test_planned_goal_is_open_but_never_due(tmp_path):
    agent, vault = make_agent(tmp_path)
    result = agent.create_goal("in einem Jahr einen Halbmarathon laufen", planned=True)
    assert result["ok"] and result["message"].startswith("Geplantes Ziel angelegt: Halbmarathon laufen, 3 Teilziele")
    goal = agent.list_goals()[0]
    assert goal["status"] == "planned" and goal["next_review"] is None and goal["priority"] == "normal"
    assert agent.due_goals() == [] and agent.find_goal("Halbmarathon")["slug"] == goal["slug"]
    events = [e for e in self_optimize._read_interactions() if e.get("type") == "goal"]
    assert events[-1]["planned"] is True and events[-1]["status"] == "planned"   # „planned“ = zerlegt (Altbestand)
    markdown = (vault / "Ziele" / goal["slug"] / "ziel.md").read_text(encoding="utf-8")
    assert "Status: geplant · Priorität: normal" in markdown


def test_starting_a_planned_goal_respects_max_active(tmp_path):
    agent, _ = make_agent(tmp_path, max_active_goals=1)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    assert agent.create_goal("Spanisch B1 sprechen", planned=True)["ok"]       # geplant zählt nicht als aktiv
    planned = [g for g in agent.list_goals() if g["status"] == "planned"][0]
    refused = agent.set_status(planned["slug"], "active")
    assert refused["ok"] is False and "aktive Ziele" in refused["message"]
    agent.set_status("halbmarathon-laufen", "paused")
    started = agent.set_status(planned["slug"], "active")
    assert started["ok"] and "ist gestartet" in started["message"]
    assert agent.set_status(planned["slug"], "planned")["ok"]
    assert agent.find_goal(planned["slug"])["status"] == "planned"


def test_priority_sorts_within_a_status(tmp_path):
    agent, _ = make_agent(tmp_path, plan=None)
    for text in ("Erstes Ziel anlegen", "Zweites Ziel anlegen", "Drittes Ziel anlegen"):
        agent.create_goal(text)
    agent.update_goal("Drittes Ziel anlegen", {"priority": "high"})
    agent.update_goal("Erstes Ziel anlegen", {"priority": "low"})
    assert [g["title"] for g in agent.list_goals()] == ["Drittes Ziel anlegen", "Zweites Ziel anlegen", "Erstes Ziel anlegen"]
    state = agent.public_state()["goals"][0]
    assert state["priority"] == "high" and state["priority_label"] == "hoch"


def test_update_goal_validates_and_logs_only_changes(tmp_path):
    agent, vault = make_agent(tmp_path)
    slug = agent.create_goal("in einem Jahr einen Halbmarathon laufen")["goal"]["slug"]
    assert agent.update_goal(slug, {"priority": "dringend"})["ok"] is False
    assert agent.update_goal(slug, {"review_hours": 5})["ok"] is False
    assert agent.update_goal(slug, {"review_hours": True})["ok"] is False
    assert agent.update_goal(slug, {"success_criteria": "21 km"})["ok"] is False
    assert agent.update_goal("gibt es nicht", {"priority": "high"})["ok"] is False
    result = agent.update_goal(slug, {"priority": "high", "horizon": "  6   Monate ",
                                      "success_criteria": ["21,1 km am Stück", "  ", "x" * 300] + [f"k{i}" for i in range(10)]})
    assert result["ok"] and "Priorität: normal → hoch" in result["message"] and "Zeitrahmen: 6 Monate" in result["message"]
    goal = agent.find_goal(slug)
    assert goal["horizon"] == "6 Monate" and len(goal["success_criteria"]) == goal_module.MAX_CRITERIA
    assert goal["success_criteria"][0] == "21,1 km am Stück" and len(goal["success_criteria"][1]) == 200
    assert goal["log"][-1]["text"].startswith("Priorität: normal → hoch; Zeitrahmen: 6 Monate; Messbares Ergebnis geändert")
    log_length = len(goal["log"])
    assert agent.update_goal(slug, {"priority": "high"})["message"] == "Nichts geändert."
    assert len(agent.find_goal(slug)["log"]) == log_length
    markdown = (vault / "Ziele" / slug / "ziel.md").read_text(encoding="utf-8")
    assert "Priorität: hoch" in markdown and "Horizont: 6 Monate" in markdown


def test_review_cadence_per_goal(tmp_path):
    agent, _ = make_agent(tmp_path, review_interval_hours=48)
    slug = agent.create_goal("in einem Jahr einen Halbmarathon laufen")["goal"]["slug"]
    assert agent.public_state()["goals"][0]["review_label"] == "Standard (alle 48 Stunden)"
    agent.update_goal(slug, {"review_hours": 168})
    goal = agent.find_goal(slug)
    delta = goal_module._parse_iso(goal["next_review"]) - goal_module._now()
    assert timedelta(hours=167) < delta <= timedelta(hours=168)
    assert agent._interval(goal) == timedelta(hours=168)
    goal["next_review"] = goal_module._iso(goal_module._now() - timedelta(minutes=1))
    agent._write(goal)
    assert [g["slug"] for g in agent.due_goals()] == [slug]
    agent.update_goal(slug, {"review_hours": 0})                       # nur auf Zuruf
    assert agent.due_goals() == [] and agent.public_state()["goals"][0]["review_label"] == "nur auf Zuruf"
    agent.update_goal(slug, {"review_hours": None})
    assert agent.find_goal(slug)["review_hours"] is None
    state = agent.public_state()
    assert [24, "täglich"] in state["review_choices"] and state["default_review_label"] == "alle 48 Stunden"


def test_quiet_hours_on_the_agent(tmp_path):
    agent, _ = make_agent(tmp_path)
    assert agent.set_quiet_hours(22, 7) == {"ok": True, "message": "Ruhezeiten: 22–7 Uhr."}
    assert agent.public_state()["quiet_hours"] == [22, 7]
    assert agent.set_quiet_hours(5, 5)["message"] == "Keine Ruhezeiten."
    for bad in ((24, 7), (True, 7), ("22", 7)):
        assert agent.set_quiet_hours(*bad)["ok"] is False


def _core_with_goal(tmp_path):
    (tmp_path / "vault").mkdir()
    core = make_core(tmp_path)
    core.decision_engine.structured = MagicMock(side_effect=lambda cls, *a, **k: GoalPlan(
        title="Spanisch B1", goal_type="personal", success_criteria=["B1-Prüfung bestanden"],
        milestones=["A2 abschließen"]) if cls is GoalPlan else None)
    return core


def test_ws_create_planned_update_and_start(tmp_path):
    core = _core_with_goal(tmp_path)
    replies = ask(core, {"type": "goal_create", "text": "Bis Juni Spanisch B1 sprechen", "planned": True})
    goal = replies[1]["goals"][0]
    assert replies[0]["ok"] and goal["status"] == "planned" and goal["success_criteria"] == ["B1-Prüfung bestanden"]
    assert ask(core, {"type": "goal_create", "text": "Zweites Ziel", "planned": "ja"})[1]["goals"][0]["status"] == "active"
    replies = ask(core, {"type": "goal_update", "slug": goal["slug"], "priority": "high", "review_hours": "72",
                         "horizon": "bis Juni", "success_criteria": ["B1-Prüfung bestanden", 5, "Film ohne Untertitel"]})
    assert replies[0]["ok"], replies[0]
    updated = [g for g in replies[1]["goals"] if g["slug"] == goal["slug"]][0]
    assert updated["priority"] == "high" and updated["review_label"] == "alle 3 Tage" and updated["horizon"] == "bis Juni"
    assert updated["success_criteria"] == ["B1-Prüfung bestanden", "Film ohne Untertitel"]
    assert updated["log"][0]["text"].startswith("Priorität: normal → hoch")          # neueste Aktivität zuerst
    replies = ask(core, {"type": "goal_update", "slug": goal["slug"], "review_hours": ""})
    assert [g for g in replies[1]["goals"] if g["slug"] == goal["slug"]][0]["review_hours"] is None
    for bad in ({"review_hours": "täglich"}, {"review_hours": 3.5}, {"priority": ["high"]}, {"success_criteria": "x"}):
        assert ask(core, {"type": "goal_update", "slug": goal["slug"], **bad})[0]["ok"] is False, bad
    replies = ask(core, {"type": "goal_status", "slug": goal["slug"], "status": "active"})
    assert replies[0]["ok"] and "ist gestartet" in replies[0]["message"]


def test_ws_quiet_hours_persist_into_settings(tmp_path):
    core = _core_with_goal(tmp_path)
    replies = ask(core, {"type": "goal_quiet_set", "start": 21, "end": 6})
    assert replies[0] == {"type": "goal_result", "action": "quiet_hours", "ok": True, "message": "Ruhezeiten: 21–6 Uhr."}
    assert replies[1]["quiet_hours"] == [21, 6] and core.goal_agent.quiet_hours == (21, 6)
    stored = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))
    assert stored["goal_engine"]["quiet_hours"] == [21, 6]
    for bad in ({"start": 24, "end": 6}, {"start": "21", "end": 6}, {"start": True, "end": 6}, {}):
        assert ask(core, {"type": "goal_quiet_set", **bad})[0]["ok"] is False
    assert json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))["goal_engine"]["quiet_hours"] == [21, 6]
