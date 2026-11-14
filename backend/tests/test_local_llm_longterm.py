"""LocalLLMService-Ergänzungen vom 2026-09-25: IPv4-Loopback statt "localhost"
(2 s pro Verbindung real gemessen), JSON-Schema-Ausgabe, logprobs, geladene Modelle."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from backend.services.local_llm_service import CHAT_STOP_SEQUENCES, LocalLLMError, LocalLLMService, prefer_ipv4_loopback
from backend.services.vision_service import VisionService


@pytest.mark.parametrize("url, expected", [
    ("http://localhost:11434", "http://127.0.0.1:11434"),
    ("HTTP://LOCALHOST:11434/", "HTTP://127.0.0.1:11434/"),
    ("http://localhost", "http://127.0.0.1"),
    ("http://localhost.example.com:11434", "http://localhost.example.com:11434"),
    ("http://192.168.1.20:11434", "http://192.168.1.20:11434"),
    ("http://[::1]:11434", "http://[::1]:11434"),
])
def test_prefer_ipv4_loopback(url, expected):
    assert prefer_ipv4_loopback(url) == expected


def test_services_use_the_ipv4_loopback():
    assert LocalLLMService({"local_llm": {"base_url": "http://localhost:11434"}}).base_url == "http://127.0.0.1:11434"
    assert LocalLLMService({}).base_url == "http://127.0.0.1:11434"
    assert VisionService({}, None).base_url == "http://127.0.0.1:11434"


def ok_response(payload):
    response = MagicMock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def test_response_format_and_options_are_sent_only_when_given():
    svc = LocalLLMService({"local_llm": {"timeout_seconds": 5}})
    reply = {"message": {"content": '{"a": 1}'}, "prompt_eval_count": 3, "eval_count": 2}
    with patch("backend.services.local_llm_service.requests.post", return_value=ok_response(reply)) as post, \
         patch.object(svc, "_guard_before_load"):
        svc.ask("qwen2.5:14b", "sys", [{"role": "user", "content": "x"}], response_format={"type": "object"},
                options={"temperature": 0})
        sent = post.call_args.kwargs["json"]
        assert sent["format"] == {"type": "object"} and sent["options"] == {"num_ctx": 16384, "use_mmap": False, "temperature": 0}
        svc.ask("qwen2.5:14b", "sys", [{"role": "user", "content": "x"}])
        assert "format" not in post.call_args.kwargs["json"]
        # immer derselbe Kontext; Freitext (ohne Schema) endet seit 2026-10-27 an den Rollen-Markern
        assert post.call_args.kwargs["json"]["options"] == {"num_ctx": 16384, "use_mmap": False,
                                                            "stop": list(CHAT_STOP_SEQUENCES)}


def test_first_token_distribution_returns_sorted_logprobs():
    svc = LocalLLMService({})
    payload = {"message": {"content": "A"}, "prompt_eval_count": 50, "eval_count": 1,
               "logprobs": [{"token": "A", "logprob": -0.2,
                             "top_logprobs": [{"token": "B", "logprob": -1.6}, {"token": "A", "logprob": -0.2}]}]}
    with patch("backend.services.local_llm_service.requests.post", return_value=ok_response(payload)) as post, \
         patch.object(svc, "_guard_before_load"):
        dist = svc.first_token_distribution("qwen2.5:14b", "sys", [{"role": "user", "content": "?"}], top_k=50, timeout=7)
    assert dist == [("A", -0.2), ("B", -1.6)]
    sent = post.call_args.kwargs["json"]
    assert sent["logprobs"] is True and sent["top_logprobs"] == 20 and sent["options"] == {"num_ctx": 16384, "use_mmap": False, "num_predict": 1, "temperature": 0}
    assert post.call_args.kwargs["timeout"] == 7
    assert svc.last_usage() == {"input": 50, "output": 1}


def test_first_token_distribution_errors():
    svc = LocalLLMService({})
    with patch.object(svc, "_guard_before_load"):
        with patch("backend.services.local_llm_service.requests.post",
                   return_value=ok_response({"message": {"content": "A"}})):
            with pytest.raises(LocalLLMError):                       # altes Ollama ohne logprobs
                svc.first_token_distribution("m", "s", [])
        with patch("backend.services.local_llm_service.requests.post", side_effect=requests.ConnectionError("weg")):
            with pytest.raises(LocalLLMError) as info:
                svc.first_token_distribution("m", "s", [])
            assert info.value.kind == "unreachable"
    with pytest.raises(LocalLLMError):
        LocalLLMService({"local_llm": {"enabled": False}}).first_token_distribution("m", "s", [])


def test_loaded_models_and_is_model_loaded():
    svc = LocalLLMService({})
    with patch("backend.services.local_llm_service.requests.get",
               return_value=MagicMock(ok=True, json=lambda: {"models": [{"name": "qwen2.5:14b"}]})):
        assert svc.loaded_models() == ["qwen2.5:14b"]
        assert svc.is_model_loaded("qwen2.5:14b") is True and svc.is_model_loaded("llava") is False
    with patch("backend.services.local_llm_service.requests.get", side_effect=requests.ConnectionError()):
        assert svc.loaded_models() == [] and svc.is_model_loaded("x") is None
    assert LocalLLMService({"local_llm": {"enabled": False}}).is_model_loaded("x") is False


def test_num_ctx_is_configurable_and_zero_means_ollama_default():
    """Testkampagne 2026-09-25: ohne num_ctx belegte deepseek-r1:14b 35,9 GB (volle 131k-Kontextlänge)."""
    reply = {"message": {"content": "ok"}}
    stop = list(CHAT_STOP_SEQUENCES)
    for settings, expected in (({"local_llm": {"num_ctx": 8192}}, {"num_ctx": 8192, "use_mmap": False, "stop": stop}),
                              ({"local_llm": {"num_ctx": 0}}, {"use_mmap": False, "stop": stop})):    # 0: kein num_ctx
        svc = LocalLLMService(settings)
        with patch("backend.services.local_llm_service.requests.post", return_value=ok_response(reply)) as post,              patch.object(svc, "_guard_before_load"):
            svc.ask("m", "s", [{"role": "user", "content": "x"}])
        assert post.call_args.kwargs["json"].get("options") == expected


def test_warm_up_uses_the_same_num_ctx_so_ollama_does_not_reload():
    svc = LocalLLMService({})
    with patch("backend.services.local_llm_service.requests.post", return_value=MagicMock(ok=True)) as post,          patch.object(svc, "ensure_memory_for"):
        assert svc.warm_up("qwen2.5:14b") is True
    assert post.call_args.kwargs["json"] == {"model": "qwen2.5:14b", "keep_alive": "30m", "options": {"num_ctx": 16384, "use_mmap": False}}
