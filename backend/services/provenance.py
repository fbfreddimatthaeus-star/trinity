"""Produktreife Schritt 5c (Zieldatei 46.5, PROTOTYP): Herkunft einer Antwort, die Ansicht „Grundlage“.

Je Antwort nur Verweise: Fakt-Schlüssel (Hash), Datum und Datei früherer Gespräche, Name eines Anhangs, Modell und
Weg. Nie Inhalte, nur im Arbeitsspeicher (die letzten 50 Antworten, ein Neustart leert sie). Aufgelöst wird erst beim
Öffnen und nach den Regeln von JETZT: ein geheimer Fakt oder einer aus einem anderen Kontext oder Lebensbereich zeigt
keinen Text, ein gelöschter steht als „nicht mehr verfügbar“ da. Nichts wird erfunden: fehlt ein Verweis, sagt die
Ansicht das. Öffnen ändert nichts."""
from __future__ import annotations

import threading
from collections import OrderedDict
from datetime import datetime

from backend.services.memory_service import _expired, complete_fact_record, fact_key

MAX_ENTRIES = 50
NO_SOURCE = "Antwort ohne belegte Quelle"
PARTIAL = "Quelle nicht vollständig nachvollziehbar"
UNKNOWN_TURN = ("Zu dieser Antwort ist keine Grundlage mehr gespeichert (nach einem Neustart oder älter als "
                f"{MAX_ENTRIES} Antworten).")
DISCLAIMER = "Die Liste zeigt, was im Kontext stand, nicht dass die Antwort darauf beruht. Eine Modellbegründung ist kein Beleg."


class ProvenanceStore:
    """turn_id -> Eintrag, die ältesten fallen heraus."""

    def __init__(self, max_entries: int = MAX_ENTRIES):
        self._entries: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self._max = max_entries

    def put(self, turn_id: str, entry: dict) -> None:
        with self._lock:
            self._entries[turn_id] = entry
            self._entries.move_to_end(turn_id)
            while len(self._entries) > self._max:
                self._entries.popitem(last=False)

    def get(self, turn_id: str) -> dict | None:
        with self._lock:
            return self._entries.get(turn_id)


def entry(intent: str, model: str | None, where: str, result: dict, documents: list | None = None) -> dict:
    """Eintrag einer Antwort: `result["basis"]` stammt aus MemoryService.get_context (nur Verweise)."""
    basis = dict(result.get("basis")) if isinstance(result.get("basis"), dict) else {}
    if documents:
        basis["documents"] = [{"name": str(d.get("name") or "")[:120], "kind": str(d.get("kind") or ""),
                               "route": str(d.get("route") or ""), "excerpt": bool(d.get("excerpt"))}
                              for d in documents]
    return {"at": datetime.now().isoformat(timespec="seconds"), "intent": str(intent or "chat"), "model": model,
            "where": where, "computed": bool(result.get("computed")), "fast": bool(result.get("fast")), "basis": basis}


def _hidden(detail: str, title: str = "nicht angezeigt") -> dict:
    return {"kind": "Fakt", "title": title, "detail": detail, "hidden": True}


def _fact_item(key: str, current: dict, origins: dict, context_id: str, area: str) -> dict:
    text = current.get(key)
    if text is None:
        return _hidden("inzwischen gelöscht oder geändert", "nicht mehr verfügbar")
    record = complete_fact_record(origins.get(key), key)
    if record["data_class"] == "geheim":
        return _hidden("als geheim markiert")
    if record["context"] != context_id:
        return _hidden("gehört zu einem anderen Kontext")
    if record["area"] not in ("", area):
        return _hidden("gehört zu einem anderen Lebensbereich")
    warnings = []
    if _expired(record["valid_until"]):
        warnings.append(f"abgelaufen seit {record['valid_until']}")
    if not record["use"]:
        warnings.append("inzwischen von der automatischen Verwendung ausgenommen")
    confirmed = record["confirmed"] and record["status"] == "FAKT"
    return {"kind": "bestätigter Fakt" if confirmed else "Einschätzung", "title": text,
            "origin": record["source"], "time": record["time"] or record["created"],
            "valid_until": record["valid_until"], "data_class": record["data_class"], "warning": "; ".join(warnings)}


def describe(entry: dict, facts_text: str, origins: dict, context_id: str, area: str) -> dict:
    """Die Grundlage zum Anzeigen. Fakten nach den Regeln des aktuellen Kontexts und Lebensbereichs."""
    basis = entry.get("basis") if isinstance(entry.get("basis"), dict) else {}
    current = {fact_key(line[2:].strip()): line[2:].strip()
               for line in (facts_text or "").splitlines() if line.startswith("- ")}
    sources = [_fact_item(key, current, origins or {}, context_id, area) for key in basis.get("facts") or []]
    for ref in basis.get("recall") or []:
        if ref.get("kind") == "heute":
            sources.append({"kind": "Gespräch", "title": "Früherer Wortwechsel von heute", "detail": "Rückblick"})
        else:
            sources.append({"kind": "Gespräch", "title": f"Gespräch vom {ref.get('date') or 'ohne Datum'}",
                            "detail": "Langzeit-Erinnerung", "origin": str(ref.get("file") or "")})
    for doc in basis.get("documents") or []:
        detail = "Bild" if doc.get("kind") == "image" else "Anhang"
        if doc.get("excerpt"):
            detail += ", nur passende Stellen gelesen"
        sources.append({"kind": "Dokument", "title": doc.get("name") or "Anhang", "detail": detail,
                        "origin": doc.get("route") or ""})
    if entry.get("computed"):
        sources.append({"kind": "Tool-Ergebnis", "title": "Von Trinity berechnet", "detail": "ohne Sprachmodell"})
    conversation = []
    if basis.get("session"):
        conversation.append({"kind": "Gespräch", "title": "Zusammenfassung der heutigen Sitzung",
                             "detail": "komprimiert, einzelne Stellen nicht zuordenbar"})
    if basis.get("messages"):
        conversation.append({"kind": "Gespräch", "title": f"Letzte {int(basis['messages'])} Nachrichten",
                             "detail": "laufendes Gespräch"})
    note = NO_SOURCE if not sources else (PARTIAL if basis.get("session") else "")
    if entry.get("fast"):
        note = f"{NO_SOURCE}. Das Modell bekam nur die Frage, weder Gedächtnis noch Verlauf."
    return {"at": entry.get("at", ""), "intent": entry.get("intent", ""), "model": entry.get("model") or "",
            "where": entry.get("where", ""), "answer_context": basis.get("context", ""), "items": sources + conversation,
            "note": note, "disclaimer": DISCLAIMER}
