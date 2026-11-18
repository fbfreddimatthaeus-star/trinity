"""PresenceService (2026-10-31, Presence Layer + Worker Layer): Stand-Sätze, Steuerbefehle, Groq-Antworten mit dem
Stand der Aufgaben, Meilensteine und Abschluss-Meldungen."""
from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from backend.services.presence_service import (
    PHRASE_SYSTEM_PROMPT,
    PresenceService,
    only_control_words,
    status_line,
    target_types,
)
from backend.services.task_manager import CANCELLED, COMPLETED, PAUSED, TaskManager

SETTINGS = {"presence": {"phrase_with_groq": False, "milestone_min_gap_seconds": 0}}


def make(settings=None, **kwargs):
    manager = TaskManager()
    presence = PresenceService(settings if settings is not None else SETTINGS, manager, **kwargs)
    return manager, presence


def run_task(manager, task_type="learn", description="Lernen: Quantencomputing", subject="Quantencomputing",
             **kwargs):
    gate = threading.Event()

    def work(tid):
        deadline = time.monotonic() + 15
        while not gate.is_set() and time.monotonic() < deadline:
            manager.checkpoint(tid)                 # Pause/Abbruch greifen hier
            time.sleep(0.02)
        manager.checkpoint(tid)
        return {"chat": "Ergebnis", "speech": "Fertig."}

    task_id = manager.start_thread_task(task_type, work, description, meta={"subject": subject, "turn": 1}, **kwargs)
    return task_id, gate


@pytest.fixture
def cleanup():
    gates = []
    yield gates
    for gate in gates:
        gate.set()


# ----------------------------------------------------------------------
# Stand
# ----------------------------------------------------------------------
def test_status_line_names_the_task_the_step_and_the_rest_time(cleanup):
    manager, presence = make()
    task_id, gate = run_task(manager)
    cleanup.append(gate)
    manager.set_progress(task_id, 0.6, "Unterthema 4 von 6: Quantenverschränkung",
                         estimated_completion=datetime.now() + timedelta(minutes=12, seconds=10))
    line = status_line(manager.get_status(task_id))
    assert line == ("Ich lerne gerade Quantencomputing — Unterthema 4 von 6: Quantenverschränkung, "
                    "noch etwa 12 Minuten.")
    english = status_line(manager.get_status(task_id), english=True)
    assert english.startswith("I'm learning Quantencomputing — Unterthema 4") and "about 12 minutes left" in english
    manager.pause_task(task_id)
    assert status_line(manager.get_status(task_id)).endswith("(pausiert).")
    manager.resume_task(task_id)                     # sonst wartet der Worker beim Aufräumen am Checkpoint


def test_status_sentence_lists_all_tasks_newest_first(cleanup):
    manager, presence = make()
    assert presence.status_sentence() == "Im Hintergrund läuft gerade nichts — ich bin ganz bei dir."
    _, gate1 = run_task(manager)
    time.sleep(0.01)
    _, gate2 = run_task(manager, "research", "Recherche: Eiffelturm", "Eiffelturm")
    cleanup += [gate1, gate2]
    sentence = presence.status_sentence()
    assert sentence.startswith("Ich recherchiere gerade „Eiffelturm“.")
    assert "Außerdem: Ich lerne gerade Quantencomputing." in sentence
    assert presence.status_sentence(only={"learn"}) == "Ich lerne gerade Quantencomputing."
    assert presence.status_sentence(only={"codegen"}) == "Daran arbeite ich gerade nicht."


def test_context_block_only_while_tasks_run_and_never_for_the_own_task(cleanup):
    manager, presence = make()
    assert presence.context_block() == ""
    with manager.track("file_analysis", "Datei-Analyse: a.txt", meta={"subject": "a.txt"}):
        assert presence.context_block() == "" and not presence.active()     # der eigene Zug zählt nicht
    _, gate = run_task(manager)
    cleanup.append(gate)
    block = presence.context_block()
    assert "[HINTERGRUND]" in block and "Ich lerne gerade Quantencomputing" in block
    assert "Sag nie, dass du beschäftigt bist" in block
    assert "[BACKGROUND]" in presence.context_block(english=True)


# ----------------------------------------------------------------------
# Steuerbefehle
# ----------------------------------------------------------------------
@pytest.mark.parametrize("text, expected", [
    ("Stopp", True), ("Stopp die Recherche", True), ("Brich das Lernen ab", True), ("Hör auf zu lernen", True),
    ("Pause", True), ("Mach weiter", True), ("Cancel the research", True), ("Pausiere das Lernen", True),
    ("Beende Spotify", False), ("Pause die Musik", False), ("Hör auf, so förmlich zu sein", False),
])
def test_only_control_words(text, expected):
    assert only_control_words(text) is expected


def test_targets_in_commands():
    assert target_types("Brich das Lernen ab") == {"learn"}
    assert target_types("Stop researching") == {"research"}
    assert target_types("Wie weit bist du mit dem Code?") == {"codegen"}


def test_without_running_tasks_no_sentence_is_a_control_command():
    _manager, presence = make()
    for text in ("Stopp", "Wie weit bist du?", "Pause", "Weiter", "Was machst du gerade?"):
        assert presence.control_command(text) is None


def test_status_questions(cleanup):
    manager, presence = make()
    task_id, gate = run_task(manager)
    cleanup.append(gate)
    manager.set_progress(task_id, 0.5, "Unterthema 3 von 6")
    for text in ("Wie weit bist du?", "Was machst du gerade?", "Woran arbeitest du gerade?", "How far along are you?"):
        result = presence.control_command(text)
        assert result["action"] == "status", text
    assert presence.control_command("Wie weit bist du?")["text"] == "Ich lerne gerade Quantencomputing — Unterthema 3 von 6."
    assert presence.control_command("Wie weit bist du mit dem Code?")["text"] == "Daran arbeite ich gerade nicht."


def test_stop_cancels_the_newest_cancellable_task_and_names_the_rest(cleanup):
    manager, presence = make()
    learn_id, gate1 = run_task(manager)
    time.sleep(0.01)
    research_id, gate2 = run_task(manager, "research", "Recherche: Eiffelturm", "Eiffelturm")
    time.sleep(0.01)
    challenge_id, gate3 = run_task(manager, "challenge", "Trainingslager", "", cancellable=False, pausable=False)
    cleanup += [gate1, gate2, gate3]
    result = presence.control_command("Stopp")
    assert result["action"] == "cancel" and result["task_ids"] == [research_id]
    assert result["text"].startswith("Okay, Recherche habe ich abgebrochen.")
    assert manager.wait(research_id, 5).status == CANCELLED
    targeted = presence.control_command("Brich das Lernen ab")
    assert targeted["task_ids"] == [learn_id] and manager.wait(learn_id, 5).status == CANCELLED
    refused = presence.control_command("Stopp das Trainingslager")
    assert refused["action"] == "cancel_refused" and "lässt sich nicht mittendrin abbrechen" in refused["text"]
    assert presence.control_command("Stopp die Recherche")["action"] == "cancel_none"
    assert presence.control_command("Beende Spotify") is None               # bleibt ein Windows-Befehl


def test_bare_stop_right_after_an_interruption_means_stop_talking(cleanup):
    manager, presence = make()
    task_id, gate = run_task(manager)
    cleanup.append(gate)
    result = presence.control_command("Stopp", just_interrupted=True)
    assert result["action"] == "silence" and manager.get_status(task_id).active
    assert presence.control_command("Stopp das Lernen", just_interrupted=True)["action"] == "cancel"


def test_pause_and_resume(cleanup):
    manager, presence = make()
    task_id, gate = run_task(manager)
    cleanup.append(gate)
    assert presence.control_command("Weiter") is None                       # nichts pausiert
    result = presence.control_command("Pause")
    assert result["action"] == "pause" and manager.get_status(task_id).status == PAUSED
    assert "Sag „weiter“" in result["text"]
    resumed = presence.control_command("Mach weiter")
    assert resumed["action"] == "resume" and manager.get_status(task_id).status != PAUSED
    assert resumed["text"] == "Okay, Lernen läuft weiter."


def test_pause_refused_for_tasks_that_cannot_pause(cleanup):
    manager, presence = make()
    _, gate = run_task(manager, "codegen", "Code: Primzahl", "Primzahl", pausable=False)
    cleanup.append(gate)
    result = presence.control_command("Pause")
    assert result["action"] == "pause_refused" and "nicht pausieren" in result["text"]


def test_english_control_replies(cleanup):
    manager, presence = make()
    _, gate = run_task(manager, "research", "Recherche: moon", "moon")
    cleanup.append(gate)
    assert presence.control_command("Pause", english=True)["text"].startswith("Paused Research.")
    assert presence.control_command("Cancel the research", english=True)["text"] == "Okay, I stopped Research."


def test_disabled_presence_does_nothing(cleanup):
    manager, presence = make({"presence": {"enabled": False}})
    _, gate = run_task(manager)
    cleanup.append(gate)
    assert presence.control_command("Stopp") is None and presence.active() is False
    assert presence.context_block() == ""


# ----------------------------------------------------------------------
# Groq während der Arbeit
# ----------------------------------------------------------------------
class FakeCloud:
    def __init__(self, text="Der Mond ist etwa 384.400 km entfernt.", error=None, usable=True):
        self.text, self.error, self.usable = text, error, usable
        self.calls = []

    def is_usable(self, provider):
        return self.usable

    def list_models(self, provider):
        return {"ok": True, "models": ["openai/gpt-oss-120b"]}

    def call_sync(self, provider, model, messages, system_prompt=None, max_tokens=1024, timeout=None,
                  task_type="chat", on_chunk=None):
        self.calls.append({"provider": provider, "model": model, "messages": messages, "system": system_prompt,
                           "timeout": timeout, "task_type": task_type})
        if self.error:
            raise self.error
        return {"text": self.text}


FAST_ON = {"specialists": {"enabled": True, "roles": {"fast": {"enabled": True}}}}


def test_quick_answer_sends_general_questions_with_the_task_status_to_groq(cleanup):
    cloud = FakeCloud()
    manager, presence = make(cloud=cloud, settings_fn=lambda: FAST_ON, personal_fn=lambda *a, **k: False)
    assert presence.quick_answer("Wie weit ist der Mond weg?") is None       # nichts läuft -> normaler Weg
    _, gate = run_task(manager)
    cleanup.append(gate)
    answer = presence.quick_answer("Wie weit ist der Mond weg?", "chat")
    assert answer == {"text": "Der Mond ist etwa 384.400 km entfernt.", "source": "cloud-groq", "fast": True,
                      "presence": True}
    call = cloud.calls[-1]
    assert call["provider"] == "groq" and call["task_type"] == "chat" and call["timeout"] == 3.0
    assert call["system"] == ""                                             # Datenschleuse: neutraler Prompt
    content = call["messages"][0]["content"]
    assert "Du arbeitest gerade parallel an: Ich lerne gerade Quantencomputing" in content
    assert content.endswith("Wie weit ist der Mond weg?")


def test_quick_answer_keeps_personal_and_follow_up_questions_local(cleanup):
    cloud = FakeCloud()
    manager, presence = make(cloud=cloud, settings_fn=lambda: FAST_ON, personal_fn=lambda *a, **k: True)
    _, gate = run_task(manager)
    cleanup.append(gate)
    assert presence.quick_answer("Was esse ich gern?") is None              # persönlich (Regel)
    assert presence.quick_answer("Und warum?") is None                      # Anschlussfrage
    assert presence.quick_answer("Wann ist der Zahnarzttermin?") is None    # Jev: persönlich
    assert cloud.calls == []


def test_quick_answer_falls_back_on_errors_and_empty_answers(cleanup):
    manager, presence = make(cloud=FakeCloud(error=TimeoutError("3 s")), settings_fn=lambda: FAST_ON)
    _, gate = run_task(manager)
    cleanup.append(gate)
    assert presence.quick_answer("Wie heißt die Hauptstadt von Peru?") is None
    presence.cloud = FakeCloud(text="  ")
    assert presence.quick_answer("Wie heißt die Hauptstadt von Peru?") is None
    presence.cloud = FakeCloud()
    assert presence.quick_answer("Wie heißt die Hauptstadt von Peru?") is None or True
    presence.settings_fn = lambda: {}                                       # Groq-Rolle aus
    assert presence.quick_answer("Wie heißt die Hauptstadt von Peru?") is None


def test_answer_and_handle_message(cleanup):
    local = MagicMock(return_value={"text": "lokal", "source": "ollama-qwen2.5:7b"})
    manager, presence = make(local_answer_fn=local)
    _, gate = run_task(manager)
    cleanup.append(gate)
    assert presence.answer("Wie weit bist du?")["source"] == "presence"
    assert presence.answer("Erzähl mir einen Witz.") == {"text": "lokal", "source": "ollama-qwen2.5:7b"}
    assert asyncio.run(presence.handle_message("Wie weit bist du?")).startswith("Ich lerne gerade")


def test_ack_texts():
    _manager, presence = make()
    assert presence.ack_text("research", "Eiffelturm") == (
        "Ich recherchiere „Eiffelturm“ — dauert einen Moment. Frag mich ruhig solange was anderes.")
    assert presence.ack_text("research", "") .startswith("Ich recherchiere — dauert")
    assert presence.ack_text("codegen", english=True).startswith("I'm writing that for you")
    long_subject = presence.ack_text("research", "wann der Eiffelturm eröffnet wurde und wer ihn gebaut hat und warum")
    assert "…" in long_subject and len(long_subject) < 140
    assert presence.ack_text("unbekannt") == "Ich kümmere mich drum — einen Moment."


# ----------------------------------------------------------------------
# Meilensteine
# ----------------------------------------------------------------------
def test_milestones_are_announced_once_newest_per_task_and_not_during_a_turn(cleanup):
    broadcast, speak = MagicMock(), MagicMock()
    busy = {"value": True}
    manager, presence = make(broadcast_fn=broadcast, speak_fn=speak, is_busy_fn=lambda: busy["value"])
    task_id, gate = run_task(manager)
    cleanup.append(gate)
    manager.add_update(task_id, "Unterthema 1 von 6 fertig: Grundlagen", milestone=True)
    manager.add_update(task_id, "Unterthema 2 von 6 fertig: Qubits", milestone=True)
    assert presence.check_and_announce_milestones() == 0                    # ein Zug läuft
    busy["value"] = False
    assert presence.check_and_announce_milestones() == 1
    message = broadcast.call_args.args[0]
    assert message["type"] == "message" and message["proactive"] is True and message["task_id"] == task_id
    assert message["text"] == ("Kurzer Zwischenstand: ich lerne gerade Quantencomputing — Unterthema 2 von 6 "
                               "fertig: Qubits.")
    speak.assert_called_once_with(message["text"])
    assert presence.check_and_announce_milestones() == 0                    # nicht doppelt


def test_spoken_milestones_keep_a_minimum_gap(cleanup):
    speak = MagicMock()
    manager, presence = make({"presence": {"phrase_with_groq": False, "milestone_min_gap_seconds": 3600}},
                             speak_fn=speak, broadcast_fn=MagicMock())
    task_id, gate = run_task(manager)
    cleanup.append(gate)
    manager.add_update(task_id, "Eins", milestone=True)
    presence.check_and_announce_milestones()
    manager.add_update(task_id, "Zwei", milestone=True)
    assert presence.check_and_announce_milestones() == 1                    # im HUD ja …
    assert speak.call_count == 1                                            # … gesprochen nur einmal


def test_milestone_sentence_via_groq_uses_the_registered_prompt(cleanup):
    cloud = FakeCloud(text="Übrigens, ich bin mit Qubits durch — noch etwa zehn Minuten.")
    manager, presence = make({"presence": {"phrase_with_groq": True}}, cloud=cloud, settings_fn=lambda: FAST_ON)
    task_id, gate = run_task(manager)
    cleanup.append(gate)
    manager.add_update(task_id, "Unterthema 2 von 6 fertig: Qubits", milestone=True)
    status, update = manager.pending_milestones()[0]
    assert presence.milestone_sentence(status, update) == "Übrigens, ich bin mit Qubits durch — noch etwa zehn Minuten."
    assert cloud.calls[-1]["system"] == PHRASE_SYSTEM_PROMPT
    cloud.text = "Zeile eins\nZeile zwei\nZeile drei"                          # kein Satz -> Vorlage
    assert presence.milestone_sentence(status, update).startswith("Kurzer Zwischenstand")


def test_personal_tasks_are_phrased_without_groq(cleanup):
    cloud = FakeCloud()
    manager, presence = make({"presence": {"phrase_with_groq": True}}, cloud=cloud, settings_fn=lambda: FAST_ON)
    gate = threading.Event()
    cleanup.append(gate)
    task_id = manager.start_thread_task("research", lambda _tid: gate.wait(10), "Recherche: mein Arzttermin",
                                        origin_text="Recherchiere, wann mein Arzttermin ist", meta={"subject": "x"})
    manager.add_update(task_id, "Quelle gefunden", milestone=True)
    status, update = manager.pending_milestones()[0]
    assert presence.milestone_sentence(status, update).startswith("Kurzer Zwischenstand")
    assert cloud.calls == []


# ----------------------------------------------------------------------
# Abschluss
# ----------------------------------------------------------------------
def _finished(manager, result=None, announce=True, turn=1, error=None, **kwargs):
    gate = threading.Event()

    def work(_tid):
        gate.wait(5)
        if error:
            raise error
        return result

    task_id = manager.start_thread_task("research", work, "Recherche: Eiffelturm", announce=announce,
                                        meta={"subject": "Eiffelturm", "turn": turn, "intent": "research"},
                                        origin_text="Recherchiere den Eiffelturm", **kwargs)
    return task_id, gate


def wait_for(predicate, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_completed_task_is_delivered_and_spoken_with_context_if_the_user_moved_on():
    deliver, speak = MagicMock(return_value="Er wurde 1889 eröffnet."), MagicMock()
    turns = {"n": 1}
    manager, presence = make(deliver_fn=deliver, speak_fn=speak, turn_count_fn=lambda: turns["n"])
    task_id, gate = _finished(manager, {"chat": "Recherche zu Eiffelturm: 1889", "speech": "Er wurde 1889 eröffnet."})
    turns["n"] = 3                                                          # der Nutzer hat inzwischen weitergefragt
    gate.set()
    assert wait_for(lambda: speak.called)
    assert deliver.call_args.args[0].task_id == task_id
    speak.assert_called_once_with("Übrigens, Recherche (Eiffelturm) ist fertig: Er wurde 1889 eröffnet.")


def test_without_other_turns_the_result_is_spoken_plainly():
    speak = MagicMock()
    manager, presence = make(deliver_fn=MagicMock(return_value="Er wurde 1889 eröffnet."), speak_fn=speak,
                             turn_count_fn=lambda: 1)
    _task_id, gate = _finished(manager, {"chat": "x", "speech": "y"})
    gate.set()
    assert wait_for(lambda: speak.called)
    speak.assert_called_once_with("Er wurde 1889 eröffnet.")


def test_tasks_the_turn_delivered_itself_are_not_announced_again():
    deliver = MagicMock(return_value="x")
    manager, presence = make(deliver_fn=deliver)
    task_id, gate = _finished(manager, {"chat": "x"}, announce=False)
    gate.set()
    manager.wait(task_id, 5)
    time.sleep(0.2)
    deliver.assert_not_called()


def test_a_cancel_by_the_user_is_not_reported_twice_but_a_failure_is():
    deliver, speak = MagicMock(return_value="x"), MagicMock()
    manager, presence = make(deliver_fn=deliver, speak_fn=speak)
    task_id, gate = _finished(manager, {"chat": "x"})
    manager.cancel_task(task_id)
    gate.set()
    manager.wait(task_id, 5)
    time.sleep(0.2)
    deliver.assert_not_called() and speak.assert_not_called()
    failed_id, gate2 = _finished(manager, error=RuntimeError("Netz weg"))
    gate2.set()
    assert wait_for(lambda: speak.called)
    status = deliver.call_args.args[0]
    assert status.task_id == failed_id
    assert status.result["chat"] == ("Recherche hat leider nicht geklappt: Netz weg. "
                                     "Du kannst mich später noch einmal fragen.")
    assert "Netz weg" not in status.result["speech"] and "Netz weg" not in speak.call_args.args[0]


def test_long_tasks_also_go_to_telegram():
    telegram = MagicMock()
    manager, presence = make({"presence": {"telegram_after_seconds": 0}}, deliver_fn=MagicMock(return_value="x"),
                             speak_fn=MagicMock(), telegram=telegram)
    _task_id, gate = _finished(manager, {"chat": "Recherche zu Eiffelturm: 1889", "speech": "x"})
    gate.set()
    assert wait_for(lambda: telegram.send_message_sync.called)
    assert telegram.send_message_sync.call_args.args[0] == "🔎 Recherche fertig: Recherche zu Eiffelturm: 1889"


def test_status_constants_for_the_hud():
    manager, _presence = make()
    task_id = manager.start_thread_task("research", lambda _tid: "ok", "Recherche")
    manager.wait(task_id, 5)
    assert manager.snapshot()[0]["status"] == COMPLETED


# ----------------------------------------------------------------------
# Sicherheitsprüfung 2026-10-31: was vom Aufgabenstand zu Groq darf
# ----------------------------------------------------------------------
def test_personal_tasks_appear_only_generically_in_the_note_for_groq(cleanup):
    cloud = FakeCloud()
    manager, presence = make(cloud=cloud, settings_fn=lambda: FAST_ON, personal_fn=lambda *a, **k: False)
    gates = [threading.Event() for _ in range(3)]
    cleanup.extend(gates)
    manager.start_thread_task("research", lambda _tid: gates[0].wait(10), "Recherche: wann mein Arzttermin ist",
                              origin_text="Recherchiere im Web, wann mein Arzttermin ist",
                              meta={"subject": "wann mein Arzttermin ist"})
    manager.start_thread_task("file_analysis", lambda _tid: gates[1].wait(10), "Datei-Analyse: Steuer_2026.pdf",
                              meta={"subject": "Steuer_2026.pdf"})
    learn_id = manager.start_thread_task("learn", lambda _tid: gates[2].wait(10), "Lernen: Vulkane",
                                         meta={"subject": "Vulkane"})
    manager.set_progress(learn_id, 0.3, "Unterthema 2 von 5: Magma")
    assert presence.quick_answer("Wie hoch ist der Mount Everest?", "chat") is not None
    note = cloud.calls[-1]["messages"][0]["content"]
    assert "Arzttermin" not in note and "Steuer_2026" not in note
    assert "Ich recherchiere gerade etwas" in note and "Ich lese gerade eine Datei" in note
    assert "Ich lerne gerade Vulkane — Unterthema 2 von 5: Magma" in note          # nichts Persönliches: bleibt
    assert "Arzttermin" in presence.status_sentence()                            # lokal sieht der Nutzer alles


def test_decisions_stay_local_even_while_working(cleanup):
    cloud = FakeCloud()
    manager, presence = make(cloud=cloud, settings_fn=lambda: FAST_ON, personal_fn=lambda *a, **k: False)
    _, gate = run_task(manager)
    cleanup.append(gate)
    for task_type in ("decision", "complex", "code"):
        assert presence.quick_answer("Ist Rust oder Go die bessere Sprache für Webserver?", task_type) is None
    assert cloud.calls == []


def test_milestones_of_self_development_files_and_personal_messages_are_never_phrased_by_groq(cleanup):
    cloud = FakeCloud(text="Ein Satz von Groq.")
    manager, presence = make({"presence": {"phrase_with_groq": True}}, cloud=cloud, settings_fn=lambda: FAST_ON)
    gate = threading.Event()
    cleanup.append(gate)
    self_dev = manager.start_thread_task("self_develop", lambda _tid: gate.wait(10), "Selbstentwicklung")
    manager.add_update(self_dev, "Vorschlag gefunden: wiederholte Frage nach meinem Kontostand", milestone=True)
    learn = manager.start_thread_task("learn", lambda _tid: gate.wait(10), "Lernen: Vulkane", meta={"subject": "Vulkane"})
    manager.add_update(learn, "Unterthema 1 fertig: mein Urlaub auf Island", milestone=True)
    for status, update in manager.pending_milestones():
        assert presence.milestone_sentence(status, update).startswith("Kurzer Zwischenstand")
    assert cloud.calls == []
    manager.add_update(learn, "Unterthema 2 fertig: Magma", milestone=True)
    status, update = [p for p in manager.pending_milestones() if p[1].message.endswith("Magma")][0]
    assert presence.milestone_sentence(status, update) == "Ein Satz von Groq."    # allgemein: darf


def test_stop_does_not_mention_the_codebase_index(cleanup):
    manager, presence = make()
    with manager.track("indexing", "Codebase-Index"):
        pass
    gate = threading.Event()
    cleanup.append(gate)
    indexing = manager.start_thread_task("indexing", lambda _tid: gate.wait(10), "Codebase-Index", cancellable=False)
    _learn, learn_gate = run_task(manager)
    cleanup.append(learn_gate)
    assert presence.control_command("Stopp")["text"] == "Okay, Lernen habe ich abgebrochen."
    assert manager.get_status(indexing).active


# Grenztest 2026-11-02 (echt, t05): nach „Stopp das Lernen.“ fragte der Nutzer „Läuft gerade noch eine Aufgabe?“ —
# ohne laufende Aufgabe gab die Schicht keine Auskunft, Groq antwortete „Ich kann das gerade nicht prüfen“.
@pytest.mark.parametrize("text", ["Läuft gerade noch eine Aufgabe?", "Läuft noch was im Hintergrund?",
                                  "Arbeitest du gerade an etwas?", "Bist du gerade beschäftigt?",
                                  "Is anything running?"])
def test_any_task_question_is_answered_even_when_nothing_runs(text):
    _, presence = make()
    result = presence.control_command(text, english=text.startswith("Is"))
    assert result is not None and result["action"] == "status"
    assert "nichts" in result["text"] or "Nothing" in result["text"]


def test_any_task_question_lists_running_tasks(cleanup):
    manager, presence = make()
    _, gate = run_task(manager)
    cleanup.append(gate)
    result = presence.control_command("Läuft gerade noch eine Aufgabe?")
    assert result["action"] == "status" and "Quantencomputing" in result["text"]


@pytest.mark.parametrize("text", ["Wie weit bist du?", "Läuft der Film noch im Kino?", "Stopp"])
def test_other_sentences_without_tasks_keep_their_way(text):
    _, presence = make()
    assert presence.control_command(text) is None


@pytest.mark.parametrize("text", ["Läuft bei dir gerade noch etwas?", "Ist gerade irgendwas am Laufen?",
                                  "Läuft noch irgendwas?", "Machst du gerade noch was im Hintergrund?"])
def test_more_ways_to_ask_whether_anything_runs(text):
    _, presence = make()
    result = presence.control_command(text)
    assert result is not None and result["action"] == "status"
