"""Goal Engine (2026-09-25): Erkennung, Ablage im Vault, Obsidian-Sync, Vorschläge,
Genehmigung und Ausführung — alles in einem Wegwerf-Vault."""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from backend.agents.goal_agent import GoalAgent, parse_goal_command
from backend.agents.orchestrator import classify_intent
from backend.services import self_optimize
from backend.services.decisions import ActionProposal, Choice, GoalPlan

PLAN = GoalPlan(
    title="Halbmarathon laufen", goal_type="personal", why="Gesünder leben.",
    success_criteria=["21,1 km am Stück", "unter 2:15 h"], horizon="9 Monate",
    milestones=["Laufplan erstellen", "10 km am Stück laufen", "Halbmarathon anmelden"],
)


def make_agent(tmp_path, plan=PLAN, proposal=None, vault=True, **settings):
    vault_dir = tmp_path / "vault"
    if vault:
        vault_dir.mkdir()
    memory = MagicMock()
    memory.vault_path = vault_dir
    decisions = MagicMock()

    def structured(schema_cls, system, prompt, **kwargs):
        decisions.last_prompt = prompt
        if schema_cls is GoalPlan:
            return plan.model_copy(deep=True) if plan else None
        if schema_cls is ActionProposal:
            return proposal
        return None
    decisions.structured.side_effect = structured
    router = MagicMock()
    router.ask.return_value = {"text": "## Kernaussagen\n- Punkt [1]", "source": "ollama-qwen2.5:14b"}
    telegram = MagicMock()
    telegram.send_inline_buttons.return_value = "77"
    learn = MagicMock(enabled=True)
    learn.start_threadsafe.return_value = {"ok": True, "message": "Ich starte jetzt mit dem Lernen von Lauftechnik."}
    web = MagicMock()
    web.gather.return_value = [{"title": "Laufen", "url": "https://de.wikipedia.org/wiki/Laufen", "text": "x" * 300}]
    agent = GoalAgent({"goal_engine": {"quiet_hours": [3, 3], **settings}}, router, memory, decision_engine=decisions,
                      telegram_service=telegram, learn_agent=learn, web_search=web, broadcast_fn=MagicMock())
    return agent, vault_dir


def wait_for(predicate, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------------------
# Erkennung
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text, action, topic", [
    ("Neues Ziel: in einem Jahr einen Halbmarathon laufen", "create", "in einem Jahr einen Halbmarathon laufen"),
    ("Trinity, setz dir das Ziel, dass ich bis Juni Spanisch B1 spreche", "create", "dass ich bis Juni Spanisch B1 spreche"),
    ("Mein neues Langzeitziel ist: eine eigene Firma gründen", "create", "eine eigene Firma gründen"),
    ("Leg ein neues Ziel an: Server auf Kubernetes migrieren", "create", "Server auf Kubernetes migrieren"),
    ("Langzeitziel: 10 Kilo abnehmen", "create", "10 Kilo abnehmen"),
    ("Welche Ziele habe ich?", "list", ""),
    ("Zeig mir meine Ziele", "list", ""),
    ("Wie steht es um mein Ziel Halbmarathon?", "status", "Halbmarathon"),
    ("Was ist der nächste Schritt für mein Ziel Halbmarathon", "review", "Halbmarathon"),
    ("Prüf mal mein Ziel Spanisch", "review", "Spanisch"),
    ("Pausiere mein Ziel Spanisch", "pause", "Spanisch"),
    ("Setz mein Ziel Spanisch fort", "resume", "Spanisch"),
    ("Ich habe mein Ziel Halbmarathon erreicht!", "achieved", "Halbmarathon"),
    ("Brich das Ziel Firma ab", "cancel", "Firma"),
    ("Genehmige den Vorschlag", "approve", ""),
    ("Ja, mach den Vorschlag", "approve", ""),
    ("Lehne den Vorschlag ab", "reject", ""),
])
def test_parse_goal_command(text, action, topic):
    command = parse_goal_command(text)
    assert command["action"] == action and command["topic"] == topic
    assert classify_intent(text) == "goal"


def test_parse_milestone_with_and_without_goal():
    assert parse_goal_command("Teilziel Laufplan erstellen ist erledigt") == {
        "action": "milestone", "topic": "", "milestone": "Laufplan erstellen"}
    command = parse_goal_command("Hake das Teilziel 10 km ab bei meinem Ziel Halbmarathon")
    assert command == {"action": "milestone", "topic": "Halbmarathon", "milestone": "10 km"}


@pytest.mark.parametrize("text", [
    "Mein Ziel ist es heute früher Feierabend zu machen",   # bewusst KEIN Ziel-Befehl (zu alltäglich)
    "Was sind deine Ziele?", "Öffne den Builder", "Lerne alles über Rust in 30 Minuten",
    "Ich habe das Spiel erreicht", "Zeig mir das Wetter", "Das Ziel des Spiels ist es zu gewinnen",
])
def test_normal_sentences_and_other_intents_are_not_goal_commands(text):
    assert parse_goal_command(text) is None
    assert classify_intent(text) != "goal"


# ---------------------------------------------------------------------------
# Anlegen + Vault
# ---------------------------------------------------------------------------
def test_create_goal_writes_markdown_and_meta(tmp_path):
    agent, vault = make_agent(tmp_path)
    result = agent.create_goal("in einem Jahr einen Halbmarathon laufen")
    assert result["ok"] and "3 Teilziele" in result["message"] and "Laufplan erstellen" in result["message"]
    goal_dir = vault / "Ziele" / "halbmarathon-laufen"
    markdown = (goal_dir / "ziel.md").read_text(encoding="utf-8")
    assert markdown.startswith("# Halbmarathon laufen")
    assert "Persönlich" in markdown and "Horizont: 9 Monate" in markdown
    assert "- [ ] Laufplan erstellen" in markdown and "## Notizen" in markdown
    meta = json.loads((goal_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["status"] == "active" and len(meta["milestones"]) == 3 and "slug" not in meta
    events = [e for e in self_optimize._read_interactions() if e.get("type") == "goal"]
    assert events[-1]["event"] == "created" and events[-1]["planned"] is True


def test_create_goal_without_llm_plan_still_works(tmp_path):
    agent, vault = make_agent(tmp_path, plan=None)
    result = agent.create_goal("Server auf Kubernetes migrieren")
    assert result["ok"] and "nicht automatisch" in result["message"]
    goal = agent.list_goals()[0]
    assert goal["goal_type"] == "technical" and goal["milestones"] == []


def test_no_vault_means_no_goals_and_no_vault_is_created(tmp_path):
    agent, vault = make_agent(tmp_path, vault=False)
    result = agent.create_goal("Etwas erreichen")
    assert result["ok"] is False and "Vault" in result["message"]
    assert not vault.exists() and agent.list_goals() == []


def test_duplicate_titles_get_their_own_folder_and_limits_apply(tmp_path):
    agent, vault = make_agent(tmp_path, max_active_goals=2)
    assert agent.create_goal("Halbmarathon laufen A")["ok"]
    assert agent.create_goal("Halbmarathon laufen B")["ok"]
    assert sorted(p.name for p in (vault / "Ziele").iterdir()) == ["halbmarathon-laufen", "halbmarathon-laufen-2"]
    assert "schon 2 aktive Ziele" in agent.create_goal("Drittes Ziel")["message"]


# ---------------------------------------------------------------------------
# Obsidian-Sync
# ---------------------------------------------------------------------------
def test_ticking_adding_and_removing_in_obsidian_is_taken_over(tmp_path):
    agent, vault = make_agent(tmp_path)
    agent.create_goal("Halbmarathon")
    md_path = vault / "Ziele" / "halbmarathon-laufen" / "ziel.md"
    text = md_path.read_text(encoding="utf-8")
    text = text.replace("- [ ] Laufplan erstellen", "- [x] Laufplan erstellen")
    text = text.replace("- [ ] Halbmarathon anmelden\n", "- [ ] Laufschuhe kaufen\n")
    text = text.replace("_Eigene Notizen — dieser Abschnitt gehört dir, Trinity überschreibt ihn nie._", "Knie beobachten!")
    md_path.write_text(text, encoding="utf-8")
    goal = agent.list_goals()[0]
    titles = [(m["title"], m["done"]) for m in goal["milestones"]]
    assert titles == [("Laufplan erstellen", True), ("10 km am Stück laufen", False), ("Laufschuhe kaufen", False)]
    assert agent.progress(goal) == pytest.approx(1 / 3, abs=0.001)
    assert any("In Obsidian abgehakt" in entry["text"] for entry in goal["log"])
    agent.set_milestone("Halbmarathon", "10 km am Stück laufen")        # Trinity schreibt neu …
    assert "Knie beobachten!" in md_path.read_text(encoding="utf-8")     # … die eigenen Notizen bleiben


def test_set_milestone_via_chat_names_the_next_step(tmp_path):
    agent, _ = make_agent(tmp_path)
    agent.create_goal("Halbmarathon")
    reply = agent.handle_command(parse_goal_command("Teilziel Laufplan erstellen ist erledigt"))
    assert reply["chat"] == "Abgehakt: Laufplan erstellen. Als Nächstes: 10 km am Stück laufen."
    assert "finde ich" in agent.set_milestone("Halbmarathon", "Mondlandung")["message"]


# ---------------------------------------------------------------------------
# Prüfen + Vorschlagen + Entscheiden
# ---------------------------------------------------------------------------
def proposal(kind="task", title="Laufschuhe im Fachgeschäft anprobieren", query=""):
    return ActionProposal(title=title, rationale="Ohne passende Schuhe drohen Verletzungen.", kind=kind,
                          query=query, milestone="Laufplan erstellen", effort_minutes=60)


def test_review_creates_exactly_one_pending_proposal_and_notifies(tmp_path):
    agent, vault = make_agent(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    (vault / "research").mkdir()
    (vault / "research" / "laufplan.md").write_text("# Laufplan Halbmarathon\nIntervalle laufen", encoding="utf-8")
    self_optimize.log_interaction("Wie trainiere ich für einen Halbmarathon?", "…", intent="default", source="ollama-x")
    result = agent.review_goal("Halbmarathon")
    assert result["ok"] and "Laufschuhe" in result["message"] and "genehmige den Vorschlag" in result["message"]
    prompt = agent.decisions.last_prompt
    assert "Offene Teilziele (in Reihenfolge): Laufplan erstellen" in prompt
    assert "research/laufplan.md" in prompt and "Wie trainiere ich für einen Halbmarathon?" in prompt
    agent.telegram.send_inline_buttons.assert_called_once()
    buttons = agent.telegram.send_inline_buttons.call_args.args[1]
    assert buttons[0][1].startswith("goal:approve:p-") and buttons[1][1].startswith("goal:reject:p-")
    goal = agent.list_goals()[0]
    assert goal["proposals"][0]["telegram_message_id"] == "77"
    assert "⏳ **Laufschuhe im Fachgeschäft anprobieren**" in (vault / "Ziele" / goal["slug"] / "ziel.md").read_text(encoding="utf-8")
    again = agent.review_goal("Halbmarathon")                          # ein offener Vorschlag reicht
    assert "wartet noch" in again["message"] and len(agent.list_goals()[0]["proposals"]) == 1


def test_rejected_proposals_are_remembered_in_the_next_prompt(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    reply = agent.handle_command(parse_goal_command("Lehne den Vorschlag ab"))
    assert "nicht noch einmal" in reply["chat"]
    agent.review_goal("Halbmarathon")
    assert "Abgelehnte Vorschläge (NICHT erneut vorschlagen): Laufschuhe im Fachgeschäft anprobieren" in agent.decisions.last_prompt


def test_approving_a_task_adds_it_to_the_goal(tmp_path):
    agent, vault = make_agent(tmp_path, proposal=proposal("task"))
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    reply = agent.handle_command({"action": "approve", "topic": ""})
    assert reply["chat"].startswith("Genehmigt: Laufschuhe")
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][0]["status"] == "done")
    goal = agent.list_goals()[0]
    assert goal["tasks"][0]["title"] == "Laufschuhe im Fachgeschäft anprobieren"
    assert "- [ ] Laufschuhe im Fachgeschäft anprobieren" in (vault / "Ziele" / goal["slug"] / "ziel.md").read_text(encoding="utf-8")
    agent.telegram.clear_approval_buttons.assert_called_once_with("77")


def test_approving_research_writes_a_note_with_sources(tmp_path):
    agent, vault = make_agent(tmp_path, proposal=proposal("research", "Trainingspläne vergleichen", "Halbmarathon Trainingsplan"))
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, True)
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][0]["status"] == "done")
    notes = list((vault / "Ziele" / "halbmarathon-laufen").glob("Recherche *.md"))
    assert len(notes) == 1
    content = notes[0].read_text(encoding="utf-8")
    assert "# Recherche: Halbmarathon Trainingsplan" in content and "https://de.wikipedia.org/wiki/Laufen" in content
    assert agent.web_search.gather.call_args.args[0] == "Halbmarathon Trainingsplan"
    assert "1 Quellen" in agent.list_goals()[0]["proposals"][0]["result"]


def test_research_without_hits_retries_with_broader_queries(tmp_path):
    # Live 2026-09-26: der Suchbegriff war ein vom Modell erfundenes Wort — 0 Treffer.
    agent, vault = make_agent(tmp_path, proposal=proposal("research", "Satzbaufibel lesen", "Satzbaufibel Spanisch"))
    hit = [{"title": "Laufen", "url": "https://de.wikipedia.org/wiki/Laufen", "text": "x" * 300}]
    agent.web_search.gather.side_effect = lambda q, **kw: hit if q == "Halbmarathon laufen Laufplan erstellen" else []
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, True)
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][0]["status"] == "done")
    queries = [c.args[0] for c in agent.web_search.gather.call_args_list]
    # zweiter Versuch: das Teilziel, mit dem Zielthema davor (allein fand es live "Toki Pona")
    assert queries == ["Satzbaufibel Spanisch", "Halbmarathon laufen Laufplan erstellen"]
    assert "1 Quellen" in agent.list_goals()[0]["proposals"][0]["result"]


def test_off_topic_sources_are_dropped_by_a_jev_decision(tmp_path):
    agent, vault = make_agent(tmp_path, proposal=proposal("research", "Trainingspläne vergleichen", "Trainingsplan"))
    agent.web_search.gather.side_effect = lambda q, **kw: [
        {"title": "Toki Pona", "url": "https://de.wikipedia.org/wiki/Toki_Pona", "text": "Plansprache " * 30},
        {"title": "Laufen", "url": "https://de.wikipedia.org/wiki/Laufen", "text": "Laufen " * 60},
    ]

    def choose(question, options, context="", **kw):
        off = 0.97 if "Toki Pona" in context else 0.05
        return Choice(option="off_topic" if off > 0.5 else "fits", probabilities={"fits": 1 - off, "off_topic": off},
                      confidence=max(off, 1 - off), method="logprobs", model="qwen2.5:14b")
    agent.decisions.choose.side_effect = choose
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, True)
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][0]["status"] == "done")
    content = next((vault / "Ziele" / "halbmarathon-laufen").glob("Recherche *.md")).read_text(encoding="utf-8")
    assert "wiki/Laufen" in content and "Toki_Pona" not in content
    assert "Toki Pona" not in agent.router.ask.call_args.args[1][0]["content"]


def test_an_unusable_decision_keeps_the_source(tmp_path):
    agent, vault = make_agent(tmp_path, proposal=proposal("research", "Trainingspläne vergleichen", "Trainingsplan"))
    agent.decisions.choose.return_value = Choice(probabilities={"fits": 0.5, "off_topic": 0.5})  # method=fallback
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, True)
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][0]["status"] == "done")
    assert "1 Quellen" in agent.list_goals()[0]["proposals"][0]["result"]


def test_research_without_any_source_is_marked_as_unverified(tmp_path):
    agent, vault = make_agent(tmp_path, proposal=proposal("research", "Satzbaufibel lesen", "Satzbaufibel Spanisch"))
    agent.web_search.gather.return_value = []
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, True)
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][0]["status"] == "done")
    queries = [c.args[0] for c in agent.web_search.gather.call_args_list]
    assert queries == ["Satzbaufibel Spanisch", "Halbmarathon laufen Laufplan erstellen", "Halbmarathon laufen"]
    prompt = agent.router.ask.call_args.args[1][0]["content"]
    assert "KEINE Quellen" in prompt and "Quellennummern [n]" not in prompt
    content = next((vault / "Ziele" / "halbmarathon-laufen").glob("Recherche *.md")).read_text(encoding="utf-8")
    assert "Keine Quellen gefunden.** Alles hier ist Einschätzung" in content
    assert agent.list_goals()[0]["proposals"][0]["result"].startswith("Keine Quellen gefunden")


def test_approving_learn_starts_a_learn_session(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=proposal("learn", "Lauftechnik lernen", "Lauftechnik"))
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, True)
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][0]["status"] == "done")
    agent.learn_agent.start_threadsafe.assert_called_once_with("Lauftechnik", 60, "standard")


def test_approving_a_note_writes_it_and_a_failing_model_is_reported(tmp_path):
    agent, vault = make_agent(tmp_path, proposal=proposal("note", "Wochenplan schreiben", "Wochenplan"))
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, True)
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][0]["status"] == "done")
    assert (vault / "Ziele" / "halbmarathon-laufen" / "wochenplan-schreiben.md").exists()
    agent.router.ask.return_value = {"text": "Entschuldige", "source": "fallback"}
    # ein ANDERER Schritt — derselbe, schon erledigte würde nicht erneut vorgeschlagen
    agent.decisions.structured.side_effect = lambda cls, *a, **k: proposal("note", "Ernährungsplan schreiben", "Ernährung")
    agent.review_goal("Halbmarathon")
    agent.decide(None, True)
    assert wait_for(lambda: agent.list_goals()[0]["proposals"][-1]["status"] == "failed")


def test_telegram_callbacks_decide_and_foreign_callbacks_are_ignored(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    pid = agent.list_goals()[0]["proposals"][0]["id"]
    assert agent.handle_telegram_update({"callback_query": {"id": "c1", "data": "sd:approve:sd-123"}}) is False
    assert agent.handle_telegram_update({"message": {"text": "hi"}}) is False
    assert agent.handle_telegram_update({"callback_query": {"id": "c2", "data": f"goal:reject:{pid}"}}) is True
    assert agent.list_goals()[0]["proposals"][0]["status"] == "rejected"
    agent.telegram.answer_callback_query.assert_called_once()
    assert "schon entschieden" in agent.decide(pid, True)["message"]     # doppelter Klick wirkt nicht


def test_quiet_hours_suppress_telegram_but_not_the_proposal(tmp_path, monkeypatch):
    agent, _ = make_agent(tmp_path, proposal=proposal())
    monkeypatch.setattr(agent, "_quiet_now", lambda: True)
    agent.create_goal("Halbmarathon")
    assert agent.review_goal("Halbmarathon")["ok"]
    agent.telegram.send_inline_buttons.assert_not_called()


def test_pending_notice_is_one_sentence_once(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    assert agent.pending_notice() is None
    agent.review_goal("Halbmarathon")
    notice = agent.pending_notice()
    assert notice == "Zu deinem Ziel „Halbmarathon laufen“ hätte ich einen nächsten Schritt: Laufschuhe im Fachgeschäft anprobieren."
    assert agent.pending_notice() is None


def test_old_proposals_expire(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    goal = agent.list_goals()[0]
    goal["proposals"][0]["created_at"] = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    agent._write(goal)
    agent.review_goal("Halbmarathon")
    statuses = [p["status"] for p in agent.list_goals()[0]["proposals"]]
    assert statuses == ["expired", "pending"]


def test_a_failed_review_retries_sooner(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=None)
    agent.create_goal("Halbmarathon")
    result = agent.review_goal("Halbmarathon")
    assert result["ok"] is False and "später" in result["message"]
    next_review = datetime.fromisoformat(agent.list_goals()[0]["next_review"])
    assert next_review - datetime.now(timezone.utc) < timedelta(hours=3)


# ---------------------------------------------------------------------------
# Status, fällige Prüfungen, Befehle
# ---------------------------------------------------------------------------
def test_pause_resume_achieve_and_cancel_archives(tmp_path):
    agent, vault = make_agent(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    assert "pausiert" in agent.handle_command(parse_goal_command("Pausiere mein Ziel Halbmarathon"))["chat"]
    assert agent.list_goals()[0]["proposals"][0]["status"] == "expired"
    paused_review = agent.review_goal("Halbmarathon")
    assert paused_review["ok"] is False and "pausiert" in paused_review["message"]   # pausierte Ziele werden nicht geprüft
    assert "läuft wieder" in agent.set_status("Halbmarathon", "active")["message"]
    assert "Glückwunsch" in agent.set_status("Halbmarathon", "achieved")["message"]
    assert "archiv" in agent.set_status("Halbmarathon", "cancelled")["message"]
    assert (vault / "Ziele" / ".archiv" / "halbmarathon-laufen" / "ziel.md").exists()
    assert agent.list_goals() == []


def test_due_reviews_only_when_idle(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    assert agent.due_goals() == []                                      # erste Prüfung erst nach ~10 Minuten
    goal = agent.list_goals()[0]
    goal["next_review"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    agent._write(goal)
    assert agent.run_due_reviews(is_idle=lambda: False) == []
    results = agent.run_due_reviews(is_idle=lambda: True)
    assert results and results[0]["ok"] and agent.due_goals() == []
    agent.enabled = False
    assert agent.run_due_reviews(is_idle=lambda: True) == []


def test_list_and_status_commands(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=proposal())
    assert "noch keine Ziele" in agent.handle_command({"action": "list"})["chat"]
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    assert agent.handle_command({"action": "list"})["chat"] == "Deine Ziele: Halbmarathon laufen (0 %, aktiv)."
    status = agent.handle_command({"action": "status", "topic": "Halbmarathon"})["chat"]
    assert "0 von 3 Teilzielen" in status and "Offener Vorschlag: Laufschuhe" in status
    state = agent.public_state()
    assert state["vault_ok"] and state["goals"][0]["pending"]["kind"] == "task"
    assert state["goals"][0]["type_label"] == "Persönlich"


def test_proactive_agent_mentions_a_goal_proposal_once_after_facts():
    from backend.services.proactive_agent import ProactiveAgent

    goal_agent = MagicMock()
    goal_agent.pending_notice.side_effect = ["Zu deinem Ziel „X“ hätte ich einen nächsten Schritt: Y.", None]
    memory = MagicMock(pending_fact_notice="Du magst Tee.")
    agent = ProactiveAgent({}, None, memory_service=memory, goal_agent=goal_agent)
    assert agent.maybe_get_message() == "Kurz notiert: Du magst Tee."          # Fakt zuerst
    assert agent.maybe_get_message().startswith("Zu deinem Ziel „X“")
    goal_agent.pending_notice.side_effect = RuntimeError("kaputt")
    agent.maybe_get_message()                                                   # nie ein Absturz


def test_a_repeated_proposal_is_retried_once_and_then_dropped(tmp_path):
    """Testkampagne 2026-09-25: das echte Modell schlug einen abgelehnten Schritt wortgleich erneut vor."""
    agent, _ = make_agent(tmp_path, proposal=proposal())
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, False)
    other = ActionProposal(title="Laufgruppe in der Nähe suchen", kind="research", query="Lauftreff")
    answers = iter([proposal(), other])                       # 1. Versuch Wiederholung, 2. Versuch neu
    agent.decisions.structured.side_effect = lambda cls, system, prompt, **kw: (setattr(agent.decisions, "last_prompt", prompt), next(answers))[1]
    result = agent.review_goal("Halbmarathon")
    assert result["proposal"]["title"] == "Laufgruppe in der Nähe suchen"
    assert "wurde schon abgelehnt oder erledigt" in agent.decisions.last_prompt
    agent.decide(None, False)
    agent.decisions.structured.side_effect = lambda cls, system, prompt, **kw: proposal(title="Laufschuhe im Fachgeschäft anprobieren!")
    result = agent.review_goal("Halbmarathon")
    assert result["ok"] is False                             # zweimal Wiederholung -> lieber kein Vorschlag
    assert [p["status"] for p in agent.list_goals()[0]["proposals"]] == ["rejected", "rejected"]


def test_semantic_repeats_are_caught_with_jev_probabilities(tmp_path):
    """Testkampagne 2026-09-25: "SEO-Tools finden" -> "SEO-Tool erkunden" ist für die Wortprüfung verschieden."""
    from backend.services.decisions import Choice

    agent, _ = make_agent(tmp_path, proposal=proposal(title="SEO-Tools finden", kind="research"))
    agent.create_goal("Halbmarathon")
    agent.review_goal("Halbmarathon")
    agent.decide(None, False)
    agent.decisions.choose.side_effect = lambda q, options, context="": Choice(
        option="yes", probabilities={"yes": 0.9, "no": 0.1}, confidence=0.9, method="logprobs")
    candidate = ActionProposal(title="SEO-Tool erkunden", kind="research")
    assert agent._is_repeat(candidate, agent.list_goals()[0]) == "SEO-Tools finden"
    context = agent.decisions.choose.call_args.kwargs["context"]
    assert "SEO-Tool erkunden" in context and "- SEO-Tools finden" in context
    agent.decisions.choose.side_effect = lambda q, options, context="": Choice(
        option="no", probabilities={"yes": 0.2, "no": 0.8}, confidence=0.8, method="logprobs")
    assert agent._is_repeat(candidate, agent.list_goals()[0]) is None


# ---- Live-Test 2026-09-26: Horizont vom heutigen Datum aus, überprüfbare Teilziele, echte Suchbegriffe ----
def test_the_plan_prompt_knows_today_so_a_deadline_becomes_a_real_horizon(tmp_path):
    agent, _ = make_agent(tmp_path)
    agent.create_goal("Bis zum Sommer 2027 fließend Spanisch sprechen")
    system, prompt = agent.decisions.structured.call_args.args[1:3]
    assert prompt.startswith(f"Heute ist der {datetime.now().strftime('%d.%m.%Y')}.")
    assert "Bis zum Sommer 2027" in prompt and "rechne vom heutigen Datum aus" in system
    assert "überprüfbaren Ergebnis" in system


def test_the_proposal_prompt_asks_for_real_search_terms_and_checkable_steps(tmp_path):
    agent, _ = make_agent(tmp_path, proposal=None)
    goal = agent.create_goal("Halbmarathon laufen")["goal"]
    agent.review_goal(goal["slug"], force=True, notify=False)
    system = agent.decisions.structured.call_args.args[1]
    assert "nie erfundene Wörter" in system and "wie viel, bis wann" in system
