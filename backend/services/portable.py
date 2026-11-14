"""Portable-Instanz (Zieldatei 7.1 Kriterium 10, 4.4; Nutzer-Entscheidung 2026-11-07: eigenes Python + Electron im
Ordner, Passphrase bei jedem Start).

Eine Portable-Instanz ist ein Ordner (USB-Stick, Mini-PC) mit Programm, Vault, Einstellungen, Erweiterungen und einem
verschlüsselten Schlüsselspeicher. Erkannt an `portable.flag` im Instanzordner (make_portable.bat legt sie an) oder an
TRINITY_PORTABLE=1. Pfade in settings.json dürfen dann relativ zum Instanzordner sein — der Laufwerksbuchstabe eines
Sticks wechselt von PC zu PC.
"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FLAG_FILE = "portable.flag"
KEYS_FILE = Path("config") / "keys.enc"


def is_portable() -> bool:
    return os.environ.get("TRINITY_PORTABLE") == "1" or (PROJECT_ROOT / FLAG_FILE).exists()


def keys_path() -> Path:
    return PROJECT_ROOT / KEYS_FILE


def absolute(path_value: str) -> str:
    """Relativer Pfad -> absolut unter dem Instanzordner; absolute Pfade bleiben."""
    path = Path(path_value)
    return str(path if path.is_absolute() else PROJECT_ROOT / path)


def relative_if_inside(path_value: str) -> str:
    """Für die Datei einer Portable-Instanz: Pfade im Instanzordner relativ speichern, alles andere unverändert."""
    try:
        relative = Path(path_value).resolve().relative_to(PROJECT_ROOT.resolve())
    except (ValueError, OSError):
        return path_value
    return str(relative) if relative.parts else path_value
