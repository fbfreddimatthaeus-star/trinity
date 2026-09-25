"""FuguRouter (2026-09-25): Merkmale, Belohnungen aus dem Log, Lernen, Entscheiden."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from backend.services import fugu_router
from backend.services.fugu_router import (
    BASE_REWARD, CORRECTION_REWARD, FAILED_REWARD, PRAISE_REWARD, REASK_REWARD, FuguRouter, arm_from_source,
    collect_samples, featurize,
)

T0 = datetime(2026, 9, 25, 10, 0, tzinfo=timezone.utc)


def ts(seconds: float) -> str:
    return (T0 + timedelta(seconds=seconds)).isoformat()


def interaction(text, source="ollama-qwen2.5:14b", intent="default", at=0.0, meta=None, answer="Antwort"):
    return {"type": "interaction", "timestamp": ts(at), "user_text": text, "trinity_text": answer,
            "intent": intent, "source": source, "meta": meta or {}}


# ---------------------------------------------------------------------------
# Merkmale
# ---------------------------------------------------------------------------
def test_featurize_is_deterministic_normalized_and_has_a_bias():
    a = featurize("Warum ist der Himmel blau?", "reasoning")
    b = featurize("Warum ist der Himmel blau?", "reasoning")
    assert np.array_equal(a, b) and a[0] == 1.0
    assert np.linalg.norm(a[1:]) == pytest.approx(1.0)
    assert not np.array_equal(a, featurize("Warum ist der Himmel blau?", "default"))   # task_type zählt
    assert featurize("", "default")[0] == 1.0


def test_arm_from_source():
    assert arm_from_source("ollama-qwen2.5:14b") == "qwen2.5:14b"
    assert arm_from_source("claude") == "claude"
    assert arm_from_source("cloud-groq") == "cloud:groq"
    assert arm_from_source("colibri-glm-5.2") == "colibri"
    assert arm_from_source("fallback") is None and arm_from_source("orchestrator") is None


# ---------------------------------------------------------------------------
# Belohnungen
# ---------------------------------------------------------------------------
def test_rewards_from_follow_up_messages():
    entries = [
        interaction("Wie hoch ist der Eiffelturm?", at=0),
        interaction("Nein, das stimmt nicht", at=30),
        interaction("Erklär mir Photosynthese", at=1000),
        interaction("Danke, super erklärt!", at=1040),
        interaction("Was kostet ein Tesla Model 3 in Deutschland", at=5000),
        interaction("was kostet ein tesla model 3 in deutschland aktuell", at=5060),
        interaction("Wie wird das Wetter?", at=9000),
    ]
    rewards = {s.text: s.reward for s in collect_samples(entries)}
    assert rewards["Wie hoch ist der Eiffelturm?"] == CORRECTION_REWARD
    assert rewards["Erklär mir Photosynthese"] == PRAISE_REWARD
    assert rewards["Was kostet ein Tesla Model 3 in Deutschland"] == REASK_REWARD
    assert rewards["Wie wird das Wetter?"] == BASE_REWARD


def test_late_follow_ups_do_not_count():
    entries = [interaction("Frage eins", at=0), interaction("nein", at=600)]
    assert collect_samples(entries)[0].reward == BASE_REWARD


def test_feedback_overrides_everything_via_turn_id():
    entries = [
        interaction("Frage mit Daumen", at=0, meta={"turn_id": "abc123"}),
        interaction("falsch!", at=10),
        {"type": "feedback", "turn_id": "abc123", "rating": "up"},
    ]
    sample = collect_samples(entries)[0]
    assert sample.reward == 1.0 and sample.kind == "feedback"


def test_failed_planned_model_becomes_a_negative_example_and_latency_costs():
    entries = [interaction("Lange Frage zu Physik", source="ollama-qwen2.5:14b",
                           meta={"routing": {"model": "deepseek-r1:14b", "latency_ms": 48000}})]
    samples = {s.arm: s for s in collect_samples(entries)}
    assert samples["deepseek-r1:14b"].reward == FAILED_REWARD and samples["deepseek-r1:14b"].kind == "failure"
    assert samples["qwen2.5:14b"].reward == pytest.approx(BASE_REWARD - 0.25)


def test_orchestrator_quick_and_fallback_entries_are_not_samples():
    entries = [
        interaction("Öffne den Builder", source="orchestrator", intent="builder"),
        interaction("Hallo", intent="quick"),
        interaction("Frage", source="fallback"),
        {"type": "state_transition", "state": "idle"},
    ]
    assert collect_samples(entries) == []


def test_verifier_scores_become_samples():
    entries = [{"type": "quality_score", "question": "Beweise Satz X", "task_type": "reasoning",
                "arm": "deepseek-r1:14b", "score": 5, "timestamp": ts(0)}]
    sample = collect_samples(entries)[0]
    assert (sample.arm, sample.reward, sample.kind, sample.task_type) == ("deepseek-r1:14b", 1.0, "verifier", "reasoning")


# ---------------------------------------------------------------------------
# Lernen + Entscheiden
# ---------------------------------------------------------------------------
MATH = ["Beweise dass die Wurzel aus zwei irrational ist", "Löse die Gleichung x hoch zwei minus vier",
        "Berechne das Integral von sinus", "Zeige per Induktion die Summenformel", "Leite die Ableitung von x mal log x her",
        "Wie beweist man den Satz des Pythagoras", "Berechne die Wahrscheinlichkeit beim Würfeln", "Löse das lineare Gleichungssystem"]
TALK = ["Wie war dein Tag", "Erzähl mir einen Witz", "Was sollen wir heute kochen", "Hast du einen Filmtipp",
        "Wie geht es dir", "Was machst du gerade", "Sag mal was Nettes", "Wie ist das Wetter bei dir"]


def training_entries(repeat=3):
    entries = []
    for r in range(repeat):
        for i, text in enumerate(MATH):
            entries.append({"type": "quality_score", "question": f"{text} {r}", "task_type": "reasoning",
                            "arm": "deepseek-r1:14b", "score": 5, "timestamp": ts(r * 100 + i)})
            entries.append({"type": "quality_score", "question": f"{text} {r}", "task_type": "reasoning",
                            "arm": "qwen2.5:14b", "score": 2, "timestamp": ts(r * 100 + i)})
        for i, text in enumerate(TALK):
            entries.append({"type": "quality_score", "question": f"{text} {r}", "task_type": "default",
                            "arm": "qwen2.5:14b", "score": 5, "timestamp": ts(r * 100 + 50 + i)})
            entries.append({"type": "quality_score", "question": f"{text} {r}", "task_type": "default",
                            "arm": "deepseek-r1:14b", "score": 2, "timestamp": ts(r * 100 + 50 + i)})
    return entries


def make_router(mode="active", loaded=None, **extra):
    local = MagicMock()
    local.loaded_models.return_value = loaded if loaded is not None else ["qwen2.5:14b", "deepseek-r1:14b"]
    settings = {"fugu": {"router_mode": mode, "min_samples_per_arm": 10, "min_total_samples": 20, **extra},
                "local_llm": {"primary_model": "qwen2.5:14b", "fallback_model": "deepseek-r1:14b", "code_model": "qwen2.5-coder:14b"}}
    return FuguRouter(settings, local_llm_service=local)


def test_router_learns_which_model_is_better_for_which_kind_of_question():
    router = make_router()
    stats = router.train(training_entries())
    assert stats["samples"] == 96 and stats["arms"]["deepseek-r1:14b"]["samples"] == 48
    maths = router.decide("Beweise dass es unendlich viele Primzahlen gibt", "reasoning", rule_model="qwen2.5:14b")
    assert maths.model == "deepseek-r1:14b" and maths.act is True and maths.confidence >= 0.8
    chat = router.decide("Erzähl mir was Lustiges über deinen Tag", "default", rule_model="qwen2.5:14b")
    assert chat.model == "qwen2.5:14b" and chat.act is False          # Regel und Gelerntes sind sich einig
    assert Path(fugu_router.STATE_PATH).exists()
    assert json.loads(Path(fugu_router.STATE_PATH).read_text(encoding="utf-8"))["samples"] == 96


def test_shadow_mode_never_acts():
    router = make_router(mode="shadow")
    router.train(training_entries())
    decision = router.decide("Beweise dass es unendlich viele Primzahlen gibt", "reasoning", rule_model="qwen2.5:14b")
    assert decision.model == "deepseek-r1:14b" and decision.act is False
    assert router.decisions["shadow_disagree"] == 1


def test_not_enough_data_never_acts():
    router = make_router(min_samples_per_arm=100)
    router.train(training_entries())
    decision = router.decide("Beweise den Satz", "reasoning", rule_model="qwen2.5:14b")
    assert decision is None or decision.act is False


def test_switch_penalty_keeps_the_loaded_model_when_the_gain_is_small():
    router = make_router(loaded=["qwen2.5:14b"], switch_penalty=0.9)
    router.train(training_entries())
    decision = router.decide("Beweise dass es unendlich viele Primzahlen gibt", "reasoning", rule_model="qwen2.5:14b")
    assert decision.model == "qwen2.5:14b" and decision.act is False


def test_off_mode_other_task_types_and_untrained_return_none():
    assert make_router(mode="off").decide("x", "default") is None
    router = make_router()
    assert router.decide("x", "default") is None                    # noch nie trainiert
    router.train(training_entries())
    assert router.decide("x", "code") is None                        # Code bleibt beim Coder (nicht in task_types)


def test_train_on_real_log_file_through_self_optimize(tmp_path, monkeypatch):
    from backend.services import self_optimize
    self_optimize.log_interaction("Hallo Trinity", "Hi", intent="default", source="ollama-qwen2.5:14b")
    stats = make_router().train()
    assert stats["samples"] == 1 and "qwen2.5:14b" in stats["arms"]
    assert stats["evaluation"]["note"]


def test_evaluation_reports_error_against_the_naive_baseline():
    router = make_router()
    stats = router.train(training_entries(repeat=4))
    evaluation = stats["evaluation"]
    assert evaluation["test_samples"] >= 20
    assert evaluation["mae"] <= evaluation["baseline_mae"]            # das Modell schlägt "immer den Durchschnitt"
    assert stats["ready"] is True


def test_set_mode_and_due():
    router = make_router(mode="shadow")
    assert router.due() is True
    router.train([])
    assert router.due() is False
    assert router.set_mode("ACTIVE") == "active" and router.set_mode("quatsch") == "shadow"
