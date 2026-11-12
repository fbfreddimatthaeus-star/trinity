"""Updates der Setup-Installation über die Update-Adresse (Nutzer-Entscheidung 2026-11-11). Kein echter Download.

Die latest.json signiert hier ein Wegwerf-Schlüssel aus tmp_path; der echte private Schlüssel liegt nie im Repo.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.services import updater

ROOT = Path(__file__).resolve().parents[2]
BASE = "https://updates.example.org/trinity/latest.json"
SETUP_URL = "https://updates.example.org/trinity/Trinity-Setup-2026-11-12.exe"
KEY = Ed25519PrivateKey.generate()


@pytest.fixture
def pub(tmp_path) -> Path:
    path = tmp_path / "update_signing.pub"
    path.write_bytes(KEY.public_key().public_bytes(serialization.Encoding.PEM,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo))
    return path


class FakeResponse:
    def __init__(self, data: bytes, url: str, status_code: int = 200, history=()):
        self.data, self.url, self.status_code, self.history = data, url, status_code, list(history)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        for i in range(0, len(self.data), chunk_size):
            yield self.data[i:i + chunk_size]


def server(files: dict[str, bytes]):
    calls = []

    def get(url, **kw):
        calls.append((url, kw))
        return FakeResponse(files[url], url)
    return get, calls


def install(tmp_path: Path, build: str = "2026-11-11T10:00:00Z") -> Path:
    (tmp_path / "VERSION").write_text(json.dumps({"version": "Beta 11.11.2026 (aaa)", "build": build}), encoding="utf-8")
    return tmp_path


def manifest(setup: bytes, sign: bool = True, **over) -> bytes:
    data = {"version": "Beta 12.11.2026 (bbb)", "build": "2026-11-12T09:00:00Z", "commit": "bbb",
            "file": "Trinity-Setup-2026-11-12.exe", "sha256": hashlib.sha256(setup).hexdigest(), "size": len(setup)}
    data.update(over)
    if sign:
        data["signature"] = base64.b64encode(KEY.sign(updater.canonical(data))).decode("ascii")
    return json.dumps(data).encode("utf-8")


def test_newer_signed_setup_is_found_downloaded_and_verified(tmp_path, pub):
    setup = b"MZ neues setup"
    get, calls = server({BASE: manifest(setup), SETUP_URL: setup})
    settings = {"update": {"url": BASE}}
    info = updater.check(settings, root=install(tmp_path), get=get, public_key=pub)
    assert info["available"] and info["latest"]["version"] == "Beta 12.11.2026 (bbb)" and info["error"] is None
    assert calls[0][1]["allow_redirects"] is False                              # Manifest nie über Umleitungen
    steps = []
    path = updater.download(settings, info["latest"], progress=steps.append, get=get, dest_dir=tmp_path / "dl")
    assert path.read_bytes() == setup and steps[-1] == 100


@pytest.mark.parametrize("case", ["unsigned", "forged", "changed"])
def test_unsigned_or_altered_manifest_is_refused(tmp_path, pub, case):
    setup = b"MZ neues setup"
    body = manifest(setup, sign=case != "unsigned")
    if case == "forged":                                                        # fremder Schlüssel
        data = json.loads(body)
        data["signature"] = base64.b64encode(Ed25519PrivateKey.generate().sign(updater.canonical(data))).decode()
        body = json.dumps(data).encode("utf-8")
    if case == "changed":                                                       # Prüfsumme nachträglich getauscht
        data = json.loads(body)
        data["sha256"] = "1" * 64
        body = json.dumps(data).encode("utf-8")
    get, _calls = server({BASE: body})
    info = updater.check({"update": {"url": BASE}}, root=install(tmp_path), get=get, public_key=pub)
    assert not info["available"] and "signiert" in info["error"]


def test_manifest_redirect_is_refused(tmp_path, pub):
    def get(url, **kw):
        return FakeResponse(b"", url, status_code=302)
    info = updater.check({"update": {"url": BASE}}, root=install(tmp_path), get=get, public_key=pub)
    assert not info["available"] and "leitet um" in info["error"]


def test_same_build_is_current_and_without_address_or_install_nothing_is_fetched(tmp_path, pub):
    get, calls = server({BASE: manifest(b"MZ", build="2026-11-11T10:00:00Z")})
    assert updater.check({"update": {"url": BASE}}, root=install(tmp_path), get=get, public_key=pub)["available"] is False
    calls.clear()
    assert "Keine Update-Adresse" in updater.check({}, root=install(tmp_path), get=get, public_key=pub)["error"]
    assert calls == []
    assert "Entwickler-Ordner" in updater.check({"update": {"url": BASE}}, root=tmp_path / "leer", get=get)["error"]


@pytest.mark.parametrize("case", ["http", "hash", "size", "redirect_http", "http_hop", "bad_file", "too_big"])
def test_nothing_is_installed_when_a_check_fails(tmp_path, pub, case):
    setup = b"MZ neues setup"
    over = {"sha256": "0" * 64} if case == "hash" else {}
    over = {"file": "../../boese.exe"} if case == "bad_file" else over
    over = {"size": 7 * 1024 ** 3} if case == "too_big" else over
    base = "http://updates.example.org/latest.json" if case == "http" else BASE
    files = {base: manifest(setup, **over), SETUP_URL: setup + (b"x" if case == "size" else b"")}
    plain, _calls = server(files)

    def get(url, **kw):
        response = plain(url, **kw)
        if url.endswith(".exe") and case == "redirect_http":
            response.url = "http://cdn.example.org/Trinity-Setup-2026-11-12.exe"
        if url.endswith(".exe") and case == "http_hop":                        # https -> http -> https
            response.history = [FakeResponse(b"", "http://zwischen.example.org/x.exe")]
        return response

    settings = {"update": {"url": base}}
    info = updater.check(settings, root=install(tmp_path), get=get, public_key=pub)
    if case in ("http", "bad_file", "too_big"):
        assert not info["available"] and info["error"]
        return
    with pytest.raises(updater.UpdateError):
        updater.download(settings, info["latest"], get=get, dest_dir=tmp_path / "dl")
    assert not list((tmp_path / "dl").glob("*.exe")) if (tmp_path / "dl").exists() else True


def test_localhost_is_allowed_for_testing_only():
    assert updater._allowed_url("http://127.0.0.1:8123/latest.json")
    assert not updater._allowed_url("http://192.168.1.5/latest.json")
    assert not updater._allowed_url("file:///C:/latest.json")


def test_the_public_key_is_in_the_program_and_no_private_key_is():
    assert updater.PUBLIC_KEY.read_text(encoding="ascii").startswith("-----BEGIN PUBLIC KEY-----")
    assert not list(ROOT.rglob("update-signing-key*")), "der private Schlüssel gehört nie ins Repo"


def test_update_bat_hands_setup_installs_to_the_updater():
    text = (ROOT / "update.bat").read_bytes().decode("ascii")
    assert "\r\n" in text
    block = text.split('if exist "VERSION" if exist "python\\python.exe" (', 1)[1].split(")", 1)[0]
    assert '-m backend.services.updater %*' in block and 'set "PYTHONNOUSERSITE=1"' in block
    assert text.index("backend.services.updater") < text.index("where git")


def test_update_address_only_accepts_https():
    from backend.main import PANEL_SETTINGS

    rule = PANEL_SETTINGS["update.url"][0]
    assert rule.fullmatch("https://example.org/trinity/latest.json") and rule.fullmatch("")
    assert not rule.fullmatch("http://example.org/latest.json") and not rule.fullmatch("https://x y")


def test_update_info_names_own_core_changes_the_update_would_overwrite(tmp_path, pub, monkeypatch):
    from backend.services import git_tools

    get, _ = server({BASE: manifest(b"MZ neues setup")})
    monkeypatch.setattr(git_tools, "own_changes", lambda root: ["self-dev: Antwort gekürzt"])
    info = updater.check({"update": {"url": BASE}}, root=install(tmp_path), get=get, public_key=pub)
    assert info["available"] and info["own_changes"] == ["self-dev: Antwort gekürzt"]
