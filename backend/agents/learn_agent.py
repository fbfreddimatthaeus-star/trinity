"""
LearnAgent — Trinity Learn Mode (Nutzer-Auftrag 2026-09-23, Aufgabe 4):
autonomes Skill-Lernen mit Zeitvorgabe.

    "Trinity, lerne alles über Quantencomputing — du hast 2 Stunden"
    "Trinity, recherchiere Investmentstrategien 2026, 30 Minuten"

Ablauf einer Session (läuft als asyncio-Task auf Trinitys Event-Loop, alles
Blockierende — LLM, HTTP, Dateien — in Worker-Threads, der Voice Loop/
WebSocket stockt nie):

  1. start_learning_session(): Session anlegen, /Skills/<slug>/session.md
     schreiben, Telegram "🎓 Lern-Session gestartet", SOFORT zurück ("Ich
     starte jetzt mit dem Lernen von ...").
  2. Lernplan: das Thema per LLM in 3-7 Unterthemen zerlegen (Anzahl nach Tiefe
     UND verfügbarer Zeit), Zeit pro Unterthema = Gesamtzeit / Anzahl * 0,8
     (20 % Puffer für die Synthese). Bewusste Abweichung vom Auftrag: die
     Zerlegung läuft schon im Hintergrund-Task statt VOR der Rückmeldung —
     sonst müsste der Nutzer auf einen LLM-Aufruf (kalt bis ~35 s) warten,
     bevor Trinity überhaupt "ich starte" sagt.
  3. _research_subtopic() je Unterthema, jeweils mit asyncio.wait_for() auf
     sein Zeitbudget: Quellen sammeln (WebResearchAgent-Browser, falls
     aktiviert, sonst direkte API-Suche über web_search_service.py — Wikipedia,
     Stack Overflow, arXiv; Perplexity, falls als Cloud-Provider aktiviert),
     dann EIN LLM-Aufruf für Qualitätsprüfung + Deduplizierung + Kernpunkte.
     Nicht verbrauchte Zeit wandert zum nächsten Unterthema weiter.
  4. _synthesize_knowledge(): Zusammenfassung, Schlüsselkonzepte, Karteikarten
     per LLM — reicht die Restzeit nicht, mechanisch aus den Kernpunkten.
  5. _save_skill_to_vault(): overview.md, details.md, sources.md, meta.json,
     flashcards.md unter /Skills/<slug>/.
  6. _notify_completion(): gesprochen (TTSService über TrinityCore), Telegram,
     HUD-Karte "🎓 Skill erworben".

Deadline-Regel (Auftrag: "Niemals die Deadline überschreiten"): jeder LLM-
Aufruf bekommt ModelRouter.ask(timeout_seconds=Restzeit) — ein hartes
Gesamtlimit über alle Fallback-Stufen — und wird zusätzlich per wait_for()
abgebrochen. Was bis zum Ablauf nicht fertig ist, wird gespeichert und in
meta.json als "incomplete" markiert.

Danach: get_available_skills() / activate_skill_context() liefern das Wissen
für den ModelRouter (_check_skill_context, "[SKILL-KONTEXT: ...]").

Nie eine Exception nach außen (Regel 4) — jede öffentliche Methode liefert
ein Ergebnis/eine ehrliche Meldung.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backend.services import policy_engine, self_optimize
from backend.services.data_gate import register_safe_system_prompt

# Feste, unpersönliche System-Prompts des Lern-Modus — dürfen durch die Datenschleuse hinaus (Linie S Phase 2).
_PLAN_SYSTEM = register_safe_system_prompt("Du planst eine kurze, zielgerichtete Recherche.")
_EXTRACT_SYSTEM = register_safe_system_prompt("Du wertest Recherche-Quellen sorgfältig und quellentreu aus.")
_SUMMARY_SYSTEM = register_safe_system_prompt("Du fasst Recherche-Ergebnisse präzise und lernfreundlich zusammen.")
from backend.services.config import get as cfg_get
from backend.services.memory_service import _slugify
from backend.services.task_manager import TaskCancelled
from backend.services.web_search_service import WebSearchService

logger = logging.getLogger("trinity.learn_agent")

SKILLS_DIR = "Skills"
# Gelöschte/überschriebene Skills landen hier statt endgültig weg zu sein —
# Obsidian blendet Punkt-Ordner aus, der Nutzer kann sie trotzdem zurückholen.
TRASH_DIR = ".trash"

DEPTHS: dict[str, dict] = {
    "shallow": {"label": "oberflächlich", "subtopics": (3, 3), "sources": 2, "chars": 3500},
    "standard": {"label": "standard", "subtopics": (3, 5), "sources": 3, "chars": 4500},
    "deep": {"label": "tief", "subtopics": (5, 7), "sources": 4, "chars": 5500},
    "very_deep": {"label": "sehr detailliert", "subtopics": (6, 7), "sources": 5, "chars": 6500},
}
_DEPTH_ALIASES = {
    "oberflächlich": "shallow", "oberflaechlich": "shallow", "shallow": "shallow",
    "standard": "standard", "normal": "standard",
    "tief": "deep", "deep": "deep",
    "sehr detailliert": "very_deep", "sehr_detailliert": "very_deep", "very_deep": "very_deep",
}

MIN_MINUTES = 1.0
DEFAULT_MINUTES = 30.0
MAX_MINUTES = 480.0
RESEARCH_SHARE = 0.8               # Auftrag: 20 % Puffer für die Synthese
MIN_SECONDS_PER_SUBTOPIC = 40      # darunter lohnt ein Unterthema (Suche + LLM) nicht
PLAN_SHARE, PLAN_MIN_SECONDS, PLAN_MAX_SECONDS = 0.12, 10.0, 45.0
SAVE_MARGIN_SECONDS = 6.0          # Schreiben + Benachrichtigen nach der Synthese
MIN_SUBTOPIC_SECONDS = 8.0         # weniger Restzeit -> restliche Unterthemen "incomplete"
MIN_LLM_SECONDS = 4.0              # kürzer lohnt kein LLM-Aufruf
MIN_SYNTHESIS_SECONDS = 12.0       # darunter: mechanische Synthese statt LLM
FULL_SYNTHESIS_SECONDS = 60.0      # ab so viel Restzeit: ~300 Wörter + 8 Karteikarten
MAX_EXTRACT_CHARS = 9000           # Quellen-Text pro Extraktions-Aufruf (~2500 Tokens)
ACTIVE_STATES = ("planning", "researching", "synthesizing", "saving")
FINISHED_SUBTOPIC_STATES = ("done", "incomplete", "failed")

# Zieldatei Anhang E.4: Lernauftrag mit erlaubten Quellen, Betriebsmodell und Ergebnisart.
SOURCE_KINDS: dict[str, str] = {
    "wikipedia": "Wikipedia",
    "fach": "Fachquellen (Stack Overflow, arXiv)",
    "web": "freie Websuche (DuckDuckGo, Browser)",
    "perplexity": "Perplexity (Cloud, nur wenn eingerichtet)",
}
MODES: dict[str, str] = {
    "settings": "wie eingestellt (Datenschleuse entscheidet)",
    "local": "nur lokal (keine Cloud-Modelle)",
}
RESULT_TYPES: dict[str, str] = {
    "summary": "Zusammenfassung",
    "plan": "Lernplan",
    "glossary": "Glossar",
    "exercises": "Übungen",
    "report": "Bericht",
}
# Recherche-Ergebnisse sind keine bestätigten Fakten (Zieldatei 8.1, E.4).
ASSESSMENT_LABEL = "Einschätzung"
_RESULT_INSTRUCTIONS = {
    "plan": "4–7 nummerierte Lernschritte in sinnvoller Reihenfolge, je ein Satz, was man dabei tut",
    "glossary": "8–12 Einträge im Format „- **Begriff**: kurze Erklärung“",
    "exercises": "4–6 nummerierte Übungsaufgaben ohne Lösungen, von leicht nach schwer",
    "report": "3–5 Absätze Fließtext: Ausgangslage, Kernbefunde, offene Punkte",
}


def normalize_sources(value) -> tuple[str, ...]:
    """Erlaubte Quellenarten; None = alle, unbekannte Einträge fallen weg (leer = abgelehnt)."""
    if value is None:
        return tuple(SOURCE_KINDS)
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple, set, frozenset)):
        return ()
    return tuple(k for k in SOURCE_KINDS if k in {str(v).strip().lower() for v in value})


def normalize_mode(value) -> str:
    return value if value in MODES else "settings"


def normalize_result_type(value) -> str:
    return value if value in RESULT_TYPES else "summary"

_STOPWORDS = {
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "eines", "und", "oder", "aber", "mit",
    "von", "für", "fuer", "über", "ueber", "auf", "aus", "bei", "nach", "wie", "was", "wer", "wo", "warum",
    "ist", "sind", "war", "wird", "werden", "hat", "haben", "kann", "kannst", "ich", "du", "mir", "mich",
    "dir", "dich", "mein", "dein", "sich", "nicht", "noch", "auch", "nur", "mal", "bitte", "trinity", "weißt",
    "weisst", "erkläre", "erklaer", "erklär", "sag", "sage", "zum", "zur", "im", "in", "an", "am", "es",
    "the", "and", "for", "what", "how", "why", "about", "you", "your", "with", "this", "that", "from",
    "alles", "etwas", "mehr", "einfach", "genau", "gerade", "heute", "jetzt", "doch", "denn", "dass",
}
_WORD_RE = re.compile(r"[a-zA-ZäöüÄÖÜß0-9][a-zA-ZäöüÄÖÜß0-9+#.\-]{2,}")


# ======================================================================
# Befehls-Erkennung (Orchestrator-Intent "learn", Deutsch + Englisch)
# ======================================================================
_NUMBER_WORDS = {
    "ein": 1, "eine": 1, "einer": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "fuenf": 5,
    "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "zwölf": 12, "zwoelf": 12,
    "fünfzehn": 15, "fuenfzehn": 15, "zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40,
    "fünfzig": 50, "fuenfzig": 50, "sechzig": 60, "neunzig": 90,
    "one": 1, "an": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10,
    "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90,
}
_NUM_ALT = r"\d+(?:[.,]\d+)?|" + "|".join(sorted((re.escape(w) for w in _NUMBER_WORDS), key=len, reverse=True))
_DURATION_PREFIX = (
    r"(?:(?:du\s+hast(?:\s+dafür|\s+dafuer)?|dafür\s+hast\s+du|dafuer\s+hast\s+du|innerhalb\s+von|in|für|fuer"
    r"|während|waehrend|within|for|you\s+have|take)\s+)?(?:(?:ca\.?|etwa|ungefähr|ungefaehr|about|maximal|max\.?)\s+)?"
)
_SPECIAL_DURATIONS = [
    (re.compile(_DURATION_PREFIX + r"\b(?:eine\s+)?dreiviertel\s*stunde\b", re.I), 45.0),
    (re.compile(_DURATION_PREFIX + r"\b(?:eine\s+)?viertel\s*stunde\b", re.I), 15.0),
    (re.compile(_DURATION_PREFIX + r"\b(?:anderthalb|eineinhalb)\s+stunden\b", re.I), 90.0),
    (re.compile(_DURATION_PREFIX + r"\b(?:eine\s+)?halbe\s+stunde\b", re.I), 30.0),
    (re.compile(_DURATION_PREFIX + r"\bhalf\s+an\s+hour\b", re.I), 30.0),
]
_DURATION_RE = re.compile(
    _DURATION_PREFIX
    + r"\b(?P<num>" + _NUM_ALT + r")\s*"
    + r"(?P<unit>stunden|stunde|std\.?|h|minuten|minute|min\.?|hours|hour|hrs|minutes|mins)(?![a-zäöüß])"
    + r"(?:\s+(?:zeit|lang|time))?",
    re.I,
)

_PREFIX = (
    r"^\s*(?:(?:hey|hi|hallo|ok(?:ay)?)\s+)?(?:trinity|jarvis)?\s*[,:!.]?\s*"
    r"(?:(?:bitte|please|jetzt|now|doch)\s+)*"
)
_START_PATTERNS = [
    # (Regex, braucht Zeitangabe?)
    (re.compile(_PREFIX + r"(?:lerne|lern)\s+(?!(?:ich|wir|du|er|sie|es|man|gerade|heute|morgen|gern|gerne)\b)(?P<topic>.+)$", re.I), False),
    (re.compile(r"\b(?:ich\s+)?(?:will|möchte|moechte|hätte\s+gerne?|haette\s+gerne?|wünsche\s+mir|wuensche\s+mir)\s*,?\s*"
                r"dass\s+du\s+(?:(?:dir|mal)\s+)*(?P<topic>.+?)\s+(?:lernst|erlernst|beibringst)\b", re.I), False),
    (re.compile(r"\b(?:kannst|könntest|koenntest|würdest|wuerdest)\s+du\s+(?:(?:mal|bitte|dir)\s+)*(?P<topic>.+?)\s+"
                r"(?:lernen|erlernen|beibringen)\b", re.I), False),
    (re.compile(_PREFIX + r"(?:beschäftige|beschaeftige|beschäftig|beschaeftig)\s+dich\s+"
                r"(?:(?:mal|bitte|jetzt|intensiv|genauer|ausführlich|ausfuehrlich)\s+)*mit\s+(?P<topic>.+)$", re.I), False),
    (re.compile(_PREFIX + r"(?:recherchiere|recherchier)\s+(?!(?:mal\s+)?(?:im|in\s+dem|im\s+ganzen)\s+(?:web|internet|netz)\b)"
                r"(?P<topic>.+)$", re.I), True),
    (re.compile(r"\bi\s+(?:want|would\s+like)\s+you\s+to\s+(?:learn|study)\s+(?P<topic>.+)$", re.I), False),
    (re.compile(_PREFIX + r"learn\s+(?!(?:i|we|you)\b)(?P<topic>.+)$", re.I), False),
    # "study" nur mit "about" oder Zeitangabe — "Study shows that ..." ist kein Lernauftrag.
    (re.compile(_PREFIX + r"study\s+(?:(?:everything|all|more)\s+)?about\s+(?P<topic>.+)$", re.I), False),
    (re.compile(_PREFIX + r"study\s+(?P<topic>.+)$", re.I), True),
    (re.compile(_PREFIX + r"research\s+(?P<topic>.+)$", re.I), True),
]
_LIST_PATTERNS = [
    re.compile(p, re.I) for p in (
        r"\bwelche\s+skills\s+(?:hast|kannst|beherrschst)\s+du\b",
        r"\bwas\s+(?:für|fuer)\s+skills\s+hast\s+du\b",
        r"\bzeig\s+(?:mir\s+)?(?:deine|alle)\s+skills\b",
        r"\b(?:liste|list)\s+(?:deine\s+|your\s+|all\s+)?skills\b",
        r"\bwhat\s+skills\s+do\s+you\s+have\b",
        r"\bwas\s+hast\s+du\s+(?:schon\s+|bisher\s+)?(?:alles\s+)?gelernt\b",
    )
]
_DELETE_PATTERNS = [
    re.compile(r"\b(?:vergiss|vergesse|lösche|loesche|entferne)\s+(?:deinen|den|dein)\s+skill\s+"
               r"(?:(?:über|ueber|zu|zum|zur|für|fuer)\s+)?(?P<topic>.+)$", re.I),
    re.compile(r"\bforget\s+(?:your|the)\s+skill\s+(?:(?:about|on)\s+)?(?P<topic>.+)$", re.I),
]
_CANCEL_PATTERNS = [
    re.compile(p, re.I) for p in (
        r"\b(?:brich|breche)\s+(?:das|dein|deine|die)\s+(?:lernen|lern-?session|lernsession)\s+ab\b",
        r"\b(?:stopp?e?|beende)\s+(?:das|dein|deine|die)\s+(?:lernen|lern-?session|lernsession)\b",
        r"\b(?:hör|hoer)\s+auf\s+zu\s+lernen\b",
        r"\bstop\s+learning\b",
        r"\bcancel\s+(?:the\s+)?learning\b",
    )
]
_STATUS_PATTERNS = [
    re.compile(p, re.I) for p in (
        r"\bwie\s+weit\s+bist\s+du\s+mit\s+(?:dem|deinem|der|deiner)\s+(?:lernen|lern-?session|lernsession)\b",
        r"\blernfortschritt\b",
        r"\blearning\s+(?:progress|status)\b",
    )
]

_DEPTH_WORDS = {
    "very_deep": ["sehr detailliert", "sehr ausführlich", "sehr ausfuehrlich", "sehr gründlich", "sehr gruendlich",
                  "sehr tief", "extrem detailliert", "very detailed", "very thoroughly", "in great depth"],
    "shallow": ["oberflächlich", "oberflaechlich", "nur grob", "grob", "kurz und knapp", "nur die basics",
                "superficially", "briefly", "shallow"],
    "deep": ["tiefgehend", "tiefgründig", "tiefgruendig", "in die tiefe", "gründlich", "gruendlich", "ausführlich",
             "ausfuehrlich", "detailliert", "im detail", "in depth", "in-depth", "thoroughly", "tief"],
    "standard": ["standard", "normal"],
}
# Nur diese (eindeutigen) Tiefe-Wörter gelten auch OHNE Komma direkt am Ende des
# Themas bzw. direkt nach dem Verb. "Deep Learning" oder "Standardmodell" bleiben so
# unangetastet; "tief"/"standard" brauchen ein Komma ("..., tief") oder "Tiefe: ...".
_UNAMBIGUOUS_DEPTH = {
    w for level in ("very_deep", "shallow", "deep") for w in _DEPTH_WORDS[level]
    if w not in ("tief", "grob", "shallow")
}


def _alt(words) -> str:
    return "|".join(sorted((re.escape(w).replace(r"\ ", r"\s+") for w in words), key=len, reverse=True))


def _depth_of(word: str) -> str:
    lowered = re.sub(r"\s+", " ", word.strip().lower())
    for level, words in _DEPTH_WORDS.items():
        if lowered in words:
            return level
    return _DEPTH_ALIASES.get(lowered, "standard")


def parse_duration_minutes(text: str) -> float | None:
    """Summe aller Zeitangaben im Text in Minuten ("1 Stunde und 30 Minuten" -> 90),
    None wenn keine vorkommt. Zahlen ohne Einheit ("2026") zählen nicht."""
    total, found = 0.0, False
    remaining = text
    for pattern, minutes in _SPECIAL_DURATIONS:
        if pattern.search(remaining):
            total += minutes
            found = True
            remaining = pattern.sub(" ", remaining)
    for match in _DURATION_RE.finditer(remaining):
        raw = match.group("num").lower()
        value = _NUMBER_WORDS.get(raw)
        if value is None:
            try:
                value = float(raw.replace(",", "."))
            except ValueError:
                continue
        unit = match.group("unit").lower()
        total += value * 60 if unit.startswith(("stund", "std", "h")) else value
        found = True
    return total if found else None


def _strip_durations(text: str) -> str:
    for pattern, _ in _SPECIAL_DURATIONS:
        text = pattern.sub(" ", text)
    return _DURATION_RE.sub(" ", text)


def _extract_depth(topic: str) -> tuple[str | None, str]:
    """(depth | None, topic ohne Tiefe-Angabe)."""
    explicit = re.search(
        r"[,;]?\s*\b(?:mit\s+(?:der\s+)?)?(?:tiefe|depth)\s*[:=]?\s*(?P<d>" + _alt(
            ["sehr detailliert", "oberflächlich", "oberflaechlich", "standard", "tief", "deep", "shallow", "very detailed"]
        ) + r")\b", topic, re.I)
    if explicit:
        return _depth_of(explicit.group("d")), (topic[:explicit.start()] + " " + topic[explicit.end():]).strip()
    all_words = [w for words in _DEPTH_WORDS.values() for w in words]
    after_comma = re.search(r"\s*[,;–—-]\s*(?:und\s+(?:zwar\s+)?)?(?P<d>" + _alt(all_words) + r")\s*[.!?]*\s*$", topic, re.I)
    if after_comma:
        return _depth_of(after_comma.group("d")), topic[:after_comma.start()].strip()
    trailing = re.search(r"\s+(?:und\s+(?:zwar\s+)?)?(?P<d>" + _alt(_UNAMBIGUOUS_DEPTH) + r")\s*[.!?]*\s*$", topic, re.I)
    if trailing:
        return _depth_of(trailing.group("d")), topic[:trailing.start()].strip()
    german_leading = [w for w in _UNAMBIGUOUS_DEPTH if re.fullmatch(r"[a-zäöüß ]+", w) and not w.startswith(("in ", "very", "brief", "super", "thorough"))]
    leading = re.match(r"\s*(?:ganz\s+|mal\s+)?(?P<d>" + _alt(german_leading) + r")\s+", topic, re.I)
    if leading:
        return _depth_of(leading.group("d")), topic[leading.end():].strip()
    return None, topic


_LEADING_FILLER = re.compile(
    r"^(?:(?:mal|bitte|jetzt|doch|einfach|dir|dich)\s+)*"
    r"(?:(?:alles\s+(?:wichtige\s+)?|etwas\s+|was\s+|mehr\s+|einiges\s+|so\s+viel\s+wie\s+möglich\s+|everything\s+|all\s+|more\s+|something\s+))?"
    r"(?:(?:über|ueber|zu\s+dem\s+thema|zum\s+thema|zu|zum|zur|about|on)\s+)?(?:das\s+thema\s+|the\s+topic\s+)?",
    re.I,
)
_TRAILING_FILLER = re.compile(r"(?:[\s,;:–—\-.!?]+|\s+(?:bitte|please|und|und\s+zwar|lang|zeit))+$", re.I)


def _clean_topic(raw: str) -> str:
    topic = _strip_durations(raw)
    topic = re.sub(r"\s+", " ", topic).strip(" ,;:–—-.!?\"'")
    topic = _LEADING_FILLER.sub("", topic, count=1)
    topic = _TRAILING_FILLER.sub("", topic)
    topic = re.sub(r"\s+", " ", topic).strip(" ,;:–—-.!?\"'")
    return topic[:120]


def parse_learn_command(text: str) -> dict | None:
    """Erkennt Learn-Mode-Befehle. Rückgabe {"action": start|list|delete|cancel|
    status, "topic", "minutes", "depth"} oder None (dann ist es kein Learn-
    Befehl). "recherchiere X" OHNE Zeitangabe bleibt bewusst None: das ist seit
    Phase 9 die normale research-Chatfrage (task_type="research") und darf nicht
    gekapert werden — erst mit Zeitvorgabe ("..., 30 Minuten") wird gelernt."""
    if not isinstance(text, str) or not text.strip():
        return None
    stripped = text.strip()
    if any(p.search(stripped) for p in _CANCEL_PATTERNS):
        return {"action": "cancel"}
    if any(p.search(stripped) for p in _STATUS_PATTERNS):
        return {"action": "status"}
    if any(p.search(stripped) for p in _LIST_PATTERNS):
        return {"action": "list"}
    for pattern in _DELETE_PATTERNS:
        match = pattern.search(stripped)
        if match:
            return {"action": "delete", "topic": _clean_topic(match.group("topic"))}

    minutes = parse_duration_minutes(stripped)
    for pattern, needs_duration in _START_PATTERNS:
        match = pattern.search(stripped)
        if not match or (needs_duration and minutes is None):
            continue
        depth, topic_raw = _extract_depth(_strip_durations(match.group("topic")))
        if depth is None:
            depth, _ = _extract_depth(_strip_durations(stripped))
        topic = _clean_topic(topic_raw)
        if not topic or len(topic) < 2:
            continue
        return {
            "action": "start",
            "topic": topic,
            "minutes": minutes if minutes is not None else DEFAULT_MINUTES,
            "depth": depth or "standard",
        }
    return None


# ======================================================================
# Hilfsfunktionen
# ======================================================================
def normalize_depth(depth: str | None) -> str:
    key = re.sub(r"\s+", " ", str(depth or "standard").strip().lower())
    return _DEPTH_ALIASES.get(key, key if key in DEPTHS else "standard")


def duration_label(minutes: float) -> str:
    minutes = int(round(minutes))
    if minutes < 60:
        return "1 Minute" if minutes == 1 else f"{minutes} Minuten"
    hours, rest = divmod(minutes, 60)
    hours_text = "1 Stunde" if hours == 1 else f"{hours} Stunden"
    return hours_text if not rest else f"{hours_text} {rest} Minuten"


def _content_words(text: str) -> set[str]:
    return {w.lower().strip(".-") for w in _WORD_RE.findall(text or "") if w.lower() not in _STOPWORDS}


def _word_match(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)):
        return True
    prefix = 0
    for x, y in zip(a, b):
        if x != y:
            break
        prefix += 1
    return prefix >= 7


def _hits(words: set[str], message_words: set[str]) -> int:
    return sum(1 for w in words if any(_word_match(w, m) for m in message_words))


def _first_sentences(text: str, count: int = 2, max_chars: int = 400) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    out = " ".join(s for s in sentences[:count] if s)
    return out[:max_chars].strip()


def _tag(value: str) -> str:
    tag = re.sub(r"[^\wäöüß/-]+", "-", (value or "").strip().lower()).strip("-")
    return tag[:40]


def _section(text: str, name: str, following: tuple[str, ...]) -> str:
    """Inhalt eines "NAME:"-Abschnitts bis zum nächsten bekannten Abschnitt."""
    names = "|".join(re.escape(n) for n in following)
    pattern = re.compile(
        r"(?im)^[\s#*]*" + re.escape(name) + r"[\s*]*:\s*(?P<body>.*?)(?=^[\s#*]*(?:" + names + r")[\s*]*:|\Z)", re.S
    )
    match = pattern.search(text or "")
    return match.group("body").strip() if match else ""


def _bullets(block: str) -> list[str]:
    items = []
    for line in (block or "").splitlines():
        m = re.match(r"^\s*(?:[-*•]|\d+[.)])\s+(.+)$", line)
        if m:
            item = m.group(1).strip()
            if len(item) >= 3:
                items.append(item)
    return items


@dataclass
class LearnSession:
    id: str
    topic: str
    slug: str
    depth: str
    duration_minutes: float
    started_at: float
    started_mono: float
    deadline_mono: float
    status: str = "planning"
    phase_label: str = "Lernplan wird erstellt"
    domain: str = "allgemein"
    subtopics: list[dict] = field(default_factory=list)
    results: dict = field(default_factory=dict)
    current: str = ""
    tokens: dict = field(default_factory=lambda: {"input": 0, "output": 0, "llm_calls": 0})
    used_urls: set = field(default_factory=set)
    browser_blocked: bool = False
    # Zusätzlich zu task.cancel(): asyncio.wait_for (Python 3.11) verschluckt
    # eine Abbruch-Anforderung, wenn das Unterthema im selben Moment fertig
    # wird (real im Test gefunden) — das Flag wird zwischen den Schritten geprüft.
    cancel_requested: bool = False
    notes: list[str] = field(default_factory=list)
    task: asyncio.Task | None = None
    finished_at: float | None = None
    task_id: str = ""                 # 2026-10-31: Aufgabe im TaskManager (Presence-Schicht)
    paused_seconds: float = 0.0       # so lange war die Session pausiert — verschiebt Recherche-Ende und Deadline
    sources: tuple = tuple(SOURCE_KINDS)  # erlaubte Quellenarten (E.4)
    mode: str = "settings"            # "local" = nur lokale Modelle, sonst entscheidet die Datenschleuse
    result_type: str = "summary"

    @property
    def total_seconds(self) -> float:
        return self.duration_minutes * 60.0

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline_mono - time.monotonic())

    def progress(self) -> float:
        if self.status not in ACTIVE_STATES:
            return 1.0
        if self.status == "planning":
            return 0.02
        if self.status == "researching":
            total = len(self.subtopics) or 1
            finished = sum(1 for s in self.subtopics if s["status"] in FINISHED_SUBTOPIC_STATES)
            return round(0.05 + 0.8 * finished / total, 3)
        return 0.9 if self.status == "synthesizing" else 0.97

    def to_public(self) -> dict:
        return {
            "id": self.id,
            "topic": self.topic,
            "slug": self.slug,
            "depth": self.depth,
            "depth_label": DEPTHS[self.depth]["label"],
            "duration_minutes": self.duration_minutes,
            "started_at": datetime.fromtimestamp(self.started_at).isoformat(timespec="seconds"),
            "deadline_epoch": self.started_at + self.total_seconds,
            "remaining_seconds": round(self.remaining_seconds(), 1),
            "status": self.status,
            "phase_label": self.phase_label,
            "current_subtopic": self.current,
            "progress": self.progress(),
            "subtopics": [{"name": s["name"], "status": s["status"]} for s in self.subtopics],
            "active": self.status in ACTIVE_STATES,
            "sources": list(self.sources),
            "sources_labels": [SOURCE_KINDS[k] for k in self.sources],
            "mode": self.mode,
            "mode_label": MODES[self.mode],
            "result_type": self.result_type,
            "result_label": RESULT_TYPES[self.result_type],
        }


# ======================================================================
class LearnAgent:
    def __init__(
        self,
        settings: dict,
        model_router,
        memory_service,
        telegram_service=None,
        web_research_agent=None,
        cloud_llm_service=None,
        speak_fn=None,
        broadcast_fn=None,
        web_search: WebSearchService | None = None,
    ):
        # Regel 9: einzeln abschaltbar. Code-Default an — Lernen startet nie von
        # selbst, nur auf ausdrücklichen Befehl (Chat/Sprache/Skills-Panel).
        self.enabled = bool(cfg_get(settings, "learn.enabled", True))
        self.default_minutes = float(cfg_get(settings, "learn.default_minutes", DEFAULT_MINUTES))
        self.max_minutes = float(cfg_get(settings, "learn.max_minutes", MAX_MINUTES))
        self.context_max_chars = int(cfg_get(settings, "learn.skill_context_max_chars", 6000))
        self.auto_skill_context = bool(cfg_get(settings, "learn.auto_skill_context", True))
        self.router = model_router
        self.memory = memory_service
        self.telegram = telegram_service
        self.web_research_agent = web_research_agent
        self.cloud = cloud_llm_service
        self.speak_fn = speak_fn
        self.broadcast_fn = broadcast_fn
        self.web_search = web_search or WebSearchService(settings)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()
        self.session: LearnSession | None = None
        self.last_result: dict | None = None
        # 2026-10-31 (Presence-Schicht): TrinityCore setzt den TaskManager — dann ist jede Session eine Aufgabe
        # (Fortschritt, Meilenstein je Unterthema, Pause/Abbruch über die Aufgaben-Leiste oder „Pause“/„Stopp“), und
        # ein zweites Thema wartet, statt abgelehnt zu werden („kommt direkt danach dran“)
        self.task_manager = None
        # (Thema, Minuten, Tiefe, Quellen, Betriebsmodell, Ergebnisart)
        self.pending: tuple | None = None
        self._pinned: set[str] = set()
        self._pinned_loaded = False                  # "pinned" aus den meta.json schon gelesen?
        self._skills_cache: tuple[float, list[dict]] = (0.0, [])

    # ------------------------------------------------------------------
    # Event-Loop
    # ------------------------------------------------------------------
    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """main_async() bindet Trinitys Event-Loop — Sessions laufen dort."""
        self._loop = loop

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        """Ohne gebundenen Loop (Tests, Werkzeuge) ein eigener Hintergrund-Loop."""
        if self._loop is not None and self._loop.is_running():
            return self._loop
        loop = asyncio.new_event_loop()
        threading.Thread(target=loop.run_forever, daemon=True, name="learn-agent-loop").start()
        self._loop = loop
        return loop

    def run_threadsafe(self, coro, timeout: float = 20.0):
        """Führt eine Coroutine dieses Agenten aus einem Worker-Thread heraus aus
        (Orchestrator-Handler laufen im Turn-Thread, nicht im Event-Loop)."""
        loop = self._ensure_loop()
        return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout)

    def start_threadsafe(self, topic: str, duration_minutes: float | None = None, depth: str = "standard") -> dict:
        try:
            return self.run_threadsafe(self.start_learning_session(topic, duration_minutes, depth))
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Lern-Session konnte nicht gestartet werden: %s", exc)
            return {"ok": False, "message": "Die Lern-Session konnte ich gerade nicht starten."}

    # ------------------------------------------------------------------
    # Vault-Pfade
    # ------------------------------------------------------------------
    def _skills_root(self) -> Path | None:
        """/Skills im Vault — None, wenn kein Vault konfiguriert ist ODER der
        Ordner nicht existiert: der LearnAgent legt nie selbst einen Vault an
        (real im Test gefunden: sonst entstand er unter einem Tippfehler-Pfad)."""
        vault = getattr(self.memory, "vault_path", None)
        if not vault or not Path(vault).is_dir():
            return None
        return Path(vault) / SKILLS_DIR

    def _skill_dir(self, slug: str) -> Path | None:
        root = self._skills_root()
        return (root / slug) if root is not None and slug else None

    def _find_skill_dir(self, topic: str) -> Path | None:
        """Skill-Ordner zu einem Thema oder Slug — exakt, sonst über die Wörter
        des Themas ("Quantencomputer" findet "Quantencomputing")."""
        root = self._skills_root()
        if root is None or not root.is_dir() or not topic:
            return None
        exact = root / _slugify(topic)
        if (exact / "meta.json").is_file():
            return exact
        exact_slug = root / topic
        if (exact_slug / "meta.json").is_file() and not topic.startswith("."):
            return exact_slug
        wanted = _content_words(topic)
        best, best_score = None, 0.0
        for skill in self.get_available_skills():
            words = _content_words(skill["topic"])
            if not words or not wanted:
                continue
            score = _hits(words, wanted) / max(len(words), len(wanted))
            if score > best_score:
                best, best_score = skill["slug"], score
        return (root / best) if best and best_score >= 0.5 else None

    # ------------------------------------------------------------------
    # Skills lesen / aktivieren / löschen
    # ------------------------------------------------------------------
    def get_available_skills(self) -> list[dict]:
        """Liest alle /Skills/*/meta.json. Rückgabe (neueste zuerst):
        [{topic, slug, learned_at, depth, subtopics_count, tags, key_concepts,
          status, incomplete_subtopics, duration_minutes, sources_count, pinned}]"""
        self._ensure_pinned_loaded()
        cached_at, cached = self._skills_cache
        if time.monotonic() - cached_at < 5.0:
            return [dict(s, pinned=s["slug"] in self._pinned) for s in cached]
        root = self._skills_root()
        skills: list[dict] = []
        if root is not None and root.is_dir():
            for meta_path in root.glob("*/meta.json"):
                slug = meta_path.parent.name
                if slug.startswith("."):
                    continue
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    logger.debug("Skill-Metadaten %s unlesbar: %s", meta_path, exc)
                    continue
                skills.append({
                    "topic": meta.get("topic") or slug,
                    "slug": slug,
                    "learned_at": meta.get("learned_at", ""),
                    "depth": meta.get("depth", "standard"),
                    "subtopics_count": len(meta.get("subtopics", [])),
                    "tags": list(meta.get("tags", [])),
                    "key_concepts": list(meta.get("key_concepts", [])),
                    "status": meta.get("status", "complete"),
                    "incomplete_subtopics": list(meta.get("incomplete_subtopics", [])),
                    "duration_minutes": meta.get("duration_minutes_planned"),
                    "sources_count": meta.get("sources_count", 0),
                    "result_type": normalize_result_type(meta.get("result_type")),
                    "result_label": RESULT_TYPES[normalize_result_type(meta.get("result_type"))],
                    # ältere Skills ohne Kennzeichnung sind genauso unbestätigte Recherche
                    "assessment": meta.get("assessment") or ASSESSMENT_LABEL,
                    "uncertainties_count": len(meta.get("uncertainties", []) or []),
                    "contradictions_count": len(meta.get("contradictions", []) or []),
                })
        skills.sort(key=lambda s: s.get("learned_at") or "", reverse=True)
        self._skills_cache = (time.monotonic(), skills)
        return [dict(s, pinned=s["slug"] in self._pinned) for s in skills]

    def _invalidate_skills(self) -> None:
        self._skills_cache = (0.0, [])

    def activate_skill_context(self, topic: str) -> str:
        """overview.md + details.md als String für die Kontext-Injektion:
        "[SKILL-KONTEXT: <Thema> — gelernt am TT.MM.JJJJ]\\n<Inhalt>".
        Leer, wenn es den Skill nicht gibt. Auf learn.skill_context_max_chars
        gekürzt — der Kontext-Aufbau aus CLAUDE.md (~1.500 Tokens) wächst nur,
        wenn ein Skill wirklich passt, und dann begrenzt."""
        skill_dir = self._find_skill_dir(topic)
        if skill_dir is None:
            return ""
        try:
            meta = json.loads((skill_dir / "meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}
        parts = []
        for name in ("overview.md", "details.md"):
            try:
                parts.append((skill_dir / name).read_text(encoding="utf-8").strip())
            except OSError:
                continue
        body = "\n\n".join(p for p in parts if p)
        if not body:
            return ""
        if len(body) > self.context_max_chars:
            body = body[: self.context_max_chars].rsplit("\n", 1)[0] + "\n[… gekürzt]"
        learned = meta.get("learned_at", "")
        try:
            learned_label = datetime.fromisoformat(learned).strftime("%d.%m.%Y")
        except (TypeError, ValueError):
            learned_label = "unbekannt"
        name = meta.get("topic") or skill_dir.name
        return (
            f"[SKILL-KONTEXT: {name} — gelernt am {learned_label}; eigene Recherche, "
            f"{ASSESSMENT_LABEL}, keine bestätigten Fakten]\n{body}"
        )

    def _ensure_pinned_loaded(self) -> None:
        """Einmal pro Prozess: welche Skills waren beim letzten Lauf aktiviert
        ("pinned": true in ihrer meta.json)? Ohne Vault später erneut versuchen."""
        if self._pinned_loaded:
            return
        root = self._skills_root()
        if root is None:
            return
        self._pinned_loaded = True
        if not root.is_dir():
            return
        for meta_path in root.glob("*/meta.json"):
            if meta_path.parent.name.startswith("."):
                continue
            try:
                if json.loads(meta_path.read_text(encoding="utf-8")).get("pinned") is True:
                    self._pinned.add(meta_path.parent.name)
            except (OSError, json.JSONDecodeError, AttributeError):
                continue

    def pinned_skill_slugs(self) -> list[str]:
        self._ensure_pinned_loaded()
        return sorted(self._pinned)

    def set_pinned(self, slug: str, active: bool) -> bool:
        """"Kontext aktivieren" im Skills-Panel: der Skill geht bis zum Abschalten
        in JEDE Chat-Antwort ein. Seit 2026-09-26 steht das als "pinned" in seiner
        meta.json im Vault und übersteht einen Backend-Neustart."""
        skill_dir = self._skill_dir(slug)
        meta_path = skill_dir / "meta.json" if skill_dir is not None else None
        if meta_path is None or not meta_path.is_file():
            return False
        self._ensure_pinned_loaded()
        if active:
            self._pinned.add(slug)
        else:
            self._pinned.discard(slug)
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["pinned"] = bool(active)
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except (OSError, json.JSONDecodeError, TypeError) as exc:  # Regel 4: gilt dann nur bis zum Neustart
            logger.warning("Skill-Aktivierung für %s nicht gespeichert: %s", slug, exc)
        return True

    def delete_skill(self, topic: str) -> dict | None:
        """"Vergiss deinen Skill über X": verschiebt /Skills/<slug>/ nach
        /Skills/.trash/<slug>-<Zeit>/ (nicht endgültig gelöscht, Obsidian zeigt
        den Ordner nicht mehr). Gibt den gelöschten Skill zurück oder None."""
        skill_dir = self._find_skill_dir(topic)
        if skill_dir is None:
            return None
        session = self.session
        if session is not None and session.status in ACTIVE_STATES and session.slug == skill_dir.name:
            return None  # gerade in Arbeit — erst abbrechen
        try:
            meta = json.loads((skill_dir / "meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            meta = {}
        if not self._move_to_trash(skill_dir):
            return None
        self._pinned.discard(skill_dir.name)
        self._invalidate_skills()
        self_optimize.log_event("learn_session", event="skill_deleted", topic=meta.get("topic", skill_dir.name),
                                slug=skill_dir.name)
        return {"topic": meta.get("topic", skill_dir.name), "slug": skill_dir.name}

    def _move_to_trash(self, skill_dir: Path) -> bool:
        trash = skill_dir.parent / TRASH_DIR
        target = trash / f"{skill_dir.name}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        try:
            trash.mkdir(parents=True, exist_ok=True)
            shutil.move(str(skill_dir), str(target))
            return True
        except OSError as exc:
            logger.warning("Skill-Ordner %s konnte nicht verschoben werden: %s", skill_dir, exc)
            return False

    def skill_files(self, slug: str) -> dict | None:
        """Für "Details anzeigen" im Skills-Panel: Inhalt aller Skill-Dateien."""
        skill_dir = self._skill_dir(slug)
        if skill_dir is None or slug.startswith(".") or not (skill_dir / "meta.json").is_file():
            return None
        files = {}
        for name in ("overview.md", "details.md", "sources.md", "flashcards.md", "session.md"):
            try:
                files[name] = (skill_dir / name).read_text(encoding="utf-8")
            except OSError:
                files[name] = ""
        try:
            files["meta"] = json.loads((skill_dir / "meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            files["meta"] = {}
        return {"slug": slug, "files": files}

    def rank_skills(self, message: str, skills: list[dict] | None = None) -> list[dict]:
        """Schlüsselwort-Vorfilter für ModelRouter._check_skill_context():
        [{"skill", "score", "strong"}] absteigend, nur Skills mit Überschneidung.
        `strong` = alle Themenwörter kommen in der Nachricht vor — dann ist kein
        LLM-Aufruf mehr nötig."""
        message_words = _content_words(message)
        if not message_words:
            return []
        ranked = []
        for skill in skills if skills is not None else self.get_available_skills():
            topic_words = _content_words(skill.get("topic", ""))
            if not topic_words:
                continue
            topic_hits = _hits(topic_words, message_words)
            concept_hits = _hits(_content_words(" ".join(skill.get("key_concepts", []))), message_words)
            tag_hits = _hits({t.lower() for t in skill.get("tags", []) if t}, message_words)
            score = 2.0 * topic_hits / len(topic_words) + 0.5 * min(concept_hits, 4) + 0.3 * min(tag_hits, 3)
            if score >= 0.5:
                ranked.append({"skill": skill, "score": round(score, 3), "strong": topic_hits == len(topic_words)})
        ranked.sort(key=lambda r: r["score"], reverse=True)
        return ranked

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------
    def public_state(self) -> dict:
        session = self.session
        active = session.to_public() if session is not None and session.status in ACTIVE_STATES else None
        return {"active_session": active, "last_result": self.last_result, "enabled": self.enabled}

    def status_sentence(self) -> str:
        session = self.session
        if session is None or session.status not in ACTIVE_STATES:
            return "Ich lerne gerade nichts."
        remaining = duration_label(max(1.0, session.remaining_seconds() / 60))
        done = sum(1 for s in session.subtopics if s["status"] in FINISHED_SUBTOPIC_STATES)
        where = f" — gerade bei „{session.current}“" if session.current else ""
        return (f"Ich lerne gerade {session.topic}: {done} von {len(session.subtopics) or '?'} Unterthemen "
                f"fertig{where}, noch etwa {remaining}.")

    def _broadcast(self, message: dict) -> None:
        if self.broadcast_fn is None:
            return
        try:
            self.broadcast_fn(message)
        except Exception as exc:  # noqa: BLE001 — eine Anzeige darf das Lernen nie stoppen
            logger.debug("Learn-Broadcast fehlgeschlagen: %s", exc)

    def _broadcast_progress(self, session: LearnSession) -> None:
        self._broadcast({"type": "learn_progress", **session.to_public()})
        self._report_task(session)

    def _report_task(self, session: LearnSession) -> None:
        """Stand der Session für den TaskManager (Aufgaben-Leiste, „Wie weit bist du?“)."""
        manager = self.task_manager
        if manager is None or not session.task_id:
            return
        try:
            done = sum(1 for s in session.subtopics if s["status"] in FINISHED_SUBTOPIC_STATES)
            total = len(session.subtopics)
            if session.status == "planning":
                step = "Lernplan wird erstellt"
            elif session.status == "researching" and total:
                current = min(total, done + 1)
                step = f"Unterthema {current} von {total}" + (f": {session.current}" if session.current else "")
            elif session.status == "synthesizing":
                step = "Fasse alles zusammen"
            elif session.status == "saving":
                step = "Speichere den Skill"
            else:
                step = session.phase_label
            deadline = datetime.fromtimestamp(session.started_at + session.total_seconds + session.paused_seconds)
            manager.set_progress(session.task_id, session.progress(), step, estimated_completion=deadline)
        except Exception as exc:  # noqa: BLE001 — eine Anzeige darf das Lernen nie stoppen
            logger.debug("Lern-Fortschritt nicht an den TaskManager gemeldet: %s", exc)

    async def _pause_point(self, session: LearnSession) -> None:
        """Zwischen zwei Unterthemen: während einer Pause warten (die Zeit hängt die Session hinten an), nach einem
        Abbruch über die Aufgaben-Leiste endet die Session wie mit „brich das Lernen ab“."""
        manager = self.task_manager
        if manager is None or not session.task_id:
            return
        waited = await manager.acheckpoint(session.task_id)
        if waited:
            session.paused_seconds += waited
            session.deadline_mono += waited
            logger.info("Lern-Session '%s' war %.0f s pausiert — Zeit hängt hinten dran", session.topic, waited)

    # ------------------------------------------------------------------
    # Session starten / abbrechen
    # ------------------------------------------------------------------
    async def start_learning_session(
        self, topic: str, duration_minutes: float | None = None, depth: str = "standard",
        sources=None, mode: str = "settings", result_type: str = "summary",
    ) -> dict:
        """Startet eine Lern-Session im Hintergrund und gibt SOFORT zurück:
        {"ok", "message", "session"}. Es läuft höchstens eine Session gleichzeitig
        (die lokalen Modelle würden sich sonst gegenseitig ausbremsen).
        sources: erlaubte Quellenarten (SOURCE_KINDS, None = alle), mode: "settings"
        oder "local", result_type: RESULT_TYPES (Zieldatei E.4)."""
        if not self.enabled:
            return {"ok": False, "message": "Der Lernmodus ist ausgeschaltet (learn.enabled in settings.json)."}
        topic = _clean_topic(topic or "") or (topic or "").strip()
        if not topic:
            return {"ok": False, "message": "Was soll ich lernen? Sag mir ein Thema."}
        if self._skills_root() is None:
            return {"ok": False, "message": "Ohne Obsidian-Vault kann ich nichts dauerhaft lernen (memory.vault_path fehlt)."}
        allowed = normalize_sources(sources)
        if not allowed:
            return {"ok": False, "message": "Ohne erlaubte Quelle kann ich nichts recherchieren. Wähle mindestens eine Quelle."}
        mode, result_type = normalize_mode(mode), normalize_result_type(result_type)
        minutes = float(duration_minutes) if duration_minutes else self.default_minutes
        minutes = max(MIN_MINUTES, min(self.max_minutes, minutes))
        depth = normalize_depth(depth)
        with self._lock:
            current = self.session
            if current is not None and current.status in ACTIVE_STATES:
                rest = duration_label(max(1.0, current.remaining_seconds() / 60))
                if self.task_manager is not None and self.pending is None:
                    self.pending = (topic, duration_minutes, depth, allowed, mode, result_type)
                    return {
                        "ok": True, "queued": True,
                        "message": f"Ich lerne gerade schon {current.topic} (noch etwa {rest}). „{topic}“ habe ich "
                                   "mir vorgemerkt — das kommt direkt danach dran.",
                        "session": current.to_public(),
                    }
                return {
                    "ok": False,
                    "message": f"Ich lerne gerade schon {current.topic} (noch etwa {rest}). "
                               "Brich die Session erst ab, dann starte ich das neue Thema.",
                    "session": current.to_public(),
                }
            now_mono = time.monotonic()
            session = LearnSession(
                id=uuid.uuid4().hex[:10], topic=topic, slug=_slugify(topic) or "skill", depth=depth,
                duration_minutes=minutes, started_at=time.time(), started_mono=now_mono,
                deadline_mono=now_mono + minutes * 60.0, sources=allowed, mode=mode, result_type=result_type,
            )
            self.session = session
        await asyncio.to_thread(self._write_session_file, session)
        self_optimize.log_event(
            "learn_session", event="started", session_id=session.id, topic=topic, depth=depth, duration_minutes=minutes,
            sources=list(allowed), mode=mode, result_type=result_type,
        )
        loop = asyncio.get_running_loop()
        if self._loop is None:
            self._loop = loop
        manager = self.task_manager
        if manager is not None:
            session.task_id = manager.start_task(
                "learn", self._run_session(session), f"Lernen: {topic}", announce=False, on_cancel=self.cancel_session,
                meta={"subject": topic}, estimated_seconds=minutes * 60.0)
            session.task = manager.asyncio_task(session.task_id)
        if session.task is None:
            session.task = loop.create_task(self._run_session(session))
        loop.run_in_executor(None, self._send_telegram, f"🎓 Lern-Session gestartet: {topic} | Dauer: {int(round(minutes))}min")
        self._broadcast_progress(session)
        return {
            "ok": True,
            "message": f"Ich starte jetzt mit dem Lernen von {topic}. "
                       + (f"Du bekommst in {duration_label(minutes)} eine Zusammenfassung." if result_type == "summary"
                          else f"Du bekommst in {duration_label(minutes)} das Ergebnis als {RESULT_TYPES[result_type]}."),
            "session": session.to_public(),
        }

    def cancel_session(self) -> bool:
        """Bricht die laufende Session ab — was bis dahin recherchiert wurde, wird
        noch als (unvollständiger) Skill gespeichert."""
        session = self.session
        if session is None or session.task is None or session.status not in ACTIVE_STATES:
            return False
        session.notes.append("vom Nutzer abgebrochen")
        session.cancel_requested = True
        loop = self._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(session.task.cancel)
        else:
            session.task.cancel()
        return True

    # ------------------------------------------------------------------
    # Hauptablauf
    # ------------------------------------------------------------------
    async def _run_session(self, session: LearnSession) -> dict:
        cancelled = False
        try:
            await self._plan(session)
            await self._research_all(session)
        except (asyncio.CancelledError, TaskCancelled):
            cancelled = True
            task = asyncio.current_task()
            if task is not None and task.cancelling():
                task.uncancel()
        except Exception as exc:  # noqa: BLE001 — Regel 4: was da ist, wird trotzdem gespeichert
            logger.error("Lern-Session '%s' fehlgeschlagen: %s", session.topic, exc)
            session.notes.append(f"Fehler: {exc}")
        cancelled = cancelled or session.cancel_requested
        if cancelled:
            task = asyncio.current_task()
            while task is not None and task.cancelling():
                task.uncancel()  # eine verschluckte Anforderung darf den Abschluss nicht mehr treffen
        try:
            await self._finish(session, cancelled=cancelled)
        except asyncio.CancelledError:
            logger.warning("Lern-Session '%s': Abschluss abgebrochen", session.topic)
            session.status = "cancelled"
        except Exception as exc:  # noqa: BLE001
            logger.error("Lern-Session '%s': Abschluss fehlgeschlagen: %s", session.topic, exc)
            session.status = "failed"
            self._broadcast({"type": "learn_failed", "topic": session.topic, "message": "Beim Speichern ist etwas schiefgegangen."})
        finally:
            session.finished_at = time.time()
            if session.status in ACTIVE_STATES:
                session.status = "failed"
            self._broadcast_progress(session)
        self._start_pending()
        if session.status == "cancelled":
            return {"task_status": "cancelled", "topic": session.topic}
        if session.status == "failed":
            return {"task_status": "failed", "topic": session.topic, "error": "; ".join(session.notes)[:200]}
        return {"status": session.status, "topic": session.topic}

    def _start_pending(self) -> None:
        """Ein vorgemerktes Thema startet direkt nach der laufenden Session (und sagt das)."""
        pending, self.pending = self.pending, None
        if pending is None:
            return
        topic, minutes, depth, *options = pending

        async def start() -> None:
            result = await self.start_learning_session(topic, minutes, depth, *options)
            if self.speak_fn is not None and result.get("message"):
                try:
                    self.speak_fn(result["message"])
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Ansage der vorgemerkten Lern-Session fehlgeschlagen: %s", exc)

        try:
            asyncio.get_running_loop().create_task(start())
        except RuntimeError as exc:  # kein Loop mehr (Herunterfahren) — dann eben nicht
            logger.debug("Vorgemerkte Lern-Session nicht gestartet: %s", exc)

    def _subtopic_count(self, session: LearnSession) -> int:
        # Tiefe gibt die Obergrenze vor, die Zeit die tatsächliche Anzahl (mind. 3):
        # lieber weniger Unterthemen als welche, für die keine Zeit bleibt.
        _, high = DEPTHS[session.depth]["subtopics"]
        by_time = int(session.total_seconds * RESEARCH_SHARE // MIN_SECONDS_PER_SUBTOPIC)
        return max(3, min(high, by_time))

    async def _plan(self, session: LearnSession) -> None:
        session.status, session.phase_label = "planning", "Lernplan wird erstellt"
        self._broadcast_progress(session)
        count = self._subtopic_count(session)
        budget = min(PLAN_MAX_SECONDS, max(PLAN_MIN_SECONDS, session.total_seconds * PLAN_SHARE))
        prompt = (
            f'Lernthema: "{session.topic}". Gewünschte Tiefe: {DEPTHS[session.depth]["label"]}.\n'
            f"Zerlege das Thema in genau {count} Unterthemen, die zusammen einen guten Überblick geben "
            "(vom Grundlegenden zum Fortgeschrittenen, keine Überschneidungen).\n"
            "Antworte NUR in diesem Format, ohne Einleitung und ohne Erklärung:\n"
            "BEREICH: technik | wissenschaft | wirtschaft | allgemein\n"
            "1. <Unterthema auf Deutsch> | <kurzer englischer Suchbegriff>\n"
            "2. <Unterthema auf Deutsch> | <kurzer englischer Suchbegriff>\n"
            "Der englische Suchbegriff enthält immer das Hauptthema (z.B. \"python asyncio tasks\")."
        )
        text = await self._llm(session, _PLAN_SYSTEM, prompt, timeout=budget)
        subtopics, domain = self._parse_plan(text or "", count)
        if len(subtopics) < 3:
            session.notes.append("Lernplan ohne LLM erstellt (Modell zu langsam oder nicht erreichbar)")
            subtopics, domain = self._fallback_plan(session.topic, count), self._guess_domain(session.topic)
        session.domain = domain
        per_subtopic = session.total_seconds * RESEARCH_SHARE / len(subtopics)  # Auftrag: total / n * 0,8
        session.subtopics = [
            {"name": name, "query_en": query_en, "status": "pending", "budget_seconds": round(per_subtopic, 1),
             "used_seconds": 0.0, "sources": 0, "note": ""}
            for name, query_en in subtopics
        ]
        await asyncio.to_thread(self._write_session_file, session)
        self._broadcast_progress(session)

    @staticmethod
    def _parse_plan(text: str, count: int) -> tuple[list[tuple[str, str]], str]:
        domain = "allgemein"
        match = re.search(r"(?im)^\W*bereich\W*:\s*\**\s*([a-zäöü]+)", text)
        if match and match.group(1).lower() in ("technik", "wissenschaft", "wirtschaft", "allgemein"):
            domain = match.group(1).lower()
        subtopics: list[tuple[str, str]] = []
        for line in text.splitlines():
            m = re.match(r"^\s*(?:\d+[.)]|[-*•])\s+(.+)$", line)
            if not m or re.match(r"(?i)\W*bereich\W*:", m.group(1)):
                continue
            name, _, query_en = m.group(1).partition("|")
            name = re.sub(r"[*_`\"]", "", name).strip(" :-")
            query_en = re.sub(r"[*_`\"]", "", query_en).strip(" :-")
            if 3 <= len(name) <= 120 and name.lower() not in {s[0].lower() for s in subtopics}:
                subtopics.append((name, query_en or name))
        return subtopics[: max(count, 3)], domain

    @staticmethod
    def _fallback_plan(topic: str, count: int) -> list[tuple[str, str]]:
        templates = [
            ("Grundlagen: {t}", "{t}"),
            ("Wichtige Begriffe und Konzepte: {t}", "{t} concepts"),
            ("Anwendungen und Praxis: {t}", "{t} applications"),
            ("Aktuelle Entwicklungen: {t}", "{t} recent developments"),
            ("Stärken, Grenzen und Kritik: {t}", "{t} limitations"),
            ("Geschichte und Hintergrund: {t}", "{t} history"),
            ("Werkzeuge und Ressourcen: {t}", "{t} tools"),
        ]
        return [(name.format(t=topic), query.format(t=topic)) for name, query in templates[: max(3, count)]]

    @staticmethod
    def _guess_domain(topic: str) -> str:
        lowered = topic.lower()
        if re.search(r"python|java|rust|code|program|software|api|linux|docker|javascript|typescript|sql|asyncio|react|"
                     r"algorithm|datenbank|netzwerk|electron|git\b", lowered):
            return "technik"
        if re.search(r"quant|physik|chemie|biolog|mathe|astronom|neuro|genet|klima|medizin|science", lowered):
            return "wissenschaft"
        if re.search(r"invest|aktie|finanz|börse|boerse|markt|wirtschaft|steuer|krypto|etf|geld", lowered):
            return "wirtschaft"
        return "allgemein"

    async def _research_all(self, session: LearnSession) -> None:
        session.status, session.phase_label = "researching", "Recherche läuft"
        for index, sub in enumerate(session.subtopics):
            if not session.cancel_requested:
                await self._pause_point(session)          # 2026-10-31: Pause zwischen zwei Unterthemen
            if session.cancel_requested:
                for rest in session.subtopics[index:]:
                    rest["status"], rest["note"] = "incomplete", "abgebrochen"
                raise asyncio.CancelledError()
            # eine Pause verschiebt das Ende der Recherche-Zeit (paused_seconds)
            research_deadline = session.started_mono + session.total_seconds * RESEARCH_SHARE + session.paused_seconds
            remaining = research_deadline - time.monotonic()
            left = len(session.subtopics) - index
            if remaining < MIN_SUBTOPIC_SECONDS:
                for rest in session.subtopics[index:]:
                    rest["status"], rest["note"] = "incomplete", "keine Zeit mehr"
                session.notes.append("Recherche-Zeit abgelaufen, bevor alle Unterthemen dran waren")
                break
            # Grundbudget laut Auftrag (total / n * 0,8); übrig gebliebene Zeit
            # früherer Unterthemen wandert gleichmäßig zu den restlichen weiter.
            budget = max(remaining / left, MIN_SUBTOPIC_SECONDS)
            sub["status"], session.current = "running", sub["name"]
            self._broadcast_progress(session)
            partial: dict = {"sources": []}
            started = time.monotonic()
            try:
                with policy_engine.agent_scope("learn"):  # Vertrag (28.1)
                    result = await asyncio.wait_for(
                        self._research_subtopic(sub["name"], budget, session=session, partial=partial, subtopic_info=sub),
                        timeout=budget,
                    )
                sub["status"] = "done" if result.get("complete") else "incomplete"
            except asyncio.TimeoutError:
                result = self._mechanical_result(sub["name"], partial.get("sources", []), note="Zeitbudget abgelaufen")
                sub["status"] = "incomplete"
            except asyncio.CancelledError:
                sub["status"], sub["note"] = "incomplete", "abgebrochen"
                session.results[sub["name"]] = self._mechanical_result(sub["name"], partial.get("sources", []), note="abgebrochen")
                raise
            except Exception as exc:  # noqa: BLE001 — ein Unterthema darf die Session nie kippen
                logger.warning("Unterthema '%s' fehlgeschlagen: %s", sub["name"], exc)
                result = self._mechanical_result(sub["name"], partial.get("sources", []), note=f"Fehler: {exc}")
                sub["status"] = "failed" if not partial.get("sources") else "incomplete"
            sub["used_seconds"] = round(time.monotonic() - started, 1)
            sub["sources"] = len(result.get("sources", []))
            if result.get("note"):
                sub["note"] = result["note"]
            session.results[sub["name"]] = result
            self._broadcast_progress(session)
            if self.task_manager is not None and session.task_id:
                done = sum(1 for s in session.subtopics if s["status"] in FINISHED_SUBTOPIC_STATES)
                self.task_manager.add_update(
                    session.task_id, f"Unterthema {done} von {len(session.subtopics)} fertig: {sub['name']}",
                    milestone=True)
        session.current = ""

    async def _research_subtopic(
        self, subtopic: str, time_budget_seconds: float, session: LearnSession | None = None,
        partial: dict | None = None, subtopic_info: dict | None = None,
    ) -> dict:
        """Recherchiert EIN Unterthema innerhalb von `time_budget_seconds`:
        Quellen sammeln (WebResearchAgent falls aktiv, sonst direkte API-Suche,
        optional Perplexity), dann EIN LLM-Aufruf für Qualitätsprüfung,
        Deduplizierung und Kernpunkte. Gibt {"key_points", "details",
        "sources", "complete", "note"} zurück. `partial["sources"]` wird sofort
        befüllt, damit bei einem Timeout wenigstens die Quellen erhalten bleiben."""
        subtopic_info = subtopic_info or {}
        partial = partial if partial is not None else {"sources": []}
        deadline = time.monotonic() + time_budget_seconds
        depth_cfg = DEPTHS[session.depth if session else "standard"]
        max_sources = depth_cfg["sources"]
        query_en = subtopic_info.get("query_en") or subtopic
        topic = session.topic if session else subtopic
        search_deadline = time.monotonic() + time_budget_seconds * 0.45
        used = set(session.used_urls) if session else set()
        sources: list[dict] = []
        allowed = set(session.sources) if session else set(SOURCE_KINDS)
        search_kinds = allowed & {"wikipedia", "fach", "web"}

        agent = self.web_research_agent
        if ("web" in allowed and agent is not None and getattr(agent, "enabled", False)
                and not (session and session.browser_blocked)):
            try:
                found = await asyncio.wait_for(
                    asyncio.to_thread(agent.collect_sources, f"{query_en}", max_sources, search_deadline),
                    timeout=max(3.0, search_deadline - time.monotonic()),
                )
                sources.extend(s for s in found if s.get("url") not in used)
                if session and getattr(agent, "last_collect_blocked", False):
                    session.browser_blocked = True
                    session.notes.append("WebResearchAgent: Suchmaschine blockt den Browser (Captcha)")
            except asyncio.TimeoutError:
                logger.debug("Browser-Quellensuche für '%s' zu langsam", subtopic)

        if search_kinds and len(sources) < max_sources and time.monotonic() < search_deadline:
            # nur eingeschränkt mitgeben — sonst bleibt der Aufruf wie bisher
            restrict = {} if search_kinds == {"wikipedia", "fach", "web"} else {"allowed": frozenset(search_kinds)}
            found = await asyncio.to_thread(
                self.web_search.gather, subtopic, max_sources - len(sources), search_deadline,
                min(depth_cfg["chars"], MAX_EXTRACT_CHARS // max(1, max_sources)),
                query_en, session.domain if session else "allgemein", used | {s["url"] for s in sources},
                **restrict,
            )
            sources.extend(found)

        # Perplexity ist ein Cloud-Dienst: nur wenn erlaubt und nicht „nur lokal“ (E.4)
        if ("perplexity" in allowed and not (session and session.mode == "local")
                and self._perplexity_usable() and deadline - time.monotonic() > 25):
            answer = await self._ask_perplexity(topic, subtopic, min(20.0, (deadline - time.monotonic()) * 0.3), session)
            if answer:
                sources.append(answer)

        sources = self._dedupe_sources(sources)
        partial["sources"] = sources
        if session is not None:
            session.used_urls.update(s["url"] for s in sources if s.get("url"))
        if not sources:
            return {"key_points": [], "details": "", "sources": [], "complete": False, "note": "keine Quellen gefunden"}

        remaining = deadline - time.monotonic() - 1.0
        per_source = max(800, MAX_EXTRACT_CHARS // len(sources))
        excerpts = "\n\n".join(
            f"[{i}] {s['title']} ({s['url']})\n{s['text'][:per_source]}" for i, s in enumerate(sources, start=1)
        )
        prompt = (
            f'Unterthema: "{subtopic}" (Teil des Lernthemas "{topic}").\n'
            f"Hier sind {len(sources)} Quellen-Auszüge:\n\n{excerpts}\n\n"
            "Aufgabe: Prüfe jede Quelle — passt sie zum Unterthema und wirkt sie seriös? Fasse NUR Informationen "
            "aus passenden Quellen zusammen, entferne Doppeltes, erfinde nichts dazu.\n"
            "Antworte auf Deutsch, genau in diesem Format:\n"
            "KERNPUNKTE:\n- <Kernaussage>\n(4 bis 7 Punkte)\n"
            "DETAILS:\n<2 bis 3 kurze Absätze mit den wichtigsten Erklärungen, Beispielen und Zusammenhängen>\n"
            "WIDERSPRÜCHE:\n- <wo sich Quellen widersprechen, mit Quellennummern> (sonst „- keine“)\n"
            "QUELLEN:\n1: gut | schwach | unpassend\n(eine Zeile pro Quelle)"
        )
        text = await self._llm(
            session, _EXTRACT_SYSTEM, prompt, timeout=remaining,
        ) if session is not None else None
        if not text:
            return self._mechanical_result(subtopic, sources, note="ohne LLM-Auswertung (Zeit/Modell)")
        return self._parse_extraction(text, sources)

    def _perplexity_usable(self) -> bool:
        try:
            return self.cloud is not None and self.cloud.is_usable("perplexity")
        except Exception:  # noqa: BLE001
            return False

    async def _ask_perplexity(self, topic: str, subtopic: str, timeout: float, session: LearnSession | None) -> dict | None:
        """Echte Websuche über Perplexity (nur wenn der Nutzer den Provider mit Key
        aktiviert hat) — als eine weitere Quelle neben den API-Quellen."""
        try:
            with policy_engine.agent_scope("learn"):  # Vertrag (28.1)
                result = await asyncio.wait_for(
                    asyncio.to_thread(
                        self.cloud.call_sync, "perplexity", None,
                        [{"role": "user", "content": f'Erkläre sachlich und mit Fakten: "{subtopic}" im Kontext von "{topic}". '
                                                     "Nenne die wichtigsten Punkte."}],
                        "Du recherchierst im Web und antwortest faktenbasiert auf Deutsch.", 700, timeout, "learn",
                    ),
                    timeout=timeout + 2,
                )
        except Exception as exc:  # noqa: BLE001 — Perplexity ist eine Zusatzquelle, kein Muss
            logger.debug("Perplexity-Quelle für '%s' übersprungen: %s", subtopic, exc)
            return None
        if session is not None:
            session.tokens["input"] += result["usage"]["input"]
            session.tokens["output"] += result["usage"]["output"]
            session.tokens["llm_calls"] += 1
        return {
            "title": f"Perplexity-Websuche: {subtopic}", "url": f"https://www.perplexity.ai/#{_slugify(subtopic)}",
            "text": result["text"], "origin": "perplexity",
            "retrieved_at": datetime.now().isoformat(timespec="seconds"),
        }

    @staticmethod
    def _dedupe_sources(sources: list[dict]) -> list[dict]:
        seen_urls, seen_hashes, out = set(), set(), []
        for source in sources:
            url = (source.get("url") or "").split("#")[0]
            digest = hashlib.sha1(re.sub(r"\W+", "", (source.get("text") or "")[:600].lower()).encode()).hexdigest()
            if (url and url in seen_urls) or digest in seen_hashes or len(source.get("text") or "") < 200:
                continue
            seen_urls.add(url)
            seen_hashes.add(digest)
            out.append(source)
        return out

    def _parse_extraction(self, text: str, sources: list[dict]) -> dict:
        headers = ("KERNPUNKTE", "DETAILS", "WIDERSPRÜCHE", "WIDERSPRUECHE", "QUELLEN")
        key_points = _bullets(_section(text, "KERNPUNKTE", headers))
        details = _section(text, "DETAILS", headers)
        conflict_block = _section(text, "WIDERSPRÜCHE", headers) or _section(text, "WIDERSPRUECHE", headers)
        contradictions = [c for c in _bullets(conflict_block) if not re.match(r"(?i)^(keine|none|-)\b", c)][:5]
        ratings: dict[int, str] = {}
        for m in re.finditer(r"(?im)^\s*\[?(\d+)\]?\s*[:.)\-]\s*\**\s*(gut|schwach|unpassend|irrelevant)", _section(text, "QUELLEN", headers)):
            ratings[int(m.group(1))] = m.group(2).lower()
        kept = [s for i, s in enumerate(sources, start=1) if ratings.get(i) not in ("unpassend", "irrelevant")]
        for i, source in enumerate(sources, start=1):
            source["quality"] = ratings.get(i, "ungeprüft")
        if not key_points and not details:
            # Modell hat das Format ignoriert — der Text selbst ist dann die Auswertung.
            details = text.strip()
            key_points = [_first_sentences(p, 1, 240) for p in details.split("\n\n")[:4] if p.strip()]
        details = re.sub(r"(?i)\b(?:KERNPUNKTE|QUELLEN|WIDERSPR(?:Ü|UE)CHE)\s*:.*", "", details, flags=re.S).strip()
        return {
            "key_points": key_points[:8],
            "details": details,
            "sources": kept or sources,
            "complete": bool(key_points or details),
            "note": "" if kept else "Quellen nur eingeschränkt passend",
            "contradictions": contradictions,
        }

    @staticmethod
    def _mechanical_result(subtopic: str, sources: list[dict], note: str = "") -> dict:
        """Ohne (rechtzeitige) LLM-Auswertung: die ersten Sätze der Quellen als
        Kernpunkte — markiert als unvollständig, nichts erfunden."""
        key_points = [_first_sentences(s.get("text", ""), 1, 240) for s in sources[:4]]
        details = "\n\n".join(_first_sentences(s.get("text", ""), 3, 600) for s in sources[:3])
        return {
            "key_points": [k for k in key_points if k],
            "details": details,
            "sources": sources,
            "complete": False,
            "note": note,
            "contradictions": [],
        }

    # ------------------------------------------------------------------
    # LLM-Aufrufe mit hartem Zeitlimit
    # ------------------------------------------------------------------
    def _usage_for(self, source: str | None) -> dict:
        try:
            if isinstance(source, str) and source.startswith("ollama-"):
                usage = self.router.local.last_usage()
            elif source == "claude":
                usage = self.router.llm.last_usage()
            elif isinstance(source, str) and source.startswith("cloud-"):
                usage = self.router.cloud.last_usage()
            else:
                usage = None
            return usage if isinstance(usage, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    async def _llm(self, session: LearnSession | None, system: str, prompt: str, timeout: float) -> str | None:
        """Ein ModelRouter-Aufruf (task_type "learn" -> llm_routing.learn, sonst
        default) mit hartem Zeitlimit. None bei Timeout/keinem Modell."""
        if session is not None:
            timeout = min(timeout, session.deadline_mono - time.monotonic() - SAVE_MARGIN_SECONDS)
        if timeout < MIN_LLM_SECONDS:
            return None
        # Harte Obergrenze: der Router hält timeout_seconds selbst ein; die kleine
        # Nachfrist darf höchstens einen Teil der Speicher-Reserve aufbrauchen —
        # die Deadline der Session wird so auch bei einem hängenden Aufruf gehalten.
        hard_limit = timeout + max(0.0, min(3.0, SAVE_MARGIN_SECONDS - 2.0))

        # „nur lokal“ (E.4): keine Cloud-Kette, auch nicht als Rückfall; sonst entscheidet die Datenschleuse
        local = {"local_only": True} if session is not None and session.mode == "local" else {}

        def _call():
            with policy_engine.agent_scope("learn"):  # Vertrag (28.1)
                result = self.router.ask(system, [{"role": "user", "content": prompt}], task_type="learn",
                                         timeout_seconds=timeout, **local)
            return result, self._usage_for(result.get("source") if isinstance(result, dict) else None)

        try:
            result, usage = await asyncio.wait_for(asyncio.to_thread(_call), timeout=hard_limit)
        except asyncio.TimeoutError:
            logger.info("Learn-LLM-Aufruf nach %.0fs abgebrochen (Deadline)", timeout)
            return None
        if session is not None:
            session.tokens["llm_calls"] += 1
            session.tokens["input"] += int(usage.get("input", 0) or 0)
            session.tokens["output"] += int(usage.get("output", 0) or 0)
        if not isinstance(result, dict) or result.get("source") == "fallback":
            return None
        return (result.get("text") or "").strip() or None

    # ------------------------------------------------------------------
    # Synthese
    # ------------------------------------------------------------------
    async def _synthesize_knowledge(self, topic: str, all_research_results: dict, session: LearnSession | None = None) -> dict:
        """Fasst alle Unterthemen zu einem Wissensstand zusammen:
        {"summary" (~300 Wörter), "key_points", "details" [{subtopic, text,
        key_points, status}], "sources", "key_concepts" [{name, explanation}],
        "flashcards" [{q, a}], "tags", "category", "synthesis": llm|mechanical}.
        Reicht die Restzeit nicht für einen LLM-Aufruf, wird mechanisch aus den
        Kernpunkten zusammengesetzt — lieber weniger Tiefe als zu spät."""
        knowledge = self._mechanical_knowledge(topic, all_research_results, session)
        if session is None:
            return knowledge
        remaining = session.deadline_mono - time.monotonic() - SAVE_MARGIN_SECONDS
        if remaining < MIN_SYNTHESIS_SECONDS or not any(r.get("key_points") for r in all_research_results.values()):
            session.notes.append("Synthese mechanisch (zu wenig Restzeit oder keine Kernpunkte)")
            return knowledge
        words = 300 if remaining >= FULL_SYNTHESIS_SECONDS else 150
        cards = 8 if remaining >= FULL_SYNTHESIS_SECONDS else 5
        overview = "\n\n".join(
            f"## {name}\n" + "\n".join(f"- {p}" for p in result.get("key_points", [])[:7])
            + "".join(f"\n- Widerspruch: {c}" for c in result.get("contradictions", [])[:3])
            for name, result in all_research_results.items() if result.get("key_points")
        )
        instruction = _RESULT_INSTRUCTIONS.get(session.result_type)
        result_part = (f"ERGEBNIS:\n<{RESULT_TYPES[session.result_type]}: {instruction}>\n" if instruction else "")
        prompt = (
            f'Lernthema: "{topic}". Du hast dazu recherchiert — hier die Ergebnisse je Unterthema:\n\n{overview}\n\n'
            "Erstelle daraus eine zusammenhängende Wissensbasis auf Deutsch, NUR aus diesen Ergebnissen, nichts erfinden.\n"
            "Antworte GENAU in diesem Format:\n"
            f"ZUSAMMENFASSUNG:\n<zusammenhängender Fließtext, ca. {words} Wörter>\n"
            "SCHLÜSSELKONZEPTE:\n- **<Begriff>**: <ein Satz Erklärung>\n(5 bis 8 Konzepte)\n"
            "KATEGORIE: <ein Wort, z.B. Programmierung, Physik, Finanzen>\n"
            "TAGS: <3 bis 5 kurze Schlagwörter, kommagetrennt>\n"
            f"KARTEIKARTEN:\nF: <Frage>\nA: <Antwort>\n({cards} Frage-Antwort-Paare)\n"
            f"{result_part}"
            "UNSICHERHEITEN:\n- <was die Quellen offen lassen oder nur schwach belegen> (1 bis 4 Punkte, sonst „- keine“)"
        )
        session.status, session.phase_label = "synthesizing", "Wissen wird zusammengefasst"
        self._broadcast_progress(session)
        text = await self._llm(session, _SUMMARY_SYSTEM, prompt, timeout=remaining)
        if not text:
            session.notes.append("Synthese mechanisch (LLM nicht rechtzeitig fertig)")
            return knowledge
        return self._merge_llm_synthesis(knowledge, text)

    def _mechanical_knowledge(self, topic: str, results: dict, session: LearnSession | None) -> dict:
        details, sources, key_points, contradictions = [], [], [], []
        status_by_name = {s["name"]: s for s in (session.subtopics if session else [])}
        for name, result in results.items():
            info = status_by_name.get(name, {})
            details.append({
                "subtopic": name, "text": result.get("details", ""), "key_points": result.get("key_points", []),
                "status": info.get("status", "done" if result.get("complete") else "incomplete"),
                "note": result.get("note") or info.get("note", ""),
            })
            key_points.extend(result.get("key_points", [])[:2])
            contradictions.extend({"subtopic": name, "text": c} for c in result.get("contradictions", []))
            for source in result.get("sources", []):
                sources.append({
                    "title": source.get("title", ""), "url": source.get("url", ""),
                    "retrieved_at": source.get("retrieved_at", ""), "origin": source.get("origin", ""),
                    "quality": source.get("quality", "ungeprüft"), "subtopic": name,
                })
        summary_parts = [
            f"{d['subtopic']}: {' '.join(d['key_points'][:2])}" for d in details if d["key_points"]
        ]
        concepts = [
            {"name": d["subtopic"], "explanation": _first_sentences(d["key_points"][0], 1, 220)}
            for d in details if d["key_points"]
        ][:8]
        flashcards = [{"q": f"Was ist wichtig bei: {c['name']}?", "a": c["explanation"]} for c in concepts][:10]
        domain = session.domain if session else "allgemein"
        return {
            "summary": " ".join(summary_parts) or f"Zu {topic} konnte ich in der verfügbaren Zeit kaum etwas auswerten.",
            "key_points": key_points[:12],
            "details": details,
            "sources": sources,
            "key_concepts": concepts,
            "flashcards": flashcards,
            "tags": [t for t in (_tag(w) for w in _content_words(topic)) if t][:4],
            "category": {"technik": "technik", "wissenschaft": "wissenschaft", "wirtschaft": "wirtschaft"}.get(domain, "wissen"),
            "synthesis": "mechanical",
            "contradictions": contradictions[:10],
            "uncertainties": [],   # Modell-Einschätzung; die nachprüfbaren kommen in _finish dazu
            "result": "",          # Ergebnisart außer Zusammenfassung (E.4)
        }

    @staticmethod
    def _merge_llm_synthesis(knowledge: dict, text: str) -> dict:
        headers = ("ZUSAMMENFASSUNG", "SCHLÜSSELKONZEPTE", "SCHLUESSELKONZEPTE", "KATEGORIE", "TAGS", "KARTEIKARTEN",
                   "ERGEBNIS", "UNSICHERHEITEN")
        summary = _section(text, "ZUSAMMENFASSUNG", headers)
        result_text = _section(text, "ERGEBNIS", headers)
        doubts = [d for d in _bullets(_section(text, "UNSICHERHEITEN", headers)) if not re.match(r"(?i)^(keine|none)\b", d)]
        concepts_block = _section(text, "SCHLÜSSELKONZEPTE", headers) or _section(text, "SCHLUESSELKONZEPTE", headers)
        concepts = []
        for item in _bullets(concepts_block):
            m = re.match(r"^\*{0,2}(.+?)\*{0,2}\s*[:–—-]\s+(.+)$", item)
            if m:
                concepts.append({"name": m.group(1).strip(" *"), "explanation": m.group(2).strip()})
        category = _section(text, "KATEGORIE", headers).splitlines()[0:1]
        tags_line = _section(text, "TAGS", headers).splitlines()[0:1]
        cards_block = _section(text, "KARTEIKARTEN", headers)
        cards, question = [], None
        for line in cards_block.splitlines():
            q = re.match(r"^\s*(?:\d+[.)]\s*)?(?:F|Frage|Q)\s*[:.]\s*(.+)$", line, re.I)
            a = re.match(r"^\s*(?:A|Antwort)\s*[:.]\s*(.+)$", line, re.I)
            if q:
                question = q.group(1).strip()
            elif a and question:
                cards.append({"q": question, "a": a.group(1).strip()})
                question = None
        merged = dict(knowledge)
        if len(summary) >= 80:
            merged["summary"] = summary
            merged["synthesis"] = "llm"
        if len(concepts) >= 3:
            merged["key_concepts"] = concepts[:10]
        if category and category[0].strip():
            merged["category"] = category[0].strip(" .#*").lower()[:40]
        if tags_line and tags_line[0].strip():
            tags = [_tag(t) for t in re.split(r"[,;]", tags_line[0])]
            merged["tags"] = [t for t in tags if t][:6] or knowledge["tags"]
        if len(cards) >= 3:
            merged["flashcards"] = (cards + [c for c in knowledge["flashcards"] if c not in cards])[:10]
        if len(result_text) >= 40:
            merged["result"] = result_text
        if doubts:
            merged["uncertainties"] = list(knowledge.get("uncertainties", [])) + doubts[:4]
        return merged

    # ------------------------------------------------------------------
    # Abschluss
    # ------------------------------------------------------------------
    async def _finish(self, session: LearnSession, cancelled: bool) -> None:
        results = {s["name"]: session.results[s["name"]] for s in session.subtopics if s["name"] in session.results}
        has_content = any(r.get("key_points") or r.get("sources") for r in results.values())
        if not has_content:
            session.status = "cancelled" if cancelled else "failed"
            session.phase_label = "Abgebrochen" if cancelled else "Keine brauchbaren Quellen gefunden"
            await asyncio.to_thread(self._write_session_file, session)
            message = (f"Lern-Session zu {session.topic} abgebrochen — es war noch nichts zum Speichern da." if cancelled
                       else f"Zu {session.topic} habe ich in der Zeit keine brauchbaren Quellen gefunden.")
            self.last_result = {"topic": session.topic, "status": session.status, "message": message}
            self._broadcast({"type": "learn_failed", "topic": session.topic, "message": message})
            self_optimize.log_event("learn_session", event="finished", session_id=session.id, topic=session.topic,
                                    status=session.status)
            if not cancelled:
                await asyncio.to_thread(self._send_telegram, f"🎓 Lern-Session {session.topic}: {message}")
            return

        if cancelled:
            knowledge = self._mechanical_knowledge(session.topic, results, session)
        else:
            knowledge = await self._synthesize_knowledge(session.topic, results, session=session)
        session.status, session.phase_label = "saving", "Skill wird gespeichert"
        self._broadcast_progress(session)
        incomplete = [s["name"] for s in session.subtopics if s["status"] != "done"]
        self._complete_assessment(session, knowledge)
        final_status = "cancelled" if cancelled else ("partial" if incomplete else "complete")
        metadata = self._session_metadata(session, knowledge, final_status, incomplete)
        await asyncio.to_thread(self._save_skill_to_vault, session.topic, knowledge, metadata)
        session.status = "cancelled" if cancelled else ("partial" if incomplete else "done")
        session.phase_label = {"cancelled": "Abgebrochen — Teilergebnis gespeichert",
                               "partial": "Fertig (teilweise unvollständig)", "done": "Fertig"}[session.status]
        await asyncio.to_thread(self._write_session_file, session)
        self._invalidate_skills()
        await asyncio.to_thread(self._project_skill, session.topic, metadata)
        duration_actual = time.monotonic() - session.started_mono
        await self._notify_completion(session.topic, knowledge["summary"], duration_actual, session=session, knowledge=knowledge)

    @staticmethod
    def _complete_assessment(session: LearnSession, knowledge: dict) -> None:
        """E.4: nachprüfbare Unsicherheiten vor die Modell-Einschätzung stellen und
        eine fehlende Ergebnisart mechanisch aus dem Recherchierten bauen (nichts erfunden)."""
        found = []
        for sub in session.subtopics:
            if sub["status"] != "done":
                found.append(f"{sub['name']}: nicht fertig recherchiert" + (f" ({sub['note']})" if sub.get("note") else ""))
            elif int(sub.get("sources") or 0) <= 1:
                found.append(f"{sub['name']}: nur eine Quelle — nicht gegengeprüft")
        weak = [s["title"] for s in knowledge.get("sources", []) if s.get("quality") == "schwach"]
        if weak:
            found.append("Schwach bewertete Quellen: " + ", ".join(weak[:3]))
        if knowledge.get("synthesis") != "llm":
            found.append("Ohne Modell-Auswertung zusammengesetzt — Auszüge aus den Quellen, nicht geprüft")
        merged: list[str] = []
        for item in found + list(knowledge.get("uncertainties", [])):
            if item and item not in merged:
                merged.append(item)
        knowledge["uncertainties"] = merged[:10]
        knowledge.setdefault("contradictions", [])
        kind = session.result_type
        if kind == "summary" or knowledge.get("result"):
            return
        details = [d for d in knowledge.get("details", []) if d.get("key_points") or d.get("text")]
        if kind == "plan":
            lines = [f"{i}. {d['subtopic']}: " + (d["key_points"][0] if d.get("key_points") else "Grundlagen lesen")
                     for i, d in enumerate(details, start=1)]
        elif kind == "glossary":
            lines = [f"- **{c['name']}**: {c['explanation']}" for c in knowledge.get("key_concepts", [])]
        elif kind == "exercises":
            lines = [f"{i}. {c['q']}" for i, c in enumerate(knowledge.get("flashcards", [])[:6], start=1)]
            if lines:
                lines.append("\nLösungen stehen in den Karteikarten.")
        else:  # report
            lines = [f"**{d['subtopic']}.** " + (_first_sentences(d.get("text", ""), 3, 600)
                                                    or " ".join(d.get("key_points", [])[:3])) for d in details]
        knowledge["result"] = "\n".join(lines).strip()

    def _project_skill(self, topic: str, metadata: dict) -> None:
        """Builder Projection System (2026-10-29): die abgeschlossene Session aufs Display — overview.md als Dokument,
        dazu Quellen je Unterthema als Diagramm (Warteschlange), Token-Verbrauch in der Unterzeile. Nur mit
        verbundenem Display und `projection.auto`; Fehler stören das Speichern nie (Regel 4)."""
        projection = getattr(self, "projection", None)
        if projection is None or not (projection.enabled and projection.auto) or not projection.display_connected():
            return
        try:
            from backend.services.sketch_service import chart_spec

            skill_dir = self._skill_dir(metadata.get("slug") or _slugify(topic) or "skill")
            overview_path = skill_dir / "overview.md" if skill_dir is not None else None
            if overview_path is None or not overview_path.is_file():
                return
            subtopics = metadata.get("subtopics", [])
            tokens = metadata.get("tokens", {})
            caption = (f"{len(subtopics)} Unterthemen · {metadata.get('sources_count', 0)} Quellen · "
                       f"{tokens.get('input', 0)} + {tokens.get('output', 0)} Token · "
                       f"{tokens.get('llm_calls', 0)} Modellaufrufe")
            projection.project("markdown", overview_path.read_text(encoding="utf-8", errors="replace"),
                               title=f"Gelernt: {topic}", caption=caption, origin="learn")
            values = [(s.get("name", "?"), len(s["sources"]) if isinstance(s.get("sources"), list) else s.get("sources", 0))
                      for s in subtopics]
            spec = chart_spec(values, "", "Quellen")
            if spec:
                projection.queue_projection("chart", spec, title=f"{topic}: Quellen je Unterthema", caption=caption,
                                            origin="learn")
        except Exception as exc:  # noqa: BLE001
            logger.debug("Lern-Session nicht projiziert: %s", exc)

    def _session_metadata(self, session: LearnSession, knowledge: dict, status: str, incomplete: list[str]) -> dict:
        return {
            "topic": session.topic,
            "slug": session.slug,
            "session_id": session.id,
            "learned_at": datetime.now().isoformat(timespec="seconds"),
            "started_at": datetime.fromtimestamp(session.started_at).isoformat(timespec="seconds"),
            "duration_minutes_planned": session.duration_minutes,
            "duration_seconds_actual": round(time.monotonic() - session.started_mono, 1),
            "depth": session.depth,
            "domain": session.domain,
            "status": status,
            "subtopics": [
                {"name": s["name"], "status": s["status"], "sources": s["sources"], "budget_seconds": s["budget_seconds"],
                 "used_seconds": s["used_seconds"], **({"note": s["note"]} if s.get("note") else {})}
                for s in session.subtopics
            ],
            "incomplete_subtopics": incomplete,
            "sources_count": len(knowledge["sources"]),
            "tokens": dict(session.tokens),
            "tags": knowledge["tags"],
            "category": knowledge["category"],
            "key_concepts": [c["name"] for c in knowledge["key_concepts"]],
            "synthesis": knowledge["synthesis"],
            "notes": list(session.notes),
            # E.4 / 8.1: Recherche ist Einschätzung, kein bestätigter Fakt — geht nicht ins Faktengedächtnis
            "assessment": ASSESSMENT_LABEL,
            "confirmed": False,
            "result_type": session.result_type,
            "sources_allowed": list(session.sources),
            "mode": session.mode,
            "uncertainties": list(knowledge.get("uncertainties", [])),
            "contradictions": list(knowledge.get("contradictions", [])),
        }

    def _save_skill_to_vault(self, topic: str, synthesized_knowledge: dict, session_metadata: dict) -> dict:
        """Schreibt /Skills/<slug>/ overview.md, details.md, sources.md, meta.json,
        flashcards.md. Eine ältere Version desselben Skills wandert vorher nach
        /Skills/.trash/ (nichts geht verloren). Gibt {Datei: vault-relativer Pfad}."""
        slug = session_metadata.get("slug") or _slugify(topic) or "skill"
        skill_dir = self._skill_dir(slug)
        if skill_dir is None:
            return {}
        if (skill_dir / "meta.json").is_file():
            backup = skill_dir.parent / TRASH_DIR / f"{slug}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            try:
                backup.mkdir(parents=True, exist_ok=True)
                for name in ("overview.md", "details.md", "sources.md", "meta.json", "flashcards.md"):
                    if (skill_dir / name).is_file():
                        shutil.copy2(skill_dir / name, backup / name)
            except OSError as exc:
                logger.warning("Alte Skill-Version konnte nicht gesichert werden: %s", exc)
        k = synthesized_knowledge
        learned = datetime.fromisoformat(session_metadata["learned_at"])
        minutes = max(1, int(round(session_metadata["duration_seconds_actual"] / 60)))
        rel = f"{SKILLS_DIR}/{slug}"
        tags = " ".join(f"#{t}" for t in ["skill", _tag(topic), _tag(k["category"])] + k["tags"] if t)
        tags = " ".join(dict.fromkeys(tags.split()))
        concept_lines = "\n".join(f"- **{c['name']}**: {c['explanation']}" for c in k["key_concepts"]) or "- (keine)"
        point_lines = "\n".join(f"- {p}" for p in k["key_points"]) or "- (keine)"
        incomplete = session_metadata.get("incomplete_subtopics") or []
        warning = ""
        if session_metadata["status"] != "complete":
            reason = "abgebrochen" if session_metadata["status"] == "cancelled" else "Zeit abgelaufen"
            warning = f"\n> [!warning] Unvollständig ({reason}): {', '.join(incomplete) or '—'}\n"
        result_type = normalize_result_type(session_metadata.get("result_type"))
        allowed = [SOURCE_KINDS[s] for s in session_metadata.get("sources_allowed", list(SOURCE_KINDS)) if s in SOURCE_KINDS]
        mode = MODES[normalize_mode(session_metadata.get("mode"))]
        result_section = (f"## {RESULT_TYPES[result_type]}\n{(k.get('result') or '').strip() or '- (nichts auswertbar)'}\n\n"
                          if result_type != "summary" else "")
        doubt_lines = "\n".join(f"- {u}" for u in k.get("uncertainties", [])) or "- keine erkannt"
        conflict_lines = "\n".join(f"- {c['subtopic']}: {c['text']}" for c in k.get("contradictions", [])) or "- keine erkannt"
        overview = (
            f"# {topic} — Trinity Skill\n"
            f"*Gelernt am: {learned.strftime('%d.%m.%Y')} | Dauer: {minutes}min | Tiefe: {session_metadata['depth']}*\n"
            f"{warning}\n"
            f"> [!note] {ASSESSMENT_LABEL}\n"
            "> Eigene Recherche, nicht bestätigt: keine bestätigten Fakten, geht nicht ins Faktengedächtnis.\n\n"
            f"*Ergebnisart: {RESULT_TYPES[result_type]} | Erlaubte Quellen: {', '.join(allowed) or '—'} | "
            f"Betriebsmodell: {mode}*\n\n"
            f"## Zusammenfassung\n{k['summary'].strip()}\n\n"
            f"{result_section}"
            f"## Schlüsselkonzepte\n{concept_lines}\n\n"
            f"## Kernpunkte\n{point_lines}\n\n"
            f"## Unsicherheiten\n{doubt_lines}\n\n"
            f"## Widersprüche\n{conflict_lines}\n\n"
            f"Siehe auch: [[{rel}/details|Details]] · [[{rel}/flashcards|Karteikarten]] · [[{rel}/sources|Quellen]]\n\n"
            f"## Tags\n{tags}\n"
        )
        detail_parts = [f"# {topic} — Details\n"]
        for d in k["details"]:
            flag = "" if d["status"] == "done" else f" *(unvollständig{': ' + d['note'] if d.get('note') else ''})*"
            points = "\n".join(f"- {p}" for p in d["key_points"])
            detail_parts.append(
                f"## {d['subtopic']}{flag}\n\n{d['text'].strip() or '_Keine Details ausgewertet._'}\n"
                + (f"\n### Kernpunkte\n{points}\n" if points else "")
            )
        source_lines = [f"# Quellen — {topic}\n"]
        for s in k["sources"]:
            stamp = s.get("retrieved_at", "")
            try:
                stamp = datetime.fromisoformat(stamp).strftime("%d.%m.%Y %H:%M")
            except (TypeError, ValueError):
                pass
            quality = f" · Bewertung: {s['quality']}" if s.get("quality") and s["quality"] != "ungeprüft" else ""
            source_lines.append(f"- [{s['title'] or s['url']}]({s['url']}) — abgerufen am {stamp} · "
                                f"Unterthema: {s['subtopic']} · Quelle: {s['origin']}{quality}")
        cards = [f"# Karteikarten — {topic}\n"]
        for i, card in enumerate(k["flashcards"], start=1):
            cards.append(f"### {i}. {card['q']}\n{card['a']}\n")
        files = {
            "overview.md": overview,
            "details.md": "\n".join(detail_parts),
            "sources.md": "\n".join(source_lines) + "\n",
            "flashcards.md": "\n".join(cards),
            # Ein neu gelernter, vorher aktivierter Skill bleibt aktiviert.
            "meta.json": json.dumps({**session_metadata, **({"pinned": True} if slug in self._pinned else {})},
                                    ensure_ascii=False, indent=2) + "\n",
        }
        written = {}
        try:
            skill_dir.mkdir(parents=True, exist_ok=True)
            for name, content in files.items():
                (skill_dir / name).write_text(content, encoding="utf-8")
                written[name] = f"{rel}/{name}"
        except OSError as exc:
            logger.error("Skill '%s' konnte nicht im Vault gespeichert werden: %s", topic, exc)
        logger.info("Skill gespeichert: %s (%s Dateien)", rel, len(written))
        return written

    def _write_session_file(self, session: LearnSession) -> None:
        skill_dir = self._skill_dir(session.slug)
        if skill_dir is None:
            return
        lines = [
            f"# Lern-Session: {session.topic}\n",
            f"- Gestartet: {datetime.fromtimestamp(session.started_at).strftime('%d.%m.%Y %H:%M:%S')}",
            f"- Geplante Dauer: {duration_label(session.duration_minutes)}",
            f"- Tiefe: {DEPTHS[session.depth]['label']} ({session.depth})",
            f"- Status: {session.phase_label} ({session.status})",
        ]
        if session.finished_at:
            lines.append(f"- Beendet: {datetime.fromtimestamp(session.finished_at).strftime('%d.%m.%Y %H:%M:%S')}")
        if session.subtopics:
            lines.append(f"\n## Lernplan (Bereich: {session.domain})\n")
            for sub in session.subtopics:
                used = f", {sub['used_seconds']:.0f}s gebraucht" if sub["used_seconds"] else ""
                note = f" — {sub['note']}" if sub.get("note") else ""
                lines.append(f"- [{'x' if sub['status'] == 'done' else ' '}] {sub['name']} "
                             f"(Budget {sub['budget_seconds']:.0f}s{used}, {sub['status']}){note}")
        if session.notes:
            lines.append("\n## Hinweise\n")
            lines.extend(f"- {n}" for n in session.notes)
        try:
            skill_dir.mkdir(parents=True, exist_ok=True)
            (skill_dir / "session.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError as exc:
            logger.warning("session.md für '%s' nicht schreibbar: %s", session.topic, exc)

    async def _notify_completion(
        self, topic: str, summary: str, duration_actual: float, session: LearnSession | None = None,
        knowledge: dict | None = None,
    ) -> None:
        """Gesprochen (TTSService über TrinityCore.say_when_idle — nie ins offene
        Mikrofon), Telegram mit Zusammenfassung + "Was ich jetzt kann", HUD-Karte
        "🎓 Skill erworben". Jede Stufe für sich abgesichert (Regel 4)."""
        knowledge = knowledge or {}
        minutes = max(1, int(round(duration_actual / 60)))
        concepts = [c["name"] for c in knowledge.get("key_concepts", [])][:6]
        status = session.status if session else "done"
        incomplete = [s["name"] for s in session.subtopics if s["status"] != "done"] if session else []
        spoken = f"Ich bin fertig mit dem Lernen von {topic}. {_first_sentences(summary, 2, 350)}"
        if status == "cancelled":
            spoken = f"Lernen von {topic} abgebrochen — ich habe gespeichert, was ich bis dahin hatte."
        if self.speak_fn is not None:
            try:
                self.speak_fn(spoken)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Sprachausgabe der Lern-Zusammenfassung fehlgeschlagen: %s", exc)
        can_do = "\n".join(f"• {c}" for c in concepts) or "• (noch nichts Greifbares)"
        telegram_text = (
            f"🎓 Skill erworben: {topic}\n⏱ {minutes} min · Tiefe: {DEPTHS[session.depth]['label'] if session else ''}"
            + (f"\n⚠️ Unvollständig: {', '.join(incomplete)}" if incomplete else "")
            + f"\n{ASSESSMENT_LABEL}: eigene Recherche, nicht bestätigt"
            + f"\n\n{summary.strip()[:1800]}\n\nWas ich jetzt kann:\n{can_do}"
        )
        await asyncio.to_thread(self._send_telegram, telegram_text[:3900])
        result = {
            "topic": topic,
            "slug": session.slug if session else _slugify(topic),
            "status": status,
            "summary": summary.strip()[:1200],
            "key_concepts": concepts,
            "incomplete_subtopics": incomplete,
            "duration_minutes": minutes,
            "learned_at": datetime.now().isoformat(timespec="seconds"),
            "assessment": ASSESSMENT_LABEL,
            "result_type": session.result_type if session else "summary",
            "result_label": RESULT_TYPES[session.result_type if session else "summary"],
            "uncertainties": list(knowledge.get("uncertainties", []))[:5],
            "contradictions": [c["text"] if isinstance(c, dict) else str(c)
                               for c in knowledge.get("contradictions", [])][:3],
        }
        self.last_result = result
        self._broadcast({"type": "learn_complete", **result})
        self_optimize.log_event(
            "learn_session", event="finished", session_id=session.id if session else "", topic=topic, status=status,
            duration_seconds=round(duration_actual, 1), incomplete=incomplete,
            tokens=dict(session.tokens) if session else {},
        )

    def _send_telegram(self, text: str) -> bool:
        if self.telegram is None:
            return False
        try:
            return bool(self.telegram.send_message_sync(text))
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Telegram-Nachricht (Learn Mode) fehlgeschlagen: %s", exc)
            return False
