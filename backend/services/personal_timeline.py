"""
Zeitleiste, Versionen und Szenarien (Zieldatei 43, Trinity Personal, Schritt 11, 2026-11-22) — PROTOTYP.

43.1 Zeitleiste: Sie wird bei jedem Lesen aus den Quellen gebaut, die der Nutzer freigegeben hat. Es gibt keinen
kopierten Datenbestand und keine lückenlose Aufzeichnung. Die Quellen sind:
  - Ziele, auch archivierte (angelegt, Teilziel erreicht, Status- und Prioritätswechsel, erreicht, archiviert)
  - Entscheidungs-Akten (angelegt, entschieden mit Wahl, Ergebnis notiert)
  - Lernziele (angelegt, Lernabschnitt abgehakt)
  - eigene Ereignisse, die der Nutzer selbst einträgt
Alle drei Quellen sind aus, bis der Nutzer sie freigibt. Einzelne Ereignisse lassen sich ausblenden.

43.2 Versionen: Ändert sich ein Ziel, eine Entscheidungs-Akte oder ein Lernziel, hält Trinity den alten und den
neuen Stand fest. Das gilt nur für Quellen, die freigegeben sind. Abgelegt wird in `Zeitleiste/.versionen/`.
  - Nichts wird still überschrieben. Eine Änderung in Obsidian bemerkt Trinity beim nächsten Speichern oder Öffnen
    des Panels und trägt sie als „erkannt“ ein.
  - Löschen geht nur einzeln und nur auf Wunsch des Nutzers.
  - Häkchen, Karten und Erinnerungen sind kein neuer Stand. Gezählt werden nur Inhalte: Titel, Plan, Annahmen,
    Abschnitte, Wahl und Status.

43.3/43.4 Szenario: Es rechnet für ein offenes Ziel mit festen Regeln, ohne Modell und ohne Netz.
  - Aufwand je Teilziel und Zeit pro Woche gibt der Nutzer selbst an. Ohne diese Annahmen gibt es kein Szenario.
  - Variabel sind Umfang, Startdatum, ein wegfallendes Teilziel (seine Nachfolger sind dann blockiert) und ein
    vorgezogenes Teilziel (seine offenen Voraussetzungen kommen mit nach vorn).
  - Das Ergebnis zeigt die Termine und vergleicht A mit B.
  - Jede verwendete Angabe und Annahme steht dabei. Das Szenario ist keine Vorhersage und keine Entscheidung.
  - Am Ziel ändert es nichts. Gespeichert werden nur die zuletzt eingegebenen Annahmen, die der Nutzer vergessen
    lassen kann.

Nur im Kontext Personal. Inhalte der Zeitleiste kommen nie in den Gesprächskontext (CLAUDE.md, Kontext-Aufbau),
nur ins Panel und in die ausdrücklichen Befehle. Weitergegeben wird nichts.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import threading
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from backend.services import personal_areas
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.personal_timeline")

FOLDER = "Zeitleiste"
VERSIONS_DIR = ".versionen"
SOURCES = {"goals": "Ziele", "decisions": "Entscheidungen", "learning": "Lernziele"}
KIND_SOURCE = {"ziel": "goals", "entscheidung": "decisions", "lernen": "learning"}
KIND_LABELS = {"ziel": "Ziel", "entscheidung": "Entscheidung", "lernen": "Lernziel"}
MAX_EVENTS = 200
MAX_OWN = 300
MAX_HIDDEN = 1000
WORK_REPLY = "Die Zeitleiste gibt es nur im Kontext Personal."
OFF_REPLY = "Die Zeitleiste ist aus (personal_timeline.enabled)."
NO_VAULT_REPLY = "Ohne Vault gibt es keine Zeitleiste."
NO_SOURCE_NOTE = "Noch keine Quelle freigegeben. Die Zeitleiste zeigt nur, was du freigibst."
SCENARIO_NOTE = ("Szenario aus vereinfachten Annahmen, keine Vorhersage. Trinity entscheidet nichts, am Ziel ändert "
                 "sich dadurch nichts.")
NO_ASSUMPTIONS = "Ohne deine Annahmen kein Szenario: Aufwand je Teilziel und Zeit pro Woche in Stunden."
GONE = "Original nicht mehr da"
FIELD_LABELS = {
    "title": "Titel", "why": "Warum", "success_criteria": "Messbares Ergebnis", "kind": "Art", "status": "Status",
    "priority": "Priorität", "horizon": "Zeitrahmen", "due": "Frist", "effort": "Aufwand", "blockers": "Blocker",
    "open_questions": "Offene Fragen", "assumptions": "Annahmen", "resources": "Ressourcen und Abhängigkeiten",
    "risks": "Risiken und Alternativen", "decision_points": "Entscheidungspunkte", "milestones": "Teilziele",
    "closing_note": "Fazit", "wahl": "Wahl", "topics": "Themen", "known": "Vorwissen", "forms": "Lernformen",
    "questions": "Offene Fragen", "time": "Zeit pro Woche", "plan": "Plan",
}
GOAL_FIELDS = ("title", "why", "success_criteria", "kind", "status", "priority", "horizon", "due", "effort",
               "blockers", "open_questions", "assumptions", "resources", "risks", "decision_points", "closing_note")
_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,99}")
_VKEY_RE = re.compile(r"(ziel|entscheidung|lernen)-[A-Za-z0-9][A-Za-z0-9_\-]{0,99}")
_SECTION_RE = re.compile(r"^## (.+?)[ \t]*\n(.*?)(?=^## |\Z)", re.M | re.S)

_P = r"^\s*(?:hey\s+)?(?:trinity[\s,:!]*)?(?:bitte\s+)?"
_END = r"[\s.!?]*$"
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("show", re.compile(_P + r"(?:zeig|zeige)\s+(?:mir\s+)?meine\s+zeitleiste" + _END, re.I)),
    ("show", re.compile(_P + r"was\s+steht\s+(?:in|auf)\s+meiner\s+zeitleiste" + _END, re.I)),
    ("changes", re.compile(_P + r"wie\s+hat\s+sich\s+(?:mein|meine)\s+(?:ziel|projekt|entscheidung|lernziel)\s+"
                           r"(?P<text>.+?)\s+(?:verändert|veraendert|geändert|geaendert)" + _END, re.I | re.S)),
]
_TRIM = re.compile(r"^[\s\"'„“”:,;–—-]+|[\s\"'„“”:,;–—-]+$")


def _one_line(text, limit: int = 300) -> str:
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    value = re.sub(r"^[#>\-*|`\s]+", "", value)
    return value[:limit].strip()


def parse_timeline_command(text: str) -> dict | None:
    """{"action": show|changes, "text": str} oder None. Feste Muster mit „mein/meine“, kein Modell."""
    if not isinstance(text, str) or not text.strip() or len(text) > 300:
        return None
    for action, pattern in _PATTERNS:
        match = pattern.search(text.strip())
        if match is None:
            continue
        value = _TRIM.sub("", match.groupdict().get("text") or "").strip()
        if action == "changes" and len(value) < 2:
            continue
        return {"action": action, "text": _one_line(value, 120)}
    return None


def _day(value) -> date | None:
    """Kalendertag aus ISO-Datum oder -Zeitstempel. Mit Zeitzone wird in Ortszeit umgerechnet (wie goal_agent)."""
    if not value:
        return None
    text = str(value)
    try:
        if len(text) > 10:
            stamp = datetime.fromisoformat(text)
            return (stamp.astimezone() if stamp.tzinfo else stamp).date()
        return date.fromisoformat(text)
    except ValueError:
        return None


def _german(day: date | None) -> str:
    return day.strftime("%d.%m.%Y") if day else ""


def _value(value):
    """Feldwert für den Vergleich: Text oder Liste von Texten."""
    if value is None:
        return ""
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, dict):
                item = item.get("text") or item.get("title") or json.dumps(item, ensure_ascii=False, sort_keys=True)
            text = _one_line(item, 400)
            if text:
                out.append(text)
        return out
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return _one_line(value, 2000)


def _hash(fields: dict) -> str:
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def snapshot(kind: str, item: dict) -> dict | None:
    """{"id", "title", "bereich", "fields"} — nur die Inhalte, die als Stand zählen (43.2). Häkchen nicht."""
    if not isinstance(item, dict):
        return None
    if kind == "ziel":
        if (item.get("context") or "personal") != "personal":
            return None            # Ziele der Arbeit gehören nicht in die persönliche Zeitleiste
        fields = {key: _value(item.get(key)) for key in GOAL_FIELDS}
        fields["milestones"] = _value([m.get("title", "") for m in item.get("milestones") or [] if isinstance(m, dict)])
        return {"id": str(item.get("id") or item.get("slug") or ""), "title": fields["title"], "bereich": "",
                "fields": fields}
    if kind == "entscheidung":
        meta, body = item.get("meta") or {}, str(item.get("body") or "")
        fields = {"status": _value(meta.get("status")), "wahl": _value(meta.get("wahl"))}
        for heading, content in _SECTION_RE.findall(body):
            lines = [_one_line(line, 400) for line in content.splitlines()]
            fields[_one_line(heading, 80)] = [line for line in lines if line]
        title = " ".join(fields.get("Fragestellung") or []) or str(meta.get("id") or "")
        return {"id": str(meta.get("id") or ""), "title": _one_line(title, 200), "bereich": str(meta.get("bereich") or ""),
                "fields": fields}
    if kind == "lernen":
        profile = item.get("profile") or {}
        fields = {"title": _value(item.get("title")), "time": _value(profile.get("time"))}
        for key in ("topics", "known", "forms", "questions"):
            fields[key] = _value(profile.get(key) or [])
        fields["plan"] = _value([s.get("text", "") for s in item.get("plan") or [] if isinstance(s, dict)])
        return {"id": str(item.get("id") or ""), "title": fields["title"], "bereich": str(item.get("bereich") or ""),
                "fields": fields}
    return None


def compare_fields(old: dict, new: dict) -> list[dict]:
    """Was sich zwischen zwei Ständen geändert hat. Listen: entfernt/neu, Text: alt → neu."""
    changes = []
    for key in list(old) + [k for k in new if k not in old]:
        a, b = old.get(key, ""), new.get(key, "")
        if a == b:
            continue
        entry = {"field": key, "label": FIELD_LABELS.get(key, key)}
        if isinstance(a, list) or isinstance(b, list):
            a = a if isinstance(a, list) else ([a] if a else [])
            b = b if isinstance(b, list) else ([b] if b else [])
            entry.update(removed=[x for x in a if x not in b], added=[x for x in b if x not in a])
            if not entry["removed"] and not entry["added"]:
                entry["reordered"] = True
        else:
            entry.update(old=a, new=b)
        changes.append(entry)
    return changes


# ----------------------------------------------------------------------
# Szenario (43.3) — reine Rechnung, kein Modell, kein Schreiben ins Ziel
# ----------------------------------------------------------------------
def _number(value, low: float, high: float) -> float | None:
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return number if low <= number <= high and math.isfinite(number) else None


def scenario(goal: dict, inputs: dict, today: date | None = None) -> dict:
    """Termine je offenem Teilziel aus den Annahmen des Nutzers. Ohne Aufwand und Wochenzeit: kein Ergebnis."""
    inputs = inputs if isinstance(inputs, dict) else {}
    today = today or date.today()
    if goal.get("kind") == "routine":
        return {"ok": False, "message": "Für Routinen gibt es kein Szenario — sie wiederholen sich ohne Ende."}
    hours = _number(inputs.get("hours_per_item"), 0.25, 500)
    weekly = _number(inputs.get("hours_per_week"), 0.5, 100)
    if hours is None or weekly is None:
        return {"ok": False, "message": NO_ASSUMPTIONS}
    scope = _number(inputs.get("scope_percent") if inputs.get("scope_percent") not in (None, "") else 100, 10, 300)
    if scope is None:
        return {"ok": False, "message": "Umfang zwischen 10 und 300 Prozent."}
    start = _day(inputs.get("start")) if inputs.get("start") else today
    if start is None:
        return {"ok": False, "message": "Das Startdatum ist kein gültiges Datum."}
    milestones = [m for m in goal.get("milestones") or [] if isinstance(m, dict) and m.get("id")]
    by_id = {m["id"]: m for m in milestones}
    open_items = [m for m in milestones if not m.get("done")]
    if not open_items:
        return {"ok": False, "message": "Alle Teilziele sind abgehakt — es gibt nichts zu rechnen."}
    open_ids = {m["id"] for m in open_items}
    drop, first = str(inputs.get("drop") or ""), str(inputs.get("first") or "")
    for value in (drop, first):
        if value and value not in open_ids:
            return {"ok": False, "message": "Wegfallen oder vorziehen geht nur bei einem offenen Teilziel."}
    if drop and drop == first:
        return {"ok": False, "message": "Ein Teilziel kann nicht zugleich wegfallen und vorgezogen werden."}

    blocked = {drop} if drop else set()
    grew = bool(drop)
    while grew:            # alles, was (auch über Umwege) auf das wegfallende Teilziel wartet
        grew = False
        for m in open_items:
            if m["id"] not in blocked and m.get("after") in blocked:
                blocked.add(m["id"])
                grew = True
    if first and first in blocked:
        return {"ok": False, "message": "Dieses Teilziel wartet auf das wegfallende — vorziehen geht dann nicht."}
    plan = [m for m in open_items if m["id"] not in blocked]
    ordered, waiting = [], list(plan)
    planned = {m["id"] for m in plan}
    while waiting:         # Reihenfolge des Ziels, aber nie vor der eigenen Voraussetzung (Kreise verbietet goal_agent)
        pick = next((m for m in waiting if m.get("after") not in planned or m.get("after") in {o["id"] for o in ordered}),
                    waiting[0])
        ordered.append(pick)
        waiting.remove(pick)
    moved = []
    if first:
        chain, current = [], by_id[first]
        while current is not None and current["id"] in planned and current["id"] not in chain:
            chain.append(current["id"])
            current = by_id.get(current.get("after"))
        moved = [by_id[i]["title"] for i in reversed(chain)]
        ordered = [by_id[i] for i in reversed(chain)] + [m for m in ordered if m["id"] not in chain]

    effective = hours * scope / 100
    items, total = [], 0.0
    for m in ordered:
        total += effective
        finish = start + timedelta(days=math.ceil(total / weekly * 7))
        due = _day(m.get("due"))
        items.append({"id": m["id"], "title": m.get("title", ""), "finish": finish.isoformat(),
                      "due": due.isoformat() if due else "", "buffer_days": (due - finish).days if due else None})
    end = _day(items[-1]["finish"]) if items else None
    goal_due = _day(goal.get("due"))
    assumptions = [f"Aufwand je Teilziel: {_fmt(hours)} Stunden (deine Annahme)",
                   f"Zeit pro Woche: {_fmt(weekly)} Stunden (deine Annahme)",
                   f"Umfang: {_fmt(scope)} % (Aufwand je Teilziel dadurch {_fmt(effective)} Stunden)",
                   f"Start: {_german(start)}" + (" (heute, Standard)" if not inputs.get("start") else ""),
                   "Alle Teilziele gleich aufwendig, eins nach dem anderen, keine Pausen"]
    if drop:
        assumptions.append(f"Fällt weg: {by_id[drop].get('title', '')}")
    if moved:
        assumptions.append("Vorgezogen: " + " → ".join(moved))
    links = sum(1 for m in open_items if m.get("after"))
    data = [f"Ziel „{goal.get('title', '')}“: {len(open_items)} offene von {len(milestones)} Teilzielen",
            f"Fristen: {sum(1 for m in open_items if m.get('due'))} Teilziele" + (
                f", Ziel bis {_german(goal_due)}" if goal_due else ", für das Ziel keine"),
            f"Wartet-auf-Beziehungen: {links}", "Gelesen aus Ziele/…/meta.json, nichts daran geändert"]
    return {"ok": True, "items": items, "end": end.isoformat() if end else "",
            "goal_due": goal_due.isoformat() if goal_due else "",
            "buffer_days": (goal_due - end).days if goal_due and end else None,
            "blocked": [by_id[i].get("title", "") for i in sorted(blocked, key=lambda i: open_items.index(by_id[i]))],
            "possible": [m.get("title", "") for m in ordered], "moved": moved,
            "assumptions": assumptions, "data": data, "note": SCENARIO_NOTE}


def compare_scenarios(a: dict, b: dict) -> dict:
    """Wie sich B von A unterscheidet: Ende und Termine je Teilziel in Tagen (positiv = B später)."""
    if not (a.get("ok") and b.get("ok")):
        return {}
    a_items = {i["id"]: i for i in a["items"]}
    rows = []
    for item in b["items"]:
        other = a_items.get(item["id"])
        diff = (_day(item["finish"]) - _day(other["finish"])).days if other else None
        if other is None or diff:
            rows.append({"title": item["title"], "a": other["finish"] if other else "", "b": item["finish"], "diff": diff})
    for item_id, item in a_items.items():
        if item_id not in {i["id"] for i in b["items"]}:
            rows.append({"title": item["title"], "a": item["finish"], "b": "", "diff": None})
    end_a, end_b = _day(a.get("end")), _day(b.get("end"))
    return {"end_diff": (end_b - end_a).days if end_a and end_b else None, "rows": rows}


def _fmt(number: float) -> str:
    return f"{number:g}".replace(".", ",")


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# ----------------------------------------------------------------------
# Dienst
# ----------------------------------------------------------------------
class PersonalTimeline:
    def __init__(self, settings: dict, memory_service, goals=None, decisions=None, learning=None, context_fn=None):
        self.enabled = bool(cfg_get(settings, "personal_timeline.enabled", True))
        self.versions_enabled = bool(cfg_get(settings, "personal_timeline.versions_enabled", True))
        self.scenarios_enabled = bool(cfg_get(settings, "personal_timeline.scenarios_enabled", True))
        self.memory = memory_service
        self.goals = goals
        self.decisions = decisions
        self.learning = learning
        self.context_fn = context_fn or (lambda: "personal")
        self._lock = threading.RLock()

    # --- Ablage ---------------------------------------------------------
    def _root(self, create: bool = False) -> Path | None:
        vault = getattr(self.memory, "vault_path", None)
        if vault is None:
            return None
        root = Path(vault) / FOLDER
        if create:
            root.mkdir(parents=True, exist_ok=True)
        return root if root.is_dir() else None

    def _meta(self) -> dict:
        root = self._root()
        meta = {}
        if root is not None:
            try:
                meta = json.loads((root / "meta.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                meta = {}
        meta = meta if isinstance(meta, dict) else {}
        sources = meta.get("sources") if isinstance(meta.get("sources"), dict) else {}
        meta["sources"] = {key: bool(sources.get(key)) for key in SOURCES}
        meta["hidden"] = [k for k in meta.get("hidden") or [] if isinstance(k, str)][:MAX_HIDDEN]
        meta["events"] = [e for e in meta.get("events") or [] if isinstance(e, dict) and e.get("id")][:MAX_OWN]
        meta["scenarios"] = meta.get("scenarios", True) is not False
        inputs = meta.get("scenario_inputs")
        meta["scenario_inputs"] = inputs if isinstance(inputs, dict) else {}
        return meta

    def _save_meta(self, meta: dict) -> None:
        root = self._root(create=True)
        _atomic_write(root / "meta.json", json.dumps(meta, ensure_ascii=False, indent=2))
        _atomic_write(root / "ereignisse.md", self._render_events(meta))

    def _render_events(self, meta: dict) -> str:
        out = ["# Zeitleiste — eigene Ereignisse", "",
               "> Zeitleiste (Zieldatei 43, PROTOTYP). Trinity erzeugt diese Datei aus `meta.json` neu — ändern über "
               "das Panel „Zeitleiste“.", ""]
        events = sorted(meta["events"], key=lambda e: e.get("date", ""), reverse=True)
        for event in events:
            area = self._area_label(event.get("bereich", ""))
            out.append(f"- {_german(_day(event.get('date')))} — {event.get('text', '')}" + (f" ({area})" if area else ""))
        if not events:
            out.append("Noch keine eigenen Ereignisse.")
        return "\n".join(out) + "\n"

    def _area(self) -> str:
        return str(getattr(self.memory, "area", "") or "")

    def _visible_areas(self) -> set[str]:
        fn = getattr(self.memory, "_recall_areas", None)
        areas = fn() if callable(fn) else None
        return {""} | set(areas or ())

    def _area_label(self, area: str) -> str:
        return personal_areas.label_of(getattr(self.memory, "areas", None) or [], area) if area else ""

    def _guard(self) -> str | None:
        if not self.enabled:
            return OFF_REPLY
        if self.context_fn() != "personal":
            return WORK_REPLY
        if getattr(self.memory, "vault_path", None) is None:
            return NO_VAULT_REPLY
        return None

    # --- Quellen lesen (nur lesend, nie zurückgeschrieben) ------------
    def _goal_items(self, include_archive: bool = True) -> list[dict]:
        agent = self.goals
        if agent is None:
            return []
        try:
            items = list(agent.visible_goals())
            if include_archive and hasattr(agent, "archived_goals"):
                items += [dict(g, archived=True) for g in agent.archived_goals()]
        except Exception as exc:  # noqa: BLE001 — eine kaputte Quelle darf die Zeitleiste nicht sperren
            logger.debug("Ziele für die Zeitleiste nicht lesbar: %s", exc)
            return []
        return [g for g in items if (g.get("context") or "personal") == "personal"]

    def _decision_items(self) -> list[dict]:
        try:
            return list(self.decisions.records()) if self.decisions is not None else []
        except Exception as exc:  # noqa: BLE001
            logger.debug("Entscheidungs-Akten für die Zeitleiste nicht lesbar: %s", exc)
            return []

    def _learning_items(self) -> list[dict]:
        try:
            return list(self.learning.goals()) if self.learning is not None else []
        except Exception as exc:  # noqa: BLE001
            logger.debug("Lernziele für die Zeitleiste nicht lesbar: %s", exc)
            return []

    def _items(self, kind: str) -> list[dict]:
        return {"ziel": self._goal_items, "entscheidung": self._decision_items, "lernen": self._learning_items}[kind]()

    # --- Zeitleiste (43.1) ----------------------------------------------
    def events(self, meta: dict | None = None) -> list[dict]:
        """Alle Ereignisse aus freigegebenen Quellen, neueste zuerst — ausgeblendete inklusive (Feld hidden)."""
        meta = meta or self._meta()
        sources, out = meta["sources"], []

        def add(key, day, source, label, text):
            if day is not None:
                out.append({"key": key, "date": day.isoformat(), "source": source, "label": label,
                            "text": _one_line(text, 300)})

        if sources["goals"]:
            for goal in self._goal_items():
                gid, title = str(goal.get("id") or goal.get("slug")), goal.get("title", "")
                kind = {"projekt": "Projekt", "routine": "Routine"}.get(goal.get("kind"), "Ziel")
                add(f"ziel:{gid}:angelegt", _day(goal.get("created_at")), "goals", f"{kind} angelegt", title)
                for m in goal.get("milestones") or []:
                    if m.get("done"):
                        add(f"ziel:{gid}:m:{m.get('id')}", _day(m.get("done_at")), "goals", "Teilziel erreicht",
                            f"{title}: {m.get('title', '')}")
                add(f"ziel:{gid}:erreicht", _day(goal.get("achieved_at")), "goals", f"{kind} erreicht", title)
                for entry in goal.get("log") or []:
                    text = str(entry.get("text", ""))
                    if text.startswith("Archiviert"):
                        add(f"ziel:{gid}:log:{entry.get('at')}", _day(entry.get("at")), "goals", f"{kind} archiviert",
                            title)
                    elif ("Status:" in text and "→ erreicht" not in text) or "Priorität:" in text:
                        parts = [p for p in text.split("; ") if p.startswith(("Status:", "Priorität:"))]
                        add(f"ziel:{gid}:log:{entry.get('at')}", _day(entry.get("at")), "goals", f"{kind} geändert",
                            f"{title}: " + "; ".join(parts))
        if sources["decisions"]:
            for record in self._decision_items():
                meta_r, rid, question = record.get("meta") or {}, record.get("meta", {}).get("id"), record.get("question")
                add(f"entscheidung:{rid}:angelegt", _day(meta_r.get("erstellt")), "decisions", "Entscheidung angelegt",
                    question)
                if meta_r.get("wahl"):
                    add(f"entscheidung:{rid}:entschieden", _day(meta_r.get("entschieden")), "decisions", "Entschieden",
                        f"{question}: {meta_r.get('wahl')}")
                add(f"entscheidung:{rid}:ergebnis", _day(meta_r.get("ergebnis_am")), "decisions", "Ergebnis notiert",
                    question)
        if sources["learning"]:
            for goal in self._learning_items():
                lid, title = goal.get("id"), goal.get("title", "")
                add(f"lernen:{lid}:angelegt", _day(goal.get("created")), "learning", "Lernziel angelegt", title)
                for step in goal.get("plan") or []:
                    if step.get("done"):
                        add(f"lernen:{lid}:s:{step.get('id')}", _day(step.get("done_on")), "learning",
                            "Lernabschnitt abgeschlossen", f"{title}: {step.get('text', '')}")
        visible = self._visible_areas()
        for event in meta["events"]:
            if event.get("bereich", "") in visible:
                add(f"eigen:{event['id']}", _day(event.get("date")), "own", "Eigenes Ereignis", event.get("text", ""))
        for item in self._version_items():
            if not sources.get(KIND_SOURCE[item["kind"]]):
                continue
            versions = item["versions"]
            for n in range(1, len(versions)):
                labels = [c["label"] for c in compare_fields(versions[n - 1]["fields"], versions[n]["fields"])]
                if labels:
                    add(f"version:{item['key']}:{n}", _day(versions[n].get("at")), item["source"],
                        f"{KIND_LABELS[item['kind']]} geändert", f"{item['title']} ({', '.join(labels[:4])})")
        hidden = set(meta["hidden"])
        out.sort(key=lambda e: e["key"])
        out.sort(key=lambda e: e["date"], reverse=True)
        for event in out:
            event["hidden"] = event["key"] in hidden
        return out

    # --- Versionen (43.2) -----------------------------------------------
    def _versions_dir(self, create: bool = False) -> Path | None:
        root = self._root(create=create)
        if root is None:
            return None
        folder = root / VERSIONS_DIR
        if create:
            folder.mkdir(exist_ok=True)
        return folder if folder.is_dir() else None

    def record(self, kind: str, item: dict, previous: dict | None = None, how: str = "gespeichert") -> bool:
        """Stand festhalten (Haken der Dienste, nach jedem Speichern). previous = Stand auf der Platte davor.

        Nur für freigegebene Quellen. Nie eine Ausnahme nach außen: ein Fehler hier darf kein Speichern verhindern.
        """
        try:
            if not (self.enabled and self.versions_enabled) or kind not in KIND_SOURCE:
                return False
            snap = snapshot(kind, item)
            if snap is None or not _ID_RE.fullmatch(snap["id"]):
                return False
            with self._lock:
                if not self._meta()["sources"][KIND_SOURCE[kind]]:
                    return False
                folder = self._versions_dir(create=True)
                path = folder / f"{kind}-{snap['id']}.json"
                data = self._read_versions(path) or {"kind": kind, "id": snap["id"], "versions": []}
                versions, changed = data["versions"], False
                prev = snapshot(kind, previous) if isinstance(previous, dict) else None
                now = datetime.now().replace(microsecond=0).isoformat()
                if prev is not None and (not versions or _hash(prev["fields"]) != _hash(versions[-1]["fields"])) \
                        and _hash(prev["fields"]) != _hash(snap["fields"]):
                    versions.append({"at": now, "how": "erkannt", "fields": prev["fields"]})
                    changed = True
                if not versions or _hash(snap["fields"]) != _hash(versions[-1]["fields"]):
                    versions.append({"at": now, "how": how, "fields": snap["fields"]})
                    changed = True
                if not changed:
                    return False
                # shortcut: keine Obergrenze je Eintrag (43.2: nichts still verwerfen); bei sehr vielen Ständen wächst
                # die Datei — dann Verdichten mit Rückfrage bauen.
                data.update(title=snap["title"], bereich=snap["bereich"])
                _atomic_write(path, json.dumps(data, ensure_ascii=False, indent=1))
                return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Version konnte nicht festgehalten werden: %s", exc)
            return False

    def observe_all(self) -> int:
        """Änderungen aus Obsidian bemerken: aktuellen Stand jeder freigegebenen Quelle mit dem letzten vergleichen."""
        if not (self.enabled and self.versions_enabled) or self._guard():
            return 0
        sources = self._meta()["sources"]
        found = 0
        for kind, source in KIND_SOURCE.items():
            if not sources[source]:
                continue
            items = self._items(kind)        # außerhalb der eigenen Sperre: die Dienste sperren selbst
            for item in items:
                found += self.record(kind, item, how="erkannt")
        return found

    @staticmethod
    def _read_versions(path: Path) -> dict | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("versions"), list):
            return None
        data["versions"] = [v for v in data["versions"] if isinstance(v, dict) and isinstance(v.get("fields"), dict)]
        return data

    def _version_items(self) -> list[dict]:
        folder = self._versions_dir()
        if folder is None:
            return []
        visible, out = self._visible_areas(), []
        for path in sorted(folder.glob("*.json")):
            if not _VKEY_RE.fullmatch(path.stem):
                continue
            data = self._read_versions(path)
            if data is None or data.get("kind") not in KIND_SOURCE or str(data.get("bereich") or "") not in visible:
                continue
            out.append({"key": path.stem, "kind": data["kind"], "id": str(data.get("id", "")),
                        "title": str(data.get("title") or ""), "source": KIND_SOURCE[data["kind"]],
                        "versions": data["versions"]})
        return out

    def versions(self, meta: dict | None = None) -> list[dict]:
        """Für das Panel: jeder Eintrag mit seinen Ständen (ohne Feldinhalte) und ob das Original noch da ist."""
        meta = meta or self._meta()
        present = {}
        out = []
        for item in self._version_items():
            if item["kind"] not in present:
                present[item["kind"]] = {snapshot(item["kind"], i)["id"] for i in self._items(item["kind"])
                                         if snapshot(item["kind"], i) is not None}
            gone = item["id"] not in present[item["kind"]]
            out.append({"key": item["key"], "kind": item["kind"], "kind_label": KIND_LABELS[item["kind"]],
                        "title": item["title"], "gone": gone, "gone_label": GONE if gone else "",
                        "source_on": meta["sources"][item["source"]],
                        "versions": [{"n": n, "at": v.get("at", ""), "how": v.get("how", "")}
                                     for n, v in enumerate(item["versions"])]})
        out.sort(key=lambda i: i["versions"][-1]["at"] if i["versions"] else "", reverse=True)
        return out

    def compare(self, key, a=None, b=None) -> dict:
        refusal = self._guard()
        if refusal:
            return {"ok": False, "message": refusal}
        if not isinstance(key, str) or not _VKEY_RE.fullmatch(key):
            return {"ok": False, "message": "Ungültige Anfrage."}
        item = next((i for i in self._version_items() if i["key"] == key), None)
        if item is None or len(item["versions"]) < 1:
            return {"ok": False, "message": "Zu diesem Eintrag gibt es keine Versionen."}
        last = len(item["versions"]) - 1
        try:
            a = 0 if a in (None, "") else int(a)
            b = last if b in (None, "") else int(b)
        except (TypeError, ValueError):
            return {"ok": False, "message": "Ungültige Version."}
        if not (0 <= a <= last and 0 <= b <= last):
            return {"ok": False, "message": "Diese Version gibt es nicht."}
        va, vb = item["versions"][a], item["versions"][b]
        return {"ok": True, "key": key, "title": item["title"], "kind_label": KIND_LABELS[item["kind"]],
                "a": {"n": a, "at": va.get("at", ""), "how": va.get("how", "")},
                "b": {"n": b, "at": vb.get("at", ""), "how": vb.get("how", "")},
                "changes": compare_fields(va["fields"], vb["fields"])}

    # --- Panel ------------------------------------------------------------
    def info(self, today: date | None = None) -> dict:
        refusal = self._guard()
        base = {"enabled": self.enabled, "versions_enabled": self.versions_enabled,
                "scenarios_enabled": self.scenarios_enabled, "source_labels": SOURCES, "scenario_note": SCENARIO_NOTE}
        if refusal:
            return {**base, "blocked": refusal, "events": [], "hidden": [], "versions": [], "scenario_goals": []}
        meta = self._meta()
        if any(meta["sources"].values()):
            self.observe_all()
        events = self.events(meta)
        shown = [e for e in events if not e["hidden"]]
        scenario_goals = []
        if self.scenarios_enabled and meta["scenarios"] and meta["sources"]["goals"]:
            for goal in self._goal_items(include_archive=False):
                gid = str(goal.get("id") or goal.get("slug"))
                if goal.get("status") not in ("planned", "active", "paused") or goal.get("kind") == "routine":
                    continue
                if not any(not m.get("done") for m in goal.get("milestones") or []):
                    continue
                scenario_goals.append({
                    "id": gid, "title": goal.get("title", ""), "due": goal.get("due") or "",
                    "milestones": [{"id": m.get("id"), "title": m.get("title", ""), "done": bool(m.get("done")),
                                    "after": m.get("after") or "", "due": m.get("due") or ""}
                                   for m in goal.get("milestones") or []],
                    "inputs": meta["scenario_inputs"].get(gid) or {}})
        return {**base, "blocked": "", "sources": meta["sources"], "scenarios": meta["scenarios"],
                "note": "" if any(meta["sources"].values()) else NO_SOURCE_NOTE,
                "events": shown[:MAX_EVENTS], "more": max(0, len(shown) - MAX_EVENTS),
                "hidden": [e for e in events if e["hidden"]][:MAX_EVENTS],
                "own": sorted(({"id": e["id"], "date": e.get("date", ""), "text": e.get("text", "")}
                               for e in meta["events"] if e.get("bereich", "") in self._visible_areas()),
                              key=lambda e: e["date"], reverse=True),
                "versions": self.versions(meta) if self.versions_enabled else [],
                "scenario_goals": scenario_goals, "today": (today or date.today()).isoformat()}

    def apply(self, data: dict, today: date | None = None) -> dict:
        if not isinstance(data, dict):
            return {"ok": False, "message": "Ungültige Anfrage."}
        refusal = self._guard()
        if refusal:
            return {"ok": False, "message": refusal}
        action = data.get("action")
        with self._lock:
            meta = self._meta()
            if action == "sources":
                given = data.get("sources") if isinstance(data.get("sources"), dict) else {}
                meta["sources"] = {key: bool(given.get(key, meta["sources"][key])) for key in SOURCES}
                on = [SOURCES[k] for k, v in meta["sources"].items() if v]
                message = ("Freigegeben: " + ", ".join(on) + ".") if on else "Keine Quelle freigegeben."
            elif action == "add_event":
                day = _day(data.get("date"))
                text = _one_line(data.get("text"), 200)
                if day is None or len(text) < 2:
                    return {"ok": False, "message": "Datum und Text fehlen."}
                if len(meta["events"]) >= MAX_OWN:
                    return {"ok": False, "message": f"Höchstens {MAX_OWN} eigene Ereignisse."}
                meta["events"].append({"id": uuid.uuid4().hex[:10], "date": day.isoformat(), "text": text,
                                       "bereich": self._area()})
                message = "Ereignis eingetragen."
            elif action == "remove_event":
                before = len(meta["events"])
                visible = self._visible_areas()
                meta["events"] = [e for e in meta["events"]
                                  if not (e["id"] == data.get("id") and e.get("bereich", "") in visible)]
                if len(meta["events"]) == before:
                    return {"ok": False, "message": "Dieses Ereignis gibt es hier nicht."}
                message = "Ereignis entfernt."
            elif action in ("hide", "unhide"):
                key = data.get("key")
                if not isinstance(key, str) or not key or len(key) > 300:
                    return {"ok": False, "message": "Ungültige Anfrage."}
                hidden = [k for k in meta["hidden"] if k != key]
                if action == "hide":
                    if len(hidden) >= MAX_HIDDEN:
                        return {"ok": False, "message": "Zu viele ausgeblendete Ereignisse."}
                    hidden.append(key)
                meta["hidden"] = hidden
                message = "Ausgeblendet." if action == "hide" else "Wieder eingeblendet."
            elif action == "delete_versions":
                key = data.get("key")
                if not isinstance(key, str) or not _VKEY_RE.fullmatch(key):
                    return {"ok": False, "message": "Ungültige Anfrage."}
                if next((i for i in self._version_items() if i["key"] == key), None) is None:
                    return {"ok": False, "message": "Zu diesem Eintrag gibt es keine Versionen."}
                try:
                    (self._versions_dir() / f"{key}.json").unlink()
                except OSError as exc:
                    logger.warning("Versionen nicht gelöscht: %s", exc)
                    return {"ok": False, "message": "Die Versionen ließen sich nicht löschen."}
                return {"ok": True, "message": "Versionen gelöscht. Das Original ist davon nicht betroffen."}
            elif action == "scenarios":
                meta["scenarios"] = bool(data.get("on"))
                if not meta["scenarios"]:
                    meta["scenario_inputs"] = {}
                message = "Szenarien an." if meta["scenarios"] else "Szenarien aus, gespeicherte Annahmen vergessen."
            elif action == "scenario_forget":
                meta["scenario_inputs"].pop(str(data.get("id")), None)
                message = "Annahmen vergessen."
            else:
                return {"ok": False, "message": "Unbekannte Aktion."}
            self._save_meta(meta)
        return {"ok": True, "message": message}

    def run_scenario(self, goal_id, a: dict | None, b: dict | None = None, today: date | None = None) -> dict:
        refusal = self._guard()
        if refusal:
            return {"ok": False, "message": refusal}
        meta = self._meta()
        if not (self.scenarios_enabled and meta["scenarios"]):
            return {"ok": False, "message": "Szenarien sind aus."}
        if not meta["sources"]["goals"]:
            return {"ok": False, "message": "Für ein Szenario gib zuerst die Quelle Ziele frei."}
        goal = next((g for g in self._goal_items(include_archive=False)
                     if str(g.get("id") or g.get("slug")) == str(goal_id)
                     and g.get("status") in ("planned", "active", "paused")), None)
        if goal is None:
            return {"ok": False, "message": "Dieses offene Ziel gibt es hier nicht."}
        result_a = scenario(goal, a or {}, today)
        result_b = scenario(goal, b, today) if isinstance(b, dict) and b else None
        if result_a.get("ok") or (result_b and result_b.get("ok")):
            keep = ("hours_per_item", "hours_per_week", "scope_percent", "start", "drop", "first")
            with self._lock:
                meta = self._meta()
                meta["scenario_inputs"][str(goal_id)] = {
                    "a": {k: str(v)[:20] for k, v in (a or {}).items() if k in keep},
                    "b": {k: str(v)[:20] for k, v in (b or {}).items() if k in keep} if result_b else {}}
                self._save_meta(meta)
        return {"ok": bool(result_a.get("ok")), "message": result_a.get("message", ""), "goal": goal.get("title", ""),
                "a": result_a, "b": result_b, "diff": compare_scenarios(result_a, result_b) if result_b else {},
                "note": SCENARIO_NOTE}

    # --- Chat -------------------------------------------------------------
    def handle_command(self, command: dict, today: date | None = None) -> dict:
        refusal = self._guard()
        if refusal:
            return _reply(refusal)
        meta = self._meta()
        if not any(meta["sources"].values()) and not meta["events"]:
            return _reply(NO_SOURCE_NOTE + " Freigeben kannst du sie im Panel „Zeitleiste“.")
        if command.get("action") == "changes":
            self.observe_all()
            wanted = str(command.get("text", "")).casefold()
            items = [i for i in self._version_items() if meta["sources"][i["source"]]]
            item = next((i for i in items if i["title"].casefold() == wanted), None) or next(
                (i for i in items if wanted and wanted in i["title"].casefold()), None)
            if item is None:
                return _reply("Dazu habe ich keine Versionen — nur freigegebene Quellen, und erst ab der Freigabe.")
            if len(item["versions"]) < 2:
                return _reply(f"„{item['title']}“ hat sich seit {_german(_day(item['versions'][0].get('at')))} nicht "
                              "verändert.")
            changes = compare_fields(item["versions"][0]["fields"], item["versions"][-1]["fields"])
            parts = []
            for change in changes[:6]:
                if "old" in change:
                    parts.append(f"{change['label']}: „{_one_line(change['old'], 80) or '—'}“ → "
                                 f"„{_one_line(change['new'], 80) or '—'}“")
                else:
                    parts.append(f"{change['label']}: {len(change['added'])} neu, {len(change['removed'])} entfernt")
            chat = (f"„{item['title']}“ seit {_german(_day(item['versions'][0].get('at')))}, "
                    f"{len(item['versions'])} Stände:\n- " + "\n- ".join(parts or ["nur die Reihenfolge"])
                    + "\nDen genauen Vergleich zeigt das Panel „Zeitleiste“.")
            return {"chat": chat, "speech": f"{item['title']} hat {len(item['versions'])} Stände. Die Änderungen "
                                            "stehen im Chat."}
        shown = [e for e in self.events(meta) if not e["hidden"]]
        if not shown:
            return _reply("In deiner Zeitleiste steht noch nichts.")
        lines = [f"- {_german(_day(e['date']))} — {e['label']}: {e['text']}" for e in shown[:8]]
        chat = f"Deine Zeitleiste ({len(shown)} Ereignisse, die neuesten):\n" + "\n".join(lines)
        return {"chat": chat, "speech": f"Deine Zeitleiste hat {len(shown)} Ereignisse. Die neuesten stehen im Chat."}


def _reply(text: str) -> dict:
    return {"chat": text, "speech": text}
