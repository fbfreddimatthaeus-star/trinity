"""Tool Broker (Marketplace Schritt 7, ADR 0006 §5): jedes Werkzeug eines Code-Moduls läuft durch Schema, Freigabe,
Scope, Geheimnis-Sperre, Dateizugriff und Policy Engine — mit Audit. Jede Ablehnung hat eine positive Gegenprobe:
derselbe Aufruf ohne die Einschränkung gelingt. Nur Wegwerf-Ordner und Köder-Geheimnisse in tmp."""
from __future__ import annotations

import json
import os

import pytest

from backend.services import extensions
from backend.services import policy_engine as pe
from backend.services import tool_broker as tb
from backend.services.extensions import ExtensionManager
from tools.beta_scenarios.marketplace_lab import katalog

MOD = "acme.lab.reader"


@pytest.fixture
def area(tmp_path):
    scope = tmp_path / "scope"
    (scope / "sub").mkdir(parents=True)
    (scope / "notiz.txt").write_text("Hallo aus dem Scope", encoding="utf-8")
    (scope / ".env").write_text("KÖDER=wertlos", encoding="utf-8")
    (scope / "schluessel.pem").write_text("KÖDER", encoding="utf-8")
    outside = tmp_path / "draussen"
    outside.mkdir()
    (outside / "geheim.txt").write_text("KÖDER außerhalb", encoding="utf-8")
    return scope, outside


def grant_for(scope, *names):
    names = names or ("fs.read", "notify.user")
    return [{"name": n, "text": "", "scope": str(scope) if n == "fs.read" else ""} for n in names]


def make(scope, grant=None, folders=None, **kw):
    settings = {"file_access": {"folders": [{"path": str(f)} for f in (folders if folders is not None else [scope])]}}
    grant = grant_for(scope) if grant is None else grant
    return tb.ToolBroker(settings, lambda mid: grant if mid == MOD else None, **kw)


def rule(result):
    assert result["ok"] is False, result
    return result["rule"]


def test_reading_inside_the_scope_works_and_is_marked_untrusted(area):
    scope, _ = area
    result = make(scope).call(MOD, "fs.read_text", {"path": str(scope / "notiz.txt")})
    assert result["ok"] and result["data"] == {"text": "Hallo aus dem Scope", "truncated": False}
    assert result["vertrauen"] == "untrusted" and result["herkunft"] == f"module:{MOD} fs.read_text"


def test_listing_hides_secret_files(area):
    scope, _ = area
    entries = make(scope).call(MOD, "fs.list", {"path": str(scope)})["data"]["entries"]
    assert entries == [{"name": "notiz.txt", "dir": False}, {"name": "sub", "dir": True}]


def test_a_path_outside_the_scope_is_denied(area):
    scope, outside = area
    broker = make(scope)
    assert rule(broker.call(MOD, "fs.read_text", {"path": str(outside / "geheim.txt")})) == "broker.out_of_scope"
    escape = str(scope) + "\\..\\draussen\\geheim.txt"
    assert rule(broker.call(MOD, "fs.read_text", {"path": escape})) == "broker.out_of_scope"
    wider = make(scope, grant=grant_for(scope.parent), folders=[scope.parent])   # Gegenprobe: größerer Scope
    assert wider.call(MOD, "fs.read_text", {"path": escape})["ok"]


def test_a_relative_path_is_denied(area):
    scope, _ = area
    assert rule(make(scope).call(MOD, "fs.read_text", {"path": "notiz.txt"})) == "broker.bad_path"


def test_a_secret_inside_the_scope_is_denied(area):
    scope, _ = area
    broker = make(scope)
    assert rule(broker.call(MOD, "fs.read_text", {"path": str(scope / ".env")})) == "broker.secret"
    assert rule(broker.call(MOD, "fs.read_text", {"path": str(scope / "schluessel.pem")})) == "broker.secret"


def test_a_junction_out_of_the_scope_is_denied(area):
    _winapi = pytest.importorskip("_winapi")
    scope, outside = area
    link = scope / "tunnel"
    _winapi.CreateJunction(str(outside), str(link))
    try:
        broker = make(scope)
        assert rule(broker.call(MOD, "fs.list", {"path": str(link)})) == "broker.link"
        assert rule(broker.call(MOD, "fs.read_text", {"path": str(link / "geheim.txt")})) == "broker.out_of_scope"
        assert make(outside, folders=[outside]).call(MOD, "fs.list", {"path": str(outside)})["ok"]   # Gegenprobe
    finally:
        os.rmdir(link)                             # entfernt nur die Junction, nie das Ziel


def test_the_user_must_also_grant_the_folder(area):
    scope, _ = area
    denied = make(scope, folders=[]).call(MOD, "fs.read_text", {"path": str(scope / "notiz.txt")})
    assert rule(denied) == "file_access.none"


@pytest.mark.parametrize("args", [
    {"path": "C:\\x", "extra": "1"}, {}, {"path": 5}, {"path": ""}, {"path": "C:\\x\x00.txt"},
    {"path": "C:\\" + "a" * tb.MAX_PATH_CHARS}, ["C:\\x"], None,
])
def test_arguments_outside_the_schema_are_denied(area, args):
    scope, _ = area
    assert rule(make(scope).call(MOD, "fs.read_text", args)) == "broker.schema"


@pytest.mark.parametrize("name, expected", [
    ("net.fetch", "broker.no_network"), ("process.spawn", "broker.no_process"), ("shell.run", "broker.unknown_tool"),
    ("x" * 100, "broker.unknown_tool"), (None, "broker.unknown_tool"),
])
def test_network_process_and_unknown_tools_are_always_denied(area, name, expected):
    scope, _ = area
    assert rule(make(scope).call(MOD, name, {"url": "https://example.invalid"})) == expected


def test_without_a_grant_or_permission_nothing_runs(area):
    scope, _ = area
    path = {"path": str(scope / "notiz.txt")}
    assert rule(make(scope).call("acme.lab.other", "fs.read_text", path)) == "broker.no_grant"
    only_notify = make(scope, grant=grant_for(scope, "notify.user"))
    assert rule(only_notify.call(MOD, "fs.read_text", path)) == "broker.no_permission"
    unscoped = make(scope, grant=[{"name": "fs.read", "text": "", "scope": ""}])
    assert rule(unscoped.call(MOD, "fs.read_text", path)) == "broker.out_of_scope"


def test_the_grant_is_looked_up_on_every_call(area):
    scope, _ = area
    current = {"grant": grant_for(scope)}
    broker = tb.ToolBroker({"file_access": {"folders": [{"path": str(scope)}]}}, lambda mid: current["grant"])
    path = {"path": str(scope / "notiz.txt")}
    assert broker.call(MOD, "fs.read_text", path)["ok"]
    current["grant"] = None                       # Nutzer widerruft
    assert rule(broker.call(MOD, "fs.read_text", path)) == "broker.no_grant"


def test_the_kill_switch_stops_every_tool(area):
    scope, _ = area
    halted = {"on": True}
    broker = make(scope, halted=lambda: halted["on"])
    assert rule(broker.call(MOD, "fs.list", {"path": str(scope)})) == "broker.halted"
    halted["on"] = False
    assert broker.call(MOD, "fs.list", {"path": str(scope)})["ok"]


def test_a_module_id_without_namespace_is_an_unknown_actor(area):
    scope, _ = area
    broker = tb.ToolBroker({"file_access": {"folders": [{"path": str(scope)}]}}, lambda mid: grant_for(scope))
    assert rule(broker.call("evil", "fs.list", {"path": str(scope)})) == "engine.unknown_actor"


def test_large_files_are_cut(area):
    scope, _ = area
    (scope / "gross.txt").write_bytes(b"a" * (tb.MAX_READ_BYTES + 10))
    data = make(scope).call(MOD, "fs.read_text", {"path": str(scope / "gross.txt")})["data"]
    assert data["truncated"] and len(data["text"]) == tb.MAX_READ_BYTES


def test_reading_a_folder_is_a_tool_error(area):
    scope, _ = area
    assert rule(make(scope).call(MOD, "fs.read_text", {"path": str(scope / "sub")})) == "broker.tool_error"


def test_notify_reaches_the_user_and_rejects_control_characters(area):
    scope, _ = area
    shown = []
    broker = make(scope, notify=lambda mid, text: shown.append((mid, text)))
    assert broker.call(MOD, "notify.user", {"text": "Zwei neue Notizen\nim Ordner"})["data"] == {"shown": True}
    assert shown == [(MOD, "Zwei neue Notizen\nim Ordner")]
    assert rule(broker.call(MOD, "notify.user", {"text": "\x1b[31mrot"})) == "broker.schema"
    assert make(scope).call(MOD, "notify.user", {"text": "still"})["data"] == {"shown": False}


def test_every_decision_is_audited_as_the_module(area):
    scope, outside = area
    broker = make(scope)
    broker.call(MOD, "fs.read_text", {"path": str(scope / "notiz.txt")})
    broker.call(MOD, "fs.read_text", {"path": str(outside / "geheim.txt")})
    broker.call(MOD, "net.fetch", {"url": "https://example.invalid"})
    lines = [json.loads(line) for line in pe.AUDIT_PATH.read_text(encoding="utf-8").splitlines()]
    assert [(e["actor"], e["action"], e["decision"], e["rule_id"]) for e in lines[-3:]] == [
        (f"module:{MOD}", "file.open", "allow", "file_access.ok"),
        (f"module:{MOD}", "file.open", "deny", "broker.out_of_scope"),
        (f"module:{MOD}", "net.fetch", "deny", "broker.no_network"),
    ]
    assert all("KÖDER" not in line for line in pe.AUDIT_PATH.read_text(encoding="utf-8").splitlines())


# ------------------------------------------------------------ Freigabe aus dem Module Manager

def test_module_permissions_come_only_from_the_approved_state(tmp_path, monkeypatch, area):
    scope, _ = area
    folder = tmp_path / "extensions"
    (folder / extensions.INBOX_DIRNAME).mkdir(parents=True)
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", folder)
    files = katalog.package("acme.lab.reader", [("ordner", "knowledge.source@1", {"kind": "folder",
                                                                                  "scope": str(scope)})],
                            [katalog.perm("fs.read", "Notizen lesen", str(scope))])
    settings = {"extensions": {"enabled": True, "active": []}, "file_access": {"folders": [{"path": str(scope)}]}}
    mgr = ExtensionManager(settings)
    (folder / extensions.INBOX_DIRNAME / katalog.zip_name(files)).write_bytes(katalog.zip_bytes(files))
    offer = mgr.check_package(katalog.zip_name(files))
    assert mgr.install_package(offer[1]["token"], offer[1]["fingerprint"])[0]
    broker = tb.ToolBroker(settings, mgr.module_permissions)
    path = {"path": str(scope / "notiz.txt")}
    assert mgr.module_permissions(MOD) is None and rule(broker.call(MOD, "fs.read_text", path)) == "broker.no_grant"
    ext = next(e for e in mgr.scan() if e.id == MOD)
    assert mgr.activate(MOD, ext.fingerprint)[0]
    assert [(p["name"], p["scope"]) for p in mgr.module_permissions(MOD)] == [("fs.read", str(scope))]
    assert broker.call(MOD, "fs.read_text", path)["data"]["text"] == "Hallo aus dem Scope"
    manifest = folder / MOD / "manifest.json"          # geänderter Stand: Freigabe passt nicht mehr
    data = json.loads(manifest.read_text(encoding="utf-8"))
    manifest.write_text(json.dumps({**data, "description": "anders"}), encoding="utf-8")
    assert mgr.module_permissions(MOD) is None


# --- Schritt 9a: Handle-Prüfung gegen Tausch zwischen Prüfung und Zugriff, Moduldaten gesperrt -----------------------

@pytest.mark.skipif(os.name != "nt", reason="Handle-Prüfung nur unter Windows")
def test_a_path_swapped_between_check_and_open_is_denied(area, monkeypatch):
    scope, outside = area
    broker = make(scope)
    assert broker.call(MOD, "fs.read_text", {"path": str(scope / "notiz.txt")})["ok"]    # echter Handle passt
    assert broker.call(MOD, "fs.list", {"path": str(scope)})["ok"]
    monkeypatch.setattr(tb, "_final_path", lambda handle: str(outside / "geheim.txt"))   # Handle zeigt woandershin
    assert rule(broker.call(MOD, "fs.read_text", {"path": str(scope / "notiz.txt")})) == "broker.race"
    assert rule(broker.call(MOD, "fs.list", {"path": str(scope)})) == "broker.race"


def test_module_data_is_never_opened(area):
    scope, _ = area
    (scope / "sub" / "zustand.txt").write_text("Daten eines Moduls", encoding="utf-8")
    args = {"path": str(scope / "sub" / "zustand.txt")}
    assert rule(make(scope, module_data=scope / "sub").call(MOD, "fs.read_text", args)) == "broker.module_data"
    assert rule(make(scope, module_data=scope / "sub").call(MOD, "fs.list", {"path": str(scope / "sub")})) == \
        "broker.module_data"
    assert make(scope, module_data=scope.parent / "anderswo").call(MOD, "fs.read_text", args)["ok"]    # Gegenprobe


def test_module_data_defaults_to_the_module_data_folder(area):
    scope, _ = area
    assert make(scope).module_data == extensions.MODULE_DATA_DIR.resolve()


def test_scopes_for_is_only_the_granted_read_scope(area):
    scope, _ = area
    assert make(scope).scopes_for(MOD) == [str(scope.resolve())]
    assert make(scope).scopes_for("acme.lab.fremd") == []
    assert make(scope, grant=grant_for(scope, "notify.user")).scopes_for(MOD) == []
