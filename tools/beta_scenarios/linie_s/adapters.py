"""Modell-Adapter für den Runner — dieselbe Schnittstelle wie ModelRouter.ask(), damit CodeGenService
unverändert mit jedem Kandidaten läuft. Nur das gewählte Modell wird gefragt (kein Rückfall auf andere),
sonst mäße die Zahl nicht dieses Modell.

OllamaAdapter     lokales Modell über LocalLLMService (RAM-Schutz, use_mmap wie im Betrieb)
OpenRouterAdapter nur Modell-IDs mit ":free", über CloudLLMService (Provider "openrouter", also auch durch
                  die Schleusen-Schnittstelle), mit Limiter. Ein 402 oder das Tageslimit setzt `aborted` —
                  CodeGenService fängt jede Ausnahme ab, deshalb prüft der Runner die Markierung selbst.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from .limiter import DailyLimitReached, PaymentRequired, RateLimiter

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"
_CODER_HINTS = ("coder", "code", "devstral", "codestral", "laguna", "swe")
_PARAMS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*b\b", re.IGNORECASE)


def _token_entries() -> list[dict]:
    from backend.services import token_log

    return token_log._load_entries()


class _Counting:
    def __init__(self):
        self.requests = self.input_tokens = self.output_tokens = self.errors = 0

    def stats(self) -> dict:
        return {"requests": self.requests, "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "errors": self.errors}


class OllamaAdapter(_Counting):
    def __init__(self, model: str, settings: dict | None = None, timeout: float = 240, local=None):
        super().__init__()
        from backend.services.local_llm_service import LocalLLMService

        cfg = dict(settings or {})
        local_cfg = dict(cfg.get("local_llm", {}))
        local_cfg["base_url"] = "http://127.0.0.1:11434"     # localhost kostet hier 2 s je Verbindung
        cfg["local_llm"] = local_cfg
        self.model, self.timeout = model, timeout
        self.local = local or LocalLLMService(cfg)
        self.last_text = ""

    def ask(self, system_prompt, messages, task_type="code", response_format=None, **_kwargs) -> dict:
        before = len(_token_entries())
        self.requests += 1
        # 2026-11-07 (Erweiterungs-Aufgaben, B.12): JSON-Schema wie im echten Router; CodeGen (S1) gibt keins mit
        extra = {"response_format": response_format} if response_format is not None else {}
        try:
            text = self.local.ask(self.model, system_prompt, messages, task_type=task_type, timeout=self.timeout, **extra)
        except Exception as exc:  # noqa: BLE001 — wie der Router: kein Absturz, "fallback" statt Text
            self.errors += 1
            return {"text": "", "source": "fallback", "error": str(exc)}
        for entry in _token_entries()[before:]:
            if str(entry.get("source", "")).startswith("ollama-"):
                self.input_tokens += int(entry.get("input_tokens") or 0)
                self.output_tokens += int(entry.get("output_tokens") or 0)
        self.last_text = text
        return {"text": text, "source": f"ollama-{self.model}"}

    def meta(self) -> dict:
        import requests

        info: dict[str, Any] = {"provider": "ollama", "model": self.model,
                                "date": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        try:
            info["ollama_version"] = requests.get("http://127.0.0.1:11434/api/version", timeout=5).json().get("version")
            shown = requests.post("http://127.0.0.1:11434/api/show", json={"model": self.model}, timeout=10).json()
            info["digest"] = (shown.get("details") or {}).get("quantization_level")
            params = shown.get("parameters") or ""
            match = re.search(r"^temperature\s+([\d.]+)", params, re.MULTILINE)
            info["temperature"] = float(match.group(1)) if match else "Ollama-Standard (nicht gesetzt)"
        except Exception as exc:  # noqa: BLE001 — Metadaten sind nice-to-have
            info["meta_error"] = str(exc)[:200]
        return info


class OpenRouterAdapter(_Counting):
    # 2026-10-22 (echt gemessen): Laguna S 2.1 und North Mini Code sind Denk-Modelle — für eine kleine Aufgabe
    # 3.000–9.400 Zeichen Überlegung vor dem Code. Mit 4.096 Tokens endeten 3 bzw. 11 Antworten leer (Budget
    # im Nachdenken verbraucht) und galten fälschlich als Anbieter-Ausfall. Free kostet nichts: großzügig.
    def __init__(self, model: str, cloud, limiter: RateLimiter, timeout: float = 420, max_tokens: int = 16384):
        super().__init__()
        if not model.endswith(":free"):
            raise ValueError(f"OpenRouter nur mit :free-Modellen (Zieldatei S1.7) — nicht {model!r}")
        self.model, self.cloud, self.limiter = model, cloud, limiter
        self.timeout, self.max_tokens = timeout, max_tokens
        self.aborted: str | None = None
        self.last_text = ""

    def ask(self, system_prompt, messages, task_type="code", **_kwargs) -> dict:
        from backend.services.cloud_llm_service import CloudProviderError

        if self.aborted:
            return {"text": "", "source": "fallback", "error": self.aborted}
        for attempt in (1, 2):
            try:
                self.limiter.acquire()
            except DailyLimitReached as exc:
                self.aborted = str(exc)
                return {"text": "", "source": "fallback", "error": self.aborted}
            self.requests += 1
            try:
                result = self.cloud.call_sync("openrouter", self.model, messages, system_prompt, self.max_tokens,
                                              self.timeout, task_type)
            except CloudProviderError as exc:
                self.errors += 1
                if exc.kind == "payment_required":
                    try:
                        RateLimiter.on_402(str(exc))
                    except PaymentRequired as stop:
                        self.aborted = str(stop)
                    return {"text": "", "source": "fallback", "error": self.aborted}
                if exc.kind == "rate_limit" and attempt == 1:
                    self.limiter.on_429()
                    continue                     # genau ein weiterer Versuch nach der Pause
                return {"text": "", "source": "fallback", "error": str(exc)}
            usage = result.get("usage") or {}
            self.input_tokens += int(usage.get("input") or 0)
            self.output_tokens += int(usage.get("output") or 0)
            self.last_text = result["text"]
            return {"text": result["text"], "source": "cloud-openrouter"}
        return {"text": "", "source": "fallback", "error": "Rate-Limit"}

    def meta(self) -> dict:
        return {"provider": "openrouter", "model": self.model, "temperature": "Anbieter-Standard (nicht gesetzt)",
                "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "requests_left_today": self.limiter.remaining_today()}


class GatedAdapter:
    """Stellvertreter-Messung für S1.6 "Antwortqualität voll gegen gekürzt": jedes Payload läuft durch die
    Datenschleuse, als ginge es hinaus — beantwortet vom (lokalen) Kandidaten, die Antwort wird zurückübersetzt.
    Liegt die S1-Quote dann deutlich unter der ohne Schleuse, kostet die Schleuse Qualität."""

    def __init__(self, inner, data_gate):
        self.inner, self.gate = inner, data_gate
        self.redactions: dict[str, int] = {}
        self.blocked = 0

    @property
    def last_text(self) -> str:
        return getattr(self.inner, "last_text", "")

    def ask(self, system_prompt, messages, task_type="code", **kwargs) -> dict:
        from backend.services.data_gate import GateBlocked

        try:
            passed = self.gate.apply("benchmark", getattr(self.inner, "model", ""), task_type, messages, system_prompt)
        except GateBlocked as exc:
            self.blocked += 1
            return {"text": "", "source": "fallback", "error": str(exc)}
        for kind, count in passed.redactions.items():
            self.redactions[kind] = self.redactions.get(kind, 0) + count
        result = dict(self.inner.ask(passed.system_prompt, passed.messages, task_type=task_type, **kwargs))
        result["text"] = passed.restore(result.get("text") or "")
        return result

    def stats(self) -> dict:
        return self.inner.stats()

    def meta(self) -> dict:
        return {**self.inner.meta(), "data_gate": "an (Stellvertreter-Messung)"}


def parameters_b(model: dict) -> float | None:
    """Größe in Milliarden Parametern aus ID/Name ("qwen3-coder-480b-a35b" -> 480). None = unbekannt."""
    found = [float(m) for m in _PARAMS_RE.findall(f"{model.get('id', '')} {model.get('name', '')}")]
    return max(found) if found else None


def free_models(fetch=None) -> list[dict]:
    """Die aktuell gelisteten :free-Modelle (Liste rotiert — nie feste Namen). Öffentliche Liste, ohne Key;
    es geht nichts außer der Anfrage selbst hinaus."""
    if fetch is None:
        import requests

        def fetch():
            response = requests.get(OPENROUTER_MODELS_URL, timeout=20)
            response.raise_for_status()
            return response.json()
    data = fetch()
    models = []
    for item in data.get("data", []):
        model_id = str(item.get("id", ""))
        if not model_id.endswith(":free"):
            continue
        models.append({"id": model_id, "name": item.get("name", ""), "context_length": item.get("context_length"),
                       "parameters_b": parameters_b(item),
                       "coder": any(h in f"{model_id} {item.get('name', '')}".lower() for h in _CODER_HINTS)})
    return sorted(models, key=lambda m: m["id"])


def big_free_coders(models: list[dict], min_b: float = 30) -> list[dict]:
    """Coder ab `min_b` — und Coder ohne Größe im Namen (z.B. poolside/laguna-s-2.1, der Code-Spezialist der
    Ziel-Architektur): lieber einmal zu viel nennen als den wichtigsten Kandidaten aussortieren."""
    return [m for m in models if m["coder"] and (m["parameters_b"] is None or m["parameters_b"] >= min_b)]


def big_free_generalists(models: list[dict], min_b: float = 30) -> list[dict]:
    return [m for m in models if not m["coder"] and (m["parameters_b"] or 0) >= min_b]
