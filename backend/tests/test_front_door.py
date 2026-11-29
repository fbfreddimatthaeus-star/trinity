"""Sekretär-Vordertür (Anhang D.2, D.10 Schritt 3a): Regeln zuerst, Jev nur bei Unsicherheit, im Zweifel lokal."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.agents.orchestrator import classify_intent
from backend.services import front_door
from backend.services.front_door import decide


class FakeJev:
    enabled = True

    def __init__(self, option="wissen", confidence=0.9, usable=True, error=None):
        self.answer = SimpleNamespace(option=option, confidence=confidence, usable=usable)
        self.error = error
        self.asked = 0

    def choose(self, question, options, context="", timeout=None):
        self.asked += 1
        if self.error:
            raise self.error
        assert set(options) == {"lokal", "wissen", "denken", "code"}
        return self.answer


@pytest.mark.parametrize("text, klass, reason", [
    ("Öffne den Taschenrechner", "eingebaut", "Befehl windows"),
    ("Wann ist mein Zahnarzttermin?", "lokal", "persoenlich"),
    ("Welches Modell benutzt du gerade?", "lokal", "trinity"),
    ("Erzähl mir einen Witz", "lokal", "gespraech"),
    ("Ich habe einen Traceback mit KeyError, was bedeutet das?", "code", "Code-Wort"),
    ("Was ist 17 mal 23?", "denken", "Rechnen/Logik"),
])
def test_clear_cases_are_decided_by_rules_without_the_model(text, klass, reason):
    jev = FakeJev()
    decision = decide(text, jev=jev)
    assert (decision.klass, decision.by, decision.reason) == (klass, "regel", reason)
    assert jev.asked == 0


def test_personal_content_is_marked_private_but_keeps_its_class():
    decision = decide("Ich habe 1000 Euro zu 3 Prozent Zinsen angelegt. Wie viel habe ich nach 5 Jahren?")
    assert decision.klass == "denken" and decision.private is True


def test_attachments_large_go_to_the_big_context_small_stay_local():
    assert decide("Fasse das zusammen", attachment_chars=40000).klass == "gross"
    small = decide("Was steht in der Datei?", attachment_chars=900)
    assert small.klass == "lokal" and small.private


def test_uncertain_cases_ask_the_model_and_fall_back_to_local():
    assert decide("Was ist die Hauptstadt von Australien?", jev=FakeJev("wissen", 0.95)).klass == "wissen"
    for jev in (FakeJev("wissen", 0.4), FakeJev(usable=False), FakeJev(error=RuntimeError("Ollama weg")),
                FakeJev("unbekannt", 0.99), None):
        decision = decide("Was ist die Hauptstadt von Australien?", jev=jev)
        assert (decision.klass, decision.by) == ("lokal", "rueckfall"), jev
    assert decide("Was ist die Hauptstadt von Australien?", jev=FakeJev(), use_model=False).by == "rueckfall"


def test_knowledge_questions_about_weather_are_not_weather_reports():
    assert classify_intent("Wie wird das Wetter morgen?") == "weather"
    assert classify_intent("Regnet es heute?") == "weather"
    assert classify_intent("Was ist der Unterschied zwischen Wetter und Klima?") == "chat"


def test_the_measurement_sets_use_only_known_classes():
    data = json.loads((Path(__file__).resolve().parents[2] / "tools" / "beta_scenarios" / "linie_s"
                       / "weiche_offen.json").read_text(encoding="utf-8"))
    assert len(data["anfragen"]) >= 50
    assert {item["soll"] for item in data["anfragen"]} == set(front_door.CLASSES)


# ---- D.10 Schritt 3c: Vordertür an den Antworten ----
def _wired_core(monkeypatch, chain_entries=None, behavior=None):
    from unittest.mock import MagicMock

    import backend.main as main_module

    from backend.services.decisions import Choice
    from backend.tests.test_main_routing import _core

    core = _core()
    core.router.ask = MagicMock(return_value={"text": "lokal", "source": "ollama-qwen2.5:7b"})
    core.cloud.call_sync = MagicMock(return_value={"text": "Groq", "provider": "groq"})

    def choose(question, options, context="", timeout=None):
        if "lokal" in options:                     # Weiche: Klasse
            return Choice(option="wissen", confidence=0.9, probabilities={"wissen": 0.9}, method="logprobs")
        return Choice(option="allgemein", confidence=0.9, probabilities={"allgemein": 0.9}, method="logprobs")

    core.decision_engine = MagicMock(enabled=True)
    core.decision_engine.choose.side_effect = choose
    core.settings["specialists"] = {"enabled": True, "roles": {"fast": {"enabled": True}}}   # Opt-in des Nutzers
    monkeypatch.setattr(main_module, "load_settings", lambda: core.settings)           # statt der Datei
    if chain_entries is not None:
        core.settings["front_door"] = {"chains": {"wissen": chain_entries}}
    if behavior is not None:
        from backend.tests.test_setup_profile import bundle_standard
        core.settings["setup"] = {"behavior": behavior}
        bundle_standard()                          # Standardprofil wirkt, die Wahl sind seine Parameter (5b)
    return core


def test_knowledge_questions_follow_the_chain_and_carry_the_style(monkeypatch):
    behavior = {"address": "sie", "tone": "sachlich", "length": "kurz", "humor": False, "name": "Ana"}
    core = _wired_core(monkeypatch, behavior=behavior)
    result = core.handle_user_text("Was ist die Hauptstadt von Australien?", task_type="default")
    assert result["text"] == "Groq" and result["source"] == "cloud-groq" and result["klass"] == "wissen"
    sent = core.cloud.call_sync.call_args.args[2][0]["content"]
    assert sent.endswith("Was ist die Hauptstadt von Australien?") and "„Sie“" in sent and "Ana" not in sent
    assert core.cloud.call_sync.call_args.kwargs["task_type"] == "chat"      # weiter durch die Schleuse


def test_a_local_first_chain_keeps_the_answer_local(monkeypatch):
    core = _wired_core(monkeypatch, [{"provider": "ollama", "model": "qwen2.5:7b"}, {"provider": "groq", "model": "openai/gpt-oss-120b"}])
    assert core.handle_user_text("Was ist die Hauptstadt von Australien?", task_type="default")["text"] == "lokal"
    core.cloud.call_sync.assert_not_called()


def test_failure_falls_back_along_the_chain_and_personal_or_other_classes_stay_local(monkeypatch):
    core = _wired_core(monkeypatch)
    core.cloud.call_sync.side_effect = RuntimeError("HTTP 429")
    assert core.handle_user_text("Was ist die Hauptstadt von Australien?", task_type="default")["text"] == "lokal"
    core.cloud.call_sync.reset_mock(side_effect=True)
    for text in ("Was ist 17 mal 23?",                          # denken: Voreinstellung nur lokal
                 "Erzähl mir einen Witz",                        # Gespräch
                 "Wann ist mein Zahnarzttermin?"):               # persönlich
        assert core.handle_user_text(text, task_type="default")["text"] == "lokal", text
    core.cloud.call_sync.assert_not_called()



def test_nothing_leaves_without_opt_in_or_with_the_data_gate_off(monkeypatch):
    """Sicherheitsprüfung 2026-11-09: die Kette bestimmt die Reihenfolge, nie die Erlaubnis."""
    import backend.main as main_module

    for extra in ({"specialists": {"enabled": False}}, {"specialists": {"enabled": True, "roles": {"fast": {"enabled": False}}}},
                  {"data_gate": {"enabled": False}}):
        core = _wired_core(monkeypatch)
        settings = {**core.settings, **extra}
        monkeypatch.setattr(main_module, "load_settings", lambda s=settings: s)
        assert core.handle_user_text("Was ist die Hauptstadt von Australien?", task_type="default")["text"] == "lokal", extra
        core.cloud.call_sync.assert_not_called()
