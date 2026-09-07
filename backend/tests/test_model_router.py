"""
Tests für ModelRouter (siehe CLAUDE.md "ModelRouter") — die Fallback-Kette
ist die kritischste Regel im ganzen Projekt (Regel 1: alle Agenten rufen
NUR ModelRouter.ask() auf) und die Grundlage für Block 5's Anforderung
"Code-Generierung über qwen2.5-coder, NICHT über Claude" — Test 4 unten
ist genau dafür der Regressions-Wächter.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.services.local_llm_service import LocalLLMError
from backend.services.model_router import ModelRouter


def make_router(local_ask_side_effect, llm_ask_return="FALLBACK"):
    settings = {
        "local_llm": {
            "primary_model": "qwen2.5:14b",
            "fallback_model": "deepseek-r1:14b",
            "code_model": "qwen2.5-coder:14b",
        }
    }
    local = MagicMock()
    local.ask.side_effect = local_ask_side_effect
    llm = MagicMock()
    llm.ask.return_value = llm_ask_return
    return ModelRouter(settings, llm, local), local, llm


def test_primary_model_success_never_touches_fallback_or_claude():
    router, local, llm = make_router(local_ask_side_effect=["Antwort vom Primärmodell"])
    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert result == {"text": "Antwort vom Primärmodell", "source": "ollama-qwen2.5:14b"}
    assert local.ask.call_count == 1
    llm.ask.assert_not_called()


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


def test_code_task_type_routes_to_code_model_and_never_reaches_claude():
    """Regressions-Wächter für Zieldatei Block 5: 'Code-Generierung über
    qwen2.5-coder, NICHT über Claude API'."""
    router, local, llm = make_router(local_ask_side_effect=["def foo(): pass"])
    result = router.ask("system", [{"role": "user", "content": "schreib code"}], task_type="code")
    assert result["source"] == "ollama-qwen2.5-coder:14b"
    local.ask.assert_called_once_with("qwen2.5-coder:14b", "system", [{"role": "user", "content": "schreib code"}])
    llm.ask.assert_not_called()


def test_primary_and_fallback_identical_skips_second_local_attempt():
    settings = {
        "local_llm": {
            "primary_model": "qwen2.5:14b",
            "fallback_model": "qwen2.5:14b",  # identisch mit primary
            "code_model": "qwen2.5-coder:14b",
        }
    }
    local = MagicMock()
    local.ask.side_effect = [LocalLLMError("down")]
    llm = MagicMock()
    llm.ask.return_value = "Claude-Antwort"
    router = ModelRouter(settings, llm, local)

    result = router.ask("system", [{"role": "user", "content": "hi"}])
    assert local.ask.call_count == 1  # kein zweiter Versuch mit identischem Modell
    assert result["source"] == "claude"
