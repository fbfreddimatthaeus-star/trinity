"""Tests für WebBrowserService — Playwright wird komplett gemockt (kein
echtes Internet/kein echter Chromium-Prozess im Test, wie im Auftrag
verlangt). Ein echter, live gegen echtes Playwright/echtes Internet
laufender Test gehört nicht in die automatisierte Suite (Netzwerk-
Flakiness, Anti-Bot-Sperren) — siehe STATUS.md für den manuellen Live-Test."""
from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

from backend.services.web_browser_service import WebBrowserService


def make_mocked_playwright():
    """Baut eine MagicMock-Kette, die dieselben Aufrufe wie die echte
    Playwright sync API beantwortet: sync_playwright().start().chromium.
    launch(...).new_page() -> page. Gibt (sync_playwright_mock, page_mock)
    zurück."""
    page = MagicMock()
    browser = MagicMock()
    browser.new_page.return_value = page
    playwright_instance = MagicMock()
    playwright_instance.chromium.launch.return_value = browser
    sync_playwright_factory = MagicMock()
    sync_playwright_factory.return_value.start.return_value = playwright_instance
    return sync_playwright_factory, page, browser, playwright_instance


def test_navigate_starts_browser_and_returns_true():
    factory, page, browser, _pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        assert svc.navigate("example.com") is True
    page.goto.assert_called_once()
    assert page.goto.call_args.args[0] == "https://example.com"
    browser.new_page.assert_called_once()


def test_request_filter_aborts_requests_it_rejects():
    """2026-10-29 (Display-Screenshots): jede Anfrage der Seite läuft durch den Filter."""
    factory, page, _browser, _pw = make_mocked_playwright()
    service = WebBrowserService(request_filter=lambda url: url.startswith("https://ok.de"))
    with patch("playwright.sync_api.sync_playwright", factory):
        assert service.navigate("https://ok.de") is True
    pattern, handler = page.route.call_args.args
    assert pattern == "**/*"
    good, bad = MagicMock(), MagicMock()
    good.request.url, bad.request.url = "https://ok.de/a.png", "http://192.168.0.1/"
    handler(good)
    handler(bad)
    good.continue_.assert_called_once()
    bad.abort.assert_called_once()
    good.abort.assert_not_called()
    bad.continue_.assert_not_called()
    plain_factory, plain_page, _b, _p = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", plain_factory):
        WebBrowserService().navigate("https://ok.de")
    plain_page.route.assert_not_called()


def test_navigate_without_url_returns_false_without_starting_browser():
    factory, _page, _browser, _pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        assert svc.navigate("") is False
    factory.assert_not_called()


def test_navigate_keeps_explicit_http_scheme():
    factory, page, _browser, _pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("http://example.com")
    assert page.goto.call_args.args[0] == "http://example.com"


def test_missing_playwright_returns_false_and_sets_last_error():
    with patch.dict(sys.modules, {"playwright.sync_api": None}):
        svc = WebBrowserService()
        assert svc.navigate("example.com") is False
    assert svc.last_error == "deps_missing"


def test_launch_failure_returns_false_and_sets_last_error():
    factory, _page, _browser, _pw = make_mocked_playwright()
    factory.return_value.start.side_effect = RuntimeError("boom")
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        assert svc.navigate("example.com") is False
    assert svc.last_error == "launch_failed"
    assert svc.is_open is False


def test_navigate_failure_returns_false_and_sets_last_error():
    factory, page, _browser, _pw = make_mocked_playwright()
    page.goto.side_effect = RuntimeError("timeout")
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        assert svc.navigate("example.com") is False
    assert svc.last_error == "navigate_failed"


def test_second_navigate_reuses_the_same_session():
    factory, _page, browser, _pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        svc.navigate("example.org")
    browser.new_page.assert_called_once()  # nur einmal gestartet, nicht pro navigate()


def test_methods_before_any_navigate_return_safe_defaults():
    svc = WebBrowserService()
    assert svc.screenshot() is None
    assert svc.click(1, 2) is False
    assert svc.type_text("hallo") is False
    assert svc.scroll() is False
    assert svc.get_text() == ""
    assert svc.get_links() == []
    assert svc.current_url() == ""
    assert svc.is_open is False
    svc.close()  # darf nie crashen, auch ohne offene Session


def test_screenshot_returns_page_screenshot_bytes():
    factory, page, _browser, _pw = make_mocked_playwright()
    page.screenshot.return_value = b"\x89PNG-fake"
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        assert svc.screenshot() == b"\x89PNG-fake"
    page.screenshot.assert_called_once_with(type="png")


def test_click_calls_mouse_click_with_coordinates():
    factory, page, _browser, _pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        assert svc.click(100, 200) is True
    page.mouse.click.assert_called_once_with(100, 200)


def test_type_text_calls_keyboard_type():
    factory, page, _browser, _pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        assert svc.type_text("Hallo Trinity") is True
    page.keyboard.type.assert_called_once_with("Hallo Trinity")


def test_type_text_with_empty_string_does_nothing():
    factory, page, _browser, _pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        assert svc.type_text("") is False
    page.keyboard.type.assert_not_called()


def test_scroll_down_uses_positive_amount_up_uses_negative():
    factory, page, _browser, _pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        svc.scroll("down", 500)
        svc.scroll("up", 500)
    assert page.mouse.wheel.call_args_list[0].args == (0, 500)
    assert page.mouse.wheel.call_args_list[1].args == (0, -500)


def test_get_text_returns_inner_text_of_body():
    factory, page, _browser, _pw = make_mocked_playwright()
    page.inner_text.return_value = "Sichtbarer Seitentext"
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        assert svc.get_text() == "Sichtbarer Seitentext"
    page.inner_text.assert_called_once_with("body")


def test_get_links_returns_list_of_text_href_dicts():
    factory, page, _browser, _pw = make_mocked_playwright()
    page.eval_on_selector_all.return_value = [{"text": "Beispiel", "href": "https://example.com/a"}]
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        links = svc.get_links()
    assert links == [{"text": "Beispiel", "href": "https://example.com/a"}]


def test_current_url_returns_page_url():
    factory, page, _browser, _pw = make_mocked_playwright()
    page.url = "https://example.com/reached"
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        assert svc.current_url() == "https://example.com/reached"


def test_close_stops_playwright_and_resets_state():
    factory, _page, browser, pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        svc.close()
    browser.close.assert_called_once()
    pw.stop.assert_called_once()
    assert svc.is_open is False


def test_close_never_crashes_even_if_browser_close_raises():
    factory, _page, browser, _pw = make_mocked_playwright()
    browser.close.side_effect = RuntimeError("already gone")
    with patch("playwright.sync_api.sync_playwright", factory):
        svc = WebBrowserService()
        svc.navigate("example.com")
        svc.close()  # darf nicht werfen
    assert svc.is_open is False
