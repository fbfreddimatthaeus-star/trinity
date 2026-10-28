"""Tests für WebResearchAgent — WebBrowserService/VisionService/
MemoryService/WindowsAgentService/ModelRouter werden komplett gemockt (kein
echtes Internet, kein echtes Ollama im Test, wie im Auftrag verlangt)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from backend.agents.web_research_agent import WebResearchAgent, extract_url


def make_settings(**overrides):
    web_research = {"enabled": True, "max_links": 3, "real_mode_wait_seconds": 0.0}
    web_research.update(overrides)
    return {"web_research": web_research}


def make_agent(vision=None, memory=None, windows=None, router=None, **settings_overrides):
    vision = vision if vision is not None else MagicMock(enabled=True)
    return WebResearchAgent(
        make_settings(**settings_overrides),
        vision_service=vision, memory_service=memory, windows_agent=windows, model_router=router,
    ), vision, memory, windows, router


def make_fake_browser(links=None, get_text="", screenshot=b"\x89PNG-fake"):
    browser = MagicMock()
    browser.navigate.return_value = True
    browser.get_links.return_value = links or []
    browser.get_text.return_value = get_text
    browser.screenshot.return_value = screenshot
    return browser


# ----------------------------------------------------------------------
# enabled=False / fehlende Grundlagen — nie ein Absturz (Regel 4/10)
# ----------------------------------------------------------------------
def test_disabled_returns_clear_message_without_touching_browser():
    agent, *_ = make_agent(enabled=False)
    with patch("backend.agents.web_research_agent.WebBrowserService") as browser_cls:
        reply = agent.research("Ollama neue Modelle")
    assert "nicht eingerichtet" in reply
    browser_cls.assert_not_called()


def test_research_without_topic_returns_clarifying_question():
    agent, *_ = make_agent()
    assert "?" in agent.research("   ")


def test_research_without_vision_service_returns_clear_message():
    agent, *_ = make_agent(vision=MagicMock(enabled=False))
    with patch("backend.agents.web_research_agent.WebBrowserService") as browser_cls:
        reply = agent.research("Ollama neue Modelle")
    assert "nicht eingerichtet" in reply
    browser_cls.assert_not_called()


# ----------------------------------------------------------------------
# Virtueller Modus — der Hauptpfad (Auftrag Feature 4, Ablauf 1-5)
# ----------------------------------------------------------------------
def test_research_virtual_happy_path_saves_to_vault_and_returns_summary():
    vision = MagicMock(enabled=True)
    vision.analyze_image_bytes.return_value = "Diese Seite beschreibt neue Ollama-Modelle."
    memory = MagicMock()
    memory.save_research.return_value = "research/2026-09-22-ollama.md"
    router = MagicMock()
    router.ask.return_value = {"text": "Ollama hat neue Modelle veröffentlicht."}

    agent, *_ = make_agent(vision=vision, memory=memory, router=router)
    fake_browser = make_fake_browser(links=[
        {"text": "Ergebnis 1", "href": "https://example.com/a"},
        {"text": "Google-eigener Link", "href": "https://google.com/policies"},
        {"text": "Ergebnis 2", "href": "https://example.org/b"},
    ])
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        reply = agent.research("Ollama neue Modelle")

    # google.com-Link wurde herausgefiltert (Selbstverweis, keine echte Quelle)
    navigated_urls = [c.args[0] for c in fake_browser.navigate.call_args_list]
    assert "https://google.com/policies" not in navigated_urls
    assert "https://example.com/a" in navigated_urls
    assert "https://example.org/b" in navigated_urls

    memory.save_research.assert_called_once()
    save_args = memory.save_research.call_args
    assert save_args.args[0] == "Ollama neue Modelle"
    assert "Ollama hat neue Modelle veröffentlicht." in save_args.args[1]

    assert "research/2026-09-22-ollama.md" in reply
    assert "Ollama hat neue Modelle veröffentlicht." in reply
    fake_browser.close.assert_called_once()  # Browser wird immer geschlossen, auch bei Erfolg


def test_research_virtual_closes_browser_even_on_exception():
    vision = MagicMock(enabled=True)
    agent, *_ = make_agent(vision=vision)
    fake_browser = make_fake_browser()
    fake_browser.navigate.side_effect = RuntimeError("boom")
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        try:
            agent.research("irgendwas")
        except RuntimeError:
            pass
    fake_browser.close.assert_called_once()


def test_research_virtual_no_links_found_returns_honest_message():
    vision = MagicMock(enabled=True)
    agent, *_ = make_agent(vision=vision)
    fake_browser = make_fake_browser(links=[], get_text="Normale, nicht blockierte Google-Seite ohne Ergebnisse")
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        reply = agent.research("ein sehr obskures Thema")
    assert "keine brauchbaren Suchergebnisse" in reply


def test_research_virtual_google_block_signal_returns_honest_message():
    vision = MagicMock(enabled=True)
    agent, *_ = make_agent(vision=vision)
    fake_browser = make_fake_browser(links=[], get_text="Our systems have detected unusual traffic from your network.")
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        reply = agent.research("irgendein Thema")
    assert "blockiert" in reply
    assert "echten Browser" in reply


def test_research_virtual_without_router_falls_back_to_raw_findings():
    """Ohne model_router (Regel 4) bleiben die rohen Vision-Beschreibungen
    selbst die Zusammenfassung, statt zu crashen."""
    vision = MagicMock(enabled=True)
    vision.analyze_image_bytes.return_value = "Rohe Beschreibung ohne Zusammenfassung."
    agent, *_ = make_agent(vision=vision, router=None)
    fake_browser = make_fake_browser(links=[{"text": "x", "href": "https://example.com/a"}])
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        reply = agent.research("Thema")
    assert "Rohe Beschreibung ohne Zusammenfassung." in reply


def test_search_links_respects_max_links():
    vision = MagicMock(enabled=True)
    vision.analyze_image_bytes.return_value = "Beschreibung"
    agent, *_ = make_agent(vision=vision, max_links=2)
    many_links = [{"text": f"r{i}", "href": f"https://example.com/{i}"} for i in range(10)]
    fake_browser = make_fake_browser(links=many_links)
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        agent.research("Thema")
    assert fake_browser.navigate.call_count == 1 + 2  # 1x Google-Suche + 2 Ergebnis-Seiten


# ----------------------------------------------------------------------
# Echter PC-Modus — bewusst stark vereinfacht (siehe Moduldoc)
# ----------------------------------------------------------------------
def test_research_real_without_windows_agent_returns_clear_message():
    agent, *_ = make_agent(windows=None)
    assert "nicht eingerichtet" in agent.research("Thema", mode="real")


def test_research_real_no_browser_running_returns_clear_message():
    windows = MagicMock()
    windows.focus_browser.return_value = False
    agent, *_ = make_agent(windows=windows)
    reply = agent.research("Thema", mode="real")
    assert "keinen laufenden Browser" in reply
    windows.press_keys.assert_not_called()


def test_research_real_happy_path_types_search_url_and_analyzes_screenshot():
    vision = MagicMock(enabled=True)
    vision.analyze_image_bytes.return_value = "Auf dem Screenshot sieht man Suchergebnisse."
    windows = MagicMock()
    windows.focus_browser.return_value = True
    windows.take_screenshot.return_value = b"\x89PNG-real"
    memory = MagicMock()
    memory.save_research.return_value = "research/2026-09-22-thema.md"

    agent, *_ = make_agent(vision=vision, windows=windows, memory=memory)
    reply = agent.research("Ollama Modelle", mode="real")

    windows.focus_browser.assert_called_once()
    windows.press_keys.assert_any_call("ctrl", "l")
    windows.press_keys.assert_any_call("enter")
    typed = windows.keyboard_type.call_args.args[0]
    assert "google.com/search" in typed
    assert "Ollama" in typed or "Ollama+Modelle" in typed or "Ollama%20Modelle" in typed
    vision.analyze_image_bytes.assert_called_once_with(b"\x89PNG-real", prompt=vision.analyze_image_bytes.call_args.kwargs.get("prompt"))
    assert "Auf dem Screenshot" in reply
    assert "research/2026-09-22-thema.md" in reply


def test_research_real_without_vision_still_confirms_search_started():
    windows = MagicMock()
    windows.focus_browser.return_value = True
    agent, *_ = make_agent(vision=MagicMock(enabled=False), windows=windows)
    reply = agent.research("Thema", mode="real")
    assert "gestartet" in reply


# ----------------------------------------------------------------------
# save_to_vault()
# ----------------------------------------------------------------------
def test_save_to_vault_delegates_to_memory_service():
    memory = MagicMock()
    memory.save_research.return_value = "research/2026-09-22-x.md"
    agent, *_ = make_agent(memory=memory)
    result = agent.save_to_vault("Thema", "Inhalt", source_urls=["https://example.com"])
    memory.save_research.assert_called_once_with("Thema", "Inhalt", source_urls=["https://example.com"])
    assert result == "research/2026-09-22-x.md"


def test_save_to_vault_without_memory_service_returns_none():
    agent, *_ = make_agent(memory=None)
    assert agent.save_to_vault("Thema", "Inhalt") is None


# ----------------------------------------------------------------------
# youtube_research()
# ----------------------------------------------------------------------
def test_youtube_research_happy_path():
    vision = MagicMock(enabled=True)
    vision.analyze_image_bytes.return_value = "Ein Vorschaubild mit einer Katze."
    memory = MagicMock()
    memory.save_research.return_value = "research/2026-09-22-katze.md"
    agent, *_ = make_agent(vision=vision, memory=memory)
    fake_browser = make_fake_browser(get_text="Ein YouTube-Video über Katzen, mit Kommentaren.")
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        reply = agent.youtube_research("https://youtube.com/watch?v=abc")
    memory.save_research.assert_called_once()
    assert "research/2026-09-22-katze.md" in reply
    fake_browser.close.assert_called_once()


def test_youtube_research_without_url_returns_clarifying_question():
    agent, *_ = make_agent()
    assert "?" in agent.youtube_research("")


def test_youtube_research_navigate_failure_returns_clear_message():
    agent, *_ = make_agent()
    fake_browser = make_fake_browser()
    fake_browser.navigate.return_value = False
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        reply = agent.youtube_research("https://youtube.com/watch?v=abc")
    assert "konnte ich nicht öffnen" in reply


def test_youtube_research_blocked_returns_honest_message():
    agent, *_ = make_agent()
    fake_browser = make_fake_browser(get_text="Sign in to confirm you're not a bot")
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        reply = agent.youtube_research("https://youtube.com/watch?v=abc")
    assert "blockiert" in reply
    assert "echten Browser" in reply


def test_youtube_research_prefers_transcript_over_frames_when_audio_available():
    vision = MagicMock(enabled=True)
    vision.analyze_image_bytes.return_value = "Vorschaubild-Beschreibung"
    vision.transcribe_audio.return_value = "Das gesprochene Transkript."
    memory = MagicMock()
    agent, *_ = make_agent(vision=vision, memory=memory)
    fake_browser = make_fake_browser(get_text="Ein echtes Video mit viel Text drumherum.")
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        agent.youtube_research("https://youtube.com/watch?v=abc", video_path="C:/videos/clip.mp4")
    vision.transcribe_audio.assert_called_once_with("C:/videos/clip.mp4")
    vision.analyze_video_frames.assert_not_called()
    saved_content = memory.save_research.call_args.args[1]
    assert "Das gesprochene Transkript." in saved_content


def test_youtube_research_falls_back_to_frames_when_no_transcript():
    vision = MagicMock(enabled=True)
    vision.analyze_image_bytes.return_value = "Vorschaubild-Beschreibung"
    vision.transcribe_audio.return_value = ""  # kein Ton / ffmpeg fehlgeschlagen
    vision.analyze_video_frames.return_value = "[0s] Eine Person spricht.\n[3s] Eine Grafik erscheint."
    memory = MagicMock()
    agent, *_ = make_agent(vision=vision, memory=memory)
    fake_browser = make_fake_browser(get_text="Ein echtes Video mit viel Text drumherum.")
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        agent.youtube_research("https://youtube.com/watch?v=abc", video_path="C:/videos/clip.mp4")
    vision.analyze_video_frames.assert_called_once()
    saved_content = memory.save_research.call_args.args[1]
    assert "Eine Person spricht." in saved_content


# ----------------------------------------------------------------------
# extract_url() Hilfsfunktion
# ----------------------------------------------------------------------
def test_extract_url_finds_the_first_url_in_text():
    assert extract_url("Schau dir das an: https://youtube.com/watch?v=abc bitte") == "https://youtube.com/watch?v=abc"


def test_extract_url_returns_none_without_a_url():
    assert extract_url("Schau dir dieses Video an, ich schick's gleich") is None


# ----------------------------------------------------------------------
# Fähigkeiten-Test 2026-10-28 (echt): „Recherchiere im Web, wann der Eiffelturm eröffnet wurde“ -> Google blockiert
# ----------------------------------------------------------------------
def _source(title, text, url="https://de.wikipedia.org/wiki/X"):
    return {"title": title, "url": url, "text": text, "origin": "wikipedia-de"}


def test_research_first_uses_text_sources_with_keywords_and_never_opens_the_browser():
    memory = MagicMock()
    memory.save_research.return_value = "research/2026-10-28-eiffelturm.md"
    router = MagicMock()
    router.ask.return_value = {"text": "Der Eiffelturm wurde 1889 eröffnet."}
    agent, *_ = make_agent(memory=memory, router=router)
    agent.web_search = MagicMock()
    agent.web_search.gather.return_value = [_source("Eiffelturm", "Der Eiffelturm wurde 1889 zur Weltausstellung " * 20)]
    with patch("backend.agents.web_research_agent.WebBrowserService") as browser_cls:
        reply = agent.research("wann der Eiffelturm eröffnet wurde")
    assert agent.web_search.gather.call_args.args[0] == "Eiffelturm"          # Stichwort statt ganzer Satz
    assert "1889" in reply and "gespeichert unter" in reply
    browser_cls.assert_not_called()
    memory.save_research.assert_called_once()
    assert "1889" in router.ask.call_args.args[1][0]["content"]


def test_unrelated_text_sources_are_dropped_and_google_is_tried():
    agent, vision, *_ = make_agent()
    agent.web_search = MagicMock()
    agent.web_search.gather.return_value = [_source("Terrorangriff der Hamas auf Israel 2023", "Am 7. Oktober " * 50)]
    fake_browser = make_fake_browser(links=[], get_text="unusual traffic from your computer network")
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        reply = agent.research("wann der Eiffelturm eröffnet wurde")
    assert "blockiert" in reply                                                  # der alte Weg, ehrlich


def test_a_failing_text_search_never_breaks_the_research():
    agent, *_ = make_agent()
    agent.web_search = MagicMock()
    agent.web_search.gather.side_effect = RuntimeError("Netz weg")
    fake_browser = make_fake_browser(links=[])
    with patch("backend.agents.web_research_agent.WebBrowserService", return_value=fake_browser):
        assert "keine brauchbaren" in agent.research("Feststoffbatterien")


def test_search_terms_prefer_nouns_and_keep_content_words():
    from backend.agents.web_research_agent import search_terms

    assert search_terms("wann der Eiffelturm eröffnet wurde") == ("Eiffelturm", ["eiffelturm", "eröffnet"])
    assert search_terms("wie hoch die Zugspitze ist")[0] == "Zugspitze"
    assert search_terms("what is machine learning")[0] == "machine learning"
    assert search_terms("wann und wie") == ("", [])
