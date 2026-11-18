"""Diagnose-Paket für Tester (STATUS.md B4, 2026-09-26): nichts Geheimes darf ins ZIP."""
from __future__ import annotations

import json
import zipfile
from unittest.mock import patch

import requests

from backend.services import diagnostics_service as ds

# Realistische Formate (erfundene Werte) — genau so sehen die echten Schlüssel aus.
ANTHROPIC = "sk-ant-api03-" + "A1b2C3d4E5" * 9 + "-xyzAA"
OPENAI = "sk-proj-" + "Zz9Yy8Xx7W" * 5
TELEGRAM = "7412345678:AAH" + "q1w2e3r4t5" * 3 + "Zz"
GROQ = "gsk_" + "abcDEF123456" * 4
GEMINI = "AIzaSy" + "B1c2D3e4F5g6H7i8J9k0L1m2N3o4P5q"
PPLX = "pplx-" + "0f1e2d3c4b5a" * 4
MASTER = "tc_" + "Q9w8E7r6T5y4U3i2O1p0" * 2
PIN_HASH = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
CHAT_ID = 8359147294

SETTINGS = {
    "anthropic": {"api_key": ANTHROPIC, "model": "claude-sonnet-4-6", "max_tokens": 1024},
    "telegram": {"bot_token": TELEGRAM, "chat_id": str(CHAT_ID), "allowed_user_id": CHAT_ID},
    "api_providers": {"openai": {"api_key": OPENAI, "enabled": False}, "groq": {"api_key": GROQ},
                      "gemini": {"api_key": GEMINI}, "perplexity": {"api_key": PPLX}},
    "trinity_connect_master_token": MASTER,
    "dashboard": {"port": 8090, "tailscale_url": "https://pc1.tail9a8b7c.ts.net",
                  "auth": {"enabled": True, "pin_hash": PIN_HASH, "pin_salt": "c2FsdHNhbHRzYWx0"}},
    "memory": {"vault_path": "C:\\Users\\Max Mustermann\\trinity-vault", "context_token_budget": 1500},
    "websocket": {"port": 8765, "require_token": True},
    "local_llm": {"primary_model": "qwen2.5:14b"},
    "anthropic_empty": {"api_key": ""},
}
SECRETS = [ANTHROPIC, OPENAI, TELEGRAM, GROQ, GEMINI, PPLX, MASTER, PIN_HASH, str(CHAT_ID), "c2FsdHNhbHRzYWx0",
           "pc1.tail9a8b7c", "Max Mustermann", "Mustermann"]


def test_settings_keep_what_helps_and_lose_every_secret():
    text = ds.redact_text(json.dumps(ds.redact_settings(SETTINGS), ensure_ascii=False))
    for secret in SECRETS:
        assert secret not in text, secret[:12]
    red = json.loads(text)
    assert red["anthropic"] == {"api_key": "*** (gesetzt)", "model": "claude-sonnet-4-6", "max_tokens": 1024}
    assert red["anthropic_empty"]["api_key"] == ""                       # "nicht gesetzt" bleibt erkennbar
    assert red["websocket"] == {"port": 8765, "require_token": True}
    assert red["memory"] == {"vault_path": "C:\\Users\\%USERNAME%\\trinity-vault", "context_token_budget": 1500}
    assert red["dashboard"]["tailscale_url"] == "https://***.ts.net" and red["local_llm"]["primary_model"] == "qwen2.5:14b"


def test_log_lines_lose_keys_even_under_harmless_names():
    lines = "\n".join([
        f"POST https://api.telegram.org/bot{TELEGRAM}/sendMessage 200",
        f"Telegram chat_id automatisch erkannt und gespeichert: {CHAT_ID}",
        f"Cloud-Provider openai: HTTP 401 für Key {OPENAI}",
        f"headers={{'x-api-key': '{ANTHROPIC}'}}",
        "Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123456789",
        "GET http://127.0.0.1:8766/connect?token=geheimerToken123&x=1",
        "Vault: C:\\Users\\Max Mustermann\\trinity-vault und C:/Users/Max Mustermann/x",
        '"vault_path": "C:\\\\Users\\\\Max Mustermann\\\\trinity-vault"',
        "Gemini-Test mit " + GEMINI + " und Groq " + GROQ + " und " + PPLX,
    ])
    out = ds.redact_text(lines)
    for secret in SECRETS + ["abcdefghijklmnopqrstuvwxyz0123456789", "geheimerToken123"]:
        assert secret not in out, secret[:12]
    assert "C:\\Users\\%USERNAME%\\trinity-vault" in out and "C:/Users/%USERNAME%/x" in out
    assert "C:\\\\Users\\\\%USERNAME%\\\\trinity-vault" in out
    assert "sendMessage 200" in out and "HTTP 401" in out                  # der Rest bleibt lesbar


def test_bundle_contains_tails_redacted_settings_and_system_but_no_conversations(tmp_path):
    ds.LOG_DIR.mkdir(parents=True, exist_ok=True)
    (ds.LOG_DIR / "trinity.log").write_text("".join(f"Zeile {i}\n" for i in range(600)) + f"Key {GROQ}\n", encoding="utf-8")
    (ds.LOG_DIR / "interactions.json").write_text('[{"user_text": "mein Geheimnis"}]', encoding="utf-8")
    with patch.object(ds.requests, "get", side_effect=requests.ConnectionError("aus")):
        result = ds.create_bundle(SETTINGS, output_dir=tmp_path)
    assert result["ok"] and result["path"].endswith(".zip")
    with zipfile.ZipFile(result["path"]) as zf:
        names = set(zf.namelist())
        blob = {n: zf.read(n).decode("utf-8") for n in names}
    assert {"README.txt", "logs/trinity.log", "settings_redacted.json", "system.json"} <= names
    assert not [n for n in names if "interactions" in n] and "mein Geheimnis" not in "".join(blob.values())
    log = blob["logs/trinity.log"]
    assert log.count("\n") == 400 and "Zeile 599" in log and "Zeile 100\n" not in log and GROQ not in log
    system = json.loads(blob["system.json"])
    assert system["python"] and "packages" in system and system["ollama"]["error"].startswith("nicht erreichbar")
    for secret in SECRETS:
        assert secret not in "".join(blob.values()), secret[:12]


def test_bundle_lists_error_codes_but_never_the_notice_text(tmp_path):
    # 27.7: nur Code, Stufe, Zeitpunkt. Zahlungs-Rückfragen haben keinen Code und bleiben mit ihrem Text draußen.
    from backend.services import notice_store
    notice_store.add("Ollama ist bei Max Mustermann aus.", level="warning", code="ollama_down")
    notice_store.add("Zahlung an Max Mustermann über 42 €?", level="warning", code="payment-abc123")
    notice_store.add("Ollama läuft wieder.", level="ok", code="ollama_back")
    with patch.object(ds.requests, "get", side_effect=requests.ConnectionError("aus")):
        result = ds.create_bundle(SETTINGS, output_dir=tmp_path)
    assert "fehlercodes.json" in result["files"]
    with zipfile.ZipFile(result["path"]) as zf:
        codes = json.loads(zf.read("fehlercodes.json").decode("utf-8"))
        everything = "".join(zf.read(n).decode("utf-8") for n in zf.namelist())
    assert [(c["error_code"], c["level"]) for c in codes] == [("T-201", "warning")]
    assert set(codes[0]) == {"timestamp", "error_code", "level"}
    assert "Mustermann" not in everything and "42 €" not in everything and "payment-abc123" not in everything


def test_only_the_last_five_bundles_are_kept(tmp_path):
    for i in range(7):
        (tmp_path / f"trinity-diagnose-2026010{i}-000000.zip").write_bytes(b"x")
    ds._prune(tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == [f"trinity-diagnose-2026010{i}-000000.zip" for i in range(2, 7)]


def test_a_broken_output_folder_is_reported_not_raised(tmp_path):
    blocker = tmp_path / "keinordner"
    blocker.write_text("x")
    result = ds.create_bundle(SETTINGS, output_dir=blocker)
    assert result["ok"] is False and result["error"]


def test_the_standalone_command_prints_where_the_bundle_is(capsys):
    with patch.object(ds, "create_bundle", return_value={"ok": True, "path": "C:\\x\\trinity-diagnose.zip", "size_kb": 9.5}):
        assert ds.main() == 0
    assert "trinity-diagnose.zip" in capsys.readouterr().out
