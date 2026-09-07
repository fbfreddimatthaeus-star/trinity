"""
ModelRouter — zentrale Routing-Logik (siehe CLAUDE.md "ModelRouter"):

    task_type = code       -> qwen2.5-coder:14b (Ollama)
    task_type = andere     -> Qwen 2.5 14B (Ollama, primär)
    Ollama Fehler/Timeout  -> DeepSeek-R1-Distill-Qwen-14B (Ollama, Fallback 1)
    Alle lokalen Fehler    -> Claude Sonnet via API (letzter Fallback)
    Budget erschöpft       -> keine Claude-Eskalation mehr heute (lokal weiter)

Jeder Agent/Orchestrator ruft ausschließlich `ModelRouter.ask()` auf — nie
direkt LLMService oder LocalLLMService (Regel 1).
"""
from __future__ import annotations

import logging

from backend.services.config import get as cfg_get
from backend.services.llm_service import LLMService, FALLBACK_TEXT
from backend.services.local_llm_service import LocalLLMError, LocalLLMService

logger = logging.getLogger("trinity.model_router")


class ModelRouter:
    def __init__(self, settings: dict, llm_service: LLMService, local_llm_service: LocalLLMService):
        self.llm = llm_service
        self.local = local_llm_service
        self.primary_model = cfg_get(settings, "local_llm.primary_model", "qwen2.5:14b")
        self.fallback_model = cfg_get(settings, "local_llm.fallback_model", "deepseek-r1:14b")
        self.code_model = cfg_get(settings, "local_llm.code_model", "qwen2.5-coder:14b")

    def ask(self, system_prompt: str, messages: list[dict], task_type: str = "chat") -> dict:
        """
        Gibt {'text': str, 'source': 'ollama-<model>' | 'claude' | 'fallback'} zurück.
        Wirft NIE eine Exception (Regel 4) — jede Stufe fängt ihre eigenen Fehler.
        """
        model = self.code_model if task_type == "code" else self.primary_model

        # Stufe 1: primäres lokales Modell
        try:
            text = self.local.ask(model, system_prompt, messages)
            return {"text": text, "source": f"ollama-{model}"}
        except LocalLLMError as exc:
            logger.warning("Primäres lokales Modell fehlgeschlagen (%s) — Fallback 1", exc)

        # Stufe 2: DeepSeek-R1 Fallback (nur wenn nicht ohnehin schon das Primärmodell war)
        if self.fallback_model != model:
            try:
                text = self.local.ask(self.fallback_model, system_prompt, messages)
                return {"text": text, "source": f"ollama-{self.fallback_model}"}
            except LocalLLMError as exc:
                logger.warning("Lokaler Fallback fehlgeschlagen (%s) — letzter Fallback: Claude", exc)
        else:
            logger.warning("Primär- und Fallback-Modell identisch — direkt zu Claude")

        # Stufe 3: Claude Sonnet via API (LLMService prüft Budget selbst)
        text = self.llm.ask(system_prompt, messages, task_type=task_type)
        source = "claude" if text != FALLBACK_TEXT else "fallback"
        return {"text": text, "source": source}
