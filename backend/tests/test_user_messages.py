"""Tests für user_messages (Beta 1.3/1.4/1.6/2.2/2.3) — die Formulierungen aus
dem Auftrag müssen wörtlich stimmen, und keine Meldung darf technischen
Jargon (Exception-Namen, Codes, Traceback) enthalten."""
from __future__ import annotations

import re

import pytest

from backend.services import user_messages as um

TECHNICAL_JARGON = re.compile(
    r"Traceback|Exception|Error\b|ConnectionRefused|HTTP \d{3}|WebSocket|errno|0x[0-9a-f]+|NoneType",
    re.IGNORECASE,
)


def test_texts_from_the_task_are_verbatim():
    assert um.NO_MICROPHONE_CHAT == "Kein Mikrofon erkannt. Bitte Mikrofon anschließen und Trinity neu starten."
    assert um.NO_MICROPHONE_SPOKEN == "Kein Mikrofon gefunden. Bitte prüfe deine Audio-Einstellungen."
    assert um.API_KEY_MISSING == "Kein API Key hinterlegt. Bitte im Setup eingeben."
    assert um.WAKE_WORD_HINT == "Wake-Word nicht erkannt? Versuche Win+J oder erhöhe die Mikrofon-Lautstärke."
    assert um.BUDGET_EXHAUSTED == "Tageslimit für Claude API erreicht. Ich nutze nur noch lokale Modelle."
    assert um.TTS_SLOW == "Sprachausgabe dauert länger wegen CPU-Modus — Text erscheint trotzdem sofort im Chat."
    assert um.ollama_down(True) == "Ollama nicht erreichbar — lokale Modelle deaktiviert, nutze Claude API als Fallback"
    assert um.model_missing("qwen2.5:14b") == "Modell qwen2.5:14b nicht gefunden. Bitte `ollama pull qwen2.5:14b` ausführen."
    assert um.local_unavailable(True) == "Lokales KI-Modell nicht verfügbar. Fallback auf Claude API aktiv."
    assert um.local_timeout("claude") == "Das lokale Modell braucht länger als erwartet — ich wechsle auf Claude."


def test_no_message_claims_claude_fallback_without_a_key():
    """Kernregel: nie einen Fallback behaupten, den es nicht gibt."""
    for text in (um.ollama_down(False), um.local_unavailable(False), um.ram_critical(1.0, False)):
        assert "Fallback auf Claude" not in text
        assert "nutze Claude API" not in text
        assert "Ich nutze solange Claude" not in text
        assert "kein API Key" in text or "Ohne API Key" in text


def test_ram_texts_show_the_measured_value():
    assert "3.2 GB" in um.ram_low(3.2)
    assert "0.4 GB" in um.ram_critical(0.4, True)


@pytest.mark.parametrize(
    "failure, has_claude, expected_fragment",
    [
        ({"local": ["unreachable"], "claude": "not_configured"}, False, "kein API Key hinterlegt"),
        ({"local": ["unreachable"], "claude": "connection"}, True, "Internetverbindung"),
        ({"local": ["memory"], "claude": "not_configured"}, False, "Arbeitsspeicher"),
        ({"local": ["memory"], "claude": "connection"}, True, "Arbeitsspeicher"),
        ({"local": ["model_missing"], "claude": "not_configured"}, False, "ollama pull"),
        ({"local": ["timeout"], "claude": "not_configured"}, False, "zu langsam"),
        ({"local": ["timeout"], "claude": "auth"}, True, "Key"),
        ({"local": ["timeout"], "claude": "budget"}, True, "Tageslimit"),
    ],
)
def test_no_answer_possible_names_the_real_cause(failure, has_claude, expected_fragment):
    assert expected_fragment in um.no_answer_possible(failure, has_claude)


def test_no_answer_possible_unknown_cause_returns_none():
    """Nichts erfinden: ohne belegte Ursache behält der Aufrufer den alten Text."""
    assert um.no_answer_possible({"local": [], "claude": None}, True) is None
    assert um.no_answer_possible({"local": ["other"], "claude": "error"}, True) is None


def test_no_technical_jargon_in_any_message():
    samples = [
        um.NO_MICROPHONE_CHAT, um.NO_MICROPHONE_SPOKEN, um.MICROPHONE_BACK, um.WAKE_WORD_HINT,
        um.API_KEY_MISSING, um.API_KEY_INVALID, um.ollama_back(), um.TTS_SLOW, um.BUDGET_EXHAUSTED,
        um.model_missing("qwen2.5:14b"), um.OLLAMA_RESTARTING, um.ollama_down(False, installed=False),
    ]
    for has_claude in (True, False):
        samples += [um.ollama_down(has_claude), um.local_unavailable(has_claude), um.ram_critical(1.5, has_claude)]
    samples += [um.ram_low(3.0)] + [um.local_timeout(step) for step in ("claude", "local", "none")]
    for kind in ("unreachable", "memory", "model_missing", "timeout", "other"):
        for claude in (None, "not_configured", "auth", "budget", "connection"):
            text = um.no_answer_possible({"local": [kind], "claude": claude}, has_claude=claude != "not_configured")
            if text:
                samples.append(text)
    for text in samples:
        assert not TECHNICAL_JARGON.search(text), f"technischer Jargon in: {text!r}"


# ----------------------------------------------------------------------
# Block 3 — Modell-Label, ehrliche Schließen-Meldungen
# ----------------------------------------------------------------------
def test_model_label_for_local_models():
    assert um.model_label("ollama-qwen2.5:14b") == "qwen2.5:14b · lokal"
    assert um.model_label("ollama-qwen2.5-coder:14b") == "qwen2.5-coder:14b · lokal"


def test_model_label_for_claude_drops_the_version_number():
    assert um.model_label("claude", "claude-sonnet-4-6") == "claude-sonnet · API"
    assert um.model_label("claude", "claude-opus-5") == "claude-opus · API"
    assert um.model_label("claude", "claude-haiku-4-5-20251001") == "claude-haiku · API"
    assert um.model_label("claude", "claude-3-5-sonnet-20241022") == "claude-sonnet · API"


def test_model_label_for_unusual_claude_names_never_crashes():
    assert um.model_label("claude", "") == "claude · API"
    assert um.model_label("claude", None) == "claude · API"
    assert um.model_label("claude", "irgendwas-anderes") == "irgendwas-anderes · API"


def test_model_label_is_none_when_there_is_nothing_honest_to_show():
    for source in (None, "", "fallback", "orchestrator", "quick", "ollama-", 42):
        assert um.model_label(source, "claude-sonnet-4-6") is None, source


def test_close_app_messages_are_honest_about_every_outcome():
    assert um.close_app_result("closed", "Chrome") == "Chrome geschlossen."
    assert um.close_app_result("not_running", "Chrome") == "Chrome läuft gerade nicht."
    assert "noch offen" in um.close_app_result("still_open", "Word")
    assert "speichern" in um.close_app_result("still_open", "Word")
    assert "überlasse ich dir" in um.close_app_result("protected", "Explorer")


def test_close_app_unknown_outcome_says_it_cannot_instead_of_confirming():
    """Nie eine Bestätigung erfinden: alles Unbekannte heißt "kann ich nicht"."""
    exact = "Ich kann Apps aktuell nicht schließen — das musst du manuell tun."
    assert um.CLOSE_APP_UNAVAILABLE == exact
    for outcome in ("unavailable", "", "irgendwas", None):
        assert um.close_app_result(outcome, "Chrome") == exact


def test_close_app_message_without_a_name_still_reads_well():
    assert um.close_app_result("closed", "") == "Die App ist geschlossen."
    assert um.close_app_result("closed", "  ") == "Die App ist geschlossen."
    assert um.close_app_result("still_open", "").startswith("Ich habe die App zum Schließen aufgefordert")
    assert um.close_app_result("not_running", None) == "Die App läuft gerade nicht."


def test_ollama_not_installed_names_the_way_to_install_it():
    """Anhang D.9.3: Fehlermeldungen nennen die nächste Handlung."""
    text = um.ollama_down(False, installed=False)
    assert "nicht installiert" in text and "„Ollama installieren“" in text
    assert um.ollama_down(True, installed=True) == um.ollama_down(True)


# „starte Selbstentwicklung“ in Anführungszeichen ist der Befehl, keine Anrede
_DU = re.compile(r"\b(du|Du|dein\w*|Dein\w*|dich|dir)\b|(?<!„)\b(prüfe|starte|frag|sag|schau|schließe|versuch|Trage|Schau|Sag)\b(?!\s+ich)")


def test_fixed_messages_have_a_sie_form_without_du_left():
    """D.5 / Rundgang D.9.1 P3 (2026-11-10): wer im Setup „Sie“ wählt, wird auch in festen Meldungen gesiezt."""
    texts = [um.NO_MICROPHONE_SPOKEN, um.API_KEY_INVALID, um.ONBOARDING_GREETING, um.ONBOARDING_CLOSING,
             um.CLOSE_APP_UNAVAILABLE, um.BROWSER_NOT_FOUND, um.FOREIGN_SCRIPT_ANSWER, um.ANSWER_GARBLED,
             um.SELF_DEV_ONLY_ON_COMMAND, um.NO_LIVE_DATA, um.UNKNOWN_PAST_EVENT,
             um.close_app_result("still_open", "Word"), um.close_app_result("protected", "Explorer"),
             um.no_answer_possible({"local": ["unreachable"], "claude": "unreachable"}, True),
             um.no_answer_possible({"local": ["memory"]}, True), um.no_answer_possible({"local": ["timeout"]}, False),
             "Ich hab dir Code geschrieben — schau ins Chat-Fenster.", "Zeig ich dir auf dem zweiten Bildschirm.",
             "Das Display läuft gerade nicht — starte es mit start-trinity-display.bat, dann zeig ich's dir dort."]
    texts += [t for t in vars(um).values() if isinstance(t, str) and "settings.json ist kein gültiges JSON" in t]
    for text in texts:
        assert _DU.search(text), text                      # die Liste enthält wirklich du-Texte
        assert not _DU.search(um.to_sie(text)), um.to_sie(text)
    assert um.to_sie(um.UNKNOWN_PAST_EVENT) == ("Das weiß ich nicht — davon haben Sie mir nichts erzählt. Wenn Sie mögen, "
                                               "merke ich es mir.")
    assert um.to_sie("Ich habe den Rechner geöffnet.") == "Ich habe den Rechner geöffnet."   # Unbekanntes bleibt


def test_english_replies_use_english_app_names():
    """Fähigkeiten-Lauf 2026-11-11 (d06): „Open the calculator.“ -> „Opened Rechner.“ — der Name kam aus der App-Liste."""
    assert um.to_english("Rechner geöffnet.") == "Opened Calculator."
    assert um.to_english("Konnte Rechner nicht öffnen.") == "Couldn't open Calculator."
    assert um.to_english("Spotify geöffnet.") == "Opened Spotify."
    assert um.to_english("Rechner") == "Rechner"                 # nur in bekannten Rückmeldungen, nie frei im Text
