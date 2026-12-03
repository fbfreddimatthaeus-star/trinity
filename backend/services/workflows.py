"""Workflow-Pilot (Vorschlag c, 2026-11-16; Zieldatei v6.0 Abschnitt 17, OE-9, OE-12, OE-16).

Ein Workflow ist hier ein Recherche-Auftrag mit Ergebnisbericht. Er läuft als Hintergrund-Aufgabe über den
TaskManager, sein Zustand folgt dem Statusmodell 17.4 (ADR 0004) und jede Statusänderung wird mit Zeit, Akteur, Grund
und Version protokolliert. Der Bericht (17.6) landet im Datenraum des Kontexts, in dem der Auftrag gestartet wurde:

- `personal`: der Obsidian Vault, Ordner `Workflows/` (Architektur-Regel 8).
- `work`: ein eigener lokaler Ordner außerhalb des Vaults (ADR 0001, OE-9: kein Organisations-Server, kein OIDC).
  Ein Work-Ergebnis geht nie automatisch ins private Gedächtnis (17.6) — darum nutzt der Pilot nicht
  `WebResearchAgent.research()`, das selbst in den Vault schreibt, sondern nur Suche und Zusammenfassung.

Abbildung der TaskManager-Zustände (ADR 0004, OE-12): running -> in_progress, pausiert -> blocked („pausiert“),
technischer Fehler -> blocked mit Grund, fertig -> review (wartet auf deine Prüfung), Annahme -> completed,
Zurückweisung -> rejected mit Grund, Abbruch -> cancelled. Die Liste lebt nur im Speicher (max. 50), die Berichte
bleiben als Dateien liegen.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from backend.services import action_preview, policy_engine
from backend.services.config import get as cfg_get

logger = logging.getLogger(__name__)

CONTEXTS = ("personal", "work")
CONTEXT_LABELS = {"personal": "Personal", "work": "Work"}
# 17.4: aus diesen Zuständen geht es nicht mehr weiter
FINAL = ("completed", "rejected", "cancelled", "expired")
MAX_WORKFLOWS = 50
TOPIC_CHARS = 200


class PlanChanged(ValueError):
    """46.6: die Freigabe galt einer anderen Fassung des Plans."""


def normalize_context(value: Any) -> str:
    return "work" if value == "work" else "personal"


def data_dir(settings: dict, context: str) -> Path | None:
    """Der Datenraum eines Kontexts (ADR 0001): Personal = Vault, Work = eigener Ordner außerhalb des Vaults
    (`contexts.work_dir`, sonst `trinity-work` neben dem Vault). None, wenn kein Ort eingerichtet ist."""
    vault = str(cfg_get(settings, "memory.vault_path", "") or "")
    if normalize_context(context) == "personal":
        return Path(vault) if vault else None
    work = str(cfg_get(settings, "contexts.work_dir", "") or "")
    if work:
        return Path(work)
    return Path(vault).parent / "trinity-work" if vault else None


def processing(settings: dict, context: str) -> str:
    """Wo ein Workflow in diesem Kontext rechnet (18.4): Personal immer lokal, Work nur mit Freigabe in der Cloud."""
    providers = policy_engine.work_providers(settings) if normalize_context(context) == "work" else ()
    return f"freigegeben: {', '.join(providers)} — lokal als Rückfall" if providers else "lokal auf diesem PC"


def cloud_allowed() -> bool:
    """Darf der laufende Workflow in die Cloud? Nur im Arbeitskontext mit beim Start freigegebenen Anbietern."""
    context_id, providers = policy_engine.current_scope()
    return context_id == "work" and bool(providers)


def location_of(source: Any) -> str:
    """Router-Quelle -> Verarbeitungsort für Bericht und Karte."""
    source = str(source or "")
    if source.startswith("cloud-"):
        return f"Cloud: {source[len('cloud-'):]}"
    if source == "claude":
        return "Cloud: anthropic"
    return "lokal auf diesem PC" if source else "unbekannt"


def contract_status(task_status: str) -> str:
    """TaskManager-Zustand -> Statusmodell 17.4, solange die Aufgabe läuft (ADR 0004)."""
    return {"running": "in_progress", "paused": "blocked", "cancelled": "cancelled"}.get(task_status, "blocked")


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9äöüß]+", "-", text.lower()).strip("-")
    return slug[:60] or "recherche"


class WorkflowService:
    """`research_fn(topic, progress) -> {"summary", "sources": [{"title","url"}], "model"}` oder None (keine Quelle).
    `on_change()` meldet jede Änderung (main.py sendet dann `workflows_info`)."""

    def __init__(self, settings: dict, task_manager, research_fn: Callable[..., dict | None],
                 on_change: Callable[[], None] | None = None, log_fn: Callable[..., None] | None = None,
                 research_enabled: Callable[[], bool] | None = None,
                 on_complete: Callable[[dict], None] | None = None):
        self.settings = settings
        self.tasks = task_manager
        self.research_fn = research_fn
        self.on_change = on_change
        self.log_fn = log_fn
        self.research_enabled = research_enabled or (lambda: True)
        self._on_complete = on_complete
        self._items: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.RLock()
        task_manager.add_listener(self._on_task)

    @property
    def enabled(self) -> bool:
        return bool(cfg_get(self.settings, "workflows.enabled", True))

    # ------------------------------------------------------------------
    def _checked(self, topic: Any, context: str) -> tuple[str, str]:
        """Gemeinsame Prüfung für Vorschau und Start. ValueError mit einem Satz für den Nutzer."""
        topic = " ".join(str(topic or "").split())[:TOPIC_CHARS]
        context = normalize_context(context)
        if not self.enabled:
            raise ValueError("Workflows sind ausgeschaltet (workflows.enabled).")
        if getattr(self.tasks, "halted", False):            # Zieldatei 30.6 (Kill Switch)
            raise ValueError("Ich bin gerade angehalten. Sag „weiter“, dann starte ich wieder Arbeit im Hintergrund.")
        if not topic:
            raise ValueError("Wozu soll ich recherchieren?")
        if not self.research_enabled():
            raise ValueError("Web-Recherche ist aus (web_research.enabled).")
        if data_dir(self.settings, context) is None:
            raise ValueError(f"Für den Kontext {CONTEXT_LABELS[context]} ist kein Datenraum eingerichtet.")
        return topic, context

    def preview_research(self, topic: Any, context: str) -> dict:
        """46.6: Vorschau aus demselben Plan, den `start_research` ausführt (Suche, Zusammenfassung, Bericht)."""
        topic, context = self._checked(topic, context)
        providers = list(policy_engine.work_providers(self.settings)) if context == "work" else []
        room = f"{CONTEXT_LABELS[context]}: {data_dir(self.settings, context)}"
        summary = f"Treffer zusammenfassen ({processing(self.settings, context)})"
        services = [("Wikipedia, DuckDuckGo", f"die Suchanfrage „{topic}“")]
        services += [(name, "die gefundenen Texte zur Zusammenfassung") for name in providers]
        return action_preview.build(
            "research_report", f"Recherche-Bericht zu „{topic}“ im Kontext {CONTEXT_LABELS[context]}",
            [(f"Im Web nach „{topic}“ suchen und öffentliche Seiten lesen", False),
             (summary, not providers),
             ("Bericht als neue Datei im Datenraum speichern", True),
             ("Bericht wartet auf deine Prüfung: annehmen oder zurückweisen", True)],
            files=[(f"Workflows/{datetime.now():%Y-%m-%d}-{_slug(topic)}-….md", "neu (löschbar)")],
            services=services, data_rooms=[room], cost="keine bekannten Kosten",
            uncertainties=["Die Quellen sind nicht einzeln geprüft, die Zusammenfassung stammt von einem Sprachmodell.",
                           "Findet die Suche nichts, bleibt der Auftrag mit Grund stehen."])

    def start_research(self, topic: str, context: str, plan_hash: str | None = None) -> dict:
        """Startet den Auftrag. ValueError mit einem Satz für den Nutzer, wenn es nicht geht. Mit `plan_hash` nur,
        wenn der Plan noch der aus der Vorschau ist (46.6)."""
        if plan_hash is not None and not action_preview.matches(self.preview_research(topic, context), plan_hash):
            raise PlanChanged("Der Plan hat sich seit der Vorschau geändert. Bitte die neue Vorschau prüfen.")
        topic, context = self._checked(topic, context)
        wid = uuid.uuid4().hex[:10]
        # 18.4: Freigabe beim Start — eine spätere Freigabe gilt nicht rückwirkend für diesen Auftrag
        providers = list(policy_engine.work_providers(self.settings)) if context == "work" else []
        item = {"id": wid, "kind": "research_report", "context": context, "title": topic, "status": "queued",
                "reason": "", "version": 0, "history": [], "report": "", "task_id": "", "progress": 0.0,
                "started_at": datetime.now().isoformat(timespec="seconds"), "providers": providers,
                "model": "", "location": ""}
        with self._lock:
            self._items[wid] = item
            while len(self._items) > MAX_WORKFLOWS:
                self._items.popitem(last=False)
            self._transition(item, "queued", "nutzer", "Auftrag erstellt")
            # vor dem Start der Aufgabe, damit ein schnelles Ende nie vor diesem Übergang ankommt
            self._transition(item, "in_progress", "trinity", "Recherche läuft")
        started = time.monotonic()
        try:
            task_id = self.tasks.start_thread_task(
                "research", lambda tid: self._work(wid, topic, started, tid), f"Recherche-Bericht: {topic}",
                announce=False, pausable=True, meta={"workflow_id": wid, "context": context},
                retries=int(cfg_get(self.settings, "tasks.auto_retries", 1) or 0), restart=lambda: self._restart(wid))
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann blockiert mit Grund statt Absturz
            logger.warning("Workflow %s ließ sich nicht starten: %s", wid, exc)
            with self._lock:
                self._transition(item, "blocked", "trinity", f"Start fehlgeschlagen: {exc}"[:200])
            return self.public(item)
        with self._lock:
            item["task_id"] = task_id
        return self.public(item)

    def _work(self, wid: str, topic: str, started: float, task_id: str) -> dict:
        """Worker im Thread der Aufgabe. Ein fehlender Fund oder ein nicht gespeicherter Bericht ist ein Fehler mit
        Grund (-> blocked), kein Absturz."""
        def progress(step: str, fraction: float | None = None) -> None:
            self.tasks.set_progress(task_id, fraction, step)
            self.tasks.checkpoint(task_id)

        item = self._item(wid)
        with policy_engine.context_scope(item["context"], item.get("providers") or ()):
            found = self.research_fn(topic, progress)
        if not found or not str(found.get("summary") or "").strip():   # kein Netzfehler: Wiederholen bringt nichts
            return {"task_status": "failed", "error": "Keine passende Quelle gefunden.", "retryable": False}
        self.tasks.checkpoint(task_id)
        with self._lock:
            item["model"] = str(found.get("model") or "")
            item["location"] = location_of(found.get("model"))
        path = self._write_report(item, found, time.monotonic() - started)
        return {"report": str(path)}

    def _restart(self, wid: str) -> str | None:
        """27.4: von Hand wiederholen (TaskManager.retry_task) = ein neuer Auftrag über start_research, das Kill
        Switch, Schalter und Datenraum erneut prüft (ValueError mit Satz). Der alte geht mit Grund auf cancelled."""
        item = self._item(wid)
        if not item:
            raise ValueError("Diesen Workflow gibt es nicht mehr.")
        new = self.start_research(item["title"], item["context"])
        task_id = self._item(new["id"]).get("task_id") or None
        if task_id:
            with self._lock:
                if item["status"] not in FINAL:
                    self._transition(item, "cancelled", "nutzer", f"erneut gestartet ({new['id']})")
        return task_id

    def _write_report(self, item: dict, found: dict, seconds: float) -> Path:
        """Abschlussbericht nach 17.6 in den Datenraum des Kontexts. OSError geht nach oben (-> blocked mit Grund)."""
        base = data_dir(self.settings, item["context"])
        if base is None:
            raise OSError("kein Datenraum eingerichtet")
        folder = base / "Workflows"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{datetime.now():%Y-%m-%d}-{_slug(item['title'])}-{item['id'][:4]}.md"
        sources = [s for s in found.get("sources") or [] if isinstance(s, dict)]
        lines = [
            "---", f"workflow: {item['id']}", f"kontext: {item['context']}", f"datum: {datetime.now():%Y-%m-%d %H:%M}",
            "status: review", "---", "", f"# Recherche-Bericht: {item['title']}", "",
            "## Zusammenfassung", str(found.get("summary") or "").strip(), "",
            "## Quellen und Datenherkunft",
            *([f"- {s.get('title') or s.get('url')}: {s.get('url', '')}" for s in sources] or ["- keine"]), "",
            "## Agenten, Modelle, Laufzeit",
            f"- WebResearchAgent (Suche), Zusammenfassung: {found.get('model') or 'unbekannt'}",
            f"- Verarbeitungsort: {item.get('location') or 'unbekannt'}",
            f"- Laufzeit: {seconds:.0f} s, Kosten: nicht erfasst", "",
            "## Externe Aktionen",
            "- Websuche und Abruf öffentlicher Seiten, nur lesend. Nichts gesendet, gekauft oder veröffentlicht.", "",
            "## Tests", "- keine (Recherche-Bericht)", "",
            "## Offene Risiken und Annahmen",
            "- Die Quellen sind nicht einzeln geprüft, die Zusammenfassung stammt von einem Sprachmodell.", "",
            "## Erforderliche Freigabe",
            "- Das Ergebnis wartet auf deine Prüfung: annehmen oder begründet zurückweisen.",
        ]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    # ------------------------------------------------------------------
    def _on_task(self, event: str, status) -> None:
        wid = (getattr(status, "meta", None) or {}).get("workflow_id")
        if not wid:
            return
        with self._lock:
            item = self._items.get(wid)
            if item is None or item["status"] in FINAL:
                return
            item["progress"] = status.progress or 0.0
            if event == "paused":
                self._transition(item, "blocked", "nutzer", "pausiert")
            elif event == "resumed":
                self._transition(item, "in_progress", "nutzer", "fortgesetzt")
            elif event == "blocked":      # Wartepunkt im Worker: neuer Versuch, Frage an dich (27.4)
                self._transition(item, "blocked", "trinity", (status.blocked_reason or "wartet")[:200])
            elif event == "unblocked":
                self._transition(item, "in_progress", "trinity", "geht weiter")
            elif event == "finished":
                result = status.result if isinstance(status.result, dict) else {}
                if status.status == "completed" and result.get("report"):
                    item["report"] = self._label(result["report"], item["context"])
                    self._transition(item, "review", "trinity", "Bericht fertig, wartet auf Prüfung")
                elif status.status == "cancelled":
                    self._transition(item, "cancelled", "nutzer", "abgebrochen")
                else:  # OE-12: technischer Fehler -> blocked mit Grund
                    self._transition(item, "blocked", "trinity", (status.error or "unbekannter Fehler")[:200])
            elif event not in ("progress", "update", "milestone"):
                return
        if event in ("progress", "update"):
            self._changed()

    def _label(self, path: str, context: str) -> str:
        """Pfad relativ zum Datenraum — das HUD zeigt keinen absoluten Pfad."""
        base = data_dir(self.settings, context)
        try:
            return str(Path(path).relative_to(base)).replace("\\", "/") if base else Path(path).name
        except ValueError:
            return Path(path).name

    def decide(self, wid: str, accept: bool, reason: str = "") -> dict | None:
        """Nur aus `review`: annehmen -> completed, zurückweisen -> rejected (17.4: begründet)."""
        snapshot = None
        with self._lock:
            item = self._items.get(wid)
            if item is None or item["status"] != "review":
                return None
            if accept:
                self._transition(item, "completed", "nutzer", "angenommen")
            else:
                self._transition(item, "rejected", "nutzer", " ".join(str(reason or "").split())[:200]
                                 or "vom Nutzer zurückgewiesen")
            snapshot = self.public(item)
        if accept and snapshot is not None and self._on_complete is not None:
            try:
                self._on_complete(snapshot)
            except Exception:  # noqa: BLE001 — Regel 4
                pass
        return snapshot

    def cancel(self, wid: str) -> bool:
        """Laufend oder blockiert -> cancelled. Eine noch laufende Aufgabe bricht der TaskManager ab."""
        with self._lock:
            item = self._items.get(wid)
            if item is None or item["status"] not in ("queued", "in_progress", "blocked"):
                return False
            task = self.tasks.get_status(item.get("task_id", ""))
        if task is not None and task.active:
            return self.tasks.cancel_task(item["task_id"])
        with self._lock:
            self._transition(item, "cancelled", "nutzer", "abgebrochen")
        return True

    # ------------------------------------------------------------------
    def _transition(self, item: dict, status: str, actor: str, reason: str) -> None:
        """17.4: jede Statusänderung mit Zeit, Akteur, Grund und Version. Läuft unter self._lock."""
        item["version"] += 1
        item["status"] = status
        item["reason"] = reason if status in ("blocked", "rejected", "cancelled") else ""
        item["history"].append({"at": datetime.now().isoformat(timespec="seconds"), "status": status,
                                "actor": actor, "reason": reason, "version": item["version"]})
        try:
            if self.log_fn is not None:
                self.log_fn("workflow", workflow_id=item["id"], context=item["context"], status=status,
                            actor=actor, reason=reason, version=item["version"])
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Workflow-Log fehlgeschlagen: %s", exc)
        self._changed()

    def _changed(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.debug("Workflow-Meldung fehlgeschlagen: %s", exc)

    def _item(self, wid: str) -> dict:
        with self._lock:
            return self._items.get(wid) or {}

    @staticmethod
    def public(item: dict) -> dict:
        return {key: item[key] for key in ("id", "kind", "context", "title", "status", "reason", "version",
                                            "report", "progress", "started_at", "model", "location")}             | {"history": list(item["history"])}

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [self.public(item) for item in reversed(self._items.values())]
