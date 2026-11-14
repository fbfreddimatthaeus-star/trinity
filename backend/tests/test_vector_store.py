"""Eigener Vektorspeicher + Ollama-Embeddings (2026-11-11, „nur noch Ollama“): die chromadb-Teilmenge, die Trinity
nutzt, das Speichern/Laden, und CodebaseRAG auf dem eigenen Weg — mit einem nachgebauten Embedder (Wort-Hashing),
nie mit dem echten Ollama (conftest._no_real_embeddings)."""
from __future__ import annotations

import hashlib
import re

import numpy as np
import pytest

from backend.services import vector_store
from backend.services.codebase_rag import CodebaseRAG
from backend.services.vector_store import LocalClient, LocalCollection, OllamaEmbedder


def fake_vector(text: str, dim: int = 1024) -> np.ndarray:
    vec = np.zeros(dim, dtype=np.float32)
    for word in re.findall(r"[a-zäöüß_]+", text.lower()):
        vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % dim] += 1.0
    norm = np.linalg.norm(vec)
    return vec / norm if norm else vec


@pytest.fixture
def fake_embedder(monkeypatch):
    calls = []

    def encode(self, texts, **_kw):
        items = texts if isinstance(texts, list) else [texts]
        calls.append(list(items))
        return np.stack([fake_vector(t) for t in items])

    monkeypatch.setattr(OllamaEmbedder, "encode", encode)
    monkeypatch.setattr(OllamaEmbedder, "available", lambda self: True)
    return calls


def test_collection_upsert_query_delete_and_persist(tmp_path):
    col = LocalCollection(tmp_path, "test")
    docs = ["Die Stimme spricht über Piper", "Fakten stehen im Vault", "Telegram schickt Nachrichten"]
    col.upsert(ids=["a", "b", "c"], documents=docs, embeddings=[fake_vector(d) for d in docs],
               metadatas=[{"file": "tts.py", "source": "code"}, {"file": "memory.py", "source": "code"},
                          {"file": "telegram.py", "source": "code", "kind": "card"}])
    hit = col.query(query_embeddings=[fake_vector("Wo stehen die Fakten?")], n_results=2)
    assert hit["ids"][0][0] == "b" and len(hit["ids"][0]) == 2
    assert 0.0 <= hit["distances"][0][0] < hit["distances"][0][1] <= 2.0
    assert col.query(query_embeddings=[fake_vector("Fakten")], n_results=5, where={"kind": "card"})["ids"] == [["c"]]
    # upsert ersetzt, statt zu verdoppeln
    col.upsert(ids=["a"], documents=["Kokoro spricht Englisch"], embeddings=[fake_vector("Kokoro spricht Englisch")],
               metadatas=[{"file": "tts.py", "source": "code"}])
    assert col.count() == 3 and col.get(ids=["a"])["documents"] == ["Kokoro spricht Englisch"]
    col.delete(where={"file": "memory.py"})
    again = LocalCollection(tmp_path, "test")                       # neu geladen von der Platte
    assert again.count() == 2 and sorted(again.get()["ids"]) == ["a", "c"]
    assert again.get(where={"source": {"$in": ["code"]}})["ids"] == ["a", "c"]
    assert again.query(query_embeddings=[fake_vector("x")], n_results=3, where={"file": "fehlt.py"})["ids"] == [[]]


def test_broken_or_mismatched_files_never_crash(tmp_path):
    (tmp_path / "test.json").write_text('{"ids": ["a"], "documents": ["x"], "metadatas": [{}]}', encoding="utf-8")
    np.save(tmp_path / "test.npy", np.zeros((2, 4), dtype=np.float32))          # zwei Vektoren für einen Text
    assert LocalCollection(tmp_path, "test").count() == 0
    col = LocalCollection(tmp_path, "test")
    col.upsert(ids=["a"], documents=["x"], embeddings=[[1.0, 0.0]], metadatas=[{}])
    with pytest.raises(ValueError):
        col.upsert(ids=["b"], documents=["y"], embeddings=[[1.0, 0.0, 0.0]], metadatas=[{}])   # anderes Modell
    with pytest.raises(ValueError):
        LocalCollection(tmp_path, "../ausbruch")
    client = LocalClient(tmp_path)
    client.get_or_create_collection("test")
    client.delete_collection("test")
    assert not (tmp_path / "test.json").exists() and not (tmp_path / "test.npy").exists()


def test_embedder_batches_normalizes_and_reports_a_missing_model(monkeypatch):
    sent = []

    class Response:
        def __init__(self, status, payload):
            self.status_code, self._payload = status, payload

        def json(self):
            return self._payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

    def post(url, json, timeout):
        sent.append((url, json))
        return Response(200, {"embeddings": [[3.0, 4.0] for _ in json["input"]]})

    monkeypatch.setattr(vector_store.requests, "post", post)
    out = OllamaEmbedder("http://localhost:11434", "qwen3-embedding:0.6b").encode(["t"] * 40)
    assert out.shape == (40, 2) and np.allclose(out[0], [0.6, 0.8])
    assert [len(body["input"]) for _, body in sent] == [32, 8]
    assert sent[0][0] == "http://127.0.0.1:11434/api/embed"                # nie „localhost“ (2 s auf diesem PC)
    monkeypatch.setattr(vector_store.requests, "post", lambda url, json, timeout: Response(404, {}))
    with pytest.raises(vector_store.EmbeddingModelMissing):
        OllamaEmbedder("http://localhost:11434").encode(["x"])


def test_codebase_rag_uses_the_own_store_with_ollama_embeddings(tmp_path, fake_embedder):
    code = tmp_path / "code" / "backend" / "services"
    code.mkdir(parents=True)
    (code / "tts_service.py").write_text('"""TTSService: Stimme, Piper, sprechen."""\ndef speak():\n    pass\n',
                                         encoding="utf-8")
    (code / "memory_service.py").write_text('"""MemoryService: Fakten im Vault speichern."""\ndef remember():\n    pass\n',
                                            encoding="utf-8")
    rag = CodebaseRAG({"rag": {"enabled": True, "codebase_path": str(tmp_path / "code"), "watch_enabled": False,
                               "index_path": str(tmp_path / "rag_index"), "extra_skip_dirs": []},
                       "memory": {"vault_path": ""}})
    result = rag.index_codebase()
    assert result["indexed"] is True and result["files"] == 2
    assert rag._own and rag.index_path == tmp_path / "rag_index" / "own"
    assert (tmp_path / "rag_index" / "own" / "trinity_codebase.npy").exists()
    hits = rag.get_relevant_context("Wie speicherst du Fakten im Vault?", k=1)
    assert hits[0]["file"] == "backend/services/memory_service.py"
    # Suchfragen tragen die Anweisung, Abschnitte nicht
    assert fake_embedder[-1][0].startswith("Instruct: ") and not any(t.startswith("Instruct") for t in fake_embedder[0])


def test_without_the_embedding_model_rag_falls_back_or_stays_off(tmp_path, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "chromadb", None)                  # alter Weg auch nicht installiert
    rag = CodebaseRAG({"rag": {"enabled": True, "codebase_path": str(tmp_path), "index_path": str(tmp_path / "i")},
                       "memory": {"vault_path": ""}})
    assert rag._ensure_deps() is False and rag.index_path == tmp_path / "i"
    assert rag.get_relevant_context("Frage") == []
