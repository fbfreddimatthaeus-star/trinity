"""Tests für TrinityCore-Orchestrierung, die in main.py selbst lebt statt in
einem Service (Phase 7.3 Game Modus: Voice Loop pausieren/fortsetzen, Wake-
Word als Übergangs-Einstieg). TTS/STT werden gemockt — die echten Engines
haben ihre eigenen Tests (test_tts_service.py/test_stt_service.py); hier
zählt nur, DASS/WANN sie aufgerufen werden, nicht WIE sie klingen."""
from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

import pytest

from backend.main import TrinityCore
from backend.services import token_log


@pytest.fixture(autouse=True)
def isolated_token_log(tmp_path, monkeypatch):
    """send_weekly_cost_report() (Zieldatei 9.4) liest/würde sonst die echte
    logs/tokens.json berühren."""
    monkeypatch.setattr(token_log, "TOKENS_PATH", tmp_path / "tokens.json")
    yield


def make_core(**overrides) -> TrinityCore:
    settings = {
        "local_llm": {"enabled": False},
        "anthropic": {"api_key": "sk-ant-DEIN-KEY"},
        "telegram": {"bot_token": "", "chat_id": "", "allowed_user_id": ""},
        "memory": {"vault_path": "C:\\nonexistent-vault-for-tests"},
        "voice_loop": {"enabled": True},
        "wake_word": {"enabled": False},
        "game_mode": {"enabled": True},
        "self_dev": {"enabled": False},
        "tts": {"engine": "pyttsx3"},
    }
    for key, value in overrides.items():
        settings.setdefault(key, {}).update(value)
    core = TrinityCore(settings)
    # TTS/STT-Hardware-Zugriff in diesen Orchestrierungs-Tests immer mocken —
    # eigene Abdeckung existiert in test_tts_service.py/test_stt_service.py.
    core._speak_with_interrupt = MagicMock(return_value=True)
    core.wake_word = MagicMock()
    return core


# ----------------------------------------------------------------------
# _enter_game_mode() / _exit_game_mode() — Phase 7.3.10/7.3.11
# ----------------------------------------------------------------------
def test_enter_game_mode_sets_flag_unloads_models_and_announces():
    core = make_core()
    core.local.unload_all = MagicMock(return_value=["qwen2.5:14b"])

    core._enter_game_mode("eldenring.exe")

    assert core._game_mode_active.is_set() is True
    core.local.unload_all.assert_called_once()
    core.wake_word.start.assert_called_once_with(conversation_loop_active=False)
    core._speak_with_interrupt.assert_called_once_with("Game Modus aktiv.")


def test_enter_game_mode_skips_wake_word_start_when_voice_loop_disabled():
    """Läuft der Dauer-Loop gar nicht, hört der Wake-Word-Listener bereits
    seit dem Backend-Start zu (main_async) — nicht nochmal start() aufrufen."""
    core = make_core()
    core.voice_loop_enabled = False

    core._enter_game_mode("eldenring.exe")

    core.wake_word.start.assert_not_called()


def test_exit_game_mode_clears_flag_warms_up_model_and_announces():
    core = make_core()
    core.local.warm_up = MagicMock(return_value=True)
    core._game_mode_active.set()

    core._exit_game_mode()

    assert core._game_mode_active.is_set() is False
    core.wake_word.stop.assert_called_once()
    core._speak_with_interrupt.assert_called_once_with("Ich bin wieder da.")
    # warm_up() läuft in einem Hintergrund-Thread (main.py) -> kurz worauf warten
    for _ in range(50):
        if core.local.warm_up.called:
            break
        time.sleep(0.02)
    core.local.warm_up.assert_called_once_with("qwen2.5:14b")


def test_exit_game_mode_skips_wake_word_stop_when_voice_loop_disabled():
    """Symmetrisch zu oben: läuft kein Dauer-Loop, ist der Wake-Word-
    Listener der EINZIGE Einstieg — darf beim Game-Modus-Verlassen nicht
    abgeschaltet werden."""
    core = make_core()
    core.voice_loop_enabled = False
    core._game_mode_active.set()

    core._exit_game_mode()

    core.wake_word.stop.assert_not_called()


# ----------------------------------------------------------------------
# _on_manual_wake() — Game Modus darf einen echten Zyklus auslösen, auch
# während _loop_running noch True ist (nur pausiert, nicht beendet)
# ----------------------------------------------------------------------
def test_manual_wake_only_acks_during_normal_active_loop():
    core = make_core()
    core._loop_running = True
    core.run_conversation_cycle = MagicMock()
    core.broadcast = MagicMock()

    core._on_manual_wake()

    core.run_conversation_cycle.assert_not_called()
    core.broadcast.assert_called_once_with({"type": "wake_ack"})


def test_manual_wake_starts_real_cycle_when_game_mode_paused_loop():
    core = make_core()
    core._loop_running = True
    core._game_mode_active.set()
    started = threading.Event()
    core.run_conversation_cycle = MagicMock(side_effect=started.set)

    core._on_manual_wake()

    assert started.wait(timeout=2)


def test_manual_wake_starts_real_cycle_when_loop_not_running_at_all():
    core = make_core()
    core._loop_running = False
    started = threading.Event()
    core.run_conversation_cycle = MagicMock(side_effect=started.set)

    core._on_manual_wake()

    assert started.wait(timeout=2)


# ----------------------------------------------------------------------
# Voice-Loop-Thread pausiert während Game Modus (Phase 7.1.4/7.3) und läuft
# danach von selbst weiter — kein manueller Eingriff nötig.
# ----------------------------------------------------------------------
def test_conversation_loop_thread_pauses_and_resumes_around_game_mode():
    core = make_core()
    call_count = {"n": 0}
    ran_before_pause = threading.Event()

    def fake_cycle():
        call_count["n"] += 1
        if call_count["n"] >= 2:
            ran_before_pause.set()
        time.sleep(0.01)
        return {"skipped": True, "reason": "test"}

    core.run_conversation_cycle = fake_cycle
    core._maybe_speak_proactive_message = MagicMock()

    try:
        core.start_conversation_loop_thread()
        assert ran_before_pause.wait(timeout=2), "Loop lief im Normalbetrieb nicht durch"

        core._game_mode_active.set()
        time.sleep(0.1)
        count_at_pause = call_count["n"]
        time.sleep(0.3)
        assert call_count["n"] == count_at_pause, "Loop hätte während Game Modus pausieren müssen"

        resumed = threading.Event()
        core.run_conversation_cycle = lambda: (resumed.set(), {"skipped": True, "reason": "test"})[1]
        core._game_mode_active.clear()
        assert resumed.wait(timeout=2), "Loop ist nach Game Modus nicht von selbst weitergelaufen"
    finally:
        # Sauber hinterlassen: Thread ist daemon + pausiert für den Rest des
        # Testprozesses, ruft danach keine (durch Testende ungültigen)
        # Mocks/Instanzattribute mehr auf.
        core._game_mode_active.set()


# ----------------------------------------------------------------------
# _wake_graph_loop() / toggle_node-Handling — Phase 8.3. Realer Bug (siehe
# STATUS.md): asyncio.Event.set() ist NICHT thread-safe, wenn (wie in
# _handle_toggle_node) aus einem Hintergrund-Thread statt dem Event-Loop-
# Thread selbst aufgerufen — ohne call_soon_threadsafe() kam der frische
# Graph-Snapshot real beobachtet trotzdem an, aber erst nach dem regulären
# 5s-Timeout statt sofort.
# ----------------------------------------------------------------------
def test_wake_graph_loop_uses_call_soon_threadsafe():
    core = make_core()
    fake_loop = MagicMock()
    core._event_loop = fake_loop

    core._wake_graph_loop()

    fake_loop.call_soon_threadsafe.assert_called_once_with(core._graph_wake.set)


def test_wake_graph_loop_noop_without_event_loop():
    core = make_core()
    core._event_loop = None
    core._wake_graph_loop()  # darf nicht crashen (Regel 4)


def test_handle_toggle_node_wakes_graph_loop_before_speaking():
    """Reihenfolge ist wichtig (siehe main.py-Kommentar): der Graph-Refresh
    muss VOR dem (blockierenden) Sprechen ausgelöst werden, sonst zeigt das
    Detail-Panel den neuen Status erst nach der TTS-Dauer an."""
    core = make_core()
    core.builder_service.toggle_node = MagicMock(return_value={"ok": True, "message": "Game Modus deaktiviert."})
    core.broadcast = MagicMock()
    call_order = []
    core._wake_graph_loop = MagicMock(side_effect=lambda: call_order.append("wake"))
    core._speak_with_interrupt = MagicMock(side_effect=lambda _msg: call_order.append("speak"))

    core._handle_toggle_node("game_mode")

    assert call_order == ["wake", "speak"]


def test_handle_toggle_node_does_not_wake_or_speak_on_failure():
    core = make_core()
    core.builder_service.toggle_node = MagicMock(return_value={"ok": False, "message": "Diesen Service kann ich nicht umschalten."})
    core.broadcast = MagicMock()
    core._wake_graph_loop = MagicMock()
    core._speak_with_interrupt = MagicMock()

    core._handle_toggle_node("does_not_exist")

    core._wake_graph_loop.assert_not_called()
    core._speak_with_interrupt.assert_not_called()
    # broadcast() wird auch für den abschließenden state-Wechsel aufgerufen
    # (_set_state) — hier zählt nur, dass die Fehlermeldung mit dabei war.
    core.broadcast.assert_any_call(
        {"type": "message", "role": "trinity", "text": "Diesen Service kann ich nicht umschalten."}
    )


# ----------------------------------------------------------------------
# send_weekly_cost_report() — Zieldatei 9.4.14/15/16
# ----------------------------------------------------------------------
def test_send_weekly_cost_report_sends_via_telegram():
    core = make_core()
    core.telegram.send_message_sync = MagicMock(return_value=True)

    core.send_weekly_cost_report()

    core.telegram.send_message_sync.assert_called_once()
    sent_text = core.telegram.send_message_sync.call_args[0][0]
    assert "Diese Woche" in sent_text
    assert "gespart" in sent_text


def test_send_weekly_cost_report_survives_telegram_failure():
    core = make_core()
    core.telegram.send_message_sync = MagicMock(side_effect=RuntimeError("Telegram down"))
    core.send_weekly_cost_report()  # darf nicht crashen (Regel 4)


def test_send_weekly_cost_report_survives_broken_report_computation(monkeypatch):
    core = make_core()
    core.telegram.send_message_sync = MagicMock()
    monkeypatch.setattr(token_log, "weekly_report", lambda: (_ for _ in ()).throw(RuntimeError("boom")))

    core.send_weekly_cost_report()  # darf nicht crashen (Regel 4)

    core.telegram.send_message_sync.assert_not_called()


# ----------------------------------------------------------------------
# process_turn() nutzt classify_task_type() statt hartkodiertem "chat" für
# den Chat-Pfad (Zieldatei 9.1) — Stufe-1 bleibt "quick" unabhängig davon
# (siehe main.py._generate_quick_reply).
# ----------------------------------------------------------------------
def test_default_chat_turn_uses_two_stage_with_classified_task_type():
    core = make_core()
    core.two_stage_enabled = True
    core._generate_quick_reply = MagicMock(return_value="")  # löst Single-Antwort-Pfad in _run_two_stage_turn aus
    core.handle_user_text = MagicMock(return_value={"text": "Antwort", "source": "ollama-qwen2.5:14b"})
    core.broadcast = MagicMock()

    core.process_turn("Wie spät ist es gerade?")

    core.handle_user_text.assert_called_once_with("Wie spät ist es gerade?", task_type="default")


def test_non_two_stage_turn_uses_classify_task_type():
    core = make_core()
    core.two_stage_enabled = False
    core.handle_user_text = MagicMock(return_value={"text": "Antwort", "source": "ollama-qwen2.5:14b"})
    core.broadcast = MagicMock()

    core.process_turn("Soll ich das Angebot annehmen?")

    core.handle_user_text.assert_called_once_with("Soll ich das Angebot annehmen?", task_type="decision")


# ----------------------------------------------------------------------
# _should_two_stage() — Zieldatei Block 9 (real gefunden, siehe STATUS.md
# Phase 9): auf dieser Hardware passt nur EIN 14B-Modell gleichzeitig ins
# VRAM. Stufe 1 (immer Qwen) würde sonst genau das Modell verdrängen, das
# Stufe 2 für reasoning/decision/research/complex braucht, und einen
# Kaltstart erzwingen der langsamer ist als eine einzelne Antwort.
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "Warum ist der Himmel blau?",
        "Soll ich das Angebot annehmen?",
        "Recherchier mir Informationen über Photosynthese.",
        " ".join(["Wort"] * 41),  # "complex" per Längen-Heuristik
    ],
)
def test_should_two_stage_false_for_non_default_task_types(text):
    core = make_core()
    core.two_stage_enabled = True
    assert core._should_two_stage(text, "chat") is False


def test_should_two_stage_true_for_default_task_type():
    core = make_core()
    core.two_stage_enabled = True
    assert core._should_two_stage("Wie spät ist es?", "chat") is True


def test_reasoning_question_never_reaches_two_stage_quick_reply():
    """End-to-End innerhalb von process_turn(): eine reasoning-Frage darf
    _generate_quick_reply() (den Qwen-Sofort-Aufruf, der DeepSeek sonst aus
    dem VRAM verdrängen würde) gar nicht erst aufrufen."""
    core = make_core()
    core.two_stage_enabled = True
    core._generate_quick_reply = MagicMock()
    core.handle_user_text = MagicMock(return_value={"text": "Antwort", "source": "ollama-deepseek-r1:14b"})
    core.broadcast = MagicMock()

    core.process_turn("Warum ist der Himmel blau?")

    core._generate_quick_reply.assert_not_called()
    core.handle_user_text.assert_called_once_with("Warum ist der Himmel blau?", task_type="reasoning")


# ----------------------------------------------------------------------
# speak=False — Zieldatei 10.1.4 POST /api/chat ("gleicher Orchestrator-
# Pfad", aber Trinity bleibt stumm auf dem Haupt-PC)
# ----------------------------------------------------------------------
def test_speak_with_interrupt_false_never_touches_tts_or_state():
    core = make_core()
    del core._speak_with_interrupt  # make_core() mockt das standardmäßig weg — hier soll die ECHTE Methode laufen
    core.tts.speak = MagicMock()
    core._set_state = MagicMock()
    core.broadcast = MagicMock()

    completed = core._speak_with_interrupt("Hallo", speak=False)

    assert completed is True
    core.tts.speak.assert_not_called()
    core._set_state.assert_not_called()
    core.broadcast.assert_not_called()  # kein tts_done, kein State-Broadcast


def test_speak_with_interrupt_true_still_speaks_as_before():
    core = make_core()
    del core._speak_with_interrupt  # echte Methode, siehe Kommentar oben
    core.tts.speak = MagicMock(return_value=True)
    core.stt.monitor_for_interrupt = MagicMock(return_value=None)
    core.broadcast = MagicMock()

    completed = core._speak_with_interrupt("Hallo")  # Default bleibt True

    assert completed is True
    core.tts.speak.assert_called_once()


def test_dashboard_style_turn_stays_silent_but_still_broadcasts_text():
    """Simuliert genau den Zieldatei-10.1.4-Pfad: process_turn(text,
    speak=False) für eine einfache Chat-Nachricht (default-Kategorie, also
    weiterhin zweistufig) — der Text muss trotzdem im HUD erscheinen,
    Trinity darf aber nicht laut werden."""
    core = make_core()
    del core._speak_with_interrupt  # echte Methode nötig, um speak=False wirklich zu prüfen
    core.two_stage_enabled = True
    core._generate_quick_reply = MagicMock(return_value="Kurz gesagt: ja.")
    core.handle_user_text = MagicMock(return_value={"text": "Ausführliche Antwort.", "source": "ollama-qwen2.5:14b"})
    core.tts.speak = MagicMock()
    core.stt.monitor_for_interrupt = MagicMock(return_value=None)
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    result = core.process_turn("Wie spät ist es?", speak=False)

    core.tts.speak.assert_not_called()
    assert result["interrupted"] is False
    texts = [m["text"] for m in broadcasts if m.get("type") == "message" and m.get("role") == "trinity"]
    assert "Kurz gesagt: ja." in texts
    assert "Ausführliche Antwort." in texts
    assert not any(m.get("type") == "tts_done" for m in broadcasts)


def test_orchestrated_intent_turn_respects_speak_false():
    core = make_core()
    del core._speak_with_interrupt  # echte Methode nötig, um speak=False wirklich zu prüfen
    core.tts.speak = MagicMock()
    core.orchestrator.handle_remember = MagicMock(return_value="Gemerkt: Testfakt")
    core.broadcast = MagicMock()

    core.process_turn("Merk dir dass ich Testfakt mag.", speak=False)

    core.tts.speak.assert_not_called()
