"""Tagestest 2026-10-31: Rechen-Anschlussfragen im Code (rechenkette), Rückblick auf den Gesprächsanfang (k04),
Empfehlungen ohne erfundene Titel (Groq-Prompt). Jeder Test nennt den Zug der echten Sitzung, aus dem er stammt."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.services import data_gate, followup_math
from backend.services import memory_service as memory_module
from backend.tests.test_live_fixes import memory


# ----------------------------------------------------------------------
# rechenkette (d11/d12 am 30.10., t1031-07 am 31.10.)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question, parsed", [
    ("Und davon die Hälfte?", ("div", 2.0)),
    ("Und das mal drei?", ("mul", 3.0)),
    ("Und das plus 15?", ("add", 15.0)),
    ("Die Hälfte davon?", ("div", 2.0)),
    ("Und das Doppelte?", ("mul", 2.0)),
    ("Davon ein Viertel?", ("div", 4.0)),
    ("Und 10 Prozent davon?", ("pct", 10.0)),
    ("Minus 2,5?", ("sub", 2.5)),
    ("Und das geteilt durch vier?", ("div", 4.0)),
    ("Was ist das mal drei?", ("mul", 3.0)),
    ("Zehn mehr?", ("add", 10.0)),
    ("And that times three?", ("mul", 3.0)),
    ("What's half of that?", ("div", 2.0)),
])
def test_short_arithmetic_followups_are_recognised(question, parsed):
    assert followup_math.parse_question(question, english=question[0] in "AW") == parsed


@pytest.mark.parametrize("question", [
    "Was ist ein Viertel von 360?",              # steht für sich (Groq), keine Anschlussfrage
    "Mal sehen, was du sagst.",
    "Und dann?",
    "Und davon?",
    "Plus Größe?",
    "Wie alt ist er geworden?",
    "Erklär das genauer.",
    "Und das mal drei, aber bitte mit Rechenweg und einer Erklärung für Kinder?",   # zu lang
    "",
])
def test_everything_else_is_left_to_the_model(question):
    assert followup_math.parse_question(question) is None


@pytest.mark.parametrize("previous, value", [
    ("36.", 36.0),
    ("18.", 18.0),
    ("Ein Viertel von 360 ist 90.", 90.0),               # t1031-06 (Groq)
    ("15 % von 240 sind 36.", 36.0),
    ("17 × 23 = 391", 391.0),
    ("Das sind 36 Euro, also 15 Prozent.", 36.0),
    ("Die Zugspitze ist 2 962 Meter hoch.", 2962.0),
    ("Das macht 1.250,50 Euro.", 1250.5),
    ("Albert Einstein entwickelte die Relativitätstheorie.", None),      # keine Zahl
    ("Von 240 nimmst du 15 und 20.", None),                              # mehrere Zahlen, kein Ergebnis
    (" ".join(["Wort"] * 45) + " 36.", None),                           # lange Erklärung
])
def test_the_result_of_the_previous_answer(previous, value):
    assert followup_math.previous_result(previous) == value


def test_the_chains_of_the_real_session():
    """30.10. d12: „45.“ statt 54; 31.10. t1031-07: „75.“ statt 105."""
    assert followup_math.answer("Und davon die Hälfte?", "36.") == "36 geteilt durch 2 ist 18."
    assert followup_math.answer("Und das mal drei?", "36 geteilt durch 2 ist 18.") == "18 mal 3 ist 54."
    assert followup_math.answer("Und das plus 15?", "Ein Viertel von 360 ist 90.") == "90 plus 15 ist 105."
    assert followup_math.answer("Und das durch drei?", "10.") == "10 geteilt durch 3 ist etwa 3,33."
    assert followup_math.answer("Und 10 Prozent davon?", "250.") == "10 Prozent von 250 sind 25."
    assert followup_math.answer("And that times three?", "18.", english=True) == "18 times 3 is 54."
    assert followup_math.answer("Und das durch null?", "18.") is None
    assert followup_math.answer("Und das mal drei?", "Das weiß ich nicht.") is None


def _core_with_router():
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "45.", "source": "ollama-qwen2.5:7b"})
    return core


def _chat_calls(core, text):
    return [c for c in core.router.ask.call_args_list if c.args[1] == [{"role": "user", "content": text}]]


def test_the_core_computes_the_chain_without_asking_the_model():
    core = _core_with_router()
    core.memory.log_message("user", "Was sind 15 Prozent von 240?")
    core.memory.log_message("trinity", "36.")
    first = core.handle_user_text("Und davon die Hälfte?")
    assert first["text"] == "36 geteilt durch 2 ist 18." and first["source"] == "orchestrator"
    second = core.handle_user_text("Und das mal drei?")             # baut auf der eigenen Antwort auf
    assert second["text"] == "18 mal 3 ist 54."
    assert _chat_calls(core, "Und davon die Hälfte?") == [] and _chat_calls(core, "Und das mal drei?") == []
    assert core.memory.last_reply() == "18 mal 3 ist 54."


def test_without_a_clear_number_or_when_switched_off_the_model_answers():
    core = _core_with_router()
    core.memory.log_message("user", "Wer hat die Relativitätstheorie entwickelt?")
    core.memory.log_message("trinity", "Albert Einstein.")
    assert core.handle_user_text("Und das mal drei?")["text"] == "45."
    core.memory.log_message("user", "Was ist ein Viertel von 360?")
    core.memory.log_message("trinity", "90.")
    core.settings["response"] = {"followup_math": False}
    assert core.handle_user_text("Und das plus 15?")["text"] == "45."
    assert len(_chat_calls(core, "Und das plus 15?")) == 1


def test_last_reply_is_only_an_answer_that_ends_the_conversation(tmp_path):
    svc = memory(tmp_path)
    assert svc.last_reply() == ""
    svc.log_message("user", "Was ist 17 mal 23?")
    svc.log_message("trinity", "391.")
    assert svc.last_reply() == "391."
    svc.log_message("user", "Und das plus eins?")                     # die Frage ohne Antwort danach
    assert svc.last_reply() == ""


# ----------------------------------------------------------------------
# k04: Gesprächsanfang als wörtlicher Rückblick
# ----------------------------------------------------------------------
def test_asking_for_the_beginning_recalls_the_first_exchanges_word_for_word(tmp_path):
    """31.10. k04 (echt): „Worüber haben wir ganz am Anfang gesprochen?“ -> Themen aus Block J (Zug ~60)."""
    svc = memory(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "- Es ging um Laufen, Pasta und einen Wochenplan.", "source": "ollama-x"}
    for user, reply in (("Hallo Trinity!", "Hey!"), ("Wie geht's dir heute?", "Gut, danke."),
                        ("Erzähl mir einen kurzen Witz.", "Treffen sich zwei Jäger …"),
                        ("Was ist die Hauptstadt von Australien?", "Canberra."),
                        ("Wie hoch ist die Zugspitze?", "2962 Meter.")):
        svc.log_message("user", user)
        svc.log_message("trinity", reply)
    for i in range(12):
        svc.log_message("user", f"Was ist Frage {i}?\n📎 notizen.md (155 B)" if i == 0 else f"Was ist Frage {i}?")
        svc.log_message("trinity", f"Antwort {i}")
        svc.maybe_compress_session(model_router=router)
    context = svc.get_context("Worüber haben wir ganz am Anfang gesprochen?")["combined"]
    block = context.split(memory_module.OPENING_RECALL_HEADER, 1)[1].split("\n\n", 1)[0]
    assert block.strip().splitlines() == [
        "Nutzer: Wie geht's dir heute?", "Trinity: Gut, danke.",                       # ohne den Gruß
        "Nutzer: Erzähl mir einen kurzen Witz.", "Trinity: Treffen sich zwei Jäger …",
        "Nutzer: Was ist die Hauptstadt von Australien?", "Trinity: Canberra.",
    ]
    assert memory_module.RECALL_HEADER not in context
    assert memory_module.OPENING_RECALL_HEADER not in svc.get_context("Wie hoch ist der Watzmann?")["combined"]
    # die Stichwort-Suche („vorhin über …“) bleibt, wie sie war
    recall = svc.get_context("Was hatten wir vorhin über die Zugspitze gesagt?")["combined"]
    assert memory_module.RECALL_HEADER in recall and "Trinity: 2962 Meter." in recall


def test_a_short_conversation_needs_no_opening_recall(tmp_path):
    svc = memory(tmp_path)
    svc.log_message("user", "Wie geht's dir heute?")
    svc.log_message("trinity", "Gut.")
    context = svc.get_context("Worüber haben wir am Anfang gesprochen?")["combined"]
    assert memory_module.OPENING_RECALL_HEADER not in context and "Nutzer: Wie geht's dir heute?" in context


# ----------------------------------------------------------------------
# datei-als-nutzerinfo (Nachmessung 30.10., f01/m19)
# ----------------------------------------------------------------------
def _with_file_talk(svc):
    svc.log_message("user", "Am Samstag mache ich eine Radtour nach Bamberg.")
    svc.log_message("trinity", "Viel Spaß!")
    svc.log_message("user", "Wann und wo ist die Feier?\n📎 einladung.txt (200 B)")
    svc.log_message("trinity", "Am Samstag, 14. Juni, ab 15 Uhr in der Kleingartenanlage Am Mühlbach.")
    svc.log_message("user", "Was soll ich zur Feier mitbringen?")
    svc.log_message("trinity", "Einen Salat oder einen Kuchen.")
    return frozenset({"Was soll ich zur Feier mitbringen?", "Einen Salat oder einen Kuchen."})


def test_file_exchanges_are_labelled_in_the_context(tmp_path):
    """Nach der Datei nannte f01 die Einladung als Plan des Nutzers und verlegte die Radtour auf den 14. Juni."""
    svc = memory(tmp_path)
    follow_ups = _with_file_talk(svc)
    context = svc.get_context("Was weißt du über mich?", file_texts=follow_ups)["combined"]
    user, trinity = memory_module.FILE_TALK_USER_LABEL, memory_module.FILE_TALK_TRINITY_LABEL
    assert "Nutzer: Am Samstag mache ich eine Radtour nach Bamberg." in context and "Trinity: Viel Spaß!" in context
    assert f"{user}: Wann und wo ist die Feier?" in context                    # am Platzhalter erkannt
    assert f"{trinity}: Am Samstag, 14. Juni" in context                         # die Antwort direkt darauf
    assert f"{user}: Was soll ich zur Feier mitbringen?" in context              # Anschlussfrage über file_texts
    assert f"{trinity}: Einen Salat oder einen Kuchen." in context
    # ohne file_texts (z.B. nach einem Neustart) bleibt nur, was man am Text erkennt
    plain = svc.get_context("Was weißt du über mich?")["combined"]
    assert f"{trinity}: Am Samstag, 14. Juni" in plain and "Nutzer: Was soll ich zur Feier mitbringen?" in plain


def test_the_compression_sees_file_exchanges_as_such_and_keeps_no_notes_from_them(tmp_path):
    svc = memory(tmp_path)
    follow_ups = _with_file_talk(svc)
    svc.log_message("user", "Mein Neffe Jonas wird nächsten Dienstag acht Jahre alt.")
    svc.log_message("trinity", "Schön!")
    router = MagicMock()
    router.ask.return_value = {"text": "- Radtour, Einladung, Neffe", "source": "ollama-qwen2.5:7b"}
    assert svc.maybe_compress_session(model_router=router, file_texts=follow_ups | {"Mein Lieblingsessen ist Pizza."})
    prompt = router.ask.call_args.args[1][0]["content"]
    assert f"{memory_module.FILE_TALK_TRINITY_LABEL}: Einen Salat oder einen Kuchen." in prompt
    assert "keine Aussage über den Nutzer — schreib es als „Datei: …“" in prompt
    assert "Nutzer: Am Samstag mache ich eine Radtour nach Bamberg." in prompt
    summary = svc.get_context()["session_summary"]
    assert "- Am Samstag mache ich eine Radtour nach Bamberg." in summary          # Merkposten wie bisher


def test_a_conversation_without_files_keeps_the_old_compression_prompt(tmp_path):
    svc = memory(tmp_path)
    for i in range(2):
        svc.log_message("user", f"Was ist Frage {i}?")
        svc.log_message("trinity", f"Antwort {i}")
    router = MagicMock()
    router.ask.return_value = {"text": "- Fragen", "source": "ollama-qwen2.5:7b"}
    assert svc.maybe_compress_session(model_router=router) is True
    prompt = router.ask.call_args.args[1][0]["content"]
    assert "„Trinity sagte …“. Erfinde nichts." in prompt and "Datei" not in prompt


def test_the_core_passes_its_file_talk_to_the_memory():
    from backend.tests.test_main import make_core

    core = make_core()
    core._file_talk = ["Was kostet das Hotel?", "615 Euro."]
    core._earlier_file_talk.extend(["Was steht drin?\n📎 a.txt (5 B)", "Eine Liste."])
    core.router.ask = MagicMock(return_value={"text": "Gut.", "source": "ollama-qwen2.5:7b"})
    core.memory.get_context = MagicMock(wraps=core.memory.get_context)
    core._local_answer("Wie geht's dir?", "default")
    assert core.memory.get_context.call_args.kwargs["file_texts"] == frozenset(
        {"Was kostet das Hotel?", "615 Euro.", "Was steht drin?\n📎 a.txt (5 B)", "Eine Liste."})
    assert core.memory.get_context.call_args.kwargs["hide_file_talk"] is False


@pytest.mark.parametrize("question, about_me", [
    ("Was ist mein Lieblingsessen?", True),                       # n03 (Nachmessung 31.10.: „Pizza Hawaii“)
    ("Was weißt du über mich?", True),                            # f01 (Feier, Startgeld)
    ("Was habe ich am 14. Juni vor?", True),                      # n04
    ("Wie lautet mein Codewort für heute?", True),
    ("Worüber haben wir ganz am Anfang gesprochen?", False),      # Rückblick: alles von heute zählt
    ("Was hatten wir vorhin über meine Radtour gesagt?", False),
    ("Wie viele Kontinente gibt es?", False),
    ("Wie öffne ich den Task-Manager?", False),
])
def test_questions_about_the_user(question, about_me):
    assert memory_module.asks_about_the_user(question) is about_me


def test_questions_about_the_user_do_not_see_file_exchanges(tmp_path):
    """Nachmessung 31.10. (echt): die Beschriftung allein reichte dem 7B nicht."""
    svc = memory(tmp_path)
    follow_ups = _with_file_talk(svc)
    context = svc.get_context("Was habe ich am 14. Juni vor?", file_texts=follow_ups, hide_file_talk=True)["combined"]
    assert "Nutzer: Am Samstag mache ich eine Radtour nach Bamberg." in context and "Trinity: Viel Spaß!" in context
    assert "14. Juni" not in context and "Feier" not in context and memory_module.FILE_TALK_USER_LABEL not in context


def test_the_core_hides_file_talk_from_questions_about_the_user():
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Pizza.", "source": "ollama-qwen2.5:7b"})
    core.memory.get_context = MagicMock(wraps=core.memory.get_context)
    core._local_answer("Was ist mein Lieblingsessen?", "default")
    assert core.memory.get_context.call_args.kwargs["hide_file_talk"] is True


# ----------------------------------------------------------------------
# empfehlung-erfunden (d07, 30.10.)
# ----------------------------------------------------------------------
def test_the_groq_conversation_prompt_asks_for_known_works_only():
    german = data_gate.NEUTRAL_SYSTEM_PROMPTS[data_gate.CONVERSATION]
    assert "nur Werke, die du sicher kennst" in german and "lieber eins als mehrere" in german
    assert "only works you know for sure" in data_gate.NEUTRAL_CONVERSATION_EN
    assert german.endswith("Antworte in der Sprache, in der der Nutzer schreibt.")
