"""Portable-Instanz (Zieldatei 7.1 Kriterium 10, 4.4; Nutzer-Entscheidung 2026-11-07: eigenes Python + Electron,
Passphrase bei jedem Start). Verschlüsselter Schlüsselspeicher, Start mit Passphrase, relative Pfade, Build."""
from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend import run_supervised
from backend.services import config, keystore, portable

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import make_portable  # noqa: E402

PHRASE = "richtig-lang-genug"


@pytest.fixture
def store(tmp_path, monkeypatch):
    """Ein PassphraseStore statt der Attrappe — wie in einer Portable-Instanz."""
    passphrase_store = keystore.PassphraseStore(tmp_path / "keys.enc")
    monkeypatch.setattr(keystore, "_backend", passphrase_store)
    monkeypatch.setattr(keystore, "_unresolved", set())
    return passphrase_store


def test_store_is_created_with_the_first_passphrase_and_never_holds_plaintext(store):
    assert store.locked and not store.exists() and store.get("x") is None and store.set("x", "y") is False
    assert store.unlock(PHRASE) and store.exists()
    assert store.set("Trinity/api_providers.groq.api_key", "gsk_geheim_123")
    raw = store.path.read_text(encoding="utf-8")
    assert "gsk_geheim" not in raw and PHRASE not in raw and json.loads(raw)["kdf"] == "scrypt"

    again = keystore.PassphraseStore(store.path)
    assert again.unlock("falsch-aber-lang") is False and again.locked
    assert again.unlock(PHRASE) and again.get("Trinity/api_providers.groq.api_key") == "gsk_geheim_123"
    assert again.delete("Trinity/api_providers.groq.api_key") and again.get("Trinity/api_providers.groq.api_key") is None


def test_a_broken_store_file_stays_locked_without_exception(store):
    store.path.write_text("kein json", encoding="utf-8")
    assert store.unlock(PHRASE) is False and store.locked


def test_locked_store_keeps_the_reference_instead_of_deleting_the_key(store):
    store.unlock(PHRASE)
    store.set("Trinity/api_providers.groq.api_key", "gsk_geheim_123")
    locked = keystore.PassphraseStore(store.path)
    keystore._backend = locked                                     # monkeypatch setzt am Ende zurück
    settings = keystore.resolve({"api_providers": {"groq": {"api_key": keystore.REF}}})
    assert settings["api_providers"]["groq"]["api_key"] == "" and keystore.needs_passphrase()
    data, stored = keystore.extract(settings, persist=True)
    assert stored == 0 and data["api_providers"]["groq"]["api_key"] == keystore.REF
    assert keystore.unlock(PHRASE) and locked.get("Trinity/api_providers.groq.api_key") == "gsk_geheim_123"


def test_locked_store_never_writes_a_new_secret_in_plaintext(store):
    """Security-Review 2026-11-07: gesperrt (Passphrase übersprungen oder noch kein Speicher) darf kein neues Geheimnis
    — etwa ein frisch erzeugtes Connect-Token — im Klartext auf dem Stick landen."""
    fresh = {"trinity_connect_master_token": "neu-erzeugt-123", "telegram": {"bot_token": "1:AAvonhand"}}
    data, stored = keystore.extract(fresh, persist=True, on_disk={"telegram": {"bot_token": "1:AAvonhand"}})
    assert stored == 0 and data["trinity_connect_master_token"] == ""
    assert data["telegram"]["bot_token"] == "1:AAvonhand"          # stand schon so in der Datei: nicht verlieren

    keystore._unresolved.add("trinity_connect_master_token")         # gesperrt gelesener Verweis + neues Token
    data, _ = keystore.extract(fresh, persist=True, on_disk={})
    assert data["trinity_connect_master_token"] == keystore.REF


def test_start_asks_up_to_three_times_and_empty_means_without_keys(store, capsys):
    assert keystore.ask_passphrase(ask=lambda _: pytest.fail("ohne Speicher keine Frage")) == ""
    store.unlock(PHRASE)
    keystore._backend = keystore.PassphraseStore(store.path)
    answers = iter(["falsch-1-lang", "falsch-2-lang", PHRASE])
    assert keystore.ask_passphrase(ask=lambda _: next(answers)) == PHRASE and not keystore.needs_passphrase()

    keystore._backend = keystore.PassphraseStore(store.path)
    assert keystore.ask_passphrase(ask=lambda _: "") == "" and keystore.needs_passphrase()
    assert keystore.ask_passphrase(ask=lambda _: "immer-falsch-x") == "" and keystore.needs_passphrase()
    assert "ohne Cloud-Schlüssel" in capsys.readouterr().out

    def no_console(_):
        raise EOFError
    assert keystore.ask_passphrase(ask=no_console) == ""


def test_backend_child_reads_the_passphrase_from_stdin(store):
    store.unlock(PHRASE)
    keystore._backend = keystore.PassphraseStore(store.path)
    assert keystore.unlock_from_stdin(io.StringIO("\n")) is False and keystore.needs_passphrase()
    assert keystore.unlock_from_stdin(io.StringIO(PHRASE + "\r\n")) is True and not keystore.needs_passphrase()


def test_supervisor_pipes_the_passphrase_never_via_environment_or_arguments(monkeypatch):
    seen = {}

    class FakeChild:
        def __init__(self, command, cwd, env, stdin, text, encoding):
            seen.update(command=command, env=env)
            self.stdin = io.StringIO()
            self.stdin.close = lambda: seen.setdefault("written", self.stdin.getvalue())

        def wait(self):
            return 0

    monkeypatch.setattr(run_supervised.subprocess, "Popen", FakeChild)
    assert run_supervised._run_backend({"PATH": "x"}, PHRASE) == 0
    assert seen["written"] == PHRASE + "\n" and seen["env"]["TRINITY_PASSPHRASE_STDIN"] == "1"
    assert PHRASE not in json.dumps(seen["command"]) and PHRASE not in json.dumps(seen["env"])
    assert run_supervised._portable_passphrase() is None              # Attrappe = installierte Instanz: keine Frage


def test_portable_set_stores_encrypted_and_writes_only_the_reference(store, monkeypatch):
    config.update_settings({"setup": {"operating_mode": "mixed"}, "api_providers": {"groq": {"enabled": False}}})
    mismatch = iter([PHRASE, "anders-als-vorher"])
    assert keystore.portable_set("api_providers.groq.api_key", ask=lambda _: next(mismatch))[0] is False
    assert not store.exists()

    answers = iter([PHRASE, PHRASE, " gsk_geheim_123 "])
    ok, message = keystore.portable_set("api_providers.groq.api_key", ask=lambda _: next(answers))
    assert ok, message
    saved = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))
    assert saved["api_providers"]["groq"] == {**saved["api_providers"]["groq"], "api_key": keystore.REF, "enabled": True}
    assert "gsk_geheim" not in config.SETTINGS_PATH.read_text(encoding="utf-8")
    assert keystore.PassphraseStore(store.path).unlock(PHRASE)

    short = iter(["kurz"])
    assert keystore.portable_set("telegram.bot_token", ask=lambda _: next(short))[0] is False


def test_portable_set_refuses_an_installed_instance():
    assert keystore.portable_set("telegram.bot_token", ask=lambda _: pytest.fail("keine Frage"))[0] is False


def test_vault_path_is_relative_in_the_file_and_absolute_in_the_program(tmp_path, monkeypatch):
    monkeypatch.setattr(portable, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(portable, "is_portable", lambda: True)
    monkeypatch.setattr(config, "_is_real_settings_file", lambda: True)
    config.SETTINGS_PATH.write_text(json.dumps({"memory": {"vault_path": "vault"}}), encoding="utf-8")
    loaded = config.load_settings()
    assert loaded["memory"]["vault_path"] == str(tmp_path / "vault")
    assert config.save_settings(loaded)
    assert json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))["memory"]["vault_path"] == "vault"
    outside = str(tmp_path.parent / "anderswo")
    assert config.update_settings({"memory": {"vault_path": outside}})
    assert json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))["memory"]["vault_path"] == outside
    assert portable.relative_if_inside(str(tmp_path)) == str(tmp_path)        # der Instanzordner selbst bleibt absolut


def test_installed_instance_keeps_absolute_paths(tmp_path):
    config.SETTINGS_PATH.write_text(json.dumps({"memory": {"vault_path": "vault"}}), encoding="utf-8")
    assert config.load_settings()["memory"]["vault_path"] == "vault"            # nicht portable: unverändert


def test_make_portable_refuses_unsafe_targets(tmp_path):
    (tmp_path / "voll.txt").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit, match="nicht leer"):
        make_portable.build(tmp_path, log=lambda _: None)
    with pytest.raises(SystemExit, match="im Trinity-Ordner"):
        make_portable.build(ROOT / "portable-test", log=lambda _: None)
    assert not (ROOT / "portable-test").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="nur unter Windows")
def test_make_portable_copies_beyond_the_260_character_limit(tmp_path):
    """Probelauf 2026-11-07: tiefe Paketordner unter einem längeren Zielpfad scheiterten mit WinError 206."""
    assert make_portable._long(Path(r"C:\ziel")) == "\\\\?\\C:\\ziel"
    assert make_portable._long(Path("\\\\?\\C:\\ziel")) == "\\\\?\\C:\\ziel"
    deep = tmp_path / "quelle" / ("a" * 35) / ("b" * 35) / ("c" * 35)
    deep.mkdir(parents=True)
    (deep / "datei.txt").write_text("x", encoding="utf-8")
    make_portable.shutil.copytree(tmp_path / "quelle", make_portable._long(tmp_path / ("z" * 80) / "kopie"))
    copied = tmp_path / ("z" * 80) / "kopie" / deep.relative_to(tmp_path / "quelle") / "datei.txt"
    assert len(str(copied)) > 260 and Path(make_portable._long(copied)).read_text(encoding="utf-8") == "x"
    make_portable.shutil.rmtree(make_portable._long(tmp_path / ("z" * 80)))      # tmp_path-Aufräumen kennt das Präfix nicht


def test_make_portable_settings_use_the_instance_vault_and_carry_no_secret(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.example.json").write_bytes((ROOT / "config" / "settings.example.json").read_bytes())
    make_portable._write_settings(tmp_path)
    settings = json.loads((tmp_path / "config" / "settings.json").read_text(encoding="utf-8"))
    assert settings["memory"]["vault_path"] == "vault" and settings["memory"]["auto_create_vault"] is True
    assert (tmp_path / "portable.flag").exists()
    assert keystore.plaintext_paths(settings) == []


def test_git_archive_ships_no_user_data():
    listed = subprocess.run(["git", "archive", "--format=tar", "HEAD", "--", "config"], cwd=ROOT, capture_output=True,
                            check=True).stdout
    for private in (b"config/settings.json\x00", b"config/keys.enc", b"config/ws_token", b"connected_devices.json\x00"):
        assert private not in listed


def test_start_scripts_use_the_bundled_python_in_a_portable_instance():
    backend_bat = (ROOT / "start-trinity-backend.bat").read_text(encoding="ascii")
    assert 'if exist "portable.flag" if exist "python\\python.exe" goto portable' in backend_bat
    assert '"%~dp0python\\python.exe" -m backend.run_supervised' in backend_bat
    start = (ROOT / "start-portable.bat").read_text(encoding="ascii")
    assert "electron\\node_modules\\electron\\dist\\electron.exe" in start and "npm" not in start
    keys = (ROOT / "portable-keys.bat").read_text(encoding="ascii")
    assert "keystore portable-set" in keys and "set /p \"KEY" not in keys    # Schlüssel nie über set /p (sichtbar)
