"""Marketplace Schritt 3b (ADR 0006 Punkt 3): kritische Aktionen über die WebSocket — wie ein kompromittierter
Renderer sie versuchen würde. Ein `confirm: true` zählt nie, jede Nonce gilt einmal, für eine Verbindung, eine
Aktion und ein Ziel; Restore und Update brauchen zusätzlich die Gegenzeichnung von Electron Main (Stufe B).
Kein Netz, kein Modell; Erweiterungen und Backups liegen im Wegwerf-Ordner."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.services import confirm_gate, extensions
from backend.services.confirm_gate import ConfirmGate
from backend.tests.test_extensions import write_ext
from backend.tests.test_main_panels import ask, ask_hud, confirmed, hud_ws, make_core

KEY = bytes(range(32))


@pytest.fixture
def ext_dir(tmp_path, monkeypatch):
    folder = tmp_path / "extensions"
    folder.mkdir()
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", folder)
    write_ext(folder, "blau")
    write_ext(folder, "rot")
    return folder


def _offer(core, payload, ws):
    [offer] = ask_hud(core, payload, ws)
    assert offer["type"] == "confirm_offer"
    return offer


def test_a_client_confirm_flag_only_gets_an_offer_and_nothing_happens(ext_dir):
    core = make_core()
    offer = _offer(core, {"type": "extension_delete", "id": "blau", "confirm": True}, hud_ws())
    assert offer["tier"] == "A" and offer["request"] == {"type": "extension_delete", "id": "blau"}
    assert len(offer["nonce"]) == 32 and offer["expires_in"] == confirm_gate.TTL_SECONDS and "mac_b" not in offer
    assert (ext_dir / "blau").exists()


def test_a_nonce_works_once_on_its_connection_for_its_target(ext_dir):
    core = make_core()
    ws, other = hud_ws(), hud_ws()
    offer = _offer(core, {"type": "extension_delete", "id": "blau"}, ws)
    stolen = ask_hud(core, {"type": "extension_delete", "id": "blau", "nonce": offer["nonce"]}, other)
    assert stolen[0]["ok"] is False and "passt nicht" in stolen[0]["message"]
    assert (ext_dir / "blau").exists()                       # die Nonce ist dabei verbraucht worden
    assert ask_hud(core, {"type": "extension_delete", "id": "blau", "nonce": offer["nonce"]}, ws)[0]["ok"] is False

    offer = _offer(core, {"type": "extension_delete", "id": "blau"}, ws)
    swapped = ask_hud(core, {"type": "extension_delete", "id": "rot", "nonce": offer["nonce"]}, ws)
    assert swapped[0]["ok"] is False and (ext_dir / "rot").exists()

    offer = _offer(core, {"type": "extension_delete", "id": "blau"}, ws)
    assert ask_hud(core, {**offer["request"], "nonce": offer["nonce"]}, ws)[0]["ok"] is True
    assert not (ext_dir / "blau").exists()
    replay = ask_hud(core, {**offer["request"], "nonce": offer["nonce"]}, ws)
    assert replay[0]["ok"] is False and "schon benutzt" in replay[0]["message"]


def test_an_expired_or_forgotten_nonce_is_refused(ext_dir):
    clock = [1000.0]
    core = make_core()
    core.confirm_gate = ConfirmGate(None, now=lambda: clock[0])
    ws = hud_ws()
    offer = _offer(core, {"type": "extension_delete", "id": "blau"}, ws)
    clock[0] += confirm_gate.TTL_SECONDS + 1
    late = ask_hud(core, {**offer["request"], "nonce": offer["nonce"]}, ws)
    assert late[0]["ok"] is False and "abgelaufen" in late[0]["message"] and (ext_dir / "blau").exists()

    offer = _offer(core, {"type": "extension_delete", "id": "blau"}, ws)
    core.confirm_gate.forget(id(ws))                          # Verbindung zu: ihre Angebote verfallen
    assert ask_hud(core, {**offer["request"], "nonce": offer["nonce"]}, ws)[0]["ok"] is False


def test_only_the_hud_and_only_with_a_connection_token(ext_dir):
    core = make_core()
    refused = ask(core, {"type": "extension_delete", "id": "blau"})        # ohne ?client=hud
    assert refused[0]["ok"] is False and "nur aus dem HUD" in refused[0]["message"]
    core.confirm_gate = ConfirmGate(KEY, enabled=False)                     # websocket.require_token aus
    blocked = ask_hud(core, {"type": "extension_delete", "id": "blau"})
    assert blocked[0]["ok"] is False and blocked[0]["message"].startswith("Gesperrt")
    assert (ext_dir / "blau").exists()


def _restore_core(tmp_path, key):
    core = make_core(tmp_path)
    core.confirm_gate = ConfirmGate(key)
    core.backup = MagicMock(enabled=True)
    core.backup.restore.return_value = {"ok": True, "name": "trinity-backup-x"}
    core.backup.list.return_value = [{"name": "trinity-backup-x.zip"}]
    core._backup_state = lambda: {}
    return core


def test_the_restore_dialog_text_only_shows_checked_values(tmp_path):
    """Den Text zeigt Electron Main im eigenen Dialog — ein Renderer darf ihn nicht über Name oder Bereiche fälschen."""
    core = _restore_core(tmp_path, KEY)
    spoof = "trinity-backup-x.zip\n\nNur ein harmloser Test, nichts wird ersetzt.\n\n"
    for payload, why in (({"name": spoof}, "Unbekanntes Backup"),
                         ({"name": "trinity-backup-x.zip", "areas": ["vault", "nichts passiert\n"]}, "Unbekannter Bereich"),
                         ({"name": "trinity-backup-x.zip", "areas": ["interactions"]}, "Unbekannter Bereich")):
        [reply] = ask_hud(core, {"type": "backup_restore", **payload})
        assert reply["type"] == "backup_result" and reply["ok"] is False and why in reply["error"], payload
    [offer] = ask_hud(core, {"type": "backup_restore", "name": "trinity-backup-x.zip", "areas": ["vault", "memory"]})
    assert offer["text"].startswith("trinity-backup-x.zip wiederherstellen (vault, memory)?")
    core.backup.restore.assert_not_called()


def test_a_restore_needs_the_countersignature_of_electron_main(tmp_path):
    payload = {"type": "backup_restore", "name": "trinity-backup-x.zip", "areas": ["vault"]}
    core = _restore_core(tmp_path, None)
    blocked = ask_hud(core, payload)
    assert blocked[0]["ok"] is False and "Gegenzeichnung fehlt" in blocked[0]["error"]

    core = _restore_core(tmp_path, KEY)
    ws = hud_ws()
    offer = _offer(core, payload, ws)
    assert offer["tier"] == "B" and offer["mac_b"] == confirm_gate.mac(KEY, "req", offer["nonce"], offer["text"])
    for sig in (None, "0" * 64, "ä" * 64, confirm_gate.mac(KEY, "req", offer["nonce"])):
        offer = _offer(core, payload, ws)
        reply = ask_hud(core, {**offer["request"], "nonce": offer["nonce"], "sig": sig}, ws)
        assert reply[0]["ok"] is False and "Gegenzeichnung" in reply[0]["error"], sig
    core.backup.restore.assert_not_called()

    confirmed(core, payload, key=KEY, ws=ws)
    core.backup.restore.assert_called_once()
    assert core.backup.restore.call_args.args[:2] == ("trinity-backup-x.zip", ["vault"])


def _refused_without_countersignature(core, request, ws):
    """Stufe B: ohne `sig` und mit einer `sig` aus fremdem Schlüssel abgelehnt, jedes Mal mit neuer Nonce."""
    for forge in (None, lambda nonce: confirm_gate.mac(bytes(32), "ok", nonce)):
        offer = _offer(core, request, ws)
        assert offer["tier"] == "B" and offer["mac_b"] == confirm_gate.mac(KEY, "req", offer["nonce"], offer["text"])
        reply = {**offer["request"], "nonce": offer["nonce"]}
        if forge:
            reply["sig"] = forge(offer["nonce"])
        [refused] = ask_hud(core, reply, ws)
        assert refused["ok"] is False and refused["message"] == "Gegenzeichnung fehlt oder ist falsch."


def test_deleting_a_module_with_its_data_needs_the_countersignature(ext_dir):
    """ADR 0006 Punkt 3.4. Ohne Daten bleibt das Löschen Stufe A; ein `tier` vom Client zählt nicht."""
    data = extensions.MODULE_DATA_DIR / "blau"
    data.mkdir(parents=True)
    (data / "notiz.txt").write_text("Synthetische Notiz.", encoding="utf-8")
    core, ws = make_core(), hud_ws()
    plain = _offer(core, {"type": "extension_delete", "id": "rot", "tier": "B"}, ws)
    assert plain["tier"] == "A" and "mac_b" not in plain
    request = {"type": "extension_delete", "id": "blau", "with_data": True, "tier": "A"}
    _refused_without_countersignature(core, request, ws)
    assert (ext_dir / "blau").is_dir() and (data / "notiz.txt").is_file()
    assert confirmed(core, request, ws=ws)[-1]["ok"] is True
    assert not (ext_dir / "blau").exists() and not data.exists()


def test_activating_a_module_with_rights_needs_the_countersignature_a_theme_does_not(ext_dir):
    """ADR 0006 Punkt 3.3: Rechte über die Darstellung hinaus erteilen. Ohne K ist das gesperrt, ein Theme nicht."""
    write_ext(ext_dir, "wetter", "skill", {"keywords": ["schirmfrage"], "action": "weather", "query": "Wetter: {text}"},
              permissions=["intent.keywords", "service.weather"])
    core, ws = make_core(extensions={"enabled": True, "active": []}), hud_ws()
    prints = {i["id"]: i["fingerprint"] for i in core.extensions.info()["items"]}
    theme = {"type": "extension_activate", "id": "blau", "fingerprint": prints["blau"]}
    request = {"type": "extension_activate", "id": "wetter", "fingerprint": prints["wetter"]}
    offer = _offer(core, theme, ws)
    assert offer["tier"] == "A" and "mac_b" not in offer
    assert "service.weather" in _offer(core, request, ws)["text"]
    _refused_without_countersignature(core, request, ws)
    assert "wetter" not in {e.id for e in core.extensions.active()}
    core.confirm_gate = ConfirmGate(None)                                   # config/confirm_key fehlt
    [blocked] = ask_hud(core, request, ws)
    assert blocked["ok"] is False and blocked["message"].startswith("Gesperrt: Die Gegenzeichnung fehlt")
    assert _offer(core, theme, ws)["tier"] == "A"
    core.confirm_gate = ConfirmGate(KEY)
    assert confirmed(core, request, ws=ws)[-1]["ok"] is True
    assert "wetter" in {e.id for e in core.extensions.active()}
