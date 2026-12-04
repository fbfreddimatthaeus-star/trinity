"""Policy Engine (ADR 0003, Zieldatei 18.1–18.6, 30.1, 30.4).

Eine reine Entscheidung `decide(request) -> PolicyDecision`, unabhängig vom Modell (30.4): was ein Modell
schreibt, kann hier nichts freischalten. Grundsätze:

- Alles Unbekannte wird abgelehnt (unbekannter Kontext, unbekannte Stufe, leere Pflichtfelder, fremder Akteur).
- Acht Stufen (30.1): lesen schließt schreiben nicht ein, schreiben nicht löschen oder senden.
- Die strengste Regel gewinnt: ein `deny` beendet die Prüfung, ein `ask` schlägt jedes `allow`.
- Die bestehenden Prüfungen (Datenschleuse, Dateizugriff, Wallet) sind Prüfschritte mit UNVERÄNDERTER Logik —
  im persönlichen Kontext kommt dasselbe heraus wie vorher, nur nachvollziehbar protokolliert.
- Eine Rückfrage (`ask`) ohne Antwort gilt als `deny` (ADR 0003).
- Jede Entscheidung landet im Audit-Protokoll `logs/audit.jsonl` (18.5): nur Anhängen, keine Rotation (OE-13),
  nie Inhalte — Ressource und Zweck geschwärzt, Inhalte höchstens als Hash. Ein Fehler beim Schreiben des
  Protokolls ändert die Entscheidung nie.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import re
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("trinity.policy")

POLICY_VERSION = "2026-11-29.1"

LEVELS = ("read", "task_write", "delegate", "tool_run", "data_change", "external", "approve", "admin")
LEVEL_LABELS = {
    "read": "Lesen", "task_write": "Aufgabe schreiben", "delegate": "Weitergeben", "tool_run": "Werkzeug ausführen",
    "data_change": "Daten ändern", "external": "Nach außen", "approve": "Freigeben", "admin": "Verwalten",
}
CONTEXTS = ("personal", "work")
ALLOW, ASK, DENY = "allow", "ask", "deny"
_RANK = {ALLOW: 0, ASK: 1, DENY: 2}

# Grundregel je Kontext und Stufe. Der Arbeitskontext schickt nur an Anbieter nach außen, die für ihn
# freigegeben sind (contexts.work_providers, 18.4); ohne Freigabe nichts. Lokal bleibt alles wie im persönlichen.
CONTEXT_RULES = {
    "personal": {level: ALLOW for level in LEVELS},
    "work": {**{level: ALLOW for level in LEVELS}, "external": DENY},
}
# Freigeben und Verwalten darf nur der Nutzer selbst — nie Trinity, nie ein Agent (28.1: keine Selbst-Erweiterung)
USER_ONLY_LEVELS = ("approve", "admin")
# Bekannte Aktionen haben genau eine Stufe: der Aufrufer kann eine Aktion nie mit einer schwächeren Stufe anmelden
ACTION_LEVELS = {
    "file.open": "read", "file.write": "data_change", "model.call": "external", "tool.run": "tool_run",
    "model.local": "read",      # lokales Modell (Ollama): nichts verlässt das Gerät (Schritt 20)
    "memory.read": "read", "memory.write": "data_change", "payment.request": "external",
    # Modul-Aktionen (ADR 0005 §7, Marketplace Schritt 7): nur über den Tool Broker
    "net.fetch": "external", "hardware.use": "tool_run", "notify.user": "task_write",
    # Link-/UCP-Aktionen (Geräte & Trinity-Instanzen)
    "link.connect": "external", "chat.send": "task_write", "cap.invoke": "tool_run",
    "memory.sync": "read", "task.delegate": "delegate",
}
# Akteur eines Code-Moduls (ADR 0006 §5): module:<id>, id wie MODULE_ID_RE (Namespace mit Punkt)
_MODULE_ACTOR_RE = re.compile(r"^module:[a-z0-9][a-z0-9-]{0,47}(?:\.[a-z0-9][a-z0-9-]{0,47}){1,2}$")
_DEVICE_ACTOR_RE = re.compile(r"^device:[a-z0-9][a-z0-9_-]{0,63}$")
_INSTANCE_ACTOR_RE = re.compile(r"^instance:[a-z0-9][a-z0-9._-]{0,63}$")
# Nur ein Modellaufruf darf im Arbeitskontext an einen freigegebenen Anbieter (18.4), Zahlungen nie
WORK_EXTERNAL_ACTIONS = ("model.call",)

# Kontext des laufenden Ablaufs (Gespräch, Workflow): Kontext und die beim Start freigegebenen Anbieter.
# ContextVar statt Parameter — so erreicht er die Datenschleuse, ohne dass jede Schicht ihn durchreicht.
_SCOPE: contextvars.ContextVar[tuple[str, tuple[str, ...]] | None] = contextvars.ContextVar(
    "trinity_policy_scope", default=None)
# Agent des laufenden Aufrufs (28.1): die Aufrufstelle setzt ihn, die Datenschleuse fragt dann als dieser Agent
# mit seinem Vertrag statt als "trinity".
_AGENT: contextvars.ContextVar[str | None] = contextvars.ContextVar("trinity_policy_agent", default=None)
# Freigabe des Nutzers für einen laufenden Agenten (Schritt 20): (Akteur, Stufen). Setzt nur der Lauf eines eigenen
# Agenten, nachdem der Nutzer „ja“ gesagt hat — gilt nur für die Vertrags-Freigaben, nie für Prüfschritte (Wallet).
_GRANTS: contextvars.ContextVar[tuple[str, frozenset[str]] | None] = contextvars.ContextVar(
    "trinity_policy_grants", default=None)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
AUDIT_PATH = PROJECT_ROOT / "logs" / "audit.jsonl"
_audit_lock = threading.Lock()


@dataclass(frozen=True)
class PolicyRequest:
    context_id: str
    actor: str                  # "user", "trinity", "agent:<id>" oder "module:<id>"
    level: str
    action: str                 # z. B. "model.call", "file.open", "file.write", "payment.request"
    resource: str = ""
    data_class: str = ""
    provider: str = ""
    task_id: str = ""
    purpose: str = ""


@dataclass(frozen=True)
class PolicyDecision:
    action: str                 # allow | ask | deny
    reason: str
    rule_id: str
    policy_version: str = POLICY_VERSION

    @property
    def allowed(self) -> bool:
        return self.action == ALLOW


# Ein Prüfschritt bekommt die Anfrage und gibt None (kein Einwand) oder (allow|ask|deny, Grund, Regel) zurück.
Check = Callable[[PolicyRequest], "tuple[str, str, str] | None"]


def work_providers(settings: dict | None) -> tuple[str, ...]:
    """Für den Arbeitskontext freigegebene Anbieter (contexts.work_providers), klein geschrieben."""
    value = ((settings or {}).get("contexts") or {}).get("work_providers") or []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(dict.fromkeys(str(v).strip().lower() for v in value if str(v).strip()))


@contextlib.contextmanager
def context_scope(context_id: str, providers: Iterable[str] = ()):
    """Alles, was in diesem Ablauf nach außen will, gilt für diesen Kontext (18.4). `providers` ist die
    Freigabe beim Start: was danach freigegeben wird, gilt erst für den nächsten Ablauf."""
    token = _SCOPE.set((str(context_id), tuple(str(p).strip().lower() for p in providers or () if str(p).strip())))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def current_scope() -> tuple[str, tuple[str, ...]]:
    """(Kontext, beim Start freigegebene Anbieter). Ohne Bereich der persönliche Kontext: Gespräch und Stimme
    bleiben Personal (ADR 0001), nur ein Work-Workflow setzt einen Bereich."""
    return _SCOPE.get() or ("personal", ())


@contextlib.contextmanager
def agent_scope(agent_id: str):
    """Was in diesem Ablauf nach außen will, geht als `agent:<agent_id>` mit dessen Vertrag an die Policy Engine.
    Innen gesetzt gilt der innere Agent (Spezialist in der Selbstentwicklung)."""
    token = _AGENT.set(str(agent_id or "").strip() or None)
    try:
        yield
    finally:
        _AGENT.reset(token)


def current_agent() -> str | None:
    """Agent des laufenden Ablaufs, sonst None (dann fragt "trinity")."""
    return _AGENT.get()


@contextlib.contextmanager
def grant_scope(agent_id: str, levels: Iterable[str]):
    """Der Nutzer hat diesem Lauf die Vertrags-Freigabe für `levels` gegeben (Antwort „ja“ auf die Frage der
    Aufgabe). Endet mit dem Block — die Freigabe überdauert den Lauf nie."""
    agent_id = str(agent_id or "").strip()
    token = _GRANTS.set((f"agent:{agent_id}", frozenset(str(lv) for lv in levels)) if agent_id else None)
    try:
        yield
    finally:
        _GRANTS.reset(token)


def _granted(request) -> bool:
    grant = _GRANTS.get()
    return grant is not None and grant[0] == request.actor and request.level in grant[1]


def decide(request: PolicyRequest, *, checks: Iterable[Check] = (), agent: dict | None = None,
           audit: bool = True, allowed_providers: Iterable[str] = ()) -> PolicyDecision:
    """`allowed_providers`: im Arbeitskontext die freigegebenen Anbieter, nur für Modellaufrufe (18.4)."""
    try:
        decision = _decide(request, tuple(checks), agent, tuple(allowed_providers or ()))
    except Exception as exc:   # ein kaputter Prüfschritt öffnet nie eine Tür
        log.warning("Policy-Prüfung fehlgeschlagen: %s", type(exc).__name__)
        decision = PolicyDecision(DENY, "Die Prüfung ist fehlgeschlagen — deshalb abgelehnt.", "engine.error")
    if audit:
        record(request, decision)
    return decision


def _actor_ok(actor) -> bool:
    if actor in ("user", "trinity"):
        return True
    if isinstance(actor, str) and actor.startswith("module:"):
        return bool(_MODULE_ACTOR_RE.match(actor)) and len(actor) <= len("module:") + 96
    if isinstance(actor, str) and actor.startswith("device:"):
        return bool(_DEVICE_ACTOR_RE.match(actor))
    if isinstance(actor, str) and actor.startswith("instance:"):
        return bool(_INSTANCE_ACTOR_RE.match(actor))
    return isinstance(actor, str) and actor.startswith("agent:") and len(actor) > len("agent:")


def _decide(request, checks: tuple, agent: dict | None, allowed_providers: tuple = ()) -> PolicyDecision:
    if not isinstance(request, PolicyRequest):
        return PolicyDecision(DENY, "Unbekannte Anfrage.", "engine.bad_request")
    if request.context_id not in CONTEXTS:
        return PolicyDecision(DENY, f"Unbekannter Kontext '{request.context_id}'.", "engine.unknown_context")
    if request.level not in LEVELS:
        return PolicyDecision(DENY, f"Unbekannte Stufe '{request.level}'.", "engine.unknown_level")
    if not _actor_ok(request.actor):
        return PolicyDecision(DENY, "Unbekannter Akteur.", "engine.unknown_actor")
    if not isinstance(request.action, str) or not request.action.strip():
        return PolicyDecision(DENY, "Keine Aktion angegeben.", "engine.no_action")
    if ACTION_LEVELS.get(request.action, request.level) != request.level:
        return PolicyDecision(DENY, f"Aktion {request.action} braucht die Stufe "
                              f"'{LEVEL_LABELS[ACTION_LEVELS[request.action]]}'.", "engine.level_mismatch")
    if request.actor.startswith("module:") and request.action not in ACTION_LEVELS:
        return PolicyDecision(DENY, "Ein Modul darf nur bekannte Aktionen anfragen.", "module.unknown_action")
    if request.actor.startswith(("device:", "instance:")) and request.action not in ACTION_LEVELS:
        return PolicyDecision(DENY, "Ein externer Peer darf nur bekannte Aktionen anfragen.", "link.unknown_action")
    if request.level in USER_ONLY_LEVELS and request.actor != "user":
        return PolicyDecision(DENY, f"{LEVEL_LABELS[request.level]} darf nur der Nutzer selbst.", "actor.user_only")
    if CONTEXT_RULES[request.context_id][request.level] == DENY and not (
            request.context_id == "work" and request.action in WORK_EXTERNAL_ACTIONS
            and str(request.provider or "").strip().lower() in allowed_providers):
        return PolicyDecision(DENY, "Im Arbeitskontext geht nur an freigegebene Anbieter etwas nach außen "
                              "(contexts.work_providers, 18.4).", f"context.{request.context_id}.{request.level}")
    if request.actor.startswith("agent:"):
        refusal = _agent_refusal(request, agent)
        if refusal is not None:
            return refusal

    asked: PolicyDecision | None = None
    if request.actor.startswith("agent:") and request.level in ((agent or {}).get("approvals") or ()) \
            and not _granted(request):
        asked = PolicyDecision(ASK, f"Stufe '{LEVEL_LABELS[request.level]}' braucht deine Freigabe (Vertrag).",
                               "agent.approval")
    allowed: PolicyDecision | None = None
    for check in checks:
        result = check(request)
        if result is None:
            continue
        verdict, reason, rule_id = result
        if verdict not in _RANK:
            return PolicyDecision(DENY, "Ein Prüfschritt hat unbekannt geantwortet.", "engine.bad_check")
        if verdict == DENY:
            return PolicyDecision(DENY, reason, rule_id)
        if verdict == ASK and asked is None:
            asked = PolicyDecision(ASK, reason, rule_id)
        if verdict == ALLOW and allowed is None:
            allowed = PolicyDecision(ALLOW, reason, rule_id)
    if asked is not None:
        return asked
    return allowed or PolicyDecision(ALLOW, "Erlaubt.", f"context.{request.context_id}.{request.level}")


def _agent_refusal(request: PolicyRequest, agent: dict | None) -> PolicyDecision | None:
    """Ein Agent darf nur, was sein Vertrag nennt (28.1). Ohne Vertrag: nichts."""
    if not isinstance(agent, dict) or f"agent:{agent.get('id')}" != request.actor:
        return PolicyDecision(DENY, "Für diesen Agenten gibt es keinen Vertrag.", "agent.no_contract")
    if agent.get("status") != "active":
        return PolicyDecision(DENY, "Der Agent ist pausiert oder abgeschaltet.", "agent.inactive")
    if request.level not in (agent.get("levels") or ()):
        return PolicyDecision(DENY, f"Stufe '{LEVEL_LABELS[request.level]}' steht nicht im Vertrag.", "agent.level")
    if request.action in ("model.call", "model.local") and not _model_listed(request.resource, agent.get("models")):
        return PolicyDecision(DENY, f"Modell {request.resource} steht nicht im Vertrag.", "agent.model")
    if request.action == "tool.run" and request.resource not in (agent.get("tools") or ()):
        return PolicyDecision(DENY, f"Werkzeug {request.resource} steht nicht im Vertrag.", "agent.tool")
    if request.action in ("memory.read", "memory.write"):
        mode = (agent.get("memory_areas") or {}).get(request.resource)
        if mode not in ("read", "write") or (request.action == "memory.write" and mode != "write"):
            return PolicyDecision(DENY, f"Gedächtnisbereich {request.resource} steht so nicht im Vertrag.",
                                  "agent.memory")
    if request.context_id not in (agent.get("contexts") or ("personal",)):
        return PolicyDecision(DENY, "Der Agent ist für diesen Kontext nicht freigegeben.", "agent.context")
    return None


def _model_listed(resource: str, models) -> bool:
    """Genau gelistet oder `<anbieter>/*` im Vertrag. Den Platzhalter haben nur eingebaute Verträge: eigene
    Verträge nennen ihre Modelle einzeln (agent_registry.validate lässt `*` nie durch)."""
    models = tuple(models or ())
    provider = str(resource or "").split("/", 1)[0]
    return resource in models or (bool(provider) and f"{provider}/*" in models)


# --- Prüfschritte aus den bestehenden Prüfungen (Logik unverändert) -----------------------------------------

def gate_check(gate, task_type) -> Check:
    """Datenschleuse S1.6: dieselbe Frage wie DataGate.blocked_reason, mit dem ROHEN task_type."""
    def check(_request: PolicyRequest):
        if not gate.enabled:
            return (ALLOW, "Datenschleuse ausgeschaltet (Einstellung).", "data_gate.off")
        reason = gate.blocked_reason(_request.provider, task_type)
        return (DENY, reason, "data_gate.blocked") if reason else (ALLOW, "Datenschleuse lässt es durch.",
                                                                    "data_gate.pass")
    return check


def file_check(settings: dict | None, folder, write: bool = False) -> Check:
    """Dateizugriff (Settings → Dateizugriff): ohne Freigabe kein Zugriff, Ändern nur mit Schreib-Freigabe."""
    def check(_request: PolicyRequest):
        from backend.services import file_access

        rule = file_access.rule_for(settings, folder)
        if rule is None:
            return (DENY, "Ordner nicht freigegeben.", "file_access.none")
        if write and not rule.write:
            return (DENY, "Ändern ist in diesem Ordner nicht freigegeben.", "file_access.read_only")
        return (ALLOW, "Ordner freigegeben.", "file_access.ok")
    return check


_WALLET_ACTIONS = {"pay": ALLOW, "ask": ASK, "refuse": DENY}


def from_wallet(decision) -> PolicyDecision:
    """Wallet-Regeln (4.6) in die gemeinsame Form: zahlen = allow, nachfragen = ask, verweigern = deny."""
    action = _WALLET_ACTIONS.get(getattr(decision, "action", None), DENY)
    return PolicyDecision(action, str(getattr(decision, "reason", "") or ""), f"wallet.{action}")


def wallet_check(settings, wallet_request, spent_today, spent_month, budget_left) -> Check:
    def check(_request: PolicyRequest):
        from backend.services import wallet_policy

        mapped = from_wallet(wallet_policy.decide(settings, wallet_request, spent_today, spent_month, budget_left))
        return (mapped.action, mapped.reason, mapped.rule_id)
    return check


# --- Audit-Protokoll (18.5, OE-13) -----------------------------------------------------------------------------

_RESULT = {ALLOW: "freigegeben", ASK: "wartet auf Freigabe", DENY: "abgelehnt"}


def _clean(text, limit: int = 300) -> str:
    from backend.services.diagnostics_service import redact_text

    return redact_text(str(text or ""))[:limit]


def record(request: PolicyRequest, decision: PolicyDecision, payload_sha256: str = "") -> None:
    """Eine Zeile anhängen. Nie rotieren, nie Inhalte; jeder Fehler bleibt hier."""
    try:
        is_model_or_tool = str(request.action).startswith(("model.", "tool."))
        entry = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "actor": _clean(request.actor, 80), "context": _clean(request.context_id, 40),
            "task_id": _clean(request.task_id, 80), "action": _clean(request.action, 80),
            "level": _clean(request.level, 40), "resource": _clean(request.resource),
            "purpose": _clean(request.purpose, 120), "data_class": _clean(request.data_class, 40),
            "decision": decision.action, "rule_id": decision.rule_id, "policy_version": decision.policy_version,
            "approval": "nötig" if decision.action == ASK else ("erteilt" if _granted(request) else "-"),
            "model_or_tool": _clean(request.resource if is_model_or_tool else request.provider, 120),
            "result": _RESULT.get(decision.action, "abgelehnt"),
        }
        if payload_sha256:
            entry["payload_sha256"] = str(payload_sha256)[:64]
        line = json.dumps(entry, ensure_ascii=False)
        with _audit_lock:
            path = Path(AUDIT_PATH)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    except Exception as exc:
        log.warning("Audit-Protokoll nicht geschrieben: %s", type(exc).__name__)


def read_audit(limit: int = 100) -> list[dict]:
    """Die letzten Einträge, neueste zuerst — nur für den Nutzer selbst (Stufe Verwalten)."""
    try:
        with open(AUDIT_PATH, "rb") as handle:   # nur das Ende lesen — die Datei wächst ohne Rotation
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - 512 * 1024))
            lines = handle.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
        if len(out) >= max(1, int(limit)):
            break
    return out
