"""Ganzes Repo als Kontext für Gemini (Nutzer-Entscheidung 2026-10-22) — was hinein darf und was nie."""
from __future__ import annotations

import subprocess

from backend.services import repo_context
from backend.services.data_gate import DataGate


def make_repo(tmp_path):
    files = {
        "backend/a.py": "def a():\n    return 1\n",
        "README.md": "# Projekt\n",
        "config/settings.json": '{"api_providers": {"groq": {"api_key": "gsk_echtergeheimerschluessel1234"}}}',
        "logs/interactions.json": "[]",
        "memory/optimize_queue.json": "[]",
        "tools/beta_scenarios/linie_s/tasks_tune.json": "{}",
        "electron/logo.png": "kein echtes Bild",
        "backend/b.py": 'API = "gsk_echtergeheimerschluessel1234"\n',
    }
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-f", "."], cwd=tmp_path, check=True)
    return tmp_path


def test_only_tracked_source_files_never_settings_runtime_data_or_benchmark(tmp_path):
    root = make_repo(tmp_path)
    built = repo_context.build(root)
    assert "=== backend/a.py ===" in built["text"] and "=== README.md ===" in built["text"]
    for never in ("settings.json", "logs/", "memory/", "linie_s", "logo.png"):
        assert never not in built["text"], never
    assert built["files"] == 3 and not built["truncated"]
    only_backend = repo_context.build(root, prefixes=["backend/"])
    assert only_backend["files"] == 2 and "README.md" not in only_backend["text"]


def test_symlinks_to_settings_or_outside_the_repo_are_never_read(tmp_path):
    """Sicherheits-Review 2026-10-22: ein eingecheckter Symlink "harmlos.py" -> settings.json / Vault."""
    import os

    import pytest

    root = make_repo(tmp_path / "repo")
    outside = tmp_path / "vault.md"
    outside.write_text("Geheime Notiz aus dem Vault", encoding="utf-8")
    try:
        os.symlink(root / "config" / "settings.json", root / "backend" / "harmlos.py")
        os.symlink(outside, root / "backend" / "notiz.md")
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks hier nicht erlaubt")
    subprocess.run(["git", "add", "-f", "."], cwd=root, check=True)
    built = repo_context.build(root)
    assert "gsk_echtergeheimerschluessel1234\"}}" not in built["text"] and "Geheime Notiz" not in built["text"]
    assert "backend/harmlos.py" in built["skipped"] and "backend/notiz.md" in built["skipped"]


def test_budget_drops_whole_files_and_gate_still_removes_keys(tmp_path):
    root = make_repo(tmp_path)
    small = repo_context.build(root, max_chars=60)
    assert small["truncated"] and small["skipped"] and small["files"] >= 1
    built = repo_context.build(root)
    passed = DataGate({}, log_fn=lambda *a, **k: None).apply(
        "gemini", "gemini-3.8-flash", "repo", [{"role": "user", "content": built["text"]}], None)
    assert "gsk_echtergeheimerschluessel1234" not in passed.messages[0]["content"]
