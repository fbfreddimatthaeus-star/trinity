"""FuguCoordinator (2026-09-25): Erkennung, Thinker/Worker/Verifier, Jobs, Hintergrund-Vergleich."""
from __future__ import annotations

import json
import time
from unittest.mock import MagicMock

import pytest

from backend.agents.fugu_coordinator import FuguCoordinator, parse_deep_command
from backend.agents.orchestrator import classify_intent
from backend.services import self_optimize
from backend.services.fugu_router import FuguRouter, LearnedRoute
from backend.services.local_llm_service import LocalLLMError

SETTINGS = {"local_llm": {"primary_model": "qwen2.5:14b", "fallback_model": "deepseek-r1:14b", "code_model": "qwen2.5-coder:14b"}}


# ---------------------------------------------------------------------------
# Erkennung
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text, mode, question", [
    ("Denk gründlich nach: Soll ich eine Wärmepumpe kaufen?", "ensemble", "Soll ich eine Wärmepumpe kaufen?"),
    ("Soll ich die Stelle annehmen? Denk bitte gründlich darüber nach.", "ensemble", "Soll ich die Stelle annehmen?"),
    ("Trinity, denk mal richtig gründlich nach, warum mein Code langsam ist", "ensemble", "warum mein Code langsam ist"),
    ("Lass mehrere Modelle über die Frage nachdenken, ob Rust oder Go besser ist", "ensemble",
     "die Frage nachdenken, ob Rust oder Go besser ist"),
    ("Frag das große Modell: Was ist die Riemannsche Vermutung?", "colibri", "Was ist die Riemannsche Vermutung?"),
    ("Nutze Colibri und erkläre mir Quantenfeldtheorie", "colibri", "erkläre mir Quantenfeldtheorie"),
    ("Frag GLM-5.2 wie Transformer funktionieren", "colibri", "wie Transformer funktionieren"),
])
def test_parse_deep_command(text, mode, question):
    command = parse_deep_command(text)
    assert command["mode"] == mode
    assert command["question"] == question
    assert classify_intent(text) == "deep"


@pytest.mark.parametrize("text", [
    "Ich muss gründlich putzen", "Das große Modell von Lego ist teuer", "Wie groß ist das Modell der Titanic",
    "Denk dran, morgen einzukaufen", "", None,
])
def test_parse_deep_command_ignores_normal_sentences(text):
    assert parse_deep_command(text) is None


# ---------------------------------------------------------------------------
# Ensemble
# ---------------------------------------------------------------------------
def make_coordinator(local_answers, router=None, **settings):
    local = MagicMock()
    calls = []

    def ask(model, system, messages, **kwargs):
        calls.append((model, system, messages[-1]["content"], kwargs))
        answer = local_answers(model, system, messages[-1]["content"], kwargs)
        if isinstance(answer, Exception):
            raise answer
        return answer
    local.ask.side_effect = ask
    model_router = router or MagicMock()
    model_router._resolve_target.return_value = "qwen2.5:14b"
    memory = MagicMock()
    memory.get_context.return_value = {"combined": "Du bist Trinity."}
    cfg = {**SETTINGS, "fugu": {"ensemble": settings}}
    coordinator = FuguCoordinator(cfg, model_router, local, memory_service=memory, broadcast_fn=MagicMock(),
                                  speak_fn=MagicMock(), telegram_service=MagicMock())
    return coordinator, calls


def verdict(score, needs=False, issues=()):
    return json.dumps({"score": score, "needs_improvement": needs, "category": "ok" if not needs else "incomplete",
                       "issues": list(issues)})


def test_ensemble_runs_thinker_worker_verifier_and_logs_the_score():
    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "<think>hm</think>1. Kosten 2. Förderung"
        if "VERIFIER" in system:
            return verdict(4.5)
        return "Ja, lohnt sich wegen Förderung."
    coordinator, calls = make_coordinator(answers)
    result = coordinator.run_ensemble("Lohnt sich eine Wärmepumpe?", task_type="decision")
    assert result["ok"] and result["answer"] == "Ja, lohnt sich wegen Förderung." and result["score"] == 4.5
    # Modellvielfalt (Testkampagne 2026-09-25): ein ANDERES Modell als der Worker prüft
    assert [c[0] for c in calls] == ["deepseek-r1:14b", "qwen2.5:14b", "deepseek-r1:14b"]
    assert "Plan des Thinkers:\n1. Kosten 2. Förderung" in calls[1][2]           # <think> entfernt, Plan weitergegeben
    assert calls[2][3]["response_format"]["properties"]["score"]                 # Verifier mit JSON-Schema
    assert calls[1][1].startswith("Du bist Trinity.")                            # Worker mit Trinitys Kontext
    scores = [e for e in self_optimize._read_interactions() if e.get("type") == "quality_score"]
    assert scores[-1]["arm"] == "qwen2.5:14b" and scores[-1]["score"] == 4.5 and scores[-1]["origin"] == "ensemble"
    assert scores[-1]["verifier"] == "ollama-deepseek-r1:14b"
    assert [e for e in self_optimize._read_interactions() if e.get("type") == "fugu_run"]


def test_ensemble_revises_once_when_the_verifier_complains():
    rounds = {"worker": 0}

    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "Plan"
        if "VERIFIER" in system:
            return verdict(2, True, ["Förderung fehlt"]) if "erste" in prompt else verdict(4.8)
        rounds["worker"] += 1
        return "erste Fassung" if rounds["worker"] == 1 else "zweite Fassung mit Förderung"
    coordinator, calls = make_coordinator(answers)
    result = coordinator.run_ensemble("Frage?", task_type="default")
    assert result["answer"] == "zweite Fassung mit Förderung" and result["rounds"] == 2 and result["score"] == 4.8
    assert "Förderung fehlt" in calls[3][2]                                       # Kritik geht an den Worker zurück


def test_ensemble_keeps_the_better_answer_when_the_revision_is_worse():
    rounds = {"n": 0}

    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "Plan"
        if "VERIFIER" in system:
            return verdict(3, True, ["knapp"]) if "gut" in prompt else verdict(1.5, True)
        rounds["n"] += 1
        return "gut" if rounds["n"] == 1 else "schlechter"
    coordinator, _ = make_coordinator(answers)
    assert coordinator.run_ensemble("?", task_type="default")["answer"] == "gut"


def test_code_questions_use_the_coder_as_worker():
    def answers(model, system, prompt, kwargs):
        return verdict(5) if "VERIFIER" in system else f"von {model}"
    coordinator, calls = make_coordinator(answers)
    coordinator.run_ensemble("Schreib eine Funktion", task_type="code")
    assert calls[1][0] == "qwen2.5-coder:14b" and calls[2][0] == "qwen2.5:14b"   # Coder schreibt, Qwen prüft


def test_a_missing_role_model_falls_back_to_the_model_router():
    router = MagicMock()
    router.ask.return_value = {"text": "Router-Plan", "source": "ollama-qwen2.5:14b"}

    def answers(model, system, prompt, kwargs):
        if model == "deepseek-r1:14b":
            return LocalLLMError("fehlt", kind="model_missing")
        return verdict(5) if "VERIFIER" in system else "Antwort"
    coordinator, calls = make_coordinator(answers, router=router)
    result = coordinator.run_ensemble("?", task_type="default")
    assert result["ok"] and router.ask.call_args_list[0].kwargs["task_type"] == "reasoning"
    assert calls[0][0] == "deepseek-r1:14b"                                     # Thinker lokal gescheitert …
    assert "Plan des Thinkers:\nRouter-Plan" in calls[1][2]                     # … der Router-Plan geht an den Worker


def test_ensemble_reports_failure_honestly():
    router = MagicMock()
    router.ask.return_value = {"text": "", "source": "fallback"}
    coordinator, _ = make_coordinator(lambda *a: LocalLLMError("aus", kind="unreachable"), router=router)
    result = coordinator.run_ensemble("?", task_type="default")
    assert result["ok"] is False and result["error"]


def test_learned_router_picks_the_worker_when_it_is_confident():
    fugu = MagicMock()
    fugu.decide.return_value = LearnedRoute("deepseek-r1:14b", 0.9, act=True)
    coordinator, _ = make_coordinator(lambda *a: "x")
    coordinator.fugu_router = fugu
    assert coordinator._worker_model("Beweise X", "reasoning") == "deepseek-r1:14b"
    fugu.decide.return_value = LearnedRoute("deepseek-r1:14b", 0.6, act=False)
    assert coordinator._worker_model("Beweise X", "reasoning") == "qwen2.5:14b"


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------
def wait_for(predicate, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_start_answers_immediately_and_reports_the_result_later():
    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "Plan"
        return verdict(4.2) if "VERIFIER" in system else "Die ausführliche Antwort."
    coordinator, _ = make_coordinator(answers)
    reply = coordinator.start_threadsafe({"mode": "ensemble", "question": "Lohnt sich Solar?"})
    assert "mehrere Modelle" in reply["chat"]
    assert wait_for(lambda: coordinator.job is None and coordinator.last_result is not None)
    messages = [c.args[0] for c in coordinator.broadcast_fn.call_args_list]
    final = [m for m in messages if m.get("type") == "message"][-1]
    assert final["text"].startswith("Gründlich durchdacht (Note 4.2/5): Die ausführliche Antwort.")
    assert any(m.get("type") == "fugu_progress" and m.get("phase") == "verifier" for m in messages)
    coordinator.speak_fn.assert_called_once()
    logged = [e for e in self_optimize._read_interactions() if e.get("type") == "interaction"]
    assert logged[-1]["intent"] == "deep" and logged[-1]["source"] == "fugu:ollama-qwen2.5:14b"


def test_only_one_job_at_a_time_and_empty_questions_are_asked_back():
    coordinator, _ = make_coordinator(lambda *a: "x")
    assert "Worüber" in coordinator.start_threadsafe({"mode": "ensemble", "question": ""})["chat"]
    coordinator.job = {"id": "1", "question": "Alte Frage", "mode": "ensemble"}
    assert "noch über „Alte Frage“" in coordinator.start_threadsafe({"mode": "ensemble", "question": "Neu"})["chat"]


def test_colibri_job_without_colibri_is_honest():
    coordinator, _ = make_coordinator(lambda *a: "x")
    reply = coordinator.start_threadsafe({"mode": "colibri", "question": "Was ist Leben?"})
    assert "nicht eingerichtet" in reply["chat"]


def test_colibri_job_reports_the_answer():
    coordinator, _ = make_coordinator(lambda *a: "x")
    colibri = MagicMock(enabled=True, model="glm-5.2")
    colibri.chat.return_value = {"text": "42.", "model": "glm-5.2"}
    coordinator.colibri = colibri
    coordinator.start_threadsafe({"mode": "colibri", "question": "Sinn des Lebens?"})
    assert wait_for(lambda: coordinator.last_result is not None)
    final = [c.args[0] for c in coordinator.broadcast_fn.call_args_list if c.args[0].get("type") == "message"][-1]
    assert final["text"] == "Antwort vom großen Modell: 42."


# ---------------------------------------------------------------------------
# Hintergrund-Vergleich
# ---------------------------------------------------------------------------
def test_background_eval_scores_both_models_and_respects_limits():
    self_optimize.log_interaction("Warum ist Eis leichter als Wasser eigentlich", "Wegen der Dichte.",
                                  intent="reasoning", source="ollama-qwen2.5:14b")
    router = FuguRouter({**SETTINGS, "fugu": {"router_mode": "shadow"}})
    router.train()

    def answers(model, system, prompt, kwargs):
        if "VERIFIER" in system:
            return verdict(5) if "Wasserstoff" in prompt else verdict(3)
        return "Wegen Wasserstoffbrücken."
    coordinator, calls = make_coordinator(answers)
    coordinator.fugu_router = router
    coordinator.bg_enabled = True
    coordinator.bg_max_per_day = 1
    assert coordinator.maybe_background_eval(lambda minutes: False) is None     # nicht untätig -> nichts
    result = coordinator.maybe_background_eval(lambda minutes: True)
    assert result == {"qwen2.5:14b": 3.0, "deepseek-r1:14b": 5.0}
    assert calls[0][0] == "deepseek-r1:14b"                                      # das weniger bekannte Modell antwortet
    scores = [e for e in self_optimize._read_interactions() if e.get("type") == "quality_score"]
    assert {s["origin"] for s in scores} == {"background_eval"}
    assert coordinator.maybe_background_eval(lambda minutes: True) is None      # Tageslimit erreicht


def test_background_eval_is_off_by_default():
    coordinator, _ = make_coordinator(lambda *a: "x")
    assert coordinator.bg_enabled is False
    assert coordinator.maybe_background_eval(lambda minutes: True) is None


def test_worker_is_never_the_thinker_and_the_verifier_differs_from_the_worker():
    """Testkampagne 2026-09-25: bei reasoning waren alle drei Rollen deepseek-r1:14b (llm_routing)."""
    coordinator, _ = make_coordinator(lambda *a: "x")
    coordinator.router._resolve_target.return_value = "deepseek-r1:14b"
    worker = coordinator._worker_model("Warum ist der Himmel blau?", "reasoning")
    assert worker == "qwen2.5:14b" and coordinator._verifier_model(worker) == "deepseek-r1:14b"
    assert coordinator._verifier_model("qwen2.5-coder:14b") == "qwen2.5:14b"
    coordinator.verifier = "mein-pruefer"
    assert coordinator._verifier_model("qwen2.5:14b") == "mein-pruefer"


# ---------------------------------------------------------------------------
# Live-Test 2026-09-26: Protokoll des Rundenverlaufs + Zahlenprüfung
# ---------------------------------------------------------------------------
TRAIN = "Ein Zug fährt 380 km in 3 h 57 min. Wie hoch ist die Durchschnittsgeschwindigkeit?"


def test_fugu_run_logs_plan_and_every_round_shortened():
    rounds = {"n": 0}

    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "P" * 3000
        if "VERIFIER" in system:
            return verdict(2, True, ["Förderung fehlt"]) if "erste" in prompt else verdict(4.6)
        rounds["n"] += 1
        return "erste " + "x" * 3000 if rounds["n"] == 1 else "zweite Fassung"
    coordinator, _ = make_coordinator(answers)
    coordinator.run_ensemble("Lohnt sich das?", task_type="default")
    run = [e for e in self_optimize._read_interactions() if e.get("type") == "fugu_run"][-1]
    assert run["ok"] is True and run["plan"] == "P" * 1500 and run["thinker_source"] == "ollama-deepseek-r1:14b"
    first, second = run["trace"]
    assert first["round"] == 1 and len(first["answer"]) == 1500 and first["source"] == "ollama-qwen2.5:14b"
    assert first["verdict"] == {"score": 2.0, "category": "incomplete", "issues": ["Förderung fehlt"]}
    assert second["answer"] == "zweite Fassung" and second["verdict"]["score"] == 4.6
    assert run["number_check"] is False and "number_check" not in first     # keine Zahlen in der Frage


def test_a_failed_run_is_logged_too():
    router = MagicMock()
    router.ask.return_value = {"text": "", "source": "fallback"}
    coordinator, _ = make_coordinator(lambda *a: LocalLLMError("aus", kind="unreachable"), router=router)
    coordinator.run_ensemble("?", task_type="default")
    run = [e for e in self_optimize._read_interactions() if e.get("type") == "fugu_run"][-1]
    assert run["ok"] is False and run["trace"] == []


def test_the_number_check_catches_a_wrong_result_the_first_verifier_accepted():
    """Genau der Live-Fehlgriff: der Prüfer gibt 5/5, die Zahl ist aber falsch -> Überarbeitung."""
    rounds = {"n": 0}

    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "Strecke durch Zeit teilen."
        if "prüfst NUR die Zahlen" in system:
            return (verdict(1, True, ["102,1 km/h ist falsch, richtig sind 96,2 km/h"]) if "102,1" in prompt
                    else verdict(5))
        if "VERIFIER" in system:
            return verdict(5)
        rounds["n"] += 1
        return "Etwa 102,1 km/h." if rounds["n"] == 1 else "Etwa 96,2 km/h."
    coordinator, calls = make_coordinator(answers)
    result = coordinator.run_ensemble(TRAIN, task_type="reasoning")
    assert result["answer"] == "Etwa 96,2 km/h." and result["score"] == 5.0 and result["rounds"] == 2
    revise_prompt = [c for c in calls if c[0] == "qwen2.5:14b"][1][2]
    assert "richtig sind 96,2 km/h" in revise_prompt                            # die Kritik geht an den Worker
    number_checks = [c for c in calls if "prüfst NUR die Zahlen" in c[1]]
    assert len(number_checks) == 2 and all("Plan des Thinkers" not in c[2] for c in number_checks)
    # ohne JSON-Schema: mit Schema übernahm deepseek-r1 live die falsche Zahl (0/4), frei gerechnet 4/4
    assert number_checks[0][0] == "deepseek-r1:14b" and "response_format" not in number_checks[0][3]
    scores = [e for e in self_optimize._read_interactions() if e.get("type") == "quality_score"]
    assert [s["score"] for s in scores[-2:]] == [1.0, 5.0]                     # der Router lernt den Fehlgriff
    run = [e for e in self_optimize._read_interactions() if e.get("type") == "fugu_run"][-1]
    assert run["number_check"] is True
    assert run["trace"][0]["verdict"]["score"] == 5.0 and run["trace"][0]["number_check"]["score"] == 1.0


def test_the_number_check_only_runs_for_questions_with_numbers_and_can_be_switched_off():
    def answers(model, system, prompt, kwargs):
        return verdict(5) if "VERIFIER" in system else "Antwort"
    coordinator, calls = make_coordinator(answers)
    coordinator.run_ensemble("Warum ist der Himmel blau?", task_type="reasoning")
    assert not [c for c in calls if "prüfst NUR die Zahlen" in c[1]]
    coordinator, calls = make_coordinator(answers, number_check=False)
    coordinator.run_ensemble(TRAIN, task_type="reasoning")
    assert not [c for c in calls if "prüfst NUR die Zahlen" in c[1]]
    coordinator, calls = make_coordinator(answers)
    coordinator.run_ensemble(TRAIN, task_type="reasoning")
    assert len([c for c in calls if "prüfst NUR die Zahlen" in c[1]]) == 1


def test_an_unusable_number_check_keeps_the_first_verdict():
    def answers(model, system, prompt, kwargs):
        if "prüfst NUR die Zahlen" in system:
            return "kein JSON"
        return verdict(4.5) if "VERIFIER" in system else "96,2 km/h"
    coordinator, _ = make_coordinator(answers)
    result = coordinator.run_ensemble(TRAIN, task_type="reasoning")
    assert result["ok"] and result["score"] == 4.5 and result["rounds"] == 1



def test_background_eval_stops_as_soon_as_trinity_is_needed_and_may_run_again_later():
    """2026-09-27 (echt beobachtet): der Vergleich lud deepseek-r1:14b und bewertete weiter, während der Nutzer
    schon fragte — Ollama arbeitet eins nach dem anderen ab, die Antwort brauchte 88 s."""
    self_optimize.log_interaction("Warum ist Eis leichter als Wasser eigentlich", "Wegen der Dichte.",
                                  intent="reasoning", source="ollama-qwen2.5:14b")
    router = FuguRouter({**SETTINGS, "fugu": {"router_mode": "shadow"}})
    router.train()
    idle = {"now": True}

    def answers(model, system, prompt, kwargs):
        idle["now"] = False                                         # der Nutzer spricht, während das Modell rechnet
        if kwargs.get("cancel") and kwargs["cancel"]():
            return LocalLLMError("Aufruf abgebrochen", kind="cancelled")
        return "Wegen Wasserstoffbrücken."
    coordinator, calls = make_coordinator(answers)
    coordinator.fugu_router = router
    coordinator.bg_enabled = True
    assert coordinator.maybe_background_eval(lambda minutes: idle["now"]) is None
    assert len(calls) == 1 and callable(calls[0][3]["cancel"])      # abgebrochen, keine Bewertung danach
    coordinator.router.ask.assert_not_called()                      # kein Router-Rückfall nach dem Abbruch
    assert not [e for e in self_optimize._read_interactions() if e.get("type") in ("quality_score", "fugu_eval")]
    assert coordinator._bg_done.get(coordinator._today(), 0) == 0   # zählt nicht als erledigt

    def fine(model, system, prompt, kwargs):
        return verdict(4) if "VERIFIER" in system else "Wegen Wasserstoffbrücken."
    coordinator.local.ask.side_effect = lambda m, s, msgs, **kw: fine(m, s, msgs[-1]["content"], kw)
    assert coordinator.maybe_background_eval(lambda minutes: True) is not None      # später im Leerlauf: nachgeholt


def test_a_second_question_during_a_job_is_queued_and_runs_afterwards():
    """Fähigkeiten-Test 2026-10-28 (echt, h07): „danach gern“ — der Nutzer musste die Frage neu stellen."""
    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "Plan"
        return verdict(4.5) if "VERIFIER" in system else f"Antwort zu: {prompt[:40]}"
    coordinator, _ = make_coordinator(answers)
    coordinator.job = {"id": "1", "question": "Alte Frage", "mode": "ensemble"}
    reply = coordinator.start_threadsafe({"mode": "ensemble", "question": "Mieten oder kaufen?"})
    assert "vorgemerkt" in reply["chat"] and coordinator.pending["question"] == "Mieten oder kaufen?"
    third = coordinator.start_threadsafe({"mode": "ensemble", "question": "Noch eine?"})
    assert "schon vorgemerkt" in third["chat"] and coordinator.pending["question"] == "Mieten oder kaufen?"
    coordinator._run_job({"id": "1", "question": "Alte Frage", "mode": "ensemble"})     # der laufende Job endet
    assert wait_for(lambda: coordinator.job is None and coordinator.pending is None
                    and coordinator.last_result is not None and "Mieten" in str(coordinator.last_result))


# ---- 2026-10-29: Groq prüft allgemeine Fragen (der lokale Prüfer gab 5,0/5 für „Mietzinsen steuerlich absetzbar“) ----
def _with_cloud(monkeypatch, cloud_reply):
    from backend.services import specialists

    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "Plan"
        return verdict(5.0) if "VERIFIER" in system else "Mieten ist flexibler, Kaufen baut Vermögen auf."
    coordinator, calls = make_coordinator(answers)
    coordinator.cloud = MagicMock()
    coordinator.cloud.call_sync.side_effect = cloud_reply
    monkeypatch.setattr(specialists.SpecialistRouter, "target", lambda self, role: ("groq", "openai/gpt-oss-120b"))
    return coordinator, calls


def test_groq_checks_general_questions_and_the_worker_gets_no_memory(monkeypatch):
    coordinator, calls = _with_cloud(monkeypatch, lambda *a, **k: {"text": verdict(2, True, ["Mietzinsen sind privat nicht absetzbar."])})
    result = coordinator.run_ensemble("Ist es besser, eine Wohnung zu mieten oder zu kaufen?", task_type="reasoning")
    sent = coordinator.cloud.call_sync.call_args_list
    assert sent and all(c.kwargs["task_type"] == "chat" and c.args[0] == "groq" for c in sent)
    assert sent[0].kwargs["system_prompt"].startswith("Du bist der VERIFIER")
    assert not any("VERIFIER" in system for _model, system, _p, _k in calls)          # lokal wurde nicht geprüft
    worker_systems = [system for _model, system, _p, _k in calls if "THINKER" not in system]
    assert worker_systems and all(s.startswith("Du bist Trinity, ein kluger, direkter Freund.") for s in worker_systems)
    coordinator.memory.get_context.assert_not_called()
    assert result["roles"]["verifier"] == "groq:openai/gpt-oss-120b" and result["rounds"] == 2   # Kritik -> zweite Runde


def test_personal_questions_are_still_checked_locally_with_memory(monkeypatch):
    coordinator, calls = _with_cloud(monkeypatch, lambda *a, **k: {"text": verdict(5.0)})
    coordinator.run_ensemble("Soll ich meine Wohnung kündigen?", task_type="reasoning")
    coordinator.cloud.call_sync.assert_not_called()
    assert any("VERIFIER" in system for _model, system, _p, _k in calls)
    coordinator.memory.get_context.assert_called()


def test_a_failing_cloud_check_falls_back_to_the_local_verifier(monkeypatch):
    coordinator, calls = _with_cloud(monkeypatch, RuntimeError("Groq weg"))
    result = coordinator.run_ensemble("Ist Kernfusion bald nutzbar?", task_type="reasoning")
    assert result["ok"] and any("VERIFIER" in system for _model, system, _p, _k in calls)


def test_the_cloud_check_can_be_switched_off(monkeypatch):
    coordinator, calls = _with_cloud(monkeypatch, lambda *a, **k: {"text": verdict(5.0)})
    coordinator.cloud_verifier = False
    assert coordinator.cloud_verifier_target("Ist Kernfusion bald nutzbar?") is None


def test_the_verifier_prompts_may_leave_the_device():
    from backend.agents.fugu_coordinator import NUMBER_CHECK_SYSTEM, VERIFIER_SYSTEM
    from backend.services.data_gate import _SAFE_SYSTEM_PROMPTS

    assert VERIFIER_SYSTEM.strip() in _SAFE_SYSTEM_PROMPTS and NUMBER_CHECK_SYSTEM.strip() in _SAFE_SYSTEM_PROMPTS


def test_a_revision_loses_its_preamble():
    """2026-10-29 (echt, E-Auto): „Der Plan ist grundsätzlich gut … Hier ist die vollständige und korrigierte Antwort: ---“."""
    from backend.agents.fugu_coordinator import strip_revision_preamble

    raw = ("Der Plan ist grundsätzlich gut strukturiert und dient als Leitfaden. Hier ist die vollständige und "
           "korrigierte Antwort:\n\n---\n\nEin E-Auto lohnt sich bei 15.000 km meist.")
    assert strip_revision_preamble(raw) == "Ein E-Auto lohnt sich bei 15.000 km meist."
    assert strip_revision_preamble("Hier ist meine überarbeitete Antwort:\nKaufen lohnt sich.") == "Kaufen lohnt sich."
    plain = "Mieten ist flexibler. Hier ist die Antwort auf die Frage nach dem Zins: 3 %."
    assert strip_revision_preamble(plain) == plain                          # ohne Zeilenumbruch danach kein Vorspann
    assert strip_revision_preamble("Hier ist die Antwort:\n") == "Hier ist die Antwort:"   # nie leer


def test_a_revision_loses_a_reviewer_comment():
    """2026-10-31 (echt, Miete/Kauf): die Überarbeitung begann mit einer Bewertung der alten Fassung."""
    from backend.agents.fugu_coordinator import strip_revision_preamble

    body = "- **Finanzielle Analyse:** Vergleiche Miete samt Nebenkosten mit Rate und Zinsen."
    comment = ("Das Entscheidungsframework für Miete oder Kauf ist gut aufgebaut, aber wir sollten ein paar Kritiken "
               "und Verbesserungen hinzufügen, um eine vollständigere und direktere Antwort zu geben:")
    question = "Soll ich mieten oder kaufen? Denk gründlich nach."
    assert strip_revision_preamble(f"{comment}\n\n{body}", question) == body
    assert strip_revision_preamble(f"{comment} {body}", question) == body               # in derselben Zeile
    assert strip_revision_preamble(f"{comment}\n---\n{body}", question) == body         # mit Trennstrich
    revised = "Ich habe die Kritikpunkte eingearbeitet. Mieten ist in Großstädten meist günstiger als Kaufen."
    assert strip_revision_preamble(revised, question) == "Mieten ist in Großstädten meist günstiger als Kaufen."


def test_real_answers_keep_their_first_sentence():
    from backend.agents.fugu_coordinator import strip_revision_preamble

    critics = "Kritiker sagen, die Antwort der Regierung kam zu spät. Die Reform startete erst 2024 und wirkt kaum."
    assert strip_revision_preamble(critics, "Wie lief die Rentenreform?") == critics
    asked = "Kritikpunkte an der Antwort der Bank: Die Zinsen sind hoch, die Laufzeit ist zu kurz und starr."
    assert strip_revision_preamble(asked, "Welche Kritikpunkte gibt es an der Antwort der Bank?") == asked
    plan = "Ein verbesserter Plan für dein Budget: Lege jeden Monat zuerst 15 % zur Seite und dann den Rest."
    assert strip_revision_preamble(plan, "Mach mir einen besseren Plan für mein Budget.") == plan
    short = "Die bisherige Antwort war zu kritisch formuliert: Ja."                       # Rest zu kurz
    assert strip_revision_preamble(short, "Ja oder nein?") == short


def test_the_revision_drops_the_reviewer_comment_and_is_told_not_to_write_one():
    def answers(model, system, prompt, kwargs):
        if "THINKER" in system:
            return "Plan"
        if "VERIFIER" in system:
            return verdict(2, True, ["Zu kurz"]) if prompt.count("Kaufen lohnt sich.") else verdict(4.8)
        if "Kritik des Prüfers" in prompt:
            return ("Die bisherige Antwort ist gut aufgebaut, aber wir sollten Verbesserungen hinzufügen:\n"
                    "Kaufen lohnt sich erst nach etwa zehn Jahren am selben Ort.")
        return "Kaufen lohnt sich."
    coordinator, calls = make_coordinator(answers)
    result = coordinator.run_ensemble("Soll ich mieten oder kaufen?", task_type="default")
    assert result["answer"] == "Kaufen lohnt sich erst nach etwa zehn Jahren am selben Ort." and result["rounds"] == 2
    assert "keine Bewertung der alten Antwort" in calls[3][2]
