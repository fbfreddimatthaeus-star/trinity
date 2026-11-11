"""Updates der Setup-Installation über die Update-Adresse (Nutzer-Entscheidung 2026-11-11). Kein echter Download."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from backend.services import updater

ROOT = Path(__file__).resolve().parents[2]
BASE = "https://updates.example.org/trinity/latest.json"


class FakeResponse:
    def __init__(self, data: bytes, url: str):
        self.data, self.url = data, url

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
        calls.append(url)
        return FakeResponse(files[url], url)
    return get, calls


def install(tmp_path: Path, build: str = "2026-11-11T10:00:00Z") -> Path:
    (tmp_path / "VERSION").write_text(json.dumps({"version": "Beta 11.11.2026 (aaa)", "build": build}), encoding="utf-8")
    return tmp_path


def manifest(setup: bytes, **over) -> bytes:
    data = {"version": "Beta 12.11.2026 (bbb)", "build": "2026-11-12T09:00:00Z", "commit": "bbb",
            "file": "Trinity-Setup-2026-11-12.exe", "sha256": hashlib.sha256(setup).hexdigest(), "size": len(setup)}
    return json.dumps({**data, **over}).encode("utf-8")


def test_newer_setup_is_found_downloaded_and_verified(tmp_path):
    setup = b"MZ neues setup"
    get, calls = server({BASE: manifest(setup),
                         "https://updates.example.org/trinity/Trinity-Setup-2026-11-12.exe": setup})
    settings = {"update": {"url": BASE}}
    info = updater.check(settings, root=install(tmp_path), get=get)
    assert info["available"] and info["latest"]["version"] == "Beta 12.11.2026 (bbb)" and info["error"] is None
    steps = []
    path = updater.download(settings, info["latest"], progress=steps.append, get=get, dest_dir=tmp_path / "dl")
    assert path.read_bytes() == setup and steps[-1] == 100


def test_same_build_is_current_and_without_address_or_install_nothing_is_fetched(tmp_path):
    setup = b"MZ"
    get, calls = server({BASE: manifest(setup, build="2026-11-11T10:00:00Z")})
    assert updater.check({"update": {"url": BASE}}, root=install(tmp_path), get=get)["available"] is False
    calls.clear()
    assert "Keine Update-Adresse" in updater.check({}, root=install(tmp_path), get=get)["error"] and calls == []
    assert "Entwickler-Ordner" in updater.check({"update": {"url": BASE}}, root=tmp_path / "leer", get=get)["error"]


@pytest.mark.parametrize("case", ["http", "hash", "size", "redirect_http", "bad_file", "too_big"])
def test_nothing_is_installed_when_a_check_fails(tmp_path, case):
    setup = b"MZ neues setup"
    over = {"sha256": "0" * 64} if case == "hash" else {}
    over = {"file": "../../boese.exe"} if case == "bad_file" else over
    over = {"size": 7 * 1024 ** 3} if case == "too_big" else over
    base = "http://updates.example.org/latest.json" if case == "http" else BASE
    files = {base: manifest(setup, **over),
             "https://updates.example.org/trinity/Trinity-Setup-2026-11-12.exe": setup + (b"x" if case == "size" else b"")}
    get, _calls = server(files)
    if case == "redirect_http":                                   # Umleitung auf unverschlüsseltes http
        plain = get

        def get(url, **kw):
            response = plain(url, **kw)
            if url.endswith(".exe"):
                response.url = "http://cdn.example.org/Trinity-Setup-2026-11-12.exe"
            return response
    settings = {"update": {"url": base}}
    info = updater.check(settings, root=install(tmp_path), get=get)
    if case in ("http", "bad_file", "too_big"):
        assert not info["available"] and info["error"]
        return
    latest = info["latest"]
    with pytest.raises(updater.UpdateError):
        updater.download(settings, latest, get=get, dest_dir=tmp_path / "dl")
    assert not any((tmp_path / "dl").glob("*.exe")) if (tmp_path / "dl").exists() else True


def test_localhost_is_allowed_for_testing_only():
    assert updater._allowed_url("http://127.0.0.1:8123/latest.json")
    assert not updater._allowed_url("http://192.168.1.5/latest.json")
    assert not updater._allowed_url("file:///C:/latest.json")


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
