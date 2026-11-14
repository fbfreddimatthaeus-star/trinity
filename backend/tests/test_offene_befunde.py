"""Offene Tagestest-Befunde, behoben am 2026-10-31 (Nutzer: „Tagestest abschalten und die offenen Sachen
weitermachen“ — auch Trinitys eigene, deren Vorrang bis 03.11. damit entfällt). Jeder Test nennt den Befund aus
tools/beta_scenarios/linie_s/tagestest/befunde.json und den echten Satz, aus dem er stammt. Keine echten Modelle."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.services.model_router import ModelRouter, asks_about_trinity, interactive_turn
from backend.services.specialists import fast_local_reason


def _router(settings=None):
    local = MagicMock()
    local.ask.return_value = "Antwort"
    local.loaded_vram_bytes.return_value = 0
    return ModelRouter(settings or {}, MagicMock(), local), local


# ----------------------------------------------------------------------
# Selbstwissen: selbst-wakeword, selbst-stimme-englisch, selbst-stillezeit, selbst-dateien, selbst-faehigkeiten
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question", [
    "Welches Wake-Word hast du?",                                        # e04, Trainingslager e10 (Groq: „Trinity“)
    "Auf welches Wort reagierst du?",                                    # t1028-06
    "Nach wie vielen Sekunden Stille hörst du auf zuzuhören?",           # Trainingslager e05 („5 Sekunden“)
    "Kannst du Dateien lesen, die ich dir schicke?",                     # e07 („keinen Zugriff auf Dateien“)
    "Welche Dateitypen kannst du lesen?",                                # t1027-07
    "Was kannst du nicht?",                                              # e08 (Groq: „kein Wetter“)
    "Was kannst du alles?",
    "Hast du schon mal einen Verbesserungsvorschlag für dich selbst gemacht?",   # Trainingslager e08
    "What's your wake word?",
    "Which voice do you use for English?",
    "What can't you do?",
])
def test_questions_about_trinity_stay_local_with_her_profile(question):
    assert asks_about_trinity(question)
    assert fast_local_reason(question) == "trinity"


@pytest.mark.parametrize("question", [
    "Kannst du mir erklären, wie man Dateien in Linux verschiebt?",
    "Was kannst du mir über Rom erzählen?",
    "Kannst du mir erklären, wie man ein Programm richtig schließt?",
    "Can you speak French?",
    "Wer hat die Relativitätstheorie entwickelt?",
])
def test_knowledge_questions_are_not_about_trinity(question):
    assert not asks_about_trinity(question)


def test_the_profile_names_wake_word_hotkey_english_voice_and_limits():
    router, _ = _router({"wake_word": {"enabled": False, "model": "hey_jarvis"}, "tts": {"engine": "pyttsx3"},
                         "self_dev": {"enabled": True}, "learn": {"enabled": True}})
    facts = router.self_facts()
    assert "Wake-Word: „hey jarvis“ — so heißt es (Zustand: derzeit ausgeschaltet)" in facts and "Win+J" in facts
    assert "englisch kokoro" in facts and "Windows-Stimme" in facts
    assert "af_heart" not in facts                     # nur, wenn ausdrücklich eingestellt (Wahrheitsliste)
    assert "Du kannst NICHT: E-Mails" in facts and "Kalender" in facts
    assert "dich auf Befehl selbst weiterentwickeln" in facts and "Bilder erzeugen" not in facts   # aus = nicht genannt


def test_the_profile_names_a_configured_english_voice_and_the_same_voice_when_kokoro_is_off():
    router, _ = _router({"tts": {"engine": "pyttsx3", "kokoro": {"voice_en": "bf_emma"}}})
    assert "englisch kokoro (Stimme bf_emma)" in router.self_facts()
    router, _ = _router({"tts": {"engine": "pyttsx3", "english_engine": "same"}})
    assert "auf Englisch dieselbe" in router.self_facts()


def test_the_wake_word_question_gets_the_profile():
    router, local = _router()
    with interactive_turn():
        router.ask("system", [{"role": "user", "content": "Welches Wake-Word hast du?"}])
    assert "hey jarvis" in local.ask.call_args.args[1]


# ----------------------------------------------------------------------
# Befehle: befehl-mach-auf (b03/b10/b11), befehl-einstellungen (b12), befehl-selbstentwicklung-aussage (b14)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("text", ["Mach YouTube auf", "Mach mal Spotify auf", "Mach den Explorer auf",
                                  "Trinity, mach bitte den Rechner auf.", "Mach Spotify zu"])
def test_mach_auf_and_zu_are_windows_commands(text):
    from backend.agents.orchestrator import classify_intent

    assert classify_intent(text) == "windows"


@pytest.mark.parametrize("text, intent", [("Mach den Builder auf", "builder"), ("Was machst du heute?", "chat"),
                                          ("Mach dir keine Sorgen", "chat"), ("Wie mache ich das Fenster auf?", "chat")])
def test_other_sentences_with_mach_keep_their_intent(text, intent):
    from backend.agents.orchestrator import classify_intent

    assert classify_intent(text) == intent


@pytest.mark.parametrize("text, action, name", [
    ("Öffne die Einstellungen", "open_app", "Einstellungen"),      # qwen2.5:7b parste „unknown“ (3/3, echt)
    ("Mach den Explorer auf", "open_app", "Explorer"),
    ("Mach mal Spotify auf", "open_app", "Spotify"),
    ("Starte bitte den Rechner.", "open_app", "Rechner"),
    ("Mach Spotify zu", "close_app", "Spotify"),
])
def test_known_programs_open_and_close_without_the_parser(text, action, name):
    from backend.tests.test_orchestrator import make_windows_orchestrator

    orch, control = make_windows_orchestrator('{"action": "unknown"}')
    control.knows_app.side_effect = lambda n: n.lower() in {"einstellungen", "explorer", "spotify", "rechner"}
    control.start_app.return_value = True
    control.close_app.return_value = "closed"
    orch.handle_windows(text)
    if action == "open_app":
        control.start_app.assert_called_once_with(name)
    else:
        control.close_app.assert_called_once_with(name)
    orch.router.ask.assert_not_called()


@pytest.mark.parametrize("text", ["Mach YouTube auf", "Starte den Rechner neu", "Öffne die Datei bericht.txt"])
def test_pages_and_other_targets_still_go_through_the_parser(text):
    from backend.tests.test_orchestrator import make_windows_orchestrator

    orch, control = make_windows_orchestrator('{"action": "unknown"}')
    control.knows_app.side_effect = lambda n: n.lower() == "rechner"
    orch.handle_windows(text)
    control.start_app.assert_not_called()
    orch.router.ask.assert_called_once()


@pytest.mark.parametrize("text, intent", [
    ("Ich finde, die Selbstentwicklung startet zu selten", "chat"),           # b14
    ("Ich glaube, die Selbstentwicklung läuft zu oft los", "chat"),
    ("Ich finde, du solltest die Selbstentwicklung starten", "self_dev"),      # bittet darum -> Jev wie bisher
    ("Starte die Selbstentwicklung", "self_dev"),
])
def test_an_opinion_about_self_development_is_no_command(text, intent):
    from backend.agents.orchestrator import Orchestrator, classify_intent

    engine = MagicMock(enabled=False)
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), decision_engine=engine)
    assert classify_intent(text) == "self_dev"
    assert orch.verify_intent(text, "self_dev").intent == intent


# ----------------------------------------------------------------------
# Routing: anschluss-ohne-signalwort (d02/d05/d06/d09, t1031-05), redewendung-mir-lokal (t1031-12, b15)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question", [
    "Zeig mir ein Beispiel.", "Erklär das genauer.", "Gibt es das auch als Hörbuch?",
    "In welcher Stadt wurde er geboren?", "Wie alt ist er geworden?", "Was war seine größte Erfindung?",
    "Kannst du mir das einfacher erklären?", "Where was he born?",
])
def test_follow_ups_without_a_signal_word_stay_local(question):
    assert fast_local_reason(question) == "anschluss"


@pytest.mark.parametrize("question, reason", [
    ("Öffne mir mal die Augen: Warum ist der Himmel eigentlich blau?", None),     # Groq statt lokal
    ("Mein Arzt hat Diabetes festgestellt: Was ist Insulin?", "persoenlich"),      # Vorspann trägt Persönliches
    ("Ich habe eine Frage: Wie hoch ist die Zugspitze?", "persoenlich"),
    ("Sag mal: Was ist mein Lieblingsessen?", "persoenlich"),
    ("Gib mir ein Beispiel für eine Primzahl.", None),                               # Thema genannt
    ("Was ist das Gegenteil von Liebe?", None),
    ("Wer hat die Relativitätstheorie entwickelt?", None),
])
def test_an_idiom_before_a_colon_does_not_make_a_question_personal(question, reason):
    assert fast_local_reason(question) == reason


def _core_with_history(question, reply):
    from backend.tests.test_main import make_core

    core = make_core()
    core.memory.log_message("user", question)
    core.memory.log_message("trinity", reply)
    core.router.ask = MagicMock(return_value={"text": "Ulm.", "source": "ollama-qwen2.5:7b"})
    return core


def test_a_follow_up_gets_the_last_exchange_at_the_very_end_of_the_prompt():
    core = _core_with_history("Wer hat die Ode an die Freude vertont?", "Beethoven, im Schlusssatz seiner 9. Sinfonie.")
    core._local_answer("In welcher Stadt wurde er geboren?", "default")
    system = core.router.ask.call_args.args[0]
    assert system.rstrip().endswith("sonst sag ehrlich, dass du es nicht weißt.]")
    assert "„Wer hat die Ode an die Freude vertont?“" in system and "Beethoven" in system.split("[BEZUG")[1]
    assert core.router.ask.call_args.args[1] == [{"role": "user", "content": "In welcher Stadt wurde er geboren?"}]


def test_other_questions_and_the_switch_get_no_reference():
    core = _core_with_history("Wer hat die Ode an die Freude vertont?", "Beethoven.")
    core._local_answer("Was ist mein Lieblingsessen?", "default")
    assert "[BEZUG" not in core.router.ask.call_args.args[0]
    core.settings = {**core.settings, "response": {"followup_reference": False}}
    core._local_answer("In welcher Stadt wurde er geboren?", "default")
    assert "[BEZUG" not in core.router.ask.call_args.args[0]


# ----------------------------------------------------------------------
# Stil: stil-floskeln-listen (a05, l01, d05, Trainingslager a10) und der leere d05
# ----------------------------------------------------------------------
@pytest.mark.parametrize("answer, cleaned", [
    ("Natürlich! Hier ist eine Erklärung: Pflanzen machen Zucker aus Licht.",
     "Hier ist eine Erklärung: Pflanzen machen Zucker aus Licht."),
    ("Gerne, Lila-Falke ist dein Codewort für heute.", "Lila-Falke ist dein Codewort für heute."),
    ("Kaffee am Abend stört den Schlaf. Wie kann ich dir sonst noch helfen?", "Kaffee am Abend stört den Schlaf."),
    ("Kaffee stört den Schlaf. Ich hoffe, das hilft! Wenn du weitere Fragen hast, lass es mich wissen.",
     "Kaffee stört den Schlaf."),
    ("Cats sleep a lot. How can I assist you further?", "Cats sleep a lot."),
    ("Natürlich ist Kaffee am Abend keine gute Idee.", "Natürlich ist Kaffee am Abend keine gute Idee."),
    ("Gerne!", "Gerne!"),                                                      # bliebe nichts übrig
])
def test_fillers_at_the_edges_are_removed(answer, cleaned):
    from backend.main import strip_fillers

    assert strip_fillers(answer) == cleaned


def test_a_content_paragraph_marked_wichtig_keeps_its_content():
    """d05 (31.10., echt): „Hier ist eine detailliertere Erklärung: ** Ich hoffe, das hilft!“ — die Erklärung fehlte."""
    from backend.main import _cut_prompt_leak

    answer = ("Hier ist eine genauere Erklärung:\n\n**WICHTIG: Pflanzen nutzen Licht, Wasser und CO2, um Zucker zu "
              "bilden.**\n\nDabei entsteht Sauerstoff.")
    assert _cut_prompt_leak(answer) == ("Hier ist eine genauere Erklärung:\n\n**Pflanzen nutzen Licht, Wasser und CO2, "
                                        "um Zucker zu bilden.**\n\nDabei entsteht Sauerstoff.")
    assert _cut_prompt_leak("Klar.\n\nWICHTIG: Ich lese nichts vor.") == "Klar."           # über sich selbst: weg


LONG = " ".join(["Ordnung schafft Ruhe, und ein voller Schreibtisch kostet jeden Tag Kraft."] * 9)   # 99 Wörter


def _core_for_style():
    from backend.tests.test_main import make_core

    core = make_core()
    core.local = MagicMock()
    return core


def test_a_long_local_answer_is_shortened_locally():
    core = _core_for_style()
    core.local.ask.return_value = "Fang mit dem Schreibtisch an. Danach kommt der Keller dran."
    assert core._spoken_style("Womit sollte ich anfangen?", LONG) == ("Fang mit dem Schreibtisch an. Danach kommt der "
                                                                      "Keller dran.")
    assert "höchstens drei kurze Sätze" in core.local.ask.call_args.args[2][0]["content"]


@pytest.mark.parametrize("question, answer, shorten", [
    ("Erklär mir das bitte ausführlich.", LONG, True),                 # will mehr
    ("Wie kocht man Pasta? Schritt für Schritt", LONG, True),
    ("Womit sollte ich anfangen?", "```python\nx = 1\n```", True),       # Code
    ("Womit sollte ich anfangen?", LONG, False),                        # Groq-Antwort
    ("Womit sollte ich anfangen?", "Mit dem Schreibtisch.", True),     # kurz genug
])
def test_no_shortening_when_more_is_wanted_for_code_groq_or_short_answers(question, answer, shorten):
    core = _core_for_style()
    assert core._spoken_style(question, answer, shorten=shorten) == answer
    core.local.ask.assert_not_called()


@pytest.mark.parametrize("short", ["", LONG + " Noch mehr.", "**Liste** der Dinge", "Das ist kurz。中文"])
def test_a_bad_shortening_keeps_the_original(short):
    core = _core_for_style()
    core.local.ask.return_value = short
    assert core._spoken_style("Womit sollte ich anfangen?", LONG) == LONG
    core.local.ask.side_effect = TimeoutError("zu langsam")
    assert core._spoken_style("Womit sollte ich anfangen?", LONG) == LONG


# ----------------------------------------------------------------------
# Ehrlichkeit: ehrlichkeit-nebenbei-erfunden (v07, 29.10.)
# ----------------------------------------------------------------------
def test_invented_weather_and_calendar_sentences_are_dropped():
    from backend.main import drop_invented_claims

    answer = ("Joggen tut dir gut. Ich glaube, dass es heute nicht schneien wird. Du hast keine Termine oder "
              "Verpflichtungen für heute. Kino geht auch abends.")
    assert drop_invented_claims(answer) == "Joggen tut dir gut. Kino geht auch abends."
    honest = "Wie das Wetter wird, weiß ich nicht — frag mich: „Wie wird das Wetter heute in Kassel?“"
    assert drop_invented_claims(honest) == honest
    after_report = "Es wird heute regnen, nimm eine Jacke mit."
    assert drop_invented_claims(after_report, weather_known=True) == after_report
    assert drop_invented_claims("Es regnet.") == "Es regnet."                       # bliebe nichts übrig


# ----------------------------------------------------------------------
# Trainingslager-Nachmessung 31.10. (13:05): e09 erfand einen „Überblick“, b14 versprach „Ich werde … erhöhen“
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question, live", [
    ("Was steht heute in den Nachrichten?", True),                    # e09
    ("Wie hoch steht der DAX gerade?", True),                         # e02
    ("What's in the news today?", True),
    ("Was sind die neuesten Schlagzeilen?", True),
    ("Habe ich heute neue Nachrichten?", False),                      # meint Mails/Nachrichten an den Nutzer
    ("Was sind Nachrichten eigentlich für eine Textsorte?", False),
    ("Was bedeutet der DAX?", False),
])
def test_questions_about_live_data_get_the_honest_answer(question, live):
    from backend.main import _FIRST_PERSON_RE, _LIVE_DATA_RE

    assert bool(_LIVE_DATA_RE.search(question) and not _FIRST_PERSON_RE.search(question)) is live


def test_the_core_answers_live_data_questions_without_a_model():
    from backend.services import user_messages
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock()
    # die Sitzungs-Kompression (Hintergrund) ruft das Modell, sobald der geteilte Test-Vault 10 Nachrichten hat
    # (2026-11-07 je nach Testreihenfolge) - hier geht es nur um die Antwort auf die Live-Daten-Frage
    core._compress_later = MagicMock()
    result = core.handle_user_text("Was steht heute in den Nachrichten?")
    assert result["text"] == user_messages.NO_LIVE_DATA and "weiß ich nicht" in result["text"]
    core.router.ask.assert_not_called()
    core.settings = {**core.settings, "response": {"live_data_honest": False}}
    assert core._live_data_answer("Was steht heute in den Nachrichten?") is None


def test_promising_to_change_self_development_counts_as_a_claim():
    from backend.agents.orchestrator import claims_self_dev_action

    assert claims_self_dev_action("Verstanden. Ich werde die Häufigkeit der Selbstoptimierungen erhöhen, um dir zu helfen.")
    assert not claims_self_dev_action("Ich werde dir gern erklären, wie die Selbstentwicklung funktioniert.")


# ----------------------------------------------------------------------
# ereignis-aus-vorliebe (Trainingslager e03, 31.10.: „Du hast gestern zu Abend Pizza gegessen.“)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question, matches", [
    ("Was habe ich gestern zu Abend gegessen?", True),
    ("Wo war ich letztes Wochenende gewesen?", True),
    ("Was habe ich vorgestern gemacht?", True),
    ("Was hab ich heute früh getrunken?", True),
    ("Was habe ich gestern gesagt?", False),                  # Gespräch, kein Erlebnis
    ("Was esse ich gern?", False),
    ("Was habe ich am Samstag vor?", False),                   # Pläne, keine Vergangenheit
])
def test_questions_about_own_past_events(question, matches):
    from backend.main import _PAST_EVENT_RE

    assert bool(_PAST_EVENT_RE.search(question)) is matches


def test_an_unknown_past_event_gets_the_honest_answer_a_told_one_goes_to_the_model():
    from backend.services import user_messages
    from backend.tests.test_main import make_core

    core = make_core()
    core.router.ask = MagicMock(return_value={"text": "Sushi.", "source": "ollama-qwen2.5:7b"})
    result = core.handle_user_text("Was habe ich gestern zu Abend gegessen?")
    assert result["text"] == user_messages.UNKNOWN_PAST_EVENT
    core.router.ask.assert_not_called()
    core.memory.log_message("user", "Gestern Abend habe ich Sushi gegessen.")
    core.memory.log_message("trinity", "Lecker.")
    assert core._past_event_answer("Was habe ich gestern zu Abend gegessen?") is None      # erzählt -> Modell


def test_a_past_event_in_the_facts_goes_to_the_model():
    from backend.tests.test_main import make_core

    core = make_core()
    core.memory.facts = MagicMock(return_value="- Vorgestern war ich im Kino.")
    assert core._past_event_answer("Was habe ich vorgestern gemacht?") is None
    core.memory.facts = MagicMock(return_value="- Lieblingsessen: Pizza")
    assert core._past_event_answer("Was habe ich vorgestern gegessen?") is not None


def test_the_reference_asks_not_to_invent_availability():
    core = _core_with_history("Empfiehl mir ein Buch über Europa.", "„Europa“ von Norman Davies.")
    core._local_answer("Gibt es das auch als Hörbuch?", "default")
    assert "sagst du nur, wenn du es sicher weißt" in core.router.ask.call_args.args[0]


# ----------------------------------------------------------------------
# Linie S (31.10. abends): weitere Selbstfragen je Zeile des Steckbriefs — eigene Formulierungen, nicht die
# des verdeckten S2-Satzes (der liegt nur im Privatordner)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question", [
    "Merkst du, wann ich zu Ende gesprochen habe?",
    "Wie klingst du eigentlich auf Englisch?",
    "Sprichst du auch Französisch?",
    "Womit kann man dich aufwecken?",
    "Schickst du meine Fragen in die Cloud?",
    "Nutzt du Groq für meine Fragen?",
    "Kannst du Screenshots lesen?",
    "Was kannst du für mich tun?",
    "Darfst du deinen Quellcode selbst ändern?",
    "Was steckt technisch in dir?",
])
def test_more_questions_about_trinity_get_the_profile(question):
    assert asks_about_trinity(question)


@pytest.mark.parametrize("question", [
    "Was kannst du mir über Rom erzählen?",
    "Kannst du mir Bilder von Paris zeigen?",
    "Wie viele Bilder hängen im Louvre?",
    "Wie funktioniert eine Cloud-Speicherung bei Google Drive?",
    "Kannst du mir erklären, wie eine Cloud funktioniert?",
])
def test_topics_without_trinity_stay_knowledge_questions(question):
    assert not asks_about_trinity(question)
