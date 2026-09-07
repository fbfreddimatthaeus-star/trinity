"""
LLMService — der EINZIGE Ort im Projekt, der Claude direkt aufruft
(Architektur-Regel 1). Agenten/Orchestrator dürfen nie selbst `anthropic`
importieren.

Kein Absturz bei API-Fehlern (Regel 4) — `ask()` gibt bei jedem Fehler einen
freundlichen Fallback-Satz zurück statt eine Exception zu werfen, damit der
Aufrufer (z.B. ModelRouter, Voice Loop) nie crasht.
"""
from __future__ import annotations

import logging

from backend.services import token_log
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.llm_service")

FALLBACK_TEXT = "Entschuldige, ich habe gerade keine Verbindung zu Claude."


class LLMService:
    def __init__(self, settings: dict, budget_guard=None):
        self.api_key = cfg_get(settings, "anthropic.api_key", "")
        self.model = cfg_get(settings, "anthropic.model", "claude-sonnet-4-6")
        self.budget_guard = budget_guard
        self._client = None
        self._configured = bool(self.api_key) and not self.api_key.startswith("sk-ant-DEIN")

        if self._configured:
            try:
                import anthropic

                self._client = anthropic.Anthropic(api_key=self.api_key)
            except ImportError:
                logger.error("anthropic-Paket nicht installiert — Claude-Pfad deaktiviert")
                self._configured = False
            except Exception as exc:  # noqa: BLE001
                logger.error("Anthropic-Client konnte nicht initialisiert werden: %s", exc)
                self._configured = False
        else:
            logger.warning(
                "Kein echter Anthropic-Key in config/settings.json — "
                "Claude-Pfad läuft im Fallback-Modus"
            )

    @property
    def configured(self) -> bool:
        return self._configured and self._client is not None

    def ask(
        self,
        system_prompt: str,
        messages: list[dict],
        task_type: str = "chat",
        max_tokens: int = 1024,
    ) -> str:
        if not self.configured:
            return FALLBACK_TEXT

        if self.budget_guard is not None and not self.budget_guard.claude_allowed():
            logger.info("Tagesbudget erschöpft — keine Claude-Eskalation mehr heute")
            return FALLBACK_TEXT

        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=messages,
            )
            text = "".join(
                block.text for block in response.content if getattr(block, "type", "") == "text"
            )
            token_log.log_usage(
                model=self.model,
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                task_type=task_type,
                source="claude",
            )
            if self.budget_guard is not None:
                self.budget_guard.check_and_warn()
            return text.strip() or FALLBACK_TEXT
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
            logger.error("Anthropic API-Fehler: %s", exc)
            return FALLBACK_TEXT
