"""Models-Panel nach Zieldatei Anhang E.3 (2026-11-14): Betriebsmodell getrennt von der Routing-Präferenz, je Dienst
drei Status (erreichbar / eingerichtet / darf), letzter Test über den Neustart, je Aufgabe und Kette Ort, Grund und
Rückfall. Nie ein Key, nie eine Modell-Antwort im gespeicherten Zustand."""
from __future__ import annotations

import json

from backend.services import provider_tests
from backend.tests.test_main_panels import ask, make_core


def _core(**overrides):
    core = make_core(**{"api_providers": {
        "groq": {"api_key": "gsk-geheim-123456789", "enabled": True},
        "gemini": {"api_key": "AIza-geheim-123456789", "enabled": True},
    }, **overrides})
    core.health["models"] = ["qwen2.5:7b", "llama3.1:8b"]
    core.health["ollama"] = True
    core.cloud.sdk_available = lambda name: True
    return core


def _info(core):
    return ask(core, {"type": "providers_get"})[0]


def test_operating_mode_is_reported_separately_from_routing_preference():
    info = _info(_core(setup={"operating_mode": "mixed"}))
    assert info["operating_mode"] == "mixed" and info["routing_mode"] == "local_first"
    assert _info(_core())["operating_mode"] == ""          # nie gewählt — das Panel täuscht kein „Lokal“ vor


def test_every_service_has_three_separate_statuses():
    services = {s["name"]: s for s in _info(_core())["services"]}
    assert {"ollama", "vision", "websearch", "groq", "gemini", "openai"} <= set(services)
    for row in services.values():
        for part in ("reachable", "configured", "capable"):
            assert set(row[part]) == {"ok", "text"} and row[part]["text"]
    assert services["ollama"]["reachable"] == {"ok": True, "text": "erreichbar"}
    assert services["groq"]["reachable"] == {"ok": None, "text": "nie getestet"}     # unbekannt, nicht kaputt
    assert services["groq"]["configured"]["ok"] is True
    assert "Gespräch und Alltag" in services["groq"]["capable"]["text"]             # Gespräche dürfen zu Groq (4.5)
    assert "Gespräch und Alltag" not in services["gemini"]["capable"]["text"]       # ... zu Gemini nicht
    assert "ganze Repositories" in services["gemini"]["capable"]["text"]
    assert services["openai"]["configured"] == {"ok": False, "text": "kein Key"}
    assert "ohne Key" in services["websearch"]["capable"]["text"]


def test_local_mode_lets_cloud_services_rest_and_ddg_block_is_shown():
    core = _core(setup={"operating_mode": "local"})
    core.web_research_agent.web_search = type("Search", (), {"ddg_blocked": True})()
    services = {s["name"]: s for s in _info(core)["services"]}
    assert services["groq"]["reachable"] == {"ok": None, "text": "ruht — Betriebsmodell Lokal"}
    assert services["websearch"]["reachable"]["ok"] is False and "Captcha" in services["websearch"]["reachable"]["text"]


def test_last_test_survives_restart_without_reply_or_key():
    core = _core()
    core.cloud.test = lambda name: {"provider": name, "ok": True, "model": "openai/gpt-oss-120b", "latency_ms": 412,
                                    "reply": "GEHEIME ANTWORT", "message": "Antwort: GEHEIME ANTWORT"}
    replies = ask(core, {"type": "provider_test", "provider": "groq"})
    assert replies[0]["type"] == "provider_test_result" and replies[0]["last_test"]["ok"] is True
    assert replies[1]["type"] == "service_status"
    groq = next(s for s in replies[1]["services"] if s["name"] == "groq")
    assert groq["reachable"]["ok"] is True and groq["reachable"]["text"].startswith("Test ok · ")
    stored = provider_tests.STATE_PATH.read_text(encoding="utf-8")
    assert "GEHEIM" not in stored and "geheim" not in stored
    assert set(json.loads(stored)["groq"]) == {"ok", "at", "model", "latency_ms"}
    fresh = _core()                                                                   # „Neustart“: neuer Kern, gleiche Datei
    row = next(p for p in _info(fresh)["providers"] if p["name"] == "groq")
    assert row["last_test"]["latency_ms"] == 412


def test_a_failed_test_keeps_its_kind_and_a_broken_file_means_no_test():
    core = _core()
    core.cloud.test = lambda name: {"provider": name, "ok": False, "kind": "auth", "message": "Key abgelehnt"}
    ask(core, {"type": "provider_test", "provider": "gemini"})
    assert provider_tests.label(provider_tests.load()["gemini"]).startswith("Test fehlgeschlagen (auth) · ")
    provider_tests.STATE_PATH.write_text("{kaputt", encoding="utf-8")
    assert provider_tests.load() == {} and provider_tests.label(None) == ""


def test_task_rows_carry_location_origin_and_fallback():
    core = _core()
    tasks = {c["task"]: c for c in _info(core)["task_routing"]}
    assert tasks["default"]["location"] == "lokal" and tasks["default"]["origin"] == "voreinstellung"
    assert tasks["default"]["fallback"] == "lokal llama3.1:8b"
    assert tasks["decision"]["fallback"] == "lokal qwen2.5:7b"                   # Rückfallmodell fällt aufs Hauptmodell
    gemini = next(o["model"] for o in tasks["code"]["options"] if o["provider"] == "gemini")
    assert ask(core, {"type": "routing_set", "task": "code", "provider": "gemini", "model": gemini})[0]["ok"] is True
    code = {c["task"]: c for c in _info(core)["task_routing"]}["code"]
    assert code["location"] == "Cloud" and code["origin"] == "eigene" and code["fallback"] == "lokal qwen2.5:7b"


def test_chains_carry_location_reason_fallback_and_why_cloud_rests():
    chains = {c["klass"]: c for c in _info(_core())["chains"]}
    wissen = chains["wissen"]
    assert [e["location"] for e in wissen["chain"]] == ["Cloud", "lokal"]
    assert wissen["origin"] == "voreinstellung" and "Groq" in wissen["reason"]
    assert wissen["fallback"] == "Fällt alles aus: lokal qwen2.5:7b, dann llama3.1:8b"
    assert wissen["note"] == "Cloud-Stellen ruhen: Spezialisten sind aus"           # Kette ordnet, Opt-in erlaubt
    assert chains["lokal"]["reason"] == "Gespräch und Persönliches bleiben auf dem PC" and chains["lokal"]["note"] == ""
    on = _core(specialists={"enabled": True, "roles": {"fast": {"enabled": True}}})
    assert {c["klass"]: c for c in _info(on)["chains"]}["wissen"]["note"] == ""
    assert "geheim" not in json.dumps(_info(on))
