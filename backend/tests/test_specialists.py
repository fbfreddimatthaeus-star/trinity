"""Linie Z, Schritt 3a — Spezialisten-Routing: vorbereitet, alles aus, nichts geht hinaus (Attrappen)."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.services import specialists
from backend.services.decisions import Choice
from backend.services.specialists import LOCAL, ROLES, SpecialistRouter

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def settings(enabled=True, conversation=False, **roles):
    return {"specialists": {"enabled": enabled, "allow_conversation": conversation,
                            "roles": {name: {"enabled": True, **cfg} for name, cfg in roles.items()}}}


def cloud(models=(), usable=True):
    fake = MagicMock()
    fake.is_usable.return_value = usable
    fake.list_models.return_value = {"ok": True, "models": list(models)}
    return fake


def test_example_settings_have_every_role_switched_off():
    example = json.loads((PROJECT_ROOT / "config" / "settings.example.json").read_text(encoding="utf-8"))["specialists"]
    assert example["enabled"] is False and example["allow_conversation"] is False
    assert set(example["roles"]) == set(ROLES) and not any(r["enabled"] for r in example["roles"].values())


def test_default_is_local_and_nothing_is_reachable():
    router = SpecialistRouter({}, cloud=cloud(["x/coder:free"]))
    assert router.pick_role("Schreib mir eine Funktion") == (LOCAL, 1.0)
    assert all(row["active"] is False and row["detail"] == "Spezialist ausgeschaltet" for row in router.status())


def test_without_the_data_gate_nothing_leaves_the_device():
    config = {**settings(code={}), "data_gate": {"enabled": False}}
    router = SpecialistRouter(config, cloud=cloud(["x/coder:free"]))
    assert router.target("code") == (None, "Datenschleuse abgeschaltet (data_gate.enabled)")
    assert specialists.data_gate_active({}) is True                 # seit Phase 2 standardmäßig an


@pytest.fixture
def gate_open(monkeypatch):
    monkeypatch.setattr(specialists, "data_gate_active", lambda *a, **k: True)


def test_model_is_resolved_at_runtime_and_openrouter_only_free(gate_open):
    listing = ["poolside/laguna-s-2.1", "poolside/laguna-s-2.1:free", "mistral/codestral:free"]
    router = SpecialistRouter(settings(code={}), cloud=cloud(listing))
    assert router.target("code") == ("openrouter", "poolside/laguna-s-2.1:free")
    router = SpecialistRouter(settings(code={"model": "eigenes/modell:free"}), cloud=cloud(listing))
    assert router.target("code") == ("openrouter", "eigenes/modell:free")          # settings.json gewinnt


def test_conversations_go_to_groq_only_other_conversation_roles_need_a_decision(gate_open):
    """Nutzer-Entscheidung 2026-10-22: Groq darf Gespräche bekommen (Eil-/Sprachantworten), sonst niemand."""
    router = SpecialistRouter(settings(fast={}, evaluate={}), cloud=cloud(["llama-3.3-70b-versatile", "x/respan:free"]))
    assert router.target("fast") == ("groq", "llama-3.3-70b-versatile")
    assert router.target("evaluate")[0] is None and "allow_conversation" in router.target("evaluate")[1]
    closed = {**settings(fast={}), "data_gate": {"conversation_providers": []}}
    assert SpecialistRouter(closed, cloud=cloud(["llama-3.3-70b-versatile"])).target("fast")[0] is None
    router = SpecialistRouter(settings(conversation=True, evaluate={}), cloud=cloud(["x/respan:free"]))
    assert router.target("evaluate") == ("openrouter", "x/respan:free")


def test_only_architecture_models_and_gemini_uses_the_configured_successor(gate_open):
    listing = ["qwen/qwen3-coder:free", "nvidia/nemotron-3-super-120b-a12b:free", "cohere/north-mini-code:free"]
    assert SpecialistRouter(settings(code={}), cloud=cloud(listing)).target("code") == \
        ("openrouter", "cohere/north-mini-code:free")
    assert SpecialistRouter(settings(code={}), cloud=cloud(listing[:2])).target("code")[0] is None
    gemini = ["gemini-2.5-flash", "gemini-3.8-flash"]                # 2.5 gelistet, aber für neue Nutzer 404
    config = {**settings(large_context={}), "api_providers": {"gemini": {"default_model": "gemini-3.8-flash"}}}
    assert SpecialistRouter(config, cloud=cloud(gemini)).target("large_context") == ("gemini", "gemini-3.8-flash")


def test_unusable_provider_or_no_matching_model_stays_local(gate_open):
    assert SpecialistRouter(settings(code={}), cloud=cloud(usable=False)).target("code")[0] is None
    reason = SpecialistRouter(settings(code={}), cloud=cloud(["teuer/coder"])).target("code")[1]
    assert "kein passendes Modell" in reason


def test_the_local_orchestrator_picks_the_role_via_jev():
    decisions = MagicMock()
    decisions.choose.return_value = Choice(option="code", probabilities={"code": 0.9, LOCAL: 0.1}, confidence=0.9,
                                           method="logprobs")
    router = SpecialistRouter(settings(code={}, research={}), decisions=decisions)
    assert router.pick_role("Schreib mir einen Parser") == ("code", 0.9)
    options = decisions.choose.call_args.args[1]
    assert set(options) == {LOCAL, "code", "research"}
    decisions.choose.return_value = Choice()                                         # Modell weg -> lokal
    assert router.pick_role("x") == (LOCAL, 0.0)


# ----------------------------------------------------------------------
# Selbstentwicklung über den Code-Spezialisten (Opt-in, Hardware-Regel der Zieldatei)
# ----------------------------------------------------------------------
def _code_router(config, cloud_fake):
    from backend.services.specialists import CodeSpecialistRouter

    local = MagicMock()
    local.ask.return_value = {"text": "lokal", "source": "ollama-qwen2.5:7b"}
    local.code_model = "qwen2.5:7b"
    return CodeSpecialistRouter(local, cloud_fake, lambda: config), local


def test_code_specialist_is_off_by_default_and_everything_stays_local(gate_open):
    fake = cloud(["poolside/laguna-s-2.1:free"])
    router, local = _code_router({}, fake)
    assert router.ask("sys", [{"role": "user", "content": "x"}], task_type="code")["source"] == "ollama-qwen2.5:7b"
    fake.call_sync.assert_not_called()
    assert router.code_model == "qwen2.5:7b"                       # sonst wie der lokale Router


def test_opted_in_code_goes_to_laguna_through_the_cloud_service_and_falls_back_locally(gate_open):
    fake = cloud(["poolside/laguna-s-2.1:free"])
    fake.call_sync.return_value = {"text": "FUNKTION: f\n...", "provider": "openrouter"}
    router, local = _code_router(settings(code={}), fake)
    result = router.ask("sys", [{"role": "user", "content": "Aufgabe"}], task_type="code", extended_timeout=True)
    assert result == {"text": "FUNKTION: f\n...", "source": "cloud-openrouter", "model": "poolside/laguna-s-2.1:free"}
    assert fake.call_sync.call_args.args[:2] == ("openrouter", "poolside/laguna-s-2.1:free")
    assert fake.call_sync.call_args.kwargs["task_type"] == "code"      # die Schleuse prüft task_type "code"
    local.ask.assert_not_called()
    fake.call_sync.side_effect = RuntimeError("HTTP 429")
    assert router.ask("sys", [{"role": "user", "content": "Aufgabe"}], task_type="code")["text"] == "lokal"
    router.ask("sys", [{"role": "user", "content": "Hallo"}], task_type="chat")
    assert local.ask.call_args.kwargs["task_type"] == "chat"


def test_code_specialist_tries_the_architecture_backup_before_going_local(gate_open):
    """Haupt-Modell Laguna S 2.1, Backup North Mini Code (Architektur) — erst danach lokal."""
    fake = cloud(["cohere/north-mini-code:free", "poolside/laguna-s-2.1:free", "x/other-coder:free"])
    fake.call_sync.side_effect = [RuntimeError("HTTP 429"), {"text": "FUNKTION: f\n..."}]
    router, local = _code_router(settings(code={}), fake)
    result = router.ask("sys", [{"role": "user", "content": "Aufgabe"}], task_type="code")
    assert [c.args[1] for c in fake.call_sync.call_args_list] == ["poolside/laguna-s-2.1:free",
                                                                  "cohere/north-mini-code:free"]
    assert result["model"] == "cohere/north-mini-code:free" and not local.ask.called
    fake.call_sync.side_effect = [RuntimeError("weg"), {"text": "  "}]
    assert router.ask("sys", [{"role": "user", "content": "Aufgabe"}], task_type="code")["text"] == "lokal"


# ----------------------------------------------------------------------
# Rolle "fast" im Gespräch (Nutzer-Entscheidung 2026-10-22): kurze Fragen zuerst zu Groq (gpt-oss-120b)
# ----------------------------------------------------------------------
def test_general_questions_may_go_to_groq_personal_trinity_memory_and_followups_stay_local():
    from backend.services.specialists import fast_local_reason

    for text in ("Wie viele Beine hat eine Spinne?", "Erzähl mir was über die Rüstungsindustrie in Kassel.",
                 "Kannst du mir sagen, wie hoch der Eiffelturm ist?", "What is the capital of Australia?",
                 "Tell me a joke", "Wie spät ist es?"):
        assert fast_local_reason(text) is None, text
    for text, reason in (("Was esse ich gern?", "persoenlich"), ("Hast du meine Termine?", "persoenlich"),
                         ("Welches Modell nutzt du?", "trinity"), ("What model do you use?", "trinity"),
                         ("Who are you?", "trinity"), ("Und warum?", "anschluss"),
                         ("Weißt du noch, was ich gestern gesagt habe?", "gedaechtnis"), ("x" * 301, "lang")):
        assert fast_local_reason(text) == reason, text


def test_fast_role_resolves_gpt_oss_on_groq(gate_open):
    router = SpecialistRouter(settings(fast={}), cloud=cloud(["openai/gpt-oss-20b", "openai/gpt-oss-120b", "allam-2-7b"]))
    assert router.target("fast") == ("groq", "openai/gpt-oss-120b")


def test_a_pronoun_alone_is_only_maybe_personal_life_words_and_possessives_stay_local():
    """Fähigkeiten-Test 2026-10-28 (echt): „Wie viele Planeten hat unser Sonnensystem?“ -> lokal „neun“, „Wie öffne ich
    den Task-Manager?“ -> erfundener Befehl. Ein Pronomen allein heißt nur „vielleicht persönlich“ — Jev entscheidet."""
    from backend.services.specialists import fast_local_reason

    for text in ("Wie viele Planeten hat unser Sonnensystem?", "Wie öffne ich den Task-Manager?",
                 "Wie koche ich Spaghetti?", "Wann stellen wir in Deutschland auf Winterzeit um?",
                 "Wo finde ich in Windows die Systemsteuerung?", "How do I take a screenshot on Windows?",
                 "Kann ich Kaffee einfrieren?"):
        assert fast_local_reason(text) == "pronomen", text
    for text in ("Was esse ich gern?", "Was machen wir heute?", "Wie geht es meiner Schwester?",
                 "Wann habe ich morgen den Termin?", "Wie heiße ich?", "Wo wohne ich?", "What is my test plant called?",
                 "Was mache ich, wenn mein PC hängt?", "Ich habe Kopfschmerzen, was soll ich tun?",
                 "Wir fahren nächste Woche nach Rom, was sollen wir mitnehmen?"):
        assert fast_local_reason(text) == "persoenlich", text


def test_a_why_question_is_a_follow_up_only_when_short_or_with_a_referent():
    """Nutzer-Entscheidung 2026-10-29: Erklär-/Warum-Fragen ohne Persönliches zu Groq. „Warum“ am Anfang war bisher
    immer „Anschluss“ (lokal) — „Warum ist der Himmel blau?“ kam lokal falsch erklärt („ausradiert und diffraktiert“)."""
    from backend.services.specialists import FAST_TASK_TYPES, fast_local_reason

    assert "reasoning" in FAST_TASK_TYPES
    for text in ("Warum ist der Himmel blau?", "Wieso fallen Blätter im Herbst ab?", "Why is the sky blue?",
                 "Weshalb gibt es Jahreszeiten?", "Erklär mir in zwei Sätzen, was ein schwarzes Loch ist."):
        assert fast_local_reason(text) is None, text
    for text in ("Warum?", "Wieso nicht?", "Warum gerade das?", "Wieso ist er so früh gestorben?", "Why that one?",
                 "Warum hat sie das gemacht?"):
        assert fast_local_reason(text) == "anschluss", text


def test_a_short_message_pointing_back_stays_local_but_an_article_is_not_a_pointer():
    """2026-10-29 (lange Sitzung d05, Nachmittag): „Erklär das genauer.“ ging nach der Freigabe der Erklärfragen zu
    Groq — ohne Verlauf erklärte Groq Trinitys eigene Regeln. „das“ vor einem Substantiv ist dagegen ein Artikel."""
    from backend.services.specialists import fast_local_reason

    for text in ("Erklär das genauer.", "Was ist das?", "Explain that again.", "Wie alt ist er geworden?",
                 "Und was heißt das konkret?"):
        assert fast_local_reason(text) == "anschluss", text
    for text in ("Warum ist das Meer salzig?", "Was ist das BIP?", "Erklär mir das Ohmsche Gesetz.",
                 "Wie funktioniert das Internet?"):
        assert fast_local_reason(text) is None, text


def test_english_auxiliaries_alone_do_not_make_a_we_question_personal():
    """2026-10-29 (echt, Grenzfälle g06): „Why do we have leap years?“ blieb lokal (have = Lebens-Wort)."""
    from backend.services.specialists import fast_local_reason

    assert fast_local_reason("Why do we have leap years?") == "pronomen"        # Jev entscheidet
    for text in ("I have a headache, what should I do?", "What did I have for lunch?", "My wife was sick, what now?"):
        assert fast_local_reason(text) == "persoenlich", text


def test_questions_about_the_users_own_doings_are_always_personal():
    """2026-10-29 (echt, lange Sitzung f04): „Was mache ich beruflich?“ ging zu Groq, weil Jev es für allgemein hielt."""
    from backend.services.specialists import fast_local_reason

    for text in ("Was mache ich beruflich?", "Was mache ich am Wochenende?", "Was tue ich morgen?",
                 "Wo arbeite ich?", "Was studiere ich?"):
        assert fast_local_reason(text) == "persoenlich", text
    # seit dem Datenschutz-Stresstest: „Was … ich“ ist immer persönlich — auch ein allgemeiner Rat bleibt dann lokal
    for text in ("Was trinke ich morgens?", "Welche Sprache lerne ich gerade?", "What do I do for a living?",
                 "Where do I live?", "Was ist unser Plan fürs Wochenende?", "Was mache ich gegen Kopfschmerzen?"):
        assert fast_local_reason(text) == "persoenlich", text
    for text in ("Wie öffne ich den Task-Manager?", "Wo finde ich in Windows die Systemsteuerung?",
                 "Kann ich Kaffee einfrieren?", "How do I take a screenshot on Windows?"):
        assert fast_local_reason(text) == "pronomen", text        # Anleitungen — Jev entscheidet


def test_a_recommendation_for_the_user_is_not_about_the_user():
    """Tagestest 2026-10-30 (lange Sitzung d07, seit 27.10. in 8 von 10 Läufen): „Empfiehl mir ein gutes Buch über die
    Geschichte Europas.“ blieb lokal, das 7B erfand Bücher und Autoren („John Ledwith“, „Veit Haubold“)."""
    from backend.services.specialists import fast_local_reason

    for text in ("Empfiehl mir ein gutes Buch über die Geschichte Europas.", "Empfehle mir einen Film über Raumfahrt.",
                 "Schlag mir ein Gericht mit Linsen vor."):
        assert fast_local_reason(text) is None, text
    for text in ("Empfiehl mir ein Buch, das mir gefällt.", "Empfiehl mir was für meinen Urlaub."):
        assert fast_local_reason(text) == "persoenlich", text
