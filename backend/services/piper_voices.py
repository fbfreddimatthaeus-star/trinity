"""Piper-Stimmen für deutsche Antworten (Anhang D.7, Nutzer-Entscheidung 2026-11-09: Piper wird Standard).

Die Stimmen kommen als Archiv aus den Releases von k2-fsa/sherpa-onnx (ONNX-Modell, Token-Liste, eSpeak-NG-Daten) nach
`.tts_models/piper/<id>/` (nicht in Git). Geladen wird nur bei der Installation oder auf Knopfdruck im Setup, jedes Archiv
wird gegen einen festen SHA-256 geprüft und nur innerhalb des Zielordners entpackt.

    venv\\Scripts\\python.exe -m backend.services.piper_voices de_DE-kerstin-low     (lädt eine Stimme, für install.bat)

Lizenzen: Stimmen CC0 (Thorsten-Voice, kerstin), sherpa-onnx Apache-2.0, eSpeak NG GPL-3.0 (siehe THIRD_PARTY_NOTICES).
"""
from __future__ import annotations

import hashlib
import logging
import shutil
import sys
import tarfile
from pathlib import Path

import requests

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = PROJECT_ROOT / ".tts_models" / "piper"
RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-{id}.tar.bz2"
DEFAULT_VOICE = "de_DE-kerstin-low"
VOICES = {
    "de_DE-kerstin-low": {"label": "Kerstin (weiblich)", "gender": "female", "size_mb": 67,
                          "sha256": "4bfe121d5f690a3b87acecd7ae1e70b48f4589ce6ae9f45a1809e6eb19fad97b"},
    "de_DE-thorsten-medium": {"label": "Thorsten (männlich)", "gender": "male", "size_mb": 67,
                              "sha256": "50487d9c95fdf2191f31d2588569381063ba1591dcd4c7d4bdd30f12b2191714"},
}


def folder(voice: str) -> Path:
    return MODEL_DIR / voice


def files(voice: str) -> dict[str, Path]:
    base = folder(voice)
    return {"model": base / f"{voice}.onnx", "tokens": base / "tokens.txt", "data_dir": base / "espeak-ng-data"}


def installed(voice: str) -> bool:
    return voice in VOICES and all(path.exists() for path in files(voice).values())


def catalog() -> list[dict]:
    return [{"id": key, "label": v["label"], "gender": v["gender"], "size_mb": v["size_mb"], "installed": installed(key)}
            for key, v in VOICES.items()]


def _extract(archive: Path, voice: str) -> None:
    """Nur `vits-piper-<id>/…` und nur reguläre Dateien/Ordner — nichts außerhalb des Zielordners."""
    prefix = f"vits-piper-{voice}/"
    target = folder(voice)
    staging = target.with_name(target.name + ".neu")
    shutil.rmtree(staging, ignore_errors=True)
    with tarfile.open(archive, "r:bz2") as tar:
        for member in tar.getmembers():
            if not member.name.startswith(prefix) or not (member.isfile() or member.isdir()):
                continue
            relative = Path(member.name[len(prefix):])
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"unsicherer Pfad im Archiv: {member.name}")
            if member.isdir() or not relative.parts:
                (staging / relative).mkdir(parents=True, exist_ok=True)
                continue
            (staging / relative).parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as source, open(staging / relative, "wb") as dest:
                shutil.copyfileobj(source, dest)
    shutil.rmtree(target, ignore_errors=True)
    staging.replace(target)


def download(voice: str, progress=lambda fraction: None, get=requests.get) -> tuple[bool, str]:
    """Lädt eine Stimme. Gibt (ok, Meldung) zurück, nie eine Ausnahme (Regel 4)."""
    if voice not in VOICES:
        return False, "Diese Stimme kennt Trinity nicht."
    if installed(voice):
        return True, f"{VOICES[voice]['label']} ist schon da."
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    archive = MODEL_DIR / f"{voice}.tar.bz2.part"
    try:
        digest = hashlib.sha256()
        with get(RELEASE.format(id=voice), stream=True, timeout=(10, 60)) as response:
            response.raise_for_status()
            total = int(response.headers.get("content-length") or 0)
            done, shown = 0, -1
            with open(archive, "wb") as handle:
                for chunk in response.iter_content(chunk_size=1 << 20):
                    handle.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    percent = int(done * 100 / total) if total else 0
                    if percent != shown:
                        shown = percent
                        progress(percent / 100)
        if digest.hexdigest() != VOICES[voice]["sha256"]:
            return False, "Die geladene Stimme ist beschädigt oder verändert — ich habe sie verworfen. Versuch es noch einmal."
        _extract(archive, voice)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Piper-Stimme %s: Laden fehlgeschlagen: %s", voice, exc)
        return False, "Die Stimme ließ sich nicht laden. Prüfe die Internetverbindung und versuch es noch einmal."
    finally:
        archive.unlink(missing_ok=True)
    return (True, f"{VOICES[voice]['label']} ist geladen.") if installed(voice) else (
        False, "Die Stimme ist unvollständig — bitte noch einmal laden.")


if __name__ == "__main__":
    wanted = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_VOICE
    ok, message = download(wanted, lambda f: print(f"\r   {int(f * 100):3d} %", end="", flush=True))
    print()
    print(f"   {message}")
    sys.exit(0 if ok else 1)
