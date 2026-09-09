"""Tests für ControlService — Zieldatei 8.4 (GATE). open_browser/open_file
sind echte neue Fähigkeiten (os.startfile), start_app/focus_window sind
dünne Weiterleitungen an WindowsAgentService bzw. config/apps.json-Lookups —
siehe control_service.py Moduldoc, warum keine zweite pygetwindow-Logik."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from backend.services.control_service import ControlService


def make_service(apps=None):
    windows_agent = MagicMock()
    svc = ControlService(windows_agent)
    if apps is not None:
        svc._apps = apps
    return svc, windows_agent


# ----------------------------------------------------------------------
# open_browser — Standard-Browser, NICHT windows_agent.open_browser (Playwright)
# ----------------------------------------------------------------------
def test_open_browser_uses_startfile_not_windows_agent():
    svc, windows_agent = make_service()
    with patch("backend.services.control_service.os.startfile") as mock_startfile:
        assert svc.open_browser("example.com") is True
    mock_startfile.assert_called_once_with("https://example.com")
    windows_agent.open_browser.assert_not_called()


def test_open_browser_keeps_existing_scheme():
    svc, _ = make_service()
    with patch("backend.services.control_service.os.startfile") as mock_startfile:
        svc.open_browser("http://example.com")
    mock_startfile.assert_called_once_with("http://example.com")


def test_open_browser_false_on_empty_url():
    svc, _ = make_service()
    with patch("backend.services.control_service.os.startfile") as mock_startfile:
        assert svc.open_browser("") is False
    mock_startfile.assert_not_called()


def test_open_browser_false_on_oserror():
    svc, _ = make_service()
    with patch("backend.services.control_service.os.startfile", side_effect=OSError("nope")):
        assert svc.open_browser("example.com") is False


# ----------------------------------------------------------------------
# open_file
# ----------------------------------------------------------------------
def test_open_file_calls_startfile():
    svc, _ = make_service()
    with patch("backend.services.control_service.os.startfile") as mock_startfile:
        assert svc.open_file("C:\\some\\file.txt") is True
    mock_startfile.assert_called_once_with("C:\\some\\file.txt")


def test_open_file_false_on_missing_path_or_error():
    svc, _ = make_service()
    assert svc.open_file("") is False
    with patch("backend.services.control_service.os.startfile", side_effect=OSError("missing")):
        assert svc.open_file("C:\\nope.txt") is False


# ----------------------------------------------------------------------
# start_app — config/apps.json zuerst, sonst windows_agent-Fallback
# ----------------------------------------------------------------------
def test_start_app_uses_apps_json_entry():
    svc, windows_agent = make_service(apps={"brave": "brave.exe"})
    with patch("backend.services.control_service.os.startfile") as mock_startfile:
        assert svc.start_app("Brave") is True
    mock_startfile.assert_called_once_with("brave.exe")
    windows_agent.open_app.assert_not_called()


def test_start_app_falls_back_to_windows_agent_when_not_in_apps_json():
    svc, windows_agent = make_service(apps={})
    windows_agent.open_app.return_value = True
    assert svc.start_app("notepad") is True
    windows_agent.open_app.assert_called_once_with("notepad")


def test_start_app_falls_back_to_windows_agent_when_apps_json_entry_fails():
    svc, windows_agent = make_service(apps={"brave": "brave.exe"})
    windows_agent.open_app.return_value = True
    with patch("backend.services.control_service.os.startfile", side_effect=OSError("boom")):
        assert svc.start_app("brave") is True
    windows_agent.open_app.assert_called_once_with("brave")


# ----------------------------------------------------------------------
# focus_window — dünne Weiterleitung
# ----------------------------------------------------------------------
def test_focus_window_delegates_to_windows_agent():
    svc, windows_agent = make_service()
    windows_agent.switch_to_window.return_value = True
    assert svc.focus_window("Obsidian") is True
    windows_agent.switch_to_window.assert_called_once_with("Obsidian")


# ----------------------------------------------------------------------
# apps.json laden — kein Absturz bei fehlender/kaputter Datei (Regel 4/10)
# ----------------------------------------------------------------------
def test_missing_apps_json_does_not_crash(tmp_path):
    with patch("backend.services.control_service.APPS_CONFIG_PATH", tmp_path / "does_not_exist.json"):
        svc, windows_agent = make_service(apps=None)
        # apps.json wird im echten __init__ geladen -> neu konstruieren unter Patch
        from backend.services.control_service import ControlService as CS
        svc2 = CS(windows_agent)
    assert svc2._apps == {}


def test_broken_apps_json_does_not_crash(tmp_path):
    broken = tmp_path / "apps.json"
    broken.write_text("{not valid json", encoding="utf-8")
    with patch("backend.services.control_service.APPS_CONFIG_PATH", broken):
        from backend.services.control_service import ControlService as CS
        svc = CS(MagicMock())
    assert svc._apps == {}
