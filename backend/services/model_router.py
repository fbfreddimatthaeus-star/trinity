"""
ModelRouter — entscheidet pro Anfrage: lokales Modell (Standard) oder Claude
(Eskalation fuer Aufgaben, die das lokale Modell selbst nicht zuverlaessig
schafft). Hat dieselbe Signatur wie LLMService.ask(), ist also ueberall dort
ein Drop-in-Ersatz, wo bisher eine LLMService-Instanz als `llm` durchgereicht
wurde (MemoryService, SelfOptimizeService, EmailAgent, BriefingAgent, Orchestrator).

Architektur-Regel 1 bleibt gewahrt: Claude wird intern weiterhin ausschliesslich
ueber LLMService angesprochen, nie direkt.
"""
from typing import Optional

from .llm_service import LLMService
from .local_llm_service import LocalLLMService, LocalLLMError
from .logger import get_logger

logger = get_logger("model_router")

ESCALATE_MARKER = "ESCALATE"

ESCALATION_INSTRUCTION = (
    "\n\nWICHTIG: Falls diese Aufgabe fuer dich zu schwer ist — z.B. tiefe Recherche, "
    "praeziser/komplexer Code, mehrstufige Entscheidungen, oder du dir inhaltlich "
    f"unsicher bist — antworte AUSSCHLIESSLICH mit dem einen Wort: {ESCALATE_MARKER}"
)


class ModelRouter:
    def __init__(self, local_llm: LocalLLMService, claude_llm: LLMService):
        self.local = local_llm
        self.claude = claude_llm

    def ask(
        self, prompt: str, system: Optional[str] = None, max_tokens: int = 1024,
        model: Optional[str] = None,
    ) -> str:
        if not self.local.enabled:
            return self.claude.ask(prompt, system=system, max_tokens=max_tokens, model=model)

        local_system = (system or "") + ESCALATION_INSTRUCTION
        try:
            text = self.local.ask(prompt, system=local_system, max_tokens=max_tokens)
        except LocalLLMError as e:
            logger.warning(f"Lokales Modell nicht erreichbar ({e}) — eskaliere an Claude.")
            return self.claude.ask(prompt, system=system, max_tokens=max_tokens, model=model)

        if text.strip().upper().startswith(ESCALATE_MARKER):
            logger.info("Lokales Modell hat eskaliert — Claude uebernimmt.")
            return self.claude.ask(prompt, system=system, max_tokens=max_tokens, model=model)

        logger.info("Lokal beantwortet (kein Claude-Aufruf noetig).")
        return text


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.model_router
    router = ModelRouter(LocalLLMService(), LLMService())

    print("=== Einfacher Prompt (sollte lokal beantwortet werden, falls Ollama laeuft) ===")
    print(router.ask("Antworte mit genau einem Wort: Verstanden?", max_tokens=50))

    print("\n=== Komplexer Prompt (Kandidat fuer Eskalation an Claude) ===")
    print(router.ask(
        "Implementiere einen iterativen Quicksort in Rust mit ausfuehrlicher Erklaerung "
        "der Pivot-Wahl-Strategien und Worst-Case-Analyse.",
        max_tokens=800,
    ))
