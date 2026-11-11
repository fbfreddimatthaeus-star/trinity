"""Updates für die Setup-Installation (Nutzer-Entscheidung 2026-11-11: „Update-Adresse einstellbar“).

Das Repository ist privat, Kunden können kein `git pull`. Darum legt tools/make_setup.py neben jede Setup-Datei eine
`latest.json` (Version, Bauzeit, Dateiname, SHA-256, Größe). Wo sie liegt, legt der Nutzer fest: `update.url` in
settings.json bzw. Settings → Updates — eine HTTPS-Adresse (eigener Server, öffentliches Release-Repo …).

- `check()` liest die latest.json (nur HTTPS, nur http://localhost zum Testen, höchstens 64 KB) und vergleicht die
  Bauzeit mit der VERSION-Datei der Installation.
- `download()` lädt die Setup-Datei neben der latest.json (Umleitungen nur über HTTPS), höchstens 6 GB, und prüft die
  SHA-256.
  Stimmt sie nicht, wird die Datei gelöscht und nichts gestartet.
- `launch()` startet das geprüfte Setup mit seiner Oberfläche. Es beendet Trinity selbst und lässt Einstellungen,
  Schlüssel, Erweiterungen und Gedächtnis stehen (tools/setup/trinity.iss).
Geladen und gestartet wird nur nach Bestätigung (HUD oder update.bat), nie von selbst.

Aufruf (update.bat in der Setup-Installation): python -m backend.services.updater [--check]
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.updater")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAX_MANIFEST = 64 * 1024
MAX_SETUP = 6 * 1024 ** 3
_FILE_RE = re.compile(r"[A-Za-z0-9._-]{1,120}\.exe")
_SHA_RE = re.compile(r"[0-9a-f]{64}")


class UpdateError(Exception):
    pass


def installed(root: Path = PROJECT_ROOT) -> dict:
    try:
        data = json.loads((root / "VERSION").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _allowed_url(url: str) -> bool:
    parts = urlparse(url)
    if parts.scheme == "https" and parts.hostname:
        return True
    return parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")   # nur zum Testen auf diesem PC


def update_url(settings: dict) -> str:
    return str(cfg_get(settings, "update.url", "") or "").strip()


def fetch_manifest(url: str, get=requests.get) -> dict:
    if not _allowed_url(url):
        raise UpdateError("Die Update-Adresse muss mit https:// beginnen.")
    with get(url, stream=True, timeout=(10, 30)) as response:
        response.raise_for_status()
        body = b""
        for chunk in response.iter_content(chunk_size=8192):
            body += chunk
            if len(body) > MAX_MANIFEST:
                raise UpdateError("Die latest.json ist zu groß.")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("Die latest.json ist kein gültiges JSON.") from exc
    if not isinstance(data, dict) or not _FILE_RE.fullmatch(str(data.get("file") or "")) \
            or not _SHA_RE.fullmatch(str(data.get("sha256") or "").lower()) \
            or not isinstance(data.get("size"), int) or not 0 < data["size"] <= MAX_SETUP \
            or not isinstance(data.get("build"), str) or not isinstance(data.get("version"), str):
        raise UpdateError("Die latest.json ist unvollständig (version, build, file, sha256, size).")
    data["sha256"] = data["sha256"].lower()
    return data


def check(settings: dict, root: Path = PROJECT_ROOT, get=requests.get) -> dict:
    current = installed(root)
    info = {"type": "update_info", "configured": bool(update_url(settings)), "setup_install": bool(current),
            "installed": current, "available": False, "latest": None, "error": None}
    if not current:
        info["error"] = "Entwickler-Ordner: Updates kommen hier über update.bat und Git."
        return info
    if not info["configured"]:
        info["error"] = "Keine Update-Adresse eingestellt — neue Setup-Datei einfach über die Installation installieren."
        return info
    try:
        latest = fetch_manifest(update_url(settings), get=get)
    except (UpdateError, requests.RequestException) as exc:
        info["error"] = str(exc) if isinstance(exc, UpdateError) else f"Update-Adresse nicht erreichbar ({type(exc).__name__})."
        return info
    info["latest"] = latest
    info["available"] = latest["build"] > str(current.get("build") or "")
    return info


def download(settings: dict, latest: dict, progress=None, get=requests.get, dest_dir: Path | None = None) -> Path:
    base = update_url(settings)
    url = urljoin(base, latest["file"])
    # `file` ist nur ein Dateiname (fetch_manifest), liegt also neben der latest.json; Umleitungen (CDN) sind erlaubt,
    # aber nur über HTTPS — den Inhalt sichert die SHA-256 aus der latest.json
    if not _allowed_url(url):
        raise UpdateError("Die Setup-Datei liegt nicht unter einer HTTPS-Adresse — abgebrochen.")
    folder = dest_dir or Path(tempfile.gettempdir()) / "trinity-update"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / latest["file"]
    digest, done = hashlib.sha256(), 0
    try:
        with get(url, stream=True, timeout=(10, 120)) as response:
            response.raise_for_status()
            final = urlparse(getattr(response, "url", url) or url)
            if not _allowed_url(final.geturl()):
                raise UpdateError("Die Setup-Datei kam nicht über HTTPS — abgebrochen.")
            with open(target, "wb") as handle:
                for chunk in response.iter_content(chunk_size=1 << 20):
                    done += len(chunk)
                    if done > min(latest["size"], MAX_SETUP):
                        raise UpdateError("Die Setup-Datei ist größer als angekündigt — abgebrochen.")
                    handle.write(chunk)
                    digest.update(chunk)
                    if progress:
                        progress(min(99, int(done * 100 / latest["size"])))
        if done != latest["size"] or digest.hexdigest() != latest["sha256"]:
            raise UpdateError("Die Prüfsumme der Setup-Datei stimmt nicht — nichts installiert.")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if progress:
        progress(100)
    return target


def launch(path: Path) -> None:
    os.startfile(str(path))  # noqa: S606 — nur nach geprüfter SHA-256; das Setup hat seine eigene Oberfläche


def main(argv: list[str]) -> int:
    """update.bat in der Setup-Installation."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    from backend.services.config import load_settings

    settings = load_settings()
    info = check(settings)
    current = info["installed"].get("version") or "unbekannt"
    print(f"\n  Installiert: Trinity {current}")
    if info["error"]:
        print(f"  {info['error']}")
        return 0
    latest = info["latest"]
    if not info["available"]:
        print(f"  Aktuell — neuester Stand: {latest['version']}")
        return 0
    print(f"  Neu: Trinity {latest['version']} ({latest['size'] / 1e9:.2f} GB)")
    if "--check" in argv or "/check" in argv:
        return 0
    if input("  Jetzt laden und installieren? [j/N]: ").strip().lower() not in ("j", "ja", "y"):
        print("  Nichts geändert.")
        return 0
    try:
        path = download(settings, latest, progress=lambda pct: print(f"\r  Lade … {pct} %", end="", flush=True))
    except (UpdateError, requests.RequestException, OSError) as exc:
        print(f"\n  {exc}")
        return 1
    print("\n  Prüfsumme stimmt. Das Setup startet und beendet Trinity für das Update.")
    launch(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
