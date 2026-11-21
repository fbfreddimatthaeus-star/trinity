"""Zieldatei 37 — persönliche Lebensbereiche innerhalb von Personal (PROTOTYP 2026-11-21).

Ein Bereich ist nur ein Name für einen Ausschnitt des persönlichen Gedächtnisses: eigene Sitzungen
(`Sessions/Bereiche/<id>/`), eigene Fakten, eigener Rückblick. Er ist keine neue Identität und gibt keine Rechte
(37.1, 37.4): die Kontexte der Policy Engine bleiben `personal` und `work`, Bereiche stehen in einer eigenen Liste
(`contexts.personal_areas`). Keine Kennung kann `work` oder `personal` heißen, ein Bereich wird also auch durch
Umbenennen nie zu Work (37.2).

Die Kennung wird Teil eines Pfads und ist deshalb ein strenger Slug, einmal aus dem Namen erzeugt und danach fest:
Umbenennen ändert nur den Namen. Ein Bereich wird nie gelöscht, nur deaktiviert oder in einen anderen zusammengelegt —
seine Sitzungen und Fakten bleiben im Vault.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

MAX_AREAS = 12
MAX_LABEL = 40
SESSIONS_DIR = "Sessions/Bereiche"
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
# Windows-Gerätenamen gehen in keinem Ordner; personal/work sind die Kontexte der Policy Engine
RESERVED = frozenset({"con", "prn", "aux", "nul", "personal", "work",
                      *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))})
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def valid_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_ID_RE.match(value)) and value not in RESERVED


def clean_label(value: Any) -> str:
    text = "".join(ch for ch in str(value or "") if ch.isprintable())
    return " ".join(text.split())[:MAX_LABEL]


def make_id(label: str, taken: set[str]) -> str:
    """Slug aus dem Namen (ä -> ae, nur a–z, 0–9 und Bindestrich), bei Kollision oder reserviertem Namen mit Zähler."""
    text = unicodedata.normalize("NFKD", label.lower().translate(_UMLAUTS)).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:28].strip("-") or "bereich"
    candidate, n = base, 2
    while not valid_id(candidate) or candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def load(settings: dict | None) -> list[dict[str, Any]]:
    """Die eingerichteten Bereiche. Ungültige Einträge fallen weg: eine kaputte settings.json gibt nie einen Pfad frei."""
    raw = ((settings or {}).get("contexts") or {}).get("personal_areas")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        area_id, label = item.get("id"), clean_label(item.get("label"))
        if not valid_id(area_id) or area_id in seen or not label:
            continue
        seen.add(area_id)
        entry = {"id": area_id, "label": label, "enabled": item.get("enabled") is not False}
        if valid_id(item.get("merged_into")):
            entry["merged_into"] = item["merged_into"]
        out.append(entry)
        if len(out) >= MAX_AREAS:
            break
    return out


def enabled_ids(areas: list[dict]) -> set[str]:
    return {a["id"] for a in areas if a["enabled"]}


def label_of(areas: list[dict], area_id: str) -> str:
    return next((a["label"] for a in areas if a["id"] == area_id), "")


def members(areas: list[dict], area_id: str) -> set[str]:
    """Der Bereich und alle, die in ihn zusammengelegt wurden (auch über mehrere Stufen): deren Sitzungen gehören zu
    seinem Rückblick."""
    out, grew = {area_id}, True
    while grew:
        more = {a["id"] for a in areas if a.get("merged_into") in out} - out
        out |= more
        grew = bool(more)
    return out


def save(current: list[dict], wanted: Any) -> list[dict[str, Any]]:
    """Neue Liste aus dem HUD. Vorhandene Kennungen bleiben, neue Einträge (ohne `id`) bekommen eine aus dem Namen.
    Ein fehlender Bereich bleibt, wie er war (nie gelöscht). ValueError bei ungültiger Eingabe."""
    if not isinstance(wanted, list):
        raise ValueError("Keine Liste von Bereichen.")
    by_id = {a["id"]: dict(a) for a in current}
    order = [a["id"] for a in current]
    for item in wanted:
        if not isinstance(item, dict):
            raise ValueError("Ungültiger Eintrag.")
        label = clean_label(item.get("label"))
        if not label:
            raise ValueError("Ein Bereich braucht einen Namen.")
        area_id = item.get("id")
        if area_id:
            if area_id not in by_id:
                raise ValueError("Unbekannter Bereich.")
            by_id[area_id]["label"] = label
            if "enabled" in item:
                by_id[area_id]["enabled"] = item["enabled"] is not False
                if by_id[area_id]["enabled"]:
                    by_id[area_id].pop("merged_into", None)   # wieder eingeschaltet: eigenständig
        else:
            area_id = make_id(label, set(by_id))
            by_id[area_id] = {"id": area_id, "label": label, "enabled": item.get("enabled") is not False}
            order.append(area_id)
    labels = [by_id[i]["label"].casefold() for i in order]
    if len(set(labels)) != len(labels):
        raise ValueError("Zwei Bereiche mit demselben Namen.")
    if len(order) > MAX_AREAS:
        raise ValueError(f"Höchstens {MAX_AREAS} Bereiche.")
    return [by_id[i] for i in order]


def merged(current: list[dict], source: str, target: str) -> list[dict[str, Any]]:
    """`source` in `target` zusammenlegen: `source` wird abgeschaltet und verweist auf `target`."""
    ids = enabled_ids(current)
    if source == target or source not in ids or target not in ids:
        raise ValueError("Zusammenlegen geht nur zwischen zwei verschiedenen, eingeschalteten Bereichen.")
    return [dict(a, enabled=False, merged_into=target) if a["id"] == source else dict(a) for a in current]
