"""Eigene Agenten auf Knopfdruck und zeitgesteuert (Zieldatei 27.3, 28.1, Schritt 20).

Ein Lauf ist eine Hintergrund-Aufgabe im TaskManager. Der Agent bekommt seinen Auftrag (Eingabe oder sein Ziel) und
ruft der Reihe nach die Modelle aus seinem Vertrag, bis eines antwortet. Was er darf, entscheidet die Policy Engine
mit seinem Vertrag: lokal als `model.local` (Stufe Lesen), in die Cloud nur durch die Datenschleuse (`agent_scope`).

- Nur eigene Agenten laufen hier. Eingebaute haben ihre eigenen Wege.
- Steht die Stufe des Modells unter „Freigaben“, fragt die Aufgabe vorher. Nur ein klares „ja“ gibt frei, und nur
  für diesen Aufruf (`grant_scope`). Prüfschritte wie die Datenschleuse gelten trotzdem.
- Werkzeuge und Gedächtnis nutzt ein Lauf noch nicht: der Agent bekommt nur seinen Auftrag, keinen Vault-Inhalt.
- Grenzen aus dem Vertrag: Laufzeit (Zeitlimit der Modellaufrufe), Wiederholungen, Kosten je Tag.
- Zeitplan: `tick()` läuft jede Minute. Ein verpasster Termin (Rechner aus) wird nicht nachgeholt.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from backend.services import agent_registry as ar
from backend.services import policy_engine as pe
from backend.services.config import get as cfg_get
from backend.services.task_manager import TaskCancelled

TASK_TYPE = "agent"
CATCH_UP_MINUTES = 5        # so lange nach dem Termin startet der Zeitplan noch (Minuten-Takt, kurzer Schlaf)
RESULT_LIMIT = 4000
YES = ("ja", "yes")


def _yes(answer) -> bool:
    return str(answer or "").strip().lower().rstrip(".!") in YES


class AgentRunner:
    def __init__(self, settings_fn: Callable[[], dict], task_manager, local, cloud,
                 log_fn: Callable[..., None] | None = None, on_change: Callable[[], None] | None = None):
        self._settings = settings_fn
        self.tasks = task_manager
        self.local = local
        self.cloud = cloud
        self._log = log_fn or (lambda *a, **k: None)
        self._on_change = on_change or (lambda: None)
        self._lock = threading.Lock()
        self._last: dict[str, dict] = {}
        # shortcut: Tageskosten je Agent nur im Speicher, nach einem Neustart wieder 0 — dauerhaft erst mit Wallet je Agent
        self._spent: dict[tuple[str, str], float] = {}
        self._fired: dict[str, str] = {}             # Agent → zuletzt gestarteter Termin ("YYYY-MM-DD HH:MM")
        task_manager.add_listener(self._on_task)

    # --- Start --------------------------------------------------------------------------------------------
    def _current(self) -> dict:
        try:
            settings = self._settings()
        except Exception:  # noqa: BLE001 — unlesbare Einstellungen: kein Lauf
            return {}
        return settings if isinstance(settings, dict) else {}

    def runnable(self, settings: dict, agent_id: str) -> tuple[dict | None, str]:
        if not ar.enabled(settings) or not cfg_get(settings, "agents.runs_enabled", True):
            return None, "Eigene Agenten laufen nicht (agents.runs_enabled ist aus)."
        if getattr(self.tasks, "halted", False):
            return None, "Trinity ist angehalten."
        agent = next((a for a in ar.custom_agents(settings) if a["id"] == agent_id), None)
        if agent is None:
            return None, ("Eingebaute Agenten laufen über ihre eigene Funktion." if ar.find(settings, agent_id)
                          else "Diesen Agenten gibt es nicht.")
        if agent.get("status") != "active":
            return None, f"„{agent.get('name', agent_id)}“ ist nicht aktiv."
        contract, message = ar.validate(agent)
        if contract is None:
            return None, message
        if not contract["models"]:
            return None, f"„{contract['name']}“ hat kein Modell im Vertrag."
        return {**agent, **contract}, ""

    def start(self, agent_id: str, text: str = "", origin: str = "Knopfdruck") -> tuple[str | None, str]:
        settings = self._current()
        agent, problem = self.runnable(settings, str(agent_id or ""))
        if agent is None:
            return None, problem
        limit = agent["limits"]["cost_eur_per_day"]
        spent = self.spent_today(agent["id"])
        if spent > 0 and spent >= limit:            # Grenze 0 heißt: nur kostenlos
            return None, f"„{agent['name']}“ hat seine Kosten für heute erreicht ({spent:.2f} €)."
        task = " ".join(str(text or "").split())[:2000] or agent["goal"] or agent["name"]
        with self._lock:                            # ein Lauf je Agent
            if any(t.meta.get("agent_id") == agent["id"] for t in self.tasks.get_all_running()):
                return None, f"„{agent['name']}“ läuft schon."
            task_id = self.tasks.start_thread_task(
                TASK_TYPE, lambda tid: self._run(agent, task, tid), f"Agent „{agent['name']}“ ({origin})",
                announce=False, meta={"agent_id": agent["id"], "origin": origin},
                estimated_seconds=60, retries=agent["retries"])
        self._log("agent_run_started", agent=agent["id"], origin=origin, task_id=task_id)
        return task_id, f"„{agent['name']}“ läuft — das Ergebnis steht auf der Karte und unter Aufgaben."

    # --- Lauf (Worker-Thread) -----------------------------------------------------------------------------
    @staticmethod
    def system_prompt(agent: dict) -> str:
        parts = [f"Du bist „{agent['name']}“, ein Agent von Trinity."]
        for label, key in (("Rolle", "role"), ("Ziel", "goal"), ("Eingabe", "input_format"),
                           ("Antwortformat", "output_format"), ("Abnahme", "acceptance")):
            if agent.get(key):
                parts.append(f"{label}: {agent[key]}")
        parts.append("Antworte in der Sprache des Auftrags. Erfinde nichts. Fehlt dir etwas, sag es.")
        return "\n".join(parts)

    def decide(self, agent: dict, model: str, task_id: str = "", audit: bool = False) -> pe.PolicyDecision:
        """Dieselbe Frage wie `agent_registry.test` — Lauf und Probe sagen immer dasselbe."""
        fields = ar.model_probe(model)
        return pe.decide(pe.PolicyRequest("personal", f"agent:{agent['id']}", task_id=task_id, purpose=TASK_TYPE,
                                          **fields), agent=agent, audit=audit)

    def _run(self, agent: dict, task: str, task_id: str) -> dict:
        tasks = self.tasks
        deadline = time.monotonic() + agent["limits"]["runtime_min"] * 60
        system = self.system_prompt(agent)
        messages = [{"role": "user", "content": task}]
        refused, errors = [], []
        for model in agent["models"]:
            tasks.checkpoint(task_id)
            remaining = deadline - time.monotonic()
            if remaining < 1:
                return {"task_status": "failed", "error": "Laufzeit aus dem Vertrag erreicht.", "retryable": False}
            local = model.startswith("ollama/")
            decision = self.decide(agent, model, task_id)
            granted: list[str] = []
            if decision.action == pe.ASK and decision.rule_id == "agent.approval":
                level = pe.LEVEL_LABELS[ar.model_probe(model)["level"]]
                answer = tasks.ask_user(f"„{agent['name']}“ möchte {model} nutzen (Stufe {level}). Freigeben? "
                                        "Antworte mit ja oder nein.", task_id)
                if not _yes(answer):
                    refused.append(f"{model}: keine Freigabe")
                    continue
                granted = [ar.model_probe(model)["level"]]
            elif not decision.allowed:
                refused.append(f"{model}: {decision.reason}")
                continue
            tasks.set_meta(task_id, models=[model])
            try:
                with pe.grant_scope(agent["id"], granted):
                    if local:
                        final = self.decide(agent, model, task_id, audit=True)    # die Entscheidung ins Audit
                        if not final.allowed:
                            refused.append(f"{model}: {final.reason}")
                            continue
                        text = self.local.ask(model.split("/", 1)[1], system, messages, task_type=TASK_TYPE,
                                              timeout=remaining, cancel=lambda: tasks.cancel_requested(task_id))
                    else:
                        provider, name = model.split("/", 1)
                        if not self.cloud.is_usable(provider):
                            refused.append(f"{model}: {provider} ist nicht eingerichtet")
                            continue
                        with pe.agent_scope(agent["id"]):       # die Datenschleuse fragt mit dem Vertrag
                            reply = self.cloud.call_sync(provider, name, messages, system, timeout=remaining,
                                                         task_type=TASK_TYPE)
                        text = (reply or {}).get("text") or ""
            except TaskCancelled:
                raise
            except Exception as exc:  # noqa: BLE001 — Regel 4: nächstes Modell; nie den Fehlertext (Schlüssel)
                kind = str(getattr(exc, "kind", "") or type(exc).__name__)
                (refused if kind == "blocked" else errors).append(f"{model}: {kind}")
                continue
            if str(text or "").strip():
                return {"text": str(text).strip()[:RESULT_LIMIT], "model": model}
            errors.append(f"{model}: leere Antwort")
        tasks.checkpoint(task_id)                   # ein Abbruch endet als abgebrochen, nicht als Fehler
        if errors:
            return {"task_status": "failed", "error": "; ".join(errors + refused)[:400]}
        return {"task_status": "failed", "error": ("Kein Modell erlaubt — " + "; ".join(refused))[:400],
                "retryable": False}

    # --- Ergebnis, Kosten -----------------------------------------------------------------------------------
    def _on_task(self, event: str, status) -> None:
        agent_id = (status.meta or {}).get("agent_id")
        if event != "finished" or status.task_type != TASK_TYPE or not agent_id:
            return
        result = status.result if isinstance(status.result, dict) else {}
        rate = float(cfg_get(self._current(), "budget.usd_to_eur_rate", 0.92) or 0.92)
        day = datetime.now().date().isoformat()
        with self._lock:
            self._spent = {k: v for k, v in self._spent.items() if k[0] == day}
            self._spent[(day, agent_id)] = self._spent.get((day, agent_id), 0.0) + float(status.cost_usd or 0) * rate
            self._last[agent_id] = {
                "status": status.status, "at": (status.finished_at or datetime.now()).isoformat(timespec="seconds"),
                "model": str(result.get("model") or ""), "text": str(result.get("text") or "")[:RESULT_LIMIT],
                "error": status.error[:300], "task_id": status.task_id, "origin": status.meta.get("origin", ""),
            }
        self._log("agent_run_finished", agent=agent_id, outcome=status.status, task_id=status.task_id,
                  model=str(result.get("model") or ""), seconds=round(status.seconds(), 1))
        self._on_change()

    def spent_today(self, agent_id: str) -> float:
        with self._lock:
            return self._spent.get((datetime.now().date().isoformat(), agent_id), 0.0)

    def runs(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self._last.items()}

    # --- Zeitplan -------------------------------------------------------------------------------------------
    def tick(self, now: datetime | None = None) -> list[str]:
        """Jede Minute: startet jeden aktiven Agenten, dessen Termin höchstens CATCH_UP_MINUTES zurückliegt und heute
        noch nicht lief. Verpasste Termine werden nicht nachgeholt."""
        now = now or datetime.now()
        started = []
        for agent in ar.custom_agents(self._current()):
            schedule = (ar.validate(agent)[0] or {}).get("schedule")
            if not schedule or agent.get("status") != "active":
                continue
            hour, minute = (int(part) for part in schedule["time"].split(":"))
            slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            key = slot.strftime("%Y-%m-%d %H:%M")
            if not slot <= now < slot + timedelta(minutes=CATCH_UP_MINUTES) \
                    or ar.DAYS[slot.weekday()] not in schedule["days"] or self._fired.get(agent["id"]) == key:
                continue
            self._fired[agent["id"]] = key
            task_id, message = self.start(agent["id"], origin="Zeitplan")
            if task_id:
                started.append(task_id)
            else:
                self._log("agent_run_skipped", agent=agent["id"], reason=message[:160])
        return started
