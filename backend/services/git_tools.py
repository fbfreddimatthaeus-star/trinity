"""Git für die Selbstentwicklung in der Setup-Installation (Nutzer-Entscheidung 2026-11-11: „Git bei Bedarf laden“).

Die Selbstentwicklung braucht Git (Worktree, Prüfung, Rückroll; run_supervised.py rollt einen kaputten Deploy per
`git revert` zurück). Ein Entwickler-Ordner hat es, eine Setup-Installation (tools/make_setup.py) nicht: kein `.git`,
auf Kunden-PCs meist kein Git. Darum:

- `download()` lädt auf Knopfdruck (Settings → Selbstentwicklung) MinGit von Git for Windows — feste Version, feste
  SHA-256, nur von GitHub, danach gültige Authenticode-Signatur von git.exe Pflicht — nach `<Programm>/git/`.
- `activate()` stellt dieses Git vorne in den PATH des Prozesses; alle bestehenden Aufrufe (`git …`) finden es so.
- `ensure_repo()` macht den Programmordner einer Setup-Installation zu einem lokalen Git-Repo (Commit „Trinity
  <Version> (Setup)“), nach einem Update per Setup ein Commit „… (Setup-Update)“. Nur mit VERSION-Datei, nie im
  Entwickler-Ordner.

MinGit ist GPLv2 (Git for Windows); Trinity liefert es nicht mit, sondern lädt es auf Wunsch von dort.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import requests

logger = logging.getLogger("trinity.git_tools")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GIT_DIR = PROJECT_ROOT / "git"
VERSION_FILE = PROJECT_ROOT / "VERSION"
# v2.56.0.windows.4 vom 2026-10-26 (bewusst nicht die neueste vom Vortag); SHA-256 aus dem GitHub-Release
MINGIT_VERSION = "2.56.0.windows.4"
MINGIT_URL = ("https://github.com/git-for-windows/git/releases/download/v2.56.0.windows.4/"
              "MinGit-2.56.0.4-64-bit.zip")
MINGIT_SHA256 = "e3bf78351fe777fba47ddee5950082f8a98bb0f02604fdc7ba3ee2cb68ffa877"
MINGIT_SIZE_MB = 40
DOWNLOAD_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
SIGNER_HINT = "Johannes Schindelin"          # Signatur von Git for Windows
MISSING_MESSAGE = (f"Für die Selbstentwicklung brauche ich Git. Laden kannst du es im Panel Settings unter "
                   f"„Selbstentwicklung“ (ca. {MINGIT_SIZE_MB} MB, von Git for Windows).")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def bundled_exe(root: Path = PROJECT_ROOT) -> Path:
    return root / "git" / "cmd" / "git.exe"


def activate(root: Path = PROJECT_ROOT) -> bool:
    """Geladenes MinGit vorne in den PATH dieses Prozesses (und seiner Kinder)."""
    exe = bundled_exe(root)
    if not exe.exists():
        return False
    folder = str(exe.parent)
    parts = os.environ.get("PATH", "").split(os.pathsep)
    if folder.lower() not in (p.lower() for p in parts):
        os.environ["PATH"] = os.pathsep.join([folder, *parts])
    return True


def git_exe() -> str | None:
    activate()
    return shutil.which("git")


def _git(args: list[str], cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run([git_exe() or "git", *args], cwd=str(cwd), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW)


def is_setup_install(root: Path = PROJECT_ROOT) -> bool:
    return (root / "VERSION").exists() and (root / "python" / "python.exe").exists()


def installed_version(root: Path = PROJECT_ROOT) -> dict:
    try:
        data = json.loads((root / "VERSION").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def ensure_repo(root: Path = PROJECT_ROOT) -> tuple[bool, str]:
    """Setup-Installation als lokales Repo, damit Worktree und Rückroll gehen. (ok, Meldung)."""
    if not is_setup_install(root):
        return (root / ".git").exists(), "Entwickler-Ordner — unverändert"
    if git_exe() is None:
        return False, MISSING_MESSAGE
    version = installed_version(root).get("version") or "unbekannt"
    identity = ["-c", "user.name=Trinity", "-c", "user.email=trinity@localhost"]
    if not (root / ".git").exists():
        steps = [["init", "-q"], ["config", "user.name", "Trinity"], ["config", "user.email", "trinity@localhost"],
                 ["config", "core.autocrlf", "true"], ["add", "-A"],
                 [*identity, "commit", "-q", "--no-verify", "-m", f"Trinity {version} (Setup)"]]
        for step in steps:
            result = _git(step, root)
            if result.returncode != 0:
                logger.warning("Lokales Repo nicht angelegt (%s): %s", step[0], result.stderr.strip()[:300])
                return False, "Das lokale Repo für die Selbstentwicklung ließ sich nicht anlegen."
        return True, f"Lokales Repo angelegt (Trinity {version})."
    if _git(["status", "--porcelain"], root).stdout.strip():
        last = _git(["log", "-1", "--format=%s"], root).stdout.strip()
        if f"Trinity {version} " not in f"{last} ":           # neuer Stand per Setup: als Update festhalten
            _git(["add", "-A"], root)
            result = _git([*identity, "commit", "-q", "--no-verify", "-m", f"Trinity {version} (Setup-Update)"], root)
            if result.returncode == 0:
                return True, f"Setup-Update festgehalten (Trinity {version})."
    return True, "Lokales Repo bereit."


_SETUP_COMMIT_RE = re.compile(r"Trinity .* \(Setup(?:-Update)?\)")


def own_changes(root: Path = PROJECT_ROOT) -> list[str]:
    """Eigene Commits seit dem letzten Setup-Stand (Entwicklermodus). Ein Update per Setup überschreibt ihre Dateien;
    im lokalen Git-Verlauf bleiben sie. Leer im Entwickler-Ordner und ohne Git."""
    if not (is_setup_install(root) and ready(root)):
        return []
    try:
        log = _git(["log", "-50", "--format=%s"], root)
    except (OSError, subprocess.SubprocessError):
        return []
    own: list[str] = []
    for subject in (log.stdout.splitlines() if log.returncode == 0 else []):
        if _SETUP_COMMIT_RE.fullmatch(subject.strip()):
            break
        if subject.strip():
            own.append(subject.strip())
    return own


def mark_own_changes(root: Path = PROJECT_ROOT) -> None:
    """Merkzettel `config/own_core_changes.txt` für das Setup (tools/setup/trinity.iss fragt dann vor dem Überschreiben
    nach — Git kann das Setup nicht selbst fragen). Nie ein Abbruch (Regel 4)."""
    marker = root / "config" / "own_core_changes.txt"
    try:
        changes = own_changes(root)
        if changes:
            marker.write_text("\n".join(changes) + "\n", encoding="utf-8")
        else:
            marker.unlink(missing_ok=True)
    except OSError:
        pass


def ready(root: Path = PROJECT_ROOT) -> bool:
    return git_exe() is not None and (root / ".git").exists()


def info(root: Path = PROJECT_ROOT) -> dict:
    exe = git_exe()
    return {"type": "git_info", "available": exe is not None, "bundled": bundled_exe(root).exists(),
            "repo": (root / ".git").exists(), "setup_install": is_setup_install(root), "size_mb": MINGIT_SIZE_MB,
            "version": MINGIT_VERSION if bundled_exe(root).exists() else ""}


def _signer(path: Path) -> str:
    from backend.services.ollama_repair import signer

    return signer(path)


def _safe_extract(archive: zipfile.ZipFile, dest: Path) -> None:
    dest = dest.resolve()
    for member in archive.infolist():
        target = (dest / member.filename).resolve()
        if target != dest and dest not in target.parents:
            raise ValueError(f"unsicherer Pfad im Archiv: {member.filename}")
    archive.extractall(dest)


def download(progress=None, root: Path = PROJECT_ROOT, get=requests.get, signer=None) -> tuple[bool, str]:
    """MinGit laden, prüfen, auspacken, aktivieren, Repo anlegen. (ok, Meldung) — nie eine Ausnahme nach außen."""
    signer = signer or _signer
    target = root / "git"
    work = Path(tempfile.mkdtemp(prefix="trinity-git-"))
    try:
        archive_path = work / "mingit.zip"
        digest = hashlib.sha256()
        with get(MINGIT_URL, stream=True, timeout=(10, 60)) as response:
            hosts = {urlparse(r.url).hostname for r in [*getattr(response, "history", []), response]}
            if not hosts <= DOWNLOAD_HOSTS:
                return False, "Git kam von einer unerwarteten Adresse — abgebrochen."
            response.raise_for_status()
            total = int(response.headers.get("content-length") or 0)
            done = 0
            with open(archive_path, "wb") as handle:
                for chunk in response.iter_content(chunk_size=1 << 20):
                    handle.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    if progress and total:
                        progress(min(99, int(done * 100 / total)))
        if digest.hexdigest() != MINGIT_SHA256:
            return False, "Die Prüfsumme von Git stimmt nicht — nichts installiert."
        staging = work / "git"
        with zipfile.ZipFile(archive_path) as archive:
            _safe_extract(archive, staging)
        exe = staging / "cmd" / "git.exe"
        if not exe.exists() or SIGNER_HINT not in signer(exe):
            return False, "git.exe ist nicht gültig von Git for Windows signiert — nichts installiert."
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(staging), str(target))
        activate(root)
        ok, message = ensure_repo(root)
        if progress:
            progress(100)
        return ok, f"Git {MINGIT_VERSION} geladen. {message}"
    except (requests.RequestException, OSError, ValueError, zipfile.BadZipFile) as exc:
        logger.warning("Git-Download fehlgeschlagen: %s", exc)
        return False, f"Git ließ sich nicht laden ({type(exc).__name__})."
    finally:
        shutil.rmtree(work, ignore_errors=True)
