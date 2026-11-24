"""TaskManager — die Worker-Schicht (Nutzer-Auftrag 2026-10-31 „Presence Layer + Worker Layer“).

Trinity soll immer ansprechbar bleiben, auch während langer Arbeit im Hintergrund. Jede schwere Aufgabe (Lernen,
Recherche, Code, Selbstentwicklung, Bild, Datei, Projektion …) läuft als eigener asyncio-Task oder Thread und
meldet hier ihren Stand; die Presence-Schicht (presence_service.py) liest ihn, beantwortet Fragen dazu und erzählt
von Meilensteinen und Ergebnissen.

- `start_task()` (Coroutine) und `start_thread_task()` (blockierende Funktion) geben SOFORT die task_id zurück.
- Der Worker meldet `set_progress()` und `add_update(message, milestone=True)`.
- Pause und Abbruch sind kooperativ: der Worker ruft zwischen zwei Schritten `checkpoint()` (Thread) bzw.
  `await acheckpoint()` (asyncio) — dort wartet er während einer Pause und erfährt von einem Abbruch. Ein
  asyncio-Task wird beim Abbruch zusätzlich gecancelt; ein Worker mit eigener Abbruch-Logik übergibt `on_cancel`.
- Zuhörer (`add_listener`) bekommen jede Änderung — die Presence-Schicht und der `task_update`-Broadcast.

Regel 3: Start und Ende jeder Aufgabe stehen als `task` in logs/interactions.json. Regel 4: ein Fehler im Worker
beendet nur diese Aufgabe (Status `failed`), nie Trinity.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import inspect
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

logger = logging.getLogger("trinity.task_manager")

RUNNING, PAUSED, COMPLETED, FAILED, CANCELLED = "running", "paused", "completed", "failed", "cancelled"
BLOCKED = "blocked"         # Zieldatei 27.4: wartet auf eine Abhängigkeit (Rate-Limit …), siehe blocked()
ACTIVE_STATES = (RUNNING, PAUSED, BLOCKED)
FINISHED_STATES = (COMPLETED, FAILED, CANCELLED)

# Anzeige im HUD und in Sätzen der Presence-Schicht (Icon, deutsch, englisch)
TASK_TYPES: dict[str, tuple[str, str, str]] = {
    "learn": ("🎓", "Lernen", "Learning"),
    "research": ("🔎", "Recherche", "Research"),
    "codegen": ("💻", "Code", "Code"),
    "self_develop": ("🛠️", "Selbstentwicklung", "Self-development"),
    "challenge": ("🏋️", "Trainingslager", "Training camp"),
    "deep": ("🧠", "Gründlich nachdenken", "Deep thinking"),
    "image_gen": ("🎨", "Bild", "Image"),
    "vision": ("👁️", "Bildschirm", "Screen"),
    "file_analysis": ("📄", "Datei-Analyse", "File analysis"),
    "projection": ("🖥️", "Projektion", "Projection"),
    "indexing": ("🗂️", "Eigenen Aufbau einlesen", "Reading my own code"),
    "agent": ("🤖", "Eigener Agent", "Custom agent"),
}
# Beteiligte Agenten (27.4): Trinity gibt jede Aufgabe weiter, dazu der Agent der Aufgabenart (Namen wie agent_registry)
TASK_AGENTS: dict[str, str] = {"learn": "Lernen", "research": "Recherche", "codegen": "Selbstentwicklung",
                               "self_develop": "Selbstentwicklung", "challenge": "Selbstentwicklung"}
MAX_MODELS = 6              # je Aufgabe angezeigte Modelle
MAX_UPDATES = 40            # je Aufgabe — ältere Meldungen fallen raus
MAX_FINISHED = 30           # erledigte Aufgaben, die für Rückfragen/Details im Speicher bleiben
KEEP_FINISHED_SECONDS = 8.0  # so lange zeigt der task_update-Broadcast eine fertige Aufgabe noch an (HUD blendet aus)
KEEP_RETRYABLE_SECONDS = 300.0  # eine wiederholbare fehlgeschlagene Aufgabe bleibt so lange in Leiste und Inbox
PAUSE_POLL_SECONDS = 0.25
# Wiederholen nach Regel (27.4, 28.2): nie nach einem Abbruch, nie während Trinity angehalten ist, nie bei einer
# Ablehnung durch Datenschleuse/Policy Engine, Wallet oder Dateifreigabe — dort ändert ein zweiter Versuch nichts.
NO_RETRY_ERRORS = frozenset({"GateBlocked", "WalletError", "PermissionError", "CodeAgentError"})
RETRY_DELAY_SECONDS = 5.0       # tasks.retry_delay_seconds
MAX_MANUAL_RETRIES = 3          # tasks.max_manual_retries: so oft lässt sich eine Aufgabe von Hand wiederholen
QUESTION_TIMEOUT_SECONDS = 600.0  # tasks.question_timeout_seconds: so lange wartet ask_user() auf eine Antwort

_current_task: contextvars.ContextVar[str | None] = contextvars.ContextVar("trinity_task_id", default=None)
# Kosten je Aufgabe (Zieldatei 27.4): eigene Variable, damit `current_task_id()` in Executor-Threads unverändert
# None bleibt — nur der Verbrauch folgt der Aufgabe über `UsageExecutor`.
_usage_target: contextvars.ContextVar["TaskStatus | None"] = contextvars.ContextVar("trinity_usage_task", default=None)
_usage_lock = threading.Lock()


class TaskCancelled(BaseException):
    """Der Nutzer hat die Aufgabe abgebrochen — ein Worker lässt sie an einem `checkpoint()` nach oben durch.
    BaseException wie asyncio.CancelledError: die vielen `except Exception` (Regel 4) in den Workern dürfen einen
    Abbruch nicht als Fehler verschlucken."""


def type_label(task_type: str, english: bool = False) -> str:
    icon, de, en = TASK_TYPES.get(task_type, ("⚙️", task_type, task_type))
    return en if english else de


def type_icon(task_type: str) -> str:
    return TASK_TYPES.get(task_type, ("⚙️", "", ""))[0]


def next_step(status: "TaskStatus", english: bool = False) -> str:
    """27.4: der sichere nächste Schritt nach einem Fehler."""
    if status.retryable:
        return "You can retry it in the task panel." if english else "Du kannst sie im Aufgabenfeld wiederholen."
    return "You can ask me again later." if english else "Du kannst mich später noch einmal fragen."


def failure_text(status: "TaskStatus", english: bool = False, detail: bool = True) -> str:
    """27.4: ein Fehler ist nie ein Ergebnis — was fehlgeschlagen ist, mit Grund (schon geschwärzt) und nächstem
    Schritt. `detail=False` für die Stimme: ohne den technischen Grund."""
    label = type_label(status.task_type, english)
    reason = (status.error.strip().splitlines() or [""])[0][:120].rstrip(" .") if detail else ""
    head = f"{label} didn't work out" if english else f"{label} hat leider nicht geklappt"
    return f"{head}{': ' + reason if reason else ''}. {next_step(status, english)}"


def _redact(text: str) -> str:
    try:
        from backend.services.diagnostics_service import redact_text

        return redact_text(text)
    except Exception:  # noqa: BLE001 — Regel 4: dann lieber gar kein Grund als ein ungeschwärzter
        return "Fehler"


def current_task_id() -> str | None:
    """Die Aufgabe, in der der aufrufende Code gerade läuft (Coroutine oder Thread eines TaskManagers)."""
    return _current_task.get()


def record_usage(tokens: int, cost_usd: float, model: str = "") -> str | None:
    """Tokens, Kosten und Modell eines Modellaufrufs auf die laufende Aufgabe buchen. Gibt deren task_id zurück,
    ohne Aufgabe None (nichts gebucht)."""
    status = _usage_target.get()
    if status is None:
        return None
    with _usage_lock:
        status.tokens += max(0, int(tokens))
        status.cost_usd += max(0.0, float(cost_usd))
        models = status.meta.setdefault("models", [])
        if model and str(model)[:80] not in models and len(models) < MAX_MODELS:
            models.append(str(model)[:80])
    return status.task_id


@contextlib.contextmanager
def blocked(reason: str):
    """Wartepunkt im Worker (Zieldatei 27.4): solange der Block läuft, steht die laufende Aufgabe auf `blocked` mit
    Grund. Ohne Aufgabe (oder wenn sie gerade nicht läuft) ohne Wirkung. Funktioniert auch im Executor-Thread."""
    status = _usage_target.get()
    owner = status.owner if status is not None else None
    done = owner is not None and owner.block_task(status.task_id, reason)
    try:
        yield
    finally:
        if done:
            owner.unblock_task(status.task_id)


class UsageExecutor(ThreadPoolExecutor):
    """Standard-Executor des Event-Loops: gibt die Aufgabe für `record_usage` an den Worker-Thread weiter
    (`run_in_executor` kopiert den Kontext sonst nicht). Nur diese eine Variable, sonst nichts."""

    def submit(self, fn, /, *args, **kwargs):
        target = _usage_target.get()

        def run():
            token = _usage_target.set(target)
            try:
                return fn(*args, **kwargs)
            finally:
                _usage_target.reset(token)

        return super().submit(run)


@dataclass
class TaskUpdate:
    message: str
    milestone: bool = False
    at: datetime = field(default_factory=datetime.now)
    announced: bool = False

    def to_public(self) -> dict:
        return {"message": self.message, "milestone": self.milestone, "at": self.at.isoformat(timespec="seconds")}


@dataclass
class TaskStatus:
    task_id: str
    task_type: str
    description: str
    status: str = RUNNING
    progress: float | None = 0.0          # None = unbestimmt (Worker kennt keinen Anteil)
    current_step: str = ""
    started_at: datetime = field(default_factory=datetime.now)
    estimated_completion: datetime | None = None
    result: Any = None
    error: str = ""
    updates: list[TaskUpdate] = field(default_factory=list)
    finished_at: datetime | None = None
    # Wer erzählt dem Nutzer vom Ergebnis? True = die Presence-Schicht; False = der Worker selbst (Lernen, Selbst-
    # entwicklung … sprechen und melden ihren Abschluss schon immer selbst) oder der Zug, der das Ergebnis direkt bekam
    announce: bool = True
    cancellable: bool = True
    pausable: bool = True
    language: str | None = None
    origin_text: str = ""
    meta: dict = field(default_factory=dict)
    tokens: int = 0            # Modell-Tokens dieser Aufgabe (Ein- und Ausgabe), über record_usage
    cost_usd: float = 0.0
    blocked_reason: str = ""
    attempt: int = 1           # automatische Versuche (27.4): Versuch `attempt` von `max_attempts`
    max_attempts: int = 1
    retryable: bool = False    # lässt sich nach Fehler/Abbruch von Hand wiederholen (retry_task)
    question: str = ""         # Wartepunkt „fehlende Information“ (ask_user)
    owner: Any = field(default=None, repr=False, compare=False)   # der TaskManager — für blocked() im Worker

    @property
    def active(self) -> bool:
        return self.status in ACTIVE_STATES

    def seconds(self, now: datetime | None = None) -> float:
        end = self.finished_at or now or datetime.now()
        return max(0.0, (end - self.started_at).total_seconds())

    def to_public(self, with_updates: bool = True) -> dict:
        icon, de, _en = TASK_TYPES.get(self.task_type, ("⚙️", self.task_type, self.task_type))
        data = {
            "task_id": self.task_id,
            "task_type": self.task_type,
            "type_label": de,
            "icon": icon,
            "description": self.description,
            "status": self.status,
            "progress": None if self.progress is None else round(max(0.0, min(1.0, self.progress)), 3),
            "current_step": self.current_step,
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "estimated_completion": (self.estimated_completion.isoformat(timespec="seconds")
                                     if self.estimated_completion else None),
            "finished_at": self.finished_at.isoformat(timespec="seconds") if self.finished_at else None,
            "cancellable": self.cancellable and self.active,
            "pausable": self.pausable and self.status in (RUNNING, PAUSED),
            "blocked_reason": self.blocked_reason if self.status == BLOCKED else "",
            "error": self.error[:200],
            "tokens": self.tokens,
            "cost_usd": round(self.cost_usd, 6),
            "agents": ["Trinity", *([TASK_AGENTS[self.task_type]] if self.task_type in TASK_AGENTS else []),
                       *list(self.meta.get("models") or [])],
            "attempt": self.attempt,
            "max_attempts": self.max_attempts,
            "retryable": self.retryable and self.status in (FAILED, CANCELLED)
            and self.owner is not None and self.owner.can_retry(self.task_id),
            "question": self.question if self.status == BLOCKED else "",
            "next_step": next_step(self) if self.status == FAILED else "",
        }
        data["models"] = list(self.meta.get("models") or [])   # Operations Center (46.4): Modell getrennt von Agenten
        if self.meta.get("retry_of"):     # 46.4: eine Wiederholung ist ein eigener Lauf und zeigt ihren Vorgänger
            data["retry_of"] = self.meta["retry_of"]
        if self.meta.get("workflow_id"):  # Workflow-Pilot: die Inbox zeigt den Workflow, nicht die Aufgabe doppelt
            data["workflow"] = self.meta["workflow_id"]
        if with_updates:
            data["updates"] = [u.to_public() for u in self.updates[-20:]]
        return data


@dataclass
class _Control:
    """Was nur der TaskManager selbst braucht: Pause-/Abbruch-Signale, Fertig-Ereignis, asyncio-Task."""
    resume: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    cancel_requested: bool = False
    on_cancel: Callable[[], Any] | None = None
    on_pause: Callable[[bool], Any] | None = None
    aio_task: asyncio.Task | None = None
    loop: asyncio.AbstractEventLoop | None = None
    paused_since: float | None = None
    paused_total: float = 0.0
    wake: threading.Event = field(default_factory=threading.Event)   # Abbruch oder Antwort weckt Warte-Schleifen
    answer: str | None = None
    restart: Callable[[], str | None] | None = None
    retried: bool = False


class TaskManager:
    """Verwaltet alle laufenden Hintergrund-Aufgaben. Thread-sicher: Worker-Threads, der Event-Loop und die
    Turn-Threads des Voice Loops/HUDs greifen gleichzeitig zu."""

    def __init__(self, settings: dict | None = None, log_fn: Callable[..., None] | None = None):
        self._tasks: dict[str, TaskStatus] = {}
        self._controls: dict[str, _Control] = {}
        self._lock = threading.RLock()
        self._listeners: list[Callable[[str, TaskStatus], None]] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._log_fn = log_fn
        self.settings = settings if settings is not None else {}
        self.keep_finished_seconds = KEEP_FINISHED_SECONDS
        # Zieldatei 30.6 (globaler Kill Switch): gesetzt, solange Trinity angehalten ist. Die Eingänge (Turn, Panels,
        # Planer) prüfen das Flag; start_task selbst wirft nicht, weil Lernen und Fugu ihren Zustand vor dem Start setzen
        self.halted = False

    # ------------------------------------------------------------------
    # Verdrahtung
    # ------------------------------------------------------------------
    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Trinitys Event-Loop (main_async) — dort laufen Coroutinen, die aus einem Thread gestartet werden."""
        self._loop = loop

    def add_listener(self, fn: Callable[[str, TaskStatus], None]) -> None:
        """`fn(event, status)` mit event in started/progress/update/milestone/paused/resumed/blocked/unblocked/finished. Läuft im
        Thread des Workers — ein Zuhörer muss schnell sein und darf nicht blockieren."""
        self._listeners.append(fn)

    def _emit(self, event: str, status: TaskStatus) -> None:
        for listener in list(self._listeners):
            try:
                listener(event, status)
            except Exception as exc:  # noqa: BLE001 — Regel 4: ein Zuhörer darf keinen Worker kippen
                logger.debug("Task-Zuhörer fehlgeschlagen (%s): %s", event, exc)

    def _log(self, event: str, task: TaskStatus, **extra) -> None:
        status = task
        try:
            if self._log_fn is not None:
                self._log_fn("task", event=event, task_id=status.task_id, task_type=status.task_type, **extra)
            else:
                from backend.services import self_optimize

                self_optimize.log_event("task", event=event, task_id=status.task_id, task_type=status.task_type,
                                        description=status.description[:120], **extra)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Task-Log fehlgeschlagen: %s", exc)

    # ------------------------------------------------------------------
    # Starten
    # ------------------------------------------------------------------
    def _register(self, task_type: str, description: str, *, announce: bool, cancellable: bool, pausable: bool,
                  on_cancel, on_pause, language, origin_text, meta, estimated_seconds) -> tuple[TaskStatus, _Control]:
        task_id = uuid.uuid4().hex[:12]
        now = datetime.now()
        status = TaskStatus(
            task_id=task_id, task_type=str(task_type or "task"), description=str(description or "").strip()[:200],
            announce=announce, cancellable=cancellable, pausable=pausable, language=language,
            origin_text=str(origin_text or "")[:500], meta=dict(meta or {}), started_at=now,
            estimated_completion=now + timedelta(seconds=estimated_seconds) if estimated_seconds else None,
            owner=self,
        )
        control = _Control(on_cancel=on_cancel, on_pause=on_pause)
        control.resume.set()
        with self._lock:
            self._tasks[task_id] = status
            self._controls[task_id] = control
            self._prune()
        logger.info("Hintergrund-Aufgabe gestartet: %s (%s) — %s", task_id, status.task_type, status.description)
        self._log("started", status)
        self._emit("started", status)
        return status, control

    def start_task(self, task_type: str, coro, description: str, *, announce: bool = True, cancellable: bool = True,
                   pausable: bool = True, on_cancel: Callable[[], Any] | None = None,
                   on_pause: Callable[[bool], Any] | None = None, language: str | None = None, origin_text: str = "",
                   meta: dict | None = None, estimated_seconds: float | None = None,
                   loop: asyncio.AbstractEventLoop | None = None) -> str:
        """Startet eine Coroutine als asyncio-Task und gibt SOFORT die task_id zurück. `coro` darf auch eine
        Funktion sein, die die task_id bekommt und die Coroutine liefert (`lambda tid: self._run(…, tid)`).
        Aus dem Event-Loop heraus läuft sie dort, aus einem Thread auf dem gebundenen Loop (bind_loop)."""
        status, control = self._register(task_type, description, announce=announce, cancellable=cancellable,
                                         pausable=pausable, on_cancel=on_cancel, on_pause=on_pause, language=language,
                                         origin_text=origin_text, meta=meta, estimated_seconds=estimated_seconds)
        task_id = status.task_id
        try:
            coroutine = coro(task_id) if callable(coro) and not inspect.iscoroutine(coro) else coro
            if not inspect.iscoroutine(coroutine):
                raise TypeError("start_task braucht eine Coroutine")
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann ist diese Aufgabe eben gescheitert
            self._finish(task_id, FAILED, error=str(exc))
            return task_id
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        target = running or loop or self._loop
        if target is None or not target.is_running():
            coroutine.close()
            self._finish(task_id, FAILED, error="kein Event-Loop für die Aufgabe")
            return task_id
        control.loop = target
        if running is target:
            control.aio_task = target.create_task(self._run_coro(task_id, coroutine))
        else:
            future = asyncio.run_coroutine_threadsafe(self._attach_and_run(task_id, coroutine), target)
            future.add_done_callback(lambda _f: None)
        return task_id

    async def _attach_and_run(self, task_id: str, coroutine) -> None:
        control = self._controls.get(task_id)
        task = asyncio.current_task()
        if control is not None:
            control.aio_task = task
            if control.cancel_requested and task is not None:     # Abbruch kam, bevor der Task lief
                coroutine.close()
                self._finish(task_id, CANCELLED)
                return
        await self._run_coro(task_id, coroutine)

    async def _run_coro(self, task_id: str, coroutine) -> None:
        token = _current_task.set(task_id)
        usage_token = _usage_target.set(self._tasks.get(task_id))
        try:
            result = await coroutine
        except asyncio.CancelledError:
            self._finish(task_id, CANCELLED)
            return
        except TaskCancelled:
            self._finish(task_id, CANCELLED)
            return
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Hintergrund-Aufgabe %s fehlgeschlagen: %s", task_id, exc)
            self._finish(task_id, FAILED, error=str(exc))
            return
        finally:
            _usage_target.reset(usage_token)
            _current_task.reset(token)
        self._finish_with_result(task_id, result)

    def start_thread_task(self, task_type: str, fn: Callable[[str], Any], description: str, *, announce: bool = True,
                          cancellable: bool = True, pausable: bool = True,
                          on_cancel: Callable[[], Any] | None = None, on_pause: Callable[[bool], Any] | None = None,
                          language: str | None = None, origin_text: str = "", meta: dict | None = None,
                          estimated_seconds: float | None = None, retries: int = 0, retryable: bool = False,
                          restart: Callable[[], str | None] | None = None) -> str:
        """Startet eine blockierende Funktion `fn(task_id)` in einem eigenen Thread (Name `task-<id>`) und gibt
        SOFORT die task_id zurück. Für Trinitys synchrone Worker (Recherche, Code, Selbstentwicklung …).

        Wiederholen nach Regel (27.4): `retries` weitere Versuche in derselben Aufgabe nach einem Fehler (Ausnahme
        oder `{"task_status": "failed"}`), nie nach NO_RETRY_ERRORS, einem Abbruch, im angehaltenen Zustand oder
        wenn derselbe Fehler wiederkommt (28.2). `retryable`: nach dem Ende von Hand wiederholbar (retry_task,
        dieselbe Funktion als neue Aufgabe mit Ansage); `restart()` ersetzt dafür den Neustart und gibt die neue
        task_id zurück (der Workflow-Pilot startet so über start_research neu, mit erneuter Prüfung)."""
        if retryable and restart is None:
            def restart() -> str:
                return self.start_thread_task(
                    task_type, fn, description, announce=True, cancellable=cancellable, pausable=pausable,
                    on_cancel=on_cancel, on_pause=on_pause, language=language, origin_text=origin_text, meta=meta,
                    estimated_seconds=estimated_seconds, retries=retries, retryable=True)
        status, control = self._register(task_type, description, announce=announce, cancellable=cancellable,
                                         pausable=pausable, on_cancel=on_cancel, on_pause=on_pause,
                                         language=language, origin_text=origin_text, meta=meta,
                                         estimated_seconds=estimated_seconds)
        status.max_attempts = 1 + max(0, int(retries or 0))
        status.retryable = restart is not None
        control.restart = restart
        task_id = status.task_id
        context = contextvars.copy_context()

        def run() -> None:
            _current_task.set(task_id)
            _usage_target.set(status)
            last_error = None
            try:
                while True:
                    try:
                        result = fn(task_id)
                    except TaskCancelled:
                        raise
                    except Exception as exc:  # noqa: BLE001 — Regel 4
                        logger.error("Hintergrund-Aufgabe %s fehlgeschlagen: %s", task_id, exc)
                        result, error = None, str(exc) or type(exc).__name__
                        may_retry = type(exc).__name__ not in NO_RETRY_ERRORS
                    else:
                        failed = isinstance(result, dict) and result.get("task_status") == FAILED
                        if not failed:
                            break
                        error = str(result.get("error") or "Fehler")
                        may_retry = bool(result.get("retryable", True))
                    if not (may_retry and error != last_error and self._retry_wait(task_id, error)):
                        if not may_retry:            # Sperre, Budget, „nichts gefunden“: auch von Hand bringt es nichts
                            status.retryable = False
                        if result is None:
                            self._finish(task_id, FAILED, error=error)
                        else:
                            self._finish_with_result(task_id, result)
                        return
                    last_error = error
            except TaskCancelled:
                self._finish(task_id, CANCELLED)
                return
            self._finish_with_result(task_id, result)

        threading.Thread(target=lambda: context.run(run), name=f"task-{task_id}", daemon=True).start()
        return task_id

    @contextlib.contextmanager
    def track(self, task_type: str, description: str, *, language: str | None = None, origin_text: str = "",
              meta: dict | None = None):
        """Arbeit, die im AUFRUFENDEN Thread läuft (ein Zug liest eine große Datei, der Start indexiert den Code),
        als Aufgabe sichtbar machen — ohne Pause/Abbruch, ohne Ansage. Ein Fehler darin bleibt ein Fehler des
        Aufrufers (wird weitergereicht), die Aufgabe endet dann als `failed`."""
        status, _control = self._register(task_type, description, announce=False, cancellable=False, pausable=False,
                                          on_cancel=None, on_pause=None, language=language, origin_text=origin_text,
                                          meta=meta, estimated_seconds=None)
        status.progress = None
        token = _current_task.set(status.task_id)
        usage_token = _usage_target.set(status)
        try:
            yield status.task_id
        except BaseException as exc:
            self._finish(status.task_id, FAILED, error=str(exc) or type(exc).__name__)
            raise
        else:
            self._finish(status.task_id, COMPLETED)
        finally:
            _usage_target.reset(usage_token)
            _current_task.reset(token)

    # ------------------------------------------------------------------
    # Steuern
    # ------------------------------------------------------------------
    def pause_task(self, task_id: str) -> bool:
        with self._lock:
            status, control = self._tasks.get(task_id), self._controls.get(task_id)
            if status is None or control is None or status.status != RUNNING or not status.pausable:
                return False
            status.status = PAUSED
            control.paused_since = time.monotonic()
            control.resume.clear()
            hook = control.on_pause
        self._call_hook(hook, True)
        self.add_update(task_id, "Pausiert.")
        self._log("paused", status)
        self._emit("paused", status)
        return True

    def resume_task(self, task_id: str) -> bool:
        with self._lock:
            status, control = self._tasks.get(task_id), self._controls.get(task_id)
            if status is None or control is None or status.status != PAUSED:
                return False
            status.status = RUNNING
            if control.paused_since is not None:
                paused = time.monotonic() - control.paused_since
                control.paused_total += paused
                if status.estimated_completion is not None:
                    status.estimated_completion += timedelta(seconds=paused)
            control.paused_since = None
            control.resume.set()
            hook = control.on_pause
        self._call_hook(hook, False)
        self.add_update(task_id, "Geht weiter.")
        self._log("resumed", status)
        self._emit("resumed", status)
        return True

    def block_task(self, task_id: str, reason: str) -> bool:
        """Zieldatei 27.4: die Aufgabe wartet auf eine Abhängigkeit. Nur aus `running`; Abbrechen geht weiter,
        Pausieren nicht (der Worker steckt in der Wartestelle). Worker nutzen meist den Kontext `blocked()`."""
        text = str(reason or "").strip()[:200] or "wartet"
        with self._lock:
            status = self._tasks.get(task_id)
            if status is None or status.status != RUNNING:
                return False
            status.status = BLOCKED
            status.blocked_reason = text
        self.add_update(task_id, f"Blockiert: {text}")
        self._log("blocked", status, reason=text)
        self._emit("blocked", status)
        return True

    def unblock_task(self, task_id: str) -> bool:
        with self._lock:
            status = self._tasks.get(task_id)
            if status is None or status.status != BLOCKED:
                return False
            status.status = RUNNING
            status.blocked_reason = ""
        self.add_update(task_id, "Geht weiter.")
        self._log("unblocked", status)
        self._emit("unblocked", status)
        return True

    def halt(self) -> dict:
        """Kill Switch: Flag setzen und jede laufende Aufgabe abbrechen. `still_running` sind die, die sich nicht
        abbrechen lassen (z. B. das Trainingslager) — sie laufen zu Ende, neue starten erst nach release()."""
        with self._lock:
            self.halted = True
            active = [task.task_id for task in self._tasks.values() if task.active]
        cancelled, still_running = [], []
        for task_id in active:
            (cancelled if self.cancel_task(task_id) else still_running).append(task_id)
        return {"cancelled": cancelled, "still_running": still_running}

    def release(self) -> bool:
        """Hebt den Kill Switch auf. True, wenn Trinity angehalten war."""
        with self._lock:
            was_halted, self.halted = self.halted, False
        return was_halted

    def cancel_task(self, task_id: str) -> bool:
        with self._lock:
            status, control = self._tasks.get(task_id), self._controls.get(task_id)
            if status is None or control is None or not status.active or not status.cancellable:
                return False
            if control.cancel_requested:
                return True
            control.cancel_requested = True
            control.resume.set()                 # eine pausierte Aufgabe wacht auf und sieht den Abbruch
            control.wake.set()                   # ebenso eine, die auf einen neuen Versuch oder eine Antwort wartet
            hook, aio_task, loop = control.on_cancel, control.aio_task, control.loop
        self.add_update(task_id, "Abbruch angefordert.")
        self._log("cancel_requested", status)
        if hook is not None:
            self._call_hook(hook)
        elif aio_task is not None and loop is not None and loop.is_running():
            loop.call_soon_threadsafe(aio_task.cancel)
        return True

    @staticmethod
    def _call_hook(hook, *args) -> None:
        if hook is None:
            return
        try:
            hook(*args)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Task-Hook fehlgeschlagen: %s", exc)

    def cancel_requested(self, task_id: str | None = None) -> bool:
        control = self._controls.get(task_id or current_task_id() or "")
        return bool(control and control.cancel_requested)

    def is_paused(self, task_id: str | None = None) -> bool:
        status = self._tasks.get(task_id or current_task_id() or "")
        return bool(status and status.status == PAUSED)

    def paused_seconds(self, task_id: str | None = None) -> float:
        control = self._controls.get(task_id or current_task_id() or "")
        if control is None:
            return 0.0
        running = time.monotonic() - control.paused_since if control.paused_since is not None else 0.0
        return control.paused_total + running

    def checkpoint(self, task_id: str | None = None) -> float:
        """Vom Worker-THREAD zwischen zwei Schritten: wartet während einer Pause, wirft TaskCancelled nach einem
        Abbruch. Gibt die Sekunden zurück, die hier pausiert wurden."""
        task_id = task_id or current_task_id()
        control = self._controls.get(task_id or "")
        if control is None:
            return 0.0
        waited = 0.0
        while not control.resume.is_set():
            started = time.monotonic()
            control.resume.wait(PAUSE_POLL_SECONDS)
            waited += time.monotonic() - started
        if control.cancel_requested:
            raise TaskCancelled(task_id)
        return waited

    def _setting(self, key: str, default: float) -> float:
        try:
            return max(0.0, float((self.settings.get("tasks") or {}).get(key, default)))
        except (TypeError, ValueError, AttributeError):
            return default

    def _wait_woken(self, control: _Control, seconds: float) -> None:
        """Wartet höchstens `seconds`, wacht bei Abbruch oder Antwort sofort auf (kein time.sleep)."""
        if control.wake.wait(min(max(0.0, seconds), PAUSE_POLL_SECONDS)):
            control.wake.clear()

    def _retry_wait(self, task_id: str, error: str) -> bool:
        """Vor dem nächsten automatischen Versuch: True, wenn er laufen darf. Die Wartezeit steht als `blocked`
        („Neuer Versuch in N s“) im HUD; ein Abbruch darin wirft TaskCancelled, ein Anhalten beendet die Versuche."""
        status, control = self._tasks.get(task_id), self._controls.get(task_id)
        if status is None or control is None or control.cancel_requested or self.halted \
                or status.attempt >= status.max_attempts:
            return False
        self.checkpoint(task_id)                        # eine Pause kommt zuerst
        delay = self._setting("retry_delay_seconds", RETRY_DELAY_SECONDS)
        with self._lock:
            status.attempt += 1
        reason = _redact(error).strip().splitlines()[0][:120] if error.strip() else "Fehler"
        self.add_update(task_id, f"Fehlgeschlagen: {reason}. Versuch {status.attempt} von {status.max_attempts}.")
        self._log("retry", status, attempt=status.attempt, error=reason)
        blocked_now = self.block_task(task_id, f"Neuer Versuch in {max(1, round(delay))} s")
        try:
            end = time.monotonic() + delay
            while not control.cancel_requested and not self.halted and time.monotonic() < end:
                self._wait_woken(control, end - time.monotonic())
        finally:
            if blocked_now:
                self.unblock_task(task_id)
        if control.cancel_requested:
            raise TaskCancelled(task_id)
        return not self.halted

    def can_retry(self, task_id: str) -> bool:
        """Lässt sich diese beendete Aufgabe jetzt von Hand wiederholen? (nicht angehalten, noch nicht wiederholt,
        höchstens tasks.max_manual_retries Mal hintereinander)"""
        with self._lock:
            status, control = self._tasks.get(task_id), self._controls.get(task_id)
            return (status is not None and control is not None and control.restart is not None
                    and not control.retried and not self.halted and status.status in (FAILED, CANCELLED)
                    and int(status.meta.get("manual_retry", 0)) < self._setting("max_manual_retries",
                                                                                 MAX_MANUAL_RETRIES))

    def retry_task(self, task_id: str) -> str | None:
        """27.4: eine fehlgeschlagene oder abgebrochene Aufgabe neu starten. Gibt die neue task_id zurück, sonst
        None (nicht wiederholbar, angehalten, schon wiederholt, Grenze erreicht, Neustart abgelehnt)."""
        with self._lock:
            if not self.can_retry(task_id):
                return None
            status, control = self._tasks[task_id], self._controls[task_id]
            control.retried = True
            count = int(status.meta.get("manual_retry", 0)) + 1
            restart = control.restart
        try:
            new_id = restart()
        except Exception as exc:  # noqa: BLE001 — Regel 4; ValueError trägt einen Satz für den Nutzer
            logger.info("Aufgabe %s ließ sich nicht wiederholen: %s", task_id, exc)
            new_id = None
            self.add_update(task_id, f"Wiederholen ging nicht: {_redact(str(exc))[:160]}")
        if not new_id:
            with self._lock:
                control.retried = False
            return None
        self.set_meta(new_id, retry_of=task_id, manual_retry=count)
        self.add_update(task_id, "Neu gestartet.")
        self._log("retried", status, new_task_id=new_id, manual_retry=count)
        self._emit("update", status)
        return new_id

    def ask_user(self, question: str, task_id: str | None = None, timeout: float | None = None) -> str | None:
        """Wartepunkt „fehlende Information“ (27.4) im Worker-THREAD: die Aufgabe steht auf `blocked` mit der Frage,
        bis answer_task() antwortet. Gibt die Antwort zurück (höchstens 500 Zeichen), None ohne Antwort in `timeout`
        Sekunden (tasks.question_timeout_seconds) — dann rät der Worker nicht, sondern hört auf und sagt warum.
        Ein Abbruch wirft TaskCancelled. Die Frage lebt nur im Speicher: nach einem Neustart von Trinity ist sie weg."""
        task_id = task_id or current_task_id()
        text = " ".join(str(question or "").split())[:300]
        status, control = self._tasks.get(task_id or ""), self._controls.get(task_id or "")
        if status is None or control is None or not text:
            return None
        self.checkpoint(task_id)
        with self._lock:
            status.question, control.answer = text, None
        if not self.block_task(task_id, f"Frage: {text}"):
            with self._lock:
                status.question = ""
            return None
        limit = self._setting("question_timeout_seconds", QUESTION_TIMEOUT_SECONDS) if timeout is None else timeout
        end = time.monotonic() + max(0.0, float(limit))
        try:
            while True:
                with self._lock:
                    answer = control.answer
                if answer is not None:
                    return answer
                if control.cancel_requested:
                    raise TaskCancelled(task_id)
                if self.halted or time.monotonic() >= end:
                    self.add_update(task_id, "Keine Antwort bekommen.")
                    return None
                self._wait_woken(control, end - time.monotonic())
        finally:
            with self._lock:
                status.question = ""
            self.unblock_task(task_id)

    def answer_task(self, task_id: str, text: str) -> bool:
        """Antwort des Nutzers auf eine offene Frage (WS `task_answer`). Ins Protokoll kommt nur, DASS geantwortet
        wurde, nie der Inhalt."""
        answer = " ".join(str(text or "").split())[:500]
        with self._lock:
            status, control = self._tasks.get(task_id), self._controls.get(task_id)
            if status is None or control is None or status.status != BLOCKED or not status.question or not answer:
                return False
            control.answer = answer
            control.wake.set()
        self.add_update(task_id, "Antwort erhalten.")
        self._log("answered", status)
        return True

    async def acheckpoint(self, task_id: str | None = None) -> float:
        """Wie checkpoint(), für Coroutinen — blockiert den Event-Loop nie."""
        task_id = task_id or current_task_id()
        control = self._controls.get(task_id or "")
        if control is None:
            return 0.0
        waited = 0.0
        while not control.resume.is_set():
            await asyncio.sleep(PAUSE_POLL_SECONDS)
            waited += PAUSE_POLL_SECONDS
        if control.cancel_requested:
            raise TaskCancelled(task_id)
        return waited

    # ------------------------------------------------------------------
    # Stand melden (Worker)
    # ------------------------------------------------------------------
    def set_progress(self, task_id: str | None, progress: float | None = None, current_step: str | None = None,
                     estimated_completion: datetime | None = None, indeterminate: bool = False) -> None:
        task_id = task_id or current_task_id()
        with self._lock:
            status = self._tasks.get(task_id or "")
            if status is None or not status.active:
                return
            if indeterminate:
                status.progress = None
            elif progress is not None:
                status.progress = max(0.0, min(1.0, float(progress)))
            if current_step is not None:
                status.current_step = str(current_step)[:200]
            if estimated_completion is not None:
                status.estimated_completion = estimated_completion
        self._emit("progress", status)

    def add_update(self, task_id: str | None, message: str, milestone: bool = False) -> None:
        """Meldung des Workers. `milestone=True` -> die Presence-Schicht erfährt es sofort und erzählt es (sie
        entscheidet wann, nie mitten in einem Zug)."""
        task_id = task_id or current_task_id()
        text = str(message or "").strip()
        if not text:
            return
        with self._lock:
            status = self._tasks.get(task_id or "")
            if status is None:
                return
            status.updates.append(TaskUpdate(text[:300], milestone=bool(milestone)))
            del status.updates[:-MAX_UPDATES]
        if milestone:
            self._log("milestone", status, message=text[:200])
        self._emit("milestone" if milestone else "update", status)

    def set_meta(self, task_id: str, **values) -> None:
        with self._lock:
            status = self._tasks.get(task_id)
            if status is not None:
                status.meta.update(values)

    # ------------------------------------------------------------------
    # Abschluss
    # ------------------------------------------------------------------
    def _finish_with_result(self, task_id: str, result: Any) -> None:
        """Ein Worker mit eigener Abbruch-Logik (Lernen) endet normal — `{"task_status": "cancelled"}` im Ergebnis
        oder ein angeforderter Abbruch machen daraus trotzdem `cancelled`."""
        state = COMPLETED
        if isinstance(result, dict) and result.get("task_status") in (CANCELLED, FAILED):
            state = result["task_status"]
        elif self.cancel_requested(task_id):
            state = CANCELLED
        error = str(result.get("error") or "") if isinstance(result, dict) and state == FAILED else ""
        self._finish(task_id, state, result=result, error=error)

    def _finish(self, task_id: str, state: str, result: Any = None, error: str = "") -> None:
        with self._lock:
            status, control = self._tasks.get(task_id), self._controls.get(task_id)
            if status is None or status.status in FINISHED_STATES:
                return
            status.status = state
            status.result = result
            status.error = _redact(str(error))[:500] if error else ""   # HUD, Log und Satz nie mit Schlüssel/Pfad
            status.finished_at = datetime.now()
            if state == COMPLETED:
                status.progress = 1.0
            if control is not None:
                control.resume.set()
        try:
            logger.info("Hintergrund-Aufgabe %s beendet: %s (%.1f s)", task_id, state, status.seconds())
            self._log("finished", status, outcome=state, seconds=round(status.seconds(), 1),
                      **({"error": status.error[:200]} if status.error else {}))
            self._emit("finished", status)
        finally:
            if control is not None:
                control.done.set()      # wer wartet (Zug, Tests), wartet nie ewig — auch nicht nach einem Log-Fehler

    def wait(self, task_id: str, timeout: float | None = None) -> TaskStatus | None:
        """Wartet höchstens `timeout` Sekunden auf das Ende — die Aufgabe, wenn sie fertig ist, sonst None."""
        control = self._controls.get(task_id)
        if control is None:
            return None
        if not control.done.wait(timeout):
            return None
        return self._tasks.get(task_id)

    def handoff(self, task_id: str) -> bool:
        """Der Zug hat nicht länger gewartet: ab jetzt erzählt die Presence-Schicht vom Ergebnis. False, wenn die
        Aufgabe in genau diesem Moment schon fertig war — dann liefert der Zug das Ergebnis selbst (atomar)."""
        with self._lock:
            status = self._tasks.get(task_id)
            if status is None or status.status in FINISHED_STATES:
                return False
            status.announce = True
            return True

    # ------------------------------------------------------------------
    # Lesen (Presence-Schicht, HUD)
    # ------------------------------------------------------------------
    def get_status(self, task_id: str) -> TaskStatus | None:
        with self._lock:
            return self._tasks.get(task_id)

    def get_all_running(self, exclude_current: bool = False) -> list[TaskStatus]:
        """Laufende und pausierte Aufgaben, neueste zuerst. `exclude_current`: ohne die Aufgabe, in der der Aufrufer
        selbst gerade läuft (ein Zug, der eine Datei liest, soll sich nicht selbst als Hintergrund-Arbeit sehen)."""
        own = current_task_id() if exclude_current else None
        with self._lock:
            tasks = [t for t in self._tasks.values() if t.active and t.task_id != own]
        return sorted(tasks, key=lambda t: t.started_at, reverse=True)

    def has_running(self, exclude_current: bool = False) -> bool:
        own = current_task_id() if exclude_current else None
        with self._lock:
            return any(t.active and t.task_id != own for t in self._tasks.values())

    def asyncio_task(self, task_id: str) -> asyncio.Task | None:
        control = self._controls.get(task_id)
        return control.aio_task if control is not None else None

    def recently_finished(self, seconds: float = 300.0) -> list[TaskStatus]:
        cutoff = datetime.now() - timedelta(seconds=seconds)
        with self._lock:
            tasks = [t for t in self._tasks.values() if t.finished_at and t.finished_at >= cutoff]
        return sorted(tasks, key=lambda t: t.finished_at or t.started_at, reverse=True)

    def snapshot(self) -> list[dict]:
        """Für den WS-Typ `task_update`: laufende/pausierte Aufgaben plus gerade fertig gewordene (das HUD zeigt
        „fertig“ und blendet sie aus), neueste oben."""
        now = datetime.now()
        cutoff = now - timedelta(seconds=self.keep_finished_seconds)
        retry_cutoff = now - timedelta(seconds=KEEP_RETRYABLE_SECONDS)   # 27.4: Zeit für „Wiederholen“
        with self._lock:
            tasks = [t for t in self._tasks.values()
                     if t.active or (t.finished_at is not None and t.finished_at >= cutoff)
                     or (t.status == FAILED and t.finished_at is not None and t.finished_at >= retry_cutoff
                         and self.can_retry(t.task_id))]
            tasks.sort(key=lambda t: t.started_at, reverse=True)
            return [t.to_public() for t in tasks]

    def history(self) -> list[dict]:
        """Operations Center (46.4): alle Aufgaben im Speicher (aktive plus die letzten MAX_FINISHED), neueste oben.
        Nur im Speicher: nach einem Neustart von Trinity ist die Liste leer."""
        with self._lock:
            tasks = sorted(self._tasks.values(), key=lambda t: t.started_at, reverse=True)
            return [t.to_public() for t in tasks]

    def pending_milestones(self) -> list[tuple[TaskStatus, TaskUpdate]]:
        """Noch nicht erzählte Meilensteine laufender Aufgaben, älteste zuerst."""
        with self._lock:
            found = [(t, u) for t in self._tasks.values() if t.active for u in t.updates if u.milestone and not u.announced]
        return sorted(found, key=lambda pair: pair[1].at)

    def mark_announced(self, task_id: str, up_to: TaskUpdate | None = None) -> None:
        """Alle Meilensteine dieser Aufgabe bis einschließlich `up_to` (ohne: alle) gelten als erzählt."""
        with self._lock:
            status = self._tasks.get(task_id)
            if status is None:
                return
            for update in status.updates:
                if update.milestone:
                    update.announced = True
                if update is up_to:
                    break

    def _prune(self) -> None:
        finished = sorted((t for t in self._tasks.values() if not t.active),
                          key=lambda t: t.finished_at or t.started_at)
        for status in finished[:max(0, len(finished) - MAX_FINISHED)]:
            self._tasks.pop(status.task_id, None)
            self._controls.pop(status.task_id, None)
