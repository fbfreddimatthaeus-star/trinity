"""Tests für config.update_settings() und den TRINITY_SETTINGS_PATH-Override
(Beta-Vorbereitung): Flags wie onboarding.completed dürfen nie andere Werte
überschreiben und nie eine unvollständige Datei erzeugen."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.services import config

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def temp_settings(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    example = tmp_path / "settings.example.json"
    monkeypatch.setattr(config, "SETTINGS_PATH", path)
    monkeypatch.setattr(config, "SETTINGS_EXAMPLE_PATH", example)
    return path, example


def test_settings_with_utf8_bom_are_read_correctly(temp_settings):
    """Notepad/PowerShell 5.1 speichern gern "UTF-8 mit BOM" — das darf nicht
    zum stillen Rückfall auf das Example führen."""
    path, example = temp_settings
    example.write_text(json.dumps({"quelle": "example"}), encoding="utf-8")
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"quelle": "meine settings", "umlaut": "äöü"}).encode("utf-8"))
    loaded = config.load_settings()
    assert loaded["quelle"] == "meine settings"
    assert loaded["umlaut"] == "äöü"


def test_update_settings_deep_merges_and_keeps_other_values(temp_settings):
    path, _ = temp_settings
    path.write_text(json.dumps({"a": {"x": 1, "y": 2}, "b": "bleibt"}), encoding="utf-8")

    assert config.update_settings({"a": {"y": 99, "z": 3}, "c": True}) is True

    assert json.loads(path.read_text(encoding="utf-8")) == {"a": {"x": 1, "y": 99, "z": 3}, "b": "bleibt", "c": True}


def test_update_settings_reads_fresh_from_disk_not_a_stale_copy(temp_settings):
    """Der Wizard/das Dashboard können settings.json seit dem Backend-Start
    geändert haben — update_settings() darf diese Änderung nicht überschreiben."""
    path, _ = temp_settings
    path.write_text(json.dumps({"dashboard": {"pin_hash": "neu"}}), encoding="utf-8")
    config.update_settings({"onboarding": {"completed": True}})
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["dashboard"]["pin_hash"] == "neu"
    assert saved["onboarding"]["completed"] is True


def test_update_settings_without_settings_json_starts_from_example(temp_settings):
    """Sonst entstünde eine Datei mit NUR dem Patch, und beim nächsten Start
    wären alle anderen Werte weg (kein Fallback auf das Example mehr)."""
    path, example = temp_settings
    example.write_text(json.dumps({"websocket": {"port": 8765}, "onboarding": {"completed": False}}), encoding="utf-8")
    assert not path.exists()

    config.update_settings({"onboarding": {"completed": True}})

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["websocket"]["port"] == 8765
    assert saved["onboarding"]["completed"] is True


def test_update_settings_returns_false_when_not_writable(temp_settings, monkeypatch):
    path, _ = temp_settings
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(Path, "write_text", lambda *a, **k: (_ for _ in ()).throw(OSError("gesperrt")))
    assert config.update_settings({"x": 1}) is False


def test_settings_path_can_be_overridden_by_environment(tmp_path):
    custom = tmp_path / "meine-settings.json"
    env = {**os.environ, "TRINITY_SETTINGS_PATH": str(custom)}
    out = subprocess.run(
        [sys.executable, "-c", "from backend.services import config; print(config.SETTINGS_PATH)"],
        cwd=str(PROJECT_ROOT), env=env, capture_output=True, text=True, timeout=30, check=True,
    )
    assert out.stdout.strip() == str(custom)


def test_settings_path_defaults_to_project_config_without_override():
    env = {k: v for k, v in os.environ.items() if k != "TRINITY_SETTINGS_PATH"}
    out = subprocess.run(
        [sys.executable, "-c", "from backend.services import config; print(config.SETTINGS_PATH)"],
        cwd=str(PROJECT_ROOT), env=env, capture_output=True, text=True, timeout=30, check=True,
    )
    assert out.stdout.strip() == str(PROJECT_ROOT / "config" / "settings.json")


# ----------------------------------------------------------------------
# Abschluss-Review — settings.json darf nie beschädigt oder mit Beispielwerten überschrieben werden
# ----------------------------------------------------------------------
def test_update_settings_never_overwrites_a_broken_settings_file_with_example_values(temp_settings):
    """Tester bearbeiten settings.json von Hand (siehe Testplan) — ein Tippfehler macht sie ungültig.
    load_settings() fällt dann auf das Example zurück; wer DAS zurückschriebe, vernichtete Key und Vault-Pfad."""
    path, example = temp_settings
    example.write_text(json.dumps({"anthropic": {"api_key": "sk-ant-DEIN-KEY"}, "quelle": "example"}), encoding="utf-8")
    broken = '{"anthropic": {"api_key": "sk-ant-mein-echter-key"},   \n "memory": {"vault_path": "D:/mein-vault"}  ,,}'
    path.write_text(broken, encoding="utf-8")

    assert config.update_settings({"onboarding": {"completed": True}}) is False

    assert path.read_text(encoding="utf-8") == broken          # Byte für Byte unangetastet
    assert not list(path.parent.glob("*.tmp"))


def test_update_settings_refuses_a_file_that_is_valid_json_but_not_an_object(temp_settings):
    path, example = temp_settings
    example.write_text("{}", encoding="utf-8")
    path.write_text('["kein", "objekt"]', encoding="utf-8")
    assert config.update_settings({"a": 1}) is False
    assert path.read_text(encoding="utf-8") == '["kein", "objekt"]'


def test_save_settings_keeps_a_copy_of_an_invalid_file_before_replacing_it(temp_settings):
    path, _ = temp_settings
    path.write_text("{ kaputt", encoding="utf-8")
    assert config.save_settings({"neu": True}) is True
    assert json.loads(path.read_text(encoding="utf-8")) == {"neu": True}
    copies = list(path.parent.glob("settings.json.invalid-*"))
    assert len(copies) == 1 and copies[0].read_text(encoding="utf-8") == "{ kaputt"


def test_save_settings_makes_no_copy_when_the_existing_file_is_fine(temp_settings):
    path, _ = temp_settings
    path.write_text(json.dumps({"alt": 1}), encoding="utf-8")
    config.save_settings({"neu": 2})
    assert not list(path.parent.glob("settings.json.invalid-*"))


def test_a_failing_write_leaves_the_existing_file_intact(temp_settings, monkeypatch):
    """Atomar: scheitert das Ersetzen (Absturz/Stromausfall/gesperrte Datei), bleibt die alte Datei
    vollständig — nicht abgeschnitten oder halb geschrieben."""
    path, _ = temp_settings
    original = json.dumps({"anthropic": {"api_key": "sk-ant-echt"}}, indent=2)
    path.write_text(original, encoding="utf-8")

    def failing_replace(*_args, **_kwargs):
        raise OSError("Datei ist gesperrt")

    monkeypatch.setattr(config.os, "replace", failing_replace)
    assert config.save_settings({"anthropic": {"api_key": "anders"}}) is False
    assert path.read_text(encoding="utf-8") == original
    assert not list(path.parent.glob("*.tmp"))                 # kein Müll zurückgelassen


def test_the_new_content_is_written_to_a_temp_file_first(temp_settings, monkeypatch):
    """Atomar heißt: die Zieldatei enthält bis zum Austausch noch den ALTEN Inhalt — der neue liegt
    vollständig in einer ANDEREN Datei und wird erst dann per os.replace eingesetzt."""
    path, _ = temp_settings
    path.write_text(json.dumps({"alt": 0}), encoding="utf-8")
    seen = {}
    real_replace = config.os.replace

    def spy(src, dst):
        seen["src_is_other_file"] = Path(src) != Path(dst)
        seen["src_text"] = Path(src).read_text(encoding="utf-8")
        seen["target_text_before"] = Path(dst).read_text(encoding="utf-8")
        return real_replace(src, dst)

    monkeypatch.setattr(config.os, "replace", spy)
    config.save_settings({"a": 1})

    assert seen["src_is_other_file"] is True
    assert json.loads(seen["src_text"]) == {"a": 1}                    # der neue Inhalt lag vollständig bereit
    assert json.loads(seen["target_text_before"]) == {"alt": 0}        # die Zieldatei war bis dahin unberührt
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 1}


def test_concurrent_updates_from_many_threads_lose_nothing(temp_settings):
    """Begrüßungs-Flag, Kalibrierung und Dashboard-Login schreiben aus verschiedenen Threads:
    ohne Sperre überschriebe das Lese-Ändern-Schreiben die Änderung des jeweils anderen."""
    import threading

    path, _ = temp_settings
    path.write_text("{}", encoding="utf-8")
    results = []

    def writer(number):
        results.append(config.update_settings({f"schluessel_{number}": number}))

    threads = [threading.Thread(target=writer, args=(n,)) for n in range(30)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert all(results)
    assert sorted(saved) == sorted(f"schluessel_{n}" for n in range(30))
    assert not list(path.parent.glob("*.tmp"))


def test_settings_file_is_invalid_reports_the_three_cases(temp_settings):
    path, _ = temp_settings
    assert config.settings_file_is_invalid() is False           # keine Datei -> nicht "kaputt"
    path.write_text("{ kaputt", encoding="utf-8")
    assert config.settings_file_is_invalid() is True
    path.write_text('["liste"]', encoding="utf-8")
    assert config.settings_file_is_invalid() is True
    path.write_text('{"ok": true}', encoding="utf-8")
    assert config.settings_file_is_invalid() is False
