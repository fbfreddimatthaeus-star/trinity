"""
Orchestrator — Intent-Routing für den Voice Loop (siehe CLAUDE.md
"Orchestrator + Intent-Routing").

Intents: chat / remember / code / builder / windows / email / briefing / stage / self_dev / research / learn /
goal / deep

- `goal` (2026-09-25, Goal Engine): "Neues Ziel: …", "welche Ziele habe ich",
  "genehmige den Vorschlag", … — erkannt über goal_agent.parse_goal_command().
- `deep` (2026-09-25, Fugu/Colibri): "denk gründlich nach …" (Thinker/Worker/
  Verifier-Ensemble) und "frag das große Modell …" (GLM-5.2 über Colibri) —
  beides Hintergrund-Jobs, siehe fugu_coordinator.py.
- Jev (2026-09-25): bei LANGEN Nachrichten prüft verify_intent() einen
  Stichwort-Treffer mit echten Wahrscheinlichkeiten (DecisionEngine), Windows-
  und Stage-Befehle kommen als typisierte WindowsCommand/StageCommand.

- `chat`: normaler LLM-Turn (läuft in TrinityCore.handle_user_text weiter,
  dieser Orchestrator wird dafür gar nicht mehr gebraucht)
- `remember`: Fakt wird deterministisch (kein LLM nötig) in den Vault
  geschrieben
- `code`: allgemeiner Coding-Agent (Zieldatei Block 3, KERN) — schreibt/
  erklärt/debuggt Code über ModelRouter mit task_type="code" (qwen2.5-
  coder, siehe CLAUDE.md ModelRouter). Antwort hat bewusst ZWEI Texte
  (siehe `handle_code()`): der volle Text mit Markdown-Code-Blöcken geht
  nur in den Chat-Verlauf, gesprochen wird nur ein kurzer Hinweissatz —
  Code laut vorzulesen wäre unbrauchbar.
- `builder`: wechselt den zweiten Modus im Haupt-HUD-Fenster rein/raus
  (Zieldatei Block 8, KERN — seit Phase 8 KEIN eigenes Electron-Fenster mehr,
  siehe electron/renderer/app.js) — der Orchestrator kennt Electron nicht,
  `handle_builder()` liefert nur die gesprochene Bestätigung UND ein
  'action': 'open'|'close' (anhand des tatsächlichen Nutzertexts, siehe
  _BUILDER_CLOSE_WORDS); TrinityCore._handle_orchestrated_intent()
  broadcastet passend dazu `type:'open_builder'`/`'close_builder'`.
- `windows`: Befehl wird per LLM in eine strukturierte Aktion geparst und
  über WindowsAgentService ausgeführt
- `email` / `briefing` / `stage`: in dieser Phase bewusst nur Stubs — echte
  Gmail-Anbindung (kein `credentials.json` vorhanden) bzw. Ambient
  Display/Projektion (Phase 4) existieren noch nicht. Kein Absturz, klare
  Ansage statt stillem Nichtstun (Regel 4/10).
- `self_dev`: löst einen Selbstentwicklungs-Zyklus aus (Zieldatei Block 5).
  Es gibt bewusst KEINEN automatischen 03:30-Job mehr (Nutzer-Anweisung
  2026-09-08) — Selbstentwicklung läuft ausschließlich auf Befehl, per
  Sprache/Chat (dieser Intent) oder per WS `type:'trigger_self_dev'`.
  Genau wie bei `builder` kennt der Orchestrator selbst TrinityCore nicht —
  `handle_self_dev()` liefert nur die gesprochene Bestätigung,
  TrinityCore.process_turn() startet den eigentlichen Zyklus
  (`trigger_self_dev_cycle()`) nicht-blockierend in einem Hintergrund-Thread.
- `learn` (2026-09-23, Learn Mode): "lerne alles über X — du hast 2 Stunden",
  "welche Skills hast du", "vergiss deinen Skill über X", "brich das Lernen
  ab". Erkannt über backend/agents/learn_agent.py parse_learn_command() —
  Regex statt Keyword-Liste, weil Thema, Dauer und Tiefe aus dem Satz gezogen
  werden müssen. "recherchiere X" OHNE Zeitangabe bleibt der bisherige
  research-Chat (task_type), erst mit Zeitangabe wird gelernt.

Intent-Erkennung ist bewusst reine Keyword-Heuristik, kein LLM-Call — schnell
und deterministisch für den Normalfall. Nur die eigentliche Windows-Befehls-
Interpretation (WAS genau soll geöffnet/verschoben werden) und die Code-
Generierung selbst brauchen das LLM, weil natürliche Sprache zu variabel für
feste Keywords ist.
"""
from __future__ import annotations

import logging
import re
import urllib.parse
from datetime import datetime

from backend.agents.fugu_coordinator import parse_deep_command
from backend.agents.goal_agent import parse_goal_command
from backend.agents.learn_agent import duration_label, parse_learn_command
from backend.agents.web_research_agent import extract_url
from backend.services import language, self_optimize, user_messages
from backend.services.data_gate import register_safe_system_prompt
# Jev-Prinzip: StageCommand lebt seit 2026-09-25 im zentralen Entscheidungs-
# Katalog (decisions.py) — hier weiter importierbar wie bisher.
from backend.services.decisions import IntentDecision, StageCommand, WindowsCommand, parse_decision
from backend.services.memory_service import clean_fact
from backend.services.windows_agent import app_aliases as known_app_aliases

logger = logging.getLogger("trinity.orchestrator")

SELF_DEV_PHRASES = [
    "starte selbstentwicklung", "selbstentwicklung starten", "starte die selbstentwicklung",
    "prüf dich selbst", "pruef dich selbst", "überprüf dich selbst", "ueberpruef dich selbst",
    "verbessere dich selbst", "verbessere dich", "optimier dich selbst", "optimiere dich selbst",
    "such nach verbesserungen", "suche nach verbesserungen", "selbst-optimierung starten",
    "such nach einem verbesserungsvorschlag", "mach einen verbesserungsvorschlag",
]
# 2026-10-23 (echt im Log): „starte mal deinen selbstentwicklungszyklus“ traf keine feste Phrase, aber das
# windows-Stichwort „starte“ — Trinity meldete „Obsidian geöffnet.“ statt die Selbstentwicklung zu starten. Seitdem
# reicht Thema + Startwort (UND-Gruppe); solche Treffer prüft Jev bei jeder Länge (verify_intent), damit
# „Wann hast du die Selbstentwicklung zuletzt gestartet?“ ein Gespräch bleibt.
_SELF_DEV_TOPICS = ("selbstentwicklung", "selbst-entwicklung", "selbstoptimierung", "selbst-optimierung",
                    "selbstverbesserung", "entwicklungszyklus", "optimierungszyklus")
_SELF_DEV_STARTS = ("start", "beginn", "fang", "los", "anwerf", "mach", "lass", "führ")
SELF_DEV_LOOSE_KEYWORDS = [f"{topic}+{start}" for topic in _SELF_DEV_TOPICS for start in _SELF_DEV_STARTS]

# 2026-10-23 (echt im Log): auf „Start mal bitte“ antwortete das Chat-Modell „Ich starte den Selbst-Optimierungs-
# zyklus“ — gestartet war nichts, das kann nur der self_dev-Befehl. Gemessen mit qwen2.5:7b (Gespräch wie im Log):
# 6 von 6 Antworten behaupteten einen Start, mit einer Regel im Prompt noch 5 von 6. TrinityCore.handle_user_text ersetzt
# deshalb jede Chat-Antwort, in der ein Satz behauptet, Trinity starte gerade ihre Selbstentwicklung oder prüfe
# ihren eigenen Code (beides zusammen in einem Satz).
_SELF_DEV_CLAIM_RE = re.compile(
    r"\bich\s+(?:starte|beginne|prüfe|überprüfe|analysiere|optimiere)\b"
    r"|\bich\s+habe\b[^.!?]*\b(?:gestartet|begonnen|aktiviert|initiiert|angestoßen|eingeleitet)\b"
    r"|\bich\s+werde\b[^.!?]*\b(?:starten|initiieren|aktivieren|beginnen|prüfen|überprüfen|durchsehen|durchchecken|"
    r"durchgehen|analysieren|optimieren|verbessern)\b"
    r"|\bi(?:'m|\s+am)\s+(?:now\s+)?(?:starting|running|launching|checking|reviewing)\b"
    r"|\bi(?:'ve|\s+have)\s+(?:now\s+)?(?:started|launched|begun|kicked\s+off)\b"
    r"|\bi(?:'ll|\s+will)\s+(?:now\s+)?(?:start|run|check|review)\b",
    re.IGNORECASE)
_SELF_DEV_CLAIM_TOPIC_RE = re.compile(
    r"selbst-?\s?(?:entwicklung|optimier|verbesserung)|optimize|self[- ]?(?:development|improvement|optimi[sz])"
    r"|\b(?:meine[nm]?)\s+(?:eigenen?\s+)?(?:code|quellcode|funktion|einstellungen)|\bmy\s+(?:own\s+)?code\b",
    re.IGNORECASE)


def claims_self_dev_action(reply: str) -> bool:
    """Behauptet die Antwort, Trinity starte gerade ihre Selbstentwicklung oder prüfe ihren eigenen Code?"""
    for sentence in re.split(r"(?<=[.!?])\s+", str(reply or "")):
        if _SELF_DEV_CLAIM_RE.search(sentence) and _SELF_DEV_CLAIM_TOPIC_RE.search(sentence):
            return True
    return False

INTENT_KEYWORDS: dict[str, list[str]] = {
    "remember": ["merk dir", "merke dir", "erinnere dich", "vergiss nicht", "notier dir", "notiere dir"],
    "code": [
        "schreib mir code", "schreib code", "schreibe code", "schreib mir eine funktion",
        "schreib eine funktion", "programmier mir", "programmiere mir", "debugge",
        "debug diesen", "debug den", "code review", "erkläre diesen code", "erklaere diesen code",
        "fixe diesen bug", "fixe den bug", "python-funktion", "javascript-funktion",
        "funktion in python", "funktion in javascript", "skript für", "skript fuer",
        "script für", "script fuer",
    ],
    # Zieldatei 8.3.13: Keywords "builder", "graph", "struktur", "übersicht".
    # Die drei generischen Wörter sind bewusst so vom Nutzer vorgegeben,
    # OBWOHL "Struktur"/"Übersicht" in ganz normalen Sätzen vorkommen können
    # (z.B. "gib mir eine Übersicht über X") — reale Kollisionsgefahr mit dem
    # `chat`-Intent, hier nicht abgeschwächt, weil explizit so verlangt.
    # 2026-09-25: die drei treffen nur noch am Wortanfang (_WORD_START_KEYWORDS,
    # "Infrastruktur" öffnete real den Builder), und lange Nachrichten prüft
    # Jev zusätzlich (verify_intent) — die Wörter selbst bleiben wie vorgegeben.
    # Schließen-Phrasen zusätzlich (nicht im Auftrag einzeln benannt, aber
    # nötig für den ebenfalls verlangten "Trinity, schließe Builder"-Befehl —
    # ohne die würde jeder Builder-Treffer den Builder nur öffnen, nie
    # schließen können). handle_builder() unten unterscheidet an dieser
    # Stelle NICHT zwischen "öffnen"/"schließen"-Varianten dieser Liste,
    # sondern prüft den tatsächlichen Nutzertext selbst auf ein Schließen-Wort.
    "builder": [
        "builder", "graph", "struktur", "übersicht", "uebersicht",
    ],
    # Muss vor "windows" geprüft werden — "starte selbstentwicklung" enthält
    # sonst das windows-Schlüsselwort "starte" und würde falsch klassifiziert.
    "self_dev": SELF_DEV_PHRASES + SELF_DEV_LOOSE_KEYWORDS,
    # 2026-10-23: Trainingslager — Trinity fordert sich im Sandkasten selbst heraus (TrinityCore.trigger_challenge_cycle)
    "challenge": ["fordere+dich+heraus", "trainingslager", "trainiere dich", "trainier dich"],
    # Block C1 — Bild-/Screenshot-Analyse (LLaVA via VisionService). Vor
    # "windows" einsortiert (wie "self_dev" oben) — reine Vorsichtsmaßnahme,
    # falls "windows"-Keywords künftig erweitert werden; aktuell keine
    # echte Kollision mit den windows-Schlüsselwörtern unten.
    "vision": [
        "was siehst du", "beschreib das bild", "beschreibe das bild",
        "schau dir an", "schau dir meinen bildschirm an", "schau dir deinen bildschirm an",
        "was ist auf dem screenshot", "analysier den screenshot", "analysiere den screenshot",
    ],
    # Langzeit-Ziel "Bild-Generierung" — vor "windows" einsortiert (wie
    # "vision"/"self_dev" oben), da "erstelle"/"generier" sonst teils mit
    # generischen windows-Keywords kollidieren könnten.
    "image_gen": [
        "generier ein bild", "generiere ein bild", "generier mir ein bild", "generiere mir ein bild",
        "erstelle ein bild", "erstell ein bild", "erstelle mir ein bild",
        "mal mir", "male mir", "zeichne mir", "zeichne ein bild",
    ],
    # WebResearchAgent — MUSS vor "windows" stehen ("zeig mir" ist sonst ein
    # windows-Keyword). WICHTIGE, bewusste Abweichung vom Auftrag: der
    # Auftrag listet als Trigger "recherchiere", "was weißt du über" — diese
    # sind aber WÖRTLICH bereits TASK_TYPE_KEYWORDS["research"] weiter oben
    # (chat-Intent, task_type="research", geht direkt an Claude/lokale
    # Modelle OHNE Web-Zugriff, bereits real getestet/produktiv). Ein neuer
    # INTENT mit denselben Wörtern würde diesen bestehenden, funktionierenden
    # Pfad für JEDE solche Frage stillschweigend kapern und stattdessen einen
    # 15-60s-Playwright-Vault-Schreibvorgang auslösen — echte Verhaltens-
    # Regression, nicht nur ein Stil-Detail. Deshalb hier ausdrücklich nur
    # Phrasen mit einem WEB/INTERNET/VIDEO-Qualifier, die im bestehenden
    # task_type-Vokabular nicht vorkommen.
    "research": [
        "recherchiere im web", "recherchier im web", "recherchiere im internet", "recherchier im internet",
        "such im web nach", "suche im web nach", "such im internet nach", "suche im internet nach",
        "durchsuch das internet nach", "durchsuche das internet nach", "google mal", "google das mal",
        "schau im internet nach", "schau im web nach",
        "analysiere dieses video", "analysier dieses video", "schau dir dieses video an",
        "transkribiere dieses video", "fasse dieses video zusammen",
    ],
    # 2026-10-29 (Nutzer-Entscheidung: Wetter über Open-Meteo) — nach "code" („Schreib mir Code für eine Wetter-App“)
    # und "research" („Recherchiere im Web nach Wetter in Berlin“), vor "windows" („Zeig mir das Wetter“)
    "weather": ["wetter", "regnet es", "wird es regnen", "schneit es", "wie warm wird", "wie kalt wird",
                "wie warm ist es draußen", "wie kalt ist es draußen", "brauch+einen schirm", "regenschirm",
                "weather", "forecast", "is it raining", "will it rain", "umbrella"],
    # Langzeit-Ziel Ambient Display, Modus "stage" — MUSS vor "windows"
    # geprüft werden (siehe infos/TRINITY_DISPLAY_SPEC.md §8: "geprüft VOR
    # windows, sonst greift 'zeig/öffne' als App-Befehl") — "zeig mir X auf
    # Bildschirm 2" enthält sonst das generische windows-Schlüsselwort
    # "zeig mir" und würde fälschlich als App-/Fenster-Befehl interpretiert.
    "stage": [
        "projiziere", "zeig auf dem bildschirm", "auf den monitor",
        "bildschirm 2", "auf bildschirm 2", "zweiten bildschirm", "zweiter bildschirm",
    ],
    "windows": [
        "öffne", "oeffne", "starte", "wechsle zu", "zeig mir", "kopiere",
        "verschiebe", "browser auf", "google auf",
        # Beta 3.4: Apps schließen — vorher ging das an den Chat, und das Modell behauptete
        # "Erledigt", ohne etwas getan zu haben. Builder-Befehle sind davor einsortiert.
        "schließe", "schliesse", "schließ ", "schliess ", "beende ",
    ],
    "email": ["e-mail", "email", "mails"],
    "briefing": ["briefing", "was steht heute an", "tageszusammenfassung"],
}

# 4.3 (2026-09-27): die von Hand gebauten Intents. Jeder weitere Eintrag in INTENT_KEYWORDS
# stammt aus der Selbstentwicklung (C1) — dessen Stichwörter hat ein Modell aus fünf, sechs
# echten Anfragen abgeleitet, deshalb prüft verify_intent() sie bei jeder Länge nach.
BUILTIN_INTENTS = frozenset({
    "remember", "code", "builder", "self_dev", "vision", "image_gen", "research", "stage", "windows",
    "email", "briefing", "challenge", "weather",
})

WINDOWS_ACTIONS = {
    "open_app", "switch_window", "copy_file", "move_file", "clipboard_set",
    "open_browser", "open_file", "open_url", "close_app",
}

# 2026-09-25 (real im Log gefunden): generische Einzelwörter treffen nur noch
# am WORTANFANG — "Infrastruktur" enthielt "struktur" und öffnete zweimal den
# Builder mitten in einer Erklärung. "Struktur", "Strukturansicht", "Graph"
# treffen weiter, "Infrastruktur", "Fotograf", "Kostenübersicht" nicht mehr.
_WORD_START_KEYWORDS = {"struktur", "graph", "übersicht", "uebersicht"}
_WORD_START_PATTERNS = {kw: re.compile(r"(?<![a-zäöüß])" + re.escape(kw)) for kw in _WORD_START_KEYWORDS}

# Jev-Prinzip (2026-09-25): bei LANGEN Nachrichten prüft die DecisionEngine mit
# echten Wahrscheinlichkeiten, ob ein Stichwort-Treffer wirklich ein Auftrag
# ist. Kurze Befehle ("Öffne den Builder.") werden nie geprüft — kein Umweg.
# remember/self_dev/learn haben eindeutige Phrasen und bleiben ungeprüft.
INTENT_CHECK_ACTIONS: dict[str, str] = {
    "builder": "den Builder öffnen oder schließen (Trinitys eigene Bauplan-Ansicht ihrer Dienste und Agenten)",
    # 2026-09-25 (Testkampagne, real gemessen): die frühere Fassung "... öffnen,
    # wechseln, kopieren, verschieben oder schließen" ließ qwen2.5:14b ALLE vier
    # Schließen-Befehle ("Schließe bitte Chrome, ...") als Gespräch einstufen —
    # diese Fassung: 16/16 an allen windows-Sätzen des Benchmarks.
    "windows": "eine Aktion am PC ausführen: ein Programm starten oder beenden (schließen), zu einem Fenster "
               "wechseln, eine Datei kopieren oder verschieben oder eine Webseite öffnen",
    "stage": "etwas auf dem zweiten Bildschirm (Bildschirm 2) anzeigen oder ihn leeren",
    "vision": "sich den Bildschirm oder einen Screenshot ansehen und beschreiben",
    "image_gen": "ein Bild erzeugen oder malen",
    "research": "im Internet oder in einem Video recherchieren",
    "code": "Programmcode schreiben, erklären oder debuggen",
    "email": "E-Mails lesen oder schreiben",
    "briefing": "ein Tages-Briefing geben",
    "weather": "das Wetter oder die Wettervorhersage für einen Ort nennen",
    # nur für Treffer ohne feste Phrase (SELF_DEV_LOOSE_KEYWORDS), siehe verify_intent
    "self_dev": "einen Selbstentwicklungs-Zyklus starten (im eigenen Code nach einer Verbesserung suchen und sie "
                "vorschlagen)",
    # 2026-10-27: nur für Fragen mit Fragewort (QUESTION_OVERRIDE_THRESHOLD)
    "challenge": "das Trainingslager starten (sich selbst im Sandkasten mit Aufgaben prüfen)",
}
# Antwort von handle_windows, wenn der Satz kein Programm, keine Seite und keine Datei nennt. TrinityCore macht daraus
# seit 2026-10-27 ein Gespräch („Zeig mir ein Beispiel.“ ist kein Befehl).
WINDOWS_NO_TARGET = "Diesen Windows-Befehl kann ich noch nicht ausführen."
# Fester Text — darf durch die Datenschleuse hinaus; mit angehängtem Skill-Wissen (Vault) ersetzt ihn die
# Schleuse für draußen durch einen neutralen (Linie S Phase 2).
CODE_SYSTEM_PROMPT = register_safe_system_prompt(
    "Du bist Trinitys Coding-Agent. Schreibe, erkläre oder debugge "
    "Code klar und knapp. Nutze Markdown-Codeblöcke wo sinnvoll — "
    "das hier wird nur im Text-Chat angezeigt, nicht vorgelesen. "
    "Steig direkt mit der Sache ein, kein 'Gerne!', kein "
    "'Natürlich!', kein 'Selbstverständlich' am Anfang."
)
INTENT_CHECK_MIN_WORDS = 10
INTENT_CHECK_THRESHOLD = 0.75
# Linie S Phase 3 (2026-10-22, S2-Basislauf echt gemessen): „Erzähl mir, warum Menschen im Winter ihre Fenster
# schließen.“ und „Was bedeutet eigentlich das Wort starten?“ wurden zum Windows-Befehl — beide kürzer als
# INTENT_CHECK_MIN_WORDS, also nie geprüft. Beginnt ein Satz wie eine Wissens- oder Erklärungsfrage, prüft Jev
# bei JEDER Länge; ein echter Befehl („Öffne den Rechner“) beginnt so nie.
QUESTION_START_RE = re.compile(
    r"^\s*(?:trinity\s*,\s*)?(?:erzähl|erzaehl|erklär|erklaer|warum|wieso|weshalb|was\s+bedeutet|was\s+heißt|"
    r"was\s+heisst|was\s+ist|was\s+sind|wie\s+funktioniert|woher|wer\s+hat)\b", re.IGNORECASE)
# Selbst gelernte Intents gelten nur, wenn das Modell eher „ja“ sagt — ihre Stichwörter sind
# nie an Sätzen außerhalb der Beispiele gemessen worden.
LEARNED_INTENT_THRESHOLD = 0.5
# Live-Test 2026-10-27 (lange Sitzung, echt): „Wie startet man bei dir die Selbstentwicklung?“ startete einen Zyklus,
# „Wie öffne ich eine PDF-Datei am besten?“ öffnete eine Datei. Wer mit einem Fragewort fragt, will wissen WIE —
# Befehle mit Nebenwirkung gelten dann nur, wenn Jev klar „Auftrag“ sagt (höchstens 25 % „kein Auftrag“).
# „Kannst du Spotify öffnen?“ beginnt mit keinem Fragewort und bleibt ein Befehl wie bisher.
SIDE_EFFECT_INTENTS = frozenset({"self_dev", "challenge", "windows"})
QUESTION_OVERRIDE_THRESHOLD = 0.25
_QUESTION_WORD_RE = re.compile(
    r"^\s*(?:(?:hey\s+)?trinity\s*,\s*)?(?:wie|wo|wann|warum|wieso|weshalb|was|welche[rsmn]?|wer|wem|wen|woher|"
    r"wohin|womit|wozu|wofür|wofuer|worüber|worueber)\b", re.IGNORECASE)
# „Erinnere dich: Was hatten wir vorhin besprochen?“ ist eine Frage an das Gedächtnis, keine Merk-Anweisung — vorher
# landete die Frage selbst als Fakt in Fakten/trinity-fakten.md (Live-Test 2026-10-27, echt).
_RECALL_RE = re.compile(
    r"(?:erinnere dich|erinnerst du dich)\W*(?:daran\W*)?(?:wie|wo|wann|warum|wieso|was|welche[rsmn]?|wer|ob|"
    r"worüber|worueber|wovon)\b|(?:erinnere dich|erinnerst du dich)[^.!]*\?\s*$", re.IGNORECASE)


# Vergleichslauf 2026-10-27 (echt): Jev hielt „Wie startet man bei dir die Selbstentwicklung?“ zu über 75 % für einen
# Auftrag — eine Frage nach dem WIE ist das nie. „Wie wär's, wenn du Spotify öffnest?“ bleibt ein Befehl.
_HOW_TO_RE = re.compile(r"^\s*(?:(?:hey\s+)?trinity\s*,\s*)?wie\b(?!\s+w(?:ä|ae)r)", re.IGNORECASE)
# Tagestest 2026-10-28 (echt, j04): „Kopiere nicht einfach Antworten aus dem Internet, okay?“ wurde clipboard_set mit dem
# ganzen Satz. Eine Verneinung gleich nach dem Befehlswort ist nie ein Auftrag.
_NEGATED_COMMAND_RE = re.compile(r"^\s*(?:(?:hey\s+)?trinity\s*,\s*)?\w+(?:\s+[^\s,]+){0,2}?\s+"
                                 r"(?:nicht|nichts|kein\w*|nie|niemals)\b", re.IGNORECASE)


# Trainingslager 2026-10-27 (echt): nach dem Gesprächs-Rückfall eines Windows-Stichworts ohne Ziel antwortete das
# Chat-Modell „Ich öffne die Einstellungen.“ — ausgeführt war nichts. Erkennt solche Behauptungen (TrinityCore ersetzt sie).
_PC_CLAIM_RE = re.compile(
    r"\bich\s+(?:öffne|oeffne|starte|schließe|schliesse|kopiere|verschiebe|wechsle)\b"
    r"|\b(?:ich habe|habe ich|hab ich)\b[^.!?]{0,60}\b(?:geöffnet|gestartet|geschlossen|kopiert|verschoben)\b"
    r"|\b(?:ist|sind|wurde|wurden)\s+(?:jetzt\s+|nun\s+)?(?:geöffnet|gestartet|geschlossen|kopiert|verschoben)\b"
    r"|\bi(?:'m| am| have|'ve)\s+(?:now\s+)?(?:opening|opened|starting|started|closing|closed|launching|launched)\b",
    re.IGNORECASE)


def claims_pc_action(text: str) -> bool:
    """Behauptet die Antwort, Trinity habe am PC gerade etwas geöffnet, gestartet, geschlossen, kopiert …?"""
    return bool(_PC_CLAIM_RE.search(str(text or "")))


def is_question(text: str) -> bool:
    """Beginnt die Nachricht mit einem Fragewort (wie, wo, wann, was, welche, …)?"""
    return bool(_QUESTION_WORD_RE.match(str(text or "")))


def asks_to_recall(text: str) -> bool:
    """„Erinnere dich: was …?“ / „Erinnerst du dich, wo …“ — Erinnern statt Merken."""
    return bool(_RECALL_RE.search(str(text or "")))

# Zieldatei Block 9.1 (KERN) — feinere Unterteilung INNERHALB des `chat`-
# Intents fürs ModelRouter-Routing (llm_routing in settings.json), getrennt
# von INTENT_KEYWORDS oben (das entscheidet WAS Trinity tut, das hier WELCHES
# Modell für eine normale Konversationsantwort geeignet ist). Bewusst wieder
# reine Keyword-Heuristik statt LLM-Call (gleiche Begründung wie
# classify_intent() oben — schnell, deterministisch, kein zusätzlicher
# Ollama-Umweg nur um zu entscheiden welches Modell gefragt wird).
TASK_TYPE_KEYWORDS: dict[str, list[str]] = {
    "research": [
        "recherchier", "finde heraus", "such mir", "suche mir",
        "informationen über", "informationen ueber", "was weißt du über",
        "was weisst du ueber", "fakten über", "fakten ueber", "hintergrund zu",
    ],
    "decision": [
        "soll ich", "was würdest du", "was wuerdest du", "empfiehlst du",
        "was ist besser", "was wäre sinnvoller", "was waere sinnvoller",
        "rätst du mir", "raetst du mir", "hilf mir zu entscheiden",
        "welche option", "lohnt sich",
    ],
    "reasoning": [
        "warum", "wieso", "weshalb", "erklär mir", "erklaer mir",
        "wie funktioniert", "was ist der unterschied",
    ],
}
# Sehr lange Nachrichten ohne Treffer oben -> "complex" statt "default", auch
# ohne passendes Schlüsselwort (z.B. eine lange, mehrteilige Frage).
COMPLEX_WORD_THRESHOLD = 40


def classify_task_type(text: str) -> str:
    """Für den `chat`-Intent: welche llm_routing-Kategorie passt zu dieser
    Nachricht? 'quick' wird bewusst NIE hier zurückgegeben (das ist nur für
    die Stufe-1-Sofortantwort reserviert, siehe TrinityCore._generate_quick_reply
    — die soll immer schnell bleiben, unabhängig vom Inhalt der eigentlichen
    Frage). Rückgabewert ist ein Schlüssel aus llm_routing in settings.json;
    kommt der Schlüssel dort nicht vor, fällt ModelRouter selbst auf
    'default' zurück (siehe model_router.py _resolve_target)."""
    lowered = text.lower()
    for category, keywords in TASK_TYPE_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return category
    if len(text.split()) > COMPLEX_WORD_THRESHOLD:
        return "complex"
    return "default"

_UMLAUT_FOLD = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def keyword_hit(keyword: str, lowered: str) -> bool:
    """Trifft ein Stichwort den klein geschriebenen Text? „a+b“ ist eine UND-Gruppe (4.3,
    2026-09-27): jeder Teil muss irgendwo im Text vorkommen — „rhein+pegel“ trifft „Wie hoch ist
    der Pegel am Rhein?“, aber weder „Ich wandere am Rhein“ noch „Pegel der Mosel“."""
    if "+" in keyword:
        parts = [part.strip() for part in keyword.split("+") if part.strip()]
        return bool(parts) and all(keyword_hit(part, lowered) for part in parts)
    pattern = _WORD_START_PATTERNS.get(keyword)
    if pattern is not None:
        return bool(pattern.search(lowered))
    # C2 (2026-09-26, echt gemessen): der Codegen schrieb vorgegebene Stichwörter um („würfel“ ->
    # „wuerfel“), und Nutzer tippen selbst oft „ue“ statt „ü“ — beide Schreibweisen gelten gleich.
    return keyword in lowered or keyword.translate(_UMLAUT_FOLD) in lowered.translate(_UMLAUT_FOLD)


def classify_intent(text: str) -> str:
    # Learn Mode zuerst: "Trinity, lerne ... in 2 Stunden" enthält sonst z.B.
    # kein Keyword, "vergiss deinen Skill" aber das remember-nahe "vergiss".
    if parse_learn_command(text) is not None:
        return "learn"
    # Goal Engine (2026-09-25): "neues Ziel: ...", "welche Ziele habe ich", ...
    # vor den Stichwörtern — "zeig mir meine Ziele" enthielte sonst "zeig mir".
    if parse_goal_command(text) is not None:
        return "goal"
    # Fugu/Colibri (2026-09-25): "denk gründlich nach", "frag das große Modell".
    if parse_deep_command(text) is not None:
        return "deep"
    lowered = text.lower()
    for intent, keywords in INTENT_KEYWORDS.items():
        if any(keyword_hit(kw, lowered) for kw in keywords):
            return intent
    for pattern, intent in ENGLISH_COMMANDS:
        if pattern.match(lowered.strip()):
            return intent
    return "chat"


# 2026-10-22 (Nutzer: "ich rede auf Englisch"): englische Befehle — NUR am Satzanfang (Imperativ), damit
# "Is the shop open?" ein Gespräch bleibt. Nach den deutschen Stichwörtern geprüft, Deutsch ändert sich nicht.
# Die Handler parsen den Befehl per Modell (handle_windows: JSON-Schema) und verstehen Englisch ohnehin.
_EN_LEAD = r"(?:(?:hey\s+)?trinity[,!]?\s+)?(?:(?:please|can you|could you|would you)\s+)?(?:please\s+)?"
ENGLISH_COMMANDS: list[tuple[re.Pattern, str]] = [
    (re.compile(_EN_LEAD + r"(?:remember|don't forget|do not forget|note)\b"), "remember"),
    (re.compile(_EN_LEAD + r"(?:improve yourself|check yourself|(?:start|run|begin) (?:the |your )?self[- ]?"
                           r"(?:development|improvement|optimi[sz]ation))\b"), "self_dev"),
    (re.compile(_EN_LEAD + r"(?:challenge|train) yourself\b"), "challenge"),
    (re.compile(_EN_LEAD + r"(?:what do you see|look at (?:my|the|your) screen|describe (?:the|this) (?:image|picture|screenshot))\b"),
     "vision"),
    (re.compile(_EN_LEAD + r"(?:draw|paint|generate an? (?:image|picture)|create an? (?:image|picture))\b"), "image_gen"),
    (re.compile(_EN_LEAD + r"(?:open|launch|close|quit|switch to|bring up)\b"), "windows"),
]
_EN_REMEMBER = ENGLISH_COMMANDS[0][0]


def is_english_command(text: str) -> bool:
    """„Open Spotify“ hat zu wenige Wörter für die Spracherkennung — ein englischer Befehl am Satzanfang
    zeigt die Sprache trotzdem eindeutig."""
    lowered = str(text or "").lower().strip()
    return any(pattern.match(lowered) for pattern, _ in ENGLISH_COMMANDS)


# Wörter, mit denen Nutzer "irgendeinen Browser" meinen (siehe ControlService.BROWSER_ALIASES).
BROWSER_NAMES = {"browser", "webbrowser", "web-browser", "internet", "internetbrowser", "standardbrowser"}
# Nur dann Trinitys eigener Playwright-Browser (open_browser) statt des Standard-Browsers.
_OWN_BROWSER_WORDS = ("deinem browser", "deinen browser", "dein browser", "deinem eigenen browser",
                      "automatisierungs", "playwright", "testbrowser", "test-browser")

# 2026-10-23 (echt im Log): „starte mal deinen selbstentwicklungszyklus“ wurde zu open_app „Obsidian“ — einem Beispiel
# aus dem Parser-Prompt. Live mit qwen2.5:7b wählte der Parser bei 24 Läufen mit Sätzen ohne Programm 8-mal trotzdem
# etwas (Obsidian, Notepad, ein YouTube-Video, „Trinity schließen“). Seitdem gilt ein Programm oder eine Seite nur,
# wenn der Satz sie nennt — direkt, mit einem Wort ihres Namens oder unter einem anderen Namen desselben Programms
# (config/apps.json, KNOWN_APPS: „Rechner“ -> Calculator). Ein Browser gilt auch, wenn der Satz „Browser“ sagt.
_BROWSER_APPS = BROWSER_NAMES | {"chrome", "google chrome", "brave", "edge", "microsoft edge", "firefox", "opera"}
_GENERIC_NAME_WORDS = {"microsoft", "google", "windows", "programm", "the"}
_URL_FILLER_WORDS = {"www", "http", "https", "com", "org", "net", "html", "htm", "php", "search", "watch", "index"}


def _fold(text: str) -> str:
    return str(text or "").lower().translate(_UMLAUT_FOLD)


def _names(folded_text: str, word: str) -> bool:
    """Kommt `word` am Wortanfang vor? („rechner“ trifft „Rechner“, „code“ nicht „…entwicklungscode“)"""
    return bool(word) and re.search(r"(?<![a-z0-9])" + re.escape(word), folded_text) is not None


def app_named_in(text: str, name: str, aliases=()) -> bool:
    """Nennt der Satz das Programm `name` — selbst, mit einem Wort des Namens oder unter einem anderen Namen?"""
    folded = _fold(text)
    for candidate in {name, *aliases}:
        candidate = _fold(candidate).strip()
        if _names(folded, candidate):
            return True
        if any(len(word) >= 4 and word not in _GENERIC_NAME_WORDS and _names(folded, word)
               for word in re.findall(r"[a-z0-9]+", candidate)):
            return True
    return _fold(name).strip() in _BROWSER_APPS and any(_names(folded, word) for word in BROWSER_NAMES)


def path_named_in(text: str, path: str) -> bool:
    """Nennt der Satz die Datei oder den Ordner — den letzten Teil des Pfads (ohne Endung) als Ganzes?"""
    last = re.split(r"[\\/]", str(path or "").strip().rstrip("\\/"))[-1]
    stem = _fold(last.rsplit(".", 1)[0] if "." in last.strip(".") else last).strip()
    return len(stem) >= 2 and (_names(_fold(text), stem) or stem in _fold(text))


def url_named_in(text: str, url: str) -> bool:
    """Nennt der Satz die Seite — ein Wort aus Adresse, Pfad oder Suchbegriff („YouTube“, „Wetter“, „Katzenvideos“)?"""
    parsed = urllib.parse.urlparse(url if "://" in url else f"https://{url}")
    words = re.findall(r"[a-z0-9]+", _fold(f"{parsed.hostname or ''} {urllib.parse.unquote_plus(parsed.path)} "
                                           f"{urllib.parse.unquote_plus(parsed.query)}"))
    folded = _fold(text)
    return any(len(word) >= 3 and word not in _URL_FILLER_WORDS and _names(folded, word) for word in words)


# Fähigkeiten-Test 2026-10-28 (echt): „Schließe den Rechner.“ -> der Parser las „Rechner“ als Computer („unknown“),
# das Gesprächsmodell ahmte danach eine Aktionsmeldung nach. Schließen eines BEKANNTEN Programms (config/apps.json,
# KNOWN_APPS) braucht keinen Parser — der Name steht wörtlich im Satz.
_DIRECT_CLOSE_RE = re.compile(
    r"^\s*(?:(?:hey\s+)?trinity[,!]?\s+)?(?:bitte\s+)?(?:schlie(?:ß|ss)e?|beende|close|quit)\s+(?:bitte\s+)?"
    r"(?:mal\s+)?(?:den|die|das|the)?\s*(?P<name>[\w .+-]+?)\s*(?:bitte)?[.!?]*\s*$", re.IGNORECASE)

_WEEKDAYS_DE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

_BUILDER_CLOSE_WORDS = (
    "schließe", "schliesse", "schließ ", "schliess ", "verlasse", "verlass ",
    "zu machen", "beende", "raus aus",
)


class Orchestrator:
    def __init__(
        self, model_router, memory_service, windows_agent, control_service=None,
        vision_service=None, image_gen_service=None, web_research_agent=None, learn_agent=None,
        decision_engine=None, goal_agent=None, fugu_coordinator=None, weather_service=None,
    ):
        self.router = model_router
        self.memory = memory_service
        self.windows_agent = windows_agent
        # Optional (Default None) — nur Tests, die control_service/
        # vision_service/image_gen_service/web_research_agent NICHT brauchen,
        # dürfen die Parameter weglassen. TrinityCore übergibt alle immer
        # (siehe main.py).
        self.control_service = control_service
        self.vision_service = vision_service
        self.image_gen_service = image_gen_service
        self.web_research_agent = web_research_agent
        self.learn_agent = learn_agent
        # 2026-09-25 — Jev (Intent-Prüfung), Goal Engine, Fugu/Colibri. Alle
        # optional wie die Parameter davor; ohne sie gibt es die jeweilige
        # Funktion schlicht nicht (klare Ansage statt Absturz).
        self.decision_engine = decision_engine
        self.goal_agent = goal_agent
        self.fugu = fugu_coordinator
        self.weather_service = weather_service       # 2026-10-29: Open-Meteo
        # Sprache des laufenden Gesprächs (TrinityCore.process_turn, 2026-10-22) — für Rückmeldungen
        self.turn_language: str | None = None

    # ------------------------------------------------------------------
    # Jev: Intent-Prüfung (2026-09-25)
    # ------------------------------------------------------------------
    def verify_intent(self, text: str, intent: str) -> IntentDecision:
        """Prüft einen Stichwort-Treffer bei langen Nachrichten mit echten
        Wahrscheinlichkeiten (DecisionEngine.choose, Ja/Nein-Frage). Ergibt die
        Prüfung mit mindestens INTENT_CHECK_THRESHOLD, dass KEIN Auftrag gemeint
        ist, wird daraus eine normale Chat-Antwort. Kurze Nachrichten, nicht
        prüfbare Intents, fehlende Engine oder ein Fehler: der Stichwort-Treffer
        gilt unverändert (Regel 4 — im Zweifel wie bisher).

        Selbst gelernte Intents (nicht in BUILTIN_INTENTS, 4.3) werden bei JEDER
        Länge geprüft, und zwar gegen die echten Anfragen, aus denen sie
        entstanden sind: ein ergänztes Stichwort kann Sätze treffen, die im
        Verlauf noch nie vorkamen. Sie gelten nur ab LEARNED_INTENT_THRESHOLD."""
        keep = IntentDecision(intent=intent, confidence=1.0, method="keyword")
        if (intent == "remember" and asks_to_recall(text)) or (intent in SIDE_EFFECT_INTENTS and (
                _HOW_TO_RE.match(text) or _NEGATED_COMMAND_RE.match(text))):
            decision = IntentDecision(intent="chat", confidence=1.0, method="regel", overridden_from=intent)
            logger.info("Frage oder Verneinung statt Auftrag (%s) — als Gespräch: %s", intent, text[:80])
            self_optimize.log_event("intent_override", **decision.model_dump(), latency_ms=0)
            return decision
        engine = self.decision_engine
        if engine is None or not getattr(engine, "enabled", False):
            return keep
        yes = "Ja — das ist ein Auftrag genau dafür"
        no = "Nein — es geht um etwas anderes (Frage, Erklärung, Gespräch oder ein anderes Thema)"
        context = f'Nachricht des Nutzers: "{text.strip()[:1200]}"'
        if intent in INTENT_KEYWORDS and intent not in BUILTIN_INTENTS:
            threshold = LEARNED_INTENT_THRESHOLD
            examples = self_optimize.learned_intent_examples(intent)
            if examples:
                question = ("Ist die Nachricht des Nutzers dieselbe Art Anfrage wie diese früheren Anfragen, "
                            "nur anders formuliert?")
                yes = "Ja — dieselbe Art Anfrage"
                no = "Nein — etwas anderes (anderes Thema, eine andere Frage oder ein Gespräch)"
                listing = "\n".join(f"- {example}" for example in examples[:6])
                context = f"Frühere Anfragen:\n{listing}\n\n{context}"
            else:
                label = intent.replace("_", " ")
                question = f"Bittet der Nutzer Trinity mit dieser Nachricht darum, JETZT den Befehl „{label}“ auszuführen?"
        else:
            action = INTENT_CHECK_ACTIONS.get(intent)
            question_form = intent in SIDE_EFFECT_INTENTS and is_question(text)
            if intent == "self_dev":
                # feste Phrasen sind eindeutig; Thema + Startwort trifft auch Fragen — die prüft Jev bei jeder Länge
                if any(keyword_hit(kw, text.lower()) for kw in SELF_DEV_PHRASES) and not question_form:
                    return keep
            elif action is None or (len(text.split()) < INTENT_CHECK_MIN_WORDS and not QUESTION_START_RE.match(text)
                                    and not question_form):
                return keep
            threshold = QUESTION_OVERRIDE_THRESHOLD if question_form else INTENT_CHECK_THRESHOLD
            question = f"Bittet der Nutzer Trinity mit dieser Nachricht darum, JETZT {action}?"
        try:
            # Beide Reihenfolgen, Mittelwert (Testkampagne 2026-09-25, real gemessen):
            # qwen2.5:14b hat eine Positions-Vorliebe — mit nur "Ja zuerst" wurde
            # "Räum bitte den zweiten Bildschirm auf …" zu Chat (p=1,0), mit "Nein
            # zuerst" kippten andere Befehle. Gemittelt: bester Wert im Korpus.
            choices = [
                engine.choose(question, {"yes": yes, "no": no}, context=context),
                engine.choose(question, {"no": no, "yes": yes}, context=context),
            ]
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Intent-Prüfung übersprungen: %s", exc)
            return keep
        choices = [c for c in choices if c.usable]
        if not choices:
            return keep
        choice = choices[0]
        p_no = sum(c.probabilities.get("no", 0.0) for c in choices) / len(choices)
        probabilities = {intent: round(1.0 - p_no, 4), "chat": round(p_no, 4)}
        if p_no >= threshold:
            decision = IntentDecision(
                intent="chat", confidence=p_no, probabilities=probabilities, method=choice.method,
                model=choice.model, overridden_from=intent,
            )
            logger.info("Jev: Stichwort-Treffer '%s' verworfen (p(kein Auftrag)=%.2f): %s", intent, p_no, text[:80])
            self_optimize.log_event(
                "intent_override", **decision.model_dump(), latency_ms=sum(c.latency_ms for c in choices),
            )
            return decision
        return IntentDecision(
            intent=intent, confidence=1.0 - p_no, probabilities=probabilities,
            method=choice.method, model=choice.model,
        )

    # ------------------------------------------------------------------
    # Goal Engine (2026-09-25)
    # ------------------------------------------------------------------
    def handle_goal(self, text: str) -> dict:
        agent = self.goal_agent
        if agent is None or not getattr(agent, "enabled", False):
            msg = "Die Goal Engine ist auf dieser Instanz nicht eingerichtet (goal_engine.enabled)."
            return {"chat": msg, "speech": msg}
        try:
            return agent.handle_command(parse_goal_command(text) or {"action": "list"})
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Goal-Befehl fehlgeschlagen: %s", exc)
            msg = "Bei deinen Zielen ist gerade etwas schiefgegangen."
            return {"chat": msg, "speech": msg}

    # ------------------------------------------------------------------
    # Fugu / Colibri (2026-09-25)
    # ------------------------------------------------------------------
    def handle_deep(self, text: str) -> dict:
        coordinator = self.fugu
        if coordinator is None:
            msg = "Gründliches Nachdenken mit mehreren Modellen ist auf dieser Instanz nicht eingerichtet."
            return {"chat": msg, "speech": msg}
        command = parse_deep_command(text) or {"mode": "ensemble", "question": text}
        try:
            return coordinator.start_threadsafe(command)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Deep-Job konnte nicht gestartet werden: %s", exc)
            msg = "Das gründliche Nachdenken konnte ich gerade nicht starten."
            return {"chat": msg, "speech": msg}

    # ------------------------------------------------------------------
    def handle_remember(self, text: str) -> str:
        fact = text
        for kw in INTENT_KEYWORDS["remember"]:
            idx = text.lower().find(kw)
            if idx != -1:
                fact = text[idx + len(kw):].strip(" ,:.")
                break
        else:
            english = _EN_REMEMBER.match(text.lower().strip())     # "Remember that I like green tea"
            if english:
                fact = re.sub(r"^(?:that|to)\s+", "", text.strip()[english.end():].strip(" ,:."), flags=re.IGNORECASE)
        fact = clean_fact(fact)          # Fähigkeiten-Test 2026-10-28: „Gemerkt: dass mein Testfahrrad …“
        if not fact:
            return "Ich habe nicht verstanden, was ich mir merken soll."

        try:
            self.memory.append_fact(fact)
            logger.info("Fakt gemerkt: %s", fact)
            english = language.ENGLISH in (self.turn_language, language.detect(text))
            return f"{'Got it' if english else 'Gemerkt'}: {fact}"
        except Exception as exc:  # noqa: BLE001
            logger.error("Fakt konnte nicht gespeichert werden: %s", exc)
            return "Das konnte ich mir gerade nicht merken, versuch's gleich nochmal."

    # ------------------------------------------------------------------
    def handle_code(self, text: str) -> dict:
        """
        Allgemeiner Coding-Agent (Zieldatei Block 3, KERN: "Trinity kann Code
        schreiben, erklären, debuggen — auf Anfrage"). Läuft über
        ModelRouter mit task_type="code" (-> qwen2.5-coder, nie Claude für
        den eigentlichen Code — Claude wäre nur der allerletzte Fallback,
        falls beide lokalen Modelle ausfallen, siehe ModelRouter).

        Gibt bewusst ein dict mit zwei getrennten Texten zurück statt eines
        einzelnen Strings (siehe TrinityCore._handle_orchestrated_intent):
        'chat' behält volle Formatierung (Markdown-Codeblöcke) für den
        Text-Verlauf, 'speech' ist ein kurzer, gesprochener Hinweissatz —
        Code Zeichen für Zeichen vorzulesen wäre unbrauchbar.
        """
        system_prompt = CODE_SYSTEM_PROMPT
        # Learn Mode: ein passender gelernter Skill (z.B. "Python asyncio") hilft
        # auch beim Coden. Nur ein echter String zählt (Tests nutzen Mock-Router).
        skill_context_for = getattr(self.router, "skill_context_for", None)
        skill_block = skill_context_for(text) if callable(skill_context_for) else None
        if isinstance(skill_block, str) and skill_block:
            system_prompt = f"{system_prompt}\n\n{skill_block}"
        result = self.router.ask(system_prompt, [{"role": "user", "content": text}], task_type="code")
        chat_text = result["text"].strip() or "Dazu ist mir gerade kein Code eingefallen."
        return {
            "chat": chat_text,
            "speech": "Ich hab dir Code geschrieben — schau ins Chat-Fenster.",
        }

    # ------------------------------------------------------------------
    def handle_builder(self, text: str) -> dict:
        """
        Zieldatei 8.1.2: "Trinity, öffne Builder" UND "Trinity, schließe
        Builder" müssen beide funktionieren, über denselben `builder`-Intent
        (siehe INTENT_KEYWORDS-Kommentar oben) — hier wird anhand des
        tatsächlichen Nutzertexts entschieden, welche Richtung gemeint ist.
        Reine Bestätigung + Richtungs-Flag im dict — das eigentliche Öffnen/
        Schließen passiert per `type:'open_builder'`/`'close_builder'`-
        Broadcast in TrinityCore._handle_orchestrated_intent(), siehe
        Modul-Docstring oben (Orchestrator kennt kein Electron/WebSocket).
        """
        lowered = text.lower()
        if any(word in lowered for word in _BUILDER_CLOSE_WORDS):
            return {"chat": "Schließe den Builder.", "speech": "Schließe den Builder.", "action": "close"}
        return {"chat": "Öffne den Builder.", "speech": "Öffne den Builder.", "action": "open"}

    # ------------------------------------------------------------------
    def handle_self_dev(self, text: str) -> str:  # noqa: ARG002
        """Reine Bestätigung — der eigentliche Zyklus läuft nicht-blockierend
        über TrinityCore.trigger_self_dev_cycle(), siehe Modul-Docstring
        oben. Ob überhaupt etwas passiert (self_dev.enabled), entscheidet
        sich dort — hier gibt es bewusst keinen Zugriff auf den Enabled-
        Status, um die Trennung Orchestrator (kennt kein TrinityCore) /
        TrinityCore (kennt Electron/Broadcast/self_dev) nicht aufzuweichen."""
        reply = user_messages.SELF_DEV_STARTED
        return user_messages.to_english(reply) if self.turn_language == language.ENGLISH else reply

    def handle_challenge(self, text: str) -> str:  # noqa: ARG002
        """Trainingslager (2026-10-23): nur die Bestätigung — den Lauf startet TrinityCore im Hintergrund
        (trigger_challenge_cycle), genau wie bei handle_self_dev."""
        reply = user_messages.CHALLENGE_STARTED
        return user_messages.to_english(reply) if self.turn_language == language.ENGLISH else reply

    # ------------------------------------------------------------------
    def handle_vision(self, text: str) -> str:  # noqa: ARG002
        """
        Block C1 — Bild-/Screenshot-Analyse über VisionService (LLaVA via
        Ollama). Läuft SYNCHRON, anders als z.B. self_dev/builder keine
        eigene Hintergrund-Thread-Verdrahtung nötig: process_turn() selbst
        läuft bereits immer in einem eigenen Thread (Voice Loop oder pro
        WS-Textnachricht, siehe main.py), ein weiterer Thread hier wäre
        unnötig verschachtelt — ein paar Sekunden Wartezeit fürs Vision-
        Modell blockieren also nie den WebSocket-Server/Voice-Loop selbst.

        Kein Absturz, wenn vision_service fehlt oder `vision.enabled=false`
        ist (Regel 4/9/10) — klare Ansage statt stillem Nichtstun."""
        if self.vision_service is None or not self.vision_service.enabled:
            return "Bild-Analyse ist auf dieser Instanz nicht eingerichtet (vision.enabled)."
        # 2026-10-22: die eigentliche Frage mitgeben ("Was steht in dem Fehlerdialog?") statt nur "beschreibe"
        question = str(text or "").strip()
        prompt = (f"Beantworte kurz die Frage des Nutzers zu diesem Bildschirmfoto: „{question}“. Antworte in der "
                  "Sprache der Frage.") if question else None
        description = self.vision_service.analyze_screenshot(prompt) if prompt else self.vision_service.analyze_screenshot()
        if not description:
            if getattr(self.vision_service, "last_error", None) == "memory":
                return (
                    "Für die Bild-Analyse ist gerade zu wenig Arbeitsspeicher frei. "
                    "Bitte schließe andere Programme und versuche es nochmal."
                )
            if getattr(self.vision_service, "last_error", None) == "model_missing":
                model = getattr(self.vision_service, "model", "") or "das Bild-Modell"
                return f"Bild-Analyse geht gerade nicht: {model} ist auf diesem PC nicht installiert."
            if getattr(self.vision_service, "last_error", None) == "cloud_unavailable":
                return "Bild-Analyse geht gerade nicht: Gemini ist nicht eingerichtet (Key im Models-Panel)."
            if getattr(self.vision_service, "last_error", None) == "cloud_auth":
                return "Bild-Analyse geht gerade nicht: Gemini lehnt den API-Key ab — bitte im Models-Panel prüfen."
            if getattr(self.vision_service, "last_error", None) == "cloud_failed":
                return "Die Bild-Analyse über Gemini hat gerade nicht geklappt — versuch es gleich nochmal."
            return "Ich konnte gerade nichts vom Bildschirm erkennen."
        return description

    # ------------------------------------------------------------------
    def handle_image_gen(self, text: str) -> dict:
        """
        Langzeit-Ziel "Bild-Generierung" (ImageGenService, lokales
        few-step-Modell). Extrahiert den eigentlichen Bildwunsch aus dem
        Trigger-Satz (alles nach dem erkannten Schlüsselwort, wie
        handle_remember()). Läuft SYNCHRON wie handle_vision() —
        process_turn() läuft ohnehin schon in einem eigenen Thread, ein Bild
        braucht auf dieser Hardware real mehrere zig Sekunden (siehe
        STATUS.md), das blockiert nur den aktuellen Turn, nicht den Rest von
        Trinity.

        Gibt (wie handle_code/handle_builder) ein dict zurück: 'chat'/
        'speech' wie üblich, plus 'image' (ImageGenResult oder None) —
        TrinityCore._handle_orchestrated_intent() reicht das durch,
        process_turn() broadcastet daraus bei Erfolg `type:'image'`.

        Kein Absturz, wenn image_gen_service fehlt oder
        `image_gen.enabled=false` ist (Regel 4/9/10) — klare Ansage statt
        stillem Nichtstun."""
        if self.image_gen_service is None or not self.image_gen_service.enabled:
            msg = "Bild-Generierung ist auf dieser Instanz nicht eingerichtet (image_gen.enabled)."
            return {"chat": msg, "speech": msg, "image": None}

        prompt = text
        for kw in INTENT_KEYWORDS["image_gen"]:
            idx = text.lower().find(kw)
            if idx != -1:
                prompt = text[idx + len(kw):].strip(" ,:.")
                break
        if not prompt:
            prompt = text

        result = self.image_gen_service.generate(prompt)
        if result is None:
            if getattr(self.image_gen_service, "last_error", None) == "missing_packages":
                msg = ("Für Bilder fehlen mir die optionalen Pakete — die lassen sich mit install.bat /full "
                       "nachinstallieren.")
            else:
                msg = "Das Bild konnte ich gerade nicht erzeugen."
            return {"chat": msg, "speech": msg, "image": None}
        return {
            "chat": f'Bild erzeugt: "{result.prompt}"',
            "speech": "Ich hab dir ein Bild erstellt — schau ins Chat-Fenster.",
            "image": result,
        }

    # ------------------------------------------------------------------
    # WebResearchAgent, Feature 5
    # ------------------------------------------------------------------
    _REAL_BROWSER_PHRASES = ("nutze meinen echten browser", "mit meinem echten browser", "nutze meinen browser")
    _VIDEO_TRIGGER_WORDS = ("video", "youtube")

    def handle_research(self, text: str) -> dict:
        """Auftrag Feature 5. `mode='real'` NUR wenn die Freigabe-Phrase im
        SELBEN Nutzertext steht (Auftrag: "einmalige Freigabe, kein
        gespeicherter Zustand") — wird hier bei jedem Aufruf neu geprüft,
        nirgends persistiert. Video-Anfragen mit einer erkennbaren URL im
        Text gehen an youtube_research(), alles andere an research().

        Immer ein dict mit 'chat'/'speech' (wie handle_code/handle_image_gen) —
        kein Absturz, wenn web_research_agent fehlt oder deaktiviert ist
        (Regel 4/9/10)."""
        if self.web_research_agent is None:
            msg = "Web-Recherche ist auf dieser Instanz nicht eingerichtet."
            return {"chat": msg, "speech": msg}

        lowered = text.lower()
        mode = "real" if any(phrase in lowered for phrase in self._REAL_BROWSER_PHRASES) else "virtual"

        topic = text
        for kw in INTENT_KEYWORDS["research"]:
            idx = lowered.find(kw)
            if idx != -1:
                topic = text[idx + len(kw):].strip(" ,:.")
                break
        if not topic:
            topic = text
        for phrase in self._REAL_BROWSER_PHRASES:
            topic = re.sub(re.escape(phrase), "", topic, flags=re.IGNORECASE).strip(" ,:.")

        try:
            if any(word in lowered for word in self._VIDEO_TRIGGER_WORDS):
                url = extract_url(text)
                if url:
                    result = self.web_research_agent.youtube_research(url, question=topic or url)
                    return {"chat": result, "speech": "Ich hab mir das Video angeschaut — schau in den Vault."}
            result = self.web_research_agent.research(topic, mode=mode)
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Recherche darf Trinity nie zum Absturz bringen
            logger.error("Web-Recherche fehlgeschlagen: %s", exc)
            return {"chat": "Dabei ist etwas schiefgegangen.", "speech": "Dabei ist etwas schiefgegangen."}
        return {"chat": result, "speech": "Ich hab dazu recherchiert — schau in den Vault."}

    # ------------------------------------------------------------------
    # Learn Mode (2026-09-23)
    # ------------------------------------------------------------------
    def handle_learn(self, text: str) -> dict:
        """Start/Liste/Löschen/Abbruch/Status einer Lern-Session. Immer ein dict
        mit 'chat'/'speech' (kurz und sprechbar). Der eigentliche Lernvorgang
        läuft im Hintergrund auf Trinitys Event-Loop (LearnAgent), dieser
        Handler kehrt sofort zurück."""
        agent = self.learn_agent
        if agent is None:
            msg = "Der Lernmodus ist auf dieser Instanz nicht eingerichtet."
            return {"chat": msg, "speech": msg}
        command = parse_learn_command(text) or {"action": "start", "topic": text, "minutes": None, "depth": "standard"}
        action = command["action"]
        if action == "list":
            skills = agent.get_available_skills()
            if not skills:
                msg = "Ich habe noch keine Skills gelernt. Sag zum Beispiel: Lerne alles über Rust, 30 Minuten."
                return {"chat": msg, "speech": msg}
            parts = []
            for skill in skills[:12]:
                learned = (skill.get("learned_at") or "")[:10]
                try:
                    learned = datetime.fromisoformat(skill["learned_at"]).strftime("%d.%m.%Y")
                except (KeyError, TypeError, ValueError):
                    pass
                parts.append(f"{skill['topic']} ({learned}, Tiefe {skill.get('depth', 'standard')})")
            chat = f"Ich habe {len(skills)} Skill{'s' if len(skills) != 1 else ''} gelernt: " + "; ".join(parts) + "."
            speech = f"Ich habe {len(skills)} Skill{'s' if len(skills) != 1 else ''} gelernt: " + ", ".join(
                s["topic"] for s in skills[:6]) + "."
            return {"chat": chat, "speech": speech}
        if action == "delete":
            deleted = agent.delete_skill(command.get("topic", ""))
            msg = (f"Okay, meinen Skill über {deleted['topic']} habe ich vergessen." if deleted
                   else f"Einen Skill zu „{command.get('topic', '')}“ habe ich nicht (oder ich lerne ihn gerade).")
            return {"chat": msg, "speech": msg}
        if action == "cancel":
            msg = ("Okay, ich breche das Lernen ab und speichere, was ich bis jetzt habe." if agent.cancel_session()
                   else "Ich lerne gerade nichts.")
            return {"chat": msg, "speech": msg}
        if action == "status":
            msg = agent.status_sentence()
            return {"chat": msg, "speech": msg}
        result = agent.start_threadsafe(command.get("topic", ""), command.get("minutes"), command.get("depth", "standard"))
        msg = result.get("message") or "Die Lern-Session konnte ich gerade nicht starten."
        if result.get("ok"):
            logger.info("Lern-Session gestartet: %s (%s, %s)", command.get("topic"),
                        duration_label(command.get("minutes") or 30), command.get("depth"))
        return {"chat": msg, "speech": msg}

    # ------------------------------------------------------------------
    def handle_windows(self, text: str) -> str:
        reply = self._handle_windows(text)
        # 2026-10-22: in einem englischen Gespräch auch die Rückmeldung auf Englisch (und damit mit englischer Stimme)
        return user_messages.to_english(reply) if self.turn_language == language.ENGLISH else reply

    def _direct_close(self, text: str) -> str | None:
        """Name des Programms bei „Schließe/Beende <bekanntes Programm>“, sonst None (dann der Parser)."""
        match = _DIRECT_CLOSE_RE.match(str(text or ""))
        knows = getattr(self.control_service, "knows_app", None)
        if match is None or not callable(knows):
            return None
        name = match.group("name").strip()
        try:
            return name if knows(name) is True else None
        except Exception:  # noqa: BLE001 — Regel 4: dann eben der Parser
            return None

    def _handle_windows(self, text: str) -> str:
        direct = self._direct_close(text)
        if direct is not None:
            logger.info("Windows-Befehl: bekanntes Programm schließen ohne Parser: %r", direct)
            return self._execute_windows_action("close_app", {"name": direct})
        parse_prompt = (
            "Du bist ein Befehls-Parser für Windows-Steuerung. Analysiere den "
            "folgenden Nutzer-Befehl und gib AUSSCHLIESSLICH ein einzeiliges "
            "JSON-Objekt zurück (keine Erklärung, kein Markdown, keine "
            "Code-Fences) mit den Feldern 'action' und 'args'. Erlaubte "
            "actions: open_app (args: name — eine Anwendung/ein Programm "
            "starten, z.B. Chrome, Notepad, Obsidian), switch_window (args: "
            "title — ein bereits offenes Fenster in den Vordergrund holen), "
            "copy_file (args: src, dst), move_file (args: src, dst), "
            "clipboard_set (args: text), open_browser (args: url — NUR wenn der "
            "Nutzer ausdrücklich Trinitys EIGENEN Automatisierungs-Browser verlangt, "
            "z.B. \"in deinem Browser\"), open_url (args: "
            "url — die URL im GEWÖHNLICHEN Standard-Browser des Nutzers, auch bei "
            "\"in meinem Browser\" oder \"im Browser\" "
            "öffnen; immer eine vollständige Adresse mit Domain, z.B. "
            "\"Mach YouTube auf\" -> https://www.youtube.com, nie nur den "
            "Namen der Seite), open_file (args: path — eine Datei oder einen Ordner "
            "öffnen), close_app (args: name — eine laufende Anwendung "
            "ordentlich schließen, z.B. Chrome, Notepad, Spotify; \"Browser\" "
            "meint den gerade genutzten Browser). Passt der Befehl zu keiner Aktion, gib "
            "{\"action\": \"unknown\"} zurück."
        )
        # A4 (2026-09-26, echt gemessen): task_type "default" wie DecisionEngine.structured, nicht
        # "code" — qwen2.5-coder (nur bei freiem VRAM gewählt) lieferte für „Schließe Speichertest“
        # 2/25 "unknown", qwen2.5:14b 25/25 richtig — und ein Befehl verdrängt so nie das geladene Hauptmodell.
        # Jev (2026-09-25): WindowsCommand statt rohem dict, lokal mit JSON-
        # Schema-Ausgabe — das Modell kann dann nur noch gültige Aktionen liefern.
        result = self.router.ask(
            parse_prompt, [{"role": "user", "content": text}], task_type="default",
            response_format=WindowsCommand.llm_json_schema(),
        )
        raw = result["text"].strip()
        command = parse_decision(WindowsCommand, raw)
        if command is None:
            logger.warning("Windows-Befehl konnte nicht geparst werden: %r", raw)
            return "Den Befehl habe ich nicht verstanden."

        if command.action not in WINDOWS_ACTIONS:
            logger.info("Windows-Befehl ohne passende Aktion (Quelle %s): %r -> %r", result.get("source"), text, raw)
            return "Diesen Windows-Befehl kann ich noch nicht ausführen."

        action = command.action
        if action == "open_browser" and not any(word in text.lower() for word in _OWN_BROWSER_WORDS):
            # Testplan 2026-09-27 (echt): „Mach YouTube in meinem Browser auf“ öffnete den Playwright-
            # Testbrowser („Chrome for Testing“, ohne deine Anmeldungen) statt deines Browsers.
            logger.info("open_browser ohne Bitte um Trinitys eigenen Browser -> Standard-Browser: %r", text)
            action = "open_url"
        args = dict(command.args)
        # 2026-10-23: nur Programme und Seiten, die der Satz nennt (siehe app_named_in)
        if action in ("open_app", "close_app"):
            name = str(args.get("name") or "").strip()
            if name and not app_named_in(text, name, self._app_aliases(name)):
                logger.info("Windows-Befehl: Programm %r steht nicht im Satz — nicht ausgeführt: %r", name, text)
                return "Diesen Windows-Befehl kann ich noch nicht ausführen."
        elif action in ("open_url", "open_browser"):
            url = str(args.get("url") or "").strip()
            if url and not url_named_in(text, url):
                if any(_names(_fold(text), word) for word in BROWSER_NAMES):
                    logger.info("Windows-Befehl: Seite %r erfunden, der Satz will nur den Browser: %r", url, text)
                    return self._execute_windows_action("open_app", {"name": "Browser"})
                logger.info("Windows-Befehl: Seite %r steht nicht im Satz — nicht ausgeführt: %r", url, text)
                return "Diesen Windows-Befehl kann ich noch nicht ausführen."
        elif action in ("open_file", "copy_file", "move_file"):
            # Live-Test 2026-10-27 (echt): „Wie öffne ich eine PDF-Datei am besten?“ -> open_file "pfad_zur_pdf_datei"
            # — wie bei Programmen und Seiten gilt eine Datei nur, wenn der Satz sie nennt
            paths = [str(args.get(key) or "").strip() for key in ("path", "src", "dst") if str(args.get(key) or "").strip()]
            if not paths or not all(path_named_in(text, path) for path in paths):
                logger.info("Windows-Befehl: Datei/Ordner %r steht nicht im Satz — nicht ausgeführt: %r", paths, text)
                return "Diesen Windows-Befehl kann ich noch nicht ausführen."
        elif action == "clipboard_set" and _fold(args.get("text")).strip(" .!?") == _fold(text).strip(" .!?"):
            # Tagestest 2026-10-28 (echt, j04): der ganze Satz des Nutzers als Inhalt — er hat nichts zum Kopieren genannt
            logger.info("Windows-Befehl: Zwischenablage mit dem eigenen Satz — nicht ausgeführt: %r", text)
            return WINDOWS_NO_TARGET
        return self._execute_windows_action(action, args)

    def _app_aliases(self, name: str) -> list[str]:
        """Andere Namen desselben Programms — aus ControlService (mit config/apps.json), sonst aus KNOWN_APPS."""
        lookup = getattr(self.control_service, "app_aliases", None)
        try:
            aliases = lookup(name) if callable(lookup) else known_app_aliases(name)
            return [alias for alias in aliases if isinstance(alias, str)]
        except Exception:  # noqa: BLE001 — Regel 4: dann zählt nur der Name selbst
            return []

    def _execute_windows_action(self, action: str, args: dict) -> str:
        agent = self.windows_agent
        # Zieldatei 8.4: open_app/switch_window/open_file/open_url laufen
        # jetzt über ControlService (App-Start via config/apps.json,
        # Standard-Browser statt Trinitys Playwright-Automatisierungs-
        # Browser) — copy/move/clipboard/open_browser bleiben direkt bei
        # WindowsAgentService (keine zweite pygetwindow-/Datei-Logik
        # pflegen, siehe control_service.py Moduldoc). control_service ist
        # optional (Default None, siehe __init__) — ohne ihn (z.B. ältere
        # Tests) fallen open_app/switch_window auf windows_agent direkt
        # zurück, open_file/open_url melden sauber "nicht verfügbar" statt
        # zu crashen.
        control = self.control_service
        try:
            if action == "open_app":
                name = args.get("name", "")
                ok = control.start_app(name) if control else agent.open_app(name)
                if not ok and str(name or "").strip().lower() in BROWSER_NAMES:
                    return user_messages.BROWSER_NOT_FOUND  # Beta 3.5: sagen, WAS zu tun ist
                return f"{name or 'Die App'} geöffnet." if ok else f"Konnte {name or 'die App'} nicht öffnen."
            if action == "close_app":
                # Beta 3.4: nie eine Bestätigung ohne Wirkung — das Ergebnis kommt von ControlService,
                # und ohne ControlService gibt es ehrlich keine Antwort außer "kann ich nicht".
                name = str(args.get("name") or "")  # das Modell liefert gelegentlich null/Zahlen
                if not control or not hasattr(control, "close_app"):
                    return user_messages.CLOSE_APP_UNAVAILABLE
                return user_messages.close_app_result(control.close_app(name), name)
            if action == "switch_window":
                title = args.get("title", "")
                ok = control.focus_window(title) if control else agent.switch_to_window(title)
                return "Gewechselt." if ok else "Dieses Fenster finde ich gerade nicht."
            if action == "copy_file":
                ok = agent.copy_file(args.get("src", ""), args.get("dst", ""))
                return "Kopiert." if ok else "Kopieren hat nicht geklappt."
            if action == "move_file":
                ok = agent.move_file(args.get("src", ""), args.get("dst", ""))
                return "Verschoben." if ok else "Verschieben hat nicht geklappt."
            if action == "clipboard_set":
                ok = agent.set_clipboard(args.get("text", ""))
                return "In die Zwischenablage kopiert." if ok else "Zwischenablage hat nicht funktioniert."
            if action == "open_browser":
                ok = agent.open_browser(args.get("url", ""))
                return "Browser geöffnet." if ok else "Browser konnte ich nicht öffnen."
            if action == "open_url":
                if not control:
                    return "Das kann ich gerade nicht öffnen."
                ok = control.open_browser(args.get("url", ""))
                return "Im Standard-Browser geöffnet." if ok else "Konnte die Seite nicht öffnen."
            if action == "open_file":
                if not control:
                    return "Das kann ich gerade nicht öffnen."
                ok = control.open_file(args.get("path", ""))
                return "Geöffnet." if ok else "Konnte das nicht öffnen — existiert der Pfad?"
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
            logger.error("Windows-Aktion '%s' fehlgeschlagen: %s", action, exc)
            return "Dabei ist etwas schiefgegangen."
        return "Diesen Windows-Befehl kann ich noch nicht ausführen."

    # ------------------------------------------------------------------
    def handle_email(self, text: str) -> str:  # noqa: ARG002
        return "E-Mail-Funktionen sind noch nicht eingerichtet — es fehlt der Gmail-Zugang."

    def handle_briefing(self, text: str) -> str:  # noqa: ARG002
        """Tages-Briefing ohne Gmail (Nutzer-Entscheidung 2026-10-29: „echtes Briefing ohne Gmail“): Begrüßung
        mit Datum, das Wetter am eingestellten Ort (weather.location), aktive Ziele mit dem nächsten Schritt, und
        wie bisher der Wochen-Kosten-Bericht (token_log.weekly_report(), Zieldatei 9.4.16). E-Mails kommen erst mit
        dem Gmail-Zugang. Jeder Teil einzeln abgesichert — fehlt einer, bleibt er weg (Regel 4)."""
        from backend.services import token_log

        english = self.turn_language == language.ENGLISH
        now = datetime.now()
        if english:
            greeting = "Good morning" if now.hour < 11 else "Good afternoon" if now.hour < 18 else "Good evening"
            parts = [f"{greeting}! Today is {_WEEKDAYS_EN[now.weekday()]}, {now:%Y-%m-%d}."]
        else:
            greeting = "Guten Morgen" if now.hour < 11 else "Guten Tag" if now.hour < 18 else "Guten Abend"
            parts = [f"{greeting}! Heute ist {_WEEKDAYS_DE[now.weekday()]}, der {now:%d.%m.%Y}."]
        weather = self.weather_service
        if weather is not None and getattr(weather, "enabled", False) and getattr(weather, "location", ""):
            try:
                forecast = weather.answer("heute", english=english)
                if forecast:
                    parts.append(forecast)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Briefing: Wetter fehlgeschlagen: %s", exc)
        parts.append(self._briefing_goals(english))
        try:
            parts.append(token_log.weekly_report()["message"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Wochenbericht für das Briefing fehlgeschlagen: %s", exc)
        parts.append("E-mails will follow once Gmail is connected." if english
                     else "E-Mails kommen dazu, sobald der Gmail-Zugang eingerichtet ist.")
        return " ".join(part for part in parts if part)

    def _briefing_goals(self, english: bool) -> str:
        agent = self.goal_agent
        if agent is None or not getattr(agent, "enabled", False):
            return ""
        try:
            goals = [g for g in agent.list_goals(include_closed=False) if g.get("status") == "active"]
        except Exception as exc:  # noqa: BLE001
            logger.warning("Briefing: Ziele nicht lesbar: %s", exc)
            return ""
        if not goals:
            return ""
        items = []
        for goal in goals[:3]:
            open_steps = [m.get("title") or m.get("text") or "" for m in goal.get("milestones", []) if not m.get("done")]
            step = str(open_steps[0]).strip() if open_steps and open_steps[0] else ""
            title = str(goal.get("title") or goal.get("topic") or "").strip()
            if title:
                items.append(f"{title} (next: {step})" if english and step else
                             f"{title} (als Nächstes: {step})" if step else title)
        if not items:
            return ""
        return ("Your goals: " if english else "Deine Ziele: ") + "; ".join(items) + "."

    # ------------------------------------------------------------------
    # Wetter (2026-10-29, Nutzer-Entscheidung: Open-Meteo, ohne Schlüssel)
    # ------------------------------------------------------------------
    def handle_weather(self, text: str) -> str:
        from backend.services.weather_service import weather_problem

        english = self.turn_language == language.ENGLISH
        service = self.weather_service
        if service is None:
            return weather_problem("off", english)
        try:
            reply = service.answer(text, english=english)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Wetter fehlgeschlagen: %s", exc)
            reply = None
        return reply or weather_problem(getattr(service, "last_error", None), english)

    _STAGE_PARSE_PROMPT = (
        "Du bist ein Befehls-Parser für eine Projektion auf einen zweiten "
        "Bildschirm (\"Bildschirm 2\"/\"Ambient Display\"). Analysiere den "
        "folgenden Nutzer-Befehl und gib AUSSCHLIESSLICH ein einzeiliges "
        "JSON-Objekt zurück (keine Erklärung, kein Markdown, keine "
        "Code-Fences) mit den Feldern 'action', 'kind', 'src', 'title'. "
        "'action' ist 'show' oder 'clear' (z.B. bei \"räum Bildschirm 2 auf\", "
        "\"mach den Bildschirm leer\"). 'kind' (nur bei action='show') ist "
        "'url', 'note' oder 'unknown'. 'src' ist bei 'url' die vollständige "
        "URL (ergänze https:// falls nötig), bei 'note' der Name/Pfad einer "
        "Vault-Notiz. 'title' ist eine kurze Beschreibung. Beispiel: "
        "'zeig mir wikipedia.org auf bildschirm 2' -> "
        "{\"action\":\"show\",\"kind\":\"url\",\"src\":\"https://wikipedia.org\","
        "\"title\":\"Wikipedia\"}. Passt nichts, gib "
        "{\"action\":\"show\",\"kind\":\"unknown\"} zurück."
    )

    def handle_stage(self, text: str) -> dict:
        """
        Langzeit-Ziel Ambient Display, Modus "stage" (CLAUDE.md: "Inhalte
        auf Bildschirm 2 via WS-Typ stage: Bilder, URLs, Videos,
        Vault-Notes"). Bild-Projektion läuft NICHT über diesen Intent,
        sondern automatisch als Nebeneffekt von handle_image_gen() (ein
        generiertes Bild geht direkt als stage-Broadcast raus, siehe
        TrinityCore.process_turn()) — hier geht es um explizit vom Nutzer
        benannte URLs/Vault-Notizen. Gleicher LLM-JSON-Parse wie
        handle_windows() (natürliche Sprache ist zu variabel für feste
        Keywords), Ergebnis geht als 'stage'-Feld durch
        _handle_orchestrated_intent() an TrinityCore, die daraus den
        `type:'stage'`-Broadcast baut (Orchestrator kennt kein Electron/
        WebSocket, siehe Moduldocstring).

        Kein Absturz bei irgendeinem Fehlschlag (Regel 4/10) — klare Ansage
        statt stillem Nichtstun oder Exception."""
        result = self.router.ask(
            self._STAGE_PARSE_PROMPT, [{"role": "user", "content": text}], task_type="default",
            response_format=StageCommand.llm_json_schema(),
        )
        raw = result["text"].strip()
        command = parse_decision(StageCommand, raw)
        if command is None:
            logger.warning("Stage-Befehl konnte nicht geparst werden: %r", raw)
            return {"chat": "Das habe ich nicht verstanden.", "speech": "Das habe ich nicht verstanden.", "stage": None}

        if command.action == "clear":
            return {
                "chat": "Bildschirm 2 wird geleert.", "speech": "Bildschirm 2 ist jetzt leer.",
                "stage": {"action": "clear"},
            }

        src = command.src.strip()
        title = (command.title or src).strip()

        if command.kind == "url" and src:
            return {
                "chat": f"Zeige {src} auf Bildschirm 2.", "speech": "Zeig ich dir auf dem zweiten Bildschirm.",
                "stage": {"action": "show", "kind": "url", "src": src, "title": title},
            }
        if command.kind == "note" and src:
            note_text = self._read_vault_note(src)
            if note_text is None:
                msg = f'Die Notiz "{src}" finde ich im Vault nicht.'
                return {"chat": msg, "speech": msg, "stage": None}
            return {
                "chat": f"Zeige die Notiz \"{title}\" auf Bildschirm 2.",
                "speech": "Zeig ich dir auf dem zweiten Bildschirm.",
                "stage": {"action": "show", "kind": "note", "text": note_text, "title": title},
            }

        msg = "Das kann ich noch nicht auf Bildschirm 2 zeigen — sag mir eine URL oder eine Vault-Notiz."
        return {"chat": msg, "speech": msg, "stage": None}

    def _read_vault_note(self, name: str, max_chars: int = 4000) -> str | None:
        """Sucht `name` (Pfad relativ zum Vault ODER bloßer Dateiname) im
        Obsidian-Vault. `None` wenn kein Vault konfiguriert ist oder nichts
        gefunden wurde (Regel 4/10) — nie eine Exception."""
        vault_path = getattr(self.memory, "vault_path", None)
        if vault_path is None:
            return None
        try:
            candidate = vault_path / name
            if not candidate.is_file():
                candidate = vault_path / f"{name}.md"
            if not candidate.is_file():
                matches = list(vault_path.rglob(f"{name}.md")) or list(vault_path.rglob(f"*{name}*.md"))
                candidate = matches[0] if matches else None
            if candidate is None or not candidate.is_file():
                return None
            return candidate.read_text(encoding="utf-8", errors="replace")[:max_chars]
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
            logger.warning("Vault-Notiz '%s' konnte nicht gelesen werden: %s", name, exc)
            return None
