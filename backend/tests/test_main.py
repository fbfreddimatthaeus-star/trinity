"""Tests für TrinityCore-Orchestrierung, die in main.py selbst lebt statt in
einem Service (Phase 7.3 Game Modus: Voice Loop pausieren/fortsetzen, Wake-
Word als Übergangs-Einstieg). TTS/STT werden gemockt — die echten Engines
haben ihre eigenen Tests (test_tts_service.py/test_stt_service.py); hier
zählt nur, DASS/WANN sie aufgerufen werden, nicht WIE sie klingen."""
from __future__ import annotations

import os
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from backend.main import TrinityCore
from backend.services.config import DEFAULT_PRIMARY_MODEL
from backend.services import token_log
from backend.services.local_llm_service import LocalLLMError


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
        "memory": {"vault_path": os.environ["TRINITY_TEST_VAULT"]},  # conftest: im Sandkasten, nie auf C:\
        "voice_loop": {"enabled": True},
        "wake_word": {"enabled": False},
        "game_mode": {"enabled": True},
        "self_dev": {"enabled": False},
        "tts": {"engine": "pyttsx3"},
        # Beta 2.1: die Begrüßung beim ersten Start ist in diesen Tests "schon
        # erledigt" — sonst würde jeder hud_ready-Test eine Übersicht senden.
        # Eigene Tests dafür setzen onboarding.completed=False.
        "onboarding": {"completed": True},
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
    core.local.warm_up.assert_called_once_with(DEFAULT_PRIMARY_MODEL)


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
    core.run_conversation_cycle = MagicMock(side_effect=lambda **_kwargs: started.set())

    core._on_manual_wake()

    assert started.wait(timeout=2)


def test_manual_wake_starts_real_cycle_when_loop_not_running_at_all():
    core = make_core()
    core._loop_running = False
    started = threading.Event()
    core.run_conversation_cycle = MagicMock(side_effect=lambda **_kwargs: started.set())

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
# request_restart() — real beobachteter Bug (2026-09-20): eine fehl-
# schlagende Vorwarnung (notify()) durfte den eigentlichen, bereits
# genehmigten Neustart nach einem Selbstentwicklungs-Deploy nie verhindern.
# ----------------------------------------------------------------------
def test_request_restart_starts_exit_thread_even_if_notify_fails():
    core = make_core()
    core.notify = MagicMock(side_effect=RuntimeError("broadcast kaputt"))
    with patch("backend.main.threading.Thread") as mock_thread_cls:
        core.request_restart("Selbstentwicklung deployed: sd-test")
    mock_thread_cls.assert_called_once()
    mock_thread_cls.return_value.start.assert_called_once()


def test_request_restart_starts_exit_thread_when_notify_succeeds():
    core = make_core()
    core.notify = MagicMock()
    with patch("backend.main.threading.Thread") as mock_thread_cls:
        core.request_restart("Selbstentwicklung deployed: sd-test")
    core.notify.assert_called_once()
    mock_thread_cls.return_value.start.assert_called_once()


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
# _maybe_speak_proactive_message() — real beobachteter Bug (2026-09-20):
# Trinity sprach proaktive Nachrichten, ohne dass im Haupt-HUD (app.js)
# je ein sichtbarer Text auftauchte, weil nur notify() (von app.js nicht
# gerendert) gesendet wurde, nie ein "message"-Broadcast.
# ----------------------------------------------------------------------
def test_maybe_speak_proactive_message_broadcasts_chat_message_and_notify_and_speaks():
    core = make_core()
    core.proactive_agent.maybe_get_message = MagicMock(return_value="Kurz notiert: Testfakt.")
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    core._maybe_speak_proactive_message()

    message_msgs = [m for m in broadcasts if m.get("type") == "message"]
    notify_msgs = [m for m in broadcasts if m.get("type") == "notify"]
    assert message_msgs and message_msgs[0] == {"type": "message", "role": "trinity", "text": "Kurz notiert: Testfakt."}
    assert notify_msgs and notify_msgs[0]["text"] == "Kurz notiert: Testfakt."
    core._speak_with_interrupt.assert_called_once_with("Kurz notiert: Testfakt.")


def test_maybe_speak_proactive_message_noop_when_nothing_to_say():
    core = make_core()
    core.proactive_agent.maybe_get_message = MagicMock(return_value=None)
    core.broadcast = MagicMock()

    core._maybe_speak_proactive_message()

    core.broadcast.assert_not_called()
    core._speak_with_interrupt.assert_not_called()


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
# Block A1 — Token-Streaming. Code-Default ist False (siehe __init__) —
# make_core() setzt es nicht explizit, jeder Test hier muss es also bewusst
# einschalten; das ist zugleich der Beweis, dass der Normalfall unangetastet
# bleibt (siehe erster Test unten).
# ----------------------------------------------------------------------
def test_streaming_disabled_by_default_sends_no_stream_chunk_or_stream_id():
    core = make_core()
    core.two_stage_enabled = True
    assert core.streaming_enabled is False  # Code-Default
    core._generate_quick_reply = MagicMock(return_value="Kurz gesagt.")
    core.handle_user_text = MagicMock(return_value={"text": "Ausführliche Antwort.", "source": "ollama-qwen2.5:14b"})
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    core.process_turn("Wie spät ist es?")

    assert not any(m.get("type") == "stream_chunk" for m in broadcasts)
    messages = [m for m in broadcasts if m.get("type") == "message" and m.get("role") == "trinity"]
    assert messages and all("stream_id" not in m for m in messages)
    # exakt der alte Aufruf, kein on_chunk-kwarg (bricht sonst assert_called_once_with in älteren Tests)
    core.handle_user_text.assert_called_once_with("Wie spät ist es?", task_type="default")


def test_streaming_enabled_broadcasts_chunks_and_finalizes_with_matching_stream_id():
    core = make_core()
    core.two_stage_enabled = True
    core.streaming_enabled = True
    core._generate_quick_reply = MagicMock(return_value="Kurz gesagt.")
    core.handle_user_text = MagicMock(return_value={"text": "Ausführliche Antwort.", "source": "ollama-qwen2.5:14b"})
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    core.process_turn("Wie spät ist es?")

    # _generate_quick_reply bekommt jetzt eine echte stream_id
    assert core._generate_quick_reply.call_args.kwargs.get("stream_id")
    # handle_user_text bekommt einen echten, aufrufbaren on_chunk-Callback
    assert callable(core.handle_user_text.call_args.kwargs.get("on_chunk"))

    done_chunks = [m for m in broadcasts if m.get("type") == "stream_chunk" and m["done"]]
    messages = [m for m in broadcasts if m.get("type") == "message" and m.get("role") == "trinity"]
    assert len(done_chunks) == 2  # je Stufe genau ein Ende-Signal
    assert len(messages) == 2
    assert {c["stream_id"] for c in done_chunks} == {m["stream_id"] for m in messages}


def test_single_stage_path_streams_when_enabled():
    """Auch der einstufige Pfad (reasoning/decision/research/complex)
    streamt, wenn aktiviert — nicht nur Two-Stage."""
    core = make_core()
    core.two_stage_enabled = True
    core.streaming_enabled = True
    core.handle_user_text = MagicMock(return_value={"text": "Antwort", "source": "ollama-deepseek-r1:14b"})
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    core.process_turn("Warum ist der Himmel blau?")

    assert callable(core.handle_user_text.call_args.kwargs.get("on_chunk"))
    done_chunks = [m for m in broadcasts if m.get("type") == "stream_chunk" and m["done"]]
    messages = [m for m in broadcasts if m.get("type") == "message" and m.get("role") == "trinity"]
    assert len(done_chunks) == 1
    assert messages[0]["stream_id"] == done_chunks[0]["stream_id"]


def test_interrupted_stage1_abandons_stray_stage2_stream_chunks():
    """Bricht der Nutzer Stufe 1 ab, läuft der Stufe-2-Hintergrund-Thread
    ggf. weiter — sein Streaming-Callback muss danach stillgelegt sein, sonst
    würde ein verspäteter Chunk noch in den NÄCHSTEN Turn hineinbroadcasten."""
    core = make_core()
    core.two_stage_enabled = True
    core.streaming_enabled = True
    core._generate_quick_reply = MagicMock(return_value="Kurz gesagt.")
    core._speak_with_interrupt = MagicMock(return_value=False)  # Nutzer redet dazwischen

    captured = {}
    stage2_called = threading.Event()

    def fake_handle_user_text(text, **kwargs):
        captured["on_chunk"] = kwargs.get("on_chunk")
        stage2_called.set()
        return {"text": "Ausführliche Antwort.", "source": "ollama-qwen2.5:14b"}

    core.handle_user_text = fake_handle_user_text
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    result = core.process_turn("Wie spät ist es?")
    assert result["interrupted"] is True
    assert stage2_called.wait(timeout=2), "Stufe-2-Hintergrundthread lief nie"

    broadcasts.clear()
    captured["on_chunk"]("verspäteter Chunk")
    assert broadcasts == []  # abgewürgt, kein Leck in den nächsten Turn


# ----------------------------------------------------------------------
# Block A2 — Reflex-Modell für Stufe 1. Code-Default ist False (siehe
# __init__), aus denselben Gründen wie beim Streaming-Flag oben.
# ----------------------------------------------------------------------
def test_reflex_disabled_by_default_uses_router_quick_task_type():
    core = make_core()
    assert core.reflex_enabled is False  # Code-Default
    core.router.ask = MagicMock(return_value={"text": "Antwort"})
    core.local.ask = MagicMock()

    reply = core._generate_quick_reply("Wie spät ist es?")

    assert reply == "Antwort"
    assert core.router.ask.call_args.kwargs.get("task_type") == "quick"
    core.local.ask.assert_not_called()


def test_reflex_enabled_calls_local_ask_directly_bypassing_router():
    core = make_core()
    core.reflex_enabled = True
    core.reflex_model = "qwen2.5:0.5b"
    core.local.ask = MagicMock(return_value="Kurzer Reflex.")
    core.router.ask = MagicMock()

    reply = core._generate_quick_reply("Wie spät ist es?")

    assert reply == "Kurzer Reflex."
    core.local.ask.assert_called_once()
    assert core.local.ask.call_args[0][0] == "qwen2.5:0.5b"
    core.router.ask.assert_not_called()  # A2: "kein Routing, kein Fallback nötig"


def test_reflex_failure_returns_empty_string_and_skips_stage_one():
    """A2: 'wenn es ausfällt einfach Stufe 1 überspringen' — identisch zum
    bestehenden Stufe-1-fehlgeschlagen-Fallback in _run_two_stage_turn()."""
    core = make_core()
    core.reflex_enabled = True
    core.local.ask = MagicMock(side_effect=LocalLLMError("qwen2.5:0.5b nicht gepullt"))

    assert core._generate_quick_reply("Wie spät ist es?") == ""


def test_reflex_enabled_starts_stage2_before_stage1_returns():
    """A2.3: 'Stufe-2-Call läuft parallel und sofort — nicht erst nach
    Stufe 1' — mit einem eigenen Reflex-Modell gibt es keinen Ollama-
    Ressourcenkonflikt mehr zwischen den Stufen (anders als im Nicht-Reflex-
    Pfad, siehe Test direkt danach), Stufe 2 darf also parallel starten."""
    core = make_core()
    core.two_stage_enabled = True
    core.reflex_enabled = True
    order = []
    stage2_started = threading.Event()

    def fake_generate_quick_reply(text, stream_id=None):
        # Gibt dem parallel gestarteten Stufe-2-Thread Zeit anzulaufen, BEVOR
        # Stufe 1 selbst "fertig" ist — bei sequentiellem (falschem)
        # Verhalten würde das hier bis zum Timeout hängen.
        stage2_started.wait(timeout=2)
        order.append("stage1_done")
        return "Kurz gesagt."

    def fake_handle_user_text(text, **kwargs):
        order.append("stage2_started")
        stage2_started.set()
        return {"text": "Ausführliche Antwort.", "source": "ollama-qwen2.5:14b"}

    core._generate_quick_reply = fake_generate_quick_reply
    core.handle_user_text = fake_handle_user_text
    core.broadcast = MagicMock()

    core.process_turn("Wie spät ist es?")

    assert order == ["stage2_started", "stage1_done"]


def test_reflex_disabled_stage2_starts_only_after_stage1_returns():
    """Symmetrisch zum Test oben: OHNE eigenes Reflex-Modell bleibt die
    real gefundene, sequentielle Reihenfolge (STATUS.md Phase 1) unverändert
    — beide Stufen teilen sich sonst dasselbe Ollama-Modell."""
    core = make_core()
    core.two_stage_enabled = True
    assert core.reflex_enabled is False
    order = []

    def fake_generate_quick_reply(text, stream_id=None):
        order.append("stage1_done")
        return "Kurz gesagt."

    def fake_handle_user_text(text, **kwargs):
        order.append("stage2_started")
        return {"text": "Ausführliche Antwort.", "source": "ollama-qwen2.5:14b"}

    core._generate_quick_reply = fake_generate_quick_reply
    core.handle_user_text = fake_handle_user_text
    core.broadcast = MagicMock()

    core.process_turn("Wie spät ist es?")

    assert order[0] == "stage1_done"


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


def test_an_interruption_is_logged_but_a_failed_voice_is_not():
    """Testplan 2026-09-27: eine Unterbrechung war nur an der Dauer von "speaking" zu erkennen."""
    import threading

    from backend.services import self_optimize

    core = make_core()
    del core._speak_with_interrupt
    core.broadcast = MagicMock()
    fired = threading.Event()
    fired.set()
    core.stt.monitor_for_interrupt = MagicMock(return_value=fired)
    core.tts.speak = MagicMock(return_value=False)
    assert core._speak_with_interrupt("Eine lange Antwort") is False
    core.stt.monitor_for_interrupt = MagicMock(return_value=threading.Event())    # nie ausgelöst: Stimme kaputt
    core._speak_with_interrupt("Noch eine Antwort")
    events = [e for e in self_optimize._read_interactions() if e.get("type") == "tts_interrupted"]
    assert [e["chars"] for e in events] == [len("Eine lange Antwort")]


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


# ----------------------------------------------------------------------
# Langzeit-Ziel "Bild-Generierung"/Ambient-Display-"stage"-Modus —
# process_turn() muss aus dem Orchestrator-Ergebnis die passenden
# zusätzlichen Broadcasts bauen (siehe main.py _handle_orchestrated_intent/
# process_turn).
# ----------------------------------------------------------------------
def test_image_gen_intent_broadcasts_image_and_projects_it():
    # seit 2026-10-29 (Builder Projection System) als Projektion aufs Display statt `stage`-Broadcast
    core = make_core()
    fake_image = MagicMock(data_url="data:image/png;base64,abc", prompt="ein Fuchs", path="outputs/images/x.png")
    core.orchestrator.handle_image_gen = MagicMock(
        return_value={"chat": "Bild erzeugt.", "speech": "Fertig.", "image": fake_image}
    )
    core.projection.project = MagicMock(return_value=None)
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    core.process_turn("Mal mir einen Fuchs.")

    image_msgs = [m for m in broadcasts if m.get("type") == "image"]
    assert image_msgs and image_msgs[0]["data_url"] == "data:image/png;base64,abc"
    assert core.projection.project.call_args.args == ("image", "outputs/images/x.png")
    assert not [m for m in broadcasts if m.get("type") == "stage"]


def test_image_gen_intent_without_image_broadcasts_neither():
    core = make_core()
    core.orchestrator.handle_image_gen = MagicMock(
        return_value={"chat": "Das Bild konnte ich gerade nicht erzeugen.", "speech": "Ging nicht.", "image": None}
    )
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    core.process_turn("Mal mir einen Fuchs.")

    assert not any(m.get("type") in ("image", "stage") for m in broadcasts)


def test_stage_intent_broadcasts_stage_message():
    core = make_core()
    core.orchestrator.handle_stage = MagicMock(
        return_value={
            "chat": "Zeige Wikipedia.", "speech": "Zeig ich dir.",
            "stage": {"action": "show", "kind": "url", "src": "https://wikipedia.org", "title": "Wikipedia"},
        }
    )
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    core.process_turn("Zeig mir wikipedia.org auf Bildschirm 2.")

    stage_msgs = [m for m in broadcasts if m.get("type") == "stage"]
    assert stage_msgs and stage_msgs[0]["src"] == "https://wikipedia.org"


def test_stage_intent_without_result_broadcasts_nothing():
    core = make_core()
    core.orchestrator.handle_stage = MagicMock(
        return_value={"chat": "Das habe ich nicht verstanden.", "speech": "Das habe ich nicht verstanden.", "stage": None}
    )
    broadcasts = []
    core.broadcast = MagicMock(side_effect=lambda msg: broadcasts.append(msg))

    core.process_turn("Irgendwas Wirres auf Bildschirm 2.")

    assert not any(m.get("type") == "stage" for m in broadcasts)


# ======================================================================
# Beta-Vorbereitung Block 1 (2026-09-21) — verständliche Systemmeldungen,
# Ollama-Überwachung, Mikrofon-Erkennung, Setup-Wizard-Schnittstelle
# ======================================================================
import asyncio  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest.mock import AsyncMock  # noqa: E402

import numpy as np  # noqa: E402

from backend import main as main_module  # noqa: E402
from backend.services import user_messages as um  # noqa: E402
from backend.services import error_codes  # noqa: E402


def make_spy_core(has_claude=False):
    core = make_core()
    core.broadcast = MagicMock()
    core.has_claude = lambda: has_claude
    core._speak_notice = MagicMock()  # nie echt sprechen (pyttsx3) in Tests
    return core


def sent(core):
    return [call.args[0] for call in core.broadcast.call_args_list]


# ---- notice() / clear_notice() ----
def test_notice_broadcasts_a_system_notice_with_action():
    core = make_spy_core()
    assert core.notice("api_key_missing", "Kein Key.", level="warning", action=um.ACTION_OPEN_SETUP) is True
    [message] = sent(core)
    timestamp = message.pop("timestamp")  # E.7 (2026-11-14): Zeitpunkt, Priorität und Kategorie aus dem Verlauf
    assert timestamp.startswith("20")
    assert message == {
        "type": "system_notice", "code": "api_key_missing", "level": "warning",
        "text": "Kein Key.", "action": "open_setup", "priority": "normal", "category": "system",
        "error_code": "T-102", "fix": error_codes.CODES["api_key_missing"][1],  # 27.7
    }


def test_notice_error_code_can_be_switched_off_and_confirmations_have_none():
    core = make_spy_core()
    core.notice("ollama_back", "Ollama läuft wieder.", level="ok")
    core.notices_cfg["error_codes"] = False  # Regel 9
    core.notice("ollama_down", "Ollama ist aus.", level="warning")
    assert all("error_code" not in m and "fix" not in m for m in sent(core))


def test_notice_omits_action_key_when_there_is_none():
    core = make_spy_core()
    core.notice("x", "Text")
    assert "action" not in sent(core)[0]


def test_notice_is_rate_limited_per_code():
    core = make_spy_core()
    assert core.notice("a", "1", min_interval=60) is True
    assert core.notice("a", "2", min_interval=60) is False   # gleicher Code, zu früh
    assert core.notice("b", "3", min_interval=60) is True    # anderer Code
    assert core.notice("a", "4", min_interval=0) is True     # ohne Sperre
    assert [m["text"] for m in sent(core)] == ["1", "3", "4"]


def test_sticky_notice_stays_active_until_cleared_and_clear_is_broadcast():
    core = make_spy_core()
    core.notice("ollama_down", "Aus", sticky=True)
    assert "ollama_down" in core._active_notices
    core.broadcast.reset_mock()

    assert core.clear_notice("ollama_down") is True
    assert sent(core) == [{"type": "system_notice_clear", "code": "ollama_down"}]
    assert core.clear_notice("ollama_down") is False  # zweites Mal: nichts zu tun
    assert len(sent(core)) == 1


def test_non_sticky_notice_is_not_kept_for_late_clients():
    core = make_spy_core()
    core.notice("info", "einmalig")
    assert core._active_notices == {}


def test_clearing_a_notice_makes_it_sendable_again_immediately():
    core = make_spy_core()
    core.notice("mic", "weg", sticky=True, min_interval=3600)
    core.clear_notice("mic")
    assert core.notice("mic", "wieder weg", sticky=True, min_interval=3600) is True


# ---- Ollama-Überwachung (1.4) ----
def down():
    return {"enabled": True, "reachable": False, "models": []}


def up(models=(DEFAULT_PRIMARY_MODEL,)):
    return {"enabled": True, "reachable": True, "models": list(models)}


def notice_codes(core):
    return [m.get("code") for m in sent(core)]


def test_ollama_down_announces_once_with_exact_text_and_logs_warning(caplog):
    core = make_spy_core(has_claude=True)
    with caplog.at_level("WARNING", logger="trinity.main"):
        core.apply_ollama_health(down())
        core.apply_ollama_health(down())   # nächster 60s-Check: unverändert
        core.apply_ollama_health(down())
    notices = [m for m in sent(core) if m["type"] == "system_notice"]
    assert len(notices) == 1
    assert notices[0]["text"] == "Ollama nicht erreichbar — lokale Modelle deaktiviert, nutze Claude API als Fallback"
    assert notices[0]["code"] == "ollama_down"
    assert any("Ollama nicht erreichbar" in r.getMessage() for r in caplog.records)  # -> logs/trinity.log
    assert core.health == {"ollama": False, "models": []}


def test_ollama_down_without_api_key_does_not_promise_a_claude_fallback():
    core = make_spy_core(has_claude=False)
    core.apply_ollama_health(down())
    text = sent(core)[0]["text"]
    assert "nutze Claude API" not in text
    assert "kein API Key" in text


def test_ollama_coming_back_clears_the_warning_without_restart():
    core = make_spy_core()
    core.apply_ollama_health(down())
    core.broadcast.reset_mock()

    core.apply_ollama_health(up())

    assert notice_codes(core) == ["ollama_down", "ollama_back"]
    assert sent(core)[0]["type"] == "system_notice_clear"
    assert sent(core)[1]["text"] == um.ollama_back()
    assert "ollama_down" not in core._active_notices
    assert core.health["ollama"] is True


def test_healthy_ollama_with_the_model_stays_silent():
    core = make_spy_core()
    core.apply_ollama_health(up())
    core.apply_ollama_health(up())
    assert sent(core) == []


def test_missing_primary_model_tells_the_user_how_to_pull_it_once():
    core = make_spy_core()
    core.apply_ollama_health(up(models=["llava:13b"]))
    core.apply_ollama_health(up(models=["llava:13b"]))
    notices = [m for m in sent(core) if m["type"] == "system_notice"]
    assert len(notices) == 1
    assert notices[0]["text"] == "Modell qwen2.5:7b nicht gefunden. Bitte `ollama pull qwen2.5:7b` ausführen."

    core.broadcast.reset_mock()
    core.apply_ollama_health(up())  # Nutzer hat gepullt
    assert sent(core) == [{"type": "system_notice_clear", "code": "model_missing"}]


def test_ollama_monitor_ignores_disabled_local_llm():
    core = make_spy_core()
    core.apply_ollama_health({"enabled": False, "reachable": False, "models": []})
    assert sent(core) == []
    assert core.health == {"ollama": None, "models": []}


def test_ollama_monitor_loop_checks_immediately_and_repeats(monkeypatch):
    core = make_spy_core()
    healths = iter([down(), up()])
    core.local.health = MagicMock(side_effect=lambda: next(healths))

    async def run():
        task = asyncio.create_task(main_module._ollama_monitor_loop(core, interval_seconds=0.05))
        await asyncio.sleep(0.4)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    codes = notice_codes(core)
    assert codes[0] == "ollama_down"       # sofort beim Start, nicht erst nach 60s
    assert "ollama_back" in codes           # und ohne Neustart wieder aufgehoben


def test_ollama_monitor_loop_survives_a_failing_check():
    core = make_spy_core()
    results = iter([RuntimeError("Executor kaputt"), up()])

    def health():
        value = next(results)
        if isinstance(value, Exception):
            raise value
        return value

    core.local.health = health

    async def run():
        task = asyncio.create_task(main_module._ollama_monitor_loop(core, interval_seconds=0.05))
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert core.health["ollama"] is True  # zweiter Durchlauf lief trotz Fehler im ersten


def test_ollama_monitor_restarts_a_hanging_server_after_the_second_failure():
    """Anhang D.9.3: zweimal hintereinander stumm -> Neustart mit kurzer Meldung, danach sofort neu prüfen."""
    core = make_spy_core()
    healths = iter([down(), down(), up(), up()])
    core.local.health = MagicMock(side_effect=lambda: next(healths))
    core.ollama_repair = MagicMock()
    core.ollama_repair.due.return_value = True
    core.ollama_repair.restart.return_value = True

    async def run():
        task = asyncio.create_task(main_module._ollama_monitor_loop(core, interval_seconds=0.05))
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert core.ollama_repair.restart.call_count == 1
    codes = notice_codes(core)
    assert codes.index("ollama_down") < codes.index("ollama_restart") < codes.index("ollama_back")
    assert {"type": "system_notice_clear", "code": "ollama_restart"} in sent(core)
    assert "ollama_restart" not in core._active_notices


def test_ollama_monitor_does_not_restart_after_a_single_failure():
    core = make_spy_core()
    healths = iter([down(), up(), up()])
    core.local.health = MagicMock(side_effect=lambda: next(healths))
    core.ollama_repair = MagicMock()
    core.ollama_repair.due.return_value = True

    async def run():
        task = asyncio.create_task(main_module._ollama_monitor_loop(core, interval_seconds=0.05))
        await asyncio.sleep(0.2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    core.ollama_repair.restart.assert_not_called()


# ---- technische Ereignisse -> verständliche Meldungen (1.6, 1.3) ----
def test_ram_low_event_forces_xtts_to_cpu_and_informs_the_user():
    core = make_spy_core()
    core.tts.force_cpu = MagicMock()
    core._on_backend_event("ram_low", available_gb=3.2, model="qwen2.5:14b")
    core.tts.force_cpu.assert_called_once()
    notice = sent(core)[0]
    assert notice["level"] == "warning"
    assert "3.2 GB" in notice["text"]


def test_ram_critical_event_message_depends_on_claude_availability():
    with_claude = make_spy_core(has_claude=True)
    with_claude._on_backend_event("ram_critical", available_gb=0.4, model="m")
    assert "Ich nutze solange Claude" in sent(with_claude)[0]["text"]

    without = make_spy_core(has_claude=False)
    without._on_backend_event("ram_critical", available_gb=0.4, model="m")
    assert "Ohne API Key kann ich gerade nicht antworten" in sent(without)[0]["text"]


def test_api_key_invalid_event_links_to_the_setup():
    core = make_spy_core()
    core._on_backend_event("api_key_invalid")
    notice = sent(core)[0]
    assert notice["text"] == um.API_KEY_INVALID
    assert notice["action"] == "open_setup"
    assert notice["level"] == "error"


def test_unknown_backend_events_are_ignored():
    core = make_spy_core()
    core._on_backend_event("irgendwas_neues", foo=1)
    assert sent(core) == []


def test_services_report_events_to_the_core():
    core = make_core()
    assert core.local.on_event == core._on_backend_event
    assert core.llm.on_event == core._on_backend_event


# ---- Fehlererklärung statt "keine Verbindung zu Claude" (1.3) ----
def fallback_result():
    return {"text": "Entschuldige, ich habe gerade keine Verbindung zu Claude.", "source": "fallback"}


def test_explain_fallback_without_key_names_ollama_and_links_the_setup():
    core = make_spy_core(has_claude=False)
    core.router = MagicMock()
    core.router.last_failure.return_value = {"local": ["unreachable", "unreachable"], "claude": "not_configured"}

    result = core._explain_fallback(fallback_result())

    assert result["source"] == "fallback"
    assert "keine Verbindung zu Claude" not in result["text"]
    assert "Ollama" in result["text"] and "API Key" in result["text"]
    notice = [m for m in sent(core) if m["type"] == "system_notice"][0]
    assert notice["code"] == "api_key_missing"
    assert notice["text"] == "Kein API Key hinterlegt. Bitte im Setup eingeben."
    assert notice["action"] == "open_setup"


def test_explain_fallback_skips_the_key_hint_when_ollama_down_is_shown_or_mode_is_local():
    """2026-11-09 (Probelauf frische Installation): auf „Hallo“ bei gestopptem Ollama kamen zwei Meldungen, eine davon
    „Kein API Key hinterlegt. Bitte im Setup eingeben.“ — obwohl Lokal gewählt war und der Ausfall schon gemeldet."""
    for active, settings in (({"ollama_down"}, {}), (set(), {"setup": {"operating_mode": "local"}})):
        core = make_spy_core(has_claude=False)
        core.settings = settings
        core._active_notices = {code: {} for code in active}
        core.router = MagicMock()
        core.router.last_failure.return_value = {"local": ["unreachable", "unreachable"], "claude": "not_configured"}
        result = core._explain_fallback(fallback_result())
        assert "Ollama" in result["text"]                       # die Erklärung bleibt
        assert not [m for m in sent(core) if m.get("code") == "api_key_missing"]


def test_explain_fallback_with_key_does_not_nag_about_the_key():
    core = make_spy_core(has_claude=True)
    core.router = MagicMock()
    core.router.last_failure.return_value = {"local": ["timeout"], "claude": "connection"}
    result = core._explain_fallback(fallback_result())
    assert result["text"] != fallback_result()["text"]
    assert not [m for m in sent(core) if m.get("code") == "api_key_missing"]


def test_explain_fallback_keeps_original_text_when_cause_is_unknown():
    core = make_spy_core()
    core.router = MagicMock()
    core.router.last_failure.return_value = {"local": [], "claude": None}
    assert core._explain_fallback(fallback_result()) == fallback_result()


def test_explain_fallback_tolerates_a_router_that_returns_no_dict():
    core = make_spy_core()
    core.router = MagicMock()  # last_failure() liefert einen MagicMock
    assert core._explain_fallback(fallback_result()) == fallback_result()


def test_explain_fallback_never_raises():
    core = make_spy_core()
    core.router = MagicMock()
    core.router.last_failure.side_effect = RuntimeError("kaputt")
    assert core._explain_fallback(fallback_result()) == fallback_result()


def test_user_turn_without_any_model_shows_the_real_cause_in_the_chat(monkeypatch):
    """Ende-zu-Ende durch handle_user_text(): Ollama aus + kein Key."""
    core = make_spy_core(has_claude=False)
    core.router = MagicMock()
    core.router.ask.return_value = fallback_result()
    core.router.last_failure.return_value = {"local": ["unreachable"], "claude": "not_configured"}
    core.memory.get_context = MagicMock(return_value={"combined": ""})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())

    result = core.handle_user_text("Hallo?")

    assert "keine Verbindung zu Claude" not in result["text"]
    assert "Ollama" in result["text"]
    # Fehlererklärung != Aussage Trinitys: im Verlauf steht nur die Frage des Nutzers (siehe handle_user_text)
    assert [c.args[0] for c in core.memory.log_message.call_args_list] == ["user"]


# ---- "Lokales KI-Modell nicht verfügbar. Fallback auf Claude API aktiv." (1.3) ----
def claude_answer():
    return {"text": "Antwort von Claude", "source": "claude"}


def test_local_outage_answered_by_claude_shows_the_1_3_message_once():
    core = make_spy_core(has_claude=True)
    core.router = MagicMock()
    core.router.last_failure.return_value = {"local": ["unreachable", "unreachable"], "claude": None}

    core._note_local_fallback(claude_answer())
    core._note_local_fallback(claude_answer())  # zweite Anfrage direkt danach: kein Spam

    notices = [m for m in sent(core) if m["type"] == "system_notice"]
    assert len(notices) == 1
    assert notices[0]["text"] == "Lokales KI-Modell nicht verfügbar. Fallback auf Claude API aktiv."
    assert notices[0]["code"] == "local_unavailable"


def test_local_outage_message_is_skipped_when_the_monitor_already_reported_it():
    core = make_spy_core(has_claude=True)
    core.router = MagicMock()
    core.router.last_failure.return_value = {"local": ["unreachable"], "claude": None}
    core.notice("ollama_down", "schon gemeldet", sticky=True)
    core.broadcast.reset_mock()

    core._note_local_fallback(claude_answer())

    assert sent(core) == []


@pytest.mark.parametrize(
    "result, failure",
    [
        ({"text": "x", "source": "ollama-qwen2.5:14b"}, {"local": [], "claude": None}),     # lokal beantwortet
        ({"text": "x", "source": "claude"}, {"local": [], "claude": None}),                 # research: Claude zuerst
        ({"text": "x", "source": "claude"}, {"local": ["timeout"], "claude": None}),        # Timeout ist Block 2.3
        ({"text": "x", "source": "claude"}, {"local": ["disabled"], "claude": None}),       # lokal bewusst aus
    ],
)
def test_no_local_outage_message_in_other_situations(result, failure):
    core = make_spy_core(has_claude=True)
    core.router = MagicMock()
    core.router.last_failure.return_value = failure
    core._note_local_fallback(result)
    assert sent(core) == []


def test_a_cloud_answer_after_a_local_failure_always_gets_a_notice():
    """Nutzer-Entscheidung 2026-11-10: Gemischt, das lokale Modell fällt aus -> der Cloud-Anbieter antwortet weiter
    (auch auf Persönliches), aber zu jeder solchen Antwort kommt ein Hinweis."""
    core = make_spy_core(has_claude=False)
    core.router = MagicMock()
    core.router.last_failure.return_value = {"local": ["unreachable"], "claude": None}
    core._note_local_fallback({"text": "x", "source": "cloud-groq"})
    core._note_local_fallback({"text": "y", "source": "cloud-groq"})
    notices = [m for m in sent(core) if m["type"] == "system_notice"]
    assert [n["code"] for n in notices] == ["cloud_fallback", "cloud_fallback"]      # jede solche Antwort
    assert notices[0]["text"] == ("Das lokale Modell hat nicht geantwortet — diese Antwort kam von Groq "
                                  "(ohne Gedächtnis-Inhalte, bekannte Namen als Platzhalter).")
    core.broadcast.reset_mock()
    for failure, result in (({"local": []}, {"text": "x", "source": "cloud-groq"}),            # Cloud zuerst gewollt
                            ({"local": ["disabled"]}, {"text": "x", "source": "cloud-groq"}),  # lokal bewusst aus
                            ({"local": ["unreachable"]}, {"text": "x", "source": "cloud-groq", "fast": True})):  # Vordertür
        core.router.last_failure.return_value = failure
        core._note_local_fallback(result)
    assert sent(core) == []


def test_local_outage_message_never_raises():
    core = make_spy_core(has_claude=True)
    core.router = MagicMock()
    core.router.last_failure.side_effect = RuntimeError("kaputt")
    core._note_local_fallback(claude_answer())  # kein Absturz


def test_handle_user_text_reports_the_outage_when_claude_answers(monkeypatch):
    core = make_spy_core(has_claude=True)
    core.router = MagicMock()
    core.router.ask.return_value = claude_answer()
    core.router.last_failure.return_value = {"local": ["unreachable"], "claude": None}
    core.memory.get_context = MagicMock(return_value={"combined": ""})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())

    result = core.handle_user_text("Hallo?")

    assert result["text"] == "Antwort von Claude"
    assert any(m.get("code") == "local_unavailable" for m in sent(core))


# ---- kein Mikrofon (1.3) ----
def test_cycle_reports_missing_microphone_instead_of_no_speech():
    core = make_spy_core()
    core._set_state = MagicMock()
    core.stt.record_until_silence = MagicMock(return_value=np.zeros(0, dtype="float32"))
    core.stt.input_available = False
    assert core.run_conversation_cycle() == {"skipped": True, "reason": "no_microphone"}


def test_cycle_still_reports_no_speech_when_the_mic_works():
    core = make_spy_core()
    core._set_state = MagicMock()
    core.stt.record_until_silence = MagicMock(return_value=np.zeros(0, dtype="float32"))
    core.stt.input_available = True
    assert core.run_conversation_cycle() == {"skipped": True, "reason": "no_speech"}


def test_handle_no_microphone_announces_once_pauses_and_goes_idle():
    core = make_spy_core()
    core._set_state = MagicMock()
    with patch("backend.main.time.sleep") as mock_sleep:
        core._handle_no_microphone()
        core._handle_no_microphone()
        core._handle_no_microphone()
    notices = [m for m in sent(core) if m["type"] == "system_notice"]
    assert len(notices) == 1                       # nur EINE Meldung, kein Spam
    assert notices[0]["text"] == "Kein Mikrofon erkannt. Bitte Mikrofon anschließen und Trinity neu starten."
    assert "no_microphone" in core._active_notices
    assert mock_sleep.call_count == 3              # aber JEDES Mal gewartet -> keine Endlosschleife
    mock_sleep.assert_called_with(main_module.NO_MICROPHONE_RETRY_SECONDS)
    core._set_state.assert_called_with("idle")


def test_voice_loop_pauses_instead_of_spinning_without_a_microphone():
    """Real beobachteter Fehler VOR der Beta-Vorbereitung: ohne Mikrofon kehrte
    der Zyklus sofort zurück und der Loop drehte ohne Pause im Kreis."""
    core = make_core()
    core._maybe_speak_proactive_message = MagicMock()
    handled = threading.Event()
    core.run_conversation_cycle = lambda: {"skipped": True, "reason": "no_microphone"}

    def fake_handle():
        handled.set()
        time.sleep(0.02)

    core._handle_no_microphone = fake_handle
    try:
        core.start_conversation_loop_thread()
        assert handled.wait(timeout=2)
        core._maybe_speak_proactive_message.assert_not_called()
    finally:
        core._game_mode_active.set()  # Loop-Thread sauber anhalten


def test_win_j_without_microphone_is_not_silent():
    """Ohne Mikrofon und ohne laufenden Voice Loop hätte Win+J sonst nichts getan."""
    core = make_spy_core()
    core._loop_running = False
    core._set_state = MagicMock()
    core.run_conversation_cycle = MagicMock(return_value={"skipped": True, "reason": "no_microphone"})

    core._manual_wake_cycle()

    notices = [m for m in sent(core) if m["type"] == "system_notice"]
    assert [n["code"] for n in notices] == ["no_microphone"]
    assert notices[0]["text"] == um.NO_MICROPHONE_CHAT
    core._set_state.assert_called_with("idle")


def test_win_j_with_working_microphone_adds_no_notice():
    core = make_spy_core()
    core.run_conversation_cycle = MagicMock(return_value={"skipped": False, "reply": "hi"})
    core._manual_wake_cycle()
    assert sent(core) == []


def test_microphone_reappearing_clears_the_warning():
    core = make_spy_core()
    core.notice("no_microphone", "weg", sticky=True)
    core.broadcast.reset_mock()
    core.stt.input_available = True

    core._microphone_recovered_if_needed()

    assert sent(core)[0] == {"type": "system_notice_clear", "code": "no_microphone"}
    assert sent(core)[1]["text"] == um.MICROPHONE_BACK
    assert "no_microphone" not in core._active_notices


def test_working_microphone_without_prior_problem_stays_silent():
    core = make_spy_core()
    core.stt.input_available = True
    core._microphone_recovered_if_needed()
    assert sent(core) == []


# ---- WebSocket-Schnittstelle für HUD und Setup-Wizard ----
def ws_message(core, payload):
    ws = MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return ws


def test_hud_ready_replays_active_notices_to_that_client_only():
    core = make_spy_core()
    core.notice("ollama_down", "Aus", level="warning", sticky=True)
    core.notice("einmalig", "nicht klebend")
    core.broadcast.reset_mock()

    ws = ws_message(core, {"type": "hud_ready"})

    delivered = [json.loads(call.args[0]) for call in ws.send.call_args_list]
    notices = [m for m in delivered if m["type"] == "system_notice"]
    assert [m["code"] for m in notices] == ["ollama_down"]
    core.broadcast.assert_not_called()  # nur an diesen einen Client, nicht an alle


def test_hud_ready_without_active_notices_sends_no_notice():
    # Dashboard-Redesign (2026-09-22): hud_ready schickt jetzt IMMER auch
    # dashboard_data (Sternensystem + "Relevant Now") — nur die Notice-
    # Wiederholung bleibt an aktive Meldungen gebunden.
    core = make_spy_core()
    ws = ws_message(core, {"type": "hud_ready"})
    delivered = [json.loads(call.args[0]) for call in ws.send.call_args_list]
    assert [m for m in delivered if m["type"] == "system_notice"] == []


def test_hud_ready_sends_dashboard_data_with_project_map_and_relevant_now():
    core = make_spy_core()
    ws = ws_message(core, {"type": "hud_ready"})
    delivered = [json.loads(call.args[0]) for call in ws.send.call_args_list]
    dashboard_msgs = [m for m in delivered if m["type"] == "dashboard_data"]
    assert len(dashboard_msgs) == 1
    assert set(dashboard_msgs[0]["project_map"]["hubs"]) == {"Gehirn", "Hand", "Stimme"}
    assert isinstance(dashboard_msgs[0]["relevant_now"], list)


def test_get_dashboard_data_message_sends_dashboard_data():
    core = make_spy_core()
    ws = ws_message(core, {"type": "get_dashboard_data"})
    delivered = [json.loads(call.args[0]) for call in ws.send.call_args_list]
    assert [m["type"] for m in delivered] == ["dashboard_data"]


def test_get_setup_info_returns_microphones_and_xtts_availability(monkeypatch):
    core = make_spy_core()
    devices = [{"name": "Mikrofon (Headset)", "index": 1, "default": True}]
    monkeypatch.setattr(main_module, "list_input_devices", lambda: devices)
    monkeypatch.setattr(main_module.importlib.util, "find_spec", lambda name: object() if name == "TTS" else None)
    monkeypatch.setattr(main_module.tts_service, "list_windows_voices", lambda: [])  # Anhang D.7, eigener Test
    monkeypatch.setattr(main_module.piper_voices, "catalog", lambda: [])

    ws = ws_message(core, {"type": "get_setup_info"})

    reply = json.loads(ws.send.call_args.args[0])
    assert reply == {"type": "setup_info", "audio_devices": devices, "xtts_available": True, "windows_voices": [],
                     "english_voices": [{"id": "af_heart", "label": "weiblich"}, {"id": "am_michael", "label": "männlich"}],
                     "piper_voices": []}


def test_get_setup_info_reports_missing_xtts(monkeypatch):
    core = make_spy_core()
    monkeypatch.setattr(main_module, "list_input_devices", lambda: [])
    monkeypatch.setattr(main_module.importlib.util, "find_spec", lambda name: None)
    reply = json.loads(ws_message(core, {"type": "get_setup_info"}).send.call_args.args[0])
    assert reply["xtts_available"] is False
    assert reply["audio_devices"] == []


def test_restart_backend_message_triggers_a_controlled_restart():
    core = make_spy_core()
    core.request_restart = MagicMock()
    ws_message(core, {"type": "restart_backend"})
    core.request_restart.assert_called_once()
    assert "Einrichtung gespeichert" in core.request_restart.call_args.kwargs["notify_text"]


def test_request_restart_uses_custom_notification_text():
    core = make_core()
    core.notify = MagicMock()
    with patch("backend.main.threading.Thread"):
        core.request_restart("Setup", notify_text="Einrichtung gespeichert — Trinity startet kurz neu…")
    core.notify.assert_called_once_with("Einrichtung gespeichert — Trinity startet kurz neu…", level="info")


def test_request_restart_default_text_is_unchanged_for_deploys():
    core = make_core()
    core.notify = MagicMock()
    with patch("backend.main.threading.Thread"):
        core.request_restart("Selbstentwicklung deployed")
    assert "genehmigte Änderung" in core.notify.call_args.args[0]


# ---- Sicherheit: WebSocket-Origin ----
def test_websocket_allows_only_local_clients_no_web_origins():
    allowed = main_module.WS_ALLOWED_ORIGINS
    assert None in allowed          # Skripte/Tests ohne Origin-Header
    assert "file://" in allowed     # Electron-Fenster (real gemessen: "file://", nicht "null")
    assert "null" not in allowed    # sandboxed iframes/data:-Seiten senden "null" — dürfen nicht durch
    assert not [o for o in allowed if isinstance(o, str) and o.startswith(("http://", "https://"))]


def test_real_websocket_server_rejects_web_pages_and_accepts_local_clients():
    """Gegen einen ECHTEN websockets-Server mit genau der Produktions-Konfiguration."""
    import socket

    import websockets

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    async def handler(ws):
        await ws.send("hallo")

    async def probe(origin):
        headers = {"Origin": origin} if origin is not None else None
        try:
            async with websockets.connect(f"ws://localhost:{port}", additional_headers=headers, open_timeout=3) as ws:
                return await ws.recv() == "hallo"
        except Exception:  # noqa: BLE001
            return False

    async def scenario():
        async with websockets.serve(handler, "localhost", port, origins=main_module.WS_ALLOWED_ORIGINS):
            return {
                "kein Origin": await probe(None),
                "Electron file://": await probe("file://"),
                "null (sandboxed iframe)": await probe("null"),
                "https-Webseite": await probe("https://evil.example"),
                "http-Webseite": await probe("http://evil.example"),
                "localhost-Webseite": await probe("http://localhost:8090"),
            }

    result = asyncio.run(scenario())
    assert result == {
        "kein Origin": True,
        "Electron file://": True,
        "null (sandboxed iframe)": False,
        "https-Webseite": False,
        "http-Webseite": False,
        "localhost-Webseite": False,
    }


def test_websocket_server_is_started_with_the_origin_allowlist():
    source = (Path(main_module.__file__)).read_text(encoding="utf-8")
    assert "handler, host, port, origins=WS_ALLOWED_ORIGINS, process_request=make_ws_token_check(ws_token)," in source
    assert "write_ws_token() if cfg_get(settings, \"websocket.require_token\", True) else None" in source


# ======================================================================
# Beta-Vorbereitung Block 2 (2026-09-21) — Begrüßung, Voice-Feedback,
# Timeouts im Chat
# ======================================================================
from backend.services import model_router as model_router_module  # noqa: E402


def make_onboarding_core(monkeypatch, completed=False):
    core = make_spy_core()
    core._onboarding_done = completed
    core.say_when_idle = MagicMock()
    saved = MagicMock(return_value=True)
    monkeypatch.setattr(main_module, "update_settings", saved)
    core._collect_capabilities = MagicMock(return_value=[
        {"id": "voice", "label": "Voice", "active": True, "detail": "aktiv"},
        {"id": "vision", "label": "Vision", "active": False, "detail": "LLaVA nicht installiert"},
    ])
    return core, saved


def sent_json(ws):
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


# ---- 2.1 Begrüßung ----
def test_first_hud_gets_greeting_overview_and_spoken_hello_exactly_once(monkeypatch):
    core, saved = make_onboarding_core(monkeypatch)

    ws = ws_message(core, {"type": "hud_ready"})

    messages = [m for m in sent_json(ws) if m["type"] == "onboarding"]
    assert len(messages) == 1
    onboarding = messages[0]
    assert onboarding["greeting"] == (
        "Hey, ich bin Trinity. Du kannst mich mit Win+J aktivieren oder einfach sprechen "
        "wenn das Mikrofon aktiv ist."
    )
    assert onboarding["closing"] == "Sag mir einfach was du brauchst."
    assert [c["id"] for c in onboarding["capabilities"]] == ["voice", "vision"]
    core.say_when_idle.assert_called_once_with(onboarding["greeting"])
    saved.assert_called_once_with({"onboarding": {"completed": True}})


def test_greeting_is_never_repeated_once_completed(monkeypatch):
    core, saved = make_onboarding_core(monkeypatch)
    ws_message(core, {"type": "hud_ready"})

    second = ws_message(core, {"type": "hud_ready"})

    assert [m for m in sent_json(second) if m["type"] == "onboarding"] == []
    assert core.say_when_idle.call_count == 1
    assert saved.call_count == 1


def test_greeting_is_skipped_when_flag_is_already_set_in_settings(monkeypatch):
    core, saved = make_onboarding_core(monkeypatch, completed=True)
    ws = ws_message(core, {"type": "hud_ready"})
    assert [m for m in sent_json(ws) if m["type"] == "onboarding"] == []
    core.say_when_idle.assert_not_called()
    saved.assert_not_called()


def test_greeting_state_is_read_from_settings_at_startup():
    fresh = make_core(onboarding={"completed": False})
    assert fresh._onboarding_done is False
    assert make_core()._onboarding_done is True   # Test-Basis: schon erledigt


def test_two_huds_connecting_at_the_same_time_greet_only_once(monkeypatch):
    core, saved = make_onboarding_core(monkeypatch)

    async def both():
        first, second = MagicMock(), MagicMock()
        first.send, second.send = AsyncMock(), AsyncMock()
        await asyncio.gather(
            core.handle_ws_message(first, json.dumps({"type": "hud_ready"})),
            core.handle_ws_message(second, json.dumps({"type": "hud_ready"})),
        )
        return first, second

    first, second = asyncio.run(both())
    greetings = [m for ws in (first, second) for m in sent_json(ws) if m["type"] == "onboarding"]
    assert len(greetings) == 1
    assert core.say_when_idle.call_count == 1


def test_failed_greeting_delivery_is_retried_next_time_and_not_marked_done(monkeypatch):
    core, saved = make_onboarding_core(monkeypatch)
    broken = MagicMock()
    broken.send = AsyncMock(side_effect=ConnectionError("HUD sofort wieder zu"))

    asyncio.run(core.handle_ws_message(broken, json.dumps({"type": "hud_ready"})))

    assert core._onboarding_done is False
    core.say_when_idle.assert_not_called()   # nichts gesprochen, wenn niemand es sieht
    saved.assert_not_called()                # nicht als erledigt gespeichert

    working = ws_message(core, {"type": "hud_ready"})
    assert [m for m in sent_json(working) if m["type"] == "onboarding"]


def test_a_failing_settings_write_does_not_break_the_greeting(monkeypatch):
    core, saved = make_onboarding_core(monkeypatch)
    saved.return_value = False
    ws = ws_message(core, {"type": "hud_ready"})
    assert [m for m in sent_json(ws) if m["type"] == "onboarding"]
    core.say_when_idle.assert_called_once()


def test_only_the_hud_triggers_the_greeting_not_the_wizard(monkeypatch):
    core, saved = make_onboarding_core(monkeypatch)
    monkeypatch.setattr(main_module, "list_input_devices", lambda: [])
    ws_message(core, {"type": "get_setup_info"})   # Wizard fragt nur die Geräte ab
    assert core.say_when_idle.call_count == 0
    assert core._onboarding_done is False


def test_capabilities_reflect_the_real_state(monkeypatch):
    core = make_spy_core()
    core.settings = {
        "builder": {"enabled": True}, "shortcuts": {"builder": "Super+B"},
        "dashboard": {"enabled": True}, "vision": {"enabled": True, "model": "llava:13b"},
    }
    core.local.enabled = True
    core.health = {"ollama": True, "models": ["qwen2.5:14b"]}
    core.dashboard_running, core.dashboard_port = True, 8090
    core.stt.input_available = True

    caps = {c["id"]: c for c in core._collect_capabilities()}

    assert caps["voice"] == {"id": "voice", "label": "Voice", "active": True, "detail": "aktiv"}
    assert caps["builder"]["detail"] == "aktiv (Win+B)"
    assert caps["dashboard"]["detail"] == "aktiv (localhost:8090)"
    assert caps["vision"] == {"id": "vision", "label": "Vision", "active": False,
                              "detail": "braucht noch das Bildmodell „llava:13b“ — laden im Panel Models (ca. 8 GB)"}
    # 2026-11-09: ohne Eintrag nennt die Begrüßung Alt+B — Win+B belegt Windows, Electron weicht ohnehin auf Alt+B aus
    core.settings = {"builder": {"enabled": True}}
    caps = {c["id"]: c for c in core._collect_capabilities()}
    assert caps["builder"]["detail"] == "aktiv (Alt+B)"


def test_capabilities_show_grey_dots_with_reasons():
    core = make_spy_core()
    core.settings = {"builder": {"enabled": False}, "dashboard": {"enabled": True, "port": 8090}, "vision": {"enabled": True}}
    core.local.enabled = True
    core.health = {"ollama": False, "models": []}
    core.dashboard_running = False
    core.stt.input_available = False

    caps = {c["id"]: c for c in core._collect_capabilities()}

    assert (caps["voice"]["active"], caps["voice"]["detail"]) == (False, "kein Mikrofon erkannt")
    assert (caps["builder"]["active"], caps["builder"]["detail"]) == (False, "deaktiviert")
    assert caps["dashboard"]["active"] is False and "nicht gestartet" in caps["dashboard"]["detail"]
    assert caps["vision"]["detail"] == "Ollama nicht erreichbar"


def test_capabilities_probe_the_microphone_when_it_was_never_tried(monkeypatch):
    core = make_spy_core()
    core.settings = {}
    core.health = {"ollama": True, "models": []}
    core.stt.input_available = None
    probe = MagicMock(return_value=True)
    monkeypatch.setattr(main_module, "probe_input_device", probe)

    caps = {c["id"]: c for c in core._collect_capabilities()}

    probe.assert_called_once()
    assert caps["voice"]["active"] is True


def test_capabilities_ask_ollama_when_health_is_still_unknown():
    core = make_spy_core()
    core.settings = {"vision": {"enabled": True, "model": "llava:13b"}}
    core.local.enabled = True
    core.local.health = MagicMock(return_value={"enabled": True, "reachable": True, "models": ["llava:13b"]})
    core.stt.input_available = True
    assert core.health["ollama"] is None

    caps = {c["id"]: c for c in core._collect_capabilities()}

    core.local.health.assert_called_once()
    assert caps["vision"]["active"] is True


# ---- 2.1/2.2 Ansagen ohne in das eigene Mikrofon zu sprechen ----
def test_announcements_wait_for_the_voice_loop_instead_of_talking_into_an_open_microphone():
    core = make_core()
    core._loop_running = True
    core.say_when_idle("Hey, ich bin Trinity.")
    assert core._has_pending_speech() is True
    core._speak_with_interrupt.assert_not_called()

    core._set_state = MagicMock()
    core._speak_pending()

    core._speak_with_interrupt.assert_called_once_with("Hey, ich bin Trinity.")
    assert core._has_pending_speech() is False
    core._set_state.assert_called_with("idle")


def test_announcements_are_spoken_in_order():
    core = make_core()
    core._loop_running = True
    core._set_state = MagicMock()
    core.say_when_idle("eins")
    core.say_when_idle("zwei")
    core._speak_pending()
    assert [c.args[0] for c in core._speak_with_interrupt.call_args_list] == ["eins", "zwei"]


def test_announcement_without_voice_loop_is_spoken_immediately():
    core = make_core()
    core._loop_running = False
    spoken = threading.Event()
    core._speak_with_interrupt = MagicMock(side_effect=lambda text: spoken.set())
    core.say_when_idle("Hallo")
    assert spoken.wait(timeout=2)
    assert core._has_pending_speech() is False


def test_recording_is_aborted_as_soon_as_an_announcement_is_pending():
    core = make_spy_core()
    core._set_state = MagicMock()
    core.stt.record_until_silence = MagicMock(return_value=np.zeros(0, dtype="float32"))
    core.stt.input_available = True

    core.run_conversation_cycle()

    kwargs = core.stt.record_until_silence.call_args.kwargs
    assert kwargs["abort_check"] == core._recording_should_abort


def test_voice_loop_speaks_a_pending_announcement_between_cycles():
    core = make_core()
    core._maybe_speak_proactive_message = MagicMock()
    core._set_state = MagicMock()
    spoken = threading.Event()
    core._speak_with_interrupt = MagicMock(side_effect=lambda text: spoken.set())
    core.run_conversation_cycle = lambda: (time.sleep(0.02), {"skipped": True, "reason": "no_speech"})[1]
    try:
        core.start_conversation_loop_thread()
        for _ in range(200):          # erst wenn der Loop wirklich läuft, sonst spräche say_when_idle direkt
            if core._loop_running:
                break
            time.sleep(0.01)
        core.say_when_idle("Willkommen")
        assert spoken.wait(timeout=3), "die Begrüßung wurde nie gesprochen"
        core._speak_with_interrupt.assert_any_call("Willkommen")
    finally:
        core._game_mode_active.set()


# ---- 2.2 Wake-Word-Hinweis nach 30s ohne Aktivierung ----
def silent_cycle(core, mic_ok=True, pending=False):
    core._set_state = MagicMock()
    core.stt.record_until_silence = MagicMock(return_value=np.zeros(0, dtype="float32"))
    core.stt.input_available = mic_ok
    if pending:
        core._pending_speech.put("noch offen")
    return core.run_conversation_cycle()


def test_wake_word_hint_appears_once_after_silence_with_a_calibrate_button():
    core = make_spy_core()
    silent_cycle(core)
    silent_cycle(core)   # zweite ruhige Runde: kein zweiter Hinweis

    hints = [m for m in sent(core) if m.get("code") == "wake_hint"]
    assert len(hints) == 1
    assert hints[0]["text"] == "Wake-Word nicht erkannt? Versuche Win+J oder erhöhe die Mikrofon-Lautstärke."
    assert hints[0]["action"] == "calibrate_mic"


def test_wake_word_hint_never_appears_once_speech_was_understood():
    core = make_spy_core()
    core._set_state = MagicMock()
    core.process_turn = MagicMock(return_value={"reply": "x", "source": "quick", "interrupted": False})
    core.run_conversation_cycle(text_source=lambda: "Hallo Trinity")
    silent_cycle(core)
    assert not [m for m in sent(core) if m.get("code") == "wake_hint"]


def test_no_wake_word_hint_when_the_recording_was_aborted_for_an_announcement():
    core = make_spy_core()
    silent_cycle(core, pending=True)
    assert not [m for m in sent(core) if m.get("code") == "wake_hint"]


def test_no_wake_word_hint_without_a_microphone_only_the_missing_mic_message():
    core = make_spy_core()
    result = silent_cycle(core, mic_ok=False)
    assert result["reason"] == "no_microphone"
    assert not [m for m in sent(core) if m.get("code") == "wake_hint"]


# ---- 2.2 Kein Mikrofon: aktiv sagen ----
def test_missing_microphone_is_announced_by_voice_once():
    core = make_spy_core()
    core._set_state = MagicMock()
    with patch("backend.main.time.sleep"):
        core._handle_no_microphone()
        core._handle_no_microphone()
    core._speak_notice.assert_called_once_with("Kein Mikrofon gefunden. Bitte prüfe deine Audio-Einstellungen.")


def test_win_j_without_microphone_also_speaks_the_message():
    core = make_spy_core()
    core._set_state = MagicMock()
    core.run_conversation_cycle = MagicMock(return_value={"skipped": True, "reason": "no_microphone"})
    core._manual_wake_cycle()
    core._speak_notice.assert_called_once_with(um.NO_MICROPHONE_SPOKEN)


def test_spoken_system_notice_uses_pyttsx3_not_the_slow_configured_engine():
    core = make_core()
    core.tts.speak = MagicMock(return_value=True)
    done = threading.Event()
    core.tts.speak.side_effect = lambda *a, **k: done.set()

    core._speak_notice("Kein Mikrofon gefunden.")

    assert done.wait(timeout=2)
    core.tts.speak.assert_called_once_with("Kein Mikrofon gefunden.", engine="pyttsx3")


def test_a_failing_system_announcement_never_crashes():
    core = make_core()
    done = threading.Event()

    def boom(*_a, **_k):
        done.set()
        raise RuntimeError("Lautsprecher weg")

    core.tts.speak = boom
    core._speak_notice("x")
    assert done.wait(timeout=2)


# ---- 2.2 Mikrofon kalibrieren ----
def test_calibrate_message_starts_the_measurement_in_the_background():
    core = make_spy_core()
    core._calibrate_microphone = MagicMock()
    started = threading.Event()
    core._calibrate_microphone.side_effect = started.set
    ws_message(core, {"type": "calibrate_mic"})
    assert started.wait(timeout=2)


def test_calibration_applies_thresholds_saves_them_and_reports_in_plain_words(monkeypatch):
    core = make_spy_core()
    saved = MagicMock(return_value=True)
    monkeypatch.setattr(main_module, "update_settings", saved)
    core.stt.calibrate = MagicMock(
        return_value={"ambient": 0.0123, "energy_threshold": 0.03690001, "interrupt_energy_threshold": 0.0645750175}
    )

    core._calibrate_microphone()

    core.stt.calibrate.assert_called_once_with(5.0)
    saved.assert_called_once_with({"stt": {"energy_threshold": 0.0369, "interrupt_energy_threshold": 0.06458}})
    messages = [m for m in sent(core) if m["type"] in ("system_notice", "system_notice_clear")]
    assert [m["code"] for m in messages] == ["calibrating", "wake_hint", "calibrated"]
    assert messages[0]["text"] == "Bitte kurz still sein — ich messe 5 Sekunden lang die Umgebungsgeräusche."
    assert "1.2 %" in messages[2]["text"]
    assert messages[2]["level"] == "ok"
    assert messages[1]["type"] == "system_notice_clear"   # der Hinweis mit dem Button ist erledigt


def test_calibration_without_microphone_says_so_and_saves_nothing(monkeypatch):
    core = make_spy_core()
    saved = MagicMock()
    monkeypatch.setattr(main_module, "update_settings", saved)
    core.stt.calibrate = MagicMock(return_value=None)

    core._calibrate_microphone()

    saved.assert_not_called()
    failed = [m for m in sent(core) if m.get("code") == "calibration_failed"]
    assert failed and "Mikrofon" in failed[0]["text"]


def test_calibration_messages_contain_no_technical_thresholds():
    """Auftrag: "Statt technischer Schwellwerte ein einfacher Button" — der
    Nutzer sieht Prozent Umgebungsgeräusch, keine RMS-Rohwerte."""
    text = um.calibrated(1.2)
    assert "0.0" not in text and "energy" not in text.lower() and "RMS" not in text


# ---- 2.3 Timeouts, TTS, Budget im Chat ----
def test_local_timeout_event_tells_the_user_what_happens_next():
    for next_step, expected in (
        ("claude", "Das lokale Modell braucht länger als erwartet — ich wechsle auf Claude."),
        ("local", "Das lokale Modell braucht länger als erwartet — ich versuche ein anderes."),
    ):
        core = make_spy_core()
        core._on_backend_event("local_timeout", model="qwen2.5:14b", next=next_step)
        assert sent(core)[0]["text"] == expected


def test_local_timeout_without_claude_does_not_promise_a_switch():
    core = make_spy_core()
    core._on_backend_event("local_timeout", model="m", next="none")
    text = sent(core)[0]["text"]
    assert "wechsle auf Claude" not in text
    assert "nicht eingerichtet" in text


def test_slow_xtts_and_budget_messages_use_the_exact_texts_and_are_rate_limited():
    core = make_spy_core()
    core._on_backend_event("tts_slow")
    core._on_backend_event("tts_slow")
    core._on_backend_event("budget_exhausted")
    core._on_backend_event("budget_exhausted")
    texts = [m["text"] for m in sent(core) if m["type"] == "system_notice"]
    assert texts == [
        "Sprachausgabe dauert länger wegen CPU-Modus — Text erscheint trotzdem sofort im Chat.",
        "Tageslimit für Claude API erreicht. Ich nutze nur noch lokale Modelle.",
    ]


def test_services_report_timeouts_and_slow_speech_to_the_core():
    core = make_core()
    assert core.router.on_event == core._on_backend_event
    assert core.tts.on_event == core._on_backend_event


def test_user_facing_requests_are_marked_interactive_for_the_router():
    core = make_spy_core()
    seen = {}

    def fake_ask(*_a, **_k):
        seen["inside"] = model_router_module._INTERACTIVE_TURN.get()
        return {"text": "ok", "source": "ollama-x"}

    core.router = MagicMock()
    core.router.ask.side_effect = fake_ask
    core.router.last_failure.return_value = {"local": [], "claude": None}
    core.memory.get_context = MagicMock(return_value={"combined": ""})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()

    with patch.object(main_module.self_optimize, "log_interaction"):
        core.handle_user_text("Hallo")

    assert seen["inside"] is True
    assert model_router_module._INTERACTIVE_TURN.get() is False   # danach wieder zurückgesetzt


def test_orchestrated_intents_are_interactive_too():
    core = make_spy_core()
    seen = {}

    def handler(_text):
        seen["inside"] = model_router_module._INTERACTIVE_TURN.get()
        return "erledigt"

    core.orchestrator.handle_windows = handler
    core._handle_orchestrated_intent("öffne notepad", "windows")
    assert seen["inside"] is True


# ---- 2.2 Kalibrierung: keine parallelen Messungen ----
def test_a_second_calibration_while_one_is_running_does_nothing(monkeypatch):
    """Hinweis-Knopf im Chat UND Knopf im HUD (oder ein Doppelklick) dürfen nie
    zwei Mikrofon-Messungen gleichzeitig starten."""
    core = make_spy_core()
    monkeypatch.setattr(main_module, "update_settings", MagicMock(return_value=True))
    started, release = threading.Event(), threading.Event()

    def slow_calibrate(_seconds):
        started.set()
        release.wait(timeout=5)
        return {"ambient": 0.01, "energy_threshold": 0.03, "interrupt_energy_threshold": 0.0525}

    core.stt.calibrate = MagicMock(side_effect=slow_calibrate)
    first = threading.Thread(target=core._calibrate_microphone)
    first.start()
    assert started.wait(timeout=2)

    core._calibrate_microphone()  # zweiter Klick währenddessen
    assert core.stt.calibrate.call_count == 1

    release.set()
    first.join(timeout=5)
    core._calibrate_microphone()  # danach geht es wieder
    assert core.stt.calibrate.call_count == 2


def test_a_crashing_measurement_is_reported_and_does_not_block_the_next_one(monkeypatch):
    core = make_spy_core()
    monkeypatch.setattr(main_module, "update_settings", MagicMock(return_value=True))
    core.stt.calibrate = MagicMock(side_effect=RuntimeError("Audiotreiber abgestürzt"))

    core._calibrate_microphone()   # darf nicht werfen (Regel 4)

    assert [m["code"] for m in sent(core) if m.get("code") == "calibration_failed"] == ["calibration_failed"]
    core.stt.calibrate = MagicMock(return_value=None)
    core._calibrate_microphone()   # Sperre wurde freigegeben
    core.stt.calibrate.assert_called_once()


def test_pending_announcement_is_spoken_even_without_a_microphone():
    """Ohne Mikrofon verließ der Loop seinen Zyklus per `continue` und die
    gesprochene Begrüßung blieb für immer in der Warteschlange."""
    core = make_core()
    core._maybe_speak_proactive_message = MagicMock()
    core._set_state = MagicMock()
    spoken = threading.Event()
    core._speak_with_interrupt = MagicMock(side_effect=lambda text: spoken.set())
    core.run_conversation_cycle = lambda: {"skipped": True, "reason": "no_microphone"}
    core._handle_no_microphone = lambda: time.sleep(0.02)
    core._pending_speech.put("Hey, ich bin Trinity.")   # so merkt say_when_idle vor, solange der Loop läuft
    try:
        core.start_conversation_loop_thread()
        assert spoken.wait(timeout=3), "die Begrüßung blieb ohne Mikrofon in der Warteschlange hängen"
        core._speak_with_interrupt.assert_any_call("Hey, ich bin Trinity.")
    finally:
        core._game_mode_active.set()


def test_system_announcements_are_logged_for_support(caplog):
    core = make_core()
    done = threading.Event()
    core.tts.speak = MagicMock(side_effect=lambda *a, **k: done.set())
    with caplog.at_level("INFO"):
        core._speak_notice("Kein Mikrofon gefunden.")
        assert done.wait(timeout=2)
    assert any("Systemansage: Kein Mikrofon gefunden." in r.getMessage() for r in caplog.records)


# ======================================================================
# Beta-Vorbereitung Block 3 — Modell-Label und Token-Zahl unter Antworten
# ======================================================================
def make_label_core(label=True, tokens=True, has_claude=False):
    core = make_spy_core(has_claude=has_claude)
    core.show_model_label, core.show_token_count = label, tokens
    core.local.last_usage = MagicMock(return_value={"input": 200, "output": 40})
    core.llm.last_usage = MagicMock(return_value={"input": 90, "output": 10})
    core.llm.model = "claude-sonnet-4-6"
    return core


def trinity_messages(core):
    return [m for m in sent(core) if m.get("type") == "message" and m.get("role") == "trinity"]


def test_answer_meta_for_a_local_model():
    core = make_label_core()
    assert core._answer_meta("ollama-qwen2.5:14b") == {
        "model_label": "qwen2.5:14b · lokal", "tokens": 40, "tokens_in": 200,
    }


def test_answer_meta_for_claude_uses_the_api_label_and_claude_usage():
    core = make_label_core()
    assert core._answer_meta("claude") == {
        "model_label": "claude-sonnet · API", "tokens": 10, "tokens_in": 90,
    }


def test_answer_meta_respects_the_two_switches_independently():
    only_label = make_label_core(tokens=False)._answer_meta("ollama-qwen2.5:14b")
    assert only_label == {"model_label": "qwen2.5:14b · lokal"}
    only_tokens = make_label_core(label=False)._answer_meta("ollama-qwen2.5:14b")
    assert only_tokens == {"tokens": 40, "tokens_in": 200}
    assert make_label_core(label=False, tokens=False)._answer_meta("ollama-qwen2.5:14b") == {}


def test_answer_meta_is_off_by_default_so_existing_instances_do_not_change():
    core = make_core()
    assert (core.show_model_label, core.show_token_count) == (False, False)
    assert core._answer_meta("ollama-qwen2.5:14b") == {}


def test_answer_meta_is_switched_on_by_the_shipped_example_settings():
    import json as _json

    example = _json.loads((Path(__file__).resolve().parents[2] / "config" / "settings.example.json").read_text(encoding="utf-8-sig"))
    core = make_core(ui=example["ui"])
    assert (core.show_model_label, core.show_token_count) == (True, True)


def test_answer_meta_is_empty_when_no_model_answered():
    core = make_label_core()
    for source in ("fallback", "orchestrator", "quick", None, ""):
        assert core._answer_meta(source) == {}, source


def test_answer_meta_without_token_numbers_still_labels_the_model():
    core = make_label_core()
    core.local.last_usage = MagicMock(return_value=None)
    assert core._answer_meta("ollama-qwen2.5:14b") == {"model_label": "qwen2.5:14b · lokal"}
    core.local.last_usage = MagicMock(return_value={"input": 500, "output": 0})
    assert "tokens" not in core._answer_meta("ollama-qwen2.5:14b")   # "~0 Tokens" wäre gelogen


def test_answer_meta_never_breaks_an_answer():
    core = make_label_core()
    core.local.last_usage = MagicMock(side_effect=RuntimeError("kaputt"))
    assert core._answer_meta("ollama-qwen2.5:14b") == {}


def test_message_carries_only_the_known_label_fields():
    core = make_spy_core()
    core._broadcast_trinity_message(
        "Hallo", meta={"model_label": "x · lokal", "tokens": 5, "tokens_out": 9, "geheim": "nie mitsenden", "text": "überschreiben"}
    )
    assert sent(core) == [{"type": "message", "role": "trinity", "text": "Hallo", "model_label": "x · lokal", "tokens": 5}]


def test_message_without_meta_is_exactly_as_before():
    core = make_spy_core()
    core._broadcast_trinity_message("Hallo")
    core._broadcast_trinity_message("Hallo", stream_id="abc", meta={})
    assert sent(core) == [
        {"type": "message", "role": "trinity", "text": "Hallo"},
        {"type": "message", "role": "trinity", "text": "Hallo", "stream_id": "abc"},
    ]


def _single_stage_core(source="ollama-qwen2.5:14b", **kwargs):
    core = make_label_core(**kwargs)
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Eine Antwort.", "source": source}
    core.router.last_failure.return_value = {"local": [], "claude": None}
    core.memory.get_context = MagicMock(return_value={"combined": ""})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    core.memory.maybe_extract_fact = MagicMock()
    core._speak_with_interrupt = MagicMock(return_value=True)
    return core


def test_single_stage_answer_is_labelled_in_the_chat(monkeypatch):
    core = _single_stage_core()
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    # Zwei-Stufen ist in make_core aus -> einstufiger Pfad
    core.process_turn("Erkläre mir ausführlich, warum der Himmel blau ist, und begründe deine Entscheidung dabei.")
    replies = trinity_messages(core)
    assert replies and replies[-1]["model_label"] == "qwen2.5:14b · lokal"
    assert replies[-1]["tokens"] == 40          # Länge der Antwort, nicht Antwort + Gedächtnis


def test_orchestrator_answers_carry_no_label(monkeypatch):
    core = _single_stage_core()
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    core.orchestrator.handle_remember = MagicMock(return_value="Gemerkt: x")
    core.process_turn("Merk dir bitte, dass ich Kaffee mag.")
    replies = trinity_messages(core)
    assert replies and "model_label" not in replies[-1] and "tokens" not in replies[-1]


def test_two_stage_labels_each_bubble_with_the_model_that_wrote_it(monkeypatch):
    """Stufe 1 (Reflex-Modell, Hauptthread) und Stufe 2 (Hauptmodell, eigener Thread) haben
    unterschiedliche Modelle und Token-Zahlen — jede Blase trägt ihre eigene, ehrliche
    Beschriftung. Die Zahlen liegen wie in den echten Diensten thread-lokal."""
    core = _single_stage_core()
    core.two_stage_enabled = True
    core.reflex_enabled = True
    core.reflex_model = "qwen2.5:0.5b"
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    tls = threading.local()

    def reflex_ask(*_a, **_k):
        tls.usage = {"input": 20, "output": 5}
        return "Klar."

    def main_ask(*_a, **_k):
        tls.usage = {"input": 300, "output": 60}
        return {"text": "Hier die ausführliche Antwort.", "source": "ollama-qwen2.5:14b"}

    core.local.ask = MagicMock(side_effect=reflex_ask)
    core.local.last_usage = lambda: getattr(tls, "usage", None)
    core.router.ask.side_effect = main_ask

    core.process_turn("Hallo, wie geht es dir heute?")

    replies = trinity_messages(core)
    assert len(replies) == 2
    assert replies[0]["text"] == "Klar."
    assert (replies[0]["model_label"], replies[0]["tokens"]) == ("qwen2.5:0.5b · lokal", 5)
    assert replies[1]["text"] == "Hier die ausführliche Antwort."
    assert (replies[1]["model_label"], replies[1]["tokens"]) == ("qwen2.5:14b · lokal", 60)


def test_two_stage_without_a_first_stage_labels_the_single_answer(monkeypatch):
    core = _single_stage_core()
    core.two_stage_enabled = True
    core.reflex_enabled = True
    core.reflex_model = "qwen2.5:0.5b"
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    core.local.ask = MagicMock(side_effect=LocalLLMError("Reflex-Modell fehlt", kind="model_missing"))
    core.process_turn("Hallo, wie geht es dir heute?")
    replies = trinity_messages(core)
    assert len(replies) == 1
    assert replies[0]["model_label"] == "qwen2.5:14b · lokal"


def test_answer_meta_of_one_thread_never_leaks_into_another():
    core = make_label_core()
    core._answer_tls.meta = {"model_label": "aus Thread A"}
    seen = {}
    thread = threading.Thread(target=lambda: seen.update(meta=core._take_answer_meta()))
    thread.start()
    thread.join()
    assert seen["meta"] == {}                                   # Thread B sieht die Beschriftung von A nicht
    assert core._take_answer_meta() == {"model_label": "aus Thread A"}
    assert core._take_answer_meta() == {}                       # einmal abgeholt, dann leer


def test_stage_meta_is_taken_so_it_cannot_label_the_next_answer(monkeypatch):
    core = _single_stage_core()
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    core.process_turn("Erkläre mir ausführlich, warum der Himmel blau ist, und begründe deine Entscheidung dabei.")
    assert core._take_answer_meta() == {}    # process_turn hat sie bereits abgeholt


# ---- 2.2 Mikrofon zurück: sofort melden, nicht erst nach einer 30s-Aufnahme ----
def test_returning_microphone_is_announced_as_soon_as_the_stream_opens():
    """Real gefunden: die Meldung kam erst NACH dem Ende der Aufnahme (bis zu 30s Stille)."""
    core = make_spy_core()
    core.notice("no_microphone", um.NO_MICROPHONE_CHAT, level="warning", sticky=True)
    core.broadcast.reset_mock()
    core.stt.input_available = True          # der Stream ließ sich öffnen

    assert core._recording_should_abort() is False   # mitten in der Aufnahme, nichts anstehend

    codes = [(m["type"], m.get("code")) for m in sent(core)]
    assert ("system_notice_clear", "no_microphone") in codes
    assert ("system_notice", "microphone_back") in codes
    assert "no_microphone" not in core._active_notices


def test_the_recovery_message_is_sent_only_once_however_often_the_recording_asks():
    core = make_spy_core()
    core.notice("no_microphone", um.NO_MICROPHONE_CHAT, level="warning", sticky=True)
    core.stt.input_available = True
    core.broadcast.reset_mock()
    for _ in range(200):                     # bei jedem 30ms-Frame wird gefragt
        core._recording_should_abort()
    assert [m.get("code") for m in sent(core) if m["type"] == "system_notice"] == ["microphone_back"]


def test_a_still_missing_microphone_stays_reported():
    core = make_spy_core()
    core.notice("no_microphone", um.NO_MICROPHONE_CHAT, level="warning", sticky=True)
    core.stt.input_available = False
    core.broadcast.reset_mock()
    core._recording_should_abort()
    assert sent(core) == [] and "no_microphone" in core._active_notices


def test_the_abort_check_costs_nothing_when_there_was_never_a_problem():
    core = make_spy_core()
    core._microphone_recovered_if_needed = MagicMock()
    for _ in range(50):
        core._recording_should_abort()
    core._microphone_recovered_if_needed.assert_not_called()   # kein Lock, kein Broadcast pro Frame


def test_the_abort_check_still_ends_the_recording_for_a_pending_announcement():
    core = make_spy_core()
    assert core._recording_should_abort() is False
    core._pending_speech.put("Hey, ich bin Trinity.")
    assert core._recording_should_abort() is True


# ---- Stufe 1 ohne Reflex-Modell: keine Entschuldigung anzeigen und sprechen ----
def test_first_stage_without_a_reflex_model_skips_the_apology_when_no_model_answered(monkeypatch):
    core = make_spy_core()
    core.reflex_enabled = False
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Entschuldige, ich habe gerade keine Verbindung zu Claude.", "source": "fallback"}
    assert core._generate_quick_reply("Hallo") == ""      # -> Stufe 1 entfällt, Stufe 2 erklärt die Ursache


def test_two_stage_turn_shows_the_real_cause_instead_of_the_apology(monkeypatch):
    core = make_spy_core()
    core.two_stage_enabled = True
    core.reflex_enabled = False
    core._speak_with_interrupt = MagicMock(return_value=True)
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Entschuldige, ich habe gerade keine Verbindung zu Claude.", "source": "fallback"}
    core.router.last_failure.return_value = {"local": ["unreachable"], "claude": "not_configured"}
    core.memory.get_context = MagicMock(return_value={"combined": ""})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    core.memory.maybe_extract_fact = MagicMock()

    core.process_turn("Hallo, wie geht es dir heute?")

    texts = [m["text"] for m in sent(core) if m.get("type") == "message" and m.get("role") == "trinity"]
    assert len(texts) == 1 and "Ollama" in texts[0]
    assert all("keine Verbindung zu Claude" not in t for t in texts)
    spoken = [c.args[0] for c in core._speak_with_interrupt.call_args_list]
    assert all("keine Verbindung zu Claude" not in t for t in spoken)


# ======================================================================
# Abschluss-Review der Beta-Vorbereitung
# ======================================================================
def test_real_answers_are_still_written_to_the_session_history(monkeypatch):
    core = make_spy_core()
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Es ist zwölf Uhr.", "source": "ollama-qwen2.5:14b"}
    core.router.last_failure.return_value = {"local": [], "claude": None}
    core.memory.get_context = MagicMock(return_value={"combined": ""})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    core.handle_user_text("Wie spät ist es?")
    assert [c.args[0] for c in core.memory.log_message.call_args_list] == ["user", "trinity"]


def test_the_interaction_log_still_records_unanswered_turns(monkeypatch):
    """CLAUDE.md Regel 3: jede Interaktion wird protokolliert — auch die ohne Modellantwort."""
    core = make_spy_core()
    core.router = MagicMock()
    core.router.ask.return_value = {"text": "Entschuldige.", "source": "fallback"}
    core.router.last_failure.return_value = {"local": ["unreachable"], "claude": "not_configured"}
    core.memory.get_context = MagicMock(return_value={"combined": ""})
    core.memory.log_message = MagicMock()
    core.memory.maybe_compress_session = MagicMock()
    logged = MagicMock()
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", logged)
    core.handle_user_text("Hallo?")
    logged.assert_called_once()


def test_win_j_single_cycle_never_shows_the_wake_word_hint():
    """Wer Win+J gerade gedrückt hat, bekommt nicht "Wake-Word nicht erkannt? Versuche Win+J"."""
    core = make_spy_core()
    core._set_state = MagicMock()
    core.stt.record_until_silence = MagicMock(return_value=np.zeros(0, dtype="float32"))
    core.stt.input_available = True
    core._manual_wake_cycle()
    assert not [m for m in sent(core) if m.get("code") == "wake_hint"]
    assert core._wake_hint_shown is False          # der Hinweis bleibt für den Dauerbetrieb aufgehoben


def test_the_continuous_loop_still_shows_the_hint_after_a_win_j_cycle():
    core = make_spy_core()
    core._set_state = MagicMock()
    core.stt.record_until_silence = MagicMock(return_value=np.zeros(0, dtype="float32"))
    core.stt.input_available = True
    core._manual_wake_cycle()
    core.run_conversation_cycle()
    assert [m.get("code") for m in sent(core) if m.get("code") == "wake_hint"] == ["wake_hint"]


def test_a_failed_first_stage_never_inherits_a_stale_label():
    core = make_label_core()
    core._answer_tls.meta = {"model_label": "aus einem früheren Aufruf", "tokens": 99}
    core.reflex_enabled = True
    core.local.ask = MagicMock(side_effect=LocalLLMError("Reflex-Modell fehlt", kind="model_missing"))
    assert core._generate_quick_reply("Hallo") == ""
    assert core._take_answer_meta() == {}


def test_calibration_waits_until_trinity_has_finished_speaking(monkeypatch):
    """Ihre eigene Stimme im Mikrofon würde die gemessene Umgebungslautstärke verfälschen."""
    core = make_spy_core()
    monkeypatch.setattr(main_module, "update_settings", MagicMock(return_value=True))
    measured = threading.Event()
    core.stt.calibrate = MagicMock(side_effect=lambda _s: (measured.set(), None)[1])
    core.state = "speaking"

    worker = threading.Thread(target=core._calibrate_microphone)
    worker.start()
    assert not measured.wait(timeout=0.6), "es wurde gemessen, während Trinity noch sprach"
    core.state = "idle"
    assert measured.wait(timeout=3)
    worker.join(timeout=5)


def test_calibration_also_waits_for_a_pending_announcement(monkeypatch):
    core = make_spy_core()
    monkeypatch.setattr(main_module, "update_settings", MagicMock(return_value=True))
    measured = threading.Event()
    core.stt.calibrate = MagicMock(side_effect=lambda _s: (measured.set(), None)[1])
    core._pending_speech.put("Hey, ich bin Trinity.")

    worker = threading.Thread(target=core._calibrate_microphone)
    worker.start()
    assert not measured.wait(timeout=0.6)
    core._pending_speech.get_nowait()
    assert measured.wait(timeout=3)
    worker.join(timeout=5)


def test_calibration_does_not_wait_forever(monkeypatch):
    core = make_spy_core()
    monkeypatch.setattr(main_module, "update_settings", MagicMock(return_value=True))
    monkeypatch.setattr(main_module, "CALIBRATION_QUIET_WAIT_SECONDS", 0.5)
    core.stt.calibrate = MagicMock(return_value=None)
    core.state = "speaking"                                   # bleibt hängen (z.B. Game Modus pausiert den Loop)
    started = time.monotonic()
    core._calibrate_microphone()
    assert 0.4 <= time.monotonic() - started < 3
    core.stt.calibrate.assert_called_once_with(5.0)


def test_calibration_starts_immediately_when_nothing_is_being_said():
    core = make_spy_core()
    core.stt.calibrate = MagicMock(return_value=None)
    started = time.monotonic()
    core._calibrate_microphone()
    assert time.monotonic() - started < 1


# ---- Beschädigte settings.json: sichtbar melden statt still mit Beispielwerten zu laufen ----
def test_a_broken_settings_file_is_reported_in_the_chat(monkeypatch):
    core = make_spy_core()
    monkeypatch.setattr(main_module, "settings_file_is_invalid", lambda: True)
    core.announce_startup_problems()
    notice = [m for m in sent(core) if m.get("code") == "settings_invalid"]
    assert len(notice) == 1 and notice[0]["level"] == "error"
    assert "kein gültiges JSON" in notice[0]["text"] and "Komma" in notice[0]["text"]


def test_the_settings_notice_is_replayed_to_a_window_that_connects_later(monkeypatch):
    core = make_spy_core()
    monkeypatch.setattr(main_module, "settings_file_is_invalid", lambda: True)
    core.announce_startup_problems()
    ws = ws_message(core, {"type": "hud_ready"})
    delivered = [json.loads(call.args[0]) for call in ws.send.call_args_list]
    assert [m["code"] for m in delivered if m["type"] == "system_notice"] == ["settings_invalid"]


def test_a_healthy_settings_file_produces_no_startup_notice(monkeypatch):
    core = make_spy_core()
    monkeypatch.setattr(main_module, "settings_file_is_invalid", lambda: False)
    core.announce_startup_problems()
    assert sent(core) == [] and core._active_notices == {}


def test_the_real_startup_path_announces_problems():
    """main_async() muss announce_startup_problems() wirklich aufrufen."""
    import inspect

    assert "core.announce_startup_problems()" in inspect.getsource(main_module.main_async)


# ---- B8 (2026-09-26): der Stream-Broadcaster leert die Blase nur, wenn schon etwas gezeigt wurde ----
def test_stream_broadcaster_resets_only_after_real_fragments():
    core = make_core()
    core.broadcast = MagicMock()
    on_chunk = core._make_stream_broadcaster("s1")
    on_chunk.reset_if_dirty()                      # noch nichts gezeigt -> nichts zu leeren
    assert core.broadcast.call_count == 0
    on_chunk("Hal")
    on_chunk.reset_if_dirty()
    on_chunk.reset_if_dirty()                      # zweimal hintereinander -> nur ein Reset
    sent = [c.args[0] for c in core.broadcast.call_args_list]
    assert sent == [{"type": "stream_chunk", "stream_id": "s1", "text": "Hal", "done": False},
                    {"type": "stream_chunk", "stream_id": "s1", "text": "", "reset": True, "done": False}]


def test_an_abandoned_stream_never_resets():
    core = make_core()
    core.broadcast = MagicMock()
    abandon = threading.Event()
    on_chunk = core._make_stream_broadcaster("s2", abandon)
    on_chunk("Teil")
    abandon.set()
    on_chunk.reset_if_dirty()
    assert [c.args[0].get("reset") for c in core.broadcast.call_args_list] == [None]


# ---- B7 (2026-09-26): Origin-Token schließt die Restlücke "lokal geöffnete HTML-Datei" ----
def test_real_websocket_server_needs_the_token_for_file_origins():
    """Echter websockets-Server mit genau der Produktions-Konfiguration inklusive Token-Prüfung."""
    import socket

    import websockets

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = "richtiger-token_123"

    async def handler(ws):
        await ws.send("hallo")

    async def probe(origin, query=""):
        headers = {"Origin": origin} if origin is not None else None
        try:
            async with websockets.connect(f"ws://localhost:{port}/{query}", additional_headers=headers, open_timeout=3) as ws:
                return await ws.recv() == "hallo"
        except Exception:  # noqa: BLE001
            return False

    async def scenario():
        async with websockets.serve(handler, "localhost", port, origins=main_module.WS_ALLOWED_ORIGINS,
                                    process_request=main_module.make_ws_token_check(token)):
            return {
                "Electron mit Token": await probe("file://", f"?token={token}"),
                "lokale HTML-Datei ohne Token": await probe("file://"),
                "falscher Token": await probe("file://", "?token=geraten"),
                "Skript ohne Origin": await probe(None),
                "Skript mit Token": await probe(None, f"?token={token}"),
                "Skript mit falschem Token": await probe(None, "?token=geraten"),
                "Webseite mit gestohlenem Token": await probe("https://evil.example", f"?token={token}"),
                "null mit gestohlenem Token": await probe("null", f"?token={token}"),
            }

    # Marketplace Schritt 3a (ADR 0006 Punkt 1): auch ohne Origin nur mit Token
    assert asyncio.run(scenario()) == {
        "Electron mit Token": True,
        "lokale HTML-Datei ohne Token": False,
        "falscher Token": False,
        "Skript ohne Origin": False,
        "Skript mit Token": True,
        "Skript mit falschem Token": False,
        "Webseite mit gestohlenem Token": False,
        "null mit gestohlenem Token": False,
    }


def test_a_rejected_connection_becomes_a_security_notice():
    """Der Log-Text ist der Schlüssel in SECURITY_LOG_EVENTS: ändert sich einer, muss der andere mit."""
    request = MagicMock()
    request.headers = {}
    request.path = "/?token=falsch"
    notices = []
    watcher = main_module.SecurityLogWatcher(lambda *args, **kwargs: notices.append(args[0])).attach()
    try:
        main_module.make_ws_token_check("richtig")(MagicMock(), request)
    finally:
        watcher.detach()
    assert notices == ["security-ws"], "abgewiesene Verbindung erzeugte keine Sicherheitsmeldung"


def test_without_a_token_the_check_lets_file_origins_through():
    """Konnte der Token nicht geschrieben werden (oder require_token=false), sperrt der
    Server die eigenen Fenster nie aus — dann gilt wieder nur die Origin-Liste."""
    request = MagicMock()
    request.headers = {"Origin": "file://"}
    request.path = "/"
    assert main_module.make_ws_token_check(None)(MagicMock(), request) is None


def test_write_ws_token_lands_next_to_settings_json_and_changes_every_start():
    first = main_module.write_ws_token()
    path = main_module.ws_token_path()
    assert path.parent == Path(main_module.config_module.SETTINGS_PATH).parent
    assert path.read_text(encoding="utf-8") == first and len(first) >= 40
    second = main_module.write_ws_token()
    assert second != first and path.read_text(encoding="utf-8") == second
    assert not path.with_name(path.name + ".tmp").exists()


def test_an_intent_added_by_self_development_reaches_its_handler_without_a_second_file():
    """C2 (2026-09-26): INTENT_KEYWORDS + handle_<intent> in orchestrator.py genügen."""
    core = make_core()
    core.orchestrator.handle_wuerfeln = MagicMock(return_value="Ich würfle: 4.")
    assert core._handle_orchestrated_intent("Wirf einen Würfel", "wuerfeln")["chat"] == "Ich würfle: 4."
    assert core._handle_orchestrated_intent("x", "gibt_es_nicht")["chat"] == "Das habe ich nicht verstanden."
    assert core._handle_orchestrated_intent("x", "../böse")["chat"] == "Das habe ich nicht verstanden."


def test_self_dev_cycle_prefers_a_new_intent_for_repeated_requests(monkeypatch):
    """C1 (2026-09-26): wiederholte Chat-Anfragen gehen einer allgemeinen Verbesserungsidee vor —
    beide laufen danach durch dieselbe Genehmigungs-Pipeline."""
    from backend.services import self_optimize

    core = make_core()
    core.self_dev = MagicMock(enabled=True)
    monkeypatch.setattr(self_optimize, "run_nightly_analysis", lambda model_router=None: None)
    generic = MagicMock(return_value={"id": "sd-allgemein"})
    monkeypatch.setattr(self_optimize, "generate_structured_suggestion", generic)
    # seit 2026-11-07 (Zieldatei 7.2 Schritt 3): als Skill-Erweiterung statt als Intent im Kern
    new_intent = MagicMock(return_value={"id": "sd-intent"})
    monkeypatch.setattr(self_optimize, "generate_new_skill_suggestion", new_intent)
    core.trigger_self_dev_cycle()
    new_intent.assert_called_once_with(core.router, decisions=core.decision_engine)
    generic.assert_not_called()
    core.self_dev.advance_to_proof.assert_called_once_with("sd-intent")

    new_intent.return_value = None
    core.trigger_self_dev_cycle()
    generic.assert_called_once()
    core.self_dev.advance_to_proof.assert_called_with("sd-allgemein")


# ---- Vorwärmen beim Start (Fähigkeiten-Test 2026-10-28: die erste Frage traf ein kaltes Modell, Jev schwieg) ----
def _warm_core(game=None, game_active=False, **settings_overrides):
    import threading

    core = make_spy_core()
    core.local = MagicMock(enabled=True)
    core.game_mode = MagicMock(enabled=True)
    core.game_mode.check.return_value = game
    if game_active:
        core._game_mode_active.set()
    for dotted, value in settings_overrides.items():
        section, key = dotted.split("__")
        core.settings.setdefault(section, {})[key] = value

    def join():
        for thread in threading.enumerate():
            if thread.name == "warmup":
                thread.join(timeout=5)
    return core, join


def test_the_primary_model_is_warmed_up_once_after_start():
    core, join = _warm_core()
    core.apply_ollama_health(up())
    core.apply_ollama_health(up())                       # nächster 60-s-Check: nicht noch einmal
    join()
    core.local.warm_up.assert_called_once_with(DEFAULT_PRIMARY_MODEL)


@pytest.mark.parametrize("kwargs", [{"game": "fortniteclient-win64-shipping.exe"}, {"game_active": True},
                                    {"local_llm__warm_up_on_start": False}])
def test_no_warm_up_while_a_game_runs_or_when_switched_off(kwargs):
    core, join = _warm_core(**kwargs)
    core.apply_ollama_health(up())
    join()
    core.local.warm_up.assert_not_called()


def test_no_warm_up_without_ollama_or_without_the_model():
    core, join = _warm_core()
    core.apply_ollama_health(down())
    core.apply_ollama_health(up(models=["llava:13b"]))
    join()
    core.local.warm_up.assert_not_called()


def test_a_switched_off_self_dev_reports_that_instead_of_staying_silent(monkeypatch):
    """Fähigkeiten-Test 2026-10-28 (echt, i03): „ich melde mich mit dem Ergebnis“ — bei self_dev.enabled=false kam nie
    etwas. Jetzt kommt die Absage per Telegram und im HUD, wie beim Trainingslager."""
    from backend.services import self_optimize

    core = make_core()
    core.self_dev = MagicMock(enabled=False)
    core._report_to_user = MagicMock()
    monkeypatch.setattr(self_optimize, "run_nightly_analysis", lambda model_router=None: None)
    core.trigger_self_dev_cycle()
    core._report_to_user.assert_called_once_with(um.SELF_DEV_DISABLED)
    core.self_dev.advance_to_proof.assert_not_called()


# ---- Schritt 21 (27.5, 27.6): Backup vor dem Update, Vorversion, Ergebnis des letzten Updates ----
UPDATE_INFO = {"type": "update_info", "available": True, "error": None,
               "latest": {"build": "2026-11-12T09:00:00Z", "version": "Neu"},
               "previous": {"build": "2026-11-10T08:00:00Z", "version": "Alt"}}


def run_update_install(monkeypatch, tmp_path, payload, info=UPDATE_INFO, backup=None, enabled=True, before=True):
    """_ws_update_install ohne Download, ohne Setup-Start, ohne echtes Backup (alles ersetzt). Marketplace 3b: wie das
    HUD mit Angebot, Nonce und Gegenzeichnung von Electron Main (Stufe B). `info` darf eine Funktion sein (check)."""
    from backend.services import confirm_gate, updater
    from backend.services.confirm_gate import ConfirmGate
    from backend.tests.test_main_panels import ask_hud, hud_ws

    core = make_spy_core()
    key = bytes(range(32))
    core.confirm_gate = ConfirmGate(key)
    core.settings = {**core.settings, "update": {"url": "https://u.example.org/latest.json", "backup_before": before}}
    setup = tmp_path / "Trinity-Setup.exe"
    setup.write_bytes(b"MZ")
    log = {"sent": [], "downloaded": [], "pending": [], "launched": []}
    monkeypatch.setattr(updater, "check", info if callable(info) else lambda settings: info)
    monkeypatch.setattr(updater, "download", lambda settings, target, progress=None: (
        log["downloaded"].append(target["build"]), setup)[1])
    monkeypatch.setattr(updater, "mark_pending", lambda target, backup="": log["pending"].append((target["build"], backup)))
    monkeypatch.setattr(updater, "launch", lambda path: log["launched"].append(path))
    core._code_send = lambda ws, message: log["sent"].append(message)
    core.backup = MagicMock(enabled=enabled)
    core.backup.create.return_value = backup or {"ok": True, "name": "trinity-backup-20261119-100000-vor-update"}
    ws = hud_ws()
    replies = ask_hud(core, {"type": "update_install", **payload}, ws)
    if replies and replies[-1]["type"] == "confirm_offer":
        offer = replies[-1]
        replies = ask_hud(core, {**offer["request"], "nonce": offer["nonce"],
                                 "sig": confirm_gate.mac(key, "ok", offer["nonce"])}, ws)
    for thread in threading.enumerate():
        if thread.name == "update":
            thread.join(5)
    log["sent"].extend(replies)
    return core, log, setup


def test_an_update_whose_build_changed_after_the_confirmation_is_not_installed(monkeypatch, tmp_path):
    """Marketplace 3b: bestätigt wird ein Build — liegt nach der Zusage ein anderer an der Adresse, passiert nichts."""
    answers = iter([UPDATE_INFO, {**UPDATE_INFO, "latest": {"build": "2026-11-13T09:00:00Z", "version": "Anders"}}])
    _core, log, _setup = run_update_install(monkeypatch, tmp_path, {}, info=lambda settings: next(answers))
    assert log["downloaded"] == [] and log["launched"] == [] and log["pending"] == []
    assert log["sent"][-1]["ok"] is False and "seit der Bestätigung geändert" in log["sent"][-1]["message"]


def test_an_update_never_starts_without_the_countersignature(monkeypatch, tmp_path):
    from backend.services import updater
    from backend.tests.test_main_panels import ask_hud, hud_ws

    core = make_spy_core()                      # Stufe B ohne Schlüssel (config/confirm_key fehlt): gesperrt
    monkeypatch.setattr(updater, "check", lambda settings: UPDATE_INFO)
    monkeypatch.setattr(updater, "download", MagicMock())
    [refused] = ask_hud(core, {"type": "update_install", "confirm": True}, hud_ws())
    assert refused["ok"] is False and "Gegenzeichnung fehlt" in refused["message"]
    updater.download.assert_not_called()


def test_an_update_makes_a_checked_backup_and_marks_itself_before_the_setup_starts(monkeypatch, tmp_path):
    core, log, setup = run_update_install(monkeypatch, tmp_path, {})
    core.backup.create.assert_called_once_with(label="vor-update")
    assert log["downloaded"] == ["2026-11-12T09:00:00Z"] and log["launched"] == [setup]
    assert log["pending"] == [("2026-11-12T09:00:00Z", "trinity-backup-20261119-100000-vor-update")]
    assert any(m.get("text") == "Lege ein Backup an …" for m in log["sent"])
    assert log["sent"][-1]["ok"] is True and "trinity-backup-20261119-100000-vor-update" in log["sent"][-1]["message"]


@pytest.mark.parametrize("enabled", [True, False])
def test_without_a_working_backup_nothing_is_installed(monkeypatch, tmp_path, enabled):
    core, log, setup = run_update_install(monkeypatch, tmp_path, {}, enabled=enabled,
                                          backup={"ok": False, "error": "Kein Platz."})
    assert log["launched"] == [] and log["pending"] == [] and not setup.exists()
    assert log["sent"][-1]["ok"] is False and "Backup vor dem Update fehlgeschlagen" in log["sent"][-1]["message"]
    assert core.backup.create.called is enabled


def test_the_backup_before_an_update_can_be_switched_off(monkeypatch, tmp_path):
    core, log, setup = run_update_install(monkeypatch, tmp_path, {}, before=False)
    core.backup.create.assert_not_called()
    assert log["pending"] == [("2026-11-12T09:00:00Z", "")] and log["launched"] == [setup]


def test_going_back_installs_the_previous_signed_build_and_only_when_one_exists(monkeypatch, tmp_path):
    _core, log, _setup = run_update_install(monkeypatch, tmp_path, {"target": "previous"})
    assert log["downloaded"] == ["2026-11-10T08:00:00Z"] and log["pending"][0][0] == "2026-11-10T08:00:00Z"
    _core, log, _setup = run_update_install(monkeypatch, tmp_path, {"target": "previous"},
                                            info={**UPDATE_INFO, "previous": None})
    assert log["downloaded"] == [] and log["launched"] == []
    assert log["sent"][-1]["ok"] is False and "keine ältere Version" in log["sent"][-1]["message"]


def test_a_failed_update_is_reported_at_startup_and_then_shown_in_the_panel(monkeypatch):
    from backend.services import updater

    core = make_spy_core()
    monkeypatch.setattr(main_module, "settings_file_is_invalid", lambda: False)
    monkeypatch.setattr(updater, "settle_pending", lambda: {"ok": False, "message": "Das letzte Update wurde nicht abgeschlossen.",
                                                          "backup": "", "build": "b", "version": "v"})
    core.announce_startup_problems()
    [notice] = [m for m in sent(core) if m.get("code") == "update_failed"]
    assert notice["level"] == "warning" and notice["error_code"] == "T-601" and "update_failed" in core._active_notices
    monkeypatch.setattr(updater, "check", lambda settings: {"type": "update_info", "available": False})
    ws = ws_message(core, {"type": "update_check"})
    [info] = [m for m in sent_json(ws) if m.get("type") == "update_info"]
    assert info["last_update"] == {"ok": False, "message": "Das letzte Update wurde nicht abgeschlossen."}
    assert "update_failed" not in core._active_notices


# Schritt 22 (27.6, Nutzer-Freigabe 2026-11-21): täglich prüfen, nur melden
NEW_BUILD = {"type": "update_info", "available": True, "error": None,
             "latest": {"build": "2026-11-22T09:00:00Z", "version": "Beta 22.11.2026 (eee)"}}


def test_the_daily_check_reports_a_new_version_once_per_build_and_never_installs(monkeypatch):
    from backend.services import updater

    core = make_spy_core()
    info = dict(NEW_BUILD)
    monkeypatch.setattr(updater, "check", lambda settings: info)
    monkeypatch.setattr(updater, "download", lambda *a, **kw: pytest.fail("nie selbst laden"))
    monkeypatch.setattr(updater, "launch", lambda *a, **kw: pytest.fail("nie selbst installieren"))
    assert core.auto_update_check() is True
    [notice] = [m for m in sent(core) if m.get("code") == "update_available"]
    assert "Beta 22.11.2026 (eee)" in notice["text"] and "nach deiner Bestätigung" in notice["text"]
    assert "update_available" in core._active_notices
    assert core.auto_update_check() is False                                     # derselbe Build: einmal reicht
    info["latest"] = {"build": "2026-11-23T09:00:00Z", "version": "Beta 23.11.2026 (fff)"}
    assert core.auto_update_check() is True


@pytest.mark.parametrize("case", ["aus", "nichts-neu", "fehler"])
def test_the_daily_check_stays_quiet_when_off_current_or_failing(monkeypatch, case):
    from backend.services import updater

    core = make_spy_core()
    if case == "aus":
        core.settings = {**core.settings, "update": {"auto_check": False}}
        monkeypatch.setattr(updater, "check", lambda settings: pytest.fail("aus heißt: nicht prüfen"))
    elif case == "nichts-neu":
        monkeypatch.setattr(updater, "check", lambda settings: {**NEW_BUILD, "available": False})
    else:
        def broken(settings):
            raise RuntimeError("kaputt")
        monkeypatch.setattr(updater, "check", broken)
    assert core.auto_update_check() is False
    assert not [m for m in sent(core) if m.get("code") == "update_available"]


def test_the_update_panel_names_agents_the_new_version_no_longer_knows_and_clears_the_notice(monkeypatch):
    from backend.services import extensions, updater

    core = make_spy_core()
    core.settings = {**core.settings, "agents": {"custom": [
        {"id": "r", "name": "Rechercheur", "tools": ["web_search", "telegram_send"], "levels": ["read"]}]}}
    monkeypatch.setattr(extensions.ExtensionManager, "scan", lambda self: [])   # nie der echte Erweiterungs-Ordner
    compat = {"agent_tools": ["web_search"], "agent_levels": ["read"]}
    monkeypatch.setattr(updater, "check", lambda settings: {**NEW_BUILD, "compat": compat, "previous": {"build": "b0"},
                                                           "previous_compat": None})
    core.notice("update_available", "Trinity … ist verfügbar.", sticky=True, min_interval=0)
    ws = ws_message(core, {"type": "update_check"})
    [info] = [m for m in sent_json(ws) if m.get("type") == "update_info"]
    assert info["incompatible"] == ["Agent „Rechercheur“ (telegram_send)"] and info["previous_incompatible"] == []
    assert "update_available" not in core._active_notices


def test_the_update_check_runs_two_minutes_after_the_start_and_then_daily():
    import asyncio
    from datetime import datetime, timedelta
    from types import SimpleNamespace

    async def run():
        core = SimpleNamespace(auto_update_check=lambda: pytest.fail("nicht im Test"))
        scheduler = main_module._start_update_check_scheduler(core)
        try:
            job = scheduler.get_job("update_check")
            return job.trigger.interval, job.next_run_time
        finally:
            scheduler.shutdown(wait=False)

    interval, first = asyncio.run(run())
    assert interval == timedelta(hours=24)
    assert timedelta(minutes=1) < first.replace(tzinfo=None) - datetime.now() <= timedelta(minutes=2)
