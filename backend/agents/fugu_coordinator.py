"""
FuguCoordinator — mehrere Modelle arbeiten an EINER Antwort (TRINITY_Zieldatei.md
"Fugu-Stil Multi-Modell Orchestrierung"; Nutzer-Auftrag 2026-09-25).

Vorbild: Sakana Fugu / das TRINITY-Paper (ICLR 2026) — ein leichter
Koordinator verteilt über mehrere Runden die Rollen Thinker, Worker und
Verifier auf verschiedene Modelle. Hier:

    Thinker   (Standard: das lokale Backup-Modell, seit Linie Z1 llama3.1:8b) zerlegt die
              Aufgabe, nennt Fallstricke und skizziert den Lösungsweg —
              schreibt bewusst NICHT die Antwort.
    Worker    schreibt die Antwort auf Basis des Plans. Leer konfiguriert =
              das Modell, das der gelernte Fugu-Router bzw. llm_routing für
              diesen task_type wählt (qwen2.5-coder bei Code).
    Verifier  bewertet die Antwort als Jev-QualityScore (Note 1-5, Mängel).
              Bei Verbesserungsbedarf überarbeitet der Worker einmal
              (fugu.ensemble.max_rounds), die beste Fassung gewinnt.

Jede Verifier-Note wird als `quality_score` protokolliert — genau das sind
die Trainingsdaten, aus denen der FuguRouter lernt, welches Modell wofür gut
ist. Hardware-Realität: auf der RX 6800 XT passt nur EIN 14B-Modell in den
VRAM, jeder Rollenwechsel auf ein anderes Modell kostet ~20 s Ladezeit. Ein
Ensemble-Lauf dauert deshalb 1-3 Minuten und läuft nur auf Befehl ("denk
gründlich nach …") als Hintergrund-Job — Trinity antwortet sofort mit einer
Bestätigung und meldet sich mit dem Ergebnis (Chat, Sprache, Telegram).

Zweiter Job-Typ: "frag das große Modell …" -> Colibri (GLM-5.2), ebenfalls im
Hintergrund, weil es Minuten bis Stunden dauern kann.

Deep Local (Zieldatei 60, Prototyp für Personal 2.x, Standard AUS über deep_local.enabled):
"mit Deep Local: …" -> das eingetragene große lokale Modell, verteilt auf Grafikspeicher,
Arbeitsspeicher und SSD (local_runtime.plan). Nur auf Befehl, weil es viele Minuten dauern
kann; ein laufendes Spiel hat Vorrang (der Job wartet bzw. startet danach neu).

Dritter, optionaler Teil (fugu.background_eval, Standard AUS): im Leerlauf
beantwortet ein anderes Modell eine frühere, echte Frage noch einmal, der
Verifier bewertet beide Antworten. So lernt der Router auch über Modelle, die
im Alltag nie gefragt werden — ohne dass der Nutzer darauf warten muss.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from backend.services import local_runtime, self_optimize
from backend.services.config import DEFAULT_CODE_MODEL, DEFAULT_FALLBACK_MODEL, DEFAULT_PRIMARY_MODEL
from backend.services.config import get as cfg_get
from backend.services.data_gate import register_safe_system_prompt
from backend.services.decisions import QualityScore, parse_decision, strip_think
from backend.services.fugu_router import arm_from_source
from backend.services.local_llm_service import LocalLLMError
from backend.services.task_manager import TaskCancelled, blocked, current_task_id

logger = logging.getLogger("trinity.fugu_coordinator")
# Aufgaben-Leiste (2026-10-31): Phase -> (Schritt, Anteil)
PHASE_STEPS = {"thinker": ("Plane die Antwort", 0.15), "worker": ("Ein zweites Modell antwortet", 0.45),
               "verifier": ("Prüfer bewertet die Antwort", 0.75), "colibri": ("Frage das große Modell", None),
               "deep_plan": ("Prüfe Speicher für Deep Local", 0.05),
               "deep_local": ("Großes lokales Modell antwortet", None),
               "deep_wait": ("Wartet, bis das Spiel beendet ist", None)}


class BackgroundCancelled(Exception):
    """Ein Hintergrundvergleich wurde abgebrochen, weil Trinity gebraucht wird (2026-09-27)."""

# --- Erkennung im Chat --------------------------------------------------------
# Deep Local nur mit klarem Befehl („mit Deep Local …“, „Deep Local: …“, „frag das große lokale Modell …“) —
# „Was ist Deep Local?“ ist eine Frage über die Funktion, kein Auftrag.
_DEEP_LOCAL_RE = re.compile(
    r"(?:\b(?:mit|per|über|ueber|im|in)\s+deep[\s-]local(?:[\s-]modus)?\b"
    r"|^\W*(?:trinity\W*)?deep[\s-]local\s*[:,–—-]"
    r"|\b(?:frag|frage|nutze|nimm|benutze)\s+(?:mal\s+)?(?:das|dem)\s+gro(?:ß|ss)e[nm]?\s+lokale[nm]?\s+modell\b"
    r"|\bmit\s+dem\s+gro(?:ß|ss)en\s+lokalen\s+modell\b)",
    re.IGNORECASE,
)
_COLIBRI_RE = re.compile(
    r"(?:\b(?:frag|frage|nutze|nimm|benutze)\s+(?:mal\s+)?(?:das|dem)\s+gro(?:ß|ss)e[nm]?\s+modell\b"
    r"|\bmit\s+dem\s+gro(?:ß|ss)en\s+modell\b"
    r"|\b(?:frag|frage|nutze|nimm|benutze)\s+(?:mal\s+)?(?:colibri|glm(?:[\s-]?5(?:\.\d)?)?)\b"
    r"|\bmit\s+colibri\b)",
    re.IGNORECASE,
)
_ENSEMBLE_RE = re.compile(
    r"(?:\bdenk\w*\s+(?:mal\s+)?(?:bitte\s+)?(?:richtig\s+|ganz\s+|sehr\s+|besonders\s+)?gr(?:ü|ue)ndlich\s+(?:darüber\s+|drüber\s+|darueber\s+)?nach\b"
    r"|\bgr(?:ü|ue)ndlich\s+nachdenken\b"
    r"|\b(?:mit|frag|frage|lass)\s+(?:mal\s+)?mehrere[nm]?\s+modelle[n]?\b"
    r"|\bmit\s+allen\s+modellen\b"
    r"|\bfugu(?:[\s-]modus)?\b)",
    re.IGNORECASE,
)
_LEADING = re.compile(r"^[\s,.:;!?–—-]*(?:trinity[\s,]*)?(?:bitte\s+)?(?:und\s+)?(?:(?:darüber|drüber|über|ueber|zu|zum|zur|dazu)\b\s*)?[,:;–—-]*\s*", re.IGNORECASE)
_TRAILING = re.compile(r"[\s,;:–—-]*(?:bitte)?[\s,;:–—-]*$", re.IGNORECASE)


def parse_deep_command(text: str) -> dict | None:
    """{"mode": "deep_local"|"colibri"|"ensemble", "question": str} oder None."""
    if not isinstance(text, str) or not text.strip():
        return None
    for mode, pattern in (("deep_local", _DEEP_LOCAL_RE), ("colibri", _COLIBRI_RE), ("ensemble", _ENSEMBLE_RE)):
        match = pattern.search(text)
        if match is None:
            continue
        before, after = text[: match.start()], text[match.end():]
        question = after if len(after.strip()) >= len(before.strip()) else before
        question = _TRAILING.sub("", _LEADING.sub("", question)).strip()
        return {"mode": mode, "question": question}
    return None


# Grenztest 2026-11-02 (echt, Fähigkeiten-Lauf j02): „Was ist beim gründlichen Nachdenken über Mieten oder Kaufen
# herausgekommen?“ zehn Züge nach dem Ergebnis -> „bisher keine spezifischen Ergebnisse“ — die Antwort war aus den letzten
# acht Nachrichten gerutscht. Fragen nach dem Ergebnis beantwortet der Code aus `last_answer` (TrinityCore._deep_result_answer).
_THINKING_RE = re.compile(
    r"\b(?:gr(?:ü|ue)ndlich\w*\s+(?:nachdenken|nachdenkens|nachgedacht|überlegt|ueberlegt)|nachdenken|nachdenkens|"
    r"nachgedacht|deep\s+thinking|thinking\s+it\s+through|thought\s+it\s+through)\b", re.IGNORECASE)
_RESULT_RE = re.compile(
    r"\b(?:heraus\w*|raus\w*|ergebnis\w*|fazit|resultat\w*|fertig|came\s+out|result\w*|conclusion)\b",
    re.IGNORECASE)
_RESULT_ASK_RE = re.compile(r"^\s*(?:und\s+|and\s+)?(?:was|wie|bist|hast|ist|gibt|what|did|are|is)\b", re.IGNORECASE)


def parse_deep_result_query(text: str) -> bool:
    """Fragt die Nachricht nach dem Ergebnis des gründlichen Nachdenkens (ohne ein neues zu starten)?"""
    if not isinstance(text, str) or not text.strip() or parse_deep_command(text) is not None:
        return False
    if len(text.split()) > 25 or not _RESULT_ASK_RE.search(text):
        return False
    return bool(_THINKING_RE.search(text) and _RESULT_RE.search(text))


_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+")
RESULT_REPLY_MAX_CHARS = 600


def _short(answer: str, limit: int = RESULT_REPLY_MAX_CHARS) -> tuple[str, bool]:
    answer = " ".join(str(answer or "").split())
    if len(answer) <= limit:
        return answer, False
    out = ""
    for sentence in _SENTENCE_END_RE.split(answer):
        if out and len(out) + len(sentence) + 1 > limit:
            break
        out = f"{out} {sentence}".strip()
    if len(out) > limit:
        out = out[:limit].rsplit(" ", 1)[0] + " …"
    return out, True


# --- Prompts ------------------------------------------------------------------
THINKER_SYSTEM = (
    "Du bist der THINKER in einem Team aus mehreren KI-Modellen. Analysiere die Aufgabe gründlich: "
    "Was genau ist gefragt? Welche Teilprobleme, Fakten, Annahmen und Fallstricke gibt es? Skizziere "
    "den besten Lösungsweg in knappen Stichpunkten. Schreibe NICHT die fertige Antwort — ein anderes "
    "Modell formuliert sie auf Basis deines Plans. Antworte auf Deutsch."
)
WORKER_INSTRUCTION = (
    " Du bist der WORKER in einem Team aus mehreren KI-Modellen: ein Thinker hat die Aufgabe bereits "
    "analysiert. Nutze seinen Plan, prüfe ihn kritisch und schreibe die vollständige, korrekte Antwort. "
    "Klar und direkt, so ausführlich wie die Frage es verlangt, kein 'Gerne!'."
)
VERIFIER_SYSTEM = register_safe_system_prompt(
    "Du bist der VERIFIER in einem Team aus mehreren KI-Modellen. Bewerte die Antwort streng auf "
    "Richtigkeit, Vollständigkeit, Relevanz und Klarheit. score: 1 (unbrauchbar) bis 5 (hervorragend). "
    "needs_improvement=true, wenn etwas Wesentliches fehlt oder falsch ist. issues: konkrete Mängel "
    "(leer, wenn es keine gibt). category: ok, incorrect, incomplete, off_topic, unclear oder style. "
    "Antworte nur mit dem JSON-Objekt."
)
# Live-Test 2026-09-26: 1 von 4 Ensemble-Läufen endete mit einer falschen Durchschnittsgeschwindigkeit
# und Note 5/5. Bei Fragen mit Zahlen prüft deshalb ein zweiter, anders gestellter Durchgang nur die
# Rechnung -- ohne Thinker-Plan und OHNE JSON-Schema: mit Schema übernahm deepseek-r1 die falsche Zahl
# der Antwort in seine eigene "Rechnung" (0/4 erkannt), frei nachdenkend erkannte es sie 4/4.
NUMBER_CHECK_SYSTEM = register_safe_system_prompt(
    "Du bist ein zweiter, unabhängiger VERIFIER und prüfst NUR die Zahlen. Rechne jede Zahl, jede Uhrzeit "
    "und jedes Ergebnis der Antwort selbst Schritt für Schritt aus den Angaben der Frage nach — übernimm "
    "nichts ungeprüft. Weicht ein Wert von deiner Rechnung ab: score höchstens 2, needs_improvement=true, "
    "category=incorrect, und issues ist eine Liste von Sätzen, die NUR die abweichenden Werte nennen — "
    "jeweils den Wert aus der Antwort und deinen nachgerechneten Wert; Werte, die stimmen, gehören nicht "
    "hinein. Stimmen alle Zahlen: score 5, needs_improvement=false, "
    "category=ok, issues leer. Gib zum Schluss NUR ein JSON-Objekt aus, zum Beispiel "
    '{"score": 2, "needs_improvement": true, "category": "incorrect", "issues": ["In der Antwort steht '
    '50 km/h, nachgerechnet sind es 45 km/h."]}'
)
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
TRACE_CHARS = 1500          # so viel von Plan und Antworten landet im fugu_run-Protokoll
# 2026-10-29 (Fähigkeiten-Test 28.10., Entscheidung „wie du meinst“): der lokale Prüfer gab 5,0/5 für „Mietzinsen
# steuerlich absetzbar“. Bei allgemeinen Fragen (specialists.fast_local_reason: nichts Persönliches) prüft Groq
# (Rolle „fast“, durch die Datenschleuse) — und der Worker bekommt dann kein Gedächtnis, damit in der geprüften
# Antwort nichts Persönliches stehen kann. Persönliches prüft weiter lokal. `fugu.ensemble.cloud_verifier: false`.
NEUTRAL_WORKER_CONTEXT = "Du bist Trinity, ein kluger, direkter Freund."
# 2026-10-29 (echt, E-Auto): die überarbeitete Antwort begann mit „Der Plan ist grundsätzlich gut strukturiert …
# Hier ist die vollständige und korrigierte Antwort: ---“ — trotz der Bitte, nichts dergleichen zu schreiben
_REVISION_PREAMBLE_RE = re.compile(
    r"\A.{0,600}?\bhier\s+(?:ist|kommt|folgt)\s+(?:die|meine|eine)\s+(?:\w+\s+){0,4}?antwort\b[^\n]*\n"
    r"(?:\s*(?:-{3,}|\*{3,}|_{3,})\s*\n)?", re.IGNORECASE | re.DOTALL)
# 2026-10-31 (echt, Miete/Kauf): „Das Entscheidungsframework für Miete oder Kauf ist gut aufgebaut, aber wir sollten
# ein paar Kritiken und Verbesserungen hinzufügen, um eine vollständigere und direktere Antwort zu geben: …“ — ein
# Prüfer-Kommentar ohne „Hier ist …“. Vorspann = der erste Abschnitt (Zeile, bis zum ersten Doppelpunkt oder erster
# Satz) spricht über die Überarbeitung (Kritik, Verbesserung, korrigiert …) UND über die eigene Antwort bzw. den
# Plan. Wörter, die schon in der Frage stehen („Was sind Kritikpunkte am …?“), zählen nicht.
_META_PROCESS_RE = re.compile(
    r"\b(?:kritik(?!er)\w*|prüfer\w*|feedback|überarbeit\w*|korrigier\w*|verbesserung\w*|verbessert\w*|"
    r"critique\w*|revis\w*|improve\w*)", re.IGNORECASE)
_META_SELF_RE = re.compile(
    r"(?:\b(?:antwort|fassung|version|entwurf|plan|answer|draft)\b|framework\b|\bwir\s+sollten\b|"
    r"\b(?:hinzufügen|ergänzen|einarbeiten|eingearbeitet|ergänzt)\b)", re.IGNORECASE)
_LEADING_SEGMENT_RES = (                       # kürzester zuerst, damit nie Inhalt mit abgeschnitten wird
    re.compile(r"\A[^\n]{1,600}?:\s+"),       # bis zum ersten Doppelpunkt
    re.compile(r"\A[^\n]{1,600}?[.!?]\s+"),   # erster Satz
    re.compile(r"\A[^\n]{1,600}\n"),          # erste Zeile
)
_SEPARATOR_RE = re.compile(r"\A(?:-{3,}|\*{3,}|_{3,})[ \t]*(?:\n|\Z)")
MIN_ANSWER_AFTER_PREAMBLE = 40


def _is_meta_comment(segment: str, question: str) -> bool:
    asked = (question or "").lower()

    def unasked(pattern: re.Pattern) -> bool:
        return any(m.group(0).lower()[:6] not in asked for m in pattern.finditer(segment))

    return unasked(_META_PROCESS_RE) and unasked(_META_SELF_RE)


def strip_revision_preamble(answer: str, question: str = "") -> str:
    """Den Vorspann einer Überarbeitung („Hier ist die korrigierte Antwort:“, Trennstrich) bzw. einen
    Prüfer-Kommentar am Anfang („… ist gut aufgebaut, aber wir sollten Verbesserungen hinzufügen:“) entfernen."""
    original = str(answer or "").strip()
    cleaned = _REVISION_PREAMBLE_RE.sub("", original, count=1).strip() or original
    for pattern in _LEADING_SEGMENT_RES:
        match = pattern.match(cleaned)
        if match is None:
            continue
        rest = _SEPARATOR_RE.sub("", cleaned[match.end():].strip(), count=1).strip()
        if len(rest) >= MIN_ANSWER_AFTER_PREAMBLE and _is_meta_comment(match.group(0), question):
            return rest
    return cleaned


def _has_numbers(text: str) -> bool:
    """Eine Rechenfrage im Sinne der Zahlenprüfung: mindestens zwei Zahlen in der Frage."""
    return len(_NUMBER_RE.findall(text or "")) >= 2


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class FuguCoordinator:
    def __init__(
        self,
        settings: dict,
        model_router,
        local_llm_service,
        fugu_router=None,
        colibri_service=None,
        memory_service=None,
        broadcast_fn=None,
        speak_fn=None,
        telegram_service=None,
        cloud_llm_service=None,
        context_fn=None,
    ):
        self.context_fn = context_fn or (lambda: "personal")
        self.enabled = bool(cfg_get(settings, "fugu.ensemble.enabled", True))
        primary = cfg_get(settings, "local_llm.primary_model", DEFAULT_PRIMARY_MODEL)
        self.primary_model = primary
        self.code_model = cfg_get(settings, "local_llm.code_model", DEFAULT_CODE_MODEL)
        self.thinker = str(cfg_get(settings, "fugu.ensemble.thinker", "") or "") or \
            cfg_get(settings, "local_llm.fallback_model", DEFAULT_FALLBACK_MODEL)
        self.worker = str(cfg_get(settings, "fugu.ensemble.worker", "") or "")
        self.verifier = str(cfg_get(settings, "fugu.ensemble.verifier", "") or "")
        self.max_rounds = max(1, min(3, int(cfg_get(settings, "fugu.ensemble.max_rounds", 2) or 2)))
        self.role_timeout = float(cfg_get(settings, "fugu.ensemble.role_timeout_seconds", 240) or 240)
        self.accept_score = float(cfg_get(settings, "fugu.ensemble.accept_score", 4.0) or 4.0)
        self.number_check = bool(cfg_get(settings, "fugu.ensemble.number_check", True))
        self.cloud_verifier = bool(cfg_get(settings, "fugu.ensemble.cloud_verifier", True))
        self.cloud = cloud_llm_service
        self._settings = settings
        self.bg_enabled = bool(cfg_get(settings, "fugu.background_eval.enabled", False))
        self.bg_idle_minutes = float(cfg_get(settings, "fugu.background_eval.idle_minutes", 20) or 20)
        self.bg_max_per_day = int(cfg_get(settings, "fugu.background_eval.max_per_day", 12) or 12)
        self.bg_lookback_days = int(cfg_get(settings, "fugu.background_eval.lookback_days", 14) or 14)
        self.colibri_timeout = float(cfg_get(settings, "colibri.request_timeout_seconds", 3600) or 3600)
        self.router = model_router
        self.local = local_llm_service
        self.fugu_router = fugu_router
        self.colibri = colibri_service
        self.memory = memory_service
        self.broadcast_fn = broadcast_fn
        self.speak_fn = speak_fn
        self.telegram = telegram_service
        self._lock = threading.Lock()
        self.job: dict | None = None
        # Fähigkeiten-Test 2026-10-28 (echt): ein zweiter Auftrag während eines Jobs wurde abgewiesen („danach gern“) —
        # der Nutzer musste ihn neu stellen. Jetzt wird EINER vorgemerkt und startet, sobald der laufende fertig ist.
        self.pending: dict | None = None
        self.task_manager = None             # 2026-10-31: TrinityCore setzt ihn (Presence-Schicht an)
        self.last_result: dict | None = None
        self.last_answer: dict | None = None     # {"question", "ok", "text", "cancelled"?} — für Rückfragen (2026-11-02)
        self._bg_done: dict[str, int] = {}
        self._bg_evaluated: set[str] = set()
        # Deep Local: TrinityCore setzt game_active auf den Spielmodus (60.3: Gaming hat Vorrang)
        self.game_active = lambda: False
        self.deep_poll_seconds = 2.0
        self.deep_max_restarts = 3

    # ------------------------------------------------------------------
    # Jobs (Befehl im Chat)
    # ------------------------------------------------------------------
    def public_state(self) -> dict:
        with self._lock:
            job = dict(self.job) if self.job else None
        return {
            "enabled": self.enabled, "job": job, "last_result": self.last_result,
            "roles": {"thinker": self.thinker, "worker": self.worker or "(gelernt/llm_routing)",
                      "verifier": self.verifier or "(anderes Modell als der Worker)"},
            "background_eval": {"enabled": self.bg_enabled, "today": self._bg_done.get(self._today(), 0),
                                "max_per_day": self.bg_max_per_day},
        }

    def result_reply(self, english: bool = False) -> str:
        """Antwort auf „Was ist beim gründlichen Nachdenken herausgekommen?“ — aus dem letzten Ergebnis, ohne Modell."""
        job = getattr(self, "job", None)
        if job:
            topic = str(job.get("question") or "").strip()
            if english:
                return f"I'm still thinking about “{topic}” — I'll tell you as soon as I'm done." if topic else \
                    "I'm still thinking — I'll tell you as soon as I'm done."
            return f"Ich denke noch über „{topic}“ nach — ich melde mich, sobald ich fertig bin." if topic else \
                "Ich denke noch nach — ich melde mich, sobald ich fertig bin."
        last = getattr(self, "last_answer", None)
        if not last:
            return "I haven't thought anything through in depth yet." if english else \
                "Ich habe noch nichts gründlich durchdacht."
        topic = str(last.get("question") or "").strip()
        if last.get("cancelled"):
            return (f"The deep thinking about “{topic}” was cancelled." if english
                    else f"Das gründliche Nachdenken über „{topic}“ wurde abgebrochen.")
        text, cut = _short(last.get("text", ""))
        if not last.get("ok"):
            return text or ("The deep thinking didn't work." if english else "Das gründliche Nachdenken hat leider nicht geklappt.")
        if english:
            return f"When I thought about “{topic}”, this came out: {text}" + (
                " (The full answer is further up in the chat.)" if cut else "")
        return f"Beim gründlichen Nachdenken über „{topic}“ kam heraus: {text}" + (
            " (Die ganze Antwort steht weiter oben im Chat.)" if cut else "")

    def start_threadsafe(self, command: dict) -> dict:
        """Startet einen Hintergrund-Job und antwortet SOFORT mit einem Satz."""
        mode = command.get("mode", "ensemble")
        question = str(command.get("question") or "").strip()
        if not question:
            msg = ("Worüber soll ich gründlich nachdenken? Sag zum Beispiel: Denk gründlich nach, ob sich eine "
                   "Wärmepumpe für ein Haus von 1970 lohnt.")
            return {"chat": msg, "speech": msg}
        if mode == "colibri":
            if self.colibri is None or not getattr(self.colibri, "enabled", False):
                msg = ("Das große Modell (GLM-5.2 über Colibri) ist nicht eingerichtet — dafür braucht es colibri.enabled "
                       "und einen laufenden Colibri-Server. Ich kann stattdessen mit mehreren lokalen Modellen gründlich "
                       "nachdenken: sag einfach 'denk gründlich nach'.")
                return {"chat": msg, "speech": msg}
        elif mode == "deep_local":
            deep = local_runtime.deep_settings(self._settings)
            if not deep["enabled"] or not deep["model"]:
                msg = ("Deep Local ist ausgeschaltet. Einschalten in settings.json mit deep_local.enabled und einem "
                       "großen lokalen Modell in deep_local.model." if not deep["enabled"]
                       else "Deep Local ist an, aber kein Modell eingetragen (deep_local.model).")
                return {"chat": msg, "speech": msg}
        elif not self.enabled:
            msg = "Das Nachdenken mit mehreren Modellen ist ausgeschaltet (fugu.ensemble.enabled)."
            return {"chat": msg, "speech": msg}
        with self._lock:
            if self.job is not None:
                running = self.job['question'][:80]
                if self.pending is None:
                    self.pending = {"mode": mode, "question": question}
                    msg = (f"Ich denke gerade noch über „{running}“ nach — „{question[:80]}“ habe ich mir vorgemerkt, "
                           "das kommt direkt danach.")
                else:
                    msg = (f"Ich denke gerade noch über „{running}“ nach, und eine Frage ist schon vorgemerkt — "
                           "stell diese bitte danach noch einmal.")
                return {"chat": msg, "speech": msg}
            self.job = {"id": uuid.uuid4().hex[:10], "mode": mode, "question": question, "phase": "start",
                        "started_at": _now_iso()}
            job = dict(self.job)
        manager = self.task_manager
        if manager is not None:
            # 2026-10-31: als Aufgabe im TaskManager — Stand in der Aufgaben-Leiste, Abbruch zwischen den Rollen
            manager.start_thread_task("deep", lambda _tid: self._run_job(job),
                                      f"Nachdenken: {question[:80]}", announce=False, pausable=False,
                                      meta={"subject": question[:80]})
        else:
            threading.Thread(target=self._run_job, args=(job,), daemon=True, name=f"fugu-{job['id']}").start()
        if mode == "colibri":
            msg = ("Ich frage das große Modell (GLM-5.2 über Colibri). Das dauert lange — ich melde mich, "
                   "sobald die Antwort da ist.")
        elif mode == "deep_local":
            msg = (f"Ich frage das große lokale Modell {local_runtime.deep_settings(self._settings)['model']}. "
                   "Vorher prüfe ich, ob es in Grafik- und Arbeitsspeicher passt. Es ist langsam, das kann viele "
                   "Minuten dauern — ich melde mich.")
        else:
            msg = (f"Ich lasse mehrere Modelle gründlich darüber nachdenken: {self.thinker} plant, ein zweites "
                   "Modell antwortet, ein Prüfer bewertet. Das dauert ein, zwei Minuten — ich melde mich.")
        return {"chat": msg, "speech": msg}

    def _set_phase(self, job: dict, phase: str, **extra) -> None:
        with self._lock:
            if self.job is not None and self.job.get("id") == job["id"]:
                self.job.update({"phase": phase, **extra})
        manager = self.task_manager
        if manager is not None and current_task_id() is not None:
            label, fraction = PHASE_STEPS.get(phase, (phase, None))
            manager.set_progress(None, fraction, label)
            manager.checkpoint()                      # Abbruch durch den Nutzer -> TaskCancelled
        self._broadcast({"type": "fugu_progress", "id": job["id"], "mode": job["mode"], "phase": phase,
                         "question": job["question"][:200], **extra})

    def _broadcast(self, message: dict) -> None:
        if self.broadcast_fn is None:
            return
        try:
            self.broadcast_fn(message)
        except Exception as exc:  # noqa: BLE001 — eine Anzeige darf nie einen Job abbrechen
            logger.debug("Fugu-Broadcast fehlgeschlagen: %s", exc)

    def _run_job(self, job: dict) -> None:
        try:
            if job["mode"] == "colibri":
                result = self.run_colibri(job["question"], on_phase=lambda p, **e: self._set_phase(job, p, **e))
            elif job["mode"] == "deep_local":
                result = self.run_deep_local(job["question"], on_phase=lambda p, **e: self._set_phase(job, p, **e))
            else:
                result = self.run_ensemble(job["question"], on_phase=lambda p, **e: self._set_phase(job, p, **e))
        except TaskCancelled:
            result = {"ok": False, "answer": "", "cancelled": True}
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein Job darf Trinity nie mitreißen
            logger.error("Fugu-Job fehlgeschlagen: %s", exc)
            result = {"ok": False, "answer": "", "error": str(exc)[:200]}
        try:
            self._finish(job, result)
        finally:
            # Erst NACH Protokoll/Meldung als beendet markieren — wer auf "kein Job
            # mehr" wartet (is_idle, Tests), sieht dann auch das fertige Protokoll.
            with self._lock:
                self.job = None
                pending, self.pending = self.pending, None
            if pending is not None:
                self.start_threadsafe(pending)       # meldet sich wie jeder Job mit dem Ergebnis

    def _finish(self, job: dict, result: dict) -> None:
        question = job["question"]
        if result.get("cancelled"):
            # „Stopp“ während des Nachdenkens (2026-10-31): die Presence-Schicht hat den Abbruch schon bestätigt
            self.last_result = {"id": job["id"], "mode": job["mode"], "question": question[:200], "ok": False,
                                "cancelled": True, "finished_at": _now_iso()}
            self.last_answer = {"question": question[:200], "ok": False, "cancelled": True, "text": ""}
            self._broadcast({"type": "fugu_result", **self.last_result})
            self_optimize.log_event("fugu_cancelled", job_id=job["id"], question=question[:200])
            return
        if result.get("ok"):
            answer = result["answer"]
            score = result.get("score")
            header = {"ensemble": "Gründlich durchdacht", "deep_local": "Antwort vom großen lokalen Modell"}.get(
                job["mode"], "Antwort vom großen Modell")
            detail = f" (Note {score:.1f}/5)" if isinstance(score, (int, float)) else ""
            if result.get("detail"):
                detail = f" ({result['detail']})"
            chat_text = f"{header}{detail}: {answer}"
            speech = "Ich habe gründlich nachgedacht — die ausführliche Antwort steht im Chat."
        elif job["mode"] == "deep_local":
            chat_text = speech = f"Deep Local hat nicht geklappt: {result.get('error') or 'unbekannter Fehler'}."
        else:
            chat_text = speech = (
                "Das gründliche Nachdenken hat leider nicht geklappt"
                + (f" ({result.get('error')})." if result.get("error") else ".")
            )
        self.last_answer = {"question": question[:200], "ok": bool(result.get("ok")),
                            "text": result["answer"] if result.get("ok") else chat_text}
        self.last_result = {
            "id": job["id"], "mode": job["mode"], "question": question[:200], "ok": bool(result.get("ok")),
            "score": result.get("score"), "roles": result.get("roles"), "rounds": result.get("rounds"),
            "duration_s": result.get("duration_s"), "finished_at": _now_iso(),
        }
        self._broadcast({"type": "message", "role": "trinity", "text": chat_text})
        self._broadcast({"type": "fugu_result", **self.last_result})
        source = result.get("source") or ("fugu" if job["mode"] == "ensemble" else "colibri")
        self_optimize.log_interaction(question, chat_text, intent="deep", source=source,
                                      meta={"fugu": self.last_result})
        if self.memory is not None:
            try:
                self.memory.log_message("trinity", chat_text)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Fugu-Ergebnis nicht in die Session geschrieben: %s", exc)
        if self.speak_fn is not None:
            try:
                self.speak_fn(speech)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Fugu-Ansage fehlgeschlagen: %s", exc)
        if self.telegram is not None and result.get("ok") and result.get("duration_s", 0) > 60:
            try:
                self.telegram.send_message_sync(f"🧠 {chat_text[:3500]}")
            except Exception as exc:  # noqa: BLE001
                logger.debug("Fugu-Telegram fehlgeschlagen: %s", exc)

    # ------------------------------------------------------------------
    # Rollen
    # ------------------------------------------------------------------
    def _context_prompt(self, question: str) -> str:
        if self.memory is None:
            return "Du bist Trinity, ein kluger, direkter Freund."
        try:
            context = self.memory.get_context(current_message=question, context_id=self.context_fn())
            return context.get("combined") or "Du bist Trinity, ein kluger, direkter Freund."
        except Exception:  # noqa: BLE001
            return "Du bist Trinity, ein kluger, direkter Freund."

    def _worker_model(self, question: str, task_type: str) -> str:
        if self.worker:
            return self.worker
        if task_type == "code":
            return self.code_model
        router = self.fugu_router
        if router is not None:
            try:
                learned = router.decide(question, task_type, rule_model=self.primary_model)
                if learned is not None and learned.act:
                    return learned.model
            except Exception as exc:  # noqa: BLE001
                logger.debug("Fugu-Router für Worker-Wahl nicht nutzbar: %s", exc)
        try:
            target = self.router._resolve_target(task_type)
        except Exception:  # noqa: BLE001
            target = None
        # Testkampagne 2026-09-25, real gesehen: bei reasoning/decision nennt
        # llm_routing DeepSeek — dann waren Thinker, Worker UND Verifier dasselbe
        # Modell, ohne jede Modellvielfalt. Der Worker ist deshalb nie der Thinker.
        if target and target != "claude" and target != self.thinker:
            return target
        return self.primary_model if self.primary_model != self.thinker else (self.code_model or self.primary_model)

    def _verifier_model(self, worker_model: str) -> str:
        """Ein ANDERES Modell als der Worker prüft (unabhängiges Urteil): der
        Worker ist nicht das Hauptmodell -> Hauptmodell; sonst der Thinker."""
        if self.verifier:
            return self.verifier
        if worker_model != self.primary_model:
            return self.primary_model
        return self.thinker if self.thinker != worker_model else worker_model

    def _ask_role(self, model: str, system: str, prompt: str, task_type: str, response_format=None,
                  cancel=None) -> tuple[str, str]:
        """(Text, Quelle). Das Rollen-Modell direkt über LocalLLMService — fällt
        es aus (fehlt, Timeout, RAM), übernimmt der ModelRouter mit seiner
        normalen Fallback-Kette (Regel 4). "colibri" als Rolle geht an Colibri.
        `cancel` (Hintergrundvergleich): bricht den Aufruf ab, sobald es wahr wird —
        dann BackgroundCancelled statt des Router-Rückfalls."""
        messages = [{"role": "user", "content": prompt}]
        if model == "colibri" and self.colibri is not None and getattr(self.colibri, "enabled", False):
            try:
                result = self.colibri.chat(messages, system_prompt=system, timeout=self.colibri_timeout, task_type="fugu_thinker")
                return result["text"], f"colibri-{result.get('model')}"
            except Exception as exc:  # noqa: BLE001
                logger.warning("Colibri als Fugu-Rolle fehlgeschlagen, nutze lokal: %s", exc)
        elif model and self.local is not None:
            kwargs = {"task_type": task_type, "timeout": self.role_timeout}
            if response_format is not None:
                kwargs["response_format"] = response_format
                kwargs["options"] = {"temperature": 0}
            if cancel is not None:
                kwargs["cancel"] = cancel
            try:
                return strip_think(self.local.ask(model, system, messages, **kwargs)), f"ollama-{model}"
            except Exception as exc:  # noqa: BLE001
                if getattr(exc, "kind", None) == "cancelled":
                    raise BackgroundCancelled(str(exc)) from exc
                logger.warning("Fugu-Rolle mit %s fehlgeschlagen, nutze den ModelRouter: %s", model, exc)
        if cancel is not None and cancel():
            raise BackgroundCancelled("vor dem Router-Rückfall abgebrochen")
        kwargs = {"task_type": task_type, "timeout_seconds": self.role_timeout}
        if response_format is not None:
            kwargs["response_format"] = response_format
        result = self.router.ask(system, messages, **kwargs)
        if result.get("source") == "fallback":
            return "", "fallback"
        return strip_think(result.get("text", "")), str(result.get("source", ""))

    def cloud_verifier_target(self, question: str) -> tuple[str, str] | None:
        """(Anbieter, Modell), wenn Groq diese Frage prüfen darf — sonst None (lokaler Prüfer)."""
        if not self.cloud_verifier or self.cloud is None:
            return None
        try:
            from backend.services.specialists import SpecialistRouter, fast_local_reason

            if fast_local_reason(question) is not None:
                return None
            provider, model = SpecialistRouter(self._settings, cloud=self.cloud).target("fast")
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben lokal
            logger.debug("Cloud-Prüfer nicht nutzbar: %s", exc)
            return None
        return (provider, model) if provider else None

    def _ask_cloud_verifier(self, target: tuple[str, str], system: str, prompt: str) -> tuple[str, str]:
        provider, model = target
        try:
            reply = self.cloud.call_sync(provider, model, [{"role": "user", "content": prompt}], system_prompt=system,
                                         max_tokens=1024, timeout=30, task_type="chat")
            return strip_think(str(reply.get("text") or "")), f"cloud-{provider}"
        except Exception as exc:  # noqa: BLE001 — Regel 4: der lokale Prüfer übernimmt
            logger.info("Cloud-Prüfer %s fehlgeschlagen (%s) — prüfe lokal", provider, exc)
            return "", ""

    def verify(self, question: str, answer: str, verifier_model: str, plan: str = "", cancel=None,
               cloud_target: tuple[str, str] | None = None) -> QualityScore | None:
        prompt = (
            f"Frage des Nutzers:\n{question.strip()[:3000]}\n\n"
            + (f"Plan des Thinkers (nur zur Einordnung):\n{plan.strip()[:2000]}\n\n" if plan else "")
            + f"Zu bewertende Antwort:\n{answer.strip()[:6000]}"
        )
        if cloud_target is not None:
            text, source = self._ask_cloud_verifier(cloud_target, VERIFIER_SYSTEM, prompt)
            score = parse_decision(QualityScore, text) if text else None
            if score is not None:
                score.model = source
                return score
        text, source = self._ask_role(verifier_model, VERIFIER_SYSTEM, prompt, "decision",
                                      response_format=QualityScore.llm_json_schema(), cancel=cancel)
        score = parse_decision(QualityScore, text)
        if score is not None:
            score.model = source
        return score

    def verify_numbers(self, question: str, answer: str, verifier_model: str,
                       cloud_target: tuple[str, str] | None = None) -> QualityScore | None:
        """Zweiter Prüfdurchgang nur für die Rechnung (siehe NUMBER_CHECK_SYSTEM)."""
        prompt = f"Frage des Nutzers:\n{question.strip()[:3000]}\n\nZu prüfende Antwort:\n{answer.strip()[:6000]}"
        if cloud_target is not None:
            text, source = self._ask_cloud_verifier(cloud_target, NUMBER_CHECK_SYSTEM, prompt)
            score = parse_decision(QualityScore, text) if text else None
            if score is not None:
                score.model = source
                return score
        text, source = self._ask_role(verifier_model, NUMBER_CHECK_SYSTEM, prompt, "decision")
        score = parse_decision(QualityScore, text)
        if score is not None:
            score.model = source
        return score

    def _log_score(self, question: str, task_type: str, arm: str | None, score: QualityScore, origin: str) -> None:
        if not arm:
            return
        self_optimize.log_event(
            "quality_score", question=question[:1500], task_type=task_type, arm=arm, score=score.score,
            needs_improvement=score.needs_improvement, category=score.category, issues=score.issues[:4],
            verifier=score.model, origin=origin,
        )

    # ------------------------------------------------------------------
    # Ensemble: Thinker -> Worker -> Verifier (-> Worker -> Verifier)
    # ------------------------------------------------------------------
    def run_ensemble(self, question: str, task_type: str | None = None, on_phase=None) -> dict:
        from backend.agents.orchestrator import classify_task_type

        started = time.monotonic()
        task_type = task_type or classify_task_type(question)
        phase = on_phase or (lambda *_a, **_k: None)
        worker_model = self._worker_model(question, task_type)
        verifier_model = self._verifier_model(worker_model)
        cloud_target = self.cloud_verifier_target(question)
        roles = {"thinker": self.thinker, "worker": worker_model,
                 "verifier": f"{cloud_target[0]}:{cloud_target[1]}" if cloud_target else verifier_model}

        phase("thinker", model=self.thinker)
        plan, thinker_source = self._ask_role(self.thinker, THINKER_SYSTEM, question, "reasoning")
        system = (NEUTRAL_WORKER_CONTEXT if cloud_target else self._context_prompt(question)) + WORKER_INSTRUCTION
        prompt = question if not plan else f"{question}\n\nPlan des Thinkers:\n{plan[:4000]}"

        best: tuple[float, str, str] | None = None     # (score, answer, source)
        answer, source, rounds = "", "", 0
        issues: list[str] = []
        trace: list[dict] = []                         # pro Runde: Antwort, Noten, Mängel (fugu_run)
        check_numbers = self.number_check and _has_numbers(question)
        for round_index in range(self.max_rounds):
            rounds = round_index + 1
            phase("worker", model=worker_model, round=rounds)
            if round_index == 0:
                answer, source = self._ask_role(worker_model, system, prompt, task_type)
            else:
                revise = (
                    f"{prompt}\n\nDeine bisherige Antwort:\n{answer[:5000]}\n\nKritik des Prüfers:\n- "
                    + "\n- ".join(issues or ["Antwort ist noch nicht gut genug."])
                    + "\n\nÜberarbeite die Antwort so, dass alle Kritikpunkte behoben sind. Gib NUR die neue, "
                    "vollständige Antwort auf Deutsch aus — ohne die alte Fassung zu wiederholen und ohne Hinweis "
                    "darauf, dass sie überarbeitet wurde. Beginne direkt mit dem Inhalt: keine Bewertung der alten "
                    "Antwort oder des Plans, kein Wort über die Kritik."
                )
                answer, source = self._ask_role(worker_model, system, revise, task_type)
                answer = strip_revision_preamble(answer, question)
            if not answer:
                break
            step = {"round": rounds, "answer": answer[:TRACE_CHARS], "source": source}
            trace.append(step)
            phase("verifier", model=verifier_model, round=rounds)
            score = self.verify(question, answer, verifier_model, plan, cloud_target=cloud_target)
            if score is None:
                step["verdict"] = None
                best = best or (0.0, answer, source)
                break
            step["verdict"] = {"score": score.score, "category": score.category, "issues": score.issues[:4]}
            accepted = not score.needs_improvement or score.score >= self.accept_score
            if accepted and check_numbers:
                phase("verifier", model=verifier_model, round=rounds, check="numbers")
                recheck = self.verify_numbers(question, answer, verifier_model, cloud_target=cloud_target)
                step["number_check"] = None if recheck is None else {
                    "score": recheck.score, "category": recheck.category, "issues": recheck.issues[:4]}
                if recheck is not None and (recheck.needs_improvement or recheck.category == "incorrect"
                                            or recheck.score < self.accept_score):
                    score = QualityScore(
                        score=min(score.score, recheck.score), needs_improvement=True, category="incorrect",
                        issues=recheck.issues or ["Die Zahlen stimmen nicht."], model=recheck.model,
                    )
                    accepted = False
            self._log_score(question, task_type, arm_from_source(source), score, "ensemble")
            if best is None or score.score > best[0]:
                best = (score.score, answer, source)
            if accepted:
                break
            issues = score.issues
        duration = round(time.monotonic() - started, 1)
        if best is None or not best[1]:
            self_optimize.log_event("fugu_run", question=question[:500], task_type=task_type, roles=roles,
                                    rounds=rounds, score=None, duration_s=duration, ok=False,
                                    plan=plan[:TRACE_CHARS], trace=trace)
            return {"ok": False, "answer": "", "error": "kein Modell hat geantwortet", "roles": roles,
                    "rounds": rounds, "duration_s": duration}
        final_score = best[0] if best[0] > 0 else None
        result = {
            "ok": True, "answer": best[1], "score": final_score, "source": f"fugu:{best[2]}",
            "roles": {**roles, "thinker_source": thinker_source}, "rounds": rounds, "duration_s": duration,
            "task_type": task_type,
        }
        # Plan und Rundenverlauf gekürzt mitprotokolliert (Live-Test 2026-09-26: ein Fehlgriff mit 5/5
        # war ohne sie nicht nachvollziehbar).
        self_optimize.log_event("fugu_run", question=question[:500], task_type=task_type, roles=roles,
                                rounds=rounds, score=final_score, duration_s=duration, ok=True,
                                plan=plan[:TRACE_CHARS], thinker_source=thinker_source, trace=trace,
                                number_check=check_numbers)
        return result

    def run_colibri(self, question: str, on_phase=None) -> dict:
        started = time.monotonic()
        phase = on_phase or (lambda *_a, **_k: None)
        phase("colibri", model=getattr(self.colibri, "model", "glm-5.2"))
        try:
            result = self.colibri.chat(
                [{"role": "user", "content": question}], system_prompt=self._context_prompt(question),
                timeout=self.colibri_timeout, task_type="deep",
            )
        except Exception as exc:  # noqa: BLE001 — ColibriError und alles andere: ehrlich melden
            return {"ok": False, "answer": "", "error": str(exc)[:200], "duration_s": round(time.monotonic() - started, 1)}
        return {"ok": True, "answer": result["text"], "source": f"colibri-{result.get('model')}",
                "roles": {"colibri": result.get("model")}, "rounds": 1,
                "duration_s": round(time.monotonic() - started, 1)}

    def run_deep_local(self, question: str, on_phase=None) -> dict:
        """Deep Local (Zieldatei 60): erst Speicher prüfen und den Plan zeigen (60.5), dann das große lokale Modell
        über Ollama fragen — Schichten im Grafikspeicher, Rest im Arbeitsspeicher, Überhang von der SSD (use_mmap).
        Ein Spiel hat Vorrang (60.3): vor dem Start wird gewartet, ein laufender Aufruf bricht ab und startet nach
        dem Spiel neu (der Spielmodus entlädt alle Modelle). Abbruch durch den Nutzer jederzeit."""
        started = time.monotonic()
        phase = on_phase or (lambda *_a, **_k: None)
        deep = local_runtime.deep_settings(self._settings)
        adapter = local_runtime.OllamaAdapter(str(cfg_get(self._settings, "local_llm.base_url",
                                                          "http://127.0.0.1:11434")))
        manager = self.task_manager

        def stopped() -> bool:
            user = manager.cancel_requested() if manager is not None and current_task_id() else False
            return bool(user) or bool(self.game_active())

        primary_loaded = self.local.is_model_loaded(self.primary_model)
        restarts = 0
        while True:
            while self.game_active():
                phase("deep_wait", model=deep["model"])
                with blocked("Spiel läuft — Deep Local wartet"):
                    time.sleep(self.deep_poll_seconds)
            phase("deep_plan", model=deep["model"])
            plan = local_runtime.deep_plan(adapter, deep)
            if plan["mode"] not in local_runtime.RUNNABLE:
                return {"ok": False, "answer": "", "error": f"{plan['model']}: {plan['text']}",
                        "duration_s": round(time.monotonic() - started, 1)}
            if restarts == 0:
                self._broadcast({"type": "message", "role": "trinity",
                                 "text": f"Deep Local mit {plan['model']}: {plan['text']}."})
            phase("deep_local", model=plan["model"], plan_mode=plan["mode"])
            try:
                answer = self.local.ask(plan["model"], self._context_prompt(question),
                                        [{"role": "user", "content": question}], task_type="deep",
                                        timeout=deep["timeout_minutes"] * 60, options=plan["options"],
                                        cancel=stopped)
                break
            except LocalLLMError as exc:
                self._release_deep(plan["model"], primary_loaded)   # auch nach Abbruch nicht geladen lassen
                if manager is not None and current_task_id():
                    manager.checkpoint()                  # Abbruch durch den Nutzer -> TaskCancelled
                if self.game_active() and restarts < self.deep_max_restarts:
                    restarts += 1
                    continue                              # nach dem Spiel neu, der Plan wird neu gerechnet
                return {"ok": False, "answer": "", "error": str(exc)[:200],
                        "duration_s": round(time.monotonic() - started, 1)}
        seconds = time.monotonic() - started
        usage = self.local.last_usage() or {}
        share = next((m["gpu_share"] for m in adapter.loaded() if m["name"] == plan["model"]), None)
        self._release_deep(plan["model"], primary_loaded)
        detail = [plan["model"]]
        if isinstance(share, (int, float)):
            detail.append(f"{round(share * 100)} % im Grafikspeicher")
        if usage.get("output") and usage.get("eval_seconds"):     # Ollamas Erzeugungsdauer, ohne Ladezeit
            detail.append(f"gemessen {usage['output'] / usage['eval_seconds']:.1f} Token/s".replace(".", ","))
        return {"ok": True, "answer": strip_think(answer), "source": f"deep_local:{plan['model']}",
                "roles": {"deep_local": plan["model"]}, "rounds": 1 + restarts, "detail": ", ".join(detail),
                "duration_s": round(seconds, 1)}

    def _release_deep(self, model: str, primary_loaded: bool) -> None:
        """Grafik- und Arbeitsspeicher zurück an das Alltagsmodell (während eines Spiels ohne Vorladen)."""
        if model == self.primary_model:
            return
        self.local.unload_model(model)
        if primary_loaded and not self.game_active():
            self.local.warm_up(self.primary_model)

    # ------------------------------------------------------------------
    # Hintergrund-Vergleiche (Lerndaten für den Router, Standard AUS)
    # ------------------------------------------------------------------
    @staticmethod
    def _today() -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _pick_eval_case(self) -> tuple[dict, str] | None:
        router = self.fugu_router
        if router is None:
            return None
        entries = self_optimize._read_interactions()
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.bg_lookback_days)
        already = {str(e.get("interaction_ts")) for e in entries if isinstance(e, dict) and e.get("type") == "fugu_eval"}
        already |= self._bg_evaluated
        counts = {arm: info.get("samples", 0) for arm, info in router.stats().get("arms", {}).items()}
        for entry in reversed(entries):
            if not isinstance(entry, dict) or entry.get("type") != "interaction":
                continue
            if str(entry.get("timestamp")) in already or entry.get("intent") not in router.task_types:
                continue
            try:
                ts = datetime.fromisoformat(str(entry.get("timestamp")))
            except ValueError:
                continue
            if (ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)) < cutoff:
                break
            answered_by = arm_from_source(entry.get("source"))
            text = str(entry.get("user_text") or "")
            if not answered_by or len(text.split()) < 4:
                continue
            others = [c for c in router.candidates if c != answered_by and c != self.code_model]
            if not others:
                continue
            alternative = min(others, key=lambda arm: counts.get(arm, 0))
            return entry, alternative
        return None

    def maybe_background_eval(self, is_idle) -> dict | None:
        """Ein Vergleich, wenn erlaubt und Trinity untätig ist. Nie eine Exception."""
        if not self.bg_enabled or self.job is not None:
            return None
        today = self._today()
        if self._bg_done.get(today, 0) >= self.bg_max_per_day:
            return None
        entry = None
        try:
            if not is_idle(self.bg_idle_minutes):
                return None
            case = self._pick_eval_case()
            if case is None:
                return None
            entry, alternative = case
            question = str(entry.get("user_text"))
            original = str(entry.get("trinity_text") or "")
            task_type = str(entry.get("intent") or "default")
            self._bg_evaluated.add(str(entry.get("timestamp")))
            # 2026-09-27 (echt beobachtet): einmal gestartet, lief der Vergleich durch — lud deepseek-r1:14b und
            # bewertete, während der Nutzer schon fragte (Ollama arbeitet eins nach dem anderen ab, 88 s Antwort).
            # Jetzt bricht jeder Modellaufruf ab, sobald Trinity nicht mehr untätig ist.
            user_active = lambda: not is_idle(0)  # noqa: E731
            alt_answer, alt_source = self._ask_role(alternative, self._context_prompt(question), question, task_type,
                                                    cancel=user_active)
            if not alt_answer or user_active():
                return None
            verifier = self.verifier or self.primary_model
            results = {}
            for arm, answer in ((arm_from_source(entry.get("source")), original), (arm_from_source(alt_source), alt_answer)):
                if not arm or not answer:
                    continue
                if user_active():
                    raise BackgroundCancelled("Nutzer aktiv")
                score = self.verify(question, answer, verifier, cancel=user_active)
                if score is not None:
                    self._log_score(question, task_type, arm, score, "background_eval")
                    results[arm] = score.score
            self._bg_done = {today: self._bg_done.get(today, 0) + 1}
            self_optimize.log_event("fugu_eval", interaction_ts=entry.get("timestamp"), task_type=task_type,
                                    scores=results, alternative=alternative)
            logger.info("Fugu-Hintergrundvergleich: %s", results)
            return results
        except BackgroundCancelled as exc:
            # Zählt nicht als erledigt und darf beim nächsten Leerlauf wieder drankommen.
            if entry is not None:
                self._bg_evaluated.discard(str(entry.get("timestamp")))
            logger.info("Fugu-Hintergrundvergleich abgebrochen — Trinity wird gebraucht (%s)", exc)
            return None
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Fugu-Hintergrundvergleich übersprungen: %s", exc)
            return None
