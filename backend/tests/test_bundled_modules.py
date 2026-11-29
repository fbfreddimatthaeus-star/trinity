"""Gebündelte Module mit signiertem Index (Marketplace Schritt 4c, ADR 0005 §9): `modules/` wirkt ohne Freigabe,
nur was zum signierten index.json passt, wird geladen; alles andere ist „defekt“ und der Start läuft weiter.
Wegwerf-Schlüssel in tmp — der echte Update-Schlüssel wird nie berührt."""
from __future__ import annotations

import base64
import json
import shutil
from datetime import datetime

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.services import config, extensions, git_tools, health, self_optimize, updater
from backend.tests.test_module_manager import manager, write_theme, write_v1
from tools import make_setup

NOW = datetime(2026, 11, 29, 9, 0, 0)


def _pem(key, private):
    if private:
        return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption())
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """tmp-Ordner für lokale und gebündelte Module, Wegwerf-Schlüsselpaar als öffentlicher Schlüssel des Programms."""
    local, bundled = tmp_path / "extensions", tmp_path / "modules"
    local.mkdir()
    bundled.mkdir()
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", local)
    monkeypatch.setattr(extensions, "BUNDLED_DIR", bundled)
    key = Ed25519PrivateKey.generate()
    (tmp_path / "key.pem").write_bytes(_pem(key, True))
    (tmp_path / "pub.pem").write_bytes(_pem(key, False))
    monkeypatch.setattr(updater, "PUBLIC_KEY", tmp_path / "pub.pem")
    monkeypatch.setattr(git_tools, "is_setup_install", lambda *a, **k: False)
    return {"local": local, "bundled": bundled, "key": tmp_path / "key.pem", "tmp": tmp_path}


def sign(env):
    return make_setup.write_module_index(env["bundled"], key_path=env["key"])


def items(mgr):
    return {i["id"]: i for i in mgr.info()["items"]}


def test_unsigned_dev_checkout_loads_with_hint(env):
    write_theme(env["bundled"], "trinity.theme.blau")
    mgr = manager()
    item = items(mgr)["trinity.theme.blau"]
    assert (item["status"], item["bundled"], item["unsigned"]) == ("active", True, True)
    assert mgr.theme_vars() == {} and mgr.theme_snapshot()["tokens"]["bg"] == "#101418"   # wirkt ohne Freigabe, über appearance.theme (5a)
    assert mgr.bundled_report() == {"state": "unsigned", "reason": "unsigniert (Entwicklung)", "broken": [],
                                    "count": 1}


def test_signed_index_round_trip_and_active_without_approval(env):
    write_theme(env["bundled"], "trinity.theme.blau")
    index = sign(env)
    data = json.loads(index.read_bytes())
    assert list(data) == ["trinity.theme.blau"] and data["trinity.theme.blau"]["version"] == "1.0.0"
    sig = (env["bundled"] / "index.json.sig").read_text(encoding="ascii")
    assert updater.verify_bytes(index.read_bytes(), sig, updater.PUBLIC_KEY)
    item = items(manager())["trinity.theme.blau"]
    assert (item["status"], item["bundled"], item["unsigned"]) == ("active", True, False)
    assert manager().bundled_report()["state"] == "signed"
    assert config.get(manager().settings, "extensions.active", []) == []    # keine Freigabe geschrieben


def _break_signature(env):
    other = Ed25519PrivateKey.generate()
    raw = (env["bundled"] / "index.json").read_bytes()
    (env["bundled"] / "index.json.sig").write_text(base64.b64encode(other.sign(raw)).decode("ascii"), "ascii")


def _tamper_manifest(env):
    path = env["bundled"] / "trinity.theme.blau" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, "description": "anders"}), encoding="utf-8")


def _bump_version(env):
    path = env["bundled"] / "trinity.theme.blau" / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, "version": "9.0.0"}), encoding="utf-8")


def _tamper_payload(env):
    (env["bundled"] / "trinity.theme.blau" / "data.json").write_text('{"bg": "#000000"}', encoding="utf-8")


def _remove_folder(env):
    shutil.rmtree(env["bundled"] / "trinity.theme.blau")


def _garbage_index(env):
    raw = b"[1, 2]\n"
    key = serialization.load_pem_private_key(env["key"].read_bytes(), password=None)
    (env["bundled"] / "index.json").write_bytes(raw)
    (env["bundled"] / "index.json.sig").write_text(base64.b64encode(key.sign(raw)).decode("ascii"), "ascii")


@pytest.mark.parametrize("damage, reason", [
    (_break_signature, "Signatur der mitgelieferten Module ist ungültig"),
    (_tamper_manifest, "Prüfsumme passt nicht zum signierten Index"),
    (_bump_version, "Version passt nicht zum signierten Index (1.0.0)"),
    (_tamper_payload, "Prüfsumme von data.json passt nicht"),
    (_remove_folder, "Modulordner fehlt (steht im signierten Index)"),
    (_garbage_index, "index.json der mitgelieferten Module ist ungültig"),
])
def test_damaged_bundle_is_broken_and_never_loaded(env, damage, reason):
    write_theme(env["bundled"], "trinity.theme.blau")
    sign(env)
    damage(env)
    mgr = manager()
    item = items(mgr)["trinity.theme.blau"]
    assert item["status"] == "broken" and reason in item["reason"]
    assert "--bg" not in mgr.theme_vars()               # nie geladen
    report = mgr.bundled_report()
    assert report["state"] == "broken" and reason in report["reason"]
    view = health.modules(report, NOW)
    assert view["level"] == health.WARNING and "defekt" in view["value"]


def test_module_missing_from_index_is_broken_others_keep_working(env):
    write_theme(env["bundled"], "trinity.theme.blau")
    sign(env)
    write_theme(env["bundled"], "trinity.theme.rot")
    mgr = manager()
    found = items(mgr)
    assert found["trinity.theme.rot"]["status"] == "broken"
    assert "steht nicht im signierten Index" in found["trinity.theme.rot"]["reason"]
    assert found["trinity.theme.blau"]["status"] == "active"
    assert mgr.bundled_report()["broken"] == ["Modul trinity.theme.rot"]


def test_setup_install_without_signature_is_broken(env, monkeypatch):
    write_theme(env["bundled"], "trinity.theme.blau")
    monkeypatch.setattr(git_tools, "is_setup_install", lambda *a, **k: True)
    item = items(manager())["trinity.theme.blau"]
    assert item["status"] == "broken" and "index.json.sig" in item["reason"]


@pytest.mark.parametrize("write, reason", [
    (lambda base: write_v1(base, "blau", "theme", {"vars": {"--bg": "#101418"}}, ["ui.theme"]),
     "Mitgelieferte Module brauchen Manifest v2"),
    (lambda base: write_theme(base, "acme.theme.blau"), "Mitgelieferte Module kommen nur vom Publisher „trinity“"),
])
def test_bundled_needs_v2_and_trinity_publisher(env, write, reason):
    write(env["bundled"])
    (only,) = manager().info()["items"]
    assert only["status"] == "broken" and reason in only["reason"]
    with pytest.raises(SystemExit):                     # das Setup baut so ein Modul gar nicht erst ein
        sign(env)
    assert not (env["bundled"] / "index.json").exists()


def test_local_module_cannot_claim_trinity_publisher(env):
    write_theme(env["local"], "trinity.theme.falsch")
    (only,) = manager().info()["items"]
    assert only["status"] == "invalid" and not only["bundled"]


def test_bundled_switch_off_and_on_without_approval(env):
    write_theme(env["bundled"], "trinity.theme.blau")
    sign(env)
    mgr = manager()
    ok, message = mgr.deactivate("trinity.theme.blau")
    assert ok and message.startswith("Erweiterung ausgeschaltet.")
    assert config.get(mgr.settings, "extensions.bundled_off") == ["trinity.theme.blau"]
    assert items(mgr)["trinity.theme.blau"]["status"] == "off" and "--bg" not in mgr.theme_vars()
    assert mgr.deactivate("trinity.theme.blau") == (True, "Die Erweiterung war schon aus.")
    fingerprint = next(e for e in mgr.scan() if e.id == "trinity.theme.blau").fingerprint
    ok, _ = mgr.activate("trinity.theme.blau", fingerprint)
    assert ok and config.get(mgr.settings, "extensions.bundled_off") == []
    assert config.get(mgr.settings, "extensions.active") == []           # nie eine Freigabe wie bei lokalen
    assert items(mgr)["trinity.theme.blau"]["status"] == "active"
    saved = json.loads(config.SETTINGS_PATH.read_text(encoding="utf-8"))   # Sandkasten-Datei aus conftest
    assert saved["extensions"]["bundled_off"] == []


def test_bundled_module_cannot_be_deleted(env):
    write_theme(env["bundled"], "trinity.theme.blau")
    assert manager().delete("trinity.theme.blau") == (False, "Mitgelieferte Module lassen sich nur abschalten.")
    assert (env["bundled"] / "trinity.theme.blau" / "manifest.json").exists()


def test_health_modules_states():
    assert health.modules({"state": "signed", "count": 2}, NOW)["level"] == health.OK
    unsigned = health.modules({"state": "unsigned", "count": 1, "reason": "x"}, NOW)
    assert unsigned["level"] == health.INFO and "unsigniert" in unsigned["value"]
    assert health.modules({"state": "none", "count": 0}, NOW)["value"] == "Keine mitgelieferten Module"


def test_self_dev_never_writes_bundled_modules():
    ok, reason = self_optimize._validate_target_file("modules/trinity.theme.blau/manifest.json")
    assert not ok and "backend/" in reason
