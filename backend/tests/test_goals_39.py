"""Ziele nach Zieldatei 39 (2026-11-21): Kontext, Projekt/Routine, Fristen, Planinhalte (Annahmen, Risiken, …),
Teilziel-Reihenfolge, Blocker, Abschluss und Archiv — Agent, ProactiveAgent und WS-Handler."""
from __future__ import annotations

import json
from datetime import timedelta
from unittest.mock import MagicMock

from backend.agents import goal_agent as goal_module
from backend.agents.goal_agent import GoalAgent, parse_goal_command
from backend.services.decisions import PLAN_EXTRA_LISTS, GoalPlan
from backend.services.proactive_agent import ProactiveAgent
from backend.tests.test_goal_agent import make_agent, proposal
from backend.tests.test_goals_e5 import _core_with_goal
from backend.tests.test_main_longterm import ask

SLUG = "halbmarathon-laufen"


def _day(offset: int) -> str:
    return (goal_module._today() + timedelta(days=offset)).isoformat()


def _with_context(tmp_path, **kwargs):
    agent, vault = make_agent(tmp_path, **kwargs)
    ctx = ["personal"]
    agent.context_fn = lambda: ctx[0]
    return agent, vault, ctx


def _meta_path(vault, slug=SLUG):
    return vault / "Ziele" / slug / "meta.json"


def _markdown(vault, slug=SLUG):
    return (vault / "Ziele" / slug / "ziel.md").read_text(encoding="utf-8")


def _ids(agent):
    return [m["id"] for m in agent.find_goal(SLUG)["milestones"]]


# ---------------------------------------------------------------------------
# 39.1 Kontext
# ---------------------------------------------------------------------------
def test_goals_belong_to_the_context_they_were_created_in(tmp_path):
    agent, _, ctx = _with_context(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    assert agent.list_goals()[0]["context"] == "personal"
    ctx[0] = "work"
    assert agent.visible_goals() == [] and len(agent.list_goals()) == 1
    assert agent.due_goals() == [] and agent.find_goal("Halbmarathon") is None
    state = agent.public_state()
    assert state["goals"] == [] and state["context"] == "work"
    chat = agent.handle_command(parse_goal_command("Welche Ziele habe ich?"))["chat"]
    assert "Halbmarathon" not in chat and chat.startswith("Du hast noch keine Ziele")
    assert agent.create_goal("Server auf Kubernetes migrieren")["goal"]["context"] == "work"
    ctx[0] = "personal"
    assert [g["title"] for g in agent.visible_goals()] == ["Halbmarathon laufen"]


def test_legacy_goal_without_context_counts_as_personal(tmp_path):
    agent, vault, ctx = _with_context(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    meta = json.loads(_meta_path(vault).read_text(encoding="utf-8"))
    meta.pop("context")
    _meta_path(vault).write_text(json.dumps(meta), encoding="utf-8")
    assert [g["slug"] for g in agent.visible_goals()] == [SLUG]
    ctx[0] = "work"
    assert agent.visible_goals() == []


def test_hidden_proposals_stay_quiet_but_a_telegram_button_still_decides(tmp_path):
    agent, _, ctx = _with_context(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    pid = agent.list_goals()[0]["proposals"][0]["id"]
    ctx[0] = "work"
    assert agent.pending_notice() is None                 # nicht verbraucht: kommt in Personal noch
    agent.broadcast_fn.reset_mock()
    assert agent.handle_telegram_update({"callback_query": {"id": "c1", "data": f"goal:reject:{pid}"}}) is True
    assert agent.list_goals()[0]["proposals"][0]["status"] == "rejected"
    sent = [c.args[0].get("type") for c in agent.broadcast_fn.call_args_list]
    assert "message" not in sent                          # kein privates Ziel im Arbeits-HUD


# ---------------------------------------------------------------------------
# 39.2 Art, Routine, Frist
# ---------------------------------------------------------------------------
def test_kind_and_repeat_are_validated(tmp_path):
    agent, _ = make_agent(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    for bad, message in (({"kind": "habit"}, "Unbekannte Art."), ({"kind": ["routine"]}, "Unbekannte Art."),
                         ({"kind": "routine"}, "Eine Routine braucht eine Wiederholung in Tagen."),
                         ({"kind": "routine", "repeat_days": 0}, "Wiederholung: 1 bis 365 Tage."),
                         ({"kind": "routine", "repeat_days": 366}, "Wiederholung: 1 bis 365 Tage."),
                         ({"kind": "routine", "repeat_days": True}, "Wiederholung: 1 bis 365 Tage."),
                         ({"kind": "routine", "repeat_days": "7"}, "Wiederholung: 1 bis 365 Tage."),
                         ({"due": "morgen"}, "Die Frist braucht ein Datum (JJJJ-MM-TT)."),
                         ({"due": "2026-13-01"}, "Die Frist braucht ein Datum (JJJJ-MM-TT)."),
                         ({"blockers": "Knie"}, "Blocker: braucht eine Liste."),
                         ({"assumptions": "x"}, "Annahmen: braucht eine Liste.")):
        assert agent.update_goal(SLUG, bad) == {"ok": False, "message": message}, bad
    goal = agent.find_goal(SLUG)
    assert (goal.get("kind"), goal.get("repeat_days"), goal.get("due")) == ("ziel", None, None)
    assert agent.update_goal(SLUG, {"kind": "projekt", "due": _day(30)})["ok"]
    goal = agent.find_goal(SLUG)
    assert goal["kind"] == "projekt" and goal["due"] == _day(30)
    assert agent.public_state()["goals"][0]["kind_label"] == "Projekt"


def test_switching_to_routine_sets_the_first_due_date_and_done_moves_it(tmp_path):
    agent, vault = make_agent(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    assert agent.routine_done(SLUG) == {"ok": False, "message": "„Halbmarathon laufen“ ist keine Routine."}
    # Das Panel schickt die leere Frist mit — die erste Fälligkeit bleibt trotzdem stehen.
    result = agent.update_goal(SLUG, {"kind": "routine", "repeat_days": 7, "due": ""})
    assert result["ok"] and "Art: Langzeit-Ziel → Routine" in result["message"]
    assert agent.find_goal(SLUG)["due"] == _day(7)
    assert "Routine · alle 7 Tage" in _markdown(vault) and "fällig: " in _markdown(vault)
    goal = agent.find_goal(SLUG)
    goal["due"] = _day(-2)
    agent._write(goal)
    assert agent.public_state()["goals"][0]["overdue"] is True
    done = agent.routine_done(SLUG)
    assert done == {"ok": True, "message": f"Erledigt. Nächstes Mal am {goal_module._day_de(_day(7))}."}
    goal = agent.find_goal(SLUG)
    assert goal["last_done"] == _day(0) and goal["due"] == _day(7)
    assert agent.public_state()["goals"][0]["overdue"] is False


# ---------------------------------------------------------------------------
# 39.3/39.4 Planinhalte, Teilziele, Blocker
# ---------------------------------------------------------------------------
def test_milestone_due_and_order_are_validated_without_partial_writes(tmp_path):
    agent, _ = make_agent(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    m1, m2, m3 = _ids(agent)
    for bad, message in (("x", "Teilziele: braucht eine Liste."),
                         ([{"id": "m-fehlt"}], "Dieses Teilziel gibt es nicht mehr."),
                         ([{"id": 5}], "Dieses Teilziel gibt es nicht mehr."),
                         (["m1"], "Dieses Teilziel gibt es nicht mehr."),
                         ([{"id": m2, "after": m2}], "Ein Teilziel kann nur auf ein anderes Teilziel dieses Ziels warten."),
                         ([{"id": m2, "after": "m-fehlt"}], "Ein Teilziel kann nur auf ein anderes Teilziel dieses Ziels warten."),
                         ([{"id": m2, "after": [m1]}], "Ein Teilziel kann nur auf ein anderes Teilziel dieses Ziels warten."),
                         ([{"id": m2, "due": "bald"}], "Die Frist braucht ein Datum (JJJJ-MM-TT)."),
                         ([{"id": m1, "after": m2}, {"id": m2, "after": m3}, {"id": m3, "after": m1}],
                          "Die Teilziele würden im Kreis aufeinander warten.")):
        assert agent.update_goal(SLUG, {"blockers": ["Knie"], "milestones": bad}) == {"ok": False, "message": message}
    goal = agent.find_goal(SLUG)
    assert goal.get("blockers", []) == [] and all("after" not in m and "due" not in m for m in goal["milestones"])
    result = agent.update_goal(SLUG, {"milestones": [{"id": m2, "due": _day(-1), "after": m1}]})
    assert result["ok"] and "„10 km am Stück laufen“ wartet auf: Laufplan erstellen" in result["message"]
    milestones = agent.public_state()["goals"][0]["milestones"]
    assert milestones[1]["overdue"] is True and milestones[1]["waiting_on"] == "Laufplan erstellen"
    agent.set_milestone(SLUG, "Laufplan erstellen")
    assert agent.public_state()["goals"][0]["milestones"][1]["waiting_on"] is None


def test_plan_sections_render_only_when_set_and_obsidian_sync_stays_stable(tmp_path):
    agent, vault = make_agent(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    markdown = _markdown(vault)
    for heading in ("## Offene Fragen", "## Annahmen", "## Risiken", "## Blocker", "## Aufwand", "## Abschluss"):
        assert heading not in markdown, heading
    m1, m2, _ = _ids(agent)
    assert agent.update_goal(SLUG, {
        "assumptions": ["Drei Abende pro Woche frei"], "risks": ["Knieprobleme — dann Radfahren"],
        "open_questions": ["Welcher Lauf?"], "resources": ["Laufuhr"], "decision_points": ["Anmeldung bis März"],
        "blockers": ["Erkältung"], "effort": "ca. 3-5 Std. pro Woche, unsicher",
        "milestones": [{"id": m2, "due": _day(-1), "after": m1}],
    })["ok"]
    markdown = _markdown(vault)
    for text in ("## Annahmen (von Trinity, unbestätigt)\n\n- Drei Abende pro Woche frei",
                 "## Risiken und Alternativen (unbestätigt)", "## Offene Fragen", "## Ressourcen und Abhängigkeiten",
                 "## Entscheidungspunkte", "## Blocker\n\n- Erkältung", "## Aufwand (Schätzung, unbestätigt)",
                 f"  - fällig {goal_module._day_de(_day(-1))} (überfällig) · wartet auf: Laufplan erstellen"):
        assert text in markdown, text
    state = agent.public_state()["goals"][0]
    assert state["assumptions"] == ["Drei Abende pro Woche frei"] and state["blockers"] == ["Erkältung"]
    log_length = len(agent.find_goal(SLUG)["log"])
    for _ in range(2):                                    # die Unterzeile ist keine Checkbox → kein neues Teilziel
        assert _ids(agent) == [m["id"] for m in agent.list_goals()[0]["milestones"]]
    assert len(agent.find_goal(SLUG)["milestones"]) == 3 and len(agent.find_goal(SLUG)["log"]) == log_length
    assert _markdown(vault) == markdown


def test_goal_plan_extra_fields_are_optional():
    plan = GoalPlan(title="Spanisch B1")
    assert all(getattr(plan, key) == [] for key in PLAN_EXTRA_LISTS) and plan.effort == ""
    required = set(GoalPlan.model_json_schema().get("required", []))
    assert not required & {*PLAN_EXTRA_LISTS, "effort"}


def test_planner_fields_land_in_the_goal(tmp_path):
    plan = GoalPlan(title="Spanisch B1", goal_type="personal", milestones=["A2 abschließen"],
                    assumptions=["Eine Stunde am Tag"], open_questions=["Bis wann?"], effort="ca. 5 Std./Woche, unsicher")
    agent, vault = make_agent(tmp_path, plan=plan)
    goal = agent.create_goal("Spanisch B1 sprechen")["goal"]
    assert goal["kind"] == "ziel" and goal["assumptions"] == ["Eine Stunde am Tag"] and goal["risks"] == []
    assert "## Offene Fragen\n\n- Bis wann?" in _markdown(vault, goal["slug"])


# ---------------------------------------------------------------------------
# 39.4 Abschluss, Archiv, Fristen-Erinnerung
# ---------------------------------------------------------------------------
def test_closing_is_derived_from_real_states():
    goal = {"milestones": [{"title": "A", "done": True}, {"title": "B", "done": False}],
            "tasks": [{"title": "T", "done": True}], "blockers": ["Zeit"], "closing_note": "Gut gelaufen.",
            "proposals": [{"title": "P1", "status": "approved"}, {"title": "P2", "status": "rejected"},
                          {"title": "P3", "status": "pending"}, {"title": "P4", "status": "expired"}]}
    assert GoalAgent.closing(goal) == {"results": ["A", "T"], "decisions": ["genehmigt: P1", "abgelehnt: P2"],
                                       "open": ["B", "Zeit"], "note": "Gut gelaufen."}


def test_achieved_goal_gets_a_closing_and_only_then_can_be_archived(tmp_path):
    agent, vault = make_agent(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    assert agent.archive_goal(SLUG) == {"ok": False, "message": "Archivieren geht nur bei erreichten Zielen. "
                                                                "Abbrechen archiviert auch."}
    assert agent.public_state()["goals"][0]["closing"] is None
    agent.set_milestone(SLUG, "Laufplan erstellen")
    assert "Fazit ergänzen" in agent.set_status(SLUG, "achieved")["message"]
    state = agent.public_state()["goals"][0]
    assert state["achieved_at"] and state["closing"]["results"] == ["Laufplan erstellen"]
    assert state["closing"]["open"] == ["10 km am Stück laufen", "Halbmarathon anmelden"]
    assert agent.update_goal(SLUG, {"closing_note": "  Hat Spaß gemacht. "})["ok"]
    markdown = _markdown(vault)
    assert "## Abschluss" in markdown and "**Offen geblieben**" in markdown and "**Fazit**\n\nHat Spaß gemacht." in markdown
    agent.set_status(SLUG, "active")                     # zurück: Abschluss weg, das Fazit des Nutzers bleibt
    goal = agent.find_goal(SLUG)
    assert "achieved_at" not in goal and goal["closing_note"] == "Hat Spaß gemacht."
    assert "## Abschluss" not in _markdown(vault)
    agent.set_status(SLUG, "achieved")
    result = agent.archive_goal(SLUG)
    assert result == {"ok": True, "message": "„Halbmarathon laufen“ liegt jetzt mit Abschluss unter Ziele/.archiv."}
    archived = vault / "Ziele" / ".archiv" / SLUG / "ziel.md"
    assert archived.is_file() and "## Abschluss" in archived.read_text(encoding="utf-8")
    assert agent.list_goals() == [] and not (vault / "Ziele" / SLUG).exists()


def test_deadline_notice_once_then_again_after_a_week(tmp_path):
    agent, vault, ctx = _with_context(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    assert agent.deadline_notice() is None
    agent.update_goal(SLUG, {"due": _day(-3)})
    since = goal_module._day_de(_day(-3))
    sentence = f"Die Frist für dein Ziel „Halbmarathon laufen“ ist seit {since} überschritten."
    ctx[0] = "work"
    assert agent.deadline_notice() is None               # anderer Kontext: still, und nichts gemerkt
    ctx[0] = "personal"
    assert agent.deadline_notice() == sentence
    assert agent.deadline_notice() is None
    meta = json.loads(_meta_path(vault).read_text(encoding="utf-8"))
    key = meta["id"]
    meta["reminded"][key] = goal_module._iso(goal_module._now() - timedelta(days=8))
    _meta_path(vault).write_text(json.dumps(meta), encoding="utf-8")
    assert agent.deadline_notice() == sentence
    agent.set_status(SLUG, "paused")
    meta = json.loads(_meta_path(vault).read_text(encoding="utf-8"))
    meta["reminded"] = {}
    _meta_path(vault).write_text(json.dumps(meta), encoding="utf-8")
    assert agent.deadline_notice() is None               # pausiert: keine Erinnerungen


def test_overdue_milestone_names_what_it_waits_for_and_proactive_reports_frist(tmp_path):
    agent, _ = make_agent(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    m1, m2, _ = _ids(agent)
    agent.update_goal(SLUG, {"milestones": [{"id": m2, "due": _day(-1), "after": m1}]})
    proactive = ProactiveAgent({"proactive": {"enabled": True}}, None, goal_agent=agent)
    text = proactive.maybe_get_message()
    assert text == (f"Beim Ziel „Halbmarathon laufen“ ist das Teilziel „10 km am Stück laufen“ seit "
                    f"{goal_module._day_de(_day(-1))} überfällig, es wartet noch auf „Laufplan erstellen“.")
    assert proactive.last_reason["kind"] == "frist"
    assert "Laufplan" not in proactive.last_reason["history"]   # Verlauf ohne Inhalt (Regel 8)
    assert proactive.maybe_get_message() != text


def test_routine_done_tolerates_a_broken_reminded_field(tmp_path):
    agent, vault = make_agent(tmp_path)
    agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    agent.update_goal(SLUG, {"kind": "routine", "repeat_days": 3})
    meta = json.loads(_meta_path(vault).read_text(encoding="utf-8"))
    meta["reminded"] = ["kaputt"]
    _meta_path(vault).write_text(json.dumps(meta), encoding="utf-8")
    assert agent.routine_done(SLUG)["ok"]


# ---------------------------------------------------------------------------
# WS-Handler
# ---------------------------------------------------------------------------
def _goal(replies, slug):
    return [g for g in replies[1]["goals"] if g["slug"] == slug][0]


def test_ws_update_routine_archive_and_context_switch(tmp_path):
    core = _core_with_goal(tmp_path)
    slug = ask(core, {"type": "goal_create", "text": "Bis Juni Spanisch B1 sprechen"})[1]["goals"][0]["slug"]
    replies = ask(core, {"type": "goal_update", "slug": slug, "kind": "routine", "repeat_days": "7", "due": "",
                         "blockers": ["Zeit", 5], "assumptions": ["Eine Stunde am Tag"], "effort": "ca. 5 Std.",
                         "milestones": []})
    assert replies[0]["ok"], replies[0]
    goal = _goal(replies, slug)
    assert (goal["kind"], goal["repeat_days"], goal["due"]) == ("routine", 7, _day(7))
    assert goal["blockers"] == ["Zeit"] and goal["assumptions"] == ["Eine Stunde am Tag"] and goal["effort"] == "ca. 5 Std."
    for bad in ({"kind": 3}, {"repeat_days": "jede Woche"}, {"repeat_days": 2.5}, {"risks": "x"}, {"due": "bald"},
                {"milestones": "x"}, {"milestones": [{"id": "m-fehlt"}]}):
        assert ask(core, {"type": "goal_update", "slug": slug, **bad})[0]["ok"] is False, bad
    replies = ask(core, {"type": "goal_routine_done", "slug": slug})
    assert replies[0]["action"] == "routine_done" and replies[0]["ok"] and replies[0]["message"].startswith("Erledigt.")
    replies = ask(core, {"type": "goal_archive", "slug": slug})
    assert replies[0] == {"type": "goal_result", "action": "archive", "ok": False,
                          "message": "Archivieren geht nur bei erreichten Zielen. Abbrechen archiviert auch."}
    ask(core, {"type": "goal_status", "slug": slug, "status": "achieved"})
    assert _goal(ask(core, {"type": "goal_update", "slug": slug, "closing_note": "Geschafft"}), slug)["closing"]["note"] == "Geschafft"
    replies = ask(core, {"type": "goal_archive", "slug": slug})
    assert replies[0]["ok"] and replies[1]["goals"] == []
    assert (tmp_path / "vault" / "Ziele" / ".archiv" / slug / "meta.json").is_file()

    ask(core, {"type": "goal_create", "text": "Bis Juni Spanisch B1 sprechen"})
    core.broadcast = MagicMock()
    ask(core, {"type": "context_set", "context": "work"})
    infos = [c.args[0] for c in core.broadcast.call_args_list if c.args[0].get("type") == "goals_info"]
    assert infos and infos[-1]["context"] == "work" and infos[-1]["goals"] == []
    assert ask(core, {"type": "goals_get"})[0]["goals"] == []
    ask(core, {"type": "context_set", "context": "personal"})
    assert [g["title"] for g in ask(core, {"type": "goals_get"})[0]["goals"]] == ["Spanisch B1"]
