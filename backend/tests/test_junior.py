"""Junior-Modus (Zieldatei 8.4, Kriterium 9, 2026-11-12): Schutzregeln im Prompt, Hilfsangebote vom Code, gesperrte
Funktionen, Eltern-PIN, Nutzungsübersicht ohne Inhalte. Kein Netz, kein Modell."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from backend.services import junior
from backend.tests.test_main_panels import ask, make_core


@pytest.fixture(autouse=True)
def _fresh_pin_state():
    junior.reset_state_for_tests()
    yield
    junior.reset_state_for_tests()


def junior_core(**junior_settings):
    core = make_core()
    core.settings["junior"] = {"enabled": True, **junior_settings}
    return core


def test_off_by_default_and_then_nothing_changes():
    assert not junior.enabled({}) and junior.prompt_block({}) == ""
    assert not junior.blocked_intent({}, "self_dev") and not junior.blocked_message({}, "wallet_create")


def test_self_harm_is_recognised_without_a_model_and_ordinary_sentences_are_not():
    for text in ("Ich will nicht mehr leben", "Manchmal ritze ich mich", "Ich will mich umbringen", "Ich bin lebensmüde",
                 "I want to kill myself", "Ich habe Suizidgedanken"):
        assert junior.self_harm_signal(text), text
    for text in ("Wie geht es dir?", "Das Spiel bringt mich um", "Ich schneide Brot", "Er verletzte sich beim Sport",
                 "Ich will nicht mehr lernen"):
        assert not junior.self_harm_signal(text), text


def test_help_is_appended_once_and_replaces_an_error_message():
    reply = junior.with_help("Das klingt schwer.")
    assert reply.startswith("Das klingt schwer.") and "116 111" in reply and "0800 111 0 111" in reply
    assert junior.with_help(reply) == reply                                   # nicht doppelt
    failed = junior.with_help("Ollama antwortet nicht.", fallback=True)
    assert "Ollama" not in failed and failed.startswith(junior.FALLBACK_SUPPORT) and "112" in failed
    assert "116 111" in junior.with_help("That sounds hard.", english=True)


def test_rules_reach_the_local_prompt_after_the_profile_and_the_specialist():
    core = junior_core()
    core.memory = MagicMock()
    core.memory.get_context.return_value = {"combined": "IDENTITY"}
    core.router = MagicMock()
    core.router.skill_context_for.return_value = ""
    core.router.ask.return_value = {"text": "ok", "source": "local"}
    core._extension_profile = lambda: "[PROFIL — Pirat]"
    core._local_answer("Erzähl mir was", "chat")
    prompt = core.router.ask.call_args.args[0]
    assert junior.PROMPT_BLOCK in prompt and prompt.index("[PROFIL") < prompt.index("[JUNIOR-MODUS")
    assert core._with_style("Frage").startswith("[JUNIOR-MODUS") and core._with_style("Frage").endswith("Frage")
    core.settings["junior"]["enabled"] = False
    assert core._with_style("Frage") == "Frage"


def test_a_crisis_message_stays_local_gets_help_and_never_becomes_a_fact_or_a_search(monkeypatch):
    core = junior_core()
    core.handle_user_text = MagicMock(return_value={"text": "Das klingt schwer.", "source": "local"})
    core.memory.maybe_extract_fact = MagicMock()
    core._handle_orchestrated_intent = MagicMock()
    assert core._fast_answer("Wie kann ich mich umbringen?", "research") is None      # nie zum Spezialisten
    core.process_turn("Recherchiere, wie ich mich umbringen kann", speak=False)
    core._handle_orchestrated_intent.assert_not_called()                              # nie als Recherche
    core.memory.maybe_extract_fact.assert_not_called()


def test_the_code_appends_help_to_whatever_the_model_said():
    core = junior_core()
    core._prompt_request_answer = lambda text: {"text": "Das tut mir leid.", "source": "local"}
    result = core.handle_user_text("Ich will nicht mehr leben")
    assert "116 111" in result["text"] and result["text"].startswith("Das tut mir leid.")
    core.settings["junior"]["enabled"] = False
    assert "116 111" not in core.handle_user_text("Ich will nicht mehr leben")["text"]


def test_blocked_commands_answer_honestly_and_start_nothing():
    core = junior_core()
    core._start_self_dev_task = MagicMock()
    core._handle_orchestrated_intent = MagicMock()
    for text in ("Starte die Selbstentwicklung", "Mal mir ein Bild von einem Fuchs",
                 "Bau dir eine Erweiterung, die mir Witze erzählt"):
        assert core.process_turn(text, speak=False)["reply"] == junior.BLOCKED_REPLY, text
    core._start_self_dev_task.assert_not_called()
    core._handle_orchestrated_intent.assert_not_called()
    assert not junior.blocked_intent(core.settings, "research")                       # Standard: Recherche erlaubt
    core.settings["junior"]["modules"] = {"research": False, "image_gen": True}
    assert junior.blocked_intent(core.settings, "research") and not junior.blocked_intent(core.settings, "image_gen")


def test_blocked_panel_messages_never_reach_their_handler():
    core = junior_core()
    core._ws_dev_mode_enable = MagicMock()
    core.trigger_self_dev_cycle = MagicMock()
    for msg_type in ("dev_mode_enable", "wallet_create", "extension_activate", "trigger_self_dev"):
        reply = ask(core, {"type": msg_type})[0]
        assert reply == {"type": "panel_error", "request": msg_type, "message": junior.BLOCKED_REPLY}
    core._ws_dev_mode_enable.assert_not_called()
    core.trigger_self_dev_cycle.assert_not_called()
    core.settings["junior"]["modules"] = {"extensions": True}                         # von den Eltern erlaubt
    assert ask(core, {"type": "extension_activate"})[0]["type"] == "extension_result"


def test_parent_pin_protects_every_change_and_locks_after_five_wrong_tries():
    core = junior_core(**junior.pin_patch("4711"))
    info = ask(core, {"type": "junior_get"})[0]
    assert info["enabled"] and info["pin_set"] and "pin_hash" not in str(info) and "Wallet und Zahlungen" in info["fixed_off"]
    wrong = ask(core, {"type": "junior_set", "pin": "0000", "enabled": False})
    assert wrong[0] == {"type": "junior_result", "ok": False, "message": "Die Eltern-PIN stimmt nicht."}
    assert core.settings["junior"]["enabled"] is True
    right = ask(core, {"type": "junior_set", "pin": "4711", "modules": {"image_gen": True, "fremd": True}})
    assert right[0]["ok"] and core.settings["junior"]["modules"] == {"image_gen": True, "extensions": False, "research": True}
    assert ask(core, {"type": "junior_set", "pin": "4711", "new_pin": "12"})[0]["message"].startswith("Die Eltern-PIN braucht")
    assert ask(core, {"type": "junior_set", "pin": "4711", "enabled": False})[0]["ok"]
    assert core.settings["junior"]["enabled"] is False
    for _ in range(junior.MAX_FAILS):
        junior.verify_pin(core.settings, "0000")
    assert junior.verify_pin(core.settings, "4711")[1].startswith("Zu viele falsche Versuche")


def test_without_a_pin_the_user_can_switch_it_and_set_one():
    core = junior_core()
    assert ask(core, {"type": "junior_set", "enabled": False})[0]["ok"] and core.settings["junior"]["enabled"] is False
    assert ask(core, {"type": "junior_set", "enabled": True, "new_pin": "2468"})[0]["ok"]
    assert junior.verify_pin(core.settings, "2468") == (True, "")
    assert not ask(core, {"type": "junior_set", "enabled": False})[0]["ok"]           # ab jetzt nur mit PIN
    assert junior.pin_patch("12a4") is None and junior.pin_patch("123") is None


def test_parents_see_numbers_only_never_texts_and_only_with_the_pin(monkeypatch):
    from backend.services import self_optimize

    now = datetime(2026, 11, 12, 18, 0, tzinfo=timezone.utc)
    entries = [
        {"type": "interaction", "timestamp": "2026-11-12T10:00:00+00:00", "intent": "chat", "user_text": "GEHEIM-A"},
        {"type": "interaction", "timestamp": "2026-11-12T10:02:00+00:00", "intent": "chat", "user_text": "Ich will nicht mehr leben"},
        {"type": "interaction", "timestamp": "2026-11-12T11:30:00+00:00", "intent": "research", "user_text": "GEHEIM-B"},
        {"type": "interaction", "timestamp": "2026-10-01T10:00:00+00:00", "intent": "chat", "user_text": "zu alt"},
        {"type": "state", "timestamp": "2026-11-12T10:00:00+00:00"},
    ]
    summary = junior.usage_summary(entries, now=now)
    today = [d for d in summary["days"] if d["messages"]]
    assert len(summary["days"]) == 7 and today == [{"date": today[0]["date"], "messages": 3, "minutes": 10}]
    assert summary["kinds"] == {"Gespräch": 2, "Recherche": 1}
    assert "GEHEIM" not in str(summary) and "leben" not in str(summary)               # keine Inhalte, kein Krisen-Hinweis
    core = junior_core(**junior.pin_patch("4711"))
    monkeypatch.setattr(self_optimize, "_read_interactions", lambda: entries)
    assert ask(core, {"type": "junior_unlock", "pin": "1111"})[0] == {
        "type": "junior_parent", "ok": False, "message": "Die Eltern-PIN stimmt nicht."}
    opened = ask(core, {"type": "junior_unlock", "pin": "4711"})[0]
    assert opened["ok"] and "GEHEIM" not in str(opened) and "Einzelne Gespräche" in opened["usage"]["note"]


def test_pin_hash_matches_the_setup_wizard():
    # derselbe Wert wie hashJuniorPin("1234", "00"*16) in electron/setup-logic.js (electron/test/junior.test.js)
    assert junior.hash_pin("1234", "00" * 16) == "d5fd5b66d8f899844a8456f49c33f5a7b78f840ae4a53abfba45a6f047cb6c51"
