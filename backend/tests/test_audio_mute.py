"""Audio-Mute (Zieldatei Anhang E.1, Nutzer-Entscheidung 2026-11-13: zwei getrennte Tasten).

Mikrofon stumm: der Voice Loop hört nicht zu, Win+J nimmt genau einmal auf. Stimme stumm: Antworten nur als Text,
`tts_done` kommt trotzdem — der Loop darf nie einfrieren (CLAUDE.md, Voice Loop)."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from unittest.mock import AsyncMock, MagicMock

from backend.services import audio_mute, self_optimize
from backend.tests.test_main import make_core


def speaking_core():
    """Kern mit der echten _speak_with_interrupt-Methode, aber ohne Audio-Hardware."""
    core = make_core()
    del core._speak_with_interrupt
    core.broadcast = MagicMock()
    core.tts.speak = MagicMock(return_value=True)
    core.stt.monitor_for_interrupt = MagicMock(return_value=threading.Event())
    return core


def sent(core):
    return [c.args[0] for c in core.broadcast.call_args_list]


def wait_until(check, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return check()


def test_nothing_is_muted_by_default():
    core = make_core()
    assert (core.mic_muted, core.voice_muted) == (False, False)
    assert core.mute_message() == {"type": "mute_state", "mic": False, "voice": False}


def test_muted_voice_answers_as_text_only_and_still_sends_tts_done():
    core = speaking_core()
    core.set_mute("voice", True)
    core.broadcast.reset_mock()

    assert core._speak_with_interrupt("Hallo") is True

    core.tts.speak.assert_not_called()
    assert sent(core) == [{"type": "tts_done", "interrupted": False, "muted": True}]


def test_voice_loop_runs_five_cycles_with_muted_voice_without_freezing():
    """Plan Schritt 2: gemutet 5 Zyklen hintereinander, jeder endet mit tts_done und idle."""
    core = speaking_core()
    core.two_stage_enabled = False
    core.handle_user_text = MagicMock(return_value={"text": "Gut, danke.", "source": "test"})
    core._maybe_speak_proactive_message = MagicMock()
    core.set_mute("voice", True)
    cycles = []
    real_cycle = core.run_conversation_cycle

    def cycle():
        result = real_cycle(text_source=lambda: "Wie geht es dir heute")
        cycles.append((result, core.state))
        if len(cycles) >= 5:
            core._game_mode_active.set()   # Loop-Thread sauber anhalten
        return result

    core.run_conversation_cycle = cycle
    try:
        core.start_conversation_loop_thread()
        assert wait_until(lambda: len(cycles) >= 5), f"nur {len(cycles)} Zyklen — der Loop ist eingefroren"
    finally:
        core._game_mode_active.set()
    assert all(not result["skipped"] and state == "idle" for result, state in cycles[:5])
    done = [m for m in sent(core) if m.get("type") == "tts_done"]
    assert len(done) >= 5 and all(m.get("muted") for m in done)
    core.tts.speak.assert_not_called()


def test_muting_the_voice_stops_speech_that_is_running():
    core = speaking_core()
    started, finished = threading.Event(), threading.Event()

    def slow_speak(text, interrupt_event=None):
        started.set()
        interrupted = interrupt_event.wait(timeout=3)
        finished.set()
        return not interrupted

    core.tts.speak = slow_speak
    worker = threading.Thread(target=core._speak_with_interrupt, args=("Eine lange Antwort",), daemon=True)
    worker.start()
    assert started.wait(timeout=2)
    core.set_mute("voice", True)
    assert finished.wait(timeout=1), "Stimme stumm hat das laufende Sprechen nicht beendet"
    worker.join(timeout=1)
    assert {"type": "tts_done", "interrupted": True} in sent(core)


def test_stop_speech_without_running_speech_does_nothing():
    core = make_core()
    core.stop_speech()   # darf nicht werfen
    assert core._current_interrupt is None


def test_muted_microphone_aborts_recording_but_win_j_still_records_once():
    core = make_core()
    assert core._recording_should_abort() is False
    core.set_mute("mic", True)
    assert core._recording_should_abort() is True
    core._push_to_talk.set()
    assert core._recording_should_abort() is False


def test_muted_microphone_stops_the_wake_word_and_unmuting_restarts_it_only_without_voice_loop():
    core = make_core()
    core.set_mute("mic", True)
    core.wake_word.stop.assert_called_once()
    core.set_mute("mic", False)
    core.wake_word.start.assert_not_called()   # Voice Loop läuft: der Loop hört selbst zu

    core = make_core(voice_loop={"enabled": False})
    core.set_mute("mic", True)
    core.set_mute("mic", False)
    core.wake_word.start.assert_called_once_with(conversation_loop_active=False)


def test_muted_microphone_disables_barge_in_monitoring():
    core = speaking_core()
    core.set_mute("mic", True)
    core._speak_with_interrupt("Hallo")
    core.stt.monitor_for_interrupt.assert_not_called()
    core.tts.speak.assert_called_once()


def test_voice_loop_pauses_while_the_microphone_is_muted_and_resumes_after():
    core = make_core()
    core._maybe_speak_proactive_message = MagicMock()
    core.set_mute("mic", True)
    cycles = []
    core.run_conversation_cycle = lambda: (cycles.append(1), time.sleep(0.01), {"skipped": True, "reason": "no_speech"})[2]
    try:
        core.start_conversation_loop_thread()
        assert wait_until(lambda: core._loop_running)
        core.say_when_idle("Willkommen")   # vorgemerkte Ansagen hängen auch bei stummem Mikrofon nicht
        assert wait_until(lambda: core._speak_with_interrupt.called)
        core._speak_with_interrupt.assert_any_call("Willkommen")
        assert cycles == []
        core.set_mute("mic", False)
        assert wait_until(lambda: len(cycles) >= 2), "nach dem Entstummen lief der Loop nicht weiter"
    finally:
        core._game_mode_active.set()


def test_win_j_starts_one_recording_while_the_loop_runs_with_muted_microphone():
    core = make_core()
    core.broadcast = MagicMock()
    core._loop_running = True
    seen = []
    core.run_conversation_cycle = MagicMock(
        side_effect=lambda hint_on_silence=True: (seen.append(core._push_to_talk.is_set()),
                                                  {"skipped": False, "reply": "x"})[1])

    core._on_manual_wake()                      # Mikrofon offen: der Loop hört schon zu
    assert sent(core) == [{"type": "wake_ack"}]

    core.set_mute("mic", True)
    core._on_manual_wake()
    assert wait_until(lambda: core.run_conversation_cycle.called)
    assert seen == [True]
    assert wait_until(lambda: not core._push_to_talk.is_set())


def test_mute_state_survives_a_restart_and_is_logged():
    core = make_core()
    core.set_mute("mic", True)
    core.set_mute("voice", True)
    core.set_mute("voice", False)

    again = make_core()
    assert (again.mic_muted, again.voice_muted) == (True, False)
    events = [e for e in self_optimize._read_interactions() if e.get("type") == "audio_mute"]
    assert [(e["channel"], e["muted"]) for e in events] == [("mic", True), ("voice", True), ("voice", False)]


def test_unknown_channel_is_ignored_and_a_broken_state_file_means_unmuted():
    core = make_core()
    core.broadcast = MagicMock()
    core.set_mute("alles", True)
    core.broadcast.assert_not_called()
    audio_mute.STATE_PATH.write_text("kaputt", encoding="utf-8")
    assert audio_mute.load() == {"mic": False, "voice": False}


def ws_message(core, payload):
    ws = MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return ws


def test_ws_set_mute_and_stop_speech_and_hud_ready_reports_the_state():
    core = make_core()
    core.broadcast = MagicMock()
    ws_message(core, {"type": "set_mute", "channel": "voice", "muted": True})
    assert core.voice_muted is True
    assert {"type": "mute_state", "mic": False, "voice": True} in sent(core)

    event = threading.Event()
    core._current_interrupt = event
    ws_message(core, {"type": "stop_speech"})
    assert event.is_set()

    ws = ws_message(core, {"type": "hud_ready"})
    delivered = [json.loads(c.args[0]) for c in ws.send.call_args_list]
    assert {"type": "mute_state", "mic": False, "voice": True} in delivered
