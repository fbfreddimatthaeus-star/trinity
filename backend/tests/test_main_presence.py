"""Presence Layer + Worker Layer in TrinityCore (2026-10-31, Nutzer-Auftrag): Aufträge laufen als Aufgabe im
TaskManager, Trinity bleibt währenddessen ansprechbar — samt dem Ende-zu-Ende-Test aus dem Auftrag (Lern-Aufgabe
10 s, drei Fragen über einen echten WebSocket, alle drei Antworten kommen, während die Aufgabe läuft)."""
from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from unittest.mock import AsyncMock, MagicMock

import pytest

import backend.main as main_module
from backend.agents import learn_agent as la
from backend.services import self_optimize
from backend.services.task_manager import CANCELLED, COMPLETED, PAUSED, RUNNING, TaskManager
from backend.tests.test_main import make_core


def ask(core, payload, ws=None):
    ws = ws or MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


def wait_for(predicate, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def research_core(**overrides):
    core = make_core(**overrides)
    core.web_research_agent.enabled = True
    core.broadcast = MagicMock()
    core.presence.speak_fn = MagicMock()
    return core


def background_task(core, task_type="learn", description="Lernen: Quantencomputing", subject="Quantencomputing"):
    gate = threading.Event()

    def work(tid):
        while not gate.wait(0.02):
            core.task_manager.checkpoint(tid)
        return {"chat": "fertig"}

    task_id = core.task_manager.start_thread_task(task_type, work, description, announce=False,
                                                  meta={"subject": subject})
    return task_id, gate


@pytest.fixture
def gates():
    opened = []
    yield opened
    for gate in opened:
        gate.set()


def test_core_wires_the_presence_layer():
    core = make_core()
    assert isinstance(core.task_manager, TaskManager)
    assert core.presence.tasks is core.task_manager and core.presence.enabled
    assert core.learn_agent.task_manager is core.task_manager
    assert core.fugu.task_manager is core.task_manager
    assert core.self_dev.stage_fn == core._self_dev_stage
    assert core.presence.background_intents == {"research", "code", "image_gen", "vision", "project"}


def test_a_fast_result_stays_one_answer_without_an_interim_sentence():
    core = research_core()
    core.orchestrator.handle_research = MagicMock(return_value={"chat": "Recherche zu „Eiffelturm“: 1889.",
                                                                "speech": "Ich hab dazu recherchiert."})
    result = core.process_turn("Recherchiere im Web, wann der Eiffelturm eröffnet wurde.")
    assert result["reply"] == "Recherche zu „Eiffelturm“: 1889." and "task_id" not in result
    assert core.orchestrator.handle_research.call_args.kwargs["progress"] is not None
    sent = [c.args[0] for c in core.broadcast.call_args_list if c.args[0].get("type") == "message"]
    assert sent[-1] == {"type": "message", "role": "trinity", "text": "Recherche zu „Eiffelturm“: 1889."}
    core.presence.speak_fn.assert_not_called()
    task = core.task_manager.recently_finished()[0]
    assert task.task_type == "research" and task.status == COMPLETED and task.announce is False


def test_a_slow_result_is_handed_over_and_delivered_later(monkeypatch):
    core = research_core(presence={"inline_wait_seconds": 0.1})
    gate = threading.Event()

    def slow_research(text, progress=None):
        progress("Suche Quellen", 0.2)
        gate.wait(5)
        return {"chat": "Recherche zu „Eiffelturm“: eröffnet 1889.", "speech": "Er wurde 1889 eröffnet."}

    core.orchestrator.handle_research = slow_research
    core.memory.log_message = MagicMock()
    started = time.monotonic()
    result = core.process_turn("Recherchiere im Web, wann der Eiffelturm eröffnet wurde.")
    assert time.monotonic() - started < 2.0                         # der Zug wartet nicht auf die Recherche
    assert result["reply"].startswith("Ich recherchiere „wann der Eiffelturm eröffnet wurde“ — dauert einen Moment")
    task_id = result["task_id"]
    assert result["task_type"] == "research"
    ack = [c.args[0] for c in core.broadcast.call_args_list if c.args[0].get("type") == "message"][-1]
    assert ack["task_id"] == task_id and "task_final" not in ack
    status = core.task_manager.get_status(task_id)
    assert status.status == RUNNING and status.current_step == "Suche Quellen" and status.announce is True

    core.process_turn("Wie weit bist du?")                           # während der Arbeit: Status aus dem TaskManager
    gate.set()
    assert wait_for(lambda: core.presence.speak_fn.called)
    final = [c.args[0] for c in core.broadcast.call_args_list
             if c.args[0].get("type") == "message" and c.args[0].get("task_final")]
    assert final == [{"type": "message", "role": "trinity", "text": "Recherche zu „Eiffelturm“: eröffnet 1889.",
                      "task_id": task_id, "task_type": "research", "task_final": True}]
    # dazwischen kam eine andere Frage -> Trinity sagt, worum es ging
    core.presence.speak_fn.assert_called_once_with(
        "Übrigens, Recherche (wann der Eiffelturm eröffnet wurde) ist fertig: Er wurde 1889 eröffnet.")
    core.memory.log_message.assert_any_call("trinity", "Recherche zu „Eiffelturm“: eröffnet 1889.")
    logged = [e for e in self_optimize._read_interactions()
              if e.get("type") == "interaction" and (e.get("meta") or {}).get("task_id") == task_id]
    assert [e["trinity_text"][:20] for e in logged] == ["Ich recherchiere „wa", "Recherche zu „Eiffel"]
    assert all(e["intent"] == "research" for e in logged)


def test_dashboard_and_connect_wait_for_the_result():
    core = research_core(presence={"inline_wait_seconds": 0.05})
    core.orchestrator.handle_research = lambda text, progress=None: (time.sleep(0.3), {"chat": "1889", "speech": "1889"})[1]
    result = core.process_turn("Recherchiere im Web den Eiffelturm", speak=False)
    assert result["reply"] == "1889" and "task_id" not in result


def test_without_the_presence_layer_everything_runs_in_the_turn():
    core = research_core(presence={"enabled": False})
    core.orchestrator.handle_research = MagicMock(return_value={"chat": "1889", "speech": "1889"})
    assert core.process_turn("Recherchiere im Web den Eiffelturm")["reply"] == "1889"
    assert core.orchestrator.handle_research.call_args.kwargs == {}
    assert core.task_manager.recently_finished() == []
    assert core.learn_agent.task_manager is None


def test_status_question_and_stop_while_a_task_runs(gates):
    core = make_core()
    task_id, gate = background_task(core)
    gates.append(gate)
    core.task_manager.set_progress(task_id, 0.5, "Unterthema 3 von 6")
    result = core.process_turn("Wie weit bist du?")
    assert result == {"reply": "Ich lerne gerade Quantencomputing — Unterthema 3 von 6.", "source": "presence",
                      "interrupted": False}
    entry = [e for e in self_optimize._read_interactions() if e.get("type") == "interaction"][-1]
    assert entry["intent"] == "task_control" and entry["meta"]["action"] == "status"
    assert core.process_turn("Pause")["reply"].startswith("Lernen ist pausiert")
    assert core.task_manager.get_status(task_id).status == PAUSED
    assert core.process_turn("Weiter")["reply"] == "Okay, Lernen läuft weiter."
    assert core.process_turn("Stopp")["reply"] == "Okay, Lernen habe ich abgebrochen."
    assert core.task_manager.wait(task_id, 5).status == CANCELLED


def test_without_tasks_control_words_take_the_old_way():
    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Ich bin da.", "source": "ollama-qwen2.5:7b"})
    assert core.process_turn("Was machst du gerade?")["source"] != "presence"


def test_stop_right_after_an_interruption_only_silences(gates):
    core = make_core()
    task_id, gate = background_task(core)
    gates.append(gate)
    core._last_interrupted_at = time.monotonic()
    result = core.process_turn("Stopp")
    assert result["reply"] == "Okay." and core.task_manager.get_status(task_id).active
    core._speak_with_interrupt.assert_not_called()


def test_chat_while_working_goes_to_groq_with_the_status_first(gates):
    core = make_core()
    _task_id, gate = background_task(core)
    gates.append(gate)
    core.presence.quick_answer = MagicMock(return_value={"text": "Paris.", "source": "cloud-groq", "fast": True,
                                                         "presence": True})
    result = core.handle_user_text("Was ist die Hauptstadt von Frankreich?", task_type="complex")
    assert result["text"] == "Paris." and result["source"] == "cloud-groq"
    core.presence.quick_answer.assert_called_once_with("Was ist die Hauptstadt von Frankreich?", "complex")


def test_local_answers_know_what_runs_in_the_background(gates):
    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Klar.", "source": "ollama-qwen2.5:7b"})
    core.handle_user_text("Was esse ich gern?")
    assert "[HINTERGRUND]" not in core.router.ask.call_args.args[0]
    _task_id, gate = background_task(core)
    gates.append(gate)
    core.handle_user_text("Was esse ich gern?")
    assert "[HINTERGRUND] Du arbeitest gerade parallel im Hintergrund an: Ich lerne gerade Quantencomputing" in \
        core.router.ask.call_args.args[0]


def test_trinity_is_not_idle_while_tasks_run(gates):
    core = make_core()
    assert core.is_idle() is True
    _task_id, gate = background_task(core)
    gates.append(gate)
    assert core.is_idle() is False


def test_ws_task_controls_and_snapshot(gates):
    core = make_core()
    core.broadcast = MagicMock()
    task_id, gate = background_task(core)
    gates.append(gate)
    replies = ask(core, {"type": "tasks_get"})
    assert replies[0]["type"] == "task_update" and replies[0]["tasks"][0]["task_id"] == task_id
    assert ask(core, {"type": "task_pause", "task_id": task_id}) == [
        {"type": "task_control_result", "action": "task_pause", "task_id": task_id, "ok": True}]
    assert core.task_manager.get_status(task_id).status == PAUSED
    assert ask(core, {"type": "task_resume", "task_id": task_id})[0]["ok"] is True
    assert ask(core, {"type": "task_cancel", "task_id": "gibt-es-nicht"})[0]["ok"] is False
    assert ask(core, {"type": "task_cancel", "task_id": task_id})[0]["ok"] is True
    assert core.task_manager.wait(task_id, 5).status == CANCELLED
    hud = ask(core, {"type": "hud_ready"})
    assert any(r["type"] == "task_update" for r in hud)                 # die gerade beendete Aufgabe blendet aus


def test_task_events_reach_the_hud_immediately():
    core = make_core()
    core.broadcast = MagicMock()
    task_id = core.task_manager.start_thread_task("vision", lambda _tid: "ok", "Bildschirm")
    core.task_manager.wait(task_id, 5)
    updates = [c.args[0] for c in core.broadcast.call_args_list if c.args[0].get("type") == "task_update"]
    assert len(updates) >= 2 and updates[-1]["tasks"][0]["status"] == COMPLETED


def test_self_development_runs_as_a_task():
    core = make_core()
    core.trigger_self_dev_cycle = MagicMock()
    core.process_turn("Starte die Selbstentwicklung")
    assert wait_for(lambda: core.trigger_self_dev_cycle.called)
    core.trigger_self_dev_cycle.assert_called_once_with(wait=True, wish=None)
    core.trigger_self_dev_cycle.reset_mock()                 # 2026-11-12: ein Erweiterungswunsch geht als Wunsch mit
    core.self_dev.enabled = True
    core.process_turn("Bau dir eine Erweiterung, die mir bei Kaffeepause einen Witz erzählt")
    assert wait_for(lambda: core.trigger_self_dev_cycle.called)
    core.trigger_self_dev_cycle.assert_called_once_with(wait=True, wish="die mir bei Kaffeepause einen Witz erzählt")
    core.trigger_self_dev_cycle.reset_mock()
    assert "was die Erweiterung tun soll" in core.process_turn("Bau dir eine Erweiterung")["reply"]
    assert not core.trigger_self_dev_cycle.called
    assert wait_for(lambda: core.task_manager.recently_finished())
    assert core.task_manager.recently_finished()[0].task_type == "self_develop"


def test_self_dev_stages_report_progress_and_can_be_cancelled():
    core = make_core()
    seen = []

    def pipeline(task_id):
        core._self_dev_stage("Tests laufen", 0.6)
        seen.append(core.task_manager.get_status(task_id).current_step)
        core.task_manager.cancel_task(task_id)
        core._self_dev_stage("Frage nach der Freigabe", 0.95)
        seen.append("nie")

    task_id = core.task_manager.start_thread_task("self_develop", pipeline, "Selbstentwicklung")
    assert core.task_manager.wait(task_id, 5).status == CANCELLED and seen == ["Tests laufen"]
    core._self_dev_stage("ohne Aufgabe", 0.1)                          # außerhalb einer Aufgabe: nichts


def test_challenge_runs_as_a_task_that_cannot_be_stopped():
    core = make_core()
    gate = threading.Event()
    core.trigger_challenge_cycle = MagicMock(side_effect=lambda: gate.wait(5))
    core._start_challenge_task()
    running = core.task_manager.get_all_running()
    assert running[0].task_type == "challenge" and running[0].cancellable is False
    gate.set()


def test_file_analysis_is_tracked_in_the_task_bar():
    core = make_core()
    core._read_and_answer_files = MagicMock(return_value={"reply": "ok", "source": "x", "interrupted": False})
    core.process_turn("Was steht drin?", attachments=[{"name": "liste.txt", "size": 4, "data": "dGVzdA=="}])
    task = core.task_manager.recently_finished()[0]
    assert task.task_type == "file_analysis" and task.description == "Datei-Analyse: liste.txt"


# ----------------------------------------------------------------------
# Lernmodus mit TaskManager
# ----------------------------------------------------------------------
@pytest.fixture
def fast_learning(monkeypatch):
    monkeypatch.setattr(la, "MIN_MINUTES", 0.001)
    monkeypatch.setattr(la, "MIN_SECONDS_PER_SUBTOPIC", 0.3)
    monkeypatch.setattr(la, "PLAN_MIN_SECONDS", 0.2)
    monkeypatch.setattr(la, "SAVE_MARGIN_SECONDS", 0.15)
    monkeypatch.setattr(la, "MIN_SUBTOPIC_SECONDS", 0.05)
    monkeypatch.setattr(la, "MIN_LLM_SECONDS", 0.01)
    monkeypatch.setattr(la, "MIN_SYNTHESIS_SECONDS", 0.05)
    monkeypatch.setattr(la, "FULL_SYNTHESIS_SECONDS", 0.1)


def learn_agent_with_tasks(tmp_path, delay=0.0):
    from backend.tests.test_learn_agent import FakeRouter, make_agent

    agent, vault, telegram, speak, broadcast = make_agent(tmp_path, router=FakeRouter(extract_delay=delay))
    agent.task_manager = TaskManager()
    return agent, speak


def test_learn_session_is_a_task_with_a_milestone_per_subtopic(tmp_path, fast_learning):
    agent, _speak = learn_agent_with_tasks(tmp_path)

    async def main():
        result = await agent.start_learning_session("Python asyncio", 0.1)
        assert agent.session.task is agent.task_manager.asyncio_task(agent.session.task_id)
        await agent.session.task
        return result

    assert asyncio.run(main())["ok"] is True
    status = agent.task_manager.get_status(agent.session.task_id)
    assert status.task_type == "learn" and status.description == "Lernen: Python asyncio"
    assert status.status == COMPLETED and status.announce is False         # der Lernmodus meldet sich selbst
    milestones = [u.message for u in status.updates if u.milestone]
    assert milestones and milestones[0].startswith("Unterthema 1 von ")
    assert len(milestones) == len(agent.session.subtopics)


def test_cancel_through_the_task_manager_ends_the_session_like_a_spoken_cancel(tmp_path, fast_learning):
    agent, speak = learn_agent_with_tasks(tmp_path, delay=0.3)

    async def main():
        await agent.start_learning_session("Python asyncio", 1)
        await asyncio.sleep(0.4)
        assert agent.task_manager.cancel_task(agent.session.task_id) is True
        await agent.session.task

    asyncio.run(main())
    assert agent.session.status == "cancelled"
    assert agent.task_manager.get_status(agent.session.task_id).status == CANCELLED
    assert speak.call_args.args[0].startswith("Lernen von Python asyncio abgebrochen")


def test_pause_moves_the_deadline(tmp_path, fast_learning):
    agent, _speak = learn_agent_with_tasks(tmp_path, delay=0.2)

    async def main():
        await agent.start_learning_session("Python asyncio", 0.1)
        await asyncio.sleep(0.25)
        agent.task_manager.pause_task(agent.session.task_id)
        await asyncio.sleep(0.6)
        assert agent.task_manager.get_status(agent.session.task_id).status == PAUSED
        agent.task_manager.resume_task(agent.session.task_id)
        await agent.session.task

    asyncio.run(main())
    assert agent.session.paused_seconds >= 0.3


def test_a_second_topic_waits_instead_of_being_refused(tmp_path, fast_learning):
    agent, speak = learn_agent_with_tasks(tmp_path, delay=0.1)

    async def main():
        first = await agent.start_learning_session("Python asyncio", 0.05)
        second = await agent.start_learning_session("Rust", 0.05)
        first_task = agent.session.task
        await first_task
        for _ in range(100):                          # die vorgemerkte Session startet direkt danach
            await asyncio.sleep(0.05)
            if agent.session.topic == "Rust" and agent.session.task is not None:
                break
        await agent.session.task
        return first, second

    first, second = asyncio.run(main())
    assert second["ok"] is True and second.get("queued") is True
    assert "„Rust“ habe ich mir vorgemerkt" in second["message"]
    assert agent.session.topic == "Rust"
    assert any(str(call.args[0]).startswith("Ich starte jetzt mit dem Lernen von Rust") for call in speak.call_args_list)


# ----------------------------------------------------------------------
# Auftrag „ABSCHLUSS“: Lern-Aufgabe (Mock, 10 s) + drei Fragen über einen echten WebSocket
# ----------------------------------------------------------------------
def test_three_questions_are_answered_while_a_ten_second_learn_task_runs():
    import websockets

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    core = make_core(presence={"milestone_check_seconds": 1})
    core.router.ask = MagicMock(side_effect=lambda system, messages, **kw: {
        "text": f"Antwort auf: {messages[-1]['content']}", "source": "ollama-qwen2.5:7b"})
    manager = core.task_manager
    questions = ["Wie spät ist es eigentlich?", "Erzähl mir was über Katzen.", "Was ist ein Qubit?"]

    async def mock_learning(task_id):
        for step in range(1, 6):
            await manager.acheckpoint(task_id)
            manager.set_progress(task_id, step / 5, f"Unterthema {step} von 5")
            await asyncio.sleep(2)
            manager.add_update(task_id, f"Unterthema {step} von 5 fertig", milestone=True)
        return {"chat": "Fertig gelernt: Quantencomputing.", "speech": "Ich bin fertig mit dem Lernen."}

    async def scenario():
        loop = asyncio.get_running_loop()
        core.bind_event_loop(loop)
        manager.bind_loop(loop)
        updates_loop = asyncio.create_task(main_module._task_update_loop(core))
        scheduler = main_module._start_presence_scheduler(core)
        answers, task_updates, milestones, final = [], [], [], []
        try:
            async with websockets.serve(lambda ws: main_module._ws_handler(core, ws), "localhost", port,
                                        origins=main_module.WS_ALLOWED_ORIGINS):
                async with websockets.connect(f"ws://localhost:{port}",
                                              additional_headers={"Origin": "file://"}) as hud:
                    task_id = manager.start_task("learn", mock_learning, "Lernen: Quantencomputing",
                                                 meta={"subject": "Quantencomputing", "intent": "learn"},
                                                 estimated_seconds=10)
                    started = loop.time()
                    for question in questions:
                        await hud.send(json.dumps({"type": "text", "text": question}))
                        await asyncio.sleep(0.3)
                    deadline = loop.time() + 20
                    while loop.time() < deadline and not final:
                        try:
                            message = json.loads(await asyncio.wait_for(hud.recv(), timeout=1.0))
                        except asyncio.TimeoutError:
                            continue
                        kind = message.get("type")
                        if kind == "task_update":
                            task_updates.append(message)
                        elif kind == "message" and message.get("role") == "trinity":
                            if message.get("task_final"):
                                final.append(message)
                            elif message.get("proactive"):
                                milestones.append(message)
                            else:
                                state = manager.get_status(task_id).status
                                answers.append((message["text"], state, loop.time() - started))
        finally:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
            updates_loop.cancel()
        return task_id, answers, task_updates, milestones, final

    task_id, answers, task_updates, milestones, final = asyncio.run(scenario())
    assert [text for text, _state, _t in answers] == [f"Antwort auf: {q}" for q in questions]
    assert all(state == RUNNING for _text, state, _t in answers)          # alle drei, während die Aufgabe läuft
    assert all(seconds < 10 for _text, _state, seconds in answers)
    shown = [t for update in task_updates for t in update["tasks"] if t["task_id"] == task_id]
    assert shown and shown[0]["task_type"] == "learn" and shown[0]["description"] == "Lernen: Quantencomputing"
    assert {"progress", "current_step", "started_at", "estimated_completion"} <= set(shown[0])
    assert any(t["current_step"].startswith("Unterthema") for t in shown)
    assert milestones and milestones[0]["task_id"] == task_id
    assert final and final[0]["text"] == "Fertig gelernt: Quantencomputing." and final[0]["task_id"] == task_id
    assert manager.get_status(task_id).status == COMPLETED


def test_an_announcement_without_voice_loop_returns_to_idle():
    """Live-Test 2026-10-31 (echt): nach „Recherche fertig“ blieb Trinity auf „speaking“ — die Presence-Schicht hielt
    sie für beschäftigt und sagte keinen Meilenstein mehr an."""
    core = make_core()
    core._loop_running = False
    core._speak_with_interrupt = MagicMock(side_effect=lambda text: core._set_state("speaking"))
    core.say_when_idle("Die Recherche ist fertig.")
    assert wait_for(lambda: core._speak_with_interrupt.called and core.state == "idle")
    assert core.presence._busy() is False


# ----------------------------------------------------------------------
# Fähigkeiten-Lauf 2026-10-31: Code-Antworten im Chinesischen, gründliches Nachdenken als Aufgabe
# ----------------------------------------------------------------------
def test_code_answers_that_switch_to_chinese_are_cut_like_chat_answers():
    core = make_core()
    core.orchestrator.handle_code = MagicMock(return_value={
        "chat": "Dieser Code berechnet die Summe von 1 bis 10. Hier ist eine详细的解释已省略，直接用简化版：", "speech": "x"})
    result = core.process_turn("Erkläre diesen Code: print(sum(range(1, 11)))")
    assert result["reply"] == "Dieser Code berechnet die Summe von 1 bis 10."


def test_code_answer_entirely_in_chinese_gets_a_second_try():
    core = make_core()
    core.orchestrator.handle_code = MagicMock(return_value={"chat": "这个代码打印五十五。", "speech": "x"})
    core.router.ask = MagicMock(return_value={"text": "Er gibt 55 aus.", "source": "ollama-llama3.1:8b"})
    assert core.process_turn("Erkläre diesen Code: print(sum(range(1, 11)))")["reply"] == "Er gibt 55 aus."
    assert core.router.ask.call_args.kwargs["task_type"] == "decision"


def test_deep_thinking_runs_as_a_task_and_reports_its_phases():
    core = make_core()
    core.broadcast = MagicMock()
    fugu = core.fugu
    fugu.enabled = True
    fugu.speak_fn = MagicMock()
    fugu.broadcast_fn = core.broadcast             # beim Aufbau gemerkt
    phases = []

    def ensemble(question, on_phase=None, **_kw):
        for phase in ("thinker", "worker", "verifier"):
            on_phase(phase)
            phases.append(core.task_manager.get_all_running()[0].current_step)
        return {"ok": True, "answer": "Kaufen lohnt sich ab etwa zehn Jahren.", "score": 4.0, "duration_s": 3}

    fugu.run_ensemble = ensemble
    reply = fugu.start_threadsafe({"mode": "ensemble", "question": "Mieten oder kaufen?"})
    assert "gründlich" in reply["chat"]
    assert wait_for(lambda: fugu.job is None and core.task_manager.recently_finished())
    task = core.task_manager.recently_finished()[0]
    assert task.task_type == "deep" and task.status == COMPLETED and task.description == "Nachdenken: Mieten oder kaufen?"
    assert phases == ["Plane die Antwort", "Ein zweites Modell antwortet", "Prüfer bewertet die Antwort"]
    texts = [c.args[0].get("text") for c in core.broadcast.call_args_list if c.args[0].get("type") == "message"]
    assert texts == ["Gründlich durchdacht (Note 4.0/5): Kaufen lohnt sich ab etwa zehn Jahren."]


def test_deep_thinking_can_be_stopped_between_roles():
    core = make_core()
    fugu = core.fugu
    fugu.enabled = True
    fugu.speak_fn = MagicMock()
    started = threading.Event()

    def ensemble(question, on_phase=None, **_kw):
        on_phase("thinker")
        started.set()
        time.sleep(0.3)
        on_phase("worker")                          # hier greift der Abbruch
        raise AssertionError("nie erreicht")

    fugu.run_ensemble = ensemble
    fugu.start_threadsafe({"mode": "ensemble", "question": "Mieten oder kaufen?"})
    assert started.wait(5)
    assert core.process_turn("Stopp das Nachdenken")["reply"] == "Okay, Gründlich nachdenken habe ich abgebrochen."
    assert wait_for(lambda: fugu.job is None)
    assert fugu.last_result["cancelled"] is True
    fugu.speak_fn.assert_not_called()


def test_extension_wish_with_self_development_off_says_so_at_once_and_starts_nothing():
    """Probe-Installation 12.11.: erst „Ich entwerfe …“, dann „ausgeschaltet“ — jetzt nur die ehrliche Antwort."""
    from backend.services import user_messages

    core = make_core()
    core.self_dev.enabled = False
    core.trigger_self_dev_cycle = MagicMock()
    reply = core.process_turn("Bau dir eine Erweiterung, die mir bei Kaffeepause einen Witz erzählt")["reply"]
    assert reply == user_messages.SELF_DEV_DISABLED
    time.sleep(0.3)
    core.trigger_self_dev_cycle.assert_not_called()
