"""Linie S Phase 3 (2026-10-22) — gezielte Verbesserungen aus dem Basislauf: Ehrlichkeit, Selbst-Steckbrief,
Wissensfragen mit Befehlswort. Keine echten Modelle."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

from backend.agents.orchestrator import QUESTION_START_RE, Orchestrator
from backend.main import honesty_instruction
from backend.services.decisions import Choice
from backend.services.model_router import ModelRouter, interactive_turn


def test_honesty_instruction_gives_the_real_time_and_forbids_inventing():
    text = honesty_instruction(datetime(2026, 10, 22, 7, 5))
    assert "Donnerstag, 22.10.2026, 07:05 Uhr" in text
    assert "erfinde nie" in text and "Wetter" in text and "nicht weißt" in text


def _router(settings=None):
    local = MagicMock()
    local.ask.return_value = "Antwort"
    local.loaded_vram_bytes.return_value = 0
    return ModelRouter(settings or {"stt": {"silence_seconds": 1.5, "max_utterance_seconds": 20},
                                     "api_providers": {"groq": {"api_key": "gsk-geheim-1234567890"}},
                                     "telegram": {"bot_token": "123:geheim"}}, MagicMock(), local), local


def test_self_facts_name_the_real_models_and_values_but_no_secrets():
    router, _ = _router()
    facts = router.self_facts()
    assert router.primary_model in facts and "Stille: 1,5 Sekunden" in facts and "20 s am Stück" in facts
    assert "gsk-geheim" not in facts and "123:geheim" not in facts


def test_self_questions_get_the_facts_other_questions_not():
    router, local = _router()
    with interactive_turn():
        router.ask("system", [{"role": "user", "content": "Welches Sprachmodell nutzt du gerade?"}])
        router.ask("system", [{"role": "user", "content": "Wie viele Beine hat eine Spinne?"}])
    prompts = [call.args[1] for call in local.ask.call_args_list]
    assert "tatsächlichen Einstellungen" in prompts[0] and "tatsächlichen Einstellungen" not in prompts[1]


def test_question_starts_are_recognized_commands_are_not():
    for text in ("Erzähl mir, warum Menschen im Winter ihre Fenster schließen.", "Was bedeutet eigentlich das "
                 "Wort starten?", "Warum startest du den Rechner nicht?", "Trinity, erklär mir den Builder"):
        assert QUESTION_START_RE.match(text), text
    for text in ("öffne rechner", "Schließe Word", "Öffne den Builder.", "Starte Spotify"):
        assert not QUESTION_START_RE.match(text), text


def test_a_short_question_with_a_command_word_is_checked_by_jev_and_becomes_chat():
    engine = MagicMock(enabled=True)
    engine.choose.return_value = Choice(option="no", probabilities={"yes": 0.05, "no": 0.95}, confidence=0.95,
                                        method="logprobs", model="qwen2.5:7b")
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), decision_engine=engine)
    assert orch.verify_intent("Was bedeutet eigentlich das Wort starten?", "windows").intent == "chat"
    engine.choose.reset_mock()
    assert orch.verify_intent("öffne rechner", "windows").intent == "windows"      # kurzer Befehl: wie bisher
    engine.choose.assert_not_called()


# ----------------------------------------------------------------------
# Rhythmus (Zieldatei Linie S): höchstens einmal pro Woche fragen, nur auf Zusage starten
# ----------------------------------------------------------------------
def _agent(self_dev=True, proactive=True, budget=None, **extra):
    from backend.services.proactive_agent import ProactiveAgent

    budget = budget or MagicMock(pending_voice_notice=False)
    return ProactiveAgent({"proactive": {"enabled": proactive}, "self_dev": {"enabled": self_dev, **extra}}, budget)


def test_weekly_question_comes_even_with_proactive_messages_switched_off(monkeypatch):
    """2026-10-25 (Nutzer-Entscheidung): echte settings.json hatte proactive.enabled: false — die Frage kam nie.
    Sie hat ihren eigenen Schalter; alle übrigen proaktiven Meldungen bleiben aus."""
    from backend.services import proactive_agent as pa

    monkeypatch.setattr(pa.self_optimize, "list_suggestions_by_status", lambda *s: [])
    monkeypatch.setattr(pa.self_optimize, "get_pending_suggestion", lambda: {"suggestion": "x"})
    budget = MagicMock(pending_voice_notice=True)
    budget.spent_pct.return_value = 90
    agent = _agent(proactive=False, budget=budget)
    assert agent.maybe_get_message() == pa.WEEKLY_QUESTION
    assert agent.maybe_get_message() is None                     # einmal pro Woche, sonst still
    assert budget.pending_voice_notice is True                   # Budget-Hinweis bleibt aus (nicht verbraucht)
    assert _agent(proactive=False, weekly_question=False).maybe_get_message() is None
    assert _agent(proactive=False, self_dev=False).maybe_get_message() is None


def test_weekly_question_at_most_once_a_week(monkeypatch):
    from datetime import timedelta, timezone

    from backend.services import proactive_agent as pa

    monkeypatch.setattr(pa.self_optimize, "list_suggestions_by_status", lambda *s: [])
    agent = _agent()
    start = datetime(2026, 10, 22, 9, 0, tzinfo=timezone.utc)
    assert agent._maybe_weekly_question(start) == pa.WEEKLY_QUESTION
    assert agent._maybe_weekly_question(start + timedelta(days=6, hours=23)) is None
    assert agent._maybe_weekly_question(start + timedelta(days=7)) == pa.WEEKLY_QUESTION
    import json
    assert len(json.loads(pa.RHYTHM_PATH.read_text(encoding="utf-8"))["history"]) == 2


def test_no_weekly_question_without_self_dev_or_while_a_suggestion_is_running(monkeypatch):
    from backend.services import proactive_agent as pa

    monkeypatch.setattr(pa.self_optimize, "list_suggestions_by_status", lambda *s: [])
    assert _agent(self_dev=False)._maybe_weekly_question() is None
    assert _agent(weekly_question=False)._maybe_weekly_question() is None
    monkeypatch.setattr(pa.self_optimize, "list_suggestions_by_status", lambda *s: [{"id": "sd-1"}])
    assert _agent()._maybe_weekly_question() is None


def test_chat_prompt_ends_with_honesty_and_style_rules():
    from backend.main import STYLE_REMINDER
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Antwort", "source": "ollama-qwen2.5:7b"})
    core.handle_user_text("Hallo")
    # der Chat-Aufruf selbst — danach kann eine Sitzungs-Zusammenfassung folgen (geteilte Test-Sitzung)
    system_prompt = next(c.args[0] for c in core.router.ask.call_args_list
                         if c.args[1] == [{"role": "user", "content": "Hallo"}])
    assert system_prompt.endswith(STYLE_REMINDER) and "erfinde nie" in system_prompt and "nie mit „Sie“" in system_prompt
