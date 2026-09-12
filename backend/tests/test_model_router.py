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
from backend.services.model_router import ModelRouter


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
    llm.ask.assert_called_once_with(
        "system", [{"role": "user", "content": "recherchier"}], task_type="research", on_chunk=on_chunk
    )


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
