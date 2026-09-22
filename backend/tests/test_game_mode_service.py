"""Tests für GameModeService — Phase 7.3.9/7.3.12. Erkennung = bekannter
Prozess aus process_list ist das Vordergrundfenster (siehe Moduldoc für die
Begründung, warum kein pixelgenauer Fullscreen-Vergleich Voraussetzung ist)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from backend.services.game_mode_service import DEFAULT_PROCESS_LIST, GameModeService


def make_service(**overrides):
    settings = {"game_mode": {"enabled": True}}
    settings["game_mode"].update(overrides)
    return GameModeService(settings)


def _patch_foreground(process_name: str | None, pid: int = 1234):
    fake_psutil = MagicMock()
    if process_name is not None:
        fake_psutil.Process.return_value.name.return_value = process_name.upper()  # Groß/klein darf keine Rolle spielen
    fake_win32gui = MagicMock()
    fake_win32gui.GetForegroundWindow.return_value = 999
    fake_win32process = MagicMock()
    fake_win32process.GetWindowThreadProcessId.return_value = (0, pid)
    return patch.dict(
        "sys.modules",
        {"psutil": fake_psutil, "win32gui": fake_win32gui, "win32process": fake_win32process},
    )


# ----------------------------------------------------------------------
# process_list — Default vs. konfiguriert (7.3.12)
# ----------------------------------------------------------------------
def test_default_process_list_used_when_not_configured():
    svc = make_service()
    assert svc.process_list == {p.lower() for p in DEFAULT_PROCESS_LIST}


def test_custom_process_list_overrides_default_and_is_lowercased():
    svc = make_service(process_list=["MyGame.EXE", "  other.exe  "])
    assert svc.process_list == {"mygame.exe", "other.exe"}


# ----------------------------------------------------------------------
# check() — 7.3.9
# ----------------------------------------------------------------------
def test_check_returns_none_when_disabled():
    svc = make_service(enabled=False, process_list=["game.exe"])
    with _patch_foreground("game.exe"):
        assert svc.check() is None


def test_check_returns_process_name_when_known_game_in_foreground():
    svc = make_service(process_list=["eldenring.exe"])
    with _patch_foreground("eldenring.exe"):
        assert svc.check() == "eldenring.exe"


def test_check_returns_none_when_foreground_is_not_a_known_game():
    svc = make_service(process_list=["eldenring.exe"])
    with _patch_foreground("explorer.exe"):
        assert svc.check() is None


def test_check_returns_none_when_no_foreground_window():
    svc = make_service(process_list=["eldenring.exe"])
    fake_win32gui = MagicMock()
    fake_win32gui.GetForegroundWindow.return_value = 0
    with patch.dict("sys.modules", {"psutil": MagicMock(), "win32gui": fake_win32gui, "win32process": MagicMock()}):
        assert svc.check() is None


def test_check_returns_none_and_no_crash_when_pywin32_missing():
    """Regel 10: kein pywin32/psutil -> Trinity erkennt einfach nie ein
    Spiel, aber stürzt nicht ab."""
    svc = make_service(process_list=["eldenring.exe"])
    with patch.dict("sys.modules", {"win32gui": None}):
        assert svc.check() is None


def test_check_returns_none_and_no_crash_when_process_lookup_raises():
    svc = make_service(process_list=["eldenring.exe"])
    fake_psutil = MagicMock()
    fake_psutil.Error = Exception
    fake_psutil.Process.side_effect = RuntimeError("access denied")
    fake_win32gui = MagicMock()
    fake_win32gui.GetForegroundWindow.return_value = 999
    fake_win32process = MagicMock()
    fake_win32process.GetWindowThreadProcessId.return_value = (0, 1234)
    with patch.dict("sys.modules", {"psutil": fake_psutil, "win32gui": fake_win32gui, "win32process": fake_win32process}):
        assert svc.check() is None


# ----------------------------------------------------------------------
# is_fullscreen() — best-effort Zusatzinfo, nie Voraussetzung für check()
# ----------------------------------------------------------------------
def test_is_fullscreen_true_when_window_covers_monitor():
    svc = make_service()
    fake_win32gui = MagicMock()
    fake_win32gui.GetForegroundWindow.return_value = 999
    fake_win32gui.GetWindowRect.return_value = (0, 0, 1920, 1080)
    fake_win32api = MagicMock()
    fake_win32api.MonitorFromWindow.return_value = "monitor-handle"
    fake_win32api.GetMonitorInfo.return_value = {"Monitor": (0, 0, 1920, 1080)}
    with patch.dict("sys.modules", {"win32gui": fake_win32gui, "win32api": fake_win32api}):
        assert svc.is_fullscreen() is True


def test_is_fullscreen_false_when_window_smaller_than_monitor():
    svc = make_service()
    fake_win32gui = MagicMock()
    fake_win32gui.GetForegroundWindow.return_value = 999
    fake_win32gui.GetWindowRect.return_value = (100, 100, 900, 700)
    fake_win32api = MagicMock()
    fake_win32api.MonitorFromWindow.return_value = "monitor-handle"
    fake_win32api.GetMonitorInfo.return_value = {"Monitor": (0, 0, 1920, 1080)}
    with patch.dict("sys.modules", {"win32gui": fake_win32gui, "win32api": fake_win32api}):
        assert svc.is_fullscreen() is False


def test_is_fullscreen_none_when_not_determinable():
    svc = make_service()
    with patch.dict("sys.modules", {"win32api": None}):
        assert svc.is_fullscreen() is None
