"""
LocalLLMService — Zugangspunkt zum lokalen Ollama-Modell (DeepSeek-R1-Distill-Qwen-14B,
Fallback Qwen 2.5 14B), laeuft komplett auf der AMD RX 6800 XT via Ollamas eingebauter
ROCm-Unterstuetzung (kein separates ROCm/HIP-SDK-Setup noetig).

Wird NIE direkt von Agenten aufgerufen — nur ueber ModelRouter (siehe model_router.py),
der bei Fehlern/Eskalation auf LLMService (Claude) ausweicht.
Architektur-Regel 5: Basis-URL/Modellnamen nur aus config/settings.json.
"""
from typing import Optional

import requests

from .config import load_settings
from .logger import get_logger
from . import token_log

logger = get_logger("local_llm_service")

DEFAULT_TIMEOUT = 40  # Sekunden. DeepSeek-R1 "denkt" bei praktisch jeder Frage
# 150-200+ Tokens lang, bevor die Antwort kommt (Modell-Eigenschaft, kein Bug) —
# selbst triviale Fragen brauchen auf GPU oft 15-20s. Das Timeout wirkt trotzdem
# als impliziter Schwierigkeitsgrad-Trigger fuer den ModelRouter: haengt sich
# das Modell an etwas wirklich Schwerem fest, eskaliert es automatisch an
# Claude — ohne dass wir das Modell explizit nach seiner eigenen
# Schwierigkeitseinschaetzung fragen muessen (das kostet selbst wieder Denkzeit,
# siehe model_router.py Docstring). Qwen 2.5 14B (kein Reasoning-Modell, sobald
# fertig geladen als model_default nutzbar) wird fuer Alltagsfragen deutlich
# schneller sein.
THINKING_HEADROOM = 300  # zusaetzliche Tokens fuer DeepSeek-R1s <think>-Block
MAX_NUM_PREDICT = 2048  # Obergrenze, damit ein Aufruf nie unbegrenzt weiterlaeuft


class LocalLLMError(Exception):
    """Lokales Modell nicht erreichbar oder Anfrage fehlgeschlagen — Router entscheidet ueber Fallback."""


class LocalLLMService:
    def __init__(self):
        settings = load_settings()
        cfg = settings.get("local_llm", {})
        self._enabled = bool(cfg.get("enabled", False))
        self._base_url = cfg.get("base_url", "http://localhost:11434").rstrip("/")
        self._model_default = cfg.get("model_default", "deepseek-r1:14b")
        self._model_fallback = cfg.get("model_fallback", "qwen2.5:14b")

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def base_url(self) -> str:
        """Fuer graph_state_service.py (Builder-Modus) — der /api/tags-Check
        fuer die lokalen Modell-Nodes braucht die Ollama-Basis-URL, ohne auf
        _base_url direkt zugreifen zu muessen."""
        return self._base_url

    def is_reachable(self) -> bool:
        try:
            resp = requests.get(f"{self._base_url}/api/tags", timeout=5)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    def ask(
        self, prompt: str, system: Optional[str] = None, max_tokens: int = 1024,
        model: Optional[str] = None, provider: str = "local",
    ) -> str:
        """Fragt das lokale Modell. Wirft LocalLLMError bei jedem Fehlschlag —
        bewusst KEIN String-Fallback hier, das entscheidet ausschliesslich ModelRouter.
        `provider` steuert nur die Beschriftung im Token-Log (z.B. 'ollama-coder'
        fuer das Coding-Modell) — der Fallback bei Fehlern laeuft immer ueber
        model_fallback (provider dann wieder 'local')."""
        use_model = model or self._model_default
        try:
            return self._chat(use_model, prompt, system, max_tokens, provider)
        except LocalLLMError as e:
            if use_model == self._model_fallback:
                raise
            logger.warning(f"'{use_model}' fehlgeschlagen ({e}), versuche Fallback '{self._model_fallback}'.")
            return self._chat(self._model_fallback, prompt, system, max_tokens, "local")

    def _chat(self, model: str, prompt: str, system: Optional[str], max_tokens: int, provider: str = "local") -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        # DeepSeek-R1 ist ein Reasoning-Modell: bevor der eigentliche Antworttext
        # (message.content) kommt, erzeugt es erst einen internen <think>-Block
        # (message.thinking). "think": false wird vom Chat-Template dieses Modells
        # nicht zuverlaessig respektiert (getestet), daher stattdessen genug
        # num_predict-Spielraum fuer die Denkphase ZUSAETZLICH zum gewuenschten
        # Antwortbudget einplanen — sonst bricht die Generierung waehrend des
        # Denkens ab und message.content bleibt leer.
        effective_predict = min(max_tokens + THINKING_HEADROOM, MAX_NUM_PREDICT)

        try:
            resp = requests.post(
                f"{self._base_url}/api/chat",
                json={
                    "model": model,
                    "messages": messages,
                    "stream": False,
                    "options": {"num_predict": effective_predict},
                    # Haelt das Modell laenger im VRAM (Ollama entlaedt sonst nach 5 Min
                    # Inaktivitaet -> naechster Aufruf braucht dann wieder ~20-30s zum
                    # Neuladen). 30 Minuten deckt normale Gespraechspausen ab.
                    "keep_alive": "30m",
                },
                timeout=DEFAULT_TIMEOUT,
            )
        except requests.RequestException as e:
            raise LocalLLMError(f"Ollama nicht erreichbar unter {self._base_url}: {e}") from e

        if resp.status_code != 200:
            raise LocalLLMError(f"Ollama HTTP {resp.status_code}: {resp.text[:200]}")

        try:
            data = resp.json()
            text = data["message"]["content"]
        except (ValueError, KeyError) as e:
            raise LocalLLMError(f"Unerwartete Ollama-Antwort: {e}") from e

        if not text or not text.strip():
            raise LocalLLMError("Lokales Modell gab eine leere Antwort zurueck.")

        # Ollama liefert echte Token-Counts mit — mitloggen (cost_eur=0, aber die
        # Volumen fliessen in den woechentlichen Kosten-Report ein, um zu zeigen
        # wie viel durch lokales Routing eingespart wurde).
        token_log.log_usage(
            provider, model,
            data.get("prompt_eval_count", 0), data.get("eval_count", 0),
            cost_eur=0.0,
        )
        return text.strip()


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.local_llm_service
    svc = LocalLLMService()
    print(f"local_llm.enabled = {svc.enabled}")
    print(f"Ollama erreichbar: {svc.is_reachable()}")
    if svc.is_reachable():
        antwort = svc.ask("Antworte mit genau einem Wort: Verstanden?", max_tokens=50)
        print("Lokales Modell antwortet:", antwort)
    else:
        print("Ollama laeuft nicht / ist nicht installiert — Test uebersprungen.")
