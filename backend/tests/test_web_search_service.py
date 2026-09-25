"""Tests für web_search_service.py (Learn Mode, 2026-09-23). HTTP ist
gemockt — kein echtes Internet im Test (Live-Prüfung steht in STATUS.md)."""
from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from backend.services.web_search_service import (
    WebSearchService,
    decode_ddg_href,
    html_to_text,
    is_public_http_url,
)


@pytest.mark.parametrize("url, ok", [
    ("https://de.wikipedia.org/wiki/Python", True),
    ("http://example.com/a", True),
    ("http://localhost:8765/", False),
    ("http://127.0.0.1/", False),
    ("http://192.168.0.10/", False),
    ("http://10.0.0.1/x", False),
    ("http://169.254.169.254/latest/meta-data", False),
    ("http://trinity.local:8090", False),
    ("file:///C:/Windows/win.ini", False),
    ("javascript:alert(1)", False),
])
def test_only_public_http_urls_are_fetched(url, ok):
    assert is_public_http_url(url) is ok


def test_decode_duckduckgo_redirect_links():
    href = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fdocs.python.org%2F3%2Flibrary%2Fasyncio.html&amp;rut=abc"
    assert decode_ddg_href(href) == "https://docs.python.org/3/library/asyncio.html"
    assert decode_ddg_href("https://duckduckgo.com/y.js?ad_domain=x") is None
    assert decode_ddg_href("https://example.com/direct") == "https://example.com/direct"


def test_html_to_text_drops_navigation_and_scripts():
    html = """<html><head><title>Asyncio Doku</title><script>var x = 1;</script></head><body>
    <nav>Home | Login | Menü</nav>
    <p>asyncio ist eine Bibliothek, um nebenläufigen Code mit async/await zu schreiben.</p>
    <footer>Impressum und Datenschutzhinweise für diese Seite</footer></body></html>"""
    title, text = html_to_text(html)
    assert title == "Asyncio Doku"
    assert "asyncio ist eine Bibliothek" in text
    assert "var x" not in text and "Login" not in text and "Impressum" not in text


def fake_response(json_data=None, text="", status=200, headers=None, content=b""):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = json_data
    response.text = text
    response.content = content
    response.headers = headers or {}
    response.raise_for_status.return_value = None
    return response


def test_wikipedia_search_and_extract():
    service = WebSearchService({})
    service._session = MagicMock()
    service._session.get.side_effect = [
        fake_response({"query": {"search": [{"title": "Koroutine", "snippet": "<span>eine</span> Routine"}]}}),
        fake_response({"query": {"pages": {"1": {"extract": "Eine Koroutine ist ... " * 20 + "\n== Weblinks ==\nhttp://x"}}}}),
    ]
    hits = service.wikipedia_search("Koroutine", "de")
    assert hits[0]["url"] == "https://de.wikipedia.org/wiki/Koroutine" and hits[0]["snippet"] == "eine Routine"
    text = service.wikipedia_extract("Koroutine", "de")
    assert text.startswith("Eine Koroutine") and "Weblinks" not in text


def test_rate_limited_wikipedia_waits_for_retry_after_and_retries(monkeypatch):
    # Live 2026-09-26: Wikimedia antwortete nach ~10 schnellen Anfragen mit 429 (Retry-After: 1)
    # — ohne Wiederholung fand jede Ziel-Recherche 0 Quellen.
    sleeps = []
    monkeypatch.setattr("backend.services.web_search_service.time.sleep", sleeps.append)
    service = WebSearchService({})
    service._session = MagicMock()
    service._session.get.side_effect = [
        fake_response(text="You are making too many requests", status=429, headers={"Retry-After": "1"}),
        fake_response({"query": {"search": [{"title": "Spanische Sprache", "snippet": ""}]}}),
    ]
    hits = service.wikipedia_search("Spanische Sprache", "de")
    assert [h["title"] for h in hits] == ["Spanische Sprache"] and sleeps == [1.0]


def test_rate_limit_gives_up_instead_of_waiting_past_the_deadline(monkeypatch):
    sleeps = []
    monkeypatch.setattr("backend.services.web_search_service.time.sleep", sleeps.append)
    service = WebSearchService({})
    service._session = MagicMock()
    limited = fake_response(text="too many requests", status=429, headers={"Retry-After": "60"})
    limited.raise_for_status.side_effect = requests.HTTPError("429")
    service._session.get.return_value = limited
    assert service.wikipedia_search("x", "de", deadline=time.monotonic() + 2.0) == []
    assert sleeps == [] and service._session.get.call_count == 1


def test_user_agent_follows_the_wikimedia_format_and_contact_is_optional():
    anonymous = WebSearchService({}).user_agent
    assert anonymous.startswith("TrinityLearn/1.0 (persoenlicher Assistent") and " python-requests/" in anonymous
    with_contact = WebSearchService({"learn": {"contact": "https://example.org/trinity"}}).user_agent
    assert with_contact.startswith("TrinityLearn/1.0 (https://example.org/trinity) python-requests/")


def test_duckduckgo_captcha_is_detected_and_skipped_for_the_session():
    service = WebSearchService({})
    service._session = MagicMock()
    service._session.post.return_value = fake_response(text="<html>anomaly bots use DuckDuckGo too</html>", status=202)
    assert service.duckduckgo_search("python") == []
    assert service.ddg_blocked is True


def test_gather_prefers_wikipedia_then_stackoverflow_for_tech_and_respects_exclusions(monkeypatch):
    service = WebSearchService({})
    service.ddg_blocked = True
    monkeypatch.setattr(service, "wikipedia_search", lambda q, lang, limit, deadline: [
        {"title": f"{lang}-Artikel", "url": f"https://{lang}.wikipedia.org/wiki/A", "origin": f"wikipedia-{lang}"}])
    monkeypatch.setattr(service, "wikipedia_extract", lambda title, lang, max_chars, deadline: "Text " * 100)
    monkeypatch.setattr(service, "stackexchange_answers", lambda q, limit, deadline: [
        {"title": "Frage", "url": "https://stackoverflow.com/q/1", "text": "Antwort " * 60, "origin": "stackoverflow"}])
    arxiv = MagicMock(return_value=[])
    monkeypatch.setattr(service, "arxiv_search", arxiv)
    sources = service.gather("Event Loop", max_sources=3, english_query="python event loop", domain="technik",
                             exclude_urls={"https://en.wikipedia.org/wiki/A"})
    assert [s["origin"] for s in sources] == ["wikipedia-de", "stackoverflow"]
    arxiv.assert_not_called()  # arXiv nur für domain "wissenschaft"


def test_gather_never_raises_on_network_errors():
    service = WebSearchService({})
    service._session = MagicMock()
    service._session.get.side_effect = requests.ConnectionError("offline")
    service._session.post.side_effect = requests.ConnectionError("offline")
    assert service.gather("irgendwas", domain="wissenschaft") == []


def test_fetch_text_refuses_private_targets_without_a_request():
    service = WebSearchService({})
    service._session = MagicMock()
    assert service.fetch_text("http://127.0.0.1:8765/") == ("", "")
    service._session.get.assert_not_called()
