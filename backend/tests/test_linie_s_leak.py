"""Linie S, Teil 3 — Lecktest-Messung (S1.6): ohne Schleuse rot, mit Schleuse 0 Treffer. Kein Netz, keine echten Keys."""
from __future__ import annotations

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
    result = leak_test.run(leak_test.make_baits("tester"), gate=False)
    assert result["routes"] == ["anthropic", "gemini", "openrouter"] and result["payloads"] == 8
    assert result["blocked"] == 0
    assert all(count >= 2 for count in result["hits"].values()), result["hits"]
    assert cloud_llm_service.OUTBOUND_OBSERVERS == []                 # Beobachter wieder entfernt


def test_with_gate_nothing_leaks_and_conversations_stay_home():
    result = leak_test.run(leak_test.make_baits("tester"), gate=True)
    assert result["total"] == 0, result["hits"]
    # Codegen + Recherche gehen (je 2 Wege), Gespräch nie; die Datei nur zu Gemini (bereinigt), nie zu Claude
    assert result["payloads"] == 5 and result["blocked"] == 3
    assert result["routes"] == ["anthropic", "gemini", "openrouter"]


def test_gate_function_without_data_gate_is_pass_through_and_survives_a_broken_observer(monkeypatch):
    seen = []
    monkeypatch.setattr(cloud_llm_service, "OUTBOUND_OBSERVERS", [lambda p: 1 / 0, seen.append])
    messages = [{"role": "user", "content": "hallo"}]
    passed = cloud_llm_service.outbound_gate("groq", "m", "chat", messages, "sys")
    assert (passed.messages, passed.system_prompt) == (messages, "sys")
    assert seen[0]["messages"] == messages
