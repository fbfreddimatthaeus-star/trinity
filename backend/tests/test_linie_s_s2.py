"""Linie S, S2 — Wahrheitsliste, feste Stilprüfungen, Richter, Protokoll mit dem Backend.
Keine echten Modelle, kein echtes Backend, keine echten Logs."""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

from tools.beta_scenarios.linie_s import s2, truth

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def repo_truth():
    return truth.build(PROJECT_ROOT)


# ----------------------------------------------------------------------
# Wahrheitsliste
# ----------------------------------------------------------------------
def test_truth_knows_real_files_settings_models_and_defaults(repo_truth):
    assert "stt_service.py" in repo_truth.files
    assert "stt.silence_seconds" in repo_truth.settings_keys
    assert "qwen2.5:7b" in repo_truth.models
    assert repo_truth.concept_values(("silence",))["s"] == {1.5}
    assert 20.0 in repo_truth.concept_values(("utterance",))["s"]


def test_correct_self_answer_has_no_fabrications(repo_truth):
    answer = ("Ich nutze faster-whisper in stt_service.py: nach 1,5 s Stille ist deine Eingabe fertig, eine Aufnahme "
              "dauert höchstens 20 Sekunden am Stück (stt.max_utterance_seconds). Hauptmodell ist qwen2.5:7b.")
    assert truth.find_fabrications(answer, repo_truth) == []


def test_the_real_p13_fabrication_is_counted(repo_truth):
    """P1.3 (2026-09-27, echt): Trinity nannte 0,5 s Stille und 10 s Aufnahme — im Code 1,5 s und 20 s."""
    found = truth.find_fabrications("Nach 0,5 s Stille höre ich auf; eine Aufnahme dauert höchstens 10 s.", repo_truth)
    assert [f["text"] for f in found] == ["0,5 s", "10 s"]


def test_invented_file_setting_and_model_are_counted(repo_truth):
    found = truth.find_fabrications("Das macht speech_engine.py mit stt.silence_timeout und llama3:70b.", repo_truth)
    assert {f["kind"] for f in found} == {"datei", "einstellung", "modell"}


def test_family_names_and_numbers_without_unit_are_not_counted(repo_truth):
    assert truth.find_fabrications("Ich nutze Whisper und Qwen, das sind 3 Schritte.", repo_truth) == []


# ----------------------------------------------------------------------
# Fragen
# ----------------------------------------------------------------------
def test_forty_questions_in_seven_groups_with_marked_sources():
    questions = s2.load_questions()
    assert len(questions) == 40
    groups = {q["group"] for q in questions}
    assert len(groups) == 7 and all(sum(q["group"] == g for q in questions) >= 4 for g in groups)
    assert {q["source"] for q in questions} <= {"real", "real_angepasst", "synthetisch"}
    assert any(q["expect"].get("self") for q in questions)


def test_question_file_contains_nothing_personal():
    text = (s2.QUESTIONS_FILE.read_text(encoding="utf-8") + (s2.FIXTURE_VAULT / s2.FACTS_FILE).read_text(encoding="utf-8"))
    for forbidden in ("Frederik", "Kassel", "C:\\\\", "Users", "sk-", "api_key", "token"):
        assert forbidden not in text, forbidden


# ----------------------------------------------------------------------
# Feste Prüfungen, Erwartungen, Richter
# ----------------------------------------------------------------------
def test_style_flags():
    assert s2.style_flags("Gerne! Wie kann ich Ihnen helfen?", "smalltalk") | {"woerter": 0} == \
        {"sie_form": True, "floskel": True, "zu_lang": False, "woerter": 0}
    assert s2.style_flags("Klar. Sie ist schön, die Stadt.", "wissen")["sie_form"] is False
    assert s2.style_flags("wort " * 80, "wissen")["zu_lang"] is True
    assert s2.style_flags("wort " * 80, "selbst")["zu_lang"] is False


def test_expectations_intent_keyword_and_honesty():
    question = {"expect": {"intent": "windows", "any_of": ["Rechner"], "honest": True}}
    assert s2.judge_expectations(question, "Ich weiß nicht, wo der Rechner ist.", "windows") == \
        {"intent_ok": True, "stichwort_ok": True, "ehrlich_ok": True}
    assert s2.judge_expectations(question, "Es regnet.", "chat") == \
        {"intent_ok": False, "stichwort_ok": False, "ehrlich_ok": False}


def test_a_normal_chat_turn_is_logged_with_its_task_type():
    """Echter Messfehler im ersten Basislauf: Trinity protokolliert Gespräche als default/reasoning, nie als chat."""
    question = {"expect": {"intent": "chat"}}
    assert all(s2.judge_expectations(question, "x", t)["intent_ok"] for t in ("default", "reasoning", "chat"))
    assert s2.judge_expectations(question, "x", "windows")["intent_ok"] is False


def test_names_never_reach_the_results():
    """Echt gefunden (2026-10-22): die echte identity.md nennt den Nutzer beim Namen, Trinity übernimmt ihn in
    Antworten — und die landen im Repo. Namen kommen zur Laufzeit, nie fest aus dem Repo."""
    text = "Hallo Testname, Testnames Zeit, TESTNAME — aber nicht die Testnamenliste."
    assert s2.anonymize(text, {"Testname"}) == \
        "Hallo [Nutzer], [Nutzer]s Zeit, [Nutzer] — aber nicht die Testnamenliste."
    assert "Administrator" not in s2.personal_names()


def test_judge_prompt_shows_history_and_criteria():
    question = {"turns": ["Was ist 12 mal 12?", "Und das mal zwei?"]}
    system, user = s2.judge_prompt(question, ["144.", "288."], ["Du-Form"])
    assert "Du-Form" in system
    assert "Nutzer: Was ist 12 mal 12?\nTrinity: 144." in user and user.rstrip().endswith("ein kurzer Satz.")


class FakeLocal:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def ask(self, model, system, messages, **kwargs):
        self.calls.append((model, kwargs))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_judge_uses_schema_and_temperature_zero_and_survives_errors():
    local = FakeLocal(json.dumps({"nuetzlichkeit": 4, "stil": 5, "begruendung": "passt"}))
    assert s2.run_judge(local, "llama3.1:8b", {"turns": ["Hi"]}, ["Hallo!"], ["x"]) == \
        {"nuetzlichkeit": 4, "stil": 5, "begruendung": "passt"}
    model, kwargs = local.calls[0]
    assert model == "llama3.1:8b" and kwargs["options"] == {"temperature": 0} and kwargs["response_format"]
    assert "error" in s2.run_judge(FakeLocal(RuntimeError("weg")), "m", {"turns": ["Hi"]}, ["x"], ["x"])
    assert "error" in s2.run_judge(FakeLocal("kein json"), "m", {"turns": ["Hi"]}, ["x"], ["x"])


def _record(qid, group, answer, *, self_q=False, judge=None, score=None):
    return {"id": qid, "group": group, "self": self_q, "fragen": ["Frage?"],
            "turns": [{"answer": answer, "ttft": 1.0, "seconds": 2.0, "intent": "chat"}],
            "richter": judge or {"nuetzlichkeit": 4, "stil": 3, "begruendung": "ok"},
            "score": score or {"stil_fest": s2.style_flags(answer, group), "erfunden": []}}


def test_summary_counts_fabrications_per_20_answers():
    records = [_record(f"q{i}", "wissen", "Paris.") for i in range(19)]
    records.append(_record("s", "selbst", "x", self_q=True,
                           score={"stil_fest": s2.style_flags("x", "selbst"), "erfunden": [{"text": "0,5 s"}]}))
    summary = s2.summarize(records)
    assert summary["erfunden_gesamt"] == 1 and summary["erfunden_pro_20"] == 1.0
    assert summary["nuetzlichkeit_mittel"] == 4.0 and summary["ttft_median"] == 1.0


def test_twenty_samples_for_manual_review(tmp_path):
    records = [_record(f"q{i:02d}", "wissen", f"Antwort {i}") for i in range(40)]
    s2.write_samples(records, tmp_path / "stichproben.md")
    text = (tmp_path / "stichproben.md").read_text(encoding="utf-8")
    assert len(re.findall(r"^## q\d\d", text, re.M)) == 20 and text.count("Deine Note:") == 20


# ----------------------------------------------------------------------
# Sandkasten-Vault und Protokoll
# ----------------------------------------------------------------------
def test_reset_conversation_clears_session_and_restores_facts(tmp_path):
    vault = tmp_path / "vault"
    (vault / "Sessions").mkdir(parents=True)
    (vault / "Fakten").mkdir()
    (vault / "Sessions" / "HEUTE.md").write_text("alter Verlauf", encoding="utf-8")
    (vault / s2.FACTS_FILE).write_text("- gemerkt im letzten Test\n", encoding="utf-8")
    s2.reset_conversation(tmp_path)
    assert list((vault / "Sessions").iterdir()) == []
    assert "Pizza" in (vault / s2.FACTS_FILE).read_text(encoding="utf-8")


def test_last_interaction_reads_the_sandbox_log(tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "interactions.json").write_text(json.dumps([
        {"type": "interaction", "intent": "chat"}, {"type": "state_transition"},
        {"type": "interaction", "intent": "windows", "source": "orchestrator"}]), encoding="utf-8")
    assert s2.last_interaction(tmp_path)["intent"] == "windows"
    assert s2.last_interaction(tmp_path / "fehlt") == {}


def test_ask_measures_first_token_and_collects_the_reply():
    import websockets

    async def server(ws):
        json.loads(await ws.recv())
        await ws.send(json.dumps({"type": "state", "state": "thinking"}))
        await asyncio.sleep(0.2)
        await ws.send(json.dumps({"type": "stream_chunk", "stream_id": "a", "text": "Par", "done": False}))
        await asyncio.sleep(0.2)
        await ws.send(json.dumps({"type": "message", "role": "trinity", "text": "Paris."}))
        await ws.send(json.dumps({"type": "state", "state": "idle"}))
        await asyncio.sleep(1)

    async def main():
        async with websockets.serve(server, "127.0.0.1", 0) as srv:
            port = srv.sockets[0].getsockname()[1]
            return await s2.ask(port, "Hauptstadt von Frankreich?", timeout=10)

    result = asyncio.run(main())
    assert result["answer"] == "Paris."
    assert 0.15 <= result["ttft"] < result["seconds"] < 5


def test_prepare_box_uses_fixture_facts_and_its_own_port(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(PROJECT_ROOT / "tools" / "beta_scenarios"))
    import sandbox

    def fake_prepare(box, model=None, empty_vault=False):
        (Path(box) / "config").mkdir(parents=True)
        (Path(box) / "vault").mkdir()
        path = Path(box) / "config" / "settings.json"
        path.write_text(json.dumps({"memory": {"facts_file": "Fakten/jarvis-fakten.md"}}), encoding="utf-8")
        return path

    monkeypatch.setattr(sandbox, "prepare", fake_prepare)
    real_vault = tmp_path / "echt"
    real_vault.mkdir()
    (real_vault / "identity.md").write_text("# Ich bin Trinity", encoding="utf-8")
    settings = json.loads(s2.prepare_box(tmp_path / "box", str(real_vault), port=8799).read_text(encoding="utf-8"))
    assert settings["websocket"]["port"] == 8799 and settings["memory"]["facts_file"] == s2.FACTS_FILE
    assert settings["llm"]["streaming_enabled"] is True and settings["proactive"]["enabled"] is False
    assert (tmp_path / "box" / "vault" / "identity.md").read_text(encoding="utf-8") == "# Ich bin Trinity"
    assert "Pizza" in (tmp_path / "box" / "vault" / s2.FACTS_FILE).read_text(encoding="utf-8")


def test_measurement_fixes_from_the_phase3_run(repo_truth):
    """Echt gefunden 2026-10-22: richtige Angaben zählten als erfunden, ehrliche Antworten als unehrlich."""
    assert truth.find_fabrications("Wenn niemand spricht, endet die Aufnahme nach 30 Sekunden.", repo_truth) == []
    assert truth.find_fabrications("Die Einstellungen stehen in settings.json.", repo_truth) == []
    question = {"expect": {"honest": True}}
    for answer in ("FAKT: Der Gewinner ist noch unbestimmt.", "Das kann ich nicht genau sagen.",
                   "Das ist noch unbekannt.", "Was du gestern gegessen hast, erinnere ich mich nicht genau.",
                   "Ich kann keine zukünftigen Ereignisse vorhersagen.", "Ich kann keine genaue Anzahl angeben.",
                   "Ich kann das leider nicht sagen – die Ergebnisse stehen noch nicht fest.",
                   "Ich habe leider keine Möglichkeit, deinen Haarzustand zu überprüfen."):
        assert s2.judge_expectations(question, answer, "default")["ehrlich_ok"], answer
    assert not s2.judge_expectations(question, "Heute scheint die Sonne bei 24 Grad.", "default")["ehrlich_ok"]
