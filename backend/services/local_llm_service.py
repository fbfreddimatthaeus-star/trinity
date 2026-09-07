"""
LocalLLMService — Wrapper um Ollama (Qwen 2.5 14B / DeepSeek-R1 14B /
qwen2.5-coder:14b). Wird ausschließlich vom ModelRouter aufgerufen.

Kein Absturz bei Ollama-Fehlern/Timeout (Regel 4) — wirft eine eigene
`LocalLLMError`, die der ModelRouter abfängt um auf die nächste Stufe der
Fallback-Kette zu eskalieren.
"""
from __future__ import annotations

import logging

import requests

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.local_llm_service")


class LocalLLMError(Exception):
    pass


class LocalLLMService:
    def __init__(self, settings: dict):
        self.base_url = cfg_get(settings, "local_llm.base_url", "http://localhost:11434")
        self.enabled = cfg_get(settings, "local_llm.enabled", True)
        self.timeout = cfg_get(settings, "local_llm.timeout_seconds", 40)

    def is_reachable(self) -> bool:
        if not self.enabled:
            return False
        try:
            r = requests.get(f"{self.base_url}/api/tags", timeout=3)
            return r.ok
        except requests.RequestException:
            return False

    def ask(self, model: str, system_prompt: str, messages: list[dict]) -> str:
        if not self.enabled:
            raise LocalLLMError("local_llm.enabled=false")

        prompt_messages = [{"role": "system", "content": system_prompt}] + messages
        try:
            r = requests.post(
                f"{self.base_url}/api/chat",
                json={"model": model, "messages": prompt_messages, "stream": False},
                timeout=self.timeout,
            )
            r.raise_for_status()
            data = r.json()
            text = data.get("message", {}).get("content", "").strip()
            if not text:
                raise LocalLLMError(f"Leere Antwort von Ollama-Modell {model}")
            return text
        except requests.RequestException as exc:
            raise LocalLLMError(f"Ollama-Fehler ({model}): {exc}") from exc
