"""Unified Search (Zieldatei 46.3 und 53.5, Produktreife Schritt 5b, PROTOTYP hinter ui.navigation_v2).

Ein Suchzugang über die vorhandenen Quellen. Jede Quelle prüft Rechte, Kontext, Datenklasse und Gültigkeit mit den
Regeln ihres Dienstes, bevor gezählt oder ein Auszug gebildet wird (46.3: keine Lecks über Vorschau, Trefferzahl oder
Auszug):

- Fakten: genau die, die der Kontext-Aufbau verwenden darf (MemoryService.usable_facts, vertrauliche gekennzeichnet).
- Notizen und frühere Gespräche: nur Personal; ohne die Ordner, die eine eigene Quelle mit eigenen Regeln haben
  (OWN_SOURCE_FOLDERS); eine Notiz, in der ein ausgenommener Fakt steht, fällt weg (dieselbe Prüfung wie bei der
  Langzeit-Erinnerung).
- Dokumente: Wissenszentrale (Freigaben und Kontext dort), nur direkte Funde. Die Suche nach Bedeutung lädt ein
  Embedding-Modell und bleibt im Wissen-Panel, nicht bei jedem Tastendruck.
- Entscheidungs-Akten, Ziele, Lernziele, Aufgaben: die sichtbaren Listen der Dienste.

Geheimes erscheint nie. „Keine Treffer“ (status empty) bleibt getrennt von „Quelle nicht verfügbar“ (status
unavailable mit Grund). Die Suche liest nur, sie legt nichts an (46.3: Vorschläge erzeugen keine Fakten).
"""
from __future__ import annotations

import logging
import re
from typing import Any

from backend.services import memory_explorer, ops_center
from backend.services.config import get as cfg_get
from backend.services.memory_service import complete_fact_record, fact_key
from backend.services.workflows import CONTEXT_LABELS

logger = logging.getLogger("trinity.unified_search")

MIN_QUERY, MAX_QUERY, PER_SOURCE, SNIPPET, TITLE = 2, 200, 5, 160, 120
# Ordner mit eigener Quelle und eigenen Sichtbarkeitsregeln: nie als Notiz
OWN_SOURCE_FOLDERS = ("Fakten", "Entscheidungen", "Ziele", "Lernen", "Workflows", "Finanzen")
PERSONAL_ONLY = "nur im Kontext Personal"
# Reihenfolge der Gruppen; Art nach 53.5 (Navigation und Aktion liefert die Palette selbst)
SOURCES = (("facts", "Fakten", "Objekt"), ("notes", "Notizen und Gespräche", "Dokument"),
           ("documents", "Dokumente", "Dokument"), ("decisions", "Entscheidungen", "Objekt"),
           ("goals", "Ziele", "Objekt"), ("learning", "Lernziele", "Objekt"), ("tasks", "Aufgaben", "Objekt"))


class Unavailable(Exception):
    """Quelle nicht verfügbar; der Text ist der Grund, den der Nutzer sieht."""


def _words(query: str) -> list[str]:
    return [w for w in re.findall(r"\w+", query.lower()) if len(w) >= 2] or [query.lower()]


def _matches(words: list[str], *texts: Any) -> bool:
    hay = " ".join(str(t or "") for t in texts).lower()
    return all(w in hay for w in words)


def _snippet(text: str, words: list[str]) -> str:
    flat = " ".join(str(text or "").split())
    low = flat.lower()
    at = min((low.find(w) for w in words if w in low), default=0)
    start = max(0, at - 40)
    return ("…" if start else "") + flat[start:start + SNIPPET] + ("…" if start + SNIPPET < len(flat) else "")


def _hit(title: str, *, kind: str, category: str, origin: str, target: dict, snippet: str = "", date: str = "",
         context: str = "personal", data_class: str = "persönlich", derived: bool = False, status: str = "") -> dict:
    return {"kind": kind, "category": category, "title": str(title or "")[:TITLE], "snippet": snippet[:SNIPPET + 2],
            "origin": origin, "date": str(date or "")[:10], "context": context, "data_class": data_class,
            "derived": derived, "status": status, "target": target}


def _explorer_on(core) -> None:
    if not cfg_get(core.settings, "memory_explorer.enabled", True):
        raise Unavailable("aus (memory_explorer.enabled)")
    if core.memory.vault_path is None:
        raise Unavailable("kein Vault")


def _facts(core, words, context, _query, _date_from) -> list[dict]:
    _explorer_on(core)
    memory = core.memory
    text, _ = memory.usable_facts(context, confidential_ok=True)       # dieselben Regeln wie der Kontext-Aufbau
    origins = memory.fact_origins()
    hits = []
    for line in text.splitlines():
        fact = line[2:].strip() if line.startswith("- ") else ""
        if not fact or not _matches(words, fact):
            continue
        record = complete_fact_record(origins.get(fact_key(fact)), fact_key(fact))
        hits.append(_hit(fact, kind="Objekt", category="Fakt", target={"panel": "memory"},
                         origin=memory_explorer.FACT_SOURCES.get(record["source"], "unbekannt"), date=record["time"],
                         context=record["context"], data_class=record["data_class"],
                         derived=not record["confirmed"], status="bestätigt" if record["confirmed"] else "unbestätigt"))
    return hits


def _notes(core, words, context, _query, _date_from) -> list[dict]:
    if context != "personal":
        raise Unavailable(PERSONAL_ONLY)
    _explorer_on(core)
    memory = core.memory
    # shortcut: explore sucht einen Teilstring; das längste Wort grenzt ein, die übrigen prüft der Volltext unten.
    # Liest bei jeder Suche den Vault (bis LIST_LIMIT Notizen); bei großen Vaults auf einen Index umstellen.
    found = memory_explorer.explore(memory, max(words, key=len))
    if not found.get("ok"):
        raise Unavailable(found.get("error") or "nicht lesbar")
    hits = []
    for note in found["notes"]:
        if note["category"] in OWN_SOURCE_FOLDERS or note["path"] == memory.facts_file:
            continue
        try:
            text = (memory.vault_path / note["path"]).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not _matches(words, note["path"], text):
            continue
        # privat, aber die einzige Stelle mit den Regeln der Langzeit-Erinnerung (Sicherheitsbefund 2026-11-21)
        kept, confidential = memory._gate_recall_hits([{"text": text}], context, True)
        if not kept:
            continue
        category = "Früheres Gespräch" if note["category"] == "Sessions" else "Notiz"
        hits.append(_hit(note["title"], kind="Dokument", category=category, origin=note["origin"],
                         snippet=_snippet(text, words), date=note["modified"],
                         data_class="vertraulich" if confidential else "persönlich",
                         target={"panel": "memory", "ref": note["path"]}))
    return hits


def _documents(core, _unused, context, query, date_from) -> list[dict]:
    knowledge = core.knowledge
    if not knowledge.enabled:
        raise Unavailable("aus oder kein Vault (knowledge.enabled)")
    found = knowledge.search(query, date_from=date_from, limit=PER_SOURCE, by_meaning=False)
    if "total" not in found:                 # ausgeschaltet oder fehlgeschlagen, nicht „nichts gefunden“
        raise Unavailable(found.get("message") or "nicht lesbar")
    return [_hit(r.get("name"), kind="Dokument", category="Dokument", origin=r.get("source") or "Wissenszentrale",
                 snippet=str(r.get("snippet") or ""), date=r.get("modified"), context=context,
                 data_class=r.get("data_class") or "persönlich", derived=r.get("match") == "Bedeutung",
                 status=r.get("match", ""), target={"panel": "memory", "action": "knowledge_open", "id": r.get("id")})
            for r in found.get("results", [])]


def _decisions(core, words, _context, _query, _date_from) -> list[dict]:
    records = core.decision_records
    refusal = records._guard()
    if refusal:
        raise Unavailable(refusal)
    return [_hit(r["question"], kind="Objekt", category="Entscheidungs-Akte", origin="Entscheidungs-Akte",
                 snippet=_snippet(r["body"], words), date=r["meta"].get("erstellt"),
                 status="Annahmen geändert" if r.get("stale") else "",
                 target={"panel": "memory", "ref": f"Entscheidungen/{r['path'].name}"})
            for r in records.records(visible_only=True) if _matches(words, r["question"], r["body"])]


def _goals(core, words, _context, _query, _date_from) -> list[dict]:
    agent = core.goal_agent
    if not agent.enabled:
        raise Unavailable("aus (goal_engine.enabled)")
    return [_hit(g.get("title"), kind="Objekt", category="Ziel", origin="Ziele", snippet=_snippet(g.get("why"), words),
                 date=g.get("created_at"), context=g.get("context") or "personal", status=g.get("status", ""),
                 target={"panel": "goals", "ref": g.get("slug")})
            for g in agent.visible_goals(include_closed=True) if _matches(words, g.get("title"), g.get("why"))]


def _learning(core, words, _context, _query, _date_from) -> list[dict]:
    learning = core.learning
    refusal = learning._guard()
    if refusal:
        raise Unavailable(refusal)
    return [_hit(g.get("title"), kind="Objekt", category="Lernziel", origin="Lernen", date=g.get("created"),
                 status=g.get("status", ""), target={"panel": "learning", "ref": g.get("id")})
            for g in learning.goals() if _matches(words, g.get("title"))]


def _tasks(core, words, context, _query, _date_from) -> list[dict]:
    rows = ops_center.build(core.task_manager.history(), core.workflows.snapshot(), context)
    return [_hit(r["title"], kind="Objekt", category=r["type_label"] or "Aufgabe", origin="Operations Center",
                 snippet=r["reason"] or r["result"], date=r["started_at"], context=context, status=r["state"],
                 target={"panel": "ops", "ref": r["id"]})
            for r in rows if _matches(words, r["title"], r["type_label"], r["result"], r["reason"])]


ADAPTERS = {"facts": _facts, "notes": _notes, "documents": _documents, "decisions": _decisions, "goals": _goals,
            "learning": _learning, "tasks": _tasks}


def search(core, query: str, sources: list[str] | None = None, date_from: str = "") -> dict:
    """Treffer gruppiert nach Quelle, je Gruppe höchstens PER_SOURCE, `total` erst nach allen Filtern."""
    query = " ".join(str(query or "").split())[:MAX_QUERY]
    context = core.context
    out: dict[str, Any] = {"query": query, "context": context, "context_label": CONTEXT_LABELS.get(context, context),
                           "groups": [], "message": ""}
    if not cfg_get(core.settings, "unified_search.enabled", True):
        return {**out, "message": "Die Suche ist aus (unified_search.enabled)."}
    if len(query) < MIN_QUERY:
        return {**out, "message": "Mindestens zwei Zeichen."}
    date_from = date_from if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date_from or "")) else ""
    words = _words(query)
    for key, label, kind in SOURCES:
        if sources and key not in sources:
            continue
        group = {"source": key, "category": label, "kind": kind, "status": "ok", "reason": "", "total": 0, "hits": []}
        out["groups"].append(group)
        try:
            hits = ADAPTERS[key](core, words, context, query, date_from)
        except Unavailable as exc:
            group.update(status="unavailable", reason=str(exc))
            continue
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Quelle fällt aus, die Suche nicht
            logger.warning("Suche: Quelle %s fehlgeschlagen: %s", key, type(exc).__name__)
            group.update(status="unavailable", reason="gerade nicht lesbar")
            continue
        hits = [h for h in hits if h["data_class"] != "geheim" and (not date_from or h["date"] >= date_from)]
        group.update(status="ok" if hits else "empty", total=len(hits), hits=hits[:PER_SOURCE])
    return out
