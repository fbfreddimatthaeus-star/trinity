"""
LLMService — einziger Zugangspunkt zu Claude.
Architektur-Regel 1: Kein Agent ruft Anthropic direkt auf, nur ueber diesen Service.
Architektur-Regel 4: Try/Except mit Fallback, kein Absturz durch API-Ausfall.
Architektur-Regel 5: API-Key nur aus config/settings.json.
"""
import base64
from typing import Optional

import anthropic

from .config import load_settings
from .logger import get_logger
from . import token_log

logger = get_logger("llm_service")

# Grobe EUR-Naeherung fuer die Kosten-/Ersparnis-Schaetzung (Claude Sonnet Preisklasse,
# Stand der Implementierung) — keine exakte Abrechnung, nur fuer den woechentlichen
# Kosten-Report gedacht. In config/settings.json unter cost_report.pricing_eur_per_million
# konfigurierbar, falls sich die Preise aendern.
DEFAULT_PRICE_INPUT_PER_MILLION = 2.70
DEFAULT_PRICE_OUTPUT_PER_MILLION = 13.50


class LLMService:
    def __init__(self):
        settings = load_settings()
        anthropic_cfg = settings["anthropic"]
        self._api_key = anthropic_cfg["api_key"]
        self._model = anthropic_cfg.get("model_code", "claude-sonnet-4-6")
        self._client = anthropic.Anthropic(api_key=self._api_key)

        pricing = settings.get("cost_report", {}).get("pricing_eur_per_million", {})
        self._price_input = pricing.get("claude_input", DEFAULT_PRICE_INPUT_PER_MILLION)
        self._price_output = pricing.get("claude_output", DEFAULT_PRICE_OUTPUT_PER_MILLION)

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

    def ask_vision(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        system: Optional[str] = None,
        max_tokens: int = 800,
        model: Optional[str] = None,
    ) -> str:
        """Wie ask(), aber mit einem Bild als zusaetzlichem Content-Block
        (Anthropic Vision). Nur ueber Claude Sonnet — lokale Ollama-Modelle
        im ModelRouter koennen kein Vision, deshalb bewusst ein direkter
        LLMService-Zugriff statt ueber den Router (Architektur-Regel 1 bleibt
        gewahrt: immer noch ausschliesslich ueber diesen Service, nie ein
        direkter Anthropic-Call im Agenten-Code)."""
        use_model = model or self._model
        try:
            b64_data = base64.b64encode(image_bytes).decode("utf-8")
            kwargs = {
                "model": use_model,
                "max_tokens": max_tokens,
                "messages": [{
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": mime_type, "data": b64_data},
                        },
                        {"type": "text", "text": prompt},
                    ],
                }],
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
            logger.error(f"Anthropic Vision API-Fehler: {e}")
            return "Entschuldige, ich konnte das Bild gerade nicht analysieren — keine Verbindung zu Claude."
        except Exception as e:
            logger.error(f"Unerwarteter Fehler in LLMService.ask_vision: {e}")
            return "Da ist etwas beim Analysieren des Bildes schiefgelaufen."

    def _log_tokens(self, model: str, input_tokens: int, output_tokens: int):
        cost_eur = (
            input_tokens / 1_000_000 * self._price_input
            + output_tokens / 1_000_000 * self._price_output
        )
        token_log.log_usage("claude", model, input_tokens, output_tokens, cost_eur)


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.llm_service
    svc = LLMService()
    antwort = svc.ask("Antworte mit genau einem Wort: Verstanden?", max_tokens=20)
    print("Claude antwortet:", antwort)
