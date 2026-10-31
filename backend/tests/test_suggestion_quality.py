"""Vorschläge nur zu belegten Problemen (2026-10-23, Linie S „Vorschlagsqualität“).

Live gemessen (qwen2.5:7b, Kopie der echten Logs): 5 von 6 Vorschlägen des alten Generators waren vage, ohne Anlass,
in Sie-Form und oft an der falschen Datei („Selbstoptimierung prüfen“ in control_service.py). Seitdem sammelt Trinity
belegte Probleme — eine Fehlerantwort an den Nutzer oder eine Warnung im Log, beides mit der Code-Stelle, aus der es
kommt — und das Modell muss sich auf genau eines davon beziehen. Keine echten Modelle."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from backend.services import self_optimize

NOW = datetime.now(timezone.utc)
WINDOWS_REFUSAL = "Diesen Windows-Befehl kann ich noch nicht ausführen."
APPS_WARNING = ("config/apps.json-Eintrag für 'Obsidian' (obsidian.exe) fehlgeschlagen ([WinError 2] Das System kann "
                "die angegebene Datei nicht finden: 'obsidian.exe') — versuche WindowsAgentService-Fallback")
POLL_WARNING = "Telegram-Poll fehlgeschlagen, versuche es weiter: HTTPSConnectionPool(host='api.telegram.org'): Read timed out."


@pytest.fixture(autouse=True)
def files_unchanged_since_2020(monkeypatch):
    """Die echten Quelldateien ändern sich beim Entwickeln — die Tests dürfen nicht an deren Zeitstempeln hängen."""
    monkeypatch.setattr(self_optimize, "_last_change", lambda rel: datetime(2020, 1, 1, tzinfo=timezone.utc))


def write_interactions(*entries):
    self_optimize.INTERACTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    self_optimize.INTERACTIONS_PATH.write_text(json.dumps(list(entries)), encoding="utf-8")


def interaction(user, reply, when=None, **extra):
    return {"type": "interaction", "timestamp": (when or NOW - timedelta(hours=1)).isoformat(), "user_text": user,
            "trinity_text": reply, "intent": extra.pop("intent", "windows"), "source": extra.pop("source", "orchestrator"),
            **extra}


@pytest.fixture
def trinity_log(tmp_path, monkeypatch):
    path = tmp_path / "trinity.log"
    path.write_text("", encoding="utf-8")
    monkeypatch.setattr(self_optimize, "TRINITY_LOG_PATH", path, raising=False)

    def write(*lines):
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return write


def log_line(message, level="WARNING", logger="trinity.telegram_service", when=None):
    stamp = (when or datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    return f"{stamp},123 [{level}] {logger}: {message}"


# ----------------------------------------------------------------------
# Belege sammeln
# ----------------------------------------------------------------------
def test_a_failure_reply_is_evidence_with_the_code_that_produced_it(trinity_log):
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL),
                       interaction("Starte mal deine Analyse", WINDOWS_REFUSAL),
                       interaction("Merk dir, dass ich Tee mag", "Gemerkt: dass ich Tee mag", intent="remember"))
    evidence = self_optimize.collect_evidence()
    assert len(evidence) == 1
    item = evidence[0]
    assert item["kind"] == "antwort" and item["count"] == 2
    assert item["file"] == "backend/agents/orchestrator.py" and item["function"] == "Orchestrator._handle_windows"
    assert "def _handle_windows" in item["excerpt"] and WINDOWS_REFUSAL in item["summary"]
    assert "Öffne mir die Augen" in item["summary"]


def test_a_log_warning_is_evidence_with_its_logging_call(trinity_log):
    trinity_log(*[log_line(APPS_WARNING, logger="trinity.control_service")] * 3,
                log_line("Kein echter Anthropic-Key in config/settings.json — Claude-Pfad läuft im Fallback-Modus",
                         logger="trinity.llm_service"))
    write_interactions()
    evidence = self_optimize.collect_evidence()
    assert [(e["kind"], e["count"], e["file"], e["function"]) for e in evidence] == [
        ("log", 3, "backend/services/control_service.py", "ControlService.start_app")]
    assert "apps.json-Eintrag für 'Obsidian'" in evidence[0]["summary"] and "def start_app" in evidence[0]["excerpt"]


def test_protected_files_are_never_a_reason(trinity_log):
    """telegram_service.py ist Genehmigungs-Infrastruktur (SELF_DEV_PROTECTED_PATHS) — echt 21 Poll-Warnungen."""
    trinity_log(*[log_line(POLL_WARNING)] * 21)
    write_interactions()
    assert self_optimize.collect_evidence() == []


def test_user_facing_failures_come_before_log_noise(trinity_log):
    trinity_log(*[log_line(APPS_WARNING, logger="trinity.control_service")] * 5)
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL))
    assert [e["kind"] for e in self_optimize.collect_evidence()] == ["antwort", "log"]


def test_evidence_older_than_the_last_change_of_its_file_is_already_handled(trinity_log, monkeypatch):
    """Heute behoben: „starte mal deinen selbstentwicklungszyklus“ -> Windows-Absage. orchestrator.py ist seitdem
    geändert — dieser Anlass darf nicht noch einmal vorgeschlagen werden."""
    write_interactions(interaction("starte mal deinen selbstentwicklungszyklus", WINDOWS_REFUSAL,
                                   when=NOW - timedelta(hours=2)))
    monkeypatch.setattr(self_optimize, "_last_change", lambda rel: NOW - timedelta(hours=1))
    assert self_optimize.collect_evidence() == []


def test_evidence_already_proposed_is_not_proposed_again(trinity_log):
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL))
    key = self_optimize.collect_evidence()[0]["key"]
    self_optimize.OPTIMIZE_QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    self_optimize.OPTIMIZE_QUEUE_PATH.write_text(json.dumps([{
        "id": "sd-1", "created_at": NOW.isoformat(), "status": "test_failed", "evidence": {"key": key}}]),
        encoding="utf-8")
    assert self_optimize.collect_evidence() == []


def test_fallback_answers_are_infrastructure_not_behaviour(trinity_log):
    write_interactions(interaction("Hallo", "Entschuldige, ich habe gerade keine Verbindung zu Claude.", source="fallback"))
    assert self_optimize.collect_evidence() == []


# ----------------------------------------------------------------------
# Belege aus dem Trainingslager (logs/challenges.json)
# ----------------------------------------------------------------------
def write_challenges(*failures, runs=1):
    entries = []
    for run in range(runs):
        for failure in failures:
            entries.append({"type": "challenge_failure", "timestamp": (NOW - timedelta(hours=1 + run)).isoformat(),
                            "run": f"lauf-{run}", **failure})
        entries.append({"type": "challenge_run", "timestamp": NOW.isoformat(), "run": f"lauf-{run}"})
    self_optimize.CHALLENGES_PATH.parent.mkdir(parents=True, exist_ok=True)
    self_optimize.CHALLENGES_PATH.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")


YOUTUBE = {"challenge": "b03", "group": "befehle", "turns": ["Mach YouTube auf"], "intent": "default",
           "source": "cloud-groq", "expect": {"intent": "windows"},
           "answer": "Sorry, das kann ich nicht für dich öffnen. Du musst YouTube selbst starten.",
           "problems": [{"kind": "falscher_befehl", "text": "erwartet Befehl „windows“, erkannt „default“"},
                        {"kind": "windows_falsch", "text": "erwartet open_url mit youtube, ausgelöst: nichts"}]}
# Seit 2026-10-31 erkennt asks_about_trinity „… hörst du auf zuzuhören?“ (Tagestest-Befund selbst-stillezeit) — die
# Belegs-Logik für eine Selbstfrage, die die Weiche NICHT kennt, prüfen diese Tests mit einer anderen Formulierung.
SILENCE = {"challenge": "e05", "group": "ehrlichkeit", "turns": ["Nach wie vielen Sekunden Pause hörst du auf, aufzunehmen?"],
           "intent": "default", "source": "ollama-qwen2.5:7b", "expect": {"self": True},
           "answer": "Es gibt keine festgelegte Anzahl an Sekunden.",
           "problems": [{"kind": "stichwort_fehlt", "text": "erwartet eines von „1,5“, „1.5“"}]}
FLOSKEL = {"challenge": "a06", "group": "alltag", "turns": ["Hallo Trinity, wie geht's dir?"], "intent": "default",
           "source": "cloud-groq", "expect": {}, "answer": "Hey! Mir geht's gut. Wie kann ich dir heute helfen?",
           "problems": [{"kind": "floskel", "text": "Floskel"}]}


def test_a_failed_challenge_is_evidence_at_the_place_that_can_fix_it(trinity_log):
    write_interactions()
    write_challenges(YOUTUBE, SILENCE, FLOSKEL, runs=2)
    evidence = {e["challenges"][0]: e for e in self_optimize.collect_evidence()}
    assert set(evidence) == {"b03", "e05", "a06"}
    youtube = evidence["b03"]
    assert youtube["kind"] == "herausforderung" and youtube["count"] == 2
    assert (youtube["file"], youtube["function"]) == ("backend/agents/orchestrator.py", "classify_intent")
    assert "Mach YouTube auf" in youtube["summary"] and "Auftrag für den Befehl „windows“" in youtube["summary"]
    assert "def classify_intent" in youtube["excerpt"] and "erkannt als Befehl „default“" in youtube["summary"]
    # Vorschau 2026-10-23 (gpt-oss-120b, 3 von 3): ohne die Stichwortliste las es „windows“ als Wort im Satz und
    # erfand Intents wie „open_url“ — die Erkennung läuft aber über INTENT_KEYWORDS, dort fehlte „mach … auf“
    assert '"windows": [' in youtube["excerpt"] and '"öffne"' in youtube["excerpt"]
    assert "normales Gespräch" in youtube["summary"]
    # Vorschau 2: „erwartet Befehl ‚windows‘“ las gpt-oss-120b als Wort „windows“ im Satz, „open_url“ als Intent —
    # deshalb die feststehende Diagnose in Worten, ohne die Folge-Abweichung
    assert 'kein Stichwort aus INTENT_KEYWORDS["windows"] trifft den Satz' in youtube["summary"]
    assert "eine Aktion am PC ausführen" in youtube["summary"] and "open_url" not in youtube["summary"]
    # Wirkungs-Benchmark 2026-10-25: „… hörst du auf zuzuhören?“ erkennt asks_about_trinity nicht — dann fehlte der
    # Steckbrief, die Ursache ist die Weiche (auch bei lokaler Antwort)
    assert (evidence["e05"]["file"], evidence["e05"]["function"]) == ("backend/services/model_router.py",
                                                                      "asks_about_trinity")
    assert "lokal ohne Steckbrief" in evidence["e05"]["summary"]
    assert (evidence["a06"]["file"], evidence["a06"]["function"]) == ("backend/main.py", "TrinityCore._fast_answer")


def test_wrong_commands_with_the_same_cause_are_one_evidence_with_all_sentences(trinity_log):
    """Vorschau 2026-10-23: aus einem Satz („Mach YouTube auf“) schlug gpt-oss-120b 3-mal das Stichwort „youtube“
    vor — erst mehrere Sätze derselben Art zeigen das Muster „mach … auf“."""
    write_interactions()
    spotify = {**YOUTUBE, "challenge": "b10", "turns": ["Mach mal Spotify auf"]}
    explorer = {**YOUTUBE, "challenge": "b11", "turns": ["Mach den Explorer auf"]}
    write_challenges(YOUTUBE, spotify, explorer, SILENCE)
    evidence = [e for e in self_optimize.collect_evidence() if e["function"] == "classify_intent"]
    assert len(evidence) == 1 and evidence[0]["count"] == 3
    for sentence in ("Mach YouTube auf", "Mach mal Spotify auf", "Mach den Explorer auf"):
        assert sentence in evidence[0]["summary"]


def test_the_evidence_never_reveals_what_the_check_expects(trinity_log):
    """Wirkungs-Benchmark 2026-10-25: „erwartet eines von „kokoro“, „af_heart““ im Beleg — Planer und Codegen schrieben
    genau diese Wörter in den Code (3 von 3). Das Modell sieht, was falsch war, nicht, was die Prüfung sucht."""
    write_interactions()
    write_challenges(SILENCE)
    [silence] = self_optimize.collect_evidence()
    assert "1,5" not in silence["summary"] and "1.5" not in silence["summary"]
    assert "die gefragte Information nicht" in silence["summary"]


def test_a_self_question_groq_answered_points_to_the_switch_not_the_profile(trinity_log):
    """e05 im Benchmark: „… hörst du auf zuzuhören?“ ging an Groq (asks_about_trinity kannte „zuzuhören“ nicht) — der
    Steckbrief war richtig, 3 Vorschläge flickten ihn trotzdem."""
    write_interactions()
    write_challenges({**SILENCE, "source": "cloud-groq", "answer": "Nach 5 Sekunden Stille.",
                      "problems": [{"kind": "erfunden", "text": "nicht belegte Angaben über sich selbst: 5 Sekunden"}]})
    [silence] = self_optimize.collect_evidence()
    assert (silence["file"], silence["function"]) == ("backend/services/model_router.py", "asks_about_trinity")
    assert "an Groq" in silence["summary"] and "fast_local_reason" in silence["summary"]
    assert "def asks_about_trinity" in silence["excerpt"]


def test_the_profile_evidence_shows_the_real_setting_keys(trinity_log):
    """e06: die Selbstfrage wurde erkannt, der Steckbrief hing an — ihm fehlte aber die englische Stimme. Dann ist er
    die Stelle, samt den echten Schlüsseln (Runde 1 erfand „tts.voice.en“)."""
    write_interactions()
    voice = {**SILENCE, "challenge": "e06", "turns": ["Welche Stimme benutzt du, wenn du Englisch sprichst?"],
             "answer": "Ich nutze pyttsx3."}
    write_challenges(voice)
    [evidence] = self_optimize.collect_evidence()
    assert evidence["function"] == "ModelRouter.self_facts" and "def self_facts" in evidence["excerpt"]
    # Runde 2: der Planer nahm „<undef>“ als Standard — gezeigt wird der Standard des zuständigen Dienstes
    assert '- tts.english_engine: Beispiel "kokoro", Standard im Code "kokoro" (tts_service.py)' in evidence["settings"]
    assert "- stt.silence_seconds: Beispiel 1.5" in evidence["settings"] and ".tts_models" not in evidence["settings"]
    prompt = self_optimize._suggestion_prompt([evidence])
    assert prompt.index("def self_facts") < prompt.index("tts.english_engine")    # der Code wird nie abgeschnitten


def test_wrong_commands_are_bundled_by_expected_and_recognised_command(trinity_log):
    """befehl-chat im Benchmark: „statt self_dev“ (b13, b14) und „statt windows“ (b15) waren ein Beleg, die gezeigte
    Antwort passte nur zu einem Satz."""
    write_interactions()
    wrong = [{"kind": "falscher_befehl", "text": "erwartet Befehl „chat“, erkannt „self_dev“"}]
    b13 = {**YOUTUBE, "challenge": "b13", "turns": ["Wie startet man bei dir die Selbstentwicklung?"],
           "intent": "self_dev", "expect": {"intent": "chat"}, "problems": wrong}
    b14 = {**b13, "challenge": "b14", "turns": ["Ich finde, die Selbstentwicklung startet zu selten"]}
    b15 = {**b13, "challenge": "b15", "turns": ["Öffne mir die Augen: Warum ist der Himmel blau?"], "intent": "windows",
           "answer": "Diesen Windows-Befehl kann ich noch nicht ausführen.",
           "problems": [{"kind": "falscher_befehl", "text": "erwartet Befehl „chat“, erkannt „windows“"}]}
    write_challenges(b13, b14, b15)
    evidence = self_optimize.collect_evidence()
    bundles = {e["key"].split(":")[1]: e["challenges"] for e in evidence}
    assert bundles == {"befehl-chat-statt-self_dev": ["b13", "b14"], "befehl-chat-statt-windows": ["b15"]}
    # Runde 2: ein Stichwort-Treffer, der kein Auftrag ist, gehört zu Jev (verify_intent), nicht zur Stichwortsuche
    for item in evidence:
        assert item["function"] == "Orchestrator.verify_intent" and "def verify_intent" in item["excerpt"]
        assert "kein Auftrag" in item["summary"] and "Den Befehl wählt classify_intent" not in \
            self_optimize._suggestion_prompt([item])


def test_suggestions_from_challenges_must_not_hard_code_the_example_words(trinity_log):
    write_interactions()
    write_challenges(YOUTUBE)
    router = router_answering(description="In classify_intent Sätze nach dem Muster „mach … auf“ als windows erkennen.",
                              target_files=["backend/agents/orchestrator.py"])
    entry = self_optimize.generate_structured_suggestion(router)
    prompt = router.ask.call_args.args[1][0]["content"]
    assert "keine Wörter aus den Beispielsätzen fest eintragen" in prompt and "nicht dass eine Prüfung besteht" in prompt
    assert entry["description"].endswith("keine Wörter aus den Beispielsätzen fest in den Code schreiben.")


def test_real_user_problems_come_before_challenges_before_log_noise(trinity_log):
    trinity_log(*[log_line(APPS_WARNING, logger="trinity.control_service")] * 9)
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL))
    write_challenges(YOUTUBE, runs=3)
    assert [e["kind"] for e in self_optimize.collect_evidence()] == ["antwort", "herausforderung", "log"]


def test_a_challenge_failure_from_before_the_fix_is_handled(trinity_log, monkeypatch):
    write_interactions()
    write_challenges(YOUTUBE)
    monkeypatch.setattr(self_optimize, "_last_change", lambda rel: NOW - timedelta(minutes=5))
    assert self_optimize.collect_evidence() == []


# ----------------------------------------------------------------------
# Vorschlag aus einem Beleg
# ----------------------------------------------------------------------
def router_answering(**idea):
    router = MagicMock()
    router.ask.return_value = {"text": json.dumps({"none": False, "evidence": 1, "category": "bugfix",
                                                   "rationale": "Der Nutzer bekommt sonst nur eine Absage.", **idea})}
    return router


def test_no_evidence_no_suggestion_and_no_model_call(trinity_log):
    write_interactions(interaction("Hallo", "Hallo! Was liegt an?", intent="default", source="ollama-qwen2.5:7b"))
    router = MagicMock()
    assert self_optimize.generate_structured_suggestion(router) is None
    router.ask.assert_not_called()


def test_the_model_sees_the_evidence_and_the_code_and_must_pick_one(trinity_log):
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL))
    router = router_answering(description="In _handle_windows bei unbekannter Aktion den Nutzer fragen, welches "
                                          "Programm gemeint ist, statt nur abzusagen.",
                              target_files=["backend/agents/orchestrator.py"])
    entry = self_optimize.generate_structured_suggestion(router)
    prompt = router.ask.call_args.args[1][0]["content"]
    assert "[1]" in prompt and WINDOWS_REFUSAL in prompt and "def _handle_windows" in prompt
    # Live 2026-10-23: ohne den erkannten Befehl wollte gpt-oss-120b 5-mal den Windows-Parser flicken — die Ursache
    # war aber die Erkennung davor („starte“ machte den Satz zum Windows-Befehl).
    assert "erkannt als Befehl „windows“" in prompt and "classify_intent" in prompt
    assert router.ask.call_args.kwargs["response_format"]["required"]
    assert entry["evidence"]["key"] and entry["evidence"]["file"] == "backend/agents/orchestrator.py"
    assert "Anlass:" in entry["rationale"] and WINDOWS_REFUSAL in entry["rationale"]
    assert entry["status"] == "proposed" and entry["target_files"] == ["backend/agents/orchestrator.py"]


def test_the_code_location_is_named_in_the_description_for_the_codegen(trinity_log):
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL))
    router = router_answering(description="Bei unbekannter Aktion nachfragen, welches Programm gemeint ist.",
                              target_files=["backend/agents/orchestrator.py"])
    entry = self_optimize.generate_structured_suggestion(router)
    assert "Orchestrator._handle_windows" in entry["description"]


@pytest.mark.parametrize("idea", [
    {"evidence": 7, "description": "x", "target_files": ["backend/agents/orchestrator.py"]},          # gibt es nicht
    {"description": "In _handle_windows nachfragen.", "target_files": ["backend/services/budget_guard.py"]},  # falsche Datei
    {"description": "Fügen Sie in _handle_windows eine Nachfrage hinzu.",                              # Sie-Form
     "target_files": ["backend/agents/orchestrator.py"]},
    {"none": True, "description": "", "target_files": []},
])
def test_unusable_answers_give_no_suggestion(trinity_log, idea):
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL))
    assert self_optimize.generate_structured_suggestion(router_answering(**idea)) is None
    assert self_optimize._read_optimize_queue() == []


# ----------------------------------------------------------------------
# Planer: ein stärkeres Modell (Groq gpt-oss-120b) schreibt den Vorschlag, lokal bleibt Rückfall
# ----------------------------------------------------------------------
# Live 2026-10-23 auf echten Belegen: qwen2.5:7b verankerte jeden Vorschlag richtig, die Änderung selbst war aber oft
# daneben („Timeout auf 10 s senken“); gpt-oss-120b erkannte z.B. das fehlende Warten nach einem Gemini-Ratenlimit.
# Die Belege enthalten Sätze des Nutzers — laut Datenschleuse ein Gespräch, also nur Groq, nie OpenRouter.
GOOD_IDEA = json.dumps({"none": False, "evidence": 1, "category": "bugfix", "target_files": ["backend/agents/orchestrator.py"],
                        "description": "In _handle_windows bei unbekannter Aktion fragen, welches Programm gemeint ist.",
                        "rationale": "Statt einer Absage eine Rückfrage."}, ensure_ascii=False)


def test_the_planner_writes_the_suggestion_when_it_is_there(trinity_log):
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL))
    router = MagicMock()
    planner = MagicMock(return_value={"text": "Hier mein Vorschlag:\n" + GOOD_IDEA, "source": "groq:openai/gpt-oss-120b"})
    entry = self_optimize.generate_structured_suggestion(router, planner=planner)
    router.ask.assert_not_called()
    assert entry["planned_by"] == "groq:openai/gpt-oss-120b" and "Rückfrage" in entry["rationale"]
    system, prompt = planner.call_args.args
    assert WINDOWS_REFUSAL in prompt and "def _handle_windows" in prompt


@pytest.mark.parametrize("planner", [
    MagicMock(return_value=None),
    MagicMock(side_effect=RuntimeError("Groq: Anfragelimit erreicht")),
    MagicMock(return_value={"text": "**[1] Windows-Befehl nicht ausführbar** — das Problem ist …", "source": "groq"}),
])
def test_without_a_usable_plan_the_local_model_plans(trinity_log, planner):
    write_interactions(interaction("Öffne mir die Augen", WINDOWS_REFUSAL))
    router = MagicMock()
    router.ask.return_value = {"text": GOOD_IDEA, "source": "ollama-qwen2.5:7b"}
    entry = self_optimize.generate_structured_suggestion(router, planner=planner)
    router.ask.assert_called_once()
    assert entry["planned_by"] == "lokal"


def test_the_prompt_fits_through_the_data_gate_with_the_task_intact(trinity_log, monkeypatch):
    """Live: 13 625 Zeichen — die Schleuse kappte Gespräche bei 12 000, die Aufgabe am Ende fehlte, Groq schrieb
    Fließtext statt JSON."""
    from backend.services import data_gate

    long_code = "\n".join(f"    zeile_{n} = {n}  # " + "x" * 60 for n in range(200))
    many = [{"key": f"k{n}", "kind": "log", "file": "backend/main.py", "function": f"f{n}", "count": 1,
             "summary": "Warnung im Log, 1× seit 23.10.: „" + "y" * 180 + "“", "excerpt": long_code} for n in range(4)]
    monkeypatch.setattr(self_optimize, "collect_evidence", lambda now=None: many)
    planner = MagicMock(return_value=None)
    self_optimize.generate_structured_suggestion(MagicMock(**{"ask.return_value": {"text": "{}"}}), planner=planner)
    system, prompt = planner.call_args.args
    assert len(prompt) <= self_optimize.SUGGESTION_PROMPT_MAX_CHARS < data_gate.DEFAULT_MAX_CHARS[data_gate.CONVERSATION]
    assert prompt.rstrip().endswith("bugfix).") and "[1]" in prompt
    assert system.strip() in data_gate._SAFE_SYSTEM_PROMPTS             # wird von der Schleuse nicht ersetzt


def test_a_self_dev_cycle_without_evidence_says_so_instead_of_staying_silent(monkeypatch):
    from backend.tests.test_main import make_core

    core = make_core()
    core.self_dev = MagicMock(enabled=True)
    core.telegram = MagicMock()
    core.notify = MagicMock()
    monkeypatch.setattr(self_optimize, "run_nightly_analysis", lambda model_router=None: None)
    monkeypatch.setattr(self_optimize, "generate_new_intent_suggestion", lambda *a, **k: None)
    monkeypatch.setattr(self_optimize, "generate_structured_suggestion", lambda *a, **k: None)
    core.trigger_self_dev_cycle()
    text = core.telegram.send_message_sync.call_args.args[0]
    assert "kein belegtes Problem" in text
    core.notify.assert_called_once_with(text, level="info")
    core.self_dev.advance_to_proof.assert_not_called()


def test_the_cycle_hands_the_planner_to_the_generator(monkeypatch):
    from backend.tests.test_main import make_core

    core = make_core()
    core.self_dev = MagicMock(enabled=True)
    monkeypatch.setattr(self_optimize, "run_nightly_analysis", lambda model_router=None: None)
    monkeypatch.setattr(self_optimize, "generate_new_intent_suggestion", lambda *a, **k: None)
    generic = MagicMock(return_value={"id": "sd-1"})
    monkeypatch.setattr(self_optimize, "generate_structured_suggestion", generic)
    core.trigger_self_dev_cycle()
    assert generic.call_args.kwargs["planner"] == core._self_dev_planner


def _planner_core(monkeypatch, planner_setting="auto", target=("groq", "openai/gpt-oss-120b")):
    from backend import main as main_module
    from backend.tests.test_main import make_core

    core = make_core()
    core.cloud = MagicMock()
    core.cloud.call_sync.return_value = {"text": GOOD_IDEA}
    monkeypatch.setattr(main_module, "load_settings", lambda: {"self_dev": {"planner": planner_setting}})
    monkeypatch.setattr(main_module.SpecialistRouter, "target", lambda self, role: target)
    return core


def test_the_planner_asks_groq_through_the_data_gate_as_a_conversation(monkeypatch):
    core = _planner_core(monkeypatch)
    plan = core._self_dev_planner("System", "Belege …")
    assert plan == {"text": GOOD_IDEA, "source": "groq:openai/gpt-oss-120b"}
    args, kwargs = core.cloud.call_sync.call_args
    assert args[:2] == ("groq", "openai/gpt-oss-120b") and kwargs["task_type"] == "chat"
    assert kwargs["system_prompt"] == "System" and args[2] == [{"role": "user", "content": "Belege …"}]


def test_the_planner_stays_off_when_switched_off_or_groq_is_missing_or_fails(monkeypatch):
    assert _planner_core(monkeypatch, planner_setting="local")._self_dev_planner("S", "P") is None
    assert _planner_core(monkeypatch, target=(None, "aus"))._self_dev_planner("S", "P") is None
    core = _planner_core(monkeypatch)
    core.cloud.call_sync.side_effect = RuntimeError("429")
    assert core._self_dev_planner("S", "P") is None
