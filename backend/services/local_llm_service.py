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
import re
import threading
import time
from typing import Callable

import requests

from backend.services import memory_guard, token_log
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.local_llm_service")

# Modell-Familien mit Denkmodus (Ollama-Feld `think`, siehe LocalLLMService._think)
THINKING_FAMILIES = ("qwen3", "deepseek-r1", "qwq", "gpt-oss", "magistral")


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


_LOCALHOST_RE = re.compile(r"^(\w+://)localhost(?=[:/]|$)", re.IGNORECASE)


def prefer_ipv4_loopback(url: str) -> str:
    """"http://localhost:11434" -> "http://127.0.0.1:11434" (2026-09-25, real
    gemessen): Windows löst "localhost" zuerst als IPv6 (::1) auf, Ollama
    lauscht aber nur auf IPv4 — jede NEUE Verbindung aus Python wartete dadurch
    ~2 s auf den IPv6-Fehlschlag, bevor sie über 127.0.0.1 klappte (localhost:
    2,08 s, 127.0.0.1: 0,008 s pro /api/tags). Trinity öffnet für jeden Ollama-
    Aufruf eine neue Verbindung — das waren 2 s zusätzliche Wartezeit pro
    Antwort (mit RAM-Guard doppelt). Andere Hosts bleiben unverändert."""
    if not isinstance(url, str):
        return url
    return _LOCALHOST_RE.sub(r"\g<1>127.0.0.1", url.strip())


def model_installed(name: str, installed: list[str]) -> bool:
    """Ollama listet Modelle mit Tag ("qwen2.5:14b"); ein konfigurierter Name
    ohne Tag ("llava") meint ":latest"."""
    if not name:
        return False
    wanted = name if ":" in name else f"{name}:latest"
    return any(item == wanted or item == name for item in installed)


CHAT_STOP_SEQUENCES = ("\nNutzer:", "\nUser:", "\nuser\n", "<|im_start|>", "<|im_end|>", "<|eot_id|>")


class LocalLLMService:
    def __init__(self, settings: dict):
        self.base_url = prefer_ipv4_loopback(cfg_get(settings, "local_llm.base_url", "http://localhost:11434"))
        self.enabled = cfg_get(settings, "local_llm.enabled", True)
        self.timeout = cfg_get(settings, "local_llm.timeout_seconds", 40)
        self.cold_start_timeout = cfg_get(settings, "local_llm.cold_start_timeout_seconds", 120)
        self.is_warming_up: bool = False
        # Testkampagne 2026-09-25, real gemessen: ohne num_ctx lädt Ollama 0.34 ein
        # Modell mit seiner VOLLEN Kontextlänge — deepseek-r1:14b (131 072 Token)
        # belegte 35,9 GB statt ~12 GB, lief aus dem 16-GB-VRAM in den RAM und
        # brachte den PC an 0,1 GB freien Speicher; qwen2.5:14b (32 768) füllte mit
        # 15,1 GB den VRAM fast ganz. Mit 16 384 liegen alle drei 14B-Modelle mit
        # 12,0 GB komplett im VRAM, gleiche Geschwindigkeit (38 Token/s). Derselbe
        # Wert für JEDEN Aufruf — ein anderer num_ctx zwingt Ollama zum Neuladen.
        # 0 = Ollama-Standard (nicht empfohlen).
        self.num_ctx = int(cfg_get(settings, "local_llm.num_ctx", 16384) or 0)
        # 4.7/4.1 (2026-09-27, gemessen mit qwen2.5-coder:14b): mit mmap belegt ein geladenes 14B-Modell
        # ~9 GB System-RAM, obwohl es komplett im VRAM liegt — frei blieben 1–2 GB, das Backend wurde
        # früher deshalb mehrfach beendet. Ohne mmap: ~1 GB, gleich schnell, schneller geladen (4 s statt
        # 10 s). Wie num_ctx derselbe Wert für JEDEN Aufruf.
        self.use_mmap = bool(cfg_get(settings, "local_llm.use_mmap", False))
        # 2026-10-23 (Qwen3 14B als Kandidat): Modelle mit Denkmodus denken sonst vor JEDER Antwort — Sekunden mehr
        # im Sprachdialog, und Jevs Ein-Token-Entscheidungen (first_token_distribution) bekämen Denktext.
        self.think = bool(cfg_get(settings, "local_llm.think", False))
        # Live-Test 2026-10-27 (echt): nach 6 min Pause brauchte die erste Antwort 7,1 s statt 3,4 s — Ollama entlädt
        # ohne keep_alive nach 5 min. Der Spielmodus entlädt die Modelle weiterhin ausdrücklich (unload_all).
        self.keep_alive = str(cfg_get(settings, "local_llm.keep_alive", "30m") or "").strip()
        # Beta 3.3: Token-Zahlen der letzten Antwort DIESES Threads (siehe last_usage()).
        self._tls = threading.local()
        # Beta 1.6: RAM-Schutz vor dem Laden eines Modells (siehe memory_guard.py).
        self.memory_guard = memory_guard.MemoryGuard(settings)
        # 2026-09-26: Modellgrößen aus /api/tags für die größenabhängigen RAM-Schwellen.
        self._sizes: dict[str, float] = {}
        self._sizes_at = 0.0
        # Beta 1.3/2.3: TrinityCore hängt hier einen Callback ein
        # (code, **details), damit Warnungen wie "RAM knapp" als verständliche
        # Chat-Meldung beim Nutzer ankommen. Fehlt er, passiert nichts.
        self.on_event = None
        # Grenztest 2026-11-02 (echt): der Ollama-Server hing nach dem Hochfahren, jeder Zug wartete ~10 s auf
        # Verbindungsfehler (zwei Modelle, je /api/ps und /api/chat), bevor die Cloud antwortete. Nach einem
        # „nicht erreichbar“ werden weitere Aufrufe so lange sofort übersprungen; ein erfolgreicher Health-Check
        # (läuft im Hintergrund) hebt das auf. 0 = jedes Mal neu versuchen.
        self.unreachable_skip = max(0.0, float(cfg_get(settings, "local_llm.unreachable_skip_seconds", 15) or 0))
        self._unreachable_until = 0.0

    def _mark_reachable(self, reachable: bool) -> None:
        self._unreachable_until = (time.monotonic() + self.unreachable_skip) if (
            not reachable and self.unreachable_skip > 0) else 0.0

    def _request_error(self, model: str, exc: requests.RequestException) -> LocalLLMError:
        kind = _classify_request_error(exc)
        if kind == "unreachable":
            self._mark_reachable(False)
        return LocalLLMError(f"Ollama-Fehler ({model}): {exc}", kind=kind)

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
            if r.ok:
                self._mark_reachable(True)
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
            self._mark_reachable(True)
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

    def _options(self, extra: dict | None = None) -> dict:
        """Ollama-`options` für jeden Aufruf: immer derselbe num_ctx und use_mmap (siehe __init__)."""
        options = {"num_ctx": self.num_ctx} if self.num_ctx else {}
        options["use_mmap"] = self.use_mmap
        if extra:
            options.update(extra)
        return options

    def _think(self, model: str) -> dict:
        """Ollamas `think` nur für Modelle mit Denkmodus — andere lehnen das Feld ab."""
        family = str(model or "").split(":")[0].split("/")[-1].lower()
        return {"think": self.think} if family.startswith(THINKING_FAMILIES) else {}

    def is_model_loaded(self, model: str) -> bool | None:
        """Öffentlich (2026-09-25): liegt `model` gerade im (V)RAM? None = unbekannt."""
        if not self.enabled:
            return False
        return self._is_model_loaded(model)

    def ensure_memory_for(self, model: str) -> None:
        """Öffentlicher Einstieg für Aufrufer, die Ollama AUSSERHALB von ask()
        ansprechen (VisionService lädt LLaVA über /api/generate, warm_up()
        lädt vorab). Wirft LocalLLMMemoryError, wenn das Laden abgebrochen
        werden soll — Beta 1.6: "vor JEDEM Ollama-Modellladevorgang"."""
        self._guard_before_load(model)

    def model_size_gb(self, model: str) -> float | None:
        """Dateigröße des Modells laut /api/tags in GB (5 min zwischengespeichert),
        None wenn unbekannt — dann gelten die festen RAM-Schwellen."""
        if time.monotonic() - self._sizes_at > 300:
            try:
                r = requests.get(f"{self.base_url}/api/tags", timeout=3)
                if r.ok:
                    self._sizes = {m.get("name", ""): float(m.get("size") or 0) / 1024 ** 3
                                   for m in r.json().get("models", []) if m.get("name")}
                    self._sizes_at = time.monotonic()
            except (requests.RequestException, ValueError, TypeError):
                return None
        for name, size in self._sizes.items():
            if size > 0 and model_installed(model, [name]):
                return size
        return None

    def _guard_before_load(self, model: str) -> None:
        """Beta 1.6: VOR jedem Request, der ein Modell erst laden müsste, den
        verfügbaren RAM prüfen. Ist das Modell schon geladen, kostet der Request
        keinen zusätzlichen Speicher — dann kein Eingriff. Seit 2026-09-26 mit
        der Modellgröße: kleine Modelle brauchen weniger freien Speicher."""
        if not self.memory_guard.enabled:
            return
        if self._is_model_loaded(model) is not False:
            return
        status, available = self.memory_guard.status(self.model_size_gb(model))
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

    def effective_timeout(self) -> float:
        """Verlängert den 40s-Timeout während des Kaltstarts/Warmladens, damit kein unnötiger Cloud-Fallback auslöst."""
        if self.is_warming_up:
            return float(max(self.timeout, self.cold_start_timeout))
        return float(self.timeout)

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
        self.is_warming_up = True
        try:
            # gleiche Lade-Optionen (num_ctx, use_mmap) wie die späteren Anfragen — sonst lädt Ollama sofort neu
            # 2026-10-28: so lange wie echte Anfragen (local_llm.keep_alive) — mit 5 min war das beim Start
            # vorgewärmte Modell wieder kalt, wenn die erste Frage später kam
            payload = {"model": model, "keep_alive": self.keep_alive or "5m", "options": self._options()}
            r = requests.post(f"{self.base_url}/api/generate", json=payload, timeout=self.effective_timeout())
            return r.ok
        except requests.RequestException as exc:
            logger.warning("Warmlade-Versuch für %s fehlgeschlagen: %s", model, exc)
            return False
        finally:
            self.is_warming_up = False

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
        if isinstance(data.get("eval_duration"), (int, float)) and data["eval_duration"] > 0:
            self._tls.usage["eval_seconds"] = data["eval_duration"] / 1e9   # reine Erzeugung, ohne Laden (Deep Local)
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
        response_format: dict | str | None = None,
        options: dict | None = None,
        cancel: Callable[[], bool] | None = None,
    ) -> str:
        """`response_format` (2026-09-25, Jev-Prinzip): JSON-Schema (dict) oder
        "json" — geht als Ollamas `format`-Feld mit, das Modell kann dann nur
        noch schema-konformes JSON erzeugen (constrained decoding, real gegen
        Ollama 0.34 geprüft). `options` (z.B. {"temperature": 0}) geht als
        Ollamas `options`-Feld mit, zusammen mit dem festen `num_ctx` (steht seit
        der Testkampagne 2026-09-25 in JEDEM Aufruf, siehe __init__).

        `timeout` überschreibt `local_llm.timeout_seconds` NUR für diesen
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
        nichts. Scheitert der Stream NACHDEM schon Fragmente an on_chunk()
        gingen (selten — meist scheitert ein Request schon vor dem ersten
        Byte), räumt seit 2026-09-26 der ModelRouter vor dem nächsten Versuch
        über `on_chunk.reset_if_dirty()` die Blase auf (siehe
        TrinityCore._make_stream_broadcaster).

        `cancel` (2026-09-27): für Hintergrundarbeit — die Antwort wird gestreamt, vor
        jedem Fragment wird cancel() gefragt; ist es wahr, schließt der Aufruf die
        Verbindung (Ollama bricht die Generierung ab und ist frei für den Nutzer) und
        wirft LocalLLMError(kind="cancelled")."""
        self._tls.usage = None  # keine Zahlen eines früheren Aufrufs an einer gescheiterten Antwort
        if not self.enabled:
            raise LocalLLMError("local_llm.enabled=false", kind="disabled")
        if self._unreachable_until and time.monotonic() < self._unreachable_until:
            raise LocalLLMError(f"Ollama gerade nicht erreichbar — {model} übersprungen", kind="unreachable")

        self._guard_before_load(model)

        prompt_messages = [{"role": "system", "content": system_prompt}] + messages
        effective_timeout = timeout if timeout is not None else self.timeout
        extra: dict = dict(self._think(model))
        if self.keep_alive:
            extra["keep_alive"] = self.keep_alive
        if response_format is not None:
            extra["format"] = response_format
        merged_options = self._options(options)
        if response_format is None:
            # Live-Test 2026-10-27 (echt): „… kannst du mir sagen, und ich werde sie anpassen.uellend user Ich meinte, ob
            # du …“ — das Modell schrieb eine erfundene Nutzerzeile weiter. Der Kontext nennt die Rollen „Nutzer:“ und
            # „Trinity:“; spätestens dort ist eine Antwort zu Ende.
            merged_options.setdefault("stop", list(CHAT_STOP_SEQUENCES))
        if merged_options:
            extra["options"] = merged_options

        if cancel is not None and cancel():
            raise LocalLLMError(f"Aufruf an {model} abgebrochen, bevor er begann", kind="cancelled")
        if on_chunk is None and cancel is None:
            try:
                r = requests.post(
                    f"{self.base_url}/api/chat",
                    json={"model": model, "messages": prompt_messages, "stream": False, **extra},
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
                raise self._request_error(model, exc) from exc

        try:
            r = requests.post(
                f"{self.base_url}/api/chat",
                json={"model": model, "messages": prompt_messages, "stream": True, **extra},
                timeout=effective_timeout,
                stream=True,
            )
            r.raise_for_status()
            fragments: list[str] = []
            final_line: dict | None = None
            for raw_line in r.iter_lines():
                if cancel is not None and cancel():
                    r.close()   # Verbindung zu -> Ollama bricht die Generierung ab
                    raise LocalLLMError(f"Aufruf an {model} abgebrochen", kind="cancelled")
                if not raw_line:
                    continue
                try:
                    line = json.loads(raw_line)
                except json.JSONDecodeError:
                    continue
                delta = line.get("message", {}).get("content", "")
                if delta:
                    fragments.append(delta)
                    if on_chunk is not None:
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
            raise self._request_error(model, exc) from exc

    def first_token_distribution(
        self,
        model: str,
        system_prompt: str,
        messages: list[dict],
        top_k: int = 10,
        timeout: float | None = None,
        task_type: str = "decision",
    ) -> list[tuple[str, float]]:
        """Jev-Prinzip (2026-09-25): die Wahrscheinlichkeitsverteilung über das
        ERSTE Antwort-Token — [(token, logprob), ...], wahrscheinlichstes zuerst.
        Ollama liefert sie über `logprobs`/`top_logprobs` (real gegen Ollama
        0.34.4 geprüft). Damit sind Entscheidungs-Wahrscheinlichkeiten echte
        Modell-Wahrscheinlichkeiten statt einer vom Modell behaupteten Zahl
        ("confidence": 0.99 ist bei kleinen Modellen reine Erfindung).

        Nur ein einziges Token wird erzeugt (num_predict=1, temperature=0) — der
        Aufruf ist dadurch sehr kurz. Wirft LocalLLMError wie ask()."""
        self._tls.usage = None
        if not self.enabled:
            raise LocalLLMError("local_llm.enabled=false", kind="disabled")
        self._guard_before_load(model)
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system_prompt}] + messages,
            "stream": False,
            "logprobs": True,
            "top_logprobs": max(1, min(int(top_k), 20)),
            "options": self._options({"num_predict": 1, "temperature": 0}),
            **self._think(model),
        }
        try:
            r = requests.post(
                f"{self.base_url}/api/chat", json=payload, timeout=timeout if timeout is not None else self.timeout,
            )
            r.raise_for_status()
            data = r.json()
        except requests.RequestException as exc:
            raise self._request_error(model, exc) from exc
        except ValueError as exc:
            raise LocalLLMError(f"Ollama-Antwort ({model}) ist kein JSON") from exc
        entries = data.get("logprobs") or []
        if not entries or not isinstance(entries[0], dict):
            # Ältere Ollama-Versionen kennen logprobs nicht — dann gibt es nur das
            # erzeugte Token selbst, ohne echte Verteilung.
            raise LocalLLMError(f"Ollama liefert für {model} keine logprobs (Ollama zu alt?)")
        first = entries[0]
        pairs = [
            (str(item.get("token", "")), float(item.get("logprob", float("-inf"))))
            for item in (first.get("top_logprobs") or [first])
            if isinstance(item, dict)
        ]
        self._log_tokens(model, data, task_type)
        return sorted(pairs, key=lambda pair: pair[1], reverse=True)

    def loaded_models(self) -> list[str]:
        """Namen der gerade laut /api/ps geladenen Modelle (leer bei Fehler) —
        der Fugu-Router rechnet damit die Kosten eines Modellwechsels ein."""
        if not self.enabled:
            return []
        try:
            r = requests.get(f"{self.base_url}/api/ps", timeout=3)
            if not r.ok:
                return []
            return [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
        except (requests.RequestException, ValueError):
            return []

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
