"""Zieldatei 44 — Datenübersicht, abgeleitete Daten im Backup, Prüfung vor und nach einer Migration (PROTOTYP 2026-11-21)."""
from __future__ import annotations

import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

from backend.main import panel_settings_patch
from backend.services import backup, data_overview, self_optimize
from backend.services.data_overview import grant_id
from backend.tests.test_backup import GROQ_KEY, ask, install, merge_writer, service, write
from backend.tests.test_main import make_core

PREVIEW = "Vorschau-Satz-der-nie-ins-Panel-darf"
SHA = "ab" * 32


def with_index(root: Path) -> None:
    write(root / "vault" / "rag_index" / "own" / "chroma.sqlite3", b"index-daten")
    write(root / "vault" / "rag_index" / "own" / "seg" / "data.bin", b"\x00\x01")


def names_in(root: Path, name: str) -> set[str]:
    with zipfile.ZipFile(root / "outputs" / "backups" / name) as zf:
        return set(zf.namelist())


def manifest_of(root: Path, name: str) -> dict:
    with zipfile.ZipFile(root / "outputs" / "backups" / name) as zf:
        return json.loads(zf.read(backup.MANIFEST))


# ── abgeleitete Daten im Backup (44.4) ──────────────────────────────────────

def test_create_skips_the_search_index_by_default(tmp_path):
    install(tmp_path)
    with_index(tmp_path)
    made = service(tmp_path).create()
    assert made["ok"] is True, made
    assert not [n for n in names_in(tmp_path, made["name"]) if "rag_index" in n]
    skipped = [s for s in made["skipped"] if s.get("path") == "vault/rag_index"]
    assert skipped and skipped[0]["files"] == 2 and "abgeleitet" in skipped[0]["reason"]


def test_create_with_derived_marks_index_entries(tmp_path):
    install(tmp_path)
    with_index(tmp_path)
    made = service(tmp_path).create(derived=True)
    entries = {e["path"]: e for e in manifest_of(tmp_path, made["name"])["files"]}
    assert entries["vault/rag_index/own/chroma.sqlite3"]["derived"] is True
    assert "derived" not in entries["vault/identity.md"]
    assert service(tmp_path).check(made["name"])["ok"] is True       # zusätzliches Feld bricht die Prüfung nicht


def test_restore_never_writes_derived_data_even_from_unmarked_backups(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    install(a)
    install(b)
    with_index(a)
    made = service(a).create(derived=True)
    # altes Backup ohne Markierung nachbauen: `derived` aus dem Manifest entfernen
    src = a / "outputs" / "backups" / made["name"]
    with zipfile.ZipFile(src) as zf:
        members = {n: zf.read(n) for n in zf.namelist()}
    manifest = json.loads(members[backup.MANIFEST])
    for entry in manifest["files"]:
        entry.pop("derived", None)
    members[backup.MANIFEST] = json.dumps(manifest).encode("utf-8")
    (b / "outputs" / "backups").mkdir(parents=True)
    with zipfile.ZipFile(b / "outputs" / "backups" / made["name"], "w") as zf:
        for n, data in members.items():
            zf.writestr(n, data)
    restored = service(b, settings_writer=merge_writer(b / "config" / "settings.json"),
                       settings_filter=panel_settings_patch).restore(made["name"], confirm=True)
    assert restored["ok"] is True, restored
    assert restored["derived_skipped"] == 2
    assert not (b / "vault" / "rag_index").exists()
    assert restored["check_after"]["ok"] is True and restored["check_after"]["files"] > 0


def test_check_after_reports_missing_and_changed_files(tmp_path):
    install(tmp_path)
    svc = service(tmp_path)
    manifest = {"files": [{"path": "vault/identity.md", "sha256": "0" * 64, "size": 1},
                          {"path": "vault/fehlt.md", "sha256": "0" * 64, "size": 1},
                          {"path": "vault/rag_index/own/x", "sha256": "0" * 64, "size": 1},
                          {"path": "settings/settings.json", "sha256": "0" * 64, "size": 1}]}
    result = svc._check_after(manifest, ["vault", "settings"], {"vault/identity.md": tmp_path / "vault" / "identity.md"})
    assert result["ok"] is False and result["files"] == 2
    assert result["problems"] == ["vault/identity.md: nach dem Zurückspielen anders", "vault/fehlt.md: nicht zurückgespielt"]


# ── Prüfen vor einer Migration (44.4) ───────────────────────────────────────

def test_plan_lists_contents_paths_and_models_without_values(tmp_path):
    install(tmp_path)
    settings_path = tmp_path / "config" / "settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    secret_dir = "C:\\Geheim-Ordner-Name-xyz"
    settings["memory"]["vault_path"] = str(tmp_path / "vault")
    settings["file_access"] = {"folders": [{"path": secret_dir, "write": False}]}
    settings["share"] = {"target": "\\\\fremder-server\\freigabe"}
    settings["local_llm"] = {"primary_model": "qwen2.5:7b", "fallback_model": "llama3.1:8b", "enabled": True}
    write(settings_path, settings)
    with_index(tmp_path)
    svc = service(tmp_path, settings_filter=panel_settings_patch)
    made = svc.create()
    plan = svc.plan(made["name"])
    assert plan["ok"] is True, plan
    areas = {a["area"]: a for a in plan["areas"]}
    assert areas["vault"]["restore"] is True and areas["vault"]["derived"] == 0
    assert "Schlüssel und Tokens (eigenes Verfahren, Abschnitt 4.4)" in plan["never"]
    assert plan["settings"]["restored"] >= 1 and isinstance(plan["settings"]["kept_here"], int)
    paths = {p["key"]: p for p in plan["paths"]}
    assert paths["memory.vault_path"]["missing"] == 0
    assert paths["file_access.folders[].path"] == {"key": "file_access.folders[].path", "count": 1, "missing": 1,
                                                   "unchecked": 0}
    assert paths["share.target"]["unchecked"] == 1 and paths["share.target"]["missing"] == 0
    assert plan["models"] == ["llama3.1:8b", "qwen2.5:7b"]
    dumped = json.dumps(plan)
    assert secret_dir not in dumped and "fremder-server" not in dumped and GROQ_KEY not in dumped


def test_plan_refuses_unknown_names(tmp_path):
    assert service(tmp_path).plan("../x.zip")["ok"] is False
    assert service(tmp_path).plan("gibt-es-nicht.zip")["ok"] is False


def test_unc_paths_are_never_touched(tmp_path, monkeypatch):
    touched = []
    original = Path.exists

    def spy(self):
        touched.append(str(self))
        return original(self)

    monkeypatch.setattr(Path, "exists", spy)
    result = backup._path_settings({"a": "\\\\server\\share\\x", "b": "C:\\nicht-da-xyz"})
    assert [p["key"] for p in result] == ["a", "b"]
    assert not [t for t in touched if "server" in t]


# ── Datenübersicht (44.2/44.3) ───────────────────────────────────────────────

def test_transfers_whitelist_drops_preview_and_hash():
    now = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)
    events = [
        {"type": "outbound_request", "timestamp": (now - timedelta(days=40)).isoformat(), "provider": "groq",
         "decision": "gesendet"},
        {"type": "outbound_request", "timestamp": (now - timedelta(days=1)).isoformat(), "provider": "groq",
         "model": "m", "task_type": "chat", "policy": "p", "decision": "gesendet", "chars_after": 12,
         "redactions": {"email": 2, "key": 1}, "preview": PREVIEW, "payload_sha256": SHA},
        {"type": "outbound_request", "timestamp": (now - timedelta(hours=1)).isoformat(), "provider": "openrouter",
         "decision": "geblockt", "preview": ""},
        {"type": "interaction", "timestamp": now.isoformat(), "text": PREVIEW},
        "kaputt",
    ]
    result = data_overview.transfers(events, now=now)
    assert result["total"] == 2
    assert result["providers"] == [{"provider": "groq", "sent": 1, "blocked": 0},
                                   {"provider": "openrouter", "sent": 0, "blocked": 1}]
    assert result["recent"][0]["provider"] == "openrouter"
    assert result["recent"][1]["redactions"] == 3 and result["recent"][1]["chars_after"] == 12
    for row in result["recent"]:
        assert set(row) <= {"time", "redactions", *data_overview.TRANSFER_FIELDS}
    dumped = json.dumps(result)
    assert PREVIEW not in dumped and SHA not in dumped


def test_grants_date_folders_only_when_logged():
    folders = [{"path": "C:\\Daten\\A", "write": True, "cloud": False}, {"path": "C:\\Daten\\B"}]
    events = [{"type": "file_access", "timestamp": "2026-11-21T10:00:00+00:00", "granted": grant_id("c:\\daten\\a")},
              {"type": "extension", "action": "activate", "ok": True, "id": "wetter",
               "timestamp": "2026-11-20T09:00:00+00:00"}]
    items = data_overview.grants(
        folders=folders, events=events,
        extensions=[{"id": "wetter", "name": "Wetter", "permissions": [{"name": "network", "text": "x"}]}],
        devices=[{"name": "Handy", "capabilities": ["chat"], "created_at": "2026-11-01"}],
        agents=[{"id": "a1", "name": "Koch", "memory_areas": {"Rezepte": "write"}, "created_at": "2026-11-02"}],
        dev_mode={"since": "2026-11-21T08:00", "until": "2026-11-21T09:00"})
    by = {i["label"]: i for i in items}
    assert by["Ordner C:\\Daten\\A"]["since"].startswith("2026-11-21") and by["Ordner C:\\Daten\\A"]["note"] == ""
    assert "lesen und schreiben" in by["Ordner C:\\Daten\\A"]["detail"]
    assert by["Ordner C:\\Daten\\B"]["since"] == "" and by["Ordner C:\\Daten\\B"]["note"] == data_overview.UNDATED
    assert by["Erweiterung Wetter"]["since"].startswith("2026-11-20") and by["Erweiterung Wetter"]["detail"] == "network"
    assert by["Gerät Handy"]["detail"] == "chat"
    assert by["Agent Koch"]["detail"] == "Rezepte (schreiben)"
    assert by["Entwicklermodus"]["detail"] == "bis 2026-11-21T09:00"


def test_stores_count_files_and_skip_index_in_vault(tmp_path):
    install(tmp_path)
    with_index(tmp_path)
    items = data_overview.stores(vault=tmp_path / "vault", project_root=tmp_path, code_index=None, folders=2,
                                 secrets=3, plaintext=1)
    by = {i["label"]: i for i in items}
    assert by["Gedächtnis (Vault)"]["files"] == 3          # identity, Fakten, Ziele/.archiv — ohne Index/.trash/.obsidian
    assert by["Suchindex des Gedächtnisses"]["files"] == 2 and by["Suchindex des Gedächtnisses"]["kind"] == "derived"
    assert by["Papierkorb des Vaults"]["files"] == 1
    assert by["Suchindex des eigenen Aufbaus"]["exists"] is False
    assert by["Zugangsdaten"]["count"] == 3 and "1 noch im Klartext" in by["Zugangsdaten"]["note"]
    assert by["Freigegebene Ordner"]["count"] == 2


def test_dir_stats_caps(tmp_path, monkeypatch):
    for i in range(5):
        write(tmp_path / f"{i}.txt", "x")
    monkeypatch.setattr(data_overview, "MAX_FILES", 3)
    stats = data_overview.dir_stats(tmp_path)
    assert stats["files"] == 3 and stats["capped"] is True


# ── TrinityCore / WebSocket ──────────────────────────────────────────────────

def test_privacy_info_contains_overview_without_preview_or_keys(tmp_path):
    self_optimize.log_event("outbound_request", provider="groq", decision="gesendet", preview=PREVIEW,
                            payload_sha256=SHA, chars_after=5)
    core = make_core()
    core.settings.setdefault("api_providers", {})["groq"] = {"api_key": GROQ_KEY, "enabled": True}
    reply = ask(core, {"type": "privacy_get"})[0]
    assert reply["type"] == "privacy_info"
    assert {s["kind"] for s in reply["stores"]} >= {"original", "memory", "derived", "temp", "config", "secrets"}
    assert reply["transfers"]["total"] >= 1 and reply["transfers"]["providers"][0]["provider"] == "groq"
    assert isinstance(reply["grants"], list)
    dumped = json.dumps(reply)
    assert PREVIEW not in dumped and SHA not in dumped and GROQ_KEY not in dumped


def test_ws_backup_plan_adds_components(tmp_path):
    install(tmp_path)
    core = make_core()
    core.backup = service(tmp_path)
    core.local.health = MagicMock(return_value={"reachable": False, "models": []})
    created = ask(core, {"type": "backup_create", "areas": ["vault", "settings"]})[-1]
    reply = ask(core, {"type": "backup_plan", "name": created["name"]})[-1]
    assert reply["type"] == "backup_result" and reply["action"] == "plan" and reply["ok"] is True, reply
    labels = {c["label"]: c["ok"] for c in reply["components"]}
    assert labels["Lokale Modelle (Ollama)"] is False and "Gedächtnis-Ordner" in labels
    unknown = ask(core, {"type": "backup_plan", "name": "../x.zip"})[-1]
    assert unknown["ok"] is False


def test_ws_backup_create_sends_derived_only_when_asked(tmp_path):
    install(tmp_path)
    with_index(tmp_path)
    core = make_core()
    core.backup = service(tmp_path)
    plain = ask(core, {"type": "backup_create", "areas": ["vault"]})[-1]
    assert not [n for n in names_in(tmp_path, plain["name"]) if "rag_index" in n]
    full = ask(core, {"type": "backup_create", "areas": ["vault"], "derived": True, "label": "x"})[-1]
    assert [n for n in names_in(tmp_path, full["name"]) if "rag_index" in n]


def test_file_access_add_logs_grant_hash(tmp_path, monkeypatch):
    core = make_core()
    monkeypatch.setattr("backend.main.update_settings", lambda patch: True)
    folder = tmp_path / "Freigabe"
    folder.mkdir()
    reply = ask(core, {"type": "file_access_add", "path": str(folder)})
    assert reply[0]["ok"] is True, reply
    logged = [e for e in self_optimize._read_interactions() if e.get("type") == "file_access"]
    assert logged and logged[-1]["granted"] == grant_id(reply[0]["folders"][-1]["path"])
    assert str(folder) not in json.dumps(logged)
