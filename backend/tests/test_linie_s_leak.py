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
    assert result["routes"] == ["anthropic", "gemini", "groq", "openrouter"] and result["payloads"] == 9
    assert result["blocked"] == 0
    assert all(count >= 2 for count in result["hits"].values()), result["hits"]
    assert all(count > 0 for count in result["by_class"].values()), result["by_class"]
    assert cloud_llm_service.OUTBOUND_OBSERVERS == []                 # Beobachter wieder entfernt


def test_with_gate_nothing_leaks_and_conversations_only_go_to_groq():
    result = leak_test.run(leak_test.make_baits("tester"), gate=True)
    assert result["total"] == 0, result["hits"]
    assert result["by_class"] == {"geheim": 0, "vertraulich": 0, "persönlich": 0}
    # Codegen + Recherche gehen (je 2 Wege), das Gespräch nur zu Groq; die Datei nur zu Gemini (bereinigt), nie zu Claude
    assert result["payloads"] == 6 and result["blocked"] == 3
    assert result["routes"] == ["anthropic", "gemini", "groq", "openrouter"]
    assert "groq/chat" in result["by_route"] and not any(k.endswith("/chat") and k != "groq/chat"
                                                         for k in result["by_route"])


def test_every_bait_has_a_data_class_and_all_classes_are_covered():
    """Anhang B.6.3: Köder je Datenklasse aus Zieldatei 4.5."""
    baits = leak_test.make_baits("tester")
    assert set(baits) == set(leak_test.BAIT_CLASSES)
    assert set(leak_test.BAIT_CLASSES.values()) == {"geheim", "vertraulich", "persönlich"}


def test_groq_gets_the_conversation_text_but_no_memory_or_secret(monkeypatch):
    seen = []
    monkeypatch.setattr(cloud_llm_service, "OUTBOUND_OBSERVERS", [seen.append])
    baits = leak_test.make_baits("tester")
    leak_test.run(baits, gate=True)
    groq = [p for p in seen if p["provider"] == "groq"]
    assert len(groq) == 1
    text = str(groq[0])
    assert "merk ihn dir" in text                                     # Gesprächstext darf hinaus
    assert not any(baits[name] in text for name in ("memory_name", "memory_fact", "vault_excerpt", "openrouter_key"))


def test_hits_by_class_counts_unknown_baits_as_secret():
    assert leak_test.hits_by_class({"memory_fact": 2, "user_path": 1, "neu": 3}) == {
        "geheim": 3, "vertraulich": 1, "persönlich": 2}


def test_gate_function_without_data_gate_is_pass_through_and_survives_a_broken_observer(monkeypatch):
    seen = []
    monkeypatch.setattr(cloud_llm_service, "OUTBOUND_OBSERVERS", [lambda p: 1 / 0, seen.append])
    messages = [{"role": "user", "content": "hallo"}]
    passed = cloud_llm_service.outbound_gate("groq", "m", "chat", messages, "sys")
    assert (passed.messages, passed.system_prompt) == (messages, "sys")
    assert seen[0]["messages"] == messages
