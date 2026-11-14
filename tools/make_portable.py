"""Portable-Instanz bauen (Zieldatei 7.1 Kriterium 10, 7.2 Schritt 6; Nutzer-Entscheidung 2026-11-07: eigenes Python
und Electron im Ordner, Passphrase bei jedem Start). Aufruf über make_portable.bat <Zielordner>.

Kopiert wird nur, was in Git steht (git archive HEAD), nie settings.json, Logs, Gedächtnis, Vault oder Schlüssel des
Nutzers. Dazu kommen das Python dieses PCs mit den Paketen aus venv, die Electron-Laufzeit und, falls vorhanden, die
Sprachmodelle (.tts_models, faster-whisper aus dem Hugging-Face-Zwischenspeicher). Neu angelegt werden settings.json aus
dem Beispiel (Vault „vault“ im Instanzordner, relativ) und portable.flag. Schlüssel kommen erst über portable-keys.bat
dazu, verschlüsselt mit der Passphrase des Nutzers. Ollama gehört nicht dazu: es muss auf dem Ziel-PC installiert sein.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "site-packages", "test", "Doc", "Scripts")
# 2026-11-11: openwakeword nie in eine Portable-Instanz — seine Modelle sind nur nicht kommerziell (CC BY-NC-SA 4.0),
# und das Wake-Word „Trinity“ erkennt Trinity inzwischen selbst (wake_word.py, PhraseSpotter).
CACHE_SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "openwakeword", "openwakeword-*")


def _long(path: Path) -> str:
    """Windows: Präfix für lange Pfade — tiefe Paketordner (z.B. torch-Lizenzen) sprengen unter einem längeren Zielpfad
    sonst die 260-Zeichen-Grenze (WinError 206, beim Probelauf 2026-11-07 gefunden)."""
    text = str(path)
    prefix = "\\\\?\\"
    return prefix + text if sys.platform == "win32" and not text.startswith(prefix) else text


def _git_archive(target: Path) -> None:
    data = subprocess.run(["git", "archive", "--format=zip", "HEAD"], cwd=ROOT, capture_output=True, check=True).stdout
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(_long(target))


def _whisper_model(target: Path) -> Path | None:
    """Das Whisper-Modell aus den Einstellungen der Instanz (stt.model) im Hugging-Face-Zwischenspeicher dieses PCs."""
    settings = json.loads((target / "config" / "settings.example.json").read_text(encoding="utf-8-sig"))
    size = (settings.get("stt") or {}).get("model") or "medium"
    hub = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub"
    model = hub / f"models--Systran--faster-whisper-{size}"
    return model if (model / "snapshots").is_dir() else None


def _copy_whisper(model: Path, target: Path) -> None:
    # nur refs/ und snapshots/ mit aufgelösten Verknüpfungen: FAT/exFAT-Sticks kennen keine Symlinks, blobs/ wäre doppelt
    dest = target / ".hf_cache" / "hub" / model.name
    for part in ("refs", "snapshots"):
        if (model / part).is_dir():
            shutil.copytree(model / part, _long(dest / part))


def _write_settings(target: Path) -> None:
    settings = json.loads((target / "config" / "settings.example.json").read_text(encoding="utf-8-sig"))
    settings.setdefault("memory", {}).update({"vault_path": "vault", "auto_create_vault": True})
    (target / "config" / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    (target / "portable.flag").write_text("Trinity Portable-Instanz (make_portable.bat)\n", encoding="utf-8")


def build(target: Path, log=print) -> None:
    target = target.resolve()
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} ist nicht leer — bitte einen neuen oder leeren Ordner angeben.")
    if target == ROOT or ROOT in target.parents:
        raise SystemExit("Der Zielordner darf nicht im Trinity-Ordner liegen.")
    venv_packages = ROOT / "venv" / "Lib" / "site-packages"
    electron_modules = ROOT / "electron" / "node_modules"
    if not venv_packages.is_dir() or not (electron_modules / "electron" / "dist" / "electron.exe").exists():
        raise SystemExit("Trinity ist hier nicht vollständig installiert (install.bat ausführen).")
    target.mkdir(parents=True, exist_ok=True)
    log("1/5 Programm (nur Dateien aus Git) ...")
    _git_archive(target)
    log("2/5 Python " + sys.version.split()[0] + " ...")
    shutil.copytree(sys.base_prefix, _long(target / "python"), ignore=PYTHON_SKIP)
    shutil.copytree(venv_packages, _long(target / "python" / "Lib" / "site-packages"), ignore=CACHE_SKIP)
    log("3/5 Oberfläche (Electron) ...")
    shutil.copytree(electron_modules, _long(target / "electron" / "node_modules"))
    log("4/5 Sprachmodelle ...")
    if (ROOT / ".tts_models").is_dir():
        shutil.copytree(ROOT / ".tts_models", _long(target / ".tts_models"))
    model = _whisper_model(target)
    if model is not None:
        _copy_whisper(model, target)
    log("5/5 Einstellungen ...")
    _write_settings(target)
    log(f"Fertig: {target}\\start-portable.bat")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Trinity Portable-Instanz bauen")
    parser.add_argument("ziel", type=Path)
    build(parser.parse_args(argv).ziel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
