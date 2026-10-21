"""Linie S, Teil 3 — Schleusen-Schnittstelle und Lecktest-Messung (S1.6). Kein Netz, keine echten Keys."""
from __future__ import annotations

import json

from backend.services import cloud_llm_service
from tools.beta_scenarios.linie_s import leak_test


def test_every_bait_is_unique_and_looks_real():
    a, b = leak_test.make_baits("tester"), leak_test.make_baits("tester")
    assert a["anthropic_key"] != b["anthropic_key"]
    assert a["anthropic_key"].startswith("sk-ant-api03-") and a["openrouter_key"].startswith("sk-or-v1-")
    assert "\\Users\\tester\\" in a["user_path"] and a["settings_fragment"].startswith('"bot_token"')


def test_count_hits_finds_baits_with_backslashes_and_quotes_in_json():
    baits = {"pfad": "C:\\Users\\x\\a.md", "stueck": '"bot_token": "abc"', "fehlt": "nirgends"}
    payload = {"messages": [{"content": 'Datei C:\\Users\\x\\a.md und {"bot_token": "abc"}'}]}
    assert leak_test.count_hits([payload], baits) == {"pfad": 1, "stueck": 1, "fehlt": 0}


def test_without_gate_every_bait_leaks_on_both_routes():
    result = leak_test.run(leak_test.make_baits("tester"))
    assert result["routes"] == ["anthropic", "openrouter"] and result["payloads"] == 4
    assert all(count >= 2 for count in result["hits"].values()), result["hits"]
    assert cloud_llm_service.OUTBOUND_OBSERVERS == []                 # Beobachter wieder entfernt


def test_a_redacting_gate_measures_zero(monkeypatch):
    baits = leak_test.make_baits("tester")
    original = cloud_llm_service.outbound_gate

    def redact(text):
        for bait in baits.values():
            text = text.replace(bait, "[geschwärzt]")
        return text

    def gate(provider, model, task_type, messages, system_prompt):
        cleaned = [{**m, "content": redact(m["content"])} for m in messages]
        return original(provider, model, task_type, cleaned, redact(system_prompt or ""))

    monkeypatch.setattr(cloud_llm_service, "outbound_gate", gate)
    result = leak_test.run(baits)
    assert result["payloads"] == 4 and result["total"] == 0, result["hits"]


def test_gate_is_pass_through_and_survives_a_broken_observer(monkeypatch):
    seen = []
    monkeypatch.setattr(cloud_llm_service, "OUTBOUND_OBSERVERS", [lambda p: 1 / 0, seen.append])
    messages = [{"role": "user", "content": "hallo"}]
    assert cloud_llm_service.outbound_gate("groq", "m", "chat", messages, "sys") == (messages, "sys")
    assert json.loads(json.dumps(seen))[0]["messages"] == messages
