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
außer der wöchentlichen Frage zur Selbstentwicklung — die hat ihren eigenen
Schalter `self_dev.weekly_question` (Regel 9, Nutzer-Entscheidung 2026-10-25).

Zieldatei 38.3/38.5 (Trinity Personal, Schritt 4, 2026-11-21) — PROTOTYP: zu jedem Satz steht danach in `last_reason`,
welcher Auslöser (`kind`) ihn ausgelöst hat, warum, auf welchen Daten und wie lange er gilt. `proactive.muted` (Liste von
Arten aus KINDS) schaltet einzelne Themen ab — ein stummer Auslöser wird übersprungen, nicht verbraucht. Ruhezeiten,
Tageszyklus, Pause und Höchstzahl prüft der Aufrufer (TrinityCore._proactive_gate), bevor er hier fragt.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.services import self_optimize
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.proactive_agent")

IDLE_THRESHOLD = timedelta(hours=4)
OBSERVATION_WINDOW = timedelta(hours=48)

# Linie S (TRINITY_Zieldatei.md, "Rhythmus"): kein automatischer Selbstentwicklungs-Job — Trinity darf höchstens
# einmal pro Woche FRAGEN, gestartet wird nur auf die Zusage des Nutzers ("starte Selbstentwicklung"), die
# Telegram-Genehmigung bleibt Pflicht. Der Zeitpunkt der letzten Frage steht hier (kein Inhalt, nur Zustand).
RHYTHM_PATH = Path(__file__).resolve().parents[2] / "memory" / "self_dev_rhythm.json"
WEEKLY_QUESTION = ("Soll ich mir einen Verbesserungsvorschlag für mich selbst überlegen? "
                   "Sag „starte Selbstentwicklung“, wenn ja.")
_BUSY_STATUSES = ("proposed", "codegen_running", "testing", "awaiting_approval", "deploying")

# 38.3: Art -> (Bezeichnung, Auslöser, Datengrundlage, Gültigkeit in Stunden). Nur feste Systemtexte, nie Inhalte.
KINDS = {
    "budget": ("Budget", "Tagesbudget hat die Warnschwelle überschritten", "Kosten-Protokoll (Budget-Guard)", 12),
    "fakt": ("Neue Fakten", "Aus dem Gespräch wurde ein Fakt gemerkt", "Gespräch dieser Sitzung", 24),
    "ziel": ("Ziele", "Die Goal Engine hat einen nächsten Schritt vorgeschlagen", "Ziele im Vault", 72),
    # Zieldatei 39 (2026-11-21): Frist eines aktiven Ziels, Teilziels oder einer Routine überschritten
    "frist": ("Fristen", "Eine Frist bei einem Ziel ist überschritten", "Ziele im Vault", 72),
    # Zieldatei 42 (2026-11-21): Prüfdatum einer Entscheidungs-Akte erreicht
    "entscheidung": ("Entscheidungen", "Ein Rückblick auf eine Entscheidung ist fällig", "Entscheidungs-Akten im Vault",
                     72),
    "vorschlag": ("Verbesserungsvorschläge", "Ein Verbesserungsvorschlag wartet", "Selbstoptimierungs-Warteschlange", 72),
    "beobachtung": ("Beobachtungszeit", "48 Stunden Beobachtungszeit sind um", "Zustand der Selbstentwicklung", 72),
    "wochenfrage": ("Wöchentliche Frage", "Die wöchentliche Frage zur Selbstentwicklung ist fällig",
                    "Rhythmus-Zustand (self_dev.weekly_question)", 72),
    "idle": ("Nachfrage nach Pause", "Seit über 4 Stunden keine Interaktion", "Zeitpunkt der letzten Interaktion", 1),
}
# Arten, deren Satz Inhalte trägt (Fakt, Ziel, Vorschlag): im Meldungen-Verlauf steht nur dieser Text — ein gelöschter
# Fakt bleibt so nicht in notices.json liegen.
HISTORY = {
    "fakt": "Ein neuer Fakt wurde gemerkt (Inhalt nur im Gedächtnis).",
    "ziel": "Zu einem Ziel gibt es einen nächsten Schritt (Inhalt im Ziele-Panel).",
    "frist": "Bei einem Ziel ist eine Frist überschritten (Inhalt im Ziele-Panel).",
    "entscheidung": "Ein Rückblick auf eine Entscheidung ist fällig (Inhalt in Entscheidungen/).",
    "vorschlag": "Ein Verbesserungsvorschlag wartet (Inhalt in der Selbstentwicklung).",
}


class ProactiveAgent:
    def __init__(self, settings: dict, budget_guard, memory_service=None, goal_agent=None, decision_records=None):
        self.enabled = cfg_get(settings, "proactive.enabled", True)
        self.budget_guard = budget_guard
        self.memory_service = memory_service
        # 2026-09-25 — Goal Engine: ein offener Ziel-Vorschlag wird einmal erwähnt.
        self.goal_agent = goal_agent
        self.decision_records = decision_records    # Zieldatei 42: fälliger Rückblick auf eine Entscheidung
        self._idle_notice_sent_for: str | None = None
        muted = cfg_get(settings, "proactive.muted", []) or []
        self.muted = {str(k) for k in muted if str(k) in KINDS} if isinstance(muted, list) else set()
        self.last_reason: dict | None = None
        self.weekly_question = bool(cfg_get(settings, "self_dev.enabled", False)) and \
            bool(cfg_get(settings, "self_dev.weekly_question", True))
        try:
            self.weekly_question_days = max(1.0, float(cfg_get(settings, "self_dev.weekly_question_days", 7)))
        except (TypeError, ValueError):
            self.weekly_question_days = 7.0

    def _hit(self, kind: str, text: str) -> str:
        label, reason, basis, hours = KINDS[kind]
        self.last_reason = {"kind": kind, "label": label, "reason": reason, "basis": basis, "hours": hours}
        if kind in HISTORY:              # Regel 8: der Verlauf (JSON) bekommt nie den Inhalt, nur einen festen Satz
            self.last_reason["history"] = HISTORY[kind]
        return text

    def _open(self, kind: str) -> bool:
        return kind not in self.muted

    def maybe_get_message(self) -> str | None:
        self.last_reason = None
        if not self.enabled:
            # 2026-10-25 (Nutzer-Entscheidung): die wöchentliche Frage hat ihren eigenen Schalter
            # (self_dev.weekly_question) — proactive.enabled schaltet nur die übrigen Meldungen ab. Vorher kam sie
            # bei abgeschaltetem Proaktiv-Modus nie, und das Linie-S-Kriterium „zwei Wochen Rhythmus“ stand still.
            weekly = self._maybe_weekly_question() if self._open("wochenfrage") else None
            return self._hit("wochenfrage", weekly) if weekly else None

        if self._open("budget") and self.budget_guard is not None and self.budget_guard.pending_voice_notice:
            self.budget_guard.pending_voice_notice = False
            pct = self.budget_guard.spent_pct()
            return self._hit("budget", f"Kurzer Hinweis: {pct:.0f} Prozent des Tagesbudgets sind heute schon weg.")

        if self._open("fakt") and self.memory_service is not None and self.memory_service.pending_fact_notice:
            fact = self.memory_service.pending_fact_notice
            self.memory_service.pending_fact_notice = None
            return self._hit("fakt", f"Kurz notiert: {fact}")

        if self._open("ziel") and self.goal_agent is not None:
            try:
                goal_notice = self.goal_agent.pending_notice()
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.debug("Ziel-Hinweis nicht verfügbar: %s", exc)
                goal_notice = None
            if goal_notice:
                return self._hit("ziel", goal_notice)

        if self._open("frist") and self.goal_agent is not None:
            try:
                deadline = self.goal_agent.deadline_notice()
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.debug("Fristen-Hinweis nicht verfügbar: %s", exc)
                deadline = None
            if deadline:
                return self._hit("frist", deadline)

        if self._open("entscheidung") and self.decision_records is not None:
            try:
                decision_notice = self.decision_records.due_notice()
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.debug("Entscheidungs-Hinweis nicht verfügbar: %s", exc)
                decision_notice = None
            if decision_notice:
                return self._hit("entscheidung", decision_notice)

        suggestion = self_optimize.get_pending_suggestion() if self._open("vorschlag") else None
        if suggestion is not None:
            self_optimize.mark_suggestion_mentioned(suggestion)
            return self._hit("vorschlag", f"Ich habe einen Verbesserungsvorschlag, wenn du magst: {suggestion['suggestion']}")

        observation_message = self._maybe_observation_question() if self._open("beobachtung") else None
        if observation_message is not None:
            return self._hit("beobachtung", observation_message)

        weekly = self._maybe_weekly_question() if self._open("wochenfrage") else None
        if weekly is not None:
            return self._hit("wochenfrage", weekly)

        last = self_optimize.get_last_interaction_time() if self._open("idle") else None
        if last is not None:
            now = datetime.now(timezone.utc)
            last_key = last.isoformat()
            if now - last > IDLE_THRESHOLD and self._idle_notice_sent_for != last_key:
                self._idle_notice_sent_for = last_key
                return self._hit("idle", "Ich bin noch da. Brauchst du was?")

        return None

    def _maybe_weekly_question(self, now: datetime | None = None) -> str | None:
        """Höchstens alle `self_dev.weekly_question_days` Tage (Standard 7) — nie, solange schon ein Vorschlag
        unterwegs ist, und nie bei abgeschalteter Selbstentwicklung."""
        if not self.weekly_question:
            return None
        now = now or datetime.now(timezone.utc)
        try:
            if self_optimize.list_suggestions_by_status(*_BUSY_STATUSES):
                return None
            state = json.loads(RHYTHM_PATH.read_text(encoding="utf-8")) if RHYTHM_PATH.exists() else {}
        except (OSError, ValueError):
            state = {}
        last = state.get("asked_at")
        try:
            if last and now - datetime.fromisoformat(last) < timedelta(days=self.weekly_question_days):
                return None
        except ValueError:
            pass
        history = [*(state.get("history") or []), now.isoformat()][-20:]
        try:
            RHYTHM_PATH.parent.mkdir(parents=True, exist_ok=True)
            RHYTHM_PATH.write_text(json.dumps({"asked_at": now.isoformat(), "history": history}), encoding="utf-8")
        except OSError as exc:  # Regel 4: lieber einmal zu oft fragen als abstürzen
            logger.debug("Rhythmus-Zustand nicht speicherbar: %s", exc)
        return WEEKLY_QUESTION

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
