"""Git bei Bedarf für die Selbstentwicklung in der Setup-Installation (Nutzer-Entscheidung 2026-11-11).

Kein echter Download: die Antwort ist nachgebildet, das Archiv entsteht in tmp_path. Das lokale Repo legt das echte
Git dieses PCs in tmp_path an (ohne Git: übersprungen).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.services import git_tools

SIGNED = "CN=Johannes Schindelin, O=Johannes Schindelin, C=DE"


class FakeResponse:
    def __init__(self, data: bytes, url: str = git_tools.MINGIT_URL, history=()):
        self.data, self.url, self.history = data, url, list(history)
        self.headers = {"content-length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size):
        for i in range(0, len(self.data), chunk_size):
            yield self.data[i:i + chunk_size]


def mingit_zip(extra: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("cmd/git.exe", b"MZ fake")
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture
def no_activate(monkeypatch):
    monkeypatch.setattr(git_tools, "activate", lambda root=git_tools.PROJECT_ROOT: False)


def setup_install(root: Path, version: str = "Beta 11.11.2026 (abc1234)") -> Path:
    (root / "python").mkdir(parents=True, exist_ok=True)
    (root / "python" / "python.exe").write_bytes(b"")
    (root / "VERSION").write_text(json.dumps({"version": version}), encoding="utf-8")
    (root / ".gitignore").write_text("/python/\n/git/\n/VERSION\n", encoding="utf-8")
    (root / "app.py").write_text("x = 1\n", encoding="utf-8")
    return root


def test_download_checks_hash_signature_and_lands_in_the_program_folder(tmp_path, monkeypatch, no_activate):
    data = mingit_zip()
    monkeypatch.setattr(git_tools, "MINGIT_SHA256", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(git_tools, "ensure_repo", lambda root: (True, "Repo bereit."))
    steps = []
    ok, message = git_tools.download(progress=steps.append, root=tmp_path, get=lambda *a, **k: FakeResponse(data),
                                     signer=lambda path: SIGNED)
    assert ok and "geladen" in message and steps[-1] == 100
    assert (tmp_path / "git" / "cmd" / "git.exe").read_bytes() == b"MZ fake"


@pytest.mark.parametrize("case", ["hash", "signature", "host", "zipslip"])
def test_download_installs_nothing_when_a_check_fails(tmp_path, monkeypatch, no_activate, case):
    data = mingit_zip({"../../boese.txt": b"x"} if case == "zipslip" else None)
    monkeypatch.setattr(git_tools, "MINGIT_SHA256", "0" * 64 if case == "hash" else hashlib.sha256(data).hexdigest())
    url = "https://boese.example/mingit.zip" if case == "host" else git_tools.MINGIT_URL
    ok, message = git_tools.download(root=tmp_path, get=lambda *a, **k: FakeResponse(data, url=url),
                                     signer=lambda path: "" if case == "signature" else SIGNED)
    assert not ok and message
    assert not (tmp_path / "git").exists() and not (tmp_path.parent / "boese.txt").exists()


def test_activate_puts_the_loaded_git_first_in_path(tmp_path, monkeypatch):
    (tmp_path / "git" / "cmd").mkdir(parents=True)
    (tmp_path / "git" / "cmd" / "git.exe").write_bytes(b"")
    monkeypatch.setenv("PATH", r"C:\Windows")
    assert git_tools.activate(tmp_path)
    assert os.environ["PATH"].split(os.pathsep)[0] == str(tmp_path / "git" / "cmd")
    git_tools.activate(tmp_path)
    assert os.environ["PATH"].count(str(tmp_path / "git" / "cmd")) == 1
    assert git_tools.activate(tmp_path / "leer") is False


@pytest.mark.skipif(shutil.which("git") is None, reason="kein Git auf diesem PC")
def test_setup_install_becomes_a_local_repo_and_records_setup_updates(tmp_path, no_activate):
    root = setup_install(tmp_path / "Trinity")
    ok, message = git_tools.ensure_repo(root)
    assert ok and "angelegt" in message

    def log():
        return subprocess.run(["git", "log", "--format=%s"], cwd=root, capture_output=True, text=True).stdout.split("\n")

    assert log()[0] == "Trinity Beta 11.11.2026 (abc1234) (Setup)"
    tracked = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True).stdout.split()
    assert "app.py" in tracked and not any(t.startswith(("python/", "VERSION")) for t in tracked)
    assert git_tools.ensure_repo(root)[1] == "Lokales Repo bereit."             # unverändert: kein neuer Commit
    (root / "app.py").write_text("x = 2\n", encoding="utf-8")                  # neues Setup drübergelegt
    (root / "VERSION").write_text(json.dumps({"version": "Beta 12.11.2026 (def5678)"}), encoding="utf-8")
    assert "Setup-Update" in git_tools.ensure_repo(root)[1]
    assert log()[0] == "Trinity Beta 12.11.2026 (def5678) (Setup-Update)"


def test_developer_checkout_is_never_touched(tmp_path, no_activate):
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    assert git_tools.ensure_repo(tmp_path) == (False, "Entwickler-Ordner — unverändert")
    assert not (tmp_path / ".git").exists()


def test_self_dev_without_git_says_where_to_get_it(monkeypatch):
    from backend import main as trinity_main
    from backend.services import self_optimize

    reported = []
    monkeypatch.setattr(self_optimize, "run_nightly_analysis", lambda **kw: None)
    monkeypatch.setattr(git_tools, "ready", lambda root=None: False)
    core = SimpleNamespace(router=None, self_dev=SimpleNamespace(enabled=True), _self_dev_stage=lambda *a: None,
                           _report_to_user=reported.append)
    trinity_main.TrinityCore.trigger_self_dev_cycle(core)
    assert reported == [git_tools.MISSING_MESSAGE] and "Settings" in reported[0]


@pytest.mark.skipif(shutil.which("git") is None, reason="kein Git auf diesem PC")
def test_own_commits_since_the_setup_state_are_listed_and_marked_for_the_setup(tmp_path, no_activate):
    """2026-11-12 (Übergabe 11.11., Punkt 8): ein Update per Setup überschreibt Kern-Änderungen aus dem Entwicklermodus."""
    root = setup_install(tmp_path / "Trinity")
    (root / "config").mkdir()
    marker = root / "config" / "own_core_changes.txt"
    assert git_tools.own_changes(root) == []                                  # noch kein Repo
    git_tools.ensure_repo(root)
    git_tools.mark_own_changes(root)
    assert git_tools.own_changes(root) == [] and not marker.exists()
    (root / "app.py").write_text("x = 3\n", encoding="utf-8")
    subprocess.run(["git", "commit", "-qam", "self-dev: Antwort gekürzt"], cwd=root, check=True)
    assert git_tools.own_changes(root) == ["self-dev: Antwort gekürzt"]
    git_tools.mark_own_changes(root)
    assert marker.read_text(encoding="utf-8") == "self-dev: Antwort gekürzt\n"
    (root / "app.py").write_text("x = 4\n", encoding="utf-8")                # Setup-Update drübergelegt
    (root / "VERSION").write_text(json.dumps({"version": "Beta 12.11.2026 (def5678)"}), encoding="utf-8")
    git_tools.ensure_repo(root)
    git_tools.mark_own_changes(root)
    assert git_tools.own_changes(root) == [] and not marker.exists()
    assert git_tools.own_changes(tmp_path) == []                              # Entwickler-Ordner
