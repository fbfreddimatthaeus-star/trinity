"""Zieldatei 44.2/44.3 — Datenübersicht im Datenschutz-Panel (PROTOTYP 2026-11-21).

Nur lesen. Drei Teile:
- Speicherorte je Datenart (Originale, Gedächtnis, abgeleitet, temporär, Konfiguration, Zugangsdaten) mit Anzahl,
  Größe und letzter Änderung. Zugangsdaten nur als Anzahl, nie Werte.
- Übertragungen nach außen aus den `outbound_request`-Einträgen der Datenschleuse. Nur eine feste Liste von Feldern
  geht ins Panel: nie `preview` (echter Gesprächstext), nie `payload_sha256`.
- Aktive Freigaben mit dem Zeitpunkt, seit dem sie gelten, soweit das Protokoll ihn kennt. Ordner-Freigaben vor dem
  21.11.2026 sind nicht datiert.

Die Berechtigungen selbst (file_access.py, extensions.py, Datenschleuse) gehören zum Sicherheitskern (Regel ⑦) und
werden hier nur gelesen.
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

MAX_FILES = 20_000                 # Obergrenze je Ordner, damit das Panel nie hängt
TRANSFER_DAYS = 30
TRANSFER_RECENT = 10
# Whitelist: nur diese Felder eines outbound_request-Eintrags verlassen das Backend Richtung Panel
TRANSFER_FIELDS = ("provider", "model", "task_type", "policy", "decision", "chars_after")
UNDATED = "Datum nicht protokolliert (vor 21.11.2026)"


def grant_id(path: str) -> str:
    """Kennung einer Ordner-Freigabe fürs Protokoll: Hash statt Pfad (Groß/Klein wie Windows egal)."""
    return hashlib.sha256(os.path.normcase(str(path)).encode("utf-8")).hexdigest()[:12]


def _iso(value: float | None) -> str:
    return datetime.fromtimestamp(value).isoformat(timespec="seconds") if value else ""


def dir_stats(path: Path | None, skip: Iterable[str] = ()) -> dict[str, Any]:
    """Anzahl Dateien, Größe in KB und letzte Änderung eines Ordners (oder einer Datei), Unterordner aus `skip` zählen
    nicht. Ab MAX_FILES Dateien bricht das Zählen ab (`capped`)."""
    if path is None or not Path(path).exists():
        return {"exists": False, "files": 0, "kb": 0, "updated": "", "capped": False}
    path = Path(path)
    if path.is_file():
        info = path.stat()
        return {"exists": True, "files": 1, "kb": round(info.st_size / 1024), "updated": _iso(info.st_mtime),
                "capped": False}
    skipped = {s.lower() for s in skip}
    files, size, newest, capped = 0, 0, 0.0, False
    for folder, dirs, names in os.walk(path):
        dirs[:] = [d for d in dirs if d.lower() not in skipped and not os.path.islink(os.path.join(folder, d))]
        for name in names:
            try:
                info = os.stat(os.path.join(folder, name))
            except OSError:
                continue
            files, size, newest = files + 1, size + info.st_size, max(newest, info.st_mtime)
            if files >= MAX_FILES:
                capped = True
                break
        if capped:
            break
    return {"exists": True, "files": files, "kb": round(size / 1024), "updated": _iso(newest), "capped": capped}


def stores(*, vault: Path | None, project_root: Path, code_index: Path | None, folders: int, secrets: int,
           plaintext: int) -> list[dict[str, Any]]:
    """44.2: Speicherorte je Datenart. `code_index` ist der Basisordner des Code-Suchindex (rag.index_path)."""
    root = Path(project_root)
    memory_index = vault / "rag_index" / "own" if vault else None

    def entry(kind: str, label: str, path: Path | None, skip: Iterable[str] = (), note: str = "") -> dict:
        return {"kind": kind, "label": label, "path": str(path) if path else "", "note": note,
                **dir_stats(path, skip)}

    return [
        {"kind": "original", "label": "Freigegebene Ordner", "path": "", "note": "Originale bleiben dort",
         "exists": True, "files": None, "kb": None, "updated": "", "capped": False, "count": folders},
        entry("memory", "Gedächtnis (Vault)", vault, skip=("rag_index", ".trash", ".obsidian", ".git")),
        entry("memory", "Zeitleiste und Versionen", vault / "Zeitleiste" if vault else None,
              note="nur freigegebene Quellen; alte Stände in .versionen, einzeln löschbar"),
        entry("derived", "Zusammenhänge (Wissensgraph)", None,
              note="nicht gespeichert, wird beim Öffnen aus den freigegebenen Quellen berechnet"),
        entry("derived", "Suchindex des Gedächtnisses", memory_index, note="wird aus dem Vault neu erzeugt"),
        entry("derived", "Suchindex der Wissenszentrale", vault / "rag_index" / "knowledge" if vault else None,
              note="Auszüge aus den Quellen, wird beim Einlesen neu erzeugt"),
        entry("derived", "Suchindex des eigenen Aufbaus", code_index, skip=("own",),
              note="wird beim Start neu erzeugt"),
        entry("temp", "Sicherungen vor dem Schlaf", root / "memory" / "sleep_backups"),
        entry("temp", "Versionen der Selbstentwicklung", root / "memory" / "versions"),
        entry("temp", "Papierkorb des Vaults", vault / ".trash" if vault else None),
        entry("config", "Einstellungen, Agenten und Workflows", root / "config" / "settings.json",
              note="ohne Schlüssel im Backup"),
        entry("config", "Erweiterungen", root / "extensions"),
        {"kind": "secrets", "label": "Zugangsdaten", "path": "", "exists": True, "files": None, "kb": None,
         "updated": "", "capped": False, "count": secrets,
         "note": f"{plaintext} noch im Klartext in settings.json" if plaintext else "im Windows-Tresor"},
    ]


def _parse(ts: Any) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(ts))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def transfers(events: Iterable[dict], now: datetime | None = None) -> dict[str, Any]:
    """44.3: Übertragungen nach außen der letzten TRANSFER_DAYS Tage, je Anbieter gezählt, die letzten
    TRANSFER_RECENT einzeln — nur Felder aus TRANSFER_FIELDS, Bereinigungen nur als Anzahl."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=TRANSFER_DAYS)
    rows = []
    for event in events:
        if not isinstance(event, dict) or event.get("type") != "outbound_request":
            continue
        when = _parse(event.get("timestamp"))
        if when is not None and when >= cutoff:
            rows.append((when, event))
    rows.sort(key=lambda r: r[0])
    providers: dict[str, dict[str, Any]] = {}
    for _, event in rows:
        name = str(event.get("provider") or "?")
        item = providers.setdefault(name, {"provider": name, "sent": 0, "blocked": 0})
        item["sent" if str(event.get("decision") or "").startswith("gesendet") else "blocked"] += 1
    recent = []
    for when, event in reversed(rows[-TRANSFER_RECENT:]):
        redactions = event.get("redactions") if isinstance(event.get("redactions"), dict) else {}
        recent.append({"time": when.isoformat(timespec="seconds"),
                       **{k: event.get(k) for k in TRANSFER_FIELDS if isinstance(event.get(k), (str, int))},
                       "redactions": sum(v for v in redactions.values() if isinstance(v, int))})
    return {"days": TRANSFER_DAYS, "total": len(rows), "providers": sorted(providers.values(),
                                                                          key=lambda p: p["provider"]),
            "recent": recent}


def grants(*, folders: Iterable[dict], events: Iterable[dict], extensions: Iterable[dict],
           devices: Iterable[dict], agents: Iterable[dict], dev_mode: dict | None,
           knowledge: Iterable[dict] = ()) -> list[dict[str, str]]:
    """44.3: aktive Berechtigungen und seit wann. `since` leer = nicht bekannt (dann steht der Grund in `note`)."""
    folder_dates: dict[str, str] = {}
    extension_dates: dict[str, str] = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("type") == "file_access" and isinstance(event.get("granted"), str):
            folder_dates[event["granted"]] = str(event.get("timestamp") or "")
        elif event.get("type") == "extension" and event.get("action") == "activate" and event.get("ok") is True:
            extension_dates[str(event.get("id") or "")] = str(event.get("timestamp") or "")
    items = []
    for rule in folders:
        rights = "lesen und schreiben" if rule.get("write") else "nur lesen"
        cloud = ", Cloud erlaubt" if rule.get("cloud") else ", nur lokal"
        since = folder_dates.get(grant_id(rule.get("path", "")), "")
        items.append({"kind": "folder", "label": f"Ordner {rule.get('path', '')}", "detail": rights + cloud,
                      "since": since, "note": "" if since else UNDATED})
    for source in knowledge:            # Zieldatei 40.5: Rechte je Quelle, Zeitpunkt steht an der Quelle selbst
        rights = source.get("rights") or {}
        on = [label for key, label in (("read", "lesen"), ("search", "suchen")) if rights.get(key)]
        items.append({"kind": "knowledge", "label": f"Wissensquelle {source.get('path', '')}",
                      "detail": (", ".join(on) or "keine Rechte") + f", Kontext {source.get('context', '')}",
                      "since": str(rights.get("read") or source.get("added_at") or ""),
                      "note": "" if rights.get("read") or source.get("added_at") else UNDATED})
    for ext in extensions:
        since = extension_dates.get(str(ext.get("id") or "")[:48], "")
        items.append({"kind": "extension", "label": f"Erweiterung {ext.get('name') or ext.get('id')}",
                      "detail": ", ".join(p.get("name", "") for p in ext.get("permissions") or []
                                          if isinstance(p, dict)) or "keine Rechte",
                      "since": since, "note": "" if since else "Datum nicht protokolliert"})
    for device in devices:
        items.append({"kind": "device", "label": f"Gerät {device.get('name') or '?'}",
                      "detail": ", ".join(device.get("capabilities") or []) or "Trinity Connect",
                      "since": str(device.get("created_at") or ""), "note": ""})
    for agent in agents:
        areas = ", ".join(f"{k} ({'schreiben' if v == 'write' else 'lesen'})"
                          for k, v in (agent.get("memory_areas") or {}).items())
        items.append({"kind": "agent", "label": f"Agent {agent.get('name') or agent.get('id')}",
                      "detail": areas or "kein Gedächtnis-Bereich", "since": str(agent.get("created_at") or ""),
                      "note": "angelegt am"})
    if dev_mode:
        items.append({"kind": "dev_mode", "label": "Entwicklermodus", "detail": f"bis {dev_mode.get('until', '')}",
                      "since": str(dev_mode.get("since") or ""), "note": ""})
    return items
