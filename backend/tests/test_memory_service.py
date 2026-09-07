"""
Tests für MemoryService gegen einen echten Wegwerf-Vault (tmp_path) — nie
gegen den echten Obsidian-Vault des Nutzers. Deckt die Zieldatei Block 2
KERN/GATE-Punkte ab: hartes Token-Budget, automatische Fakt-Extraktion,
Kontext-Relevanz-Filter.
"""
from __future__ import annotations

from unittest.mock import MagicMock

from backend.services.memory_service import MemoryService


def make_service(tmp_path, **settings_overrides):
    settings = {
        "memory": {
            "vault_path": str(tmp_path),
            "facts_file": "Fakten/fakten.md",
            "session_compress_after_messages": 10,
            "context_token_budget": 1500,
        }
    }
    settings["memory"].update(settings_overrides)
    return MemoryService(settings)


def test_get_context_empty_vault_does_not_crash(tmp_path):
    svc = make_service(tmp_path)
    ctx = svc.get_context()
    assert ctx["combined"] == ""
    assert ctx["estimated_tokens"] == 0


def test_hard_token_budget_truncates_oldest_active_messages_first(tmp_path):
    (tmp_path / "identity.md").write_text("Trinity.", encoding="utf-8")
    svc = make_service(tmp_path, context_token_budget=100)
    for i in range(8):
        svc.log_message("user", f"Lange Testnachricht Nummer {i} mit viel Fuelltext " * 3)
        svc.log_message("trinity", f"Lange Antwort Nummer {i} mit viel Fuelltext " * 3)

    ctx = svc.get_context()
    assert ctx["estimated_tokens"] <= 100
    # get_context() betrachtet ohnehin nur die letzten 8 Nachrichten als
    # "aktiv" — die harte Budget-Kürzung muss davon zusätzlich welche
    # abschneiden, sonst würde der Test nichts über die Kürzung selbst aussagen.
    assert len(ctx["active_messages"]) < 8
    # identity.md bleibt immer erhalten, auch wenn Nachrichten gekürzt werden
    assert "Trinity." in ctx["combined"]
    # die NEUESTE Nachricht muss erhalten bleiben, nicht die älteste
    if ctx["active_messages"]:
        assert ctx["active_messages"][-1]["text"].startswith("Lange Antwort Nummer 7")


def test_get_context_without_model_router_keeps_all_facts(tmp_path):
    (tmp_path / "Fakten").mkdir()
    facts = "# Fakten\n" + "\n".join(f"- Fakt Nummer {i}" for i in range(8))
    (tmp_path / "Fakten" / "fakten.md").write_text(facts, encoding="utf-8")
    svc = make_service(tmp_path)

    ctx = svc.get_context(current_message="Irgendeine Frage")  # kein model_router
    assert "Fakt Nummer 0" in ctx["facts"]
    assert "Fakt Nummer 7" in ctx["facts"]


def test_relevance_filter_keeps_all_facts_when_five_or_fewer(tmp_path):
    (tmp_path / "Fakten").mkdir()
    facts = "# Fakten\n" + "\n".join(f"- Fakt {i}" for i in range(5))
    (tmp_path / "Fakten" / "fakten.md").write_text(facts, encoding="utf-8")
    svc = make_service(tmp_path)

    router = MagicMock()
    ctx = svc.get_context(current_message="Frage", model_router=router)
    router.ask.assert_not_called()  # <=5 Fakten -> Filtern lohnt sich nicht
    assert ctx["facts"] == facts


def test_relevance_filter_selects_only_matching_numbers(tmp_path):
    (tmp_path / "Fakten").mkdir()
    facts = "# Fakten\n" + "\n".join(f"- Fakt {i}" for i in range(7))
    (tmp_path / "Fakten" / "fakten.md").write_text(facts, encoding="utf-8")
    svc = make_service(tmp_path)

    router = MagicMock()
    router.ask.return_value = {"text": "2,5"}
    ctx = svc.get_context(current_message="Frage", model_router=router)
    assert "Fakt 1" in ctx["facts"]  # Index 2 (1-basiert) -> Zeile "Fakt 1"
    assert "Fakt 4" in ctx["facts"]  # Index 5 -> "Fakt 4"
    assert "Fakt 0" not in ctx["facts"]


def test_relevance_filter_falls_back_to_all_facts_on_router_error(tmp_path):
    (tmp_path / "Fakten").mkdir()
    facts = "# Fakten\n" + "\n".join(f"- Fakt {i}" for i in range(7))
    (tmp_path / "Fakten" / "fakten.md").write_text(facts, encoding="utf-8")
    svc = make_service(tmp_path)

    router = MagicMock()
    router.ask.side_effect = RuntimeError("Ollama down")
    ctx = svc.get_context(current_message="Frage", model_router=router)
    assert ctx["facts"] == facts  # nie stillschweigend Fakten verlieren


def test_maybe_extract_fact_stores_new_fact_and_sets_pending_notice(tmp_path):
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "Der Nutzer heißt Frederik."}

    result = svc.maybe_extract_fact("Mein Name ist Frederik.", model_router=router)
    assert result == "Der Nutzer heißt Frederik."
    assert svc.pending_fact_notice == "Der Nutzer heißt Frederik."
    assert "Der Nutzer heißt Frederik." in svc.facts()


def test_maybe_extract_fact_stores_nothing_on_nein(tmp_path):
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "NEIN"}

    result = svc.maybe_extract_fact("Wie spät ist es?", model_router=router)
    assert result is None
    assert svc.pending_fact_notice is None
    assert svc.facts() == ""


def test_maybe_extract_fact_never_crashes_on_router_error(tmp_path):
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.side_effect = RuntimeError("boom")

    result = svc.maybe_extract_fact("Irgendwas.", model_router=router)
    assert result is None  # Regel 5: nie crashen


def test_maybe_compress_session_without_router_uses_fallback_and_never_crashes(tmp_path):
    svc = make_service(tmp_path, session_compress_after_messages=4)
    for i in range(4):
        svc.log_message("user", f"Nachricht {i}")
        svc.log_message("trinity", f"Antwort {i}")

    compressed = svc.maybe_compress_session(model_router=None)
    assert compressed is True
    ctx = svc.get_context()
    assert "gekürzt" in ctx["session_summary"]
