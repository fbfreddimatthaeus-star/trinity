"""
Langzeit-Erinnerung (2026-11-11, Auftrag „eigenes Gedächtnissystem, Trinity braucht möglichst nur noch Ollama“).

Bisher fand der Rückblick (MemoryService._recall) nur, was HEUTE gesagt wurde. Frühere Tage lagen im Vault
(Sessions/JJJJ-MM-TT.md, Recherchen, Projekte, Entscheidungen), aber niemand suchte darin. Hier werden diese Notizen
in Abschnitte zerlegt (eine Zusammenfassung je Tag, ein Wortwechsel Nutzer/Trinity, Absätze der Notizen) und mit
Ollama-Embeddings im eigenen Vektorspeicher (vector_store.py) durchsuchbar gemacht.

- Nur bei Rückfragen („Was hatten wir letzte Woche über X gesagt?“): höchstens zwei Treffer mit Datum, im selben
  Rückblick-Platz wie bisher — der Kontext-Aufbau und sein Budget (~1.500 Tokens) bleiben, wie CLAUDE.md sie verlangt.
- Nie identity.md und die Fakten (die stehen ohnehin immer im Kontext), nie Schlaf/ oder Finanzen/.
- Der Index wird im Hintergrund nachgezogen (`refresh_soon`, höchstens alle 15 Minuten, nur geänderte Dateien),
  nie während einer Antwort. Abgeleitete Suchdaten unter `<Vault>/rag_index/own/`, die Inhalte bleiben im Vault
  (Regel 8). Alles lokal: kein Text verlässt den PC.
- Regel 4/9/10: ohne Vault, ohne Ollama oder ohne Embedding-Modell gibt es einfach keine Treffer; abschaltbar mit
  `memory.long_term_recall: false`.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.memory_recall")

COLLECTION = "trinity_memory"
SOURCES = ("Sessions", "Projekte", "Entscheidungen", "FAQs", "research")
MAX_CHUNK_CHARS = 800
REFRESH_INTERVAL_SECONDS = 15 * 60
# Gemessen an einer Kopie des echten Vaults mit qwen3-embedding:0.6b (STATUS.md 2026-11-11): 8/8 Rückfragen trafen den
# richtigen Tag mit 0,486–0,805, Fragen ohne Bezug kamen höchstens auf 0,445. shortcut: 11 Fragen — nachmessen, wenn
# der Vault wächst (recall-Messskript im STATUS-Eintrag).
MIN_SCORE = 0.47
QUERY_INSTRUCTION = ("Instruct: Given a question about an earlier conversation with the assistant Trinity, retrieve "
                     "the passage of that conversation which answers it\nQuery: ")
_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_EXCHANGE_RE = re.compile(r"\*\*User:\*\*\s*(.*?)\s*(?:\*\*Trinity:\*\*\s*(.*?))?(?=\n\*\*User:\*\*|\Z)", re.S)


def _signature(path: Path) -> str:
    stat = path.stat()
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def chunk_note(rel: str, text: str) -> list[dict[str, Any]]:
    """Zerlegt eine Vault-Notiz. Sitzungen: Zusammenfassung + je ein Wortwechsel; sonst Absätze bis 800 Zeichen."""
    name = Path(rel).name
    date = (_DATE_RE.match(name) or [None, ""])[1]
    chunks: list[dict[str, Any]] = []
    if rel.startswith("Sessions/") and date:
        summary = re.search(r"## Zusammenfassung\s*\n(.*?)(?=\n## |\Z)", text, re.S)
        if summary and summary.group(1).strip():
            chunks.append({"kind": "summary", "text": f"Zusammenfassung vom {date}: {' '.join(summary.group(1).split())}"})
        for match in _EXCHANGE_RE.finditer(text):
            question, reply = " ".join(match.group(1).split()), " ".join((match.group(2) or "").split())
            if len(question.split()) < 2:
                continue
            chunks.append({"kind": "exchange", "text": f"Nutzer: {question}\nTrinity: {reply}".strip()})
    else:
        title = Path(rel).stem
        block = ""
        for paragraph in re.split(r"\n\s*\n", text):
            paragraph = " ".join(paragraph.split())
            if not paragraph:
                continue
            if block and len(block) + len(paragraph) > MAX_CHUNK_CHARS:
                chunks.append({"kind": "note", "text": f"{title}: {block}"})
                block = ""
            block = f"{block} {paragraph}".strip()
        if block:
            chunks.append({"kind": "note", "text": f"{title}: {block}"})
    for chunk in chunks:
        chunk["text"] = chunk["text"][:MAX_CHUNK_CHARS * 2]
        chunk["date"] = date
    return chunks


class MemoryRecall:
    def __init__(self, settings: dict, vault_path: Path | None, embedder=None):
        from backend.services.vector_store import OllamaEmbedder

        self.enabled = bool(cfg_get(settings, "memory.long_term_recall", True)) and vault_path is not None
        self.vault_path = Path(vault_path) if vault_path else None
        self.embedder = embedder or OllamaEmbedder(
            str(cfg_get(settings, "local_llm.base_url", "http://127.0.0.1:11434")),
            str(cfg_get(settings, "rag.ollama_embedding_model", "qwen3-embedding:0.6b")), timeout=20.0)
        self.min_score = float(cfg_get(settings, "memory.long_term_min_score", MIN_SCORE))
        self._collection = None
        self._lock = threading.RLock()
        self._refreshing = threading.Lock()
        self._last_refresh = 0.0
        self.stats: dict[str, int] = {"chunks": 0, "files": 0}

    def _store(self):
        if self._collection is None:
            from backend.services.vector_store import LocalClient

            self._collection = LocalClient(self.vault_path / "rag_index" / "own").get_or_create_collection(COLLECTION)
        return self._collection

    def _files(self) -> list[Path]:
        out = []
        for folder in SOURCES:
            base = self.vault_path / folder
            if base.is_dir():
                out += [p for p in sorted(base.rglob("*.md")) if not p.name.startswith("HEUTE")]
        return out

    # ------------------------------------------------------------------
    def refresh(self) -> dict[str, int]:
        """Nur geänderte Dateien neu einbetten; gelöschte entfernen. Nie eine Exception."""
        if not self.enabled or not self.vault_path.exists() or not self.embedder.available():
            return {"changed": 0, "chunks": 0}
        changed = 0
        try:
            with self._lock:
                store = self._store()
                known = {}
                for meta in store.get(include=["metadatas"])["metadatas"]:
                    known.setdefault(meta.get("file", ""), meta.get("signature", ""))
                current = {}
                for path in self._files():
                    rel = path.relative_to(self.vault_path).as_posix()
                    current[rel] = path
                for rel in set(known) - set(current):
                    store.delete(where={"file": rel})
                for rel, path in current.items():
                    signature = _signature(path)
                    if known.get(rel) == signature:
                        continue
                    chunks = chunk_note(rel, path.read_text(encoding="utf-8", errors="replace"))
                    store.delete(where={"file": rel})
                    if chunks:
                        vectors = self.embedder.encode([c["text"] for c in chunks])
                        store.upsert(ids=[f"{rel}::{i}" for i in range(len(chunks))],
                                     documents=[c["text"] for c in chunks], embeddings=vectors,
                                     metadatas=[{"file": rel, "signature": signature, "date": c["date"],
                                                 "kind": c["kind"]} for c in chunks])
                    changed += 1
                self.stats = {"chunks": store.count(), "files": len(current)}
        except Exception as exc:  # noqa: BLE001 — Regel 4: die Erinnerung ist ein Zusatz, nie ein Absturzgrund
            logger.warning("Langzeit-Erinnerung nicht aktualisiert: %s", exc)
        self._last_refresh = time.monotonic()
        if changed:
            logger.info("Langzeit-Erinnerung: %d Datei(en) neu eingebettet, %d Abschnitte", changed, self.stats["chunks"])
        return {"changed": changed, "chunks": self.stats["chunks"]}

    def forget(self, rels: list[str]) -> int:
        """Gelöschte Notizen sofort aus dem Index nehmen (Memory Explorer, 27.2), nicht erst beim nächsten Abgleich.
        Legt keinen Index an. Nie eine Exception."""
        if not self.enabled or not rels or not (self.vault_path / "rag_index" / "own").is_dir():
            return 0
        try:
            with self._lock:
                store = self._store()
                for rel in rels:
                    store.delete(where={"file": rel})
                self.stats["chunks"] = store.count()
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Gelöschte Notizen nicht aus der Langzeit-Erinnerung entfernt: %s", exc)
            return 0
        return len(rels)

    def refresh_soon(self) -> bool:
        """Im Hintergrund nachziehen, höchstens alle 15 Minuten und nie zweimal gleichzeitig."""
        if not self.enabled or time.monotonic() - self._last_refresh < REFRESH_INTERVAL_SECONDS and self._last_refresh:
            return False
        if not self._refreshing.acquire(blocking=False):
            return False
        self._last_refresh = time.monotonic()

        def run():
            try:
                self.refresh()
            finally:
                self._refreshing.release()

        threading.Thread(target=run, name="memory-recall-refresh", daemon=True).start()
        return True

    def search(self, query: str, k: int = 2) -> list[dict[str, Any]]:
        """Die `k` passendsten Abschnitte früherer Tage über `min_score`. Leer bei jedem Problem."""
        if not self.enabled or not query or not query.strip():
            return []
        try:
            with self._lock:
                store = self._store()
                if store.count() == 0:
                    return []
                vector = self.embedder.encode([f"{QUERY_INSTRUCTION}{query.strip()[:500]}"])
                result = store.query(query_embeddings=vector, n_results=k)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Langzeit-Suche fehlgeschlagen: %s", exc)
            return []
        hits = []
        for doc, meta, dist in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
            score = 1.0 - float(dist)
            if score >= self.min_score:
                hits.append({"text": doc, "date": meta.get("date", ""), "file": meta.get("file", ""), "score": score})
        return hits
