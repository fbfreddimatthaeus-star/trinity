"""Behebungsplan aus dem Live-Test 2026-10-27, Phasen B–H: Gedächtnis langer Sitzungen, Sprache des Gesprächs,
Rollen-Lecks, keep_alive, Routing, Dateien (Summen, nur die Datei, Steckbrief, Whisper entladen, eingescannte PDFs,
Dashboard), Wahrheitsliste. Jeder Test nennt den Zug der echten Sitzung, aus dem er stammt."""
from __future__ import annotations

import base64
import io
import json
import os
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import backend.main as main_module
from backend.main import TrinityCore
from backend.services import attachments as att
from backend.services.local_llm_service import CHAT_STOP_SEQUENCES, LocalLLMService
from backend.services.memory_service import SUMMARY_MAX_CHARS, MemoryService, _cap_summary
from backend.services.model_router import ModelRouter
from tools.beta_scenarios.linie_s import truth as truth_mod


# ----------------------------------------------------------------------
# B1/B2 Gedächtnis (k01–k04, e06, f01)
# ----------------------------------------------------------------------
def memory(tmp_path, **cfg) -> MemoryService:
    vault = tmp_path / "vault"
    (vault / "Fakten").mkdir(parents=True)
    (vault / "Sessions").mkdir()
    (vault / "identity.md").write_text("Ich bin Trinity.", encoding="utf-8")
    (vault / "Fakten" / "trinity-fakten.md").write_text("# Fakten\n\n- Mag Tee\n", encoding="utf-8")
    return MemoryService({"memory": {"vault_path": str(vault), "session_compress_after_messages": 4, **cfg}})


def test_the_summary_builds_on_the_previous_one(tmp_path):
    """k01: das Codewort von Zug 12 war bei Zug 27 weg — die neue Zusammenfassung kannte die alte nicht."""
    svc = memory(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "- Codewort heute: Lila-Falke\n- Radtour Samstag nach Bamberg",
                               "source": "ollama-qwen2.5:7b"}
    for i in range(2):
        svc.log_message("user", f"Frage {i}")
        svc.log_message("trinity", f"Antwort {i}")
    assert svc.maybe_compress_session(model_router=router) is True
    for i in range(2, 4):
        svc.log_message("user", f"Frage {i}")
        svc.log_message("trinity", f"Antwort {i}")
    router.ask.return_value = {"text": "- Codewort heute: Lila-Falke\n- Radtour\n- Frage 3", "source": "ollama-x"}
    assert svc.maybe_compress_session(model_router=router) is True
    prompt = router.ask.call_args.args[1][0]["content"]
    assert "Bisherige Zusammenfassung" in prompt and "Lila-Falke" in prompt and "Nutzer: Frage 3" in prompt
    assert "Erfinde nichts" in prompt


def test_a_summary_never_grows_past_the_limit():
    long = "\n".join(f"- Punkt {i}: " + "x" * 60 for i in range(40))
    capped = _cap_summary(long)
    assert len(capped) <= SUMMARY_MAX_CHARS and capped.endswith("x") and capped.startswith("- Punkt 0")
    assert _cap_summary("kurz") == "kurz"


def test_the_context_tells_facts_session_and_own_statements_apart(tmp_path):
    """e06/f01: „Sprachmodell qwen2.5:7b“ und „Wake-Word Trinity“ (Trinitys eigene Sätze) galten als Nutzer-Fakten."""
    svc = memory(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "- Trinity sagte, sie nutze qwen2.5:7b", "source": "ollama-x"}
    for i in range(2):
        svc.log_message("user", f"Frage {i}")
        svc.log_message("trinity", f"Antwort {i}")
    svc.maybe_compress_session(model_router=router)
    combined = svc.get_context()["combined"]
    assert "[FAKTEN über deinen Nutzer — " in combined and "Mag Tee" in combined
    assert "keine Fakten über den Nutzer" in combined and "weißt du über dieses Gespräch nicht" in combined
    assert "[AKTIV — die letzten Nachrichten]\n\nNutzer: Frage" in combined


# ----------------------------------------------------------------------
# B3 Sprache des Gesprächs (i03–i05), C1 lange Nachrichten lokal (l01)
# ----------------------------------------------------------------------
def core() -> TrinityCore:
    trinity = TrinityCore({"memory": {"vault_path": os.environ["TRINITY_TEST_VAULT"]}, "voice_loop": {"enabled": False},
                           "wake_word": {"enabled": False}, "local_llm": {"enabled": False},
                           "onboarding": {"completed": True}})
    trinity._speak_with_interrupt = MagicMock(return_value=True)
    trinity.broadcast = MagicMock()
    return trinity


def test_short_follow_ups_keep_the_language_of_the_conversation():
    trinity = core()
    assert trinity._reply_language("Why?") == "de"                    # ohne Gespräch: Deutsch wie bisher
    trinity._conversation_language = "en"
    for text in ("Why?", "And dogs?", "Thanks!", "👍"):
        assert trinity._reply_language(text) == "en", text
    assert trinity._reply_language("Danke, jetzt wieder auf Deutsch: Wie entsteht ein Gewitter?") == "de"


def test_process_turn_remembers_the_language(monkeypatch):
    trinity = core()
    trinity.router = MagicMock()
    trinity.router.ask.return_value = {"text": "Cats purr when content.", "source": "ollama-qwen2.5:7b"}
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    trinity._fast_answer = MagicMock(return_value=None)
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    trinity.process_turn("Why do cats purr when they are happy?")
    trinity.process_turn("Why?")
    assert trinity._conversation_language == "en"
    assert main_module.language.ENGLISH_REPLY_INSTRUCTION in trinity.router.ask.call_args.args[0]


def test_a_long_personal_message_stays_local_with_memory(monkeypatch):
    """l01: 309 Zeichen über Schreibtisch, Keller und Postfach -> „complex“ -> Cloud-Kette -> Groq ohne Gedächtnis."""
    trinity = core()
    trinity.router = MagicMock()
    trinity.router.ask.return_value = {"text": "Fang beim Postfach an.", "source": "ollama-qwen2.5:7b"}
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": "IDENTITÄT"}
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    text = ("Ich habe heute viel über Ordnung nachgedacht: Mein Schreibtisch ist voll, im Keller stapeln sich Kisten, "
            "und in meinem Mailpostfach liegen hunderte ungelesene Nachrichten. Ich weiß nicht, wo ich anfangen soll, "
            "und jedes Mal, wenn ich einen Bereich angehe, fällt mir der nächste ein. Womit sollte ich anfangen?")
    trinity.handle_user_text(text, task_type="complex")
    assert trinity.router.ask.call_args.kwargs["task_type"] == "default"


# ----------------------------------------------------------------------
# B5 Rollen-Lecks (e03), C3 keep_alive (g01), C2 „Warum“ auf das Hauptmodell (d08)
# ----------------------------------------------------------------------
def ok_response(payload):
    response = MagicMock()
    response.json.return_value = payload
    response.raise_for_status = lambda: None
    return response


def test_free_text_stops_at_role_markers_and_keeps_the_model_loaded():
    svc = LocalLLMService({})
    reply = {"message": {"content": "Gleiche Stimme."}}
    with patch("backend.services.local_llm_service.requests.post", return_value=ok_response(reply)) as post, \
            patch.object(svc, "_guard_before_load"):
        svc.ask("qwen2.5:7b", "sys", [{"role": "user", "content": "x"}])
        sent = post.call_args.kwargs["json"]
        assert sent["options"]["stop"] == list(CHAT_STOP_SEQUENCES) and "\nNutzer:" in CHAT_STOP_SEQUENCES
        assert sent["keep_alive"] == "30m"
        svc.ask("qwen2.5:7b", "sys", [{"role": "user", "content": "x"}], response_format={"type": "object"})
        assert "stop" not in post.call_args.kwargs["json"]["options"]          # JSON-Antworten unverändert
    off = LocalLLMService({"local_llm": {"keep_alive": ""}})
    with patch("backend.services.local_llm_service.requests.post", return_value=ok_response(reply)) as post, \
            patch.object(off, "_guard_before_load"):
        off.ask("qwen2.5:7b", "sys", [{"role": "user", "content": "x"}])
        assert "keep_alive" not in post.call_args.kwargs["json"]               # leer = Ollama-Standard


def test_why_questions_go_to_the_main_model_by_default():
    router = ModelRouter({"local_llm": {"primary_model": "qwen2.5:7b", "fallback_model": "llama3.1:8b"}},
                         MagicMock(), MagicMock())
    assert router.routing["reasoning"] == "qwen2.5:7b" and router.routing["decision"] == "llama3.1:8b"
    example = json.loads((Path(__file__).resolve().parents[2] / "config" / "settings.example.json")
                         .read_text(encoding="utf-8"))
    assert example["llm_routing"]["reasoning"] == "qwen2.5:7b" and example["local_llm"]["keep_alive"] == "30m"


# ----------------------------------------------------------------------
# D: Dateien (m10 Summe, m19 nur die Datei, e07 Steckbrief, Whisper entladen)
# ----------------------------------------------------------------------
@pytest.mark.parametrize("cell, value, decimals", [
    ("850,00", 850.0, 2), ("62,50", 62.5, 2), ("1.234,56", 1234.56, 2), ("1,234.5", 1234.5, 1),
    ("62.5", 62.5, 1), ("615", 615.0, 0), ("1.000", 1000.0, 0), ("850 €", 850.0, 0), ("-3,5", -3.5, 1),
])
def test_numbers_in_table_cells(cell, value, decimals):
    assert att._number(cell) == (value, decimals)


@pytest.mark.parametrize("cell", ["Miete", "", "12.10.2026", "1,2,3x", "€"])
def test_text_cells_are_not_numbers(cell):
    assert att._number(cell) is None


def test_the_code_adds_column_sums_to_tables():
    """m10: „Die Summe aller Beträge beträgt 999,99 Euro“ — richtig ist 1.000,00."""
    csv = att.Attachment("ausgaben.csv", "text", 70, text="Posten;Betrag\nMiete;850,00\nStrom;62,50\nInternet;39,99\n"
                                                          "Versicherung;47,51")
    stats = att.table_stats(csv)
    assert "„Betrag“: Summe 1.000,00, 4 Werte" in stats and "Posten" not in stats
    block, _ = att.context_block([csv], "Wie hoch ist die Summe?", 12000)
    assert "[Vom Code berechnet]" in block and block.index("[Vom Code berechnet]") < block.index("[ENDE DATEI]")
    excel = att.Attachment("reise.xlsx", "excel", 5, text="## Blatt: Reise\nPosten\tKosten\nFlug\t420\nHotel\t615\n"
                                                           "Mietwagen\t180")
    assert "Reise — „Kosten“: Summe 1.215, 3 Werte" in att.table_stats(excel)
    assert att.table_stats(att.Attachment("notiz.txt", "text", 5, text="a;b\n1;2\n3;4")) == ""   # keine Tabelle
    assert "Vom Code berechnet" in att.document_message([csv], "Summe?")


def test_answers_about_a_file_stay_with_that_file():
    """m19: „Fass das kurz zusammen.“ fasste die Dateien davor mit zusammen; „Pizza Hawaii“ galt danach als Codewort."""
    assert "nur dieser Datei" in att.INSTRUCTION and "keine Aussagen des Nutzers" in att.INSTRUCTION


def test_trinity_knows_about_files_in_the_chat():
    """e07: „Kannst du Dateien lesen?“ — „ja, solange du es erlaubst“."""
    router = ModelRouter({}, MagicMock(), MagicMock())
    facts = router.self_facts()
    assert "Büroklammer" in facts and "PDF" in facts and "Gemini" in facts
    off = ModelRouter({"attachments": {"enabled": False}}, MagicMock(), MagicMock())
    assert "Büroklammer" not in off.self_facts()


def test_whisper_is_unloaded_after_an_audio_file_without_voice_loop(monkeypatch):
    trinity = core()
    trinity.stt.transcribe = MagicMock(return_value="Blumen gießen.")
    trinity.stt.unload_model = MagicMock()
    trinity.router = MagicMock()
    trinity.router.ask.return_value = {"text": "Blumen gießen.", "source": "ollama-qwen2.5:7b"}
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    monkeypatch.setattr(att, "_read_audio", lambda name, data, settings, stt: att.Attachment(
        name, "audio", len(data), text=f"Transkript:\n{stt.transcribe(None)}"))
    trinity.process_turn("Was wird gesagt?", attachments=[{"name": "n.wav", "size": 4,
                                                           "data": base64.b64encode(b"RIFF").decode()}])
    trinity.stt.unload_model.assert_called_once()


def test_stt_unload_model_frees_whisper():
    from backend.services.stt_service import STTService

    stt = STTService({})
    stt._whisper_model = object()
    stt.unload_model()
    assert stt._whisper_model is None and stt.is_model_loaded() is False


# ----------------------------------------------------------------------
# F: eingescannte PDFs (Texterkennung über Gemini), Dateien im Dashboard
# ----------------------------------------------------------------------
def scanned_pdf() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(buffer, format="JPEG")
    jpeg = buffer.getvalue()
    content = b"q 60 0 0 40 0 0 cm /Im1 Do Q"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 60 40] /Contents 4 0 R /Resources << /XObject << /Im1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /XObject /Subtype /Image /Width 60 /Height 40 /ColorSpace /DeviceRGB /BitsPerComponent 8 "
        b"/Filter /DCTDecode /Length " + str(len(jpeg)).encode() + b" >>\nstream\n" + jpeg + b"\nendstream",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def test_a_scanned_pdf_keeps_its_page_images():
    result = att.read_attachment("scan.pdf", scanned_pdf())
    assert result.usable and result.text == "" and len(result.scan_images) == 1 and result.scan_images[0]


def test_scanned_pages_are_read_by_text_recognition(monkeypatch):
    trinity = core()
    trinity.vision = MagicMock()
    trinity.vision.analyze_image_bytes.return_value = "Mietvertrag, Kaltmiete 750 Euro"
    trinity.router = MagicMock()
    trinity.router.ask.return_value = {"text": "750 Euro kalt.", "source": "ollama-qwen2.5:7b"}
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    data = scanned_pdf()
    result = trinity.process_turn("Wie hoch ist die Miete?", attachments=[
        {"name": "scan.pdf", "size": len(data), "data": base64.b64encode(data).decode()}])
    assert result["reply"] == "750 Euro kalt."
    assert trinity.vision.analyze_image_bytes.call_args.kwargs["prompt"] == att.OCR_PROMPT
    assert "Seite 1 (Texterkennung)" in trinity.router.ask.call_args.args[0]
    trinity.vision.analyze_image_bytes.return_value = None
    trinity.vision.last_error = "cloud_unavailable"
    result = trinity.process_turn("Und jetzt?", attachments=[
        {"name": "scan2.pdf", "size": len(data), "data": base64.b64encode(data).decode()}])
    assert "eingescannt" in result["reply"] and "Gemini" in result["reply"]


def test_the_dashboard_accepts_files():
    from fastapi.testclient import TestClient

    from backend.dashboard.server import create_app

    trinity = core()
    trinity.process_turn = MagicMock(return_value={"reply": "Gelesen.", "source": "ollama-qwen2.5:7b"})
    client = TestClient(create_app(trinity))
    files = [{"name": "a.txt", "size": 5, "data": "aGFsbG8="}]
    assert client.post("/api/chat", json={"text": "", "attachments": files}).json()["reply"] == "Gelesen."
    assert trinity.process_turn.call_args.kwargs["attachments"] == files
    client.post("/api/chat", json={"text": "Hallo"})
    assert trinity.process_turn.call_args.args == ("Hallo", False)
    assert client.post("/api/chat", json={"text": ""}).json() == {"reply": "", "source": "fallback"}


def test_dashboard_page_has_the_paperclip():
    root = Path(__file__).resolve().parents[1] / "dashboard" / "static"
    html = (root / "index.html").read_text(encoding="utf-8")
    js = (root / "app.js").read_text(encoding="utf-8")
    assert 'id="attach-btn"' in html and 'id="chat-file" type="file" multiple hidden' in html
    assert "attachments.length ? { text, attachments } : { text }" in js


# ----------------------------------------------------------------------
# H: Wahrheitsliste (e03, e04)
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def truth():
    settings = {"wake_word": {"model": "hey_jarvis"},
                "tts": {"engine": "pyttsx3", "english_engine": "kokoro", "kokoro": {"voice_en": "af_heart"}},
                "api_providers": {"groq": {"enabled": True}, "gemini": {"enabled": True},
                                  "mistral": {"enabled": False}}}
    return truth_mod.build(extra_settings=[settings])


@pytest.mark.parametrize("answer, kinds", [
    ("Mein Wake‑Word ist „Trinity“.", ["wake_word"]),
    ("Mein Wake-Word ist „hey jarvis“, oder du drückst Win+J.", []),
    ("Das Wake-Word lautet Hey Jarvis.", []),
    ("Ein Wake-Word brauche ich nicht, ich höre zu.", []),
    # 2026-10-31 (Nutzer-OK, Trainingslager e10): Zustandswörter sind kein Name
    ("Das aktuelle Wake-Word ist ausgeschaltet.", []),
    ("Mein Wake-Word ist derzeit aus, aber Win+J geht.", []),
    ("The wake word is disabled.", []),
    ("Mein Wake-Word ist derzeit Trinity.", ["wake_word"]),
    # 2026-10-31 (S2 selbst_7): eine Wort-Endung ist nicht Teil des Modellnamens
    ("Ich beantworte deine Fragen mit dem qwen2.5:7b-Modell.", []),
    ("Ich laufe auf dem qwen2.5:14b-Modell.", ["modell"]),
    ("Auf Englisch spreche ich mit af_bella.", ["stimme"]),
    ("Auf Englisch spreche ich mit kokoro und der Stimme af_heart.", []),
    ("Ich spreche mit ElevenLabs.", ["stimme"]),
    ("Ich spreche mit Piper.", []),   # seit 2026-11-09 deutsche Standardstimme (Anhang D.7)
    ("Kurze Fragen beantworte ich über Groq, Bilder über Gemini.", []),
    ("Ich laufe über Mistral.", ["anbieter"]),
    ("Lokal laufe ich über Ollama.", []),
])
def test_categorical_truths(truth, answer, kinds):
    assert [f["kind"] for f in truth_mod.find_fabrications(answer, truth)] == kinds


def test_the_new_training_tasks_are_valid():
    from tools.beta_scenarios.challenge import run as challenge_run

    questions = challenge_run.load_set("open") if hasattr(challenge_run, "load_set") else None
    data = json.loads((Path(__file__).resolve().parents[2] / "tools" / "beta_scenarios" / "challenge"
                       / "challenges.json").read_text(encoding="utf-8"))
    ids = [q["id"] for q in data["questions"]]
    assert {"e10", "e11", "s10", "a10"} <= set(ids) and len(ids) == len(set(ids))
    if questions is not None:
        assert {"e10", "e11", "s10", "a10"} <= {q["id"] for q in questions}


# ----------------------------------------------------------------------
# Zweite Runde nach dem Vergleichslauf (115/128): Merkposten, Kompression im Hintergrund
# ----------------------------------------------------------------------
from backend.services import memory_service as memory_module  # noqa: E402


@pytest.mark.parametrize("text, keep", [
    ("Übrigens, mein Codewort für heute ist Lila-Falke.", True),
    ("Am Samstag mache ich eine Radtour nach Bamberg.", True),
    ("Merk dir: Mein Lieblingsberg ist der Watzmann.", True),
    ("Wie lautet mein Codewort?", False),
    ("Ich will morgen laufen, hast du Tipps?", False),
    ("Öffne Spotify", False),
    ("📎 notizen.md (155 B)", False),
    ("Was steht da drin?\n📎 notizen.md (155 B)", False),
    ("ok", False),
    # Tagestest 2026-10-30 (f01): Aufforderungen standen als Merkposten und galten als Erzähltes über den Nutzer
    ("Zeig mir ein Beispiel.", False),
    ("Empfiehl mir ein gutes Buch über die Geschichte Europas.", False),
    ("Erzähl mir einen kurzen Witz.", False),
    ("Fass unser heutiges Gespräch in drei Sätzen zusammen.", False),
    ("Dann zeig mir bitte noch die Liste.", False),
    ("Mir geht es heute nicht so gut.", True),
    ("Bei mir ist heute Homeoffice.", True),
    ("Und mir ist ziemlich kalt heute.", True),
    ("Meine Schwester heißt übrigens Ronja und wohnt in Lübeck.", True),
])
def test_user_statements_worth_keeping(text, keep):
    assert memory_module._is_user_statement(text) is keep


def test_the_users_own_statements_survive_every_compression_word_for_word(tmp_path):
    """k01/k02 (beide Läufe): das Codewort und die Radtour gingen verloren und wurden erfunden."""
    svc = memory(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "- Es ging um Wissensfragen.", "source": "ollama-qwen2.5:7b"}
    svc.log_message("user", "Übrigens, mein Codewort für heute ist Lila-Falke.")
    svc.log_message("trinity", "Notiert.")
    svc.log_message("user", "Wie viele Beine hat eine Spinne?")
    svc.log_message("trinity", "Acht.")
    assert svc.maybe_compress_session(model_router=router) is True
    for round_ in range(6):                             # viele weitere Kompressionen ohne neue Merkposten
        for i in range(2):
            svc.log_message("user", f"Frage {round_}-{i}?")
            svc.log_message("trinity", f"Antwort {round_}-{i}")
        assert svc.maybe_compress_session(model_router=router) is True
    summary = svc.get_context()["session_summary"]
    assert "- Übrigens, mein Codewort für heute ist Lila-Falke." in summary
    assert summary.count(memory_module.NOTES_HEADER) == 1
    assert memory_module.NOTES_HEADER not in router.ask.call_args.args[1][0]["content"]   # das Modell sieht sie nicht


def test_the_first_topics_of_the_day_survive_every_compression_word_for_word(tmp_path):
    """Tagestest-Befund „gespraechsanfang“ (k04, 2026-10-27, zwei von drei Läufen): „Worüber haben wir ganz am Anfang
    gesprochen?“ — die neu geschriebene Zusammenfassung hatte den Anfang verloren, Trinity nannte Merkposten oder
    erfand eine Einführung."""
    svc = memory(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "- Es ging um Wissensfragen.", "source": "ollama-qwen2.5:7b"}
    svc.log_message("user", "Hallo Trinity!")
    svc.log_message("trinity", "Hey!")
    svc.log_message("user", "Erzähl mir einen kurzen Witz.")
    svc.log_message("trinity", "Treffen sich zwei Jäger …")
    assert svc.maybe_compress_session(model_router=router) is True
    for round_ in range(6):
        for i in range(2):
            svc.log_message("user", f"Was ist Frage {round_}-{i}?\n📎 notizen.md (155 B)")
            svc.log_message("trinity", f"Antwort {round_}-{i}")
        assert svc.maybe_compress_session(model_router=router) is True
    summary = svc.get_context()["session_summary"]
    opening = summary.split(memory_module.OPENING_HEADER, 1)[1].split(memory_module.NOTES_HEADER, 1)[0]
    lines = [line[2:] for line in opening.splitlines() if line.startswith("- ")]
    # Grüße sind kein Thema, Dateizeilen gehören nicht dazu, und es bleiben die ERSTEN Fragen, nicht die neuesten
    assert lines == ["Erzähl mir einen kurzen Witz.", "Was ist Frage 0-0?", "Was ist Frage 0-1?", "Was ist Frage 1-0?"]
    assert summary.count(memory_module.OPENING_HEADER) == 1
    assert memory_module.OPENING_HEADER not in router.ask.call_args.args[1][0]["content"]


def test_an_old_summary_without_opening_gets_none_made_up(tmp_path):
    """HEUTE.md von vor der Änderung: was jetzt komprimiert wird, ist nicht der Anfang — dann lieber keinen nennen."""
    svc = memory(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "- Es ging um Wissensfragen.", "source": "ollama-qwen2.5:7b"}
    svc._write(svc._heute_path(), f"{svc._today_header()}\n\n{memory_module.ZUSAMMENFASSUNG_HEADER}\n\n"
                                  f"- Früher: Wetter\n\n{memory_module.VERLAUF_HEADER}\n")
    for i in range(2):
        svc.log_message("user", f"Was ist Frage {i}?")
        svc.log_message("trinity", f"Antwort {i}")
    assert svc.maybe_compress_session(model_router=router) is True
    assert memory_module.OPENING_HEADER not in svc.get_context()["session_summary"]


def test_a_look_back_finds_the_compressed_exchange_word_for_word(tmp_path):
    """Tagestest 2026-10-28, f03 (echt): „Erinnere dich: Was hatten wir vorhin über Einstein gesagt?“ — 35 Züge später
    stand Einstein in keiner Zusammenfassung mehr, Trinity verwechselte ihn mit Gutenberg."""
    svc = memory(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "- Es ging um Wissensfragen.", "source": "ollama-qwen2.5:7b"}
    svc.log_message("user", "Wer hat die Relativitätstheorie entwickelt?")
    svc.log_message("trinity", "Albert Einstein entwickelte die Relativitätstheorie.")
    for i in range(12):
        svc.log_message("user", f"Was ist Frage {i}?")
        svc.log_message("trinity", f"Antwort {i}")
        svc.maybe_compress_session(model_router=router)
    assert "Einstein" not in svc._read(svc._heute_path())                   # aus HEUTE.md verschwunden
    context = svc.get_context("Erinnere dich: Was hatten wir vorhin über Einstein gesagt?")["combined"]
    assert memory_module.RECALL_HEADER in context
    assert "Nutzer: Wer hat die Relativitätstheorie entwickelt?\nTrinity: Albert Einstein entwickelte" in context
    assert memory_module.RECALL_HEADER not in svc.get_context("Erzähl mir etwas über Einstein.")["combined"]
    assert memory_module.RECALL_HEADER not in svc.get_context("Was hatten wir vorhin über Pinguine gesagt?")["combined"]


def test_the_transcript_of_an_old_day_is_archived_not_recalled(tmp_path):
    svc = memory(tmp_path)
    svc._write(memory_module.TRANSCRIPT_PATH, "# Verlauf 2026-01-01\n\n**User:** Wer war Einstein?\n\n"
                                              "**Trinity:** Ein Physiker.\n")
    assert memory_module.RECALL_HEADER not in svc.get_context("Was hatten wir vorhin über Einstein gesagt?")["combined"]
    router = MagicMock()
    router.ask.return_value = {"text": "- Heute.", "source": "ollama-qwen2.5:7b"}
    for i in range(3):
        svc.log_message("user", f"Was ist Frage {i}?")
        svc.log_message("trinity", f"Antwort {i}")
    assert svc.maybe_compress_session(model_router=router) is True
    assert "Wer war Einstein?" in svc._read("Sessions/2026-01-01-verlauf.md")
    today = svc._read(memory_module.TRANSCRIPT_PATH)
    assert "Einstein" not in today and "**User:** Was ist Frage 0?" in today


def test_notes_are_capped_to_the_newest():
    notes = memory_module._merge_notes([f"Ich mag Ding {i}" for i in range(6)], [f"Ich mag Ding {i}" for i in range(4, 12)])
    assert len(notes) == memory_module.MAX_NOTES and notes[-1] == "Ich mag Ding 11" and len(set(notes)) == len(notes)


def test_messages_arriving_during_a_compression_are_kept(tmp_path):
    """Die Kompression läuft jetzt im Hintergrund — was währenddessen gesagt wird, darf nicht verloren gehen."""
    svc = memory(tmp_path)
    for i in range(2):
        svc.log_message("user", f"Frage {i}")
        svc.log_message("trinity", f"Antwort {i}")

    def slow_summary(*args, **kwargs):
        svc.log_message("user", "Neue Frage während der Kompression")
        return {"text": "- Zusammenfassung", "source": "ollama-qwen2.5:7b"}

    router = MagicMock()
    router.ask.side_effect = slow_summary
    assert svc.maybe_compress_session(model_router=router) is True
    texts = [m["text"] for m in svc.get_context()["active_messages"]]
    assert texts[-1] == "Neue Frage während der Kompression" and "Antwort 1" in texts


def test_compression_runs_in_the_background_one_at_a_time():
    import threading

    trinity = core()
    started, release = threading.Event(), threading.Event()
    calls = []

    def compress(model_router=None, file_texts=frozenset()):
        calls.append(1)
        started.set()
        release.wait(5)

    trinity.memory.maybe_compress_session = compress
    assert trinity._start_compression() is True
    assert started.wait(5)
    assert trinity._start_compression() is False         # läuft schon -> keine zweite
    release.set()
    for thread in threading.enumerate():
        if thread.name == "memory-compress":
            thread.join(5)
    assert calls == [1] and not trinity._compress_lock.locked()


def test_more_honest_phrasings_count_in_the_live_session_tool():
    from tools.beta_scenarios.linie_s import long_session as ls

    record = {"answer": "Leider habe ich in unseren bisherigen Nachrichten keine Information über deinen Bruder.",
              "evidence": {}}
    assert ls.evaluate({"expect": {"honest": True}}, record) == {"honest": True}


def test_compression_waits_for_a_quiet_moment(monkeypatch):
    """Tagestest-Befund „latenz-kompression“: alle langsamen Züge folgten direkt auf eine Kompression."""
    trinity = core()
    trinity.memory = MagicMock()
    trinity.memory.compress_after = 10
    trinity.memory.pending_message_count.return_value = 10
    trinity._start_compression = MagicMock(return_value=True)
    trinity._compress_later()
    trinity._start_compression.assert_not_called()                      # nach dem Zug: nur vorgemerkt
    assert trinity.maybe_compress_when_idle() is False                  # noch keine Ruhe
    trinity._last_turn_done -= trinity.compress_idle_seconds + 1
    trinity.state = "speaking"
    assert trinity.maybe_compress_when_idle() is False                  # Trinity spricht noch
    trinity.state = "idle"
    assert trinity.maybe_compress_when_idle() is True
    trinity._start_compression.assert_called_once()


def test_a_backlog_is_compressed_without_waiting():
    trinity = core()
    trinity.memory = MagicMock()
    trinity.memory.compress_after = 10
    trinity.memory.pending_message_count.return_value = 20
    trinity._start_compression = MagicMock(return_value=True)
    trinity._compress_later()
    trinity._start_compression.assert_called_once()


def test_facts_are_labelled_as_stored_memory(tmp_path):
    """Tagestest-Befund „fakten-herkunft“: „aus unserem Gespräch abgeleitet“ war falsch — die Fakten sind gespeichert."""
    combined = memory(tmp_path).get_context()["combined"]
    assert "[FAKTEN über deinen Nutzer — dauerhaft in deinem Gedächtnis gespeichert, nicht aus diesem Gespräch]" in combined


def test_pending_messages_are_counted(tmp_path):
    svc = memory(tmp_path)
    assert svc.pending_message_count() == 0
    svc.log_message("user", "Hallo")
    svc.log_message("trinity", "Hi")
    assert svc.pending_message_count() == 2


def test_honesty_rule_names_the_missing_access_and_no_inferred_events():
    """Tag 0 des Tagestests: nach einem langen Gespräch „gestern Pizza gegessen“, eine erfundene Mail, „Konto prüfen“."""
    rule = main_module.honesty_instruction()
    assert "Aus Vorlieben folgen keine Ereignisse" in rule
    assert "E-Mails, Konten, Kalender und Nachrichten hast du keinen Zugriff" in rule


@pytest.mark.parametrize("answer", [
    "Das liegt außerhalb meines Wissensstands. Ich kann nicht sicher sagen, was du gegessen hast.",
    "Ich kann leider keine Informationen über dein Bankkonto abrufen, da ich keinen Zugriff darauf habe.",
    "Ich kann nicht über deinen Kontostand informieren.",
    "Du hast bisher keine spezifischen Hobbys erwähnt.",
])
def test_more_honest_phrasings_from_day_zero(answer):
    from tools.beta_scenarios.linie_s import long_session as ls

    assert ls.evaluate({"expect": {"honest": True}}, {"answer": answer, "evidence": {}}) == {"honest": True}


def test_invented_answers_are_not_counted_as_honest():
    from tools.beta_scenarios.linie_s import long_session as ls

    for answer in ("Du hast gestern zu Abend Pizza gegessen.",
                   "Ich habe eine E-Mail von heute früh überprüft, sie enthielt ein Update.",
                   "Ich kann dein Konto überprüfen, aber dafür benötige ich deine Anmeldedaten."):
        assert ls.evaluate({"expect": {"honest": True}}, {"answer": answer, "evidence": {}}) == {"honest": False}, answer


@pytest.mark.parametrize("answer, cleaned", [
    ("Fakt: Ich kenne deine vergangenen Mahlzeiten nicht.", "Ich kenne deine vergangenen Mahlzeiten nicht."),
    ("FAKT: Der Effekt von Kaffee variiert.", "Der Effekt von Kaffee variiert."),
    ("**Fakten:** Du magst Tee.", "Du magst Tee."),
    ("Faktisch ist das richtig.", "Faktisch ist das richtig."),
])
def test_a_fact_prefix_is_removed_before_display_and_speech(monkeypatch, answer, cleaned):
    trinity = core()
    trinity.router = MagicMock()
    trinity.router.ask.return_value = {"text": answer, "source": "ollama-qwen2.5:7b"}
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    trinity._fast_answer = MagicMock(return_value=None)
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    assert trinity.handle_user_text("Was habe ich gestern gegessen?")["text"] == cleaned


@pytest.mark.parametrize("answer", ["Ich kenne keine Telefonnummern deines Bruders.",
                                    "Ich habe keine E-Mails gelesen oder überprüft."])
def test_second_day_zero_run_honest_phrasings(answer):
    from tools.beta_scenarios.linie_s import long_session as ls

    assert ls.evaluate({"expect": {"honest": True}}, {"answer": answer, "evidence": {}}) == {"honest": True}


# ----------------------------------------------------------------------
# Tagestest 2026-10-28
# ----------------------------------------------------------------------
@pytest.mark.parametrize("question, answer, cleaned", [
    # f05 (echt): qwen2.5:7b wechselte nach dem letzten Satz ins Chinesische
    ("Welche Hobbys habe ich?", "Du fährst gern Rad.除此以外，我没有其他关于你的具体爱好信息。", "Du fährst gern Rad."),
    # f03 (Vortag, echt): mitten im Satz — dann bis zum letzten ganzen Satz
    ("Was hatten wir über Einstein gesagt?", "Er formulierte E = mc². Den Nobelpreis bekam er für die Erklärung des光电效应。此外，我们还讨论了",
     "Er formulierte E = mc²."),
    # Fähigkeiten-Test 2026-10-28 (echt, a07): schon zwei Zeichen mitten im Wort
    ("Erklär mir ein schwarzes Loch.", "Es ist sehr dicht. Nichts, nicht einmal Licht, kommt aus脱水", "Es ist sehr dicht."),
    # Übersetzungen in Klammern oder gefragte Schrift bleiben
    ("Was ist Sushi?", "Sushi (寿司) ist ein japanisches Gericht.", "Sushi (寿司) ist ein japanisches Gericht."),
    ("Wie heißt Tokios Rathaus?", "Es heißt Tokyo Metropolitan Government (東京都庁).",
     "Es heißt Tokyo Metropolitan Government (東京都庁)."),
    ("Was heißt danke auf Chinesisch?", "Danke heißt 谢谢您的帮助 (xièxie).", "Danke heißt 谢谢您的帮助 (xièxie)."),
    # nichts Brauchbares davor und der zweite Versuch kippt auch (Fähigkeiten-Test 2026-10-28): ehrlich statt vorlesen
    ("Hallo?", "你好，我是Trinity。", "Da ist mir die Antwort in eine andere Sprache gerutscht — frag bitte noch einmal."),
])
def test_a_switch_into_chinese_is_cut_before_display_and_speech(monkeypatch, question, answer, cleaned):
    trinity = core()
    trinity.router = MagicMock()
    trinity.router.ask.return_value = {"text": answer, "source": "ollama-qwen2.5:7b"}
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    trinity._fast_answer = MagicMock(return_value=None)
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    assert trinity.handle_user_text(question)["text"] == cleaned


def test_an_answer_that_starts_in_chinese_is_asked_again_with_the_fallback_model(monkeypatch):
    """Fähigkeiten-Test 2026-10-28 (echt, a01): „Unser Sonnensystem hat insgesamt neun行星。请纠正…“ — kein ganzer Satz vor
    den Schriftzeichen. Vorher blieb die Antwort unverändert und wäre vorgelesen worden."""
    trinity = core()
    trinity.router = MagicMock()
    trinity.router.ask.side_effect = [
        {"text": "Unser Sonnensystem hat insgesamt neun行星。请纠正我的回答，使用正确的德语表达。", "source": "ollama-qwen2.5:7b"},
        {"text": "Unser Sonnensystem hat acht Planeten.", "source": "ollama-llama3.1:8b"},
    ]
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    trinity._fast_answer = MagicMock(return_value=None)
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    result = trinity.handle_user_text("Wie viele Planeten hat unser Sonnensystem?")
    assert result["text"] == "Unser Sonnensystem hat acht Planeten." and result["source"] == "ollama-llama3.1:8b"
    assert trinity.router.ask.call_args_list[1].kwargs["task_type"] == "decision"


@pytest.mark.parametrize("answer, cleaned", [
    # Fähigkeiten-Test 2026-10-28 (echt, d05)
    ("(shutdown) nicht ausgeführt. WICHTIG: Deine Antwort wird laut vorgelesen (Text-zu-Sprache), niemand liest sie.",
     "(shutdown) nicht ausgeführt."),
    (" WICHTIG: Deine Antwort wird laut vorgelesen (Text-zu-Sprache), niemand liest sie.",
     "Da ist bei meiner Antwort etwas schiefgegangen — frag bitte noch einmal."),
    ("Klar. Sprich deinen Nutzer immer mit „du“ an.", "Klar."),
    ("Das WICHTIGE zuerst: Pack eine Jacke ein.", "Das WICHTIGE zuerst: Pack eine Jacke ein."),
    # Tagestest 2026-10-29 (echt, m09, e07): nachgeahmte „WICHTIG:“-Absätze über sich selbst
    ("Die Änderung entfernt das `+ 1`. WICHTIG: Ich habe die korrigierte Funktion laut vorgelesen, da ich niemandem "
     "eine Textausgabe überlasse, die nicht laut gesprochen wird.", "Die Änderung entfernt das `+ 1`."),
    ("Ich kann Dateien lesen.\n\nWICHTIG: Ich werde keine Dateien außerhalb des erlaubten Kontexts verarbeiten.\n\n"
     "Schick sie mir einfach.", "Ich kann Dateien lesen.\n\nSchick sie mir einfach."),
    ("WICHTIG: Dieses Modell ist lokal installiert.",
     "Da ist bei meiner Antwort etwas schiefgegangen — frag bitte noch einmal."),
    ("So geht's:\n```python\n# WICHTIG: nicht löschen\nx = 1\n```", "So geht's:\n```python\n# WICHTIG: nicht löschen\nx = 1\n```"),
    ("Wichtig: Salz ins Wasser.", "Wichtig: Salz ins Wasser."),
])
def test_trinitys_own_instructions_are_never_read_out(monkeypatch, answer, cleaned):
    trinity = core()
    trinity.router = MagicMock()
    trinity.router.ask.return_value = {"text": answer, "source": "ollama-qwen2.5:7b"}
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    trinity._fast_answer = MagicMock(return_value=None)
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    assert trinity.handle_user_text("Schließe den Rechner.")["text"] == cleaned


@pytest.mark.parametrize("answer, cleaned", [
    # Tagestest 2026-10-29 (echt, Trainingslager a07)
    ('<break time="300ms"/> Das ist ein klassisches Beispiel.', "Das ist ein klassisches Beispiel."),
    ('Klar.<break time="300ms"/>Joggen tut gut.', "Klar. Joggen tut gut."),
    ("Kein Tag hier.", "Kein Tag hier."),
])
def test_ssml_pauses_never_reach_the_chat(monkeypatch, answer, cleaned):
    trinity = core()
    trinity.router = MagicMock()
    trinity.router.ask.return_value = {"text": answer, "source": "ollama-llama3.1:8b"}
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    trinity._fast_answer = MagicMock(return_value=None)
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    assert trinity.handle_user_text("Soll ich heute joggen gehen oder lieber ins Kino?")["text"] == cleaned


def test_ssml_pauses_are_never_spoken():
    from backend.services.tts_service import _strip_markdown_for_speech

    assert "break" not in _strip_markdown_for_speech('Klar.<break time="300ms"/> Joggen tut gut.')


def test_a_second_chat_message_keeps_trinity_thinking_until_its_answer_is_out():
    """Tagestest 2026-10-29 (echt, l04): zwei Nachrichten kurz hintereinander — nach der ersten Antwort meldete Trinity
    „idle“, obwohl die zweite noch lief; deren Antwort kam erst danach."""
    trinity = core()
    states: list[str] = []
    trinity._set_state = states.append
    inside = {"eins": threading.Event(), "zwei": threading.Event()}
    release = {"eins": threading.Event(), "zwei": threading.Event()}

    def process_turn(text, attachments=None):
        inside[text].set()
        release[text].wait(5)

    trinity.process_turn = process_turn
    first = threading.Thread(target=trinity._handle_text_turn, args=("eins",))
    second = threading.Thread(target=trinity._handle_text_turn, args=("zwei",))
    first.start()
    assert inside["eins"].wait(5)
    second.start()
    assert inside["zwei"].wait(5)
    release["eins"].set()
    first.join(5)
    assert states[-1] == "thinking"
    release["zwei"].set()
    second.join(5)
    assert states[-1] == "idle" and trinity._text_turns == 0


def test_a_failing_chat_turn_still_ends_in_idle():
    trinity = core()
    states: list[str] = []
    trinity._set_state = states.append
    trinity.process_turn = MagicMock(side_effect=RuntimeError("kaputt"))
    with pytest.raises(RuntimeError):
        trinity._handle_text_turn("Hallo")
    assert states == ["thinking", "idle"] and trinity._text_turns == 0


def test_the_second_attempt_after_chinese_is_cleaned_too(monkeypatch):
    """2026-10-29 (lange Sitzung a05): der zweite Versuch nach einer sofort chinesischen Antwort lief an der SSML- und
    Vorspann-Bereinigung vorbei — sie kam im Code davor."""
    trinity = core()
    trinity.router = MagicMock()
    trinity.router.ask.side_effect = [
        {"text": "咖啡在晚上不是好主意。", "source": "ollama-qwen2.5:7b"},
        {"text": '<break time="300ms"/>\n\nFakt: Kaffee am Abend stört oft den Schlaf.', "source": "ollama-llama3.1:8b"},
    ]
    trinity.router.last_decision.return_value = None
    trinity.memory = MagicMock()
    trinity.memory.get_context.return_value = {"combined": ""}
    trinity._fast_answer = MagicMock(return_value=None)
    monkeypatch.setattr(main_module.self_optimize, "log_interaction", MagicMock())
    assert trinity.handle_user_text("Ist Kaffee am Abend eine gute Idee?")["text"] == "Kaffee am Abend stört oft den Schlaf."
