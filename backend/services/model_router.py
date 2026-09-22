"""
ModelRouter — zentrale Routing-Logik (Zieldatei Block 9, KERN — löst die
alte, hartkodierte CLAUDE.md-Tabelle ab):

    llm_routing.<task_type> in settings.json entscheidet, WELCHES Modell
    zuerst versucht wird — settings.json ist die einzige Konfigurationsstelle
    (Regel 9.1.2), kein Hardcoding der Zuordnung im Code. `task_type`
    "chat" (der im Rest des Codes noch verbreitete generische Wert) und
    jeder unbekannte Wert fallen auf den `default`-Eintrag zurück.

Fallback-Kette (9.1.3), aber je nach aufgelöstem Ziel unterschiedlich:
    Ziel = "claude" (research/complex): Claude zuerst -> bei Fehler/nicht
        konfiguriert/Budget erschöpft lokal weiter (primär -> sekundär) statt
        einfach nichts zu tun (Regel 4: nie ganz aufgeben).
    Ziel = code_model: NUR versucht wenn `code_model_enabled` UND laut
        Ollamas eigener /api/ps genug VRAM frei erscheint (9.3.11/12) — sonst
        UND bei Fehlschlag direkt Qwen (primär), NICHT Claude (9.3.12
        ausdrücklich: "nicht auf Claude API"). Schlägt auch Qwen fehl, bleibt
        die generische Kette (sekundär -> Claude) als allerletztes Netz.
    Ziel = primär/sekundär/ein sonstiger lokaler Name: Ziel zuerst, dann das
        jeweils andere lokale Modell, dann Claude (bisheriges Verhalten,
        nur jetzt aus der Tabelle statt hartkodiert "primär, dann sekundär").

Jeder Agent/Orchestrator ruft ausschließlich `ModelRouter.ask()` auf — nie
direkt LLMService oder LocalLLMService (Regel 1).

Phase 11 Feature 1 (Codebase-RAG, "Trinity kennt sich selbst"): bei
task_type=="code" hängt `_augment_with_rag_context()` relevante Ausschnitte
aus Trinitys eigenem Quellcode an den System-Prompt (siehe
codebase_rag.py) — optional, ohne codebase_rag-Instanz oder ohne Index
unverändertes Verhalten.
"""
from __future__ import annotations

import contextlib
import contextvars
import logging
import threading

from backend.services.config import get as cfg_get
from backend.services.llm_service import LLMService, FALLBACK_TEXT
from backend.services.local_llm_service import LocalLLMError, LocalLLMService

logger = logging.getLogger("trinity.model_router")

CLAUDE_TARGET = "claude"

# Beta 2.3: Meldungen wie "Das lokale Modell braucht länger als erwartet — ich
# wechsle auf Claude." sollen NUR bei Anfragen erscheinen, die der Nutzer selbst
# gestellt hat — nicht bei den vielen Hintergrund-Aufrufen (Fakt-Extraktion,
# Kontext-Auswahl, Selbstentwicklung), deren Timeouts ihn nichts angehen.
# Ein ContextVar statt eines Parameters: ask() behält seine Signatur, und der
# Kontext gilt genau für den Thread, der ihn setzt.
_INTERACTIVE_TURN: contextvars.ContextVar[bool] = contextvars.ContextVar("trinity_interactive_turn", default=False)


@contextlib.contextmanager
def interactive_turn():
    """`with interactive_turn(): router.ask(...)` markiert den Aufruf als vom
    Nutzer ausgelöst — nur dann meldet der Router Timeouts/Wechsel im Chat."""
    token = _INTERACTIVE_TURN.set(True)
    try:
        yield
    finally:
        _INTERACTIVE_TURN.reset(token)


def _without_apology(on_chunk):
    """Beta: LLMService schickt im Fehlerfall (kein Key, Budget leer, API-Fehler) den Platzhalter
    FALLBACK_TEXT als Text-Fragment an den Streaming-Callback. Der Router macht danach aber mit einem
    lokalen Modell weiter — der Nutzer würde "Entschuldige, ich habe gerade keine Verbindung zu Claude."
    in der Chat-Blase sehen (bei Recherche-Fragen ohne Key sogar mit der lokalen Antwort dahinter),
    bis die Endfassung es ersetzt. Echte Fragmente laufen unverändert durch."""
    def _forward(delta):
        if delta == FALLBACK_TEXT:
            return
        on_chunk(delta)

    return _forward


class ModelRouter:
    def __init__(
        self, settings: dict, llm_service: LLMService, local_llm_service: LocalLLMService, codebase_rag=None,
    ):
        self.llm = llm_service
        self.local = local_llm_service
        # Phase 11 Feature 1 (Codebase-RAG, "Trinity kennt sich selbst") —
        # optional (Default None): TrinityCore übergibt eine echte
        # CodebaseRAG-Instanz, Tests/andere Aufrufer dürfen den Parameter
        # weglassen (gleicher Präzedenzfall wie vision_service/image_gen_
        # service im Orchestrator). Siehe _augment_with_rag_context().
        self.codebase_rag = codebase_rag
        self.primary_model = cfg_get(settings, "local_llm.primary_model", "qwen2.5:14b")
        self.fallback_model = cfg_get(settings, "local_llm.fallback_model", "deepseek-r1:14b")
        self.code_model = cfg_get(settings, "local_llm.code_model", "qwen2.5-coder:14b")

        # Eingebaute Defaults (nicht hartkodiertes ROUTING-VERHALTEN, sondern
        # nur ein sinnvoller Ausgangspunkt, falls settings.json llm_routing
        # nicht oder nur teilweise setzt — z.B. ältere Configs/Tests ohne den
        # neuen Block, oder ein Nutzer der nur EINEN Eintrag überschreiben
        # will). Explizite settings.json-Einträge gewinnen immer (9.1.2:
        # llm_routing bleibt die einzige *Konfigurationsstelle*, das hier ist
        # nur das Verhalten wenn dort schlicht nichts steht).
        default_routing = {
            "quick": self.primary_model, "default": self.primary_model,
            "briefing": self.primary_model, "email": self.primary_model,
            "reasoning": self.fallback_model, "decision": self.fallback_model,
            "code": self.code_model,
            "research": CLAUDE_TARGET, "complex": CLAUDE_TARGET,
        }
        configured_routing = cfg_get(settings, "llm_routing", {}) or {}
        self.routing = {**default_routing, **configured_routing}
        self.code_model_enabled = cfg_get(settings, "llm_routing.code_model_enabled", True)
        # VRAM-Budget für die Code-Modell-Gate (9.3.11) — real aus Ollamas
        # eigener /api/ps-Antwort (size_vram je geladenem Modell) berechnet,
        # kein externes GPU-Tool nötig (rocm-smi ist unter Windows in diesem
        # Projekt nicht verfügbar, siehe STATUS.md Phase 7). total/estimated
        # in GB konfigurierbar statt hartkodiert, falls sich die Hardware
        # ändert oder die Schätzung daneben liegt.
        self._total_vram_bytes = cfg_get(settings, "llm_routing.total_vram_gb", 16) * 1_000_000_000
        self._estimated_model_vram_bytes = cfg_get(settings, "llm_routing.estimated_model_vram_gb", 15) * 1_000_000_000
        self._vram_safety_margin = cfg_get(settings, "llm_routing.vram_safety_margin", 0.95)
        # STATUS.md "Bekannte Probleme": lokale Fehlermeldung 40s
        # (local_llm.timeout_seconds) ist speziell für den Selbstentwicklungs-
        # Pfad (langer Analyse-Prompt in generate_structured_suggestion(),
        # gelegentlich auch die Codegen-Antwort) real zu knapp. Betrifft
        # bewusst NUR die beiden Aufrufer, die extended_timeout=True setzen
        # (self_optimize.py, code_gen_service.py) — der normale Chat-Pfad
        # bleibt bei den dokumentierten 40s.
        self.self_dev_timeout = cfg_get(settings, "local_llm.self_dev_timeout_seconds", 180)
        # Beta 1.3: WARUM der letzte ask()-Aufruf DIESES Threads keine echte
        # Antwort lieferte (siehe last_failure()). Thread-lokal statt im
        # Rückgabewert, weil ask() aus mehreren Threads gleichzeitig läuft
        # (Stufe 1/Stufe 2, Fakt-Extraktion) und weil bestehende Aufrufer/
        # Tests bei Erfolg ein exaktes {'text','source'}-Dict erwarten.
        self._tls = threading.local()
        # Beta 2.3: TrinityCore setzt hier (code, **details) — siehe _emit().
        self.on_event = None

    # ------------------------------------------------------------------
    def last_failure(self) -> dict:
        """Ursachen des letzten ask()-Aufrufs im AUFRUFENDEN Thread:
        {'local': [kind, ...], 'claude': reason | None}. `kind` ist die
        LocalLLMError.kind (unreachable | timeout | model_missing | memory |
        disabled | other), `claude` der LLMService.last_error (not_configured |
        budget | auth | rate_limit | connection | error). Leer/None wenn nichts
        schiefging. TrinityCore nutzt das, um bei source=='fallback' eine
        verständliche Meldung statt "keine Verbindung zu Claude" zu geben."""
        failure = getattr(self._tls, "failure", None) or {}
        return {"local": list(failure.get("local", [])), "claude": failure.get("claude")}

    def _claude_available(self) -> bool:
        """True nur, wenn Claude als nächste Stufe WIRKLICH antworten könnte."""
        available = getattr(self.llm, "available", None)
        try:
            return bool(available()) if callable(available) else bool(getattr(self.llm, "configured", False))
        except Exception:  # noqa: BLE001 — Regel 4: im Zweifel nichts versprechen
            return False

    def _emit_timeout(self, model: str, more_local: bool) -> None:
        """Beta 2.3: das lokale Modell hat das Zeitlimit gerissen -> dem Nutzer
        sagen, was jetzt passiert (anderes lokales Modell / Claude / nichts)."""
        callback = self.on_event
        if callback is None or not _INTERACTIVE_TURN.get():
            return
        next_step = "local" if more_local else ("claude" if self._claude_available() else "none")
        try:
            callback("local_timeout", model=model, next=next_step)
        except Exception as exc:  # noqa: BLE001 — eine Meldung darf nie eine Antwort verhindern
            logger.debug("on_event-Callback fehlgeschlagen: %s", exc)

    def _reset_failure(self) -> None:
        self._tls.failure = {"local": [], "claude": None}

    def _note_local_failure(self, exc: Exception) -> None:
        kind = getattr(exc, "kind", "other")
        failure = getattr(self._tls, "failure", None)
        if failure is not None and isinstance(kind, str):
            failure["local"].append(kind)

    def _note_claude_failure(self) -> None:
        reason = getattr(self.llm, "last_error", None)
        failure = getattr(self._tls, "failure", None)
        if failure is not None:
            failure["claude"] = reason if isinstance(reason, str) else "error"

    # ------------------------------------------------------------------
    def _resolve_target(self, task_type: str) -> str:
        return self.routing.get(task_type) or self.routing.get("default") or self.primary_model

    @staticmethod
    def _last_user_message(messages: list[dict]) -> str:
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get("role") == "user" and isinstance(msg.get("content"), str):
                return msg["content"]
        return ""

    def _augment_with_rag_context(self, system_prompt: str, messages: list[dict]) -> str:
        """Phase 11 Feature 1: bei task_type=='code' hängt CodebaseRAG die
        relevantesten eigenen Code-Ausschnitte an den System-Prompt an
        (Auftrag: "TRINITY CODEBASE CONTEXT:\\n{chunks}\\n\\nNutze diesen
        Kontext..."), damit Trinity über ihren eigenen Code tatsächlich
        Bescheid weiß statt zu raten. codebase_rag.get_context_for_prompt()
        gibt selbst None zurück, wenn kein Index existiert oder kein Treffer
        über der Relevanzschwelle liegt (siehe dort) — hier zusätzlich
        try/except (Regel 4): RAG darf eine Code-Antwort NIE verhindern."""
        try:
            query = self._last_user_message(messages)
            if not query:
                return system_prompt
            context = self.codebase_rag.get_context_for_prompt(query)
            if not context:
                return system_prompt
            return f"{system_prompt}\n\n{context}"
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("RAG-Kontext konnte nicht ergänzt werden: %s", exc)
            return system_prompt

    def _code_model_vram_ok(self) -> bool:
        """9.3.11: "Trinity prüft vor dem Laden: ollama ps + freier VRAM".
        Ein zusätzliches 14B-Modell braucht auf der Referenz-Hardware (RX
        6800 XT, 16GB) real gemessen ~15GB VRAM (STATUS.md Phase 8) — ist
        schon etwas geladen, passt kein zweites 14B-Modell mehr gleichzeitig
        drauf. True bei jedem Fehler beim Prüfen selbst (Regel 4) — im
        Zweifel wird der Ladeversuch nicht grundlos verhindert."""
        try:
            used = self.local.loaded_vram_bytes()
            budget = self._total_vram_bytes * self._vram_safety_margin
            return (used + self._estimated_model_vram_bytes) <= budget
        except Exception as exc:  # noqa: BLE001 — Regel 4: im Zweifel nicht grundlos verhindern
            logger.debug("VRAM-Check fehlgeschlagen, versuche Code-Modell trotzdem: %s", exc)
            return True

    # ------------------------------------------------------------------
    def _try_local(
        self,
        model: str,
        system_prompt: str,
        messages: list[dict],
        task_type: str,
        timeout: float | None = None,
        on_chunk=None,
        more_local: bool = False,
    ) -> dict | None:
        try:
            # `timeout`/`on_chunk` nur mitschicken wenn wirklich gesetzt
            # (extended_timeout/Block A1 Streaming) — hält den Normalfall-
            # Aufruf identisch zur bisherigen Signatur (kein unnötiges
            # timeout=None/on_chunk=None auf jedem einzelnen Chat-Aufruf,
            # das würde bestehende exakte call-Assertions brechen).
            kwargs = {"task_type": task_type}
            if timeout is not None:
                kwargs["timeout"] = timeout
            if on_chunk is not None:
                kwargs["on_chunk"] = on_chunk
            text = self.local.ask(model, system_prompt, messages, **kwargs)
            return {"text": text, "source": f"ollama-{model}"}
        except LocalLLMError as exc:
            logger.warning("Lokales Modell '%s' fehlgeschlagen (%s)", model, exc)
            self._note_local_failure(exc)
            if getattr(exc, "kind", "") == "timeout":
                self._emit_timeout(model, more_local)
            return None

    def _try_claude(self, system_prompt: str, messages: list[dict], task_type: str, on_chunk=None) -> dict | None:
        kwargs = {"task_type": task_type}
        if on_chunk is not None:
            kwargs["on_chunk"] = _without_apology(on_chunk)
        text = self.llm.ask(system_prompt, messages, **kwargs)
        if text == FALLBACK_TEXT:
            self._note_claude_failure()
            return None
        return {"text": text, "source": "claude"}

    def _local_chain(
        self,
        order: list[str],
        system_prompt: str,
        messages: list[dict],
        task_type: str,
        timeout: float | None = None,
        on_chunk=None,
    ) -> dict | None:
        """Versucht jedes Modell in `order` der Reihe nach, überspringt
        Duplikate (z.B. wenn primär==sekundär konfiguriert ist)."""
        tried: set[str] = set()
        for index, model in enumerate(order):
            if not model or model in tried:
                continue
            tried.add(model)
            more_local = any(m and m not in tried and m != model for m in order[index + 1:])
            result = self._try_local(
                model, system_prompt, messages, task_type, timeout=timeout, on_chunk=on_chunk, more_local=more_local
            )
            if result is not None:
                return result
        return None

    # ------------------------------------------------------------------
    def ask(
        self,
        system_prompt: str,
        messages: list[dict],
        task_type: str = "chat",
        extended_timeout: bool = False,
        on_chunk=None,
    ) -> dict:
        """
        Gibt {'text': str, 'source': 'ollama-<model>' | 'claude' | 'fallback'} zurück.
        Wirft NIE eine Exception (Regel 4) — jede Stufe fängt ihre eigenen Fehler.

        `extended_timeout=True` (nur self_optimize.py/code_gen_service.py,
        siehe self_dev_timeout oben): gibt lokalen Modellen mehr Zeit als der
        normale Chat-Pfad — betrifft NIE Claude (dessen Timeout ist ein
        API-seitiges, kein lokales Kaltstart-Problem).

        `on_chunk` (Block A1, Token-Streaming, Callable[[str], None]):
        None (Standard) -> unverändertes Blockierverhalten. Gesetzt -> wird
        an JEDE versuchte Stufe (lokal UND Claude) durchgereicht, siehe
        LocalLLMService.ask()/LLMService.ask() für die Callback-Semantik und
        deren dokumentierte, akzeptierte Einschränkung bei einem Fehlschlag
        MITTEN im Stream (selten, kein Crash, siehe dort).
        """
        self._reset_failure()
        target = self._resolve_target(task_type)
        local_timeout = self.self_dev_timeout if extended_timeout else None

        if task_type == "code" and self.codebase_rag is not None:
            system_prompt = self._augment_with_rag_context(system_prompt, messages)

        if target == CLAUDE_TARGET:
            # research/complex: Claude ist die ERSTE Wahl, nicht mehr nur
            # letzter Fallback — schlägt Claude fehl (kein Key, kein Budget,
            # API-Fehler), lokal weitermachen statt aufzugeben (Regel 4).
            result = self._try_claude(system_prompt, messages, task_type, on_chunk=on_chunk)
            if result is not None:
                return result
            logger.info("Claude nicht verfügbar für task_type='%s' — weiche auf lokale Modelle aus", task_type)
            result = self._local_chain(
                [self.primary_model, self.fallback_model], system_prompt, messages, task_type,
                timeout=local_timeout, on_chunk=on_chunk,
            )
            if result is not None:
                return result
            return {"text": FALLBACK_TEXT, "source": "fallback"}

        if target == self.code_model:
            tried: set[str] = set()
            use_code_model = self.code_model_enabled and self._code_model_vram_ok()
            if not use_code_model:
                logger.info(
                    "Code-Modell übersprungen (enabled=%s, VRAM ok=%s) — weiche auf %s aus",
                    self.code_model_enabled, self._code_model_vram_ok(), self.primary_model,
                )
            # 9.3.12: Ausweichen bei VRAM-Knappheit ODER Fehlschlag ist
            # ausdrücklich Qwen (primär), NICHT Claude. Die generische Kette
            # (fallback_model) bleibt das allerletzte Netz (Regel 4).
            chain = [self.code_model if use_code_model else None, self.primary_model, self.fallback_model]
            for index, model in enumerate(chain):
                if not model or model in tried:
                    continue  # ein bereits gescheitertes Modell nicht ein zweites Mal versuchen (Beta 2.3)
                tried.add(model)
                more_local = any(m and m not in tried for m in chain[index + 1:])
                result = self._try_local(
                    model, system_prompt, messages, task_type, timeout=local_timeout, on_chunk=on_chunk,
                    more_local=more_local,
                )
                if result is not None:
                    return result
            return self._try_claude(system_prompt, messages, task_type, on_chunk=on_chunk) or {
                "text": FALLBACK_TEXT, "source": "fallback"
            }

        # Ziel ist primär/sekundär/ein sonstiger konfigurierter lokaler Name.
        order = [target, self.primary_model, self.fallback_model]
        result = self._local_chain(order, system_prompt, messages, task_type, timeout=local_timeout, on_chunk=on_chunk)
        if result is not None:
            return result
        result = self._try_claude(system_prompt, messages, task_type, on_chunk=on_chunk)
        return result or {"text": FALLBACK_TEXT, "source": "fallback"}
