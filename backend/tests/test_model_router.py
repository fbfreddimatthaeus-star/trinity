"""
Tests für ModelRouter (Zieldatei Block 9, KERN) — die Fallback-Kette ist die
kritischste Regel im ganzen Projekt (Regel 1: alle Agenten rufen NUR
ModelRouter.ask() auf). Deckt sowohl das alte Verhalten (Grundlage für Block
5's "Code-Generierung über qwen2.5-coder, NICHT über Claude") als auch die
neue, aus settings.json (`llm_routing`) gespeiste Tabelle ab.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.services.local_llm_service import LocalLLMError
from backend.services.model_router import ModelRouter, interactive_turn, is_self_question


def make_router(local_ask_side_effect, llm_ask_return="FALLBACK", llm_routing=None, **local_llm_overrides):
    settings = {
        "local_llm": {
            "primary_model": "qwen2.5:14b",
            "fallback_model": "deepseek-r1:14b",
            "code_model": "qwen2.5-coder:14b",
            **local_llm_overrides,
        }
    }
    if llm_routing is not None:
        settings["llm_routing"] = llm_routing
    local = MagicMock()
    local.ask.side_effect = local_ask_side_effect
    local.loaded_vram_bytes.return_value = 0  # "nichts geladen" -> VRAM-Check besteht immer
    llm = MagicMock()
    llm.ask.return_value = llm_ask_return
    return ModelRouter(settings, llm, local), local, llm


# ----------------------------------------------------------------------
# Eingebaute Defaults (kein llm_routing in settings.json) — Rückwärts-
# kompatibilität mit der alten, hartkodierten CLAUDE.md-Tabelle.
# ----------------------------------------------------------------------
def test_default_routing_without_llm_routing_section_uses_primary():
    router, local, llm = make_router(local_ask_side_effect=["Antwort vom Primärmodell"])
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result == {"text": "Antwort vom Primärmodell", "source": "ollama-qwen2.5:14b"}
    local.ask.assert_called_once_with("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], task_type="chat")
    llm.ask.assert_not_called()


def test_default_routing_code_task_type_goes_to_code_model_not_primary():
    """Ohne explizites llm_routing muss 'code' trotzdem zum Code-Modell
    gehen (alte CLAUDE.md-Regel) — nicht auf 'default'/primär zurückfallen,
    nur weil die Tabelle leer ist."""
    router, local, llm = make_router(local_ask_side_effect=["def foo(): pass"])
    result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result["source"] == "ollama-qwen2.5-coder:14b"
    llm.ask.assert_not_called()


def test_unknown_task_type_falls_back_to_default():
    router, local, llm = make_router(local_ask_side_effect=["ok"])
    result = router.ask("system", [{"role": "user", "content": "hi"}], task_type="etwas_unbekanntes")
    assert result["source"] == "ollama-qwen2.5:14b"


# ----------------------------------------------------------------------
# llm_routing-Tabelle aus settings.json (Zieldatei 9.1.1/9.1.2)
# ----------------------------------------------------------------------
def test_llm_routing_table_sends_reasoning_to_fallback_model_directly():
    """reasoning/decision sind jetzt PRIMÄR das Fallback-Modell (DeepSeek),
    nicht nur dessen Rolle als Fehler-Fallback für primary."""
    router, local, llm = make_router(
        local_ask_side_effect=["tiefe Analyse"],
        llm_routing={"reasoning": "deepseek-r1:14b"},
    )
    result = router.ask("system", [{"role": "user", "content": "warum ist der himmel blau"}], task_type="reasoning")
    assert result["source"] == "ollama-deepseek-r1:14b"
    local.ask.assert_called_once_with(
        "deepseek-r1:14b", "system", [{"role": "user", "content": "warum ist der himmel blau"}], task_type="reasoning"
    )


def test_llm_routing_research_tries_claude_first():
    router, local, llm = make_router(
        local_ask_side_effect=["sollte nicht gebraucht werden"],
        llm_ask_return="echte Claude-Recherche",
        llm_routing={"research": "claude"},
    )
    result = router.ask("system", [{"role": "user", "content": "recherchier das für mich"}], task_type="research")
    assert result == {"text": "echte Claude-Recherche", "source": "claude"}
    local.ask.assert_not_called()


def test_llm_routing_research_falls_back_to_local_when_claude_unavailable():
    """Claude nicht konfiguriert/Budget leer -> LLMService gibt FALLBACK_TEXT
    zurück (wirft nie) — Router muss das erkennen und trotzdem lokal
    weitermachen statt komplett aufzugeben (Regel 4)."""
    from backend.services.llm_service import FALLBACK_TEXT

    router, local, llm = make_router(
        local_ask_side_effect=["lokale Notlösung"],
        llm_ask_return=FALLBACK_TEXT,
        llm_routing={"research": "claude"},
    )
    result = router.ask("system", [{"role": "user", "content": "recherchier das"}], task_type="research")
    assert result == {"text": "lokale Notlösung", "source": "ollama-qwen2.5:14b"}


def test_llm_routing_research_all_unavailable_returns_fallback():
    from backend.services.llm_service import FALLBACK_TEXT

    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("down"), LocalLLMError("down too")],
        llm_ask_return=FALLBACK_TEXT,
        llm_routing={"research": "claude"},
    )
    result = router.ask("system", [{"role": "user", "content": "recherchier das"}], task_type="research")
    assert result["source"] == "fallback"


# ----------------------------------------------------------------------
# Generische lokale Fallback-Kette (9.1.3): Ziel -> anderes lokales Modell -> Claude
# ----------------------------------------------------------------------
def test_primary_fails_falls_back_to_local_fallback_model():
    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("timeout"), "Antwort vom Fallback-Modell"]
    )
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result == {"text": "Antwort vom Fallback-Modell", "source": "ollama-deepseek-r1:14b"}
    assert local.ask.call_count == 2
    llm.ask.assert_not_called()


def test_both_local_models_fail_escalates_to_claude():
    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("down"), LocalLLMError("down too")],
        llm_ask_return="Echte Claude-Antwort",
    )
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result == {"text": "Echte Claude-Antwort", "source": "claude"}
    llm.ask.assert_called_once()


def test_both_local_and_claude_fail_returns_fallback_source():
    from backend.services.llm_service import FALLBACK_TEXT

    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("down"), LocalLLMError("down too")],
        llm_ask_return=FALLBACK_TEXT,
    )
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result["source"] == "fallback"
    assert result["text"] == FALLBACK_TEXT


def test_ask_never_raises_even_if_local_raises_unexpected_error():
    # Regel 4: ModelRouter.ask() wirft NIE — nur LocalLLMError wird von den
    # lokalen Stufen abgefangen, aber der letzte Schritt (llm.ask) hat seine
    # eigene Absicherung. Hier: beide lokalen Stufen werfen korrekt LocalLLMError.
    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("x"), LocalLLMError("y")],
        llm_ask_return="ok",
    )
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert "text" in result and "source" in result


def test_primary_and_fallback_identical_skips_second_local_attempt():
    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("down")],
        llm_ask_return="Claude-Antwort",
        fallback_model="qwen2.5:14b",  # identisch mit primary
    )
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert local.ask.call_count == 1  # kein zweiter Versuch mit identischem Modell
    assert result == {"text": "Claude-Antwort", "source": "claude"}


# ----------------------------------------------------------------------
# Code-Modell (9.3): Fallback bei Fehler/VRAM-Knappheit ist ausdrücklich
# Qwen (primär), NICHT Claude.
# ----------------------------------------------------------------------
def test_code_task_type_routes_to_code_model_and_never_reaches_claude():
    """Regressions-Wächter für Zieldatei Block 5: 'Code-Generierung über
    qwen2.5-coder, NICHT über Claude API'."""
    router, local, llm = make_router(local_ask_side_effect=["def foo(): pass"])
    result = router.ask("system", [{"role": "user", "content": "schreib code"}], task_type="code")
    assert result["source"] == "ollama-qwen2.5-coder:14b"
    local.ask.assert_called_once_with(
        "qwen2.5-coder:14b", "system", [{"role": "user", "content": "schreib code"}], task_type="code"
    )
    llm.ask.assert_not_called()


def test_code_model_failure_falls_back_to_primary_not_fallback_or_claude():
    """9.3.12: 'Falls VRAM zu knapp: Code-Tasks auf Qwen2.5:14b ausweichen,
    nicht auf Claude API' — dieselbe Regel gilt für einen echten Fehlschlag
    des Code-Modells (nicht nur VRAM-Knappheit)."""
    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("coder down"), "Qwen übernimmt"]
    )
    result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result == {"text": "Qwen übernimmt", "source": "ollama-qwen2.5:14b"}
    llm.ask.assert_not_called()


def test_code_model_and_primary_both_fail_still_reaches_fallback_model_then_claude():
    """Regel 4: selbst für Code bleibt IRGENDEIN Ausweg bis Claude bestehen,
    falls sowohl Coder als auch Qwen ausfallen — nur die REIHENFOLGE
    bevorzugt Qwen vor Claude (siehe Test oben), Claude bleibt das
    allerletzte Netz."""
    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("coder down"), LocalLLMError("qwen auch down"), LocalLLMError("deepseek auch down")],
        llm_ask_return="Claude als allerletztes Netz",
    )
    result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result == {"text": "Claude als allerletztes Netz", "source": "claude"}


def test_code_model_disabled_skips_straight_to_primary():
    router, local, llm = make_router(
        local_ask_side_effect=["Qwen antwortet direkt"],
        llm_routing={"code_model_enabled": False},
    )
    result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result["source"] == "ollama-qwen2.5:14b"
    local.ask.assert_called_once_with(
        "qwen2.5:14b", "system", [{"role": "user", "content": "code"}], task_type="code"
    )


def test_code_model_skipped_when_vram_too_tight():
    """9.3.11: 'Trinity prüft vor dem Laden: ollama ps + freier VRAM'."""
    router, local, llm = make_router(
        local_ask_side_effect=["Qwen übernimmt statt Coder"],
        llm_routing={"total_vram_gb": 16, "estimated_model_vram_gb": 15, "vram_safety_margin": 0.9},
    )
    local.loaded_vram_bytes.return_value = 15_000_000_000  # DeepSeek bereits geladen
    result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result["source"] == "ollama-qwen2.5:14b"
    local.ask.assert_called_once()  # Coder wurde gar nicht erst versucht


def test_extended_timeout_not_passed_to_local_ask_by_default():
    """Normalfall (Chat) bleibt exakt der bisherige Aufruf — kein
    timeout-kwarg, wenn extended_timeout nicht gesetzt ist."""
    router, local, llm = make_router(local_ask_side_effect=["Antwort"])
    router.ask("system", [{"role": "user", "content": "hi"}])
    local.ask.assert_called_once_with("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], task_type="chat")


def test_extended_timeout_passes_self_dev_timeout_to_local_ask():
    """Selbstentwicklungs-Pfad (self_optimize.py/code_gen_service.py) setzt
    extended_timeout=True — ModelRouter muss dann local_llm.self_dev_timeout_
    seconds als timeout-kwarg an LocalLLMService.ask() durchreichen."""
    router, local, llm = make_router(
        local_ask_side_effect=["Vorschlag"], self_dev_timeout_seconds=200,
    )
    router.ask("system", [{"role": "user", "content": "analysiere"}], task_type="chat", extended_timeout=True)
    local.ask.assert_called_once_with(
        "qwen2.5:14b", "system", [{"role": "user", "content": "analysiere"}], task_type="chat", timeout=200
    )


def test_extended_timeout_defaults_to_180_seconds_when_not_configured():
    router, local, llm = make_router(local_ask_side_effect=["Vorschlag"])
    router.ask("system", [{"role": "user", "content": "analysiere"}], task_type="chat", extended_timeout=True)
    assert local.ask.call_args.kwargs["timeout"] == 180


def test_extended_timeout_ignored_for_claude_calls():
    """Claude hat kein lokales Kaltstart-Problem — extended_timeout darf
    dessen Aufruf nicht beeinflussen (LLMService kennt den Parameter gar nicht)."""
    router, local, llm = make_router(
        local_ask_side_effect=["sollte nicht gebraucht werden"],
        llm_ask_return="Claude-Antwort",
        llm_routing={"research": "claude"},
    )
    result = router.ask("system", [{"role": "user", "content": "recherchier"}], task_type="research", extended_timeout=True)
    assert result == {"text": "Claude-Antwort", "source": "claude"}
    llm.ask.assert_called_once_with("system", [{"role": "user", "content": "recherchier"}], task_type="research")


# ----------------------------------------------------------------------
# on_chunk (Block A1, Token-Streaming) — reine Durchreichung, keine
# Änderung an der Routing-/Fallback-Logik selbst.
# ----------------------------------------------------------------------
def test_on_chunk_not_passed_to_local_ask_by_default():
    """Normalfall (kein Streaming) bleibt exakt der bisherige Aufruf."""
    router, local, llm = make_router(local_ask_side_effect=["Antwort"])
    router.ask("system", [{"role": "user", "content": "hi"}])
    local.ask.assert_called_once_with("qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], task_type="chat")


def test_on_chunk_passed_through_to_local_ask():
    router, local, llm = make_router(local_ask_side_effect=["Antwort"])
    on_chunk = MagicMock()
    router.ask("system", [{"role": "user", "content": "hi"}], on_chunk=on_chunk)
    local.ask.assert_called_once_with(
        "qwen2.5:14b", "system", [{"role": "user", "content": "hi"}], task_type="chat", on_chunk=on_chunk
    )


def test_on_chunk_passed_through_to_claude_ask():
    router, local, llm = make_router(
        local_ask_side_effect=["sollte nicht gebraucht werden"],
        llm_ask_return="Claude-Antwort",
        llm_routing={"research": "claude"},
    )
    on_chunk = MagicMock()
    router.ask("system", [{"role": "user", "content": "recherchier"}], task_type="research", on_chunk=on_chunk)
    llm.ask.assert_called_once()
    args, kwargs = llm.ask.call_args
    assert args == ("system", [{"role": "user", "content": "recherchier"}])
    assert kwargs["task_type"] == "research"
    # Claude bekommt einen Filter, der echte Fragmente unverändert an on_chunk weiterreicht
    kwargs["on_chunk"]("Hal")
    kwargs["on_chunk"]("lo")
    assert [c.args[0] for c in on_chunk.call_args_list] == ["Hal", "lo"]


def test_on_chunk_passed_through_fallback_chain_to_second_local_model():
    router, local, llm = make_router(
        local_ask_side_effect=[LocalLLMError("timeout"), "Antwort vom Fallback-Modell"]
    )
    on_chunk = MagicMock()
    router.ask("system", [{"role": "user", "content": "hi"}], on_chunk=on_chunk)
    assert local.ask.call_args_list[0].kwargs["on_chunk"] is on_chunk
    assert local.ask.call_args_list[1].kwargs["on_chunk"] is on_chunk


def test_code_model_attempted_when_vram_check_itself_fails():
    """Regel 4: ein kaputter VRAM-Check darf den Ladeversuch nicht grundlos
    verhindern — im Zweifel wird's trotzdem versucht."""
    router, local, llm = make_router(local_ask_side_effect=["Coder antwortet trotzdem"])
    local.loaded_vram_bytes.side_effect = RuntimeError("kaputt")
    result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result["source"] == "ollama-qwen2.5-coder:14b"


# ----------------------------------------------------------------------
# Beta-Vorbereitung 1.3 — last_failure(): WARUM kam keine Antwort?
# ----------------------------------------------------------------------
import threading  # noqa: E402


def _failing(kind):
    return LocalLLMError("Ollama-Fehler", kind=kind)


def test_last_failure_is_empty_after_success():
    router, local, llm = make_router(local_ask_side_effect=["Antwort"])
    router.ask("system", [{"role": "user", "content": "hi"}])
    assert router.last_failure() == {"local": [], "claude": None}


def test_last_failure_records_local_kinds_and_claude_reason():
    from backend.services.llm_service import FALLBACK_TEXT

    router, local, llm = make_router(
        local_ask_side_effect=[_failing("unreachable"), _failing("unreachable")], llm_ask_return=FALLBACK_TEXT
    )
    llm.last_error = "not_configured"
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result["source"] == "fallback"
    failure = router.last_failure()
    assert failure["local"] == ["unreachable", "unreachable"]  # primär UND Fallback-Modell
    assert failure["claude"] == "not_configured"


def test_last_failure_keeps_local_reason_when_claude_saves_the_day():
    router, local, llm = make_router(local_ask_side_effect=[_failing("timeout"), _failing("timeout")], llm_ask_return="Claude hilft")
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result == {"text": "Claude hilft", "source": "claude"}
    assert router.last_failure() == {"local": ["timeout", "timeout"], "claude": None}


def test_last_failure_is_reset_by_the_next_call():
    # 1. Aufruf: Primärmodell Timeout -> Fallback-Modell antwortet ("B");
    # 2. Aufruf: Primärmodell antwortet direkt ("C").
    router, local, llm = make_router(local_ask_side_effect=[_failing("timeout"), "B", "C"])
    router.ask("system", [{"role": "user", "content": "1"}], task_type="chat")
    assert router.last_failure()["local"] == ["timeout"]
    router.ask("system", [{"role": "user", "content": "2"}], task_type="chat")
    assert router.last_failure() == {"local": [], "claude": None}


def test_last_failure_is_thread_local():
    """ask() läuft parallel (Stufe 1/2, Fakt-Extraktion) — die Fehlerursache
    eines Threads darf nie in die Auswertung eines anderen hineinlaufen."""
    router, local, llm = make_router(local_ask_side_effect=lambda *a, **k: (_ for _ in ()).throw(_failing("memory")))
    seen_in_other_thread = {}

    def other():
        seen_in_other_thread["value"] = router.last_failure()

    router.ask("system", [{"role": "user", "content": "hi"}])
    thread = threading.Thread(target=other)
    thread.start()
    thread.join()
    assert router.last_failure()["local"], "der aufrufende Thread sieht seinen eigenen Fehler"
    assert seen_in_other_thread["value"] == {"local": [], "claude": None}


def test_last_failure_tolerates_mock_llm_without_last_error():
    """Bestehende Tests nutzen MagicMock-LLMs: last_error ist dort kein str."""
    from backend.services.llm_service import FALLBACK_TEXT

    router, local, llm = make_router(local_ask_side_effect=[_failing("other"), _failing("other")], llm_ask_return=FALLBACK_TEXT)
    router.ask("system", [{"role": "user", "content": "hi"}])
    assert router.last_failure()["claude"] == "error"


def test_last_failure_before_any_call_is_empty():
    router, _, _ = make_router(local_ask_side_effect=["x"])
    assert router.last_failure() == {"local": [], "claude": None}


# ----------------------------------------------------------------------
# Beta 2.3 — Timeouts sichtbar machen (nur bei Anfragen des Nutzers)
# ----------------------------------------------------------------------
from backend.services.model_router import interactive_turn  # noqa: E402


def _timeout():
    return LocalLLMError("Ollama-Fehler: Read timed out", kind="timeout")


def _router_with_events(local_side_effect, claude_available=True, **kwargs):
    router, local, llm = make_router(local_ask_side_effect=local_side_effect, **kwargs)
    llm.available.return_value = claude_available
    events = []
    router.on_event = lambda code, **details: events.append((code, details))
    return router, local, llm, events


def test_timeout_then_second_local_model_announces_the_other_model():
    router, local, llm, events = _router_with_events([_timeout(), "Antwort vom Fallback"])
    with interactive_turn():
        result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result["source"] == "ollama-deepseek-r1:14b"
    assert events == [("local_timeout", {"model": "qwen2.5:14b", "next": "local"})]


def test_every_local_model_timing_out_announces_the_switch_to_claude():
    router, local, llm, events = _router_with_events([_timeout(), _timeout()], llm_ask_return="Claude antwortet")
    with interactive_turn():
        result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result == {"text": "Claude antwortet", "source": "claude"}
    assert [e[1]["next"] for e in events] == ["local", "claude"]


def test_timeout_without_usable_claude_says_none():
    router, local, llm, events = _router_with_events([_timeout(), _timeout()], claude_available=False)
    with interactive_turn():
        router.ask("system", [{"role": "user", "content": "hi"}])
    assert events[-1][1]["next"] == "none"


def test_background_calls_never_announce_timeouts():
    """Fakt-Extraktion, Kontext-Auswahl, Selbstentwicklung: ihre Timeouts
    gehen den Nutzer nichts an."""
    router, local, llm, events = _router_with_events([_timeout(), _timeout()])
    router.ask("system", [{"role": "user", "content": "hi"}])   # kein interactive_turn
    assert events == []


def test_only_timeouts_are_announced_not_other_failures():
    router, local, llm, events = _router_with_events(
        [LocalLLMError("x", kind="unreachable"), LocalLLMError("x", kind="model_missing")]
    )
    with interactive_turn():
        router.ask("system", [{"role": "user", "content": "hi"}])
    assert events == []


def test_code_model_timeout_announces_the_fallback_to_the_normal_model():
    router, local, llm, events = _router_with_events([_timeout(), "Qwen übernimmt"])
    with interactive_turn():
        result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result["source"] == "ollama-qwen2.5:14b"
    assert events == [("local_timeout", {"model": "qwen2.5-coder:14b", "next": "local"})]


def test_a_broken_event_callback_never_breaks_the_answer():
    router, local, llm, events = _router_with_events([_timeout(), "trotzdem eine Antwort"])
    router.on_event = MagicMock(side_effect=RuntimeError("Callback kaputt"))
    with interactive_turn():
        assert router.ask("system", [{"role": "user", "content": "hi"}])["text"] == "trotzdem eine Antwort"


def test_without_a_callback_nothing_changes():
    router, local, llm = make_router(local_ask_side_effect=[_timeout(), "ok"])
    assert router.on_event is None
    with interactive_turn():
        assert router.ask("system", [{"role": "user", "content": "hi"}])["text"] == "ok"


def test_interactive_turn_is_scoped_to_its_own_thread_and_block():
    from backend.services import model_router as mr

    assert mr._INTERACTIVE_TURN.get() is False
    seen = {}

    def other_thread():
        seen["other"] = mr._INTERACTIVE_TURN.get()

    with interactive_turn():
        assert mr._INTERACTIVE_TURN.get() is True
        thread = threading.Thread(target=other_thread)
        thread.start()
        thread.join()
    assert seen["other"] is False       # ein Hintergrund-Thread erbt den Kontext NICHT
    assert mr._INTERACTIVE_TURN.get() is False


# ----------------------------------------------------------------------
# Beta 2.3 — kein Modell zweimal versuchen, "ich versuche ein anderes" nur wenn es stimmt.
# Real gefunden: mit EINEM konfigurierten Modell (Code-/Primär-/Fallback-Modell gleich)
# lief der Code-Zweig dreimal gegen dasselbe Modell (3 x Timeout) und meldete trotzdem
# "ich versuche ein anderes".
# ----------------------------------------------------------------------
SINGLE = {"primary_model": "klein:1b", "fallback_model": "klein:1b", "code_model": "klein:1b"}


def test_one_configured_model_is_tried_once_then_claude_is_announced():
    router, local, llm, events = _router_with_events([_timeout(), _timeout(), _timeout()], **SINGLE)
    with interactive_turn():
        router.ask("system", [{"role": "user", "content": "hi"}], task_type="code")
    assert local.ask.call_count == 1
    assert events == [("local_timeout", {"model": "klein:1b", "next": "claude"})]


def test_one_configured_model_without_claude_says_none():
    router, local, llm, events = _router_with_events([_timeout()], claude_available=False, **SINGLE)
    with interactive_turn():
        result = router.ask("system", [{"role": "user", "content": "hi"}], task_type="code")
    assert events[-1][1]["next"] == "none"
    assert result["source"] in ("claude", "fallback")


def test_code_chain_announces_each_step_truthfully():
    router, local, llm, events = _router_with_events(
        [_timeout(), _timeout(), _timeout()],
        primary_model="p:1", fallback_model="f:1", code_model="c:1",
    )
    with interactive_turn():
        router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert [c.args[0] for c in local.ask.call_args_list] == ["c:1", "p:1", "f:1"]
    assert [(e[1]["model"], e[1]["next"]) for e in events] == [("c:1", "local"), ("p:1", "local"), ("f:1", "claude")]


def test_code_chain_with_equal_primary_and_fallback_does_not_retry_it():
    router, local, llm, events = _router_with_events(
        [_timeout(), _timeout(), _timeout()],
        primary_model="p:1", fallback_model="p:1", code_model="c:1",
    )
    with interactive_turn():
        router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert [c.args[0] for c in local.ask.call_args_list] == ["c:1", "p:1"]
    assert [(e[1]["model"], e[1]["next"]) for e in events] == [("c:1", "local"), ("p:1", "claude")]


def test_disabled_code_model_skips_straight_to_the_primary_model():
    router, local, llm, events = _router_with_events(
        [_timeout(), "Antwort"], primary_model="p:1", fallback_model="f:1", code_model="c:1", llm_routing={"code_model_enabled": False},
    )
    with interactive_turn():
        result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result["source"] == "ollama-f:1"
    assert [c.args[0] for c in local.ask.call_args_list] == ["p:1", "f:1"]
    assert [(e[1]["model"], e[1]["next"]) for e in events] == [("p:1", "local")]


# ----------------------------------------------------------------------
# Beta — der Platzhalter "Entschuldige, ich habe gerade keine Verbindung zu Claude." darf nie als
# Text-Fragment in der Chat-Blase landen (real gefunden: kurz sichtbar, bei Recherche-Fragen ohne
# Key sogar mit der lokalen Antwort dahinter, bis die Endfassung ihn ersetzte).
# ----------------------------------------------------------------------
def test_the_apology_placeholder_never_reaches_the_streaming_callback():
    from backend.services.llm_service import FALLBACK_TEXT

    router, local, llm = make_router(local_ask_side_effect=["Lokale Antwort"], llm_routing={"research": "claude"})

    def failing_claude(*_args, on_chunk=None, **_kwargs):
        on_chunk(FALLBACK_TEXT)         # so meldet LLMService "kein Key / Budget leer / API-Fehler"
        return FALLBACK_TEXT

    llm.ask.side_effect = failing_claude
    on_chunk = MagicMock()

    result = router.ask("system", [{"role": "user", "content": "recherchier"}], task_type="research", on_chunk=on_chunk)

    assert result["source"] == "ollama-qwen2.5:14b"          # der Router macht lokal weiter
    assert FALLBACK_TEXT not in [c.args[0] for c in on_chunk.call_args_list]


def test_real_claude_fragments_are_still_streamed():
    router, local, llm = make_router(local_ask_side_effect=[], llm_routing={"research": "claude"})

    def streaming_claude(*_args, on_chunk=None, **_kwargs):
        for piece in ("Ein ", "echter ", "Text"):
            on_chunk(piece)
        return "Ein echter Text"

    llm.ask.side_effect = streaming_claude
    on_chunk = MagicMock()
    router.ask("system", [{"role": "user", "content": "recherchier"}], task_type="research", on_chunk=on_chunk)
    assert [c.args[0] for c in on_chunk.call_args_list] == ["Ein ", "echter ", "Text"]


def test_without_a_streaming_callback_claude_is_called_exactly_as_before():
    router, local, llm = make_router(local_ask_side_effect=[], llm_routing={"research": "claude"}, llm_ask_return="Antwort")
    router.ask("system", [{"role": "user", "content": "recherchier"}], task_type="research")
    llm.ask.assert_called_once_with("system", [{"role": "user", "content": "recherchier"}], task_type="research")


# ----------------------------------------------------------------------
# Phase 11 Feature 1 — Codebase-RAG-Kontext bei task_type=="code"
# (codebase_rag.py, siehe _augment_with_rag_context()).
# ----------------------------------------------------------------------
def make_router_with_rag(local_ask_side_effect, rag_context, **kwargs):
    router, local, llm = make_router(local_ask_side_effect, **kwargs)
    fake_rag = MagicMock()
    fake_rag.get_context_for_prompt.return_value = rag_context
    router.codebase_rag = fake_rag
    return router, local, llm, fake_rag


def test_code_task_appends_rag_context_to_system_prompt():
    router, local, llm, fake_rag = make_router_with_rag(
        ["def f(): pass"], rag_context="TRINITY CODEBASE CONTEXT:\n# a.py:1-5\nfoo\n\nNutze diesen Kontext wenn du über Trinity's Code sprichst.",
    )
    router.ask("system", [{"role": "user", "content": "wie funktioniert tts_service.py?"}], task_type="code")
    fake_rag.get_context_for_prompt.assert_called_once_with("wie funktioniert tts_service.py?", about_self=False)
    sent_system_prompt = local.ask.call_args.args[1]
    assert sent_system_prompt.startswith("system\n\n")
    assert "TRINITY CODEBASE CONTEXT:" in sent_system_prompt


def test_code_task_without_rag_hit_leaves_system_prompt_unchanged():
    router, local, llm, fake_rag = make_router_with_rag(["def f(): pass"], rag_context=None)
    router.ask("system", [{"role": "user", "content": "schreib mir eine funktion"}], task_type="code")
    sent_system_prompt = local.ask.call_args.args[1]
    assert sent_system_prompt == "system"


def test_non_code_task_never_calls_codebase_rag():
    router, local, llm, fake_rag = make_router_with_rag(["Antwort"], rag_context="sollte nie genutzt werden")
    router.ask("system", [{"role": "user", "content": "wie spät ist es?"}])
    fake_rag.get_context_for_prompt.assert_not_called()
    assert local.ask.call_args.args[1] == "system"


def test_a_structured_command_parse_never_waits_for_codebase_context():
    """A4 (2026-09-26): „Schließe X“ läuft als task_type code mit JSON-Schema — ohne RAG-Kontext."""
    router, local, llm, fake_rag = make_router_with_rag(['{"action": "close_app"}'], rag_context="sollte nie genutzt werden")
    router.ask("system", [{"role": "user", "content": "Schließe Speichertest"}], task_type="code",
               response_format={"type": "object"})
    fake_rag.get_context_for_prompt.assert_not_called()
    assert local.ask.call_args.args[1] == "system"


def test_without_codebase_rag_configured_code_task_behaves_as_before():
    router, local, llm = make_router(["def f(): pass"])  # kein codebase_rag übergeben (Default None)
    router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert local.ask.call_args.args[1] == "system"


def test_a_failing_codebase_rag_never_breaks_the_code_answer():
    router, local, llm, fake_rag = make_router_with_rag(["def f(): pass"], rag_context=None)
    fake_rag.get_context_for_prompt.side_effect = RuntimeError("chromadb ist kaputt")
    result = router.ask("system", [{"role": "user", "content": "code"}], task_type="code")
    assert result["source"] == "ollama-qwen2.5-coder:14b"
    assert local.ask.call_args.args[1] == "system"



# ---- B8 (2026-09-26): Fehlschlag MITTEN im Stream -> Blase leeren, bevor das nächste Modell streamt ----
def test_a_failure_after_streamed_fragments_resets_the_bubble_before_the_next_model():
    events = []

    def on_chunk(delta):
        events.append(("chunk", delta))
    on_chunk.reset_if_dirty = lambda: events.append(("reset",))

    def first_streams_then_fails(model, system, messages, **kwargs):
        if model == "qwen2.5:14b":
            kwargs["on_chunk"]("Halb")
            raise LocalLLMError("Verbindung weg", kind="unreachable")
        kwargs["on_chunk"]("Neu")
        return "Neu"
    router, local, _ = make_router(local_ask_side_effect=first_streams_then_fails)
    result = router.ask("system", [{"role": "user", "content": "hi"}], on_chunk=on_chunk)
    assert result["text"] == "Neu"
    # vor JEDEM Versuch gefragt; ob wirklich geleert wird, entscheidet der Callback selbst
    assert events == [("reset",), ("chunk", "Halb"), ("reset",), ("chunk", "Neu")]


def test_the_stream_callback_is_forgotten_after_the_call():
    router, _, _ = make_router(local_ask_side_effect=["ok"])
    router.ask("system", [{"role": "user", "content": "hi"}], on_chunk=MagicMock())
    assert router._tls.stream is None


# ---- Option b (Nutzer-Entscheidung 2026-09-26): Codebase-RAG auch bei beiläufigen Selbstfragen ----
@pytest.mark.parametrize("text", [
    "Wie funktioniert dein TTS-Service?",
    "Welche Modelle kennt dein Routing?",
    "Welche Modelle nutzt du eigentlich?",
    "Wie bist du eigentlich gebaut?",
    "Wie funktionierst du?",
    "Erklär mir mal deine Selbstentwicklung",
    "Wie speicherst du Fakten in deinem Gedächtnis?",
    "Was macht Trinitys Fugu-Router genau?",
    "Wie entscheidest du, welches Modell antwortet?",
    "Wo liegt deine Spracherkennung im Code?",
])
def test_self_questions_are_recognised(text):
    assert is_self_question(text) is True


@pytest.mark.parametrize("text", [
    "Wie geht es dir?",
    "Was hältst du von Python?",
    "Was ist deine Lieblingsfarbe?",
    "Deine Stimme ist heute toll.",
    "Merk dir, dass ich Tee mag.",
    "Wie funktioniert ein Elektromotor?",
    "Welche Modelle von BMW gibt es?",
    "",
    None,
])
def test_other_messages_are_not_self_questions(text):
    assert is_self_question(text) is False


def test_a_casual_self_question_gets_codebase_context_with_the_normal_chat_model():
    router, local, _, fake_rag = make_router_with_rag(["Antwort"], rag_context="TRINITY CODEBASE CONTEXT:\n# tts.py:1-5\nx")
    with interactive_turn():
        result = router.ask("system", [{"role": "user", "content": "Wie funktioniert dein TTS-Service?"}])
    fake_rag.get_context_for_prompt.assert_called_once_with("Wie funktioniert dein TTS-Service?", about_self=True)
    assert "TRINITY CODEBASE CONTEXT:" in local.ask.call_args.args[1]
    assert result["source"] == "ollama-qwen2.5:14b"                       # kein Wechsel aufs Code-Modell


def test_background_calls_and_jev_json_never_get_self_context():
    router, local, _, fake_rag = make_router_with_rag(["Antwort", "{}"], rag_context="sollte nie genutzt werden")
    router.ask("system", [{"role": "user", "content": "Wie funktioniert dein TTS-Service?"}])   # kein Nutzer-Turn
    with interactive_turn():
        router.ask("system", [{"role": "user", "content": "Wie funktioniert dein TTS-Service?"}],
                   response_format={"type": "object"})
    fake_rag.get_context_for_prompt.assert_not_called()


def test_claude_gets_the_remaining_time_of_the_call():
    """B-c (2026-09-26): vorher lief Claude ohne Frist weiter, auch wenn der Aufrufer nur 30 s hatte."""
    router, local, llm = make_router(local_ask_side_effect=["x"], llm_ask_return="Claude-Antwort",
                                     llm_routing={"research": "claude"})
    router.ask("system", [{"role": "user", "content": "recherchier"}], task_type="research", timeout_seconds=30)
    timeout = llm.ask.call_args.kwargs["timeout"]
    assert 25 < timeout <= 30



@pytest.mark.parametrize("text, expected", [
    # P1.3 (2026-09-27): natürliche Du-Fragen nach Trinitys Innenleben
    ("Wie speicherst du Fakten über mich?", True),
    ("Wie erzeugst du Bilder?", True),
    ("Wie schützt du den Arbeitsspeicher, bevor du ein Modell lädst?", True),
    ("Was machst du, wenn ein Spiel im Vollbild läuft?", True),
    # ... aber keine Meinungs-, Befindens- oder Plauderfragen
    ("Wie findest du das Wetter heute?", False),
    ("Wie siehst du das?", False),
    ("Wie heißt du eigentlich?", False),
    ("Wie kommst du darauf?", False),
    ("Was machst du gerade?", False),
    ("Wie fühlst du dich?", False),
])
def test_self_questions_in_du_form(text, expected):
    assert is_self_question(text) is expected
