"""
LocalLLMService — Wrapper um Ollama (Qwen 2.5 14B / DeepSeek-R1 14B /
qwen2.5-coder:14b). Wird ausschließlich vom ModelRouter aufgerufen.

Kein Absturz bei Ollama-Fehlern/Timeout (Regel 4) — wirft eine eigene
`LocalLLMError`, die der ModelRouter abfängt um auf die nächste Stufe der
Fallback-Kette zu eskalieren.
"""
from __future__ import annotations

import json
import logging
import threading
from typing import Callable

import requests

from backend.services import memory_guard, token_log
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.local_llm_service")


class LocalLLMError(Exception):
    """`kind` (Beta 1.3/2.3): WARUM es scheiterte, damit der ModelRouter dem
    Nutzer eine verständliche Meldung statt eines rohen Fehlertexts geben kann.
    unreachable | timeout | model_missing | memory | disabled | other"""

    def __init__(self, message: str = "", kind: str = "other"):
        super().__init__(message)
        self.kind = kind


class LocalLLMMemoryError(LocalLLMError):
    """Zu wenig freier Arbeitsspeicher zum Laden des Modells (MemoryGuard)."""

    def __init__(self, message: str = ""):
        super().__init__(message, kind="memory")


def _classify_request_error(exc: requests.RequestException) -> str:
    # ConnectTimeout erbt von ConnectionError UND Timeout — "Ollama nicht
    # erreichbar" trifft es besser als "Modell braucht länger".
    if isinstance(exc, requests.ConnectTimeout):
        return "unreachable"
    if isinstance(exc, requests.Timeout):
        return "timeout"
    if isinstance(exc, requests.ConnectionError):
        return "unreachable"
    response = getattr(exc, "response", None)
    if response is not None and getattr(response, "status_code", None) == 404:
        return "model_missing"
    return "other"


def model_installed(name: str, installed: list[str]) -> bool:
    """Ollama listet Modelle mit Tag ("qwen2.5:14b"); ein konfigurierter Name
    ohne Tag ("llava") meint ":latest"."""
    if not name:
        return False
    wanted = name if ":" in name else f"{name}:latest"
    return any(item == wanted or item == name for item in installed)


class LocalLLMService:
    def __init__(self, settings: dict):
        self.base_url = cfg_get(settings, "local_llm.base_url", "http://localhost:11434")
        self.enabled = cfg_get(settings, "local_llm.enabled", True)
        self.timeout = cfg_get(settings, "local_llm.timeout_seconds", 40)
        # Beta 3.3: Token-Zahlen der letzten Antwort DIESES Threads (siehe last_usage()).
        self._tls = threading.local()
        # Beta 1.6: RAM-Schutz vor dem Laden eines Modells (siehe memory_guard.py).
        self.memory_guard = memory_guard.MemoryGuard(settings)
        # Beta 1.3/2.3: TrinityCore hängt hier einen Callback ein
        # (code, **details), damit Warnungen wie "RAM knapp" als verständliche
        # Chat-Meldung beim Nutzer ankommen. Fehlt er, passiert nichts.
        self.on_event = None

    def _emit(self, code: str, **details) -> None:
        callback = self.on_event
        if callback is None:
            return
        try:
            callback(code, **details)
        except Exception as exc:  # noqa: BLE001 — eine Meldung darf nie eine Antwort verhindern
            logger.debug("on_event-Callback fehlgeschlagen: %s", exc)

    def is_reachable(self) -> bool:
        if not self.enabled:
            return False
        try:
            r = requests.get(f"{self.base_url}/api/tags", timeout=3)
            return r.ok
        except requests.RequestException:
            return False

    def health(self) -> dict:
        """Beta 1.4: ein einziger Blick auf Ollama — erreichbar? welche Modelle
        sind gepullt? Kein Absturz bei Fehlern (Regel 4)."""
        if not self.enabled:
            return {"enabled": False, "reachable": False, "models": []}
        try:
            r = requests.get(f"{self.base_url}/api/tags", timeout=5)
            if not r.ok:
                return {"enabled": True, "reachable": False, "models": []}
            models = [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
            return {"enabled": True, "reachable": True, "models": models}
        except (requests.RequestException, ValueError):
            return {"enabled": True, "reachable": False, "models": []}

    def _is_model_loaded(self, model: str) -> bool | None:
        """True/False laut /api/ps; None wenn Ollama nicht antwortet (dann soll
        der eigentliche Request den echten Fehler liefern, nicht der RAM-Guard)."""
        try:
            r = requests.get(f"{self.base_url}/api/ps", timeout=3)
            if not r.ok:
                return None
            loaded = [m.get("name", "") for m in r.json().get("models", [])]
            return model_installed(model, loaded)
        except (requests.RequestException, ValueError):
            return None

    def ensure_memory_for(self, model: str) -> None:
        """Öffentlicher Einstieg für Aufrufer, die Ollama AUSSERHALB von ask()
        ansprechen (VisionService lädt LLaVA über /api/generate, warm_up()
        lädt vorab). Wirft LocalLLMMemoryError, wenn das Laden abgebrochen
        werden soll — Beta 1.6: "vor JEDEM Ollama-Modellladevorgang"."""
        self._guard_before_load(model)

    def _guard_before_load(self, model: str) -> None:
        """Beta 1.6: VOR jedem Request, der ein Modell erst laden müsste, den
        verfügbaren RAM prüfen. Ist das Modell schon geladen, kostet der Request
        keinen zusätzlichen Speicher — dann kein Eingriff."""
        if not self.memory_guard.enabled:
            return
        if self._is_model_loaded(model) is not False:
            return
        status, available = self.memory_guard.status()
        if status == memory_guard.CRITICAL:
            self._emit("ram_critical", available_gb=available, model=model)
            raise LocalLLMMemoryError(
                f"Zu wenig freier Arbeitsspeicher ({available:.1f} GB) zum Laden von {model}"
            )
        if status == memory_guard.LOW:
            self._emit("ram_low", available_gb=available, model=model)

    def has_loaded_models(self) -> bool:
        """Phase 7.2.8 VRAM-Management: True wenn Ollama JETZT mindestens ein
        Modell im (V)RAM hält (`GET /api/ps`, entspricht `ollama ps`).
        TTSService weicht in dem Fall auf CPU aus, um sich nicht mit Ollama
        um VRAM zu streiten (siehe tts_service._select_device). False bei
        jedem Fehler (Regel 4) — im Zweifel darf XTTS die konfigurierte GPU
        versuchen, statt grundlos auf CPU auszuweichen."""
        if not self.enabled:
            return False
        try:
            r = requests.get(f"{self.base_url}/api/ps", timeout=3)
            if not r.ok:
                return False
            return bool(r.json().get("models"))
        except requests.RequestException:
            return False

    def unload_all(self) -> list[str]:
        """Phase 7.3.10 Game Modus: entlädt JEDES aktuell geladene Modell
        sofort (`ollama stop <name>` je Modell — es gibt keinen "stop --all"-
        Befehl, siehe `ollama --help`). Gibt die Namen der (versuchten)
        Modelle zurück, fürs Logging/Telegram. Kein Absturz bei Fehlern
        (Regel 4) — ein einzelner fehlgeschlagener stop-Aufruf überspringt
        nur dieses Modell, GameModeService betrachtet den Rest trotzdem als
        erledigt."""
        if not self.enabled:
            return []
        try:
            r = requests.get(f"{self.base_url}/api/ps", timeout=3)
            r.raise_for_status()
            names = [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
        except requests.RequestException as exc:
            logger.warning("Ollama-Modellliste für unload_all() nicht abrufbar: %s", exc)
            return []

        import subprocess

        for name in names:
            try:
                subprocess.run(["ollama", "stop", name], capture_output=True, timeout=15, check=False)
            except Exception as exc:  # noqa: BLE001
                logger.warning("`ollama stop %s` fehlgeschlagen: %s", name, exc)
        return names

    def unload_model(self, model: str) -> bool:
        """Wie unload_all(), aber gezielt EIN Modell (Block C1 Vision:
        LLaVA soll nach einer Analyse sofort wieder raus aus dem VRAM, ohne
        dabei ein parallel geladenes Chat-Modell zu vertreiben — unload_all()
        wäre hier zu grob, das räumt IMMER alles ab). Kein Absturz bei Fehler
        (Regel 4) — ein fehlgeschlagenes `ollama stop` bleibt folgenlos,
        Ollama gibt den Speicher spätestens nach `keep_alive` von selbst frei."""
        if not self.enabled:
            return False
        import subprocess

        try:
            subprocess.run(["ollama", "stop", model], capture_output=True, timeout=15, check=False)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("`ollama stop %s` fehlgeschlagen: %s", model, exc)
            return False

    def warm_up(self, model: str) -> bool:
        """Phase 7.3.11 Game Modus (Rückkehr): lädt `model` proaktiv wieder
        ins (V)RAM, OHNE echten Prompt/Antwort zu erzeugen — Ollama lädt bei
        einem /api/generate-Aufruf ohne "prompt"-Feld nur, generiert aber
        nichts (`done_reason: "load"`, real gegen die echte Ollama-API
        verifiziert). Sinn: die erste echte Anfrage nach Spielende soll nicht
        durch einen kalten Modell-Ladevorgang (~30s+) verzögert werden.
        Kein Absturz bei Fehler (Regel 4) — Ollama lädt sonst eben beim
        nächsten echten Request ganz normal nach."""
        if not self.enabled:
            return False
        try:
            self.ensure_memory_for(model)
        except LocalLLMMemoryError as exc:
            # Proaktives Vorwärmen darf nie selbst zum Speicherproblem werden.
            logger.warning("Warmlade-Versuch für %s übersprungen: %s", model, exc)
            return False
        try:
            r = requests.post(
                f"{self.base_url}/api/generate",
                json={"model": model, "keep_alive": "5m"},
                timeout=self.timeout,
            )
            return r.ok
        except requests.RequestException as exc:
            logger.warning("Warmlade-Versuch für %s fehlgeschlagen: %s", model, exc)
            return False

    def _log_tokens(self, model: str, data: dict, task_type: str) -> None:
        # Zieldatei 9.2.9 "Routing-Entscheidung in logs/tokens.json loggen:
        # welches Modell hat geantwortet" — Ollamas eigene Antwort enthält
        # echte Token-Zahlen (prompt_eval_count/eval_count, real gegen die
        # laufende Instanz verifiziert), kein Schätzen nötig. cost_usd bleibt
        # 0.0 für lokale Quellen (siehe token_log.log_usage), dient aber als
        # Grundlage für den Wochenbericht (9.4: "was hätte das bei Claude
        # gekostet"). Logging-Fehler dürfen die eigentliche Antwort nie
        # verhindern (Regel 4) — gemeinsam für den Streaming- und
        # Nicht-Streaming-Zweig von ask(), siehe dort.
        self._tls.usage = {
            "input": token_log.as_count(data.get("prompt_eval_count")),
            "output": token_log.as_count(data.get("eval_count")),
        }
        try:
            token_log.log_usage(
                model=model,
                input_tokens=data.get("prompt_eval_count", 0),
                output_tokens=data.get("eval_count", 0),
                task_type=task_type,
                source=f"ollama-{model}",
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Token-Log für lokales Modell fehlgeschlagen: %s", exc)

    def ask(
        self,
        model: str,
        system_prompt: str,
        messages: list[dict],
        task_type: str = "chat",
        timeout: float | None = None,
        on_chunk: Callable[[str], None] | None = None,
    ) -> str:
        """`timeout` überschreibt `local_llm.timeout_seconds` NUR für diesen
        einen Aufruf (STATUS.md, "Bekannte Probleme": der globale 40s-Wert
        ist für Selbstentwicklungs-Prompts — langer Analyse-Transkript in
        generate_structured_suggestion(), gelegentlich auch die Codegen-
        Antwort selbst — real zu knapp, real gemessen 64s bis über 150s. Der
        normale Chat-Pfad bleibt unangetastet bei 40s, siehe ModelRouter.ask()
        `extended_timeout`).

        `on_chunk` (Block A1, Token-Streaming): None (Standard) -> exakt das
        bisherige Verhalten, ein blockierender Request mit stream=False.
        Gesetzt -> Ollama-Request läuft mit stream=True (zeilenweises JSON,
        siehe Ollama-API-Doku), jedes Text-Fragment geht SOFORT an
        on_chunk() (TrinityCore._make_stream_broadcaster sendet es als WS
        `stream_chunk`) — der komplette, akkumulierte Text kommt wie gewohnt
        als Rückgabewert, für Aufrufer die (noch) nicht streamen ändert sich
        nichts. Bekannte, akzeptierte Einschränkung: scheitert der Stream
        NACHDEM schon Fragmente an on_chunk() gingen (selten — meist scheitert
        ein Request schon vor dem ersten Byte), bleiben diese Fragmente in der
        UI sichtbar, auch wenn ModelRouter danach auf ein anderes Modell
        eskaliert. Kein Crash dadurch, nur ein kosmetischer Sonderfall."""
        self._tls.usage = None  # keine Zahlen eines früheren Aufrufs an einer gescheiterten Antwort
        if not self.enabled:
            raise LocalLLMError("local_llm.enabled=false", kind="disabled")

        self._guard_before_load(model)

        prompt_messages = [{"role": "system", "content": system_prompt}] + messages
        effective_timeout = timeout if timeout is not None else self.timeout

        if on_chunk is None:
            try:
                r = requests.post(
                    f"{self.base_url}/api/chat",
                    json={"model": model, "messages": prompt_messages, "stream": False},
                    timeout=effective_timeout,
                )
                r.raise_for_status()
                data = r.json()
                text = data.get("message", {}).get("content", "").strip()
                if not text:
                    raise LocalLLMError(f"Leere Antwort von Ollama-Modell {model}")
                self._log_tokens(model, data, task_type)
                return text
            except requests.RequestException as exc:
                raise LocalLLMError(f"Ollama-Fehler ({model}): {exc}", kind=_classify_request_error(exc)) from exc

        try:
            r = requests.post(
                f"{self.base_url}/api/chat",
                json={"model": model, "messages": prompt_messages, "stream": True},
                timeout=effective_timeout,
                stream=True,
            )
            r.raise_for_status()
            fragments: list[str] = []
            final_line: dict | None = None
            for raw_line in r.iter_lines():
                if not raw_line:
                    continue
                try:
                    line = json.loads(raw_line)
                except json.JSONDecodeError:
                    continue
                delta = line.get("message", {}).get("content", "")
                if delta:
                    fragments.append(delta)
                    try:
                        on_chunk(delta)
                    except Exception as exc:  # noqa: BLE001 — ein kaputter Callback darf den Stream nicht abwürgen
                        logger.debug("on_chunk-Callback fehlgeschlagen, Stream läuft weiter: %s", exc)
                if line.get("done"):
                    final_line = line
            text = "".join(fragments).strip()
            if not text:
                raise LocalLLMError(f"Leere Antwort von Ollama-Modell {model}")
            if final_line is not None:
                self._log_tokens(model, final_line, task_type)
            return text
        except requests.RequestException as exc:
            raise LocalLLMError(f"Ollama-Fehler ({model}): {exc}", kind=_classify_request_error(exc)) from exc

    def last_usage(self) -> dict | None:
        """Beta 3.3: {"input": n, "output": n} der letzten ERFOLGREICHEN ask()-Antwort
        im AUFRUFENDEN Thread (None nach einem Fehlschlag). Thread-lokal wie
        ModelRouter.last_failure(): ask() läuft aus mehreren Threads gleichzeitig
        (Stufe 1/Stufe 2), und der Rückgabewert von ask() bleibt ein reiner String."""
        usage = getattr(self._tls, "usage", None)
        return dict(usage) if usage else None

    def loaded_vram_bytes(self) -> int:
        """Zieldatei 9.3.11 VRAM-Check fürs Code-Modell — Summe von
        `size_vram` (Bytes) über alle aktuell laut `/api/ps` geladenen
        Modelle. 0 bei jedem Fehler oder wenn nichts geladen ist (Regel 4)."""
        if not self.enabled:
            return 0
        try:
            r = requests.get(f"{self.base_url}/api/ps", timeout=3)
            if not r.ok:
                return 0
            return sum(m.get("size_vram", 0) for m in r.json().get("models", []))
        except requests.RequestException:
            return 0
