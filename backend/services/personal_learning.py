"""
Lernen für den Nutzer (Zieldatei 41, Trinity Personal, Schritt 10, 2026-11-22) — PROTOTYP.

Ein Lernziel liegt in `Lernen/<id>/meta.json` (Maschinenstand, wie Ziele/) und wird nach jeder Änderung als
`Lernen/<id>/lernziel.md` für Obsidian dargestellt. Es enthält:
- das Lernprofil, das NUR der Nutzer füllt: Themen und Teilkompetenzen, bestätigtes Vorwissen, bevorzugte Lernformen,
  verfügbare Zeit, offene Fragen und Lücken (41.2). Trinity schreibt dort nichts hinein und speichert nie ein Niveau,
  eine Begabung oder eine andere Einschätzung über die Person (41.2: unsichere Einschätzungen nie als Eigenschaft).
- einen Plan aus Schritten, die nur der Nutzer abhakt (45.5: nichts gilt als erledigt, was er nicht abgehakt hat).
- Lernkarten mit Wiederholung in Abständen (Leitner, Kästen 1–6: 1, 2, 4, 8, 16, 32 Tage). Bewertet wird nur vom
  Nutzer selbst: „gewusst“ (nächster Kasten), „teilweise“ (gleicher Kasten), „nicht gewusst“ (zurück in Kasten 1).
  Jede Abfrage ist ein datierter Beleg. Fortschritt zeigt nur diese Belege, ohne Beleg steht „noch kein Beleg“.
  Selbsttests sind Hinweise, keine Bewertung des Könnens (41.3).
- Vorschläge (Plan-Schritte oder Karten) macht das lokale Modell nur auf ausdrücklichen Wunsch. Sie stehen als
  „Vorschlag (Trinity, unbestätigt)“ da, bis der Nutzer sie übernimmt oder verwirft. Das Modell erfindet keine
  Prüfungsanforderungen (41.3), im Junior-Modus gelten dessen Regeln (8.4).
- Überfällige Karten bleiben einfach fällig, ohne wertenden Satz (41.3: verpasste Termine sind kein Zeichen fehlender
  Motivation oder Fähigkeit).

Nur im Kontext Personal. Ein Lernziel gehört zum aktiven Lebensbereich (37), andere Bereiche sehen es nicht.
Grenzen: Termine sind Kalendertage ohne Uhrzeit. Keine Erinnerung von selbst — Trinity nennt fällige Karten nur,
wenn der Nutzer fragt. Erklären, Material gliedern und andere Erklärungen gibt es über das normale Gespräch.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from backend.services import junior, personal_areas
from backend.services.config import get as cfg_get
from backend.services.decisions import LearningProposal, parse_decision, strip_think
from backend.services.memory_service import _slugify

logger = logging.getLogger("trinity.personal_learning")

FOLDER = "Lernen"
TRASH_DIR = ".trash"
INTERVALS = (1, 2, 4, 8, 16, 32)          # Tage je Kasten (Leitner)
GRADES = {"gewusst": "gewusst", "teilweise": "teilweise", "nicht": "nicht gewusst"}
PROFILE_LISTS = ("topics", "known", "forms", "questions")
PROFILE_LABELS = {"topics": "Themen und Teilkompetenzen", "known": "Vorwissen (von dir bestätigt)",
                  "forms": "Bevorzugte Lernformen", "time": "Zeit pro Woche", "questions": "Offene Fragen und Lücken"}
MAX_GOALS = 50
MAX_CARDS = 500
MAX_STEPS = 50
MAX_PROPOSALS = 20
PROPOSAL_LABEL = "Vorschlag (Trinity, unbestätigt)"
SELF_TEST_NOTE = "Selbsteinschätzung bei der Abfrage — ein Hinweis, keine Bewertung deines Könnens."
NO_EVIDENCE = "noch kein Beleg"
NO_SOURCE = "Vorschlag von Trinity, ohne Quelle — bitte prüfen"
WORK_REPLY = "Lernziele gibt es nur im Kontext Personal."
OFF_REPLY = "Lernen ist aus (personal_learning.enabled)."
NO_VAULT_REPLY = "Ohne Vault kann ich kein Lernziel anlegen."
_ID_RE = re.compile(r"[a-z0-9][a-z0-9\-]{0,59}")
_ITEM_RE = re.compile(r"[ksv]\d{1,6}")

SYSTEM_PROMPT = (
    "Du hilfst einer Person beim Lernen. Du machst nur Vorschläge, die sie prüft und selbst übernimmt oder verwirft.\n"
    "Regeln:\n"
    "- Bleib beim genannten Lernziel und bei dem, was die Person über sich angegeben hat. Nichts darüber hinaus.\n"
    "- Erfinde keine Prüfungsanforderungen, Lehrpläne, Fristen, Punktzahlen oder offiziellen Vorgaben. Geht es um "
    "eine Prüfung, schreib stattdessen den Schritt: Anforderungen in der offiziellen Prüfungsordnung nachlesen.\n"
    "- Beurteile die Person nicht: kein Niveau, keine Begabung, keine Motivation.\n"
    "- Plan: 3 bis 8 kurze, machbare Schritte, passend zur angegebenen Zeit.\n"
    "- Karten: kurze Frage, kurze sachliche Antwort. Bist du bei einer Antwort unsicher, lass die Karte weg.\n"
    "- Antworte nur mit JSON nach dem Schema. Fülle nur das gewünschte Feld, das andere bleibt eine leere Liste."
)

_P = r"^\s*(?:hey\s+)?(?:trinity[\s,:!]*)?(?:bitte\s+)?"
_SEP = r"\s*[:\-–—]\s*"
_END = r"[\s.!?]*$"
_FAELLIG = r"(?:fällig|faellig)"
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("create", re.compile(_P + r"(?:ein\s+)?neues\s+lernziel" + _SEP + r"(?P<text>.+)$", re.I | re.S)),
    ("create", re.compile(_P + r"lernziel\s+anlegen" + _SEP + r"(?P<text>.+)$", re.I | re.S)),
    ("create", re.compile(_P + r"(?:leg|lege)\s+(?:mir\s+)?(?:ein\s+)?(?:neues\s+)?lernziel\s+an" + _SEP
                          + r"(?P<text>.+)$", re.I | re.S)),
    ("due", re.compile(_P + r"was\s+(?:soll|muss|kann)\s+ich\s+(?:heute\s+|jetzt\s+)?wiederholen" + _END, re.I)),
    ("due", re.compile(_P + r"(?:welche|wie\s+viele)\s+(?:lern)?karten\s+sind\s+(?:heute\s+)?" + _FAELLIG + _END, re.I)),
    ("due", re.compile(_P + r"(?:zeig|zeige)\s+(?:mir\s+)?(?:meine\s+)?" + _FAELLIG + r"en\s+(?:lern)?karten" + _END,
                       re.I)),
    ("list", re.compile(_P + r"(?:zeig|zeige|liste|nenn|nenne)\s+(?:mir\s+)?(?:meine|alle)\s+lernziele" + _END, re.I)),
    ("list", re.compile(_P + r"welche\s+lernziele\s+(?:habe|hab)\s+ich" + _END, re.I)),
    ("list", re.compile(_P + r"wie\s+(?:weit\s+bin\s+ich|steht\s+es)\s+mit\s+meinen\s+lernzielen" + _END, re.I)),
]
_TRIM = re.compile(r"^[\s\"'„“”:,;–—-]+|[\s\"'„“”:,;–—-]+$")


def _one_line(text, limit: int = 300) -> str:
    """Ein Eintrag bleibt eine Zeile: keine Überschrift, keine Liste aus Modell- oder Nutzertext."""
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    value = re.sub(r"^[#>\-*|`\s]+", "", value)
    return value[:limit].strip()


def parse_learning_command(text: str) -> dict | None:
    """{"action": create|due|list, "text": str} oder None. Feste Muster, kein Modell."""
    if not isinstance(text, str) or not text.strip() or len(text) > 400:
        return None
    for action, pattern in _PATTERNS:
        match = pattern.search(text.strip())
        if match is None:
            continue
        value = _TRIM.sub("", match.groupdict().get("text") or "").strip()
        if action == "create" and len(value) < 2:
            continue
        return {"action": action, "text": _one_line(value, 120)}
    return None


def _today(today: date | None) -> date:
    return today or date.today()


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _german(day: date | None) -> str:
    return day.strftime("%d.%m.%Y") if day else ""


def _lines(value, limit: int = 20) -> list[str]:
    """Liste aus dem Panel (Liste oder eine Zeile je Eintrag) → bereinigte Einträge."""
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, list):
        return []
    items = [_one_line(v, 200) for v in value if isinstance(v, str)]
    return [v for v in items if v][:limit]


def is_due(card: dict, today: date | None = None) -> bool:
    due = _day(card.get("due"))
    return due is None or due <= _today(today)


def grade_card(card: dict, grade: str, today: date | None = None) -> dict:
    """Selbstbewertung eintragen: neuer Kasten, neuer Termin, datierter Beleg. Gibt die geänderte Karte zurück."""
    if grade not in GRADES:
        raise ValueError(grade)
    day = _today(today)
    box = min(max(int(card.get("box") or 1), 1), len(INTERVALS))
    if grade == "gewusst":
        box = min(box + 1, len(INTERVALS))
    elif grade == "nicht":
        box = 1
    card["box"] = box
    card["due"] = (day + timedelta(days=INTERVALS[box - 1])).isoformat()
    card.setdefault("reviews", []).append({"day": day.isoformat(), "grade": grade})
    card["reviews"] = card["reviews"][-50:]
    return card


def progress(goal: dict, today: date | None = None) -> dict:
    """Fortschritt nur aus Belegen: datierte Selbstbewertungen und vom Nutzer abgehakte Schritte (41.3, 45.5)."""
    cards = goal.get("cards") or []
    reviewed = [c for c in cards if c.get("reviews")]
    last = {key: 0 for key in GRADES}
    for card in reviewed:
        grade = card["reviews"][-1].get("grade")
        if grade in last:
            last[grade] += 1
    steps = goal.get("plan") or []
    done = [s for s in steps if s.get("done")]
    days = [r.get("day", "") for c in reviewed for r in c["reviews"]]
    last_day = _day(max(days)) if days else None
    parts = []
    if reviewed:
        parts.append(f"Zuletzt abgefragt bis {_german(last_day)}: {last['gewusst']} gewusst, {last['teilweise']} "
                     f"teilweise, {last['nicht']} nicht gewusst — {len(reviewed)} von {len(cards)} Karten abgefragt "
                     f"(Selbsteinschätzung).")
    if done:
        parts.append(f"Plan: {len(done)} von {len(steps)} Schritten von dir abgehakt.")
    return {"cards": len(cards), "due": sum(1 for c in cards if is_due(c, today)), "reviewed": len(reviewed),
            "last": last, "last_day": last_day.isoformat() if last_day else "", "steps": len(steps),
            "steps_done": len(done), "text": " ".join(parts) or f"Fortschritt: {NO_EVIDENCE}."}


def render(goal: dict, area_label: str = "", today: date | None = None) -> str:
    """Obsidian-Ansicht des Lernziels — erzeugt aus meta.json, nie zurückgelesen."""
    profile = goal.get("profile") or {}
    out = [f"# Lernziel: {goal.get('title', '')}", "",
           "> Lernziel (Zieldatei 41, PROTOTYP). Trinity erzeugt diese Datei aus `meta.json` neu — ändern über das "
           "Panel „Lernen“. " + SELF_TEST_NOTE, "",
           f"Angelegt: {_german(_day(goal.get('created')))}" + (f" · Bereich: {area_label}" if area_label else ""), "",
           "## Profil (von dir)"]
    for key in ("topics", "known", "forms", "questions"):
        out.append(f"- {PROFILE_LABELS[key]}: " + ("; ".join(profile.get(key) or []) or "—"))
    out.append(f"- {PROFILE_LABELS['time']}: {profile.get('time') or '—'}")
    out += ["", "## Plan"]
    for step in goal.get("plan") or []:
        mark = "x" if step.get("done") else " "
        when = f" (abgehakt am {_german(_day(step.get('done_on')))})" if step.get("done") else ""
        out.append(f"- [{mark}] {step.get('text', '')}{when}")
    if not goal.get("plan"):
        out.append("Noch keine Schritte.")
    out += ["", "## Karten"]
    for card in goal.get("cards") or []:
        last = (card.get("reviews") or [{}])[-1]
        seen = f", zuletzt {GRADES.get(last.get('grade'), '')} ({_german(_day(last.get('day')))})" if last else ""
        out.append(f"- {card.get('front', '')} — Kasten {card.get('box', 1)}, fällig am "
                   f"{_german(_day(card.get('due')))}{seen}")
    if not goal.get("cards"):
        out.append("Noch keine Karten.")
    out += ["", "## Fortschritt", progress(goal, today)["text"]]
    if goal.get("proposals"):
        out += ["", f"## {PROPOSAL_LABEL}"]
        for item in goal["proposals"]:
            out.append(f"- {item.get('text') or item.get('front', '')}")
    return "\n".join(out) + "\n"


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# ----------------------------------------------------------------------
# Dienst
# ----------------------------------------------------------------------
class PersonalLearning:
    def __init__(self, settings: dict, memory_service, router, context_fn=None):
        self.settings = settings
        self.enabled = bool(cfg_get(settings, "personal_learning.enabled", True))
        try:
            self.timeout = float(cfg_get(settings, "personal_learning.llm_timeout_seconds", 120))
        except (TypeError, ValueError):
            self.timeout = 120.0
        self.memory = memory_service
        self.router = router
        self.context_fn = context_fn or (lambda: "personal")
        self._lock = threading.Lock()
        self.version_hook = None    # Zeitleiste (43.2), main.py setzt ihn

    # --- Ablage -------------------------------------------------------
    def _root(self, create: bool = False) -> Path | None:
        vault = getattr(self.memory, "vault_path", None)
        if vault is None:
            return None
        root = Path(vault) / FOLDER
        if create:
            root.mkdir(parents=True, exist_ok=True)
        return root if root.is_dir() else None

    def _area(self) -> str:
        return str(getattr(self.memory, "area", "") or "")

    def _visible_areas(self) -> set[str]:
        fn = getattr(self.memory, "_recall_areas", None)
        areas = fn() if callable(fn) else None
        return {""} | set(areas or ())

    def _area_label(self, area: str) -> str:
        return personal_areas.label_of(getattr(self.memory, "areas", None) or [], area) if area else ""

    def goals(self) -> list[dict]:
        """Sichtbare Lernziele (aktiver Bereich und allgemeine), neueste zuerst."""
        root = self._root()
        if root is None:
            return []
        visible, found = self._visible_areas(), []
        for meta_path in sorted(root.glob("*/meta.json"))[:MAX_GOALS * 4]:
            try:
                goal = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(goal, dict) or goal.get("id") != meta_path.parent.name:
                continue
            if goal.get("bereich", "") in visible:
                found.append(goal)
        found.sort(key=lambda g: g.get("created", ""), reverse=True)
        return found[:MAX_GOALS]

    def _goal(self, goal_id) -> dict | None:
        if not isinstance(goal_id, str) or not _ID_RE.fullmatch(goal_id):
            return None
        return next((g for g in self.goals() if g["id"] == goal_id), None)

    def _save(self, goal: dict, today: date | None = None) -> None:
        folder = self._root(create=True) / goal["id"]
        folder.mkdir(exist_ok=True)
        previous = None
        if self.version_hook is not None:
            try:
                previous = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                previous = None
        _atomic_write(folder / "meta.json", json.dumps(goal, ensure_ascii=False, indent=2))
        _atomic_write(folder / "lernziel.md", render(goal, self._area_label(goal.get("bereich", "")), today))
        if self.version_hook is not None:
            try:
                self.version_hook("lernen", goal, previous)
            except Exception as exc:  # noqa: BLE001 — die Zeitleiste darf kein Speichern verhindern
                logger.debug("Version des Lernziels nicht festgehalten: %s", exc)

    def _guard(self) -> str | None:
        if not self.enabled:
            return OFF_REPLY
        if self.context_fn() != "personal":
            return WORK_REPLY
        if getattr(self.memory, "vault_path", None) is None:
            return NO_VAULT_REPLY
        return None

    # --- Panel ----------------------------------------------------------
    def info(self, today: date | None = None) -> dict:
        refusal = self._guard()
        if refusal:
            return {"enabled": self.enabled, "blocked": refusal, "goals": [], "note": SELF_TEST_NOTE}
        goals = []
        for goal in self.goals():
            cards = [{**c, "due_now": is_due(c, today),
                      "last": GRADES.get(((c.get("reviews") or [{}])[-1]).get("grade"), "")} for c in goal.get("cards", [])]
            goals.append({**goal, "cards": cards, "area_label": self._area_label(goal.get("bereich", "")),
                          "progress": progress(goal, today)})
        return {"enabled": True, "blocked": "", "goals": goals, "note": SELF_TEST_NOTE, "grades": GRADES,
                "proposal_label": PROPOSAL_LABEL}

    def create(self, title: str, today: date | None = None) -> dict:
        refusal = self._guard()
        if refusal:
            return {"ok": False, "message": refusal}
        title = _one_line(title, 120)
        if len(title) < 2:
            return {"ok": False, "message": "Wie heißt das Lernziel?"}
        with self._lock:
            root = self._root(create=True)
            existing = {p.name for p in root.iterdir()}
            if len([n for n in existing if not n.startswith(".")]) >= MAX_GOALS:
                return {"ok": False, "message": f"Höchstens {MAX_GOALS} Lernziele."}
            base = (_slugify(title) or "lernziel")[:50].strip("-") or "lernziel"
            goal_id, n = base, 2
            while goal_id in existing:
                goal_id, n = f"{base}-{n}", n + 1
            goal = {"id": goal_id, "title": title, "created": _today(today).isoformat(), "context": "personal",
                    "bereich": self._area(), "profile": {key: [] for key in PROFILE_LISTS} | {"time": ""},
                    "plan": [], "cards": [], "proposals": [], "next": 1}
            self._save(goal, today)
        return {"ok": True, "message": f"Lernziel „{title}“ angelegt.", "id": goal_id}

    def apply(self, data: dict, today: date | None = None) -> dict:
        """Änderung aus dem Panel. `data` kommt über den WebSocket — jedes Feld wird geprüft."""
        if not isinstance(data, dict):
            return {"ok": False, "message": "Ungültige Anfrage."}
        action = data.get("action")
        if action == "create":
            return self.create(data.get("title") if isinstance(data.get("title"), str) else "", today)
        refusal = self._guard()
        if refusal:
            return {"ok": False, "message": refusal}
        with self._lock:
            goal = self._goal(data.get("id"))
            if goal is None:
                return {"ok": False, "message": "Dieses Lernziel gibt es hier nicht."}
            item = data.get("item") if isinstance(data.get("item"), str) and _ITEM_RE.fullmatch(data["item"]) else ""
            message = self._change(goal, action, data, item, today)
            if message is None:
                return {"ok": False, "message": "Das ging nicht — Eintrag nicht gefunden oder Angabe fehlt."}
            if action == "delete":
                return {"ok": True, "message": message}
            self._save(goal, today)
        return {"ok": True, "message": message}

    def _next(self, goal: dict, prefix: str) -> str:
        n = int(goal.get("next") or 1)
        goal["next"] = n + 1
        return f"{prefix}{n}"

    def _change(self, goal: dict, action, data: dict, item: str, today: date | None) -> str | None:
        text = lambda key, limit=300: _one_line(data.get(key) if isinstance(data.get(key), str) else "", limit)  # noqa: E731
        if action == "profile":
            profile = goal.setdefault("profile", {})
            for key in PROFILE_LISTS:
                if key in data:
                    profile[key] = _lines(data.get(key))
            if "time" in data:
                profile["time"] = text("time", 80)
            return "Profil gespeichert."
        if action == "step_add":
            if not text("text") or len(goal["plan"]) >= MAX_STEPS:
                return None
            goal["plan"].append({"id": self._next(goal, "s"), "text": text("text", 200), "done": False, "done_on": "",
                                 "origin": "nutzer"})
            return "Schritt hinzugefügt."
        if action in ("step_toggle", "step_delete"):
            step = next((s for s in goal["plan"] if s["id"] == item), None)
            if step is None:
                return None
            if action == "step_delete":
                goal["plan"].remove(step)
                return "Schritt entfernt."
            step["done"] = bool(data.get("done"))
            step["done_on"] = _today(today).isoformat() if step["done"] else ""
            return "Abgehakt." if step["done"] else "Wieder offen."
        if action == "card_add":
            front, back = text("front"), text("back", 600)
            if not front or not back or len(goal["cards"]) >= MAX_CARDS:
                return None
            goal["cards"].append(self._card(goal, front, back, text("source", 200), "nutzer", today))
            return "Karte hinzugefügt — heute zum ersten Mal fällig."
        if action in ("card_delete", "grade"):
            card = next((c for c in goal["cards"] if c["id"] == item), None)
            if card is None:
                return None
            if action == "card_delete":
                goal["cards"].remove(card)
                return "Karte entfernt."
            if data.get("grade") not in GRADES:
                return None
            grade_card(card, data["grade"], today)
            return f"Eingetragen: {GRADES[data['grade']]}. Wieder fällig am {_german(_day(card['due']))}."
        if action in ("accept", "reject"):
            proposal = next((p for p in goal["proposals"] if p["id"] == item), None)
            if proposal is None:
                return None
            goal["proposals"].remove(proposal)
            if action == "reject":
                return "Vorschlag verworfen."
            if proposal["kind"] == "step" and len(goal["plan"]) < MAX_STEPS:
                goal["plan"].append({"id": self._next(goal, "s"), "text": proposal["text"], "done": False,
                                     "done_on": "", "origin": "vorschlag"})
            elif proposal["kind"] == "card" and len(goal["cards"]) < MAX_CARDS:
                # 41.4: Modell-Karten haben keine Quelle — das steht dabei, bis der Nutzer eine einträgt
                goal["cards"].append(self._card(goal, proposal["front"], proposal["back"], NO_SOURCE, "vorschlag",
                                                today))
            return "Übernommen — prüf ihn, er stammt von Trinity."
        if action == "delete":
            return self._trash(goal)
        return None

    def _card(self, goal: dict, front: str, back: str, source: str, origin: str, today: date | None) -> dict:
        return {"id": self._next(goal, "k"), "front": front, "back": back, "source": source, "origin": origin,
                "box": 1, "due": _today(today).isoformat(), "reviews": []}

    def _trash(self, goal: dict) -> str:
        """Löschen verschiebt nach Lernen/.trash/ (wie Skills/.trash) — nichts geht endgültig verloren."""
        root = self._root(create=True)
        trash = root / TRASH_DIR
        trash.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.move(str(root / goal["id"]), str(trash / f"{goal['id']}-{stamp}"))
        return f"Lernziel „{goal['title']}“ in den Papierkorb (Lernen/.trash) verschoben."

    # --- Vorschläge (nur auf Wunsch) -----------------------------------
    def _prompt_messages(self, goal: dict, kind: str) -> tuple[str, list[dict]]:
        profile = goal.get("profile") or {}
        lines = [f"Lernziel: {goal['title']}"]
        for key in ("topics", "known", "forms", "questions"):
            if profile.get(key):
                lines.append(f"{PROFILE_LABELS[key]}: " + "; ".join(profile[key]))
        if profile.get("time"):
            lines.append(f"{PROFILE_LABELS['time']}: {profile['time']}")
        if kind == "plan":
            lines.append("Gewünscht: steps — ein Plan mit 3 bis 8 Schritten. cards bleibt leer.")
        else:
            have = [c["front"] for c in goal.get("cards", [])][:30]
            if have:
                lines.append("Vorhandene Karten (nicht wiederholen): " + "; ".join(have))
            lines.append("Gewünscht: cards — 5 bis 10 Lernkarten. steps bleibt leer.")
        block = junior.prompt_block(self.settings)
        system = (block + "\n\n" if block else "") + SYSTEM_PROMPT
        return system, [{"role": "user", "content": "\n".join(lines)}]

    def propose(self, goal_id, kind, today: date | None = None) -> dict:
        refusal = self._guard()
        if refusal:
            return {"ok": False, "message": refusal}
        if kind not in ("plan", "cards"):
            return {"ok": False, "message": "Vorschlag für Plan oder Karten?"}
        goal = self._goal(goal_id)
        if goal is None:
            return {"ok": False, "message": "Dieses Lernziel gibt es hier nicht."}
        if self.router is None:
            return {"ok": False, "message": "Kein lokales Modell verfügbar."}
        system, messages = self._prompt_messages(goal, kind)
        try:
            result = self.router.ask(system, messages, task_type="chat", local_only=True,
                                     timeout_seconds=self.timeout, response_format=LearningProposal.llm_json_schema())
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Lern-Vorschlag fehlgeschlagen: %s", type(exc).__name__)
            result = None
        draft = None
        if isinstance(result, dict) and result.get("source") != "fallback":
            draft = parse_decision(LearningProposal, strip_think(str(result.get("text") or "")))
        if draft is None:
            return {"ok": False, "message": "Das lokale Modell hat keinen brauchbaren Vorschlag geliefert."}
        with self._lock:
            goal = self._goal(goal_id)
            if goal is None:
                return {"ok": False, "message": "Dieses Lernziel gibt es hier nicht mehr."}
            known = {c["front"].casefold() for c in goal["cards"]} | {p.get("front", "").casefold()
                                                                      for p in goal["proposals"]}
            added = 0
            for step in draft.steps if kind == "plan" else ():
                if len(goal["proposals"]) < MAX_PROPOSALS:
                    goal["proposals"].append({"id": self._next(goal, "v"), "kind": "step", "text": _one_line(step, 200),
                                              "created": _today(today).isoformat()})
                    added += 1
            for card in draft.cards if kind == "cards" else ():
                if len(goal["proposals"]) < MAX_PROPOSALS and card.front.casefold() not in known:
                    known.add(card.front.casefold())
                    goal["proposals"].append({"id": self._next(goal, "v"), "kind": "card", "front": card.front,
                                              "back": card.back, "created": _today(today).isoformat()})
                    added += 1
            if added:
                self._save(goal, today)
        if not added:
            return {"ok": False, "message": "Kein neuer Vorschlag (leer oder schon vorhanden)."}
        return {"ok": True, "message": f"{added} Vorschläge — {PROPOSAL_LABEL}. Übernimm nur, was passt."}

    # --- Chat -------------------------------------------------------------
    def handle_command(self, command: dict, today: date | None = None) -> dict:
        refusal = self._guard()
        if refusal:
            return _reply(refusal)
        action = command.get("action")
        if action == "create":
            result = self.create(command.get("text", ""), today)
            if not result["ok"]:
                return _reply(result["message"])
            return _reply(result["message"] + " Profil, Plan und Karten füllst du im Panel „Lernen“. Vorschläge mache "
                          "ich nur, wenn du darum bittest.")
        goals = self.goals()
        if not goals:
            return _reply("Du hast noch kein Lernziel. Sag zum Beispiel: Neues Lernziel: Spanisch für den Urlaub.")
        if action == "due":
            due = [(g["title"], progress(g, today)["due"]) for g in goals]
            due = [(t, n) for t, n in due if n]
            if not due:
                return _reply("Heute ist keine Karte fällig.")
            total = sum(n for _, n in due)
            parts = ", ".join(f"{t}: {n}" for t, n in due[:5])
            return {"chat": f"Heute fällig: {total} Karten ({parts}). Abfragen im Panel „Lernen“.",
                    "speech": f"Heute sind {total} Karten fällig. Abfragen kannst du im Panel Lernen."}
        lines = []
        for goal in goals[:10]:
            p = progress(goal, today)
            lines.append(f"- {goal['title']}: {p['cards']} Karten, {p['due']} heute fällig. {p['text']}")
        chat = f"Deine Lernziele ({len(goals)}):\n" + "\n".join(lines) + f"\n{SELF_TEST_NOTE}"
        return {"chat": chat, "speech": f"Du hast {len(goals)} Lernziele. Die Übersicht steht im Chat."}


def _reply(text: str) -> dict:
    return {"chat": text, "speech": text}
