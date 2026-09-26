"""Tests für CloudLLMService (2026-09-23, Aufgabe 2 — Multi-Provider-Cloud).
Alle SDKs sind gemockt: kein echter Netzwerkaufruf, kein echter Key."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from backend.services import cloud_llm_service, self_optimize
from backend.services.cloud_llm_service import PROVIDERS, CloudLLMService, CloudProviderError
from backend.services.llm_service import FALLBACK_TEXT


def settings_with(**providers):
    return {"api_providers": {name: cfg for name, cfg in providers.items()}}


def openai_response(text="Hallo", prompt_tokens=11, completion_tokens=3):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


class FakeOpenAI:
    """Merkt sich Konstruktor-Argumente und den letzten create()-Aufruf."""

    instances: list["FakeOpenAI"] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.options = {}
        self.create = MagicMock(return_value=openai_response())
        FakeOpenAI.instances.append(self)

    def with_options(self, **options):
        self.options = options
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=self.create)))


@pytest.fixture(autouse=True)
def fake_openai(monkeypatch):
    FakeOpenAI.instances = []
    module = SimpleNamespace(OpenAI=FakeOpenAI)
    monkeypatch.setitem(__import__("sys").modules, "openai", module)
    yield


def logged_calls():
    path = Path(self_optimize.INTERACTIONS_PATH)
    if not path.exists():
        return []
    return [e for e in json.loads(path.read_text(encoding="utf-8")) if e.get("type") == "cloud_call"]


def test_all_providers_from_the_assignment_plus_gemini_are_known():
    assert set(PROVIDERS) == {"openai", "groq", "mistral", "perplexity", "anthropic", "cohere", "together_ai", "gemini"}
    assert PROVIDERS["perplexity"]["base_url"] == "https://api.perplexity.ai"
    assert PROVIDERS["groq"]["default_model"] == "llama-3.3-70b-versatile"


def test_gemini_uses_its_openai_compatible_endpoint():
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True}))
    result = service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    client = FakeOpenAI.instances[-1]
    assert client.kwargs["base_url"] == "https://generativelanguage.googleapis.com/v1beta/openai/"
    assert client.create.call_args.kwargs["model"] == "gemini-3.8-flash"        # 2.5-flash: 2026-09-26 abgeschaltet
    assert client.create.call_args.kwargs["reasoning_effort"] == "low"          # sonst frisst das Denken max_tokens
    assert result["provider"] == "gemini"
    assert service.usable_providers() == ["gemini"]


def test_invalid_key_reported_as_http_400_is_still_an_auth_error():
    """Real geprüft (2026-09-23): Gemini antwortet auf einen falschen Key mit
    400 "Please pass a valid API key" statt 401."""
    class BadRequestError(Exception):
        status_code = 400

    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True}))
    service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    FakeOpenAI.instances[-1].create.side_effect = BadRequestError(
        "Error code: 400 - [{'error': {'code': 400, 'message': 'Please pass a valid API key', 'status': 'INVALID_ARGUMENT'}}]"
    )
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "auth" and "Google Gemini hat den API-Key abgelehnt" in str(info.value)

    FakeOpenAI.instances[-1].create.side_effect = BadRequestError("Error code: 400 - model 'gemini-9' not found")
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "bad_request"  # ein echter Modellfehler bleibt ein Modellfehler


def test_missing_key_raises_clear_exception_with_hint():
    service = CloudLLMService(settings_with(groq={"api_key": "", "enabled": True}))
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "no_key"
    assert "api_providers.groq.api_key" in str(info.value)
    assert "Models-Panel" in str(info.value)


def test_unknown_provider_raises():
    service = CloudLLMService({})
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("gibtsnicht", None, [])
    assert info.value.kind == "unknown_provider"


def test_groq_uses_openai_sdk_with_base_url_override_and_default_model():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    result = service.call_sync("groq", None, [{"role": "user", "content": "hi"}], system_prompt="sys", timeout=12)
    client = FakeOpenAI.instances[-1]
    assert client.kwargs["base_url"] == "https://api.groq.com/openai/v1"
    assert client.kwargs["api_key"] == "gsk-test-123456789"
    assert client.options == {"timeout": 12.0}
    call = client.create.call_args.kwargs
    assert call["model"] == "llama-3.3-70b-versatile"
    assert call["messages"][0] == {"role": "system", "content": "sys"}
    assert result["text"] == "Hallo" and result["provider"] == "groq"
    assert result["usage"] == {"input": 11, "output": 3}


def test_perplexity_and_together_and_cohere_use_their_endpoints():
    service = CloudLLMService(settings_with(
        perplexity={"api_key": "pplx-1234567890", "enabled": True},
        together_ai={"api_key": "tg-1234567890", "enabled": True},
        cohere={"api_key": "co-1234567890", "enabled": True},
    ))
    for provider, url in (("perplexity", "https://api.perplexity.ai"), ("together_ai", "https://api.together.xyz/v1"),
                          ("cohere", "https://api.cohere.ai/compatibility/v1")):
        service.call_sync(provider, None, [{"role": "user", "content": "hi"}])
        assert FakeOpenAI.instances[-1].kwargs["base_url"] == url


def test_openai_has_no_base_url_override():
    service = CloudLLMService(settings_with(openai={"api_key": "sk-proj-123456789", "enabled": True}))
    service.call_sync("openai", "gpt-4o-mini", [{"role": "user", "content": "hi"}])
    assert "base_url" not in FakeOpenAI.instances[-1].kwargs
    assert FakeOpenAI.instances[-1].create.call_args.kwargs["model"] == "gpt-4o-mini"


def test_mistral_uses_mistral_sdk(monkeypatch):
    client = MagicMock()
    client.chat.complete.return_value = openai_response("Bonjour", 5, 2)
    mistral_cls = MagicMock(return_value=client)
    monkeypatch.setattr(cloud_llm_service, "_mistral_class", lambda: mistral_cls)
    service = CloudLLMService(settings_with(mistral={"api_key": "ms-1234567890", "enabled": True}))
    result = service.call_sync("mistral", None, [{"role": "user", "content": "hi"}], timeout=7)
    mistral_cls.assert_called_once_with(api_key="ms-1234567890")
    kwargs = client.chat.complete.call_args.kwargs
    assert kwargs["model"] == "mistral-large-latest" and kwargs["timeout_ms"] == 7000
    assert result["text"] == "Bonjour"


def test_anthropic_goes_through_llm_service_rule_1(monkeypatch):
    created = {}

    class FakeLLM:
        def __init__(self, settings, budget_guard=None):
            created["settings"] = settings
            self.last_error = None

        def ask(self, system_prompt, messages, task_type="chat", max_tokens=1024, model=None):
            created["model"] = model
            return "Claude sagt hallo"

        def last_usage(self):
            return {"input": 20, "output": 4}

    monkeypatch.setattr(cloud_llm_service, "LLMService", FakeLLM)
    monkeypatch.setattr(CloudLLMService, "sdk_available", staticmethod(lambda provider: True))
    service = CloudLLMService(settings_with(anthropic={"api_key": "sk-ant-real-12345", "enabled": True}))
    result = service.call_sync("anthropic", None, [{"role": "user", "content": "hi"}])
    assert created["settings"]["anthropic"]["api_key"] == "sk-ant-real-12345"
    assert created["model"] == "claude-sonnet-4-6"
    assert result["text"] == "Claude sagt hallo" and result["usage"] == {"input": 20, "output": 4}


def test_anthropic_budget_exhausted_is_a_clear_error(monkeypatch):
    class FakeLLM:
        def __init__(self, settings, budget_guard=None):
            self.last_error = "budget"

        def ask(self, *args, **kwargs):
            return FALLBACK_TEXT

    monkeypatch.setattr(cloud_llm_service, "LLMService", FakeLLM)
    monkeypatch.setattr(CloudLLMService, "sdk_available", staticmethod(lambda provider: True))
    service = CloudLLMService(settings_with(anthropic={"api_key": "sk-ant-real-12345", "enabled": True}))
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("anthropic", None, [{"role": "user", "content": "hi"}])
    assert "Tagesbudget" in str(info.value)


def test_anthropic_falls_back_to_legacy_key_but_placeholder_does_not_count():
    service = CloudLLMService({"anthropic": {"api_key": "sk-ant-DEIN-KEY"}, **settings_with(anthropic={"enabled": True})})
    placeholder_row = next(r for r in service.status() if r["name"] == "anthropic")
    assert placeholder_row["key_set"] is False
    service = CloudLLMService({"anthropic": {"api_key": "sk-ant-echt-123456"}, **settings_with(anthropic={"enabled": True})})
    row = next(r for r in service.status() if r["name"] == "anthropic")
    assert row["key_set"] is True and row["key_from_legacy"] is True and row["key_hint"] == ""


def test_sdk_errors_become_helpful_kinds():
    class AuthenticationError(Exception):
        status_code = 401

    service = CloudLLMService(settings_with(openai={"api_key": "sk-proj-123456789", "enabled": True}))
    service.call_sync("openai", None, [{"role": "user", "content": "hi"}])  # Client anlegen
    FakeOpenAI.instances[-1].create.side_effect = AuthenticationError("bad key")
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("openai", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "auth"
    assert "abgelehnt" in str(info.value)


def test_empty_answer_is_an_error():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    service.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    FakeOpenAI.instances[-1].create.return_value = openai_response("   ")
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "empty"


def test_every_call_is_logged_to_interactions_json_success_and_failure():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    service.call_sync("groq", None, [{"role": "user", "content": "hi"}], task_type="research")
    with pytest.raises(CloudProviderError):
        CloudLLMService(settings_with(openai={"enabled": True})).call_sync("openai", None, [])
    calls = logged_calls()
    assert [(c["provider"], c["ok"]) for c in calls] == [("groq", True), ("openai", False)]
    assert calls[0]["task_type"] == "research" and calls[0]["tokens_in"] == 11
    assert calls[1]["error_kind"] == "no_key"
    assert all("content" not in json.dumps(c) for c in calls)  # nur Metadaten, keine Inhalte


def test_status_never_contains_a_key():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-geheim-abcdef1234", "enabled": True}))
    dumped = json.dumps(service.status())
    assert "gsk-geheim" not in dumped
    row = next(r for r in service.status() if r["name"] == "groq")
    assert row["key_set"] is True and row["key_hint"] == "…1234" and row["usable"] is True


def test_usable_providers_respects_enabled_key_and_priority():
    service = CloudLLMService({
        **settings_with(
            groq={"api_key": "gsk-1234567890", "enabled": False},
            openai={"api_key": "sk-1234567890", "enabled": True},
            mistral={"api_key": "", "enabled": True},
            together_ai={"api_key": "tg-1234567890", "enabled": True},
        ),
        "cloud_routing": {"priority": ["together_ai", "openai"]},
    })
    assert service.usable_providers() == ["together_ai", "openai"]


def test_reload_applies_new_keys_without_restart():
    service = CloudLLMService(settings_with(groq={"api_key": "", "enabled": True}))
    assert service.usable_providers() == []
    service.reload(settings_with(groq={"api_key": "gsk-neu-1234567", "enabled": True}))
    assert service.usable_providers() == ["groq"]


def test_test_button_never_raises_and_reports_result():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": False}))
    ok = service.test("groq")
    assert ok["ok"] is True and "ms" in ok["message"]
    missing = service.test("openai")
    assert missing["ok"] is False and missing["kind"] == "no_key"


def test_async_call_runs_in_a_worker_thread():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    result = asyncio.run(service.call("groq", None, [{"role": "user", "content": "hi"}]))
    assert result["text"] == "Hallo"


def test_last_usage_is_thread_local_and_includes_model():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    service.call_sync("groq", "llama-3.1-8b-instant", [{"role": "user", "content": "hi"}])
    assert service.last_usage() == {"input": 11, "output": 3, "provider": "groq", "model": "llama-3.1-8b-instant"}


def test_missing_sdk_gives_pip_hint(monkeypatch):
    monkeypatch.setattr(CloudLLMService, "sdk_available", staticmethod(lambda provider: False))
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "sdk_missing" and "pip install openai" in str(info.value)
    assert service.usable_providers() == []


def test_cloud_tokens_go_to_token_log_with_zero_cost(monkeypatch):
    log_usage = MagicMock()
    monkeypatch.setattr(cloud_llm_service.token_log, "log_usage", log_usage)
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    service.call_sync("groq", None, [{"role": "user", "content": "hi"}], task_type="chat")
    kwargs = log_usage.call_args.kwargs
    assert kwargs["source"] == "cloud-groq" and kwargs["input_tokens"] == 11


# ---- 2026-09-26: gemini-2.5-flash abgeschaltet, Gemini 3.x "denkt" vor der Antwort ----
GEMINI_404 = ("Error code: 404 - [{'error': {'code': 404, 'message': 'This model models/gemini-2.5-flash is no longer "
              "available to new users. Please update your code to use models/gemini-3.8-flash for the latest features "
              "and improvements. We recommend you to use the Interactions API (https://ai.google.dev/gemini-api/docs/"
              "get-started).', 'status': 'NOT_FOUND'}}]")


class NotFoundError(Exception):
    status_code = 404


class BadRequestError(Exception):
    status_code = 400


def test_a_retired_model_names_googles_replacement_from_the_full_error_text():
    """Real (Test-Knopf 2026-09-26): die Meldung wurde auf 160 Zeichen gekürzt — genau vor "gemini-3.8-flash"."""
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "default_model": "gemini-2.5-flash"}))
    FakeOpenAI.instances = []
    result = service.test("gemini")
    FakeOpenAI.instances[-1].create.side_effect = NotFoundError(GEMINI_404)
    result = service.test("gemini")
    assert result["ok"] is False and result["kind"] == "bad_request"
    assert result["message"] == ("Google Gemini: das Modell gemini-2.5-flash gibt es nicht mehr — Google Gemini empfiehlt "
                                 "gemini-3.8-flash. Im Models-Panel unter „Modell“ eintragen und speichern.")


def test_the_test_button_leaves_room_for_thinking_models():
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890"}))
    service.test("gemini")
    assert FakeOpenAI.instances[-1].create.call_args.kwargs["max_tokens"] == 64


def test_a_model_without_thinking_levels_is_retried_once_and_remembered():
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "default_model": "gemini-alt"}))
    service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    client = FakeOpenAI.instances[-1]
    client.create.side_effect = [BadRequestError("Thinking level LOW is not supported for this model."), openai_response("ok")]
    assert service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])["text"] == "ok"
    first, second = client.create.call_args_list[-2:]
    assert first.kwargs["reasoning_effort"] == "low" and "reasoning_effort" not in second.kwargs
    client.create.side_effect = None
    client.create.return_value = openai_response("wieder")
    service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    assert "reasoning_effort" not in client.create.call_args.kwargs                  # gemerkt, kein Doppelaufruf mehr


def test_other_bad_requests_are_not_retried_and_other_providers_get_no_effort():
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890"}, groq={"api_key": "gsk-test-1234567890"}))
    service.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    assert "reasoning_effort" not in FakeOpenAI.instances[-1].create.call_args.kwargs
    service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    client = FakeOpenAI.instances[-1]
    client.create.side_effect = BadRequestError("max_tokens is too large")
    with pytest.raises(CloudProviderError):
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    assert client.create.call_count == 2                                              # 1 ok + 1 Fehler, keine Wiederholung


def test_the_effort_can_be_changed_or_switched_off_in_settings():
    off = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "reasoning_effort": ""}))
    off.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    assert "reasoning_effort" not in FakeOpenAI.instances[-1].create.call_args.kwargs
    high = CloudLLMService(settings_with(openai={"api_key": "sk-test-1234567890abcdef", "reasoning_effort": "high"}))
    high.call_sync("openai", None, [{"role": "user", "content": "hi"}])
    assert FakeOpenAI.instances[-1].create.call_args.kwargs["reasoning_effort"] == "high"
