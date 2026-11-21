"""Einmalige Migration der Fakt-Metadaten (Zieldatei 36.4, Nutzer-Entscheidung 2026-11-21).

Sichert zuerst die Fakten- und die Herkunftsdatei nach memory/sleep_backups/fakten-migration-<Zeit>/ und prüft die
Kopien über ihren Hash. Danach bekommt jeder Fakt ohne Eintrag eine feste ID und die vorsichtigen Vorgaben (Herkunft
unbekannt, EINSCHÄTZUNG, unbestätigt). Die Fakten-Datei selbst bleibt unverändert, das wird nachgeprüft.
Ausgabe: nur Zahlen, nie ein Fakt-Text. Wiederholbar: ein zweiter Lauf ergänzt nichts mehr.

    venv\\Scripts\\python.exe tools\\migrate_fact_meta.py [--settings config/settings.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.memory_service import FACT_ORIGINS_FILE, MemoryService  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--settings", default=str(ROOT / "config" / "settings.json"))
    parser.add_argument("--backup-root", default=str(ROOT / "memory" / "sleep_backups"))
    args = parser.parse_args(argv)

    memory_cfg = dict(json.loads(Path(args.settings).read_text(encoding="utf-8")).get("memory") or {})
    memory_cfg["long_term_recall"] = False            # kein Index, kein Ollama für die Migration
    memory_cfg["auto_create_vault"] = False
    memory = MemoryService({"memory": memory_cfg})
    if memory.vault_path is None or not memory.vault_path.is_dir():
        print("Kein Vault gefunden, nichts geändert.")
        return 1
    facts = memory.vault_path / memory.facts_file
    origins = memory.vault_path / FACT_ORIGINS_FILE
    if not facts.exists():
        print("Keine Fakten-Datei, nichts zu tun.")
        return 0

    backup = Path(args.backup_root) / f"fakten-migration-{datetime.now():%Y-%m-%d_%H%M%S_%f}"
    backup.mkdir(parents=True, exist_ok=False)
    for path in (facts, origins):
        if path.exists():
            shutil.copy2(path, backup / path.name)
            if sha(backup / path.name) != sha(path):
                print(f"Sicherung von {path.name} stimmt nicht, nichts geändert.")
                return 1

    facts_before = sha(facts)
    result = memory.ensure_fact_meta()
    if sha(facts) != facts_before:      # darf nie passieren: dann die Sicherung zurückspielen
        shutil.copy2(backup / facts.name, facts)
        print("Fakten-Datei hat sich verändert, aus der Sicherung zurückgespielt.")
        return 1
    if not result.get("ok"):
        print(f"Nicht migriert: {result.get('error')}")
        return 1
    print(f"Migriert: {result['added']} neu, {result['completed']} ergänzt, {result['total']} Einträge. "
          f"Fakten-Datei unverändert. Sicherung: {backup.relative_to(ROOT) if backup.is_relative_to(ROOT) else backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
