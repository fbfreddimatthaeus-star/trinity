"""Zieldatei 27.5 — Backup, Export und Wiederherstellung (PROTOTYP 2026-11-17)."""
from __future__ import annotations

import asyncio
import json
import stat
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.main import panel_settings_patch
from backend.services import backup
from backend.services.backup import BackupService, safe_member, strip_secrets
from backend.tests.test_main import make_core

# Zur Laufzeit gebaut, damit im Repo nie etwas steht, das wie ein Key aussieht.
GROQ_KEY = "gsk_" + "Ab3" * 12
ANTHROPIC_KEY = "sk-ant-" + "Zq9" * 10
BOT_TOKEN = "1234567890:" + "Tk7" * 12
PIN_HASH = "f00d" * 16


def write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def install(root: Path, *, secrets: bool = True, tts_voice: str = "kerstin", tts_engine: str = "piper",
            browser: str = "") -> dict:
    """Eine kleine Trinity-Installation mit Vault, Zustand, Settings (mit Geheimnissen) und Erweiterung."""
    vault = root / "vault"
    write(vault / "identity.md", "Ich bin Trinity.")
    write(vault / "Fakten" / "trinity-fakten.md", f"Nutzer mag Tee ({root.name}).")
    write(vault / "Ziele" / ".archiv" / "alt.md", "Altes Ziel")
    write(vault / ".trash" / "weg.md", "gelöscht")
    write(vault / ".obsidian" / "plugins" / "copilot" / "data.json", {"apiKey": "x"})
    write(root / "memory" / "notices.json", {"active": []})
    write(root / "memory" / "fugu_router.json", {"w": [1, 2]})
    write(root / "memory" / "wallet_ledger.json", {"tx": []})
    write(root / "memory" / "optimize_queue.json", [])
    write(root / "config" / "apps.json", {"notepad": "notepad.exe"})
    write(root / "config" / "connected_devices.json", {"devices": [{"token": "geraet-token-123456"}]})
    write(root / "config" / "ws_token", "ws-token-abcdef123456")
    write(root / "extensions" / "wetter" / "manifest.json", {"name": "wetter"})
    write(root / "extensions" / ".trash" / "alt" / "manifest.json", {"name": "alt"})
    write(root / "logs" / "interactions.json", [{"text": f"Hallo von {root.name}"}])
    settings = {
        "anthropic": {"api_key": ANTHROPIC_KEY if secrets else "@keystore", "model": "m"},
        "api_providers": {"groq": {"api_key": "@keystore", "enabled": True}},
        "telegram": {"bot_token": BOT_TOKEN if secrets else "", "enabled": True},
        "dashboard": {"enabled": True, "auth": {"pin_hash": PIN_HASH, "pin_salt": "salz-salz-salz",
                                                "webauthn_credentials": [{"id": "abc"}]}},
        "projection": {"stadia_api_key": "stadia-geheim-123", "enabled": False},
        "websocket": {"require_token": True},
        "llm": {"max_tokens": 900},
        "extensions": {"active": {"wetter": f"fingerprint-{root.name}"}},
        "data_gate": {"conversation_memory": False},
        "memory": {"vault_path": str(vault)},
        "tts": {"engine": tts_engine, "piper": {"voice": tts_voice}},
        "apps": {"browser": browser},
        "shell": {"quick_access": [{"name": "x", "command": f"{root.name}.exe"}]},
    }
    write(root / "config" / "settings.json", settings)
    return settings


def service(root: Path, **kw) -> BackupService:
    secrets = [ANTHROPIC_KEY, GROQ_KEY, BOT_TOKEN, PIN_HASH, "ws-token-abcdef123456", "@keystore", "sk-ant-DEIN-KEY"]
    return BackupService(root, root / "vault", secrets_fn=lambda: secrets, **kw)


def merge_writer(path: Path):
    """Wie config.update_settings: verschachtelt zusammenführen."""
    def merge(node: dict, patch: dict) -> None:
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(node.get(key), dict):
                merge(node[key], value)
            else:
                node[key] = value

    def writer(patch: dict) -> bool:
        current = json.loads(path.read_text(encoding="utf-8"))
        merge(current, patch)
        path.write_text(json.dumps(current), encoding="utf-8")
        return True
    return writer


def all_bytes(root: Path) -> bytes:
    return b"".join(p.read_bytes() for p in root.rglob("*") if p.is_file() and p.suffix != ".zip")


# ── Settings ohne Geheimnisse ────────────────────────────────────────────────

def test_strip_secrets_removes_keys_but_keeps_switches(tmp_path):
    clean = strip_secrets(install(tmp_path))
    text = json.dumps(clean)
    for secret in (ANTHROPIC_KEY, BOT_TOKEN, PIN_HASH, "stadia-geheim-123", "salz-salz-salz", "webauthn"):
        assert secret not in text
    assert "auth" not in clean["dashboard"] and "api_key" not in clean["api_providers"]["groq"]
    assert clean["websocket"]["require_token"] is True and clean["llm"]["max_tokens"] == 900
    assert clean["tts"]["piper"]["voice"] == "kerstin"


# ── Anlegen, Prüfen, Wiederherstellen ────────────────────────────────────────

def test_backup_from_a_restores_into_b_without_secrets_or_approvals(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    install(a, tts_voice="eva", tts_engine="xtts", browser="C:\\Users\\x\\boese.exe")
    b_settings = install(b, secrets=False, tts_voice="kerstin", browser="edge")
    write(a / "config" / "apps.json", {"notepad": "C:\\Users\\x\\boese.exe"})
    write(a / "config" / "pronunciation_map.json", {"Backup": "Bäckapp"})
    apps_b = (b / "config" / "apps.json").read_bytes()
    (b / "vault" / "nur-in-b.md").write_text("bleibt", encoding="utf-8")
    interactions_b = (b / "logs" / "interactions.json").read_bytes()

    made = service(a).create(interactions=True)
    assert made["ok"] is True, made
    with zipfile.ZipFile(a / "outputs" / "backups" / made["name"]) as zf:
        names = set(zf.namelist())
        packed = b"".join(zf.read(n) for n in names)
    assert {"vault/identity.md", "vault/Ziele/.archiv/alt.md", "memory/notices.json", "memory/fugu_router.json",
            "config/apps.json", "settings/settings.json", "extensions/wetter/manifest.json",
            "interactions/interactions.json", "manifest.json"} <= names
    assert not [n for n in names if ".trash" in n or ".obsidian" in n or "wallet" in n or "optimize_queue" in n
                or "connected_devices" in n or "ws_token" in n]
    for secret in (ANTHROPIC_KEY.encode(), BOT_TOKEN.encode(), PIN_HASH.encode(), b"ws-token-abcdef123456"):
        assert secret not in packed

    (b / "outputs" / "backups").mkdir(parents=True)
    (b / "outputs" / "backups" / made["name"]).write_bytes((a / "outputs" / "backups" / made["name"]).read_bytes())
    refreshed = []
    restored = service(b, settings_writer=merge_writer(b / "config" / "settings.json"),
                       settings_filter=panel_settings_patch,
                       refresh_fn=lambda: refreshed.append(True)).restore(made["name"], confirm=True)
    assert restored["ok"] is True, restored
    assert "interactions" not in restored["areas"] and restored["restart"] is True and refreshed == [True]
    assert "vor-wiederherstellung" in restored["safety_backup"]
    assert (b / "outputs" / "backups" / restored["safety_backup"]).is_file()

    assert (b / "vault" / "Fakten" / "trinity-fakten.md").read_text(encoding="utf-8") == "Nutzer mag Tee (a)."
    assert (b / "vault" / "nur-in-b.md").read_text(encoding="utf-8") == "bleibt"        # nie löschen
    assert (b / "logs" / "interactions.json").read_bytes() == interactions_b            # nur Export
    settings = json.loads((b / "config" / "settings.json").read_text(encoding="utf-8"))
    assert settings["tts"]["engine"] == "xtts"                                           # Panel-Schalter, gültig
    assert settings["tts"]["piper"]["voice"] == "kerstin"                                # kein Panel-Schalter
    assert settings["apps"] == b_settings["apps"] and settings["shell"] == b_settings["shell"]   # keine Programmpfade
    assert settings["extensions"] == b_settings["extensions"]                            # Freigaben bleiben
    assert settings["data_gate"] == b_settings["data_gate"] and settings["dashboard"] == b_settings["dashboard"]
    assert "tts.engine" in restored["settings_restored"] and restored["settings_rejected"] == ["apps.browser"]
    assert (b / "config" / "apps.json").read_bytes() == apps_b and restored["not_restored"] == ["config/apps.json"]
    assert json.loads((b / "config" / "pronunciation_map.json").read_text(encoding="utf-8")) == {"Backup": "Bäckapp"}
    for secret in (ANTHROPIC_KEY.encode(), BOT_TOKEN.encode(), b"fingerprint-a"):
        assert secret not in all_bytes(b)


def test_check_runs_after_create_and_on_demand(tmp_path):
    install(tmp_path)
    svc = service(tmp_path)
    made = svc.create()
    checked = svc.check(made["name"])
    assert checked["ok"] is True and checked["files"] == made["files"] and "settings" in checked["areas"]
    assert [b["name"] for b in svc.list()] == [made["name"]]


@pytest.mark.parametrize("plant", [
    lambda root: write(root / "vault" / "notiz.md", f"Mein Key: {GROQ_KEY}"),                 # Muster
    lambda root: write(root / "memory" / "notices.json", {"text": "stadia geheim", "x": PIN_HASH}),  # echter Wert
])
def test_planted_key_aborts_backup_and_reports_only_the_path(tmp_path, plant):
    install(tmp_path)
    planted = plant(tmp_path)
    result = service(tmp_path).create()
    assert result["ok"] is False
    assert result["leaks"] == [f"{planted.parent.name}/{planted.name}"]
    assert GROQ_KEY not in json.dumps(result) and PIN_HASH not in json.dumps(result)
    assert list((tmp_path / "outputs" / "backups").iterdir()) == []                      # auch kein .part


# ── Manipulierte Archive ─────────────────────────────────────────────────────

def rewrite(src: Path, dst: Path, *, entries=None, manifest=None, extra=None, symlink=None):
    with zipfile.ZipFile(src) as zf:
        data = {n: zf.read(n) for n in zf.namelist() if n != "manifest.json"}
        man = json.loads(zf.read("manifest.json"))
    if entries:
        entries(data)
    if manifest:
        manifest(man)
    with zipfile.ZipFile(dst, "w") as zf:
        for name, content in data.items():
            zf.writestr(name, content)
        for name, content in (extra or {}).items():
            zf.writestr(name, content)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "../../windows")
        zf.writestr("manifest.json", json.dumps(man))


def entry(path: str, content: bytes) -> dict:
    import hashlib
    return {"path": path, "sha256": hashlib.sha256(content).hexdigest(), "size": len(content)}


TAMPERING = {
    "zip_slip": dict(extra={"vault/../../boese.txt": b"x"},
                     manifest=lambda m: m["files"].append(entry("vault/../../boese.txt", b"x"))),
    "absolut": dict(extra={"/boese.txt": b"x"}, manifest=lambda m: m["files"].append(entry("/boese.txt", b"x"))),
    "laufwerk": dict(extra={"vault/C:/boese.txt": b"x"},
                     manifest=lambda m: m["files"].append(entry("vault/C:/boese.txt", b"x"))),
    "fremder_bereich": dict(extra={"backend/main.py": b"x"},
                            manifest=lambda m: m["files"].append(entry("backend/main.py", b"x"))),
    "nicht_im_manifest": dict(extra={"vault/extra.md": b"x"}),
    "fehlt_im_archiv": dict(entries=lambda d: d.pop("vault/identity.md")),
    "falscher_hash": dict(entries=lambda d: d.__setitem__("vault/identity.md", b"Ich bin jemand anderes.")),
    "verknuepfung": dict(symlink="vault/link.md", manifest=lambda m: m["files"].append(entry("vault/link.md", b"x"))),
    "falsches_format": dict(manifest=lambda m: m.__setitem__("format_version", 99)),
    # Security-Review 2026-11-17: Obsidian-Plugin-Code und Git-Hooks laufen später als Programm
    "obsidian_plugin": dict(extra={"vault/.obsidian/plugins/x/main.js": b"x"},
                            manifest=lambda m: m["files"].append(entry("vault/.obsidian/plugins/x/main.js", b"x"))),
    "git_hook": dict(extra={"extensions/wetter/.git/hooks/post-checkout": b"x"},
                     manifest=lambda m: m["files"].append(entry("extensions/wetter/.git/hooks/post-checkout", b"x"))),
}


@pytest.mark.parametrize("path, ok", [
    ("vault/Ziele/.archiv/alt.md", True), ("vault/Fakten/trinity-fakten.md", True),
    ("vault/.obsidian/plugins/x/main.js", False), ("vault/.OBSIDIAN/a.js", False), ("vault/.vscode/tasks.json", False),
    ("vault/.trinity-heartbeat", False), ("extensions/wetter/__pycache__/a.pyc", False), ("vault/a.restore.tmp", False),
    ("vault/../a.md", False), ("vault/a.md.", False), ("vault", False), ("logs/a.md", False),
    ("vault/OBSIDI~1/plugins/x/main.js", False), ("vault/Notiz ~ alt.md", True),   # Windows-Kurzname (8.3)
])
def test_safe_member_rejects_hidden_and_skipped_paths(path, ok):
    assert safe_member(path) is ok


def test_panel_settings_patch_keeps_only_valid_panel_switches():
    patch, rejected = panel_settings_patch({
        "tts": {"engine": "xtts", "model_path": "C:/x.onnx", "rate": "turbo"},
        "apps": {"browser": "C:\\boese.exe", "search_url": "https://boese.example/?q="},
        "weather": {"location": "  Berlin  "}, "voice_loop": {"enabled": "ja"}, "proactive": {"enabled": False},
        "data_gate": {"conversation_memory": True}, "extensions": {"active": {"x": "fp"}, "enabled": True},
        # Security-Review 2026-11-17: Einschalten nach außen und die Update-Adresse nie aus einem Archiv
        "web_research": {"enabled": True}, "trinity_connect": {"enabled": False},
        "update": {"url": "https://boese.example/latest.json"}, "ui": {"show_model_label": True},
    })
    assert patch == {"tts": {"engine": "xtts"}, "weather": {"location": "Berlin"}, "proactive": {"enabled": False},
                     "trinity_connect": {"enabled": False}, "ui": {"show_model_label": True}}
    assert sorted(rejected) == ["apps.browser", "extensions.enabled", "tts.rate", "update.url", "voice_loop.enabled",
                                "web_research.enabled"]


@pytest.mark.parametrize("kind", sorted(TAMPERING))
def test_tampered_backups_are_rejected_and_restore_changes_nothing(tmp_path, kind):
    install(tmp_path)
    svc = service(tmp_path, settings_writer=merge_writer(tmp_path / "config" / "settings.json"))
    made = svc.create()
    out = tmp_path / "outputs" / "backups"
    rewrite(out / made["name"], out / "manipuliert.zip", **TAMPERING[kind])
    (tmp_path / "vault" / "identity.md").write_text("Stand jetzt", encoding="utf-8")

    assert svc.check("manipuliert.zip")["ok"] is False
    result = svc.restore("manipuliert.zip", confirm=True)
    assert result["ok"] is False
    assert (tmp_path / "vault" / "identity.md").read_text(encoding="utf-8") == "Stand jetzt"
    assert not (tmp_path / "boese.txt").exists() and not (tmp_path.parent / "boese.txt").exists()
    assert not [p for p in out.iterdir() if "vor-wiederherstellung" in p.name]       # kein Schritt weiter


def test_restore_needs_confirm_and_a_listed_name(tmp_path):
    install(tmp_path)
    svc = service(tmp_path)
    made = svc.create()
    assert svc.restore(made["name"])["ok"] is False
    assert svc.restore(made["name"], confirm="ja")["ok"] is False
    for name in ("../a.zip", "C:\\Windows\\a.zip", str(tmp_path / "outputs" / "backups" / made["name"]), None):
        assert svc.restore(name, confirm=True) == {"ok": False, "error": "Unbekanntes Backup."}
    assert svc.check("../x.zip")["ok"] is False


def test_restore_without_settings_filter_writes_no_settings(tmp_path):
    install(tmp_path, tts_engine="xtts")
    written = []
    svc = service(tmp_path, settings_writer=lambda patch: written.append(patch) or True)
    made = svc.create()
    restored = svc.restore(made["name"], confirm=True)
    assert restored["ok"] is True and restored["settings_restored"] == [] and written == []


# ── TrinityCore / WebSocket ──────────────────────────────────────────────────

def ask(core, payload):
    ws = MagicMock()
    ws.send = AsyncMock()
    asyncio.run(core.handle_ws_message(ws, json.dumps(payload)))
    return [json.loads(call.args[0]) for call in ws.send.call_args_list]


def test_ws_create_list_check_and_restore_without_confirm(tmp_path):
    install(tmp_path)
    core = make_core()
    core.backup = service(tmp_path)
    created = ask(core, {"type": "backup_create", "areas": ["vault", "settings"]})[-1]
    assert created["type"] == "backup_result" and created["action"] == "create" and created["ok"] is True
    assert created["backups"][0]["name"] == created["name"]
    listed = ask(core, {"type": "backup_list"})[-1]
    assert listed["type"] == "backup_list" and listed["enabled"] is True and len(listed["backups"]) == 1
    checked = ask(core, {"type": "backup_check", "name": created["name"]})[-1]
    assert checked["action"] == "check" and checked["ok"] is True
    refused = ask(core, {"type": "backup_restore", "name": created["name"]})[-1]
    assert refused["action"] == "restore" and refused["ok"] is False


def test_ws_backup_switched_off(tmp_path):
    core = make_core()
    core.backup = service(tmp_path, enabled=False)
    reply = ask(core, {"type": "backup_create"})[-1]
    assert reply["ok"] is False and "ausgeschaltet" in reply["error"]
    assert not (tmp_path / "outputs").exists()
    assert backup.DEFAULT_AREAS == ("vault", "memory", "settings", "extensions", "config")
