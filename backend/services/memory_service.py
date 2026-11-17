"""
MemoryService — einziger Zugriffspunkt auf den Obsidian Vault (Regel 8: nie
rohe JSON-Dateien für Inhalte, immer der Vault als echte Markdown-Dateien).

Baut den Kontext für jeden Trinity-Call exakt nach dem in CLAUDE.md
festgelegten Schema:

    [SYSTEM]     identity.md — ~300 Tokens — nie komprimiert
    [FAKTEN]     Fakten/*.md — ~400 Tokens — nie komprimiert
    [SESSION]    Sessions/HEUTE.md komprimiert — ~200 Tokens
    [AKTIV]      Letzte 8 Nachrichten — ~600 Tokens
    GESAMT:      ~1.500 Tokens konstant

Kein Absturz wenn der Vault (noch) nicht existiert oder Dateien fehlen
(Regel 4/10) — `get_context()` liefert dann einfach leere Abschnitte.

Token-Schätzung bewusst einfach (Zeichen/4) statt eines echten Tokenizers —
reicht als Budget-Richtwert, keine exakte Abrechnung (analog token_log.py).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.memory_service")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Beta 1.2: Vorlage für einen frischen Vault (neutrales identity.md ohne
# persönliche Daten). Nur Dateien, die im Vault noch FEHLEN, werden kopiert.
VAULT_TEMPLATE_DIR = PROJECT_ROOT / "config" / "vault_template"
VAULT_SUBDIRS = ("Fakten", "Sessions", "Projekte", "Entscheidungen", "FAQs", "research")
# Memory Explorer (27.2): Herkunft je Fakt — nur Schlüssel (Hash), Quelle und Zeitpunkt, nie der Fakt-Text (Regel 8)
FACT_ORIGINS_FILE = "Fakten/trinity-herkunft.json"


def fact_key(fact: str) -> str:
    """Schlüssel eines Fakts für die Herkunft: Hash des normalisierten Texts, gleich normalisiert wie im Schlaf."""
    from backend.services.sleep_review import _norm

    return hashlib.sha256(_norm(fact).encode("utf-8")).hexdigest()[:16]

VERLAUF_HEADER = "## Verlauf"
# Live-Test 2026-10-27 (84 Züge, echt): die Zusammenfassung blieb die ganze Sitzung 250–550 Zeichen lang, weil jede
# Kompression nur die letzten ~10 Nachrichten neu zusammenfasste — das Codewort von Zug 12 war bei Zug 27 weg, und
# Trinity erfand eins. Seitdem baut sie auf der bisherigen auf; Obergrenze, damit das Kontext-Budget (CLAUDE.md
# ~1.500 Tokens) für die letzten Nachrichten reicht.
SUMMARY_MAX_CHARS = 600
# Vergleichslauf 2026-10-27 (echt): auch die aufbauende Zusammenfassung ließ das Codewort fallen — qwen2.5:7b schreibt
# sie bei jeder Kompression neu und wählt dabei aus. Was der Nutzer selbst über sich gesagt hat, behält deshalb der
# Code wörtlich (Merkposten), das Modell fasst nur den Rest zusammen.
NOTES_HEADER = "Merkposten (wörtlich vom Nutzer):"
MAX_NOTES = 8
MAX_NOTE_CHARS = 200
# Tagestest-Befund „gespraechsanfang“ (2026-10-27, echt, zwei von drei Läufen): „Worüber haben wir ganz am Anfang
# gesprochen?“ — die neu geschriebene Zusammenfassung hatte den Anfang verloren, Trinity nannte Merkposten oder erfand
# eine Einführung. Die ersten Fragen des Tages behält deshalb ebenfalls der Code wörtlich.
OPENING_HEADER = "Gesprächsanfang — damit hat das heutige Gespräch begonnen (Nutzer, wörtlich):"
MAX_OPENING = 4
MAX_OPENING_CHARS = 100
# Tagestest 2026-10-28 (echt, f03): „Erinnere dich: Was hatten wir vorhin über Einstein gesagt?“ — 35 Züge später stand
# Einstein in keiner Zusammenfassung mehr, Trinity verwechselte ihn mit Gutenberg. Was die Kompression aus HEUTE.md
# nimmt, landet wörtlich im Tagesverlauf; fragt der Nutzer zurück, kommt der passende Wortwechsel in den Kontext.
TRANSCRIPT_PATH = "Sessions/HEUTE-verlauf.md"
RECALL_HEADER = "[RÜCKBLICK — wörtlich aus dem früheren Teil des heutigen Gesprächs]"
MAX_RECALL_EXCHANGES = 2
MAX_RECALL_CHARS = 240
# Tagestest 2026-10-31 (k04, echt, erstmals seit dem Fix vom 28.10.): „Worüber haben wir ganz am Anfang gesprochen?“ ->
# „über dein morgendliches Lauftraining, … Pasta und einen Wochenplan“ (Block J, Zug ~60) — der Gesprächsanfang stand
# als Liste in [SESSION], das Modell nahm trotzdem die Zusammenfassung. Fragen nach dem Anfang bekommen jetzt die
# ersten Wortwechsel des Tages wörtlich als Rückblick (die Stichwort-Suche fand dort nichts: nur Stoppwörter).
# Nachmessung 31.10.: mit „wörtlich“ in der Überschrift zitierte k04 den Block als Markdown-Liste
OPENING_RECALL_HEADER = ("[RÜCKBLICK — so hat das heutige Gespräch begonnen. Nenne die Themen kurz in eigenen Worten, "
                         "ohne die Nachrichten zu zitieren]")
_OPENING_ASK_RE = re.compile(r"\b(?:am|zu) (?:anfang|beginn)\b|\banfangs\b|\bat the (?:very )?(?:beginning|start)\b",
                             re.IGNORECASE)
MAX_OPENING_RECALL = 3
MAX_OPENING_REPLY_CHARS = 160
# Wortwechsel über angehängte Dateien (_file_talk_flags) stehen im Kontext und im Transkript der Kompression so
FILE_TALK_USER_LABEL = "Nutzer (fragt zu einer angehängten Datei)"
FILE_TALK_TRINITY_LABEL = "Trinity (über den Inhalt der Datei — keine Aussage über den Nutzer)"
_LOOK_BACK_RE = re.compile(r"\b(?:vorhin|vorher|am anfang|anfangs|zu beginn|erinnere dich|erinnerst du dich|"
                           r"weißt du noch|was hatten wir|worüber haben wir|earlier|at the beginning|"
                           r"do you remember)\b", re.IGNORECASE)
_RECALL_WORD_RE = re.compile(r"[a-zäöüß0-9]{4,}", re.IGNORECASE)
# 2026-11-11 (eigenes Gedächtnis, memory_recall.py): Rückfragen über frühere Tage — dann sucht Trinity auch in den
# Sitzungen und Notizen der Vergangenheit, falls der heutige Verlauf nichts Passendes hat.
_LONG_BACK_RE = re.compile(r"\b(?:letzte[nrs]? (?:woche|monat|mal)|neulich|damals|letztens|gestern|vorgestern|"
                           r"vor (?:ein paar|einigen|zwei|drei|kurzem) (?:tagen|wochen|monaten)?|"
                           r"(?:haben|hatten) wir (?:mal|schon mal|schon einmal)|früher mal|"
                           r"last (?:week|month|time)|the other day|yesterday)\b", re.IGNORECASE)
LONG_RECALL_HEADER = ("[RÜCKBLICK — aus früheren Gesprächen und Notizen in deinem Gedächtnis, mit Datum. Nur nutzen, "
                      "wenn es zur Frage passt; sonst sag ehrlich, dass du dazu nichts mehr weißt]")
MAX_LONG_RECALL_CHARS = 420
_RECALL_STOPWORDS = {"erinnere", "erinnerst", "vorhin", "vorher", "hatten", "haben", "gesagt", "gesprochen",
                     "besprochen", "geredet", "worüber", "anfang", "anfangs", "beginn", "ganz", "heute", "noch",
                     "nochmal", "weißt", "dich", "über", "darüber", "eigentlich", "genau", "dazu", "what", "earlier",
                     "remember", "said", "about", "talked", "beginning", "were", "have"}
_FIRST_PERSON_RE = re.compile(r"\b(?:ich|mein|meine|meinen|meinem|meiner|meins|mir|mich|wir|unser|unsere|uns)\b",
                              re.IGNORECASE)
_QUESTION_START_RE = re.compile(r"^\s*(?:wie|was|wo|wann|warum|wieso|weshalb|wer|wem|wen|welche[rsmn]?|woher|wohin|"
                                r"womit|wozu|kannst|könntest|hast|bist|weißt|erinnere|erinnerst)\b", re.IGNORECASE)
# Tagestest 2026-10-30 (echt, lange Sitzung f01): „Zeig mir ein Beispiel.“ und „Empfiehl mir ein gutes Buch …“ standen
# als Merkposten in HEUTE.md — „Was weißt du über mich?“ zählte sie als Erzähltes auf („Ich empfehle dir ein
# Beispiel.“), und jede Aufforderung verdrängt einen echten Merkposten (höchstens MAX_NOTES). Eine Aufforderung („Zeig
# mir …“, „Fass unser Gespräch … zusammen“) sagt nichts über den Nutzer; „Bei mir …“, „Für uns …“ schon.
_REQUEST_RE = re.compile(
    r"^\s*(?:(?:und|dann|jetzt|also|bitte)\s+)*"
    r"(?!(?:und|dann|jetzt|also|bitte|aber|oder|bei|für|fuer|mit|zu|von|an|auf|nach|über|ueber|unter|vor|hinter|"
    r"neben|zwischen|ohne|gegen|um|aus|seit|außer|ausser|laut|wegen|heute|morgen|gestern)\b)"
    r"[\wäöüß]+\s+(?:(?:mal|doch|bitte|noch)\s+)*(?:mir|mich|uns|unser\w*)\b", re.IGNORECASE)
ZUSAMMENFASSUNG_HEADER = "## Zusammenfassung"

# Fähigkeiten-Test 2026-10-28 (echt): aus der FRAGE „Was esse ich gern?“ speicherte die automatische Extraktion den
# schon bekannten Fakt noch einmal („dass dein Lieblingsessen Pizza ist“) — der Prompt sagt „keine Frage, nichts
# Bekanntes“, qwen2.5:7b hält sich nicht immer daran. Deshalb prüft das jetzt der Code; „dass …“ fällt weg.
_SINGLE_QUESTION_RE = re.compile(r"^[^.!?\n]*\?[\s?!]*$")
_FACT_LEAD_RE = re.compile(r"^\s*(?:-\s*)?(dass|daß|that)\s+", re.IGNORECASE)
# Kunden-Test 2026-11-11 (echt): „Merke dir bitte: Ich trinke …“ wurde zu „Gemerkt: Bitte: Ich trinke …“
_FACT_FILLER_RE = re.compile(r"^\s*(?:(?:bitte|mal|please)\b[\s,:.!]*)+", re.IGNORECASE)
# Tagestest 2026-10-29 (echt, Trainingslager b05/hb4): ohne „dass“ blieb die Nebensatz-Wortstellung stehen — „Gemerkt:
# Ich gerne Schach spiele“, so auch in der Faktendatei. Bei einfachen Sätzen rückt das Verb an die zweite Stelle.
_SUBJECT_PRONOUNS = {"ich", "du", "er", "sie", "es", "wir", "ihr", "man"}
_DETERMINER_RE = re.compile(r"^(?:mein|dein|sein|ihr|unser|der|die|das|ein)(?:e|er|es|en|em)?$", re.IGNORECASE)
_SEPARABLE_PREFIX_RE = re.compile(r"^(?:ab|an|auf|aus|bei|ein|fest|fort|heim|her|hin|los|mit|nach|vor|weg|weiter|zu|"
                                  r"zurück|zusammen)", re.IGNORECASE)
_CLAUSE_JOINERS = {"und", "oder", "aber", "weil", "wenn", "dass", "daß", "ob"}
_FACT_WORD_RE = re.compile(r"[a-zäöüß0-9]{3,}", re.IGNORECASE)
_FACT_STOPWORDS = {"dass", "daß", "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "dein", "deine",
                   "deinen", "deinem", "deiner", "mein", "meine", "meinen", "meinem", "meiner", "sein", "seine", "ist",
                   "sind", "hat", "haben", "und", "oder", "nutzer", "nutzers", "user", "the", "that", "your", "his",
                   "her", "has", "are", "was", "gern", "gerne", "sehr", "auch", "nicht", "mag", "magst", "likes"}
DUPLICATE_FACT_OVERLAP = 0.6


def _main_clause(clause: str) -> str:
    """„ich gerne Schach spiele“ -> „ich spiele gerne Schach“: das Verb eines einfachen dass-Satzes an die zweite Stelle.
    Unklare Fälle (Komma, und/oder, trennbares Verb, kein erkennbares Subjekt) bleiben unverändert."""
    body = clause.rstrip(" .!")
    words = body.split()
    if len(words) < 3 or "," in body or any(w.lower() in _CLAUSE_JOINERS for w in words):
        return clause
    verb = words[-1]
    if not (verb.isalpha() and verb.islower()) or _SEPARABLE_PREFIX_RE.match(verb):
        return clause
    if words[0].lower() in _SUBJECT_PRONOUNS:
        size = 1
    elif _DETERMINER_RE.match(words[0]):
        nouns = [i for i, w in enumerate(words[1:-1], start=1) if w[:1].isupper()]
        if not nouns:
            return clause
        after = nouns[0] + 1
        # „meine Schwester Ronja heißt“ -> „… heißt Ronja“; „meine Schwester Ronja in Lübeck wohnt“ bleibt (Beifügung)
        if after < len(words) - 2 and words[after][:1].isupper():
            return clause
        size = after
    else:
        return clause
    if size >= len(words) - 1:
        return clause
    return " ".join(words[:size] + [verb] + words[size:-1]) + clause[len(body):]


def clean_fact(fact: str) -> str:
    """„dass mein Testfahrrad petrolblau ist“ -> „Mein Testfahrrad ist petrolblau“ (ohne Vorspann, Verb an zweiter
    Stelle, großer Anfang)."""
    raw = _FACT_FILLER_RE.sub("", str(fact or ""))
    lead = _FACT_LEAD_RE.match(raw)
    text = raw[lead.end():].strip() if lead else raw.strip()
    if lead and lead.group(1).lower() in ("dass", "daß"):
        text = _main_clause(text)
    return text[:1].upper() + text[1:] if text else text


def _fact_words(text: str) -> set[str]:
    return {w.lower() for w in _FACT_WORD_RE.findall(text)} - _FACT_STOPWORDS


def is_known_fact(fact: str, facts_text: str) -> bool:
    """Steckt der Inhalt schon in einer Zeile der Faktendatei (≥ 60 % der Inhaltswörter)?"""
    words = _fact_words(fact)
    if not words:
        return False
    return any(len(words & _fact_words(line)) / len(words) >= DUPLICATE_FACT_OVERLAP
               for line in str(facts_text or "").splitlines() if line.strip())

_ENTRY_RE = re.compile(r"\*\*(User|Trinity):\*\*\s*(.+?)(?=\n\*\*(?:User|Trinity):\*\*|\Z)", re.DOTALL)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


def _slugify(text: str) -> str:
    """Für Dateinamen (save_research()): Umlaute transliteriert (ae/oe/ue/ss,
    gleiche Konvention wie in Commit-Nachrichten dieses Projekts), alles
    andere außer a-z0-9 wird zu '-'. Nie leer (Aufrufer setzt sonst einen
    Fallback-Namen)."""
    normalized = (
        text.strip().lower()
        .replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    )
    slug = re.sub(r"[^a-z0-9]+", "-", normalized)
    return slug.strip("-")[:60]


def _no_model_answered(result) -> bool:
    """True, wenn der ModelRouter keine echte Antwort lieferte (`source` ist
    "fallback": weder lokales Modell noch Claude hat geantwortet, `text` ist nur
    die Entschuldigung). Solche Texte gehören nie in den Vault."""
    return isinstance(result, dict) and result.get("source") == "fallback"


class MemoryService:
    def __init__(self, settings: dict):
        vault_path = cfg_get(settings, "memory.vault_path", "")
        self.vault_path = Path(vault_path) if vault_path else None
        self.facts_file = cfg_get(settings, "memory.facts_file", "Fakten/trinity-fakten.md")
        self.compress_after = cfg_get(settings, "memory.session_compress_after_messages", 10)
        # 2026-10-27: die Kompression läuft im Hintergrund (TrinityCore._compress_later) — HEUTE.md wird nur unter
        # dieser Sperre gelesen und geschrieben, der lange Modell-Aufruf liegt außerhalb
        self._session_lock = threading.RLock()
        self.facts_lock = threading.RLock()   # Fakten-Datei und Herkunft: append_fact und Memory Explorer
        self.token_budget = cfg_get(settings, "memory.context_token_budget", 1500)
        # Beta 1.2: legt einen fehlenden Vault samt Ordnern und identity.md-
        # Vorlage an. Code-Default AUS (wie llm.streaming_enabled): bestehende
        # Aufrufer/Tests mit einem Minimal-Settings-Dict verhalten sich exakt
        # wie vorher; settings.example.json setzt es auf true.
        if self.vault_path is not None and cfg_get(settings, "memory.auto_create_vault", False):
            self.ensure_vault()

        if self.vault_path is None or not self.vault_path.exists():
            logger.warning(
                "Obsidian-Vault nicht gefunden (%s) — MemoryService läuft mit leerem Kontext",
                self.vault_path,
            )

        # Zieldatei Block 2 (KERN): "Neue Fakten landen automatisch" — von
        # ProactiveAgent konsumiert (ein Satz, einmalig), siehe
        # maybe_extract_fact() weiter unten.
        self.pending_fact_notice: str | None = None
        # 2026-11-11: Langzeit-Erinnerung über frühere Tage (memory_recall.py, lokal mit Ollama-Embeddings)
        self.long_term = None
        if self.vault_path is not None and cfg_get(settings, "memory.long_term_recall", True):
            try:
                from backend.services.memory_recall import MemoryRecall

                self.long_term = MemoryRecall(settings, self.vault_path)
            except Exception as exc:  # noqa: BLE001 — Regel 4: ohne sie läuft das Gedächtnis wie bisher
                logger.warning("Langzeit-Erinnerung nicht verfügbar: %s", exc)

    # ------------------------------------------------------------------
    def ensure_vault(self) -> bool:
        """Legt den Vault-Ordner, die Standard-Unterordner und aus
        config/vault_template/ jede noch fehlende Datei an (v.a. identity.md).
        Überschreibt NIE etwas Vorhandenes — ein bestehender Vault (z.B. mit
        angepasster identity.md) bleibt unangetastet. Nur absolute Pfade
        (ein relativer Pfad hinge vom Arbeitsverzeichnis ab). Kein Absturz bei
        Rechte-/Pfadfehlern (Regel 4/10) — Trinity läuft dann mit leerem Kontext."""
        if self.vault_path is None:
            return False
        if not self.vault_path.is_absolute():
            logger.warning("memory.vault_path '%s' ist kein absoluter Pfad — Vault wird nicht angelegt", self.vault_path)
            return False
        try:
            for sub in VAULT_SUBDIRS:
                (self.vault_path / sub).mkdir(parents=True, exist_ok=True)
            if VAULT_TEMPLATE_DIR.is_dir():
                for template in VAULT_TEMPLATE_DIR.rglob("*"):
                    if not template.is_file():
                        continue
                    target = self.vault_path / template.relative_to(VAULT_TEMPLATE_DIR)
                    if target.exists():
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(template, target)
                    logger.info("Vault-Vorlage angelegt: %s", target)
            return True
        except OSError as exc:
            logger.warning("Vault konnte nicht angelegt werden (%s): %s", self.vault_path, exc)
            return False

    # ------------------------------------------------------------------
    def _read(self, rel_path: str) -> str:
        if self.vault_path is None:
            return ""
        path = self.vault_path / rel_path
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def _write(self, rel_path: str, content: str) -> None:
        if self.vault_path is None:
            return
        path = self.vault_path / rel_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as exc:
            logger.warning("Konnte Vault-Datei nicht schreiben (%s): %s", rel_path, exc)

    # ------------------------------------------------------------------
    def identity(self) -> str:
        return self._read("identity.md").strip()

    def facts(self) -> str:
        return self._read(self.facts_file).strip()

    def append_fact(self, fact: str, source: str = "remember") -> None:
        """Hängt einen neuen Fakt an die Fakten-Datei an (für den
        `remember`-Intent des Orchestrators — deterministisch, kein LLM
        nötig). `source` (remember, auto, setup, edit) landet mit Zeitpunkt
        in der Herkunft, die der Memory Explorer zeigt (27.2)."""
        with self.facts_lock:
            existing = self._read(self.facts_file)
            new_content = (existing.rstrip() + f"\n- {fact}\n") if existing.strip() else f"# Fakten\n\n- {fact}\n"
            self._write(self.facts_file, new_content)
            self.note_fact_origin(fact, source)

    def fact_origins(self) -> dict:
        """Herkunft je Fakt-Schlüssel ({source, time}); kaputte oder fremde Einträge gelten als unbekannt."""
        try:
            data = json.loads(self._read(FACT_ORIGINS_FILE) or "{}")
        except ValueError:
            return {}
        return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}

    def note_fact_origin(self, fact: str, source: str | None) -> None:
        """Herkunft eines Fakts setzen, `None` entfernt sie. Nie eine Exception: der Fakt zählt mehr (Regel 4)."""
        try:
            with self.facts_lock:
                origins = self.fact_origins()
                if source is None:
                    origins.pop(fact_key(fact), None)
                else:
                    origins[fact_key(fact)] = {"source": source, "time": datetime.now().isoformat(timespec="seconds")}
                self._write(FACT_ORIGINS_FILE, json.dumps(origins, ensure_ascii=False, indent=1) + "\n")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Herkunft des Fakts nicht gespeichert: %s", exc)

    def save_research(self, topic: str, content: str, source_urls: list[str] | None = None) -> str | None:
        """WebResearchAgent Feature 4 ("save_to_vault"): schreibt eine
        Recherche-Notiz nach `research/{YYYY-MM-DD}-{topic-slug}.md` —
        YAML-Header (date/topic/source_urls) + Markdown-Body, genau wie im
        Auftrag beschrieben. Nutzt `_write()` (legt `research/` bei Bedarf
        selbst an, Regel 4/10: kein Absturz bei fehlendem Vault). Gibt den
        geschriebenen VAULT-relativen Pfad zurück, oder None wenn `content`
        leer ist oder kein Vault konfiguriert ist — dann wurde nichts
        geschrieben, der Aufrufer soll das nicht als Erfolg missverstehen."""
        if not content or not content.strip():
            return None
        if self.vault_path is None:
            return None
        date = datetime.now().strftime("%Y-%m-%d")
        slug = _slugify(topic) or "recherche"
        rel_path = f"research/{date}-{slug}.md"
        urls = source_urls or []
        urls_yaml = "\n".join(f'  - "{u}"' for u in urls) if urls else "  []"
        header = (
            "---\n"
            f"date: {date}\n"
            f'topic: "{topic}"\n'
            f"source_urls:\n{urls_yaml}\n"
            "---\n\n"
        )
        self._write(rel_path, header + content.strip() + "\n")
        logger.info("Recherche gespeichert: %s", rel_path)
        return rel_path

    def maybe_extract_fact(self, user_text: str, model_router=None) -> str | None:
        """
        Automatische Fakt-Extraktion (Zieldatei Block 2, KERN) — getrennt vom
        expliziten "merke dir"-Pfad (orchestrator.handle_remember(), Keyword-
        basiert, deterministisch). Hier klassifiziert ein LLM-Call, ob die
        NUTZER-Nachricht (Trinitys eigene Antworten sind keine Fakten über
        den Nutzer) eine dauerhaft merkenswerte, neue Tatsache enthält.
        Bewusst konservativ: die Fakten-Datei ist laut CLAUDE.md "nie
        komprimiert" (wächst nur, wird nie zusammengefasst) — sie soll
        deshalb nicht mit Nebensächlichkeiten zugemüllt werden. Bekannte
        Fakten werden im Prompt mitgegeben, damit nichts doppelt gespeichert
        wird. Gibt den gespeicherten Fakt zurück (für die ProactiveAgent-
        Bestätigung "Neue Fakten extrahiert -> kurze Bestätigung") oder
        None. Nie ein Absturz (Regel 5) — bei Fehler wird nichts gespeichert.

        Bewusst NICHT Teil des kritischen Antwort-Pfads — der Aufrufer
        (TrinityCore) startet dies als Hintergrund-Thread, damit ein
        zusätzlicher LLM-Call hier keine spürbare Verzögerung der eigent-
        lichen Antwort verursacht.
        """
        if model_router is None or not user_text.strip():
            return None
        if _SINGLE_QUESTION_RE.match(user_text.strip()):
            return None                      # eine reine Frage enthält keine neue Tatsache über den Nutzer
        existing = self.facts()
        prompt = (
            "Bekannte Fakten über den Nutzer (nichts davon erneut speichern):\n"
            f"{existing or '(noch keine)'}\n\n"
            f'Neue Nachricht des Nutzers: "{user_text}"\n\n'
            "Enthält diese Nachricht eine DAUERHAFT merkenswerte, neue "
            "Tatsache über den Nutzer (z.B. Name, Beruf, Vorliebe, wichtige "
            "Entscheidung, Projekt-Detail)? Keine Kleinigkeit, keine Frage, "
            "keine bereits bekannte Tatsache. Wenn ja: antworte NUR mit dem "
            "Fakt in einem kurzen, eigenständigen Satz. Wenn nein: antworte "
            "NUR mit 'NEIN'."
        )
        try:
            result = model_router.ask(
                "Du entscheidest extrem konservativ, ob etwas dauerhaft merkenswert ist.",
                [{"role": "user", "content": prompt}],
                task_type="chat",
            )
            if _no_model_answered(result):
                # Beta: hat KEIN Modell geantwortet, ist `text` die Entschuldigung
                # ("keine Verbindung zu Claude") — die darf nie als "Fakt über den
                # Nutzer" im Gedächtnis landen (war real der Fall, sobald Ollama
                # aus war und kein Key hinterlegt).
                return None
            answer = clean_fact(result["text"].strip())
            if not answer or answer.upper().startswith("NEIN") or len(answer) > 200:
                return None
            if is_known_fact(answer, existing):
                logger.info("Automatische Fakt-Extraktion: schon bekannt, nicht gespeichert: %s", answer)
                return None
            self.append_fact(answer, source="auto")
            self.pending_fact_notice = answer
            logger.info("Automatisch neuen Fakt gespeichert: %s", answer)
            return answer
        except Exception as exc:  # noqa: BLE001 — Regel 5: nie crashen
            logger.warning("Automatische Fakt-Extraktion fehlgeschlagen: %s", exc)
            return None

    def _select_relevant_facts(self, facts_text: str, current_message: str, model_router) -> str:
        """
        Zieldatei Block 2 (GATE) "Kontext-Relevanz — Trinity entscheidet
        selbst was wichtig ist": bei vielen gesammelten Fakten wählt ein
        LLM-Call nur die für die AKTUELLE Nachricht relevanten aus, statt
        immer alle einzuspeisen. Das ist bewusst eine AUSWAHL, kein
        Umformulieren/Zusammenfassen einzelner Fakten — CLAUDE.md "nie
        komprimiert" bezieht sich auf den Wortlaut der Fakten selbst, nicht
        darauf, dass jeder Fakt bei jeder einzelnen Nachricht zwingend
        mitgeschickt werden muss. Bei wenigen Fakten (<=5 Zeilen), fehlendem
        Router oder jedem Fehler: alle Fakten unverändert zurückgeben (Regel
        5 — nie crashen, nie stillschweigend Fakten verlieren; im Zweifel
        lieber zu viel Kontext als einen relevanten Fakt zu verpassen).
        """
        if not facts_text or not current_message or model_router is None:
            return facts_text
        lines = facts_text.splitlines()
        fact_lines = [l for l in lines if l.strip().startswith("-")]
        if len(fact_lines) <= 5:
            return facts_text

        numbered = "\n".join(f"{i + 1}. {l.lstrip('- ').strip()}" for i, l in enumerate(fact_lines))
        prompt = (
            f"Bekannte Fakten (nummeriert):\n{numbered}\n\n"
            f'Aktuelle Nachricht: "{current_message}"\n\n'
            "Welche dieser Fakten sind für eine gute Antwort auf die aktuelle "
            'Nachricht relevant? Antworte NUR mit den Nummern, kommagetrennt '
            '(z.B. "2,5"). Wenn keiner relevant ist, antworte "keine". Im '
            "Zweifel lieber eine Nummer zu viel als zu wenig angeben."
        )
        try:
            result = model_router.ask(
                "Du wählst relevante Fakten aus einer Liste aus. Antworte extrem knapp.",
                [{"role": "user", "content": prompt}],
                task_type="chat",
            )
            if _no_model_answered(result):
                return facts_text  # sonst würde das "keine" der Entschuldigung ALLE Fakten verwerfen
            raw = result["text"].strip().lower()
            digits = [int(n) for n in re.findall(r"\d+", raw)]
            if not digits:
                # Weder Zahlen noch verwertbar geparst ("keine" ODER
                # unerwartete Antwort) -> sicherheitshalber alle behalten,
                # außer es ist eindeutig "keine".
                return "" if "keine" in raw else facts_text
            selected = [fact_lines[i - 1] for i in sorted(set(digits)) if 1 <= i <= len(fact_lines)]
            if not selected:
                return facts_text
            header_lines = [l for l in lines if not l.strip().startswith("-")]
            return "\n".join(l for l in (header_lines + selected) if l.strip())
        except Exception as exc:  # noqa: BLE001 — Regel 5: nie crashen, alle Fakten behalten
            logger.warning("Kontext-Relevanz-Filter fehlgeschlagen, nutze alle Fakten: %s", exc)
            return facts_text

    # ------------------------------------------------------------------
    def _heute_path(self) -> str:
        return "Sessions/HEUTE.md"

    def _today_header(self) -> str:
        return f"# Session {datetime.now().date().isoformat()}"

    def _ensure_today(self) -> str:
        """
        Gibt den aktuellen Inhalt von Sessions/HEUTE.md zurück. Gehört die
        Datei einem anderen Tag, wird sie zuerst nach Sessions/YYYY-MM-DD.md
        archiviert (Regel: "Sessions/YYYY-MM-DD.md # Archiv vergangener
        Sessions") und eine frische HEUTE.md für heute angelegt.
        """
        content = self._read(self._heute_path())
        today_header = self._today_header()

        if not content.strip():
            fresh = f"{today_header}\n\n{ZUSAMMENFASSUNG_HEADER}\n\n\n{VERLAUF_HEADER}\n"
            self._write(self._heute_path(), fresh)
            return fresh

        first_line = content.splitlines()[0].strip()
        if first_line != today_header:
            # alter Tag -> archivieren
            old_date_match = re.match(r"# Session (\d{4}-\d{2}-\d{2})", first_line)
            archive_name = f"Sessions/{old_date_match.group(1)}.md" if old_date_match else "Sessions/archiv-unbekannt.md"
            self._write(archive_name, content)
            fresh = f"{today_header}\n\n{ZUSAMMENFASSUNG_HEADER}\n\n\n{VERLAUF_HEADER}\n"
            self._write(self._heute_path(), fresh)
            logger.info("Neuer Tag erkannt — alte Session nach %s archiviert", archive_name)
            return fresh

        return content

    def _parse_heute(self, content: str) -> tuple[str, list[dict]]:
        """Gibt (zusammenfassung, [{'role': 'user'|'trinity', 'text': str}, ...]) zurück."""
        summary = ""
        if ZUSAMMENFASSUNG_HEADER in content:
            after = content.split(ZUSAMMENFASSUNG_HEADER, 1)[1]
            summary = after.split(VERLAUF_HEADER, 1)[0].strip() if VERLAUF_HEADER in after else after.strip()

        messages: list[dict] = []
        if VERLAUF_HEADER in content:
            verlauf = content.split(VERLAUF_HEADER, 1)[1]
            for match in _ENTRY_RE.finditer(verlauf):
                role = "user" if match.group(1) == "User" else "trinity"
                text = match.group(2).strip()
                if text:
                    messages.append({"role": role, "text": text})
        return summary, messages

    # ------------------------------------------------------------------
    def log_message(self, role: str, text: str) -> None:
        """role: 'user' oder 'trinity'. Hängt an Sessions/HEUTE.md an."""
        with self._session_lock:
            content = self._ensure_today()
            label = "User" if role == "user" else "Trinity"
            content = content.rstrip("\n") + f"\n\n**{label}:** {text}\n"
            self._write(self._heute_path(), content)
        if self.long_term is not None and role == "trinity":
            self.long_term.refresh_soon()        # Hintergrund, höchstens alle 15 Minuten, nur geänderte Dateien

    def pending_message_count(self) -> int:
        """Wie viele Nachrichten gerade unkomprimiert im Verlauf von HEUTE.md stehen."""
        with self._session_lock:
            return len(self._parse_heute(self._ensure_today())[1])

    def last_reply(self) -> str:
        """Trinitys Antwort, wenn sie die letzte Nachricht des heutigen Verlaufs ist (sonst ""): der Bezug für
        Rechen-Anschlussfragen (followup_math, Tagestest-Befund „rechenkette“ 2026-10-31)."""
        with self._session_lock:
            messages = self._parse_heute(self._ensure_today())[1]
        return messages[-1]["text"] if messages and messages[-1]["role"] == "trinity" else ""

    def user_mentioned(self, pattern: re.Pattern) -> bool:
        """Trifft `pattern` die Fakten, die Zusammenfassung von heute oder eine Nutzer-Nachricht von heute (samt dem
        schon komprimierten Verlauf)? Im Zweifel (Lesefehler) True — dann antwortet das Modell wie bisher."""
        try:
            if pattern.search(self.facts() or ""):
                return True
            with self._session_lock:
                summary, messages = self._parse_heute(self._ensure_today())
            if pattern.search(summary or ""):
                return True
            return any(m["role"] == "user" and pattern.search(m["text"])
                       for m in [*self._transcript_messages(), *messages])
        except Exception:  # noqa: BLE001 — Regel 4
            return True

    def last_exchange(self) -> tuple[str, str]:
        """(Frage, Antwort) des letzten Wortwechsels, wenn der heutige Verlauf mit Trinitys Antwort endet — sonst
        ("", ""). Der Bezug für Anschlussfragen (Tagestest-Befund „anschluss-ohne-signalwort“, 2026-10-31)."""
        with self._session_lock:
            messages = self._parse_heute(self._ensure_today())[1]
        if len(messages) >= 2 and messages[-1]["role"] == "trinity" and messages[-2]["role"] == "user":
            return messages[-2]["text"], messages[-1]["text"]
        return "", ""

    def maybe_compress_session(self, model_router=None, file_texts=frozenset()) -> bool:
        """
        Fasst Sessions/HEUTE.md zusammen, sobald >= compress_after Nachrichten
        im Verlauf stehen. Mit `model_router`: echte LLM-Zusammenfassung.
        Ohne: einfache Kürzung auf die letzten paar Nachrichten (kein Absturz
        ohne Router, Regel 4). Gibt True zurück wenn komprimiert wurde.
        `file_texts`: Nachrichten, die zu Wortwechseln über Dateien gehören (siehe _file_talk_flags).
        """
        with self._session_lock:
            content = self._ensure_today()
            summary, messages = self._parse_heute(content)
        if len(messages) < self.compress_after:
            return False

        keep_tail = messages[-4:]
        about_file = _file_talk_flags(messages, file_texts)
        previous, notes = _split_notes(summary)
        previous, opening = _split_notes(previous, OPENING_HEADER)
        notes = _merge_notes(notes, [m["text"] for m, file_talk in zip(messages[:-4], about_file) if m["role"] == "user"
                                     and not file_talk and _is_user_statement(m["text"])])
        if opening or not previous:                     # ohne bisherigen Anfang ist nur die erste Kompression der Anfang
            opening = _merge_opening(opening, [m["text"] for m in messages if m["role"] == "user"])
        if model_router is not None:
            transcript = "\n".join(f"{_speaker(m['role'], file_talk)}: {m['text']}"
                                   for m, file_talk in zip(messages, about_file))
            earlier = f"Bisherige Zusammenfassung des heutigen Gesprächs:\n{previous}\n\n" if previous else ""
            files_note = (" Was aus einer Datei stammt, ist keine Aussage über den Nutzer — schreib es als „Datei: …“."
                          if any(about_file) else "")
            prompt = (
                f"{earlier}Neue Nachrichten:\n{transcript}\n\n"
                "Schreibe die Zusammenfassung des GANZEN heutigen Gesprächs neu: die bisherige Zusammenfassung plus "
                "die neuen Nachrichten, höchstens 6 knappe Stichpunkte, zusammen unter 500 Zeichen — vor allem, welche "
                "Themen in welcher Reihenfolge dran waren, auch die vom Anfang. Schreib Aussagen von Trinity als "
                f"„Trinity sagte …“.{files_note} Erfinde nichts."
            )
            result = model_router.ask(
                "Du fasst Gespräche knapp und sachlich zusammen, ohne etwas wegzulassen, was der Nutzer über sich "
                "gesagt hat.",
                [{"role": "user", "content": prompt}],
                task_type="chat",
            )
            if _no_model_answered(result):
                # Keine Zusammenfassung möglich — die bestehende bleibt, der nächste
                # Turn versucht es erneut (statt sie durch die Entschuldigung zu ersetzen).
                return False
            new_summary = _cap_summary(result["text"].strip())
        else:
            new_summary = (previous + " " if previous else "") + f"[{len(messages) - len(keep_tail)} ältere Nachrichten gekürzt]"
        new_summary = _join_notes(_join_notes(new_summary, opening, OPENING_HEADER), notes)

        with self._session_lock:
            # Während der Modell-Aufruf lief, kamen evtl. neue Nachrichten dazu — die bleiben im Verlauf. Gehört die
            # Datei inzwischen einem neuen Tag oder hat sich der alte Teil verändert, wird nichts überschrieben.
            current = self._parse_heute(self._ensure_today())[1]
            if current[:len(messages)] != messages:
                return False
            tail = current[len(messages) - len(keep_tail):]
            self._append_transcript(current[:len(messages) - len(keep_tail)])
            verlauf_text = "".join(
                f"\n\n**{'User' if m['role']=='user' else 'Trinity'}:** {m['text']}" for m in tail
            )
            new_content = (
                f"{self._today_header()}\n\n{ZUSAMMENFASSUNG_HEADER}\n\n{new_summary}\n\n"
                f"{VERLAUF_HEADER}{verlauf_text}\n"
            )
            self._write(self._heute_path(), new_content)
        logger.info("Session komprimiert: %d -> %d Nachrichten im Verlauf", len(current), len(tail))
        return True

    def _transcript_messages(self) -> list[dict]:
        """Der wörtliche Verlauf von heute, soweit er schon aus HEUTE.md komprimiert wurde (alter Tag: leer)."""
        content = self._read(TRANSCRIPT_PATH)
        if not content.startswith(f"# Verlauf {datetime.now().date().isoformat()}\n"):
            return []
        return [{"role": "user" if m.group(1) == "User" else "trinity", "text": m.group(2).strip()}
                for m in _ENTRY_RE.finditer(content)]

    def _append_transcript(self, messages: list[dict]) -> None:
        if not messages:
            return
        content = self._read(TRANSCRIPT_PATH)
        header = f"# Verlauf {datetime.now().date().isoformat()}\n"
        if not content.startswith(header):
            old_date = re.match(r"# Verlauf (\d{4}-\d{2}-\d{2})", content)
            if old_date:
                self._write(f"Sessions/{old_date.group(1)}-verlauf.md", content)
            content = header
        content = content.rstrip("\n") + "".join(
            f"\n\n**{'User' if m['role'] == 'user' else 'Trinity'}:** {m['text']}" for m in messages) + "\n"
        self._write(TRANSCRIPT_PATH, content)

    def _recall(self, current_message: str, older: list[dict]) -> str:
        """Rückblick auf heute; findet der nichts und fragt der Nutzer nach früher, die Langzeit-Erinnerung."""
        today = self._recall_today(current_message, older)
        text = current_message or ""
        if today or self.long_term is None or _OPENING_ASK_RE.search(text):
            return today
        if not (_LONG_BACK_RE.search(text) or _LOOK_BACK_RE.search(text)):
            return ""
        hits = self.long_term.search(text)
        if not hits:
            return ""
        return "\n".join([LONG_RECALL_HEADER] + [f"({h['date'] or 'ohne Datum'}) {h['text'][:MAX_LONG_RECALL_CHARS]}"
                                                 for h in hits])

    def _recall_today(self, current_message: str, older: list[dict]) -> str:
        """Bei Rückfragen („Was hatten wir vorhin über X gesagt?“) die passendsten früheren Wortwechsel, wörtlich."""
        if not _LOOK_BACK_RE.search(current_message or ""):
            return ""
        if _OPENING_ASK_RE.search(current_message):
            return self._recall_opening(self._transcript_messages() + older)
        words = {w.lower() for w in _RECALL_WORD_RE.findall(current_message)} - _RECALL_STOPWORDS
        if not words:
            return ""
        messages = self._transcript_messages() + older
        exchanges = []
        for i, m in enumerate(messages):
            if m["role"] != "user":
                continue
            reply = messages[i + 1]["text"] if i + 1 < len(messages) and messages[i + 1]["role"] == "trinity" else ""
            score = sum(w in f"{m['text']} {reply}".lower() for w in words)
            if score:
                exchanges.append((-score, i, m["text"], reply))
        best = sorted(sorted(exchanges)[:MAX_RECALL_EXCHANGES], key=lambda e: e[1])
        lines = [RECALL_HEADER] if best else []
        for _, _, question, reply in best:
            lines.append(f"Nutzer: {question[:MAX_RECALL_CHARS]}")
            if reply:
                lines.append(f"Trinity: {reply[:MAX_RECALL_CHARS]}")
        return "\n".join(lines)

    @staticmethod
    def _recall_opening(messages: list[dict]) -> str:
        """Die ersten Wortwechsel des Tages — ohne Grüße (unter drei Wörtern) und ohne Dateizeilen, wie der
        Gesprächsanfang in der Zusammenfassung (_merge_opening). Kurzes Gespräch: alles steht ohnehin in [AKTIV]."""
        lines = []
        for i, m in enumerate(messages):
            if len(lines) >= 2 * MAX_OPENING_RECALL:
                break
            question = " ".join(str(m["text"]).split("\n📎", 1)[0].split())
            if m["role"] != "user" or question.startswith("📎") or len(question.split()) < 3:
                continue
            lines.append(f"Nutzer: {question[:MAX_RECALL_CHARS]}")
            if i + 1 < len(messages) and messages[i + 1]["role"] == "trinity":
                lines.append(f"Trinity: {' '.join(messages[i + 1]['text'].split())[:MAX_OPENING_REPLY_CHARS]}")
        return "\n".join([OPENING_RECALL_HEADER, *lines]) if lines else ""

    # ------------------------------------------------------------------
    def get_context(self, current_message: str = "", model_router=None, skip_texts=frozenset(),
                    file_texts=frozenset(), hide_file_talk: bool = False) -> dict:
        """`skip_texts`: Nachrichten aus HEUTE.md mit genau diesem Text bleiben draußen (Fragen zu einer neuen Datei
        ohne die Wortwechsel zu früheren Dateien, Tagestest 2026-10-30). `file_texts`: Nachrichten, die zu
        Wortwechseln über Dateien gehören — sie stehen in [AKTIV] als solche beschriftet (_file_talk_flags), mit
        `hide_file_talk` (Fragen nach dem Nutzer selbst, asks_about_the_user) fehlen sie ganz."""
        identity = self.identity()
        raw_facts = self.facts()
        # GATE "Kontext-Relevanz" — best-effort Auswahl, siehe
        # _select_relevant_facts(). identity.md ist davon nie betroffen.
        facts = self._select_relevant_facts(raw_facts, current_message, model_router)
        content = self._ensure_today()
        summary, messages = self._parse_heute(content)
        if skip_texts:
            messages = [m for m in messages if m["text"] not in skip_texts]
        flags = _file_talk_flags(messages, file_texts)
        if hide_file_talk:
            messages, flags = [m for m, file_talk in zip(messages, flags) if not file_talk], []
        file_ids = {id(m) for m, file_talk in zip(messages, flags) if file_talk}
        active = messages[-8:]
        recall = self._recall(current_message, messages[:-8])

        def _build(active_subset: list[dict]) -> str:
            # Live-Test 2026-10-27 (echt): ohne klare Überschriften zählte das Modell Trinitys eigene Aussagen aus
            # der Sitzung („Ich nutze qwen2.5:7b“, „Mein Wake-Word ist Trinity“) als „Fakten über dich“ auf
            parts = [
                f"[IDENTITÄT]\n{identity}" if identity else "",
                # Tagestest-Befund „fakten-herkunft“ (2026-10-27, echt): „Was weißt du über mich?“ — „aus unserem
                # bisherigen Gespräch abgeleitet“, dazwischen Sätze aus der Sitzung als Fakten
                f"[FAKTEN über deinen Nutzer — dauerhaft in deinem Gedächtnis gespeichert, nicht aus diesem Gespräch]\n"
                f"{facts}" if facts else "",
                (f"[SESSION — heute bisher besprochen. „Trinity sagte“ sind deine eigenen Aussagen, keine Fakten über "
                 f"den Nutzer; Merkposten sind seine eigenen Worte von heute. Fragt er, was du über ihn weißt: zuerst die "
                 f"FAKTEN, dann getrennt, was er heute erzählt hat. Was hier und in den letzten Nachrichten nicht steht, "
                 f"weißt du über dieses Gespräch nicht.]\n{summary}") if summary else "",
                recall,
                "[AKTIV — die letzten Nachrichten]" if active_subset else "",
            ]
            for m in active_subset:
                parts.append(f"{_speaker(m['role'], id(m) in file_ids)}: {m['text']}")
            return "\n\n".join(p for p in parts if p)

        combined = _build(active)
        estimated_tokens = _estimate_tokens(combined)

        # Hartes Budget (Zieldatei Block 2, KERN: "Kontext-Aufbau <1500
        # Tokens"). identity.md + Fakten werden NIE angetastet (CLAUDE.md
        # "nie komprimiert") — bei Überschreitung werden zuerst die
        # ältesten aktiven Nachrichten gekürzt, notfalls bis leer, statt nur
        # zu warnen und trotzdem alles zu schicken.
        original_active_count = len(active)
        while estimated_tokens > self.token_budget and active:
            active = active[1:]
            combined = _build(active)
            estimated_tokens = _estimate_tokens(combined)

        if estimated_tokens > self.token_budget:
            logger.warning(
                "MemoryService.get_context() über Budget selbst ohne aktive Nachrichten: "
                "~%d Tokens (Ziel: %d) — identity.md/Fakten sind zu groß geworden",
                estimated_tokens,
                self.token_budget,
            )
        elif len(active) < original_active_count:
            logger.info(
                "Kontext-Budget überschritten — älteste aktive Nachrichten gekürzt (%d von %d behalten)",
                len(active),
                original_active_count,
            )

        return {
            "identity": identity,
            "facts": facts,
            "session_summary": summary,
            "active_messages": active,
            "combined": combined,
            "estimated_tokens": estimated_tokens,
        }

def _cap_summary(text: str, limit: int = SUMMARY_MAX_CHARS) -> str:
    """Höchstens `limit` Zeichen, an einer Zeilen- oder Satzgrenze gekürzt."""
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    boundary = max(cut.rfind("\n"), cut.rfind(". "))
    return (cut[:boundary + 1] if boundary > limit // 2 else cut).rstrip()


def _file_talk_flags(messages: list[dict], file_texts=frozenset()) -> list[bool]:
    """Tagestest-Befund „datei-als-nutzerinfo“ (2026-10-30, echt, Nachmessung f01/m19): nach einer Datei nannte Trinity
    die Einladung daraus als Plan des Nutzers und „Pizza Hawaii“ (aus reizwoerter.txt) als sein Lieblingsessen — die
    Wortwechsel zur Datei standen wie normale Nachrichten in [AKTIV] und im Transkript der Kompression. Welche
    Nachrichten gehören zu einer Datei? Die Frage mit dem Platzhalter („📎 name“) und die Antwort direkt darauf erkennt
    man am Text; Anschlussfragen zur Datei samt Antworten nennt `file_texts` (TrinityCore._file_talk_texts)."""
    flags: list[bool] = []
    for i, m in enumerate(messages):
        text = str(m.get("text") or "")
        flag = text.strip() in file_texts or (m.get("role") == "user" and "📎" in text)
        if not flag and m.get("role") == "trinity" and i and flags[i - 1] and messages[i - 1].get("role") == "user":
            flag = True
        flags.append(flag)
    return flags


def asks_about_the_user(text: str) -> bool:
    """Tagestest-Befund „datei-als-nutzerinfo“ (2026-10-31, Nachmessung, echt): trotz der Beschriftung nannte
    qwen2.5:7b auf „Was ist mein Lieblingsessen?“ „Pizza Hawaii“ aus reizwoerter.txt (FAKTEN: Pizza) und zählte bei „Was
    weißt du über mich?“ Feier und Startgeld aus den Dateien auf. Fragen nach dem Nutzer selbst (ich/mein/mich, keine
    Rückblicke wie „Worüber haben wir vorhin gesprochen?“) sehen die Wortwechsel über Dateien deshalb gar nicht."""
    from backend.services.specialists import fast_local_reason

    text = str(text or "")
    return (_ABOUT_ME_RE.search(text) is not None and not _LOOK_BACK_RE.search(text)
            and fast_local_reason(text) == "persoenlich")


_ABOUT_ME_RE = re.compile(r"\b(?:ich|mich|mir|mein\w*|i|me|my|mine)\b", re.IGNORECASE)


def _speaker(role: str, about_file: bool = False) -> str:
    if role == "user":
        return FILE_TALK_USER_LABEL if about_file else "Nutzer"
    return FILE_TALK_TRINITY_LABEL if about_file else "Trinity"


def _is_user_statement(text: str) -> bool:
    """Eine Aussage des Nutzers über sich (Pläne, Namen, Codewörter …) — keine Frage, kein Befehl, keine Datei."""
    text = str(text or "").strip()
    if not 12 <= len(text) <= 400 or text.endswith("?") or text.startswith("📎") or _QUESTION_START_RE.match(text):
        return False
    if _REQUEST_RE.match(text):
        return False
    return bool(_FIRST_PERSON_RE.search(text))


def _split_notes(summary: str, header: str = NOTES_HEADER) -> tuple[str, list[str]]:
    if header not in (summary or ""):
        return (summary or "").strip(), []
    head, _, tail = summary.partition(header)
    notes = [line.strip()[2:].strip() for line in tail.splitlines() if line.strip().startswith("- ")]
    return head.strip(), notes


def _merge_notes(old: list[str], new: list[str]) -> list[str]:
    merged: list[str] = []
    for note in [*old, *new]:
        note = " ".join(str(note).split())[:MAX_NOTE_CHARS]
        if note and note not in merged:
            merged.append(note)
    return merged[-MAX_NOTES:]


def _merge_opening(old: list[str], texts: list[str]) -> list[str]:
    """Die ersten Fragen des Tages in ihrer Reihenfolge — ohne Grüße (unter drei Wörtern) und ohne Dateizeilen."""
    merged = list(old)
    for text in texts:
        text = " ".join(str(text).split("\n📎", 1)[0].split())[:MAX_OPENING_CHARS]
        if len(merged) >= MAX_OPENING:
            break
        if len(text.split()) >= 3 and not text.startswith("📎") and text not in merged:
            merged.append(text)
    return merged


def _join_notes(summary: str, notes: list[str], header: str = NOTES_HEADER) -> str:
    if not notes:
        return summary.strip()
    lines = "\n".join(f"- {note}" for note in notes)
    return f"{summary.strip()}\n\n{header}\n{lines}".strip()

