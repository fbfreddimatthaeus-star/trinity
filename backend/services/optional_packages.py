"""Optionale Pakete der Setup-Installation (Nutzer-Entscheidung 2026-11-11: Seite im Setup, nur kommerziell nutzbare).

Das Setup bringt den Kern mit; diese Funktionen lädt es nur, wenn der Kunde sie im Setup anhakt (tools/setup/trinity.iss,
Aufgaben „Optionale Pakete“). Nachholen: das Setup erneut ausführen und das Häkchen setzen.

- `kokoro`: natürlichere englische Stimme (kokoro-onnx, Apache-2.0; Modell Kokoro-82M v1.0, Apache-2.0), ca. 350 MB.
- `video`: Video-Analyse über Einzelbilder (OpenCV, Apache-2.0), ca. 100 MB.

Nicht angeboten (Lizenz nur eingeschränkt kommerziell): XTTS (CPML) und die Bild-Generierung mit sd-turbo.
Pakete kommen über pip in das mitgelieferte Python, auf die getesteten Versionen festgelegt (constraints.txt aus
tools/make_setup.py); Modelldateien nur von GitHub mit fester SHA-256.

Aufruf: python -m backend.services.optional_packages install kokoro video
"""
from __future__ import annotations

import hashlib
import logging
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

logger = logging.getLogger("trinity.optional_packages")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONSTRAINTS = PROJECT_ROOT / "tools" / "setup" / "constraints.txt"
DOWNLOAD_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
_KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
GROUPS = {
    "kokoro": {
        "label": "Englische kokoro-Stimme",
        "packages": ["kokoro-onnx>=0.6.1"],
        "files": [
            (".tts_models/kokoro/kokoro-v1.0.onnx", _KOKORO + "kokoro-v1.0.onnx", 325532387,
             "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
            (".tts_models/kokoro/voices-v1.0.bin", _KOKORO + "voices-v1.0.bin", 28214398,
             "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
        ],
    },
    "video": {"label": "Video-Analyse", "packages": ["opencv-python>=4.9.0"], "files": []},
}


def pip_command(packages: list[str], constraints: Path = CONSTRAINTS) -> list[str]:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
           "--no-input", *packages]
    return cmd + (["-c", str(constraints)] if constraints.exists() else [])


def fetch_file(rel: str, url: str, size: int, sha256: str, root: Path = PROJECT_ROOT, get=requests.get) -> None:
    target = root / rel
    if target.exists() and target.stat().st_size == size and _sha256(target) == sha256:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    digest, done = hashlib.sha256(), 0
    try:
        with get(url, stream=True, timeout=(10, 120)) as response:
            hosts = {urlparse(r.url).hostname for r in [*getattr(response, "history", []), response]}
            if not hosts <= DOWNLOAD_HOSTS:
                raise ValueError(f"unerwartete Download-Adresse für {target.name}")
            response.raise_for_status()
            with open(part, "wb") as handle:
                for chunk in response.iter_content(chunk_size=1 << 20):
                    done += len(chunk)
                    if done > size:
                        raise ValueError(f"{target.name} ist größer als erwartet")
                    handle.write(chunk)
                    digest.update(chunk)
        if done != size or digest.hexdigest() != sha256:
            raise ValueError(f"Prüfsumme von {target.name} stimmt nicht")
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install(names: list[str], run=subprocess.run, get=requests.get, root: Path = PROJECT_ROOT,
            log=print) -> dict[str, str]:
    """Je Gruppe „ok“ oder der Fehler — eine fehlgeschlagene Gruppe hält die anderen nicht auf (Regel 4)."""
    results = {}
    for name in names:
        group = GROUPS.get(name)
        if group is None:
            results[name] = "unbekannt"
            continue
        log(f"{group['label']} …")
        try:
            done = run(pip_command(group["packages"]), cwd=str(root), capture_output=True, text=True, timeout=1800)
            if done.returncode != 0:
                raise RuntimeError((done.stderr or done.stdout or "pip fehlgeschlagen").strip()[-300:])
            for rel, url, size, sha in group["files"]:
                fetch_file(rel, url, size, sha, root=root, get=get)
            results[name] = "ok"
        except (RuntimeError, ValueError, OSError, requests.RequestException, subprocess.SubprocessError) as exc:
            logger.warning("Optionales Paket %s nicht installiert: %s", name, exc)
            results[name] = str(exc)[:300]
        log(f"  {group['label']}: {results[name]}")
    return results


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "install":
        print(f"Aufruf: python -m backend.services.optional_packages install {' '.join(GROUPS)}")
        return 2
    results = install(argv[1:])
    log_file = PROJECT_ROOT / "logs" / "optional_packages.log"
    try:
        log_file.parent.mkdir(exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as handle:
            handle.write(f"{results}\n")
    except OSError:
        pass
    return 0 if all(v == "ok" for v in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
