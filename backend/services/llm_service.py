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
import threading
from typing import Callable

from backend.services import token_log
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.llm_service")

FALLBACK_TEXT = "Entschuldige, ich habe gerade keine Verbindung zu Claude."
# B-c (2026-09-26): ohne eigenes Limit wartet das Anthropic-SDK bis zu 600 s pro Versuch (plus zwei
# Wiederholungen). settings.json: anthropic.timeout_seconds.
DEFAULT_TIMEOUT_SECONDS = 60.0


def is_placeholder_key(api_key: str | None) -> bool:
    """True für leer oder den Platzhalter aus settings.example.json — beide
    heißen "kein echter Key hinterlegt" (Wizard, Fehlermeldungen, Router)."""
    return not api_key or not api_key.strip() or api_key.strip().startswith("sk-ant-DEIN")


def _classify_api_error(exc: Exception) -> str:
    """Beta 1.3: aus einer Anthropic-SDK-Exception die verständliche Ursache
    ableiten, ohne die SDK-Typen zu importieren (Paket ist optional, Regel 10):
    auth | rate_limit | timeout | connection | error"""
    name = type(exc).__name__
    status = getattr(exc, "status_code", None)
    if name == "APITimeoutError":
        return "timeout"
    if name in ("AuthenticationError", "PermissionDeniedError") or status in (401, 403):
        return "auth"
    if name == "RateLimitError" or status == 429:
        return "rate_limit"
    if name in ("APIConnectionError", "APITimeoutError"):
        return "connection"
    return "error"


class LLMService:
    def __init__(self, settings: dict, budget_guard=None):
        self.api_key = cfg_get(settings, "anthropic.api_key", "")
        # 2026-09-23 (Multi-Provider): ein im Models-Panel eingetragener
        # Claude-Key landet unter api_providers.anthropic.api_key. Er gilt hier
        # nur, wenn der klassische anthropic.api_key fehlt UND der Nutzer den
        # Provider dort ausdrücklich aktiviert hat — ein bloß eingetragener,
        # aber deaktivierter Key löst nie ungefragt Claude-Kosten aus.
        if is_placeholder_key(self.api_key) and cfg_get(settings, "api_providers.anthropic.enabled", False):
            provider_key = cfg_get(settings, "api_providers.anthropic.api_key", "")
            if not is_placeholder_key(provider_key):
                self.api_key = provider_key
        self.model = cfg_get(settings, "anthropic.model", "claude-sonnet-4-6")
        try:
            self.timeout = float(cfg_get(settings, "anthropic.timeout_seconds", DEFAULT_TIMEOUT_SECONDS))
        except (TypeError, ValueError):
            self.timeout = DEFAULT_TIMEOUT_SECONDS
        if self.timeout <= 0:
            self.timeout = DEFAULT_TIMEOUT_SECONDS
        self.budget_guard = budget_guard
        # Linie S Phase 2: die Datenschleuse (S1.6) — Claude ist ein externes Modell wie jedes andere.
        from backend.services.data_gate import DataGate

        self.data_gate = DataGate(settings)
        self._client = None
        self._configured = not is_placeholder_key(self.api_key)
        # Zieldatei 1.1 (Security-Review 2026-11-07): Betriebsmodell „Lokal“ heißt keine Inhalte an externe Anbieter —
        # auch nicht über den klassischen Claude-Pfad, selbst wenn ein Key gespeichert ist
        if self._configured and cfg_get(settings, "setup.operating_mode") == "local":
            logger.info("Betriebsmodell Lokal — Claude-Pfad ist aus, obwohl ein Key gespeichert ist")
            self._configured = False
        # Beta 1.3/2.3: warum der letzte Aufruf KEINE Claude-Antwort lieferte
        # (None = letzter Aufruf war erfolgreich): not_configured | budget |
        # auth | rate_limit | connection | error. Der ModelRouter liest das
        # nach einem Fehlschlag aus; on_event(code, **details) wird von
        # TrinityCore gesetzt und meldet dem Nutzer z.B. einen ungültigen Key.
        self.last_error: str | None = None
        self.on_event = None
        # Beta 3.3: Token-Zahlen der letzten Antwort DIESES Threads (siehe last_usage()).
        self._tls = threading.local()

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

    def available(self) -> bool:
        """Beta 2.3: kann Claude JETZT antworten? (Key vorhanden UND das
        Tagesbudget ist noch nicht erschöpft.) Der Router nutzt das, um dem
        Nutzer nur dann "ich wechsle auf Claude" zu sagen, wenn es stimmt."""
        if not self.configured:
            return False
        return self.budget_guard is None or bool(self.budget_guard.claude_allowed())

    def ask(
        self,
        system_prompt: str,
        messages: list[dict],
        task_type: str = "chat",
        max_tokens: int = 1024,
        on_chunk: Callable[[str], None] | None = None,
        model: str | None = None,
        timeout: float | None = None,
    ) -> str:
        """`model` (2026-09-23, Multi-Provider): überschreibt anthropic.model nur
        für DIESEN Aufruf (llm_routing-Eintrag mit eigenem Claude-Modell,
        Test-Knopf im Models-Panel). None = unverändert self.model.

        `timeout` (B-c, 2026-09-26): Frist in Sekunden für DIESEN Aufruf, z.B. die
        Restzeit des ModelRouters — dann ohne SDK-Wiederholung, damit die Frist
        hält. None = anthropic.timeout_seconds (Standard 60 s) mit den üblichen
        SDK-Wiederholungen. Beim Streaming gilt die Frist je Lesevorgang.

        `on_chunk` (Block A1, Token-Streaming): None (Standard) -> exakt
        das bisherige Verhalten (ein blockierender `messages.create()`-
        Aufruf). Gesetzt -> läuft über `messages.stream()` (offizielle
        Anthropic-SDK-Streaming-API), jedes Text-Fragment geht sofort an
        on_chunk(), der komplette Text kommt wie gewohnt als Rückgabewert.
        Auch im Fehler-/Nicht-konfiguriert-Fall wird on_chunk() genau einmal
        mit FALLBACK_TEXT aufgerufen, damit ein streamender Aufrufer nie auf
        ein Ende wartet, das nie kommt."""
        self._tls.usage = None  # keine Zahlen eines früheren Aufrufs an einer gescheiterten Antwort
        model_name = model or self.model
        if not self.configured:
            self.last_error = "not_configured"
            if on_chunk is not None:
                self._safe_chunk(on_chunk, FALLBACK_TEXT)
            return FALLBACK_TEXT

        if self.budget_guard is not None and not self.budget_guard.claude_allowed():
            logger.info("Tagesbudget erschöpft — keine Claude-Eskalation mehr heute")
            self.last_error = "budget"
            self._emit("budget_exhausted")
            if on_chunk is not None:
                self._safe_chunk(on_chunk, FALLBACK_TEXT)
            return FALLBACK_TEXT

        # Linie S (S1.6): jeder Aufruf an ein externes Modell passiert die Schnittstelle der Datenschleuse.
        from backend.services.cloud_llm_service import outbound_gate
        from backend.services.data_gate import GateBlocked

        try:
            passed = outbound_gate("anthropic", model_name, task_type, messages, system_prompt,
                                   data_gate=self.data_gate)
        except GateBlocked as exc:
            logger.info("Datenschleuse: %s", exc)
            self.last_error = "blocked"
            if on_chunk is not None:
                self._safe_chunk(on_chunk, FALLBACK_TEXT)
            return FALLBACK_TEXT
        messages, system_prompt = passed.messages, passed.system_prompt
        # Platzhalter (<NAME_1> …) nie an die Oberfläche streamen: dann am Stück holen und zurückübersetzen
        stream_to = None if passed.pseudonymized else on_chunk
        client, request_timeout = self._client, self.timeout
        if timeout is not None:
            request_timeout = max(1.0, min(float(timeout), self.timeout))
            client = self._client.with_options(max_retries=0)
        try:
            if stream_to is None:
                response = client.messages.create(
                    model=model_name,
                    max_tokens=max_tokens,
                    system=system_prompt,
                    messages=messages,
                    timeout=request_timeout,
                )
                text = "".join(
                    block.text for block in response.content if getattr(block, "type", "") == "text"
                )
                input_tokens = response.usage.input_tokens
                output_tokens = response.usage.output_tokens
            else:
                fragments: list[str] = []
                with client.messages.stream(
                    model=model_name,
                    max_tokens=max_tokens,
                    system=system_prompt,
                    messages=messages,
                    timeout=request_timeout,
                ) as stream:
                    for delta in stream.text_stream:
                        fragments.append(delta)
                        self._safe_chunk(stream_to, delta)
                    final_message = stream.get_final_message()
                text = "".join(fragments)
                input_tokens = final_message.usage.input_tokens
                output_tokens = final_message.usage.output_tokens

            self._tls.usage = {
                "input": token_log.as_count(input_tokens), "output": token_log.as_count(output_tokens),
            }
            token_log.log_usage(
                model=model_name,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                task_type=task_type,
                source="claude",
            )
            if self.budget_guard is not None:
                self.budget_guard.check_and_warn()
            self.last_error = None
            text = passed.restore(text.strip())
            if on_chunk is not None and stream_to is None and text:
                self._safe_chunk(on_chunk, text)
            return text or FALLBACK_TEXT
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
            logger.error("Anthropic API-Fehler: %s", exc)
            self.last_error = _classify_api_error(exc)
            if self.last_error == "auth":
                self._emit("api_key_invalid")
            if on_chunk is not None:
                self._safe_chunk(on_chunk, FALLBACK_TEXT)
            return FALLBACK_TEXT

    def list_models(self, timeout: float = 15.0) -> list[str]:
        """B-a (2026-09-26): Modell-IDs, die dieser Key nutzen darf — für die Vorschläge im
        Models-Panel, kostet keine Tokens. Wirft bei Fehlern; CloudLLMService.list_models()
        macht daraus eine verständliche Meldung."""
        if not self.configured:
            raise RuntimeError("Kein Anthropic-Key hinterlegt")
        page = self._client.with_options(timeout=timeout, max_retries=0).models.list(limit=100)
        return [model.id for model in page.data]

    def last_usage(self) -> dict | None:
        """Beta 3.3: {"input": n, "output": n} der letzten ERFOLGREICHEN ask()-Antwort im
        AUFRUFENDEN Thread (None nach einem Fehlschlag) — siehe LocalLLMService.last_usage()."""
        usage = getattr(self._tls, "usage", None)
        return dict(usage) if usage else None

    def _emit(self, code: str, **details) -> None:
        callback = self.on_event
        if callback is None:
            return
        try:
            callback(code, **details)
        except Exception as exc:  # noqa: BLE001 — eine Meldung darf nie eine Antwort verhindern
            logger.debug("on_event-Callback fehlgeschlagen: %s", exc)

    @staticmethod
    def _safe_chunk(on_chunk: Callable[[str], None], text: str) -> None:
        try:
            on_chunk(text)
        except Exception as exc:  # noqa: BLE001 — ein kaputter Callback darf den Aufruf nicht kippen
            logger.debug("on_chunk-Callback fehlgeschlagen: %s", exc)
