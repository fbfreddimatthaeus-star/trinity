"""
Tests für GitWorkspaceService — LAUFEN GRUNDSÄTZLICH GEGEN EINEN WEGWERF-
GIT-REPO IN tmp_path, NIEMALS gegen das echte Trinity-Repo. Der komplette
Worktree-Lebenszyklus (Isolation, Patch-Anwendung, selektiver Deploy,
Verwerfen, Rollback) wird hier end-to-end durchgespielt — das ist die
strukturelle Grundlage für Block 5's "Rollback bei Ablehnung: automatischer
Rollback, kein manueller Eingriff".
"""
from __future__ import annotations

import difflib
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from backend.services import git_workspace_service as gws
from backend.services.git_workspace_service import GitWorkspaceService


def _git(args, cwd):
    subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Ein echtes, aber komplett isoliertes Git-Repo mit genau einer
    committeten Datei unter backend/services/."""
    monkeypatch.setattr(gws, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(gws, "WORKTREES_DIR", tmp_path / ".selfdev" / "worktrees")

    _git(["init"], tmp_path)
    _git(["config", "user.email", "test@example.com"], tmp_path)
    _git(["config", "user.name", "Test"], tmp_path)

    target = tmp_path / "backend" / "services" / "foo.py"
    target.parent.mkdir(parents=True)
    target.write_text("def foo():\n    return 1\n", encoding="utf-8")
    _git(["add", "."], tmp_path)
    _git(["commit", "-m", "initial"], tmp_path)

    return tmp_path


def test_run_returns_clean_stdout_on_success_even_with_stderr_warnings(repo, monkeypatch):
    """
    Realer Bug (siehe Kanarienvogel-Zyklus 4, STATUS.md): git schreibt auf
    core.autocrlf=true-Repos (Windows-Standard) bei praktisch jedem
    dateiberührenden Befehl "warning: ... LF will be replaced by CRLF..."
    nach stderr. _run() darf diese NIE mit stdout vermischen, sonst
    enthält z.B. der von snapshot_live_state() geparste stash-SHA
    plötzlich Warnzeilen davor — "invalid reference" bei create_worktree()
    war die direkte Folge.
    """
    fake_result = MagicMock()
    fake_result.returncode = 0
    fake_result.stdout = "cleanvalue123\n"
    fake_result.stderr = "warning: LF will be replaced by CRLF the next time Git touches it\n"
    with patch("backend.services.git_workspace_service.subprocess.run", return_value=fake_result):
        ok, text = gws._run(["rev-parse", "HEAD"], repo)
    assert ok is True
    assert text == "cleanvalue123"
    assert "warning" not in text


def test_snapshot_live_state_on_clean_tree_returns_head(repo):
    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()
    ok, head = gws._run(["rev-parse", "HEAD"], repo)
    assert sha == head.strip()


def test_snapshot_live_state_captures_uncommitted_changes(repo):
    (repo / "backend" / "services" / "foo.py").write_text("def foo():\n    return 2\n", encoding="utf-8")
    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()

    ok, head = gws._run(["rev-parse", "HEAD"], repo)
    assert sha != head.strip()  # ein echter Stash-Snapshot, nicht einfach HEAD

    # Live-Baum selbst bleibt dabei unverändert (stash create, nicht stash push)
    status_ok, status = gws._run(["status", "--porcelain"], repo)
    assert "foo.py" in status


def test_create_worktree_reflects_uncommitted_snapshot(repo):
    (repo / "backend" / "services" / "foo.py").write_text("def foo():\n    return 2\n", encoding="utf-8")
    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()

    ok, worktree_path = svc.create_worktree("sd-test-1", sha)
    assert ok, worktree_path
    from pathlib import Path

    wt_file = Path(worktree_path) / "backend" / "services" / "foo.py"
    assert wt_file.exists()
    assert "return 2" in wt_file.read_text(encoding="utf-8")  # der dirty Stand, nicht der letzte Commit


def test_create_worktree_fails_without_valid_base_sha(repo):
    svc = GitWorkspaceService()
    ok, detail = svc.create_worktree("sd-test-bad", "")
    assert ok is False


def test_snapshot_includes_new_files_but_not_ignored_ones_and_leaves_the_index_alone(repo):
    """2026-09-27, echt gefunden: `git stash create --include-untracked` nahm die Option als
    Stash-Nachricht — eine neue, noch nicht committete Datei fehlte im Worktree."""
    from pathlib import Path

    (repo / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (repo / "backend" / "services" / "neu.py").write_text("NEU = 1\n", encoding="utf-8")
    (repo / "backend" / "services" / "gestaged.py").write_text("G = 1\n", encoding="utf-8")
    _git(["add", "backend/services/gestaged.py"], repo)
    (repo / "trinity.log").write_text("geheim\n", encoding="utf-8")
    index_before = gws._run(["diff", "--cached", "--name-status"], repo)[1]

    svc = GitWorkspaceService()
    ok, first = svc.create_worktree("sd-snap-1", svc.snapshot_live_state())
    assert ok, first
    ok, second = svc.create_worktree("sd-snap-2", svc.snapshot_live_state())   # nach einem ersten Worktree
    assert ok, second
    for worktree in (Path(first), Path(second)):
        assert (worktree / "backend" / "services" / "neu.py").read_text(encoding="utf-8").strip() == "NEU = 1"
        assert (worktree / "backend" / "services" / "gestaged.py").exists()
        assert not (worktree / "trinity.log").exists()                               # .gitignore gilt
    assert not (Path(second) / ".selfdev").exists()                                  # früherer Worktree nicht drin
    assert gws._run(["diff", "--cached", "--name-status"], repo)[1] == index_before == "A\tbackend/services/gestaged.py"
    svc.discard_worktree("sd-snap-1")
    svc.discard_worktree("sd-snap-2")


def test_snapshot_works_when_gitignore_already_ignores_the_worktree_folder(repo):
    """Testplan 2026-09-27 (echt): im echten Repo steht .selfdev/ in .gitignore — der zusätzliche
    Ausschluss ließ `git add` mit „paths are ignored“ scheitern, der Snapshot fiel auf HEAD zurück."""
    from pathlib import Path

    (repo / ".gitignore").write_text(".selfdev/\n", encoding="utf-8")
    _git(["add", ".gitignore"], repo)
    _git(["commit", "-m", "ignore"], repo)
    (repo / "backend" / "services" / "neu.py").write_text("NEU = 1\n", encoding="utf-8")
    svc = GitWorkspaceService()
    ok, first = svc.create_worktree("sd-ign-1", svc.snapshot_live_state())
    assert ok, first
    sha = svc.snapshot_live_state()
    assert sha != gws._run(["rev-parse", "HEAD"], repo)[1]                  # echter Snapshot, nicht HEAD
    ok, second = svc.create_worktree("sd-ign-2", sha)
    assert ok, second
    assert (Path(second) / "backend" / "services" / "neu.py").exists()
    svc.discard_worktree("sd-ign-1")
    svc.discard_worktree("sd-ign-2")


def test_apply_patch_valid_diff_succeeds(repo):
    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()
    ok, worktree_path = svc.create_worktree("sd-test-2", sha)
    assert ok

    from pathlib import Path

    wt_file = Path(worktree_path) / "backend" / "services" / "foo.py"
    old_content = wt_file.read_text(encoding="utf-8")
    new_content = "def foo():\n    return 42\n"
    patch_text = "".join(
        difflib.unified_diff(
            old_content.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile="a/backend/services/foo.py",
            tofile="b/backend/services/foo.py",
        )
    )

    ok_apply, detail = svc.apply_patch(worktree_path, patch_text)
    assert ok_apply, detail
    assert wt_file.read_text(encoding="utf-8") == new_content


def test_apply_patch_invalid_diff_fails_cleanly(repo):
    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()
    ok, worktree_path = svc.create_worktree("sd-test-3", sha)
    assert ok

    ok_apply, detail = svc.apply_patch(worktree_path, "this is not a valid diff at all\n@@garbage@@")
    assert ok_apply is False
    assert detail  # Fehlermeldung vorhanden


def test_deploy_target_files_commits_only_named_files_and_preserves_other_dirty_state(repo):
    # Unabhängige, nicht mit diesem Deploy zusammenhängende Änderung im
    # Live-Baum simulieren — die muss nach dem Deploy unangetastet bleiben.
    other_file = repo / "backend" / "unrelated.py"
    other_file.write_text("# unabhängige Arbeit\n", encoding="utf-8")

    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()
    ok, worktree_path = svc.create_worktree("sd-test-4", sha)
    assert ok

    from pathlib import Path

    wt_file = Path(worktree_path) / "backend" / "services" / "foo.py"
    wt_file.write_text("def foo():\n    return 99\n", encoding="utf-8")

    ok_deploy, commit_sha = svc.deploy_target_files(
        worktree_path, ["backend/services/foo.py"], "sd-test-4", "Testweise foo() geändert"
    )
    assert ok_deploy, commit_sha

    assert (repo / "backend" / "services" / "foo.py").read_text(encoding="utf-8") == "def foo():\n    return 99\n"
    # unabhängige Arbeit bleibt als unstaged/uncommitted Änderung erhalten
    assert other_file.read_text(encoding="utf-8") == "# unabhängige Arbeit\n"
    status_ok, status = gws._run(["status", "--porcelain", "--", "backend/unrelated.py"], repo)
    assert "unrelated.py" in status  # weiterhin dirty, NICHT vom Deploy-Commit erfasst

    log_ok, log = gws._run(["log", "-1", "--name-only"], repo)
    assert "foo.py" in log
    assert "unrelated.py" not in log


def test_deploy_commit_message_reflects_actual_approval_source(repo):
    """Realer Bug, beim ersten echten Kanarienvogel-Zyklus gefunden: der
    Commit behauptete 'vom Nutzer per Telegram genehmigt' auch für einen
    automatisch genehmigten Kanarienvogel-Deploy — commit_msg muss die
    tatsächliche Genehmigungsart widerspiegeln."""
    from pathlib import Path

    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()
    ok, worktree_path = svc.create_worktree("sd-msg-1", sha)
    assert ok
    (Path(worktree_path) / "backend" / "services" / "foo.py").write_text(
        "def foo():\n    return 10\n", encoding="utf-8"
    )

    ok_deploy, _ = svc.deploy_target_files(
        worktree_path, ["backend/services/foo.py"], "sd-msg-1", "Test", auto_approved=True
    )
    assert ok_deploy
    log_ok, log_msg = gws._run(["log", "-1", "--format=%B"], repo)
    assert "Telegram genehmigt" not in log_msg
    assert "Kanarienvogel" in log_msg

    ok2, worktree_path2 = svc.create_worktree("sd-msg-2", svc.snapshot_live_state())
    assert ok2
    (Path(worktree_path2) / "backend" / "services" / "foo.py").write_text(
        "def foo():\n    return 20\n", encoding="utf-8"
    )
    ok_deploy2, _ = svc.deploy_target_files(
        worktree_path2, ["backend/services/foo.py"], "sd-msg-2", "Test", auto_approved=False
    )
    assert ok_deploy2
    log_ok2, log_msg2 = gws._run(["log", "-1", "--format=%B"], repo)
    assert "vom Nutzer per Telegram genehmigt" in log_msg2


def test_discard_worktree_removes_directory_and_branch(repo):
    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()
    ok, worktree_path = svc.create_worktree("sd-test-5", sha)
    assert ok
    from pathlib import Path

    assert Path(worktree_path).exists()

    ok_discard, _ = svc.discard_worktree("sd-test-5")
    assert ok_discard
    assert not Path(worktree_path).exists()
    ok_branch, branches = gws._run(["branch", "--list", "selfdev/sd-test-5"], repo)
    assert "selfdev/sd-test-5" not in branches


def test_revert_last_deploy_restores_previous_content(repo):
    svc = GitWorkspaceService()
    sha = svc.snapshot_live_state()
    ok, worktree_path = svc.create_worktree("sd-test-6", sha)
    assert ok
    from pathlib import Path

    wt_file = Path(worktree_path) / "backend" / "services" / "foo.py"
    wt_file.write_text("def foo():\n    return 'broken'\n", encoding="utf-8")

    ok_deploy, commit_sha = svc.deploy_target_files(
        worktree_path, ["backend/services/foo.py"], "sd-test-6", "Absichtlich kaputte Änderung"
    )
    assert ok_deploy

    ok_revert, detail = svc.revert_last_deploy(commit_sha)
    assert ok_revert, detail
    assert "return 1" in (repo / "backend" / "services" / "foo.py").read_text(encoding="utf-8")
