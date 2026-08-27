"""
LLMService — einziger Zugangspunkt zu Claude.
Architektur-Regel 1: Kein Agent ruft Anthropic direkt auf, nur ueber diesen Service.
Architektur-Regel 4: Try/Except mit Fallback, kein Absturz durch API-Ausfall.
Architektur-Regel 5: API-Key nur aus config/settings.json.
"""
import json
import time
from pathlib import Path
from typing import Optional

import anthropic

from .config import load_settings, get_root_dir
from .logger import get_logger

logger = get_logger("llm_service")

TOKENS_LOG_PATH = get_root_dir() / "logs" / "tokens.json"


class LLMService:
    def __init__(self):
        settings = load_settings()
        anthropic_cfg = settings["anthropic"]
        self._api_key = anthropic_cfg["api_key"]
        self._model = anthropic_cfg.get("model_code", "claude-sonnet-4-6")
        self._client = anthropic.Anthropic(api_key=self._api_key)

    def ask(
        self,
        prompt: str,
        system: Optional[str] = None,
        max_tokens: int = 1024,
        model: Optional[str] = None,
    ) -> str:
        """Sendet einen Prompt an Claude. Gibt bei Fehler eine sichere Fallback-Antwort zurueck."""
        use_model = model or self._model
        try:
            kwargs = {
                "model": use_model,
                "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": prompt}],
            }
            if system:
                kwargs["system"] = system

            response = self._client.messages.create(**kwargs)
            text = "".join(
                block.text for block in response.content if block.type == "text"
            )
            self._log_tokens(use_model, response.usage.input_tokens, response.usage.output_tokens)
            return text
        except anthropic.APIError as e:
            logger.error(f"Anthropic API-Fehler: {e}")
            return "Entschuldige, ich habe gerade keine Verbindung zu Claude. Versuch es gleich nochmal."
        except Exception as e:
            logger.error(f"Unerwarteter Fehler in LLMService.ask: {e}")
            return "Da ist etwas schiefgelaufen bei der Verarbeitung deiner Anfrage."

    def _log_tokens(self, model: str, input_tokens: int, output_tokens: int):
        try:
            TOKENS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "timestamp": time.time(),
                "model": model,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
            }
            entries = []
            if TOKENS_LOG_PATH.exists():
                try:
                    entries = json.loads(TOKENS_LOG_PATH.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, ValueError):
                    entries = []
            entries.append(entry)
            TOKENS_LOG_PATH.write_text(
                json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:
            logger.warning(f"Konnte Token-Log nicht schreiben: {e}")


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.llm_service
    svc = LLMService()
    antwort = svc.ask("Antworte mit genau einem Wort: Verstanden?", max_tokens=20)
    print("Claude antwortet:", antwort)
