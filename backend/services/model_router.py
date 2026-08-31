"""
ModelRouter — entscheidet pro Anfrage: lokales Modell (Standard) oder Claude
(Eskalation fuer Aufgaben, die das lokale Modell selbst nicht zuverlaessig
schafft). Hat dieselbe Signatur wie LLMService.ask(), ist also ueberall dort
ein Drop-in-Ersatz, wo bisher eine LLMService-Instanz als `llm` durchgereicht
wurde (MemoryService, SelfOptimizeService, EmailAgent, BriefingAgent, Orchestrator).

task_type="code": nutzt statt des Standard-Modells das spezialisierte
Coding-Modell (config.local_llm.coder_model, z.B. qwen2.5-coder:14b), falls
konfiguriert. Faellt wie gewohnt auf Claude zurueck wenn das lokale Modell
scheitert. Token-Log unterscheidet Coder-Calls mit provider="ollama-coder".

Architektur-Regel 1 bleibt gewahrt: Claude wird intern weiterhin ausschliesslich
ueber LLMService angesprochen, nie direkt.

Entscheidung/Abweichung: Eskalation laeuft NICHT (mehr) ueber eine explizite
"schaetz selbst ein ob du das schaffst"-Anweisung im System-Prompt. Getestet:
genau diese Meta-Anweisung liess DeepSeek-R1 bei JEDER Anfrage laenger
nachdenken (teils >60s, sogar bei trivialen Fragen) — das Gegenteil vom Ziel
"schnell fuer Alltag". Stattdessen: Eskalation rein ueber Fehler/Timeout.
LocalLLMService's Timeout wirkt damit als impliziter Schwierigkeitsgrad-Trigger:
haengt sich das Modell an einer schweren Aufgabe fest, eskaliert der Timeout
automatisch an Claude — ohne den Kostenaufschlag der Selbsteinschaetzung bei
jeder einzelnen (meist einfachen) Anfrage.
"""
from typing import Optional

from .llm_service import LLMService
from .local_llm_service import LocalLLMService, LocalLLMError
from .logger import get_logger
from .graph_state_service import log_event

logger = get_logger("model_router")


BUDGET_EXHAUSTED_MESSAGE = (
    "Mein Tages-Kostenlimit fuer Claude ist erreicht. Ich kann das gerade nicht "
    "beantworten — versuch es morgen wieder, oder frag es etwas einfacher, "
    "dann schaffe ich es vielleicht lokal."
)


class ModelRouter:
    def __init__(
        self, local_llm: LocalLLMService, claude_llm: LLMService,
        budget_guard=None, coder_model: Optional[str] = None,
    ):
        self.local = local_llm
        self.claude = claude_llm
        self.budget_guard = budget_guard  # optional: siehe budget_guard.py
        # Spezialisiertes lokales Modell fuer task_type="code" (z.B. "qwen2.5-coder:14b").
        # None/leer -> Code-Anfragen laufen ueber das normale Standard-Modell.
        self.coder_model = coder_model or None

    def _ask_claude(self, prompt: str, system: Optional[str], max_tokens: int, model: Optional[str]) -> str:
        if self.budget_guard and not self.budget_guard.check_claude_allowed():
            return BUDGET_EXHAUSTED_MESSAGE
        return self.claude.ask(prompt, system=system, max_tokens=max_tokens, model=model)

    def ask(
        self, prompt: str, system: Optional[str] = None, max_tokens: int = 1024,
        model: Optional[str] = None, task_type: Optional[str] = None,
    ) -> str:
        if not self.local.enabled:
            return self._ask_claude(prompt, system, max_tokens, model)

        target_model = model
        provider = "local"
        if task_type == "code" and self.coder_model:
            target_model = self.coder_model
            provider = "ollama-coder"

        try:
            text = self.local.ask(
                prompt, system=system, max_tokens=max_tokens,
                model=target_model, provider=provider,
            )
        except LocalLLMError as e:
            logger.warning(f"Lokales Modell nicht erreichbar/zu langsam ({e}) — eskaliere an Claude.")
            log_event("model_router", "Eskalation an Claude (lokal fehlgeschlagen)")
            return self._ask_claude(prompt, system, max_tokens, model)

        logger.info(f"Lokal beantwortet ({target_model or 'Standard-Modell'}, kein Claude-Aufruf noetig).")
        return text


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.model_router
    from .config import load_settings

    coder_model = load_settings().get("local_llm", {}).get("coder_model")
    router = ModelRouter(LocalLLMService(), LLMService(), coder_model=coder_model)

    print("=== Einfacher Prompt (sollte lokal beantwortet werden, falls Ollama laeuft) ===")
    print(router.ask("Antworte mit genau einem Wort: Verstanden?", max_tokens=50))

    print("\n=== Komplexer Prompt (Kandidat fuer Timeout-Eskalation an Claude) ===")
    print(router.ask(
        "Implementiere einen iterativen Quicksort in Rust mit ausfuehrlicher Erklaerung "
        "der Pivot-Wahl-Strategien und Worst-Case-Analyse.",
        max_tokens=800,
    ))

    print("\n=== Code-Task (task_type='code', sollte Coder-Modell nutzen falls konfiguriert) ===")
    print(router.ask(
        "Schreibe eine Python-Funktion, die prueft ob eine Zahl eine Primzahl ist.",
        max_tokens=400, task_type="code",
    ))
