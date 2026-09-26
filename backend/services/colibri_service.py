"""
ColibriService — Colibri (https://github.com/JustVugg/colibri) als optionaler
LLM-Endpunkt (TRINITY_Zieldatei.md "Colibri Integration"; Nutzer-Auftrag
2026-09-25).

Colibri ist eine Inferenz-Engine in reinem C für sehr große MoE-Modelle
(GLM-5.2 mit 744B Parametern): die dichten Teile liegen im RAM, die 21.504
Experten werden pro Token von der NVMe-SSD gestreamt. `coli serve --model
<ordner>` startet einen OpenAI-kompatiblen Server (Standard-Port 8000):

    POST /v1/chat/completions   Text (auch als Server-Sent-Events-Stream)
    POST /v1/brio               Wahrscheinlichkeiten über feste Optionen
    GET  /health, /v1/models

Laut README braucht GLM-5.2 ~372 GB Plattenplatz und mind. 16 GB RAM (24 GB
komfortabel); gemessen werden 0,05-0,1 Token/s auf einem 25-GB-Rechner und
~1-2 Token/s auf starker Hardware. Deshalb:

- `colibri.enabled` ist standardmäßig aus (Regel 9).
- Der ModelRouter nimmt Colibri nur für ausdrücklich erlaubte, nicht
  zeitkritische task_types (`colibri.allowed_task_types`) und nie in einem
  live gestellten Turn (außer `colibri.allow_interactive`).
- `base_url` darf auf einen anderen Rechner im Netz zeigen — so läuft
  GLM-5.2 dort, wo RAM und SSD reichen, und Trinity nutzt es von hier aus.
- Mit `auto_start` startet Trinity `coli serve` selbst (vorher RAM-Prüfung)
  und beendet den Prozess nach `idle_stop_minutes` ohne Anfrage wieder.

Jeder Aufruf landet als `colibri_call` in logs/interactions.json (Regel 3,
nur Metadaten) und mit Token-Zahlen in logs/tokens.json. Fehler kommen als
ColibriError mit `kind` — der ModelRouter fängt sie ab und macht lokal weiter
(Regel 4).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from backend.services import memory_guard as memory_guard_module
from backend.services import self_optimize, token_log
from backend.services.config import get as cfg_get
from backend.services.decisions import strip_think

logger = logging.getLogger("trinity.colibri_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_PATH = PROJECT_ROOT / "logs" / "colibri.log"

DEFAULT_ALLOWED_TASK_TYPES = ["deep", "goal_planning", "goal_review", "fugu_thinker"]
# Richtwerte aus der Colibri-README (Stand 2026-09) — nur für den Hardware-Hinweis.
MODEL_REQUIREMENTS_GB = {
    "glm-5.2": (372, 16), "glm-5.3": (419, 16), "glm-5.3-flash": (195, 25), "deepseek-v4-flash": (167, 16),
    "qwen3.6": (20, 24), "olmoe": (7, 8),
}


class ColibriError(Exception):
    """`kind`: disabled | not_configured | unreachable | not_started | memory |
    timeout | bad_request | empty | error"""

    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind


def _terminate_tree(proc: subprocess.Popen, timeout: float = 15.0) -> None:
    """Beendet den Prozess SAMT Kindprozessen. Unter Windows startet coli.cmd
    die eigentliche Engine als Kind von cmd.exe — nur cmd.exe zu beenden ließe
    die Engine (viele GB RAM) weiterlaufen."""
    try:
        import psutil

        parent = psutil.Process(proc.pid)
        family = parent.children(recursive=True) + [parent]
        for member in family:
            try:
                member.terminate()
            except psutil.Error:
                pass
        _gone, alive = psutil.wait_procs(family, timeout=timeout)
        for member in alive:
            try:
                member.kill()
            except psutil.Error:
                pass
        return
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001 — dann der einfache Weg
        logger.debug("Prozessbaum per psutil nicht beendbar: %s", exc)
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        proc.terminate()
    try:
        proc.wait(timeout=timeout)
    except Exception:  # noqa: BLE001
        proc.kill()


def _requirements_for(model: str) -> tuple[int, int] | None:
    name = (model or "").strip().lower()
    for key, value in MODEL_REQUIREMENTS_GB.items():
        if name.startswith(key):
            return value
    return None


class ColibriService:
    def __init__(self, settings: dict, memory_guard=None):
        self.enabled = bool(cfg_get(settings, "colibri.enabled", False))
        self.base_url = str(cfg_get(settings, "colibri.base_url", "http://127.0.0.1:8000") or "http://127.0.0.1:8000").rstrip("/")
        self.model = str(cfg_get(settings, "colibri.model", "glm-5.2") or "glm-5.2")
        self.ssd_path = str(cfg_get(settings, "colibri.ssd_path", "") or "")
        self.binary_path = str(cfg_get(settings, "colibri.binary_path", "") or "")
        self.auto_start = bool(cfg_get(settings, "colibri.auto_start", False))
        extra = cfg_get(settings, "colibri.extra_args", []) or []
        self.extra_args = [str(a) for a in extra] if isinstance(extra, list) else []
        self.startup_timeout = float(cfg_get(settings, "colibri.startup_timeout_seconds", 900) or 900)
        self.idle_stop_minutes = float(cfg_get(settings, "colibri.idle_stop_minutes", 30) or 0)
        self.request_timeout = float(cfg_get(settings, "colibri.request_timeout_seconds", 3600) or 3600)
        self.max_tokens = int(cfg_get(settings, "colibri.max_tokens", 1024) or 1024)
        allowed = cfg_get(settings, "colibri.allowed_task_types", DEFAULT_ALLOWED_TASK_TYPES)
        self.allowed_task_types = [str(t) for t in allowed] if isinstance(allowed, list) else list(DEFAULT_ALLOWED_TASK_TYPES)
        self.allow_interactive = bool(cfg_get(settings, "colibri.allow_interactive", False))
        self.min_free_ram_gb = float(cfg_get(settings, "colibri.min_free_ram_gb", 16) or 0)
        self.api_key = str(cfg_get(settings, "colibri.api_key", "") or "")
        self.memory_guard = memory_guard or memory_guard_module.MemoryGuard(settings)
        self._proc: subprocess.Popen | None = None
        self._proc_lock = threading.Lock()
        self._log_file = None
        self._last_used = 0.0
        # Laufende Anfragen: solange eine läuft (bei GLM-5.2 u.U. eine Stunde),
        # darf die Leerlauf-Abschaltung den Server nie beenden.
        self._active_requests = 0
        self.last_error: str | None = None

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _ping(self, timeout: float = 3.0) -> bool:
        try:
            r = requests.get(f"{self.base_url}/health", timeout=timeout, headers=self._headers())
            return r.ok
        except requests.RequestException:
            return False

    def allows(self, task_type: str, interactive: bool = False) -> bool:
        if not self.enabled:
            return False
        if interactive and not self.allow_interactive:
            return False
        return "*" in self.allowed_task_types or task_type in self.allowed_task_types

    def managed_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def health(self) -> dict:
        """Ein Blick auf den Server — nie eine Exception."""
        info: dict[str, Any] = {
            "enabled": self.enabled, "base_url": self.base_url, "model": self.model,
            "reachable": False, "models": [], "managed": self.managed_running(),
        }
        if not self.enabled:
            return info
        info["reachable"] = self._ping()
        if info["reachable"]:
            try:
                r = requests.get(f"{self.base_url}/v1/models", timeout=5, headers=self._headers())
                if r.ok:
                    info["models"] = [m.get("id", "") for m in r.json().get("data", []) if isinstance(m, dict)]
            except (requests.RequestException, ValueError):
                pass
        return info

    def hardware_check(self) -> dict:
        """Passt das Modell auf diesen Rechner? Nur ein Hinweis für das Panel —
        bei einem entfernten Server (base_url nicht lokal) sagt das nichts."""
        needs = _requirements_for(self.model)
        ram_total = None
        try:
            import psutil

            ram_total = round(psutil.virtual_memory().total / 1024 ** 3, 1)
        except Exception:  # noqa: BLE001 — psutil optional (Regel 10)
            pass
        disk_free = None
        probe = Path(self.ssd_path) if self.ssd_path else PROJECT_ROOT
        try:
            anchor = probe if probe.exists() else Path(probe.anchor or PROJECT_ROOT.anchor)
            disk_free = round(shutil.disk_usage(anchor).free / 1024 ** 3, 1)
        except OSError:
            pass
        host = (urlparse(self.base_url).hostname or "").lower()
        local = host in ("127.0.0.1", "localhost", "::1", "")
        verdict = "unbekannt"
        if needs and local:
            disk_needed, ram_needed = needs
            model_present = bool(self.ssd_path) and Path(self.ssd_path).is_dir()
            ram_ok = ram_total is None or ram_total >= ram_needed
            disk_ok = model_present or disk_free is None or disk_free >= disk_needed
            verdict = "ok" if (ram_ok and disk_ok) else "zu_klein"
        return {
            "model": self.model, "ram_total_gb": ram_total, "disk_free_gb": disk_free,
            "needs_disk_gb": needs[0] if needs else None, "needs_ram_gb": needs[1] if needs else None,
            "local_server": local, "verdict": verdict,
        }

    def status(self) -> dict:
        return {
            **self.health(),
            "auto_start": self.auto_start,
            "binary_configured": bool(self.binary_path),
            "ssd_path": self.ssd_path,
            "allowed_task_types": list(self.allowed_task_types),
            "allow_interactive": self.allow_interactive,
            "hardware": self.hardware_check(),
            "last_error": self.last_error,
        }

    # ------------------------------------------------------------------
    # Prozess-Lebenszyklus (nur mit auto_start)
    # ------------------------------------------------------------------
    def _command(self) -> list[str]:
        parsed = urlparse(self.base_url)
        cmd = [self.binary_path, "serve", "--model", self.ssd_path,
               "--host", parsed.hostname or "127.0.0.1", "--port", str(parsed.port or 8000), *self.extra_args]
        if os.name == "nt" and self.binary_path.lower().endswith((".cmd", ".bat")):
            # CreateProcess startet Batch-Dateien nur über cmd.exe zuverlässig.
            cmd = ["cmd.exe", "/c", *cmd]
        return cmd

    def ensure_running(self) -> None:
        """Erreichbar -> sofort zurück. Sonst (nur mit auto_start) `coli serve`
        starten und bis `startup_timeout_seconds` auf /health warten. Wirft
        ColibriError, wenn der Server danach nicht antwortet."""
        if self._ping():
            return
        if not self.auto_start:
            raise ColibriError(f"Colibri antwortet nicht unter {self.base_url} (auto_start ist aus).", kind="unreachable")
        if not self.binary_path or not self.ssd_path:
            raise ColibriError(
                "Colibri-Autostart braucht colibri.binary_path (coli.cmd) und colibri.ssd_path (Modellordner).",
                kind="not_configured",
            )
        with self._proc_lock:
            if not self.managed_running():
                status, available = self.memory_guard.status()
                if available is not None and self.min_free_ram_gb and available < self.min_free_ram_gb:
                    raise ColibriError(
                        f"Zu wenig freier Arbeitsspeicher für Colibri ({available:.1f} GB frei, "
                        f"{self.min_free_ram_gb:.0f} GB nötig).", kind="memory",
                    )
                LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
                log_file = open(LOG_PATH, "ab")  # noqa: SIM115 — bleibt für die Lebensdauer des Prozesses offen
                self._last_used = time.monotonic()  # ein gerade startender Server ist nicht "untätig"
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
                try:
                    self._proc = subprocess.Popen(
                        self._command(), stdout=log_file, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                        creationflags=flags,
                    )
                except OSError as exc:
                    log_file.close()
                    raise ColibriError(f"Colibri konnte nicht gestartet werden: {exc}", kind="not_started") from exc
                self._log_file = log_file
                logger.info("Colibri gestartet (pid %s): %s", self._proc.pid, " ".join(self._command()))
                self_optimize.log_event("colibri_process", event="start", pid=self._proc.pid, model=self.model)
            proc = self._proc
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self._ping(timeout=2.0):
                return
            if proc is not None and proc.poll() is not None:
                raise ColibriError(
                    f"Colibri hat sich beim Start beendet (Exit-Code {proc.returncode}) — siehe logs/colibri.log.",
                    kind="not_started",
                )
            time.sleep(2.0)
        raise ColibriError(f"Colibri ist nach {self.startup_timeout:.0f}s noch nicht bereit.", kind="timeout")

    def stop(self, reason: str = "manual") -> bool:
        """Beendet nur einen Prozess, den Trinity selbst gestartet hat."""
        with self._proc_lock:
            proc = self._proc
            self._proc = None
            log_file, self._log_file = self._log_file, None
        try:
            if proc is None or proc.poll() is not None:
                return False
            _terminate_tree(proc)
        finally:
            if log_file is not None:
                log_file.close()
        logger.info("Colibri beendet (%s)", reason)
        self_optimize.log_event("colibri_process", event="stop", reason=reason)
        return True

    def maybe_stop_idle(self) -> bool:
        """Vom Hintergrund-Loop aufgerufen: gibt RAM wieder frei, wenn der selbst
        gestartete Server `idle_stop_minutes` lang nichts zu tun hatte."""
        if not self.idle_stop_minutes or not self.managed_running() or self._active_requests > 0:
            return False
        if time.monotonic() - self._last_used < self.idle_stop_minutes * 60:
            return False
        return self.stop(reason="idle")

    # ------------------------------------------------------------------
    # Aufrufe
    # ------------------------------------------------------------------
    def chat(
        self,
        messages: list[dict],
        system_prompt: str | None = None,
        model: str | None = None,
        max_tokens: int | None = None,
        timeout: float | None = None,
        on_chunk: Callable[[str], None] | None = None,
        task_type: str = "deep",
    ) -> dict:
        """{"text", "model", "usage": {"input","output"}, "latency_ms"} oder ColibriError."""
        if not self.enabled:
            raise ColibriError("Colibri ist deaktiviert (colibri.enabled).", kind="disabled")
        started = time.monotonic()
        model_name = (model or "").strip() or self.model
        self._active_requests += 1
        try:
            self.ensure_running()
            self._last_used = time.monotonic()
            chat_messages = ([{"role": "system", "content": system_prompt}] if system_prompt else []) + [
                {"role": m.get("role", "user"), "content": m["content"]}
                for m in messages if isinstance(m, dict) and isinstance(m.get("content"), str)
            ]
            payload = {
                "model": model_name, "messages": chat_messages,
                "max_tokens": int(max_tokens or self.max_tokens), "stream": on_chunk is not None,
            }
            read_timeout = float(timeout) if timeout else self.request_timeout
            if on_chunk is None:
                r = requests.post(
                    f"{self.base_url}/v1/chat/completions", json=payload, timeout=(10, read_timeout), headers=self._headers(),
                )
                r.raise_for_status()
                data = r.json()
                choices = data.get("choices") or []
                text = (choices[0].get("message", {}) or {}).get("content", "") if choices else ""
                usage = data.get("usage") or {}
            else:
                text, usage = self._stream(payload, read_timeout, on_chunk)
            text = strip_think(text or "")
            if not text:
                raise ColibriError("Colibri hat eine leere Antwort geliefert.", kind="empty")
        except ColibriError as exc:
            self.last_error = exc.kind
            self._log_call(model_name, task_type, started, ok=False, error_kind=exc.kind)
            raise
        except requests.Timeout as exc:
            if isinstance(exc, requests.ConnectTimeout):  # erbt von Timeout UND ConnectionError
                self.last_error = "unreachable"
                self._log_call(model_name, task_type, started, ok=False, error_kind="unreachable")
                raise ColibriError(f"Colibri ist unter {self.base_url} nicht erreichbar.", kind="unreachable") from exc
            self.last_error = "timeout"
            self._log_call(model_name, task_type, started, ok=False, error_kind="timeout")
            raise ColibriError("Colibri hat nicht rechtzeitig geantwortet.", kind="timeout") from exc
        except requests.ConnectionError as exc:
            self.last_error = "unreachable"
            self._log_call(model_name, task_type, started, ok=False, error_kind="unreachable")
            raise ColibriError(f"Colibri ist unter {self.base_url} nicht erreichbar.", kind="unreachable") from exc
        except (requests.RequestException, ValueError, KeyError, AttributeError) as exc:
            kind = "bad_request" if getattr(getattr(exc, "response", None), "status_code", 0) in (400, 404, 422) else "error"
            self.last_error = kind
            self._log_call(model_name, task_type, started, ok=False, error_kind=kind)
            raise ColibriError(f"Colibri-Aufruf fehlgeschlagen: {str(exc)[:160]}", kind=kind) from exc
        finally:
            self._active_requests -= 1
            self._last_used = time.monotonic()

        self.last_error = None
        tokens_in = token_log.as_count(usage.get("prompt_tokens", 0)) if isinstance(usage, dict) else 0
        tokens_out = token_log.as_count(usage.get("completion_tokens", 0)) if isinstance(usage, dict) else 0
        try:
            token_log.log_usage(model=model_name, input_tokens=tokens_in, output_tokens=tokens_out,
                                task_type=task_type, source=f"colibri-{model_name}")
        except Exception as exc:  # noqa: BLE001 — Logging darf keine Antwort verhindern
            logger.debug("Token-Log für Colibri fehlgeschlagen: %s", exc)
        self._log_call(model_name, task_type, started, ok=True, tokens_in=tokens_in, tokens_out=tokens_out)
        return {
            "text": text, "model": model_name, "usage": {"input": tokens_in, "output": tokens_out},
            "latency_ms": int((time.monotonic() - started) * 1000),
        }

    def _stream(self, payload: dict, read_timeout: float, on_chunk) -> tuple[str, dict]:
        r = requests.post(
            f"{self.base_url}/v1/chat/completions", json=payload, timeout=(10, read_timeout), stream=True,
            headers=self._headers(),
        )
        r.raise_for_status()
        parts: list[str] = []
        usage: dict = {}
        for raw in r.iter_lines():
            if not raw:
                continue
            line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if body == "[DONE]":
                break
            try:
                event = json.loads(body)
            except json.JSONDecodeError:
                continue
            if isinstance(event.get("usage"), dict):
                usage = event["usage"]
            for choice in event.get("choices") or []:
                delta = (choice.get("delta") or {}).get("content") or ""
                if delta:
                    parts.append(delta)
                    try:
                        on_chunk(delta)
                    except Exception as exc:  # noqa: BLE001 — ein kaputter Callback darf den Stream nicht abwürgen
                        logger.debug("on_chunk-Callback fehlgeschlagen: %s", exc)
            self._last_used = time.monotonic()
        return "".join(parts), usage

    def brio(self, question: str, options: list[str], state: str = "", model: str | None = None, timeout: float = 120.0) -> dict:
        """Colibri-"Brio": Wahrscheinlichkeiten über geschlossene Optionen statt
        Text. {"probabilities": [p je Option in Reihenfolge], "entropy": float}."""
        if not self.enabled:
            raise ColibriError("Colibri ist deaktiviert (colibri.enabled).", kind="disabled")
        self._active_requests += 1
        try:
            self.ensure_running()
        except ColibriError:
            self._active_requests -= 1
            raise
        self._last_used = time.monotonic()
        payload = {"model": model or self.model, "state": state or "", "question": question, "options": list(options)}
        try:
            r = requests.post(f"{self.base_url}/v1/brio", json=payload, timeout=(10, timeout), headers=self._headers())
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError) as exc:
            raise ColibriError(f"Colibri-Brio fehlgeschlagen: {str(exc)[:160]}", kind="error") from exc
        finally:
            self._active_requests -= 1
            self._last_used = time.monotonic()
        # Die echte Engine (v1.12.1, Live-Test 2026-09-26) antwortet mit
        # {"object": "brio.choice", "answer", "entropy", "choices": [{"option", "p", ...}]},
        # nach p sortiert — nicht in der Reihenfolge der Optionen.
        raw = data.get("probabilities", data.get("probs", data.get("distribution", data.get("choices"))))
        if isinstance(raw, dict):
            raw = [raw.get(option, 0.0) for option in options]
        if isinstance(raw, list) and raw and isinstance(raw[0], dict):
            by_option = {str(item.get("option")): item.get("p", item.get("probability", 0.0)) for item in raw}
            raw = [by_option.get(option, 0.0) for option in options]
        if not isinstance(raw, list) or len(raw) != len(options):
            raise ColibriError("Colibri-Brio lieferte keine Verteilung über die Optionen.", kind="error")
        probabilities = [max(0.0, float(p)) for p in raw]
        return {"probabilities": probabilities, "entropy": float(data.get("entropy", 0.0) or 0.0)}

    def test(self) -> dict:
        """Test-Knopf im Models-Panel: Erreichbarkeit + ein Mini-Aufruf. Nie eine Exception."""
        if not self.enabled:
            return {"ok": False, "message": "Colibri ist deaktiviert (colibri.enabled in settings.json)."}
        try:
            result = self.chat([{"role": "user", "content": "Antworte nur mit: OK"}], max_tokens=4, timeout=600, task_type="colibri_test")
        except ColibriError as exc:
            return {"ok": False, "kind": exc.kind, "message": str(exc)}
        return {"ok": True, "message": f"Antwort in {result['latency_ms'] / 1000:.1f} s von {result['model']}: {result['text'][:60]}"}

    def _log_call(self, model, task_type, started, ok, error_kind=None, tokens_in=0, tokens_out=0) -> None:
        self_optimize.log_event(
            "colibri_call", model=model, task_type=task_type, ok=ok, error_kind=error_kind,
            latency_ms=int((time.monotonic() - started) * 1000), tokens_in=tokens_in, tokens_out=tokens_out,
        )
