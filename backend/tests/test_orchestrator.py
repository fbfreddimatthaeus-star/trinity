"""Tests für Orchestrator/classify_intent (siehe CLAUDE.md "Orchestrator +
Intent-Routing" + Zieldatei Block 3)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.agents.orchestrator import Orchestrator, StageCommand, classify_intent, classify_task_type
from backend.services import token_log


@pytest.fixture(autouse=True)
def isolated_token_log(tmp_path, monkeypatch):
    """handle_briefing() liest seit Zieldatei 9.4.16 token_log.weekly_report()
    — isoliert von der echten logs/tokens.json, damit Tests nicht von
    zufälligem realen Projektzustand abhängen (nur lesend, aber trotzdem)."""
    monkeypatch.setattr(token_log, "TOKENS_PATH", tmp_path / "tokens.json")
    yield


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Merk dir dass ich Kaffee mag.", "remember"),
        ("Schreib mir eine Python-Funktion die eine Liste sortiert.", "code"),
        ("Kannst du diesen Code debuggen?", "code"),
        ("Programmier mir ein kleines Skript.", "code"),
        ("Öffne den Builder.", "builder"),
        ("Zeig mir den Graphen.", "builder"),
        ("Zeig mir die Struktur.", "builder"),
        ("Gib mir eine Übersicht.", "builder"),
        ("Schließe den Builder.", "builder"),
        ("Öffne den Taschenrechner.", "windows"),
        ("Kopiere die Datei nach D:\\Backup.", "windows"),
        ("Was steht heute an?", "briefing"),
        ("Hast du neue E-Mails?", "email"),
        ("Projiziere das Bild auf den zweiten Bildschirm.", "stage"),
        # Kollisions-Check (siehe INTENT_KEYWORDS-Kommentar): "zeig mir" ist
        # auch ein windows-Schlüsselwort — stage muss trotzdem gewinnen.
        ("Zeig mir wikipedia.org auf Bildschirm 2.", "stage"),
        ("Räum Bildschirm 2 auf.", "stage"),
        ("Trinity, schau dir meinen Bildschirm an.", "vision"),
        ("Was siehst du gerade?", "vision"),
        ("Beschreib das Bild.", "vision"),
        ("Was ist auf dem Screenshot zu sehen?", "vision"),
        ("Generier mir ein Bild von einem Fuchs im Wald.", "image_gen"),
        ("Erstelle ein Bild von einer Berglandschaft.", "image_gen"),
        ("Mal mir eine Katze.", "image_gen"),
        ("Recherchiere im Web nach den neuesten Ollama-Modellen.", "research"),
        ("Such im Internet nach der aktuellen Trinity-Version.", "research"),
        ("Google mal die Öffnungszeiten vom Bäcker.", "research"),
        ("Analysiere dieses Video: https://youtube.com/watch?v=abc", "research"),
        ("Schau dir dieses Video an und sag mir was passiert.", "research"),
        ("Wie ist das Wetter heute?", "weather"),         # seit 2026-10-29 (Open-Meteo, Nutzer-Entscheidung)
        ("Was ist die Hauptstadt von Frankreich?", "chat"),
        # Kollisions-Check (siehe INTENT_KEYWORDS["research"]-Kommentar): diese
        # Phrasen sind WÖRTLICH bereits TASK_TYPE_KEYWORDS["research"] (chat-
        # Intent, task_type="research", Claude/lokale Modelle OHNE Web-
        # Zugriff) — der neue `research`-INTENT darf sie NICHT kapern, sonst
        # bricht der bestehende, produktive Pfad für jede solche Frage.
        ("Was weißt du über Schwarze Löcher?", "chat"),
        ("Recherchier mal, wer Albert Einstein war.", "chat"),
        ("Finde heraus, wie Photosynthese funktioniert.", "chat"),
        ("Informationen über die Geschichte Roms bitte.", "chat"),
    ],
)
def test_classify_intent(text, expected):
    assert classify_intent(text) == expected


def test_research_task_type_keywords_still_route_to_chat_not_research_intent():
    """Zusätzliche, explizite Absicherung des Kollisions-Checks oben: die
    alte task_type-Klassifikation (siehe classify_task_type()) bleibt für
    genau diese Wörter unverändert 'research' — nur der neue, viel
    teurere/invasivere Web-Intent greift nicht mehr ungewollt dafür."""
    assert classify_intent("Was weißt du über Photosynthese?") == "chat"
    assert classify_task_type("Was weißt du über Photosynthese?") == "research"


def test_handle_remember_extracts_fact_after_keyword():
    memory = MagicMock()
    orch = Orchestrator(MagicMock(), memory, MagicMock())
    reply = orch.handle_remember("Merk dir dass mein Lieblingsessen Pizza ist.")
    memory.append_fact.assert_called_once()
    saved_fact = memory.append_fact.call_args[0][0]
    assert "Pizza" in saved_fact
    assert "Gemerkt" in reply


def test_handle_remember_without_extractable_fact_does_not_crash():
    memory = MagicMock()
    orch = Orchestrator(MagicMock(), memory, MagicMock())
    reply = orch.handle_remember("merk dir")
    assert "nicht verstanden" in reply
    memory.append_fact.assert_not_called()


def test_handle_windows_degrades_cleanly_on_unparseable_router_json():
    router = MagicMock()
    router.ask.return_value = {"text": "Das ist kein JSON, sorry."}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    reply = orch.handle_windows("Öffne irgendwas Kompliziertes.")
    assert "nicht verstanden" in reply


def test_handle_windows_rejects_unknown_action():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "delete_everything", "args": {}}'}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    reply = orch.handle_windows("Lösch alles.")
    assert "kann ich noch nicht ausführen" in reply


def test_handle_windows_executes_known_action():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_app", "args": {"name": "notepad"}}'}
    windows_agent = MagicMock()
    windows_agent.open_app.return_value = True
    orch = Orchestrator(router, MagicMock(), windows_agent)
    reply = orch.handle_windows("Öffne Notepad.")
    windows_agent.open_app.assert_called_once_with("notepad")
    assert "geöffnet" in reply


def test_handle_windows_action_exception_does_not_propagate():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_app", "args": {"name": "x"}}'}
    windows_agent = MagicMock()
    windows_agent.open_app.side_effect = RuntimeError("boom")
    orch = Orchestrator(router, MagicMock(), windows_agent)
    reply = orch.handle_windows("Öffne x.")
    assert "schiefgegangen" in reply


def test_handle_code_returns_chat_and_speech_dict_task_type_code():
    router = MagicMock()
    router.ask.return_value = {"text": "```python\ndef f(): pass\n```"}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    result = orch.handle_code("Schreib mir eine leere Funktion.")
    assert isinstance(result, dict)
    assert "```python" in result["chat"]
    assert "Code" in result["speech"]
    assert router.ask.call_args.kwargs.get("task_type") == "code"


def test_handle_vision_without_service_configured_returns_clear_message():
    """Regel 4/9/10: kein vision_service übergeben (Standard bei
    Orchestrator(...) ohne den Parameter) darf nicht crashen."""
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    reply = orch.handle_vision("Was siehst du?")
    assert "nicht eingerichtet" in reply


def test_handle_vision_disabled_returns_clear_message():
    vision = MagicMock(enabled=False)
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), vision_service=vision)
    reply = orch.handle_vision("Was siehst du?")
    assert "nicht eingerichtet" in reply
    vision.analyze_screenshot.assert_not_called()


def test_handle_vision_returns_description_from_screenshot():
    vision = MagicMock(enabled=True)
    vision.analyze_screenshot.return_value = "Ein Code-Editor mit Python-Datei."
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), vision_service=vision)
    reply = orch.handle_vision("Was siehst du?")
    assert reply == "Ein Code-Editor mit Python-Datei."


def test_handle_vision_no_description_returns_clear_fallback():
    vision = MagicMock(enabled=True)
    vision.analyze_screenshot.return_value = None
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), vision_service=vision)
    reply = orch.handle_vision("Was siehst du?")
    assert "nichts" in reply


def test_handle_vision_low_memory_gives_an_honest_answer():
    """Beta 1.6: bricht der RAM-Guard das Laden von LLaVA ab, soll Trinity das
    sagen statt "nichts erkannt" (das klänge, als sei der Bildschirm leer)."""
    vision = MagicMock(enabled=True)
    vision.analyze_screenshot.return_value = None
    vision.last_error = "memory"
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), vision_service=vision)
    reply = orch.handle_vision("Was siehst du?")
    assert "Arbeitsspeicher" in reply
    assert "nichts" not in reply


def test_handle_vision_missing_model_says_so():
    """Linie Z1: ohne installiertes Bild-Modell nicht "nichts erkannt" behaupten."""
    vision = MagicMock(enabled=True, model="llava:13b")
    vision.analyze_screenshot.return_value = None
    vision.last_error = "model_missing"
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), vision_service=vision)
    reply = orch.handle_vision("Was siehst du?")
    assert "llava:13b" in reply and "nicht installiert" in reply
    assert "nichts" not in reply


def test_handle_vision_other_failures_keep_the_generic_message():
    vision = MagicMock(enabled=True)
    vision.analyze_screenshot.return_value = None
    vision.last_error = None
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), vision_service=vision)
    assert "nichts" in orch.handle_vision("Was siehst du?")


def test_handle_image_gen_without_service_configured_returns_clear_message():
    """Regel 4/9/10: kein image_gen_service übergeben (Standard bei
    Orchestrator(...) ohne den Parameter) darf nicht crashen."""
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    reply = orch.handle_image_gen("Mal mir eine Katze.")
    assert "nicht eingerichtet" in reply["chat"]
    assert reply["image"] is None


def test_handle_image_gen_disabled_returns_clear_message():
    image_gen = MagicMock(enabled=False)
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), image_gen_service=image_gen)
    reply = orch.handle_image_gen("Mal mir eine Katze.")
    assert "nicht eingerichtet" in reply["chat"]
    image_gen.generate.assert_not_called()


def test_handle_image_gen_extracts_prompt_after_keyword_and_returns_image():
    fake_result = MagicMock(path="outputs/images/x.png", data_url="data:image/png;base64,abc", prompt="eine Katze")
    image_gen = MagicMock(enabled=True)
    image_gen.generate.return_value = fake_result
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), image_gen_service=image_gen)
    reply = orch.handle_image_gen("Mal mir eine Katze.")
    image_gen.generate.assert_called_once_with("eine Katze")
    assert reply["image"] is fake_result
    assert "Chat-Fenster" in reply["speech"]


def test_handle_image_gen_failure_returns_clear_message_without_crash():
    image_gen = MagicMock(enabled=True)
    image_gen.generate.return_value = None
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), image_gen_service=image_gen)
    reply = orch.handle_image_gen("Mal mir eine Katze.")
    assert reply["image"] is None
    assert "nicht" in reply["chat"].lower()


def test_handle_research_without_agent_configured_returns_clear_message():
    """Regel 4/9/10: kein web_research_agent übergeben (Standard bei
    Orchestrator(...) ohne den Parameter) darf nicht crashen."""
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    reply = orch.handle_research("Recherchiere im Web nach Ollama.")
    assert "nicht eingerichtet" in reply["chat"]
    assert "nicht eingerichtet" in reply["speech"]


def test_handle_research_extracts_topic_after_keyword_uses_virtual_mode():
    """Wie bei handle_remember() (siehe dortigen Test) bleibt ein
    Verbindungswort wie "nach" nach dem erkannten Schlüsselwort stehen —
    kein Sonderfall nur für research, gleiches etabliertes Verhalten."""
    agent = MagicMock()
    agent.research.return_value = 'Recherche zu "Ollama-Modelle": ...'
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), web_research_agent=agent)
    reply = orch.handle_research("Recherchiere im Web nach Ollama-Modelle")
    agent.research.assert_called_once()
    call_args = agent.research.call_args
    topic = call_args.args[0]
    assert "Ollama-Modelle" in topic
    assert call_args.kwargs.get("mode") == "virtual"
    assert "Vault" in reply["speech"]
    assert reply["chat"] == agent.research.return_value


def test_handle_research_real_browser_phrase_switches_mode_and_is_stripped_from_topic():
    agent = MagicMock()
    agent.research.return_value = "ok"
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), web_research_agent=agent)
    orch.handle_research("Recherchiere im Web nach Ollama-Modelle, nutze meinen echten Browser")
    args, kwargs = agent.research.call_args
    assert kwargs.get("mode") == "real" or (len(args) > 1 and args[1] == "real")
    topic = args[0]
    assert "echten Browser" not in topic


def test_handle_research_video_url_routes_to_youtube_research():
    agent = MagicMock()
    agent.youtube_research.return_value = "Video-Recherche abgeschlossen."
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), web_research_agent=agent)
    reply = orch.handle_research("Analysiere dieses Video: https://youtube.com/watch?v=abc123")
    agent.youtube_research.assert_called_once()
    call_args = agent.youtube_research.call_args
    assert call_args.args[0] == "https://youtube.com/watch?v=abc123" or call_args.kwargs.get("url") == "https://youtube.com/watch?v=abc123"
    agent.research.assert_not_called()
    assert reply["chat"] == "Video-Recherche abgeschlossen."


def test_handle_research_video_word_without_url_falls_back_to_normal_research():
    agent = MagicMock()
    agent.research.return_value = "ok"
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), web_research_agent=agent)
    orch.handle_research("Schau dir dieses Video an, das ich dir gleich schicke.")
    agent.youtube_research.assert_not_called()
    agent.research.assert_called_once()


def test_handle_research_never_crashes_when_agent_raises():
    agent = MagicMock()
    agent.research.side_effect = RuntimeError("boom")
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), web_research_agent=agent)
    reply = orch.handle_research("Recherchiere im Web nach irgendwas")
    assert "schiefgegangen" in reply["chat"]


def test_handle_builder_returns_open_action_by_default():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    result = orch.handle_builder("Öffne den Builder.")
    assert isinstance(result, dict)
    assert result["action"] == "open"
    assert "Builder" in result["chat"]
    assert "Builder" in result["speech"]


@pytest.mark.parametrize(
    "text",
    [
        "Schließe den Builder.",
        "Schliess den Builder",
        "Verlasse den Builder.",
        "Builder schließen.",
    ],
)
def test_handle_builder_detects_close_phrases(text):
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    result = orch.handle_builder(text)
    assert result["action"] == "close"
    assert "Schließe" in result["chat"]


# ----------------------------------------------------------------------
# Zieldatei 8.4 — windows-Aktionen laufen jetzt (wenn übergeben) über
# ControlService statt WindowsAgentService direkt für open_app/switch_window,
# plus zwei neue Aktionen (open_file/open_url). control_service=None (siehe
# Standardwert im Konstruktor) muss weiterhin exakt wie vorher funktionieren
# — Regressionsschutz für Aufrufer, die den Parameter nicht kennen.
# ----------------------------------------------------------------------
def test_handle_windows_open_app_uses_control_service_when_available():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_app", "args": {"name": "brave"}}'}
    control = MagicMock()
    control.start_app.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control)
    reply = orch.handle_windows("Öffne Brave.")
    control.start_app.assert_called_once_with("brave")
    assert "geöffnet" in reply


def test_handle_windows_switch_window_uses_control_service_when_available():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "switch_window", "args": {"title": "Obsidian"}}'}
    control = MagicMock()
    control.focus_window.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control)
    reply = orch.handle_windows("Wechsle zu Obsidian.")
    control.focus_window.assert_called_once_with("Obsidian")
    assert reply == "Gewechselt."


def test_handle_windows_open_file_routes_to_control_service():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_file", "args": {"path": "C:\\\\foo.txt"}}'}
    control = MagicMock()
    control.open_file.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control)
    reply = orch.handle_windows("Öffne die Datei foo.txt.")
    control.open_file.assert_called_once_with("C:\\foo.txt")
    assert "Geöffnet" in reply


def test_handle_windows_open_url_routes_to_control_service_default_browser():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_url", "args": {"url": "example.com"}}'}
    control = MagicMock()
    control.open_browser.return_value = True
    orch = Orchestrator(router, MagicMock(), MagicMock(), control)
    reply = orch.handle_windows("Mach mir example.com im Browser auf.")
    control.open_browser.assert_called_once_with("example.com")
    assert "Standard-Browser" in reply


def test_handle_windows_open_file_without_control_service_reports_unavailable():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "open_file", "args": {"path": "C:\\\\foo.txt"}}'}
    orch = Orchestrator(router, MagicMock(), MagicMock())  # kein control_service
    reply = orch.handle_windows("Öffne foo.txt.")
    assert "nicht" in reply.lower()


def test_stub_handlers_never_crash_and_mention_missing_setup():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert "Gmail" in orch.handle_email("Hast du Mails?")
    assert "Gmail" in orch.handle_briefing("Was steht an?")          # 2026-10-29: Briefing ohne Gmail, sagt es


# ----------------------------------------------------------------------
# handle_stage() — Langzeit-Ziel Ambient Display, Modus "stage" (LLM-JSON-
# Parse wie handle_windows(), siehe orchestrator.py Docstring)
# ----------------------------------------------------------------------
def test_handle_stage_url_returns_show_action():
    router = MagicMock()
    router.ask.return_value = {
        "text": '{"action": "show", "kind": "url", "src": "https://wikipedia.org", "title": "Wikipedia"}'
    }
    orch = Orchestrator(router, MagicMock(), MagicMock())
    reply = orch.handle_stage("Zeig mir wikipedia.org auf Bildschirm 2.")
    assert reply["stage"] == {
        "action": "show", "kind": "url", "src": "https://wikipedia.org", "title": "Wikipedia",
    }
    assert "Bildschirm" in reply["chat"]
    assert router.ask.call_args.kwargs["task_type"] == "default"   # A4: Befehls-Erkennung nicht übers Code-Modell


def test_handle_stage_url_only_ever_sends_https():
    """Marketplace Schritt 3c: display.html erlaubt nur noch frame-src https:."""
    router = MagicMock()
    orch = Orchestrator(router, MagicMock(), MagicMock())
    for src, expected in (("wikipedia.org", "https://wikipedia.org"), ("http://example.org/a", "https://example.org/a"),
                          ("HTTPS://example.org", "HTTPS://example.org")):
        router.ask.return_value = {"text": f'{{"action": "show", "kind": "url", "src": "{src}"}}'}
        assert orch.handle_stage("Zeig das auf Bildschirm 2.")["stage"]["src"] == expected, src
    for src in ("file:///C:/Users/x/geheim.html", "javascript://%0Aalert(1)", "ftp://example.org"):
        router.ask.return_value = {"text": f'{{"action": "show", "kind": "url", "src": "{src}"}}'}
        reply = orch.handle_stage("Zeig das auf Bildschirm 2.")
        assert reply["stage"] is None and "https" in reply["chat"], src


def test_handle_stage_clear_action():
    router = MagicMock()
    router.ask.return_value = {"text": '{"action": "clear"}'}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    reply = orch.handle_stage("Räum Bildschirm 2 auf.")
    assert reply["stage"] == {"action": "clear"}


def test_handle_stage_note_reads_from_vault(tmp_path):
    (tmp_path / "idee.md").write_text("Eine tolle Idee.", encoding="utf-8")
    router = MagicMock()
    router.ask.return_value = {
        "text": '{"action": "show", "kind": "note", "src": "idee", "title": "Idee"}'
    }
    memory = MagicMock()
    memory.vault_path = tmp_path
    orch = Orchestrator(router, memory, MagicMock())
    reply = orch.handle_stage("Zeig mir die Notiz idee auf Bildschirm 2.")
    assert reply["stage"]["kind"] == "note"
    assert "tolle Idee" in reply["stage"]["text"]


def test_handle_stage_note_not_found_reports_cleanly(tmp_path):
    router = MagicMock()
    router.ask.return_value = {
        "text": '{"action": "show", "kind": "note", "src": "nichtvorhanden", "title": "?"}'
    }
    memory = MagicMock()
    memory.vault_path = tmp_path
    orch = Orchestrator(router, memory, MagicMock())
    reply = orch.handle_stage("Zeig mir die Notiz nichtvorhanden auf Bildschirm 2.")
    assert reply["stage"] is None
    assert "nicht" in reply["chat"].lower()


def test_handle_stage_unparsable_response_does_not_crash():
    router = MagicMock()
    router.ask.return_value = {"text": "das ist kein JSON"}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    reply = orch.handle_stage("Irgendwas Wirres.")
    assert reply["stage"] is None
    assert reply["chat"]


def test_handle_stage_json_but_not_an_object_does_not_crash():
    """Gültiges JSON, aber keine Objekt-Form (z.B. eine blanke Liste) —
    StageCommand.model_validate() muss das als ValidationError behandeln,
    nicht crashen (real ein Risiko vor dem Pydantic-Umbau: .get() auf einer
    Liste wäre eine AttributeError gewesen, aber ein anderer, weniger klarer
    Fehlerpfad als der einheitliche ValidationError-Fang jetzt)."""
    router = MagicMock()
    router.ask.return_value = {"text": '["show", "url"]'}
    orch = Orchestrator(router, MagicMock(), MagicMock())
    reply = orch.handle_stage("Irgendwas Wirres.")
    assert reply["stage"] is None
    assert reply["chat"]


# ----------------------------------------------------------------------
# StageCommand — Jev-Prinzip, erster Schritt: strukturierte, validierte
# Entscheidung statt rohem dict aus dem LLM-JSON-Parse.
# ----------------------------------------------------------------------
def test_stage_command_unknown_action_falls_back_to_unknown():
    cmd = StageCommand.model_validate({"action": "delete_everything", "kind": "url"})
    assert cmd.action == "unknown"


def test_stage_command_unknown_kind_falls_back_to_unknown():
    cmd = StageCommand.model_validate({"action": "show", "kind": "video"})
    assert cmd.kind == "unknown"


def test_stage_command_null_fields_normalized_to_empty_string():
    cmd = StageCommand.model_validate({"action": "clear", "src": None, "title": None})
    assert cmd.src == ""
    assert cmd.title == ""


def test_stage_command_missing_fields_use_defaults():
    cmd = StageCommand.model_validate({})
    assert cmd.action == "unknown"
    assert cmd.kind == "unknown"
    assert cmd.src == ""
    assert cmd.title == ""


# ----------------------------------------------------------------------
# classify_task_type() — Zieldatei Block 9.1 (ModelRouter-Feinrouting
# innerhalb des `chat`-Intents, getrennt von classify_intent() oben)
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "text,expected",
    [
        ("Warum ist der Himmel blau?", "reasoning"),
        ("Wieso funktioniert das nicht?", "reasoning"),
        ("Erklär mir wie ein Motor funktioniert.", "reasoning"),
        ("Soll ich heute noch einkaufen gehen?", "decision"),
        ("Was würdest du an meiner Stelle tun?", "decision"),
        ("Lohnt sich ein Abo bei diesem Anbieter?", "decision"),
        ("Recherchier mir Informationen über Photosynthese.", "research"),
        ("Finde heraus was die Hauptstadt von Peru ist.", "research"),
        ("Wie spät ist es?", "default"),
        ("Hallo, wie geht's dir heute?", "default"),
    ],
)
def test_classify_task_type(text, expected):
    assert classify_task_type(text) == expected


def test_classify_task_type_very_long_message_without_keyword_is_complex():
    long_text = " ".join(["Wort"] * 41)  # > COMPLEX_WORD_THRESHOLD (40)
    assert classify_task_type(long_text) == "complex"


def test_classify_task_type_never_returns_quick():
    """'quick' ist ausschließlich für die Stufe-1-Sofortantwort reserviert
    (main.py._generate_quick_reply setzt das direkt, nicht über diese
    Funktion) — classify_task_type() darf es nie liefern."""
    samples = ["Hi", "Warum das?", "Soll ich das tun?", "Recherchier das für mich", " ".join(["x"] * 50)]
    for text in samples:
        assert classify_task_type(text) != "quick"


# ----------------------------------------------------------------------
# handle_briefing() — Zieldatei 9.4.16 "im Daily Briefing erwähnen"
# ----------------------------------------------------------------------
def test_handle_briefing_mentions_weekly_cost_report():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    reply = orch.handle_briefing("Was steht heute an?")
    assert "Diese Woche" in reply
    assert "gespart" in reply


def test_handle_briefing_survives_broken_token_log(monkeypatch):
    monkeypatch.setattr(token_log, "weekly_report", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    reply = orch.handle_briefing("Was steht heute an?")
    assert "Heute ist" in reply  # ohne Kosten-Teil, kein Crash (Regel 4)


# ======================================================================
# Beta-Vorbereitung 3.4/3.5 — Apps schließen (ehrlich), "öffne den Browser"
# ======================================================================
from backend.agents.orchestrator import classify_intent as _classify  # noqa: E402
from backend.services import user_messages as _um  # noqa: E402


def make_windows_orchestrator(parse_json, control="default"):
    router = MagicMock()
    router.ask.return_value = {"text": parse_json, "source": "ollama-x"}
    if control == "default":
        control = MagicMock()
    return Orchestrator(router, MagicMock(), MagicMock(), control), control


def test_close_commands_are_windows_intents_but_builder_commands_stay_builder():
    for text in ("Schließe Chrome", "schliesse den Browser", "schließ mal Notepad", "beende Spotify bitte"):
        assert _classify(text) == "windows", text
    for text in ("Trinity, schließe Builder", "Builder schließen.", "schließe den Builder"):
        assert _classify(text) == "builder", text
    for text in ("Ich habe das Projekt beendet", "Wie funktioniert das Beenden von Prozessen?"):
        assert _classify(text) == "chat", text


def test_close_app_is_reported_with_the_real_outcome():
    for outcome, expected in (
        ("closed", "Chrome geschlossen."),
        ("not_running", "Chrome läuft gerade nicht."),
        ("still_open", "Ich habe Chrome zum Schließen aufgefordert, aber es ist noch offen — vielleicht fragt es, ob du speichern möchtest."),
        ("protected", "Chrome schließe ich nicht von mir aus — das überlasse ich dir."),
        ("unavailable", "Ich kann Apps aktuell nicht schließen — das musst du manuell tun."),
    ):
        orch, control = make_windows_orchestrator('{"action": "close_app", "args": {"name": "Chrome"}}')
        control.close_app.return_value = outcome
        assert orch.handle_windows("Schließe Chrome") == expected
        control.close_app.assert_called_once_with("Chrome")


def test_command_parsing_uses_the_general_model_not_the_code_model():
    """A4 (2026-09-26): qwen2.5-coder erkannte „Schließe Speichertest“ 2/25 nicht, qwen2.5:14b 25/25."""
    orch, control = make_windows_orchestrator('{"action": "close_app", "args": {"name": "Chrome"}}')
    control.close_app.return_value = "closed"
    orch.handle_windows("Schließe Chrome")
    assert orch.router.ask.call_args.kwargs["task_type"] == "default"
    assert orch.router.ask.call_args.kwargs["response_format"] is not None


def test_close_app_without_a_control_service_admits_it_cannot():
    orch, _ = make_windows_orchestrator('{"action": "close_app", "args": {"name": "Chrome"}}', control=None)
    assert orch.handle_windows("Schließe Chrome") == "Ich kann Apps aktuell nicht schließen — das musst du manuell tun."


def test_close_app_with_an_old_control_service_admits_it_cannot():
    class OldControl:  # kennt close_app noch nicht
        pass

    orch, _ = make_windows_orchestrator('{"action": "close_app", "args": {"name": "Chrome"}}', control=OldControl())
    assert orch.handle_windows("Schließe Chrome") == _um.CLOSE_APP_UNAVAILABLE


def test_close_app_never_confirms_when_the_service_raises():
    orch, control = make_windows_orchestrator('{"action": "close_app", "args": {"name": "Chrome"}}')
    control.close_app.side_effect = RuntimeError("Win32 kaputt")
    reply = orch.handle_windows("Schließe Chrome")
    assert "geschlossen" not in reply and reply == "Dabei ist etwas schiefgegangen."


def test_the_parse_prompt_offers_close_app():
    orch, _ = make_windows_orchestrator('{"action": "unknown"}')
    orch.handle_windows("Schließe Chrome")
    prompt = orch.router.ask.call_args.args[0]
    assert "close_app" in prompt and "schließen" in prompt


def test_opening_the_browser_without_any_installed_browser_says_what_to_do():
    orch, control = make_windows_orchestrator('{"action": "open_app", "args": {"name": "Browser"}}')
    control.start_app.return_value = False
    reply = orch.handle_windows("Öffne den Browser")
    assert reply == _um.BROWSER_NOT_FOUND and "apps.browser" in reply


def test_opening_a_named_app_that_fails_keeps_the_old_message():
    orch, control = make_windows_orchestrator('{"action": "open_app", "args": {"name": "Spotify"}}')
    control.start_app.return_value = False
    assert orch.handle_windows("Öffne Spotify") == "Konnte Spotify nicht öffnen."


def test_a_null_or_numeric_app_name_from_the_model_gets_a_clear_answer_not_a_crash_message():
    # 2026-10-23: „42“ steht nicht im Satz und wird deshalb gar nicht erst geschlossen (test_windows_grounding.py)
    for raw_name, expected in (("null", _um.CLOSE_APP_UNAVAILABLE), ("42", "Diesen Windows-Befehl kann ich noch "
                               "nicht ausführen."), ('""', _um.CLOSE_APP_UNAVAILABLE)):
        orch, control = make_windows_orchestrator('{"action": "close_app", "args": {"name": %s}}' % raw_name)
        control.close_app.return_value = "unavailable"
        reply = orch.handle_windows("Schließe irgendwas")
        assert reply == expected, (raw_name, reply)
        assert reply != "Dabei ist etwas schiefgegangen."


def test_opening_the_browser_with_a_null_name_does_not_crash():
    orch, control = make_windows_orchestrator('{"action": "open_app", "args": {"name": null}}')
    control.start_app.return_value = False
    assert orch.handle_windows("Öffne das") == "Konnte die App nicht öffnen."



# ---- B5 (2026-09-26): fehlen die optionalen Pakete, sagt Trinity, wie man sie nachholt ----
def test_handle_image_gen_names_install_full_when_packages_are_missing():
    image_gen = MagicMock(enabled=True, last_error="missing_packages")
    image_gen.generate.return_value = None
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), image_gen_service=image_gen)
    reply = orch.handle_image_gen("Mal mir eine Katze.")
    assert "install.bat /full" in reply["chat"] and reply["image"] is None
    image_gen.last_error = None
    assert orch.handle_image_gen("Mal mir eine Katze.")["chat"] == "Das Bild konnte ich gerade nicht erzeugen."


def test_umlaut_spellings_count_the_same_for_keywords(builtin_intents_only):
    """C2 (2026-09-26, echt gemessen): der Codegen schrieb „würfel“ als „wuerfel“ in die Tabelle."""
    builtin_intents_only["wuerfeln"] = ["wuerfel"]
    assert classify_intent("Wirf einen Würfel") == "wuerfeln"
    builtin_intents_only["wuerfeln"] = ["würfel"]
    assert classify_intent("wirf einen wuerfel") == "wuerfeln"
    assert classify_intent("Schliesse Chrome") == "windows" and classify_intent("Schließe Chrome") == "windows"


# ---- Fähigkeiten-Test 2026-10-28 (echt): „Schließe den Rechner.“ -> Parser „unknown“, Gespräch, nachgeahmte Meldung ----
@pytest.mark.parametrize("text, name", [("Schließe den Rechner.", "Rechner"), ("Beende Spotify!", "Spotify"),
                                        ("Trinity, schließe bitte den Editor", "Editor"),
                                        ("close the calculator", "calculator")])
def test_closing_a_known_program_needs_no_parser(text, name):
    orch, control = make_windows_orchestrator('{"action": "unknown"}')
    control.knows_app.side_effect = lambda n: n.lower() in {"rechner", "spotify", "editor", "calculator"}
    control.close_app.return_value = "closed"
    orch.handle_windows(text)
    control.close_app.assert_called_once_with(name)
    orch.router.ask.assert_not_called()


@pytest.mark.parametrize("text", ["Schließe nicht den Rechner", "Schließe das Fenster mit dem Bericht",
                                  "Schließe den Flurbomat"])
def test_unknown_or_negated_close_commands_still_go_through_the_parser(text):
    orch, control = make_windows_orchestrator('{"action": "unknown"}')
    control.knows_app.side_effect = lambda n: n.lower() == "rechner"
    orch.handle_windows(text)
    control.close_app.assert_not_called()
    orch.router.ask.assert_called_once()


# ---- 1.0, Schritt 6 (2026-11-17, bekannte Grenze): von Mehrfachbefehlen lief nur der erste Teil ----
def _multi_orchestrator(parse_json='{"action": "unknown"}'):
    orch, control = make_windows_orchestrator(parse_json)
    control.knows_app.side_effect = lambda n: n.lower() in {"rechner", "spotify", "editor", "word", "calculator"}
    control.start_app.return_value = True
    control.close_app.return_value = "closed"
    return orch, control


@pytest.mark.parametrize("text, opened, closed", [
    ("Öffne den Editor und danach den Rechner", ["Editor", "Rechner"], []),
    ("Trinity, öffne Spotify und Word.", ["Spotify", "Word"], []),
    ("Schließe Word und öffne Spotify", ["Spotify"], ["Word"]),
    ("Starte Spotify, dann den Editor, anschließend den Rechner", ["Spotify", "Editor", "Rechner"], []),
    ("Mach Spotify auf und Word zu", ["Spotify"], ["Word"]),
    ("Öffne Spotify. Danach schließe den Editor.", ["Spotify"], ["Editor"]),
])
def test_multi_commands_run_every_step(text, opened, closed):
    orch, control = _multi_orchestrator()
    reply = orch.handle_windows(text)
    assert [c.args[0] for c in control.start_app.call_args_list] == opened
    assert [c.args[0] for c in control.close_app.call_args_list] == closed
    orch.router.ask.assert_not_called()
    assert all(name in reply for name in opened + closed), reply


@pytest.mark.parametrize("text", [
    "Wenn ich fertig bin, dann schließe Word",          # beginnt nicht mit dem Befehl
    "Öffne Spotify und dann spiel Musik",               # zweiter Teil ist kein Befehl
    "Kopiere a.txt und b.txt nach Dokumente",           # zwei Dateien, ein Befehl
    "Öffne den Ordner Bilder und Videos",               # „Videos“ ist kein bekanntes Programm
])
def test_sentences_that_are_one_command_stay_whole(text):
    orch, _control = _multi_orchestrator()
    assert orch._command_steps(text) is None
    orch.handle_windows(text)
    orch.router.ask.assert_called_once()
    assert orch.router.ask.call_args.args[1][0]["content"] == text


def test_explicit_second_command_goes_through_the_parser_and_english_replies_stay_english():
    from backend.services import language
    orch, control = _multi_orchestrator('{"action": "open_url", "args": {"url": "https://www.youtube.com"}}')
    assert orch._command_steps("Schließe Word und öffne YouTube") == ["Schließe Word", "öffne YouTube"]
    orch.turn_language = language.ENGLISH
    reply = orch.handle_windows("Open Spotify and then the calculator")
    assert [c.args[0] for c in control.start_app.call_args_list] == ["Spotify", "calculator"]
    assert "geöffnet" not in reply, reply


def test_multi_commands_can_be_switched_off():
    orch, control = _multi_orchestrator()
    orch.settings = {"apps": {"multi_commands": False}}
    orch.handle_windows("Öffne Spotify und Word")
    control.start_app.assert_not_called()
    orch.router.ask.assert_called_once()


# ---- 1.0, Schritt 6 (2026-11-17, bekannte Grenze): englische Befehle wurden schlecht erkannt ----
@pytest.mark.parametrize("text, intent", [
    ("Write me a function that sorts a list in Python", "code"),
    ("Can you debug this for me?", "code"),
    ("Explain this code please", "code"),
    ("Search the web for the Eiffel Tower opening hours", "research"),
    ("Please summarize this video https://youtu.be/abc", "research"),
    ("What's on today?", "briefing"),
    ("Give me my daily summary", "briefing"),
    ("Copy the file report.txt to my desktop", "windows"),
    ("Move notes.md into the archive folder", "windows"),
    ("Show the dashboard on the second screen", "stage"),
    ("Put this on screen 2", "stage"),
    # bleibt Gespräch
    ("Move on to the next topic", "chat"),
    ("My second monitor is broken, what can I do?", "chat"),
    ("I wrote a story about a dragon", "chat"),
    ("What's the capital of France?", "chat"),
])
def test_english_intents(text, intent):
    assert _classify(text) == intent, text


def test_english_research_keyword_is_cut_from_the_topic():
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert orch._research_topic("Search the web for Eiffel Tower opening hours") == "Eiffel Tower opening hours"
