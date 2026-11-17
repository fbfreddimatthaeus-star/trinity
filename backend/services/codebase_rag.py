"""
CodebaseRAG — Trinity kennt sich selbst (Codebase-RAG, Phase 11 Feature 1).

Indexiert Trinitys eigenen Quellcode (.py/.js/.ts) lokal in ChromaDB
(Embeddings via sentence-transformers, CPU-only — die RX 6800 XT hat unter
Windows keine PyTorch-Unterstützung, siehe CLAUDE.md) und liefert die k
relevantesten Code-Ausschnitte zu einer Frage zurück. ModelRouter hängt
diesen Kontext bei task_type=="code" an den System-Prompt an (siehe dort),
damit Trinity über ihren eigenen Code (z.B. "wie funktioniert dein
TTS-Service?") tatsächlich Bescheid weiß, statt zu raten.

Architektur-Regel 4/9/10: chromadb/sentence-transformers sind schwere,
OPTIONALE Abhängigkeiten (~keine Grundvoraussetzung wie Ollama). Fehlen sie,
oder schlägt die Initialisierung fehl, läuft Trinity unverändert ohne RAG
weiter (`enabled` bleibt effektiv False für den Aufrufer, siehe
index_codebase()/get_relevant_context() — nie eine Exception nach draußen).
Import bewusst erst INNERHALB der Methoden (siehe vision_service.py für den
gleichen Präzedenzfall), nicht am Modulkopf — ein fehlendes Paket soll
Trinity nicht schon beim Start des Backends zum Absturz bringen.

Persistenz: standardmäßig `<memory.vault_path>/rag_index/` — außerhalb des
Git-Repos, wie der restliche Vault (Regel 8). Überschreibbar via
`rag.index_path`. Ist gar kein Vault konfiguriert (z.B. Minimal-Settings in
Tests), Fallback auf `memory/rag_index/` im Projekt selbst (git-ignoriert,
siehe .gitignore) — Trinity soll nie an einem fehlenden Vault-Pfad scheitern.
"""
from __future__ import annotations

import ast
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.codebase_rag")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_COLLECTION_NAME = "trinity_codebase"

# Dateiendungen, die indexiert werden (Auftrag: ".py und .js/.ts Dateien").
_INDEX_EXTENSIONS = {".py", ".js", ".ts"}

# Verzeichnisse, die nie durchsucht werden — generierte/fremde/riesige Ordner,
# deren Inhalt für "kennt sich selbst" irrelevant ist oder den Index unnötig
# aufbläht (node_modules allein wäre zehntausende Chunks).
_SKIP_DIR_NAMES = {
    "node_modules", "__pycache__", ".git", "venv", ".venv", "dist", "build",
    ".selfdev", "outputs", ".pytest_cache", ".tts_models",
    # Linie S (2026-10-21), Maßstab-Schutz: der Benchmark und der Privatordner mit den versteckten
    # Prüfskripten dürfen nie als Kontext bei Trinity landen — unabhängig von rag.extra_skip_dirs.
    "linie_s", "trinity-benchmark-private",
    "challenge",       # 2026-10-23: Trainingslager — Herausforderungen und Prüfer, gleicher Schutz
}

# Debounce-Fenster für watch_and_reindex(): mehrere schnelle Änderungen an
# derselben Datei (z.B. ein Editor, der beim Speichern mehrfach schreibt)
# lösen nur EINE Neuindexierung aus.
_WATCH_DEBOUNCE_SECONDS = 2.0
_WATCH_POLL_SECONDS = 1.0

# 4.6 (2026-09-27): Version dessen, was in einen Chunk eingeht (Zerlegung + eingebetteter Text,
# z.B. der "Datei: ..."-Header). Erhöhen, wenn sich das ändert — dann gilt beim nächsten Start jede
# Datei als geändert, und der Index wird einmal komplett neu gebaut.
_INDEX_FORMAT = 1
# P1.3 Re-Ranking: Kandidaten aus der Steckbrief- und der Abschnitts-Suche, höchstens 9 Dateien (+ „keine“
# = 10 Optionen, das Maximum von DecisionEngine.choose).
RERANK_CARD_HITS = 6
RERANK_CHUNK_HITS = 12
RERANK_MAX_FILES = 9
RERANK_SUMMARY_CHARS = 240
RERANK_QUESTION = "Welche Datei aus Trinitys eigenem Code beantwortet diese Frage am besten?"
# Wortlaut gemessen: „keine dieser Dateien passt“ ließ das Modell bei echten Selbstfragen öfter „keine“ wählen.
RERANK_NONE = "keine dieser Dateien — die Frage betrifft diesen Code nicht"
# Eigener Speicher mit Qwen3-Embedding (2026-11-11): Anweisung vor der Suchfrage (Modellkarte). Gemessen mit
# tools/beta_scenarios/rag_eval.py (STATUS.md): dieselbe Schwelle 0,5 trennt hier sauber.
OWN_QUERY_INSTRUCTION = ("Instruct: Given a question about the Trinity assistant's own source code, retrieve the code "
                         "that answers it\nQuery: ")
# Kommentarblock am Anfang einer .js/.ts-Datei (/** ... */ oder zusammenhängende //-Zeilen).
_LEADING_JS_COMMENT = re.compile(r"\A\s*(?:/\*.*?\*/|(?://[^\n]*\n\s*)+)", re.S)


class CodebaseRAG:
    def __init__(self, settings: dict[str, Any]):
        self.enabled = cfg_get(settings, "rag.enabled", True)
        configured_codebase = cfg_get(settings, "rag.codebase_path", "")
        self.codebase_path = Path(configured_codebase) if configured_codebase else PROJECT_ROOT
        self.index_path = self._resolve_index_path(settings)
        self._base_index_path = self.index_path
        # 2026-09-22, real live getestet: "all-MiniLM-L6-v2" (ursprünglicher
        # Auftrag) ist englisch-zentriert und findet bei DEUTSCHEN Fragen
        # gegen den (teils deutsch kommentierten) eigenen Code kaum etwas —
        # real gemessen: rohe Kosinus-Ähnlichkeit zwischen "Erkläre diesen
        # Code: wie funktioniert dein TTS-Service?" und dem tatsächlichen
        # `tts_service.py`-Docstring nur 0.227, deutlich unter jeder
        # sinnvollen Schwelle, obwohl der Treffer inhaltlich exakt passt.
        # "paraphrase-multilingual-MiniLM-L12-v2" ist für genau
        # Deutsch/Englisch-Kreuzsuche gebaut, bleibt CPU-only/klein genug
        # (Auftrag-Constraint), braucht dafür ein größeres Modell (~470MB
        # statt ~90MB) und einen Neu-Index (siehe _ensure_deps() unten:
        # ein Modellwechsel wird erkannt und der alte, inkompatible Index
        # automatisch geleert statt still falsche Ergebnisse zu liefern).
        self.embedding_model_name = cfg_get(settings, "rag.embedding_model", "paraphrase-multilingual-MiniLM-L12-v2")
        # Auftrag: "Chunks: 40 Zeilen pro Chunk, 10 Zeilen Overlap".
        self.chunk_lines = int(cfg_get(settings, "rag.chunk_lines", 40))
        self.chunk_overlap = int(cfg_get(settings, "rag.chunk_overlap_lines", 10))
        # P1.3 (2026-09-27, gemessen an 12 festen Selbstfragen, tools/beta_scenarios/rag_eval.py):
        # Testdateien schlugen die echten Module („Wie speicherst du Fakten?“ -> test_memory_service.py
        # vor memory_service.py), und das Mess-Werkzeug selbst stand mit seinen Fragen weit oben.
        self.skip_dirs = _SKIP_DIR_NAMES | {str(d) for d in (cfg_get(settings, "rag.extra_skip_dirs", ["tests", "tools"]) or [])}
        # P1.3: das Embedding-Modell liest höchstens 128 Tokens, die Abschnitte haben 380–760 — die Suche
        # sah nur ihren Anfang. Ein Steckbrief je Datei (Pfad + Anfang des Modul-Docstrings, der den Zweck
        # beschreibt) passt hinein.
        self.file_cards = bool(cfg_get(settings, "rag.file_cards", True))
        # P1.3: Re-Ranking durch ein Sprachmodell — `chooser` setzt main.py (DecisionEngine.choose).
        self.chooser = None
        self.rerank_enabled = bool(cfg_get(settings, "rag.rerank", True))
        self.rerank_min_confidence = float(cfg_get(settings, "rag.rerank_min_confidence", 0.5))
        # Steht an jedem Code-Chunk: andere Zerlegung = Datei neu indexieren (siehe index_codebase).
        self._chunking = f"{self.chunk_lines}/{self.chunk_overlap}/v{_INDEX_FORMAT}{'+card' if self.file_cards else ''}"
        self.top_k = int(cfg_get(settings, "rag.top_k", 5))
        # 2026-11-11 (Auftrag „nur noch Ollama“): eigener Vektorspeicher + Embeddings über Ollama statt chromadb und
        # sentence-transformers (backend/services/vector_store.py). "chromadb" = der alte Weg; fehlt das
        # Embedding-Modell in Ollama, nutzt Trinity den alten Weg, wenn er installiert ist, sonst kein RAG.
        self.backend = str(cfg_get(settings, "rag.backend", "ollama") or "ollama").strip().lower()
        self.ollama_embedding_model = str(cfg_get(settings, "rag.ollama_embedding_model", "qwen3-embedding:0.6b"))
        self.ollama_base_url = str(cfg_get(settings, "local_llm.base_url", "http://127.0.0.1:11434"))
        self._own = False
        self._own_checked_at = 0.0
        # Auftrag: "Nur einfügen wenn ... Query-Relevanz > 0.5 Score".
        self.relevance_threshold = float(cfg_get(settings, "rag.relevance_threshold", 0.5))
        self.watch_enabled = bool(cfg_get(settings, "rag.watch_enabled", True))

        self._lock = threading.RLock()
        self._client = None
        self._collection = None
        self._embedder = None
        self._deps_missing = False  # verhindert wiederholte, erfolglose Import-Versuche
        self.last_error: str | None = None
        self.stats: dict[str, int] = {"chunks": 0, "files": 0}

        self._observer = None
        self._pending_changes: dict[Path, float] = {}
        self._watch_thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    @staticmethod
    def _resolve_index_path(settings: dict[str, Any]) -> Path:
        configured = cfg_get(settings, "rag.index_path", "")
        if configured:
            return Path(configured)
        vault_path = cfg_get(settings, "memory.vault_path", "")
        if vault_path:
            return Path(vault_path) / "rag_index"
        return PROJECT_ROOT / "memory" / "rag_index"

    def index_ready(self) -> bool:
        """True, wenn ein nutzbarer Index existiert (mind. ein Chunk) — die
        Bedingung aus dem Auftrag ("nur einfügen wenn ChromaDB-Index
        existiert") für ModelRouter."""
        return self._collection is not None and self.stats.get("chunks", 0) > 0

    # ------------------------------------------------------------------
    def _ensure_deps(self) -> bool:
        """Lazy Init: chromadb-Client + Collection + Embedding-Modell. Gibt
        False zurück (statt zu werfen), wenn die Pakete fehlen oder die
        Initialisierung fehlschlägt — jeder Aufrufer behandelt das als
        "RAG gerade nicht verfügbar", nie als Absturzgrund (Regel 4/10)."""
        if self._collection is not None and self._embedder is not None:
            return True
        if self._deps_missing:
            return False
        with self._lock:
            if self._collection is not None and self._embedder is not None:
                return True
            if self.backend == "ollama" and self._init_own():
                return True
            try:
                import chromadb
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                self._deps_missing = True
                self.last_error = "deps_missing"
                logger.warning(
                    "CodebaseRAG deaktiviert — chromadb/sentence-transformers nicht installiert (%s). "
                    "Optionale Pakete mit `install.bat /full` nachholen, Trinity läuft bis dahin ohne RAG.",
                    exc,
                )
                return False
            try:
                self.index_path.mkdir(parents=True, exist_ok=True)
                # chromadb schickt sonst anonyme Nutzungsstatistiken hinaus (Standard True) — Trinity sendet nichts.
                self._client = chromadb.PersistentClient(
                    path=str(self.index_path), settings=chromadb.config.Settings(anonymized_telemetry=False))
                self._collection = self._client.get_or_create_collection(
                    _COLLECTION_NAME, metadata={"hnsw:space": "cosine"}
                )
                self._heal_embedding_model_mismatch()
                # device="cpu" ausdrücklich (Auftrag: "Kein VRAM nutzen — alles
                # CPU, AMD GPU hat keine PyTorch-Unterstützung unter Windows").
                self._embedder = SentenceTransformer(self.embedding_model_name, device="cpu")
                self.stats["chunks"] = self._safe_count()
                return True
            except Exception as exc:  # noqa: BLE001 — Regel 4: eine kaputte Init darf Trinity nie crashen
                self.last_error = "init_failed"
                logger.warning("CodebaseRAG-Initialisierung fehlgeschlagen: %s", exc)
                self._client = None
                self._collection = None
                self._embedder = None
                return False

    def _init_own(self) -> bool:
        """Eigener Speicher unter `<index>/own/` mit Ollama-Embeddings. False, wenn das Modell fehlt (dann höchstens
        alle 5 Minuten erneut nachsehen — es kann inzwischen geladen sein)."""
        from backend.services.vector_store import LocalClient, OllamaEmbedder

        if time.monotonic() - self._own_checked_at < 300 and self._own_checked_at:
            return False
        self._own_checked_at = time.monotonic()
        embedder = OllamaEmbedder(self.ollama_base_url, self.ollama_embedding_model)
        if not embedder.available():
            self.last_error = "embedding_model_missing"
            logger.info("Eigenes Code-Wissen braucht das Embedding-Modell %s in Ollama (ollama pull %s)",
                        self.ollama_embedding_model, self.ollama_embedding_model)
            return False
        try:
            own_path = self._base_index_path / "own"
            own_path.mkdir(parents=True, exist_ok=True)
            self._client = LocalClient(own_path)
            self._collection = self._client.get_or_create_collection(_COLLECTION_NAME)
            self.index_path = own_path
            self.embedding_model_name = f"ollama:{self.ollama_embedding_model}"
            self._own = True
            self._heal_embedding_model_mismatch()
            self._embedder = embedder
            self.stats["chunks"] = self._safe_count()
            self.last_error = None
            return True
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Eigener Vektorspeicher nicht nutzbar: %s", exc)
            self._client = self._collection = self._embedder = None
            self.index_path, self._own = self._base_index_path, False
            return False

    def _encode_query(self, query: str):
        """Qwen3-Embedding sucht besser mit einer Anweisung vor der Frage (nur die Frage, nie die Abschnitte)."""
        text = f"{OWN_QUERY_INSTRUCTION}{query}" if self._own else query
        return self._embedder.encode([text], convert_to_numpy=True).tolist()

    def _meta_path(self) -> Path:
        return self.index_path / "rag_meta.json"

    def _heal_embedding_model_mismatch(self) -> None:
        """Muss unter self._lock, NACH dem Erzeugen von self._collection,
        VOR dem Laden des Embedders aufgerufen werden. Chunks aus einem
        anderen Embedding-Modell liegen in einem anderen Vektorraum — eine
        Suche darüber liefert nicht etwa schlechtere, sondern SEMANTISCH
        BEDEUTUNGSLOSE Nachbarn, ohne dass irgendwo ein Fehler auftritt
        (real 2026-09-22 beim Modellwechsel entdeckt, bevor diese Prüfung
        existierte). Erkennt einen Wechsel über eine kleine `rag_meta.json`
        neben dem Index und leert die Collection dann automatisch (Regel 4:
        lieber einmal neu indexieren als dauerhaft falsche Treffer)."""
        meta_path = self._meta_path()
        try:
            if meta_path.exists():
                recorded = json.loads(meta_path.read_text(encoding="utf-8")).get("embedding_model")
                if recorded and recorded != self.embedding_model_name and self._safe_count() > 0:
                    logger.warning(
                        "RAG-Embedding-Modell geändert (%s -> %s) — bestehender Index ist damit inkompatibel "
                        "(anderer Vektorraum) und wird automatisch geleert, Neuindexierung folgt.",
                        recorded, self.embedding_model_name,
                    )
                    self._client.delete_collection(_COLLECTION_NAME)
                    self._collection = self._client.get_or_create_collection(
                        _COLLECTION_NAME, metadata={"hnsw:space": "cosine"}
                    )
            meta_path.write_text(json.dumps({"embedding_model": self.embedding_model_name}), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 — Regel 4: diese Prüfung selbst darf nie die Initialisierung verhindern
            logger.debug("Embedding-Modell-Wechsel-Erkennung fehlgeschlagen: %s", exc)

    def _safe_count(self) -> int:
        try:
            return int(self._collection.count())
        except Exception as exc:  # noqa: BLE001
            logger.debug("Chunk-Anzahl nicht ermittelbar: %s", exc)
            return 0

    # ------------------------------------------------------------------
    # Indexierung
    # ------------------------------------------------------------------
    def _discover_files(self, root: Path) -> list[Path]:
        # 4.6 (2026-09-27, gemessen): rglob lief erst durch venv und node_modules (zehntausende
        # Dateien) und filterte danach — 3,4 s bei jedem Start. os.walk steigt dort gar nicht ein.
        files: list[Path] = []
        try:
            for folder, dirnames, filenames in os.walk(root, onerror=lambda exc: logger.debug("RAG: %s", exc)):
                dirnames[:] = [name for name in dirnames if name not in self.skip_dirs]
                files.extend(Path(folder) / name for name in filenames if Path(name).suffix in _INDEX_EXTENSIONS)
        except OSError as exc:
            logger.warning("Codebase-Verzeichnis %s konnte nicht durchsucht werden: %s", root, exc)
        return sorted(files)

    def _chunk_file(self, path: Path) -> list[dict[str, Any]]:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            logger.debug("Konnte %s nicht lesen, überspringe: %s", path, exc)
            return []
        lines = text.splitlines()
        if not lines:
            return []
        step = max(self.chunk_lines - self.chunk_overlap, 1)
        chunks = []
        start = 0
        while start < len(lines):
            end = min(start + self.chunk_lines, len(lines))
            chunk_text = "\n".join(lines[start:end])
            if chunk_text.strip():
                chunks.append({"start": start + 1, "end": end, "text": chunk_text})
            if end >= len(lines):
                break
            start += step
        return chunks

    def _index_single_file(self, file_path: Path, root: Path) -> int:
        """Muss unter self._lock aufgerufen werden. Löscht zuerst alle
        vorhandenen Chunks dieser Datei (Metadaten-Filter auf 'file') und
        fügt die aktuellen neu ein — macht diese Methode sowohl für die
        volle Indexierung als auch für die inkrementelle Reindexierung
        einzelner geänderter Dateien (watch_and_reindex) nebenwirkungsfrei
        wiederholbar, ohne verwaiste alte Chunks stehen zu lassen."""
        try:
            rel = file_path.relative_to(root).as_posix()
        except ValueError:
            return 0
        try:
            self._collection.delete(where={"file": rel})
        except Exception as exc:  # noqa: BLE001 — ein Lösch-Fehlschlag darf die Neuindexierung nicht verhindern
            logger.debug("Konnte alte Chunks für %s nicht löschen: %s", rel, exc)

        chunks = self._chunk_file(file_path)
        if not chunks:
            return 0
        card = self._file_card(file_path) if self.file_cards else None
        try:
            mtime = file_path.stat().st_mtime
            signature = self._file_signature(file_path)
            texts = [c["text"] for c in chunks]
            # 2026-09-22, real live gefunden: der reine Chunk-Text allein lässt
            # den Dateinamen unter den Tisch fallen — oft der stärkste
            # Signal-Träger (z.B. "tts_service.py" für eine "TTS-Service"-
            # Frage). Real gemessen: OHNE Header landete tts_service.py für
            # "Erkläre diesen Code: wie funktioniert dein TTS-Service?" nur auf
            # Rang 10/40 trotz inhaltlich korrektem Treffer; MIT Header (nur
            # für die Embedding-Berechnung, siehe unten) sprang es auf Rang 1
            # (Kosinus 0.499 -> 0.524), während die neun vorher besser
            # platzierten, thematisch falschen Dateien gleichzeitig abfielen
            # (Spitzenreiter 0.554 -> 0.456) — also eine echte Rang-
            # Verbesserung, kein reiner Score-Offset. Der Header fließt
            # bewusst NUR in die Embedding-Berechnung ein, NICHT in
            # `documents` (was das Modell später zu lesen bekommt) — dafür
            # setzt schon _format_chunk() sein eigenes "# datei:zeilen"-
            # Format, ein zweiter Header dort wäre nur Redundanz.
            embed_texts = [f"Datei: {rel}\n\n{t}" for t in texts]
            ids = [f"{rel}::{c['start']}-{c['end']}" for c in chunks]
            metadatas = [
                {"file": rel, "start_line": c["start"], "end_line": c["end"], "mtime": mtime,
                 "signature": signature, "source": "code"}
                for c in chunks
            ]
            if card:
                texts.append(card["text"])
                embed_texts.append(f"Datei: {rel}\nZweck: {card['text']}")
                ids.append(f"{rel}::card")
                metadatas.append({"file": rel, "start_line": 1, "end_line": card["end"], "mtime": mtime,
                                  "signature": signature, "source": "code", "kind": "card"})
            embeddings = self._embedder.encode(
                embed_texts, show_progress_bar=False, convert_to_numpy=True
            ).tolist()
            self._collection.upsert(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)
            return len(chunks)
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine einzelne Datei darf die Indexierung nie ganz abbrechen
            logger.warning("Konnte %s nicht indexieren: %s", rel, exc)
            return 0

    @staticmethod
    def _file_card(path: Path) -> dict[str, Any] | None:
        """Steckbrief einer Datei (P1.3): der Modul-Docstring (.py) bzw. der Kommentarblock am Dateianfang
        (.js/.ts), höchstens 1500 Zeichen — beschreibt fast überall auf Deutsch, wofür die Datei da ist.
        None, wenn es keinen brauchbaren gibt."""
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None
        text, end = "", 1
        if path.suffix == ".py":
            try:
                tree = ast.parse(source)
            except (SyntaxError, ValueError):
                return None
            doc = ast.get_docstring(tree)
            if doc and tree.body:
                text, end = doc, getattr(tree.body[0], "end_lineno", 1) or 1
        else:
            match = _LEADING_JS_COMMENT.match(source)
            if match:
                block = match.group(0)
                text = "\n".join(re.sub(r"^\s*(/\*+|\*/|\*|//)\s?", "", line) for line in block.splitlines())
                end = block.count("\n") + 1
        text = text.strip()
        if len(text) < 40:
            return None
        return {"start": 1, "end": end, "text": text[:1500]}

    def _file_signature(self, path: Path) -> str:
        # Als Text, nicht als Kommazahl: Chroma rundet Float-Metadaten auf Mikrosekunden
        # (real gemessen: ...504.7400339 kam als ...504.740034 zurück) — dann passte nie etwas.
        stat = path.stat()
        return f"{stat.st_mtime_ns}:{stat.st_size}:{self._chunking}"

    def _indexed_files(self) -> dict[str, str | None]:
        """Unter self._lock: {datei: signatur} aller Code-Chunks im Index. Passen die Chunks einer
        Datei nicht zusammen (halb indexiert) oder fehlt die Signatur (Index von vor 4.6), steht dort
        None. Leer bei einem Fehler — dann wird eben alles neu indexiert."""
        try:
            result = self._collection.get(where={"source": "code"}, include=["metadatas"])
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("RAG: vorhandene Chunks nicht lesbar, indexiere alles neu: %s", exc)
            return {}
        seen: dict[str, set] = {}
        for meta in result.get("metadatas") or []:
            meta = meta or {}
            if meta.get("file"):
                seen.setdefault(meta["file"], set()).add(meta.get("signature"))
        return {rel: next(iter(sigs)) if len(sigs) == 1 else None for rel, sigs in seen.items()}

    def _unchanged(self, file_path: Path, indexed: str | None) -> bool:
        if not indexed:
            return False
        try:
            return indexed == self._file_signature(file_path)
        except OSError:
            return False

    def index_codebase(self, path: str | Path | None = None) -> dict[str, Any]:
        """Indexierung beim Start. Gibt IMMER ein Dict mit 'indexed'
        (bool)/'chunks'/'files' zurück — nie eine Exception (Regel 4), auch
        wenn chromadb/sentence-transformers fehlen oder der Pfad nicht
        existiert.

        4.6 (2026-09-27): nur geänderte Dateien werden neu eingebettet — eine
        Datei mit gleicher Änderungszeit, Größe und Zerlegung (`_chunking`) wie
        im Index wird übersprungen (vorher ~60 s Prozessorlast bei jedem Start).
        Dateien, die es nicht mehr gibt (gelöscht, während Trinity aus war),
        fliegen aus dem Index; vorher blieben ihre Chunks für immer stehen."""
        if not self.enabled:
            return {"indexed": False, "chunks": 0, "files": 0}
        root = Path(path) if path else self.codebase_path
        if not root.exists():
            logger.warning("RAG: Codebase-Pfad %s existiert nicht — keine Indexierung", root)
            return {"indexed": False, "chunks": 0, "files": 0}
        started = time.monotonic()
        with self._lock:
            if not self._ensure_deps():
                return {"indexed": False, "chunks": 0, "files": 0}
            files = self._discover_files(root)
            indexed = self._indexed_files()
        # A4 (2026-09-26, echt gefunden): die Sperre je Datei statt über den ganzen Lauf — beim Start
        # dauert der Lauf ~60 s, und so lange warteten Code-Fragen auf die Suche. Löschen + Neu-
        # einfügen einer Datei bleibt zusammen unter der Sperre (nie halb indexiert sichtbar).
        present, skipped, embedded = set(), 0, 0
        for file_path in files:
            rel = file_path.relative_to(root).as_posix()
            present.add(rel)
            if self._unchanged(file_path, indexed.get(rel)):
                skipped += 1
                continue
            with self._lock:
                # Leere Dateien (__init__.py) haben keine Chunks — sie kosten nichts und zählen nicht.
                embedded += 1 if self._index_single_file(file_path, root) else 0
        # Nur für die eigene Codebase aufräumen — ein Lauf über einen anderen Pfad kennt deren Dateien nicht.
        stale = [rel for rel in indexed if rel not in present] if root == self.codebase_path else []
        with self._lock:
            for rel in stale:
                try:
                    self._collection.delete(where={"file": rel})
                except Exception as exc:  # noqa: BLE001 — Regel 4
                    logger.debug("RAG: Chunks der gelöschten Datei %s nicht entfernt: %s", rel, exc)
            self.stats = {"chunks": self._safe_count(), "files": len(files)}
        logger.info(
            "RAG: Codebase indexiert - %s Chunks aus %s Dateien (%s neu eingebettet, %s unverändert, %s entfernt, %.1f s)",
            self.stats["chunks"], self.stats["files"], embedded, skipped, len(stale),
            time.monotonic() - started,
        )
        return {"indexed": True, **self.stats}

    # ------------------------------------------------------------------
    # Abfrage
    # ------------------------------------------------------------------
    def get_relevant_context(self, query: str, k: int | None = None) -> list[dict[str, Any]]:
        """Gibt die k relevantesten Chunks zurück (Code UND — nach einem
        Lernzyklus, siehe codebase_learner.py — kuratierte Interaktions-
        Beispiele), unabhängig vom relevance_threshold. `score`: 1.0 =
        identisch, 0.0 = keine erkennbare Ähnlichkeit (aus Chromas
        Cosinus-Distanz abgeleitet). Leere Liste bei fehlendem Index/Fehler/
        leerer Query — nie eine Exception."""
        if not self.enabled or not query or not query.strip():
            return []
        if not self._ensure_deps():
            return []
        n = k or self.top_k
        try:
            with self._lock:
                if self._safe_count() == 0:
                    return []
                embedding = self._encode_query(query)
                result = self._collection.query(query_embeddings=embedding, n_results=min(n, self._safe_count()))
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine fehlgeschlagene Suche liefert einfach nichts
            logger.warning("RAG-Suche fehlgeschlagen: %s", exc)
            return []

        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        dists = (result.get("distances") or [[]])[0]
        chunks = []
        for doc, meta, dist in zip(docs, metas, dists):
            meta = meta or {}
            score = max(0.0, 1.0 - float(dist))
            chunks.append({
                "text": doc,
                "file": meta.get("file", ""),
                "start_line": meta.get("start_line"),
                "end_line": meta.get("end_line"),
                "source": meta.get("source", "code"),
                "score": score,
            })
        return chunks

    def get_context_for_prompt(self, query: str, min_score: float | None = None, about_self: bool = False) -> str | None:
        """Für ModelRouter (task_type=='code' und Selbstfragen): fertig formatierter
        System-Prompt-Block, oder None wenn kein Index existiert oder nichts passt.

        P1.3 (2026-09-27): ist ein `chooser` gesetzt (DecisionEngine.choose, main.py),
        wählt das Sprachmodell unter den Kandidaten-Dateien — gemessen an 12 festen
        Selbstfragen 11/12 statt 2/12 (an frischen Fragen 3/8 statt 1/8) mit der
        richtigen Datei im Prompt. Nur für Selbstfragen (`about_self`, vom Router):
        bei Code-Aufgaben würde der zusätzliche Aufruf das Hauptmodell laden, und der
        Router wiche danach vom Code-Modell aus — die laufen deshalb wie bisher über
        die Schwelle. Sagt das Modell sicher „keine“, gibt es keinen Kontext; ist es
        unsicher oder scheitert es, gilt ebenfalls die Relevanzschwelle (Auftrag:
        "Nur einfügen wenn ChromaDB-Index existiert und Query-Relevanz > 0.5 Score")."""
        if not self.enabled or not self.index_ready():
            return None
        if about_self and min_score is None and self.rerank_enabled and self.chooser is not None:
            picked = self._rerank(query)
            if picked == "":
                return None
            if picked:
                chunks = self.file_context(picked, query)
                if chunks:
                    return self._format_context(chunks)
        threshold = self.relevance_threshold if min_score is None else min_score
        chunks = [c for c in self.get_relevant_context(query, k=self.top_k) if c["score"] > threshold]
        if not chunks:
            return None
        return self._format_context(chunks)

    def _format_context(self, chunks: list[dict[str, Any]]) -> str:
        formatted = "\n\n".join(self._format_chunk(c) for c in chunks)
        return (
            "TRINITY CODEBASE CONTEXT:\n" + formatted +
            "\n\nNutze diesen Kontext wenn du über Trinity's Code sprichst. Kommentare darin können veraltete Werte "
            "nennen (z. B. frühere Modelle) — aktuelle Einstellungen stehen nur im Steckbrief."
        )

    # ------------------------------------------------------------------
    # Re-Ranking (P1.3)
    # ------------------------------------------------------------------
    def candidate_files(self, query: str, limit: int = RERANK_MAX_FILES) -> list[str]:
        """Kandidaten-Dateien für eine Frage: zuerst die Steckbrief-Suche (Datei-Ebene — gemessen fand
        sie alle 12 Einstell-Fragen unter den ersten 6), dann die Dateien der besten Abschnitte."""
        if not query or not self._ensure_deps():
            return []
        files: list[str] = []
        try:
            with self._lock:
                count = self._safe_count()
                if count == 0:
                    return []
                embedding = self._encode_query(query)
                for where, n in (({"kind": "card"}, RERANK_CARD_HITS), ({"source": "code"}, RERANK_CHUNK_HITS)):
                    try:
                        result = self._collection.query(query_embeddings=embedding, n_results=min(n, count), where=where)
                    except Exception as exc:  # noqa: BLE001 — z.B. noch keine Steckbriefe im Index
                        logger.debug("RAG-Kandidaten (%s) nicht lesbar: %s", where, exc)
                        continue
                    files += [(meta or {}).get("file", "") for meta in (result.get("metadatas") or [[]])[0]]
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("RAG-Kandidaten fehlgeschlagen: %s", exc)
            return []
        return list(dict.fromkeys(f for f in files if f and f != "interaction"))[:limit]

    def file_summary(self, rel: str) -> str:
        card = self._file_card(self.codebase_path / rel)
        return " ".join((card or {}).get("text", "").split())[:RERANK_SUMMARY_CHARS]

    def file_context(self, rel: str, query: str, max_chunks: int = 3) -> list[dict[str, Any]]:
        """Steckbrief + die `max_chunks` besten Abschnitte EINER Datei für die Frage."""
        if not self._ensure_deps():
            return []
        try:
            with self._lock:
                embedding = self._encode_query(query)
                result = self._collection.query(query_embeddings=embedding, n_results=max_chunks + 1,
                                                where={"file": rel})
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("RAG-Abschnitte für %s nicht lesbar: %s", rel, exc)
            return []
        chunks = []
        for doc, meta in zip((result.get("documents") or [[]])[0], (result.get("metadatas") or [[]])[0]):
            meta = meta or {}
            chunks.append({"text": doc, "file": rel, "start_line": meta.get("start_line"),
                           "end_line": meta.get("end_line"), "source": "code", "card": meta.get("kind") == "card"})
        chunks.sort(key=lambda c: not c["card"])                            # Steckbrief zuerst
        return chunks[: max_chunks + 1]

    def _rerank(self, query: str) -> str | None:
        """Datei, die das Sprachmodell wählt; "" = es sagt sicher „keine“; None = unsicher oder
        gescheitert (dann gilt die alte Schwelle)."""
        files = self.candidate_files(query)
        if not files:
            return None
        options = {f"f{i}": f"{f} — {self.file_summary(f)}" for i, f in enumerate(files)}
        options["none"] = RERANK_NONE
        started = time.monotonic()
        try:
            choice = self.chooser(RERANK_QUESTION, options, context=f"Frage des Nutzers an Trinity: „{query.strip()[:500]}“")
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("RAG-Re-Ranking fehlgeschlagen: %s", exc)
            return None
        option = getattr(choice, "option", None)
        confidence = float(getattr(choice, "confidence", 0.0) or 0.0)
        if not getattr(choice, "usable", False) or option not in options or confidence < self.rerank_min_confidence:
            return None
        picked = "" if option == "none" else files[int(option[1:])]
        logger.info("RAG-Re-Ranking: %s (p=%.2f, %d Kandidaten, %.0f ms)", picked or "keine Datei", confidence,
                    len(files), (time.monotonic() - started) * 1000)
        return picked

    @staticmethod
    def _format_chunk(chunk: dict[str, Any]) -> str:
        if chunk.get("source") == "interaction":
            return f"# Früheres Beispiel ({chunk.get('date', '')})\n{chunk['text']}"
        return f"# {chunk['file']}:{chunk['start_line']}-{chunk['end_line']}\n{chunk['text']}"

    # ------------------------------------------------------------------
    # Kontinuierliches Lernen (codebase_learner.py)
    # ------------------------------------------------------------------
    def add_interaction_chunks(self, entries: list[dict[str, Any]]) -> int:
        """`entries`: [{'id', 'text', 'date'}, ...] — 'id' MUSS deterministisch
        sein (z.B. Hash des Textes), damit ein wiederholter Lernzyklus
        dieselbe Interaktion überschreibt statt zu duplizieren (siehe
        CodebaseLearner). Gibt die Anzahl tatsächlich hinzugefügter
        Beispiele zurück, 0 bei Fehler/fehlenden Abhängigkeiten (Regel 4)."""
        if not self.enabled or not entries:
            return 0
        with self._lock:
            if not self._ensure_deps():
                return 0
            try:
                texts = [e["text"] for e in entries]
                ids = [e["id"] for e in entries]
                metadatas = [
                    {"source": "interaction", "date": e.get("date", ""), "file": "interaction"} for e in entries
                ]
                embeddings = self._embedder.encode(texts, show_progress_bar=False, convert_to_numpy=True).tolist()
                self._collection.upsert(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)
                self.stats["chunks"] = self._safe_count()
                return len(entries)
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.warning("Konnte Interaktions-Beispiele nicht zum RAG-Index hinzufügen: %s", exc)
                return 0

    # ------------------------------------------------------------------
    # Datei-Überwachung (watchdog)
    # ------------------------------------------------------------------
    def watch_and_reindex(self) -> bool:
        """Startet einen dauerhaften Hintergrund-Watcher (watchdog Observer,
        eigener Thread) auf `codebase_path` — bei jeder Änderung/Erstellung/
        Löschung einer .py/.js/.ts-Datei wird NUR diese Datei neu indexiert
        (nicht die gesamte Codebase, Auftrag: "nur geänderte Dateien"),
        entprellt um `_WATCH_DEBOUNCE_SECONDS`. Kehrt sofort zurück (der
        Observer läuft in seinem eigenen Thread) — main.py ruft das einmal
        als Hintergrund-Task auf. Gibt False zurück (statt zu werfen), wenn
        watchdog fehlt oder RAG deaktiviert ist (Regel 4/9/10)."""
        if not self.enabled or not self.watch_enabled:
            return False
        if not self._ensure_deps():
            return False
        with self._lock:
            if self._observer is not None:
                return True  # schon aktiv, kein zweiter Observer nötig
            try:
                from watchdog.events import FileSystemEventHandler
                from watchdog.observers import Observer
            except ImportError as exc:
                logger.warning(
                    "watchdog nicht installiert — automatisches Reindexieren bei Dateiänderung deaktiviert: %s", exc
                )
                return False

            rag = self

            class _Handler(FileSystemEventHandler):
                def on_any_event(self, event):  # noqa: ANN001 — watchdog-API
                    if event.is_directory:
                        return
                    changed = Path(event.src_path)
                    if changed.suffix not in _INDEX_EXTENSIONS:
                        return
                    if any(part in rag.skip_dirs for part in changed.parts):
                        return
                    rag._queue_change(changed)

            try:
                observer = Observer()
                observer.schedule(_Handler(), str(self.codebase_path), recursive=True)
                observer.start()
            except Exception as exc:  # noqa: BLE001 — Regel 4/10: z.B. kein Dateisystem-Watch-Support in dieser Umgebung
                logger.warning("RAG-Datei-Überwachung konnte nicht gestartet werden: %s", exc)
                return False
            self._observer = observer
            self._watch_thread = threading.Thread(target=self._debounce_loop, daemon=True)
            self._watch_thread.start()
        logger.info("RAG: Datei-Überwachung gestartet (%s)", self.codebase_path)
        return True

    def stop_watching(self) -> None:
        with self._lock:
            observer = self._observer
            self._observer = None
        if observer is not None:
            observer.stop()
            observer.join(timeout=5)

    def _queue_change(self, path: Path) -> None:
        with self._lock:
            self._pending_changes[path] = time.monotonic()

    def _debounce_loop(self) -> None:
        while True:
            time.sleep(_WATCH_POLL_SECONDS)
            with self._lock:
                if self._observer is None:
                    return  # stop_watching() wurde aufgerufen
                now = time.monotonic()
                ready = [p for p, t in self._pending_changes.items() if now - t >= _WATCH_DEBOUNCE_SECONDS]
                for p in ready:
                    del self._pending_changes[p]
            for changed_path in ready:
                self._reindex_changed_file(changed_path)

    def _reindex_changed_file(self, changed_path: Path) -> None:
        try:
            with self._lock:
                if changed_path.exists():
                    n = self._index_single_file(changed_path, self.codebase_path)
                    logger.info("RAG: %s neu indexiert (%s Chunks)", changed_path.relative_to(self.codebase_path), n)
                else:
                    rel = changed_path.relative_to(self.codebase_path).as_posix()
                    self._collection.delete(where={"file": rel})
                    logger.info("RAG: %s aus dem Index entfernt (gelöscht)", rel)
                self.stats["chunks"] = self._safe_count()
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein Reindexierungs-Fehler darf den Watcher nie beenden
            logger.warning("RAG: Reindexierung von %s fehlgeschlagen: %s", changed_path, exc)
