"""
Ganzes Repository als Kontext — für den Gemini-Spezialisten (Ziel-Architektur Rolle 3 "Riesige Kontexte").
Nutzer-Entscheidung 2026-10-22: Gemini darf ganze Repos bekommen. Die Datenschleuse lässt task_type "repo" nur
zu `data_gate.repo_providers` (Standard: gemini) und bereinigt trotzdem (Schlüssel, Vault-Zeilen, Pseudonyme).

Was hinein darf, entscheidet diese Datei VOR der Schleuse:
  - nur von git verfolgte Textdateien (config/settings.json ist nie verfolgt — und wird hier zusätzlich
    ausgeschlossen, falls sie je versehentlich eingecheckt würde)
  - keine Laufzeitdaten (logs/, memory/, outputs/, .selfdev/) und keine Modelldateien
  - nie der Benchmark-Maßstab (tools/beta_scenarios/linie_s/, Zieldatei S1: Trinity sieht ihren Maßstab nicht)
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from backend.services.config import PROJECT_ROOT
from backend.services.self_optimize import BENCHMARK_PRIVATE_DIRNAME, BENCHMARK_PROTECTED_PREFIXES

logger = logging.getLogger("trinity.repo_context")

TEXT_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".ts", ".html", ".css", ".md", ".json", ".toml", ".txt", ".bat",
                 ".ps1", ".yml", ".yaml", ".ini", ".cfg"}
EXCLUDED_PREFIXES = ("logs/", "memory/", "outputs/", ".selfdev/", ".tts_models/", "config/settings.json",
                     *BENCHMARK_PROTECTED_PREFIXES)
MAX_FILE_CHARS = 200_000          # einzelne Riesendateien (Lockfiles, Daten) sprengen sonst den Kontext


def tracked_files(root: Path = PROJECT_ROOT) -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=str(root), capture_output=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("git ls-files fehlgeschlagen: %s", exc)
        return []
    return sorted(p for p in out.stdout.decode("utf-8", errors="replace").split("\0") if p)


def allowed(path: str) -> bool:
    normalized = path.replace("\\", "/")
    if normalized.startswith(EXCLUDED_PREFIXES) or BENCHMARK_PRIVATE_DIRNAME in normalized.split("/"):
        return False
    return Path(normalized).suffix.lower() in TEXT_SUFFIXES


def inside_repo(root: Path, path: str) -> bool:
    """Sicherheits-Review 2026-10-22: eine eingecheckte Verknüpfung (Symlink, auch in einem Ordner davor)
    könnte auf config/settings.json, den Vault oder ganz außerhalb zeigen — dann nicht lesen. Der aufgelöste
    Pfad muss im Repo liegen und selbst erlaubt sein."""
    candidate = root / path
    try:
        if candidate.is_symlink():
            return False
        resolved = candidate.resolve(strict=True)
        relative = resolved.relative_to(root.resolve()).as_posix()
    except (OSError, ValueError, RuntimeError):
        return False
    return allowed(relative)


# Das ganze Trinity-Repo sind ~2,9 Mio. Zeichen (≈ 800k Tokens, 22.10.2026). Geminis Kontext fasst das, das
# Gratis-Kontingent begrenzt aber auch Tokens pro Minute — Standard daher ~900k Zeichen (≈ 250k Tokens);
# mit `prefixes` (z.B. ["backend/"]) gezielt den Teil schicken, um den es geht.
DEFAULT_MAX_CHARS = 900_000


def build(root: Path = PROJECT_ROOT, max_chars: int = DEFAULT_MAX_CHARS, prefixes: list[str] | None = None) -> dict:
    """{"text", "files", "skipped", "truncated"} — jede Datei als "=== pfad ===" + Inhalt. Reicht `max_chars`
    nicht, fehlen die restlichen Dateien (gezählt in "skipped") statt mitten in einer Datei abzuschneiden."""
    parts: list[str] = []
    used = files = 0
    skipped: list[str] = []
    truncated = False
    wanted = tuple(p.replace("\\", "/") for p in prefixes or ())
    # Code zuerst — reicht das Budget nicht, fehlen eher Doku-Dateien als Quelltext
    order = ("backend/", "electron/", "tools/", "config/")
    paths = sorted(tracked_files(root), key=lambda p: (next((i for i, o in enumerate(order) if p.startswith(o)),
                                                            len(order)), p))
    for path in paths:
        if not allowed(path) or (wanted and not path.startswith(wanted)):
            continue
        if not inside_repo(root, path):
            skipped.append(path)
            continue
        try:
            content = (root / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            skipped.append(path)
            continue
        if len(content) > MAX_FILE_CHARS:
            skipped.append(path)
            continue
        block = f"=== {path} ===\n{content.rstrip()}\n"
        if used + len(block) > max_chars:
            truncated = True
            skipped.append(path)
            continue
        parts.append(block)
        used += len(block)
        files += 1
    return {"text": "\n".join(parts), "files": files, "skipped": skipped, "truncated": truncated}
