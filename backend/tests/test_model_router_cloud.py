"""ModelRouter-Erweiterungen vom 2026-09-23: Cloud-Provider (routing_mode
local_first/cloud_first/hybrid, llm_routing-Einträge mit "provider"),
timeout_seconds als Gesamtlimit (Learn Mode) und die Skill-Erkennung
(_check_skill_context). Die alten Routing-Regeln deckt test_model_router.py ab
— dort ohne CloudLLMService, also unverändertes Verhalten."""
from __future__ import annotations

import asyncio
import time
from unittest.mock import MagicMock

import pytest

from backend.services.cloud_llm_service import CloudProviderError
from backend.services.llm_service import FALLBACK_TEXT
from backend.services.local_llm_service import LocalLLMError
from backend.services.model_router import ModelRouter

MSG = [{"role": "user", "content": "hi"}]


def make_router(local_side_effect=None, llm_return=FALLBACK_TEXT, usable=("groq",), cloud_text="Cloud-Antwort",
                routing_mode="local_first", llm_routing=None, cloud_side_effect=None):
    settings = {
        "local_llm": {"primary_model": "qwen2.5:14b", "fallback_model": "deepseek-r1:14b", "code_model": "qwen2.5-coder:14b"},
        "routing_mode": routing_mode,
    }
    if llm_routing is not None:
        settings["llm_routing"] = llm_routing
    local = MagicMock()
    local.ask.side_effect = local_side_effect if local_side_effect is not None else ["Lokale Antwort"]
    local.loaded_vram_bytes.return_value = 0
    llm = MagicMock()
    llm.ask.return_value = llm_return
    llm.available.return_value = llm_return != FALLBACK_TEXT
    cloud = MagicMock()
    cloud.usable_providers.return_value = list(usable)
    if cloud_side_effect is not None:
        cloud.call_sync.side_effect = cloud_side_effect
    else:
        cloud.call_sync.side_effect = lambda provider, model, messages, **kw: {
            "text": f"{cloud_text} ({provider}/{model})", "provider": provider, "model": model or "default",
        }
    return ModelRouter(settings, llm, local, cloud_llm_service=cloud), local, llm, cloud


def down(*_args, **_kwargs):
    raise LocalLLMError("Ollama aus", kind="unreachable")


# ---------------------------------------------------------------------------
# local_first (Standard)
# ---------------------------------------------------------------------------
def test_local_first_answers_locally_and_never_touches_cloud():
    router, local, llm, cloud = make_router()
    assert router.ask("sys", MSG) == {"text": "Lokale Antwort", "source": "ollama-qwen2.5:14b"}
    cloud.call_sync.assert_not_called()


def test_local_first_uses_cloud_when_ollama_is_down_before_claude():
    router, local, llm, cloud = make_router(local_side_effect=down)
    result = router.ask("sys", MSG)
    assert result["source"] == "cloud-groq"
    assert local.ask.call_count == 2  # primär + Fallback-Modell zuerst
    llm.ask.assert_not_called()       # Cloud VOR dem letzten Claude-Fallback


def test_local_first_falls_through_all_cloud_providers_then_claude():
    router, local, llm, cloud = make_router(
        local_side_effect=down, usable=("groq", "openai"), llm_return="Claude hilft",
        cloud_side_effect=CloudProviderError("weg", kind="connection"),
    )
    result = router.ask("sys", MSG)
    assert result == {"text": "Claude hilft", "source": "claude"}
    assert [c.args[0] for c in cloud.call_sync.call_args_list] == ["groq", "openai"]
    assert router.last_failure()["cloud"] == ["groq:connection", "openai:connection"]


def test_local_first_without_any_usable_provider_is_unchanged():
    router, local, llm, cloud = make_router(local_side_effect=down, usable=())
    assert router.ask("sys", MSG) == {"text": FALLBACK_TEXT, "source": "fallback"}
    assert "cloud" not in router.last_failure()


def test_research_stays_claude_first_in_local_first_mode():
    router, local, llm, cloud = make_router(llm_return="Claude zuerst")
    assert router.ask("sys", MSG, task_type="research") == {"text": "Claude zuerst", "source": "claude"}
    local.ask.assert_not_called()
    cloud.call_sync.assert_not_called()


def test_named_cloud_provider_is_the_first_fallback_in_local_first():
    router, local, llm, cloud = make_router(
        local_side_effect=down, usable=("groq", "perplexity"),
        llm_routing={"research": {"model": "sonar-pro", "provider": "perplexity"}},
    )
    result = router.ask("sys", MSG, task_type="research")
    assert result["source"] == "cloud-perplexity"
    assert cloud.call_sync.call_args.args[:2] == ("perplexity", "sonar-pro")
    assert local.ask.call_args_list[0].args[0] == "qwen2.5:14b"  # lokal zuerst (local_first)


# ---------------------------------------------------------------------------
# cloud_first / hybrid
# ---------------------------------------------------------------------------
def test_cloud_first_asks_cloud_before_ollama():
    router, local, llm, cloud = make_router(routing_mode="cloud_first")
    result = router.ask("sys", MSG)
    assert result["source"] == "cloud-groq"
    local.ask.assert_not_called()


def test_cloud_first_falls_back_to_ollama_and_does_not_retry_cloud():
    router, local, llm, cloud = make_router(
        routing_mode="cloud_first", cloud_side_effect=CloudProviderError("limit", kind="rate_limit"),
    )
    assert router.ask("sys", MSG) == {"text": "Lokale Antwort", "source": "ollama-qwen2.5:14b"}
    assert cloud.call_sync.call_count == 1


def test_hybrid_routes_only_tasks_with_a_cloud_provider_to_the_cloud():
    routing = {"research": {"model": "sonar-pro", "provider": "perplexity"},
               "code": {"model": "qwen2.5-coder:14b", "provider": "ollama"}}
    router, local, llm, cloud = make_router(
        routing_mode="hybrid", usable=("perplexity", "groq"), llm_routing=routing,
        local_side_effect=["lokal default", "lokal code"],
    )
    assert router.ask("sys", MSG, task_type="research")["source"] == "cloud-perplexity"
    assert router.ask("sys", MSG, task_type="default")["source"] == "ollama-qwen2.5:14b"
    assert router.ask("sys", MSG, task_type="code")["source"] == "ollama-qwen2.5-coder:14b"
    assert cloud.call_sync.call_count == 1


def test_hybrid_task_with_disabled_provider_falls_back_to_local():
    router, local, llm, cloud = make_router(
        routing_mode="hybrid", usable=(), llm_routing={"research": {"model": "sonar-pro", "provider": "perplexity"}},
    )
    assert router.ask("sys", MSG, task_type="research")["source"] == "ollama-qwen2.5:14b"


def test_claude_entry_with_own_model_passes_model_to_llm_service():
    router, local, llm, cloud = make_router(
        llm_return="Opus sagt", llm_routing={"complex": {"model": "claude-opus-4-1", "provider": "anthropic"}},
    )
    assert router.ask("sys", MSG, task_type="complex") == {"text": "Opus sagt", "source": "claude"}
    assert llm.ask.call_args.kwargs["model"] == "claude-opus-4-1"


def test_anthropic_in_cloud_plan_uses_llm_service_and_is_not_called_twice():
    router, local, llm, cloud = make_router(local_side_effect=down, usable=("anthropic",), llm_return=FALLBACK_TEXT)
    assert router.ask("sys", MSG)["source"] == "fallback"
    assert llm.ask.call_count == 1  # Cloud-Stufe "anthropic" = Claude — kein zweiter Claude-Fallback
    cloud.call_sync.assert_not_called()


def test_dict_entry_for_ollama_behaves_like_string_entry():
    router, local, llm, cloud = make_router(llm_routing={"default": {"model": "deepseek-r1:14b", "provider": "ollama"}})
    assert router.ask("sys", MSG)["source"] == "ollama-deepseek-r1:14b"


def test_unknown_provider_in_llm_routing_falls_back_to_primary():
    router, local, llm, cloud = make_router(llm_routing={"default": {"model": "x", "provider": "unbekannt"}})
    assert router.ask("sys", MSG)["source"] == "ollama-qwen2.5:14b"


def test_invalid_routing_mode_means_local_first():
    router, *_ = make_router(routing_mode="quatsch")
    assert router.routing_mode == "local_first"


def test_apply_settings_switches_mode_without_restart():
    router, local, llm, cloud = make_router()
    router.apply_settings({"routing_mode": "cloud_first"})
    assert router.ask("sys", MSG)["source"] == "cloud-groq"


def test_cloud_answer_is_streamed_as_single_fragment():
    router, local, llm, cloud = make_router(routing_mode="cloud_first")
    chunks = []
    result = router.ask("sys", MSG, on_chunk=chunks.append)
    assert chunks == [result["text"]]


def test_a_cloud_provider_that_streamed_itself_is_not_repeated_as_one_fragment():
    """B-e (2026-09-26): der Provider hat die Fragmente schon geliefert."""
    def streamed(provider, model, messages, on_chunk=None, **kw):
        on_chunk("Hal")
        on_chunk("lo")
        return {"text": "Hallo", "provider": provider, "model": "m", "streamed": True}

    router, local, llm, cloud = make_router(routing_mode="cloud_first", cloud_side_effect=streamed)
    chunks = []
    result = router.ask("sys", MSG, on_chunk=chunks.append)
    assert chunks == ["Hal", "lo"] and result["text"] == "Hallo"
    assert cloud.call_sync.call_args.kwargs["on_chunk"] == chunks.append


# ---------------------------------------------------------------------------
# timeout_seconds = Gesamtlimit (Learn Mode)
# ---------------------------------------------------------------------------
def test_timeout_seconds_is_passed_to_local_model():
    router, local, llm, cloud = make_router(usable=())
    router.ask("sys", MSG, timeout_seconds=12)
    assert 11.0 < local.ask.call_args.kwargs["timeout"] <= 12.0 + 1e-6      # Rundung bei stehender Uhr


def test_timeout_seconds_is_a_total_budget_across_fallbacks():
    def slow_fail(*_args, **_kwargs):
        time.sleep(0.25)
        raise LocalLLMError("zu langsam", kind="timeout")

    router, local, llm, cloud = make_router(local_side_effect=slow_fail, usable=("groq",))
    started = time.monotonic()
    result = router.ask("sys", MSG, timeout_seconds=2.1)
    assert time.monotonic() - started < 1.5
    # nach dem ersten Fehlversuch bleiben < 2s -> keine weiteren Stufen, auch kein Claude
    assert local.ask.call_count == 1
    cloud.call_sync.assert_not_called()
    llm.ask.assert_not_called()
    assert result["source"] == "fallback"


# ---------------------------------------------------------------------------
# Skill-Erkennung (_check_skill_context)
# ---------------------------------------------------------------------------
SKILLS = [
    {"topic": "Python asyncio", "slug": "python-asyncio", "key_concepts": ["Event Loop", "Coroutine"], "tags": ["python"]},
    {"topic": "Quantencomputing", "slug": "quantencomputing", "key_concepts": ["Qubit"], "tags": []},
]


def make_skill_router(pinned=(), ranked=None, pick_answer="0"):
    router, local, llm, cloud = make_router(usable=(), local_side_effect=[pick_answer])
    agent = MagicMock()
    agent.get_available_skills.return_value = SKILLS
    agent.pinned_skill_slugs.return_value = list(pinned)
    agent.auto_skill_context = True
    agent.rank_skills.return_value = ranked or []
    agent.activate_skill_context.side_effect = lambda slug: f"[SKILL-KONTEXT: {slug}]"
    router.learn_agent = agent
    return router, agent, local


def test_no_learn_agent_means_no_skill_context():
    router, *_ = make_router()
    assert router.skill_context_for("Was ist asyncio?") is None


def test_no_matching_skill_costs_no_llm_call():
    router, agent, local = make_skill_router(ranked=[])
    assert router.skill_context_for("Wie wird das Wetter?") is None
    local.ask.assert_not_called()


def test_strong_keyword_match_injects_skill_without_llm():
    router, agent, local = make_skill_router(ranked=[{"skill": SKILLS[0], "score": 2.0, "strong": True}])
    assert router.skill_context_for("Erklär mir Python asyncio") == "[SKILL-KONTEXT: python-asyncio]"
    local.ask.assert_not_called()


def test_weak_match_lets_llm_decide_yes():
    router, agent, local = make_skill_router(ranked=[{"skill": SKILLS[0], "score": 1.0, "strong": False}], pick_answer="1")
    assert router.skill_context_for("Wie funktioniert der Event Loop?") == "[SKILL-KONTEXT: python-asyncio]"
    assert local.ask.call_args.kwargs["task_type"] == "quick"


def test_weak_match_lets_llm_decide_no():
    router, agent, local = make_skill_router(ranked=[{"skill": SKILLS[0], "score": 1.0, "strong": False}], pick_answer="0")
    assert router.skill_context_for("Python Listen sortieren") is None


def test_pinned_skill_is_always_included():
    router, agent, local = make_skill_router(pinned=("quantencomputing",))
    assert router.skill_context_for("Irgendwas") == "[SKILL-KONTEXT: quantencomputing]"


def test_skill_check_never_raises():
    router, agent, local = make_skill_router()
    agent.get_available_skills.side_effect = RuntimeError("Vault weg")
    assert router.skill_context_for("Python asyncio") is None


def test_skill_context_for_does_not_block_inside_a_running_event_loop():
    router, agent, local = make_skill_router(ranked=[{"skill": SKILLS[0], "score": 2.0, "strong": True}])

    async def inside_loop():
        return router.skill_context_for("Python asyncio")

    assert asyncio.run(inside_loop()) is None


# ---------------------------------------------------------------------------
# D3 (2026-09-26) — ein Provider nur für den ausdrücklich genannten Zweck
# ---------------------------------------------------------------------------
def _only_named(cloud, provider):
    cloud.provider_config.side_effect = lambda name: {"fallback": name != provider}


def test_a_provider_without_fallback_answers_only_where_llm_routing_names_it():
    router, local, llm, cloud = make_router(
        local_side_effect=down, usable=("gemini",), routing_mode="hybrid",
        llm_routing={"learn": {"model": "", "provider": "gemini"}},
    )
    _only_named(cloud, "gemini")
    assert router.ask("sys", MSG) == {"text": FALLBACK_TEXT, "source": "fallback"}   # Chat: nie zu Google
    cloud.call_sync.assert_not_called()
    assert router.ask("sys", MSG, task_type="research")["source"] == "fallback"        # auch nicht statt Claude
    cloud.call_sync.assert_not_called()
    assert router.ask("sys", MSG, task_type="learn")["source"] == "cloud-gemini"      # nur das Lernen
    assert cloud.call_sync.call_args.args[0] == "gemini"


def test_learning_goes_local_when_the_named_provider_is_rate_limited():
    router, local, llm, cloud = make_router(
        usable=("gemini", "groq"), routing_mode="hybrid", llm_routing={"learn": {"model": "", "provider": "gemini"}},
        cloud_side_effect=CloudProviderError("429", kind="rate_limit"),
    )
    _only_named(cloud, "gemini")
    assert router.ask("sys", MSG, task_type="learn") == {"text": "Lokale Antwort", "source": "ollama-qwen2.5:14b"}
    assert [c.args[0] for c in cloud.call_sync.call_args_list] == ["gemini", "groq"]   # groq darf weiter aushelfen
