"""Die .bat-Dateien sind der erste Kontakt eines Testers mit Trinity — ein kaputtes Zeichen darin
merkt kein Python-Test, sondern erst der Tester.

Anlass (Abschluss-Review der Beta-Vorbereitung): in start-trinity.bat stand statt
`System32\\timeout.exe` ein TAB-Zeichen (`System32<TAB>imeout.exe`) — beim Schreiben der Datei
war `\\t` zum Tabulator geworden. Windows fand `timeout.exe` nie: das Backend bekam keinen
Vorsprung, die Konsole zeigte zweimal "Das System kann den angegebenen Pfad nicht finden", und
kein Test schlug an.
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BATCH_FILES = ("install.bat", "start-trinity.bat", "start-trinity-backend.bat", "diagnose.bat")


@pytest.mark.parametrize("name", BATCH_FILES)
def test_batch_file_has_no_stray_control_characters(name):
    data = (ROOT / name).read_bytes()
    forbidden = [c for c in set(data) if c < 32 and c not in (10, 13)]
    assert forbidden == [], f"{name} enthält Steuerzeichen {sorted(forbidden)} (Tab? Backspace?)"


@pytest.mark.parametrize("name", BATCH_FILES)
def test_batch_file_uses_crlf_line_endings_throughout(name):
    """cmd.exe parst LF-Dateien fehlerhaft (Labels/Klammerblöcke) — siehe .gitattributes."""
    data = (ROOT / name).read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") > 0


def test_start_script_calls_the_system32_timeout_by_its_full_path():
    text = (ROOT / "start-trinity.bat").read_text(encoding="utf-8", errors="replace")
    calls = [line.strip() for line in text.splitlines() if "timeout.exe" in line and not line.strip().lower().startswith("rem")]
    assert len(calls) == 2, calls
    for call in calls:
        assert call.startswith('"%SystemRoot%\\System32\\timeout.exe"'), call


def test_gitattributes_forces_crlf_for_batch_files():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.bat text eol=crlf" in text
