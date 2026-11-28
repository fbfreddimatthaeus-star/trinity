"""Dateizugriff von Trinity (Nutzer-Auftrag 2026-11-11, Coding im Terminal): welche Ordner Trinity lesen darf, ob sie
dort Dateien ändern darf (jede Änderung trotzdem nur nach Rückfrage) und ob Inhalte daraus an Cloud-Modelle gehen dürfen.

settings.json:
    "file_access": {"folders": [{"path": "C:\\\\Projekte\\\\app", "write": true, "cloud": false}]}

- Nicht freigegebene Ordner: kein Zugriff. Ein Unterordner gilt wie der nächste freigegebene Elternordner.
- Nie freigebbar: Laufwerkswurzeln, der eigene Benutzerordner als Ganzes, Windows- und Programmordner, Trinitys
  `config`-Ordner (Schlüssel, Token).
- Nie gelesen, auch in freigegebenen Ordnern: Dateien, die typischerweise Geheimnisse tragen (`.env`, Schlüssel- und
  Zertifikatsdateien, Trinitys `ws_token`/`confirm_key`/`instance_id`/`keys.enc`).
- `cloud: false` (Standard) heißt: Inhalte aus dem Ordner sehen nur lokale Modelle. Mit `cloud: true` dürfen sie zu den
  Cloud-Modellen der Coding-Rollen; die Datenschleuse prüft und bereinigt jeden solchen Aufruf trotzdem (Regel 11).
  Die Einstellung schränkt also nur zusätzlich ein, sie öffnet nichts an der Datenschleuse vorbei.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SECRET_NAMES = {".env", "ws_token", "confirm_key", "instance_id", "keys.enc", "id_rsa", "id_ed25519", "id_ecdsa", "credentials.json",
                ".npmrc", ".pypirc", ".netrc"}
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx")


@dataclass(frozen=True)
class FolderRule:
    path: Path
    write: bool
    cloud: bool

    def as_dict(self) -> dict[str, Any]:
        return {"path": str(self.path), "write": self.write, "cloud": self.cloud}


def _resolve(path: str | os.PathLike) -> Path:
    return Path(os.path.expanduser(str(path))).resolve()


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def rules(settings: dict | None) -> list[FolderRule]:
    out = []
    for entry in ((settings or {}).get("file_access") or {}).get("folders") or []:
        if isinstance(entry, dict) and isinstance(entry.get("path"), str) and entry["path"].strip():
            try:
                folder = _resolve(entry["path"])
            except (OSError, RuntimeError):
                continue
            if forbidden_reason(folder) is None:
                out.append(FolderRule(folder, entry.get("write") is True, entry.get("cloud") is True))
    return out


def rule_for(settings: dict | None, path: str | os.PathLike) -> FolderRule | None:
    """Die Regel des nächsten freigegebenen Ordners über `path` (oder `path` selbst), sonst None."""
    target = _resolve(path)
    matches = [rule for rule in rules(settings) if _inside(target, rule.path)]
    return max(matches, key=lambda rule: len(rule.path.parts)) if matches else None


def forbidden_reason(folder: Path) -> str | None:
    """Warum dieser Ordner nie freigegeben werden kann — None heißt: freigebbar."""
    folder = _resolve(folder)
    if folder.parent == folder:
        return "eine ganze Festplatte gebe ich nicht frei — bitte einen Projektordner wählen"
    if folder == _resolve(Path.home()):
        return "deinen ganzen Benutzerordner gebe ich nicht frei — bitte einen Projektordner darin wählen"
    for name in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        value = os.environ.get(name)
        if value and _inside(folder, _resolve(value)):
            return "Windows- und Programmordner gebe ich nicht frei"
    if _inside(folder, PROJECT_ROOT / "config"):
        return "Trinitys config-Ordner enthält Schlüssel und Token und bleibt gesperrt"
    return None


def is_secret_file(path: Path) -> bool:
    """Dateien, die Trinity nie liest — auch nicht in einem freigegebenen Ordner."""
    name = path.name.lower()
    if name in SECRET_NAMES or name.startswith(".env.") or name.endswith(SECRET_SUFFIXES):
        return True
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError):
        return True
    config = PROJECT_ROOT / "config"
    return _inside(resolved, config) and not name.endswith(".example.json")


def add_patch(settings: dict | None, folder: str | os.PathLike, write: bool, cloud: bool) -> tuple[dict | None, str]:
    """Ordner freigeben (oder seine Regel ändern). Gibt (Patch für update_settings, Meldung) zurück; Patch None = nein."""
    try:
        target = _resolve(folder)
    except (OSError, RuntimeError):
        return None, "Den Ordner kann ich nicht auflösen."
    if not target.is_dir():
        return None, f"{target} ist kein Ordner."
    reason = forbidden_reason(target)
    if reason:
        return None, f"Nicht freigegeben: {reason}."
    folders = [rule.as_dict() for rule in rules(settings) if rule.path != target]
    folders.append(FolderRule(target, bool(write), bool(cloud)).as_dict())
    what = "lesen und ändern (mit Rückfrage)" if write else "nur lesen"
    where = "auch Cloud-Modelle" if cloud else "nur lokale Modelle"
    return {"file_access": {"folders": folders}}, f"Freigegeben: {target} — {what}, {where}."


def remove_patch(settings: dict | None, folder: str | os.PathLike) -> tuple[dict | None, str]:
    try:
        target = _resolve(folder)
    except (OSError, RuntimeError):
        return None, "Den Ordner kann ich nicht auflösen."
    current = rules(settings)
    if not any(rule.path == target for rule in current):
        return None, f"{target} war nicht freigegeben."
    return ({"file_access": {"folders": [rule.as_dict() for rule in current if rule.path != target]}},
            f"Zugriff entzogen: {target}.")
