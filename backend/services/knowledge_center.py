"""
Wissenszentrale (Zieldatei 40, PROTOTYP 2026-11-21): freigegebene persönliche Dokumente auffindbar machen.

- Quelle = ein Ordner oder eine Datei INNERHALB eines freigegebenen Ordners (file_access.rule_for). Die Freigabe
  des Ordners bleibt die Grundlage, hier kommen nur die Rechte je Quelle dazu (40.5): lesen und suchen sind
  einzeln schaltbar, anlegen/ändern/löschen/senden gibt es in der Wissenszentrale nicht. Eine neue Quelle wird
  nur auf ausdrücklichen Wunsch angelegt, nie automatisch.
- Import (40.3): Quelle und Rechte prüfen, die Datei nur lesen (nie schreiben), Inhalt lokal herausziehen
  (attachments.read_attachment ohne Cloud-Texterkennung und ohne Spracherkennung), die Extraktion prüfen
  (leer, Fehler, unvollständig, viele unlesbare Zeichen), alles Abgeleitete markieren und unter
  `<Vault>/rag_index/knowledge/` ablegen. Neu einlesen erkennt geänderte und gelöschte Dateien; ist die
  Ordner-Freigabe oder das Leserecht weg, fliegen die Einträge der Quelle aus dem Index.
- Suche (40.4): Dateiname/Pfad, Zeitraum, Art und Wortlaut klassisch, dazu Bedeutung über lokale Ollama-Embeddings.
  Ein Fund zeigt den wörtlichen Ausschnitt, die Originaldatei und die Grenzen der Quelle — es sind direkte
  Funde, keine Schlussfolgerungen. Nur Quellen des aktiven Kontexts.
- Ausschnitte gehen nur ans Panel, nie in den Gesprächskontext (CLAUDE.md „Kontext-Aufbau … nie anders
  implementieren“); der Chat-Befehl nennt Namen, Datum und Status. Kein Inhalt verlässt den PC.
- Regel 4/9/10: abschaltbar mit `knowledge_center.enabled`, ohne Vault oder Embedding-Modell gibt es nur die
  klassische Suche bzw. eine ehrliche Meldung, nie eine Exception nach außen.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from backend.services import file_access
from backend.services.config import PROJECT_ROOT
from backend.services.config import get as cfg_get
from backend.services.memory_service import DATA_CLASSES

logger = logging.getLogger("trinity.knowledge_center")

INDEX_DIR = ("rag_index", "knowledge")
COLLECTION = "trinity_knowledge"
RIGHTS = ("read", "search", "create", "modify", "delete", "send")
SETTABLE_RIGHTS = ("read", "search")
RIGHT_LABELS = {"read": "lesen", "search": "suchen", "create": "anlegen", "modify": "ändern", "delete": "löschen",
                "send": "senden"}
MAX_SOURCES = 30
MAX_FILES_PER_SOURCE = 1000
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_DOC_CHARS = 100_000      # shortcut: längere Dokumente nur bis hier indexiert (Status „unvollständig“)
CHUNK_CHARS = 800
SNIPPET_CHARS = 300
MAX_RESULTS = 20
# shortcut: Schwelle wie die Langzeit-Erinnerung (memory_recall.MIN_SCORE), für Dokumente nicht gemessen —
# nachmessen, sobald echte Quellen da sind
MIN_SCORE = 0.47
UNREADABLE_SHARE = 0.05
# Direkt mit der Standard-App geöffnet werden nur diese Dokumente (plus Bilder und Audio). Kein .xlsm (Makros).
OPEN_DIRECT = {".txt", ".md", ".log", ".csv", ".tsv", ".pdf", ".docx", ".xlsx", ".pptx", ".html", ".htm"}
SKIP_DIRS = {"node_modules", "__pycache__", "venv", ".venv", "$recycle.bin", "system volume information"}
QUERY_INSTRUCTION = ("Instruct: Given a search question about the user's own documents, retrieve the passage "
                     "that answers it\nQuery: ")
STATUS_LABELS = {"ok": "gelesen", "unvollständig": "nur teilweise gelesen", "unsicher": "viele unlesbare Zeichen",
                 "leer": "kein lesbarer Text", "Fehler": "nicht lesbar", "Bild-Scan": "eingescannt, ohne Text",
                 "nur Dateiname": "Inhalt nicht gelesen"}
DIRECT_NOTE = "Direkte Funde aus deinen Dateien — wörtliche Ausschnitte, keine Schlussfolgerung von Trinity."


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _sid(path: str) -> str:
    return hashlib.sha256(str(path).lower().encode("utf-8")).hexdigest()[:12]


def _did(path: Path) -> str:
    return hashlib.sha256(str(path).lower().encode("utf-8")).hexdigest()[:16]


def _resolve(path: str | os.PathLike) -> Path:
    return Path(os.path.expanduser(str(path))).resolve()


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


# ----------------------------------------------------------------------
# Quellen und Rechte (Settings `knowledge_center.sources`)
# ----------------------------------------------------------------------
def sources(settings: dict | None) -> list[dict[str, Any]]:
    """Die eingetragenen Quellen, bereinigt. Rechte: Zeitpunkt der Freigabe oder "" (aus)."""
    out = []
    for raw in (cfg_get(settings or {}, "knowledge_center.sources", []) or [])[:MAX_SOURCES]:
        if not isinstance(raw, dict) or not isinstance(raw.get("path"), str) or not raw["path"].strip():
            continue
        rights = raw.get("rights") if isinstance(raw.get("rights"), dict) else {}
        out.append({
            "id": _sid(raw["path"]), "path": raw["path"],
            "context": raw.get("context") if raw.get("context") in ("personal", "work") else "personal",
            "data_class": raw.get("data_class") if raw.get("data_class") in DATA_CLASSES else "persönlich",
            "added_at": str(raw.get("added_at") or ""),
            "rights": {r: (str(rights.get(r) or "") if r in SETTABLE_RIGHTS else "") for r in RIGHTS},
        })
    return out


def _forbidden(settings: dict | None, path: Path, vault: Path | None) -> str | None:
    """Warum dieser Pfad keine Quelle sein kann — None heißt: geht."""
    if file_access.rule_for(settings, path) is None:
        return "der Ordner ist nicht freigegeben — erst unter Settings → Dateizugriff freigeben"
    if vault is not None and (_inside(path, _resolve(vault)) or _inside(_resolve(vault), path)):
        return "der Vault ist das Gedächtnis selbst — die Suche dort läuft über das Memory-Panel"
    root = _resolve(PROJECT_ROOT)
    if _inside(path, root) or _inside(root, path):
        return "Trinitys eigener Ordner ist keine Wissensquelle"
    if path.is_file() and file_access.is_secret_file(path):
        return "Schlüsseldateien liest Trinity nie"
    return None


def add_patch(settings: dict | None, path: str, context: str, data_class: str = "persönlich",
              vault: Path | None = None) -> tuple[dict | None, str]:
    """Neue Quelle (lesen und suchen an). Gibt (Patch für update_settings, Meldung) zurück; Patch None = nein."""
    if not isinstance(path, str) or not path.strip() or len(path) > 260:
        return None, "Bitte einen Ordner oder eine Datei angeben."
    try:
        target = _resolve(path.strip())
    except (OSError, RuntimeError, ValueError):
        return None, "Diesen Pfad kann ich nicht lesen."
    if not target.exists():
        return None, f"{target} gibt es nicht."
    reason = _forbidden(settings, target, vault)
    if reason:
        return None, f"{target} geht nicht: {reason}."
    current = cfg_get(settings or {}, "knowledge_center.sources", []) or []
    if any(isinstance(s, dict) and _sid(str(s.get("path", ""))) == _sid(str(target)) for s in current):
        return None, f"{target} ist schon eine Quelle."
    if len(current) >= MAX_SOURCES:
        return None, f"Höchstens {MAX_SOURCES} Quellen."
    now = _now()
    entry = {"path": str(target), "context": context if context in ("personal", "work") else "personal",
             "data_class": data_class if data_class in DATA_CLASSES else "persönlich", "added_at": now,
             "rights": {"read": now, "search": now}}
    return ({"knowledge_center": {"sources": [*current, entry]}},
            f"{target} ist jetzt eine Quelle (lesen und suchen). Jetzt einlesen, damit sie auffindbar wird.")


def _patch_with(settings: dict | None, source_id: str, change) -> tuple[dict | None, dict | None]:
    current = [dict(s) for s in (cfg_get(settings or {}, "knowledge_center.sources", []) or []) if isinstance(s, dict)]
    for i, raw in enumerate(current):
        if _sid(str(raw.get("path", ""))) == source_id:
            updated = change(raw)
            current[i:i + 1] = [updated] if updated is not None else []
            return {"knowledge_center": {"sources": current}}, raw
    return None, None


def rights_patch(settings: dict | None, source_id: str, right: str, on: bool) -> tuple[dict | None, str]:
    if right not in SETTABLE_RIGHTS:
        return None, f"„{RIGHT_LABELS.get(right, right)}“ gibt es in der Wissenszentrale nicht."

    def change(raw: dict) -> dict:
        rights = dict(raw.get("rights") or {}) if isinstance(raw.get("rights"), dict) else {}
        rights[right] = (rights.get(right) or _now()) if on else ""
        if right == "read" and not on:
            rights["search"] = ""             # ohne Lesen keine Suche
        return {**raw, "rights": rights}

    patch, raw = _patch_with(settings, source_id, change)
    if patch is None:
        return None, "Diese Quelle gibt es nicht mehr."
    return patch, f"{RIGHT_LABELS[right].capitalize()} für {raw.get('path')} ist {'an' if on else 'aus'}."


def remove_patch(settings: dict | None, source_id: str) -> tuple[dict | None, str]:
    patch, raw = _patch_with(settings, source_id, lambda _raw: None)
    if patch is None:
        return None, "Diese Quelle gibt es nicht mehr."
    return patch, f"{raw.get('path')} ist keine Quelle mehr, ihr Index ist gelöscht. Die Dateien selbst bleiben."


def problem(settings: dict | None, source: dict, vault: Path | None) -> str | None:
    """Prüfung bei JEDER Nutzung: Freigabe noch da, Pfad noch erlaubt (Widerruf über Setup oder Hand-Edit)."""
    try:
        path = _resolve(source["path"])
    except (OSError, RuntimeError, ValueError):
        return "Pfad nicht lesbar"
    return _forbidden(settings, path, vault)


# ----------------------------------------------------------------------
# Extraktion
# ----------------------------------------------------------------------
@dataclass
class Extract:
    kind: str
    status: str
    note: str
    text: str


def extract(path: Path, data: bytes, settings: dict | None) -> Extract:
    """Inhalt lokal herausziehen und die Extraktion prüfen (40.3 Schritt 4–5)."""
    from backend.services import attachments

    suffix = path.suffix.lower()
    if suffix in attachments.IMAGE_SUFFIXES:
        return Extract("image", "nur Dateiname", "Bild — Texterkennung gibt es hier nicht, nur der Name ist auffindbar", "")
    if suffix in attachments.AUDIO_SUFFIXES:
        return Extract("audio", "nur Dateiname", "Audio — wird hier nicht abgeschrieben, nur der Name ist auffindbar", "")
    att = attachments.read_attachment(path.name, data, settings, stt=None)
    if att.scan_images:
        return Extract(att.kind, "Bild-Scan", "eingescanntes PDF ohne Text — nur der Name ist auffindbar", "")
    if att.error:
        return Extract(att.kind, "leer" if "keinen lesbaren Text" in att.error else "Fehler", att.error.rstrip("."), "")
    text = att.text
    if text.count("�") > UNREADABLE_SHARE * max(len(text), 1):
        return Extract(att.kind, "unsicher", "viele unlesbare Zeichen — Ausschnitte können falsch sein",
                       text[:MAX_DOC_CHARS])
    if len(text) > MAX_DOC_CHARS:
        return Extract(att.kind, "unvollständig",
                       f"nur die ersten {MAX_DOC_CHARS:,} von {len(text):,} Zeichen gelesen".replace(",", "."),
                       text[:MAX_DOC_CHARS])
    return Extract(att.kind, "ok", "", text)


def _walk(root: Path) -> tuple[list[Path], bool]:
    """Dateien einer Quelle ohne versteckte/System-Ordner und ohne Verknüpfungen; (Dateien, gekappt)."""
    if root.is_file():
        return [root], False
    out: list[Path] = []
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS
                         and not os.path.islink(os.path.join(folder, d)))
        for name in sorted(files):
            if name.startswith(".") or name.startswith("~$"):
                continue
            out.append(Path(folder) / name)
            if len(out) >= MAX_FILES_PER_SOURCE:
                return out, True
    return out, False


# ----------------------------------------------------------------------
# Index und Suche
# ----------------------------------------------------------------------
class KnowledgeCenter:
    def __init__(self, settings: dict, vault_path: Path | None, embedder=None, context_fn=None):
        self.settings = settings
        self.vault_path = Path(vault_path) if isinstance(vault_path, (str, os.PathLike)) and str(vault_path) else None
        self.context_fn = context_fn or (lambda: "personal")
        self._embedder = embedder
        self._collection = None
        self._docs: dict[str, dict] | None = None
        self._lock = threading.RLock()

    @property
    def enabled(self) -> bool:
        return bool(cfg_get(self.settings, "knowledge_center.enabled", True)) and self.vault_path is not None

    @property
    def index_dir(self) -> Path | None:
        return self.vault_path.joinpath(*INDEX_DIR) if self.vault_path else None

    def embedder(self):
        if self._embedder is None:
            from backend.services.vector_store import OllamaEmbedder
            self._embedder = OllamaEmbedder(
                str(cfg_get(self.settings, "local_llm.base_url", "http://127.0.0.1:11434")),
                str(cfg_get(self.settings, "rag.ollama_embedding_model", "qwen3-embedding:0.6b")), timeout=20.0)
        return self._embedder

    # --- Ablage (abgeleitet) -------------------------------------------
    def _docs_file(self) -> Path:
        return self.index_dir / "documents.json"

    def _load(self) -> dict[str, dict]:
        if self._docs is None:
            try:
                data = json.loads(self._docs_file().read_text(encoding="utf-8"))
                self._docs = data.get("docs") if isinstance(data, dict) and isinstance(data.get("docs"), dict) else {}
            except (OSError, ValueError):
                self._docs = {}
        return self._docs

    def _save(self) -> None:
        self.index_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._docs_file().with_suffix(".tmp")
        tmp.write_text(json.dumps({"derived": True, "docs": self._docs or {}}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self._docs_file())

    def _vectors_file(self) -> Path:
        return self.index_dir / f"{COLLECTION}.json"      # LocalCollection legt <Name>.json/.npy ab

    def _store(self):
        if self._collection is None:
            from backend.services.vector_store import LocalClient
            self._collection = LocalClient(self.index_dir).get_or_create_collection(COLLECTION)
        return self._collection

    def _drop_docs(self, doc_ids: list[str]) -> None:
        docs = self._load()
        for doc_id in doc_ids:
            docs.pop(doc_id, None)
        if doc_ids and self._vectors_file().exists():
            try:
                self._store().delete(where={"doc": {"$in": list(doc_ids)}})
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.warning("Vektoren der Wissenszentrale nicht gelöscht: %s", type(exc).__name__)

    def purge(self, source_id: str) -> int:
        """Alle Einträge einer Quelle aus dem Index (Widerruf, Entfernen)."""
        if not self.enabled or not self._docs_file().exists():
            return 0
        with self._lock:
            gone = [d for d, meta in self._load().items() if meta.get("source") == source_id]
            self._drop_docs(gone)
            if gone:
                self._save()
            return len(gone)

    def sync_revocations(self) -> None:
        """Einträge von Quellen ohne Freigabe oder ohne Leserecht entfernen — vor jeder Nutzung."""
        allowed = {s["id"] for s in sources(self.settings)
                   if s["rights"]["read"] and problem(self.settings, s, self.vault_path) is None}
        with self._lock:
            if not self._docs_file().exists():
                return
            gone = [d for d, meta in self._load().items() if meta.get("source") not in allowed]
            if gone:
                self._drop_docs(gone)
                self._save()
                logger.info("Wissenszentrale: %d Einträge ohne Freigabe entfernt", len(gone))

    # --- Import ----------------------------------------------------------
    def scan(self, source_id: str) -> dict[str, Any]:
        """Eine Quelle (neu) einlesen. Nur Lesen der Dateien; nie eine Exception."""
        if not self.enabled:
            return {"ok": False, "message": "Die Wissenszentrale ist aus oder es gibt keinen Vault."}
        source = next((s for s in sources(self.settings) if s["id"] == source_id), None)
        if source is None:
            return {"ok": False, "message": "Diese Quelle gibt es nicht."}
        reason = problem(self.settings, source, self.vault_path)
        if reason or not source["rights"]["read"]:
            self.purge(source_id)
            return {"ok": False, "message": f"{source['path']}: {reason or 'Lesen ist aus'} — nichts eingelesen."}
        counts = {"new": 0, "changed": 0, "same": 0, "removed": 0, "skipped": 0, "problems": 0}
        try:
            files, capped = _walk(_resolve(source["path"]))
            embedder = self.embedder()
            semantic = bool(embedder.available())
            with self._lock:
                docs = self._load()
                known = {d: m for d, m in docs.items() if m.get("source") == source_id}
                seen: set[str] = set()
                for path in files:
                    if file_access.is_secret_file(path) or path.suffix.lower() in _rejected() \
                            or file_access.rule_for(self.settings, path) is None:
                        counts["skipped"] += 1
                        continue
                    doc_id = _did(path)
                    seen.add(doc_id)
                    try:
                        stat = path.stat()
                    except OSError:
                        counts["skipped"] += 1
                        continue
                    signature = f"{stat.st_mtime_ns}:{stat.st_size}"
                    old = known.get(doc_id)
                    if old and old.get("signature") == signature and (old.get("semantic") or not semantic
                                                                       or not old.get("parts")):
                        counts["same"] += 1
                        continue
                    self._drop_docs([doc_id])          # alte Vektoren weg, bevor die neuen geschrieben werden
                    meta = self._import_file(path, stat, signature, source, semantic)
                    docs[doc_id] = meta
                    counts["changed" if old else "new"] += 1
                    counts["problems"] += meta["status"] != "ok"
                gone = [d for d in known if d not in seen]
                self._drop_docs(gone)
                counts["removed"] = len(gone)
                self._save()
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Wissenszentrale: Einlesen fehlgeschlagen: %s", type(exc).__name__)
            return {"ok": False, "message": "Beim Einlesen ist etwas schiefgegangen — der alte Stand bleibt."}
        parts = [f"{counts['new']} neu", f"{counts['changed']} geändert", f"{counts['removed']} entfernt",
                 f"{counts['same']} unverändert"]
        message = f"{source['path']} eingelesen: {', '.join(parts)}."
        if counts["problems"]:
            message += f" {counts['problems']} Dateien nur teilweise oder gar nicht lesbar (Status in der Liste)."
        if counts["skipped"]:
            message += f" {counts['skipped']} übersprungen (Schlüsseldateien, Programme, Archive)."
        if capped:
            message += f" Nur die ersten {MAX_FILES_PER_SOURCE} Dateien."
        if not semantic:
            message += " Suche nach Bedeutung fehlt (Embedding-Modell nicht da) — Name, Datum und Wortlaut gehen."
        return {"ok": True, "message": message, **counts}

    def _import_file(self, path: Path, stat, signature: str, source: dict, semantic: bool) -> dict:
        from backend.services.attachments import split_parts

        meta = {"source": source["id"], "path": str(path), "name": path.name, "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
                "signature": signature, "indexed_at": _now(), "derived": True, "parts": [], "semantic": False}
        if stat.st_size > MAX_FILE_BYTES:
            return {**meta, "kind": "file", "sha256": "", "status": "nur Dateiname",
                    "note": f"größer als {MAX_FILE_BYTES // (1024 * 1024)} MB — Inhalt nicht gelesen"}
        try:
            with open(path, "rb") as handle:          # nur lesen, die Quelle bleibt unverändert
                data = handle.read(MAX_FILE_BYTES + 1)
        except OSError:
            return {**meta, "kind": "file", "sha256": "", "status": "Fehler", "note": "Datei ließ sich nicht öffnen"}
        found = extract(path, data, self.settings)
        parts = [p for p in (split_parts(found.text, CHUNK_CHARS) if found.text else []) if p.strip()]
        meta.update(kind=found.kind, status=found.status, note=found.note, parts=parts, chars=len(found.text),
                    sha256=hashlib.sha256(data).hexdigest())
        if parts and semantic:
            try:
                vectors = self.embedder().encode(parts)
                self._store().upsert(ids=[f"{_did(path)}::{i}" for i in range(len(parts))],
                                     documents=["" for _ in parts], embeddings=vectors,
                                     metadatas=[{"doc": _did(path), "source": source["id"], "n": i}
                                                for i in range(len(parts))])
                meta["semantic"] = True
            except Exception as exc:  # noqa: BLE001 — Regel 4: ohne Vektoren bleibt die klassische Suche
                logger.info("Wissenszentrale: keine Vektoren für eine Datei: %s", type(exc).__name__)
        return meta

    # --- Suche -----------------------------------------------------------
    def visible_sources(self) -> list[dict]:
        context = self.context_fn()
        return [s for s in sources(self.settings) if s["context"] == context and s["rights"]["read"]
                and s["rights"]["search"] and problem(self.settings, s, self.vault_path) is None]

    def search(self, query: str = "", name: str = "", date_from: str = "", date_to: str = "", kind: str = "",
               limit: int = 10, by_meaning: bool = True) -> dict[str, Any]:
        """Direkte Funde. Ohne `query` eine Liste nach Name/Datum/Art (neueste zuerst). `by_meaning=False`: ohne
        Suche nach Bedeutung (kein Embedding-Modell), für die Suche in der Befehlspalette (Produktreife 5b)."""
        empty = {"results": [], "note": DIRECT_NOTE, "semantic": False}
        if not self.enabled:
            return {**empty, "message": "Die Wissenszentrale ist aus oder es gibt keinen Vault."}
        query, name, kind = (str(v or "").strip()[:200] for v in (query, name, kind))
        start, end = _day(date_from), _day(date_to)
        limit = max(1, min(int(limit or 10), MAX_RESULTS))
        try:
            self.sync_revocations()
            visible = {s["id"]: s for s in self.visible_sources()}
            with self._lock:
                docs = {d: m for d, m in self._load().items() if m.get("source") in visible}
            docs = {d: m for d, m in docs.items() if _matches(m, name, start, end, kind)}
            hits: dict[str, dict] = {}
            if query:
                words = [w for w in re.findall(r"\w{3,}", query.lower())]
                for doc_id, meta in docs.items():
                    hay_name = f"{meta.get('name', '')} {meta.get('path', '')}".lower()
                    if words and all(w in hay_name for w in words):
                        hits[doc_id] = {"match": "Dateiname", "part": 0, "score": 1.0}
                        continue
                    for n, part in enumerate(meta.get("parts") or []):
                        if words and all(w in part.lower() for w in words):
                            hits[doc_id] = {"match": "Wortlaut", "part": n, "score": 0.99}
                            break
                semantic = self._semantic(query, [d for d in docs if docs[d].get("semantic")], limit) \
                    if by_meaning else {}
                for doc_id, (n, score) in semantic.items():
                    hits.setdefault(doc_id, {"match": "Bedeutung", "part": n, "score": score})
                order = sorted(hits, key=lambda d: -hits[d]["score"])
            else:
                order = sorted(docs, key=lambda d: docs[d].get("modified", ""), reverse=True)
                hits = {d: {"match": "Liste", "part": 0, "score": 0.0} for d in order}
                semantic = {}
            results = [self._result(d, docs[d], hits[d], visible[docs[d]["source"]], bool(query))
                       for d in order[:limit]]
            return {"results": results, "total": len(order), "note": DIRECT_NOTE, "semantic": bool(semantic),
                    "message": "" if results else "Nichts gefunden."}
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Wissenszentrale: Suche fehlgeschlagen: %s", type(exc).__name__)
            return {**empty, "message": "Die Suche ist gerade fehlgeschlagen."}

    def _semantic(self, query: str, doc_ids: list[str], limit: int) -> dict[str, tuple[int, float]]:
        if not doc_ids or not self._vectors_file().exists():
            return {}
        try:
            embedder = self.embedder()
            if not embedder.available():
                return {}
            vector = embedder.encode([QUERY_INSTRUCTION + query])[0]
            with self._lock:
                rows = self._store().query(query_embeddings=[vector], n_results=limit * 4,
                                           where={"doc": {"$in": doc_ids}})
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.info("Wissenszentrale: keine Suche nach Bedeutung: %s", type(exc).__name__)
            return {}
        out: dict[str, tuple[int, float]] = {}
        for meta, dist in zip(rows["metadatas"][0], rows["distances"][0]):
            score = 1.0 - float(dist)
            if score >= MIN_SCORE and meta.get("doc") not in out:
                out[meta["doc"]] = (int(meta.get("n", 0)), round(score, 3))
        return out

    def _result(self, doc_id: str, meta: dict, hit: dict, source: dict, with_snippet: bool) -> dict:
        parts = meta.get("parts") or []
        snippet = ""
        if with_snippet and parts and hit["match"] != "Dateiname":
            snippet = " ".join(parts[min(hit["part"], len(parts) - 1)].split())[:SNIPPET_CHARS]
        limits = [STATUS_LABELS.get(meta.get("status", ""), "")] if meta.get("status") != "ok" else []
        if meta.get("note"):
            limits.append(meta["note"])
        try:
            stat = Path(meta["path"]).stat()
            if f"{stat.st_mtime_ns}:{stat.st_size}" != meta.get("signature"):
                limits.append("seit dem Einlesen geändert — neu einlesen")
        except OSError:
            limits.append("Datei nicht mehr da")
        return {"id": doc_id, "name": meta.get("name", ""), "path": meta.get("path", ""), "kind": meta.get("kind", ""),
                "modified": meta.get("modified", ""), "indexed_at": meta.get("indexed_at", ""),
                "status": meta.get("status", ""), "limits": [x for x in limits if x], "match": hit["match"],
                "score": hit["score"] if hit["match"] == "Bedeutung" else None, "snippet": snippet,
                "source": source["path"], "data_class": source["data_class"]}

    @staticmethod
    def opens_directly(path: str) -> bool:
        """Nur Dokumente mit der Standard-App öffnen. Skripte und Code (.py, .js, .vbs, .reg, …) liest das Einlesen
        als Text, ein Doppelklick würde sie aber ausführen — die werden nur im Explorer markiert (Sicherheitsprüfung 2026-11-22)."""
        from backend.services import attachments

        suffix = Path(path).suffix.lower()
        return suffix in OPEN_DIRECT or suffix in attachments.IMAGE_SUFFIXES or suffix in attachments.AUDIO_SUFFIXES

    @staticmethod
    def reveal(path: str) -> bool:
        """Datei im Explorer markieren statt öffnen (führt nichts aus)."""
        import subprocess

        try:
            # Anführungszeichen sind in Windows-Dateinamen verboten, der Pfad kommt nur aus dem eigenen Index.
            subprocess.Popen(f'explorer.exe /select,"{path}"')  # noqa: S603
            return True
        except OSError as exc:
            logger.warning("Explorer ließ sich nicht öffnen: %s", type(exc).__name__)
            return False

    def open_target(self, doc_id: str) -> str | None:
        """Pfad zum Öffnen des Originals — nur für eine bekannte, weiter freigegebene und lesbare Datei."""
        if not self.enabled or not isinstance(doc_id, str) or not re.fullmatch(r"[0-9a-f]{16}", doc_id):
            return None
        self.sync_revocations()
        with self._lock:
            meta = self._load().get(doc_id)
        if meta is None or meta.get("source") not in {s["id"] for s in self.visible_sources()}:
            return None
        path = Path(meta["path"])
        if not path.is_file() or file_access.is_secret_file(path) or file_access.rule_for(self.settings, path) is None:
            return None
        return str(path)

    # --- Übersicht -------------------------------------------------------
    def info(self) -> dict[str, Any]:
        """Quellen mit Rechten und Index-Stand fürs Panel (ohne Inhalte)."""
        items = []
        try:
            if self.enabled:
                self.sync_revocations()
            with self._lock:
                docs = self._load() if self.enabled else {}
            for s in sources(self.settings):
                mine = [m for m in docs.values() if m.get("source") == s["id"]]
                items.append({**s, "problem": problem(self.settings, s, self.vault_path) or "",
                              "documents": len(mine), "problems": sum(m.get("status") != "ok" for m in mine),
                              "semantic": sum(bool(m.get("semantic")) for m in mine),
                              "indexed_at": max((m.get("indexed_at", "") for m in mine), default="")})
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Wissenszentrale: Übersicht fehlgeschlagen: %s", type(exc).__name__)
        return {"enabled": self.enabled, "context": self.context_fn(), "sources": items,
                "rights": [{"id": r, "label": RIGHT_LABELS[r], "settable": r in SETTABLE_RIGHTS} for r in RIGHTS],
                "data_classes": list(DATA_CLASSES), "note": DIRECT_NOTE}

    # --- Chat ------------------------------------------------------------
    def handle_command(self, command: dict) -> dict:
        """Chat/Sprache: nur Namen, Datum und Status — Ausschnitte stehen im Panel (nie im Gesprächskontext)."""
        if command.get("action") == "sources":
            mine = [s for s in self.visible_sources()]
            if not mine:
                msg = "Hier gibt es noch keine durchsuchbare Quelle. Anlegen geht im Memory-Panel unter Wissenszentrale."
            else:
                msg = f"{len(mine)} durchsuchbare Quellen: " + "; ".join(Path(s["path"]).name for s in mine) + "."
            return {"chat": msg, "speech": msg}
        query = str(command.get("query") or "")
        found = self.search(query=query, limit=5)
        results = found["results"]
        if not results:
            msg = found.get("message") or "Nichts gefunden."
            if not self.visible_sources():
                msg = "Hier gibt es noch keine durchsuchbare Quelle. Anlegen geht im Memory-Panel unter Wissenszentrale."
            return {"chat": msg, "speech": msg}
        shown = [r for r in results if r["data_class"] not in ("vertraulich", "geheim")]
        hidden = len(results) - len(shown)
        lines = [f"- {r['name']} ({_short_date(r['modified'])}, {r['match']}"
                 + (f", {r['limits'][0]}" if r["limits"] else "") + ")" for r in shown]
        head = f"{found.get('total', len(results))} Funde in deinen Dokumenten zu „{query}“:"
        tail = (f"\n{hidden} weitere in vertraulichen Quellen." if hidden else "") + \
            "\nAusschnitte und Öffnen: Memory-Panel → Wissenszentrale. Das sind direkte Funde, keine Schlussfolgerung."
        chat = head + ("\n" + "\n".join(lines) if lines else "") + tail
        speech = f"{found.get('total', len(results))} Funde. " + (f"Ganz oben: {shown[0]['name']}. " if shown else "") + \
            "Die Ausschnitte stehen im Memory-Panel."
        return {"chat": chat, "speech": speech}


def _rejected() -> set[str]:
    from backend.services.attachments import REJECTED
    return set(REJECTED)


def _day(value: str) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _short_date(iso: str) -> str:
    day = _day(iso)
    return day.strftime("%d.%m.%Y") if day else "?"


def _matches(meta: dict, name: str, start: date | None, end: date | None, kind: str) -> bool:
    if name and name.lower() not in f"{meta.get('name', '')} {meta.get('path', '')}".lower():
        return False
    if kind and meta.get("kind") != kind:
        return False
    day = _day(meta.get("modified", ""))
    if (start and (day is None or day < start)) or (end and (day is None or day > end)):
        return False
    return True


# ----------------------------------------------------------------------
# Chat-Befehl
# ----------------------------------------------------------------------
_DOCS = r"(?:meinen|meine|den|die)\s+(?:dokumente\w*|unterlagen|dateien|quellen|notizen)"
_SEARCH_RE = re.compile(
    rf"(?i)^\s*(?:trinity[,!]?\s+)?(?:durch)?such(?:e)?\s+(?:in\s+)?{_DOCS}\s+nach\s+(?P<q>.{{2,200}}?)\s*[?.!]*\s*$"
    rf"|^\s*(?:trinity[,!]?\s+)?finde?\s+in\s+{_DOCS}\s+(?P<q2>.{{2,200}}?)\s*[?.!]*\s*$"
    rf"|^\s*(?:trinity[,!]?\s+)?(?:was|welche\s+(?:dokumente|dateien|unterlagen))\s+(?:steht|habe\s+ich|gibt\s+es)"
    rf"\s+in\s+{_DOCS}\s+(?:zu|über|zum|zur)\s+(?P<q3>.{{2,200}}?)\s*[?.!]*\s*$"
    rf"|^\s*(?:trinity[,!]?\s+)?wissenszentrale[:,]?\s+(?:suche?\s+(?:nach\s+)?)?(?P<q4>.{{2,200}}?)\s*[?.!]*\s*$")
_SOURCES_RE = re.compile(r"(?i)^\s*(?:trinity[,!]?\s+)?(?:welche|zeig\s+mir\s+die)\s+(?:wissens)?quellen\s+"
                         r"(?:hast\s+du|gibt\s+es|der\s+wissenszentrale)\b")


def parse_knowledge_command(text: str) -> dict | None:
    """{"action": "search", "query": str} | {"action": "sources"} oder None. Feste Muster, kein Modell."""
    if not isinstance(text, str) or not text.strip() or len(text) > 300:
        return None
    if _SOURCES_RE.search(text):
        return {"action": "sources"}
    match = _SEARCH_RE.search(text)
    if match is None:
        return None
    query = next(v for v in match.groupdict().values() if v)
    return {"action": "search", "query": " ".join(query.split()).strip(" „“\"'")}
