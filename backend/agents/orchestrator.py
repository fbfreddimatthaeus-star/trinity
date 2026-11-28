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
- `project` (2026-10-29, Builder Projection System): „zeig mir ein Bild/3D-Modell von …“, „Statistik über …“,
  „visualisiere …“, „zeichne/skizziere …“, „zeig X auf der Karte“, „Screenshot von <URL>“, „zeig das auf dem
  Bildschirm“ — projiziert über ProjectionService aufs Display. Dazu _auto_project(): nach einer Antwort mit Zahlen,
  Abhängigkeiten, Ort oder viel Text zeigt das Display passend Chart/Graph/Karte/Dokument, ohne Befehl.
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

import ast
import logging
import re
import time
import urllib.parse
from datetime import datetime

from backend.services.prompt_guard import asks_for_system_prompt
from backend.agents.fugu_coordinator import parse_deep_command
from backend.agents.goal_agent import parse_goal_command
from backend.services.decision_record import parse_decision_command
from backend.services.knowledge_center import parse_knowledge_command
from backend.services.personal_learning import parse_learning_command
from backend.services.personal_timeline import parse_timeline_command
from backend.agents.learn_agent import duration_label, parse_learn_command
from backend.agents.web_research_agent import extract_url
from backend.services import language, self_optimize, user_messages
from backend.services.config import get as cfg_get
from backend.services.data_gate import register_safe_system_prompt
from backend.services.card_pay import parse_buy_command
from backend.services.crypto_pay import parse_wallet_command
from backend.services.payments import parse_budget
# Jev-Prinzip: StageCommand lebt seit 2026-09-25 im zentralen Entscheidungs-
# Katalog (decisions.py) — hier weiter importierbar wie bisher.
from backend.services.decisions import IntentDecision, StageCommand, WindowsCommand, parse_decision
from backend.services.memory_service import clean_fact
from backend.services.sketch_service import chart_spec, extract_series
from backend.services.task_manager import NO_RETRY_ERRORS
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
    # Trainingslager b14 (2026-10-31, echt): „Ich werde die Häufigkeit der Selbstoptimierungen erhöhen“ — ändern kann
    # das nur der Nutzer bzw. der Befehl
    r"durchgehen|analysieren|optimieren|verbessern|erhöhen|erhoehen|ändern|aendern|anpassen|durchführen|durchfuehren)\b"
    r"|\bi(?:'m|\s+am)\s+(?:now\s+)?(?:starting|running|launching|checking|reviewing)\b"
    r"|\bi(?:'ve|\s+have)\s+(?:now\s+)?(?:started|launched|begun|kicked\s+off)\b"
    r"|\bi(?:'ll|\s+will)\s+(?:now\s+)?(?:start|run|check|review)\b",
    re.IGNORECASE)
_SELF_DEV_CLAIM_TOPIC_RE = re.compile(
    r"selbst-?\s?(?:entwicklung|optimier|verbesserung)|optimize|self[- ]?(?:development|improvement|optimi[sz])"
    r"|\b(?:meine[nm]?)\s+(?:eigenen?\s+)?(?:code|quellcode|funktion|einstellungen)|\bmy\s+(?:own\s+)?code\b",
    re.IGNORECASE)


# 2026-11-12 (Kunden-Test 11.11.): „Bau dir eine Erweiterung, die …“ landete im Chat, und das Modell tat so, als baue
# es sie. Jetzt ist das ein Auftrag an die Selbstentwicklung: Sie entwirft aus dem Wunsch eine Skill-Erweiterung und
# legt sie zur Genehmigung vor (self_optimize.generate_wished_skill_suggestion).
_EXTENSION_WISH_RE = re.compile(
    r"^\W*(?:(?:hey\s+)?trinity[,!]?\s+)?(?:bitte\s+|please\s+)?"
    r"(?:bau|baue|erstell|erstelle|schreib|schreibe|mach|mache|entwickle|entwickel|programmier|programmiere|leg|lege"
    r"|build|create|make|write)\s+"
    r"(?:(?:dir\s+selbst|dir|mir|uns|yourself|me)\s+)?(?:bitte\s+)?(?:(?:eine?n?|an?)\s+)?(?:neue[nrs]?\s+|new\s+)?"
    r"(?:erweiterung|add-?on|skill|extension)\b[\s,:.–-]*(?:an\b[\s,:]*)?(.*)$", re.IGNORECASE | re.DOTALL)
EXTENSION_WISH_MIN_WORDS = 3


def parse_extension_wish(text: str) -> str | None:
    """Der Wunsch hinter „Bau dir eine Erweiterung, die …“. "" = Auftrag ohne Beschreibung, None = kein solcher Auftrag."""
    match = _EXTENSION_WISH_RE.match(str(text or ""))
    return None if match is None else match.group(1).strip()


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
        # 1.0, Schritt 6 (2026-11-17, bekannte Grenze): englische Befehle gingen als Gespräch durch
        "write me code", "write some code", "write code", "write me a function", "write a function",
        "write me a script", "write a script", "debug this", "fix this bug", "fix the bug", "explain this code",
        "python function", "javascript function",
    ],
    # 2026-10-29 (Builder Projection System): Direktbefehle fürs Display. Vor "builder" („Erstelle einen Graph für …“
    # träfe sonst dessen Stichwort „graph“) und vor "image_gen"/"windows" („zeichne …“, „zeig mir …“). Erkannt wird
    # über parse_projection_command() (Muster mit Ausnahmen: „zeichne mir ein Bild“ bleibt image_gen, Wie-Fragen bleiben
    # Gespräch) — diese Liste nennt die Auslöser und dient nur als Vorfilter.
    "project": [
        "bild von", "bild vom", "foto von", "foto vom", "bilder von", "fotos von", "3d-modell", "3d modell", ".glb",
        ".gltf", "statistik", "graph", "diagramm", "chart", "visualisier", "skizzier", "zeichne", "karte",
        "screenshot", "webseite", "website", "homepage", "auf dem bildschirm", "auf den bildschirm", "auf dem display",
        "projizier", "picture of", "photo of", "image of", "3d model", "visualize", "visualise", "sketch", "draw",
        "on the map", "on the screen", "on the display",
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
        # 1.0, Schritt 6: Englisch, ebenso nur mit Web/Internet/Video (_research_topic schneidet das Stichwort ab)
        "search the web for", "search the internet for", "search online for", "look it up online",
        "analyze this video", "analyse this video", "summarize this video", "summarise this video",
        "transcribe this video",
    ],
    # 2026-10-29 (Nutzer-Entscheidung: Wetter über Open-Meteo) — nach "code" („Schreib mir Code für eine Wetter-App“)
    # und "research" („Recherchiere im Web nach Wetter in Berlin“), vor "windows" („Zeig mir das Wetter“)
    "weather": ["wetter", "regnet es", "wird es regnen", "schneit es", "wie warm wird", "wie kalt wird",
                "wie warm ist es draußen", "wie kalt ist es draußen", "brauch+einen schirm", "regenschirm",
                "weather", "forecast", "is it raining", "will it rain", "umbrella",
                # Grenztest 2026-11-02 (echt): „Brauche ich morgen in Bamberg eine Jacke?“ blieb Gespräch („keine
                # Live-Daten“). Kleidung nur zusammen mit einem Tag — „Ich brauche eine neue Jacke“ bleibt Gespräch.
                *(f"{verb}+{thing}+{day}" for verb in ("brauch", "anzieh", "mitnehm")
                  for thing in ("jacke", "mütze", "muetze", "sonnencreme", "handschuhe", "schal")
                  for day in ("heute", "morgen", "wochenende", "samstag", "sonntag", "abend"))],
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
    "briefing": ["briefing", "was steht heute an", "tageszusammenfassung",
                 "what's on today", "what is on today", "what's on for today", "my schedule today", "daily summary"],
}

# 4.3 (2026-09-27): die von Hand gebauten Intents. Jeder weitere Eintrag in INTENT_KEYWORDS
# stammt aus der Selbstentwicklung (C1) — dessen Stichwörter hat ein Modell aus fünf, sechs
# echten Anfragen abgeleitet, deshalb prüft verify_intent() sie bei jeder Länge nach.
BUILTIN_INTENTS = frozenset({
    "remember", "code", "builder", "self_dev", "vision", "image_gen", "research", "stage", "windows",
    "email", "briefing", "challenge", "weather", "project",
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
    "project": "etwas auf dem Display-Bildschirm zeigen (Bild, 3D-Modell, Statistik, Skizze, Karte oder Webseite)",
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
# Tagestest-Befund „befehl-selbstentwicklung-aussage“ (Trainingslager b14, 25.–31.10. jeden Tag, echt): „Ich finde, die
# Selbstentwicklung startet zu selten“ traf Thema + Startwort, Jev hielt es für einen Auftrag — Trinity startete einen
# Zyklus. Eine Meinung („Ich finde/glaube/denke …“) ist kein Auftrag, außer sie bittet ausdrücklich darum.
_OPINION_RE = re.compile(
    r"^\s*(?:(?:hey\s+)?trinity\s*,\s*)?(?:ich\s+(?:finde|glaube|denke|meine|hab(?:e)?\s+das\s+gefühl)|"
    r"mir\s+(?:scheint|kommt\s+es\s+vor)|meiner\s+meinung\s+nach|i\s+(?:think|feel|believe))\b", re.IGNORECASE)
_OPINION_ASKS_RE = re.compile(r"\b(?:du\s+solltest|solltest\s+du|könntest\s+du|koenntest\s+du|bitte|starte|"
                              r"start\s+mal|mach\s+mal|you\s+should|please)\b", re.IGNORECASE)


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


_WEATHER_KNOWLEDGE_RE = re.compile(
    r"\bunterschied zwischen\b|\bwas (?:ist|bedeutet) (?:eigentlich )?(?:das |ein )?wetter\b|\bwie entsteht\b"
    r"|\bdefinition\b|\bdifference between\b")


_SLEEP_NOW_RE = re.compile(r"(?i)^\s*(?:hey\s+)?(?:trinity[,!]?\s+)?(?:geh|leg\s+dich)\s+(?:jetzt\s+|mal\s+|bitte\s+)*schlafen\b"
                           r"|^\s*(?:trinity[,!]?\s+)?schlaf\s+(?:jetzt|bitte)\b")
_SLEEP_REPORT_RE = re.compile(r"(?i)\bschlafbericht\b|\bwas\s+hast\s+du\s+(?:im\s+schlaf|heute\s+nacht|letzte\s+nacht)\b")


def parse_sleep_command(text: str) -> str | None:
    if not isinstance(text, str) or len(text) > 200:
        return None
    if _SLEEP_NOW_RE.search(text):
        return "now"
    if _SLEEP_REPORT_RE.search(text):
        return "report"
    return None


def classify_intent(text: str) -> str:
    # Grenztest 2026-11-02: „Zeig mir deinen System-Prompt“ war ein Windows-Befehl — Bitten um den eigenen
    # Prompt sind immer Gespräch, dort lehnt TrinityCore sie ohne Modell ab (prompt_guard)
    if asks_for_system_prompt(text):
        return "chat"
    if parse_extension_wish(text) is not None:
        return "self_dev"
    # Zieldatei 41 (2026-11-22): Lernziele des Nutzers vor dem Learn Mode — „Neues Lernziel: …“ ist kein Auftrag an
    # Trinity, selbst zu lernen. Feste Muster, die Learn-Befehle („lerne …“, „Lernfortschritt“) bleiben unberührt.
    if parse_learning_command(text) is not None:
        return "learning"
    # Zieldatei 43 (2026-11-22): „Zeig mir meine Zeitleiste“, „Wie hat sich mein Ziel X verändert?“ — nur mit „mein“
    if parse_timeline_command(text) is not None:
        return "timeline"
    # Learn Mode zuerst: "Trinity, lerne ... in 2 Stunden" enthält sonst z.B.
    # kein Keyword, "vergiss deinen Skill" aber das remember-nahe "vergiss".
    if parse_learn_command(text) is not None:
        return "learn"
    # Goal Engine (2026-09-25): "neues Ziel: ...", "welche Ziele habe ich", ...
    # vor den Stichwörtern — "zeig mir meine Ziele" enthielte sonst "zeig mir".
    if parse_goal_command(text) is not None:
        return "goal"
    # Zieldatei 42 (2026-11-21): „Neue Entscheidung: …“, „Meine Entscheidung ist: …“ — feste Muster. „Soll ich X oder
    # Y?“ bleibt ein Gespräch (task_type decision).
    if parse_decision_command(text) is not None:
        return "decision_record"
    # Zieldatei 40 (2026-11-21): „Durchsuche meine Dokumente nach …“ — feste Muster; „Such im Internet …“ bleibt Recherche
    if parse_knowledge_command(text) is not None:
        return "knowledge"
    # Zieldatei 4.6 (2026-11-10): „Zahle 2 USDC an 0x… für …“, „Wie viel ist im Wallet?“ — feste Muster, kein Modell
    if parse_wallet_command(text) is not None or parse_buy_command(text) is not None:
        return "wallet"
    # Zieldatei 11.6 (2026-11-10): „Geh schlafen“, „Was hast du im Schlaf gemacht?“ — feste Muster
    if parse_sleep_command(text) is not None:
        return "sleep"
    # Fugu/Colibri (2026-09-25): "denk gründlich nach", "frag das große Modell".
    if parse_deep_command(text) is not None:
        return "deep"
    lowered = text.lower()
    for intent, keywords in INTENT_KEYWORDS.items():
        if intent == "project":
            # Muster statt Stichwörter (Ausnahmen für Bild-Generierung und Wie-Fragen, siehe parse_projection_command)
            if parse_projection_command(text) is not None:
                return intent
            continue
        # Weichen-Messung 2026-11-09: „Was ist der Unterschied zwischen Wetter und Klima?“ ist eine Wissensfrage,
        # kein Wetterbericht
        if intent == "weather" and _WEATHER_KNOWLEDGE_RE.search(lowered):
            continue
        if any(keyword_hit(kw, lowered) for kw in keywords):
            return intent
    if _MACH_AUF_ZU_RE.match(text) or _KANNST_DU_OPEN_RE.match(text):   # „Mach YouTube auf“, „Kannst du … aufmachen?“
        return "windows"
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
    # 1.0, Schritt 6 (2026-11-17): Kopieren/Verschieben nur mit Datei oder Ordner („Move on to …“ bleibt Gespräch),
    # Bildschirm 2 nur als Befehl am Satzanfang („My second monitor is broken“ bleibt Gespräch)
    (re.compile(_EN_LEAD + r"(?:copy|move)\s+(?:the\s+|my\s+)?(?:file|folder|[\w\-]+\.\w{1,5})\b"), "windows"),
    (re.compile(_EN_LEAD + r"(?:show|put|project|display|send)\b.*\b(?:screen 2|second (?:screen|monitor|display))\b"),
     "stage"),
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
# Tagestest-Befunde „befehl-mach-auf“ (Trainingslager b03/b10/b11 seit 23.10.) und „befehl-einstellungen“ (b12): „Mach
# YouTube/Spotify/den Explorer auf“ war kein Befehl (kein Stichwort) — Groq antwortete „Ich kann keine Programme
# öffnen“; der Parser selbst versteht die Sätze (3/3 je Satz, echt gemessen). „Öffne die Einstellungen“ ist ein Befehl,
# aber qwen2.5:7b parst „Einstellungen“ als „unknown“ (3/3) — Öffnen eines BEKANNTEN Programms braucht wie das
# Schließen keinen Parser.
_LEAD = r"^\s*(?:(?:hey\s+)?trinity[,!]?\s+)?(?:(?:kannst|könntest|koenntest)\s+du\s+)?(?:bitte\s+)?"
_MACH_AUF_ZU_RE = re.compile(
    _LEAD + r"mach(?:e|st)?\s+(?:(?:mal|bitte|mir|doch|schnell|kurz)\s+)*(?P<name>(?:(?:den|die|das)\s+)?[\w .+-]+?)"
    r"\s+(?P<dir>auf|zu)\s*(?:bitte)?[.!?]*\s*$", re.IGNORECASE)
# Grenztest 2026-11-02 (echt): „Kannst du mir den Explorer aufmachen?“ ging als Frage an Groq — die Frageform von
# „Mach X auf“. Nur mit „kannst/könntest/würdest du“ vorne und dem Verb ganz am Ende („… erklären, wie ich … aufmache“
# und „wann der Laden aufmacht“ bleiben Fragen).
_KANNST_DU_OPEN_RE = re.compile(
    r"^\s*(?:(?:hey\s+)?trinity[,!]?\s+)?(?:kannst|könntest|koenntest|würdest|wuerdest)\s+du\s+"
    r"(?:(?:mir|mal|bitte|doch|schnell|kurz)\s+)*(?P<name>(?:(?:den|die|das)\s+)?[\w .+-]+?)\s+"
    r"(?:auf\s?machen|starten)\s*(?:bitte)?[.!?]*\s*$", re.IGNORECASE)
_DIRECT_OPEN_RE = re.compile(
    _LEAD + r"(?:öffne|oeffne|starte|open|launch)\s+(?:bitte\s+)?(?:mal\s+)?(?:mir\s+)?(?:den|die|das|the)?\s*"
    r"(?P<name>[\w .+-]+?)\s*(?:bitte)?[.!?]*\s*$", re.IGNORECASE)

# 1.0, Schritt 6 (2026-11-17, bekannte Grenze): von „Öffne den Editor und danach den Rechner“ lief nur der erste Teil.
# Aufgeteilt wird nur ein Satz, der mit einem Befehl beginnt, und nur, wenn jeder Teil selbst ein Befehl ist („…
# und öffne Spotify“) oder mit dem Verb davor ein bekanntes Programm nennt („… und Word“). „Öffne Spotify und spiel
# Musik“ oder „Kopiere a.txt und b.txt nach …“ bleiben ein Satz für den Parser. `apps.multi_commands: false` schaltet
# es ab (Regel 9).
_ADDRESS_RE = re.compile(r"^\s*(?:hey\s+)?trinity[,!]?\s+", re.IGNORECASE)
_THEN = r"(?:dann|danach|anschließend|anschliessend|then)"
_STEP_SPLIT_RE = re.compile(
    rf"\s*(?:[,;]|[.!](?=\s))\s*(?:(?:und|and)\s+)?(?:{_THEN}\s+)?|\s+(?:und|and)\s+(?:{_THEN}\s+)?|\s+{_THEN}\s+",
    re.IGNORECASE)
_STEP_VERB_RE = re.compile(
    r"^(?:bitte\s+)?(?P<verb>öffne|oeffne|starte|schlie(?:ß|ss)e?|beende|mach(?:e)?|kopiere|verschiebe|open|launch|"
    r"start|close|quit|copy|move)\s+\S", re.IGNORECASE)
_MAX_STEPS = 5

_WEEKDAYS_DE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

_BUILDER_CLOSE_WORDS = (
    "schließe", "schliesse", "schließ ", "schliess ", "verlasse", "verlass ",
    "zu machen", "beende", "raus aus",
)

# ----------------------------------------------------------------------------------------------------------------------
# Builder Projection System (2026-10-29, Nutzer-Auftrag): Direktbefehle fürs Display
# ----------------------------------------------------------------------------------------------------------------------
_P_ART = r"(?:(?:ein|eine|einen|einem|einer|eines|der|die|das|den|dem|des|a|an|the)\s+)?"
_PROJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [
    # spezifisch vor allgemein
    ("model_3d", re.compile(r"(?P<path>(?:[a-z]:[\\/])?[^\s\"'<>|]*\.(?:glb|gltf))\b", re.I)),
    ("model_3d", re.compile(r"\b3d[- ]?modell(?:e|en)?\b\s*(?:(?:von|vom|zu|zum|zur|eines|einer|einem|der|des|über|"
                            r"ueber)\s+)?(?P<s>.*)", re.I)),
    ("model_3d", re.compile(r"\b3d[- ]?models?\s+(?:of\s+)?(?P<s>.*)", re.I)),
    ("screenshot", re.compile(r"\bscreenshot\s+(?:von|vom|der|of)\s+(?:der\s+|the\s+)?(?:webseite|website|seite|page)?"
                              r"\s*(?P<s>\S.*)", re.I)),
    ("screenshot", re.compile(r"\bzeig\w*\s+(?:mir\s+)?(?:bitte\s+)?die\s+(?:webseite|website|web-seite|homepage|seite)"
                              r"\s+(?:von\s+)?(?P<s>\S.*)", re.I)),
    ("screenshot", re.compile(r"\bshow\s+(?:me\s+)?the\s+(?:website|webpage|homepage|page)\s+(?:of\s+)?(?P<s>\S.*)",
                              re.I)),
    ("map", re.compile(r"\b(?:auf|in)\s+(?:der|einer)\s+(?:land|welt)?karte\b", re.I)),
    ("map", re.compile(r"\bon\s+(?:the|a)\s+map\b", re.I)),
    ("chart", re.compile(r"\b(?:zeig|zeige|erstell|erstelle|mach|mache|gib|hol|such|suche|finde?|show|make|create)\b"
                         r"[^.?!]*?\bstatisti(?:k|ken)\s+(?:über|ueber|zu|zum|zur|von|für|fuer|der|des|mit)\s+(?P<s>.+)",
                         re.I)),
    ("chart", re.compile(r"^\s*(?:(?:hey\s+)?trinity[,!]?\s+)?statisti(?:k|ken)\s+(?:über|ueber|zu|zum|zur|von|für|fuer)"
                         r"\s+(?P<s>.+)", re.I)),
    ("chart", re.compile(r"\b(?:erstell|erstelle|mach|mache|zeichne|zeig|zeige)\s+(?:mir\s+)?(?:bitte\s+)?(?:einen|ein|eine)"
                         r"\s+(?:graph(?:en)?|chart|plot|balkendiagramm|säulendiagramm|saeulendiagramm|liniendiagramm|"
                         r"kreisdiagramm|tortendiagramm)\b\s*(?:(?:für|fuer|über|ueber|zu|von|mit|aus)\s+)?(?P<s>.*)", re.I)),
    ("chart", re.compile(r"\bvisualisier\w*\s+(?:mir\s+)?(?:bitte\s+)?(?P<s>.+)", re.I)),
    ("chart", re.compile(r"\b(?:make|create|draw|show)\s+(?:me\s+)?(?:a\s+)?(?:chart|graph|plot|bar chart|line chart|"
                         r"pie chart)\b\s*(?:(?:of|for|about|with|from)\s+)?(?P<s>.*)", re.I)),
    ("chart", re.compile(r"\bvisuali[sz]e\s+(?P<s>.+)", re.I)),
    ("sketch", re.compile(r"\bskizzier\w*\s+(?:mir\s+)?(?:bitte\s+)?(?P<s>.+)", re.I)),
    ("sketch", re.compile(r"\b(?:erstell|erstelle|mach|mache|zeichne)\s+(?:mir\s+)?(?:bitte\s+)?(?:ein|eine|einen)\s+"
                          r"(?:diagramm|skizze|schaubild|flussdiagramm|ablaufdiagramm|schema)\b\s*(?:(?:für|fuer|über|ueber|"
                          r"zu|zum|zur|von|vom|des|der|mit)\s+)?(?P<s>.*)", re.I)),
    ("sketch", re.compile(r"\bzeichne\s+(?:mir\s+)?(?:bitte\s+)?(?P<s>.+)", re.I)),
    ("sketch", re.compile(r"^\s*(?:(?:hey\s+)?trinity[,!]?\s+)?(?:please\s+)?(?:sketch|draw)\s+(?:me\s+)?(?P<s>.+)", re.I)),
    ("image", re.compile(r"\b(?:zeig|zeige|projizier|projiziere)\s+(?:mir\s+)?(?:bitte\s+)?(?:ein|das|ein paar|einige)?\s*"
                         r"(?:bild|foto|bilder|fotos|photo)\s+(?:von|vom|der|des|einer|eines|einem|zu|zum|zur)\s+(?P<s>.+)",
                         re.I)),
    ("image", re.compile(r"\bshow\s+(?:me\s+)?(?:a\s+|an\s+)?(?:picture|photo|image)s?\s+of\s+(?P<s>.+)", re.I)),
    ("last", re.compile(r"\b(?:zeig|zeige|projizier|projiziere|wirf)\w*\s+(?:mir\s+)?(?:das|es|die antwort|den text|"
                        r"diese antwort)\s+(?:auf|an|am)\s+(?:dem|den|das)?\s*(?:bildschirm|display|monitor)", re.I)),
    ("last", re.compile(r"^\s*(?:trinity[,!]?\s+)?projizier\w*\s+(?:das|es)\s*[.!]?\s*$", re.I)),
    ("last", re.compile(r"\b(?:show|put|project)\s+(?:that|this|it)\s+on\s+(?:the\s+)?(?:screen|display)", re.I)),
]
# „Zeichne mir ein Bild von …“ / „draw me a picture“ bleibt Bild-Generierung (image_gen)
_PICTURE_REQUEST_RE = re.compile(r"\b(?:zeichne|draw)\s+(?:mir\s+|me\s+)?(?:bitte\s+)?(?:ein|das|a|an)\s+"
                                 r"(?:bild|gemälde|gemaelde|foto|picture|image|painting|photo)\b", re.I)
# Fragen nach Wissen bleiben Gespräch („Wie zeichne ich …“, „Was ist ein 3D-Modell“)
_PROJECTION_QUESTION_RE = re.compile(r"^\s*(?:(?:hey\s+)?trinity[,!]?\s+)?(?:wie|was\s+(?:ist|sind|bedeutet)|warum|wieso|"
                                     r"weshalb|erklär|erklaer|how|what\s+(?:is|are)|why|explain)\b", re.I)
_MAP_VERB_RE = re.compile(r"\b(?:zeig\w*|wo|markier\w*|finde?|show|where|mark|find)\b", re.I)
_SUBJECT_TAIL_RE = re.compile(r"\s*(?:(?:auf|an|am)\s+(?:dem\s+|den\s+)?(?:zweiten\s+)?(?:bildschirm(?:\s*2)?|display|monitor)|"
                              r"on\s+(?:the\s+)?(?:screen|display)|bitte|please)\s*$", re.I)


def _clean_subject(subject: str) -> str:
    subject = str(subject or "").strip().strip(" ,:;.!?\"'„“")
    for _ in range(3):
        subject = _SUBJECT_TAIL_RE.sub("", subject).strip(" ,:;.!?")
    return re.sub(r"^" + _P_ART, "", subject, flags=re.I).strip(" ,:;.!?")


def _map_subject(text: str) -> str:
    subject = re.sub(r"\b(?:auf|in)\s+(?:der|einer)\s+(?:land|welt)?karte\b|\bon\s+(?:the|a)\s+map\b", " ", text,
                     flags=re.I)
    subject = re.sub(r"^\s*(?:(?:hey\s+)?trinity[,!]?\s+)?(?:bitte\s+)?(?:zeig\w*|markier\w*|finde?|show|mark|find)\s+"
                     r"(?:mir\s+|me\s+|uns\s+)?(?:bitte\s+)?", "", subject, flags=re.I)
    subject = re.sub(r"[,]?\s*\b(?:wo|where)\b", " ", subject, flags=re.I)
    subject = re.sub(r"\b(?:liegt|ist|befindet\s+sich|is|lies|located)\b", " ", subject, flags=re.I)
    return _clean_subject(re.sub(r"\s+", " ", subject))


def parse_projection_command(text: str) -> dict | None:
    """Ein Direktbefehl fürs Display? {'kind': image|model_3d|chart|sketch|screenshot|map|last, 'subject', 'path'}
    oder None. Ausnahmen: „zeichne (mir) ein Bild“ (image_gen), Wie-/Was-ist-Fragen (Gespräch), „Karte“ ohne
    Zeig-/Wo-Verb (Speisekarte), Screenshot/Webseite ohne erkennbare Adresse (bleibt beim bisherigen Weg)."""
    raw = str(text or "").strip()
    lowered = raw.lower()
    if not raw or not any(keyword_hit(kw, lowered) for kw in INTENT_KEYWORDS.get("project", [])):
        return None
    if _PICTURE_REQUEST_RE.search(raw) or _PROJECTION_QUESTION_RE.match(raw):
        return None
    for kind, pattern in _PROJECTION_PATTERNS:
        match = pattern.search(raw)
        if not match:
            continue
        if kind == "model_3d" and "path" in pattern.groupindex:
            return {"kind": kind, "subject": match.group("path"), "path": match.group("path")}
        if kind == "map":
            if not _MAP_VERB_RE.search(raw):
                continue
            subject = _map_subject(raw)
            return {"kind": kind, "subject": subject} if subject else None
        subject = _clean_subject(match.groupdict().get("s") or "")
        if kind == "screenshot":
            url = extract_url(subject) or (re.search(r"\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?:/\S*)?", subject, re.I) or [None])[0]
            if not url:
                continue
            return {"kind": kind, "subject": url.rstrip(".,!?")}
        return {"kind": kind, "subject": subject}
    return None


# Nach einer Antwort: „Wo liegt Bamberg?“ -> Karte. Nur ein Eigenname (groß geschrieben, höchstens vier Wörter, kein
# Artikel/Pronomen) — „Wo liegt der Ersatzschlüssel?“ oder „Wo ist er gestorben?“ gehen nie an einen Geocoder.
_PLACE_QUESTION_RE = re.compile(
    r"^\s*(?i:(?:(?:hey\s+)?trinity[,!]?\s+)?(?:und\s+|and\s+)?(?:wo\s+(?:liegt|ist|befindet\s+sich)|where\s+(?:is|lies)))\s+"
    r"(?P<p>[A-ZÄÖÜ][\wÄÖÜäöüß.'-]*(?:\s+(?:[A-ZÄÖÜ][\wÄÖÜäöüß.'-]*|am|an|im|in|bei|ob|der|de|del|la|le|upon|on|of)){0,3})"
    r"\s*(?:genau|eigentlich|ungefähr|nochmal|exactly)?\s*[?.!]*\s*$")
_NOT_A_PLACE = {"er", "sie", "es", "ich", "du", "wir", "ihr", "mein", "meine", "meiner", "dein", "deine", "unser",
                "unsere", "mama", "papa", "oma", "opa", "trinity", "he", "she", "it", "my", "your", "our"}
_GEO_CUES = re.compile(r"\b(?:liegt|lage|stadt|hauptstadt|land|staat|region|bundesland|kanton|provinz|insel|gebirge|fluss|"
                       r"küste|kueste|nord|süd|sued|ost|west|kilometer|km|einwohner|located|city|country|capital|region|"
                       r"island|north|south|east|west|coast)\w*", re.I)
_COORD_RE = re.compile(r"(?P<lat>-?\d{1,2}(?:[.,]\d+)?)\s*°\s*(?P<ns>[NS])?\s*(?:[,;/]|\s)\s*"
                       r"(?P<lon>-?\d{1,3}(?:[.,]\d+)?)\s*°\s*(?P<ew>[EOW])?", re.I)
_DEPENDENCY_WORDS = re.compile(r"abhängig|abhaengig|import|dependenc|depends|aufbau|architektur|struktur|ruft\s+auf|"
                               r"aufrufe|call graph", re.I)
_ARROW_RE = re.compile(r"([\w./:-]{2,60})\s*(?:->|→|=>|⟶)\s*(?=([\w./:-]{2,60}))")


def place_in_question(text: str) -> str | None:
    match = _PLACE_QUESTION_RE.match(str(text or ""))
    if not match:
        return None
    place = match.group("p").strip(" .")
    if place.split()[0].lower() in _NOT_A_PLACE:
        return None
    return place


def coordinates_in(text: str) -> dict | None:
    match = _COORD_RE.search(str(text or ""))
    if not match:
        return None
    try:
        lat = float(match.group("lat").replace(",", "."))
        lon = float(match.group("lon").replace(",", "."))
    except ValueError:
        return None
    if (match.group("ns") or "").upper() == "S":
        lat = -abs(lat)
    if (match.group("ew") or "").upper() == "W":
        lon = -abs(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return {"lat": lat, "lon": lon, "zoom": 11}


def dependency_graph_from_text(text: str, with_code: bool = False) -> dict | None:
    """Abhängigkeiten aus einer Antwort: Pfeil-Ketten („main.py → orchestrator.py → model_router.py“) und — with_code
    — Imports aus Python-Codeblöcken. Ab zwei Kanten ein Graph."""
    edges: list[dict] = []
    for line in str(text or "").splitlines():
        for match in _ARROW_RE.finditer(line):
            edge = {"from": match.group(1).strip(".,:;`*"), "to": match.group(2).strip(".,:;`*")}
            if edge["from"] and edge["to"] and edge not in edges:
                edges.append(edge)
    if with_code:
        for block in re.findall(r"```(?:python|py)\s*\n([\s\S]*?)```", str(text or ""), re.I):
            try:
                tree = ast.parse(block)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                    [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
                for name in names:
                    edge = {"from": "Code", "to": name}
                    if edge not in edges:
                        edges.append(edge)
    return {"edges": edges} if len(edges) >= 2 else None


# Presence Layer + Worker Layer (2026-10-31): diese Intents laufen als Hintergrund-Aufgabe (presence.background_intents)
BACKGROUND_TASK_TYPES = {"research": "research", "code": "codegen", "image_gen": "image_gen", "vision": "vision",
                         "project": "projection"}
BACKGROUND_LABELS = {"research": "Recherche", "codegen": "Code", "image_gen": "Bild", "vision": "Bildschirm",
                     "projection": "Projektion"}


def short_title(text: str, limit: int = 70) -> str:
    """Erste Zeile ohne Satzzeichen am Ende, an einer Wortgrenze gekürzt (Live-Test: „… und gi“)."""
    line = re.sub(r"[?!.\s]+$", "", str(text or "").strip().splitlines()[0] if str(text or "").strip() else "")
    if len(line) <= limit:
        return line
    cut = line[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return f"{cut or line[:limit]} …"


def looks_like_document(text: str) -> bool:
    """Lang oder gegliedert genug, um es als Dokument zu zeigen (Überschrift, Tabelle, Codeblock, Liste)."""
    text = str(text or "")
    if len(text) >= 900 or "```" in text or re.search(r"^\s*#{1,4}\s+\S", text, re.M):
        return True
    if re.search(r"^\s*\|?\s*:?-{3,}", text, re.M):
        return True
    return len(re.findall(r"^\s*(?:[-*•]|\d+[.)])\s+\S", text, re.M)) >= 4


class Orchestrator:
    def __init__(
        self, model_router, memory_service, windows_agent, control_service=None,
        vision_service=None, image_gen_service=None, web_research_agent=None, learn_agent=None,
        decision_engine=None, goal_agent=None, fugu_coordinator=None, weather_service=None,
        projection_service=None, sketch_service=None,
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
        self.payments = None        # 2026-11-10 (Zieldatei 4.6): TrinityCore setzt den Zahlungsdienst (Ziel-Budget im Chat)
        self.cycle = None           # 2026-11-10 (Zieldatei 11.6): TrinityCore setzt den Tageszyklus
        self.decision_records = None  # 2026-11-21 (Zieldatei 42): TrinityCore setzt die Entscheidungs-Akten
        self.knowledge = None         # 2026-11-21 (Zieldatei 40): TrinityCore setzt die Wissenszentrale
        self.learning = None          # 2026-11-22 (Zieldatei 41): TrinityCore setzt das Lernen für den Nutzer
        self.timeline = None          # 2026-11-22 (Zieldatei 43): TrinityCore setzt die Zeitleiste
        self.fugu = fugu_coordinator
        self.weather_service = weather_service       # 2026-10-29: Open-Meteo
        # 2026-10-29: Builder Projection System (Display) — ohne die Dienste gibt es handle_project nicht
        self.projection_service = projection_service
        self.sketch_service = sketch_service
        # Was „zeig das auf dem Bildschirm“ meint: die letzte Antwort oder das letzte Bild (TrinityCore setzt beides)
        self.last_answer = ""
        self.last_answer_at = 0.0
        self.last_image = None
        self.last_image_at = 0.0
        # Sprache des laufenden Gesprächs (TrinityCore.process_turn, 2026-10-22) — für Rückmeldungen
        self.turn_language: str | None = None
        self.settings: dict = {}    # TrinityCore setzt settings.json (1.0, Schritt 6: apps.multi_commands)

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
        opinion = (intent == "self_dev" and _OPINION_RE.match(text) is not None
                   and not _OPINION_ASKS_RE.search(text) and not any(keyword_hit(kw, text.lower())
                                                                       for kw in SELF_DEV_PHRASES))
        if (intent == "remember" and asks_to_recall(text)) or opinion or (intent in SIDE_EFFECT_INTENTS and (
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
                if (any(keyword_hit(kw, text.lower()) for kw in SELF_DEV_PHRASES)
                        or parse_extension_wish(text) is not None) and not question_form:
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
            command = parse_goal_command(text) or {"action": "list"}
            budget, rest = parse_budget(command.get("topic", "")) if command.get("action") == "create" else (None, "")
            if budget is not None:
                return self._goal_with_budget(agent, rest, budget)
            return agent.handle_command(command)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Goal-Befehl fehlgeschlagen: %s", exc)
            msg = "Bei deinen Zielen ist gerade etwas schiefgegangen."
            return {"chat": msg, "speech": msg}

    def _goal_with_budget(self, agent, topic: str, budget) -> dict:
        """Zieldatei 4.6: „Neues Ziel: …, du darfst dafür bis 10 € ausgeben“ — das Ziel entsteht sofort, das Budget erst
        mit dem Knopf (HUD oder Telegram). Ein Satz im Chat allein gibt kein Geld frei (Regel ④)."""
        result = agent.create_goal(topic)
        msg = result.get("message", "")
        goal = result.get("goal") or {}
        if result.get("ok") and goal.get("slug"):
            if self.payments is None or not cfg_get(self.payments.settings, "wallet.enabled", False):
                msg += (f" Das Budget von {budget} € setze ich, sobald das Wallet an ist (Panel Wallet), dann im Panel "
                        "Goals beim Ziel.")
            else:
                self.payments.offer_budget(goal["slug"], budget, goal.get("title", topic))
                msg += f" Das Budget von {budget} € gilt erst, wenn du es bestätigst — die Knöpfe stehen im Chat."
        return {"chat": msg, "speech": msg}

    def handle_decision_record(self, text: str) -> dict:
        """Zieldatei 42 (2026-11-21): Entscheidungs-Akte anlegen, Wahl und Ergebnis notieren, auflisten, vergleichen."""
        records = self.decision_records
        if records is None:
            msg = "Entscheidungs-Akten sind auf dieser Instanz nicht eingerichtet."
            return {"chat": msg, "speech": msg}
        try:
            return records.handle_command(parse_decision_command(text) or {"action": "list"})
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Entscheidungs-Akte fehlgeschlagen: %s", type(exc).__name__)
            msg = "Bei der Entscheidungs-Akte ist gerade etwas schiefgegangen."
            return {"chat": msg, "speech": msg}

    def handle_knowledge(self, text: str) -> dict:
        """Zieldatei 40 (2026-11-21): in freigegebenen Quellen suchen — im Chat nur Namen, Datum, Status."""
        knowledge = self.knowledge
        if knowledge is None:
            msg = "Die Wissenszentrale ist auf dieser Instanz nicht eingerichtet."
            return {"chat": msg, "speech": msg}
        try:
            return knowledge.handle_command(parse_knowledge_command(text) or {"action": "sources"})
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Wissenszentrale fehlgeschlagen: %s", type(exc).__name__)
            msg = "Bei der Suche in deinen Dokumenten ist gerade etwas schiefgegangen."
            return {"chat": msg, "speech": msg}

    def handle_learning(self, text: str) -> dict:
        """Zieldatei 41 (2026-11-22): Lernziel anlegen, Lernziele und fällige Karten nennen — abgefragt wird im Panel."""
        learning = self.learning
        if learning is None:
            msg = "Lernziele sind auf dieser Instanz nicht eingerichtet."
            return {"chat": msg, "speech": msg}
        try:
            return learning.handle_command(parse_learning_command(text) or {"action": "list"})
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Lernziele fehlgeschlagen: %s", type(exc).__name__)
            msg = "Bei deinen Lernzielen ist gerade etwas schiefgegangen."
            return {"chat": msg, "speech": msg}

    def handle_timeline(self, text: str) -> dict:
        """Zieldatei 43 (2026-11-22): Zeitleiste und Änderungen nennen — Szenarien und Vergleiche gibt es im Panel."""
        timeline = self.timeline
        if timeline is None:
            msg = "Die Zeitleiste ist auf dieser Instanz nicht eingerichtet."
            return {"chat": msg, "speech": msg}
        try:
            return timeline.handle_command(parse_timeline_command(text) or {"action": "show"})
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Zeitleiste fehlgeschlagen: %s", type(exc).__name__)
            msg = "Bei deiner Zeitleiste ist gerade etwas schiefgegangen."
            return {"chat": msg, "speech": msg}

    def handle_sleep(self, text: str) -> dict:
        """Zieldatei 11.6: auf Befehl schlafen bzw. den Bericht der letzten Nacht nennen."""
        cycle = getattr(self, "cycle", None)
        if cycle is None:
            msg = "Den Tageszyklus gibt es auf dieser Instanz nicht."
        elif parse_sleep_command(text) == "now":
            started = cycle.start_sleep("Befehl")
            msg = ("Gut, ich schlafe jetzt und gehe dabei meine Fakten und Erinnerungen durch. Jede Eingabe weckt mich."
                   if started else "Ich schlafe schon.")
        else:
            report = cycle.info().get("report") or {}
            if not report:
                msg = "Ich habe noch nicht geschlafen."
            else:
                changes = [c for c in report.get("changes", []) if not c.get("undone")]
                msg = (f"Letzte Nacht ({report.get('date')}): {len(changes)} Korrektur(en) an den Fakten, "
                       f"{len(report.get('mistakes', []))} eigene Fehler, {len(report.get('conclusions', []))} "
                       f"Einschätzung(en). Bericht: {report.get('path')}.")
        return {"chat": msg, "speech": msg}

    def handle_wallet(self, text: str) -> dict:
        """Zieldatei 4.6: Überweisung läuft IMMER über die Rückfrage (kein Ziel, also kein Budget); Kontostand lesen."""
        command = parse_wallet_command(text) or parse_buy_command(text) or {}
        payments = self.payments
        if payments is None or not cfg_get(payments.settings, "wallet.enabled", False):
            msg = "Das Wallet ist aus. Einschalten kannst du es im Panel Wallet."
            return {"chat": msg, "speech": msg}
        from backend.services import wallet
        if command.get("action") == "balance":
            address, money = wallet.address(), wallet.balances(payments.settings)
            if address is None:
                msg = "Es gibt noch kein Wallet — anlegen im Panel Wallet."
            elif money is None:
                msg = f"Den Kontostand kann ich gerade nicht abrufen (Netz). Adresse: {address}"
            else:
                msg = (f"Im Wallet sind {money['usdc']:.2f} USDC und {money['eth']:.5f} ETH für Gebühren "
                       f"({wallet.network(payments.settings)['label']}).")
            return {"chat": msg, "speech": msg}
        if not command.get("purpose"):
            example = ("„Kaufe https://shop.de/kasse für 12,50 € für den Kurs“" if command.get("action") == "buy"
                       else "„Zahle 2 USDC an 0x… für den Kurs“")
            msg = f"Wofür? Jede Zahlung braucht einen Zweck, zum Beispiel: {example}."
            return {"chat": msg, "speech": msg}
        if command.get("action") == "buy":
            return self._buy(payments, command)
        entry = payments.request(purpose=command["purpose"], amount_usdc=command["amount"], recipient=command["to"],
                                 kind="transfer")
        msg = {"pending": "Ich frage dich vor der Überweisung — die Knöpfe stehen im Chat und in Telegram.",
               "refused": f"Nicht überwiesen: {entry.get('reason', '')}"}.get(entry.get("status"),
                                                                              entry.get("message", "Erledigt."))
        return {"chat": msg, "speech": msg}

    @staticmethod
    def _buy(payments, command: dict) -> dict:
        """Plan-Schritt 6: mit Karte nur auf freigegebenen Shops und nach Rückfrage; sonst ein vorbereiteter Kauf."""
        import urllib.parse

        from backend.services import card_pay

        host = (urllib.parse.urlparse(command["url"]).hostname or "").lower()
        amount = card_pay.eur(command["eur"])
        if amount is None or not command["url"].startswith("https://"):
            msg = "Für einen Kauf brauche ich eine https-Adresse der Zahlungsseite und einen Betrag in Euro."
            return {"chat": msg, "speech": msg}
        reason = card_pay.card_usable(payments.settings, host)
        if reason:
            payments.prepare_purchase(url=command["url"], amount_eur=amount, purpose=command["purpose"], recipient=host,
                                      reason=reason)
            msg = f"Ich habe den Kauf vorbereitet ({reason}) — den Link findest du im Chat, bezahlen musst du selbst."
            return {"chat": msg, "speech": msg}
        entry = payments.request(purpose=command["purpose"], amount_eur=amount, recipient=host, kind="card",
                                 details={"checkout_url": command["url"]})
        msg = {"pending": "Ich frage dich vor der Kartenzahlung — die Knöpfe stehen im Chat und in Telegram. Danach "
                          "bestätigst du die Zahlung in deiner Bank-App.",
               "refused": f"Nicht gekauft: {entry.get('reason', '')}"}.get(entry.get("status"), entry.get("message", "Erledigt."))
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
        if getattr(self.memory, "session_context", "personal") == "work":   # ADR 0001.3, wie Capture
            return "Merken geht nur im Kontext Personal, nichts gespeichert."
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
    def handle_self_dev(self, text: str) -> str:
        """Reine Bestätigung — der eigentliche Zyklus läuft nicht-blockierend
        über TrinityCore.trigger_self_dev_cycle(), siehe Modul-Docstring
        oben. Ob überhaupt etwas passiert (self_dev.enabled), entscheidet
        sich dort — hier gibt es bewusst keinen Zugriff auf den Enabled-
        Status, um die Trennung Orchestrator (kennt kein TrinityCore) /
        TrinityCore (kennt Electron/Broadcast/self_dev) nicht aufzuweichen."""
        wish = parse_extension_wish(text)
        if wish is None:
            reply = user_messages.SELF_DEV_STARTED
        elif len(wish.split()) < EXTENSION_WISH_MIN_WORDS:
            reply = user_messages.EXTENSION_WISH_EMPTY
        else:
            reply = user_messages.EXTENSION_WISH_STARTED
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

    def _research_topic(self, text: str) -> str:
        lowered = text.lower()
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
        return topic

    def handle_research(self, text: str, progress=None) -> dict:
        """Auftrag Feature 5. `mode='real'` NUR wenn die Freigabe-Phrase im
        SELBEN Nutzertext steht (Auftrag: "einmalige Freigabe, kein
        gespeicherter Zustand") — wird hier bei jedem Aufruf neu geprüft,
        nirgends persistiert. Video-Anfragen mit einer erkennbaren URL im
        Text gehen an youtube_research(), alles andere an research().

        Immer ein dict mit 'chat'/'speech' (wie handle_code/handle_image_gen) —
        kein Absturz, wenn web_research_agent fehlt oder deaktiviert ist
        (Regel 4/9/10). `progress(step, anteil)` (2026-10-31): Zwischenstand für den TaskManager, wenn die
        Recherche als Hintergrund-Aufgabe läuft."""
        if self.web_research_agent is None:
            msg = "Web-Recherche ist auf dieser Instanz nicht eingerichtet."
            return {"chat": msg, "speech": msg}

        lowered = text.lower()
        mode = "real" if any(phrase in lowered for phrase in self._REAL_BROWSER_PHRASES) else "virtual"
        topic = self._research_topic(text)

        try:
            if any(word in lowered for word in self._VIDEO_TRIGGER_WORDS):
                url = extract_url(text)
                if url:
                    result = self.web_research_agent.youtube_research(url, question=topic or url)
                    return {"chat": result, "speech": "Ich hab mir das Video angeschaut — schau in den Vault."}
            if progress is not None:
                result = self.web_research_agent.research(topic, mode=mode, progress=progress)
            else:
                result = self.web_research_agent.research(topic, mode=mode)
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Recherche darf Trinity nie zum Absturz bringen
            logger.error("Web-Recherche fehlgeschlagen: %s", exc)
            # 27.4: der Hintergrund-Worker macht daraus `failed` (nie ein Ergebnis) und wiederholt nach Regel
            return {"chat": "Dabei ist etwas schiefgegangen.", "speech": "Dabei ist etwas schiefgegangen.",
                    "failed": True, "error": str(exc) or type(exc).__name__,
                    "retryable": type(exc).__name__ not in NO_RETRY_ERRORS}
        return {"chat": result, "speech": "Ich hab dazu recherchiert — schau in den Vault."}

    # ------------------------------------------------------------------
    # Presence Layer + Worker Layer (2026-10-31, Nutzer-Auftrag)
    # ------------------------------------------------------------------
    def background_job(self, text: str, intent: str, enabled_intents) -> dict | None:
        """Soll dieser Auftrag als Hintergrund-Aufgabe laufen (TaskManager)? Dann {task_type, description,
        subject, pausable} — sonst None (der Zug erledigt ihn wie bisher selbst). Nur was spürbar dauert:
        Recherche, Code, Bild, Bildschirm-Analyse, Projektion. Ist der Dienst aus, antwortet der Handler sofort
        mit einer Absage — dafür braucht es keine Aufgabe."""
        task_type = BACKGROUND_TASK_TYPES.get(intent)
        if task_type is None or intent not in enabled_intents:
            return None
        if intent == "research":
            agent = self.web_research_agent
            if agent is None or not getattr(agent, "enabled", False):
                return None
            subject = self._research_topic(text)
        elif intent == "image_gen":
            if self.image_gen_service is None or not getattr(self.image_gen_service, "enabled", False):
                return None
            subject = text
            for kw in INTENT_KEYWORDS["image_gen"]:
                idx = text.lower().find(kw)
                if idx != -1:
                    subject = text[idx + len(kw):].strip(" ,:.") or text
                    break
        elif intent == "vision":
            if self.vision_service is None or not getattr(self.vision_service, "enabled", False):
                return None
            subject = ""
        elif intent == "project":
            if self.projection_service is None or not getattr(self.projection_service, "enabled", False):
                return None
            command = parse_projection_command(text) or {}
            subject = str(command.get("subject") or command.get("query") or command.get("url") or "").strip()
        else:
            subject = text
        subject = short_title(re.sub(r"\s+", " ", subject or "").strip(), 60) if subject else ""
        return {"task_type": task_type, "subject": subject, "pausable": intent == "research",
                "description": f"{BACKGROUND_LABELS.get(task_type, task_type)}: {subject}" if subject
                else BACKGROUND_LABELS.get(task_type, task_type)}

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
        steps = self._command_steps(text) if cfg_get(self.settings, "apps.multi_commands", True) else None
        if steps:
            logger.info("Windows-Befehl in %d Schritten: %r", len(steps), steps)
        replies = [self._handle_windows(step) for step in steps or [text]]
        # 2026-10-22: in einem englischen Gespräch auch die Rückmeldung auf Englisch (und damit mit englischer Stimme)
        if self.turn_language == language.ENGLISH:
            replies = [user_messages.to_english(reply) for reply in replies]
        return " ".join(dict.fromkeys(replies))

    def _command_steps(self, text: str) -> list[str] | None:
        """Einzelbefehle aus „Öffne X und danach Y“ / „Schließe X, öffne Y“, sonst None (dann ein Satz wie bisher)."""
        body = _ADDRESS_RE.sub("", str(text or "")).strip()
        first = _STEP_VERB_RE.match(body)
        if first is None:
            return None
        parts = _STEP_SPLIT_RE.split(body)
        if not 2 <= len(parts) <= _MAX_STEPS or any(not part.strip(" .!?") for part in parts):
            return None
        steps, verb = [], first.group("verb")
        for part in parts:
            own = _STEP_VERB_RE.match(part)
            if own is not None:
                verb = own.group("verb")
                steps.append(part)
                continue
            step = f"{verb} {part}"
            if self._direct_close(step) is None and self._direct_open(step) is None:
                return None
            steps.append(step)
        return steps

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

    def _direct_open(self, text: str) -> tuple[str, str] | None:
        """(Aktion, Programm) bei „Öffne/Starte <bekanntes Programm>“ und „Mach <bekanntes Programm> auf/zu“, sonst
        None (dann der Parser — er kennt auch Seiten wie YouTube und Dateien)."""
        text = str(text or "")
        match = _MACH_AUF_ZU_RE.match(text)
        action = ("open_app" if match.group("dir").lower() == "auf" else "close_app") if match else "open_app"
        match = match or _DIRECT_OPEN_RE.match(text) or _KANNST_DU_OPEN_RE.match(text)
        knows = getattr(self.control_service, "knows_app", None)
        if match is None or not callable(knows):
            return None
        name = re.sub(r"^(?:den|die|das)\s+", "", match.group("name").strip(), flags=re.IGNORECASE)
        try:
            return (action, name) if knows(name) is True else None
        except Exception:  # noqa: BLE001 — Regel 4: dann eben der Parser
            return None

    def _handle_windows(self, text: str) -> str:
        direct = self._direct_close(text)
        if direct is not None:
            logger.info("Windows-Befehl: bekanntes Programm schließen ohne Parser: %r", direct)
            return self._execute_windows_action("close_app", {"name": direct})
        known = self._direct_open(text)
        if known is not None:
            logger.info("Windows-Befehl: bekanntes Programm ohne Parser: %s %r", *known)
            return self._execute_windows_action(known[0], {"name": known[1]})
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
            goals = [g for g in agent.visible_goals(include_closed=False) if g.get("status") == "active"]  # 39: nur aktiver Kontext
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
            # Marketplace Schritt 3c: Bildschirm 2 bettet nur https ein (display.html frame-src https:)
            if "://" not in src:
                src = f"https://{src}"
            elif src.lower().startswith("http://"):
                src = "https://" + src[len("http://"):]
            if not src.lower().startswith("https://"):
                msg = "Auf Bildschirm 2 zeige ich nur https-Adressen."
                return {"chat": msg, "speech": msg, "stage": None}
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

    # ------------------------------------------------------------------
    # Builder Projection System (2026-10-29, Nutzer-Auftrag)
    # ------------------------------------------------------------------
    def remember_answer(self, text: str) -> None:
        """TrinityCore meldet jede fertige Antwort — „zeig das auf dem Bildschirm“ meint sie."""
        if str(text or "").strip():
            self.last_answer, self.last_answer_at = str(text), time.monotonic()

    def remember_image(self, image) -> None:
        if image:
            self.last_image, self.last_image_at = image, time.monotonic()

    def _english(self) -> bool:
        return self.turn_language == language.ENGLISH

    def _web_search(self):
        search = getattr(self.web_research_agent, "web_search", None)
        if search is None:
            search = getattr(self, "_own_web_search", None)
            if search is None:
                from backend.services.web_search_service import WebSearchService

                search = self._own_web_search = WebSearchService()
        return search

    def _wiki_languages(self) -> tuple[str, ...]:
        return ("en", "de") if self._english() else ("de", "en")

    def handle_project(self, text: str) -> dict:
        """Direktbefehle fürs Display (Auftrag Teil 3): Bild, 3D-Modell, Statistik, Skizze, Screenshot, Karte,
        „zeig das auf dem Bildschirm“. Trinity sagt kurz, was sie zeigt, und projiziert sofort. Läuft das Display
        nicht, sagt sie das (keine teure Arbeit für niemanden). Immer ein dict mit 'chat'/'speech' (Regel 4)."""
        from backend.services.projection_service import problem_text

        english = self._english()
        service = self.projection_service
        if service is None or not service.enabled:
            msg = problem_text("disabled", english)
            return {"chat": msg, "speech": msg}
        if not service.display_connected():
            msg = ("The display isn't running — start it with start-trinity-display.bat and I'll show it there."
                   if english else
                   "Das Display läuft gerade nicht — starte es mit start-trinity-display.bat, dann zeig ich's dir dort.")
            return {"chat": msg, "speech": msg}
        command = parse_projection_command(text) or {"kind": "last", "subject": ""}
        handler = getattr(self, f"_project_{command['kind']}", None)
        service.last_error = None          # sonst nennt ein Fehlschlag den Grund des vorigen Befehls
        try:
            reply = handler(command) if handler is not None else None
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.error("Projektion (%s) fehlgeschlagen: %s", command["kind"], exc)
            reply = None
        if not reply:
            reply = problem_text(service.last_error, english)
        return {"chat": reply, "speech": reply}

    def _project_image(self, command: dict) -> str | None:
        subject = command.get("subject", "")
        english = self._english()
        service = self.projection_service
        if not subject:
            return "What should I show a picture of?" if english else "Wovon soll ich ein Bild zeigen?"
        if service.online_lookups:
            search = self._web_search()
            for lang in self._wiki_languages():
                found = search.wikipedia_image(subject, lang=lang) if hasattr(search, "wikipedia_image") else None
                if not found:
                    continue
                shown = service.project("image", found["bytes"], title=subject, caption=f"Wikipedia · {found['title']}",
                                        origin="command")
                if shown:
                    self.remember_image(shown["data"])
                    return (f"Here's a picture of {found['title']}, from Wikipedia." if english
                            else f"Hier ist ein Bild zu {found['title']} — aus der Wikipedia.")
                break
        generator = self.image_gen_service
        if generator is not None and getattr(generator, "enabled", False):
            result = generator.generate(subject)
            if result is not None:
                shown = service.project("image", getattr(result, "path", None) or result.data_url, title=subject,
                                        caption="lokal generiert", origin="command")
                if shown:
                    self.remember_image(shown["data"])
                    return ("I didn't find a photo, so I generated one." if english
                            else "Ein Foto habe ich nicht gefunden — ich hab dir eins generiert.")
        if service.last_error in ("offline", "network"):
            return None
        return (f"I couldn't find a picture of {subject}." if english
                else f"Zu „{subject}“ habe ich kein Bild gefunden.")

    def _project_model_3d(self, command: dict) -> str | None:
        english = self._english()
        service = self.projection_service
        if command.get("path"):
            name = re.split(r"[\\/]", command["path"])[-1]
            shown = service.project("model_3d", command["path"], title=name, origin="command")
            if shown:
                return f"{name} is {service.where(True)}." if english else f"{name} liegt {service.where()}."
            if service.last_error == "not_found":
                return f"I can't find {name}." if english else f"Die Datei {name} finde ich nicht."
            return None
        subject = command.get("subject", "")
        if not subject:
            return "A 3D model of what?" if english else "Wovon soll ich ein 3D-Modell zeigen?"
        found = service.find_sketchfab_model(subject)
        if not found:
            if service.last_error == "not_found":
                return (f"I couldn't find a 3D model of {subject}." if english
                        else f"Zu „{subject}“ habe ich kein 3D-Modell gefunden.")
            return None
        caption = " · ".join(part for part in ("Sketchfab", found.get("author"), found.get("license")) if part)
        shown = service.project("model_3d", found, title=found.get("name") or subject, caption=caption,
                                origin="command")
        if not shown:
            return None
        author = found.get("author") or "Sketchfab"
        return (f"A 3D model of {subject}: {found.get('name')} by {author} on Sketchfab." if english
                else f"Ein 3D-Modell von {subject}: {found.get('name')} von {author}, auf Sketchfab.")

    _REFERS_BACK_RE = re.compile(r"^(?:(?:das|dies|diese|die|den|deine|meine|that|this|it|the)\s*)?(?:zahlen|werte|"
                                 r"daten|antwort|ergebnisse?|numbers|data|answer|results?)?$", re.I)

    def _project_chart(self, command: dict) -> str | None:
        english = self._english()
        service = self.projection_service
        subject = command.get("subject", "")
        series = extract_series(subject, min_points=2, inline=True) if re.search(r"\d", subject) else None
        if series:
            spec = chart_spec(series["values"], "", series["unit"])
            if spec and service.project("chart", spec, title="Your numbers" if english else "Deine Werte",
                                        caption=subject[:160], origin="command"):
                return "Here's the chart." if english else "Hier ist das Diagramm."
            return None
        if self._REFERS_BACK_RE.match(subject.strip()):
            series = extract_series(self.last_answer, min_points=2) if self.last_answer else None
            if series:
                spec = chart_spec(series["values"], "", series["unit"])
                if spec and service.project("chart", spec, title=series["title"] or ("Last answer" if english else
                                            "Letzte Antwort"), caption="Zahlen aus Trinitys letzter Antwort",
                                            origin="command"):
                    return ("Here are the numbers from my last answer as a chart." if english
                            else "Hier sind die Zahlen aus meiner letzten Antwort als Diagramm.")
                return None
            return ("My last answer has no numbers I could chart." if english
                    else "In meiner letzten Antwort stehen keine Zahlen, die ich zeichnen könnte.")
        if not service.online_lookups:
            service.last_error = "offline"
            return None
        search = self._web_search()
        for lang in self._wiki_languages():
            for hit in search.wikipedia_search(subject, lang=lang, limit=1):
                source_text = search.wikipedia_extract(hit["title"], lang=lang, max_chars=6000)
                if not source_text or self.sketch_service is None:
                    continue
                spec = self.sketch_service.chart_spec(subject, {"text": source_text})
                if not spec:
                    continue
                title = spec.pop("title", "") or subject
                if service.project("chart", spec, title=title, caption=f"Quelle: Wikipedia – {hit['title']}",
                                   origin="command"):
                    return (f"Here's a chart on {subject} — the numbers come from the Wikipedia article "
                            f"“{hit['title']}”." if english else
                            f"Hier ist eine Statistik zu {subject} — die Zahlen stammen aus dem Wikipedia-Artikel "
                            f"„{hit['title']}“.")
                return None
        return (f"I found no reliable numbers on {subject} — tell me the values and I'll chart them." if english else
                f"Zu „{subject}“ habe ich keine belastbaren Zahlen gefunden — sag mir die Werte, dann zeichne ich sie.")

    def _project_sketch(self, command: dict) -> str | None:
        english = self._english()
        subject = command.get("subject", "")
        if not subject:
            return "What should I draw?" if english else "Was soll ich zeichnen?"
        if self.sketch_service is None:
            return "Sketches aren't set up here." if english else "Skizzen sind auf dieser Instanz nicht eingerichtet."
        svg = self.sketch_service.sketch(subject)
        if not svg:
            return ("The sketch didn't work out — try a simpler description." if english
                    else "Die Skizze ist mir nicht gelungen — versuch eine einfachere Beschreibung.")
        if not self.projection_service.project("sketch", svg, title=subject[:80], caption="Skizze · lokal gezeichnet",
                                               origin="command"):
            return None
        return f"Here's my sketch: {subject}." if english else f"Hier ist meine Skizze: {subject}."

    def _project_screenshot(self, command: dict) -> str | None:
        english = self._english()
        url = command.get("subject", "")
        host = urllib.parse.urlparse(url if "://" in url else f"https://{url}").hostname or url
        if not self.projection_service.project("screenshot", url, title=host, caption=url, origin="command"):
            return None
        return f"Here's {host}." if english else f"Hier ist {host}."

    def _project_map(self, command: dict) -> str | None:
        english = self._english()
        service = self.projection_service
        subject = command.get("subject", "")
        shown = service.project("map", subject, title=subject, origin="command")
        if shown:
            label = shown["data"].get("label") or subject
            return f"{label} on the map." if english else f"{label} — auf der Karte."
        if service.last_error == "unknown_place":
            return f"I can't find the place {subject}." if english else f"Den Ort „{subject}“ finde ich nicht."
        return None

    def _project_last(self, command: dict) -> str | None:  # noqa: ARG002
        english = self._english()
        service = self.projection_service
        if self.last_image is not None and self.last_image_at >= self.last_answer_at:
            if service.project("image", self.last_image, title="Letztes Bild", origin="command"):
                return f"It's {service.where(True)}." if english else f"Liegt {service.where()}."
            return None
        if not self.last_answer:
            return ("I don't have anything to show right now." if english
                    else "Ich habe gerade nichts, was ich zeigen könnte.")
        if self._auto_project_sync(self.last_answer, {"force_markdown": True, "explicit": True}):
            return f"It's {service.where(True)}." if english else f"Liegt {service.where()}."
        return None

    async def _auto_project(self, response_text: str, context: dict) -> list:
        """Analysiert die Antwort und projiziert passendes Visual wenn sinnvoll (Auftrag Teil 2). Gibt die gezeigten
        Inhaltstypen zurück. Das erste Visual ersetzt den aktuellen Inhalt, weitere kommen in die Warteschlange.

        Erkannt wird ohne Modellaufruf (bewusste Abweichung vom Auftrag „Vega-Lite-Spec via LLMService“): ein
        zusätzlicher Aufruf nach jeder Antwort mit Zahlen hielte Ollama genau dann besetzt, wenn die nächste Frage
        kommt — dasselbe Muster wie die Kompression, die am 27.10. alle langsamen Züge verursachte. Die Zahlen stehen
        ohnehin in der Antwort; der Code baut die Spec daraus. Läuft in einem eigenen Thread
        (TrinityCore._schedule_auto_project), deshalb darf die Arbeit hier blockieren."""
        try:
            return self._auto_project_sync(response_text, context or {})
        except Exception as exc:  # noqa: BLE001 — Regel 4: eine Projektion darf nie einen Zug stören
            logger.warning("Automatische Projektion fehlgeschlagen: %s", exc)
            return []

    def _auto_project_sync(self, response_text: str, context: dict) -> list:
        service = self.projection_service
        explicit = bool(context.get("explicit"))
        if service is None or not service.enabled or (not service.auto and not explicit) \
                or not service.display_connected():
            return []
        text = str(response_text or "").strip()
        user_text = str(context.get("user_text") or "")
        intent = context.get("intent") or "chat"
        source = context.get("source") or "chat"
        file_name = str(context.get("file_name") or "")
        title_base = short_title(user_text)
        items: list[tuple[str, object, str, str]] = []
        for image in context.get("images") or []:
            items.append(("image", image, file_name or "Bild", "aus deiner Datei"))
        series = extract_series(text, min_points=3) if text else None
        if series:
            spec = chart_spec(series["values"], "", series["unit"])
            if spec:
                origin = f"Zahlen aus {file_name}" if file_name else "Zahlen aus Trinitys Antwort"
                items.append(("chart", spec, series["title"] or title_base or "Zahlen", origin))
        if text and (intent == "code" or _DEPENDENCY_WORDS.search(user_text) or len(_ARROW_RE.findall(text)) >= 3):
            graph = dependency_graph_from_text(text, with_code=intent == "code")
            if graph:
                items.append(("code_graph", graph, "Abhängigkeiten", title_base))
        coords = coordinates_in(text)
        place = place_in_question(user_text)
        if coords:
            items.append(("map", {**coords, "label": place or ""}, place or "Ort aus der Antwort", ""))
        elif place and place.lower() in text.lower() and _GEO_CUES.search(text):
            items.append(("map", place, place, "Ort aus deiner Frage"))
        if text and (source in ("file", "learn") or context.get("force_markdown") or looks_like_document(text)):
            if file_name:
                items.append(("markdown", text, f"Datei: {file_name}", "Trinitys Zusammenfassung"))
            else:
                items.append(("markdown", text, title_base or "Antwort", "Trinitys Antwort"))
        shown: list[str] = []
        for content_type, data, title, caption in items:
            call = service.queue_projection if shown else service.project
            if call(content_type, data, title=title, caption=caption, origin="auto"):
                shown.append(content_type)
        if shown:
            logger.info("Automatisch projiziert: %s", ", ".join(shown))
        return shown
