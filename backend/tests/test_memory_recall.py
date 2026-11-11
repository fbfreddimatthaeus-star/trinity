"""Langzeit-Erinnerung (2026-11-11): frühere Sitzungen und Notizen im Vault, durchsucht mit dem eigenen Vektorspeicher
— nur bei Rückfragen, nur wenn der heutige Verlauf nichts hat, höchstens zwei Treffer mit Datum. Nachgebauter Embedder
(Wort-Hashing), nie das echte Ollama."""
from __future__ import annotations

import numpy as np

from backend.services.memory_recall import MemoryRecall, chunk_note
from backend.services.memory_service import LONG_RECALL_HEADER, MemoryService
from backend.tests.test_vector_store import fake_vector

# Wort-Hashing liefert kleinere Ähnlichkeiten als ein echtes Modell — die Schwelle hier tiefer
LOW = {"memory": {"long_term_min_score": 0.2}}

SESSION = """# Session 2026-10-23

## Zusammenfassung

Es ging um den Urlaub in Norwegen und die Fähre ab Kiel.

## Verlauf

**User:** Welche Fähre nehmen wir nach Norwegen?

**Trinity:** Die Nachtfähre ab Kiel nach Oslo, Abfahrt 14 Uhr.

**User:** ok

**Trinity:** Gut.

**User:** Und was kostet der Stellplatz für den Camper?

**Trinity:** Etwa 180 Euro pro Strecke.
"""


class FakeEmbedder:
    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def encode(self, texts, **_kw):
        self.calls.append(list(texts))
        return np.stack([fake_vector(t) for t in texts])


def make_vault(tmp_path):
    vault = tmp_path / "vault"
    (vault / "Sessions").mkdir(parents=True)
    (vault / "Fakten").mkdir()
    (vault / "Sessions" / "2026-10-23.md").write_text(SESSION, encoding="utf-8")
    (vault / "Sessions" / "HEUTE.md").write_text("# Heute\n\n## Verlauf\n", encoding="utf-8")
    (vault / "Fakten" / "trinity-fakten.md").write_text("- Der Nutzer heißt Testperson.\n", encoding="utf-8")
    (vault / "identity.md").write_text("Ich bin Trinity.\n", encoding="utf-8")
    return vault


def test_chunks_sessions_into_summary_and_exchanges():
    chunks = chunk_note("Sessions/2026-10-23.md", SESSION)
    assert [c["kind"] for c in chunks] == ["summary", "exchange", "exchange"]      # „ok“ ist kein Wortwechsel
    assert chunks[0]["text"].startswith("Zusammenfassung vom 2026-10-23: Es ging um den Urlaub")
    assert chunks[1]["text"] == "Nutzer: Welche Fähre nehmen wir nach Norwegen?\nTrinity: Die Nachtfähre ab Kiel nach Oslo, Abfahrt 14 Uhr."
    assert all(c["date"] == "2026-10-23" for c in chunks)
    note = chunk_note("research/Wärmepumpe.md", "Absatz eins.\n\nAbsatz zwei.")
    assert note == [{"kind": "note", "text": "Wärmepumpe: Absatz eins. Absatz zwei.", "date": ""}]


def test_refresh_is_incremental_and_never_reads_identity_facts_or_today(tmp_path):
    vault = make_vault(tmp_path)
    embedder = FakeEmbedder()
    recall = MemoryRecall({}, vault, embedder=embedder)
    assert recall.refresh() == {"changed": 1, "chunks": 3}
    embedded = " ".join(t for call in embedder.calls for t in call)
    assert "Testperson" not in embedded and "Ich bin Trinity" not in embedded
    assert recall.refresh()["changed"] == 0 and len(embedder.calls) == 1          # unverändert: nichts neu
    (vault / "Sessions" / "2026-10-23.md").unlink()
    assert recall.refresh() == {"changed": 0, "chunks": 0}                        # gelöscht: aus dem Index


def test_search_finds_the_earlier_day_with_date_and_respects_the_threshold(tmp_path):
    vault = make_vault(tmp_path)
    recall = MemoryRecall(LOW, vault, embedder=FakeEmbedder())
    recall.refresh()
    hits = recall.search("Was kostet der Stellplatz für den Camper auf der Fähre?")
    assert hits and hits[0]["date"] == "2026-10-23" and "180 Euro" in hits[0]["text"]
    assert recall.search("Quantenchromodynamik Gluonen") == []                   # nichts Passendes: nichts


def test_memory_service_uses_long_term_recall_only_for_questions_about_earlier(tmp_path):
    vault = make_vault(tmp_path)
    memory = MemoryService({"memory": {"vault_path": str(vault)}})
    memory.long_term = MemoryRecall(LOW, vault, embedder=FakeEmbedder())
    memory.long_term.refresh()

    asked = memory.get_context("Was hatten wir letzte Woche über den Stellplatz für den Camper gesagt?")["combined"]
    assert LONG_RECALL_HEADER in asked and "(2026-10-23)" in asked and "180 Euro" in asked
    plain = memory.get_context("Was kostet ein Stellplatz für den Camper?")["combined"]
    assert LONG_RECALL_HEADER not in plain                                       # keine Rückfrage: kein Rückblick
    assert memory.get_context("Was hatten wir letzte Woche gesagt?")["estimated_tokens"] < 1500


def test_switched_off_or_without_vault_there_is_no_long_term_recall(tmp_path):
    vault = make_vault(tmp_path)
    assert MemoryService({"memory": {"vault_path": str(vault), "long_term_recall": False}}).long_term is None
    assert MemoryService({"memory": {}}).long_term is None
    # ohne Embedding-Modell (conftest: available() = False) bleibt der Index leer, nie ein Fehler
    recall = MemoryService({"memory": {"vault_path": str(vault)}}).long_term
    assert recall.refresh() == {"changed": 0, "chunks": 0} and recall.search("Fähre letzte Woche") == []
