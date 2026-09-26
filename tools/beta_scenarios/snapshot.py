"""Beweis, dass ein Test keine echten Daten verändert hat: Prüfsummen vorher/nachher.

    python tools/beta_scenarios/snapshot.py save    C:/tmp/vorher.json
    ... Test laufen lassen ...
    python tools/beta_scenarios/snapshot.py compare C:/tmp/vorher.json

Erfasst logs/, memory/, config/, .selfdev/ des Projekts und den Vault aus config/settings.json.
compare endet mit Exit-Code 1, wenn etwas geändert, gelöscht oder neu ist.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def watched_dirs(project_root: Path = PROJECT_ROOT) -> list[Path]:
    dirs = [project_root / name for name in ("logs", "memory", "config", ".selfdev")]
    try:
        settings = json.loads((project_root / "config" / "settings.json").read_text(encoding="utf-8-sig"))
        vault = settings.get("memory", {}).get("vault_path")
        if vault:
            dirs.append(Path(vault))
    except (OSError, ValueError):
        pass
    return dirs


def take(dirs: list[Path]) -> dict[str, str]:
    result = {}
    for folder in dirs:
        if not folder.exists():
            continue
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                try:
                    result[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError as exc:
                    result[str(path)] = f"unlesbar: {exc}"
    return result


def diff(before: dict[str, str], after: dict[str, str]) -> dict[str, list[str]]:
    return {
        "changed": sorted(k for k in before if k in after and before[k] != after[k]),
        "missing": sorted(k for k in before if k not in after),
        "added": sorted(k for k in after if k not in before),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in ("save", "compare"):
        print(__doc__)
        return 2
    target = Path(argv[2])
    dirs = watched_dirs()
    if argv[1] == "save":
        data = take(dirs)
        target.write_text(json.dumps(data), encoding="utf-8")
        print(f"{len(data)} Dateien erfasst")
        return 0
    result = diff(json.loads(target.read_text(encoding="utf-8")), take(dirs))
    for label, items in result.items():
        for item in items[:30]:
            print(f"  {label}: {item}")
    total = sum(len(v) for v in result.values())
    print("unverändert" if total == 0 else f"{total} Abweichungen")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
