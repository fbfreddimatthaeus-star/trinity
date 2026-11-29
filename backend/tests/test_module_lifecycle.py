"""Lifecycle der Module (Marketplace §7, Schritt 4b): Pakete aus dem Eingang prüfen, Quarantäne, Installation mit
eigener Zustimmung, Vorversion und Rollback, Deinstallation mit Datenvorschau, Rechte und Audit, Not-Aus.
Kein Netz, kein Modell; alles im Wegwerf-Ordner."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import zipfile
from unittest.mock import MagicMock

import pytest

from backend.services import extensions, policy_engine
from backend.services import extension_points as points
from backend.tests.test_main_panels import ask_hud, confirmed, hud_ws, make_core
from backend.tests.test_module_manager import THEME, THEME_PERM, activate, manager

MOD = "acme.theme.blau"
SBOM = {"bomFormat": "CycloneDX", "specVersion": "1.5", "components": []}


@pytest.fixture
def ext_dir(tmp_path, monkeypatch):
    folder = tmp_path / "extensions"
    folder.mkdir()
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", folder)
    return folder


def package_files(mod_id=MOD, version="1.0.0", payload=None, extra=None, **manifest):
    """Dateien eines gültigen v2-Pakets; `extra` kommt ohne Eintrag in „files“ dazu."""
    blobs = {"data.json": json.dumps(THEME if payload is None else payload).encode("utf-8"),
             "sbom.json": json.dumps(SBOM).encode("utf-8")}
    data = {"manifestVersion": 2, "id": mod_id, "publisher": mod_id.split(".")[0], "name": f"Modul {mod_id}",
            "description": "Testmodul", "version": version, "kind": "declarative", "extensionApi": "^1.0.0",
            "contributes": [{"id": f"{mod_id}.teil", "point": "ui.theme.global@1",
                             "mode": points.POINTS["ui.theme.global@1"].mode, "payload": "data.json"}],
            "permissions": THEME_PERM, "activation": "user-selected",
            "files": {name: hashlib.sha256(blob).hexdigest() for name, blob in blobs.items()}}
    data.update(manifest)
    return {"manifest.json": json.dumps(data).encode("utf-8"), **blobs, **(extra or {})}


def drop(ext_dir, entries, name=None, compression=zipfile.ZIP_DEFLATED):
    """Legt ein Zip in den Eingang. `entries`: {Name: Inhalt} oder [(ZipInfo|Name, Inhalt)]."""
    inbox = ext_dir / extensions.INBOX_DIRNAME
    inbox.mkdir(exist_ok=True)
    path = inbox / (name or f"{MOD}-1.0.0.zip")
    with zipfile.ZipFile(path, "w", compression) as zf:
        for entry, blob in (entries.items() if isinstance(entries, dict) else entries):
            zf.writestr(entry, blob)
    return path.name


def drop_version(ext_dir, version, accent="#5B9BD5"):
    return drop(ext_dir, package_files(version=version, payload={**THEME, "accent": accent}),
                name=f"{MOD}-{version}.zip")


def install(mgr, name):
    offer = mgr.check_package(name)
    assert isinstance(offer, tuple), offer
    text, extra = offer
    return text, mgr.install_package(extra["token"], extra["fingerprint"])


def item(mgr, mod_id=MOD):
    return next(i for i in mgr.info()["items"] if i["id"] == mod_id)


def audit_actions():
    return [e["action"] for e in policy_engine.read_audit(50)]


def leftovers(ext_dir):
    """Quarantäne und Staging müssen nach jedem Lauf leer sein."""
    return [p.name for d in (extensions.QUARANTINE_DIRNAME, extensions.STAGING_DIRNAME)
            if (ext_dir / d).is_dir() for p in (ext_dir / d).iterdir()]


# ----------------------------------------------------------------- Installation

def test_install_lands_off_and_rights_are_a_separate_consent(ext_dir):
    name = drop(ext_dir, package_files())
    mgr = manager()
    assert mgr.info()["packages"] == [name]
    text, (ok, message) = install(mgr, name)
    assert text.startswith(f"„Modul {MOD}“ 1.0.0 von acme installieren?")
    assert "Es bleibt aus, bis du es aktivierst; die Rechte bestätigst du dann einzeln." in text
    assert ok and message.startswith(f"„Modul {MOD}“ 1.0.0 ist installiert und aus.")
    entry = item(mgr)
    assert (entry["status"], entry["source"], entry["previous"], entry["data"]) == ("off", "local", "", None)
    assert leftovers(ext_dir) == [] and "module.install" in audit_actions()
    assert mgr.check_package(name) == "Genau dieser Stand ist schon installiert."
    assert leftovers(ext_dir) == []
    # Zustimmung zu den Rechten: Grant mit Version und Rechten, Widerruf beim Ausschalten
    assert activate(mgr, MOD)[0] is True
    assert mgr._grants()[MOD]["version"] == "1.0.0" and mgr._grants()[MOD]["permissions"] == ["ui.theme"]
    assert mgr.deactivate(MOD)[0] is True and MOD not in mgr._grants()
    assert {"module.activate", "module.deactivate"} <= set(audit_actions())


def test_only_inbox_packages_and_untampered_quarantine(ext_dir):
    name = drop(ext_dir, package_files())
    mgr = manager()
    for bad in ("../manifest.json", "andere.zip", 42, None):
        assert mgr.check_package(bad) == "Dieses Paket liegt nicht im Eingang."
    text, extra = mgr.check_package(name)
    expired = "Die Prüfung ist abgelaufen — bitte das Paket noch einmal prüfen."
    for token in ("0" * 32, "../" + extra["token"], extra["token"].upper(), None):
        assert mgr.install_package(token, extra["fingerprint"]) == (False, expired)
    # wer nach der Prüfung in der Quarantäne etwas ändert, bekommt nichts installiert
    quarantined = ext_dir / extensions.QUARANTINE_DIRNAME / extra["token"] / MOD / "data.json"
    quarantined.write_text(json.dumps({**THEME, "accent": "#FF0000"}), encoding="utf-8")
    ok, message = mgr.install_package(extra["token"], extra["fingerprint"])
    assert not ok and message == "Das Paket hat sich seit der Prüfung geändert — bitte noch einmal prüfen."
    assert not (ext_dir / MOD).exists() and leftovers(ext_dir) == []
    assert mgr.install_package(extra["token"], extra["fingerprint"]) == (False, expired)   # Token einmalig


def _symlink_entry():
    info = zipfile.ZipInfo("data.json")
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    return info


def _backslash_entry():
    info = zipfile.ZipInfo("a/b.json")
    info.filename = "a\\b.json"         # ZipInfo() wandelt \ unter Windows sonst still in / um
    return info


def encrypt_flag(path):
    """Setzt das Verschlüsselt-Bit (zipfile.writestr setzt flag_bits beim Schreiben zurück)."""
    blob = bytearray(path.read_bytes())
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        at = blob.find(signature)
        assert at >= 0
        blob[at + offset] |= 0x1
    path.write_bytes(bytes(blob))


def _unlisted():
    return package_files(extra={"notizen.txt": b"nicht im Manifest"})


MALICIOUS = [
    ("traversal", lambda: [("../evil.json", b"{}")], "Pfad mit leerem Teil, . oder .."),
    ("absolut", lambda: [("/evil.json", b"{}")], "Pfad mit \\, :, / am Anfang"),
    ("laufwerk", lambda: [("C:/evil.json", b"{}")], "Pfad mit \\, :, / am Anfang"),
    ("backslash", lambda: [(_backslash_entry(), b"{}")], "Pfad mit \\, :, / am Anfang"),
    ("reserviert", lambda: [("con.json", b"{}")], "reservierter Windows-Name"),
    ("punkt am ende", lambda: [("data.json.", b"{}")], "endet auf Punkt oder Leerzeichen"),
    ("unerlaubt", lambda: [("daten$.json", b"{}")], "Pfad mit unerlaubten Zeichen"),
    ("symlink", lambda: [(_symlink_entry(), b"../../settings.json")], "ist keine normale Datei"),
    ("übergroß", lambda: [("data.json", os.urandom(extensions.MAX_FILE_BYTES + 1))], "zu groß"),
    ("zip-bombe", lambda: [("data.json", b"a" * 19_000)], "verdächtig stark gepackt"),
    ("zu viele", lambda: [(f"f{i}.json", b"{}") for i in range(extensions.MAX_ZIP_ENTRIES + 1)],
     f"mehr als {extensions.MAX_ZIP_ENTRIES} Einträge"),
    ("doppelt", lambda: [("data.json", b"{}"), ("DATA.json", b"{}")], "ist doppelt"),
    ("datei unter datei", lambda: [("data.json", b"{}"), ("data.json/x.json", b"{}")], "unter einer Datei"),
    ("ohne sbom", lambda: {k: v for k, v in package_files().items() if k != "sbom.json"}, "sbom.json (CycloneDX)"),
    ("manifest v1", lambda: package_files(manifestVersion=1), "Pakete brauchen Manifest v2"),
    ("nicht gelistet", _unlisted, "Dateien ohne Eintrag in „files“: notizen.txt"),
    ("publisher trinity", lambda: package_files(mod_id="trinity.theme.blau"), "trinity.theme.blau-1.0.0.zip"),
]


@pytest.mark.parametrize("label,entries,expected", MALICIOUS, ids=[m[0] for m in MALICIOUS])
def test_malicious_packages_are_rejected_before_anything_lands(ext_dir, label, entries, expected):
    name = drop(ext_dir, entries())
    result = manager().check_package(name)
    assert isinstance(result, str) and result.startswith("Paket abgelehnt: ") and expected in result, result
    assert [p.name for p in ext_dir.iterdir() if not p.name.startswith(".")] == []
    assert leftovers(ext_dir) == []


def test_package_name_publisher_and_archive_checks(ext_dir):
    mgr = manager()
    wrong = drop(ext_dir, package_files(), name=f"{MOD}-9.9.9.zip")
    assert f"Paket muss {MOD}-1.0.0.zip heißen" in mgr.check_package(wrong)
    reserved = drop(ext_dir, package_files(mod_id="trinity.theme.blau"), name="trinity.theme.blau-1.0.0.zip")
    assert "nur für mitgelieferte, signierte Module" in mgr.check_package(reserved)
    broken = ext_dir / extensions.INBOX_DIRNAME / f"{MOD}-2.0.0.zip"
    broken.write_bytes(b"kein zip")
    assert mgr.check_package(broken.name) == "Paket abgelehnt: Paket ist kein gültiges Zip-Archiv"
    bzip = drop(ext_dir, package_files(version="3.0.0"), name=f"{MOD}-3.0.0.zip", compression=zipfile.ZIP_BZIP2)
    assert "unbekanntes Packverfahren" in mgr.check_package(bzip)
    locked = drop(ext_dir, {"data.json": b"{}"}, name=f"{MOD}-4.0.0.zip")
    encrypt_flag(ext_dir / extensions.INBOX_DIRNAME / locked)
    assert mgr.check_package(locked) == "Paket abgelehnt: „data.json“ ist verschlüsselt"
    assert leftovers(ext_dir) == []


# ----------------------------------------------------------------- Update und Rollback

def test_update_keeps_the_previous_version_and_rollback_restores_the_approval(ext_dir):
    mgr = manager()
    install(mgr, drop_version(ext_dir, "1.0.0"))
    assert activate(mgr, MOD)[0] is True
    text, (ok, message) = install(mgr, drop_version(ext_dir, "1.1.0", "#FF8800"))
    assert "Ersetzt Version 1.0.0, die als Vorversion erhalten bleibt." in text
    assert "Bis du die neue Version freigibst, ist das Modul aus." in text
    assert ok and message.endswith("Version 1.0.0 liegt als Vorversion bereit.")
    entry = item(mgr)
    assert (entry["version"], entry["status"], entry["previous"]) == ("1.1.0", "changed", "1.0.0")
    assert mgr.theme_vars() == {}          # nichts wirkt ohne neue Freigabe
    text, extra = mgr.rollback_offer(MOD)
    assert text == (f"„Modul {MOD}“ auf Version 1.0.0 zurücksetzen? Version 1.1.0 kommt in den Papierkorb. "
                    "Die Vorversion war freigegeben und ist dann wieder freigegeben.")
    assert mgr.rollback(MOD, "falsch", extra["fingerprint"]) == (
        False, "Die Vorversion hat sich geändert — bitte noch einmal auslösen.")
    ok, message = mgr.rollback(MOD, extra["previous"], extra["fingerprint"])
    assert ok and message.startswith(f"„Modul {MOD}“ ist zurück auf Version 1.0.0. Version 1.1.0 liegt im Papierkorb")
    entry = item(mgr)
    assert (entry["version"], entry["status"], entry["previous"]) == ("1.0.0", "active", "")
    assert mgr.theme_vars()["--accent"] == "#5B9BD5"
    assert mgr.rollback_offer(MOD) == f"„Modul {MOD}“ hat keine Vorversion."
    assert "module.rollback" in audit_actions()


def test_unapproved_previous_stays_off_after_rollback(ext_dir):
    mgr = manager()
    install(mgr, drop_version(ext_dir, "1.0.0"))
    install(mgr, drop_version(ext_dir, "1.1.0", "#FF8800"))
    assert activate(mgr, MOD)[0] is True
    text, extra = mgr.rollback_offer(MOD)
    assert text.endswith("Sie bleibt aus, bis du sie aktivierst.")
    assert mgr.rollback(MOD, extra["previous"], extra["fingerprint"])[0] is True
    assert item(mgr)["status"] != "active" and mgr.theme_vars() == {}


def test_downgrade_is_named_and_previous_versions_are_pruned(ext_dir):
    mgr = manager()
    for version, accent in (("1.0.0", "#111111"), ("1.1.0", "#222222"), ("1.2.0", "#333333"), ("1.3.0", "#444444")):
        assert install(mgr, drop_version(ext_dir, version, accent))[1][0] is True
    assert len(mgr._previous_versions(MOD)) == extensions.PREVIOUS_KEEP
    assert item(mgr)["previous"] == "1.2.0"
    trash = [p.name for p in (ext_dir / extensions.TRASH_DIRNAME).iterdir()]
    assert len(trash) == 1 and trash[0].startswith(f"{MOD}-vorversion-")
    text, _extra = mgr.check_package(drop_version(ext_dir, "1.0.0", "#555555"))
    assert "Ersetzt Version 1.3.0 (Downgrade), die als Vorversion erhalten bleibt." in text


# ----------------------------------------------------------------- Deinstallation

def test_uninstall_revokes_rights_and_moves_data_only_on_request(ext_dir):
    mgr = manager()
    install(mgr, drop_version(ext_dir, "1.0.0"))
    install(mgr, drop_version(ext_dir, "1.1.0", "#FF8800"))
    assert activate(mgr, MOD)[0] is True
    data = extensions.MODULE_DATA_DIR / MOD
    data.mkdir(parents=True)
    (data / "notizen.json").write_text("[1, 2, 3]", encoding="utf-8")
    assert item(mgr)["data"] == {"files": 1, "bytes": 9}
    ok, message = mgr.delete(MOD, with_data=True)
    assert ok and " Die Daten liegen in .trash/" in message
    assert not (ext_dir / MOD).exists() and not data.exists() and mgr._previous_versions(MOD) == []
    assert MOD not in mgr._grants() and mgr._approved() == {}
    trash = sorted(p.name for p in (ext_dir / extensions.TRASH_DIRNAME).iterdir())
    assert [n.rsplit("-", 2)[0] for n in trash] == [MOD, f"{MOD}-daten", f"{MOD}-vorversion"]
    assert "module.uninstall" in audit_actions()


def test_uninstall_without_data_keeps_module_data(ext_dir):
    mgr = manager()
    install(mgr, drop_version(ext_dir, "1.0.0"))
    data = extensions.MODULE_DATA_DIR / MOD
    data.mkdir(parents=True)
    (data / "a.txt").write_text("x", encoding="utf-8")
    ok, message = mgr.delete(MOD)
    assert ok and "Daten" not in message and (data / "a.txt").exists()


# ----------------------------------------------------------------- über den WS-Handler (Nonce, Not-Aus)

def test_install_rollback_activate_and_delete_go_through_server_nonces(ext_dir):
    core = make_core()
    first = drop_version(ext_dir, "1.0.0")
    offer = ask_hud(core, {"type": "extension_install", "file": first})[-1]
    assert offer["type"] == "confirm_offer" and offer["request"] == {"type": "extension_install", "file": first}
    held = [p.name for p in (ext_dir / extensions.QUARANTINE_DIRNAME).iterdir()]
    assert len(held) == 1 and held[0] not in json.dumps(offer)         # Token bleibt beim Server
    assert confirmed(core, {"type": "extension_install", "file": first})[-1]["ok"] is True
    install_reply = confirmed(core, {"type": "extension_install", "file": drop_version(ext_dir, "1.1.0", "#FF8800")})
    assert install_reply[-1]["ok"] is True
    fingerprint = item(core.extensions)["fingerprint"]
    activated = confirmed(core, {"type": "extension_activate", "id": MOD, "fingerprint": fingerprint})[-1]
    assert activated["ok"] is True and core.extensions._grants()[MOD]["version"] == "1.1.0"
    rolled = confirmed(core, {"type": "extension_rollback", "id": MOD})[-1]
    assert rolled["ok"] is True and item(core.extensions)["version"] == "1.0.0"
    data = extensions.MODULE_DATA_DIR / MOD
    data.mkdir(parents=True)
    (data / "a.txt").write_text("x", encoding="utf-8")
    delete_offer = ask_hud(core, {"type": "extension_delete", "id": MOD, "with_data": True})[-1]
    assert "Mit seinen Daten: 1 Dateien, 1 KB." in delete_offer["text"]
    assert confirmed(core, {"type": "extension_delete", "id": MOD, "with_data": True})[-1]["ok"] is True
    assert not data.exists()


def test_extra_from_the_offer_cannot_be_forged_by_the_client(ext_dir):
    core = make_core()
    name = drop_version(ext_dir, "1.0.0")
    ws = hud_ws()                                                  # die Nonce gilt nur auf dieser Verbindung
    offer = ask_hud(core, {"type": "extension_install", "file": name}, ws)[-1]
    forged = {**offer["request"], "nonce": offer["nonce"], "token": "0" * 32, "fingerprint": "falsch"}
    reply = ask_hud(core, forged, ws)[-1]
    assert reply["ok"] is True and (ext_dir / MOD).is_dir()      # zählt nur, was der Server gespeichert hat
    replay = ask_hud(core, forged, ws)[-1]
    assert replay["ok"] is False                                   # Nonce einmalig


def test_kill_switch_blocks_install_rollback_activate_but_not_delete(ext_dir):
    core = make_core()
    name = drop_version(ext_dir, "1.0.0")
    core.task_manager = MagicMock(halted=True)
    for payload in ({"type": "extension_install", "file": name}, {"type": "extension_rollback", "id": MOD},
                    {"type": "extension_activate", "id": MOD, "fingerprint": "x"}):
        reply = ask_hud(core, payload)[-1]
        assert reply["type"] == "extension_result" and reply["ok"] is False and "Not-Aus aktiv" in reply["message"]
    assert not (ext_dir / MOD).exists()
    core.task_manager = MagicMock(halted=False)
    assert confirmed(core, {"type": "extension_install", "file": name})[-1]["ok"] is True
    core.task_manager = MagicMock(halted=True)
    assert confirmed(core, {"type": "extension_delete", "id": MOD})[-1]["ok"] is True
