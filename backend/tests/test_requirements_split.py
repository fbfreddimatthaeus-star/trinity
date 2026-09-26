"""Kern und optionale Pakete getrennt (STATUS.md B5, 2026-09-26): die ~2 GB rund um PyTorch
dürfen nicht versehentlich zurück in den Kern wandern, und install.bat muss beide Wege kennen."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPTIONAL_ONLY = {"torch", "torchaudio", "torchcodec", "coqui-tts", "transformers", "diffusers", "accelerate",
                 "safetensors", "chromadb", "sentence-transformers", "watchdog", "opencv-python"}


def packages(path: Path) -> set[str]:
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            names.add(re.split(r"[<>=!~\[ ]", line, maxsplit=1)[0].lower())
    return names


def test_core_has_no_pytorch_packages_and_optional_has_all_of_them():
    core = packages(ROOT / "backend" / "requirements.txt")
    optional = packages(ROOT / "backend" / "requirements-optional.txt")
    assert not core & OPTIONAL_ONLY, core & OPTIONAL_ONLY
    assert OPTIONAL_ONLY <= optional
    assert not core & optional                                    # kein Paket in beiden Listen
    assert {"faster-whisper", "pyttsx3", "websockets", "fastapi", "psutil", "pytest"} <= core


def test_the_version_pins_that_prevent_real_conflicts_moved_along():
    text = (ROOT / "backend" / "requirements-optional.txt").read_text(encoding="utf-8")
    assert "transformers>=4.57,<5.0" in text and "diffusers==0.31.0" in text and "sentence-transformers>=3.0,<4.0" in text


def test_install_bat_knows_full_core_and_asks_with_a_safe_default():
    bat = (ROOT / "install.bat").read_bytes().decode("ascii")
    assert 'if /i "%~1"=="/full" set "OPTIONAL=yes"' in bat and 'if /i "%~1"=="/core" set "OPTIONAL=no"' in bat
    assert 'choice /C JN /T 30 /D N /M "  Jetzt mitinstallieren"' in bat
    assert 'if errorlevel 2 (set "OPTIONAL=no") else (set "OPTIONAL=yes")' in bat
    assert "-m pip install -r backend\\requirements-optional.txt" in bat
    # die Frage kommt NACH dem Kern: scheitert der Kern, wird nie nach Optionalem gefragt
    assert bat.index("-m pip install -r backend\\requirements.txt") < bat.index('if "%OPTIONAL%"=="ask" (')
