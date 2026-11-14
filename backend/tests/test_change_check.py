"""Wirkungsprüfung (P1.0, 2026-09-27): backend/services/change_check.py — gegen ein Wegwerf-Git-Repo
in tmp_path, das wie ein Worktree aussieht (HEAD = vor dem Patch, Arbeitsbaum = nach dem Patch)."""
from __future__ import annotations

import subprocess

import pytest

from backend.services import change_check

TARGET = "backend/services/foo_service.py"
BASE = '''import time


class FooService:
    def existing(self, text):
        return text.upper()


def helper(value):
    return value * 2
'''


def _git(args, cwd):
    subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True)


@pytest.fixture
def worktree(tmp_path):
    (tmp_path / "backend" / "services").mkdir(parents=True)
    (tmp_path / "backend" / "agents").mkdir()
    (tmp_path / "backend" / "tests").mkdir()
    (tmp_path / TARGET).write_text(BASE, encoding="utf-8")
    (tmp_path / "backend" / "agents" / "orchestrator.py").write_text(
        'INTENT_KEYWORDS: dict[str, list[str]] = {"remember": ["merk dir"], "rhein_pegel": ["rhein+pegel"]}\n\n\n'
        "class Orchestrator:\n    pass\n", encoding="utf-8")
    (tmp_path / "backend" / "main.py").write_text(
        "from backend.services.foo_service import FooService, helper\n\n"
        "HANDLERS = {'panel': '_ws_panel_get'}\n\n"
        "def run():\n    return FooService().existing('x'), helper(2)\n", encoding="utf-8")
    _git(["init"], tmp_path)
    _git(["config", "user.email", "t@example.com"], tmp_path)
    _git(["config", "user.name", "Test"], tmp_path)
    _git(["add", "."], tmp_path)
    _git(["commit", "-m", "base"], tmp_path)
    return tmp_path


def patch(worktree, addition="", replace=None):
    source = BASE if replace is None else replace
    (worktree / TARGET).write_text(source + addition, encoding="utf-8")
    return change_check.check(str(worktree), TARGET)


def test_the_real_case_new_methods_nobody_calls_fail(worktree):
    """Wie fd18755 (Testplan 27.09., zurückgenommen): zwei neue Methoden, kein Aufruf."""
    result = patch(worktree, replace=BASE.replace(
        "        return text.upper()\n",
        "        return text.upper()\n\n"
        "    def handle_application_confirmation(self, command, confirmation):\n"
        "        return False\n\n"
        "    def open_word_with_confirmation(self):\n"
        "        time.sleep(2)\n"
        "        return True\n"))
    assert result["ok"] is False
    assert result["unused"] == ["FooService.handle_application_confirmation", "FooService.open_word_with_confirmation"]
    assert result["problems"][0] == ("FooService.handle_application_confirmation wird nirgends aufgerufen — "
                                     "die Änderung hätte keine Wirkung")


def test_a_new_helper_called_in_the_same_file_passes(worktree):
    result = patch(worktree, replace=BASE.replace("return text.upper()", "return _clean(text).upper()")
                   + "\n\ndef _clean(text):\n    return text.strip()\n")
    assert result["ok"] is True and result["new"] == ["_clean"]
    assert result["changed"] == ["FooService.existing"]
    assert result["callers"]["_clean"] == [TARGET]
    assert result["callers"]["FooService.existing"] == ["backend/main.py"]


def test_a_new_method_used_from_another_file_or_a_string_table_passes(worktree):
    (worktree / "backend" / "main.py").write_text(
        (worktree / "backend" / "main.py").read_text(encoding="utf-8") + "\n\ndef other(s):\n    return s.shout('x')\n",
        encoding="utf-8")
    result = patch(worktree, replace=BASE.replace(
        "class FooService:\n", "class FooService:\n    def shout(self, t):\n        return t\n\n"
                               "    def _ws_panel_get(self):\n        return {}\n\n"))
    assert result["ok"] is True
    assert result["callers"]["FooService.shout"] == ["backend/main.py"]
    assert result["callers"]["FooService._ws_panel_get"] == ["backend/main.py"]      # 'HANDLERS' nennt sie als Text


def test_a_handler_for_a_learned_intent_counts_as_used_via_main(worktree):
    result = patch(worktree, addition="\n\ndef handle_rhein_pegel(self, text):\n    return text\n")
    assert result["ok"] is True and result["callers"]["handle_rhein_pegel"] == ["backend/main.py"]
    result = patch(worktree, addition="\n\ndef handle_unbekannt(self, text):\n    return text\n")
    assert result["unused"] == ["handle_unbekannt"]


def test_tests_comments_and_docstrings_do_not_count_as_a_use(worktree):
    (worktree / "backend" / "tests" / "test_foo.py").write_text(
        "from backend.services.foo_service import only_in_tests\n\ndef test_x():\n    only_in_tests()\n", encoding="utf-8")
    (worktree / "backend" / "main.py").write_text(
        (worktree / "backend" / "main.py").read_text(encoding="utf-8") + "\n# only_in_tests() irgendwann aufrufen\n"
        '\n\ndef later():\n    """Ruft irgendwann only_in_tests() auf."""\n    return None\n',
        encoding="utf-8")
    result = patch(worktree, addition='\n\ndef only_in_tests():\n    """only_in_tests liefert 1."""\n    return 1\n')
    assert result["unused"] == ["only_in_tests"]


def test_moving_or_commenting_code_is_not_a_change_and_values_only_are_fine(worktree):
    moved = BASE.replace("def helper(value):\n    return value * 2\n", "") \
        .replace("import time\n", "import time\n\n\ndef helper(value):\n    # doppelt\n    return value * 2\n")
    result = patch(worktree, replace=moved + "\nLIMIT = 5\n")
    assert result["ok"] is True and result["new"] == [] and result["changed"] == []
    assert change_check.describe(result) == "keine Funktion neu oder geändert (nur Werte/Einträge)"


def test_a_broken_file_fails_and_a_new_file_has_no_base(worktree):
    result = patch(worktree, replace="def kaputt(:\n")
    assert result["ok"] is False and "lässt sich nach dem Patch nicht lesen" in result["problems"][0]
    (worktree / "backend" / "services" / "neu.py").write_text("def neu():\n    return 1\n\nneu()\n", encoding="utf-8")
    result = change_check.check(str(worktree), "backend/services/neu.py")
    assert result["ok"] is True and result["new"] == ["neu"]


def test_describe_names_callers_by_file_name():
    effect = {"new": ["_clean"], "changed": ["FooService.existing"],
              "callers": {"_clean": ["backend/services/foo_service.py"], "FooService.existing": ["backend/main.py"]}}
    assert change_check.describe(effect) == ("neu: _clean (benutzt in foo_service.py) · "
                                             "geändert: FooService.existing (benutzt in main.py)")
