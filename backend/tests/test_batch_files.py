"""Die .bat-Dateien sind der erste Kontakt eines Testers mit Trinity — ein kaputtes Zeichen darin
merkt kein Python-Test, sondern erst der Tester.

Anlass (Abschluss-Review der Beta-Vorbereitung): in start-trinity.bat stand statt
`System32\\timeout.exe` ein TAB-Zeichen (`System32<TAB>imeout.exe`) — beim Schreiben der Datei
war `\\t` zum Tabulator geworden. Windows fand `timeout.exe` nie: das Backend bekam keinen
Vorsprung, die Konsole zeigte zweimal "Das System kann den angegebenen Pfad nicht finden", und
kein Test schlug an.
"""
from __future__ import annotations

import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BATCH_FILES = ("install.bat", "start-trinity.bat", "start-trinity-backend.bat", "diagnose.bat", "uninstall.bat",
               "update.bat", "make_portable.bat", "start-portable.bat", "portable-keys.bat")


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


# ---- 2026-11-07 (Zieldatei 7.1 Kriterium 7): Deinstallation und Update ----
def test_update_never_overwrites_local_changes_and_only_fast_forwards():
    text = (ROOT / "update.bat").read_text(encoding="ascii")
    assert "git status --porcelain --untracked-files^=no" in text            # eigene Änderungen -> Abbruch
    assert "git rev-list --count @{u}..HEAD" in text                         # eigene Commits -> Abbruch
    assert "git pull --ff-only" in text
    for forbidden in ("reset --hard", "git push", "--force", "checkout --", "clean -"):
        assert forbidden not in text, forbidden
    assert ":8765" in text                                                   # läuft Trinity, wird nichts getauscht


def test_uninstall_asks_for_every_kind_of_user_data():
    text = (ROOT / "uninstall.bat").read_text(encoding="ascii")
    for question in ("call :ask KEYS", "call :ask SETTINGS", "call :ask EXT", "call :ask DATA", "call :ask VAULTDEL"):
        assert question in text, question
    assert '"venv\\Scripts\\python.exe" -m backend.services.keystore purge' in text
    assert "set \"%~1=0\"" in text                                          # Vorgabe ist immer Nein


def _trinity_running() -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", 8765)) == 0


@pytest.mark.skipif(sys.platform != "win32", reason="nur unter Windows")
def test_uninstall_removes_program_parts_and_keeps_user_data_by_default(tmp_path):
    if _trinity_running():
        pytest.skip("Trinity läuft — das Skript bricht dann absichtlich ab")
    vault = tmp_path / "vault"
    for folder in ("venv/Lib", "electron/node_modules/x", ".tts_models", "extensions/blau", "logs", "memory", vault):
        Path(tmp_path, folder).mkdir(parents=True, exist_ok=True)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.json").write_text(
        '{"memory": {"vault_path": "%s"}}' % str(vault).replace("\\", "\\\\"), encoding="utf-8")
    shutil.copy(ROOT / "uninstall.bat", tmp_path / "uninstall.bat")
    # Programmteile: ja; Schlüssel, Einstellungen, Erweiterungen, Daten, Vault: Enter (= Nein)
    result = subprocess.run(["cmd", "/c", str(tmp_path / "uninstall.bat")], input="j\n\n\n\n\n\n", text=True,
                            capture_output=True, timeout=60, cwd=tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "venv").exists() and not (tmp_path / "electron" / "node_modules").exists()
    assert not (tmp_path / ".tts_models").exists()
    for kept in ("config/settings.json", "extensions/blau", "logs", "memory"):
        assert (tmp_path / kept).exists(), kept
    assert vault.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="nur unter Windows")
def test_uninstall_without_yes_changes_nothing(tmp_path):
    if _trinity_running():
        pytest.skip("Trinity läuft")
    (tmp_path / "venv").mkdir()
    shutil.copy(ROOT / "uninstall.bat", tmp_path / "uninstall.bat")
    result = subprocess.run(["cmd", "/c", str(tmp_path / "uninstall.bat")], input="\n", text=True,
                            capture_output=True, timeout=60, cwd=tmp_path)
    assert "Abgebrochen" in result.stdout and (tmp_path / "venv").exists()
