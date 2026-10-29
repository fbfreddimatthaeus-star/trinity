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


def test_proxy_server_is_passed_to_chromium_including_loopback():
    from backend.services import web_browser_service as wbs

    factory, page, _browser, playwright_instance = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", factory):
        WebBrowserService(proxy_server="http://127.0.0.1:5555").navigate("https://ok.de")
    assert playwright_instance.chromium.launch.call_args.kwargs == {
        "headless": True, "proxy": {"server": "http://127.0.0.1:5555", "bypass": "<-loopback>"},
        "args": list(wbs.ISOLATION_ARGS)}
    # WebRTC (UDP am Proxy vorbei) ist im Netzwerk-Stack gesperrt und aus jeder Seite entfernt
    assert "--force-webrtc-ip-handling-policy=disable_non_proxied_udp" in wbs.ISOLATION_ARGS
    page.add_init_script.assert_called_once_with(wbs.NO_WEBRTC_SCRIPT)
    assert "RTCPeerConnection" in wbs.NO_WEBRTC_SCRIPT
    plain_factory, plain_page, _b, plain_pw = make_mocked_playwright()
    with patch("playwright.sync_api.sync_playwright", plain_factory):
        WebBrowserService().navigate("https://ok.de")
    assert plain_pw.chromium.launch.call_args.kwargs == {"headless": True}
    plain_page.add_init_script.assert_not_called()


def test_resolve_public_address_rejects_private_mixed_and_unresolvable(monkeypatch):
    import socket

    from backend.services import web_browser_service as wbs

    table = {"oeffentlich.de": ["93.184.215.14"], "gemischt.de": ["93.184.215.14", "192.168.0.10"],
             "rebind.de": ["127.0.0.1"], "v6.de": ["2606:2800:21f:cb07:6820:80da:af6b:8b2c"]}

    def fake(host, *_a, **_k):
        if host not in table:
            raise OSError("nicht auflösbar")
        return [(2, 1, 6, "", (ip, 0)) for ip in table[host]]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    assert wbs.resolve_public_address("oeffentlich.de") == "93.184.215.14"
    assert wbs.resolve_public_address("v6.de").startswith("2606:")
    for host in ("gemischt.de", "rebind.de", "gibtsnicht.de", "localhost", "drucker.local", "[::1]", ""):
        assert wbs.resolve_public_address(host) is None, host


def _recv_until(sock, marker, limit=65536):
    data = b""
    while marker not in data and len(data) < limit:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


def test_public_only_proxy_tunnels_checked_targets_and_blocks_the_rest(monkeypatch):
    """Echte Sockets: der Proxy verbindet nur zu geprüften Adressen und schreibt einfache HTTP-Anfragen um."""
    import socket
    import threading

    from backend.services import web_browser_service as wbs

    upstream = socket.socket()
    upstream.bind(("127.0.0.1", 0))
    upstream.listen(5)
    port = upstream.getsockname()[1]
    seen = []

    def serve():
        for _ in range(2):
            conn, _ = upstream.accept()
            with conn:
                data = conn.recv(65536)
                seen.append(data)
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok" if data.startswith(b"GET") else data)

    threading.Thread(target=serve, daemon=True).start()
    # „oeffentlich.example“ gilt hier als öffentlich und zeigt (nur im Test) auf den lokalen Upstream
    monkeypatch.setattr(wbs, "resolve_public_address", lambda host: "127.0.0.1" if host == "oeffentlich.example" else None)
    proxy = wbs.PublicOnlyProxy(timeout=5)
    proxy.ports = {port}
    try:
        with socket.create_connection(("127.0.0.1", proxy.port), timeout=5) as client:
            client.sendall(f"CONNECT oeffentlich.example:{port} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
            assert _recv_until(client, b"\r\n\r\n").startswith(b"HTTP/1.1 200")
            client.sendall(b"ping")
            assert client.recv(16) == b"ping"
        with socket.create_connection(("127.0.0.1", proxy.port), timeout=5) as client:
            client.sendall(f"GET http://oeffentlich.example:{port}/seite?a=1 HTTP/1.1\r\nHost: oeffentlich.example\r\n"
                           f"Proxy-Connection: keep-alive\r\n\r\n".encode())
            assert _recv_until(client, b"ok").endswith(b"ok")
        request = seen[-1].decode()
        assert request.startswith("GET /seite?a=1 HTTP/1.1\r\n") and "Connection: close" in request
        assert "Proxy-Connection" not in request
        for target in (f"CONNECT intern.example:{port} HTTP/1.1", f"CONNECT 127.0.0.1:{port} HTTP/1.1",
                       "CONNECT oeffentlich.example:22 HTTP/1.1", f"GET http://intern.example:{port}/ HTTP/1.1"):
            with socket.create_connection(("127.0.0.1", proxy.port), timeout=5) as client:
                client.sendall(target.encode() + b"\r\nHost: x\r\n\r\n")
                assert _recv_until(client, b"\r\n\r\n").startswith(b"HTTP/1.1 403"), target
        assert len(seen) == 2 and len(proxy.blocked) == 4
    finally:
        proxy.close()
        upstream.close()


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
