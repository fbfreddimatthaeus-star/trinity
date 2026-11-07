"""
CloudLLMService — Cloud-LLM-Provider neben Ollama (Nutzer-Auftrag 2026-09-23,
Aufgabe 2 "API-Keys für alle populären Cloud-Provider konfigurierbar").

Provider (Konfiguration: `api_providers.<name>` in settings.json, Regel 5 —
Keys NUR von dort, nie hartkodiert):

    openai / groq / together_ai / cohere  -> openai-SDK (Groq/Together/Cohere/
    / gemini                                 Gemini über ihre OpenAI-kompatiblen
                                             Endpunkte, base_url-Override)
    perplexity                            -> openai-SDK, Responses-API (Agent-API,
                                             https://api.perplexity.ai/v1; die Sonar-
                                             Chat-Completions enden am 27.09.2026)
    mistral                               -> mistralai-SDK
    anthropic                             -> LLMService (Regel 1: Claude wird
                                             AUSSCHLIESSLICH über LLMService
                                             aufgerufen — hier nur eine eigene
                                             LLMService-Instanz mit dem Provider-Key)

Aufrufer: ModelRouter (routing_mode local_first/cloud_first/hybrid, siehe
model_router.py), der Test-Knopf im Models-Panel (TrinityCore, WS
`provider_test`). Agenten rufen diesen Service nie direkt auf — sie gehen wie
bisher über ModelRouter.ask() (Regel 1 sinngemäß).

Fehler (fehlender Key, deaktiviert, SDK fehlt, 401, Rate-Limit, Timeout, ...)
kommen als CloudProviderError mit `kind` und einer Meldung, die sagt, was zu
tun ist. Der ModelRouter fängt sie ab und macht mit der nächsten Stufe weiter
(Regel 4). Jeder Aufruf (Erfolg oder Fehler) landet als `cloud_call`-Eintrag
in logs/interactions.json (Regel 3), Token-Zahlen zusätzlich in
logs/tokens.json. Bekannte Grenze: BudgetGuard kennt nur Claude-Preise — die
anderen Provider werden mit Kosten 0 protokolliert (Preise je Modell sind
nicht hinterlegt), ihre Tokens sind aber vollständig sichtbar. B-d (2026-09-26):
Preise je Provider/Modell lassen sich unter budget.prices eintragen (Standard
leer) — dann kostet der Aufruf im Log, zählt ins Tagesbudget und stoppt, wenn
es erschöpft ist.
"""
from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from datetime import datetime, time as dt_time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backend.services import self_optimize, token_log
from backend.services.config import get as cfg_get
from backend.services.data_gate import DataGate, GateBlocked, GatePass
from backend.services.llm_service import FALLBACK_TEXT, LLMService, is_placeholder_key

logger = logging.getLogger("trinity.cloud_llm_service")

# Standardmodelle hier sind nur der Rückfall, falls api_providers.<name>.default_model
# leer ist — settings.json gewinnt immer (außer bei abgeschalteten Namen, siehe RETIRED_MODELS).
# B-b (2026-09-26) gegen die offiziellen Modelllisten geprüft: OpenAI gpt-4o (weiter verfügbar),
# Groq llama-3.3-70b-versatile (Produktion), Mistral mistral-large-latest (Alias auf Large 3),
# Anthropic claude-sonnet-4-6 (aktiv, frühestens 17.02.2027 abgeschaltet) bleiben; Cohere,
# Together und Perplexity hatten abgeschaltete bzw. auslaufende Standards.
PROVIDERS: dict[str, dict[str, Any]] = {
    # max_completion_tokens: OpenAIs Nachfolger von max_tokens — die GPT-5/6-Modelle aus der
    # Vorschlagsliste lehnen max_tokens ab, gpt-4o nimmt beides.
    "openai": {"label": "OpenAI", "sdk": "openai", "base_url": None, "default_model": "gpt-4o",
               "token_param": "max_completion_tokens"},
    "groq": {
        # 2026-10-22: Groq bietet Llama 3.3 70B und Mixtral nicht mehr an (HTTP 404 „model_not_found“, Modellliste
        # des echten Keys) — Nutzer-Entscheidung: openai/gpt-oss-120b, ein Denk-Modell, mit niedriger Denk-Stufe
        # für schnelle Antworten (Ziel-Architektur Rolle 5, Eil- und Sprachantworten).
        "label": "Groq", "sdk": "openai", "base_url": "https://api.groq.com/openai/v1",
        "default_model": "openai/gpt-oss-120b", "reasoning_effort": "low",
    },
    "mistral": {"label": "Mistral", "sdk": "mistral", "base_url": None, "default_model": "mistral-large-latest"},
    "perplexity": {
        # Sonar-Chat-Completions enden am 27.09.2026 (sonar-pro/sonar-reasoning-pro ersatzlos). Nachfolger:
        # Agent-API im Format der OpenAI-Responses-API; "Modell" ist ein Preset (fast/low/medium/high/
        # xhigh, "low" = bisher sonar-pro) oder ein Modellname wie "perplexity/sonar".
        "label": "Perplexity", "sdk": "openai", "api": "responses", "base_url": "https://api.perplexity.ai/v1",
        "default_model": "low", "presets": ("fast", "low", "medium", "high", "xhigh"),
    },
    "anthropic": {"label": "Anthropic", "sdk": "anthropic", "base_url": None, "default_model": "claude-sonnet-4-6"},
    "cohere": {
        # Cohere bietet einen OpenAI-kompatiblen Endpunkt — kein eigenes SDK nötig.
        "label": "Cohere", "sdk": "openai", "base_url": "https://api.cohere.ai/compatibility/v1",
        "default_model": "command-a-03-2025",
    },
    "together_ai": {
        "label": "Together AI", "sdk": "openai", "base_url": "https://api.together.xyz/v1",
        "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    },
    "gemini": {
        # Google Gemini über seinen OpenAI-kompatiblen Endpunkt (Nutzer-Auftrag
        # 2026-09-23) — kein zusätzliches google-SDK nötig. Achtung: ein
        # ungültiger Key kommt dort als HTTP 400, nicht 401 (siehe _classify_sdk_error).
        # 2026-09-26: gemini-2.5-flash ist für neue Nutzer abgeschaltet (HTTP 404), Google
        # empfiehlt gemini-3.8-flash. Die 3.x-Modelle denken vor der Antwort und verbrauchen
        # dabei max_tokens — real gemessen: ohne reasoning_effort lieferte der Test (16 Tokens)
        # eine LEERE Antwort, mit "low" sofort "OK" ("minimal" lehnt das Modell ab).
        "label": "Google Gemini", "sdk": "openai", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "default_model": "gemini-3.8-flash", "reasoning_effort": "low",
        # 4.4 (2026-09-27): das Gratis-Kontingent ist ein Tageslimit je Modell (gemini-3.8-flash: 20),
        # Google setzt es um Mitternacht Pazifikzeit zurück (= 9:00 Uhr deutscher Zeit).
        "daily_quota_reset_tz": "America/Los_Angeles",
    },
    "openrouter": {
        # Linie S (2026-10-21, Zieldatei S1.7): Bündler für die Free-Spezialisten der Ziel-Architektur.
        # Nur Modell-IDs mit ":free" (free_only) und ohne festen Standard — die Free-Liste rotiert
        # (tools/beta_scenarios/linie_s/adapters.free_models). Bewusst NICHT in DEFAULT_PRIORITY: kein
        # allgemeiner Cloud-Rückfall; Gespräche gehen nie dorthin (S1.6), nur Selbstentwicklung und
        # Recherche, und nur durch die Datenschleuse.
        "label": "OpenRouter", "sdk": "openai", "base_url": "https://openrouter.ai/api/v1",
        "default_model": "", "free_only": True,
    },
}

# Abgeschaltete Modellnamen -> Nachfolger (B-b, 2026-09-26, laut Anbieter-Doku). Greift auch für
# Namen, die schon in settings.json stehen: ein abgeschaltetes Modell antwortet ohnehin nie mehr.
RETIRED_MODELS: dict[str, dict[str, str]] = {
    # 2026-10-22: bei Groq nicht mehr angeboten; Ersatz laut Nutzer-Entscheidung (nicht laut Groq)
    "groq": {"llama-3.3-70b-versatile": "openai/gpt-oss-120b", "mixtral-8x7b-32768": "openai/gpt-oss-120b"},
    "cohere": {"command-r-plus": "command-a-03-2025", "command-r-plus-04-2024": "command-a-03-2025"},
    "together_ai": {"meta-llama/Meta-Llama-3.1-70B-Instruct-Turbo": "meta-llama/Llama-3.3-70B-Instruct-Turbo"},
    "perplexity": {"sonar": "fast", "sonar-pro": "low", "sonar-reasoning-pro": "medium", "sonar-deep-research": "high"},
}


# Fähigkeiten-Test 2026-10-28: je Zug sechs gleiche Zeilen für ausgeschaltete Anbieter — einmal je Lauf reicht
_RETIRED_LOGGED: set[tuple[str, str]] = set()


def current_model(provider: str, name: str) -> str:
    replacement = RETIRED_MODELS.get(provider, {}).get(name)
    if replacement:
        if (provider, name) not in _RETIRED_LOGGED:
            _RETIRED_LOGGED.add((provider, name))
            logger.info("%s: Modell %s ist abgeschaltet — nutze %s", provider, name, replacement)
        return replacement
    return name


# ----------------------------------------------------------------------
# Linie S, S1.6 — Datenschleuse: die SCHNITTSTELLE (2026-10-21). Jeder Aufruf an ein externes Modell
# passiert outbound_gate(): CloudLLMService.call_sync für alle Anbieter außer Claude, LLMService.ask für
# Claude (auch Claude über CloudLLMService läuft dort durch — so wird nichts doppelt gesehen). In Phase 1
# ist sie bewusst DURCHLÄSSIG; die Schleuse selbst (feste Regeln, Erlaubnisliste je Aufgabentyp, Kürzen
# per Jev, Pseudonymisierung, Anfrage-Log) baut Linie S Phase 2 genau hier ein.
# OUTBOUND_OBSERVERS: nur für Benchmark/Lecktest — sieht exakt das Payload, das hinausginge.
# ----------------------------------------------------------------------
OUTBOUND_OBSERVERS: list = []


def outbound_gate(provider: str, model: str, task_type: str, messages: list[dict],
                  system_prompt: str | None, data_gate: DataGate | None = None) -> GatePass:
    """Linie S Phase 2 (2026-10-22): die Datenschleuse (data_gate.py) bereinigt, pseudonymisiert oder blockt
    (GateBlocked). Die Beobachter sehen genau das, was das Gerät verlassen würde. Ohne `data_gate` (nur Tests/
    Werkzeuge) geht alles unverändert durch."""
    passed = data_gate.apply(provider, model, task_type, messages, system_prompt) if data_gate is not None \
        else GatePass(list(messages), system_prompt, "ohne Schleuse")
    payload = {"provider": provider, "model": model, "task_type": task_type, "system": passed.system_prompt,
               "messages": passed.messages}
    for observer in list(OUTBOUND_OBSERVERS):
        try:
            observer(payload)
        except Exception as exc:  # noqa: BLE001 — ein Beobachter darf nie einen Aufruf kippen
            logger.debug("Schleusen-Beobachter fehlgeschlagen: %s", exc)
    return passed


# Reihenfolge, in der der Router aktivierte Provider versucht, wenn für einen
# task_type kein eigener Provider festgelegt ist (überschreibbar über
# cloud_routing.priority). Schnelle/günstige Anbieter zuerst.
DEFAULT_PRIORITY = ["groq", "openai", "gemini", "mistral", "together_ai", "perplexity", "cohere", "anthropic"]

# Manche Anbieter (real geprüft: Gemini) melden einen falschen Key als HTTP 400
# statt 401 — erkannt am Meldungstext, sonst hieße es fälschlich "Modellname?".
_AUTH_HINTS = ("api key not valid", "valid api key", "api_key_invalid", "invalid api key", "incorrect api key")

DEFAULT_TIMEOUT_SECONDS = 30.0
TEST_PROMPT = "Antworte nur mit dem Wort: OK"
# B-a (2026-09-26): Modellliste je Provider für die Vorschläge im Models-Panel — gegen Tippfehler
# und umbenannte Modelle. Kein Beweis, dass ein Modell antwortet: real geprüft listet Gemini
# gemini-2.5-flash weiter, obwohl es neuen Nutzern HTTP 404 liefert — dafür bleibt der Test-Knopf.
# Modelle, die Trinity nicht zum Chatten nutzen kann (Embedding, Bild, Audio, Musik), fallen heraus.
MODEL_LIST_CACHE_SECONDS = 600.0
_NON_CHAT_HINTS = ("embed", "whisper", "tts", "dall-e", "moderation", "transcribe", "rerank", "imagen", "veo",
                   "aqa", "image", "native-audio", "-live", "lyria")

_PIP_HINT = {"openai": "pip install openai", "mistral": "pip install mistralai"}

# Real gesehen (D3, 2026-09-26): Geminis 429 nennt das Tageslimit als
# "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"; ein Minutenlimit heißt "...PerMinute...".
_DAILY_QUOTA_HINTS = ("perday", "per day")


def _is_daily_quota(detail: str) -> bool:
    lowered = (detail or "").lower()
    return any(hint in lowered for hint in _DAILY_QUOTA_HINTS)


def _next_daily_reset(tz_name: str, now: datetime | None = None) -> datetime:
    """Nächste Mitternacht in der Zeitzone des Anbieters, als UTC. Ohne Zeitzonen-Daten: UTC-8
    (Pazifik-Winterzeit) — schlimmstenfalls eine Stunde zu spät, nie zu früh."""
    try:
        zone = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone(timedelta(hours=-8))
    local = (now or datetime.now(timezone.utc)).astimezone(zone)
    reset = datetime.combine(local.date() + timedelta(days=1), dt_time(0), tzinfo=zone)
    return reset.astimezone(timezone.utc)


class CloudProviderError(Exception):
    """`kind`: unknown_provider | no_key | disabled | sdk_missing | auth |
    rate_limit | daily_quota | unavailable | connection | timeout | bad_request | empty | error |
    payment_required (HTTP 402) | not_free (Modell ohne ":free" bei einem free_only-Provider) |
    blocked (Datenschleuse: Gespräch ohne Erlaubnis)"""

    def __init__(self, message: str, kind: str = "error", provider: str = ""):
        super().__init__(message)
        self.kind = kind
        self.provider = provider


def _key_hint(key: str) -> str:
    """"…a1b2" — genug, um zwei Keys auseinanderzuhalten, nie der Key selbst."""
    key = (key or "").strip()
    return f"…{key[-4:]}" if len(key) >= 12 else ""


def _classify_sdk_error(exc: Exception) -> str:
    """OpenAI- und Mistral-SDK-Fehler -> kind, ohne die SDK-Typen zu importieren
    (beide Pakete sind optional, Regel 10)."""
    name = type(exc).__name__
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if name in ("AuthenticationError", "PermissionDeniedError") or status in (401, 403):
        return "auth"
    if any(hint in str(exc).lower() for hint in _AUTH_HINTS):
        return "auth"
    if name == "PaymentRequiredError" or status == 402:
        return "payment_required"    # Linie S: kein Guthaben/Free-Zugang mehr — der Benchmark bricht sofort ab
    if name == "RateLimitError" or status == 429:
        return "rate_limit"
    if name in ("APITimeoutError", "TimeoutException", "ReadTimeout") or "timeout" in name.lower():
        return "timeout"
    if name in ("APIConnectionError", "ConnectError", "ConnectionError"):
        return "connection"
    # D3 (2026-09-26, echt gemessen): Gemini meldet Überlast als 503 "high demand" — vorher
    # nur "Aufruf fehlgeschlagen". 5xx = Störung beim Anbieter, kein Fehler bei uns.
    if name in ("InternalServerError", "ServiceUnavailableError") or status in (500, 502, 503, 504, 529):
        return "unavailable"
    if name in ("BadRequestError", "NotFoundError", "UnprocessableEntityError") or status in (400, 404, 422):
        return "bad_request"
    return "error"


_SUGGESTED_MODEL = re.compile(r"(?i)\buse\s+(?:models/)?([a-z0-9][\w.\-]*[a-z0-9])")
_THINKING_HINTS = ("thinking", "reasoning")


def _suggested_model(detail: str) -> str | None:
    """Ersatzmodell aus einer "Modell abgeschaltet"-Meldung (Gemini, 2026-09-26: "... is no longer
    available ... Please update your code to use models/gemini-3.8-flash ...")."""
    lowered = (detail or "").lower()
    if "no longer available" not in lowered and "deprecated" not in lowered and "not found" not in lowered:
        return None
    match = _SUGGESTED_MODEL.search(detail)
    return match.group(1) if match else None


def _error_message(provider: str, kind: str, detail: str = "", model: str = "", suggestion: str | None = None) -> str:
    label = PROVIDERS.get(provider, {}).get("label", provider)
    if kind == "bad_request" and suggestion:
        return (f"{label}: das Modell {model or '?'} gibt es nicht mehr — {label} empfiehlt {suggestion}. "
                "Im Models-Panel unter „Modell“ eintragen und speichern.")
    messages = {
        "auth": f"{label} hat den API-Key abgelehnt — bitte im Models-Panel prüfen.",
        "rate_limit": f"{label}: Anfragelimit erreicht — kurz warten oder anderen Provider nutzen.",
        "unavailable": f"{label} ist gerade überlastet oder gestört — das geht meist schnell vorbei.",
        "timeout": f"{label} hat nicht rechtzeitig geantwortet.",
        "connection": f"{label} ist nicht erreichbar (Internetverbindung?).",
        "bad_request": f"{label} hat die Anfrage abgelehnt — stimmt der Modellname?",
        "empty": f"{label} hat eine leere Antwort geliefert.",
        "payment_required": f"{label} verlangt eine Zahlung (HTTP 402) — kein Guthaben oder kein Free-Zugang.",
        "blocked": f"{label}: die Datenschleuse lässt Gespräche nicht hinaus — Trinity antwortet lokal.",
    }
    text = messages.get(kind, f"{label}-Aufruf fehlgeschlagen.")
    return f"{text} ({detail})" if detail and kind in ("bad_request", "error") else text


def _message_text(content: Any) -> str:
    """OpenAI liefert einen String; Mistral (v2) teils eine Liste von Chunks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for chunk in content:
            text = getattr(chunk, "text", None)
            if text is None and isinstance(chunk, dict):
                text = chunk.get("text")
            if isinstance(text, str):
                parts.append(text)
        return "".join(parts)
    return ""


class CloudLLMService:
    def __init__(self, settings: dict, budget_guard=None):
        self.budget_guard = budget_guard
        self._lock = threading.Lock()
        self._tls = threading.local()
        self._clients: dict[tuple, Any] = {}
        self._claude_clients: dict[tuple, LLMService] = {}
        self._effort_unsupported: set[tuple[str, str]] = set()   # (provider, model) ohne reasoning_effort
        self._stream_unsupported: set[tuple[str, str]] = set()   # (provider, model) ohne Streaming
        self._model_lists: dict[tuple[str, str], tuple[float, list[str]]] = {}
        self._quota_paused: dict[tuple[str, str], datetime] = {}   # (provider, model) -> Reset (UTC)
        self._gate_shortener = None                                   # Jev-Kürzer, setzt TrinityCore
        self.reload(settings)

    def set_gate_shortener(self, shortener) -> None:
        """Lokales Modell, das Recherche-Anfragen vor dem Versand kürzt (data_gate.local_query_shortener)."""
        self._gate_shortener = shortener
        self.data_gate.shortener = shortener

    # ------------------------------------------------------------------
    # Konfiguration
    # ------------------------------------------------------------------
    def reload(self, settings: dict) -> None:
        """Nach dem Speichern im Models-Panel (settings.json schreibt Electron
        per IPC) ruft TrinityCore das mit den frisch gelesenen Settings auf —
        neue Keys gelten ohne Backend-Neustart."""
        with self._lock:
            self._settings = settings
            self.data_gate = DataGate(settings, shortener=getattr(self, "_gate_shortener", None))
            configured = cfg_get(settings, "api_providers", {}) or {}
            self._config = configured if isinstance(configured, dict) else {}
            self.timeout = float(cfg_get(settings, "cloud_routing.timeout_seconds", DEFAULT_TIMEOUT_SECONDS) or DEFAULT_TIMEOUT_SECONDS)
            priority = cfg_get(settings, "cloud_routing.priority", None)
            if not isinstance(priority, list) or not priority:
                priority = DEFAULT_PRIORITY
            known = [p for p in priority if p in PROVIDERS]
            self.priority = known + [p for p in DEFAULT_PRIORITY if p not in known]
            self._clients.clear()
            self._claude_clients.clear()
            self._model_lists.clear()
            # Wer im Models-Panel speichert (neuer Key, bezahlter Tarif), soll es sofort wieder
            # versuchen können — schlimmstenfalls kostet das eine weitere 429-Antwort.
            self._quota_paused.clear()

    # ------------------------------------------------------------------
    # Tageskontingent (4.4, 2026-09-27)
    # ------------------------------------------------------------------
    def quota_paused_until(self, provider: str, model: str) -> datetime | None:
        """Reset-Zeitpunkt (UTC), solange das Tageskontingent dieses Modells aufgebraucht ist."""
        with self._lock:
            until = self._quota_paused.get((provider, model))
            if until is not None and datetime.now(timezone.utc) >= until:
                del self._quota_paused[(provider, model)]
                until = None
        return until

    def _pause_for_daily_quota(self, provider: str, model: str, detail: str) -> datetime | None:
        tz_name = PROVIDERS.get(provider, {}).get("daily_quota_reset_tz")
        if not tz_name or not _is_daily_quota(detail):
            return None
        until = _next_daily_reset(tz_name)
        with self._lock:
            self._quota_paused[(provider, model)] = until
        logger.warning("%s: Tageskontingent für %s aufgebraucht — pausiert bis %s", provider, model,
                       until.astimezone().strftime("%d.%m. %H:%M"))
        return until

    def _paused_label(self, provider: str, model: str) -> str | None:
        until = self.quota_paused_until(provider, model)
        return f"{until.astimezone():%H:%M}" if until is not None else None

    @staticmethod
    def _quota_message(provider: str, model: str, until: datetime) -> str:
        label = PROVIDERS.get(provider, {}).get("label", provider)
        return (f"{label}: das Tageskontingent für {model} ist aufgebraucht — bis {until.astimezone():%H:%M} Uhr "
                "geht keine Anfrage mehr dorthin, Trinity antwortet lokal.")

    def provider_config(self, provider: str) -> dict[str, Any]:
        if provider not in PROVIDERS:
            raise CloudProviderError(
                f"Unbekannter Provider '{provider}'. Bekannt sind: {', '.join(PROVIDERS)}.",
                kind="unknown_provider", provider=provider,
            )
        raw = self._config.get(provider)
        raw = raw if isinstance(raw, dict) else {}
        default_model = str(raw.get("default_model") or "").strip() or PROVIDERS[provider]["default_model"]
        default_model = current_model(provider, default_model)
        # Eigener Eintrag gewinnt, auch leer ("" = ohne reasoning_effort).
        effort = raw["reasoning_effort"] if "reasoning_effort" in raw else PROVIDERS[provider].get("reasoning_effort", "")
        # Zieldatei 1.1 (Security-Review 2026-11-07): Betriebsmodell „Lokal“ schaltet jeden Anbieter ab — auch wenn ein
        # Schalter im Models-Panel ihn später wieder einschaltet; zurück geht es nur über eine neue Wahl im Setup
        strict_local = cfg_get(getattr(self, "_settings", {}) or {}, "setup.operating_mode") == "local"
        return {
            "api_key": str(raw.get("api_key") or "").strip(),
            "enabled": bool(raw.get("enabled", False)) and not strict_local,
            "local_mode": strict_local,
            "default_model": default_model,
            "reasoning_effort": str(effort or "").strip(),
            # D3 (2026-09-26): false = dieser Provider springt NIE als allgemeiner Cloud-Rückfall
            # ein, nur dort, wo ein llm_routing-Eintrag ihn ausdrücklich nennt (z.B. nur fürs Lernen).
            "fallback": raw.get("fallback", True) is not False,
        }

    def _resolve_key(self, provider: str, config: dict) -> str:
        key = config["api_key"]
        if provider == "anthropic" and is_placeholder_key(key):
            # Gleicher Key wie der klassische Claude-Pfad, falls nur dort eingetragen.
            legacy = str(cfg_get(self._settings, "anthropic.api_key", "") or "")
            return "" if is_placeholder_key(legacy) else legacy.strip()
        return key

    @staticmethod
    def sdk_available(provider: str) -> bool:
        sdk = PROVIDERS.get(provider, {}).get("sdk")
        try:
            if sdk == "openai":
                import openai  # noqa: F401
            elif sdk == "mistral":
                _mistral_class()
            elif sdk == "anthropic":
                import anthropic  # noqa: F401
            else:
                return False
            return True
        except ImportError:
            return False

    def is_usable(self, provider: str) -> bool:
        """Aktiviert UND Key hinterlegt UND SDK installiert — nur dann nimmt der
        Router den Provider in seine Kette auf."""
        try:
            config = self.provider_config(provider)
        except CloudProviderError:
            return False
        return config["enabled"] and bool(self._resolve_key(provider, config)) and self.sdk_available(provider)

    def usable_providers(self) -> list[str]:
        return [p for p in self.priority if self.is_usable(p)]

    def status(self) -> list[dict[str, Any]]:
        """Für das Models-Panel — enthält NIE einen Key, nur ob einer gesetzt ist."""
        rows = []
        for name in PROVIDERS:
            config = self.provider_config(name)
            own_key = config["api_key"]
            key = self._resolve_key(name, config)
            rows.append({
                "name": name,
                "label": PROVIDERS[name]["label"],
                "enabled": config["enabled"],
                "local_mode": config["local_mode"],
                "key_set": bool(key),
                "key_hint": _key_hint(own_key),
                "key_from_legacy": bool(key) and not own_key,
                "default_model": config["default_model"],
                "sdk_available": self.sdk_available(name),
                "usable": config["enabled"] and bool(key) and self.sdk_available(name),
                "fallback": config["fallback"],
                "quota_paused_until": self._paused_label(name, config["default_model"]),
            })
        return rows

    # ------------------------------------------------------------------
    # Aufrufe
    # ------------------------------------------------------------------
    def last_usage(self) -> dict | None:
        """{"input", "output", "provider", "model"} des letzten erfolgreichen
        Aufrufs IM AUFRUFENDEN THREAD (wie LLMService.last_usage())."""
        usage = getattr(self._tls, "usage", None)
        return dict(usage) if usage else None

    async def call(
        self,
        provider: str,
        model: str | None,
        messages: list[dict],
        system_prompt: str | None = None,
        max_tokens: int = 1024,
        timeout: float | None = None,
        task_type: str = "chat",
    ) -> dict[str, Any]:
        """Async-Schnittstelle (Auftrag). Die SDK-Aufrufe selbst sind blockierend
        und laufen deshalb in einem Worker-Thread — der Event-Loop (Voice Loop,
        WebSocket) stockt nie."""
        return await asyncio.to_thread(
            self.call_sync, provider, model, messages, system_prompt, max_tokens, timeout, task_type,
        )

    def call_sync(
        self,
        provider: str,
        model: str | None,
        messages: list[dict],
        system_prompt: str | None = None,
        max_tokens: int = 1024,
        timeout: float | None = None,
        task_type: str = "chat",
        on_chunk=None,
    ) -> dict[str, Any]:
        """Gibt {"text", "provider", "model", "usage", "latency_ms", "streamed"} zurück oder
        wirft CloudProviderError. Prüft `enabled` bewusst NICHT — der Test-Knopf
        soll einen Key auch vor dem Aktivieren prüfen können; der Router nimmt
        ohnehin nur is_usable()-Provider.

        `on_chunk` (B-e, 2026-09-26): OpenAI-kompatible Provider und Claude streamen
        ihre Antwort Fragment für Fragment dorthin ("streamed": True). Mistral und
        Perplexity liefern am Stück ("streamed": False) — dann schickt der Router
        den ganzen Text als ein Fragment."""
        self._tls.usage = None
        self._tls.streamed = False
        started = time.monotonic()
        config = self.provider_config(provider)
        model_name = current_model(provider, (model or "").strip()) or config["default_model"]
        effective_timeout = float(timeout) if timeout else self.timeout
        try:
            if PROVIDERS[provider].get("free_only") and not model_name.endswith(":free"):
                raise CloudProviderError(
                    f"{PROVIDERS[provider]['label']}: nur kostenlose Modelle (ID endet auf „:free“) — "
                    f"„{model_name or '(kein Modell)'}“ wird nicht aufgerufen.", kind="not_free", provider=provider,
                )
            paused_until = self.quota_paused_until(provider, model_name)
            if paused_until is not None:
                # 4.4: nach einem Tages-429 nicht bei jedem Aufruf erneut bei Google anklopfen.
                raise CloudProviderError(
                    self._quota_message(provider, model_name, paused_until), kind="daily_quota", provider=provider,
                )
            key = self._resolve_key(provider, config)
            if not key:
                raise CloudProviderError(
                    f"Kein API-Key für {PROVIDERS[provider]['label']} hinterlegt — im Models-Panel (linke Leiste) "
                    f"eintragen oder in config/settings.json unter api_providers.{provider}.api_key.",
                    kind="no_key", provider=provider,
                )
            if not self.sdk_available(provider):
                sdk = PROVIDERS[provider]["sdk"]
                raise CloudProviderError(
                    f"Python-Paket für {PROVIDERS[provider]['label']} fehlt — im venv installieren: "
                    f"{_PIP_HINT.get(sdk, 'pip install ' + sdk)}",
                    kind="sdk_missing", provider=provider,
                )
            price = token_log.price_for(cfg_get(self._settings, "budget.prices", {}), provider, model_name)
            if price and any(price) and self.budget_guard is not None and not self.budget_guard.claude_allowed():
                # B-d: ein Provider mit Preis hält dasselbe Tagesbudget ein wie Claude.
                raise CloudProviderError(
                    f"Tagesbudget ist erschöpft — heute keine Aufrufe mehr bei {PROVIDERS[provider]['label']}.",
                    kind="rate_limit", provider=provider,
                )
            sdk = PROVIDERS[provider]["sdk"]
            passed = None
            if sdk != "anthropic":   # Claude passiert die Schleuse in LLMService.ask (einmal, nicht doppelt)
                try:
                    passed = outbound_gate(provider, model_name, task_type, messages, system_prompt,
                                           data_gate=self.data_gate)
                except GateBlocked as exc:
                    raise CloudProviderError(_error_message(provider, "blocked"), kind="blocked",
                                             provider=provider) from exc
                messages, system_prompt = passed.messages, passed.system_prompt
                if passed.pseudonymized:
                    on_chunk = None   # Platzhalter nie an die Oberfläche streamen — Antwort am Stück zurückübersetzen
            if sdk == "anthropic":
                text, usage = self._call_claude(
                    key, model_name, messages, system_prompt, max_tokens, task_type, timeout=effective_timeout,
                    on_chunk=on_chunk,
                )
            elif sdk == "mistral":
                text, usage = self._call_mistral(key, model_name, messages, system_prompt, max_tokens, effective_timeout)
            elif PROVIDERS[provider].get("api") == "responses":
                text, usage = self._call_openai_responses(
                    provider, key, model_name, messages, system_prompt, max_tokens, effective_timeout,
                )
            else:
                text, usage = self._call_openai_compatible(
                    provider, key, model_name, messages, system_prompt, max_tokens, effective_timeout,
                    reasoning_effort=config["reasoning_effort"], on_chunk=on_chunk,
                )
            text = (text or "").strip()
            if passed is not None:
                text = passed.restore(text)
            if not text:
                raise CloudProviderError(_error_message(provider, "empty"), kind="empty", provider=provider)
        except CloudProviderError as exc:
            self._log_call(provider, model_name, task_type, started, ok=False, error_kind=exc.kind)
            raise
        except Exception as exc:  # noqa: BLE001 — jeder SDK-Fehler wird zu einer verständlichen Meldung
            kind = _classify_sdk_error(exc)
            logger.warning("Cloud-Provider %s (%s) fehlgeschlagen: %s", provider, model_name, exc)
            paused_until = self._pause_for_daily_quota(provider, model_name, str(exc)) if kind == "rate_limit" else None
            if paused_until is not None:
                kind = "daily_quota"
            self._log_call(provider, model_name, task_type, started, ok=False, error_kind=kind)
            if paused_until is not None:
                raise CloudProviderError(
                    self._quota_message(provider, model_name, paused_until), kind=kind, provider=provider,
                ) from exc
            # Den Ersatz-Vorschlag aus der UNGEKÜRZTEN Meldung lesen — gekürzt endete sie genau davor.
            message = _error_message(provider, kind, str(exc)[:160], model=model_name, suggestion=_suggested_model(str(exc)))
            raise CloudProviderError(message, kind=kind, provider=provider) from exc

        latency_ms = int((time.monotonic() - started) * 1000)
        self._tls.usage = {"input": usage[0], "output": usage[1], "provider": provider, "model": model_name}
        if provider != "anthropic":  # LLMService protokolliert Claude-Tokens (inkl. Kosten) selbst
            cost = token_log.cost_with_price(price, usage[0], usage[1])
            token_log.log_usage(
                model=model_name, input_tokens=usage[0], output_tokens=usage[1],
                task_type=task_type, source=f"cloud-{provider}", cost_usd=cost,
            )
            if cost > 0 and self.budget_guard is not None:
                try:
                    self.budget_guard.check_and_warn()
                except Exception as exc:  # noqa: BLE001 — eine Warnung darf nie die Antwort kippen
                    logger.debug("Budget-Warnung fehlgeschlagen: %s", exc)
        self._log_call(provider, model_name, task_type, started, ok=True, tokens_in=usage[0], tokens_out=usage[1])
        return {
            "text": text, "provider": provider, "model": model_name,
            "usage": {"input": usage[0], "output": usage[1]}, "latency_ms": latency_ms,
            "streamed": bool(getattr(self._tls, "streamed", False)),
        }

    def test(self, provider: str) -> dict[str, Any]:
        """Kurzer Test-Call für den Test-Knopf im Models-Panel. Nie eine Exception."""
        try:
            result = self.call_sync(
                provider, None, [{"role": "user", "content": TEST_PROMPT}],
                # 64 statt 16: "denkende" Modelle brauchen etwas Spielraum vor dem "OK".
                max_tokens=64, timeout=min(self.timeout, 20.0), task_type="provider_test",
            )
        except CloudProviderError as exc:
            return {"provider": provider, "ok": False, "kind": exc.kind, "message": str(exc)}
        reply = result["text"][:80]
        return {
            "provider": provider, "ok": True, "model": result["model"], "latency_ms": result["latency_ms"],
            "reply": reply, "message": f"Antwort in {result['latency_ms']} ms von {result['model']}: {reply}",
        }

    def list_models(self, provider: str) -> dict[str, Any]:
        """Welche Modelle darf der GESPEICHERTE Key nutzen? Für die Vorschläge im Models-Panel:
        {"provider", "ok", "models", "configured" (eingetragenes Modell), "known" (steht es in der
        Liste?), "message"}. Kostet keine Tokens, 10 min zwischengespeichert, nie eine Exception."""
        try:
            config = self.provider_config(provider)
        except CloudProviderError as exc:
            return {"provider": provider, "ok": False, "models": [], "message": str(exc)}
        current = config["default_model"]
        result = {"provider": provider, "ok": False, "models": [], "configured": current, "known": None}
        label = PROVIDERS[provider]["label"]
        key = self._resolve_key(provider, config)
        if not key:
            return {**result, "message": f"Ohne gespeicherten API-Key für {label} gibt es keine Modellliste."}
        if not self.sdk_available(provider):
            sdk = PROVIDERS[provider]["sdk"]
            return {**result, "message": f"Python-Paket für {label} fehlt: {_PIP_HINT.get(sdk, 'pip install ' + sdk)}"}
        cached = self._model_lists.get((provider, key))
        if cached and time.monotonic() - cached[0] < MODEL_LIST_CACHE_SECONDS:
            models = cached[1]
        else:
            try:
                models = self._fetch_models(provider, key)
            except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben ohne Vorschläge
                kind = _classify_sdk_error(exc)
                logger.info("Modellliste %s nicht abrufbar (%s): %s", provider, kind, exc)
                message = (f"{label} liefert keine Modellliste — Namen bitte aus der Anbieter-Doku."
                           if kind == "bad_request" else _error_message(provider, kind))
                return {**result, "message": message}
            self._model_lists[(provider, key)] = (time.monotonic(), models)
        known = (current in models) if models else None
        message = f"{len(models)} Modelle verfügbar."
        if known is False:
            message += f" „{current}“ ist nicht darunter — Namen prüfen."
        return {**result, "ok": True, "models": models, "known": known, "message": message}

    def _fetch_models(self, provider: str, key: str) -> list[str]:
        timeout = min(self.timeout, 15.0)
        sdk = PROVIDERS[provider]["sdk"]
        if sdk == "anthropic":
            ids = LLMService({"anthropic": {"api_key": key}}).list_models(timeout=timeout)   # Regel 1
        elif sdk == "mistral":
            listing = self._mistral_client(key).models.list(timeout_ms=int(timeout * 1000))
            ids = [getattr(m, "id", "") for m in (getattr(listing, "data", None) or [])]
        else:
            ids = [m.id for m in self._openai_client(provider, key).with_options(timeout=timeout).models.list()]
        names = {str(i).removeprefix("models/") for i in ids if i}   # Gemini: "models/gemini-…"
        names.update(PROVIDERS[provider].get("presets", ()))          # Perplexity: Presets statt Modell
        return sorted(n for n in names if not any(hint in n.lower() for hint in _NON_CHAT_HINTS))

    # ------------------------------------------------------------------
    def _chat_messages(self, messages: list[dict], system_prompt: str | None) -> list[dict]:
        out = [{"role": "system", "content": system_prompt}] if system_prompt else []
        for msg in messages:
            # Text oder mehrteilig (Text + Bild, VisionService über Gemini) — die Datenschleuse hat beides geprüft
            if isinstance(msg, dict) and isinstance(msg.get("content"), (str, list)):
                out.append({"role": msg.get("role", "user"), "content": msg["content"]})
        return out

    def _openai_client(self, provider: str, key: str):
        from openai import OpenAI

        base_url = PROVIDERS[provider]["base_url"]
        cache_key = (provider, key, base_url)
        client = self._clients.get(cache_key)
        if client is None:
            kwargs = {"api_key": key, "max_retries": 0}
            if base_url:
                kwargs["base_url"] = base_url
            client = OpenAI(**kwargs)
            self._clients[cache_key] = client
        return client

    def _mistral_client(self, key: str):
        cache_key = ("mistral", key)
        client = self._clients.get(cache_key)
        if client is None:
            client = _mistral_class()(api_key=key)
            self._clients[cache_key] = client
        return client

    def _call_openai_compatible(self, provider, key, model, messages, system_prompt, max_tokens, timeout,
                                reasoning_effort: str = "", on_chunk=None):
        client = self._openai_client(provider, key)
        token_param = PROVIDERS[provider].get("token_param", "max_tokens")
        request = {"model": model, "messages": self._chat_messages(messages, system_prompt), token_param: max_tokens}
        if reasoning_effort and (provider, model) not in self._effort_unsupported:
            request["reasoning_effort"] = reasoning_effort
        if on_chunk is not None and (provider, model) not in self._stream_unsupported:
            request["stream"] = True
            request["stream_options"] = {"include_usage": True}   # Token-Zahlen im letzten Fragment
        response = self._create_chat(client, provider, model, request, timeout)
        if request.get("stream"):
            return self._read_stream(response, on_chunk)
        text = _message_text(response.choices[0].message.content) if response.choices else ""
        usage = getattr(response, "usage", None)
        return text, (
            token_log.as_count(getattr(usage, "prompt_tokens", 0)),
            token_log.as_count(getattr(usage, "completion_tokens", 0)),
        )

    def _create_chat(self, client, provider, model, request, timeout):
        """chat.completions.create mit den zwei bekannten Rückzügen (je einmal, dann gemerkt):
        das Modell kennt keine Denk-Stufe, oder der Anbieter kann an dieser Stelle nicht streamen."""
        for _ in range(3):
            try:
                return client.with_options(timeout=timeout).chat.completions.create(**request)
            except Exception as exc:  # noqa: BLE001 — nur bekannte Fälle werden wiederholt
                detail = str(exc).lower()
                if getattr(exc, "status_code", None) != 400:
                    raise
                if "reasoning_effort" in request and any(h in detail for h in _THINKING_HINTS):
                    logger.info("%s/%s: reasoning_effort=%s nicht unterstützt — ohne weiter", provider, model,
                                request["reasoning_effort"])
                    self._effort_unsupported.add((provider, model))
                    request.pop("reasoning_effort")
                elif request.get("stream") and "stream" in detail:
                    logger.info("%s/%s: Streaming nicht unterstützt — Antwort kommt am Stück", provider, model)
                    self._stream_unsupported.add((provider, model))
                    request.pop("stream")
                    request.pop("stream_options", None)
                else:
                    raise
        return client.with_options(timeout=timeout).chat.completions.create(**request)

    def _read_stream(self, stream, on_chunk):
        """B-e: jedes Text-Fragment sofort an on_chunk; Token-Zahlen aus dem letzten Fragment
        (stream_options.include_usage). Bricht der Stream ab, geht die Exception an call_sync —
        der Router räumt die angefangene Blase vor dem nächsten Versuch auf (reset_if_dirty)."""
        parts: list[str] = []
        usage = None
        for chunk in stream:
            usage = getattr(chunk, "usage", None) or usage
            for choice in getattr(chunk, "choices", None) or []:
                delta = _message_text(getattr(getattr(choice, "delta", None), "content", None))
                if not delta:
                    continue
                parts.append(delta)
                self._tls.streamed = True
                try:
                    on_chunk(delta)
                except Exception as exc:  # noqa: BLE001 — ein kaputter Callback kippt nie die Antwort
                    logger.debug("on_chunk-Callback fehlgeschlagen: %s", exc)
        return "".join(parts), (
            token_log.as_count(getattr(usage, "prompt_tokens", 0)),
            token_log.as_count(getattr(usage, "completion_tokens", 0)),
        )

    def _call_openai_responses(self, provider, key, model, messages, system_prompt, max_tokens, timeout):
        """Perplexity-Agent-API (B-b, 2026-09-26): Format der OpenAI-Responses-API — System-Prompt als
        `instructions`, Verlauf als `input`, ein Preset geht laut Perplexity-Doku per extra_body."""
        request: dict[str, Any] = {"input": self._chat_messages(messages, None), "max_output_tokens": max_tokens}
        if system_prompt:
            request["instructions"] = system_prompt
        if model in PROVIDERS[provider].get("presets", ()):
            request["extra_body"] = {"preset": model}
        else:
            request["model"] = model
        response = self._openai_client(provider, key).with_options(timeout=timeout).responses.create(**request)
        usage = getattr(response, "usage", None)
        return getattr(response, "output_text", "") or "", (
            token_log.as_count(getattr(usage, "input_tokens", 0)),
            token_log.as_count(getattr(usage, "output_tokens", 0)),
        )

    def _call_mistral(self, key, model, messages, system_prompt, max_tokens, timeout):
        response = self._mistral_client(key).chat.complete(
            model=model, messages=self._chat_messages(messages, system_prompt), max_tokens=max_tokens,
            timeout_ms=int(timeout * 1000),
        )
        choices = getattr(response, "choices", None) or []
        text = _message_text(choices[0].message.content) if choices else ""
        usage = getattr(response, "usage", None)
        return text, (
            token_log.as_count(getattr(usage, "prompt_tokens", 0)),
            token_log.as_count(getattr(usage, "completion_tokens", 0)),
        )

    def _call_claude(self, key, model, messages, system_prompt, max_tokens, task_type, timeout=None, on_chunk=None):
        """Regel 1: Claude nur über LLMService — hier eine eigene Instanz mit dem
        Provider-Key (gleiches Budget, gleiches Token-Log wie der Hauptpfad)."""
        llm = self._claude_clients.get((key,))
        if llm is None:
            llm = LLMService({"anthropic": {"api_key": key, "model": model}}, budget_guard=self.budget_guard)
            self._claude_clients[(key,)] = llm
        llm.data_gate = self.data_gate          # die Schleuse mit den echten Einstellungen (Vault, Schlüssel)
        kwargs = {}
        if on_chunk is not None:
            def forward(text: str) -> None:
                if text == FALLBACK_TEXT:
                    return   # LLMService meldet einen Fehlschlag auch als Fragment — der Router macht weiter
                self._tls.streamed = True
                on_chunk(text)

            kwargs["on_chunk"] = forward
        text = llm.ask(system_prompt or "", messages, task_type=task_type, max_tokens=max_tokens, model=model,
                       timeout=timeout, **kwargs)
        if text == FALLBACK_TEXT:
            if llm.last_error == "budget":
                raise CloudProviderError(
                    "Claude-Tagesbudget ist erschöpft — heute keine Claude-Aufrufe mehr.", kind="rate_limit",
                    provider="anthropic",
                )
            kind = llm.last_error if llm.last_error in ("auth", "rate_limit", "connection", "timeout") else "error"
            raise CloudProviderError(_error_message("anthropic", kind), kind=kind, provider="anthropic")
        usage = llm.last_usage() or {}
        return text, (token_log.as_count(usage.get("input", 0)), token_log.as_count(usage.get("output", 0)))

    def _log_call(self, provider, model, task_type, started, ok, error_kind=None, tokens_in=0, tokens_out=0):
        self_optimize.log_event(
            "cloud_call",
            provider=provider,
            model=model,
            task_type=task_type,
            ok=ok,
            error_kind=error_kind,
            latency_ms=int((time.monotonic() - started) * 1000),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )


def _mistral_class():
    """mistralai v2 exportiert den Client unter mistralai.client, v1 direkt
    unter mistralai — beide Varianten funktionieren."""
    try:
        from mistralai.client import Mistral  # v2

        return Mistral
    except ImportError:
        from mistralai import Mistral  # v1

        return Mistral
