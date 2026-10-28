"""Tests für CloudLLMService (2026-09-23, Aufgabe 2 — Multi-Provider-Cloud).
Alle SDKs sind gemockt: kein echter Netzwerkaufruf, kein echter Key."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from backend.services import cloud_llm_service, self_optimize
from backend.services.cloud_llm_service import PROVIDERS, CloudLLMService, CloudProviderError
from backend.services.llm_service import FALLBACK_TEXT


# Linie S Phase 2: die Datenschleuse lässt Gespräche standardmäßig nicht hinaus (S1.6). Diese Tests prüfen
# die Anbieter-Verkabelung mit Chat-Aufrufen — deshalb ausdrücklich erlaubt, samt eigenem System-Prompt
# (conversation_memory); das Blocken und Ersetzen prüft test_data_gate.py.
def settings_with(**providers):
    return {"api_providers": {name: cfg for name, cfg in providers.items()},
            "data_gate": {"allow_conversation": True, "conversation_memory": True}}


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
        self.models_list = MagicMock(return_value=[])
        self.responses_create = MagicMock(return_value=SimpleNamespace(
            output_text="Hallo", usage=SimpleNamespace(input_tokens=9, output_tokens=2)))
        FakeOpenAI.instances.append(self)

    def with_options(self, **options):
        self.options = options
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=self.create)),
                               models=SimpleNamespace(list=self.models_list),
                               responses=SimpleNamespace(create=self.responses_create))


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
    assert set(PROVIDERS) == {"openai", "groq", "mistral", "perplexity", "anthropic", "cohere", "together_ai", "gemini",
                              "openrouter"}
    assert PROVIDERS["perplexity"]["base_url"] == "https://api.perplexity.ai/v1"   # Agent-API seit 2026-09-27
    assert PROVIDERS["groq"]["default_model"] == "openai/gpt-oss-120b"         # Llama 3.3 70B bei Groq abgeschaltet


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
    assert call["model"] == "openai/gpt-oss-120b" and call["reasoning_effort"] == "low"
    assert call["messages"][0] == {"role": "system", "content": "sys"}
    assert result["text"] == "Hallo" and result["provider"] == "groq"
    assert result["usage"] == {"input": 11, "output": 3}


def test_perplexity_and_together_and_cohere_use_their_endpoints():
    service = CloudLLMService(settings_with(
        perplexity={"api_key": "pplx-1234567890", "enabled": True},
        together_ai={"api_key": "tg-1234567890", "enabled": True},
        cohere={"api_key": "co-1234567890", "enabled": True},
    ))
    for provider, url in (("perplexity", "https://api.perplexity.ai/v1"), ("together_ai", "https://api.together.xyz/v1"),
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

        def ask(self, system_prompt, messages, task_type="chat", max_tokens=1024, model=None, timeout=None):
            created["model"] = model
            created["timeout"] = timeout
            return "Claude sagt hallo"

        def last_usage(self):
            return {"input": 20, "output": 4}

    monkeypatch.setattr(cloud_llm_service, "LLMService", FakeLLM)
    monkeypatch.setattr(CloudLLMService, "sdk_available", staticmethod(lambda provider: True))
    service = CloudLLMService(settings_with(anthropic={"api_key": "sk-ant-real-12345", "enabled": True}))
    result = service.call_sync("anthropic", None, [{"role": "user", "content": "hi"}])
    assert created["settings"]["anthropic"]["api_key"] == "sk-ant-real-12345"
    assert created["model"] == "claude-sonnet-4-6"
    assert created["timeout"] == 30.0                           # B-c: auch Claude hält die Frist des Providers ein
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
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890"},
                                            together_ai={"api_key": "tg-test-1234567890"}))
    service.call_sync("together_ai", None, [{"role": "user", "content": "hi"}])      # Groq hat seit 22.10. eine Stufe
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


# ----------------------------------------------------------------------
# B-a (2026-09-26) — Modellliste für die Vorschläge im Models-Panel
# ----------------------------------------------------------------------
def test_model_list_comes_from_the_provider_without_non_chat_models():
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True}))
    service._openai_client("gemini", "AIza-test-1234567890").models_list.return_value = [
        SimpleNamespace(id="models/gemini-3.8-flash"), SimpleNamespace(id="models/gemini-3.8-pro"),
        SimpleNamespace(id="models/text-embedding-004"), SimpleNamespace(id="models/imagen-4.0-generate"),
        SimpleNamespace(id="models/gemini-3-pro-image"), SimpleNamespace(id="models/gemini-2.5-flash-native-audio-latest"),
    ]
    result = service.list_models("gemini")
    assert result["ok"] is True and result["models"] == ["gemini-3.8-flash", "gemini-3.8-pro"]
    assert result["configured"] == "gemini-3.8-flash" and result["known"] is True
    assert result["message"] == "2 Modelle verfügbar."
    client = FakeOpenAI.instances[-1]
    assert client.options == {"timeout": 15.0}
    service.list_models("gemini")                                         # zwischengespeichert
    assert client.models_list.call_count == 1


def test_model_list_warns_when_the_configured_model_is_not_offered():
    """Tippfehler oder umbenanntes Modell: der eingetragene Name steht nicht in der Liste."""
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True,
                                                    "default_model": "gemini-2.5-flash"}))
    service._openai_client("gemini", "AIza-test-1234567890").models_list.return_value = [
        SimpleNamespace(id="models/gemini-3.8-flash")]
    result = service.list_models("gemini")
    assert result["ok"] is True and result["known"] is False
    assert "„gemini-2.5-flash“ ist nicht darunter" in result["message"]


def test_model_list_without_key_or_with_a_provider_error_says_why():
    service = CloudLLMService(settings_with(groq={"api_key": "", "enabled": True}))
    result = service.list_models("groq")
    assert result["ok"] is False and result["models"] == [] and "Ohne gespeicherten API-Key" in result["message"]

    class NotFoundError(Exception):
        status_code = 404

    service = CloudLLMService(settings_with(perplexity={"api_key": "pplx-1234567890", "enabled": True}))
    service._openai_client("perplexity", "pplx-1234567890").models_list.side_effect = NotFoundError("404")
    result = service.list_models("perplexity")
    assert result["ok"] is False and "liefert keine Modellliste" in result["message"]

    class AuthenticationError(Exception):
        status_code = 401

    service = CloudLLMService(settings_with(openai={"api_key": "sk-proj-123456789", "enabled": True}))
    service._openai_client("openai", "sk-proj-123456789").models_list.side_effect = AuthenticationError("401")
    assert "API-Key abgelehnt" in service.list_models("openai")["message"]
    assert service.list_models("gibtsnicht")["ok"] is False


def test_model_list_for_mistral_and_claude_uses_their_own_sdk(monkeypatch):
    client = MagicMock()
    client.models.list.return_value = SimpleNamespace(data=[SimpleNamespace(id="mistral-large-latest"),
                                                            SimpleNamespace(id="mistral-embed")])
    monkeypatch.setattr(cloud_llm_service, "_mistral_class", lambda: MagicMock(return_value=client))
    service = CloudLLMService(settings_with(mistral={"api_key": "ms-1234567890", "enabled": True}))
    assert service.list_models("mistral")["models"] == ["mistral-large-latest"]
    assert client.models.list.call_args.kwargs == {"timeout_ms": 15000}

    class FakeLLM:
        def __init__(self, settings, budget_guard=None):
            assert settings["anthropic"]["api_key"] == "sk-ant-real-12345"

        def list_models(self, timeout):
            return ["claude-sonnet-4-6", "claude-opus-4-1"]

    monkeypatch.setattr(cloud_llm_service, "LLMService", FakeLLM)
    monkeypatch.setattr(CloudLLMService, "sdk_available", staticmethod(lambda provider: True))
    service = CloudLLMService(settings_with(anthropic={"api_key": "sk-ant-real-12345", "enabled": True}))
    assert service.list_models("anthropic")["models"] == ["claude-opus-4-1", "claude-sonnet-4-6"]


# ----------------------------------------------------------------------
# B-b (2026-09-26) — Standardmodelle gegen die Anbieter-Doku geprüft
# ----------------------------------------------------------------------
def test_perplexity_uses_the_agent_api_with_a_preset():
    """Die Sonar-Chat-Completions enden am 27.09.2026; sonar-pro entspricht dem Preset "low"."""
    service = CloudLLMService(settings_with(perplexity={"api_key": "pplx-1234567890", "enabled": True}))
    result = service.call_sync("perplexity", None, [{"role": "user", "content": "Was gibt es Neues?"}],
                               system_prompt="Sei knapp.", max_tokens=300, timeout=9)
    client = FakeOpenAI.instances[-1]
    kwargs = client.responses_create.call_args.kwargs
    assert kwargs == {"input": [{"role": "user", "content": "Was gibt es Neues?"}], "max_output_tokens": 300,
                      "instructions": "Sei knapp.", "extra_body": {"preset": "low"}}
    assert client.options == {"timeout": 9.0} and client.create.call_count == 0
    assert result["text"] == "Hallo" and result["usage"] == {"input": 9, "output": 2} and result["model"] == "low"


def test_perplexity_also_takes_a_model_name_and_maps_the_old_sonar_names():
    service = CloudLLMService(settings_with(perplexity={"api_key": "pplx-1234567890", "enabled": True,
                                                        "default_model": "sonar-pro"}))
    assert service.provider_config("perplexity")["default_model"] == "low"
    service.call_sync("perplexity", "perplexity/sonar", [{"role": "user", "content": "hi"}])
    kwargs = FakeOpenAI.instances[-1].responses_create.call_args.kwargs
    assert kwargs["model"] == "perplexity/sonar" and "extra_body" not in kwargs and "instructions" not in kwargs
    service.call_sync("perplexity", "sonar-reasoning-pro", [{"role": "user", "content": "hi"}])
    assert FakeOpenAI.instances[-1].responses_create.call_args.kwargs["extra_body"] == {"preset": "medium"}


def test_retired_defaults_in_settings_are_replaced_by_their_successors():
    service = CloudLLMService(settings_with(
        cohere={"api_key": "co-1234567890", "enabled": True, "default_model": "command-r-plus"},
        together_ai={"api_key": "tg-1234567890", "enabled": True,
                     "default_model": "meta-llama/Meta-Llama-3.1-70B-Instruct-Turbo"},
    ))
    rows = {row["name"]: row["default_model"] for row in service.status()}
    assert rows["cohere"] == "command-a-03-2025"
    assert rows["together_ai"] == "meta-llama/Llama-3.3-70B-Instruct-Turbo"
    service.call_sync("cohere", None, [{"role": "user", "content": "hi"}])
    assert FakeOpenAI.instances[-1].create.call_args.kwargs["model"] == "command-a-03-2025"


def test_openai_gets_max_completion_tokens_the_others_max_tokens():
    """GPT-5/6 (jetzt in der Vorschlagsliste) lehnen max_tokens ab; gpt-4o nimmt beides."""
    service = CloudLLMService(settings_with(openai={"api_key": "sk-proj-123456789", "enabled": True},
                                            groq={"api_key": "gsk-test-123456789", "enabled": True}))
    service.call_sync("openai", "gpt-6-luna", [{"role": "user", "content": "hi"}], max_tokens=100)
    kwargs = FakeOpenAI.instances[-1].create.call_args.kwargs
    assert kwargs["max_completion_tokens"] == 100 and "max_tokens" not in kwargs
    service.call_sync("groq", None, [{"role": "user", "content": "hi"}], max_tokens=100)
    assert FakeOpenAI.instances[-1].create.call_args.kwargs["max_tokens"] == 100


def test_perplexity_model_list_offers_the_presets_too():
    service = CloudLLMService(settings_with(perplexity={"api_key": "pplx-1234567890", "enabled": True}))
    service._openai_client("perplexity", "pplx-1234567890").models_list.return_value = [
        SimpleNamespace(id="perplexity/sonar"), SimpleNamespace(id="openai/gpt-5.5")]
    result = service.list_models("perplexity")
    assert result["known"] is True and "low" in result["models"] and "perplexity/sonar" in result["models"]


# ----------------------------------------------------------------------
# B-e (2026-09-26) — Cloud-Antworten Fragment für Fragment
# ----------------------------------------------------------------------
def _chunk(text=None, usage=None):
    choices = [SimpleNamespace(delta=SimpleNamespace(content=text))] if text is not None else []
    return SimpleNamespace(choices=choices, usage=usage)


def test_openai_compatible_providers_stream_each_fragment_with_token_counts():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    service._openai_client("groq", "gsk-test-123456789").create.return_value = iter([
        _chunk("Hal"), _chunk("lo"), _chunk(""), _chunk(usage=SimpleNamespace(prompt_tokens=12, completion_tokens=2)),
    ])
    chunks = []
    result = service.call_sync("groq", None, [{"role": "user", "content": "hi"}], on_chunk=chunks.append)
    kwargs = FakeOpenAI.instances[-1].create.call_args.kwargs
    assert kwargs["stream"] is True and kwargs["stream_options"] == {"include_usage": True}
    assert chunks == ["Hal", "lo"] and result["text"] == "Hallo" and result["streamed"] is True
    assert result["usage"] == {"input": 12, "output": 2}


def test_without_on_chunk_nothing_changes():
    service = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    result = service.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    assert "stream" not in FakeOpenAI.instances[-1].create.call_args.kwargs and result["streamed"] is False


def test_a_provider_that_cannot_stream_answers_in_one_piece_and_is_remembered():
    class BadRequestError(Exception):
        status_code = 400

    service = CloudLLMService(settings_with(cohere={"api_key": "co-1234567890", "enabled": True}))
    create = service._openai_client("cohere", "co-1234567890").create
    create.side_effect = [BadRequestError("stream_options is not supported"), openai_response("Am Stück")]
    chunks = []
    result = service.call_sync("cohere", None, [{"role": "user", "content": "hi"}], on_chunk=chunks.append)
    assert result["text"] == "Am Stück" and result["streamed"] is False and chunks == []
    assert "stream" not in create.call_args.kwargs
    create.side_effect = None
    create.return_value = openai_response("Wieder")
    service.call_sync("cohere", None, [{"role": "user", "content": "hi"}], on_chunk=chunks.append)
    assert "stream" not in create.call_args.kwargs                      # gemerkt: kein zweiter Fehlversuch


def test_a_stream_that_breaks_off_is_a_provider_error_for_the_router():
    def broken():
        yield _chunk("Hal")
        raise ConnectionError("Verbindung weg")

    service = CloudLLMService(settings_with(openai={"api_key": "sk-proj-123456789", "enabled": True}))
    service._openai_client("openai", "sk-proj-123456789").create.return_value = broken()
    chunks = []
    with pytest.raises(CloudProviderError):
        service.call_sync("openai", None, [{"role": "user", "content": "hi"}], on_chunk=chunks.append)
    assert chunks == ["Hal"]                         # die Blase räumt der Router vor dem nächsten Versuch auf


def test_claude_streams_through_llm_service_but_never_its_apology(monkeypatch):
    class FakeLLM:
        def __init__(self, settings, budget_guard=None):
            self.last_error = None

        def ask(self, system_prompt, messages, task_type="chat", max_tokens=1024, model=None, timeout=None,
                on_chunk=None):
            for part in ("Hal", "lo"):
                on_chunk(part)
            return "Hallo"

        def last_usage(self):
            return {"input": 5, "output": 1}

    monkeypatch.setattr(cloud_llm_service, "LLMService", FakeLLM)
    monkeypatch.setattr(CloudLLMService, "sdk_available", staticmethod(lambda provider: True))
    service = CloudLLMService(settings_with(anthropic={"api_key": "sk-ant-real-12345", "enabled": True}))
    chunks = []
    result = service.call_sync("anthropic", None, [{"role": "user", "content": "hi"}], on_chunk=chunks.append)
    assert chunks == ["Hal", "lo"] and result["streamed"] is True

    FakeLLM.ask = lambda self, *a, on_chunk=None, **k: (on_chunk(FALLBACK_TEXT), FALLBACK_TEXT)[1]
    FakeLLM.__init__ = lambda self, settings, budget_guard=None: setattr(self, "last_error", "connection")
    service = CloudLLMService(settings_with(anthropic={"api_key": "sk-ant-other-12345", "enabled": True}))
    chunks = []
    with pytest.raises(CloudProviderError):
        service.call_sync("anthropic", None, [{"role": "user", "content": "hi"}], on_chunk=chunks.append)
    assert chunks == []


# ----------------------------------------------------------------------
# B-d (2026-09-26) — Kosten aus budget.prices, gleiches Tagesbudget wie Claude
# ----------------------------------------------------------------------
def test_a_priced_provider_logs_its_cost_and_keeps_the_daily_budget(monkeypatch):
    logged = []
    monkeypatch.setattr(cloud_llm_service.token_log, "log_usage", lambda **kw: logged.append(kw))
    guard = MagicMock()
    guard.claude_allowed.return_value = True
    settings = settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True})
    settings["budget"] = {"prices": {"groq": {"input_per_m": 1.0, "output_per_m": 2.0}}}
    service = CloudLLMService(settings, budget_guard=guard)
    FakeOpenAI.instances.clear()
    service._openai_client("groq", "gsk-test-123456789").create.return_value = openai_response(
        prompt_tokens=1_000_000, completion_tokens=500_000)
    service.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    assert logged[-1]["cost_usd"] == pytest.approx(2.0) and logged[-1]["source"] == "cloud-groq"
    guard.check_and_warn.assert_called_once()

    guard.claude_allowed.return_value = False
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    assert "Tagesbudget ist erschöpft" in str(info.value)


def test_without_a_price_the_budget_never_stops_a_provider(monkeypatch):
    logged = []
    monkeypatch.setattr(cloud_llm_service.token_log, "log_usage", lambda **kw: logged.append(kw))
    guard = MagicMock()
    guard.claude_allowed.return_value = False                    # Budget voll — betrifft nur Provider mit Preis
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True}),
                              budget_guard=guard)
    assert service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])["text"] == "Hallo"
    assert logged[-1]["cost_usd"] == 0.0
    guard.check_and_warn.assert_not_called()


# ----------------------------------------------------------------------
# D3 (2026-09-26) — Gemini nur fürs Lernen; Überlast ehrlich benennen
# ----------------------------------------------------------------------
def test_a_provider_can_be_limited_to_the_tasks_that_name_it():
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True,
                                                    "fallback": False},
                                            groq={"api_key": "gsk-test-123456789", "enabled": True}))
    assert service.provider_config("gemini")["fallback"] is False
    assert service.provider_config("groq")["fallback"] is True                  # Standard wie bisher
    rows = {row["name"]: row for row in service.status()}
    assert rows["gemini"]["fallback"] is False and rows["gemini"]["usable"] is True


def test_an_overloaded_provider_is_reported_as_overloaded():
    """Echt gemessen in einer Lern-Session: Gemini 503 "This model is currently experiencing high demand"."""
    class InternalServerError(Exception):
        status_code = 503

    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True}))
    service._openai_client("gemini", "AIza-test-1234567890").create.side_effect = InternalServerError(
        "Error code: 503 - This model is currently experiencing high demand.")
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "unavailable"
    assert str(info.value) == "Google Gemini ist gerade überlastet oder gestört — das geht meist schnell vorbei."


# ----------------------------------------------------------------------
# 4.4 (2026-09-27) — nach einem Tages-429 pausiert Gemini bis zum Reset
# ----------------------------------------------------------------------
class RateLimitError(Exception):
    status_code = 429


DAILY_429 = ("Error code: 429 - [{'error': {'code': 429, 'message': 'You exceeded your current quota. Quota exceeded "
             "for metric: generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 20, model: "
             "gemini-3.8-flash. Please retry in 11.3s.', 'status': 'RESOURCE_EXHAUSTED', 'details': [{'violations': "
             "[{'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier'}]}]}}]")
MINUTE_429 = DAILY_429.replace("PerDay", "PerMinute")


def _gemini_with(side_effect):
    service = CloudLLMService(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True}))
    client = service._openai_client("gemini", "AIza-test-1234567890")
    client.create.side_effect = side_effect
    return service, client


def test_a_daily_quota_429_pauses_that_model_until_the_reset():
    service, client = _gemini_with(RateLimitError(DAILY_429))
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}], task_type="learn")
    assert info.value.kind == "daily_quota" and "Tageskontingent für gemini-3.8-flash" in str(info.value)
    client.create.side_effect = None
    client.create.reset_mock()
    with pytest.raises(CloudProviderError) as info:                            # geht gar nicht erst zu Google
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}], task_type="learn")
    assert info.value.kind == "daily_quota" and client.create.call_count == 0
    assert [c["error_kind"] for c in logged_calls()] == ["daily_quota", "daily_quota"]          # Regel 3
    until = service.quota_paused_until("gemini", "gemini-3.8-flash")
    assert until > datetime.now(timezone.utc) and until.astimezone(ZoneInfo("America/Los_Angeles")).hour == 0
    row = next(r for r in service.status() if r["name"] == "gemini")
    assert row["quota_paused_until"] == f"{until.astimezone():%H:%M}"
    # ein anderes Gemini-Modell hat sein eigenes Tageslimit
    assert service.call_sync("gemini", "gemini-3.8-flash-lite", [{"role": "user", "content": "hi"}])["text"] == "Hallo"


def test_the_pause_ends_at_the_reset_or_when_the_settings_are_saved():
    service, client = _gemini_with(RateLimitError(DAILY_429))
    with pytest.raises(CloudProviderError):
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    client.create.side_effect = None
    service._quota_paused[("gemini", "gemini-3.8-flash")] = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])["text"] == "Hallo"

    client.create.side_effect = RateLimitError(DAILY_429)
    with pytest.raises(CloudProviderError):
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    service.reload(settings_with(gemini={"api_key": "AIza-test-1234567890", "enabled": True}))
    assert service.quota_paused_until("gemini", "gemini-3.8-flash") is None


def test_a_per_minute_429_or_a_provider_without_a_known_reset_does_not_pause():
    service, _ = _gemini_with(RateLimitError(MINUTE_429))
    with pytest.raises(CloudProviderError) as info:
        service.call_sync("gemini", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "rate_limit" and service.quota_paused_until("gemini", "gemini-3.8-flash") is None

    groq = CloudLLMService(settings_with(groq={"api_key": "gsk-test-123456789", "enabled": True}))
    groq._openai_client("groq", "gsk-test-123456789").create.side_effect = RateLimitError(
        "Rate limit reached for model llama-3.3-70b-versatile on tokens per day (TPD)")
    with pytest.raises(CloudProviderError) as info:
        groq.call_sync("groq", None, [{"role": "user", "content": "hi"}])
    assert info.value.kind == "rate_limit" and groq._quota_paused == {}


@pytest.mark.parametrize("now, reset", [
    # 09:00 Uhr deutscher Zeit, im Sommer wie im Winter
    (datetime(2026, 9, 27, 6, 59, tzinfo=timezone.utc), datetime(2026, 9, 27, 7, 0, tzinfo=timezone.utc)),
    (datetime(2026, 9, 27, 7, 0, tzinfo=timezone.utc), datetime(2026, 9, 28, 7, 0, tzinfo=timezone.utc)),
    (datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc), datetime(2026, 12, 2, 8, 0, tzinfo=timezone.utc)),
])
def test_gemini_resets_at_pacific_midnight(now, reset):
    assert cloud_llm_service._next_daily_reset("America/Los_Angeles", now) == reset
    assert reset.astimezone(ZoneInfo("Europe/Berlin")).hour == 9


def test_a_retired_model_name_is_logged_once_not_on_every_turn(caplog):
    """Fähigkeiten-Test 2026-10-28: je Zug sechs gleiche Zeilen für ausgeschaltete Anbieter im Log."""
    from backend.services import cloud_llm_service as cls

    cls._RETIRED_LOGGED.discard(("cohere", "command-r-plus"))
    with caplog.at_level("INFO", logger="trinity.cloud_llm_service"):
        for _ in range(3):
            assert cls.current_model("cohere", "command-r-plus") == "command-a-03-2025"
    assert sum("ist abgeschaltet" in r.getMessage() for r in caplog.records) == 1
