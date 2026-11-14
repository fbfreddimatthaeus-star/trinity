"""
Tests für MemoryService gegen einen echten Wegwerf-Vault (tmp_path) — nie
gegen den echten Obsidian-Vault des Nutzers. Deckt die Zieldatei Block 2
KERN/GATE-Punkte ab: hartes Token-Budget, automatische Fakt-Extraktion,
Kontext-Relevanz-Filter.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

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


# ----------------------------------------------------------------------
# Beta-Vorbereitung 1.2 — ensure_vault(): frischer Vault mit identity.md-Vorlage
# ----------------------------------------------------------------------
from pathlib import Path  # noqa: E402


def _vault_settings(path, **memory):
    return {"memory": {"vault_path": str(path), **memory}}


def test_ensure_vault_creates_folders_and_neutral_identity(tmp_path):
    vault = tmp_path / "trinity-vault"
    svc = MemoryService(_vault_settings(vault, auto_create_vault=True))

    for sub in ("Fakten", "Sessions", "Projekte", "Entscheidungen", "FAQs"):
        assert (vault / sub).is_dir(), sub
    identity = svc.identity()
    assert identity.startswith("# Trinity")
    assert "Frederik" not in identity  # keine persönlichen Daten aus dem Entwickler-Vault
    assert "Trading" not in identity


def test_ensure_vault_never_overwrites_existing_files(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "identity.md").write_text("# Meine eigene Identität", encoding="utf-8")
    MemoryService(_vault_settings(vault, auto_create_vault=True))
    assert (vault / "identity.md").read_text(encoding="utf-8") == "# Meine eigene Identität"


def test_ensure_vault_is_off_by_default_so_existing_callers_are_unchanged(tmp_path):
    vault = tmp_path / "vault"
    MemoryService(_vault_settings(vault))
    assert not vault.exists()


def test_ensure_vault_refuses_relative_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    svc = MemoryService({"memory": {"vault_path": "relativer-vault", "auto_create_vault": True}})
    assert svc.ensure_vault() is False
    assert not (tmp_path / "relativer-vault").exists()


def test_ensure_vault_without_vault_path_is_noop():
    svc = MemoryService({"memory": {"vault_path": "", "auto_create_vault": True}})
    assert svc.ensure_vault() is False


def test_ensure_vault_survives_permission_errors(tmp_path, monkeypatch):
    """Regel 4/10: kein Absturz, Trinity läuft dann mit leerem Kontext."""
    svc = MemoryService(_vault_settings(tmp_path / "v"))
    monkeypatch.setattr(Path, "mkdir", lambda *a, **k: (_ for _ in ()).throw(PermissionError("verweigert")))
    assert svc.ensure_vault() is False


def test_ensure_vault_is_idempotent(tmp_path):
    vault = tmp_path / "v"
    svc = MemoryService(_vault_settings(vault, auto_create_vault=True))
    first = (vault / "identity.md").read_text(encoding="utf-8")
    assert svc.ensure_vault() is True
    assert (vault / "identity.md").read_text(encoding="utf-8") == first


def test_shipped_identity_template_fits_the_token_budget():
    """CLAUDE.md: identity.md ~300 Tokens (Zeichen/4 wie memory_service)."""
    template = Path(__file__).resolve().parents[2] / "config" / "vault_template" / "identity.md"
    assert len(template.read_text(encoding="utf-8")) / 4 <= 450


# ----------------------------------------------------------------------
# Beta-Vorbereitung — eine Entschuldigung ("keine Verbindung zu Claude") darf nie
# ins Gedächtnis: real gefunden, als Ollama aus war und kein Key hinterlegt war,
# stand die Entschuldigung viermal als "Fakt" in der Fakten-Datei.
# ----------------------------------------------------------------------
NO_ANSWER = {"text": "Entschuldige, ich habe gerade keine Verbindung zu Claude.", "source": "fallback"}


def test_apology_is_never_stored_as_a_fact(tmp_path):
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.return_value = NO_ANSWER

    assert svc.maybe_extract_fact("Ich heiße Frederik und wohne in Kiel.", model_router=router) is None
    assert svc.facts() == ""
    assert svc.pending_fact_notice is None   # Trinity kündigt auch nichts Erfundenes an


def test_apology_is_not_stored_again_and_again(tmp_path):
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.return_value = NO_ANSWER
    for _ in range(5):
        svc.maybe_extract_fact("Irgendeine Nachricht.", model_router=router)
    assert svc.facts() == ""


def test_a_real_answer_is_still_stored_when_the_source_is_known(tmp_path):
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "Der Nutzer wohnt in Kiel.", "source": "ollama-qwen2.5:14b"}
    assert svc.maybe_extract_fact("Ich wohne in Kiel.", model_router=router) == "Der Nutzer wohnt in Kiel."
    assert "Kiel" in svc.facts()


def test_relevance_filter_keeps_all_facts_when_no_model_answered(tmp_path):
    """Das Wort "keine" in der Entschuldigung ließ den Filter ALLE Fakten verwerfen."""
    (tmp_path / "Fakten").mkdir()
    facts = "# Fakten\n" + "\n".join(f"- Fakt Nummer {i}" for i in range(8))
    (tmp_path / "Fakten" / "fakten.md").write_text(facts, encoding="utf-8")
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.return_value = NO_ANSWER

    ctx = svc.get_context(current_message="Irgendeine Frage", model_router=router)

    assert ctx["facts"] == facts


def test_session_summary_is_kept_when_no_model_can_summarize(tmp_path):
    svc = make_service(tmp_path, session_compress_after_messages=4)
    for i in range(4):
        svc.log_message("user", f"Nachricht {i}")
        svc.log_message("trinity", f"Antwort {i}")
    heute = tmp_path / "Sessions" / "HEUTE.md"
    before = heute.read_text(encoding="utf-8")
    router = MagicMock()
    router.ask.return_value = NO_ANSWER

    assert svc.maybe_compress_session(model_router=router) is False

    assert heute.read_text(encoding="utf-8") == before      # Verlauf unverändert, nichts überschrieben
    assert "keine Verbindung" not in heute.read_text(encoding="utf-8")


def test_session_is_compressed_normally_once_a_model_answers_again(tmp_path):
    svc = make_service(tmp_path, session_compress_after_messages=4)
    for i in range(4):
        svc.log_message("user", f"Nachricht {i}")
        svc.log_message("trinity", f"Antwort {i}")
    router = MagicMock()
    router.ask.side_effect = [NO_ANSWER, {"text": "Es ging um Tests.", "source": "ollama-qwen2.5:14b"}]

    assert svc.maybe_compress_session(model_router=router) is False   # Ollama noch aus
    assert svc.maybe_compress_session(model_router=router) is True    # wieder da -> holt es nach
    assert "Es ging um Tests." in svc.get_context()["session_summary"]


# ----------------------------------------------------------------------
# WebResearchAgent Feature 4 — save_research()
# ----------------------------------------------------------------------
def test_save_research_writes_yaml_header_and_body(tmp_path):
    svc = make_service(tmp_path)
    rel_path = svc.save_research(
        "Ollama neue Modelle", "## Zusammenfassung\nOllama hat neue Modelle.",
        source_urls=["https://example.com/a", "https://example.org/b"],
    )
    assert rel_path is not None
    assert rel_path.startswith("research/")
    assert rel_path.endswith("-ollama-neue-modelle.md")

    written = (tmp_path / rel_path).read_text(encoding="utf-8")
    assert written.startswith("---\n")
    assert 'topic: "Ollama neue Modelle"' in written
    assert '- "https://example.com/a"' in written
    assert '- "https://example.org/b"' in written
    assert "## Zusammenfassung\nOllama hat neue Modelle." in written


def test_save_research_empty_url_list_writes_empty_yaml_list(tmp_path):
    svc = make_service(tmp_path)
    rel_path = svc.save_research("Thema ohne Quellen", "Inhalt.")
    written = (tmp_path / rel_path).read_text(encoding="utf-8")
    assert "source_urls:\n  []" in written


def test_save_research_slugifies_umlauts_and_special_characters(tmp_path):
    svc = make_service(tmp_path)
    rel_path = svc.save_research("Käse & Wärme: München!", "Inhalt.")
    assert "kaese-waerme-muenchen" in rel_path


def test_save_research_empty_content_returns_none_and_writes_nothing(tmp_path):
    svc = make_service(tmp_path)
    assert svc.save_research("Thema", "") is None
    assert svc.save_research("Thema", "   ") is None
    assert not (tmp_path / "research").exists() or not any((tmp_path / "research").iterdir())


def test_save_research_without_vault_path_returns_none():
    svc = MemoryService({"memory": {}})
    assert svc.save_research("Thema", "Inhalt.") is None


def test_save_research_creates_research_subdir_automatically(tmp_path):
    svc = make_service(tmp_path)
    assert not (tmp_path / "research").exists()
    svc.save_research("Thema", "Inhalt.")
    assert (tmp_path / "research").is_dir()


def test_ensure_vault_creates_research_subdir(tmp_path):
    svc = make_service(tmp_path)
    assert svc.ensure_vault() is True
    assert (tmp_path / "research").is_dir()



# ---- Fähigkeiten-Test 2026-10-28 (echt): Frage -> bekannter Fakt noch einmal gespeichert ----
def test_a_plain_question_is_never_extracted_as_a_fact(tmp_path):
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "dass dein Lieblingsessen Pizza ist"}
    for text in ("Was esse ich gern?", "Wie heiße ich?", "Kennst du meine Schwester??"):
        assert svc.maybe_extract_fact(text, model_router=router) is None
    router.ask.assert_not_called()
    assert svc.facts() == ""


def test_a_statement_with_a_question_is_still_checked(tmp_path):
    svc = make_service(tmp_path)
    router = MagicMock()
    router.ask.return_value = {"text": "dass der Nutzer in Bamberg wohnt"}
    assert svc.maybe_extract_fact("Ich wohne jetzt in Bamberg. Kennst du die Stadt?", model_router=router) == \
        "Der Nutzer wohnt in Bamberg"
    assert "- Der Nutzer wohnt in Bamberg" in svc.facts()


def test_an_already_known_fact_is_not_stored_twice(tmp_path):
    svc = make_service(tmp_path)
    svc.append_fact("Lieblingsessen: Pizza")
    router = MagicMock()
    router.ask.return_value = {"text": "dass dein Lieblingsessen Pizza ist"}
    assert svc.maybe_extract_fact("Ich esse heute wieder Pizza, mein Lieblingsessen.", model_router=router) is None
    assert svc.facts().count("Pizza") == 1
    router.ask.return_value = {"text": "Das Lieblingsessen ist jetzt Sushi."}
    assert svc.maybe_extract_fact("Mein Lieblingsessen ist jetzt Sushi.", model_router=router) == \
        "Das Lieblingsessen ist jetzt Sushi."


def test_clean_fact_drops_the_dass_lead():
    from backend.services.memory_service import clean_fact

    assert clean_fact("dass mein Testfahrrad petrolblau ist") == "Mein Testfahrrad ist petrolblau"
    assert clean_fact("that my plant is called Herbert") == "My plant is called Herbert"
    assert clean_fact("Dassler ist mein Nachname") == "Dassler ist mein Nachname"


@pytest.mark.parametrize("fact, cleaned", [
    # Tagestest 2026-10-29 (echt, Trainingslager b05/hb4): „Gemerkt: Ich gerne Schach spiele“
    ("dass ich gerne Schach spiele", "Ich spiele gerne Schach"),
    ("dass ich nächste Woche Urlaub habe", "Ich habe nächste Woche Urlaub"),
    ("dass mein Lieblingsberg der Watzmann ist", "Mein Lieblingsberg ist der Watzmann"),
    ("dass dein Lieblingsessen Pizza ist", "Dein Lieblingsessen ist Pizza"),
    ("dass meine Schwester Ronja heißt.", "Meine Schwester heißt Ronja."),
    ("dass ich morgen arbeiten muss", "Ich muss morgen arbeiten"),
    ("dass mein alter Laptop kaputt ist", "Mein alter Laptop ist kaputt"),
    # unklar -> Wortstellung bleibt, nur der Vorspann fällt weg
    ("dass meine Schwester Ronja in Lübeck wohnt", "Meine Schwester Ronja in Lübeck wohnt"),
    ("dass ich morgen früh anfange", "Ich morgen früh anfange"),
    ("dass ich Tee mag und Kaffee hasse", "Ich Tee mag und Kaffee hasse"),
    ("dass Ronja meine Schwester ist", "Ronja meine Schwester ist"),
    ("dass das Auto fährt", "Das Auto fährt"),
    # ohne „dass“ wird nichts umgestellt
    ("Mein Lieblingsberg ist der Watzmann", "Mein Lieblingsberg ist der Watzmann"),
    ("ich gerne Schach spiele", "Ich gerne Schach spiele"),
])
def test_clean_fact_puts_the_verb_of_a_dass_clause_second(fact, cleaned):
    from backend.services.memory_service import clean_fact

    assert clean_fact(fact) == cleaned


def test_polite_filler_does_not_end_up_in_the_fact():
    """Kunden-Test 2026-11-11 (echt): „Merke dir bitte: Ich trinke …“ wurde zu „Gemerkt: Bitte: Ich trinke …“."""
    from backend.services.memory_service import clean_fact

    assert clean_fact("bitte: Ich trinke morgens gern grünen Tee") == "Ich trinke morgens gern grünen Tee"
    assert clean_fact("bitte, dass ich Kaffee mag") == "Ich mag Kaffee"
    assert clean_fact("mal, dass ich Tee mag") == "Ich mag Tee"
    assert clean_fact("Bittersalz hilft") == "Bittersalz hilft" and clean_fact("Malta ist schön") == "Malta ist schön"
