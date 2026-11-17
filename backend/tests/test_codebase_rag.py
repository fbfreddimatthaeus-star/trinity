"""
Tests für CodebaseRAG (Phase 11 Feature 1, "Trinity kennt sich selbst").

Die Such-/Indexierungs-Tests laufen gegen ECHTES chromadb + sentence-
transformers (beide real installiert, siehe requirements.txt) statt gegen
Mocks — ein Mock würde genau den Pfad nie zeigen, der bei einer kaputten
Chroma-Query oder einem falsch konfigurierten Embedding-Modell bricht. Der
"Paket fehlt"-Fallback (Regel 4/10) wird über sys.modules simuliert (siehe
test_missing_*), ohne echt etwas zu deinstallieren.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import time

import pytest

from backend.services.codebase_rag import PROJECT_ROOT, CodebaseRAG

# chromadb/sentence-transformers/watchdog sind seit 2026-09-26 optional (requirements-optional.txt):
# Tests gegen einen ECHTEN Index laufen nur, wenn die Pakete da sind.
needs_rag_packages = pytest.mark.skipif(
    not all(importlib.util.find_spec(m) for m in ("chromadb", "sentence_transformers", "watchdog")),
    reason="optionale RAG-Pakete nicht installiert (install.bat /full)")


def make_settings(tmp_path, **rag_overrides):
    rag = {
        "enabled": True,
        "codebase_path": str(tmp_path / "code"),
        "index_path": str(tmp_path / "rag_index"),
        # Tests pinnen bewusst das kleine, bereits lokal gecachte Modell (schnell) —
        # der echte Default ist seit 2026-09-22 "paraphrase-multilingual-MiniLM-L12-v2"
        # (siehe CodebaseRAG.__init__-Kommentar), hier nicht relevant für die getestete Logik.
        "embedding_model": "all-MiniLM-L6-v2",
        "backend": "chromadb",   # diese Tests prüfen den alten Weg; der eigene steht in test_vector_store.py
        "chunk_lines": 40,
        "chunk_overlap_lines": 10,
        "top_k": 5,
        "relevance_threshold": 0.5,
        "watch_enabled": True,
    }
    rag.update(rag_overrides)
    return {"rag": rag, "memory": {"vault_path": ""}}


# ----------------------------------------------------------------------
# enabled=False / fehlende Abhängigkeiten — nie ein Absturz (Regel 4/10)
# ----------------------------------------------------------------------
def test_disabled_never_touches_dependencies(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, enabled=False)
    rag = CodebaseRAG(settings)

    def _boom():
        raise AssertionError("_ensure_deps() darf bei enabled=False nie aufgerufen werden")

    monkeypatch.setattr(rag, "_ensure_deps", _boom)
    assert rag.index_codebase() == {"indexed": False, "chunks": 0, "files": 0}
    assert rag.get_relevant_context("irgendwas") == []
    assert rag.get_context_for_prompt("irgendwas") is None
    assert rag.add_interaction_chunks([{"id": "x", "text": "y", "date": ""}]) == 0
    assert rag.watch_and_reindex() is False


def test_missing_chromadb_falls_back_gracefully(tmp_path, monkeypatch):
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "a.py").write_text("print(1)\n", encoding="utf-8")
    monkeypatch.setitem(sys.modules, "chromadb", None)  # "import chromadb" -> ImportError
    rag = CodebaseRAG(make_settings(tmp_path))
    result = rag.index_codebase()
    assert result == {"indexed": False, "chunks": 0, "files": 0}
    assert rag.last_error == "deps_missing"


@needs_rag_packages
def test_chromadb_telemetry_off(tmp_path):
    """Trinity sendet nichts an den Hersteller oder Dritte — auch nicht über chromadb (docs/legal, 17.11.)."""
    (tmp_path / "code").mkdir()
    rag = CodebaseRAG(make_settings(tmp_path))
    assert rag._ensure_deps()
    assert rag._client.get_settings().anonymized_telemetry is False


def test_missing_codebase_path_returns_not_indexed(tmp_path):
    rag = CodebaseRAG(make_settings(tmp_path))  # tmp_path/code existiert absichtlich nicht
    assert rag.index_codebase() == {"indexed": False, "chunks": 0, "files": 0}


def test_indexing_releases_the_lock_between_files_so_searches_do_not_wait_a_minute(tmp_path, monkeypatch):
    """A4 (2026-09-26, echt gefunden): der Start-Lauf hielt die Sperre ~60 s am Stück."""
    (tmp_path / "code").mkdir()
    rag = CodebaseRAG(make_settings(tmp_path))
    events = []

    class RecordingLock:
        def __enter__(self):
            events.append("sperre")
            return self

        def __exit__(self, *exc):
            events.append("frei")
            return False

    rag._lock = RecordingLock()
    monkeypatch.setattr(rag, "_ensure_deps", lambda: True)
    monkeypatch.setattr(rag, "_discover_files", lambda root: [root / "a.py", root / "b.py"])
    monkeypatch.setattr(rag, "_index_single_file", lambda file_path, root: events.append(file_path.name) or 1)
    monkeypatch.setattr(rag, "_safe_count", lambda: 2)
    assert rag.index_codebase() == {"indexed": True, "chunks": 2, "files": 2}
    assert events == ["sperre", "frei", "sperre", "a.py", "frei", "sperre", "b.py", "frei", "sperre", "frei"]


# ----------------------------------------------------------------------
# Pfad-Auflösung (Regel 5/8: settings.json-gesteuert, Index außerhalb Git)
# ----------------------------------------------------------------------
def test_resolve_index_path_prefers_explicit_setting(tmp_path):
    settings = {"rag": {"index_path": str(tmp_path / "explicit")}, "memory": {"vault_path": str(tmp_path / "vault")}}
    assert CodebaseRAG(settings).index_path == tmp_path / "explicit"


def test_resolve_index_path_falls_back_to_vault(tmp_path):
    settings = {"rag": {}, "memory": {"vault_path": str(tmp_path / "vault")}}
    assert CodebaseRAG(settings).index_path == tmp_path / "vault" / "rag_index"


def test_resolve_index_path_falls_back_to_project_without_vault():
    settings = {"rag": {}, "memory": {}}
    assert CodebaseRAG(settings).index_path == PROJECT_ROOT / "memory" / "rag_index"


# ----------------------------------------------------------------------
# Chunking (Auftrag: "40 Zeilen pro Chunk, 10 Zeilen Overlap") — reine Logik,
# keine Abhängigkeiten nötig.
# ----------------------------------------------------------------------
def test_chunk_file_respects_lines_and_overlap(tmp_path):
    rag = CodebaseRAG(make_settings(tmp_path))
    path = tmp_path / "sample.py"
    path.write_text("\n".join(f"line {i}" for i in range(1, 101)), encoding="utf-8")  # 100 Zeilen
    chunks = rag._chunk_file(path)
    # step = 40 - 10 = 30 -> Startzeilen 1, 31, 61 (der dritte Chunk reicht
    # schon bis zum Dateiende (Zeile 100), ein vierter wäre leer/nötig).
    assert [c["start"] for c in chunks] == [1, 31, 61]
    assert [c["end"] for c in chunks] == [40, 70, 100]
    assert chunks[0]["text"].splitlines()[0] == "line 1"
    assert chunks[-1]["text"].splitlines()[-1] == "line 100"


def test_chunk_file_short_file_is_a_single_chunk(tmp_path):
    rag = CodebaseRAG(make_settings(tmp_path))
    path = tmp_path / "short.py"
    path.write_text("a\nb\nc\n", encoding="utf-8")
    chunks = rag._chunk_file(path)
    assert len(chunks) == 1
    assert chunks[0]["start"] == 1 and chunks[0]["end"] == 3


def test_chunk_file_missing_file_returns_empty_list(tmp_path):
    rag = CodebaseRAG(make_settings(tmp_path))
    assert rag._chunk_file(tmp_path / "nope.py") == []


def test_discover_files_skips_ignored_dirs_and_wrong_extensions(tmp_path):
    root = tmp_path / "code"
    (root / "backend").mkdir(parents=True)
    (root / "backend" / "a.py").write_text("x", encoding="utf-8")
    (root / "backend" / "readme.md").write_text("x", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "ignored.js").write_text("x", encoding="utf-8")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "ignored.py").write_text("x", encoding="utf-8")
    (root / "electron").mkdir()
    (root / "electron" / "main.js").write_text("x", encoding="utf-8")

    rag = CodebaseRAG(make_settings(tmp_path))
    rels = sorted(p.relative_to(root).as_posix() for p in rag._discover_files(root))
    assert rels == ["backend/a.py", "electron/main.js"]


def test_index_ready_false_before_any_indexing(tmp_path):
    (tmp_path / "code").mkdir()
    assert CodebaseRAG(make_settings(tmp_path)).index_ready() is False


# ----------------------------------------------------------------------
# Echtes Indexieren + Suche (chromadb + sentence-transformers real, siehe
# Moduldoc). Ein Modul-Fixture teilt sich EIN Embedding-Modell über alle
# Tests dieser Gruppe (Laden kostet ~2-5s) — Reihenfolge ist bewusst: erst
# die reinen Lese-Tests, dann die, die den Index verändern.
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def indexed_rag(tmp_path_factory):
    base = tmp_path_factory.mktemp("rag_e2e")
    code_dir = base / "code"
    services = code_dir / "backend" / "services"
    services.mkdir(parents=True)
    (services / "tts_service.py").write_text(
        "class TTSService:\n"
        '    """Spricht Text laut vor, nutzt XTTS v2 (Coqui) fuer die Sprachsynthese, Fallback pyttsx3."""\n'
        "    def speak(self, text):\n"
        "        pass\n",
        encoding="utf-8",
    )
    (services / "model_router.py").write_text(
        "class ModelRouter:\n"
        '    """Routing zwischen Qwen, DeepSeek und Claude je nach task_type, siehe llm_routing."""\n'
        "    def ask(self, system_prompt, messages, task_type):\n"
        "        pass\n",
        encoding="utf-8",
    )
    rag = CodebaseRAG(make_settings(base, relevance_threshold=0.3))
    result = rag.index_codebase()
    assert result["indexed"] is True, f"Indexierung fehlgeschlagen: {rag.last_error}"
    return rag


@needs_rag_packages
def test_index_codebase_reports_real_chunk_and_file_counts(indexed_rag):
    assert indexed_rag.stats == {"chunks": 2, "files": 2}


@needs_rag_packages
def test_reindexing_unchanged_codebase_does_not_duplicate_chunks(indexed_rag):
    indexed_rag.index_codebase()
    assert indexed_rag.stats["chunks"] == 2


@needs_rag_packages
def test_get_relevant_context_finds_the_matching_file(indexed_rag):
    chunks = indexed_rag.get_relevant_context("Wie funktioniert die Sprachausgabe (Text zu Sprache)?", k=2)
    assert chunks
    assert chunks[0]["file"] == "backend/services/tts_service.py"
    assert chunks[0]["source"] == "code"
    assert 0.0 < chunks[0]["score"] <= 1.0


@needs_rag_packages
def test_get_context_for_prompt_includes_marker_and_closing_instruction(indexed_rag):
    context = indexed_rag.get_context_for_prompt("Welche Modelle kennt das Routing (Qwen, DeepSeek, Claude)?")
    assert context is not None
    assert context.startswith("TRINITY CODEBASE CONTEXT:\n")
    assert "model_router.py" in context
    assert "Nutze diesen Kontext wenn du über Trinity's Code sprichst." in context
    assert context.endswith("aktuelle Einstellungen stehen nur im Steckbrief.")


@needs_rag_packages
def test_get_context_for_prompt_none_when_nothing_clears_the_threshold(indexed_rag, monkeypatch):
    # Eine künstlich unerreichbar hohe Schwelle macht das Verhalten
    # deterministisch, unabhängig davon wie das Embedding-Modell im Detail
    # scort (Auftrag: "Nur einfügen wenn ... Query-Relevanz > 0.5 Score").
    monkeypatch.setattr(indexed_rag, "relevance_threshold", 0.999)
    assert indexed_rag.get_context_for_prompt("Wie viel wiegt ein Elefant?") is None


@needs_rag_packages
def test_filename_is_part_of_the_embedding_but_not_of_the_stored_text(tmp_path):
    """Regression für den 2026-09-22 Live-Fund: der Dateiname ist oft das
    stärkste Signal (z.B. 'tts_service.py' für eine TTS-Frage) — ohne ihn in
    die Embedding-Berechnung einzubeziehen, verlor die inhaltlich richtige
    Datei real gegen mehrere thematisch falsche, aber sprachlich ähnliche
    Dateien (Rang 10 von 40 trotz korrektem Inhalt). Drei strukturell
    identische Dateien (gleiches Muster, nur das Fachwort unterscheidet sich)
    reproduzieren genau diese Verwechslungsgefahr in klein."""
    code_dir = tmp_path / "code" / "backend"
    code_dir.mkdir(parents=True)
    (code_dir / "tts_service.py").write_text(
        'class Service:\n    """Kümmert sich um die Ausgabe von gesprochenem Text im System."""\n'
        "    def run(self):\n        pass\n",
        encoding="utf-8",
    )
    (code_dir / "config.py").write_text(
        'class Service:\n    """Kümmert sich um das Laden und Speichern von Einstellungen im System."""\n'
        "    def run(self):\n        pass\n",
        encoding="utf-8",
    )
    (code_dir / "logger.py").write_text(
        'class Service:\n    """Kümmert sich um das Schreiben von Meldungen im System."""\n'
        "    def run(self):\n        pass\n",
        encoding="utf-8",
    )
    # Bewusst das echte Produktions-Modell (nicht das in make_settings() aus
    # Geschwindigkeitsgründen gepinnte kleine Standard-Testmodell) — der
    # Live-Fund selbst trat nur mit diesem Modell auf, siehe Moduldoc oben.
    rag = CodebaseRAG(make_settings(
        tmp_path, relevance_threshold=0.0, embedding_model="paraphrase-multilingual-MiniLM-L12-v2",
    ))
    assert rag.index_codebase()["files"] == 3

    hits = rag.get_relevant_context("Wie funktioniert der TTS-Service?", k=3)
    assert hits[0]["file"] == "backend/tts_service.py"
    # Der Dateiname-Header darf NUR die Embedding-Berechnung beeinflussen —
    # der gespeicherte/an das Modell weitergereichte Text bleibt der rohe
    # Chunk-Inhalt, ohne "Datei: ..."-Zeile (die setzt erst _format_chunk()
    # später selbst, siehe get_context_for_prompt()).
    assert not hits[0]["text"].startswith("Datei:")
    assert hits[0]["text"].startswith('class Service:')


@needs_rag_packages
def test_add_interaction_chunks_are_searchable_afterwards(indexed_rag):
    added = indexed_rag.add_interaction_chunks([{
        "id": "interaction::test1",
        "text": "Q: Wie debugge ich Trinity?\nA: Schau ins Log unter logs/trinity.log.",
        "date": "2026-09-22T10:00:00+00:00",
    }])
    assert added == 1
    chunks = indexed_rag.get_relevant_context("Wie debugge ich Trinity?", k=5)
    hit = next((c for c in chunks if c["source"] == "interaction"), None)
    assert hit is not None
    assert hit["file"] == "interaction"


# ----------------------------------------------------------------------
# Datei-Überwachung (watchdog, real — siehe watch_and_reindex()-Docstring:
# "nur geänderte Dateien"). Eigene, kleine Codebase je Test (nicht das
# Modul-Fixture oben), damit der Observer nicht mit anderen Tests kollidiert.
# ----------------------------------------------------------------------
@needs_rag_packages
def test_watch_and_reindex_picks_up_a_file_change(tmp_path):
    code_dir = tmp_path / "code"
    code_dir.mkdir()
    target = code_dir / "watched.py"
    target.write_text("print('v1')\n", encoding="utf-8")
    rag = CodebaseRAG(make_settings(tmp_path))
    assert rag.index_codebase()["indexed"] is True
    assert rag.watch_and_reindex() is True
    try:
        target.write_text("print('v1')\ndef marker_added_by_the_test():\n    return 'v2'\n", encoding="utf-8")
        deadline = time.monotonic() + 15
        found = False
        while time.monotonic() < deadline and not found:
            chunks = rag.get_relevant_context("marker_added_by_the_test", k=1)
            found = bool(chunks and "marker_added_by_the_test" in chunks[0]["text"])
            if not found:
                time.sleep(0.5)
        assert found, "Datei-Änderung wurde nicht innerhalb von 15s neu indexiert"
    finally:
        rag.stop_watching()


@needs_rag_packages
def test_watch_and_reindex_removes_a_deleted_file(tmp_path):
    code_dir = tmp_path / "code"
    code_dir.mkdir()
    target = code_dir / "temp_file.py"
    target.write_text("def temporary_marker_function():\n    return 42\n", encoding="utf-8")
    rag = CodebaseRAG(make_settings(tmp_path))
    assert rag.index_codebase()["chunks"] == 1
    assert rag.watch_and_reindex() is True
    try:
        target.unlink()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and rag.stats["chunks"] != 0:
            time.sleep(0.5)
        assert rag.stats["chunks"] == 0, "gelöschte Datei wurde nicht aus dem Index entfernt"
    finally:
        rag.stop_watching()


def test_watch_and_reindex_returns_false_when_watchdog_is_missing(tmp_path, monkeypatch):
    (tmp_path / "code").mkdir()
    rag = CodebaseRAG(make_settings(tmp_path))
    monkeypatch.setitem(sys.modules, "watchdog", None)
    monkeypatch.setitem(sys.modules, "watchdog.events", None)
    monkeypatch.setitem(sys.modules, "watchdog.observers", None)
    assert rag.watch_and_reindex() is False


def test_watch_and_reindex_disabled_via_settings_does_nothing(tmp_path):
    (tmp_path / "code").mkdir()
    rag = CodebaseRAG(make_settings(tmp_path, watch_enabled=False))
    assert rag.watch_and_reindex() is False


# ----------------------------------------------------------------------
# Embedding-Modell-Wechsel (2026-09-22, real gefunden: ein alter Index aus
# einem ANDEREN Embedding-Modell liefert keinen Fehler, sondern semantisch
# bedeutungslose "Treffer" — muss automatisch erkannt und geleert werden.
# Zwei kleine, unterschiedliche echte Modelle genügen hier (Geschwindigkeit),
# es geht nur um die Erkennungs-/Heilungs-Logik, nicht um Retrieval-Qualität.
# ----------------------------------------------------------------------
@needs_rag_packages
def test_embedding_model_switch_clears_the_incompatible_index(tmp_path):
    code_dir = tmp_path / "code"
    code_dir.mkdir()
    (code_dir / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")

    first = CodebaseRAG(make_settings(tmp_path, embedding_model="all-MiniLM-L6-v2"))
    assert first.index_codebase()["chunks"] == 1

    second = CodebaseRAG(make_settings(tmp_path, embedding_model="paraphrase-multilingual-MiniLM-L12-v2"))
    result = second.index_codebase()
    # Der alte Eintrag wurde geleert, nicht einfach übernommen oder verdoppelt -
    # nach der Neuindexierung steht wieder genau 1 Chunk (aus dem neuen Modell).
    assert result == {"indexed": True, "chunks": 1, "files": 1}

    meta = json.loads((tmp_path / "rag_index" / "rag_meta.json").read_text(encoding="utf-8"))
    assert meta["embedding_model"] == "paraphrase-multilingual-MiniLM-L12-v2"


@needs_rag_packages
def test_same_embedding_model_across_restarts_keeps_the_index(tmp_path):
    code_dir = tmp_path / "code"
    code_dir.mkdir()
    (code_dir / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")

    first = CodebaseRAG(make_settings(tmp_path))
    first.index_codebase()
    # Zweite Instanz, GLEICHES Modell (z.B. nach einem normalen Neustart) -
    # darf die vorhandenen Chunks nicht grundlos wegwerfen.
    second = CodebaseRAG(make_settings(tmp_path))
    assert second._ensure_deps() is True
    assert second.stats["chunks"] == 1


# ----------------------------------------------------------------------
# 4.6 (2026-09-27): beim Start nur geänderte Dateien neu einbetten
# ----------------------------------------------------------------------
def _record_indexing(rag, monkeypatch):
    indexed = []
    original = rag._index_single_file

    def recording(file_path, root):
        indexed.append(file_path.name)
        return original(file_path, root)

    monkeypatch.setattr(rag, "_index_single_file", recording)
    return indexed


@needs_rag_packages
def test_a_restart_only_embeds_changed_files_and_drops_deleted_ones(tmp_path, monkeypatch):
    code_dir = tmp_path / "code"
    code_dir.mkdir()
    for name in ("a.py", "b.py", "c.py"):
        (code_dir / name).write_text(f"def {name[0]}_function():\n    return '{name}'\n", encoding="utf-8")
        # Echte NTFS-Zeitstempel haben 100-ns-Auflösung; Chroma rundet Float-Metadaten auf µs — mit
        # der Änderungszeit als Kommazahl galt so jede Datei bei jedem Start als geändert (real gemessen).
        os.utime(code_dir / name, ns=(1790437504740033900, 1790437504740033900))
    first = CodebaseRAG(make_settings(tmp_path))
    assert first.index_codebase() == {"indexed": True, "chunks": 3, "files": 3}

    second = CodebaseRAG(make_settings(tmp_path))                      # wie nach einem Neustart
    indexed = _record_indexing(second, monkeypatch)
    assert second.index_codebase() == {"indexed": True, "chunks": 3, "files": 3}
    assert indexed == []                                                  # nichts neu eingebettet

    (code_dir / "a.py").write_text("def a_function():\n    return 'geändert'\n", encoding="utf-8")
    os.utime(code_dir / "a.py", (time.time() + 5, time.time() + 5))       # sicher eine andere Änderungszeit
    (code_dir / "b.py").unlink()
    (code_dir / "d.py").write_text("def d_function():\n    return 'neu'\n", encoding="utf-8")
    third = CodebaseRAG(make_settings(tmp_path))
    indexed = _record_indexing(third, monkeypatch)
    assert third.index_codebase() == {"indexed": True, "chunks": 3, "files": 3}
    assert sorted(indexed) == ["a.py", "d.py"]
    files = {c["file"] for c in third.get_relevant_context("function", k=10)}
    assert files == {"a.py", "c.py", "d.py"}                              # b.py ist raus
    assert "geändert" in next(c["text"] for c in third.get_relevant_context("a_function", k=10) if c["file"] == "a.py")


@needs_rag_packages
def test_other_chunk_settings_reindex_every_file(tmp_path, monkeypatch):
    code_dir = tmp_path / "code"
    code_dir.mkdir()
    (code_dir / "a.py").write_text("\n".join(f"x{i} = {i}" for i in range(50)), encoding="utf-8")
    assert CodebaseRAG(make_settings(tmp_path)).index_codebase()["chunks"] == 2           # 40/10 -> 2 Chunks
    finer = CodebaseRAG(make_settings(tmp_path, chunk_lines=20, chunk_overlap_lines=0))
    indexed = _record_indexing(finer, monkeypatch)
    assert finer.index_codebase()["chunks"] == 3 and indexed == ["a.py"]


def test_chunks_from_before_the_signature_count_as_changed(tmp_path):
    (tmp_path / "code").mkdir()
    path = tmp_path / "code" / "a.py"
    path.write_bytes(b"x = 1\n")                                       # 6 Bytes (write_text: CRLF = 7)
    rag = CodebaseRAG(make_settings(tmp_path))
    signature = rag._file_signature(path)
    assert signature.endswith(":6:40/10/v1+card")                    # P1.3: Steckbrief an
    assert rag._unchanged(path, signature) is True
    assert rag._unchanged(path, None) is False                          # Index von vor 4.6 / halb indexiert
    assert rag._unchanged(tmp_path / "code" / "weg.py", signature) is False
    other = CodebaseRAG(make_settings(tmp_path, chunk_lines=20))
    assert other._unchanged(path, signature) is False                   # andere Zerlegung


# ----------------------------------------------------------------------
# P1.3 (2026-09-27): Steckbrief je Datei, Tests/Werkzeuge nicht im Index, Re-Ranking bei Selbstfragen
# ----------------------------------------------------------------------
def test_file_card_reads_the_module_docstring_or_the_leading_js_comment(tmp_path):
    py = tmp_path / "svc.py"
    py.write_text('"""\nTTSService — spricht Antworten laut aus, XTTS oder pyttsx3.\n"""\nimport os\n', encoding="utf-8")
    js = tmp_path / "display.js"
    js.write_text("/**\n * Ambient Display — zeigt Uhr, Status und Inhalte auf Bildschirm 2.\n */\nconst x = 1;\n",
                  encoding="utf-8")
    short = tmp_path / "kurz.py"
    short.write_text('"""Kurz."""\n', encoding="utf-8")
    card = CodebaseRAG._file_card(py)
    assert card["text"].startswith("TTSService — spricht Antworten") and card["end"] == 3
    assert CodebaseRAG._file_card(js)["text"].startswith("Ambient Display — zeigt Uhr")
    assert CodebaseRAG._file_card(short) is None


def test_tests_and_tools_are_not_indexed_by_default(tmp_path):
    root = tmp_path / "code"
    for rel in ("backend/a.py", "backend/tests/test_a.py", "tools/beta_scenarios/rag_eval.py", "electron/main.js"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("x = 1\n", encoding="utf-8")
    rels = sorted(p.relative_to(root).as_posix() for p in CodebaseRAG(make_settings(tmp_path))._discover_files(root))
    assert rels == ["backend/a.py", "electron/main.js"]
    everything = CodebaseRAG(make_settings(tmp_path, extra_skip_dirs=[]))._discover_files(root)
    assert len(everything) == 4


class _Choice:
    def __init__(self, option, confidence=0.9, usable=True):
        self.option, self.confidence, self.usable = option, confidence, usable


@pytest.fixture
def rerank_rag(tmp_path):
    services = tmp_path / "code" / "backend" / "services"
    services.mkdir(parents=True)
    (services / "stt_service.py").write_text(
        '"""STTService — Mikrofon-Aufnahme und Transkription mit faster-whisper, Silero-VAD gegen Halluzinationen."""\n'
        "def transcribe(audio):\n    return 'text'\n", encoding="utf-8")
    (services / "telegram_service.py").write_text(
        '"""TelegramService — schickt Nachrichten und Genehmigungsanfragen aufs Handy des Nutzers."""\n'
        "def send(text):\n    return True\n", encoding="utf-8")
    rag = CodebaseRAG(make_settings(tmp_path))
    assert rag.index_codebase()["indexed"] is True
    return rag


@needs_rag_packages
def test_a_self_question_gets_the_file_the_model_picks_with_its_card_first(rerank_rag):
    asked = []

    def chooser(question, options, context=""):
        asked.append((question, dict(options), context))
        pick = next(key for key, label in options.items() if "telegram_service.py" in label)
        return _Choice(pick)

    rerank_rag.chooser = chooser
    context = rerank_rag.get_context_for_prompt("Wie schickst du mir Nachrichten aufs Handy?", about_self=True)
    assert context.startswith("TRINITY CODEBASE CONTEXT:\n# backend/services/telegram_service.py:1-1\nTelegramService")
    assert "stt_service.py:" not in context
    question, options, where = asked[0]
    assert options["none"].startswith("keine dieser Dateien") and len(options) <= 10
    assert any("schickt Nachrichten" in label for label in options.values())        # Steckbrief als Beschreibung
    assert "Wie schickst du mir Nachrichten aufs Handy?" in where


@needs_rag_packages
def test_a_sure_none_means_no_context_and_doubt_or_errors_fall_back_to_the_threshold(rerank_rag, monkeypatch):
    rerank_rag.chooser = lambda q, options, context="": _Choice("none", 0.95)
    assert rerank_rag.get_context_for_prompt("Wie schickst du mir Nachrichten?", about_self=True) is None
    fallback = []
    monkeypatch.setattr(rerank_rag, "get_relevant_context", lambda q, k=None: fallback.append(q) or [])
    rerank_rag.chooser = lambda q, options, context="": _Choice("f0", 0.3)            # unsicher
    assert rerank_rag.get_context_for_prompt("Frage A", about_self=True) is None and fallback == ["Frage A"]
    rerank_rag.chooser = lambda q, options, context="": (_ for _ in ()).throw(RuntimeError("Modell weg"))
    assert rerank_rag.get_context_for_prompt("Frage B", about_self=True) is None and fallback[-1] == "Frage B"


@needs_rag_packages
def test_code_tasks_without_self_reference_never_ask_the_model(rerank_rag):
    """Der Zusatzaufruf würde das Hauptmodell laden, der Router wiche danach vom Code-Modell aus."""
    rerank_rag.chooser = lambda *a, **k: pytest.fail("darf bei Code-Aufgaben nicht gefragt werden")
    rerank_rag.get_context_for_prompt("Schreib mir eine Python-Funktion für Primzahlen.")
