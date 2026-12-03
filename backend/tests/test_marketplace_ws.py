"""WebSocket-Vertrag für Marketplace-Katalog, Installation und Modulinformationen (Schritt 10)."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

from backend.services import extensions as extensions_module
from backend.tests.test_main_panels import ask, ask_hud, confirmed, hud_ws, make_core


def test_marketplace_get_states_none_ok_blocked_offline(tmp_path):
    core = make_core(tmp_path)

    # 1) none / unconfigured
    core.extensions.catalog_info = MagicMock(
        return_value={
            "enabled": True,
            "channel": "stable",
            "code_modules_enabled": True,
            "sources_configured": False,
            "status": "none",
            "message": "Keine Katalogquelle konfiguriert.",
            "verified_at": "",
            "notices": [],
            "entries": [],
        }
    )
    reply_none = ask(core, {"type": "marketplace_get"})[0]
    assert reply_none["type"] == "marketplace_info"
    assert reply_none["status"] == "none"
    assert reply_none["entries"] == []

    # 2) ok
    core.extensions.catalog_info.return_value = {
        "enabled": True,
        "channel": "stable",
        "code_modules_enabled": True,
        "sources_configured": True,
        "status": "ok",
        "message": "Katalog geprüft.",
        "verified_at": "2026-12-03T12:00:00Z",
        "notices": [],
        "entries": [
            {
                "id": "demo-mod",
                "name": "demo-mod",
                "version": "1.2.0",
                "publisher": "Trinity Lab",
                "channel": "stable",
                "length": 1024,
                "sha256": "abc123",
                "kind": "tool",
                "description": "Demo-Werkzeug",
                "license": "MIT",
                "installed_version": "",
                "installed_status": "",
                "update_available": False,
                "can_install": True,
            }
        ],
    }
    reply_ok = ask(core, {"type": "marketplace_get"})[0]
    assert reply_ok["type"] == "marketplace_info"
    assert reply_ok["status"] == "ok"
    assert len(reply_ok["entries"]) == 1
    assert reply_ok["entries"][0]["kind"] == "tool"
    assert reply_ok["entries"][0]["can_install"] is True

    # 3) blocked
    core.extensions.catalog_info.return_value = {
        "enabled": True,
        "channel": "stable",
        "code_modules_enabled": True,
        "sources_configured": True,
        "status": "blocked",
        "message": "Katalogsignatur ungültig.",
        "verified_at": "",
        "notices": ["Signaturprüfung fehlgeschlagen"],
        "entries": [],
    }
    reply_blocked = ask(core, {"type": "marketplace_get"})[0]
    assert reply_blocked["status"] == "blocked"
    assert "signatur" in reply_blocked["message"].lower()

    # 4) offline
    core.extensions.catalog_info.return_value = {
        "enabled": True,
        "channel": "stable",
        "code_modules_enabled": True,
        "sources_configured": True,
        "status": "offline",
        "message": "Katalog offline – zuletzt geprüfter Stand.",
        "verified_at": "2026-12-02T12:00:00Z",
        "notices": ["Netzwerk nicht erreichbar"],
        "entries": [],
    }
    reply_offline = ask(core, {"type": "marketplace_get"})[0]
    assert reply_offline["status"] == "offline"


def test_marketplace_refresh_and_revoked_auto_stop(tmp_path):
    core = make_core(tmp_path)
    core.extensions.catalog_refresh = MagicMock(
        return_value={
            "ok": True,
            "status": "ok",
            "message": "Katalog aktualisiert.",
            "stopped": ["revoked-mod"],
            "notices": ["Modul revoked-mod zurückgezogen und gestoppt."],
        }
    )
    core.extensions.catalog_info = MagicMock(
        return_value={
            "enabled": True,
            "channel": "stable",
            "code_modules_enabled": True,
            "sources_configured": True,
            "status": "ok",
            "message": "Katalog aktualisiert.",
            "verified_at": "2026-12-03T12:05:00Z",
            "notices": ["Modul revoked-mod zurückgezogen und gestoppt."],
            "entries": [],
        }
    )

    reply = ask(core, {"type": "marketplace_refresh"})[0]
    assert reply["type"] == "marketplace_info"
    assert reply["status"] == "ok"
    broadcast_types = [call.args[0]["type"] for call in core.broadcast.call_args_list]
    assert "extensions_info" in broadcast_types


def test_marketplace_install_confirm_flow_killswitch_and_junior(tmp_path):
    core = make_core(tmp_path)
    core.extensions.catalog_check = MagicMock(
        return_value=("demo-mod 1.2.0 installieren?", {"token": "tok-1", "fingerprint": "fp-1"})
    )
    core.extensions.install_package = MagicMock(return_value=(True, "demo-mod 1.2.0 installiert."))
    core.extensions.catalog_info = MagicMock(
        return_value={
            "enabled": True,
            "channel": "stable",
            "code_modules_enabled": True,
            "sources_configured": True,
            "status": "ok",
            "message": "Katalog geprüft.",
            "verified_at": "",
            "notices": [],
            "entries": [],
        }
    )

    # 1) Full confirm_offer -> nonce -> extension_result + marketplace_info + broadcast
    res = confirmed(core, {"type": "marketplace_install", "name": "demo-mod"})
    assert [m["type"] for m in res] == ["extension_result", "marketplace_info"]
    msg = res[0]
    assert msg["action"] == "marketplace_install"
    assert msg["ok"] is True
    core.extensions.install_package.assert_called_once_with("tok-1", "fp-1")
    broadcast_types = [call.args[0]["type"] for call in core.broadcast.call_args_list]
    assert "extensions_info" in broadcast_types

    # 2) Kill-switch / blocked installation returns ok=False cleanly
    core.extensions.install_package = MagicMock(
        return_value=(False, "Marketplace-Installation durch Kill-Switch deaktiviert.")
    )
    res_blocked = confirmed(core, {"type": "marketplace_install", "name": "demo-mod"})
    assert res_blocked[0]["type"] == "extension_result"
    assert res_blocked[0]["action"] == "marketplace_install"
    assert res_blocked[0]["ok"] is False
    assert "Kill-Switch" in res_blocked[0]["message"]

    # 3) Junior-Mode blocks marketplace_install before confirm_offer
    core_junior = make_core(tmp_path, junior={"enabled": True})
    ws = hud_ws()
    junior_reply = ask_hud(core_junior, {"type": "marketplace_install", "name": "demo-mod"}, ws)
    assert junior_reply[0]["type"] == "panel_error"


def test_extensions_info_includes_kind_and_runnable(tmp_path, monkeypatch):
    ext_dir = tmp_path / "extensions"
    mod_dir = ext_dir / "hello-tool"
    mod_dir.mkdir(parents=True)
    (mod_dir / "manifest.json").write_text(
        json.dumps(
            {
                "id": "hello-tool",
                "name": "Hello Tool",
                "version": "1.0.0",
                "kind": "tool",
                "license": "MIT",
                "entry": "run.py",
                "permissions": [],
            }
        ),
        encoding="utf-8",
    )
    (mod_dir / "run.py").write_text("def run(ctx):\n    return {'ok': True}\n", encoding="utf-8")
    monkeypatch.setattr(extensions_module, "EXTENSIONS_DIR", ext_dir)

    core = make_core(tmp_path, extensions={"enabled": True, "code_modules": True})
    reply = ask(core, {"type": "extensions_get"})[0]
    assert reply["type"] == "extensions_info"
    items = [it for it in reply["items"] if it["id"] == "hello-tool"]
    assert len(items) == 1
    assert items[0]["kind"] == "tool"
    assert items[0]["license"] == "MIT"
    assert isinstance(items[0]["runnable"], bool)
