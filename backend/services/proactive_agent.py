"""
ProactiveAgent — Trinity meldet sich von sich aus (siehe CLAUDE.md
"Proaktives Verhalten").

Regeln:
- Self-Optimize-Vorschlag vorhanden -> erwähnen
- Budget-Warnung ausgelöst -> im nächsten Turn erwähnen
- Neue Fakten automatisch extrahiert (MemoryService.maybe_extract_fact) ->
  kurze Bestätigung was gemerkt wurde
- Letzte Interaktion > 4h her -> "Ich bin noch da. Brauchst du was?"
- Immer nur 1 Satz, NIE während ein Turn läuft (Aufrufer ruft
  `maybe_get_message()` deshalb bewusst nur zwischen zwei Voice-Loop-Zyklen
  auf, nie mitten in einem — siehe TrinityCore.start_conversation_loop_thread)

Priorität bei mehreren gleichzeitig zutreffenden Triggern: Budget-Warnung
zuerst (sicherheitsrelevant), dann neu gemerkter Fakt (zeitnah relevant),
dann Self-Optimize, dann Idle-Hinweis — pro Aufruf wird bewusst nur EIN
Satz zurückgegeben (Regel: max 1 Satz). `proactive.enabled` in
settings.json schaltet alles ab (Regel 9).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from backend.services import self_optimize
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.proactive_agent")

IDLE_THRESHOLD = timedelta(hours=4)


class ProactiveAgent:
    def __init__(self, settings: dict, budget_guard, memory_service=None):
        self.enabled = cfg_get(settings, "proactive.enabled", True)
        self.budget_guard = budget_guard
        self.memory_service = memory_service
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

        suggestion = self_optimize.get_pending_suggestion()
        if suggestion is not None:
            self_optimize.mark_suggestion_mentioned(suggestion)
            return f"Ich habe einen Verbesserungsvorschlag, wenn du magst: {suggestion['suggestion']}"

        last = self_optimize.get_last_interaction_time()
        if last is not None:
            now = datetime.now(timezone.utc)
            last_key = last.isoformat()
            if now - last > IDLE_THRESHOLD and self._idle_notice_sent_for != last_key:
                self._idle_notice_sent_for = last_key
                return "Ich bin noch da. Brauchst du was?"

        return None
