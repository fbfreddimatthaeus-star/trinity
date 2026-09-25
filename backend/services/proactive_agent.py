"""
ProactiveAgent — Trinity meldet sich von sich aus (siehe CLAUDE.md
"Proaktives Verhalten").

Regeln:
- Self-Optimize-Vorschlag vorhanden -> erwähnen
- Budget-Warnung ausgelöst -> im nächsten Turn erwähnen
- Neue Fakten automatisch extrahiert (MemoryService.maybe_extract_fact) ->
  kurze Bestätigung was gemerkt wurde
- Goal Engine hat einen neuen Vorschlag zu einem Ziel (2026-09-25) -> einmal
  erwähnen (GoalAgent.pending_notice)
- 48h-Beobachtungszeitraum für autonome Selbstentwicklung abgelaufen (Zieldatei
  Phase 6, self_optimize.start_observation_period()) -> EINMALIG fragen, ob
  self_dev.enabled dauerhaft aktiviert bleiben soll
- Letzte Interaktion > 4h her -> "Ich bin noch da. Brauchst du was?"
- Immer nur 1 Satz, NIE während ein Turn läuft (Aufrufer ruft
  `maybe_get_message()` deshalb bewusst nur zwischen zwei Voice-Loop-Zyklen
  auf, nie mitten in einem — siehe TrinityCore.start_conversation_loop_thread)

Priorität bei mehreren gleichzeitig zutreffenden Triggern: Budget-Warnung
zuerst (sicherheitsrelevant), dann neu gemerkter Fakt (zeitnah relevant),
dann ein Ziel-Vorschlag, dann Self-Optimize, dann die (seltene, einmalige) 48h-Beobachtungsfrage,
dann Idle-Hinweis — pro Aufruf wird bewusst nur EIN Satz zurückgegeben
(Regel: max 1 Satz). `proactive.enabled` in settings.json schaltet alles ab
(Regel 9).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from backend.services import self_optimize
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.proactive_agent")

IDLE_THRESHOLD = timedelta(hours=4)
OBSERVATION_WINDOW = timedelta(hours=48)


class ProactiveAgent:
    def __init__(self, settings: dict, budget_guard, memory_service=None, goal_agent=None):
        self.enabled = cfg_get(settings, "proactive.enabled", True)
        self.budget_guard = budget_guard
        self.memory_service = memory_service
        # 2026-09-25 — Goal Engine: ein offener Ziel-Vorschlag wird einmal erwähnt.
        self.goal_agent = goal_agent
        self._idle_notice_sent_for: str | None = None

    def maybe_get_message(self) -> str | None:
        if not self.enabled:
            return None

        if self.budget_guard is not None and self.budget_guard.pending_voice_notice:
            self.budget_guard.pending_voice_notice = False
            pct = self.budget_guard.spent_pct()
            return f"Kurzer Hinweis: {pct:.0f} Prozent des Tagesbudgets sind heute schon weg."

        if self.memory_service is not None and self.memory_service.pending_fact_notice:
            fact = self.memory_service.pending_fact_notice
            self.memory_service.pending_fact_notice = None
            return f"Kurz notiert: {fact}"

        if self.goal_agent is not None:
            try:
                goal_notice = self.goal_agent.pending_notice()
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.debug("Ziel-Hinweis nicht verfügbar: %s", exc)
                goal_notice = None
            if goal_notice:
                return goal_notice

        suggestion = self_optimize.get_pending_suggestion()
        if suggestion is not None:
            self_optimize.mark_suggestion_mentioned(suggestion)
            return f"Ich habe einen Verbesserungsvorschlag, wenn du magst: {suggestion['suggestion']}"

        observation_message = self._maybe_observation_question()
        if observation_message is not None:
            return observation_message

        last = self_optimize.get_last_interaction_time()
        if last is not None:
            now = datetime.now(timezone.utc)
            last_key = last.isoformat()
            if now - last > IDLE_THRESHOLD and self._idle_notice_sent_for != last_key:
                self._idle_notice_sent_for = last_key
                return "Ich bin noch da. Brauchst du was?"

        return None

    @staticmethod
    def _maybe_observation_question() -> str | None:
        """Zieldatei Phase 6: 48h nach `start_observation_period()` fragt
        Trinity EINMALIG proaktiv, ob die autonome Selbstentwicklung
        dauerhaft aktiviert bleiben soll. Kein Beobachtungszeitraum
        gestartet oder Frage schon gestellt -> None (kein Absturz, Regel 4)."""
        state = self_optimize.get_observation_state()
        if state is None or state.get("asked"):
            return None
        try:
            started_at = datetime.fromisoformat(state["started_at"])
        except (KeyError, ValueError):
            return None
        if datetime.now(timezone.utc) - started_at < OBSERVATION_WINDOW:
            return None

        self_optimize.mark_observation_question_asked()
        if state.get("crash_loop_reverted"):
            return (
                "48 Stunden Beobachtungszeitraum für die autonome Selbstentwicklung sind um — "
                "dabei gab es einen automatischen Rollback nach einem Absturz. Soll ich sie trotzdem "
                "dauerhaft aktiviert lassen, oder sicherheitshalber wieder ausschalten?"
            )
        return (
            "48 Stunden Beobachtungszeitraum für die autonome Selbstentwicklung sind um, ohne "
            "unbehandelten Fehler. Soll ich sie dauerhaft aktiviert lassen?"
        )
