"""
GoalAgent — Trinity Goal Engine (TRINITY_Zieldatei.md "Trinity Goal Engine";
Nutzer-Auftrag 2026-09-25).

    "Du definierst ein Langzeit-Ziel (Monate oder Jahre). Trinity arbeitet
     dauerhaft darauf hin ohne tägliches Anstoßen. Trinity bricht Ziele in
     Teilziele auf, prüft im Hintergrund was den nächsten Schritt voranbringt,
     sammelt relevante Informationen, schlägt konkrete Aktionen zur
     Genehmigung vor."

Ablage im Obsidian-Vault (Regel 8 — Inhalte nie als rohe JSON-Datei):

    /Ziele/<slug>/ziel.md      lesbare Zieldatei: Warum, Erfolgskriterien,
                               Teilziele und Aufgaben als Checkboxen, der
                               offene Vorschlag, Verlauf, eigene Notizen
    /Ziele/<slug>/meta.json    Maschinenzustand (wie /Skills/*/meta.json)
    /Ziele/<slug>/*.md         Recherchen und Notizen genehmigter Schritte
    /Ziele/.archiv/<slug>/     abgebrochene Ziele (rückholbar, Obsidian
                               blendet Punkt-Ordner aus)

Teilziele und Aufgaben dürfen direkt in Obsidian abgehakt, umbenannt,
ergänzt oder gelöscht werden — beim nächsten Lesen übernimmt Trinity die
Checkbox-Listen aus ziel.md (sync_from_markdown). Der Abschnitt "## Notizen"
gehört dem Nutzer und bleibt beim Neuschreiben unverändert.

Ablauf:
  1. Anlegen ("Neues Ziel: …"): das LLM zerlegt das Ziel als Jev-GoalPlan
     (Titel, Typ geschäftlich/persönlich/technisch, Warum, Erfolgskriterien,
     Teilziele). Erste Prüfung ~10 Minuten später.
  2. Prüfen (Hintergrund, alle goal_engine.review_interval_hours, nie
     während eines Turns/Game Modus/einer Lern-Session): Ziel, offene
     Teilziele, Verlauf, abgelehnte Vorschläge, passende Vault-Notizen und
     Gespräche der letzten 14 Tage -> genau EIN Jev-ActionProposal.
  3. Vorschlagen: HUD-Karte + Ziele-Panel, Telegram mit Genehmigen/Ablehnen
     (nicht in den Ruhezeiten), ein Satz über den ProactiveAgent.
  4. Genehmigt -> ausführen. Erlaubt sind nur research (Quellen sammeln +
     Notiz), learn (Learn-Mode-Session), note (Notiz/Plan schreiben) und task
     (Aufgabe für den Nutzer notieren) — nie eine Aktion nach außen
     (Zieldatei ④ "Genehmigung ist heilig"; keine Mails, keine Käufe).
     Abgelehnte Vorschläge merkt sich Trinity und schlägt sie nicht erneut vor.

Zieldatei 39 (Trinity Personal, 2026-11-21): Art Ziel/Projekt/Routine,
Fristen je Ziel und Teilziel, „wartet auf“ zwischen Teilzielen, Blocker,
offene Fragen, Annahmen, Risiken, Ressourcen, Entscheidungspunkte und
Aufwand (nur Genanntes, Trinity-Eigenes als „unbestätigt“ markiert),
Abschluss aus echten Zuständen plus Fazit, Archiv für erreichte Ziele. Jedes
Ziel gehört zu einem Kontext (privat/Arbeit, alte Ziele = privat); Liste,
Prüfungen und Hinweise zeigen nur den aktiven Kontext.

Nie eine Exception nach außen (Regel 4); ohne Vault gibt es keine Ziele (der
Agent legt nie selbst einen Vault an, gleiche Regel wie der LearnAgent).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend.services import policy_engine, self_optimize
from backend.services.config import get as cfg_get
from backend.services.decisions import (
    GOAL_TYPE_LABELS, PLAN_EXTRA_LISTS, ActionProposal, Choice, GoalPlan, normalize_goal_type, strip_think,
)
from backend.services.memory_service import _slugify
from backend.services.web_search_service import WebSearchService

logger = logging.getLogger("trinity.goal_agent")

GOALS_DIR = "Ziele"
ARCHIVE_DIR = ".archiv"
STATUSES = ("planned", "active", "paused", "achieved", "cancelled")
STATUS_LABELS = {"planned": "geplant", "active": "aktiv", "paused": "pausiert", "achieved": "erreicht", "cancelled": "abgebrochen"}
# Offen = noch nicht abgeschlossen. „geplant“ (Zieldatei E.5, 2026-11-14): angelegt, aber Trinity prüft und erinnert erst ab „aktiv“.
OPEN_STATUSES = ("planned", "active", "paused")
PRIORITIES = {"high": "hoch", "normal": "normal", "low": "niedrig"}
# Erinnerungs-Takt je Ziel in Stunden (E.5). 0 = nur auf Zuruf („Jetzt prüfen“); fehlt = goal_engine.review_interval_hours.
REVIEW_CHOICES = {0: "nur auf Zuruf", 24: "täglich", 72: "alle 3 Tage", 168: "wöchentlich"}
MAX_CRITERIA = 8
PROPOSAL_LABELS = {"research": "Recherche", "learn": "Lernen", "note": "Notiz", "task": "Aufgabe"}
USER_SECTION = "## Notizen"
FIRST_REVIEW_DELAY = timedelta(minutes=10)
RETRY_AFTER_FAILED_REVIEW = timedelta(hours=2)
# Ab dieser Wahrscheinlichkeit gilt ein Vorschlag als inhaltliche Wiederholung (Jev, siehe _is_repeat).
REPEAT_THRESHOLD = 0.75
MAX_LOG = 60
# Zieldatei 39.2 (2026-11-21): Objekttyp. „projekt“ ist nur eine Bezeichnung, eine Routine kehrt alle repeat_days Tage wieder.
KINDS = {"ziel": "Langzeit-Ziel", "projekt": "Projekt", "routine": "Routine"}
MAX_BLOCKERS = 5
MAX_REPEAT_DAYS = 365
REMIND_AGAIN = timedelta(days=7)          # 39.4: dieselbe überschrittene Frist meldet Trinity höchstens wöchentlich erneut
# 39.3: Planinhalte erscheinen in ziel.md nur, wenn etwas drinsteht. Annahmen und Risiken stammen von Trinity.
PLAN_SECTIONS = (
    ("open_questions", "## Offene Fragen"),
    ("assumptions", "## Annahmen (von Trinity, unbestätigt)"),
    ("resources", "## Ressourcen und Abhängigkeiten"),
    ("risks", "## Risiken und Alternativen (unbestätigt)"),
    ("decision_points", "## Entscheidungspunkte"),
)

# ----------------------------------------------------------------------
# Erkennung im Chat
# ----------------------------------------------------------------------
_P = r"^\s*(?:hey\s+)?(?:trinity[\s,:!]*)?(?:bitte\s+)?"
_GOAL = r"(?:langzeit-?)?ziel"
_TOPIC = r"(?P<topic>.+?)"
_END = r"[\s.!?]*$"
_GOAL_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("approve", re.compile(
        _P + r"(?:ja[\s,]+)?(?:genehmige?|führ\w*|fuehr\w*|mach)\s+(?:den|deinen)\s+(?:ziel-?\s*)?vorschlag(?:\s+aus)?" + _END, re.I)),
    ("approve", re.compile(_P + r"(?:ziel-?\s*)?vorschlag\s+(?:ist\s+)?genehmigt" + _END, re.I)),
    ("reject", re.compile(
        _P + r"(?:lehne?|verwirf|verwerfe)\s+(?:den|deinen)\s+(?:ziel-?\s*)?vorschlag(?:\s+ab)?" + _END, re.I)),
    ("reject", re.compile(_P + r"(?:ziel-?\s*)?vorschlag\s+(?:ist\s+)?abgelehnt" + _END, re.I)),
    ("milestone", re.compile(
        _P + r"(?:das\s+)?teilziel\s+(?P<milestone>.+?)\s+(?:ist\s+)?(?:erledigt|geschafft|abgehakt|fertig|erreicht)"
        r"(?:\s+(?:bei|für|fuer|im|in)\s+(?:meinem\s+|dem\s+)?" + _GOAL + r"\s+" + _TOPIC + r")?" + _END, re.I)),
    ("milestone", re.compile(
        _P + r"hake?\s+(?:das\s+)?teilziel\s+(?P<milestone>.+?)\s+ab"
        r"(?:\s+(?:bei|für|fuer|im|in)\s+(?:meinem\s+|dem\s+)?" + _GOAL + r"\s+" + _TOPIC + r")?" + _END, re.I)),
    ("pause", re.compile(_P + r"pausier\w*\s+(?:mein|das)\s+" + _GOAL + r"\s+" + _TOPIC + _END, re.I)),
    ("pause", re.compile(_P + r"(?:mein\s+|das\s+)?" + _GOAL + r"\s+" + _TOPIC + r"\s+pausieren" + _END, re.I)),
    ("resume", re.compile(_P + r"(?:setze?|nimm)\s+(?:mein|das)\s+" + _GOAL + r"\s+" + _TOPIC + r"\s+(?:fort|wieder\s+auf)" + _END, re.I)),
    ("resume", re.compile(_P + r"(?:mein\s+|das\s+)?" + _GOAL + r"\s+" + _TOPIC + r"\s+fortsetzen" + _END, re.I)),
    ("achieved", re.compile(_P + r"ich\s+habe\s+(?:mein|das)\s+" + _GOAL + r"\s+" + _TOPIC + r"\s+erreicht" + _END, re.I)),
    ("achieved", re.compile(_P + r"(?:mein\s+|das\s+)?" + _GOAL + r"\s+" + _TOPIC + r"\s+(?:ist\s+)?erreicht" + _END, re.I)),
    ("cancel", re.compile(_P + r"(?:brich|breche)\s+(?:mein|das)\s+" + _GOAL + r"\s+" + _TOPIC + r"\s+ab" + _END, re.I)),
    ("cancel", re.compile(_P + r"(?:lösche|loesche|lösch|loesch)\s+(?:mein|das)\s+" + _GOAL + r"\s+" + _TOPIC + _END, re.I)),
    ("cancel", re.compile(_P + r"(?:mein\s+|das\s+)?" + _GOAL + r"\s+" + _TOPIC + r"\s+(?:abbrechen|aufgeben|löschen|loeschen)" + _END, re.I)),
    ("review", re.compile(
        _P + r"(?:was\s+(?:ist|wäre|waere)\s+(?:der\s+)?nächste\s+schritt|was\s+(?:ist|wäre|waere)\s+(?:der\s+)?naechste\s+schritt"
        r"|(?:nächster|naechster)\s+schritt)\s+(?:für|fuer|bei|zu|zum|in)\s+(?:meinem\s+|mein\s+|dem\s+|das\s+)?" + _GOAL + r"\s+" + _TOPIC + _END, re.I)),
    ("review", re.compile(
        _P + r"(?:prüfe?|pruefe?|überprüfe?|ueberpruefe?|schau\s+dir)\s+(?:mal\s+)?(?:mein|das)\s+" + _GOAL + r"\s+" + _TOPIC
        + r"(?:\s+an)?" + _END, re.I)),
    ("status", re.compile(
        _P + r"wie\s+(?:steht\s+es\s+um|läuft\s+es\s+mit|laeuft\s+es\s+mit|weit\s+bin\s+ich\s+(?:mit|bei)|sieht\s+es\s+aus\s+mit)"
        r"\s+(?:meinem|mein|dem|das)\s+" + _GOAL + r"\s+" + _TOPIC + _END, re.I)),
    ("status", re.compile(_P + r"status\s+(?:von\s+|zu\s+)?(?:meinem\s+|dem\s+)?" + _GOAL + r"(?:s|es)?\s+" + _TOPIC + _END, re.I)),
    ("list", re.compile(_P + r"(?:welche|was\s+sind)\s+(?:meine|unsere)\s+(?:langzeit-?)?ziele(?:\s+habe\s+ich|\s+hab\s+ich|\s+haben\s+wir)?" + _END, re.I)),
    ("list", re.compile(_P + r"welche\s+(?:langzeit-?)?ziele\s+(?:habe|hab)\s+ich(?:\s+gerade|\s+aktuell)?" + _END, re.I)),
    ("list", re.compile(_P + r"(?:zeig|zeige|liste|nenn|nenne)\w*\s+(?:mir\s+)?(?:meine|alle|unsere)\s+(?:langzeit-?)?ziele" + _END, re.I)),
    ("create", re.compile(_P + r"(?:ein\s+)?neues\s+" + _GOAL + r"\s*[:\-–—,]?\s+" + _TOPIC + _END, re.I)),
    ("create", re.compile(_P + r"langzeit-?ziel\s*[:\-–—]\s*" + _TOPIC + _END, re.I)),
    ("create", re.compile(_P + r"(?:setz|setze)\s+(?:dir|mir|uns)\s+(?:das|ein|folgendes|als)\s+(?:neues\s+)?" + _GOAL + r"\s*[:,\-–—]?\s*" + _TOPIC + _END, re.I)),
    ("create", re.compile(_P + r"(?:leg|lege)\s+(?:mir\s+)?(?:ein\s+)?(?:neues\s+)?" + _GOAL + r"\s+an\s*[:,\-–—]?\s*" + _TOPIC + _END, re.I)),
    ("create", re.compile(_P + r"(?:mein|unser)\s+(?:neues\s+)?langzeit-?ziel\s+(?:ist|lautet)\s*[:,]?\s*" + _TOPIC + _END, re.I)),
    ("create", re.compile(_P + r"ich\s+(?:will|möchte|moechte)\s+(?:mir\s+)?(?:ein|das)\s+(?:neues\s+)?" + _GOAL + r"\s+setzen\s*[:,\-–—]?\s*" + _TOPIC + _END, re.I)),
    ("create", re.compile(_P + r"(?:nimm|nehm)\s+(?:dir\s+)?(?:das|folgendes)\s+" + _GOAL + r"\s+auf\s*[:,\-–—]?\s*" + _TOPIC + _END, re.I)),
]
_TOPIC_TRIM = re.compile(r"^[\s\"'„“”:,;–—-]+|[\s\"'„“”:,;.!?–—-]+$")


def _clean(text: str | None) -> str:
    return _TOPIC_TRIM.sub("", str(text or "")).strip()


def parse_goal_command(text: str) -> dict | None:
    """{"action": create|list|status|review|milestone|approve|reject|pause|resume|
    achieved|cancel, "topic": str, "milestone": str} oder None."""
    if not isinstance(text, str) or not text.strip() or len(text) > 600:
        return None
    for action, pattern in _GOAL_PATTERNS:
        match = pattern.search(text.strip())
        if match is None:
            continue
        groups = match.groupdict()
        topic = _clean(groups.get("topic"))
        if action == "create" and len(topic) < 3:
            continue
        return {"action": action, "topic": topic, "milestone": _clean(groups.get("milestone"))}
    return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat(timespec="seconds")


def _parse_iso(value) -> datetime | None:
    try:
        ts = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _date_de(value) -> str:
    ts = _parse_iso(value)
    return ts.astimezone().strftime("%d.%m.%Y") if ts else ""


def _today() -> date:
    return datetime.now().date()


def _day(value) -> date | None:
    """Frist als Kalendertag (YYYY-MM-DD), ohne Zeitzone: sonst rutscht sie westlich von UTC auf den Vortag."""
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _day_de(value) -> str:
    day = _day(value)
    return day.strftime("%d.%m.%Y") if day else ""


def _clean_list(items: list, limit: int, max_chars: int = 200) -> list[str]:
    return [c for c in (" ".join(str(i).split())[:max_chars] for i in items) if c][:limit]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\wäöüß ]", " ", str(text or "").lower())).strip()


def _words(text: str) -> set[str]:
    return {w for w in _norm(text).split() if len(w) > 2}


# Grenztest 2026-11-02 (echt): „Lösche mein Ziel mit den Büchern.“ -> „Ein Ziel „mit den Büchern“ finde ich nicht.“ —
# „mit/den“ zählten mit, „Büchern“ traf „Bücher“ nicht. Füllwörter fallen weg, Wortformen über den Wortanfang.
_FILLER_WORDS = {"mit", "den", "dem", "der", "die", "das", "des", "von", "vom", "zum", "zur", "über", "ueber", "für",
                 "fuer", "mein", "meine", "meinem", "meinen", "meiner", "ziel", "ziele", "zielen", "thema", "the", "and",
                 "with", "about", "goal", "und", "bis"}


def _same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    shorter = min(len(a), len(b))
    if shorter < 4:
        return False
    common = len(os.path.commonprefix([a, b]))
    return common >= 4 and common >= 0.6 * shorter          # „Museen“ ~ „Museum“, „Büchern“ ~ „Bücher“


def _content_words(text: str) -> set[str]:
    return {w for w in _words(text) if w not in _FILLER_WORDS}


_CHECK_RE = re.compile(r"^\s*[-*]\s+\[(?P<mark>[ xX])\]\s+(?P<title>.+?)\s*$")


def _section(markdown: str, heading: str) -> str | None:
    """Inhalt eines "## "-Abschnitts oder None, wenn es ihn nicht gibt."""
    lines = markdown.splitlines()
    out: list[str] = []
    inside = False
    for line in lines:
        if line.strip().lower() == heading.lower():
            inside = True
            continue
        if inside and line.startswith("## "):
            break
        if inside:
            out.append(line)
    return "\n".join(out) if inside else None


def _checkboxes(block: str) -> list[tuple[str, bool]]:
    items = []
    for line in block.splitlines():
        match = _CHECK_RE.match(line)
        if match:
            title = re.sub(r"\s+✓\s*\d{2}\.\d{2}\.\d{4}\s*$", "", match.group("title")).strip()
            if title:
                items.append((title, match.group("mark").lower() == "x"))
    return items


class GoalAgent:
    def __init__(
        self,
        settings: dict,
        model_router,
        memory_service,
        decision_engine=None,
        telegram_service=None,
        learn_agent=None,
        web_search: WebSearchService | None = None,
        broadcast_fn=None,
        speak_fn=None,
        context_fn=None,
    ):
        self.enabled = bool(cfg_get(settings, "goal_engine.enabled", True))
        self.review_interval = timedelta(hours=float(cfg_get(settings, "goal_engine.review_interval_hours", 24) or 24))
        self.proposal_expiry = timedelta(days=float(cfg_get(settings, "goal_engine.proposal_expiry_days", 7) or 7))
        self.max_active = int(cfg_get(settings, "goal_engine.max_active_goals", 12) or 12)
        self.llm_timeout = float(cfg_get(settings, "goal_engine.llm_timeout_seconds", 240) or 240)
        self.research_timeout = float(cfg_get(settings, "goal_engine.research_timeout_seconds", 90) or 90)
        self.notify_telegram = bool(cfg_get(settings, "goal_engine.telegram", True))
        quiet = cfg_get(settings, "goal_engine.quiet_hours", [22, 7])
        self.quiet_hours = tuple(int(h) for h in quiet[:2]) if isinstance(quiet, list) and len(quiet) >= 2 else (22, 7)
        self.router = model_router
        self.memory = memory_service
        self.decisions = decision_engine
        self.telegram = telegram_service
        self.learn_agent = learn_agent
        self.web_search = web_search or WebSearchService(settings)
        self.broadcast_fn = broadcast_fn
        self.speak_fn = speak_fn
        self.context_fn = context_fn
        self._lock = threading.RLock()
        self._mentioned: set[str] = set()
        self._running: set[str] = set()
        self.version_hook = None    # Zeitleiste (43.2): hält alten und neuen Stand fest, main.py setzt ihn

    # ------------------------------------------------------------------
    # Kontext (Zieldatei 39.1: persönliche Ziele gehen nicht in Work über)
    # ------------------------------------------------------------------
    def _context(self) -> str:
        try:
            return str(self.context_fn() or "personal") if self.context_fn else "personal"
        except Exception:  # noqa: BLE001
            return "personal"

    def _visible(self, goal: dict) -> bool:
        """Ältere Ziele ohne Kontext gelten als persönlich."""
        return (goal.get("context") or "personal") == self._context()

    def visible_goals(self, include_closed: bool = True) -> list[dict]:
        return [g for g in self.list_goals(include_closed) if self._visible(g)]

    def archived_goals(self) -> list[dict]:
        """Archivierte Ziele (Ziele/.archiv), nur gelesen — für die Zeitleiste (43.1)."""
        root = self._root()
        archive = root / ARCHIVE_DIR if root is not None else None
        if archive is None or not archive.is_dir():
            return []
        goals = [self._read_meta(p.parent) for p in sorted(archive.glob("*/meta.json"))]
        return [g for g in goals if g is not None and self._visible(g)]

    # ------------------------------------------------------------------
    # Vault
    # ------------------------------------------------------------------
    def _root(self, create: bool = False) -> Path | None:
        vault = getattr(self.memory, "vault_path", None)
        if not vault or not Path(vault).is_dir():
            return None
        root = Path(vault) / GOALS_DIR
        if create:
            try:
                root.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                logger.warning("Ziele-Ordner nicht anlegbar: %s", exc)
                return None
        return root

    def _goal_dirs(self) -> list[Path]:
        root = self._root()
        if root is None or not root.is_dir():
            return []
        return [p.parent for p in root.glob("*/meta.json") if not p.parent.name.startswith(".")]

    def _read_meta(self, goal_dir: Path) -> dict | None:
        try:
            meta = json.loads((goal_dir / "meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.debug("Ziel-Metadaten %s unlesbar: %s", goal_dir, exc)
            return None
        if not isinstance(meta, dict):
            return None
        meta["slug"] = goal_dir.name
        meta.setdefault("milestones", [])
        meta.setdefault("tasks", [])
        meta.setdefault("proposals", [])
        meta.setdefault("log", [])
        meta.setdefault("status", "active")
        return meta

    def _write(self, goal: dict) -> None:
        root = self._root(create=True)
        if root is None:
            raise OSError("kein Vault")
        goal_dir = root / goal["slug"]
        goal_dir.mkdir(parents=True, exist_ok=True)
        goal["updated_at"] = _iso()
        goal["log"] = goal.get("log", [])[-MAX_LOG:]
        existing = ""
        md_path = goal_dir / "ziel.md"
        if md_path.is_file():
            try:
                existing = md_path.read_text(encoding="utf-8")
            except OSError:
                existing = ""
        md_path.write_text(self._render_markdown(goal, existing), encoding="utf-8")
        previous = self._read_meta(goal_dir) if self.version_hook is not None else None
        payload = {k: v for k, v in goal.items() if k != "slug"}
        (goal_dir / "meta.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if self.version_hook is not None:
            try:
                self.version_hook("ziel", goal, previous)
            except Exception as exc:  # noqa: BLE001 — die Zeitleiste darf kein Speichern verhindern
                logger.debug("Version des Ziels nicht festgehalten: %s", exc)

    def _render_markdown(self, goal: dict, existing: str = "") -> str:
        user_notes = _section(existing, USER_SECTION) if existing else None
        type_label = GOAL_TYPE_LABELS.get(goal.get("goal_type", ""), "Persönlich")
        due_text = ""
        if goal.get("due"):
            due_text = (f" · {'fällig' if goal.get('kind') == 'routine' else 'Frist'}: {_day_de(goal['due'])}"
                        + (" (überfällig)" if self._goal_overdue(goal) else ""))
        lines = [
            f"# {goal['title']}", "",
            f"> {self._kind_label(goal)} · {type_label} · Status: {STATUS_LABELS.get(goal.get('status'), goal.get('status'))}"
            f" · Priorität: {PRIORITIES.get(goal.get('priority', 'normal'), 'normal')}"
            f" · angelegt {_date_de(goal.get('created_at'))}"
            + (f" · Horizont: {goal['horizon']}" if goal.get("horizon") else "") + due_text,
            "",
            "## Warum", "", goal.get("why") or "_(noch nicht beschrieben)_", "",
            "## Erfolgskriterien", "",
        ]
        lines += [f"- {c}" for c in goal.get("success_criteria", [])] or ["- _(noch keine)_"]
        for key, heading in PLAN_SECTIONS:
            if goal.get(key):
                lines += ["", heading, ""] + [f"- {item}" for item in goal[key]]
        if goal.get("effort"):
            lines += ["", "## Aufwand (Schätzung, unbestätigt)", "", goal["effort"]]
        lines += ["", "## Teilziele", ""]
        for m in goal.get("milestones", []):
            done_note = f" ✓ {_date_de(m.get('done_at'))}" if m.get("done") and m.get("done_at") else ""
            lines.append(f"- [{'x' if m.get('done') else ' '}] {m['title']}{done_note}")
            # Keine Checkbox: _checkboxes liest die Zeile beim Abgleich mit Obsidian nicht als Teilziel.
            details = []
            if m.get("due"):
                details.append(f"fällig {_day_de(m['due'])}" + (" (überfällig)" if self._overdue(m) else ""))
            waiting = self._waiting_on(goal, m)
            if waiting:
                details.append(f"wartet auf: {waiting}")
            if details:
                lines.append("  - " + " · ".join(details))
        if not goal.get("milestones"):
            lines.append("- [ ] _(Teilziel hier ergänzen)_")
        lines += ["", "## Aufgaben", ""]
        for t in goal.get("tasks", []):
            lines.append(f"- [{'x' if t.get('done') else ' '}] {t['title']}")
        if not goal.get("tasks"):
            lines.append("_(noch keine — genehmigte Aufgaben-Vorschläge landen hier)_")
        if goal.get("blockers"):
            lines += ["", "## Blocker", ""] + [f"- {b}" for b in goal["blockers"]]
        if goal.get("status") == "achieved":
            closing = self.closing(goal)
            lines += ["", "## Abschluss", ""]
            if goal.get("achieved_at"):
                lines += [f"Erreicht am {_date_de(goal['achieved_at'])}.", ""]
            for label, key in (("Ergebnisse", "results"), ("Entscheidungen", "decisions"), ("Offen geblieben", "open")):
                lines += [f"**{label}**", ""] + ([f"- {x}" for x in closing[key]] or ["- _(keine)_"]) + [""]
            if closing["note"]:
                lines += ["**Fazit**", "", closing["note"], ""]
            lines.pop()
        pending = [p for p in goal.get("proposals", []) if p.get("status") == "pending"]
        lines += ["", "## Nächster Schritt (Vorschlag)", ""]
        if pending:
            p = pending[-1]
            lines.append(f"- ⏳ **{p['title']}** ({PROPOSAL_LABELS.get(p.get('kind'), p.get('kind'))}) — {p.get('rationale', '')}")
            lines.append("  _Wartet auf deine Freigabe: Ziele-Panel, Telegram oder „genehmige den Vorschlag“._")
        else:
            lines.append("_(kein offener Vorschlag)_")
        lines += ["", "## Verlauf", ""]
        lines += [f"- {_date_de(e.get('at'))} — {e.get('text', '')}" for e in reversed(goal.get("log", [])[-15:])]
        lines += ["", USER_SECTION, ""]
        lines.append(user_notes.strip("\n") if user_notes and user_notes.strip() else "_Eigene Notizen — dieser Abschnitt gehört dir, Trinity überschreibt ihn nie._")
        return "\n".join(lines).rstrip() + "\n"

    def _sync_from_markdown(self, goal_dir: Path, goal: dict) -> bool:
        """Übernimmt Checkbox-Änderungen aus ziel.md (Obsidian). True = geändert."""
        try:
            markdown = (goal_dir / "ziel.md").read_text(encoding="utf-8")
        except OSError:
            return False
        changed = False
        for heading, key in (("## Teilziele", "milestones"), ("## Aufgaben", "tasks")):
            block = _section(markdown, heading)
            if block is None:
                continue
            items = [(t, d) for t, d in _checkboxes(block) if not t.startswith("_(")]
            old = {_norm(i["title"]): i for i in goal.get(key, [])}
            new_list = []
            for index, (title, done) in enumerate(items):
                previous = old.get(_norm(title))
                if previous is None:
                    previous = {"id": f"{key[0]}{uuid.uuid4().hex[:6]}", "title": title, "done": False, "done_at": None,
                                "created_at": _iso()}
                    changed = True
                item = dict(previous, title=title)
                if done != bool(item.get("done")):
                    item["done"] = done
                    item["done_at"] = _iso() if done else None
                    changed = True
                    if done:
                        goal.setdefault("log", []).append({"at": _iso(), "text": f"In Obsidian abgehakt: {title}"})
                new_list.append(item)
            if len(new_list) != len(goal.get(key, [])):
                changed = True
            goal[key] = new_list
        return changed

    def _load(self, goal_dir: Path, sync: bool = True) -> dict | None:
        goal = self._read_meta(goal_dir)
        if goal is None:
            return None
        if sync and self._sync_from_markdown(goal_dir, goal):
            try:
                self._write(goal)
            except OSError as exc:
                logger.debug("Obsidian-Änderungen nicht zurückschreibbar: %s", exc)
        return goal

    # ------------------------------------------------------------------
    # Lesen
    # ------------------------------------------------------------------
    def list_goals(self, include_closed: bool = True) -> list[dict]:
        with self._lock:
            goals = [g for g in (self._load(d) for d in self._goal_dirs()) if g is not None]
        if not include_closed:
            goals = [g for g in goals if g.get("status") in OPEN_STATUSES]
        order = {"active": 0, "planned": 1, "paused": 2, "achieved": 3, "cancelled": 4}
        rank = {"high": 0, "normal": 1, "low": 2}       # innerhalb eines Status zuerst die wichtigen (auch für due_goals)
        goals.sort(key=lambda g: (order.get(g.get("status"), 9), rank.get(g.get("priority"), 1), g.get("created_at", "")))
        return goals

    @staticmethod
    def progress(goal: dict) -> float:
        milestones = goal.get("milestones", [])
        return round(sum(1 for m in milestones if m.get("done")) / len(milestones), 3) if milestones else 0.0

    @staticmethod
    def _kind_label(goal: dict) -> str:
        kind = goal.get("kind") or "ziel"
        label = KINDS.get(kind, KINDS["ziel"])
        return label + (f" · alle {goal['repeat_days']} Tage" if kind == "routine" and goal.get("repeat_days") else "")

    @staticmethod
    def _overdue(item: dict) -> bool:
        due = _day(item.get("due"))
        return bool(due and due < _today() and not item.get("done"))

    @staticmethod
    def _goal_overdue(goal: dict) -> bool:
        due = _day(goal.get("due"))
        return bool(due and due < _today() and goal.get("status") in OPEN_STATUSES)

    @staticmethod
    def _waiting_on(goal: dict, milestone: dict) -> str | None:
        """39.4: Titel des Teilziels, auf das dieses wartet, solange es offen ist."""
        after = milestone.get("after")
        if not after or milestone.get("done"):
            return None
        other = next((m for m in goal.get("milestones", []) if m.get("id") == after), None)
        return other["title"] if other is not None and not other.get("done") else None

    @staticmethod
    def closing(goal: dict) -> dict:
        """39.4: Abschluss nur aus echten Ständen (abgehakt, entschieden, offen) plus dem Fazit des Nutzers."""
        done = [i["title"] for key in ("milestones", "tasks") for i in goal.get(key, []) if i.get("done")]
        open_items = [i["title"] for key in ("milestones", "tasks") for i in goal.get(key, []) if not i.get("done")]
        decided = [f"{'abgelehnt' if p.get('status') == 'rejected' else 'genehmigt'}: {p['title']}"
                   for p in goal.get("proposals", []) if p.get("status") in ("approved", "done", "failed", "rejected")]
        return {"results": done, "decisions": decided[-10:], "open": open_items + list(goal.get("blockers", [])),
                "note": goal.get("closing_note", "")}

    def find_goal(self, query: str, goals: list[dict] | None = None) -> dict | None:
        goals = goals if goals is not None else self.visible_goals()
        open_goals = [g for g in goals if g.get("status") in OPEN_STATUSES]
        query = _clean(query)
        if not query:
            return open_goals[0] if len(open_goals) == 1 else None
        slug = _slugify(query)
        # Erst der exakte Slug (Panel), dann der Titel — sonst trifft bei gleichen Titeln das falsche Ziel.
        exact = (next((g for g in goals if g["slug"] == slug), None)
                 or next((g for g in goals if _norm(g["title"]) == _norm(query)), None))
        if exact is not None:
            return exact
        wanted = _content_words(query) or _words(query)
        best, best_score = None, 0.0
        for goal in goals:
            words = _content_words(goal["title"]) or _words(goal["title"])
            if not words or not wanted:
                continue
            hits = sum(1 for w in wanted if any(_same_word(w, t) for t in words))
            score = hits / min(len(words), len(wanted))
            if goal.get("status") in OPEN_STATUSES:
                score += 0.01
            if score > best_score:
                best, best_score = goal, score
        return best if best is not None and best_score >= 0.5 else None

    def _find_proposal(self, proposal_id: str | None = None) -> tuple[dict, dict] | None:
        candidates = []
        # Mit Id (Telegram-Knopf, Dashboard, laufende Ausführung) über alle Ziele, ohne Id nur im aktiven Kontext.
        for goal in (self.list_goals() if proposal_id else self.visible_goals()):
            for proposal in goal.get("proposals", []):
                if proposal_id and proposal.get("id") == proposal_id:
                    return goal, proposal
                if not proposal_id and proposal.get("status") == "pending":
                    candidates.append((proposal.get("created_at", ""), goal, proposal))
        if candidates:
            candidates.sort(key=lambda item: item[0])
            return candidates[-1][1], candidates[-1][2]
        return None

    def public_state(self) -> dict:
        goals = self.visible_goals()
        view = []
        for goal in goals:
            pending = [p for p in goal.get("proposals", []) if p.get("status") == "pending"]
            milestones = [dict(m, overdue=self._overdue(m), waiting_on=self._waiting_on(goal, m))
                          for m in goal.get("milestones", [])]
            recent = [p for p in goal.get("proposals", []) if p.get("status") != "pending"][-5:]
            view.append({
                "slug": goal["slug"], "title": goal["title"], "goal_type": goal.get("goal_type"),
                "type_label": GOAL_TYPE_LABELS.get(goal.get("goal_type", ""), ""), "status": goal.get("status"),
                "status_label": STATUS_LABELS.get(goal.get("status"), goal.get("status")),
                "why": goal.get("why", ""), "horizon": goal.get("horizon", ""),
                "success_criteria": goal.get("success_criteria", []),
                "milestones": milestones, "tasks": goal.get("tasks", []),
                "kind": goal.get("kind") or "ziel", "kind_label": self._kind_label(goal),
                "repeat_days": goal.get("repeat_days"), "last_done": goal.get("last_done"),
                "due": goal.get("due"), "overdue": self._goal_overdue(goal) or any(m["overdue"] for m in milestones),
                "blockers": goal.get("blockers", []), "effort": goal.get("effort", ""),
                **{key: goal.get(key, []) for key in PLAN_EXTRA_LISTS},
                "closing": self.closing(goal) if goal.get("status") == "achieved" else None,
                "achieved_at": goal.get("achieved_at"),
                "progress": self.progress(goal), "pending": pending[-1] if pending else None,
                "recent_proposals": list(reversed(recent)), "log": list(reversed(goal.get("log", [])[-8:])),
                "created_at": goal.get("created_at"), "last_review": goal.get("last_review"),
                "next_review": goal.get("next_review"), "reviewing": goal["slug"] in self._running,
                "priority": goal.get("priority", "normal"),
                "priority_label": PRIORITIES.get(goal.get("priority", "normal"), "normal"),
                "review_hours": goal.get("review_hours"), "review_label": self._review_label(goal),
            })
        return {"enabled": self.enabled, "vault_ok": self._root() is not None, "goals": view, "context": self._context(),
                "kinds": [[key, label] for key, label in KINDS.items()],
                "quiet_hours": list(self.quiet_hours), "telegram": self.notify_telegram,
                "default_review_label": self._hours_label(self.review_interval.total_seconds() / 3600),
                "review_choices": [[hours, label] for hours, label in REVIEW_CHOICES.items()]}

    @staticmethod
    def _hours_label(hours: float) -> str:
        return REVIEW_CHOICES.get(int(hours), f"alle {hours:g} Stunden") if hours == int(hours) else f"alle {hours:g} Stunden"

    def _review_label(self, goal: dict) -> str:
        hours = goal.get("review_hours")
        if hours in REVIEW_CHOICES:
            return REVIEW_CHOICES[hours]
        return f"Standard ({self._hours_label(self.review_interval.total_seconds() / 3600)})"

    def _interval(self, goal: dict) -> timedelta:
        hours = goal.get("review_hours")
        return timedelta(hours=hours) if isinstance(hours, int) and hours > 0 else self.review_interval

    # ------------------------------------------------------------------
    # Anlegen
    # ------------------------------------------------------------------
    def _plan(self, text: str) -> GoalPlan | None:
        if self.decisions is None:
            return None
        # Live-Test 2026-09-26: "bis zum Sommer 2027" wurde ohne heutiges Datum zu "1 Jahr" (real ~9 Monate),
        # Teilziele waren vage ("Grundwortschatz und Satzbau erlernen").
        system = (
            "Du hilfst, ein Langzeit-Ziel (Monate bis Jahre) in einen klaren Plan zu zerlegen. Antworte nur mit JSON. "
            "title: kurzer, konkreter Zieltitel (max. 8 Wörter). goal_type: business (Geschäft, Karriere, Geld), "
            "personal (Gesundheit, Fitness, Gewohnheit, Lernen, Privates) oder technical (Software, System, "
            "Migration, Architektur). why: ein Satz, warum das Ziel wichtig ist. success_criteria: 2-4 messbare "
            "Kriterien. horizon: realistischer Zeitrahmen (z.B. '6 Monate'); nennt der Nutzer einen Zeitpunkt "
            "('bis Sommer 2027', 'bis März'), rechne vom heutigen Datum aus und nenne beides, z.B. "
            "'ca. 9 Monate (bis Sommer 2027)'. milestones: 3-6 aufeinander aufbauende Teilziele in sinnvoller "
            "Reihenfolge, jedes ein kurzer Satz mit einem überprüfbaren Ergebnis (z.B. 'A2-Niveau: einfache "
            "Alltagsgespräche führen' statt 'Grundwortschatz lernen'). "
            # Zieldatei 39.3: unklare Ziele nicht mit erfundenen Details auffüllen.
            "Erfinde nie Angaben über den Nutzer (Zeit, Geld, Wissen, Umstände). open_questions: höchstens 3 "
            "Rückfragen, ohne deren Antwort der Plan nicht stimmt. assumptions: Planungsannahmen, die du triffst, "
            "weil Angaben fehlen (werden als unbestätigt markiert). resources: nötige Informationen, Werkzeuge, "
            "Abhängigkeiten. risks: Hindernisse und mögliche Alternativen. decision_points: Stellen, an denen der "
            "Nutzer entscheiden muss. effort: grobe Aufwandsschätzung mit Unsicherheit, z.B. 'ca. 3-5 Std. pro "
            "Woche, unsicher'. Diese sechs Felder dürfen leer bleiben, lieber leer als geraten. "
            "Alles auf Deutsch; wenn du den Nutzer ansprichst, dann immer mit du (nie Sie)."
        )
        prompt = f"Heute ist der {datetime.now().strftime('%d.%m.%Y')}.\nZiel des Nutzers: {text.strip()[:800]}"
        return self.decisions.structured(
            GoalPlan, system, prompt, task_type="goal_planning", timeout_seconds=self.llm_timeout,
        )

    @staticmethod
    def _fallback_plan(text: str) -> GoalPlan:
        lowered = text.lower()
        if any(w in lowered for w in ("software", "code", "server", "migration", "system", "app", "programm", "trinity")):
            goal_type = "technical"
        elif any(w in lowered for w in ("firma", "kunde", "umsatz", "investor", "launch", "markt", "geld", "karriere", "job")):
            goal_type = "business"
        else:
            goal_type = "personal"
        return GoalPlan(title=text.strip()[:80], goal_type=goal_type)

    def create_goal(self, text: str, goal_type: str | None = None, planned: bool = False) -> dict:
        """{"ok", "message", "goal"?}. Nie eine Exception. `planned`: erst „geplant“ — keine Prüfung bis zum Start."""
        text = _clean(text)
        if not self.enabled:
            return {"ok": False, "message": "Die Goal Engine ist ausgeschaltet (goal_engine.enabled)."}
        if len(text) < 3:
            return {"ok": False, "message": "Wie lautet das Ziel? Sag zum Beispiel: Neues Ziel: in einem Jahr einen Halbmarathon laufen."}
        if self._root() is None:
            return {"ok": False, "message": "Für Ziele brauche ich den Obsidian-Vault — der ist gerade nicht erreichbar."}
        if not planned and sum(1 for g in self.list_goals() if g.get("status") == "active") >= self.max_active:
            return {"ok": False, "message": f"Du hast schon {self.max_active} aktive Ziele — schließ erst eins ab oder pausiere es."}
        existing = self.find_goal(text)
        if existing is not None and existing.get("status") in OPEN_STATUSES and _norm(existing["title"]) == _norm(text):
            return {"ok": False, "message": f"Das Ziel „{existing['title']}“ gibt es schon.", "goal": existing}
        plan = self._plan(text)
        decomposed = plan is not None                     # Teilziele vom Planer (nicht der Status „geplant“)
        plan = plan or self._fallback_plan(text)
        if goal_type:
            plan.goal_type = normalize_goal_type(goal_type)
        with self._lock:
            root = self._root(create=True)
            if root is None:
                return {"ok": False, "message": "Für Ziele brauche ich den Obsidian-Vault — der ist gerade nicht erreichbar."}
            base = _slugify(plan.title) or "ziel"
            slug, counter = base, 2
            while (root / slug).exists():
                slug, counter = f"{base}-{counter}", counter + 1
            now = _now()
            goal = {
                "id": f"g-{uuid.uuid4().hex[:8]}", "slug": slug, "title": plan.title, "goal_type": plan.goal_type,
                "why": plan.why, "success_criteria": plan.success_criteria, "horizon": plan.horizon,
                "kind": "ziel", "context": self._context(),
                **{key: getattr(plan, key) for key in PLAN_EXTRA_LISTS}, "effort": plan.effort,
                "status": "planned" if planned else "active", "priority": "normal",
                "created_at": _iso(now), "source_text": text[:600],
                "milestones": [
                    {"id": f"m{uuid.uuid4().hex[:6]}", "title": m, "done": False, "done_at": None, "created_at": _iso(now)}
                    for m in plan.milestones
                ],
                "tasks": [], "proposals": [],
                "log": [{"at": _iso(now), "text": "Ziel angelegt" + ("" if decomposed else " (ohne automatische Zerlegung)")
                         + (", geplant" if planned else "")}],
                "last_review": None, "next_review": None if planned else _iso(now + FIRST_REVIEW_DELAY),
            }
            try:
                self._write(goal)
            except OSError as exc:
                logger.error("Ziel konnte nicht gespeichert werden: %s", exc)
                return {"ok": False, "message": "Das Ziel konnte ich gerade nicht im Vault speichern."}
        self_optimize.log_event("goal", event="created", slug=slug, goal_type=goal["goal_type"],
                                milestones=len(goal["milestones"]), planned=decomposed, status=goal["status"])
        self._changed()
        count = len(goal["milestones"])
        if planned:
            message = (f"Geplantes Ziel angelegt: {goal['title']}" + (f", {count} Teilziele" if count else "")
                       + ". Vorschläge und Erinnerungen kommen erst, wenn du es startest.")
        elif count:
            first = goal["milestones"][0]["title"]
            message = (f"Neues Ziel angelegt: {goal['title']}. Ich habe es in {count} Teilziele zerlegt — das erste: "
                       f"{first}. In ein paar Minuten schlage ich dir einen konkreten nächsten Schritt vor.")
        else:
            message = (f"Neues Ziel angelegt: {goal['title']}. Die Teilziele konnte ich gerade nicht automatisch "
                       "planen — du kannst sie im Ziele-Panel oder direkt in Obsidian ergänzen.")
        return {"ok": True, "message": message, "goal": goal}

    # ------------------------------------------------------------------
    # Ändern
    # ------------------------------------------------------------------
    def _save_changed(self, goal: dict, log_text: str | None = None) -> None:
        if log_text:
            goal.setdefault("log", []).append({"at": _iso(), "text": log_text})
        self._write(goal)
        self._changed()

    def set_milestone(self, goal_query: str, milestone_query: str, done: bool = True, milestone_id: str | None = None) -> dict:
        with self._lock:
            goal = self.find_goal(goal_query)
            if goal is None:
                goals = [g for g in self.visible_goals() if g.get("status") == "active"]
                matches = [g for g in goals if self._match_item(g.get("milestones", []), milestone_query, milestone_id)]
                goal = matches[0] if len(matches) == 1 else None
            if goal is None:
                return {"ok": False, "message": "Zu welchem Ziel gehört das Teilziel? Sag zum Beispiel: Teilziel X ist erledigt bei meinem Ziel Y."}
            item = self._match_item(goal.get("milestones", []), milestone_query, milestone_id)
            if item is None:
                return {"ok": False, "message": f"Ein Teilziel „{milestone_query}“ finde ich bei „{goal['title']}“ nicht."}
            item["done"] = bool(done)
            item["done_at"] = _iso() if done else None
            self._save_changed(goal, f"Teilziel {'erledigt' if done else 'wieder offen'}: {item['title']}")
        open_left = [m for m in goal["milestones"] if not m.get("done")]
        if done and not open_left:
            message = f"Stark — alle Teilziele von „{goal['title']}“ sind erledigt. Ist das Ziel damit erreicht?"
        elif done:
            message = f"Abgehakt: {item['title']}. Als Nächstes: {open_left[0]['title']}."
        else:
            message = f"„{item['title']}“ ist wieder offen."
        return {"ok": True, "message": message}

    def set_task(self, slug: str, task_id: str, done: bool) -> dict:
        with self._lock:
            goal = self.find_goal(slug)
            if goal is None:
                return {"ok": False, "message": "Dieses Ziel gibt es nicht mehr."}
            task = self._match_item(goal.get("tasks", []), "", task_id)
            if task is None:
                return {"ok": False, "message": "Diese Aufgabe gibt es nicht mehr."}
            task["done"] = bool(done)
            task["done_at"] = _iso() if done else None
            self._save_changed(goal, f"Aufgabe {'erledigt' if done else 'wieder offen'}: {task['title']}")
        return {"ok": True, "message": "Gespeichert."}

    @staticmethod
    def _match_item(items: list[dict], query: str, item_id: str | None = None) -> dict | None:
        if item_id:
            return next((i for i in items if i.get("id") == item_id), None)
        wanted = _words(query)
        best, best_score = None, 0.0
        for item in items:
            if _norm(item["title"]) == _norm(query):
                return item
            words = _words(item["title"])
            if words and wanted:
                score = len(words & wanted) / min(len(words), len(wanted))
                if score > best_score:
                    best, best_score = item, score
        return best if best_score >= 0.5 else None

    def add_milestone(self, slug: str, title: str) -> dict:
        title = _clean(title)[:160]
        if not title:
            return {"ok": False, "message": "Das Teilziel braucht einen Text."}
        with self._lock:
            goal = self.find_goal(slug)
            if goal is None:
                return {"ok": False, "message": "Dieses Ziel gibt es nicht mehr."}
            goal.setdefault("milestones", []).append(
                {"id": f"m{uuid.uuid4().hex[:6]}", "title": title, "done": False, "done_at": None, "created_at": _iso()}
            )
            self._save_changed(goal, f"Teilziel ergänzt: {title}")
        return {"ok": True, "message": f"Teilziel ergänzt: {title}"}

    def set_status(self, goal_query: str, status: str) -> dict:
        if status not in STATUSES:
            return {"ok": False, "message": "Unbekannter Status."}
        with self._lock:
            goal = self.find_goal(goal_query)
            if goal is None:
                return {"ok": False, "message": f"Ein Ziel „{goal_query}“ finde ich nicht."}
            previous = goal.get("status")
            if (status == "active" and previous != "active"
                    and sum(1 for g in self.list_goals() if g.get("status") == "active") >= self.max_active):
                return {"ok": False, "message": f"Du hast schon {self.max_active} aktive Ziele — schließ erst eins ab oder pausiere es."}
            goal["status"] = status
            for proposal in goal.get("proposals", []):
                if status != "active" and proposal.get("status") == "pending":
                    proposal["status"] = "expired"
                    proposal["decided_at"] = _iso()
            if status == "active":
                goal["next_review"] = _iso(_now() + FIRST_REVIEW_DELAY)
            if status == "achieved" and previous != "achieved":
                goal["achieved_at"] = _iso()
            elif status != "achieved":
                goal.pop("achieved_at", None)         # das Fazit (closing_note) bleibt: es ist Text des Nutzers
            self._save_changed(goal, f"Status: {STATUS_LABELS.get(previous, previous)} → {STATUS_LABELS[status]}")
            if status == "cancelled":
                self._archive(goal)
        self_optimize.log_event("goal", event="status", slug=goal["slug"], status=status)
        messages = {
            "planned": f"Ziel „{goal['title']}“ ist jetzt geplant — Vorschläge und Erinnerungen erst, wenn du es startest.",
            "paused": f"Ziel „{goal['title']}“ pausiert — ich mache keine Vorschläge mehr, bis du es fortsetzt.",
            "active": f"Ziel „{goal['title']}“ " + ("ist gestartet." if previous == "planned" else "läuft wieder.")
                      + " Ich melde mich bald mit einem nächsten Schritt.",
            "achieved": f"Glückwunsch — „{goal['title']}“ ist erreicht! Ich habe es als erreicht markiert. "
                        "Im Ziele-Panel kannst du ein Fazit ergänzen und es mit Ergebnissen archivieren.",
            "cancelled": f"Ziel „{goal['title']}“ abgebrochen. Es liegt im Vault unter Ziele/.archiv und lässt sich zurückholen.",
        }
        return {"ok": True, "message": messages[status]}

    def update_goal(self, goal_query: str, changes: dict) -> dict:
        """Ziele-Panel (E.5): Priorität, Erinnerungs-Takt, Zeitrahmen, messbares Ergebnis. Nur geänderte Felder
        landen im Verlauf. Nie eine Exception."""
        with self._lock:
            goal = self.find_goal(goal_query)
            if goal is None:
                return {"ok": False, "message": "Dieses Ziel gibt es nicht mehr."}
            notes = []
            if "priority" in changes:
                value, old = changes["priority"], goal.get("priority", "normal")
                if not isinstance(value, str) or value not in PRIORITIES:
                    return {"ok": False, "message": "Unbekannte Priorität."}
                if value != old:
                    goal["priority"] = value
                    notes.append(f"Priorität: {PRIORITIES.get(old, old)} → {PRIORITIES[value]}")
            if "review_hours" in changes:
                value = changes["review_hours"]
                if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value not in REVIEW_CHOICES):
                    return {"ok": False, "message": "Unbekannter Erinnerungs-Takt."}
                if value != goal.get("review_hours"):
                    goal["review_hours"] = value          # None = Standard aus goal_engine.review_interval_hours
                    notes.append(f"Erinnerung: {self._review_label(goal)}")
                    if goal.get("status") == "active" and value != 0:
                        goal["next_review"] = _iso(_now() + self._interval(goal))
            if "horizon" in changes:
                value = " ".join(str(changes["horizon"] or "").split())[:80]
                if value != (goal.get("horizon") or ""):
                    goal["horizon"] = value
                    notes.append(f"Zeitrahmen: {value or '—'}")
            if "success_criteria" in changes:
                items = changes["success_criteria"]
                if not isinstance(items, list):
                    return {"ok": False, "message": "Das messbare Ergebnis braucht eine Liste."}
                cleaned = _clean_list(items, MAX_CRITERIA)
                if cleaned != goal.get("success_criteria", []):
                    goal["success_criteria"] = cleaned
                    notes.append("Messbares Ergebnis geändert")
            error = self._update_plan_fields(goal, changes, notes)
            if error:
                return {"ok": False, "message": error}
            if not notes:
                return {"ok": True, "message": "Nichts geändert."}
            self._save_changed(goal, "; ".join(notes))
        self_optimize.log_event("goal", event="updated", slug=goal["slug"], fields=sorted(changes))
        return {"ok": True, "message": "Gespeichert: " + "; ".join(notes) + "."}

    def _update_plan_fields(self, goal: dict, changes: dict, notes: list[str]) -> str | None:
        """Zieldatei 39 (2026-11-21): Art, Frist, Wiederholung, Blocker, Planinhalte, Fazit, Teilziel-Fristen und
        -Abhängigkeiten. Fehlertext oder None. Ändert `goal` erst, wenn alles gültig ist."""
        update: dict = {}
        kind = changes.get("kind", goal.get("kind") or "ziel")
        if not isinstance(kind, str) or kind not in KINDS:
            return "Unbekannte Art."
        repeat = changes.get("repeat_days", goal.get("repeat_days"))
        if repeat is not None and (not isinstance(repeat, int) or isinstance(repeat, bool)
                                   or not 1 <= repeat <= MAX_REPEAT_DAYS):
            return f"Wiederholung: 1 bis {MAX_REPEAT_DAYS} Tage."
        if kind == "routine" and repeat is None:
            return "Eine Routine braucht eine Wiederholung in Tagen."
        if kind != (goal.get("kind") or "ziel"):
            update["kind"] = kind
            notes.append(f"Art: {KINDS.get(goal.get('kind') or 'ziel')} → {KINDS[kind]}")
            if kind == "routine" and not goal.get("due") and not changes.get("due"):
                update["due"] = (_today() + timedelta(days=repeat)).isoformat()   # erste Fälligkeit nach einer Runde
        if repeat != goal.get("repeat_days"):
            update["repeat_days"] = repeat
            notes.append(f"Wiederholung: alle {repeat} Tage" if repeat else "Wiederholung aus")
        if "due" in changes:
            value = changes["due"] or None
            if value is not None and _day(value) is None:
                return "Die Frist braucht ein Datum (JJJJ-MM-TT)."
            value = _day(value).isoformat() if value else None
            if value != goal.get("due"):
                update["due"] = value
                notes.append(f"Frist: {_day_de(value) or '—'}")
        for key, label, limit in (("blockers", "Blocker", MAX_BLOCKERS),
                                  *((k, h[3:].split(" (")[0], 5) for k, h in PLAN_SECTIONS)):
            if key not in changes:
                continue
            if not isinstance(changes[key], list):
                return f"{label}: braucht eine Liste."
            cleaned = _clean_list(changes[key], limit)
            if cleaned != goal.get(key, []):
                update[key] = cleaned
                notes.append(f"{label} geändert")
        for key, label, limit in (("effort", "Aufwand", 160), ("closing_note", "Fazit", 1000)):
            if key in changes:
                value = str(changes[key] or "").strip()[:limit]
                if value != goal.get(key, ""):
                    update[key] = value
                    notes.append(f"{label} geändert")
        if "milestones" in changes:
            error = self._update_milestones(goal, changes["milestones"], update, notes)
            if error:
                return error
        goal.update(update)
        return None

    def _update_milestones(self, goal: dict, items, update: dict, notes: list[str]) -> str | None:
        """Frist und „wartet auf“ je Teilziel: [{"id", "due"?, "after"?}]. Keine Kreise in den Abhängigkeiten."""
        if not isinstance(items, list):
            return "Teilziele: braucht eine Liste."
        milestones = [dict(m) for m in goal.get("milestones", [])]
        by_id = {m["id"]: m for m in milestones if m.get("id")}
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] not in by_id:
                return "Dieses Teilziel gibt es nicht mehr."
            milestone = by_id[item["id"]]
            if "due" in item:
                due = item["due"] or None
                if due is not None and _day(due) is None:
                    return "Die Frist braucht ein Datum (JJJJ-MM-TT)."
                due = _day(due).isoformat() if due else None
                if due != milestone.get("due"):
                    milestone["due"] = due
                    notes.append(f"Frist für „{milestone['title']}“: {_day_de(due) or '—'}")
            if "after" in item:
                after = item["after"] or None
                if after is not None and (not isinstance(after, str) or after not in by_id or after == milestone["id"]):
                    return "Ein Teilziel kann nur auf ein anderes Teilziel dieses Ziels warten."
                if after != milestone.get("after"):
                    milestone["after"] = after
                    notes.append(f"„{milestone['title']}“ wartet auf: {by_id[after]['title'] if after else '—'}")
        for start in by_id.values():
            seen, current = set(), start
            while current is not None and current.get("after"):
                if current["id"] in seen:
                    return "Die Teilziele würden im Kreis aufeinander warten."
                seen.add(current["id"])
                current = by_id.get(current["after"])
        if milestones != goal.get("milestones", []):
            update["milestones"] = milestones
        return None

    def routine_done(self, goal_query: str) -> dict:
        """Routine erledigt (39.2): nächste Fälligkeit = heute + repeat_days. Nie eine Exception."""
        with self._lock:
            goal = self.find_goal(goal_query)
            if goal is None:
                return {"ok": False, "message": "Dieses Ziel gibt es nicht mehr."}
            if goal.get("kind") != "routine" or not goal.get("repeat_days"):
                return {"ok": False, "message": f"„{goal['title']}“ ist keine Routine."}
            today = _today()
            goal["last_done"] = today.isoformat()
            goal["due"] = (today + timedelta(days=goal["repeat_days"])).isoformat()
            if isinstance(goal.get("reminded"), dict):
                goal["reminded"].pop(goal.get("id") or goal["slug"], None)
            self._save_changed(goal, f"Routine erledigt, nächste Fälligkeit {_day_de(goal['due'])}")
        self_optimize.log_event("goal", event="routine_done", slug=goal["slug"])
        return {"ok": True, "message": f"Erledigt. Nächstes Mal am {_day_de(goal['due'])}."}

    def archive_goal(self, goal_query: str) -> dict:
        """39.4: ein erreichtes Ziel samt Abschluss (Ergebnisse, Entscheidungen, Offenes) ins Archiv."""
        with self._lock:
            goal = self.find_goal(goal_query)
            if goal is None:
                return {"ok": False, "message": "Dieses Ziel gibt es nicht mehr."}
            if goal.get("status") != "achieved":
                return {"ok": False, "message": "Archivieren geht nur bei erreichten Zielen. Abbrechen archiviert auch."}
            goal.setdefault("log", []).append({"at": _iso(), "text": "Archiviert"})
            self._write(goal)
            self._archive(goal)
        self_optimize.log_event("goal", event="archived", slug=goal["slug"])
        self._changed()
        return {"ok": True, "message": f"„{goal['title']}“ liegt jetzt mit Abschluss unter Ziele/.archiv."}

    def deadline_notice(self) -> str | None:
        """ProactiveAgent (Art „frist“): EIN Satz zu einer überschrittenen Frist eines aktiven Ziels im aktiven
        Kontext. Dieselbe Frist erst nach REMIND_AGAIN erneut; gemerkt in meta.json („reminded“)."""
        if not self.enabled:
            return None
        now = _now()
        with self._lock:
            try:
                goals = self.visible_goals(include_closed=False)
            except Exception:  # noqa: BLE001
                return None
            for goal in goals:
                if goal.get("status") != "active":
                    continue                          # geplant und pausiert: keine Erinnerungen (E.5)
                candidates = []
                if self._goal_overdue(goal):
                    since = _day_de(goal["due"])
                    candidates.append((goal.get("id") or goal["slug"], f"Deine Routine „{goal['title']}“ ist seit {since} fällig."
                                       if goal.get("kind") == "routine" else
                                       f"Die Frist für dein Ziel „{goal['title']}“ ist seit {since} überschritten."))
                for m in goal.get("milestones", []):
                    if self._overdue(m):
                        waiting = self._waiting_on(goal, m)
                        candidates.append((m["id"], f"Beim Ziel „{goal['title']}“ ist das Teilziel „{m['title']}“ "
                                           f"seit {_day_de(m['due'])} überfällig"
                                           + (f", es wartet noch auf „{waiting}“." if waiting else ".")))
                reminded = goal.get("reminded") if isinstance(goal.get("reminded"), dict) else {}
                for key, sentence in candidates:
                    last = _parse_iso(reminded.get(key))
                    if last is not None and now - last < REMIND_AGAIN:
                        continue
                    goal["reminded"] = {**reminded, key: _iso(now)}
                    try:
                        self._write(goal)
                    except OSError:
                        return None                   # ohne Merker lieber still, sonst käme der Satz bei jedem Turn
                    return sentence
        return None

    def set_quiet_hours(self, start: int, end: int) -> dict:
        """Ruhezeiten für Ziel-Erinnerungen per Telegram (E.5). Gleiche Stunden = keine Ruhezeit."""
        if not all(isinstance(h, int) and not isinstance(h, bool) and 0 <= h <= 23 for h in (start, end)):
            return {"ok": False, "message": "Ruhezeiten: volle Stunden von 0 bis 23."}
        self.quiet_hours = (start, end)
        return {"ok": True, "message": "Keine Ruhezeiten." if start == end else f"Ruhezeiten: {start}–{end} Uhr."}

    def _archive(self, goal: dict) -> None:
        root = self._root()
        if root is None:
            return
        source = root / goal["slug"]
        target_root = root / ARCHIVE_DIR
        target = target_root / goal["slug"]
        counter = 2
        while target.exists():
            target = target_root / f"{goal['slug']}-{counter}"
            counter += 1
        try:
            target_root.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
        except OSError as exc:
            logger.warning("Ziel konnte nicht archiviert werden: %s", exc)

    # ------------------------------------------------------------------
    # Prüfen + Vorschlagen
    # ------------------------------------------------------------------
    def _related_notes(self, goal: dict, limit: int = 5) -> list[str]:
        vault = getattr(self.memory, "vault_path", None)
        if not vault:
            return []
        keywords = _words(goal["title"]) | {w for m in goal.get("milestones", []) for w in _words(m["title"])}
        keywords = {k for k in keywords if len(k) > 3}
        if not keywords:
            return []
        hits: list[tuple[int, str]] = []
        root = Path(vault)
        own = root / GOALS_DIR / goal["slug"]
        scanned = 0
        for path in root.rglob("*.md"):
            scanned += 1
            if scanned > 1500:
                break
            if any(part.startswith(".") for part in path.relative_to(root).parts) or path.name == "ziel.md":
                continue
            if "Sessions" in path.parts and own not in path.parents:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")[:4000]
            except OSError:
                continue
            words = _words(path.stem + " " + text[:1500])
            score = len(keywords & words)
            if score >= 2:
                first = next((line.strip("# ").strip() for line in text.splitlines() if line.strip()), "")
                hits.append((score, f"{path.relative_to(root).as_posix()}: {first[:120]}"))
        hits.sort(reverse=True)
        return [h[1] for h in hits[:limit]]

    @staticmethod
    def _related_interactions(goal: dict, limit: int = 5) -> list[str]:
        keywords = {k for k in _words(goal["title"]) if len(k) > 3}
        if not keywords:
            return []
        cutoff = _now() - timedelta(days=14)
        found = []
        for entry in reversed(self_optimize._read_interactions()):
            if not isinstance(entry, dict) or entry.get("type") != "interaction":
                continue
            ts = _parse_iso(entry.get("timestamp"))
            if ts is None or ts < cutoff:
                break
            text = str(entry.get("user_text") or "")
            if keywords & _words(text):
                found.append(text[:200])
                if len(found) >= limit:
                    break
        return found

    def _proposal_prompt(self, goal: dict) -> str:
        open_ms = [m["title"] for m in goal.get("milestones", []) if not m.get("done")]
        done_ms = [m["title"] for m in goal.get("milestones", []) if m.get("done")]
        open_tasks = [t["title"] for t in goal.get("tasks", []) if not t.get("done")]
        rejected = [p["title"] for p in goal.get("proposals", []) if p.get("status") in ("rejected", "expired")][-6:]
        done_props = [f"{p['title']} ({p.get('status')})" for p in goal.get("proposals", []) if p.get("status") in ("done", "failed")][-6:]
        parts = [
            f"Ziel: {goal['title']} ({GOAL_TYPE_LABELS.get(goal.get('goal_type', ''), '')})",
            f"Warum: {goal.get('why') or '-'}",
            f"Horizont: {goal.get('horizon') or '-'} · angelegt am {_date_de(goal.get('created_at'))} · heute {datetime.now().strftime('%d.%m.%Y')}",
            "Erfolgskriterien: " + ("; ".join(goal.get("success_criteria", [])) or "-"),
            "Erledigte Teilziele: " + ("; ".join(done_ms) or "keine"),
            "Offene Teilziele (in Reihenfolge): " + ("; ".join(open_ms) or "keine"),
            "Offene Aufgaben des Nutzers: " + ("; ".join(open_tasks) or "keine"),
            "Schon umgesetzte Vorschläge: " + ("; ".join(done_props) or "keine"),
            "Abgelehnte Vorschläge (NICHT erneut vorschlagen): " + ("; ".join(rejected) or "keine"),
        ]
        notes = self._related_notes(goal)
        if notes:
            parts.append("Passende Notizen im Vault:\n- " + "\n- ".join(notes))
        talks = self._related_interactions(goal)
        if talks:
            parts.append("Was der Nutzer zuletzt dazu gesagt hat:\n- " + "\n- ".join(talks))
        return "\n".join(parts)

    def _is_repeat(self, proposal: ActionProposal, goal: dict) -> str | None:
        """Titel eines früher ABGELEHNTEN oder schon ERLEDIGTEN Vorschlags, dem
        `proposal` gleicht — sonst None. Verfallene (nie beantwortete) und
        technisch gescheiterte Vorschläge dürfen wiederkommen — der Nutzer hat sie
        ja nicht verworfen.

        Zwei Stufen: (1) Wortüberlappung ≥ 70 % — schnell, ohne Modell. (2) Jev:
        die DecisionEngine beurteilt mit echten Wahrscheinlichkeiten (beide
        Antwort-Reihenfolgen gemittelt), ob der Vorschlag IM KERN derselbe Schritt
        ist. Testkampagne 2026-09-25, real: nach dreimaligem Ablehnen kamen
        "SEO-Tools finden" -> "SEO-Tool erkunden" -> "SEO-Tool für Webseite finden"
        — für Stufe 1 verschieden, inhaltlich dasselbe."""
        words = _words(proposal.title)
        blocked = []
        for old in goal.get("proposals", []):
            if old.get("status") not in ("rejected", "done"):
                continue
            old_words = _words(old.get("title", ""))
            if _norm(old.get("title", "")) == _norm(proposal.title) or (
                words and old_words and len(words & old_words) / len(words | old_words) >= 0.7
            ):
                return old.get("title")
            blocked.append(old.get("title", ""))
        choose = getattr(self.decisions, "choose", None)
        if not blocked or not callable(choose):
            return None
        question = "Ist der neue Vorschlag im Kern derselbe Schritt wie einer der früheren Vorschläge?"
        yes = "Ja — im Kern derselbe Schritt, nur anders formuliert"
        no = "Nein — ein wirklich anderer Schritt"
        context = (f"Neuer Vorschlag: „{proposal.title}“ ({proposal.query or proposal.rationale})\n"
                   "Frühere, abgelehnte oder erledigte Vorschläge:\n- " + "\n- ".join(blocked[-8:]))
        try:
            choices = [choose(question, {"yes": yes, "no": no}, context=context),
                       choose(question, {"no": no, "yes": yes}, context=context)]
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben nur Stufe 1
            logger.debug("Semantische Wiederholungsprüfung übersprungen: %s", exc)
            return None
        usable = [c for c in choices if isinstance(c, Choice) and c.usable]
        if not usable:
            return None
        p_same = sum(c.probabilities.get("yes", 0.0) for c in usable) / len(usable)
        if p_same >= REPEAT_THRESHOLD:
            return "; ".join(blocked[-4:])
        return None

    def _propose(self, goal: dict) -> ActionProposal | None:
        """Ein Vorschlag — nie eine Wiederholung. Testkampagne 2026-09-25, real
        gesehen: qwen2.5:14b schlug einen gerade abgelehnten Schritt wortgleich
        erneut vor, obwohl der Prompt das verbot. Deshalb hart geprüft: ein
        zweiter Versuch mit ausdrücklichem Hinweis, sonst lieber kein Vorschlag."""
        proposal = self._propose_once(goal)
        repeated = self._is_repeat(proposal, goal) if proposal is not None else None
        if repeated is None:
            return proposal
        logger.info("Ziel-Vorschlag wiederholt „%s“ — zweiter Versuch", repeated)
        proposal = self._propose_once(goal, avoid=repeated)
        if proposal is not None and self._is_repeat(proposal, goal) is not None:
            logger.info("Auch der zweite Ziel-Vorschlag war eine Wiederholung — diesmal kein Vorschlag")
            return None
        return proposal

    def _propose_once(self, goal: dict, avoid: str | None = None) -> ActionProposal | None:
        if self.decisions is None:
            return None
        system = (
            "Du bist Trinitys Goal Engine. Schlage GENAU EINEN konkreten, kleinen nächsten Schritt vor, der das "
            "nächste offene Teilziel wirklich voranbringt. Der Schritt ist in EINER Sitzung von 15-90 Minuten "
            "erledigt: ein ganzes Teilziel (z.B. 'Basiskurs absolvieren') ist KEIN Schritt, sondern der erste "
            "konkrete Handgriff dorthin (z.B. 'Drei Anfängerkurse vergleichen und einen auswählen'). kind: research (Trinity recherchiert Quellen und schreibt "
            "eine Notiz — query = Suchbegriff), learn (Trinity lernt ein Thema im Learn Mode — query = Thema), note "
            "(Trinity schreibt einen Plan, eine Checkliste oder einen Entwurf — query = Thema der Notiz) oder task "
            "(eine Aufgabe, die nur der Nutzer selbst erledigen kann). title: kurz und konkret (max. 10 Wörter), "
            "mit einem überprüfbaren Ergebnis — was genau, wie viel, bis wann (z.B. '20 Minuten täglich Vokabeln "
            "mit einer App, eine Woche lang' statt 'Grundwortschatz lernen'). query: ein gängiger Suchbegriff, wie "
            "ihn ein Mensch in eine Suchmaschine oder Wikipedia tippt (z.B. 'Spanische Grammatik'); nie erfundene "
            "Wörter, Buch- oder Produkttitel, die du nicht sicher kennst. "
            "rationale: ein Satz, warum genau jetzt. milestone: das Teilziel, auf das der Schritt einzahlt. "
            "effort_minutes: realistischer Aufwand. Nie etwas, das nach außen handelt (Mails, Käufe, Posts). "
            "Nichts wiederholen, was schon erledigt oder abgelehnt ist. Deutsch, den Nutzer immer mit du ansprechen "
            "(nie Sie), nur JSON."
        )
        prompt = self._proposal_prompt(goal)
        if avoid:
            prompt += (f"\n\nWICHTIG: „{avoid}“ wurde schon abgelehnt oder erledigt. Schlage einen ANDEREN Schritt vor "
                       "(anderes Vorgehen oder anderer Aspekt des Teilziels).")
        return self.decisions.structured(
            ActionProposal, system, prompt, task_type="goal_review", timeout_seconds=self.llm_timeout,
        )

    def _expire_old(self, goal: dict) -> bool:
        changed = False
        for proposal in goal.get("proposals", []):
            created = _parse_iso(proposal.get("created_at"))
            if proposal.get("status") == "pending" and created and _now() - created > self.proposal_expiry:
                proposal["status"] = "expired"
                proposal["decided_at"] = _iso()
                goal.setdefault("log", []).append({"at": _iso(), "text": f"Vorschlag verfallen: {proposal['title']}"})
                changed = True
        return changed

    def review_goal(self, goal_query: str, force: bool = False, notify: bool = True) -> dict:
        """Prüft ein Ziel und legt (höchstens) einen Vorschlag an."""
        goal = self.find_goal(goal_query)
        if goal is None:
            return {"ok": False, "message": f"Ein Ziel „{goal_query}“ finde ich nicht."}
        if goal.get("status") != "active":
            return {"ok": False, "message": f"„{goal['title']}“ ist {STATUS_LABELS.get(goal.get('status'), '')} — ich prüfe nur aktive Ziele."}
        slug = goal["slug"]
        with self._lock:
            if slug in self._running:
                return {"ok": False, "message": f"Ich prüfe „{goal['title']}“ gerade schon."}
            self._running.add(slug)
        self._changed()
        try:
            with self._lock:
                goal = self.find_goal(slug) or goal
                if self._expire_old(goal):
                    self._write(goal)
                pending = [p for p in goal.get("proposals", []) if p.get("status") == "pending"]
                if pending and not force:
                    p = pending[-1]
                    return {"ok": True, "message": f"Zu „{goal['title']}“ wartet noch mein Vorschlag: {p['title']}.", "proposal": p}
                if not [m for m in goal.get("milestones", []) if not m.get("done")] and goal.get("milestones"):
                    goal["last_review"] = _iso()
                    goal["next_review"] = _iso(_now() + self._interval(goal))
                    self._write(goal)
                    return {"ok": True, "message": f"Alle Teilziele von „{goal['title']}“ sind erledigt — ist das Ziel erreicht?"}
            proposal = self._propose(goal)
            with self._lock:
                goal = self.find_goal(slug) or goal
                goal["last_review"] = _iso()
                if proposal is None:
                    goal["next_review"] = _iso(_now() + RETRY_AFTER_FAILED_REVIEW)
                    self._save_changed(goal, "Prüfung ohne Vorschlag (kein Modell verfügbar)")
                    return {"ok": False, "message": f"Zu „{goal['title']}“ ist mir gerade kein guter nächster Schritt eingefallen — ich versuche es später nochmal."}
                if force:
                    for p in goal.get("proposals", []):
                        if p.get("status") == "pending":
                            p["status"], p["decided_at"] = "expired", _iso()
                entry = {
                    "id": f"p-{uuid.uuid4().hex[:8]}", **proposal.model_dump(), "status": "pending",
                    "created_at": _iso(), "decided_at": None, "result": None,
                }
                goal.setdefault("proposals", []).append(entry)
                goal["next_review"] = _iso(_now() + self._interval(goal))
                self._save_changed(goal, f"Vorschlag: {entry['title']}")
            self_optimize.log_event("goal", event="proposal", slug=slug, kind=entry["kind"], title=entry["title"])
            if notify:
                self._notify_proposal(goal, entry)
            return {"ok": True, "message": self._proposal_sentence(goal, entry), "proposal": entry}
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Ziel-Prüfung fehlgeschlagen: %s", exc)
            return {"ok": False, "message": "Bei der Prüfung des Ziels ist etwas schiefgegangen."}
        finally:
            with self._lock:
                self._running.discard(slug)
            self._changed()

    @staticmethod
    def _proposal_sentence(goal: dict, proposal: dict) -> str:
        return (f"Zu deinem Ziel „{goal['title']}“ schlage ich vor: {proposal['title']} "
                f"({PROPOSAL_LABELS.get(proposal['kind'], proposal['kind'])}, ~{proposal.get('effort_minutes', 30)} min). "
                f"{proposal.get('rationale', '')} Sag „genehmige den Vorschlag“ oder „lehne den Vorschlag ab“.").strip()

    def _quiet_now(self) -> bool:
        start, end = self.quiet_hours
        hour = datetime.now().hour
        return (start <= hour or hour < end) if start > end else (start <= hour < end)

    def _notify_proposal(self, goal: dict, proposal: dict) -> None:
        self._broadcast({"type": "goal_proposal", "slug": goal["slug"], "goal_title": goal["title"], **proposal})
        if not self.notify_telegram or self.telegram is None or self._quiet_now():
            return
        send = getattr(self.telegram, "send_inline_buttons", None)
        if not callable(send):
            return
        text = (f"🎯 Ziel: {goal['title']}\n\nVorschlag: {proposal['title']} "
                f"({PROPOSAL_LABELS.get(proposal['kind'], proposal['kind'])}, ~{proposal.get('effort_minutes', 30)} min)\n"
                f"{proposal.get('rationale', '')}")
        try:
            message_id = send(text, [("✅ Genehmigen", f"goal:approve:{proposal['id']}"), ("❌ Ablehnen", f"goal:reject:{proposal['id']}")])
        except Exception as exc:  # noqa: BLE001
            logger.debug("Ziel-Vorschlag nicht per Telegram gesendet: %s", exc)
            return
        if message_id:
            with self._lock:
                found = self._find_proposal(proposal["id"])
                if found is not None:
                    found[1]["telegram_message_id"] = str(message_id)
                    self._write(found[0])

    def pending_notice(self) -> str | None:
        """ProactiveAgent: EIN Satz zum neuesten, noch nicht erwähnten Vorschlag."""
        if not self.enabled:
            return None
        try:
            found = self._find_proposal()
        except Exception:  # noqa: BLE001
            return None
        if found is None:
            return None
        goal, proposal = found
        if proposal["id"] in self._mentioned:
            return None
        self._mentioned.add(proposal["id"])
        return f"Zu deinem Ziel „{goal['title']}“ hätte ich einen nächsten Schritt: {proposal['title']}."

    # ------------------------------------------------------------------
    # Entscheiden + Ausführen
    # ------------------------------------------------------------------
    def decide(self, proposal_id: str | None, approve: bool, source: str = "chat") -> dict:
        with self._lock:
            found = self._find_proposal(proposal_id)
            if found is None:
                return {"ok": False, "message": "Es gibt gerade keinen offenen Ziel-Vorschlag."}
            goal, proposal = found
            if proposal.get("status") != "pending":
                return {"ok": False, "message": "Über diesen Vorschlag ist schon entschieden."}
            proposal["status"] = "approved" if approve else "rejected"
            proposal["decided_at"] = _iso()
            proposal["decided_via"] = source
            self._save_changed(goal, f"Vorschlag {'genehmigt' if approve else 'abgelehnt'}: {proposal['title']}")
        message_id = proposal.get("telegram_message_id")
        if message_id and self.telegram is not None:
            try:
                self.telegram.clear_approval_buttons(message_id)
            except Exception:  # noqa: BLE001
                pass
        self_optimize.log_event("goal", event="decision", slug=goal["slug"], proposal=proposal["id"], approved=approve, via=source)
        if not approve:
            return {"ok": True, "message": f"Okay, verworfen: {proposal['title']}. Ich schlage das nicht noch einmal vor."}
        threading.Thread(target=self._execute_safe, args=(goal["slug"], proposal["id"]), daemon=True,
                         name=f"goal-{proposal['id']}").start()
        starts = {
            "research": "Ich recherchiere dazu und lege die Notiz im Ziel-Ordner ab.",
            "learn": "Ich starte dafür eine Lern-Session.",
            "note": "Ich schreibe die Notiz und lege sie im Ziel-Ordner ab.",
            "task": "Ich habe die Aufgabe bei deinem Ziel notiert.",
        }
        return {"ok": True, "message": f"Genehmigt: {proposal['title']}. {starts.get(proposal['kind'], '')}".strip()}

    def _execute_safe(self, slug: str, proposal_id: str) -> None:
        try:
            ok, result = self._execute(slug, proposal_id)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Ziel-Vorschlag konnte nicht ausgeführt werden: %s", exc)
            ok, result = False, "Dabei ist etwas schiefgegangen."
        with self._lock:
            found = self._find_proposal(proposal_id)
            if found is None:
                return
            goal, proposal = found
            proposal["status"] = "done" if ok else "failed"
            proposal["result"] = result
            proposal["finished_at"] = _iso()
            self._save_changed(goal, f"{'Erledigt' if ok else 'Fehlgeschlagen'}: {proposal['title']} — {result}")
        self_optimize.log_event("goal", event="executed", slug=slug, proposal=proposal_id, ok=ok, kind=proposal.get("kind"))
        text = f"🎯 {goal['title']}: {result}"
        if self._visible(goal):
            self._broadcast({"type": "message", "role": "trinity", "text": text})
        if proposal.get("kind") != "task" and self.telegram is not None and self.notify_telegram and not self._quiet_now():
            try:
                self.telegram.send_message_sync(text)
            except Exception:  # noqa: BLE001
                pass

    def _execute(self, slug: str, proposal_id: str) -> tuple[bool, str]:
        found = self._find_proposal(proposal_id)
        if found is None:
            return False, "Vorschlag nicht mehr vorhanden."
        goal, proposal = found
        kind, query = proposal.get("kind"), (proposal.get("query") or proposal["title"]).strip()
        if kind == "task":
            with self._lock:
                goal = self.find_goal(slug) or goal
                goal.setdefault("tasks", []).append({
                    "id": f"t{uuid.uuid4().hex[:6]}", "title": proposal["title"], "done": False, "done_at": None,
                    "created_at": _iso(), "from_proposal": proposal_id,
                })
                self._write(goal)
            return True, f"Aufgabe notiert: {proposal['title']}."
        if kind == "learn":
            if self.learn_agent is None or not getattr(self.learn_agent, "enabled", False):
                return False, "Der Lernmodus ist nicht verfügbar."
            minutes = max(5, min(90, int(proposal.get("effort_minutes") or 30)))
            result = self.learn_agent.start_threadsafe(query, minutes, "standard")
            return bool(result.get("ok")), result.get("message") or "Lern-Session gestartet."
        if kind == "research":
            return self._research(goal, proposal, query)
        return self._write_note(goal, proposal, query)

    def _gather_sources(self, goal: dict, proposal: dict, query: str) -> list[dict]:
        """Quellen zum Suchbegriff; findet er nichts, breitere Begriffe (Teilziel,
        dann Zieltitel). Live 2026-09-26: der Vorschlag suchte nach einem vom
        Modell erfundenen Wort ("Satzbaufibel für Anfänger Spanisch"), Wikipedia
        fand nichts, DuckDuckGo blockte per Captcha — 0 Quellen."""
        deadline = time.monotonic() + self.research_timeout
        domain = "technik" if goal.get("goal_type") == "technical" else "allgemein"
        title = (goal.get("title") or "").strip()
        milestone = (proposal.get("milestone") or "").strip()
        # Das Teilziel allein ist oft zu allgemein ("Grundwortschatz und Satzbau
        # erlernen" fand live den Wikipedia-Artikel "Toki Pona") — mit dem
        # Zielthema davor bleibt die Suche beim Ziel.
        if milestone and title and not (_words(milestone) & _words(title)):
            milestone = f"{title} {milestone}"
        tried: set[str] = set()
        for candidate in (query, milestone, title):
            candidate = (candidate or "").strip()
            if not candidate or candidate.lower() in tried or time.monotonic() >= deadline - 1.0:
                continue
            tried.add(candidate.lower())
            try:
                sources = self.web_search.gather(candidate, max_sources=4, deadline=deadline, domain=domain)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Ziel-Recherche fehlgeschlagen (%s): %s", candidate, exc)
                sources = []
            sources = [s for s in sources if self._source_fits(goal, proposal, s)]
            if sources:
                return sources
        return []

    def _source_fits(self, goal: dict, proposal: dict, source: dict) -> bool:
        """Jev-Prüfung je Quelle: die Wikipedia-Suche liefert auch dann einen
        "besten" Treffer, wenn keiner passt. Verworfen wird nur bei klarer
        Mehrheit gegen die Quelle; ohne Entscheidungsmodell bleibt sie drin.
        Formulierung live gemessen (2026-09-26, qwen2.5:14b, 10 echte
        Wikipedia-Texte): "Behandelt diese Quelle das Thema …?" 8/10 — verwarf
        "Spanische Grammatik" und "Spanische Sprache" für "Fließendes Spanisch";
        diese hier 10/10 in ~0,4 s."""
        choose = getattr(self.decisions, "choose", None)
        if not callable(choose):
            return True
        choice = choose(
            "Ist diese Quelle nützlich, um dem Ziel näherzukommen?",
            {"fits": "Ja, der Inhalt hängt mit dem Ziel zusammen",
             "off_topic": "Nein, der Inhalt hat mit dem Ziel nichts zu tun"},
            context=(f"Ziel: {goal.get('title', '')}\nSchritt: {proposal.get('title', '')}\n\n"
                     f"Quelle: {source.get('title', '')}\n{str(source.get('text', ''))[:700]}"),
        )
        if not isinstance(choice, Choice) or not choice.usable:
            return True
        if choice.probabilities.get("off_topic", 0.0) >= 0.75:
            logger.info("Ziel-Recherche: Quelle '%s' passt nicht zu '%s' (p=%.2f) — verworfen",
                        source.get("title"), goal.get("title"), choice.probabilities["off_topic"])
            return False
        return True

    def _research(self, goal: dict, proposal: dict, query: str) -> tuple[bool, str]:
        sources = self._gather_sources(goal, proposal, query)
        excerpt = "\n\n".join(f"[{i + 1}] {s['title']} ({s['url']})\n{s['text'][:2500]}" for i, s in enumerate(sources))
        if excerpt:
            prompt = (
                f"Ziel: {goal['title']}\nSchritt: {proposal['title']}\nFrage/Suchbegriff: {query}\n\nQuellen:\n{excerpt}\n\n"
                "Schreibe eine kompakte Recherche-Notiz auf Deutsch (Markdown): Kernaussagen als Stichpunkte mit "
                "Quellennummern [n], dann 'Was das für das Ziel bedeutet' (2-4 Sätze) und 'Nächste Schritte' (2-3 Punkte)."
            )
        else:
            # Ohne Quellen keine Quellennummern: live schrieb das Modell sonst
            # "Kernaussagen" zu einem erfundenen Begriff mit Fußnoten wie
            # "[n1]: Das eigene Wissen, keine Quelle gefunden" (Zieldatei:
            # Halluzination ist schlimmer als Unsicherheit zugeben).
            prompt = (
                f"Ziel: {goal['title']}\nSchritt: {proposal['title']}\nFrage/Suchbegriff: {query}\n\n"
                "Es wurden KEINE Quellen gefunden. Schreibe eine kurze Einschätzung auf Deutsch (Markdown) nur aus "
                "deinem allgemeinen Wissen: KEINE Quellennummern, keine Fußnoten, keine erfundenen Titel oder Namen. "
                "Kennst du den Suchbegriff nicht sicher, sag das offen und beantworte stattdessen die Frage hinter dem "
                "Schritt. Danach 'Was das für das Ziel bedeutet' (2-3 Sätze) und 'Nächste Schritte' (2-3 Punkte)."
            )
        with policy_engine.agent_scope("goals"):  # Vertrag (28.1)
            result = self.router.ask(
                "Du fasst Recherchen für ein persönliches Langzeit-Ziel zusammen: sachlich, knapp, ehrlich über Unsicherheit.",
                [{"role": "user", "content": prompt}], task_type="goal_review", timeout_seconds=self.llm_timeout,
            )
        if result.get("source") == "fallback" and not sources:
            return False, "Für die Recherche hat gerade weder eine Quelle noch ein Modell geantwortet."
        body = result.get("text", "") if result.get("source") != "fallback" else "_(Zusammenfassung nicht möglich — nur Quellen gesammelt.)_"
        if not sources:
            body = ("> ⚠️ **Keine Quellen gefunden.** Alles hier ist Einschätzung aus dem Modellwissen, nicht geprüft.\n\n"
                    + strip_think(body).strip())
        refs = "\n".join(f"{i + 1}. [{s['title']}]({s['url']})" for i, s in enumerate(sources)) or "_(keine Quellen gefunden)_"
        name = f"Recherche {datetime.now().strftime('%Y-%m-%d')} {_slugify(query)[:50] or 'notiz'}.md"
        content = (f"# Recherche: {query}\n\n> Zu Ziel [[{GOALS_DIR}/{goal['slug']}/ziel|{goal['title']}]] · Schritt: "
                   f"{proposal['title']} · {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n{body.strip()}\n\n## Quellen\n\n{refs}\n")
        rel = self._save_note(goal, name, content)
        if rel is None:
            return False, "Die Recherche-Notiz konnte ich nicht speichern."
        if not sources:
            return True, f"Keine Quellen gefunden — ich habe nur eine Einschätzung notiert: {rel}."
        return True, f"Recherche fertig ({len(sources)} Quellen) — Notiz: {rel}."

    def _write_note(self, goal: dict, proposal: dict, topic: str) -> tuple[bool, str]:
        open_ms = [m["title"] for m in goal.get("milestones", []) if not m.get("done")]
        prompt = (
            f"Ziel: {goal['title']} — {goal.get('why', '')}\nOffene Teilziele: {'; '.join(open_ms) or 'keine'}\n"
            f"Aufgabe: {proposal['title']}\nThema der Notiz: {topic}\nBegründung: {proposal.get('rationale', '')}\n\n"
            "Schreibe die Notiz auf Deutsch in Markdown: konkret, umsetzbar, mit Checkliste ('- [ ]') am Ende."
        )
        with policy_engine.agent_scope("goals"):  # Vertrag (28.1)
            result = self.router.ask(
                "Du schreibst Pläne, Checklisten und Entwürfe für ein persönliches Langzeit-Ziel.",
                [{"role": "user", "content": prompt}], task_type="goal_review", timeout_seconds=self.llm_timeout,
            )
        if result.get("source") == "fallback":
            return False, "Für die Notiz hat gerade kein Modell geantwortet."
        name = f"{_slugify(proposal['title'])[:60] or 'notiz'}.md"
        content = (f"# {proposal['title']}\n\n> Zu Ziel [[{GOALS_DIR}/{goal['slug']}/ziel|{goal['title']}]] · "
                   f"{datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n{result.get('text', '').strip()}\n")
        rel = self._save_note(goal, name, content)
        return (True, f"Notiz geschrieben: {rel}.") if rel else (False, "Die Notiz konnte ich nicht speichern.")

    def _save_note(self, goal: dict, name: str, content: str) -> str | None:
        root = self._root()
        if root is None:
            return None
        target = root / goal["slug"] / name
        counter = 2
        while target.exists():
            target = target.with_name(f"{Path(name).stem}-{counter}.md")
            counter += 1
        try:
            target.write_text(content, encoding="utf-8")
        except OSError as exc:
            logger.warning("Ziel-Notiz nicht speicherbar: %s", exc)
            return None
        vault = Path(getattr(self.memory, "vault_path"))
        return target.relative_to(vault).as_posix()

    def handle_telegram_update(self, update: dict) -> bool:
        """True, wenn das Update ein Ziel-Callback war (goal:approve/reject:<id>)."""
        callback = update.get("callback_query") if isinstance(update, dict) else None
        if not callback:
            return False
        match = re.match(r"^goal:(approve|reject):(p-[0-9a-f]+)$", str(callback.get("data", "")))
        if not match:
            return False
        found = self._find_proposal(match.group(2))
        result = self.decide(match.group(2), match.group(1) == "approve", source="telegram")
        if self.telegram is not None:
            try:
                self.telegram.answer_callback_query(str(callback.get("id", "")), result.get("message", "")[:180])
            except Exception:  # noqa: BLE001
                pass
        if found is None or self._visible(found[0]):      # 37: kein Arbeits-Ziel im privaten HUD und umgekehrt
            self._broadcast({"type": "message", "role": "trinity", "text": result.get("message", "")})
        return True

    # ------------------------------------------------------------------
    # Hintergrund
    # ------------------------------------------------------------------
    def due_goals(self) -> list[dict]:
        now = _now()
        due = []
        for goal in self.visible_goals(include_closed=False):   # 37/39: Ziele des anderen Kontexts ruhen
            if goal.get("status") != "active" or goal["slug"] in self._running or goal.get("review_hours") == 0:
                continue                                  # review_hours 0 = nur auf Zuruf (E.5)
            next_review = _parse_iso(goal.get("next_review"))
            if next_review is None or next_review <= now:
                due.append(goal)
        return due

    def run_due_reviews(self, is_idle=None, max_reviews: int = 1) -> list[dict]:
        """Vom Hintergrund-Loop (main.py) aufgerufen: prüft höchstens
        `max_reviews` fällige Ziele — nur wenn Trinity gerade nichts tut."""
        if not self.enabled:
            return []
        results = []
        for goal in self.due_goals()[:max_reviews]:
            if is_idle is not None and not is_idle():
                break
            results.append(self.review_goal(goal["slug"]))
        return results

    def _broadcast(self, message: dict) -> None:
        if self.broadcast_fn is None:
            return
        try:
            self.broadcast_fn(message)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Goal-Broadcast fehlgeschlagen: %s", exc)

    def _changed(self) -> None:
        if self.broadcast_fn is None:
            return
        try:
            self._broadcast({"type": "goals_info", **self.public_state()})
        except Exception as exc:  # noqa: BLE001
            logger.debug("goals_info nicht gesendet: %s", exc)

    # ------------------------------------------------------------------
    # Chat-Befehle (Orchestrator)
    # ------------------------------------------------------------------
    def _reply(self, text: str) -> dict:
        return {"chat": text, "speech": text}

    def handle_command(self, command: dict) -> dict:
        action = command.get("action")
        topic = command.get("topic", "")
        if action == "create":
            return self._reply(self.create_goal(topic)["message"])
        if action == "list":
            goals = self.visible_goals(include_closed=False)
            if not goals:
                return self._reply("Du hast noch keine Ziele. Sag zum Beispiel: Neues Ziel: in einem Jahr fließend Spanisch sprechen.")
            parts = [f"{g['title']} ({int(self.progress(g) * 100)} %, {STATUS_LABELS.get(g.get('status'))})" for g in goals]
            chat = f"Deine Ziele: " + "; ".join(parts) + "."
            speech = f"Du hast {len(goals)} Ziel{'e' if len(goals) != 1 else ''}: " + ", ".join(g["title"] for g in goals[:5]) + "."
            return {"chat": chat, "speech": speech}
        if action == "status":
            goal = self.find_goal(topic)
            if goal is None:
                return self._reply(f"Ein Ziel „{topic}“ finde ich nicht.")
            open_ms = [m["title"] for m in goal.get("milestones", []) if not m.get("done")]
            done = len(goal.get("milestones", [])) - len(open_ms)
            pending = [p for p in goal.get("proposals", []) if p.get("status") == "pending"]
            text = (f"„{goal['title']}“: {done} von {len(goal.get('milestones', []))} Teilzielen erledigt"
                    + (f", als Nächstes: {open_ms[0]}" if open_ms else "") + "."
                    + (f" Offener Vorschlag: {pending[-1]['title']}." if pending else ""))
            return self._reply(text)
        if action == "review":
            return self._reply(self.review_goal(topic, notify=False)["message"])
        if action == "milestone":
            return self._reply(self.set_milestone(topic, command.get("milestone", ""))["message"])
        if action in ("approve", "reject"):
            return self._reply(self.decide(None, action == "approve")["message"])
        status = {"pause": "paused", "resume": "active", "achieved": "achieved", "cancel": "cancelled"}.get(action)
        if status:
            return self._reply(self.set_status(topic, status)["message"])
        return self._reply("Das habe ich bei deinen Zielen nicht verstanden.")
