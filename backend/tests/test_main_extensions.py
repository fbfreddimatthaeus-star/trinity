"""Erweiterungen im TrinityCore (2026-11-07): WS-Handler des Panels, Skill im echten Zug, Profil im Systemprompt.
Kein Netz, kein Modell; Erweiterungen liegen im Wegwerf-Ordner."""
from __future__ import annotations

import pytest

from backend.services import extensions
from backend.tests.test_extensions import write_ext
from backend.tests.test_main_panels import ask, ask_hud, confirmed, make_core


@pytest.fixture
def ext_dir(tmp_path, monkeypatch):
    folder = tmp_path / "extensions"
    folder.mkdir()
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", folder)
    return folder


def _info(core):
    return ask(core, {"type": "extensions_get"})[0]


def test_panel_lists_and_activates_only_the_shown_state(ext_dir):
    write_ext(ext_dir, "blau")
    core = make_core()
    info = _info(core)
    assert info["type"] == "extensions_info" and info["items"][0]["status"] == "off"
    wrong = ask_hud(core, {"type": "extension_activate", "id": "blau", "fingerprint": "falsch"})[0]
    assert wrong == {**wrong, "type": "extension_result", "ok": False}
    right = confirmed(core, {"type": "extension_activate", "id": "blau", "fingerprint": info["items"][0]["fingerprint"]})[-1]
    assert right["ok"] is True
    broadcast = core.broadcast.call_args.args[0]
    assert broadcast["type"] == "extensions_info" and broadcast["theme_vars"]["--accent"] == "#00d4ff"
    assert ask(core, {"type": "extension_deactivate", "id": "blau"})[0]["ok"] is True
    assert _info(core)["theme_vars"] == {}


def test_delete_via_panel_and_bad_payloads_are_answered(ext_dir):
    write_ext(ext_dir, "blau")
    core = make_core()
    assert confirmed(core, {"type": "extension_delete", "id": "blau"})[0]["ok"] is True
    assert ask_hud(core, {"type": "extension_delete", "id": 42})[0]["ok"] is False
    assert ask(core, {"type": "extension_activate"})[0]["ok"] is False


def test_skill_answers_in_a_real_turn_without_a_model(ext_dir):
    write_ext(ext_dir, "kaffee", "skill")
    core = make_core()
    fingerprint = _info(core)["items"][0]["fingerprint"]
    confirmed(core, {"type": "extension_activate", "id": "kaffee", "fingerprint": fingerprint})
    result = core.process_turn("Ich brauche jetzt eine Kaffeepause.", speak=False)
    assert result["reply"] == "Zeit für einen Kaffee." and result["source"] == "orchestrator"


def test_skill_with_service_action_runs_the_builtin_handler(ext_dir):
    from unittest.mock import MagicMock
    # „Regenschirm“ erkennt classify_intent schon selbst als Wetter — der Skill braucht ein eigenes Wort
    write_ext(ext_dir, "gassi", "skill", {"keywords": ["gassi"], "action": "weather",
                                          "query": "Wetter heute: {text}"},
              permissions=["intent.keywords", "service.weather"])
    core = make_core()
    fingerprint = _info(core)["items"][0]["fingerprint"]
    confirmed(core, {"type": "extension_activate", "id": "gassi", "fingerprint": fingerprint})
    core.orchestrator.handle_weather = MagicMock(return_value="Heute bleibt es in Kassel trocken.")
    result = core.process_turn("Kann ich mit dem Hund Gassi gehen?", speak=False)
    core.orchestrator.handle_weather.assert_called_once_with("Wetter heute: Kann ich mit dem Hund Gassi gehen?")
    assert result["reply"] == "Heute bleibt es in Kassel trocken."


def test_builtin_commands_win_over_skill_keywords(ext_dir):
    write_ext(ext_dir, "builder-wort", "skill", {"keywords": ["builder"], "answer": "Skill statt Builder"})
    core = make_core()
    fingerprint = _info(core)["items"][0]["fingerprint"]
    confirmed(core, {"type": "extension_activate", "id": "builder-wort", "fingerprint": fingerprint})
    result = core.process_turn("Öffne den Builder", speak=False)
    assert result["reply"] != "Skill statt Builder"


def test_behavior_profile_goes_into_local_system_prompt(ext_dir):
    write_ext(ext_dir, "foermlich", "behavior")
    core = make_core()
    fingerprint = _info(core)["items"][0]["fingerprint"]
    confirmed(core, {"type": "extension_activate", "id": "foermlich", "fingerprint": fingerprint})
    seen = {}

    def fake_ask(system_prompt, messages, **kwargs):
        seen["system"] = system_prompt
        return {"text": "Antwort.", "source": "ollama-qwen2.5:7b"}

    core.router.ask = fake_ask
    core._local_answer("Was ist ein Komet?", "chat")
    assert "[PROFIL" in seen["system"] and "förmlicher" in seen["system"]


def test_master_switch_is_a_live_panel_setting(ext_dir):
    write_ext(ext_dir, "kaffee", "skill")
    core = make_core()
    fingerprint = _info(core)["items"][0]["fingerprint"]
    confirmed(core, {"type": "extension_activate", "id": "kaffee", "fingerprint": fingerprint})
    saved = ask(core, {"type": "settings_update", "key": "extensions.enabled", "value": False})[0]
    assert saved["ok"] is True and saved["restart_needed"] is False
    assert core._extension_skill("Kaffeepause") is None
