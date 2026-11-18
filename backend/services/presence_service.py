"""PresenceService — die Schicht, die immer mit dem Nutzer spricht (Nutzer-Auftrag 2026-10-31).

Trinity arbeitet im Hintergrund (TaskManager, Worker-Schicht) und bleibt trotzdem ansprechbar: Diese Schicht kennt
den Stand jeder laufenden Aufgabe, beantwortet Fragen dazu, nimmt Steuerbefehle an („Stopp“, „Pause“, „Weiter“,
„Wie weit bist du?“), erzählt von Meilensteinen und vom Ergebnis — nie mitten in einem Zug, nie ins offene
Mikrofon (TrinityCore.say_when_idle), nie mit „Ich bin gerade beschäftigt“.

Gespräche laufen weiter über TrinityCore.handle_user_text mit allen Schutzschritten; diese Schicht liefert dafür
- `quick_answer()`: läuft etwas im Hintergrund, beantwortet Groq (Ziel-Architektur Rolle 5) auch längere
  allgemeine Fragen — das lokale Modell ist dann oft mit der Aufgabe belegt. Persönliches bleibt lokal (dieselben
  Regeln und Jev wie der Schnellweg), Groq sieht weder Gedächtnis noch Verlauf (Datenschleuse, Regel 11), nur den
  Stand der Aufgaben. Timeout `presence.groq_timeout_seconds` (3 s), danach lokal.
- `context_block()`: derselbe Stand als Absatz für den lokalen System-Prompt.

Regel 9: `presence.enabled: false` schaltet die Schicht ab — Trinity verhält sich dann wie vorher (jede Aufgabe im
Zug). Regel 4: jeder Fehler hier endet still in der Vorlage oder im lokalen Weg.
"""
from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from datetime import datetime
from typing import Any, Callable

from backend.services import language
from backend.services.config import get as cfg_get
from backend.services.data_gate import register_safe_system_prompt
from backend.services.task_manager import (
    BLOCKED,
    CANCELLED,
    COMPLETED,
    FAILED,
    PAUSED,
    TaskManager,
    TaskStatus,
    TaskUpdate,
    failure_text,
    type_icon,
    type_label,
)

logger = logging.getLogger("trinity.presence")

DEFAULTS = {
    "enabled": True,
    # Diese Intents laufen als Hintergrund-Aufgabe (TrinityCore.process_turn). Lernen, gründliches Nachdenken,
    # Selbstentwicklung und Trainingslager liefen schon vorher im Hintergrund und melden sich immer beim TaskManager.
    "background_intents": ["research", "code", "image_gen", "vision", "project"],
    # So lange wartet ein Zug auf das Ergebnis, bevor er „dauert einen Moment“ sagt und frei wird. Schnelle
    # Ergebnisse kommen so weiter als eine Antwort ohne Zwischensatz.
    "inline_wait_seconds": 1.5,
    # Dashboard-Chat und Trinity Connect (kein Broadcast-Weg zurück): so lange wartet der Zug auf das Ergebnis
    "sync_wait_seconds": 300,
    "groq_timeout_seconds": 3.0,
    "speak_milestones": True,
    "milestone_check_seconds": 5,
    "milestone_min_gap_seconds": 90,
    "phrase_with_groq": True,
    "telegram_after_seconds": 120,
    "update_interval_seconds": 2,
}

# Verbphrase je Aufgabentyp für Sätze wie „Ich recherchiere gerade …“
_DOING_DE = {
    "learn": "Ich lerne gerade {s}",
    "research": "Ich recherchiere gerade „{s}“",
    "codegen": "Ich schreibe gerade Code ({s})",
    "self_develop": "Ich arbeite an meiner Selbstentwicklung",
    "challenge": "Ich bin im Trainingslager",
    "deep": "Ich denke gründlich über „{s}“ nach",
    "image_gen": "Ich male gerade ein Bild ({s})",
    "vision": "Ich schaue mir deinen Bildschirm an",
    "file_analysis": "Ich lese gerade {s}",
    "projection": "Ich bereite gerade die Anzeige vor ({s})",
    "indexing": "Ich indexiere gerade meinen Code",
}
_DOING_EN = {
    "learn": "I'm learning {s}",
    "research": "I'm researching “{s}”",
    "codegen": "I'm writing code ({s})",
    "self_develop": "I'm working on my self-development",
    "challenge": "I'm in the training camp",
    "deep": "I'm thinking hard about “{s}”",
    "image_gen": "I'm drawing an image ({s})",
    "vision": "I'm looking at your screen",
    "file_analysis": "I'm reading {s}",
    "projection": "I'm preparing the display ({s})",
    "indexing": "I'm indexing my code",
}
_ACK_DE = {
    "research": "Ich recherchiere „{s}“ — dauert einen Moment. Frag mich ruhig solange was anderes.",
    "codegen": "Ich schreib dir das — dauert einen Moment. Du kannst mich solange alles fragen.",
    "image_gen": "Ich male das Bild — das dauert etwas. Frag ruhig weiter.",
    "vision": "Ich schau mir deinen Bildschirm an — einen Moment.",
    "projection": "Ich bereite das fürs Display vor — einen Moment.",
}
_ACK_EN = {
    "research": "I'm researching “{s}” — give me a moment. Feel free to ask me something else meanwhile.",
    "codegen": "I'm writing that for you — give me a moment. You can ask me anything meanwhile.",
    "image_gen": "I'm drawing the image — that takes a bit. Keep talking to me.",
    "vision": "I'm looking at your screen — one moment.",
    "projection": "I'm preparing that for the display — one moment.",
}

# Ziel-Wörter in Steuerbefehlen („brich das Lernen ab“, „pause the research“)
_TARGETS = [
    ("learn", r"lern\w*|learn\w*"),
    ("research", r"recherch\w*|research\w*|suche"),
    ("codegen", r"code|programm\w*|funktion|skript"),
    ("image_gen", r"bild\w*|image|picture|malen"),
    ("self_develop", r"selbst-?entwicklung\w*|selbst-?optimierung\w*|self-?dev\w*"),
    ("deep", r"nachdenk\w*|denken|think\w*"),
    ("challenge", r"trainingslager|herausforderung\w*|challenge\w*"),
    ("file_analysis", r"datei\w*|file\w*|pdf"),
    ("projection", r"anzeige|projektion\w*|display|skizze"),
    ("vision", r"bildschirm\w*|screen\w*"),
]
_TARGET_RE = re.compile(r"\b(?:" + "|".join(f"(?P<{name}>{pattern})" for name, pattern in _TARGETS) + r")\b",
                        re.IGNORECASE)
_LEAD = r"^\s*(?:(?:hey|ok(?:ay)?|na)\s+)?(?:trinity[,!]?\s+)?(?:bitte\s+|please\s+)?"
_TAIL = r"(?:\s+bitte|\s+please|\s+jetzt|\s+now|\s+sofort)?\s*[.!?]*\s*$"
_ANY_TARGET = r"(?:\s+(?:das|die|den|dem|deine?n?|mit\s+(?:dem|der|den)|the|your|with\s+the|zu)?\s*[\w-]+){0,3}"
_CANCEL_RE = re.compile(
    _LEAD + r"(?:stopp?e?|halt|abbrechen|beende|cancel|abort|stop|hör\s+auf|hoer\s+auf|lass\s+(?:es|das)\s+sein|"
    r"brich" + _ANY_TARGET + r"\s+ab|hör\s+auf\s+(?:mit\s+\w+\s+)?\w*|stop\s+\w+ing)" + _ANY_TARGET + r"(?:\s+ab)?"
    + _TAIL, re.IGNORECASE)
_BARE_STOP_RE = re.compile(_LEAD + r"(?:stopp?|halt|stop|hör\s+auf|hoer\s+auf)(?:\s+damit)?" + _TAIL, re.IGNORECASE)
_PAUSE_RE = re.compile(
    _LEAD + r"(?:pause|pausier\w*|pausiere|mach\s+(?:mal\s+)?(?:eine\s+|kurz\s+)?pause|pause\s+it|pause\s+that|"
    r"leg\s+(?:das|die|den)\s+[\w-]+\s+auf\s+eis|halt\s+(?:das|die|den)\s+[\w-]+\s+an)" + _ANY_TARGET + _TAIL,
    re.IGNORECASE)
_RESUME_RE = re.compile(
    _LEAD + r"(?:weiter|weitermachen|mach\s+weiter|fortsetzen|fahr\s+fort|setz\w*\s+(?:das|die|den)?\s*[\w-]*\s*fort|"
    r"resume|continue|go\s+on|carry\s+on|keep\s+going)" + _ANY_TARGET + r"(?:\s+fort)?" + _TAIL, re.IGNORECASE)
_STATUS_RE = re.compile(
    _LEAD + r"(?:wie\s+weit\s+bist\s+du|was\s+machst\s+du\s+(?:gerade|grad|im\s+moment|da|eigentlich)|"
    r"woran\s+arbeitest\s+du|was\s+läuft\s+(?:gerade|im\s+hintergrund)|was\s+laeuft|status|"
    r"wie\s+läuft(?:'s|\s+es)|wie\s+lange\s+(?:dauert|brauchst)\s+(?:es|das|du)\s+noch|bist\s+du\s+(?:bald|schon)\s+fertig|"
    r"how\s+far\s+along\s+are\s+you|what\s+are\s+you\s+(?:doing|working\s+on)|how(?:'s|\s+is)\s+it\s+going|"
    r"how\s+much\s+longer|are\s+you\s+done\s+yet|what(?:'s|\s+is)\s+running)" + _ANY_TARGET + _TAIL, re.IGNORECASE)
# Grenztest 2026-11-02 (echt, t05): „Läuft gerade noch eine Aufgabe?“ nach einem Stopp — ohne laufende Aufgabe gab die
# Schicht keine Auskunft, Groq antwortete „Ich kann das gerade nicht prüfen“. Ja/Nein-Fragen nach Arbeit im Hintergrund
# beantwortet die Schicht immer (auch „nichts läuft“).
_ANY_TASK_RE = re.compile(
    _LEAD + r"(?:(?:läuft|laeuft)\s+(?:(?:bei\s+dir|gerade|grad|jetzt|noch|denn|momentan)\s+)*"
    r"(?:eine?|irgendeine?|etwas|was|irgendwas|irgendetwas)\s*(?:aufgabe|auftrag|job|task)?(?:\s+im\s+hintergrund)?|"
    r"ist\s+(?:(?:bei\s+dir|gerade|grad|noch|momentan)\s+)*(?:irgend)?(?:etwas|was)\s+am\s+laufen|"
    r"machst\s+du\s+(?:(?:gerade|grad|noch|momentan)\s+)*(?:irgend)?(?:etwas|was)\s+im\s+hintergrund|"
    r"arbeitest\s+du\s+(?:(?:gerade|grad|noch|momentan)\s+)*an\s+(?:etwas|was|einer\s+aufgabe)|"
    r"bist\s+du\s+(?:(?:gerade|grad|noch|momentan)\s+)*(?:beschäftigt|beschaeftigt)|"
    r"(?:is\s+)?anything\s+(?:still\s+)?running|are\s+you\s+(?:still\s+)?(?:busy|working\s+on\s+something))"
    + _TAIL, re.IGNORECASE)
# Zieldatei 30.6 (globaler Kill Switch): „Stopp alles“, „Alles anhalten“, „Not-Aus“, „Stop everything“
_STOP_ALL_RE = re.compile(
    _LEAD + r"(?:(?:stopp?e?|halte?|beende|stop|cancel|abort)\s+(?:alles|everything|all)(?:\s+an)?|brich\s+alles\s+ab|"
    r"alles\s+(?:stoppen|anhalten|abbrechen|beenden)|h(?:ö|oe)r\s+mit\s+allem\s+auf|not-?\s?aus|not-?stopp?|"
    r"emergency\s+stop|kill\s*-?\s*switch)" + _TAIL, re.IGNORECASE)


def halt_command(text: str, halted: bool) -> str | None:
    """Kill Switch per Sprache/Chat: "stop" für „alles stoppen“, "resume" für „weiter“ — Letzteres nur, solange
    Trinity angehalten ist. Gilt unabhängig von presence.enabled und davon, ob gerade Aufgaben laufen."""
    value = str(text or "")
    if len(value.split()) > CONTROL_MAX_WORDS:
        return None
    if _STOP_ALL_RE.match(value):
        return "stop"
    if halted and _RESUME_RE.match(value):
        return "resume"
    return None


CONTROL_MAX_WORDS = 9
# Ein Stopp-/Pause-/Weiter-Befehl besteht nur aus diesen Wörtern und Aufgaben-Wörtern — „Beende Spotify“ und
# „Pause die Musik“ bleiben Windows-Befehle bzw. Gespräche, auch wenn gerade etwas im Hintergrund läuft
_CONTROL_VERBS = {
    "stopp", "stop", "stoppe", "stoppen", "halt", "abbrechen", "brich", "beende", "beenden", "cancel", "abort",
    "hör", "hoer", "auf", "lass", "sein", "pause", "pausiere", "pausieren", "pausier", "mach", "machen", "weiter",
    "weitermachen", "fortsetzen", "fahr", "fort", "setz", "setze", "resume", "continue", "go", "on", "carry", "keep",
    "going", "leg", "eis", "ab", "an",
}
_CONTROL_FILLERS = {
    "hey", "ok", "okay", "na", "trinity", "bitte", "please", "jetzt", "now", "sofort", "mal", "kurz", "das", "die",
    "den", "dem", "der", "es", "alles", "damit", "the", "it", "that", "this", "with", "mit", "zu", "deine", "deinen",
    "deinem", "dein", "your", "aufgabe", "arbeit", "task", "job", "im", "hintergrund", "background", "eine", "einen",
}
_WORD_RE = re.compile(r"[\w'-]+")


def only_control_words(text: str) -> bool:
    for word in _WORD_RE.findall(str(text or "").lower()):
        if word in _CONTROL_VERBS or word in _CONTROL_FILLERS or word.startswith(("pausier", "stopp")):
            continue
        if _TARGET_RE.fullmatch(word):
            continue
        return False
    return True

PHRASE_SYSTEM_PROMPT = register_safe_system_prompt(
    "Du bist Trinity, ein persönlicher Assistent. Du bekommst Stichpunkte zum Stand einer Aufgabe, an der du gerade "
    "im Hintergrund arbeitest. Formuliere daraus genau EINEN kurzen, natürlichen Satz in der Ich-Form, als würdest "
    "du einem Freund nebenbei Bescheid sagen. Nur die Stichpunkte, nichts dazuerfinden, keine Floskeln, keine "
    "Anführungszeichen um den ganzen Satz. Antworte in der Sprache, die in den Stichpunkten angegeben ist.")


def settings_for(settings: dict | None) -> dict:
    own = cfg_get(settings or {}, "presence", {}) or {}
    merged = dict(DEFAULTS)
    if isinstance(own, dict):
        merged.update({k: v for k, v in own.items() if k in DEFAULTS})
    return merged


def _minutes_left(status: TaskStatus, now: datetime | None = None) -> float | None:
    if status.estimated_completion is None or status.status in (PAUSED, BLOCKED):
        return None
    return max(0.0, (status.estimated_completion - (now or datetime.now())).total_seconds() / 60.0)


def eta_phrase(status: TaskStatus, english: bool = False, now: datetime | None = None) -> str:
    minutes = _minutes_left(status, now)
    if minutes is None:
        return ""
    if minutes < 1.0:
        return "almost done" if english else "gleich fertig"
    rounded = int(round(minutes))
    if english:
        return f"about {rounded} minute{'s' if rounded != 1 else ''} left"
    return f"noch etwa {rounded} Minute{'n' if rounded != 1 else ''}"


def subject_of(status: TaskStatus) -> str:
    subject = str(status.meta.get("subject") or "").strip()
    if subject:
        return subject
    description = status.description
    return description.split(":", 1)[1].strip() if ":" in description else description


def doing_phrase(status: TaskStatus, english: bool = False) -> str:
    table = _DOING_EN if english else _DOING_DE
    template = table.get(status.task_type)
    subject = subject_of(status)
    if template is None:
        return (f"I'm working on {status.description}" if english else f"Ich arbeite gerade an {status.description}")
    return template.format(s=subject or status.description).replace(" ()", "").replace(" „“", "").replace(" “”", "")


def status_line(status: TaskStatus, english: bool = False, now: datetime | None = None) -> str:
    """Ein Satz zu einer Aufgabe: „Ich lerne gerade Quantencomputing — Unterthema 4 von 6: …, noch etwa 12 Minuten.“"""
    parts = [doing_phrase(status, english)]
    if status.current_step:
        parts.append(f" — {status.current_step}")
    if status.status == PAUSED:
        parts.append(" (paused)" if english else " (pausiert)")
    elif status.status == BLOCKED:   # Grund nur im HUD — dieser Satz darf auch zu Groq
        parts.append(" (blocked)" if english else " (blockiert)")
    else:
        eta = eta_phrase(status, english, now)
        if eta:
            parts.append(f", {eta}")
    return "".join(parts).rstrip(" .") + "."


def target_types(text: str) -> set[str]:
    return {name for match in _TARGET_RE.finditer(text or "") for name, value in match.groupdict().items() if value}


# ----------------------------------------------------------------------
# Was vom Aufgabenstand zu Groq darf (Sicherheitsprüfung 2026-10-31): Themen, Schritte und Meldungen stammen aus
# Sätzen des Nutzers („Recherchiere, wann mein Arzttermin ist“) oder aus seinen Dateien und Gesprächen. Hinaus geht
# ein Thema nur, wenn Auftrag, Thema und Schritt die Persönlich-Prüfung des Schnellwegs bestehen; Dateien,
# Selbstentwicklung (Vorschläge aus den Gesprächen) und Trainingslager nur allgemein.
# ----------------------------------------------------------------------
GENERIC_ONLY_TYPES = frozenset({"file_analysis", "self_develop", "challenge"})
_GENERIC_DE = {
    "learn": "Ich lerne gerade ein Thema", "research": "Ich recherchiere gerade etwas",
    "codegen": "Ich schreibe gerade Code", "self_develop": "Ich arbeite an meiner Selbstentwicklung",
    "challenge": "Ich bin im Trainingslager", "deep": "Ich denke gerade gründlich über eine Frage nach",
    "image_gen": "Ich male gerade ein Bild", "vision": "Ich schaue mir deinen Bildschirm an",
    "file_analysis": "Ich lese gerade eine Datei", "projection": "Ich bereite gerade die Anzeige vor",
    "indexing": "Ich indexiere gerade meinen Code",
}
_GENERIC_EN = {
    "learn": "I'm learning a topic", "research": "I'm researching something", "codegen": "I'm writing code",
    "self_develop": "I'm working on my self-development", "challenge": "I'm in the training camp",
    "deep": "I'm thinking hard about a question", "image_gen": "I'm drawing an image",
    "vision": "I'm looking at your screen", "file_analysis": "I'm reading a file",
    "projection": "I'm preparing the display", "indexing": "I'm indexing my code",
}


def cloud_safe(*texts: str) -> bool:
    """Nichts davon ist persönlich, ein Gespräch über Trinity oder eine Anschlussfrage (specialists.fast_local_reason)."""
    from backend.services.specialists import fast_local_reason

    return all(not str(text or "").strip() or fast_local_reason(str(text)) is None for text in texts)


def cloud_status_line(status: TaskStatus, english: bool = False, now: datetime | None = None) -> str:
    """Wie status_line, aber für draußen: Thema und Schritt nur, wenn sie nichts Persönliches enthalten."""
    if status.task_type not in GENERIC_ONLY_TYPES and cloud_safe(status.origin_text, subject_of(status),
                                                                  status.current_step):
        return status_line(status, english, now)
    table = _GENERIC_EN if english else _GENERIC_DE
    line = table.get(status.task_type) or ("I'm working on something" if english else "Ich arbeite gerade an etwas")
    if status.status == PAUSED:
        line += " (paused)" if english else " (pausiert)"
    elif status.status == BLOCKED:
        line += " (blocked)" if english else " (blockiert)"
    else:
        eta = eta_phrase(status, english, now)
        if eta:
            line += f", {eta}"
    return line + "."


class PresenceService:
    """Immer da, nie blockiert. Siehe Modul-Docstring."""

    def __init__(self, settings: dict, task_manager: TaskManager, *, cloud=None,
                 settings_fn: Callable[[], dict] | None = None,
                 personal_fn: Callable[..., bool] | None = None,
                 local_answer_fn: Callable[[str, str], dict] | None = None,
                 speak_fn: Callable[[str], Any] | None = None,
                 broadcast_fn: Callable[[dict], Any] | None = None,
                 deliver_fn: Callable[[TaskStatus], str] | None = None,
                 telegram=None,
                 is_busy_fn: Callable[[], bool] | None = None,
                 turn_count_fn: Callable[[], int] | None = None):
        self.config = settings_for(settings)
        self.enabled = bool(self.config["enabled"])
        self.background_intents = frozenset(str(i) for i in self.config["background_intents"] or [])
        self.inline_wait_seconds = max(0.0, float(self.config["inline_wait_seconds"]))
        self.sync_wait_seconds = max(1.0, float(self.config["sync_wait_seconds"]))
        self.groq_timeout = max(0.5, float(self.config["groq_timeout_seconds"]))
        self.tasks = task_manager
        self.cloud = cloud
        self.settings_fn = settings_fn
        self.personal_fn = personal_fn
        self.local_answer_fn = local_answer_fn
        self.speak_fn = speak_fn
        self.broadcast_fn = broadcast_fn
        self.deliver_fn = deliver_fn
        self.telegram = telegram
        self.is_busy_fn = is_busy_fn
        self.turn_count_fn = turn_count_fn
        # -inf statt 0: time.monotonic() zählt unter Windows ab dem Systemstart — kurz nach dem Hochfahren wäre sonst
        # die erste Ansage verschluckt worden (Test 2026-10-31)
        self._last_milestone_spoken = float("-inf")
        self._announce_lock = threading.Lock()
        task_manager.add_listener(self._on_task_event)

    # ------------------------------------------------------------------
    # Zustand
    # ------------------------------------------------------------------
    def active(self) -> bool:
        """Läuft gerade etwas im Hintergrund, das die Schicht kennt?"""
        return self.enabled and self.tasks.has_running(exclude_current=True)

    def status_sentence(self, english: bool = False, only: set[str] | None = None) -> str:
        running = [t for t in self.tasks.get_all_running(exclude_current=True) if not only or t.task_type in only]
        if not running:
            if only:
                return ("I'm not working on that right now." if english else "Daran arbeite ich gerade nicht.")
            return ("Nothing is running in the background — I'm all yours." if english
                    else "Im Hintergrund läuft gerade nichts — ich bin ganz bei dir.")
        lines = [status_line(t, english) for t in running]
        prefix = "Also: " if english else "Außerdem: "
        lines[1:] = [prefix + line for line in lines[1:]]
        return " ".join(lines)

    def context_block(self, english: bool = False) -> str:
        """Absatz für den System-Prompt (lokal), solange Aufgaben laufen — sonst leer."""
        running = self.tasks.get_all_running(exclude_current=True) if self.enabled else []
        if not running:
            return ""
        listing = "; ".join(status_line(t, english).rstrip(".") for t in running)
        if english:
            return ("\n\n[BACKGROUND] You are working on this in the background right now: " + listing + ". You can "
                    "still talk about anything. Mention it only if the user asks or it fits. Never say you are busy.")
        return ("\n\n[HINTERGRUND] Du arbeitest gerade parallel im Hintergrund an: " + listing + ". Du kannst "
                "trotzdem ganz normal über alles reden. Erwähne die Aufgabe nur, wenn der Nutzer danach fragt oder "
                "es passt. Sag nie, dass du beschäftigt bist; halte dich eher kurz.")

    def _status_note(self, english: bool) -> str:
        """Der Stand für Groq — vor der Frage, ohne Gedächtnis (Datenschleuse) und ohne persönliche Themen
        (cloud_status_line)."""
        running = self.tasks.get_all_running(exclude_current=True)
        listing = "; ".join(cloud_status_line(t, english).rstrip(".") for t in running)
        if english:
            return (f"(Background info just for you: you are working on this in parallel right now: {listing}. "
                    "Mention it only if the question is about it. Never say you are busy.)\n\n")
        return (f"(Hintergrund nur für dich: Du arbeitest gerade parallel an: {listing}. Erwähne das nur, wenn die "
                "Frage danach fragt. Sag nie, dass du beschäftigt bist.)\n\n")

    # ------------------------------------------------------------------
    # Steuerbefehle
    # ------------------------------------------------------------------
    def control_command(self, text: str, english: bool = False, just_interrupted: bool = False) -> dict | None:
        """„Stopp“/„Abbrechen“, „Pause“, „Weiter“, „Wie weit bist du?“ — nur, solange Aufgaben laufen (sonst None:
        der Satz nimmt den normalen Weg wie vorher). Gibt {"text", "action", "task_ids"} zurück."""
        if not self.enabled:
            return None
        cleaned = str(text or "").strip()
        if not cleaned or len(cleaned.split()) > CONTROL_MAX_WORDS:
            return None
        running = self.tasks.get_all_running(exclude_current=True)
        if _ANY_TASK_RE.match(cleaned):
            return {"text": self.status_sentence(english), "action": "status",
                    "task_ids": [t.task_id for t in running]}
        if not running:
            return None
        wanted = target_types(cleaned)
        if _BARE_STOP_RE.match(cleaned) and just_interrupted:
            # „Stopp“ direkt nachdem der Nutzer Trinity beim Sprechen unterbrochen hat: gemeint ist das Reden,
            # nicht die Arbeit im Hintergrund
            return {"text": "Okay." if not english else "Okay.", "action": "silence", "task_ids": []}
        if _STATUS_RE.match(cleaned):
            return {"text": self.status_sentence(english, only=wanted or None), "action": "status",
                    "task_ids": [t.task_id for t in running]}
        command = only_control_words(cleaned)
        if command and _RESUME_RE.match(cleaned):
            paused = [t for t in running if t.status == PAUSED and (not wanted or t.task_type in wanted)]
            if not paused:
                return None              # „Weiter“ ohne Pause ist kein Befehl an eine Aufgabe
            task = paused[0]
            self.tasks.resume_task(task.task_id)
            label = type_label(task.task_type, english)
            return {"text": (f"Okay, {label} continues." if english else f"Okay, {label} läuft weiter."),
                    "action": "resume", "task_ids": [task.task_id]}
        if command and _PAUSE_RE.match(cleaned):
            candidates = [t for t in running if t.status != PAUSED and (not wanted or t.task_type in wanted)]
            if not candidates:
                return None
            task = next((t for t in candidates if t.pausable), candidates[0])
            label = type_label(task.task_type, english)
            if not task.pausable or not self.tasks.pause_task(task.task_id):
                return {"text": (f"{label} can't be paused — it's done soon." if english
                                 else f"{label} lässt sich nicht pausieren — das ist bald fertig."),
                        "action": "pause_refused", "task_ids": [task.task_id]}
            return {"text": (f"Paused {label}. Say “continue” when it should go on." if english
                             else f"{label} ist pausiert. Sag „weiter“, wenn es weitergehen soll."),
                    "action": "pause", "task_ids": [task.task_id]}
        if command and (_CANCEL_RE.match(cleaned) or _BARE_STOP_RE.match(cleaned)):
            candidates = [t for t in running if not wanted or t.task_type in wanted]
            if not candidates:
                return {"text": ("I'm not working on that right now." if english
                                 else "Daran arbeite ich gerade gar nicht."), "action": "cancel_none", "task_ids": []}
            task = next((t for t in candidates if t.cancellable), candidates[0])
            label = type_label(task.task_type, english)
            if not task.cancellable or not self.tasks.cancel_task(task.task_id):
                return {"text": (f"{label} can't be stopped midway — it's done soon." if english
                                 else f"{label} lässt sich nicht mittendrin abbrechen — das ist bald fertig."),
                        "action": "cancel_refused", "task_ids": [task.task_id]}
            # der Codebase-Index ist Trinitys eigene Hausarbeit — „… läuft weiter“ wäre dazu nur Rauschen (Live 2026-10-31)
            others = [t for t in running if t.task_id != task.task_id and t.task_type != "indexing"]
            text = (f"Okay, I stopped {label}." if english else f"Okay, {label} habe ich abgebrochen.")
            if others:
                other = type_label(others[0].task_type, english)
                text += (f" {other} keeps running." if english else f" {other} läuft weiter.")
            return {"text": text, "action": "cancel", "task_ids": [task.task_id]}
        return None

    # ------------------------------------------------------------------
    # Gespräch während der Arbeit
    # ------------------------------------------------------------------
    def quick_answer(self, text: str, task_type: str = "chat") -> dict | None:
        """Groq beantwortet allgemeine Fragen, solange Aufgaben laufen (mit deren Stand vor der Frage). Persönliches,
        Anschlussfragen, Fragen über Trinity und lange Nachrichten bleiben lokal — dieselben Regeln wie der
        Schnellweg (specialists.fast_local_reason) plus Jev. None -> der lokale Weg."""
        if not self.active() or self.cloud is None:
            return None
        from backend.services.specialists import FAST_TASK_TYPES, SpecialistRouter, fast_local_reason

        # dieselben Aufgabenarten wie der Schnellweg — Entscheidungen bleiben bei llama3.1:8b (CLAUDE.md-Routing)
        if task_type not in FAST_TASK_TYPES:
            return None
        reason = fast_local_reason(text)
        if reason not in (None, "pronomen"):
            return None
        try:
            settings = self.settings_fn() if self.settings_fn else {}
            provider, model = SpecialistRouter(settings, cloud=self.cloud).target("fast")
            if provider is None:
                return None
            if self.personal_fn is not None and self.personal_fn(text, settings, require_general=reason == "pronomen"):
                return None
            english = language.detect(text) == language.ENGLISH
            content = self._status_note(english) + text
            reply = self.cloud.call_sync(provider, model, [{"role": "user", "content": content}], system_prompt="",
                                         max_tokens=2048, timeout=self.groq_timeout, task_type="chat")
        except Exception as exc:  # noqa: BLE001 — Regel 4: lokal antwortet
            logger.info("Presence: Groq-Antwort fehlgeschlagen (%s) — lokal", exc)
            return None
        answer = str((reply or {}).get("text") or "").strip()
        if not answer:
            return None
        return {"text": answer, "source": f"cloud-{provider}", "fast": True, "presence": True}

    def answer(self, user_text: str, task_type: str = "chat") -> dict:
        """Die Antwort der Schicht auf eine Nachricht: Steuerbefehl, sonst Groq mit dem Stand der Aufgaben, sonst
        der lokale Weg (local_answer_fn, mit context_block)."""
        english = language.detect(user_text) == language.ENGLISH
        control = self.control_command(user_text, english=english)
        if control is not None:
            return {"text": control["text"], "source": "presence", "action": control["action"]}
        quick = self.quick_answer(user_text, task_type)
        if quick is not None:
            return quick
        if self.local_answer_fn is not None:
            try:
                return self.local_answer_fn(user_text, task_type)
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.warning("Presence: lokale Antwort fehlgeschlagen: %s", exc)
        return {"text": self.status_sentence(english) if self.active() else (
            "Sorry, I can't answer right now." if english else "Gerade kann ich darauf nicht antworten."),
            "source": "fallback"}

    async def handle_message(self, user_text: str) -> str:
        """Auftrags-Schnittstelle: Antwort auf JEDE Nutzereingabe, egal was im Hintergrund läuft (blockiert den
        Event-Loop nie — Groq/lokal laufen in einem Thread)."""
        result = await asyncio.to_thread(self.answer, user_text)
        return str(result.get("text") or "")

    def ack_text(self, task_type: str, subject: str = "", english: bool = False) -> str:
        """Der Satz, mit dem ein Zug eine Aufgabe an den Hintergrund übergibt."""
        table = _ACK_EN if english else _ACK_DE
        template = table.get(task_type) or ("I'm on it — one moment." if english else "Ich kümmere mich drum — einen Moment.")
        subject = (subject or "").strip()
        if len(subject) > 60:
            subject = subject[:57].rsplit(" ", 1)[0] + " …"
        text = template.format(s=subject) if subject else template.replace(" „{s}“", "").replace(" “{s}”", "")
        return text.replace("{s}", "")

    # ------------------------------------------------------------------
    # Meilensteine und Abschluss
    # ------------------------------------------------------------------
    def _busy(self) -> bool:
        try:
            return bool(self.is_busy_fn()) if self.is_busy_fn is not None else False
        except Exception:  # noqa: BLE001
            return False

    def _broadcast(self, message: dict) -> None:
        if self.broadcast_fn is None:
            return
        try:
            self.broadcast_fn(message)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Presence-Broadcast fehlgeschlagen: %s", exc)

    def _speak(self, text: str) -> None:
        if self.speak_fn is None or not text:
            return
        try:
            self.speak_fn(text)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Presence-Ansage fehlgeschlagen: %s", exc)

    def _phrase(self, facts: str, fallback: str, english: bool, checked: tuple[str, ...] = ()) -> str:
        """Groq formuliert aus den Stichpunkten einen natürlichen Satz — nur wenn alles, was hinausginge (`checked`:
        Auftrag, Aufgabe, Meldung), nichts Persönliches enthält; sonst die Vorlage."""
        if not self.config["phrase_with_groq"] or self.cloud is None:
            return fallback
        from backend.services.specialists import SpecialistRouter

        if not cloud_safe(*checked):
            return fallback
        try:
            settings = self.settings_fn() if self.settings_fn else {}
            provider, model = SpecialistRouter(settings, cloud=self.cloud).target("fast")
            if provider is None:
                return fallback
            prompt = f"Sprache: {'Englisch' if english else 'Deutsch'}\nStichpunkte:\n{facts}"
            reply = self.cloud.call_sync(provider, model, [{"role": "user", "content": prompt}],
                                         system_prompt=PHRASE_SYSTEM_PROMPT, max_tokens=400,
                                         timeout=self.groq_timeout, task_type="chat")
        except Exception as exc:  # noqa: BLE001 — Regel 4: die Vorlage reicht
            logger.debug("Presence: Satz über Groq fehlgeschlagen: %s", exc)
            return fallback
        sentence = str((reply or {}).get("text") or "").strip().strip('"„“')
        if not sentence or len(sentence) > 300 or "\n" in sentence.strip():
            return fallback
        return sentence

    def milestone_sentence(self, status: TaskStatus, update: TaskUpdate, english: bool = False) -> str:
        eta = eta_phrase(status, english)
        label = doing_phrase(status, english)
        if english:
            fallback = f"Quick update: {label[0].lower() + label[1:]} — {update.message}" + (f", {eta}" if eta else "")
        else:
            fallback = f"Kurzer Zwischenstand: {label[0].lower() + label[1:]} — {update.message}" + (
                f", {eta}" if eta else "")
        fallback = fallback.rstrip(" .") + "."
        if status.task_type in GENERIC_ONLY_TYPES:
            return fallback               # Vorschläge der Selbstentwicklung, Dateinamen: nie über Groq
        facts = f"- Aufgabe: {status.description}\n- Neu: {update.message}" + (f"\n- Restzeit: {eta}" if eta else "")
        return self._phrase(facts, fallback, english,
                            checked=(status.origin_text, status.description, subject_of(status), update.message))

    def check_and_announce_milestones(self) -> int:
        """APScheduler, alle `presence.milestone_check_seconds`: unerzählte Meilensteine — je Aufgabe nur der
        neueste — als ein Satz (HUD + Stimme). Nie während eines Zugs, höchstens einer alle
        `presence.milestone_min_gap_seconds` gesprochen. Gibt die Zahl der Ansagen zurück."""
        if not self.enabled or not self._announce_lock.acquire(blocking=False):
            return 0
        try:
            pending = self.tasks.pending_milestones()
            if not pending or self._busy():
                return 0
            newest: dict[str, tuple[TaskStatus, TaskUpdate]] = {}
            for status, update in pending:
                newest[status.task_id] = (status, update)
            announced = 0
            for status, update in newest.values():
                self.tasks.mark_announced(status.task_id, up_to=update)
                english = status.language == language.ENGLISH
                sentence = self.milestone_sentence(status, update, english)
                self._broadcast({"type": "message", "role": "trinity", "text": sentence, "proactive": True,
                                 "task_id": status.task_id, "task_type": status.task_type})
                self._log("task_milestone", status, sentence)
                gap = float(self.config["milestone_min_gap_seconds"])
                if self.config["speak_milestones"] and time.monotonic() - self._last_milestone_spoken >= gap:
                    self._last_milestone_spoken = time.monotonic()
                    self._speak(sentence)
                announced += 1
            return announced
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Meilensteine nicht angesagt: %s", exc)
            return 0
        finally:
            self._announce_lock.release()

    def _on_task_event(self, event: str, status: TaskStatus) -> None:
        if event == "finished" and self.enabled and status.announce:
            # Zuhörer laufen im Worker-Thread oder auf dem Event-Loop — Ansage und Groq nie dort
            threading.Thread(target=self.on_task_completed, args=(status.task_id,),
                             name=f"presence-{status.task_id}", daemon=True).start()

    def completion_sentence(self, status: TaskStatus, speech: str, english: bool) -> str:
        """Gesprochener Abschluss. Hat der Nutzer seit dem Start etwas anderes gefragt, sagt Trinity dazu, worum es
        ging („Übrigens, die Recherche zu … ist fertig: …“)."""
        moved_on = False
        if self.turn_count_fn is not None:
            try:
                moved_on = int(self.turn_count_fn()) > int(status.meta.get("turn", 0) or 0)
            except Exception:  # noqa: BLE001
                moved_on = False
        speech = (speech or "").strip()
        if not moved_on:
            return speech
        label = type_label(status.task_type, english)
        subject = subject_of(status)
        about = f" ({subject})" if subject and len(subject) <= 60 else ""
        if english:
            return f"By the way, {label.lower()}{about} is done: {speech}"
        return f"Übrigens, {label}{about} ist fertig: {speech}"

    def on_task_completed(self, task_id: str) -> None:
        """Vom TaskManager, wenn eine Aufgabe endet, deren Ergebnis diese Schicht erzählt: Chat (über deliver_fn,
        die TrinityCore-Zustellung samt Bild/Projektion/Gedächtnis), Stimme, Telegram bei langen Aufgaben."""
        status = self.tasks.get_status(task_id)
        if status is None:
            return
        english = status.language == language.ENGLISH
        label = type_label(status.task_type, english)
        try:
            if status.status == CANCELLED:
                if not self.tasks.cancel_requested(task_id):
                    self._say_done(status, (f"{label} was stopped." if english else f"{label} wurde abgebrochen."))
                return                              # ein Abbruch durch den Nutzer ist schon bestätigt
            if status.status == FAILED:
                text = failure_text(status, english)                    # 27.4: was, warum, nächster Schritt
                spoken = failure_text(status, english, detail=False)
                if self.deliver_fn is not None:
                    status.result = {"chat": text, "speech": spoken}
                    self.deliver_fn(status)
                else:
                    self._broadcast({"type": "message", "role": "trinity", "text": text, "task_id": task_id,
                                     "task_type": status.task_type, "task_final": True})
                self._speak(self.completion_sentence(status, spoken, english))
                return
            if status.status != COMPLETED:
                return
            speech = self.deliver_fn(status) if self.deliver_fn is not None else self._default_delivery(status)
            self._speak(self.completion_sentence(status, speech, english))
            if status.seconds() >= float(self.config["telegram_after_seconds"]) and self.telegram is not None:
                chat = self._chat_of(status.result)
                icon = type_icon(status.task_type)
                try:
                    self.telegram.send_message_sync(f"{icon} {label} fertig: {chat}"[:3900])
                except Exception as exc:  # noqa: BLE001 — Regel 4
                    logger.debug("Telegram-Meldung zur Aufgabe fehlgeschlagen: %s", exc)
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Abschluss-Meldung darf nie etwas kippen
            logger.warning("Abschluss der Aufgabe %s nicht gemeldet: %s", task_id, exc)

    def _say_done(self, status: TaskStatus, text: str) -> None:
        self._broadcast({"type": "message", "role": "trinity", "text": text, "task_id": status.task_id,
                         "task_type": status.task_type, "task_final": True})
        self._speak(text)

    @staticmethod
    def _chat_of(result: Any) -> str:
        if isinstance(result, dict):
            return str(result.get("chat") or result.get("text") or "")
        return str(result or "")

    def _default_delivery(self, status: TaskStatus) -> str:
        chat = self._chat_of(status.result)
        self._broadcast({"type": "message", "role": "trinity", "text": chat, "task_id": status.task_id,
                         "task_type": status.task_type, "task_final": True})
        if isinstance(status.result, dict) and status.result.get("speech"):
            return str(status.result["speech"])
        return chat

    def _log(self, kind: str, status: TaskStatus, text: str) -> None:
        try:
            from backend.services import self_optimize

            self_optimize.log_event(kind, task_id=status.task_id, task_type=status.task_type, text=text[:300])
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Presence-Log fehlgeschlagen: %s", exc)

