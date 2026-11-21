"""
Freigaben im Dashboard (Vorschlag 4 der Bestandsaufnahme, 2026-11-11, Zieldatei 5.6) — damit Rückfragen auch ohne
Telegram gehen: offene Zahlungen und Budget-Angebote (4.6), Ziel-Vorschläge (Goal Engine) und Vorschläge der
Selbstentwicklung, die auf Genehmigung warten.

Sicherheitskern (Regel ⑦, „Genehmigungs- und Freigabeprozess“): Das Dashboard hört im WLAN. Freigaben gibt es dort
deshalb NUR mit eingeschalteter Anmeldung und gesetzter PIN bzw. Passkey (`available`), unabhängig davon, ob die
übrigen Endpunkte offen sind. Entschieden wird ausschließlich über die vorhandenen, idempotenten Wege
(Payments.decide/decide_budget, GoalAgent.decide, SelfDevOrchestrator.handle_decision) — hier wird nichts selbst
gebucht, signiert oder deployt, und jede Entscheidung prüft dort erneut, ob sie noch offen ist.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from backend.dashboard import auth
from backend.services import self_optimize
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.dashboard.approvals")

KINDS = ("payment", "budget", "goal", "self_dev")
_NOTICE_KINDS = {"payment_decide": "payment", "budget_decide": "budget"}
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def available(settings: dict[str, Any]) -> bool:
    """Freigaben im Dashboard nur mit Anmeldung UND eingerichteter PIN/Passkey."""
    return (bool(cfg_get(settings, "dashboard.enabled", True)) and auth.is_enabled(settings)
            and auth.is_configured(settings))


def pending(core) -> list[dict[str, Any]]:
    """Alle offenen Freigaben, älteste Rückfragen zuerst. Nie eine Exception (Regel 4)."""
    items: list[dict[str, Any]] = []
    try:
        with core._notice_lock:
            notices = list(core._active_notices.values())
        for notice in notices:
            for choice in notice.get("choices") or []:
                kind = _NOTICE_KINDS.get(choice.get("type"))
                if kind and choice.get("approve") is True:
                    items.append({"kind": kind, "id": str(choice.get("id")), "text": str(notice.get("text", ""))})
    except Exception as exc:  # noqa: BLE001
        logger.warning("Offene Zahlungen nicht gelesen: %s", exc)
    try:
        goal_agent = getattr(core, "goal_agent", None)
        if goal_agent is not None and goal_agent.enabled:
            for goal in goal_agent.visible_goals(include_closed=False):   # 39: nur der aktive Kontext
                for proposal in goal.get("proposals", []):
                    if proposal.get("status") == "pending":
                        items.append({"kind": "goal", "id": str(proposal.get("id")),
                                      "text": f"Ziel „{goal.get('title', '')}“: {proposal.get('title', '')}"})
    except Exception as exc:  # noqa: BLE001
        logger.warning("Ziel-Vorschläge nicht gelesen: %s", exc)
    try:
        for entry in self_optimize.list_suggestions_by_status("awaiting_approval"):
            text = str(entry.get("description") or entry.get("suggestion") or "").strip()
            files = ", ".join(entry.get("target_files") or [])
            items.append({"kind": "self_dev", "id": str(entry.get("id")),
                          "text": f"Selbstentwicklung: {text}" + (f" (Dateien: {files})" if files else ""),
                          "expires_at": (entry.get("approval") or {}).get("expires_at")})
    except Exception as exc:  # noqa: BLE001
        logger.warning("Selbstentwicklungs-Vorschläge nicht gelesen: %s", exc)
    return items


def decide(core, kind: str, item_id: str, approve: bool) -> tuple[bool, str]:
    """Leitet die Entscheidung an den vorhandenen Weg weiter. (ok, Meldung)."""
    if kind not in KINDS or not isinstance(item_id, str) or not _ID_RE.fullmatch(item_id):
        return False, "Unbekannte Freigabe."
    # Nur, was gerade wirklich offen ist — kein Raten von IDs, keine Entscheidung über Fremdes
    if not any(i["kind"] == kind and i["id"] == item_id for i in pending(core)):
        return False, "Diese Freigabe ist nicht mehr offen."
    if kind == "payment":
        message = core.payments.decide(item_id, approve, "dashboard")
    elif kind == "budget":
        message = core.payments.decide_budget(item_id, approve, "dashboard")
    elif kind == "goal":
        message = str(core.goal_agent.decide(item_id, approve, "dashboard").get("message") or "")
    else:
        core.self_dev.handle_decision(item_id, "approve" if approve else "reject")
        message = "Selbstentwicklung: übernommen." if approve else "Selbstentwicklung: abgelehnt, nichts geändert."
    self_optimize.log_event("dashboard_approval", kind=kind, id=item_id, approve=bool(approve))
    try:
        core.broadcast({"type": "message", "role": "trinity", "text": message})
    except Exception:  # noqa: BLE001 — Regel 4: die Entscheidung gilt trotzdem
        pass
    return True, message
