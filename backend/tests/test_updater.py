"""Updates der Setup-Installation über die Update-Adresse (Nutzer-Entscheidung 2026-11-11). Kein echter Download.

Die latest.json signiert hier ein Wegwerf-Schlüssel aus tmp_path; der echte private Schlüssel liegt nie im Repo.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import pytest
import requests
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
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} für {self.url}")

    def iter_content(self, chunk_size):
        for i in range(0, len(self.data), chunk_size):
            yield self.data[i:i + chunk_size]


def server(files: dict[str, bytes]):
    calls = []

    def get(url, **kw):
        calls.append((url, kw))
        if url not in files:                         # Schritt 21: z. B. keine previous.json veröffentlicht
            return FakeResponse(b"", url, status_code=404)
        return FakeResponse(files[url], url)
    return get, calls


def install(tmp_path: Path, build: str = "2026-11-11T10:00:00Z") -> Path:
    (tmp_path / "VERSION").write_text(json.dumps({"version": "Beta 11.11.2026 (aaa)", "build": build}), encoding="utf-8")
    return tmp_path


def manifest(setup: bytes, sign: bool = True, link_key=None, **over) -> bytes:
    data = {"version": "Beta 12.11.2026 (bbb)", "build": "2026-11-12T09:00:00Z", "commit": "bbb",
            "file": "Trinity-Setup-2026-11-12.exe", "sha256": hashlib.sha256(setup).hexdigest(), "size": len(setup)}
    data.update(over)
    if sign:
        data["signature"] = base64.b64encode(KEY.sign(updater.canonical(data))).decode("ascii")
    if link_key:                               # Security-Review 2026-11-21: zweite Signatur (make_setup.write_manifest)
        data["link_signature"] = base64.b64encode(link_key.sign(updater.canonical(data, updater.LINK_FIELDS))).decode()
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


# ---- Schritt 21 (27.6, PE-6): Kanäle, Vorversion, Lizenz, Update-Marke ----
BETA = "https://updates.example.org/trinity/latest-beta.json"
PREVIOUS = "https://updates.example.org/trinity/previous.json"
OLD = {"version": "Beta 10.11.2026 (zzz)", "build": "2026-11-10T08:00:00Z", "file": "Trinity-Setup-2026-11-10.exe"}


def test_the_beta_channel_reads_latest_beta_json_and_unknown_channels_stay_stable(tmp_path, pub):
    get, calls = server({BETA: manifest(b"MZ beta", file="Trinity-Setup-2026-11-12-beta.exe")})
    info = updater.check({"update": {"url": BASE, "channel": "beta"}}, root=install(tmp_path), get=get, public_key=pub)
    assert info["available"] and info["channel"] == "beta" and calls[0][0] == BETA
    assert updater.channel({"update": {"channel": "nightly"}}) == "stable"
    assert updater.manifest_url({"update": {"url": BASE}}) == BASE
    assert updater.manifest_url({"update": {"url": BASE, "channel": "beta"}}, previous=True).endswith("/previous-beta.json")


CURRENT = "2026-11-12T09:00:00Z"
ANCIENT = {"version": "Beta 01.10.2026 (yyy)", "build": "2026-10-01T08:00:00Z", "file": "Trinity-Setup-2026-10-01.exe"}


def linked(build: str = CURRENT, key=KEY, **over) -> bytes:
    """latest.json eines neuen Builds: nennt Kanal und Vorgänger unter der zweiten Signatur."""
    return manifest(b"MZ", build=build, link_key=key, **({"channel": "stable", "previous_build": OLD["build"]} | over))


def test_the_previous_version_is_offered_only_when_it_is_older_and_signed(tmp_path, pub):
    current = CURRENT
    get, _ = server({BASE: linked(), PREVIOUS: manifest(b"MZ alt", **OLD)})
    info = updater.check({"update": {"url": BASE}}, root=install(tmp_path, current), get=get, public_key=pub)
    assert not info["available"] and info["previous"]["version"] == OLD["version"] and info["error"] is None
    # nicht älter als die Installation, unsigniert oder gar nicht veröffentlicht: kein Knopf, kein Fehler
    for previous in (manifest(b"MZ", build=current), manifest(b"MZ alt", sign=False, **OLD), None):
        files = {BASE: manifest(b"MZ", build=current)} | ({PREVIOUS: previous} if previous else {})
        get, _ = server(files)
        info = updater.check({"update": {"url": BASE}}, root=install(tmp_path, current), get=get, public_key=pub)
        assert info["previous"] is None and info["error"] is None
    # ältere Installationen prüfen weiter nur die erste Signatur, die zweite ändert sie nicht
    updater.verify_signature(json.loads(linked()), public_key=pub)


# Security-Review 2026-11-21: wer den Server übernimmt, darf keine beliebige alte Version als Vorversion anbieten
@pytest.mark.parametrize("files, root_build", [
    ({BASE: linked(), PREVIOUS: manifest(b"MZ uralt", **ANCIENT)}, CURRENT),                 # nicht der genannte
    ({BASE: manifest(b"MZ", build=CURRENT, channel="stable", previous_build=OLD["build"]),
      PREVIOUS: manifest(b"MZ alt", **OLD)}, CURRENT),                                       # ohne zweite Signatur
    ({BASE: linked(key=Ed25519PrivateKey.generate()), PREVIOUS: manifest(b"MZ alt", **OLD)}, CURRENT),  # fremder Schlüssel
    ({BASE: linked(channel="beta"), PREVIOUS: manifest(b"MZ alt", **OLD)}, CURRENT),          # anderer Kanal
    ({BASE: linked(), PREVIOUS: manifest(b"MZ alt", **OLD)}, "2026-11-11T10:00:00Z"),          # nicht die neueste
    ({BASE: linked(OLD["build"], previous_build=ANCIENT["build"]),
      PREVIOUS: manifest(b"MZ uralt", **ANCIENT)}, CURRENT),                                 # alte latest.json
], ids=["nicht-genannt", "ohne-zweite-signatur", "fremder-schluessel", "anderer-kanal", "nicht-neueste", "alte-latest"])
def test_only_the_build_the_latest_names_can_be_the_previous_version(tmp_path, pub, files, root_build):
    get, _ = server(files)
    info = updater.check({"update": {"url": BASE}}, root=install(tmp_path, root_build), get=get, public_key=pub)
    assert info["previous"] is None


def test_the_license_is_named_even_without_a_setup_install(tmp_path):
    info = updater.check({}, root=tmp_path / "leer")
    assert info["license"] == "Apache 2.0, keine Lizenzprüfung" and info["previous"] is None


def test_the_pending_marker_tells_a_finished_from_an_aborted_update(tmp_path):
    root = install(tmp_path, "2026-11-11T10:00:00Z")
    target = {"build": "2026-11-12T09:00:00Z", "version": "Beta 12.11.2026 (bbb)"}
    assert updater.settle_pending(root) is None                                  # nichts stand an
    updater.mark_pending(target, "trinity-backup-20261112-090000-vor-update", root=root)
    marker = json.loads((root / "memory" / "update_pending.json").read_text(encoding="utf-8"))
    assert marker["from_build"] == "2026-11-11T10:00:00Z" and marker["build"] == target["build"]
    failed = updater.settle_pending(root)                                        # Setup abgebrochen
    assert not failed["ok"] and "nicht abgeschlossen" in failed["message"]
    assert "trinity-backup-20261112-090000-vor-update" in failed["message"] and "Vorversion" in failed["message"]
    assert not (root / "memory" / "update_pending.json").exists() and updater.settle_pending(root) is None
    updater.mark_pending(target, root=root)
    install(tmp_path, target["build"])                                           # das Setup lief durch
    done = updater.settle_pending(root)
    assert done["ok"] and "Beta 12.11.2026 (bbb)" in done["message"]
    (root / "memory" / "update_pending.json").write_text("kaputt", encoding="utf-8")
    assert updater.settle_pending(root)["ok"] is False                          # unlesbar: melden, nie abstürzen


def test_a_stale_marker_from_a_build_without_markers_is_dropped(tmp_path):
    """Befund B (2026-11-22): Rückkehr 21.11 → 17.11 schreibt die Marke, 17.11 kennt sie nicht. Danach wieder
    21.11 per Setup: keine falsche Meldung „nicht abgeschlossen“. Ohne Setup danach bleibt die Meldung."""
    import calendar
    import os
    import time

    root = install(tmp_path, "2026-11-21T10:00:00Z")
    old = {"build": "2026-11-17T10:00:00Z", "version": "Beta 17.11.2026 (alt)"}
    updater.mark_pending(old, root=root)
    started = json.loads((root / "memory" / "update_pending.json").read_text(encoding="utf-8"))["started"]
    uninst = root / "unins000.dat"
    uninst.write_bytes(b"x")
    os.utime(uninst, (1_000_000_000, 1_000_000_000))                             # Setup davor: Marke gilt
    failed = updater.settle_pending(root)
    assert failed and not failed["ok"] and "nicht abgeschlossen" in failed["message"]
    updater.mark_pending(old, root=root)
    when = calendar.timegm(time.strptime(started, "%Y-%m-%dT%H:%M:%SZ"))
    os.utime(uninst, (when + 60, when + 60))                                     # Setup lief danach durch
    assert updater.settle_pending(root) is None
    assert not (root / "memory" / "update_pending.json").exists()
    updater.mark_pending({"build": "2026-11-21T10:00:00Z", "version": "Beta 21.11.2026"}, root=root)
    assert updater.settle_pending(root)["ok"] is True                           # Erfolg meldet weiter


def test_update_bat_marks_the_update_before_the_setup_starts(tmp_path, monkeypatch, capsys):
    from backend.services import config

    latest = {"build": "2026-11-12T09:00:00Z", "version": "Neu", "size": 10}
    order = []
    monkeypatch.setattr(config, "load_settings", lambda: {})                     # nie die echte settings.json
    monkeypatch.setattr(updater, "check", lambda settings: {"installed": {"version": "Alt"}, "error": None,
                                                           "latest": latest, "available": True})
    monkeypatch.setattr(updater, "download", lambda settings, target, progress=None: tmp_path / "Trinity-Setup.exe")
    monkeypatch.setattr(updater, "mark_pending", lambda target, backup="": order.append(("mark", target["build"])))
    monkeypatch.setattr(updater, "launch", lambda path: order.append(("launch", path.name)))
    monkeypatch.setattr("builtins.input", lambda prompt="": "j")
    assert updater.main([]) == 0
    assert order == [("mark", "2026-11-12T09:00:00Z"), ("launch", "Trinity-Setup.exe")]


def test_channel_and_backup_switch_are_panel_settings_but_never_restored_from_a_backup():
    from backend.main import PANEL_SETTINGS, panel_settings_patch

    assert PANEL_SETTINGS["update.channel"][0] == ("stable", "beta") and PANEL_SETTINGS["update.backup_before"][0] is bool
    assert PANEL_SETTINGS["update.auto_check"][0] is bool                       # Schritt 22
    patch, rejected = panel_settings_patch({"update": {"channel": "beta", "backup_before": False, "auto_check": False}})
    assert patch == {} and sorted(rejected) == ["update.auto_check", "update.backup_before", "update.channel"]


# Schritt 22 (27.6): Änderungsnotizen und Kompatibilität unter der dritten Signatur
COMPAT = {"extension_types": ["theme"], "permissions": ["ui.theme"], "skill_actions": ["research"],
          "agent_tools": ["web_search"], "agent_levels": ["read"]}


def informed(key=KEY, notes=("Neue Stimme", "Fehler beim Start behoben"), compat=COMPAT, **over) -> bytes:
    """latest.json mit Änderungsnotizen und Kompatibilität unter der dritten Signatur (make_setup.write_manifest)."""
    data = json.loads(manifest(b"MZ neues setup", **over))
    data.update(notes=list(notes), compat=compat)
    if key:
        data["info_signature"] = base64.b64encode(key.sign(updater.canonical(data, updater.INFO_FIELDS))).decode()
    return json.dumps(data).encode("utf-8")


def test_notes_and_compatibility_are_shown_only_under_a_valid_third_signature(tmp_path, pub):
    get, _ = server({BASE: informed()})
    info = updater.check({"update": {"url": BASE}}, root=install(tmp_path), get=get, public_key=pub)
    assert info["available"] and info["notes"] == ["Neue Stimme", "Fehler beim Start behoben"] and info["compat"] == COMPAT
    forged = json.loads(informed())
    forged["notes"] = ["Alles gratis"]                                           # nachträglich geändert
    for body in (informed(key=None), informed(key=Ed25519PrivateKey.generate()), json.dumps(forged).encode("utf-8")):
        get, _ = server({BASE: body})
        info = updater.check({"update": {"url": BASE}}, root=install(tmp_path), get=get, public_key=pub)
        assert info["available"] and info["notes"] == [] and info["compat"] is None    # Update ja, Angaben nein
    # ältere Installationen prüfen weiter nur die erste Signatur, die dritte ändert sie nicht
    updater.verify_signature(json.loads(informed()), public_key=pub)


def test_notes_are_cut_and_cleaned_and_compat_keeps_only_known_lists(pub):
    notes = ["x" * 500, 7, "  ", "Steuer\x1bzeichen", *[f"Punkt {i}" for i in range(30)]]
    compat = {"permissions": "ui.theme", "agent_tools": ["web_search", 3, "web_search"], "fremd": ["x"],
              "agent_levels": ["read"]}
    shown, known = updater._signed_info(json.loads(informed(notes=notes, compat=compat)), pub)
    assert shown[0] == "x" * 200 and shown[1] == "Steuer zeichen" and len(shown) == updater.MAX_NOTES
    assert known == {"agent_tools": ["web_search"], "agent_levels": ["read"]}
    assert updater._signed_info(json.loads(informed(compat=["theme"])), pub)[1] is None
    assert updater._signed_info(json.loads(informed(compat={"fremd": ["x"]})), pub)[1] is None


def test_the_previous_version_brings_its_compatibility_only_under_its_own_signature(tmp_path, pub):
    old = json.loads(manifest(b"MZ alt", **OLD))
    old["compat"] = COMPAT
    signed = dict(old, info_signature=base64.b64encode(KEY.sign(updater.canonical(old, updater.INFO_FIELDS))).decode())
    for body, expected in ((signed, COMPAT), (old, None)):
        get, _ = server({BASE: linked(), PREVIOUS: json.dumps(body).encode("utf-8")})
        info = updater.check({"update": {"url": BASE}}, root=install(tmp_path, CURRENT), get=get, public_key=pub)
        assert info["previous"]["build"] == OLD["build"] and info["previous_compat"] == expected


def test_own_extensions_and_agents_the_new_build_no_longer_knows_are_named():
    from backend.services.extensions import Extension

    compat = {"extension_types": ["theme", "skill"], "permissions": ["ui.theme"], "skill_actions": ["research"],
              "agent_tools": ["web_search"], "agent_levels": ["read"]}
    weather = Extension("wetter", Path("wetter"), manifest={"name": "Wetter plus", "type": "skill",
                                                             "permissions": ["service.weather"]},
                        content={"keywords": ["wetter"], "action": "weather"})
    theme = Extension("dunkel", Path("dunkel"), manifest={"name": "Dunkel", "type": "theme", "permissions": ["ui.theme"]},
                      content={})
    broken = Extension("kaputt", Path("kaputt"), manifest={"name": "Kaputt", "type": "fremd"}, errors=["kaputt"])
    agents = [{"id": "r", "name": "Rechercheur", "tools": ["web_search", "telegram_send"], "levels": ["read", "external"]},
              {"id": "ok", "tools": ["web_search"], "levels": ["read"]}]
    assert updater.incompatible(compat, [weather, theme, broken], agents) == [
        "Erweiterung „Wetter plus“ (service.weather, weather)", "Agent „Rechercheur“ (telegram_send, external)"]
    # fehlt ein Schlüssel in compat, bleibt dieser Teil ungeprüft
    assert updater.incompatible({"agent_tools": ["web_search"]}, [weather], agents) == ["Agent „Rechercheur“ (telegram_send)"]
    assert updater.incompatible(None, [weather], agents) == []


def test_v2_modules_are_checked_by_point_version_and_permission_id():
    from backend.services.extension_points import Contribution
    from backend.services.extensions import Extension

    module = Extension("acme.theme.blau", Path("blau"), manifest={
        "manifestVersion": 2, "name": "Blau", "permissions": [{"id": "ui.theme", "purpose": "Farben"}]},
        contributions=[Contribution("acme.theme.blau.teil", "ui.theme.global@1", {})])
    assert updater.incompatible({"extension_points": ["ui.theme.global@1"], "permissions": ["ui.theme"]},
                                [module], []) == []
    assert updater.incompatible({"extension_points": ["ui.theme.global@2"], "permissions": []}, [module], []) == [
        "Erweiterung „Blau“ (ui.theme.global@1, ui.theme)"]
    assert updater.incompatible({"extension_types": []}, [module], []) == []   # alter Build: v2 bleibt ungeprüft


def test_this_build_knows_everything_its_builtin_agents_use():
    from backend.services import agent_registry

    data = updater.compat_data()
    assert sorted(data) == sorted(updater.COMPAT_KEYS) and "skill" in data["extension_types"]
    assert updater.incompatible(data, [], agent_registry.builtin_agents({})) == []


def test_twenty_long_notes_and_the_compat_list_stay_far_below_the_manifest_limit():
    data = json.loads(informed(notes=["ä" * updater.MAX_NOTE_CHARS] * updater.MAX_NOTES, compat=updater.compat_data()))
    assert len(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")) < updater.MAX_MANIFEST / 2


def test_update_bat_check_shows_the_notes_and_warns_about_incompatible_agents(monkeypatch, capsys):
    from backend.services import config

    monkeypatch.setattr(config, "load_settings", lambda: {})                     # nie die echte settings.json
    monkeypatch.setattr(updater, "check", lambda settings: {"installed": {"version": "Alt"}, "error": None,
                                                           "available": True, "latest": {"version": "Neu", "size": 10},
                                                           "notes": ["Neue Stimme"], "compat": COMPAT})
    monkeypatch.setattr(updater, "incompatible_here", lambda settings, compat: ["Agent „A“ (fax)"] if compat else [])
    assert updater.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "    - Neue Stimme" in out and "Mit dieser Version laufen nicht mehr: Agent „A“ (fax)" in out


def test_incompatible_here_reads_the_own_agents_and_never_breaks_the_panel(monkeypatch):
    from backend.services import extensions

    calls = []
    monkeypatch.setattr(extensions.ExtensionManager, "scan", lambda self: calls.append(1) or [])   # nie der echte Ordner
    settings = {"agents": {"custom": [{"id": "a", "name": "A", "tools": ["fax"], "levels": ["read"]}]}}
    assert updater.incompatible_here(settings, None) == [] and calls == []      # ohne Angaben wird nichts gelesen
    assert updater.incompatible_here(settings, {"agent_tools": ["web_search"]}) == ["Agent „A“ (fax)"] and calls == [1]

    def locked(self):
        raise OSError("gesperrt")
    monkeypatch.setattr(extensions.ExtensionManager, "scan", locked)
    assert updater.incompatible_here(settings, {"agent_tools": []}) == ["Eigene Erweiterungen und Agenten nicht prüfbar"]
