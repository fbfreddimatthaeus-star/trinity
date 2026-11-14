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


# ======================================================================
# Beta-Vorbereitung 3.5 — Browser: apps.browser, dann Chrome, Brave, Edge
# ======================================================================
import pytest  # noqa: E402

from backend.services import control_service as cs  # noqa: E402


def make_browser_service(installed=None, browser="", which=None, monkeypatch=None):
    """`installed`: {"chrome": "C:\\...\\chrome.exe", ...} — was als installiert gilt."""
    svc = ControlService(MagicMock(), {"apps": {"browser": browser}} if browser is not None else {})
    svc._apps = {}
    installed = installed or {}
    svc._installed_browser_path = lambda name: installed.get(name)
    return svc


CHROME, BRAVE, EDGE = r"C:\B\chrome.exe", r"C:\B\brave.exe", r"C:\B\msedge.exe"


def test_browser_order_prefers_chrome_then_brave_then_edge():
    everything = {"chrome": CHROME, "brave": BRAVE, "edge": EDGE}
    assert make_browser_service(everything).resolve_browser() == ("chrome", CHROME)
    assert make_browser_service({"brave": BRAVE, "edge": EDGE}).resolve_browser() == ("brave", BRAVE)
    assert make_browser_service({"edge": EDGE}).resolve_browser() == ("edge", EDGE)


def test_no_browser_found_returns_none_and_start_reports_failure():
    svc = make_browser_service({})
    assert svc.resolve_browser() is None
    with patch("backend.services.control_service.os.startfile") as startfile:
        assert svc.start_browser() is False
    startfile.assert_not_called()


def test_configured_browser_by_name_wins_over_the_order():
    svc = make_browser_service({"chrome": CHROME, "edge": EDGE}, browser="edge")
    assert svc.resolve_browser() == ("edge", EDGE)


def test_configured_browser_by_full_path_wins(tmp_path):
    exe = tmp_path / "MeinBrowser.exe"
    exe.write_text("")
    svc = make_browser_service({"chrome": CHROME}, browser=str(exe))
    assert svc.resolve_browser() == ("meinbrowser", str(exe))


def test_configured_path_may_be_quoted_as_copied_from_the_explorer(tmp_path):
    exe = tmp_path / "vivaldi.exe"
    exe.write_text("")
    svc = make_browser_service({}, browser=f'"{exe}"')
    assert svc.resolve_browser() == ("vivaldi", str(exe))


def test_configured_program_name_is_looked_up_in_the_path(monkeypatch):
    monkeypatch.setattr(cs.shutil, "which", lambda name: r"C:\Tools\firefox.exe" if name == "firefox" else None)
    svc = make_browser_service({"chrome": CHROME}, browser="firefox")
    assert svc.resolve_browser() == ("firefox", r"C:\Tools\firefox.exe")


def test_unfindable_configured_browser_falls_back_to_the_order_instead_of_failing(monkeypatch):
    monkeypatch.setattr(cs.shutil, "which", lambda name: None)
    svc = make_browser_service({"brave": BRAVE}, browser="gibt-es-nicht")
    assert svc.resolve_browser() == ("brave", BRAVE)


def test_empty_or_wrongly_typed_setting_means_not_configured():
    for value in ("", "   ", None, 0, ["chrome"]):
        svc = ControlService(MagicMock(), {"apps": {"browser": value}})
        assert svc._configured_browser() is None, value
    assert ControlService(MagicMock())._configured_browser() is None          # gar keine Settings
    assert ControlService(MagicMock(), {})._configured_browser() is None


def test_start_app_browser_alias_starts_the_resolved_browser():
    svc = make_browser_service({"brave": BRAVE})
    with patch("backend.services.control_service.os.startfile") as startfile:
        for word in ("Browser", "browser", "Webbrowser", "internet", "Standardbrowser"):
            assert svc.start_app(word) is True
    assert startfile.call_count == 5
    startfile.assert_called_with(BRAVE)


def test_start_app_browser_without_any_browser_is_false_not_a_crash():
    svc = make_browser_service({})
    svc.windows_agent.open_app.return_value = False
    assert svc.start_app("browser") is False


def test_a_user_defined_browser_entry_in_apps_json_still_wins():
    """Wer "browser" selbst in config/apps.json belegt hat, behält sein Verhalten."""
    svc = make_browser_service({"chrome": CHROME})
    svc._apps = {"browser": "vivaldi.exe"}
    with patch("backend.services.control_service.os.startfile") as startfile:
        assert svc.start_app("browser") is True
    startfile.assert_called_once_with("vivaldi.exe")


def test_named_browsers_still_go_through_apps_json_as_before():
    svc = make_browser_service({"chrome": CHROME})
    svc._apps = {"chrome": "chrome.exe"}
    with patch("backend.services.control_service.os.startfile") as startfile:
        svc.start_app("Chrome")
    startfile.assert_called_once_with("chrome.exe")


def test_urls_open_in_the_default_browser_unless_apps_browser_is_set():
    svc = make_browser_service({"chrome": CHROME}, browser="")
    with patch("backend.services.control_service.os.startfile") as startfile:
        assert svc.open_browser("example.com") is True
    startfile.assert_called_once_with("https://example.com")     # Standard-Browser, NICHT Chrome


def test_urls_open_in_the_configured_browser_with_the_address_as_argument():
    svc = make_browser_service({"edge": EDGE}, browser="edge")
    with patch("backend.services.control_service.os.startfile") as startfile:
        assert svc.open_browser("example.com") is True
    startfile.assert_called_once_with(EDGE, arguments="https://example.com")


def test_a_configured_browser_that_fails_to_start_falls_back_to_the_default_browser():
    svc = make_browser_service({"edge": EDGE}, browser="edge")
    calls = []

    def flaky(path, *args, **kwargs):
        calls.append((path, kwargs))
        if kwargs.get("arguments"):
            raise OSError("kaputt")

    with patch("backend.services.control_service.os.startfile", side_effect=flaky):
        assert svc.open_browser("example.com") is True
    assert calls[-1] == ("https://example.com", {})


def test_the_real_registry_lookup_returns_an_existing_file_or_none():
    """Läuft auf der echten Maschine (nichts wird gestartet): ein Treffer muss eine Datei sein."""
    svc = ControlService(MagicMock(), {})
    for name in cs.BROWSER_ORDER:
        path = svc._installed_browser_path(name)
        assert path is None or __import__("os").path.isfile(path)
    assert svc._installed_browser_path("firefox") is None      # nicht Teil der Reihenfolge


# ======================================================================
# Beta-Vorbereitung 3.4 — close_app(): höflich schließen, ehrlich melden
# ======================================================================
def make_close_service(windows_sequence, post_ok=True):
    """`windows_sequence`: was aufeinanderfolgende Fenster-Abfragen liefern (letzter Eintrag bleibt)."""
    svc = ControlService(MagicMock(), {})
    svc._apps = {"chrome": "chrome.exe", "notepad": "notepad.exe"}
    svc.close_wait_seconds = 0.3
    remaining = list(windows_sequence)

    def fake_windows(executables, titles=()):
        svc.asked_for = list(executables)
        svc.asked_titles = set(titles)
        return remaining.pop(0) if len(remaining) > 1 else remaining[0]

    svc._app_windows = fake_windows
    svc._post_close = MagicMock(return_value=post_ok)
    return svc


@pytest.fixture(autouse=True)
def fast_sleep(monkeypatch):
    monkeypatch.setattr(cs.time, "sleep", lambda _s: None)


def test_close_app_reports_closed_only_when_the_windows_are_really_gone():
    svc = make_close_service([[(101, "chrome.exe"), (102, "chrome.exe")], []])
    assert svc.close_app("Chrome") == cs.CLOSED
    assert [c.args[0] for c in svc._post_close.call_args_list] == [101, 102]   # jedes Fenster gebeten


def test_close_app_says_still_open_when_the_app_keeps_its_window():
    """z.B. "Möchten Sie die Änderungen speichern?" — dann nie "geschlossen" behaupten."""
    svc = make_close_service([[(7, "notepad.exe")]])
    assert svc.close_app("notepad") == cs.STILL_OPEN
    svc._post_close.assert_called_once_with(7)


def test_close_app_says_not_running_without_touching_anything():
    svc = make_close_service([[]])
    assert svc.close_app("chrome") == cs.NOT_RUNNING
    svc._post_close.assert_not_called()


def test_close_app_never_closes_the_windows_shell_consoles_or_trinity_itself():
    svc = make_close_service([[(1, "explorer.exe")]])
    for name in ("explorer", "Explorer", "cmd", "powershell", "Windows Terminal", "windowsterminal",
                 "python", "electron", "node", "dwm"):
        assert svc.close_app(name) == cs.PROTECTED, name
    svc._post_close.assert_not_called()


def test_close_app_skips_a_protected_window_even_if_the_name_led_to_it():
    svc = make_close_service([[(1, "explorer.exe")]])
    svc._executables_for = lambda key: ["irgendwas.exe"]   # Name geriet an ein geschütztes Fenster
    assert svc.close_app("irgendwas") == cs.UNAVAILABLE
    svc._post_close.assert_not_called()


def test_close_app_says_unavailable_when_no_window_could_be_addressed():
    svc = make_close_service([[(5, "chrome.exe")]], post_ok=False)
    assert svc.close_app("chrome") == cs.UNAVAILABLE


def test_close_app_says_unavailable_when_windows_cannot_be_enumerated():
    svc = ControlService(MagicMock(), {})
    svc._app_windows = MagicMock(side_effect=OSError("nur unter Windows"))
    assert svc.close_app("chrome") == cs.UNAVAILABLE


def test_close_app_says_unavailable_without_a_name():
    svc = make_close_service([[]])
    for name in ("", "   ", None):
        assert svc.close_app(name) == cs.UNAVAILABLE


def test_close_app_survives_a_failing_post_to_one_window():
    svc = make_close_service([[(1, "chrome.exe"), (2, "chrome.exe")], []])
    svc._post_close = MagicMock(side_effect=[RuntimeError("Fenster weg"), True])
    assert svc.close_app("chrome") == cs.CLOSED


def test_close_app_check_failure_after_asking_is_reported_honestly():
    svc = make_close_service([[(1, "chrome.exe")]])
    calls = {"n": 0}

    def flaky(executables, titles=()):  # noqa: ARG001
        calls["n"] += 1
        if calls["n"] == 1:
            return [(1, "chrome.exe")]
        raise OSError("Abfrage kaputt")

    svc._app_windows = flaky
    assert svc.close_app("chrome") == cs.UNAVAILABLE


def test_executables_come_from_apps_json_the_browser_table_and_the_plain_name():
    svc = ControlService(MagicMock(), {})
    svc._apps = {"editor": "notepad.exe", "mein tool": r"C:\Tools\tool.exe"}
    assert svc._executables_for("editor")[0] == "notepad.exe"
    assert svc._executables_for("mein tool")[0] == "tool.exe"
    assert "msedge.exe" in svc._executables_for("edge")
    assert svc._executables_for("spotify") == ["spotify.exe"]
    assert svc._executables_for("mein programm") == ["meinprogramm.exe", "mein programm.exe"]


def test_closing_the_browser_word_targets_the_configured_one_first():
    svc = ControlService(MagicMock(), {"apps": {"browser": "edge"}})
    svc._installed_browser_path = lambda name: EDGE if name == "edge" else None
    exes = svc._executables_for("browser")
    assert exes[0] == "msedge.exe" and set(exes) >= {"chrome.exe", "brave.exe", "firefox.exe"}


def test_close_app_waits_at_most_the_configured_time(monkeypatch):
    svc = make_close_service([[(7, "notepad.exe")]])
    svc.close_wait_seconds = 1.0
    clock = {"t": 0.0}
    monkeypatch.setattr(cs.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(cs.time, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))
    assert svc.close_app("notepad") == cs.STILL_OPEN
    assert 1.0 <= clock["t"] <= 1.5        # wartet, gibt aber nicht ewig auf


def test_the_real_window_enumeration_runs_and_finds_nothing_for_an_unknown_program():
    """Echte Win32-Abfrage (ändert nichts)."""
    svc = ControlService(MagicMock(), {})
    assert svc._app_windows(["gibt-es-sicher-nicht-xyz.exe"]) == []


# ---- Abschluss-Review: keine Kommandozeilen-Optionen über eine erzeugte Adresse einschleusen ----
@pytest.mark.parametrize("url", [
    "https://x.de --kiosk",
    "https://x.de --user-data-dir=C:/Temp",
    'https://x.de" --incognito',
    "https://x.de\t--app=https://boese.de",
    "https://x.de\n--kiosk",
])
def test_an_address_with_extra_options_never_reaches_the_configured_browser_as_an_argument(url):
    svc = make_browser_service({"edge": EDGE}, browser="edge")
    with patch("backend.services.control_service.os.startfile") as startfile:
        assert svc.open_browser(url) is True
    for call in startfile.call_args_list:
        assert "arguments" not in call.kwargs, f"Adresse ging als Argument an den Browser: {call}"
        assert call.args[0] != EDGE


def test_a_clean_address_still_goes_to_the_configured_browser():
    svc = make_browser_service({"edge": EDGE}, browser="edge")
    with patch("backend.services.control_service.os.startfile") as startfile:
        svc.open_browser("https://example.com/pfad?a=1&b=2#teil")
    startfile.assert_called_once_with(EDGE, arguments="https://example.com/pfad?a=1&b=2#teil")


# ---- 2026-09-26: Seitenname statt Adresse ("Mach mal YouTube in meinem Browser auf" -> url "YouTube") ----
@pytest.mark.parametrize("raw, expected", [
    ("YouTube", "https://www.youtube.com"),
    ("https://YouTube", "https://www.youtube.com"),
    ("https://YouTube/", "https://www.youtube.com"),
    ("youtube music", "https://music.youtube.com"),
    ("Netflix", "https://www.netflix.com"),
    ("Disney+", "https://www.disneyplus.com"),
    ("youtube.com", "https://youtube.com"),
    ("https://www.youtube.com/watch?v=abc", "https://www.youtube.com/watch?v=abc"),
    ("localhost:8090", "https://localhost:8090"),
    ("http://192.168.1.5:8090/x", "http://192.168.1.5:8090/x"),
    ("  example.com  ", "https://example.com"),
])
def test_normalize_url_turns_site_names_into_addresses_and_keeps_real_addresses(raw, expected):
    assert cs.normalize_url(raw) == expected


def test_an_unknown_name_without_a_domain_becomes_a_web_search_instead_of_a_dead_address():
    assert cs.normalize_url("Elektriker Innung Köln") == "https://duckduckgo.com/?q=Elektriker+Innung+K%C3%B6ln"


@pytest.mark.parametrize("raw", ["file:///C:/Windows/System32/calc.exe", "ms-settings:display", "javascript:alert(1)"])
def test_other_schemes_never_reach_the_browser_as_such(raw):
    assert cs.normalize_url(raw).startswith("https://duckduckgo.com/?q=")


def test_open_browser_opens_youtube_for_the_bare_site_name():
    svc, _ = make_service()
    with patch("backend.services.control_service.os.startfile") as startfile:
        assert svc.open_browser("YouTube") is True
    startfile.assert_called_once_with("https://www.youtube.com")


def test_the_search_engine_is_configurable_and_a_broken_template_falls_back():
    svc = ControlService(MagicMock(), {"apps": {"search_url": "https://www.google.com/search?q={query}"}})
    with patch("backend.services.control_service.os.startfile") as startfile:
        svc.open_browser("Elektriker Köln")
    startfile.assert_called_once_with("https://www.google.com/search?q=Elektriker+K%C3%B6ln")
    assert cs.normalize_url("x y", "ohne platzhalter") == "https://duckduckgo.com/?q=x+y"
    assert cs.normalize_url("x y", "ms-settings:{query}") == "https://duckduckgo.com/?q=x+y"


def test_the_shipped_app_list_knows_office_process_names():
    """Testplan 2026-09-27 (echt): „Schließe Word“ meldete „Word läuft gerade nicht“ — gesucht wurde
    word.exe, Word heißt WINWORD.EXE (PowerPoint: POWERPNT.EXE)."""
    svc = ControlService(MagicMock())                                   # echte config/apps.json
    assert svc._executables_for("word")[0] == "winword.exe"
    assert svc._executables_for("powerpoint")[0] == "powerpnt.exe"
    closing = make_close_service([[(9, "winword.exe")], []])
    closing._apps = dict(svc._apps)
    assert closing.close_app("Word") == cs.CLOSED and closing.asked_for[0] == "winword.exe"


# ---- Fähigkeiten-Test 2026-10-28 (echt): „Schließe den Rechner“ -> not_running, obwohl der Rechner offen war ----
def test_close_app_also_asks_for_store_app_windows_by_their_title():
    """Store-Apps (Rechner, Einstellungen …) zeigen ihr Fenster über ApplicationFrameHost.exe, nicht über calc.exe."""
    svc = make_close_service([[(55, cs.STORE_APP_FRAME)], []])
    svc._apps = {"rechner": "calc.exe", "taschenrechner": "calc.exe", "calculator": "calc.exe"}
    assert svc.close_app("Rechner") == cs.CLOSED
    assert {"rechner", "taschenrechner", "calculator"} <= svc.asked_titles


def test_the_real_store_app_lookup_runs_and_finds_no_window_with_a_made_up_title():
    """Echte Win32-Abfrage samt Titelvergleich (ändert nichts)."""
    svc = ControlService(MagicMock(), {})
    assert svc._app_windows(["gibt-es-sicher-nicht-xyz.exe"], titles={"gibt es sicher nicht xyz"}) == []


def test_close_right_after_own_start_waits_for_the_window(monkeypatch):
    """2026-11-12 (Kunden-Test 11.11.): „Schließe den Rechner“ 60 ms nach „Öffne“ — das Fenster der Store-App kam später."""
    svc = make_close_service([[], [], [(7, "notepad.exe")], []])
    monkeypatch.setattr(cs.os, "startfile", lambda target: None, raising=False)
    assert svc.start_app("notepad") is True
    assert svc.close_app("notepad") == cs.CLOSED
    svc._post_close.assert_called_once_with(7)
    never_started = make_close_service([[]])
    assert never_started.close_app("notepad") == cs.NOT_RUNNING       # ohne eigenen Start keine Wartezeit
