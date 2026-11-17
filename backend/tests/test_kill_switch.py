"""Zieldatei 30.6 — globaler Kill Switch (PROTOTYP 2026-11-17): „Stopp alles“ per Sprache, Chat oder HUD-Knopf bricht
laufende Aufgaben ab und sperrt neue Arbeit im Hintergrund, bis „weiter“ kommt. Gespräch und direkte Befehle bleiben."""
from __future__ import annotations

import asyncio
import json
import threading
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services import workflows
from backend.services.presence_service import halt_command
from backend.services.task_manager import CANCELLED, COMPLETED, TaskManager
from backend.tests.test_main import make_core


def worker(tasks, gate):
    def work(tid):
        while not gate.wait(0.02):
            tasks.checkpoint(tid)
        return {"chat": "fertig"}
    return work


@pytest.fixture
def gate():
    event = threading.Event()
    yield event
    event.set()


def ask(core, payload):
    ws = MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


# ── TaskManager ──────────────────────────────────────────────────────────────

def test_halt_cancels_what_it_can_and_reports_the_rest(gate):
    tasks = TaskManager(log_fn=lambda *a, **k: None)
    stoppable = tasks.start_thread_task("learn", worker(tasks, gate), "Lernen", announce=False)
    fixed = tasks.start_thread_task("challenge", worker(tasks, gate), "Trainingslager", announce=False,
                                    cancellable=False)
    result = tasks.halt()
    assert tasks.halted is True
    assert result == {"cancelled": [stoppable], "still_running": [fixed]}
    assert tasks.wait(stoppable, 5).status == CANCELLED
    gate.set()
    assert tasks.wait(fixed, 5).status == COMPLETED          # nicht abbrechbar: läuft zu Ende
    assert tasks.release() is True and tasks.halted is False
    assert tasks.release() is False                         # zweimal „weiter“ ist harmlos


# ── Erkennung ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["Stopp alles", "stop everything", "Brich alles ab!", "Not-Aus", "Alles stoppen",
                                  "Trinity, hör mit allem auf", "emergency stop", "Kill Switch"])
def test_stop_all_phrases(text):
    assert halt_command(text, False) == "stop"
    assert halt_command(text, True) == "stop"


@pytest.mark.parametrize("text", ["Stopp", "Beende Spotify", "Stopp alles was du über mich weißt und erzähl es mir "
                                  "noch einmal ganz genau", "Alles klar", "Was ist ein Not-Aus-Schalter?"])
def test_other_sentences_are_no_kill_switch(text):
    assert halt_command(text, False) is None
    assert halt_command(text, True) is None


def test_resume_only_while_halted():
    assert halt_command("weiter", False) is None             # ohne Haltezustand bleibt „weiter“ ein Aufgaben-Befehl
    assert halt_command("Weiter", True) == "resume"
    assert halt_command("mach weiter", True) == "resume"
    assert halt_command("resume", True) == "resume"


# ── Workflows ────────────────────────────────────────────────────────────────

def test_no_new_research_workflow_while_halted(tmp_path):
    (tmp_path / "vault").mkdir()
    tasks = TaskManager(log_fn=lambda *a, **k: None)
    service = workflows.WorkflowService({"memory": {"vault_path": str(tmp_path / "vault")}}, tasks,
                                        research_fn=lambda topic, progress: {"summary": "x", "sources": []},
                                        on_change=lambda: None, log_fn=lambda *a, **k: None,
                                        research_enabled=lambda: True)
    tasks.halt()
    with pytest.raises(ValueError, match="angehalten"):
        service.start_research("Wärmepumpen", "personal")
    tasks.release()
    assert service.start_research("Wärmepumpen", "personal")["id"]


# ── TrinityCore ──────────────────────────────────────────────────────────────

def test_spoken_stop_all_then_blocked_work_then_resume(gate):
    core = make_core()
    core.broadcast = MagicMock()
    core.web_research_agent.enabled = True
    core.orchestrator.handle_research = MagicMock(return_value={"chat": "Recherche fertig."})
    task_id = core.task_manager.start_thread_task("learn", worker(core.task_manager, gate), "Lernen: Python",
                                                  announce=False)

    result = core.process_turn("Stopp alles")
    assert result["reply"].startswith("Okay, alles gestoppt.") and result["source"] == "presence"
    assert core.task_manager.halted is True
    assert core.task_manager.wait(task_id, 5).status == CANCELLED
    sent = [c.args[0] for c in core.broadcast.call_args_list]
    assert {"type": "halt_state", "halted": True} in sent
    assert core.is_idle() is False                          # keine Leerlauf-Arbeit (Ziele, Fugu, Schlaf)

    blocked = core.process_turn("Recherchiere im Web, wann der Eiffelturm eröffnet wurde.")
    assert blocked["reply"] == "Ich bin gerade angehalten. Sag „weiter“, dann mache ich das."
    core.orchestrator.handle_research.assert_not_called()

    core.router.ask = MagicMock(return_value={"text": "Mir geht's gut.", "source": "ollama-qwen2.5:7b"})
    assert core.process_turn("Wie geht es dir heute?")["reply"] == "Mir geht's gut."   # Gespräch bleibt

    assert core.process_turn("Weiter")["reply"] == "Okay, ich mache weiter. Neue Aufträge nehme ich wieder an."
    assert core.task_manager.halted is False
    assert {"type": "halt_state", "halted": False} in [c.args[0] for c in core.broadcast.call_args_list]


def test_halt_allows_only_direct_intents():
    core = make_core()
    assert core._halt_blocks("research") is False           # nicht angehalten: nichts gesperrt
    core.task_manager.halt()
    assert all(not core._halt_blocks(i) for i in ("chat", "remember", "weather", "windows", "stage", "builder"))
    assert all(core._halt_blocks(i) for i in ("research", "self_dev", "learn", "code", "wallet", "neu_aus_erweiterung"))


def test_hud_button_stops_and_resumes_and_blocks_panel_starts():
    core = make_core()
    core.broadcast = MagicMock()
    core.learn_agent.start_learning_session = AsyncMock()

    replies = ask(core, {"type": "stop_all"})
    assert replies[-1]["type"] == "message" and replies[-1]["text"].startswith("Okay, alles gestoppt.")
    assert core.task_manager.halted is True

    started = ask(core, {"type": "learn_start", "topic": "Rust"})
    assert started == [{"type": "learn_started", "ok": False,
                        "message": "Ich bin gerade angehalten. Sag „weiter“, dann mache ich das."}]
    core.learn_agent.start_learning_session.assert_not_called()
    code = ask(core, {"type": "code_start", "session": "s1", "task": "Baue ein Skript"})
    assert code[-1]["type"] == "code_done" and code[-1]["ok"] is False and "angehalten" in code[-1]["error"]

    ask(core, {"type": "resume_all"})
    assert core.task_manager.halted is False


def test_self_dev_and_challenge_cycles_skip_while_halted():
    core = make_core(self_dev={"enabled": True})
    core.self_dev = MagicMock()
    core.challenge = MagicMock(enabled=True)
    core.task_manager.halt()
    core.trigger_self_dev_cycle()
    core.trigger_challenge_cycle()
    assert core.self_dev.method_calls == [] and core.challenge.run.call_count == 0
