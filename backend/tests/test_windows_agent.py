"""Tests für die neuen WindowsAgentService-Methoden (WebResearchAgent
Feature 2: echter PC-Modus). pyautogui/pyperclip/PIL werden gemockt — kein
echter Mausklick/keine echte Texteingabe/kein echter Screenshot im Test.
Gleiches Muster wie test_vision_service.py::test_analyze_screenshot_* (echte,
lazy importierte Module direkt patchen statt sys.modules zu manipulieren)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from backend.services.windows_agent import WindowsAgentService


# ----------------------------------------------------------------------
# take_screenshot()
# ----------------------------------------------------------------------
def test_take_screenshot_returns_png_bytes_of_all_screens():
    fake_image = MagicMock()
    fake_image.save.side_effect = lambda buf, format=None: buf.write(b"\x89PNG-fake")
    with patch("PIL.ImageGrab.grab", return_value=fake_image, create=True) as mock_grab:
        agent = WindowsAgentService()
        result = agent.take_screenshot()
    mock_grab.assert_called_once_with(all_screens=True)
    assert result == b"\x89PNG-fake"


def test_take_screenshot_returns_none_on_failure():
    with patch("PIL.ImageGrab.grab", side_effect=RuntimeError("keine Anzeige"), create=True):
        agent = WindowsAgentService()
        assert agent.take_screenshot() is None


# ----------------------------------------------------------------------
# mouse_click()
# ----------------------------------------------------------------------
def test_mouse_click_calls_pyautogui_click_with_coordinates():
    with patch("pyautogui.click", create=True) as mock_click:
        agent = WindowsAgentService()
        assert agent.mouse_click(100, 200) is True
    mock_click.assert_called_once_with(100, 200)


def test_mouse_click_returns_false_on_failure():
    with patch("pyautogui.click", side_effect=RuntimeError("boom"), create=True):
        agent = WindowsAgentService()
        assert agent.mouse_click(1, 2) is False


# ----------------------------------------------------------------------
# keyboard_type() — bewusst über Zwischenablage + Strg+V, nicht typewrite()
# (siehe Docstring: Unicode-/Umlaut-Zuverlässigkeit)
# ----------------------------------------------------------------------
def test_keyboard_type_copies_to_clipboard_and_pastes():
    with patch("pyperclip.paste", return_value="", create=True), \
         patch("pyperclip.copy", create=True) as mock_copy, \
         patch("pyautogui.hotkey", create=True) as mock_hotkey:
        agent = WindowsAgentService()
        assert agent.keyboard_type("Hallo Trinity, äöüß!") is True
    mock_copy.assert_called_once_with("Hallo Trinity, äöüß!")
    mock_hotkey.assert_called_once_with("ctrl", "v")


def test_keyboard_type_restores_the_previous_text_after_pasting():
    """2026-09-26: vorher blieb Trinitys Text in der echten Zwischenablage des Nutzers."""
    calls = []
    with patch("pyperclip.paste", return_value="Notiz des Nutzers", create=True), \
         patch("pyperclip.copy", side_effect=lambda t: calls.append(("copy", t)), create=True), \
         patch("pyautogui.hotkey", side_effect=lambda *k: calls.append(("hotkey", k)), create=True), \
         patch("backend.services.windows_agent.time.sleep", side_effect=lambda s: calls.append(("sleep", s))):
        assert WindowsAgentService().keyboard_type("Suchbegriff") is True
    assert calls == [("copy", "Suchbegriff"), ("hotkey", ("ctrl", "v")), ("sleep", 0.5), ("copy", "Notiz des Nutzers")]


def test_keyboard_type_still_types_when_the_clipboard_cannot_be_read():
    with patch("pyperclip.paste", side_effect=RuntimeError("kein Text"), create=True), \
         patch("pyperclip.copy", create=True) as mock_copy, \
         patch("pyautogui.hotkey", create=True):
        assert WindowsAgentService().keyboard_type("Text") is True
    mock_copy.assert_called_once_with("Text")


def test_keyboard_type_empty_string_does_nothing():
    with patch("pyperclip.copy", create=True) as mock_copy:
        agent = WindowsAgentService()
        assert agent.keyboard_type("") is False
    mock_copy.assert_not_called()


def test_keyboard_type_returns_false_on_failure():
    with patch("pyperclip.paste", return_value="", create=True), \
         patch("pyperclip.copy", side_effect=RuntimeError("boom"), create=True):
        agent = WindowsAgentService()
        assert agent.keyboard_type("Text") is False


# ----------------------------------------------------------------------
# press_keys()
# ----------------------------------------------------------------------
def test_press_keys_calls_pyautogui_hotkey():
    with patch("pyautogui.hotkey", create=True) as mock_hotkey:
        agent = WindowsAgentService()
        assert agent.press_keys("ctrl", "l") is True
    mock_hotkey.assert_called_once_with("ctrl", "l")


def test_press_keys_single_key():
    with patch("pyautogui.hotkey", create=True) as mock_hotkey:
        agent = WindowsAgentService()
        assert agent.press_keys("enter") is True
    mock_hotkey.assert_called_once_with("enter")


def test_press_keys_without_any_keys_returns_false():
    with patch("pyautogui.hotkey", create=True) as mock_hotkey:
        agent = WindowsAgentService()
        assert agent.press_keys() is False
    mock_hotkey.assert_not_called()


def test_press_keys_returns_false_on_failure():
    with patch("pyautogui.hotkey", side_effect=RuntimeError("boom"), create=True):
        agent = WindowsAgentService()
        assert agent.press_keys("ctrl", "t") is False


# ----------------------------------------------------------------------
# focus_browser()
# ----------------------------------------------------------------------
def test_focus_browser_tries_known_browsers_in_order_and_stops_at_first_hit():
    agent = WindowsAgentService()
    calls = []

    def fake_switch(needle):
        calls.append(needle)
        return needle == "Brave"

    agent.switch_to_window = fake_switch
    assert agent.focus_browser() is True
    assert calls == ["Chrome", "Brave"]  # Chrome zuerst probiert (kein Treffer), dann Brave (Treffer, gestoppt)


def test_focus_browser_returns_false_when_no_browser_window_found():
    agent = WindowsAgentService()
    agent.switch_to_window = MagicMock(return_value=False)
    assert agent.focus_browser() is False
    assert agent.switch_to_window.call_count == 4  # Chrome, Brave, Edge, Firefox — alle probiert


# ---- 2026-09-26: auch Trinitys eigener Browser bekommt aus "YouTube" eine echte Adresse ----
def test_open_browser_resolves_a_bare_site_name_before_navigating():
    page = MagicMock()
    playwright = MagicMock()
    playwright.chromium.launch.return_value.new_page.return_value = page
    sync_playwright = MagicMock(return_value=MagicMock(start=MagicMock(return_value=playwright)))
    with patch("playwright.sync_api.sync_playwright", sync_playwright):
        assert WindowsAgentService().open_browser("YouTube") is True
    page.goto.assert_called_once_with("https://www.youtube.com", timeout=15000)


# ----------------------------------------------------------------------
# Fähigkeiten-Test 2026-10-28 (echt): „Verschiebe bericht.txt vom Desktop in den Ordner Dokumente“ -> Parser lieferte
# C:\Users\%username%\Desktop\… und …\Dokumente; %username% blieb stehen, der Ordner heißt Documents
# ----------------------------------------------------------------------
def _fake_profile(tmp_path, monkeypatch):
    from backend.services import windows_agent as wa

    folders = {"desktop": tmp_path / "Desktop", "dokumente": tmp_path / "Documents"}
    for folder in folders.values():
        folder.mkdir()
    monkeypatch.setattr(wa, "known_folder", lambda name: folders.get(wa._FOLDER_NAMES.get(str(name).lower(), "")))
    return folders


def test_spoken_user_folders_and_variables_are_resolved(tmp_path, monkeypatch):
    from backend.services.windows_agent import resolve_user_path

    folders = _fake_profile(tmp_path, monkeypatch)
    name = "trinity-test-7f3a.txt"
    assert resolve_user_path("C:\\Users\\%username%\\Desktop\\" + name) == str(folders["desktop"] / name)
    assert resolve_user_path("C:\\Users\\%username%\\Dokumente") == str(folders["dokumente"])
    assert resolve_user_path("Schreibtisch/" + name) == str(folders["desktop"] / name)
    assert resolve_user_path("~/Documents") == str(folders["dokumente"])


def test_existing_or_foreign_paths_stay_as_they_are(tmp_path, monkeypatch):
    from backend.services.windows_agent import resolve_user_path

    _fake_profile(tmp_path, monkeypatch)
    real = tmp_path / "Dokumente" / "echt.txt"
    real.parent.mkdir()
    real.write_text("x", encoding="utf-8")
    assert resolve_user_path(str(real)) == str(real)                      # existiert: nie umbiegen
    assert resolve_user_path("D:\\nix\\da.txt") == "D:\\nix\\da.txt"
    assert resolve_user_path("Quatsch\\da.txt") == "Quatsch\\da.txt"
    assert resolve_user_path("Desktop\\gibt\\es\\nicht.txt").endswith("Desktop\\gibt\\es\\nicht.txt")  # Ordner fehlt


def test_move_file_moves_from_the_spoken_desktop_into_the_spoken_documents(tmp_path, monkeypatch):
    folders = _fake_profile(tmp_path, monkeypatch)
    source = folders["desktop"] / "trinity-test-7f3a.txt"
    source.write_text("Bericht", encoding="utf-8")
    agent = WindowsAgentService()
    assert agent.move_file("C:\\Users\\%username%\\Desktop\\trinity-test-7f3a.txt", "C:\\Users\\%username%\\Dokumente")
    assert not source.exists() and (folders["dokumente"] / "trinity-test-7f3a.txt").read_text(encoding="utf-8") == "Bericht"


def test_the_real_known_folder_lookup_finds_the_profile_folders():
    """Echte Windows-Abfrage (ändert nichts)."""
    from backend.services.windows_agent import known_folder

    assert known_folder("Desktop") is not None and known_folder("Dokumente").name.lower() in ("documents", "dokumente")
    assert known_folder("Quatsch") is None
