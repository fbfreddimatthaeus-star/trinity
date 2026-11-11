"""Stimmen und Spracherkennung für möglichst alle Sprachen (Nutzer-Auftrag 2026-11-12): Katalog nur mit kommerziell
nutzbaren Lizenzen, Erkennung unter den gewählten Sprachen, Antwortsprache, Stimme je Sprache, Settings → Sprachen.
Keine echten Modelle, keine Downloads."""
from __future__ import annotations

import re
from unittest.mock import MagicMock

from backend.services import language, piper_voices
from backend.services.tts_service import TTSService
from backend.tests.test_main_panels import ask, make_core

ALLOWED_LICENSES = re.compile(r"^(CC0|gemeinfrei|CC BY(-SA)? [34]\.0|MIT|Apache-2\.0|Unlicense)$")


def test_catalog_has_one_licensed_voice_per_language_with_a_pinned_hash():
    langs = {v["lang"] for v in piper_voices.VOICES.values()}
    assert langs == set(language.NAMES) and len(langs) == 32
    for key, voice in piper_voices.VOICES.items():
        assert ALLOWED_LICENSES.match(voice["license"]), key               # nie NC, GPL oder „unbekannt“
        assert re.fullmatch(r"[0-9a-f]{64}", voice["sha256"]), key
        assert key.startswith(f"{voice['lang']}_")
    assert piper_voices.voice_for("de") == "de_DE-kerstin-low"
    assert piper_voices.voice_for("fr") == "fr_FR-siwis-medium"
    assert piper_voices.voice_for("tr") is None                             # nur NC-Stimmen: keine
    assert [v["id"] for v in piper_voices.catalog()] == ["de_DE-kerstin-low", "de_DE-thorsten-medium"]   # Setup
    assert len(piper_voices.catalog(None)) == 33


def test_detection_only_among_the_chosen_languages():
    chosen = ["de", "en", "fr", "es", "it", "pl", "ru", "uk", "nl", "sv", "zh", "el", "pt", "cs"]
    for text, want in [("Bonjour, comment ça va aujourd'hui ?", "fr"), ("Hola, ¿qué tiempo hace hoy?", "es"),
                       ("Ciao, come stai oggi?", "it"), ("Dzień dobry, jak się masz?", "pl"),
                       ("Привет, как дела?", "ru"), ("Привіт, як справи?", "uk"), ("Hoe laat is het nu?", "nl"),
                       ("Hur mår du idag?", "sv"), ("你好，今天天气怎么样？", "zh"), ("Γεια σου, τι κάνεις;", "el"),
                       ("Olá, como você está?", "pt"), ("Wie spät ist es?", "de"), ("What time is it?", "en"),
                       ("Öffne YouTube", "de"), ("OK", "de")]:
        assert language.detect_among(text, chosen, default="de") == want, text
    # nur Deutsch/Englisch gewählt: genau wie bisher, Französisch wird nicht erkannt
    assert language.detect_among("Bonjour, comment ça va ?", ["de", "en"], default="de") == "de"
    assert language.detect_among("What time is it?", ["de", "en"]) == "en"
    assert language.detect_among("Привет", ["de", "en"], default="de") == "de"


def test_reply_instruction_and_fixed_messages():
    assert language.reply_instruction("de") == ""
    assert language.reply_instruction("en") == language.ENGLISH_REPLY_INSTRUCTION
    assert "Answer in French" in language.reply_instruction("fr") and "Français" in language.reply_instruction("fr")
    assert language.reply_instruction("xx") == ""
    assert [language.fixed_message_language(code) for code in ("de", "en", "fr", None)] == ["de", "en", "en", "de"]


def test_other_languages_speak_with_their_own_voice_or_stay_silent(monkeypatch):
    svc = TTSService({"tts": {"engine": "piper"}})
    spoken = []
    monkeypatch.setattr(svc, "_speak_piper", lambda text, interrupt_event, voice=None: spoken.append(voice) or True)
    monkeypatch.setattr(svc, "_speak_pyttsx3", lambda *a, **k: spoken.append("windows") or True)
    monkeypatch.setattr(svc, "_speak_kokoro", MagicMock(side_effect=RuntimeError("kein kokoro")))
    installed = {"fr_FR-siwis-medium", "en_GB-alba-medium", "de_DE-kerstin-low"}
    monkeypatch.setattr(piper_voices, "installed", lambda voice: voice in installed)
    svc.turn_language = "fr"
    assert svc.speak("Bonjour, il fait beau aujourd'hui et je suis là.") is True
    assert spoken == ["fr_FR-siwis-medium"]
    svc.turn_language = "it"                                                # Italienisch ohne geladene Stimme
    assert svc.speak("Ciao, come stai oggi? Molto bene, grazie.") is True    # „fertig“: der Voice Loop läuft weiter
    assert spoken == ["fr_FR-siwis-medium"] and svc.missing_voice == "it"    # nie die deutsche oder Windows-Stimme
    svc.turn_language = "en"                                                # Englisch ohne kokoro: englische Piper-Stimme
    svc.speak("What time is it right now?")
    assert spoken[-1] == "en_GB-alba-medium"
    svc.turn_language = "de"
    svc.speak("Wie spät ist es gerade?")
    assert spoken[-1] is None                                               # Deutsch: die eingestellte Stimme


def test_settings_languages_panel_lists_saves_and_routes_the_reply_language(monkeypatch):
    saved = []
    monkeypatch.setattr("backend.main.update_settings", lambda patch: saved.append(patch) or True)
    core = make_core()
    core.stt.languages = ["de", "en"]
    info = ask(core, {"type": "languages_get"})[0]
    assert info["type"] == "languages_info" and len(info["languages"]) == 32
    first = info["languages"][:2]
    assert [row["code"] for row in first] == ["de", "en"] and first[0]["primary"] is True    # gewählte zuerst
    french = next(row for row in info["languages"] if row["code"] == "fr")
    assert french["enabled"] is False and french["voice"]["id"] == "fr_FR-siwis-medium"
    assert french["voice"]["license"] == "CC BY 4.0"

    assert ask(core, {"type": "languages_set", "languages": []})[0]["ok"] is False
    replies = ask(core, {"type": "languages_set", "languages": ["fr", "en", "de", "klingonisch"]})
    assert replies[0]["ok"] is True and saved == [{"stt": {"languages": ["de", "fr", "en"]}}]   # Deutsch bleibt vorn
    assert core.stt.languages == ["de", "fr", "en"]

    core._conversation_language = "de"
    assert core._reply_language("Bonjour, comment ça va aujourd'hui ?") == "fr"
    core.notice = MagicMock()
    monkeypatch.setattr(piper_voices, "installed", lambda voice: False)
    core._note_missing_voice("fr")
    assert "Französisch" in core.notice.call_args.args[1] and "Settings → Sprachen" in core.notice.call_args.args[1]
    core.notice.reset_mock()
    core._note_missing_voice("de")
    core._note_missing_voice("en")
    core.notice.assert_not_called()
