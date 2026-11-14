"""ModelRouter-Erweiterungen vom 2026-09-25: Jev (response_format,
RoutingDecision je Aufruf), Colibri als Provider, gelernter Fugu-Router
(shadow/active). Ohne die neuen Dienste: unverändertes Verhalten (test_model_router.py)."""
from __future__ import annotations

from unittest.mock import MagicMock

from backend.services.colibri_service import ColibriError
from backend.services.decisions import RoutingDecision
from backend.services.fugu_router import LearnedRoute
from backend.services.llm_service import FALLBACK_TEXT
from backend.services.local_llm_service import LocalLLMError
from backend.services.model_router import ModelRouter, interactive_turn

MSG = [{"role": "user", "content": "Warum ist der Himmel blau?"}]
SETTINGS = {"local_llm": {"primary_model": "qwen2.5:14b", "fallback_model": "deepseek-r1:14b", "code_model": "qwen2.5-coder:14b"}}


def make_router(local_side_effect=None, colibri=None, fugu=None, llm_routing=None):
    settings = dict(SETTINGS)
    if llm_routing:
        settings["llm_routing"] = llm_routing
    local = MagicMock()
    local.ask.side_effect = local_side_effect or (lambda model, *a, **k: f"Antwort von {model}")
    local.loaded_vram_bytes.return_value = 0
    llm = MagicMock()
    llm.ask.return_value = FALLBACK_TEXT
    return ModelRouter(settings, llm, local, colibri_service=colibri, fugu_router=fugu), local, llm


# ---------------------------------------------------------------------------
# Jev
# ---------------------------------------------------------------------------
def test_response_format_reaches_only_the_local_call():
    router, local, _ = make_router()
    schema = {"type": "object"}
    router.ask("sys", MSG, task_type="code", response_format=schema)
    assert local.ask.call_args.kwargs["response_format"] == schema
    router.ask("sys", MSG)
    assert "response_format" not in local.ask.call_args.kwargs      # gilt nur für den einen Aufruf


def test_every_call_leaves_a_routing_decision():
    router, _, _ = make_router()
    # seit 2026-10-27 geht „reasoning“ zum Hauptmodell (Nutzer-Entscheidung); „decision“ bleibt beim Rückfallmodell
    router.ask("sys", MSG, task_type="decision")
    decision = router.last_decision()
    assert isinstance(decision, RoutingDecision)
    assert decision.task_type == "decision" and decision.model == "deepseek-r1:14b" and decision.method == "rule"
    assert decision.outcome_source == "ollama-deepseek-r1:14b" and decision.attempts == 1 and decision.latency_ms >= 0
    assert decision.reason == "llm_routing.decision"


def test_routing_decision_counts_fallback_attempts():
    def flaky(model, *a, **k):
        if model == "qwen2.5:14b":
            raise LocalLLMError("timeout", kind="timeout")
        return "ok"
    router, _, _ = make_router(local_side_effect=flaky)
    router.ask("sys", MSG)
    decision = router.last_decision()
    assert decision.model == "qwen2.5:14b" and decision.outcome_source == "ollama-deepseek-r1:14b" and decision.attempts == 2


def test_research_decision_names_claude():
    router, _, _ = make_router()
    router.ask("sys", MSG, task_type="research")
    assert router.last_decision().model == "claude"


# ---------------------------------------------------------------------------
# Colibri
# ---------------------------------------------------------------------------
def colibri_mock(allows=True, text="GLM-Antwort"):
    colibri = MagicMock()
    colibri.allows.return_value = allows
    colibri.chat.return_value = {"text": text, "model": "glm-5.2"}
    return colibri


def test_colibri_answers_allowed_background_task_types():
    colibri = colibri_mock()
    router, local, _ = make_router(colibri=colibri, llm_routing={"deep": {"provider": "colibri"}})
    result = router.ask("sys", MSG, task_type="deep", timeout_seconds=600)
    assert result == {"text": "GLM-Antwort", "source": "colibri-glm-5.2"}
    local.ask.assert_not_called()
    colibri.allows.assert_called_with("deep", interactive=False)
    # (t + 600) - t ist bei stehender Windows-Uhr 600.0000000000005 — Rundung, kein Überziehen (2026-10-22)
    assert 0 < colibri.chat.call_args.kwargs["timeout"] <= 600 + 1e-6


def test_colibri_is_never_asked_during_an_interactive_turn_unless_allowed():
    colibri = colibri_mock(allows=False)
    router, local, _ = make_router(colibri=colibri, llm_routing={"default": {"provider": "colibri"}})
    with interactive_turn():
        result = router.ask("sys", MSG)
    colibri.allows.assert_called_with("default", interactive=True)
    colibri.chat.assert_not_called()
    assert result["source"] == "ollama-qwen2.5:14b"


def test_colibri_failure_falls_back_to_local_models():
    colibri = colibri_mock()
    colibri.chat.side_effect = ColibriError("weg", kind="unreachable")
    router, _, _ = make_router(colibri=colibri, llm_routing={"deep": {"provider": "colibri"}})
    result = router.ask("sys", MSG, task_type="deep")
    assert result["source"] == "ollama-qwen2.5:14b"
    assert "colibri:unreachable" in router.last_failure().get("cloud", [])


def test_colibri_provider_without_service_is_just_local():
    router, _, _ = make_router(llm_routing={"deep": {"provider": "colibri"}})
    assert router.ask("sys", MSG, task_type="deep")["source"] == "ollama-qwen2.5:14b"


# ---------------------------------------------------------------------------
# Fugu (gelerntes Routing)
# ---------------------------------------------------------------------------
def fugu_mock(model="deepseek-r1:14b", act=True, confidence=0.93):
    fugu = MagicMock()
    fugu.decide.return_value = LearnedRoute(model, confidence, act=act, scores={model: 0.8, "qwen2.5:14b": 0.5}, reason="gelernt")
    return fugu


def test_learned_router_is_ignored_outside_interactive_turns():
    fugu = fugu_mock()
    router, local, _ = make_router(fugu=fugu)
    router.ask("sys", MSG)                                   # z.B. Fakt-Extraktion im Hintergrund
    fugu.decide.assert_not_called()
    assert local.ask.call_args.args[0] == "qwen2.5:14b"


def test_shadow_mode_only_records_the_learned_choice():
    fugu = fugu_mock(act=False, confidence=0.7)
    router, local, _ = make_router(fugu=fugu)
    with interactive_turn():
        router.ask("sys", MSG)
    assert local.ask.call_args.args[0] == "qwen2.5:14b"
    decision = router.last_decision()
    assert decision.method == "rule" and decision.learned_choice == "deepseek-r1:14b"
    assert decision.learned_confidence == 0.7 and decision.alternatives["deepseek-r1:14b"] == 0.8
    fugu.decide.assert_called_once_with("Warum ist der Himmel blau?", "chat", rule_model="qwen2.5:14b")


def test_active_mode_routes_to_the_learned_model_with_normal_fallbacks():
    fugu = fugu_mock()
    calls = []

    def local_ask(model, *a, **k):
        calls.append(model)
        if model == "deepseek-r1:14b":
            raise LocalLLMError("weg", kind="model_missing")
        return "ok"
    router, _, _ = make_router(fugu=fugu, local_side_effect=local_ask)
    with interactive_turn():
        result = router.ask("sys", MSG)
    assert calls == ["deepseek-r1:14b", "qwen2.5:14b"]          # gelernte Wahl zuerst, dann die übliche Kette
    assert result["source"] == "ollama-qwen2.5:14b"
    decision = router.last_decision()
    assert decision.method == "learned" and decision.model == "deepseek-r1:14b" and decision.reason == "gelernt"


def test_learned_routing_is_skipped_for_structured_internal_decisions():
    fugu = fugu_mock()
    router, local, _ = make_router(fugu=fugu)
    with interactive_turn():
        router.ask("sys", MSG, task_type="code", response_format={"type": "object"})
    fugu.decide.assert_not_called()


def test_a_crashing_learned_router_never_breaks_an_answer():
    fugu = MagicMock()
    fugu.decide.side_effect = RuntimeError("kaputt")
    router, _, _ = make_router(fugu=fugu)
    with interactive_turn():
        assert router.ask("sys", MSG)["source"] == "ollama-qwen2.5:14b"
