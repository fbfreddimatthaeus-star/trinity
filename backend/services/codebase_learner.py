"""
CodebaseLearner — kontinuierliches Codebase-Lernen (Phase 11 Feature 2).

Liest regelmäßig echte Coding-Interaktionen aus `logs/interactions.json`
(dieselbe Datei, die self_optimize.py für Verbesserungsvorschläge nutzt —
Regel 3: EINE Log-Datei, kein zweiter Interaktions-Speicher), kuratiert
daraus Beispiele mit echtem Code in der Antwort, und fügt sie als
zusätzliche, durchsuchbare Chunks zum CodebaseRAG-Index hinzu ("Q: ...\\nA:
...") — Trinity lernt so aus echten früheren Gesprächen dazu, nicht nur aus
dem statischen Quellcode.

Ehrliche Einschränkung (Auftrag nennt "nur wenn interaction_id in
logs/feedback.json als positiv markiert"): log_interaction() in
self_optimize.py vergibt aktuell KEINE stabile ID pro Eintrag — die
Feedback-Kopplung unten ist entsprechend vorbereitet, greift aber erst,
sobald Einträge tatsächlich eine 'interaction_id' tragen (aktuell nie der
Fall) UND logs/feedback.json existiert. Bis dahin greift ausnahmslos der im
Auftrag selbst vorgesehene Fallback: alle Code-Interaktionen der letzten
`rag.learn_lookback_days` Tage (Standard 7).

Nie ein Absturz (Regel 4/10): jeder Schritt fängt seine eigenen Fehler ab,
run_learning_cycle() liefert im schlimmsten Fall ein leeres Ergebnis statt
einer Exception.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend.services import self_optimize
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.codebase_learner")

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# logs/feedback.json (falls vorhanden, siehe Moduldoc oben) — eigene
# Log-Datei, kein bestehendes Schema im Projekt, deshalb hier definiert.
FEEDBACK_PATH = PROJECT_ROOT / "logs" / "feedback.json"


class CodebaseLearner:
    def __init__(self, settings: dict[str, Any], codebase_rag=None):
        # Läuft nur sinnvoll, wenn RAG selbst aktiv ist — ohne CodebaseRAG-
        # Instanz gäbe es ohnehin nichts, wohin gelernte Beispiele könnten.
        self.enabled = bool(cfg_get(settings, "rag.enabled", True)) and bool(
            cfg_get(settings, "rag.learn_enabled", True)
        )
        self.rag = codebase_rag
        self.lookback_days = int(cfg_get(settings, "rag.learn_lookback_days", 7))
        self.interval_hours = float(cfg_get(settings, "rag.learn_interval_hours", 24))
        self._marker_path = self._resolve_marker_path(settings)

    # ------------------------------------------------------------------
    def _resolve_marker_path(self, settings: dict[str, Any]) -> Path:
        """C:\\trinity-vault\\rag_index\\last_learn.json (Auftrag) — hängt am
        selben index_path wie CodebaseRAG, damit beide Features denselben
        Vault-Unterordner teilen statt zwei verschiedene Ablagen zu pflegen."""
        if self.rag is not None:
            return self.rag.index_path / "last_learn.json"
        configured = cfg_get(settings, "rag.index_path", "")
        if configured:
            return Path(configured) / "last_learn.json"
        vault_path = cfg_get(settings, "memory.vault_path", "")
        if vault_path:
            return Path(vault_path) / "rag_index" / "last_learn.json"
        return PROJECT_ROOT / "memory" / "rag_index" / "last_learn.json"

    # ------------------------------------------------------------------
    @staticmethod
    def _read_interactions() -> list[dict[str, Any]]:
        # self_optimize.INTERACTIONS_PATH wird zur LAUFZEIT als Modul-Attribut
        # gelesen (nicht per "from ... import INTERACTIONS_PATH" gebunden) —
        # nur so greift backend/tests/conftest.py's Umleitung auf eine
        # Wegwerf-Datei (monkeypatch.setattr auf dem Modul-Objekt).
        path = self_optimize.INTERACTIONS_PATH
        if not path.exists():
            return []
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.debug("interactions.json nicht lesbar: %s", exc)
            return []

    def extract_coding_interactions(self) -> list[dict[str, Any]]:
        """Coding-Interaktionen aus logs/interactions.json: intent=='code'
        ODER die Antwort enthält einen Markdown-Codeblock (Auftrag: "message
        enthält Python/JS-Code-Blöcke"). Gibt {'user_question',
        'trinity_answer', 'timestamp', 'interaction_id'} je Treffer zurück."""
        interactions = []
        for entry in self._read_interactions():
            if entry.get("type") != "interaction":
                continue
            trinity_text = entry.get("trinity_text") or ""
            user_text = entry.get("user_text") or ""
            if entry.get("intent") != "code" and "```" not in trinity_text:
                continue
            interactions.append({
                "user_question": user_text,
                "trinity_answer": trinity_text,
                "timestamp": entry.get("timestamp", ""),
                # Aktuell nie gesetzt (siehe Moduldoc) — vorbereitet für den
                # Tag, an dem log_interaction() eine stabile ID vergibt.
                "interaction_id": entry.get("interaction_id"),
            })
        return interactions

    # ------------------------------------------------------------------
    @staticmethod
    def _read_feedback() -> dict[str, Any]:
        if not FEEDBACK_PATH.exists():
            return {}
        try:
            data = json.loads(FEEDBACK_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError) as exc:
            logger.debug("logs/feedback.json nicht lesbar, wird übersprungen: %s", exc)
            return {}

    def curate_examples(self, interactions: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        """Nur Interaktionen mit echtem Code-Block in der Antwort. Existiert
        logs/feedback.json UND markiert dort mindestens einen der Kandidaten
        positiv, werden AUSSCHLIESSLICH diese genutzt; sonst (der heutige
        Normalfall) alle Code-Interaktionen der letzten `lookback_days`
        Tage (Auftrag-Fallback)."""
        pool = interactions if interactions is not None else self.extract_coding_interactions()
        with_code = [e for e in pool if "```" in (e.get("trinity_answer") or "")]

        feedback = self._read_feedback()
        if feedback:
            positive_ids = {k for k, v in feedback.items() if v}
            matched = [e for e in with_code if e.get("interaction_id") in positive_ids]
            if matched:
                return matched
            logger.debug(
                "logs/feedback.json vorhanden, aber keine passend markierten Einträge — "
                "Fallback auf die letzten %s Tage", self.lookback_days,
            )

        cutoff = datetime.now(timezone.utc) - timedelta(days=self.lookback_days)
        recent = []
        for entry in with_code:
            try:
                ts = datetime.fromisoformat(entry["timestamp"])
            except (KeyError, ValueError):
                continue
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if ts >= cutoff:
                recent.append(entry)
        return recent

    # ------------------------------------------------------------------
    def add_to_rag_index(self, interactions: list[dict[str, Any]]) -> int:
        """Format 'Q: {frage}\\nA: {antwort}' je Beispiel (Auftrag). Die
        Chunk-ID ist ein stabiler Hash des Textes (NICHT Pythons eingebautes
        hash() — das ist pro Prozess zufällig gesalzen, siehe PYTHONHASHSEED
        — und NICHT ein Zeitstempel) — ein wiederholter Lernzyklus über
        dieselbe Interaktion überschreibt so denselben Chunk, statt ihn bei
        jedem Neustart erneut zu duplizieren."""
        if not interactions or self.rag is None:
            return 0
        entries = []
        for entry in interactions:
            question = (entry.get("user_question") or "").strip()
            answer = (entry.get("trinity_answer") or "").strip()
            if not question or not answer:
                continue
            text = f"Q: {question}\nA: {answer}"
            digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
            entries.append({"id": f"interaction::{digest}", "text": text, "date": entry.get("timestamp", "")})
        if not entries:
            return 0
        return self.rag.add_interaction_chunks(entries)

    # ------------------------------------------------------------------
    def _read_marker(self) -> dict[str, Any]:
        if not self._marker_path.exists():
            return {}
        try:
            return json.loads(self._marker_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def _write_marker(self, new_examples: int, total_interactions: int) -> str:
        now = datetime.now(timezone.utc).isoformat()
        try:
            self._marker_path.parent.mkdir(parents=True, exist_ok=True)
            self._marker_path.write_text(
                json.dumps(
                    {"last_run": now, "new_examples": new_examples, "total_interactions": total_interactions},
                    ensure_ascii=False, indent=2,
                ),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("Konnte last_learn.json nicht schreiben: %s", exc)
        return now

    def due(self) -> bool:
        """True, wenn noch nie gelernt wurde ODER der letzte Zyklus länger
        als `interval_hours` her ist (Auftrag: "Sofort beim Start falls
        letzter Lernzyklus > 24h her")."""
        if not self.enabled:
            return False
        last_run = self._read_marker().get("last_run")
        if not last_run:
            return True
        try:
            last = datetime.fromisoformat(last_run)
        except ValueError:
            return True
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - last >= timedelta(hours=self.interval_hours)

    # ------------------------------------------------------------------
    def run_learning_cycle(self) -> dict[str, Any]:
        """extract -> curate -> add_to_rag_index (Auftrag-Reihenfolge). Gibt
        IMMER {'new_examples', 'total_interactions', 'last_run'} zurück —
        bei deaktiviertem Feature oder einem Fehler 'last_run': None statt
        einer Exception (Regel 4)."""
        if not self.enabled:
            return {"new_examples": 0, "total_interactions": 0, "last_run": None}
        try:
            interactions = self.extract_coding_interactions()
            curated = self.curate_examples(interactions)
            added = self.add_to_rag_index(curated)
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein Lernzyklus darf Trinity nie zum Absturz bringen
            logger.warning("Lernzyklus fehlgeschlagen: %s", exc)
            return {"new_examples": 0, "total_interactions": 0, "last_run": None}
        last_run = self._write_marker(added, len(interactions))
        logger.info("Learner: %s neue Interaktionen zum RAG-Index hinzugefügt", added)
        return {"new_examples": added, "total_interactions": len(interactions), "last_run": last_run}
