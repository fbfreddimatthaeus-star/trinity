"""
Eigener Vektorspeicher + Embeddings über Ollama (2026-11-11, Auftrag „Trinity braucht möglichst nur noch Ollama“,
Zieldatei 5.6 Eigenbau vor Fremddienst).

Ersetzt für das Code-Wissen (codebase_rag.py) und die Langzeit-Erinnerung (memory_recall.py) die beiden schweren
Fremd-Bausteine chromadb und sentence-transformers (samt PyTorch und dem Download von Hugging Face):

- `OllamaEmbedder`: Embeddings über die lokale Ollama-Schnittstelle `/api/embed` (Standard `qwen3-embedding:0.6b`,
  mehrsprachig, Apache-2.0, liest bis 32k Tokens — das alte MiniLM sah nur die ersten 128). Vektoren normiert.
- `LocalClient`/`LocalCollection`: genau die Teilmenge der chromadb-API, die Trinity nutzt (count, upsert, delete,
  get, query mit Kosinus-Distanz und einfachem Metadaten-Filter). Gespeichert als `<name>.json` (IDs, Texte,
  Metadaten) + `<name>.npy` (float32-Matrix), atomar ersetzt. Für Trinitys Größe (einige tausend Abschnitte) ist
  eine exakte Suche per Matrixprodukt schneller als jeder Index und braucht keinen.

Regel 4: Fehler werfen hier eine Exception — die Aufrufer (codebase_rag, memory_recall) fangen sie wie bisher bei
chromadb ab. Regel 8: hier liegen nur abgeleitete Suchdaten, die Inhalte bleiben im Vault.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

import numpy as np
import requests

logger = logging.getLogger("trinity.vector_store")

DEFAULT_EMBED_MODEL = "qwen3-embedding:0.6b"
_BATCH = 32
_SAFE_NAME = set("abcdefghijklmnopqrstuvwxyz0123456789_-")


class EmbeddingModelMissing(RuntimeError):
    """Ollama läuft, das Embedding-Modell ist aber nicht installiert (HTTP 404)."""


class OllamaEmbedder:
    """Duck-Typ von SentenceTransformer.encode(): Liste von Texten -> np.ndarray (normiert)."""

    def __init__(self, base_url: str, model: str = DEFAULT_EMBED_MODEL, timeout: float = 120.0, max_chars: int = 6000):
        self.base_url = base_url.replace("localhost", "127.0.0.1").rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_chars = max_chars          # shortcut: Zeichen statt Tokens begrenzt, reicht für Code-Abschnitte

    def encode(self, texts, convert_to_numpy: bool = True, show_progress_bar: bool = False, **_kwargs) -> np.ndarray:
        items = [str(t or " ")[: self.max_chars] for t in (texts if isinstance(texts, (list, tuple)) else [texts])]
        rows: list[list[float]] = []
        for start in range(0, len(items), _BATCH):
            response = requests.post(f"{self.base_url}/api/embed",
                                     json={"model": self.model, "input": items[start:start + _BATCH]},
                                     timeout=self.timeout)
            if response.status_code == 404:
                raise EmbeddingModelMissing(self.model)
            response.raise_for_status()
            batch = response.json().get("embeddings") or []
            if len(batch) != len(items[start:start + _BATCH]):
                raise RuntimeError("Ollama lieferte nicht für jeden Text ein Embedding")
            rows += batch
        matrix = np.asarray(rows, dtype=np.float32).reshape(len(items), -1)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        return matrix / np.where(norms == 0, 1.0, norms)

    def available(self) -> bool:
        """True, wenn Ollama das Modell kennt (ohne es zu laden)."""
        try:
            r = requests.post(f"{self.base_url}/api/show", json={"model": self.model}, timeout=5)
            return r.status_code == 200
        except requests.RequestException:
            return False


def _matches(meta: dict, where: dict | None) -> bool:
    if not where:
        return True
    for key, expected in where.items():
        if key == "$and":
            if not all(_matches(meta, part) for part in expected):
                return False
        elif isinstance(expected, dict) and "$in" in expected:
            if meta.get(key) not in expected["$in"]:
                return False
        elif meta.get(key) != expected:
            return False
    return True


class LocalCollection:
    def __init__(self, folder: Path, name: str):
        if not name or set(name) - _SAFE_NAME:
            raise ValueError(f"ungültiger Name: {name!r}")
        self.folder = Path(folder)
        self.name = name
        self._lock = threading.RLock()
        self._ids: list[str] = []
        self._docs: list[str] = []
        self._metas: list[dict] = []
        self._vectors = np.zeros((0, 0), dtype=np.float32)
        self._load()

    # --- Persistenz ---------------------------------------------------------------------------------------------
    @property
    def _json_path(self) -> Path:
        return self.folder / f"{self.name}.json"

    @property
    def _npy_path(self) -> Path:
        return self.folder / f"{self.name}.npy"

    def _load(self) -> None:
        if not self._json_path.exists():
            return
        try:
            data = json.loads(self._json_path.read_text(encoding="utf-8"))
            vectors = np.load(self._npy_path) if self._npy_path.exists() else np.zeros((0, 0), dtype=np.float32)
            if len(data.get("ids", [])) != len(vectors):
                raise ValueError("Texte und Vektoren passen nicht zusammen")
            self._ids, self._docs, self._metas = list(data["ids"]), list(data["documents"]), list(data["metadatas"])
            self._vectors = vectors.astype(np.float32, copy=False)
        except Exception as exc:  # noqa: BLE001 — ein kaputter Index wird neu gebaut, nie ein Absturz
            logger.warning("Vektorspeicher %s unlesbar, fange leer an: %s", self.name, exc)
            self._ids, self._docs, self._metas = [], [], []
            self._vectors = np.zeros((0, 0), dtype=np.float32)

    def _save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp_json = self._json_path.with_suffix(".json.tmp")
        tmp_npy = self.folder / f"{self.name}.tmp.npy"
        tmp_json.write_text(json.dumps({"ids": self._ids, "documents": self._docs, "metadatas": self._metas},
                                       ensure_ascii=False), encoding="utf-8")
        np.save(tmp_npy, self._vectors)
        os.replace(tmp_npy, self._npy_path)
        os.replace(tmp_json, self._json_path)

    # --- chromadb-Teilmenge -------------------------------------------------------------------------------------
    def count(self) -> int:
        return len(self._ids)

    def upsert(self, ids, documents, embeddings, metadatas) -> None:
        vectors = np.asarray(embeddings, dtype=np.float32)
        if vectors.ndim != 2 or len(vectors) != len(ids) or len(documents) != len(ids) or len(metadatas) != len(ids):
            raise ValueError("ids, documents, embeddings und metadatas brauchen gleiche Länge")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors = vectors / np.where(norms == 0, 1.0, norms)
        with self._lock:
            if len(self._ids) and self._vectors.shape[1] != vectors.shape[1]:
                raise ValueError("Embedding-Dimension passt nicht zum Index (anderes Modell?)")
            position = {item: i for i, item in enumerate(self._ids)}
            new_rows = []
            for item, doc, vec, meta in zip(ids, documents, vectors, metadatas):
                if item in position:
                    i = position[item]
                    self._docs[i], self._metas[i] = doc, dict(meta or {})
                    self._vectors[i] = vec
                else:
                    position[item] = len(self._ids) + len(new_rows)
                    new_rows.append((item, doc, vec, dict(meta or {})))
            if new_rows:
                self._ids += [r[0] for r in new_rows]
                self._docs += [r[1] for r in new_rows]
                self._metas += [r[3] for r in new_rows]
                stacked = np.stack([r[2] for r in new_rows])
                self._vectors = stacked if self._vectors.size == 0 else np.vstack([self._vectors, stacked])
            self._save()

    def delete(self, ids=None, where: dict | None = None) -> None:
        with self._lock:
            drop = set(ids or [])
            keep = [i for i, (item, meta) in enumerate(zip(self._ids, self._metas))
                    if item not in drop and not (where and _matches(meta, where))]
            if len(keep) == len(self._ids):
                return
            self._ids = [self._ids[i] for i in keep]
            self._docs = [self._docs[i] for i in keep]
            self._metas = [self._metas[i] for i in keep]
            self._vectors = self._vectors[keep] if keep else np.zeros((0, 0), dtype=np.float32)
            self._save()

    def get(self, where: dict | None = None, include=None, ids=None) -> dict[str, Any]:  # noqa: ARG002 — chromadb-Signatur
        with self._lock:
            wanted = set(ids or [])
            rows = [i for i, (item, meta) in enumerate(zip(self._ids, self._metas))
                    if _matches(meta, where) and (not wanted or item in wanted)]
            return {"ids": [self._ids[i] for i in rows], "documents": [self._docs[i] for i in rows],
                    "metadatas": [dict(self._metas[i]) for i in rows]}

    def query(self, query_embeddings, n_results: int = 5, where: dict | None = None, include=None) -> dict[str, Any]:  # noqa: ARG002
        queries = np.asarray(query_embeddings, dtype=np.float32)
        if queries.ndim == 1:
            queries = queries[None, :]
        out: dict[str, list] = {"ids": [], "documents": [], "metadatas": [], "distances": []}
        with self._lock:
            rows = np.array([i for i, meta in enumerate(self._metas) if _matches(meta, where)], dtype=int)
            for q in queries:
                if rows.size == 0 or n_results <= 0:
                    for key in out:
                        out[key].append([])
                    continue
                norm = float(np.linalg.norm(q)) or 1.0
                sims = self._vectors[rows] @ (q / norm)
                k = min(int(n_results), rows.size)
                top = np.argpartition(-sims, k - 1)[:k]
                top = top[np.argsort(-sims[top])]
                picked = rows[top]
                out["ids"].append([self._ids[i] for i in picked])
                out["documents"].append([self._docs[i] for i in picked])
                out["metadatas"].append([dict(self._metas[i]) for i in picked])
                out["distances"].append([float(1.0 - s) for s in sims[top]])      # Kosinus-Distanz wie chromadb
        return out


class LocalClient:
    """Duck-Typ von chromadb.PersistentClient für get_or_create_collection/delete_collection."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._collections: dict[str, LocalCollection] = {}

    def get_or_create_collection(self, name: str, metadata: dict | None = None) -> LocalCollection:  # noqa: ARG002
        if name not in self._collections:
            self._collections[name] = LocalCollection(self.path, name)
        return self._collections[name]

    def delete_collection(self, name: str) -> None:
        collection = self._collections.pop(name, None) or LocalCollection(self.path, name)
        for path in (collection._json_path, collection._npy_path):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
