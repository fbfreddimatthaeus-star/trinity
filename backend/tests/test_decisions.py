"""Jev-Prinzip (2026-09-25): Entscheidungs-Katalog und DecisionEngine."""
from __future__ import annotations

import math
from unittest.mock import MagicMock

import pytest

from backend.services.decisions import (
    ActionProposal, BuilderValidation, Choice, DecisionEngine, GoalPlan, QualityScore, RoutingDecision,
    StageCommand, WindowsCommand, extract_json, normalize_goal_type, parse_decision, strip_think,
)
from backend.services.local_llm_service import LocalLLMError


# ---------------------------------------------------------------------------
# Parsen
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("raw, expected", [
    ('{"a": 1}', {"a": 1}),
    ('```json\n{"a": 2}\n```', {"a": 2}),
    ('Hier ist das Ergebnis: {"a": {"b": "}"}} — fertig.', {"a": {"b": "}"}}),
    ("<think>überlege {nicht json}</think>\n{\"a\": 3}", {"a": 3}),
    ("kein json", None),
    ("", None),
])
def test_extract_json(raw, expected):
    assert extract_json(raw) == expected


def test_strip_think_removes_reasoning_and_unclosed_blocks():
    assert strip_think("<think>lang</think>Antwort") == "Antwort"
    assert strip_think("<think>abgebrochen ohne Ende") == ""
    assert strip_think(None) == ""


def test_parse_decision_never_raises():
    assert parse_decision(QualityScore, "Müll", default="x") == "x"
    assert parse_decision(GoalPlan, '{"title": ""}', default=None) is None   # Titel Pflicht
    assert parse_decision(GoalPlan, ["liste"], default=None) is None


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
def test_quality_score_clamps_and_keeps_bad_scores_consistent():
    score = QualityScore.model_validate({"score": 9, "category": "Seltsam", "issues": "nur ein Satz", "confidence": 3})
    assert score.score == 5.0 and score.category == "other" and score.issues == ["nur ein Satz"] and score.confidence == 1.0
    bad = QualityScore.model_validate({"score": 2, "needs_improvement": False})
    assert bad.needs_improvement is True                 # Note < 3 ohne Flag ist ein Widerspruch
    assert QualityScore(score=5).reward == 1.0 and QualityScore(score=1).reward == 0.0
    assert QualityScore.model_validate({"score": "nan?"}).score == 3.0


def test_windows_command_normalizes_unknown_actions_and_args():
    cmd = WindowsCommand.model_validate({"action": "format_disk", "args": {"name": None, "n": 3, "list": [1]}})
    assert cmd.action == "unknown"
    assert cmd.args == {"n": "3", "list": "[1]"}
    assert WindowsCommand.model_validate({"action": "open_app", "args": None}).args == {}
    assert WindowsCommand.model_validate({"action": None}).action == "unknown"
    assert "open_app" in WindowsCommand.llm_json_schema()["properties"]["action"]["enum"]


def test_stage_command_still_behaves_like_step_one():
    cmd = StageCommand.model_validate({"action": "clear", "src": None, "kind": None})
    assert (cmd.action, cmd.kind, cmd.src) == ("clear", "unknown", "")


def test_goal_plan_normalizes_types_and_milestone_objects():
    plan = GoalPlan.model_validate({
        "title": ' "Halbmarathon laufen" ', "type": "Persönlich",
        "milestones": [{"title": "10 km schaffen"}, "Plan erstellen", "", None],
        "success_criteria": "unter 2 Stunden",
    })
    assert plan.title == "Halbmarathon laufen" and plan.goal_type == "personal"
    assert plan.milestones == ["10 km schaffen", "Plan erstellen"]
    assert plan.success_criteria == ["unter 2 Stunden"]
    assert normalize_goal_type("Geschäftlich") == "business" and normalize_goal_type("tech-stack") == "technical"


def test_action_proposal_only_allows_safe_kinds():
    p = ActionProposal.model_validate({"title": "Mail an Investor senden", "kind": "send_email", "effort_minutes": "9999"})
    assert p.kind == "task" and p.effort_minutes == 480
    assert ActionProposal.model_validate({"title": "x", "kind": "research"}).kind == "research"


def test_routing_decision_and_builder_validation_defaults():
    d = RoutingDecision(task_type="default", model="qwen2.5:14b", confidence=7, method="magic")
    assert d.confidence == 1.0 and d.method == "rule"
    assert BuilderValidation(probability=-1).probability == 0.0


# ---------------------------------------------------------------------------
# DecisionEngine.choose — echte Wahrscheinlichkeiten aus logprobs
# ---------------------------------------------------------------------------
def make_engine(distribution=None, side_effect=None, loaded=True, **settings):
    local = MagicMock()
    if side_effect is not None:
        local.first_token_distribution.side_effect = side_effect
    else:
        local.first_token_distribution.return_value = distribution or []
    local.is_model_loaded.return_value = loaded
    cfg = {"local_llm": {"primary_model": "qwen2.5:14b"}, "jev": settings}
    return DecisionEngine(cfg, local_llm_service=local), local


def test_choose_turns_first_token_logprobs_into_a_distribution():
    engine, local = make_engine([("A", math.log(0.6)), (" B", math.log(0.3)), ("b", math.log(0.05)), ("Hallo", -0.1)])
    choice = engine.choose("Befehl?", {"yes": "Ja", "no": "Nein"}, context="Nachricht: x")
    assert choice.method == "logprobs" and choice.option == "yes" and choice.usable
    assert choice.probabilities["yes"] == pytest.approx(0.6 / 0.95)
    assert choice.probabilities["no"] == pytest.approx(0.35 / 0.95)
    assert choice.entropy > 0 and choice.model == "qwen2.5:14b"   # Standard: das Hauptmodell (0.5b war zu schwach)
    prompt = local.first_token_distribution.call_args.args[2][0]["content"]
    assert "A) Ja" in prompt and "B) Nein" in prompt and "Nachricht: x" in prompt
    assert local.first_token_distribution.call_args.kwargs["timeout"] == 10.0   # Modell geladen -> kurzes Limit


def test_choose_waits_longer_when_the_model_must_be_loaded_first():
    engine, local = make_engine([("A", 0.0)], loaded=False)
    engine.choose("?", {"a": "x", "b": "y"})
    assert local.first_token_distribution.call_args.kwargs["timeout"] == 45.0


def test_choose_falls_back_honestly():
    engine, _ = make_engine(side_effect=LocalLLMError("aus", kind="unreachable"))
    choice = engine.choose("?", {"a": "x", "b": "y"})
    assert choice.method == "fallback" and choice.option is None and not choice.usable
    assert choice.probabilities == {"a": 0.5, "b": 0.5}
    engine2, _ = make_engine([("Hallo", -0.1)])                     # kein Options-Buchstabe unter den Top-Tokens
    assert engine2.choose("?", {"a": "x", "b": "y"}).method == "fallback"
    assert DecisionEngine({"jev": {"enabled": False}}).choose("?", {"a": "x"}).method == "fallback"
    assert DecisionEngine({}).choose("?", {}).method == "fallback"


def test_choose_prefers_colibri_brio_when_configured():
    colibri = MagicMock(enabled=True, model="glm-5.2")
    colibri.brio.return_value = {"probabilities": [0.2, 0.8], "entropy": 0.5}
    engine = DecisionEngine({"colibri": {"use_for_decisions": True}}, local_llm_service=MagicMock(), colibri_service=colibri)
    choice = engine.choose("?", {"a": "x", "b": "y"})
    assert choice.method == "brio" and choice.option == "b" and choice.confidence == pytest.approx(0.8)
    engine.local.first_token_distribution.assert_not_called()


def test_choose_uses_ollama_when_brio_fails():
    colibri = MagicMock(enabled=True)
    colibri.brio.side_effect = RuntimeError("down")
    local = MagicMock()
    local.first_token_distribution.return_value = [("B", 0.0)]
    engine = DecisionEngine({"colibri": {"use_for_decisions": True}}, local_llm_service=local, colibri_service=colibri)
    assert engine.choose("?", {"a": "x", "b": "y"}).option == "b"


# ---------------------------------------------------------------------------
# DecisionEngine.structured — JSON-Schema über den ModelRouter
# ---------------------------------------------------------------------------
def test_structured_passes_the_schema_to_the_router_and_validates():
    router = MagicMock()
    router.ask.return_value = {"text": '{"score": 4, "needs_improvement": false, "category": "ok", "issues": []}',
                               "source": "ollama-qwen2.5:14b"}
    engine = DecisionEngine({}, model_router=router)
    score = engine.structured(QualityScore, "sys", "prompt", task_type="decision", timeout_seconds=30)
    assert isinstance(score, QualityScore) and score.score == 4
    kwargs = router.ask.call_args.kwargs
    assert kwargs["response_format"] == QualityScore.llm_json_schema()
    assert kwargs["timeout_seconds"] == 30 and kwargs["task_type"] == "decision"


def test_structured_returns_default_on_fallback_garbage_or_exception():
    router = MagicMock()
    engine = DecisionEngine({}, model_router=router)
    router.ask.return_value = {"text": "Entschuldige", "source": "fallback"}
    assert engine.structured(QualityScore, "s", "p", default="d") == "d"
    router.ask.return_value = {"text": "keine Ahnung", "source": "ollama-x"}
    assert engine.structured(QualityScore, "s", "p") is None
    router.ask.side_effect = RuntimeError("kaputt")
    assert engine.structured(QualityScore, "s", "p", default=1) == 1
    assert engine.stats["structured_fallback"] == 3
    assert DecisionEngine({}).structured(QualityScore, "s", "p", default=0) == 0


def test_structured_output_can_be_switched_off():
    router = MagicMock()
    router.ask.return_value = {"text": '{"score": 3}', "source": "ollama-x"}
    DecisionEngine({"jev": {"structured_output": False}}, model_router=router).structured(QualityScore, "s", "p")
    assert "response_format" not in router.ask.call_args.kwargs


def test_public_state_lists_recent_decisions():
    engine, _ = make_engine([("A", 0.0)])
    engine.choose("Frage?", {"a": "x", "b": "y"})
    state = engine.public_state()
    assert state["stats"]["choose"] == 1 and state["recent"][-1]["question"] == "Frage?"
    assert isinstance(Choice().probabilities, dict)
