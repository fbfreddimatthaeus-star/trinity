"""App-Start ohne blinden `start`-Ausweichweg (2026-10-23, echt im Log).

`cmd /c start` meldete auch bei Namen Erfolg, die Windows gar nicht findet: „Obsidian geöffnet.“ — Obsidian ist für
den Benutzer, unter dem Trinity läuft, weder im Suchpfad noch in App Paths noch im Startmenü. Steam und Discord stehen
nur im Startmenü und wurden auf diesem Weg ebenso wenig gestartet. Keine echten Programme werden gestartet."""
from __future__ import annotations

import subprocess

import pytest

from backend.services import windows_agent
from backend.services.windows_agent import WindowsAgentService, find_app


@pytest.fixture
def start_menu(tmp_path, monkeypatch):
    common, user = tmp_path / "common", tmp_path / "user"
    for folder in (common / "Steam", user / "Programs", common / "Microsoft Office Tools"):
        folder.mkdir(parents=True)
    for link in (common / "Steam" / "Steam.lnk", common / "Steam" / "Steam deinstallieren.lnk",
                 user / "Programs" / "Discord.lnk", user / "Programs" / "Uninstall Discord.lnk",
                 common / "Outlook (classic).lnk"):
        link.write_bytes(b"")
    monkeypatch.setattr(windows_agent, "START_MENU_DIRS", [common, user])
    monkeypatch.setattr(windows_agent.shutil, "which", lambda name: None)
    # der alte Ausweichweg darf nie mehr laufen
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail(f"start-Ausweichweg aufgerufen: {a}"))
    return common, user


@pytest.fixture
def startfile(monkeypatch):
    """os.startfile findet nur echte Pfade (wie ShellExecute bei Namen ohne App-Paths-Eintrag)."""
    calls = []

    def fake(target):
        calls.append(target)
        if not str(target).endswith((".lnk", ".exe", ".cmd")) or "missing" in str(target):
            raise OSError(2, "Das System kann die angegebene Datei nicht finden")

    monkeypatch.setattr(windows_agent.os, "startfile", fake, raising=False)
    return calls


def test_an_app_that_is_nowhere_installed_is_reported_as_not_opened(start_menu, startfile):
    assert WindowsAgentService().open_app("Obsidian") is False
    assert startfile == ["Obsidian"]


@pytest.mark.parametrize("name, link", [
    ("Steam", "common/Steam/Steam.lnk"),
    ("discord", "user/Programs/Discord.lnk"),
    ("Outlook", "common/Outlook (classic).lnk"),
])
def test_apps_only_in_the_start_menu_are_started_through_their_shortcut(start_menu, startfile, tmp_path, name, link):
    assert WindowsAgentService().open_app(name) is True
    assert startfile == [name, str(tmp_path / link)]


def test_uninstall_shortcuts_are_never_used(start_menu, startfile):
    common, _ = start_menu
    (common / "Steam" / "Steam.lnk").unlink()
    assert find_app("Steam") is None


def test_apps_on_the_search_path_are_found(start_menu, startfile, monkeypatch):
    monkeypatch.setattr(windows_agent.shutil, "which", lambda name: r"C:\VS Code\bin\code.cmd" if name == "code" else None)
    assert WindowsAgentService().open_app("code") is True
    assert startfile == ["code", r"C:\VS Code\bin\code.cmd"]


def test_known_names_still_go_straight_to_their_target(start_menu, startfile):
    assert WindowsAgentService().open_app("Rechner") is True
    assert startfile == ["calc.exe"]


def test_an_apps_json_entry_that_fails_is_retried_under_its_program_name():
    """Live: „VS Code“ -> apps.json code.exe (nicht in App Paths) — gefunden wird VS Code als `code` im Suchpfad."""
    from unittest.mock import MagicMock, call, patch

    from backend.services.control_service import ControlService

    agent = MagicMock()
    agent.open_app.side_effect = lambda name: name == "code"
    control = ControlService(agent)
    control._apps = {"vs code": "code.exe", "obsidian": "obsidian.exe"}
    with patch("backend.services.control_service.os.startfile", side_effect=OSError(2, "nicht gefunden")):
        assert control.start_app("VS Code") is True
        assert agent.open_app.call_args_list == [call("VS Code"), call("code")]
        agent.open_app.reset_mock()
        assert control.start_app("Obsidian") is False                # derselbe Name: kein zweiter Versuch
        assert agent.open_app.call_args_list == [call("Obsidian")]


def test_an_empty_name_or_a_broken_shortcut_is_not_opened(start_menu, startfile, monkeypatch):
    assert WindowsAgentService().open_app("  ") is False
    monkeypatch.setattr(windows_agent.shutil, "which", lambda name: r"C:\missing\app.exe")
    assert WindowsAgentService().open_app("Kaputt") is False
