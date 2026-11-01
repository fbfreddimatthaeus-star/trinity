"""Claude nutzt das echte Trinity täglich, nur Text (Nutzer-Entscheidungen 2026-11-01): Textbetrieb ohne Mikrofon und
Sprachausgabe, Wochenfrage auch ohne Voice Loop, das Werkzeug tagestest.nutzen. Keine echten Modelle, kein echtes
Backend."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

from backend.main import TrinityCore, apply_text_only
from backend.tests.test_main import make_core
from tools.beta_scenarios.linie_s.tagestest import laeufe, nutzen


# ----------------------------------------------------------------------
# Textbetrieb im Backend
# ----------------------------------------------------------------------
def test_text_only_switches_off_voice_loop_and_wake_word_in_memory(monkeypatch):
    monkeypatch.setenv("TRINITY_TEXT_ONLY", "1")
    settings = apply_text_only({"voice_loop": {"enabled": True}, "wake_word": {"enabled": True}})
    assert settings["voice_loop"]["enabled"] is False and settings["wake_word"]["enabled"] is False
    monkeypatch.delenv("TRINITY_TEXT_ONLY")
    assert apply_text_only({"voice_loop": {"enabled": True}})["voice_loop"]["enabled"] is True


def test_text_only_never_speaks_and_never_opens_the_microphone(monkeypatch):
    monkeypatch.setenv("TRINITY_TEXT_ONLY", "1")
    core = make_core(voice_loop={"enabled": False})
    del core._speak_with_interrupt                      # die echte Methode, nicht die Test-Attrappe
    core.tts = MagicMock()
    core.stt = MagicMock()
    assert TrinityCore._speak_with_interrupt(core, "Hallo.") is True
    core._speak_notice("Systemansage")
    core.tts.speak.assert_not_called()
    core.stt.monitor_for_interrupt.assert_not_called()


def test_without_voice_loop_the_weekly_question_comes_after_a_text_turn():
    """Linie S: die Wochenfrage prüfte nur der Voice Loop — seit dem 22.10. kam sie nie wieder."""
    core = make_core(voice_loop={"enabled": False})
    core.process_turn = MagicMock(return_value={"reply": "Ok.", "source": "x", "interrupted": False})
    core.proactive_agent.maybe_get_message = MagicMock(return_value="Soll ich mir einen Verbesserungsvorschlag …?")
    core.broadcast = MagicMock()
    core._handle_text_turn("Wie spät ist es?")
    core.proactive_agent.maybe_get_message.assert_called_once()
    assert any(c.args[0].get("text", "").startswith("Soll ich mir") for c in core.broadcast.call_args_list)


def test_with_voice_loop_the_text_turn_leaves_proactive_messages_to_the_loop():
    core = make_core()
    core.process_turn = MagicMock(return_value={"reply": "Ok.", "source": "x", "interrupted": False})
    core.proactive_agent.maybe_get_message = MagicMock(return_value="x")
    core._handle_text_turn("Wie spät ist es?")
    core.proactive_agent.maybe_get_message.assert_not_called()


# ----------------------------------------------------------------------
# tagestest.nutzen
# ----------------------------------------------------------------------
def _plan(tmp_path, steps, zusagen=True):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({"about": "t", "wochenfrage_zusagen": zusagen, "steps": steps}), encoding="utf-8")
    return path


def test_a_running_trinity_has_priority(tmp_path, monkeypatch):
    monkeypatch.setattr(nutzen, "port_in_use", lambda port=nutzen.PORT: True)
    start = MagicMock()
    monkeypatch.setattr(nutzen, "_start_backend", start)
    result = nutzen.run(_plan(tmp_path, [{"id": "a", "text": "Hallo"}]), tmp_path / "out")
    assert "ausgelassen" in result
    start.assert_not_called()


def _fake_session(monkeypatch, tmp_path, answers, facts_change=None):
    facts = tmp_path / "fakten.md"
    facts.write_text("- Lieblingsessen: Pizza\n", encoding="utf-8")
    monkeypatch.setattr(nutzen, "port_in_use", lambda port=nutzen.PORT: False)
    monkeypatch.setattr(nutzen, "facts_path", lambda: facts)
    monkeypatch.setattr(nutzen, "_start_backend", lambda log: MagicMock(pid=1))
    monkeypatch.setattr(nutzen, "_stop_backend", lambda proc: None)
    monkeypatch.setattr(nutzen, "_wait_until_ready", lambda proc, token_file, started: "tok")
    sent = []

    async def fake_ask(port, token, text, timeout):
        sent.append((text, timeout))
        if facts_change and text == facts_change:
            facts.write_text("- Lieblingsessen: Pizza\n- dass ich heute teste\n", encoding="utf-8")
        reply = answers.get(text, "Ok.")
        return {"answer": reply, "replies": [{"text": reply, "model_label": None}], "seconds": 0.1, "offen": []}

    monkeypatch.setattr(nutzen, "ask", fake_ask)
    background = answers.get("__hintergrund__", {})

    async def fake_wait(port, token, timeout=nutzen.LONG_TIMEOUT):
        last = sent[-1][0] if sent else ""
        if last in background:
            sent.append(("<warten>", timeout))
            return {"replies": [{"text": background[last], "model_label": None}], "seconds": 600.0,
                    "aufgaben": ["challenge"], "fertig": True}
        return {"replies": [], "seconds": 1.0, "aufgaben": [], "fertig": True}

    monkeypatch.setattr(nutzen, "wait_for_background", fake_wait)
    return facts, sent


def test_the_weekly_question_is_answered_with_the_command(tmp_path, monkeypatch):
    weekly = "Soll ich mir einen Verbesserungsvorschlag für mich selbst überlegen? Sag „starte Selbstentwicklung“, wenn ja."
    _, sent = _fake_session(monkeypatch, tmp_path, {"Wie spät ist es?": "Zehn Uhr.\n" + weekly})
    result = nutzen.run(_plan(tmp_path, [{"id": "a", "text": "Wie spät ist es?"}, {"id": "b", "text": "Danke"}]),
                        tmp_path / "out")
    assert result["wochenfrage"] and result["zugesagt"]
    assert [t for t, _ in sent] == ["Wie spät ist es?", "Starte Selbstentwicklung", "Danke"]
    assert dict(sent)["Starte Selbstentwicklung"] == nutzen.LONG_TIMEOUT
    assert (tmp_path / "out" / "bericht.md").is_file()


def test_background_work_is_awaited_before_the_next_message_and_its_result_recorded(tmp_path, monkeypatch):
    """Erster echter Lauf 2026-11-01: Trainingslager und Selbstentwicklung wurden mitten im Lauf beendet."""
    weekly = "Soll ich mir einen Verbesserungsvorschlag für mich selbst überlegen?"
    _, sent = _fake_session(monkeypatch, tmp_path, {
        "Fordere dich heraus": "Ab ins Trainingslager …\n" + weekly,
        "__hintergrund__": {"Fordere dich heraus": "Trainingslager: 45 von 46 bestanden."}})
    nutzen.run(_plan(tmp_path, [{"id": "a", "text": "Fordere dich heraus", "warten": 2400}]), tmp_path / "out")
    assert [t for t, _ in sent] == ["Fordere dich heraus", "<warten>", "Starte Selbstentwicklung"]
    record = json.loads((tmp_path / "out" / "protokoll.json").read_text(encoding="utf-8"))["records"][0]
    assert record["hintergrund"] == ["challenge"] and "45 von 46" in record["replies"][-1]["text"]


def test_without_permission_the_weekly_question_is_left_alone(tmp_path, monkeypatch):
    _, sent = _fake_session(monkeypatch, tmp_path, {"Hallo": nutzen.WEEKLY_MARKER})
    result = nutzen.run(_plan(tmp_path, [{"id": "a", "text": "Hallo"}], zusagen=False), tmp_path / "out")
    assert result["wochenfrage"] and not result["zugesagt"] and [t for t, _ in sent] == ["Hallo"]


def test_a_changed_fact_file_is_restored_and_reported(tmp_path, monkeypatch):
    facts, _ = _fake_session(monkeypatch, tmp_path, {}, facts_change="Ich teste heute.")
    result = nutzen.run(_plan(tmp_path, [{"id": "a", "text": "Ich teste heute."}]), tmp_path / "out")
    assert facts.read_text(encoding="utf-8") == "- Lieblingsessen: Pizza\n"
    assert "zurückgesetzt" in result["fakten"]
    assert "dass ich heute teste" in (tmp_path / "out" / "fakten_nachher.md").read_text(encoding="utf-8")


def test_laeufe_knows_the_run_and_its_backend_but_never_a_normal_trinity():
    command = laeufe.commands("plan.json")["nutzen"]
    assert command[-2:] == ["--plan", "plan.json"] and "tools.beta_scenarios.linie_s.tagestest.nutzen" in command
    assert "nutzen_backend" in laeufe.LEFTOVER_MARKERS
    normal = "venv\\Scripts\\python.exe -m backend.run_supervised"
    assert not any(marker in normal for marker in laeufe.LEFTOVER_MARKERS)
    assert laeufe.start("nutzen") == {"fehler": "nutzen braucht --plan (Gesprächsplan im Privatordner)"}
