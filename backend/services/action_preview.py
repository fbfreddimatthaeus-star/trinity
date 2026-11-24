"""Produktreife Schritt 5d (Zieldatei 46.6, PROTOTYP): gemeinsame Vorschau einer Aktion vor der Freigabe.

Eine Vorschau beschreibt den echten Plan: Ziel, Schritte in Reihenfolge (umkehrbar oder nicht), Dateien, Datenräume,
externe Dienste mit möglicher Datenübertragung, Kosten und Unsicherheiten. `plan_hash` bindet die Freigabe an genau
diese Fassung: Ändert sich der Plan zwischen Vorschau und Start (anderes Thema, anderer Kontext, neue Cloud-Freigabe),
passt der Hash nicht mehr und das Backend lehnt den Start ab.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any, Iterable


def build(kind: str, goal: str, steps: Iterable[tuple[str, bool]], files: Iterable[tuple[str, str]] = (),
          services: Iterable[tuple[str, str]] = (), data_rooms: Iterable[str] = (), cost: str = "",
          uncertainties: Iterable[str] = ()) -> dict:
    """`steps` = (Text, umkehrbar), `files` = (Pfad, Änderung), `services` = (Dienst, was übertragen wird)."""
    preview: dict[str, Any] = {
        "kind": kind, "goal": goal,
        "steps": [{"text": text, "reversible": bool(rev)} for text, rev in steps],
        "files": [{"path": path, "change": change} for path, change in files],
        "services": [{"name": name, "transfer": transfer} for name, transfer in services],
        "data_rooms": list(data_rooms), "cost": cost, "uncertainties": list(uncertainties),
    }
    preview["irreversible"] = [s["text"] for s in preview["steps"] if not s["reversible"]]
    preview["plan_hash"] = plan_hash(preview)
    return preview


def plan_hash(preview: dict) -> str:
    body = {k: v for k, v in preview.items() if k != "plan_hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def matches(preview: dict, given: Any) -> bool:
    """Gilt die Freigabe (`given` = Hash aus der Vorschau, die der Nutzer gesehen hat) noch für diesen Plan?"""
    return isinstance(given, str) and hmac.compare_digest(preview["plan_hash"], given)
