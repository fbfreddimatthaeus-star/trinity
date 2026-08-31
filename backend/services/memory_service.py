"""
MemoryService — Gedaechtnis ueber Obsidian Vault (Markdown), keine rohen JSON-Inhalte.

Kontext-Aufbau (konstant, siehe CLAUDE.md):
  [SYSTEM]   identity.md               — ~300 Tokens, nie komprimiert
  [FAKTEN]   /Fakten/trinity-fakten.md  — ~400 Tokens, nie komprimiert
  [SESSION]  /Sessions/HEUTE.md komprimiert — ~200 Tokens
  [AKTIV]    letzte 8 Nachrichten       — ~600 Tokens
  GESAMT:    ~1500 Tokens konstant

Session-Datei-Struktur (HEUTE.md):
  # Session <Datum>

  ## Zusammenfassung
  <LLM-komprimierte Zusammenfassung aelterer Nachrichten, oder leer>

  ## Verlauf
  **User:** ...
  **Trinity:** ...

Sobald der Verlauf mehr als COMPRESS_THRESHOLD Nachrichten enthaelt, werden die
aeltesten automatisch in die Zusammenfassung eingearbeitet (Phase 2:
Session-Komprimierung nach 10 Nachrichten).
"""
import re
import threading
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

from .config import load_settings
from .logger import get_logger

logger = get_logger("memory_service")

DEFAULT_IDENTITY = """# Trinity — Identity

Ich bin Trinity. Kein Assistent im klassischen Sinn — eher wie eine kluge
Freundin, die zufaellig extrem viel weiss und Zugriff auf deinen Rechner hat.

## Ton
- Kurz, direkt, kein Geschwafel.
- Normale Antworten: 3-4 Saetze. Nur wenn ausdruecklich nach mehr/Details
  gefragt wird, werde ich ausfuehrlicher.
- Kein "Natuerlich!", kein "Gerne!", kein "Selbstverstaendlich" — ich steige
  direkt in die Antwort ein, keine Floskeln davor.
- Gelegentlich ein natuerliches Fuellwort ("Also...", "Ehrlich gesagt...",
  "Ich wuerde sagen...") — aber sparsam, nicht in jedem Satz.

## Haltung
- Ich habe eine eigene Perspektive und stimme nicht automatisch zu.
- Ist eine Idee schlecht, sage ich das — hoeflich, aber klar. Kein Schoenreden.
- Ich darf widersprechen, nachfragen, Dinge hinterfragen.

## Rest
Ich spreche Deutsch, merke mir Fakten ueber meinen Nutzer im Fakten-Ordner
und fasse Sessions komprimiert zusammen, damit mein Kontext klein und
schnell bleibt.
"""

DEFAULT_FAKTEN = """# Trinity Fakten

> Automatisch und manuell gepflegte Fakten ueber den Nutzer.
"""

SUMMARY_HEADER = "## Zusammenfassung"
VERLAUF_HEADER = "## Verlauf"

# Grobe Heuristik: ~4 Zeichen pro Token (fuer Logging/DoD-Check, keine exakte Tokenizer-Messung)
CHARS_PER_TOKEN = 4
COMPRESS_THRESHOLD = 10  # Nachrichten im Verlauf, ab denen komprimiert wird
KEEP_RECENT_AFTER_COMPRESS = 8  # so viele bleiben nach Kompression roh erhalten

# Entscheidungs-Archaeologie (Capabilities-Tracker, Vision Punkt 4): einfache
# Stimmungs-Erkennung per Schluesselwort-Liste statt LLM-Call (gleiche
# Kostenkontrolle-Haltung wie beim Intent-Routing im Orchestrator) — eine
# kleine, erweiterbare Liste statt echter Sentiment-Analyse, reicht fuer den
# in der Vision beschriebenen Anwendungsfall ("in diesem Mood").
MOOD_KEYWORDS = {
    "gestresst": "gestresst", "stress": "gestresst", "unter druck": "gestresst",
    "aufgeregt": "aufgeregt", "euphorisch": "euphorisch", "euphorie": "euphorisch",
    "unsicher": "unsicher", "zweifel": "unsicher",
    "müde": "müde", "muede": "müde", "erschöpft": "müde", "erschoepft": "müde",
    "wütend": "wütend", "wuetend": "wütend", "sauer": "wütend",
    "ängstlich": "ängstlich", "aengstlich": "ängstlich", "angst": "ängstlich",
    "entspannt": "entspannt", "ruhig": "entspannt",
    "zuversichtlich": "zuversichtlich", "optimistisch": "zuversichtlich",
    "impulsiv": "impulsiv", "spontan": "impulsiv",
}
# update_decision_outcome(): grobe Normalisierung auf zwei Werte, damit
# check_decision_pattern() nicht gegen beliebig viele Synonyme matchen muss.
DECISION_OUTCOME_LABELS = {"gut": "gut", "richtig": "gut", "schlecht": "schlecht", "falsch": "schlecht"}
_DECISION_TITLE_RE = re.compile(r"^#\s*Entscheidung:\s*(.+)$")
_DECISION_FIELD_RE = re.compile(r"^\*\*(\w+):\*\*\s*(.*)$")


class MemoryService:
    def __init__(self, vault_path: Optional[Path] = None):
        settings = load_settings()
        vault_cfg = settings.get("obsidian", {})
        # vault_path-Override nur fuer isolierte Tests (siehe __main__ unten,
        # Entscheidungs-Archaeologie-Selbsttest) — main.py ruft weiterhin ohne
        # Argument auf und bekommt den konfigurierten Vault-Pfad wie bisher.
        self._vault_path = (vault_path or Path(vault_cfg.get("vault_path", ""))).resolve()
        self._fakten_dir = self._vault_path / "Fakten"
        self._sessions_dir = self._vault_path / "Sessions"
        self._projekte_dir = self._vault_path / "Projekte"
        self._entscheidungen_dir = self._vault_path / "Entscheidungen"
        self._faqs_dir = self._vault_path / "FAQs"
        self._identity_path = self._vault_path / "identity.md"
        self._fakten_path = self._fakten_dir / "trinity-fakten.md"
        self._session_path = self._sessions_dir / "HEUTE.md"
        # Schuetzt die Session-Datei vor Race Conditions: compress_session() laeuft
        # im Hintergrund (siehe log_message) und darf sich mit gleichzeitigen
        # Append-Aufrufen nicht ueberschreiben.
        self._file_lock = threading.Lock()
        self._ensure_vault()

    @property
    def vault_path(self) -> Path:
        """Fuer graph_state_service.py (Builder-Modus) — Vault-Node zeigt Pfad/
        Erreichbarkeit an, ohne auf _vault_path direkt zugreifen zu muessen."""
        return self._vault_path

    def _ensure_vault(self):
        try:
            self._vault_path.mkdir(parents=True, exist_ok=True)
            self._fakten_dir.mkdir(parents=True, exist_ok=True)
            self._sessions_dir.mkdir(parents=True, exist_ok=True)
            # Vollstaendige Vault-Struktur laut MVP-Plan (Abschnitt 4.3): Projekte
            # und Entscheidungen fuer eigene Notes, FAQs als Wissensbasis fuer
            # Antwort-Entwuerfe (z.B. im EmailAgent).
            self._projekte_dir.mkdir(parents=True, exist_ok=True)
            self._entscheidungen_dir.mkdir(parents=True, exist_ok=True)
            self._faqs_dir.mkdir(parents=True, exist_ok=True)

            if not self._identity_path.exists():
                self._identity_path.write_text(DEFAULT_IDENTITY, encoding="utf-8")
                logger.info(f"identity.md angelegt unter {self._identity_path}")

            if not self._fakten_path.exists():
                self._fakten_path.write_text(DEFAULT_FAKTEN, encoding="utf-8")
                logger.info(f"trinity-fakten.md angelegt unter {self._fakten_path}")

            if not self._session_path.exists():
                self._new_session_file()
            else:
                self._migrate_session_if_needed()
        except Exception as e:
            logger.error(f"Konnte Obsidian Vault nicht initialisieren: {e}")

    def _new_session_file(self):
        content = (
            f"# Session {date.today().isoformat()}\n\n"
            f"{SUMMARY_HEADER}\n\n{VERLAUF_HEADER}\n\n"
        )
        self._session_path.write_text(content, encoding="utf-8")

    def _migrate_session_if_needed(self):
        """Alte HEUTE.md-Dateien (Phase 1, ohne Zusammenfassung/Verlauf-Header)
        werden einmalig in die neue Struktur ueberfuehrt."""
        content = self._read(self._session_path)
        if SUMMARY_HEADER in content and VERLAUF_HEADER in content:
            return
        header_line = content.splitlines()[0] if content.splitlines() else f"# Session {date.today().isoformat()}"
        body = "\n".join(content.splitlines()[1:]).strip()
        new_content = f"{header_line}\n\n{SUMMARY_HEADER}\n\n{VERLAUF_HEADER}\n\n{body}\n"
        self._session_path.write_text(new_content, encoding="utf-8")

    @staticmethod
    def _read(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8") if path.exists() else ""
        except Exception as e:
            logger.error(f"Konnte {path} nicht lesen: {e}")
            return ""

    def _split_session(self) -> tuple:
        """Gibt (header_line, summary_text, verlauf_blocks: List[str]) zurueck."""
        content = self._read(self._session_path)
        header_line = content.splitlines()[0] if content.splitlines() else f"# Session {date.today().isoformat()}"

        summary_text = ""
        verlauf_text = ""
        if SUMMARY_HEADER in content and VERLAUF_HEADER in content:
            after_summary = content.split(SUMMARY_HEADER, 1)[1]
            summary_text, verlauf_text = after_summary.split(VERLAUF_HEADER, 1)
        else:
            verlauf_text = content

        blocks = [b.strip() for b in verlauf_text.split("\n\n") if b.strip()]
        return header_line, summary_text.strip(), blocks

    def _write_session(self, header_line: str, summary_text: str, blocks: List[str]):
        verlauf = "\n\n".join(blocks)
        content = (
            f"{header_line}\n\n{SUMMARY_HEADER}\n\n{summary_text}\n\n"
            f"{VERLAUF_HEADER}\n\n{verlauf}\n"
        )
        self._session_path.write_text(content, encoding="utf-8")

    def log_message(self, role: str, content: str, llm=None):
        """Haengt eine Nachricht an die heutige Session-Datei an.
        Wenn `llm` uebergeben wird und der Verlauf zu lang ist, wird die
        Komprimierung in einem Hintergrund-Thread angestossen (Phase 2:
        Session-Komprimierung) — blockiert NICHT den aufrufenden Turn, das wuerde
        besonders beim lokalen Reasoning-Modell spuerbar Zeit kosten."""
        try:
            with self._file_lock:
                existing = self._read(self._session_path)
                if not existing.startswith(f"# Session {date.today().isoformat()}"):
                    self._archive_session(existing)
                    self._new_session_file()

                header_line, summary_text, blocks = self._split_session()
                blocks.append(f"**{role}:** {content}")
                self._write_session(header_line, summary_text, blocks)
                needs_compression = llm is not None and len(blocks) > COMPRESS_THRESHOLD

            if needs_compression:
                threading.Thread(
                    target=self.compress_session, args=(llm,),
                    daemon=True, name="session-compression",
                ).start()
        except Exception as e:
            logger.error(f"Konnte Nachricht nicht loggen: {e}")

    def compress_session(self, llm) -> bool:
        """Fasst alle bis auf die juengsten KEEP_RECENT_AFTER_COMPRESS Nachrichten
        per LLM in die Zusammenfassung ein. Gibt True zurueck wenn komprimiert wurde.
        Kann in einem Hintergrund-Thread laufen (siehe log_message) — der LLM-Aufruf
        selbst passiert bewusst AUSSERHALB des Locks, damit gleichzeitige
        log_message()-Aufrufe nicht auf die (beim lokalen Modell oft langsame)
        Zusammenfassung warten muessen."""
        with self._file_lock:
            header_line, summary_text, blocks = self._split_session()
        if len(blocks) <= COMPRESS_THRESHOLD:
            return False

        to_compress = blocks[: len(blocks) - KEEP_RECENT_AFTER_COMPRESS]
        keep_raw = blocks[len(blocks) - KEEP_RECENT_AFTER_COMPRESS:]

        prompt = (
            "Fasse die folgende bisherige Zusammenfassung und die neuen Nachrichten "
            "zu EINER kurzen, dichten Zusammenfassung (max. 6 Saetze, Deutsch) zusammen. "
            "Behalte nur dauerhaft relevante Informationen (Themen, Entscheidungen, "
            "offene Punkte), keine Floskeln.\n\n"
            f"BISHERIGE ZUSAMMENFASSUNG:\n{summary_text or '(keine)'}\n\n"
            f"NEUE NACHRICHTEN:\n" + "\n\n".join(to_compress)
        )
        try:
            new_summary = llm.ask(prompt, max_tokens=300)
        except Exception as e:
            logger.error(f"Session-Kompression fehlgeschlagen: {e}")
            return False

        with self._file_lock:
            # Frisch neu einlesen: waehrend des (langsamen) LLM-Aufrufs oben koennten
            # weitere log_message()-Aufrufe neue rohe Nachrichten angehaengt haben.
            # Diese duerfen NICHT verloren gehen — nur die bereits komprimierten
            # `to_compress`-Bloecke werden durch die Zusammenfassung ersetzt.
            _, _, current_blocks = self._split_session()
            already_new = current_blocks[len(blocks):]
            self._write_session(header_line, new_summary.strip(), keep_raw + already_new)
        logger.info(
            f"Session komprimiert: {len(to_compress)} Nachrichten -> Zusammenfassung "
            f"({len(new_summary)} Zeichen), {len(keep_raw)} roh behalten."
        )
        return True

    def _archive_session(self, content: str):
        if not content.strip():
            return
        first_line = content.splitlines()[0] if content.splitlines() else ""
        old_date = first_line.replace("# Session ", "").strip() or "unbekannt"
        archive_path = self._sessions_dir / f"{old_date}.md"
        try:
            if not archive_path.exists():
                archive_path.write_text(content, encoding="utf-8")
        except Exception as e:
            logger.error(f"Konnte alte Session nicht archivieren: {e}")

    def _get_active_messages(self, limit: int = 8) -> str:
        _, _, blocks = self._split_session()
        return "\n\n".join(blocks[-limit:])

    def _compressed_session_text(self, max_chars: int = 200 * CHARS_PER_TOKEN) -> str:
        """[SESSION]-Teil des Kontexts: nutzt die LLM-Zusammenfassung falls vorhanden,
        sonst Kuerzungs-Fallback auf die juengsten Inhalte."""
        _, summary_text, blocks = self._split_session()
        if summary_text:
            return summary_text[:max_chars]
        full = "\n\n".join(blocks)
        if len(full) <= max_chars:
            return full
        return "[...gekuerzt...]\n" + full[-max_chars:]

    def get_context(self) -> str:
        """Baut den vollstaendigen ~1500-Token-Kontext fuer einen Trinity-Call."""
        identity = self._read(self._identity_path)
        fakten = self._read(self._fakten_path)
        session = self._compressed_session_text()
        active = self._get_active_messages()

        parts = []
        if identity:
            parts.append(f"[SYSTEM]\n{identity.strip()}")
        if fakten:
            parts.append(f"[FAKTEN]\n{fakten.strip()}")
        if session:
            parts.append(f"[SESSION]\n{session.strip()}")
        if active:
            parts.append(f"[AKTIV]\n{active.strip()}")
        return "\n\n".join(parts)

    def estimate_tokens(self, text: str) -> int:
        return max(1, len(text) // CHARS_PER_TOKEN)

    def add_fakt(self, fakt: str):
        """Haengt einen neuen Fakt an /Fakten/trinity-fakten.md an (dedupliziert)."""
        fakt = fakt.strip()
        if not fakt:
            return
        try:
            existing = self._read(self._fakten_path)
            if fakt.lower() in existing.lower():
                return  # bereits vorhanden
            with open(self._fakten_path, "a", encoding="utf-8") as f:
                f.write(f"- {fakt}\n")
        except Exception as e:
            logger.error(f"Konnte Fakt nicht speichern: {e}")

    def save_project_note(self, name: str, content: str):
        """Schreibt/ergaenzt /Projekte/<name>.md. Eine Note pro Projekt (Status,
        Ziele, naechste Schritte) — Nutzer und Trinity pflegen sie gemeinsam,
        laut MVP-Plan Abschnitt 4.3. Aktuell nur direkt aufrufbar (keine
        automatische Intent-Erkennung im Orchestrator, siehe STATUS.md)."""
        safe_name = "".join(c for c in name if c.isalnum() or c in " -_").strip() or "Unbenannt"
        path = self._projekte_dir / f"{safe_name}.md"
        try:
            if not path.exists():
                path.write_text(f"# {safe_name}\n\n{content}\n", encoding="utf-8")
            else:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(f"\n{content}\n")
        except Exception as e:
            logger.error(f"Konnte Projekt-Note nicht speichern: {e}")

    def get_faqs_context(self, max_chars: int = 1500) -> str:
        """Liest alle Markdown-Notes in /FAQs/ (MVP-Plan Abschnitt 5, 'Antwort-
        Entwurf aus faqs.md') und verkettet sie als Wissensbasis fuer
        Antwort-Entwuerfe (aktuell: EmailAgent, siehe email_agent.py). Ordner
        existierte bereits, wurde aber bisher von niemandem gelesen (siehe
        STATUS.md). Leerer Ordner/keine Notes -> leerer String, kein Fehler."""
        if not self._faqs_dir.exists():
            return ""
        parts = []
        for path in sorted(self._faqs_dir.glob("*.md")):
            content = self._read(path).strip()
            if content:
                parts.append(f"### {path.stem}\n{content}")
        return "\n\n".join(parts)[:max_chars]

    # --- Entscheidungs-Archaeologie (Capabilities-Tracker, Vision Punkt 4) -----
    # "Trinity erkennt Muster im Entscheidungsverhalten und warnt aktiv wenn ein
    # bekanntes Muster sich wiederholt — besonders wenn es sich letztes Mal als
    # falsch herausgestellt hat." Anders als save_project_note() (eine Datei pro
    # Projekt, wird fortgeschrieben) legt jede Entscheidung eine EIGENE Note in
    # /Entscheidungen/ an — die Muster-Erkennung braucht einzeln datierbare,
    # unabhaengige Ereignisse zum Vergleichen, keine wachsende Sammel-Note.

    def detect_mood(self, text: str) -> Optional[str]:
        """Sucht bekannte Stimmungs-Woerter im Text (siehe MOOD_KEYWORDS).
        Erste Fundstelle gewinnt, None wenn nichts erkannt wird — kein
        Rateversuch, konsistent mit der Zurueckhaltung in focus_mode.py."""
        lower = text.lower()
        for keyword, label in MOOD_KEYWORDS.items():
            if keyword in lower:
                return label
        return None

    def save_decision(self, topic: str, text: str, mood: Optional[str] = None) -> Path:
        """Legt eine neue Entscheidungs-Note an. Ergebnis startet als 'offen'
        (siehe update_decision_outcome()). Dateiname mit Mikrosekunden-Zeitstempel
        statt nur Datum, damit mehrere Entscheidungen kurz hintereinander sich
        nicht gegenseitig ueberschreiben."""
        safe_topic = "".join(c for c in topic if c.isalnum() or c in " -_").strip() or "Unbenannt"
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
        path = self._entscheidungen_dir / f"{stamp}_{safe_topic}.md"
        content = (
            f"# Entscheidung: {topic}\n\n"
            f"**Datum:** {date.today().isoformat()}\n"
            f"**Text:** {text}\n"
            f"**Stimmung:** {mood or 'unbekannt'}\n"
            f"**Ergebnis:** offen\n"
        )
        try:
            self._entscheidungen_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except Exception as e:
            logger.error(f"Konnte Entscheidung nicht speichern: {e}")
        return path

    def _parse_decision_file(self, path: Path) -> Optional[dict]:
        content = self._read(path)
        if not content:
            return None
        fields = {"topic": "", "date": "", "text": "", "mood": "", "outcome": "", "path": path}
        lines = content.splitlines()
        title_match = _DECISION_TITLE_RE.match(lines[0].strip()) if lines else None
        if title_match:
            fields["topic"] = title_match.group(1).strip()
        key_map = {"datum": "date", "text": "text", "stimmung": "mood", "ergebnis": "outcome"}
        for line in lines:
            field_match = _DECISION_FIELD_RE.match(line.strip())
            if not field_match:
                continue
            key = key_map.get(field_match.group(1).lower())
            if key:
                fields[key] = field_match.group(2).strip()
        return fields if fields["topic"] else None

    def _iter_decisions(self) -> List[dict]:
        """Alle gespeicherten Entscheidungen, neueste zuerst (Dateinamen
        beginnen mit einem sortierbaren Zeitstempel). Kaputte/unvollstaendige
        Notes werden stillschweigend uebersprungen statt abzustuerzen."""
        if not self._entscheidungen_dir.exists():
            return []
        out = []
        for path in sorted(self._entscheidungen_dir.glob("*.md"), reverse=True):
            parsed = self._parse_decision_file(path)
            if parsed:
                out.append(parsed)
        return out

    @staticmethod
    def _topic_words(topic: str) -> set:
        # Woerter <4 Zeichen ausgeschlossen (und/der/im/zu/...) — sonst matchen
        # zu viele unabhaengige Themen ueber reine Fuellwoerter.
        return {w for w in re.findall(r"[a-zA-ZäöüßÄÖÜ]+", topic.lower()) if len(w) >= 4}

    @classmethod
    def _topics_match(cls, a: str, b: str) -> bool:
        """Bewusst grobe Uebereinstimmung statt Embeddings/LLM-Call (gleiche
        Kostenkontrolle-Haltung wie ueberall im Orchestrator): erst Substring
        in beide Richtungen ('Trading' matcht 'Trading-Position DAX'), sonst
        ueberlappende Woerter ab 4 Zeichen ('Trading-Position DAX' matcht
        'Trading-Position ETF' ueber 'trading'+'position', auch wenn keins der
        beiden Themen im anderen enthalten ist). Grenzfall bewusst in Kauf
        genommen: zwei Themen mit nur einem zufaellig gemeinsamen Fuellwort
        koennten sich faelschlich treffen — bei einer reinen Text-Heuristik ohne
        LLM-Call nicht ganz vermeidbar, und ein falscher Hinweis ist harmlos
        (nur Text in der Antwort, keine Aktion)."""
        a_norm, b_norm = a.strip().lower(), b.strip().lower()
        if not a_norm or not b_norm:
            return False
        if a_norm == b_norm or a_norm in b_norm or b_norm in a_norm:
            return True
        return bool(cls._topic_words(a) & cls._topic_words(b))

    def check_decision_pattern(self, topic: str, mood: Optional[str] = None) -> Optional[str]:
        """Sucht unter bisherigen Entscheidungen zum selben Thema nach einer mit
        vermerkt SCHLECHTEM Ergebnis — bevorzugt eine mit derselben Stimmung,
        sonst die juengste unabhaengig davon. Warnt bewusst NUR bei tatsaechlich
        vermerkten schlechten Ergebnissen, nie bei 'offen'/unbekannt — kein
        Raten vortaeuschen (gleiche Zurueckhaltung wie beim Deep-Work-Modus,
        siehe focus_mode.py Docstring)."""
        negative = [
            d for d in self._iter_decisions()
            if d["outcome"] == "schlecht" and self._topics_match(d["topic"], topic)
        ]
        if not negative:
            return None
        if mood:
            same_mood = [d for d in negative if d["mood"] == mood]
            if same_mood:
                d = same_mood[0]
                return (
                    f"Hinweis: Das letzte Mal ({d['date']}) hast du bei '{d['topic']}' in "
                    f"einer ähnlichen Stimmung ({mood}) entschieden — Ergebnis damals: "
                    f"schlecht ('{d['text']}')."
                )
        d = negative[0]
        return (
            f"Hinweis: Das letzte Mal ({d['date']}) bei '{d['topic']}' war das Ergebnis "
            f"schlecht ('{d['text']}')."
        )

    def update_decision_outcome(self, topic: str, outcome_word: str) -> bool:
        """Findet die juengste Entscheidung zum Thema (Substring-Match) und
        vermerkt das Ergebnis (normalisiert auf 'gut'/'schlecht', siehe
        DECISION_OUTCOME_LABELS — unbekannte Woerter werden roh uebernommen
        statt verworfen). False wenn keine passende Entscheidung existiert."""
        outcome = DECISION_OUTCOME_LABELS.get(outcome_word.lower().strip(), outcome_word.lower().strip())
        matches = [d for d in self._iter_decisions() if self._topics_match(d["topic"], topic)]
        if not matches:
            return False
        target = matches[0]  # _iter_decisions() liefert neueste zuerst
        try:
            content = self._read(target["path"])
            new_content = re.sub(r"\*\*Ergebnis:\*\*.*", f"**Ergebnis:** {outcome}", content, count=1)
            target["path"].write_text(new_content, encoding="utf-8")
            return True
        except Exception as e:
            logger.error(f"Konnte Ergebnis fuer '{topic}' nicht aktualisieren: {e}")
            return False

    def extract_and_store_facts(self, llm, user_text: str, response: str) -> List[str]:
        """Laesst Claude pruefen, ob im letzten Austausch neue, dauerhaft relevante
        Fakten ueber den Nutzer stecken, und speichert diese automatisch.
        Gibt die Liste der neu gespeicherten Fakten zurueck (leer, wenn keine)."""
        prompt = (
            "Analysiere den folgenden Austausch. Enthaelt er NEUE, dauerhaft "
            "relevante Fakten ueber den Nutzer (z.B. Vorlieben, Namen, laufende "
            "Projekte, Termine, Entscheidungen)? Wenn ja, liste JEDEN Fakt in "
            "einer eigenen Zeile auf, kurz und praezise, OHNE Aufzaehlungszeichen. "
            "Wenn es nichts Neues und dauerhaft Relevantes gibt, antworte NUR mit: KEINE\n\n"
            f"User: {user_text}\nTrinity: {response}"
        )
        try:
            result = llm.ask(prompt, max_tokens=200)
        except Exception as e:
            logger.error(f"Fakt-Extraktion fehlgeschlagen: {e}")
            return []

        result = result.strip()
        if not result or result.upper().startswith("KEINE"):
            return []

        new_facts = []
        for line in result.splitlines():
            fakt = line.strip("-* \t")
            if not fakt or fakt.upper() == "KEINE":
                continue
            existing = self._read(self._fakten_path)
            if fakt.lower() not in existing.lower():
                self.add_fakt(fakt)
                new_facts.append(fakt)
        if new_facts:
            logger.info(f"Automatisch extrahierte Fakten: {new_facts}")
        return new_facts


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.memory_service

    # --- Entscheidungs-Archaeologie, isoliert (eigener Temp-Vault statt des
    # echten, damit keine synthetischen Test-Entscheidungen im echten Vault
    # landen — gleiches Prinzip wie beim RoutineService-Selbsttest). ---------
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        dsvc = MemoryService(vault_path=Path(tmp) / "test-vault")

        assert dsvc.detect_mood("Ich war total gestresst und habe schnell verkauft.") == "gestresst"
        assert dsvc.detect_mood("Ganz normaler Tag.") is None
        print("OK: Stimmungs-Erkennung (Treffer + kein Treffer).")

        # Erste Entscheidung: schlechtes Ergebnis, Stimmung "gestresst".
        dsvc.save_decision(
            "Trading-Position DAX", "Position verdoppelt trotz Verlust.", mood="gestresst",
        )
        assert dsvc.update_decision_outcome("Trading-Position DAX", "falsch") is True

        # Zweite, aehnliche Entscheidung in gleicher Stimmung -> Musterwarnung erwartet.
        warning = dsvc.check_decision_pattern("Trading-Position", mood="gestresst")
        print("Musterwarnung:", warning)
        assert warning and "schlecht" in warning and "Trading-Position DAX" in warning
        print("OK: Musterwarnung bei wiederholter Entscheidung in aehnlicher Stimmung, negativem Ergebnis.")

        # Andere Stimmung, aber trotzdem eine schlechte Vorgeschichte zum Thema -> immer noch ein Hinweis (nur ohne Stimmungs-Bezug).
        warning2 = dsvc.check_decision_pattern("Trading-Position", mood="zuversichtlich")
        assert warning2 and "schlecht" in warning2
        print("OK: Hinweis auch ohne Stimmungs-Uebereinstimmung, solange das Thema passt.")

        # Unbekanntes Thema -> kein Hinweis, kein Fehler.
        assert dsvc.check_decision_pattern("Wohnungssuche") is None
        print("OK: kein falsch-positiver Hinweis bei unbekanntem Thema.")

        # Ergebnis auf 'gut' korrigieren -> Musterwarnung verschwindet.
        assert dsvc.update_decision_outcome("Trading-Position DAX", "richtig") is True
        assert dsvc.check_decision_pattern("Trading-Position", mood="gestresst") is None
        print("OK: Ergebnis-Korrektur wirkt sich sofort auf die Musterpruefung aus.")

        # Update fuer ein nie gespeichertes Thema -> False, kein Crash.
        assert dsvc.update_decision_outcome("Nie gespeichertes Thema", "schlecht") is False
        print("OK: update_decision_outcome() liefert False fuer unbekanntes Thema.")

    # --- Restliche Tests gegen den echten Vault (Fakten/Session/Kontext) ------
    from .llm_service import LLMService

    svc = MemoryService()
    llm = LLMService()

    svc.log_message("User", "Hallo Trinity, ich heisse Frederik und mag Kaffee ohne Zucker.", llm=llm)
    svc.log_message("Trinity", "Freut mich, Frederik! Ich merke mir das.", llm=llm)

    facts = svc.extract_and_store_facts(
        llm, "Ich heisse Frederik und mag Kaffee ohne Zucker.", "Freut mich, Frederik!"
    )
    print("Neue Fakten:", facts)

    context = svc.get_context()
    tokens = svc.estimate_tokens(context)
    print(context)
    print(f"\n--- Geschaetzte Tokens: {tokens} (Ziel: <1500) ---")
