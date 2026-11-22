"""
Entscheidungs-Akte (Zieldatei 42, Trinity Personal, Schritt 7, 2026-11-21) — PROTOTYP.

Auf Befehl („Neue Entscheidung: Soll ich …?“) legt Trinity eine Akte in `Entscheidungen/` an, eine Markdown-Datei nach
dem Schema aus 42.2. Das lokale Modell (task_type decision, nur lokal) schreibt einen Entwurf: Optionen mit kurz- und
langfristigen Vor- und Nachteilen, dieselben Kriterien für alle Optionen, Annahmen, fehlende Informationen,
Abhängigkeiten, Unsicherheiten und Gegenargumente. Alles davon steht als EINSCHÄTZUNG (Trinity) da, nie als Fakt (8.1).

Feste Regeln:
- „Fakten und Quellen“ und „Rahmenbedingungen“ füllt nur der Nutzer, das Modell erfindet dort nichts.
- Gewichte gibt nur der Nutzer, ohne sie gilt „gleich gewichtet“ und das steht als Annahme da (42.3).
- Eine Tendenz ohne entscheidende Kriterien fällt weg (42.3: eine Empfehlung begründet ihre Kriterien).
- Die Wahl kommt NUR aus dem Satz des Nutzers („Meine Entscheidung ist: …“), nie aus der Modellausgabe.
- Ändert der Nutzer später Annahmen, Rahmenbedingungen oder Fakten in Obsidian, markiert Trinity die frühere
  Einschätzung als möglicherweise überholt (Prüfsumme `annahmen_hash`).
- Rückblick (42.4) stellt Entscheidung und Ergebnis nebeneinander, ohne Schlüsse über die Person.
- Keine Option heißt „objektiv richtig“, keine Rechts-, Steuer-, Finanz- oder medizinische Beratung (42.5).
- Nur im Kontext Personal. Die Akte gehört zum aktiven Lebensbereich (37), andere Bereiche sehen sie in Liste und
  Erinnerung nicht.

Grenzen: Das Modell sieht nur die Frage, keine Fakten und keine Sitzung (kein Gedächtnis-Inhalt im Entwurf). Monate
zählen als 30 Tage.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from backend.services import personal_areas
from backend.services.config import get as cfg_get
from backend.services.decisions import DecisionDraft, parse_decision, strip_think
from backend.services.memory_service import _slugify

logger = logging.getLogger("trinity.decision_record")

FOLDER = "Entscheidungen"
STATUS_LABELS = {"offen": "offen", "entschieden": "entschieden", "geprueft": "geprüft"}
REMIND_AGAIN = timedelta(days=7)
MAX_LIST = 50
META_KEYS = ("id", "status", "erstellt", "entschieden", "wahl", "pruefen_am", "bereich", "annahmen_hash", "erinnert",
             "ergebnis_am")
HASHED_SECTIONS = ("Rahmenbedingungen", "Fakten und Quellen", "Annahmen und fehlende Informationen")
TAG = "EINSCHÄTZUNG (Trinity):"
HEADER_NOTE = ("> Entscheidungs-Akte (Zieldatei 42, PROTOTYP). Trinity nennt keine Option objektiv richtig und gibt "
               "keine Rechts-, Steuer-, Finanz- oder medizinische Beratung. Abschnitte mit „EINSCHÄTZUNG (Trinity)“ "
               "sind Einschätzungen des lokalen Modells, keine Fakten. Ändern darfst du alles.")
EMPTY_USER = "Noch nichts. Trag es hier ein."
WORK_REPLY = "Entscheidungs-Akten gibt es nur im Kontext Personal."
OFF_REPLY = "Entscheidungs-Akten sind aus (decision_records.enabled)."
NO_VAULT_REPLY = "Ohne Vault kann ich keine Akte anlegen."
REVIEW_NOTE = "Ich stelle nur Entscheidung und Ergebnis nebeneinander. Schlüsse über dich ziehe ich daraus nicht."
ADVICE_NOTE = ("Bei rechtlichen, steuerlichen, finanziellen oder medizinischen Fragen ersetzt die Akte keine "
               "Fachberatung.")
_ADVICE_RE = re.compile(
    r"\b(?:recht\w*|anwalt\w*|gericht\w*|klage\w*|vertrag\w*|kündig\w*|steuer\w*|finanzamt|invest\w*|aktie\w*|"
    r"etf\w*|kredit\w*|darlehen|versicherung\w*|geld\s+anlegen|rente\w*|arzt\w*|ärzt\w*|medikament\w*|krank\w*|"
    r"therapie\w*|diagnose\w*|operation\w*|symptom\w*)\b", re.I)

SYSTEM_PROMPT = (
    "Du bereitest eine persönliche Entscheidung vor. Antworte nur mit JSON nach dem Schema. Regeln:\n"
    "- options: die realistischen Optionen (mindestens zwei, sonst die Frage plus „nicht tun“), je Option kurz- und "
    "langfristige Vor- und Nachteile und Kosten, Aufwand, Risiken.\n"
    "- criteria: dieselben Kriterien für alle Optionen. Keine Gewichte.\n"
    "- assumptions: was du annimmst. missing_info: was fehlt, um gut zu entscheiden.\n"
    "- counterarguments: die stärksten Gegenargumente zu deiner Tendenz.\n"
    "- leaning: deine Tendenz in einem Satz oder leer. deciding_criteria: die Kriterien, die für die Tendenz "
    "entscheiden.\n"
    "- Erfinde keine Fakten, Zahlen oder Quellen. Nenne keine Option objektiv richtig. Keine Rechts-, Steuer-, "
    "Finanz- oder medizinische Beratung.\n"
    "- Schreibe auf Deutsch, kurz, ein Punkt je Listeneintrag."
)

# ----------------------------------------------------------------------
# Erkennung im Chat — nur feste Befehle. „Soll ich X oder Y?“ bleibt ein Gespräch (task_type decision).
# ----------------------------------------------------------------------
_P = r"^\s*(?:hey\s+)?(?:trinity[\s,:!]*)?(?:bitte\s+)?"
_SEP = r"\s*[:\-–—]\s*"
_END = r"[\s.!?]*$"
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("create", re.compile(_P + r"(?:eine\s+)?neue\s+entscheidung" + _SEP + r"(?P<text>.+)$", re.I | re.S)),
    ("create", re.compile(_P + r"entscheidung\s+anlegen" + _SEP + r"(?P<text>.+)$", re.I | re.S)),
    ("create", re.compile(_P + r"entscheidungs-?akte(?:\s+anlegen)?" + _SEP + r"(?P<text>.+)$", re.I | re.S)),
    ("create", re.compile(_P + r"entscheidungs-?akte\s+(?:zu|für|fuer|über|ueber)(?:" + _SEP + r"|\s+)"
                          + r"(?P<text>.+)$", re.I | re.S)),
    ("create", re.compile(_P + r"(?:leg|lege)\s+(?:mir\s+)?(?:eine\s+)?entscheidungs-?akte\s+an" + _SEP
                          + r"(?P<text>.+)$", re.I | re.S)),
    ("decide", re.compile(_P + r"(?:ich\s+habe\s+)?entscheidung\s+getroffen" + _SEP + r"(?P<text>.+)$", re.I | re.S)),
    # „ist“ nur mit Trennzeichen: „Meine Entscheidung ist mir schwer gefallen“ ist keine Wahl
    ("decide", re.compile(_P + r"meine\s+entscheidung\s+(?:ist\s*[:,\-–—]|lautet\s*[:,\-–—]?)\s*(?P<text>.+)$",
                          re.I | re.S)),
    ("outcome", re.compile(_P + r"(?:ergebnis|rückblick|rueckblick)\s+(?:der|zur|zu\s+der)\s+entscheidung" + _SEP
                           + r"(?P<text>.+)$", re.I | re.S)),
    ("compare", re.compile(_P + r"vergleiche?\s+(?:meine|die)\s+entscheidungen(?:\s+mit\s+(?:den\s+)?"
                           r"ergebnissen)?" + _END, re.I)),
    ("compare", re.compile(_P + r"wie\s+sind\s+meine\s+entscheidungen\s+ausgegangen" + _END, re.I)),
    ("list", re.compile(_P + r"(?:zeig|zeige|liste|nenn|nenne)\s+(?:mir\s+)?(?:meine|alle)\s+"
                        r"entscheidung(?:en|s-?akten)" + _END, re.I)),
    ("list", re.compile(_P + r"welche\s+entscheidungen\s+(?:habe|hab)\s+ich(?:\s+(?:offen|getroffen|angelegt))?"
                        + _END, re.I)),
]
_REVIEW_RE = re.compile(
    r"[\s,;.]+(?:prüf\w*|pruef\w*|rückblick|rueckblick|review)\s+(?:am\s+(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\."
    r"\d{4})|in\s+(?P<n>\d{1,3})\s+(?P<unit>tag\w*|woche\w*|monat\w*))[\s.!]*$", re.I)
_TRIM = re.compile(r"^[\s\"'„“”:,;–—-]+|[\s\"'„“”:,;–—-]+$")
_NOT_A_CHOICE = {"gefallen", "getroffen", "klar", "fertig", "da"}


def _one_line(text, limit: int = 300) -> str:
    """Ein Eintrag bleibt eine Zeile: keine Überschrift, keine Liste, kein Front-Matter aus Modell- oder Nutzertext."""
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    value = re.sub(r"^[#>\-*|`\s]+", "", value)
    return value[:limit].strip()


def parse_decision_command(text: str) -> dict | None:
    """{"action": create|decide|outcome|list|compare, "text": str, "review": date|None} oder None."""
    if not isinstance(text, str) or not text.strip() or len(text) > 800:
        return None
    for action, pattern in _PATTERNS:
        match = pattern.search(text.strip())
        if match is None:
            continue
        value = _TRIM.sub("", (match.groupdict().get("text") or "")).strip()
        review = None
        if action == "decide":
            found = _REVIEW_RE.search(value)
            if found:
                review = _review_date(found)
                value = _TRIM.sub("", value[:found.start()]).strip()
        if action in ("create", "decide", "outcome") and len(value) < 2:
            continue
        return {"action": action, "text": _one_line(value), "review": review}
    return None


def _review_date(match: re.Match, today: date | None = None) -> date | None:
    today = today or date.today()
    if match.group("date"):
        raw = match.group("date")
        try:
            return date.fromisoformat(raw) if "-" in raw else datetime.strptime(raw, "%d.%m.%Y").date()
        except ValueError:
            return None
    n, unit = int(match.group("n")), match.group("unit").lower()
    days = n * (1 if unit.startswith("tag") else 7 if unit.startswith("woche") else 30)  # shortcut: Monat = 30 Tage
    return today + timedelta(days=days)


# ----------------------------------------------------------------------
# Datei: Front-Matter + Abschnitte
# ----------------------------------------------------------------------
def _split(text: str) -> tuple[dict, str]:
    meta: dict = {}
    if not text.startswith("---\n"):
        return meta, text
    end = text.find("\n---\n", 4)
    if end < 0:
        return meta, text
    for line in text[4:end].splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() in META_KEYS:
            meta[key.strip()] = value.strip()
    return meta, text[end + 5:]


def _join(meta: dict, body: str) -> str:
    head = "\n".join(f"{key}: {_one_line(meta.get(key, ''), 400)}" for key in META_KEYS)
    return f"---\n{head}\n---\n{body}"


def _section(body: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}[ \t]*\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    return match.group(1).strip() if match else ""


def _set_section(body: str, heading: str, content: str) -> str:
    pattern = re.compile(rf"(^## {re.escape(heading)}[ \t]*\n)(.*?)(?=^## |\Z)", re.M | re.S)
    if pattern.search(body):
        return pattern.sub(lambda m: m.group(1) + content.strip() + "\n\n", body, count=1)
    return body.rstrip() + f"\n\n## {heading}\n{content.strip()}\n"


def _assumption_hash(body: str) -> str:
    joined = "\n".join(re.sub(r"\s+", " ", _section(body, h)) for h in HASHED_SECTIONS)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _bullets(items, empty: str = "Keine genannt.") -> str:
    lines = [f"- {_one_line(i)}" for i in items or [] if _one_line(i)]
    return "\n".join(lines) if lines else empty


def render_body(question: str, draft: DecisionDraft | None) -> str:
    d = draft or DecisionDraft()
    tag = TAG + "\n" if draft is not None else ""
    none = "Das lokale Modell hat keinen Entwurf geliefert. Trag es hier ein." if draft is None else "Keine genannt."
    criteria = [_one_line(c) for c in d.criteria if _one_line(c)]
    options = []
    for o in d.options:
        options.append(
            f"### {_one_line(o.name, 160)}\n"
            f"- Kurzfristig dafür: {'; '.join(_one_line(x) for x in o.pros_short) or '—'}\n"
            f"- Kurzfristig dagegen: {'; '.join(_one_line(x) for x in o.cons_short) or '—'}\n"
            f"- Langfristig dafür: {'; '.join(_one_line(x) for x in o.pros_long) or '—'}\n"
            f"- Langfristig dagegen: {'; '.join(_one_line(x) for x in o.cons_long) or '—'}\n"
            f"- Kosten, Aufwand, Risiken: {'; '.join(_one_line(x) for x in o.costs_risks) or '—'}")
    leaning = _one_line(d.leaning)
    deciding = [_one_line(c) for c in d.deciding_criteria if _one_line(c)]
    if leaning and deciding:
        counter = _bullets(d.counterarguments, "Das Modell hat keine genannt. Das heißt nicht, dass es keine gibt.")
        assessment = (f"{TAG}\nTendenz: {leaning}\nEntscheidend dafür: {'; '.join(deciding)}\n\n"
                      f"Gegenargumente:\n{counter}")
    elif draft is not None:
        assessment = f"{TAG}\nKeine begründete Tendenz. Die Optionen stehen gleichwertig nebeneinander."
    else:
        assessment = none
    weights = ("\n\nGewichtung: keine von dir, alle Kriterien gleich gewichtet (Annahme). Schreib Gewichte dazu, "
               "wenn dir ein Kriterium wichtiger ist.") if criteria else ""
    return (
        f"# Entscheidung: {_one_line(question, 200)}\n\n{HEADER_NOTE}\n\n"
        f"## Fragestellung\n{_one_line(question, 800)}\n\n"
        f"## Gewünschtes Ergebnis\n{tag + _one_line(d.goal) if _one_line(d.goal) else EMPTY_USER}\n\n"
        f"## Rahmenbedingungen\n{EMPTY_USER} Trinity übernimmt hier nichts aus dem Gedächtnis.\n\n"
        f"## Optionen\n{tag}{_bullets([o.name for o in d.options], none)}\n\n"
        f"## Kriterien\n{tag}{_bullets(criteria, none)}{weights}\n\n"
        f"## Fakten und Quellen\n{EMPTY_USER} Trinity erfindet hier nichts.\n\n"
        f"## Annahmen und fehlende Informationen\n{tag}Annahmen:\n{_bullets(d.assumptions, none)}\n\n"
        f"Fehlende Informationen:\n{_bullets(d.missing_info, none)}\n\n"
        f"## Vor- und Nachteile\n{tag}{chr(10).join(options) if options else none}\n\n"
        f"## Abhängigkeiten und Nebenwirkungen\n{tag}{_bullets(d.dependencies, none)}\n\n"
        f"## Unsicherheiten und offene Fragen\n{tag}{_bullets(d.uncertainties, none)}\n\n"
        f"## Einschätzung\n{assessment}\n\n"
        f"## Deine Entscheidung\nNoch offen.\n\n"
        f"## Rückblick\nNoch kein Prüfdatum.\n"
    )


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# ----------------------------------------------------------------------
# Dienst
# ----------------------------------------------------------------------
class DecisionRecords:
    def __init__(self, settings: dict, memory_service, router, context_fn=None):
        self.enabled = bool(cfg_get(settings, "decision_records.enabled", True))
        try:
            self.review_days = max(1, int(cfg_get(settings, "decision_records.review_days", 90)))
        except (TypeError, ValueError):
            self.review_days = 90
        try:
            self.timeout = float(cfg_get(settings, "decision_records.llm_timeout_seconds", 120))
        except (TypeError, ValueError):
            self.timeout = 120.0
        self.memory = memory_service
        self.router = router
        self.context_fn = context_fn or (lambda: "personal")
        self._lock = threading.Lock()
        self.version_hook = None    # Zeitleiste (43.2), main.py setzt ihn

    def _version(self, meta: dict, body: str, previous: dict | None) -> None:
        if self.version_hook is None:
            return
        try:
            self.version_hook("entscheidung", {"meta": meta, "body": body}, previous)
        except Exception as exc:  # noqa: BLE001 — die Zeitleiste darf kein Speichern verhindern
            logger.debug("Version der Entscheidungs-Akte nicht festgehalten: %s", exc)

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
        """Allgemeine Akten immer, dazu der aktive Bereich samt den in ihn zusammengelegten (wie bei den Fakten, 37.4)."""
        fn = getattr(self.memory, "_recall_areas", None)
        areas = fn() if callable(fn) else None
        return {""} | set(areas or ())

    def records(self, visible_only: bool = True) -> list[dict]:
        root = self._root()
        if root is None:
            return []
        visible = self._visible_areas()
        found = []
        for path in sorted(root.glob("*.md"), reverse=True)[:MAX_LIST * 4]:
            try:
                meta, body = _split(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
            except OSError:
                continue
            if not meta.get("id"):
                continue           # eine vom Nutzer selbst angelegte Notiz, keine Akte
            if visible_only and meta.get("bereich", "") not in visible:
                continue
            question = _section(body, "Fragestellung") or meta["id"]
            stale = bool(meta.get("annahmen_hash")) and meta["annahmen_hash"] != _assumption_hash(body)
            found.append({"path": path, "meta": meta, "body": body, "question": _one_line(question, 200),
                          "stale": stale})
        found.sort(key=lambda r: r["meta"].get("erstellt", ""), reverse=True)
        return found[:MAX_LIST]

    def _guard(self) -> str | None:
        if not self.enabled:
            return OFF_REPLY
        if self.context_fn() != "personal":
            return WORK_REPLY
        return None

    # --- Befehle ------------------------------------------------------
    def handle_command(self, command: dict) -> dict:
        refusal = self._guard()
        if refusal:
            return _reply(refusal)
        action = command.get("action")
        if action == "create":
            return self.create(command.get("text", ""))
        if action == "decide":
            return self.decide(command.get("text", ""), command.get("review"))
        if action == "outcome":
            return self.outcome(command.get("text", ""))
        if action == "compare":
            return self.compare()
        return self.list_text()

    def _draft(self, question: str) -> DecisionDraft | None:
        if self.router is None:
            return None
        try:
            result = self.router.ask(SYSTEM_PROMPT, [{"role": "user", "content": f"Entscheidung: {question}"}],
                                     task_type="decision", local_only=True, timeout_seconds=self.timeout,
                                     response_format=DecisionDraft.llm_json_schema())
        except Exception as exc:  # noqa: BLE001 — Regel 4: ohne Modell entsteht ein Gerüst
            logger.warning("Entwurf der Entscheidungs-Akte fehlgeschlagen: %s", type(exc).__name__)
            return None
        if not isinstance(result, dict) or result.get("source") == "fallback":
            return None
        return parse_decision(DecisionDraft, strip_think(str(result.get("text") or "")))

    def create(self, question: str) -> dict:
        question = _one_line(question, 800)
        if len(question) < 3:
            return _reply("Worum geht es? Sag zum Beispiel „Neue Entscheidung: Soll ich das Angebot annehmen?“.")
        if self._root(create=True) is None:
            return _reply(NO_VAULT_REPLY)
        draft = self._draft(question)       # außerhalb der Sperre: das Modell kann dauern
        body = render_body(question, draft)
        now = datetime.now().replace(microsecond=0)
        with self._lock:
            root = self._root(create=True)
            stem = f"{now.date().isoformat()}-{_slugify(question)[:48] or 'entscheidung'}"
            path, n = root / f"{stem}.md", 2
            while path.exists():
                path, n = root / f"{stem}-{n}.md", n + 1
            meta = {"id": path.stem, "status": "offen", "erstellt": now.isoformat(), "bereich": self._area(),
                    "annahmen_hash": _assumption_hash(body)}
            _atomic_write(path, _join(meta, body))
        self._version(meta, body, None)
        logger.info("Entscheidungs-Akte angelegt (%s, Entwurf: %s)", path.stem, draft is not None)
        rel = f"{FOLDER}/{path.name}"
        if draft is None:
            msg = (f"Akte angelegt: {rel}. Das lokale Modell hat keinen Entwurf geliefert, Optionen und Kriterien "
                   "sind leer. Trag sie in Obsidian ein oder leg die Akte später neu an.")
            speech = "Akte angelegt, aber ohne Entwurf. Das lokale Modell hat nicht geantwortet."
        else:
            leaning = draft.leaning if draft.leaning and draft.deciding_criteria else ""
            msg = (f"Akte angelegt: {rel}. {len(draft.options)} Optionen, {len(draft.criteria)} Kriterien, gleich "
                   "gewichtet (Annahme). ")
            msg += (f"Meine Tendenz ist eine Einschätzung, kein Urteil: {_one_line(leaning, 200)} Die Gegenargumente "
                    "stehen in der Akte. " if leaning else "Eine begründete Tendenz habe ich nicht. ")
            msg += "Fakten und Quellen trägst du selbst ein. Wenn du entschieden hast: „Meine Entscheidung ist: …“."
            speech = (f"Akte angelegt, mit {len(draft.options)} Optionen. Details stehen in Obsidian unter "
                      "Entscheidungen.")
        if _ADVICE_RE.search(question):
            msg += " " + ADVICE_NOTE
            speech += " " + ADVICE_NOTE
        return {"chat": msg, "speech": speech, "record": path.stem}

    def _latest(self, status: str) -> dict | None:
        return next((r for r in self.records() if r["meta"].get("status") == status), None)

    def decide(self, choice: str, review: date | None = None) -> dict:
        choice = _one_line(choice, 300)
        if not choice or choice.lower().strip(" .!") in _NOT_A_CHOICE:
            return _reply("Was hast du gewählt? Sag zum Beispiel „Meine Entscheidung ist: das Angebot annehmen“.")
        with self._lock:
            record = self._latest("offen")
            if record is None:
                return _reply("Ich habe keine offene Entscheidungs-Akte. Leg eine an mit „Neue Entscheidung: …“.")
            today = date.today()
            review = review or today + timedelta(days=self.review_days)
            meta, body = dict(record["meta"]), record["body"]
            meta.update({"status": "entschieden", "entschieden": datetime.now().replace(microsecond=0).isoformat(),
                         "wahl": choice, "pruefen_am": review.isoformat(), "erinnert": ""})
            body = _set_section(body, "Deine Entscheidung", f"{choice}\n\nEntschieden am {today.isoformat()}.")
            body = _set_section(body, "Rückblick", f"Prüfen am {review.isoformat()}. Noch kein beobachtetes Ergebnis.")
            _atomic_write(record["path"], _join(meta, body))
        self._version(meta, body, record)
        stale =" Achtung: Annahmen oder Fakten haben sich seit der Einschätzung geändert." if record["stale"] else ""
        msg = (f"Notiert für „{record['question']}“: {choice}. Rückblick am {review.strftime('%d.%m.%Y')}, ich "
               f"erinnere dich dann.{stale}")
        return {"chat": msg, "speech": msg, "record": record["meta"]["id"]}

    def outcome(self, text: str) -> dict:
        text = _one_line(text, 600)
        with self._lock:
            record = self._latest("entschieden")
            if record is None:
                return _reply("Ich habe keine getroffene Entscheidung ohne Rückblick. Erst „Meine Entscheidung ist: …“.")
            meta, body = dict(record["meta"]), record["body"]
            today = date.today().isoformat()
            meta.update({"status": "geprueft", "ergebnis_am": today})
            previous = _section(body, "Rückblick")
            planned = previous.split(".")[0] + "." if previous.startswith("Prüfen am") else ""
            body = _set_section(body, "Rückblick", f"{planned}\n\nBeobachtetes Ergebnis ({today}): {text}".strip())
            _atomic_write(record["path"], _join(meta, body))
        self._version(meta, body, record)
        msg = f"Ergebnis zu „{record['question']}“ notiert. {REVIEW_NOTE}"
        return {"chat": msg, "speech": msg, "record": record["meta"]["id"]}

    def list_text(self) -> dict:
        records = self.records()
        if not records:
            return _reply("Du hast noch keine Entscheidungs-Akten. Leg eine an mit „Neue Entscheidung: …“.")
        lines = []
        for r in records[:10]:
            m = r["meta"]
            line = f"„{r['question']}“ ({STATUS_LABELS.get(m.get('status'), m.get('status', '?'))}"
            if m.get("wahl"):
                line += f", gewählt: {_one_line(m['wahl'], 120)}"
            if m.get("status") == "entschieden" and m.get("pruefen_am"):
                line += f", Rückblick am {m['pruefen_am']}"
            line += ")"
            if r["stale"]:
                line += " — Einschätzung möglicherweise überholt, Annahmen geändert"
            lines.append(line)
        chat = f"{len(records)} Entscheidungs-Akte(n):\n" + "\n".join(f"- {line}" for line in lines)
        open_n = sum(1 for r in records if r["meta"].get("status") == "offen")
        speech = f"Du hast {len(records)} Entscheidungs-Akten, davon {open_n} offen. Die Liste steht im Chat."
        return {"chat": chat, "speech": speech}

    def compare(self) -> dict:
        done = [r for r in self.records() if r["meta"].get("status") == "geprueft"]
        if not done:
            return _reply("Zu keiner Entscheidung steht schon ein Ergebnis. " + REVIEW_NOTE)
        lines = []
        for r in done[:10]:
            found = re.search(r"Beobachtetes Ergebnis(?: \([^)]*\))?:\s*(.*)", _section(r["body"], "Rückblick"), re.S)
            result = found.group(1) if found else "nicht lesbar (in Obsidian geändert?)"
            lines.append(f"- „{r['question']}“: gewählt {_one_line(r['meta'].get('wahl'), 120)}; Ergebnis: "
                         f"{_one_line(result, 200)}" + (" (Annahmen seither geändert)" if r["stale"] else ""))
        chat = "\n".join(lines) + "\n\n" + REVIEW_NOTE
        return {"chat": chat, "speech": f"{len(done)} Entscheidungen mit Ergebnis stehen im Chat. {REVIEW_NOTE}"}

    # --- Erinnerung (ProactiveAgent, Art „entscheidung“) ------------------
    def due_notice(self, today: date | None = None) -> str | None:
        """Ein Satz zur ältesten fälligen Akte. Erinnert einmal, dann frühestens nach 7 Tagen wieder (`erinnert`).
        Nur im Kontext Personal; eine Akte aus einem anderen Bereich wird nur mit dem Bereichsnamen genannt."""
        if not self.enabled or self.context_fn() != "personal":
            return None
        today = today or date.today()
        with self._lock:
            for record in reversed(self.records(visible_only=False)):
                meta = dict(record["meta"])
                try:
                    due = meta.get("status") == "entschieden" and date.fromisoformat(meta.get("pruefen_am", "")) <= today
                    last = date.fromisoformat(meta["erinnert"]) if meta.get("erinnert") else None
                except ValueError:
                    continue
                if not due or (last is not None and today - last < REMIND_AGAIN):
                    continue
                meta["erinnert"] = today.isoformat()
                try:
                    _atomic_write(record["path"], _join(meta, record["body"]))
                except OSError as exc:  # Regel 4: lieber nicht erinnern als jede Minute
                    logger.debug("Erinnerung nicht vermerkt: %s", exc)
                    return None
                area = meta.get("bereich", "")
                if area in self._visible_areas():
                    return (f"Zu deiner Entscheidung „{record['question']}“ ist der Rückblick fällig. Wie ist es "
                            "ausgegangen? Sag „Ergebnis der Entscheidung: …“.")
                label = personal_areas.label_of(getattr(self.memory, "areas", []) or [], area)
                where = f"Im Bereich „{label}“" if label else "In einem anderen Lebensbereich"
                return f"{where} ist der Rückblick auf eine Entscheidung fällig."
        return None


def _reply(text: str) -> dict:
    return {"chat": text, "speech": text}
