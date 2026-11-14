"""Sekretär-Vordertür (Zieldatei Anhang D.2, D.10 Schritt 3a, 2026-11-09): welche Aufgabenklasse hat eine Eingabe?

Die Weiche entscheidet nur die KLASSE; welches Modell die Klasse bedient, sagt die Hierarchie (Schritt 3b). Eindeutige
Fälle entscheiden feste Regeln ohne Modell (schnell, nachvollziehbar), das lokale Modell (Jev) wird nur bei Unsicherheit
gefragt. Bis die Weichen-Messung (Linie S, Schwelle 90 %, `tools/beta_scenarios/linie_s/weiche.py`) bestanden ist, läuft
das nur im Schatten — die Antworten gehen weiter den bisherigen Weg (Nutzer-Entscheidung, D.2 „Folgen“).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

CLASSES: dict[str, str] = {
    "eingebaut": "fester Befehl: App öffnen, Timer, Wetter, Erinnerung, Lernen, Bild, Projektion — läuft ohne Modell",
    "lokal": "Gespräch, Befinden, Meinung, Witz; alles über den Nutzer, sein Gedächtnis, Trinity selbst oder das "
             "vorher Gesagte — nur das lokale Modell kennt das",
    "wissen": "allgemeine Wissens- oder Erklärfrage, die ein fremder Mensch ohne Wissen über den Nutzer beantworten könnte",
    "denken": "Rechnen, Logik, Rätsel, mehrschrittige Begründung, Abwägung mit Zahlen",
    "code": "Programmcode schreiben, erklären, prüfen oder Fehler darin finden",
    "gross": "sehr lange Texte oder Dokumente auswerten",
}
LARGE_CHARS = 12000          # ab hier lohnt das große Kontextfenster (Gemini) statt 16k-Token lokal
JEV_THRESHOLD = 0.6          # darunter bleibt die Eingabe lokal (sicherer Weg: nichts verlässt den PC)

_SMALLTALK_RE = re.compile(
    r"^\s*(?:hallo|hi|hey|servus|moin|guten (?:morgen|tag|abend)|gute nacht|danke|dankeschön|tschüss|bis später)\b"
    r"|\bwie geht(?:'?s| es) dir\b|\bwie war dein tag\b|\berzähl (?:mir )?(?:einen|nen) witz\b|\bwitz\b"
    r"|\bwas (?:hältst|denkst) du (?:von|über)\b|\bdeine meinung\b|\bmagst du\b|\blangweil|\bmir ist langweilig\b"
    r"|^\s*(?:hello|thanks|thank you|how are you|good (?:morning|night))\b", re.IGNORECASE)
_CODE_RE = re.compile(
    r"```|\b(?:python|javascript|typescript|java|c\+\+|c#|rust|golang|sql|regex|regulär\w* ausdruck|html|css|bash|"
    r"powershell|json|yaml)\b|\b(?:funktion|methode|klasse|variable|schleife|compiler|stacktrace|traceback|exception|"
    r"syntaxfehler|bug|debug\w*|programmier\w*|skript|script|code)\b", re.IGNORECASE)
_THINK_RE = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:[-+*/×÷^x]|mal|plus|minus|geteilt durch|hoch)\s*\d"
    r"|\b(?:berechne|rechne|ausrechnen|wie viel (?:ist|sind|ergibt|kostet .* wenn)|prozent von|gleichung|löse|beweis\w*|"
    r"rätsel|logikrätsel|wahrscheinlichkeit|durchschnitt|zinsen|wie lange braucht|wie viele .* wenn)\b",
    re.IGNORECASE)


@dataclass
class Decision:
    klass: str
    by: str            # "regel", "modell" oder "rueckfall"
    reason: str
    confidence: float = 1.0
    seconds: float = 0.0
    private: bool = False   # enthält Persönliches (ich/mein …) — die Hierarchie hält das lokal (D.2, Datenschleuse)


def decide(text: str, jev=None, attachment_chars: int = 0, use_model: bool = True) -> Decision:
    """Aufgabenklasse für eine Eingabe. `jev`: DecisionEngine (oder None — dann entscheiden nur Regeln, Unsicheres
    bleibt lokal). Nie eine Ausnahme nach außen (Regel 4): im Zweifel „lokal“."""
    started = time.monotonic()
    decision = _decide(str(text or ""), jev, int(attachment_chars or 0), use_model)
    decision.seconds = round(time.monotonic() - started, 3)
    return decision


def _decide(text: str, jev, attachment_chars: int, use_model: bool) -> Decision:
    from backend.agents.orchestrator import classify_intent
    from backend.services.specialists import fast_local_reason

    if not text.strip():
        return Decision("lokal", "regel", "leer")
    if attachment_chars >= LARGE_CHARS or len(text) >= LARGE_CHARS:
        return Decision("gross", "regel", f"{max(attachment_chars, len(text))} Zeichen")
    if attachment_chars > 0:   # kleiner Anhang: der Inhalt ist eine Datei des Nutzers, das lokale Modell liest sie
        return Decision("lokal", "regel", "Anhang", private=True)
    try:
        intent = classify_intent(text)
    except Exception:  # noqa: BLE001
        intent = "chat"
    if intent == "code":
        return Decision("code", "regel", "Befehl code")
    if intent != "chat":
        return Decision("eingebaut", "regel", f"Befehl {intent}")
    local = fast_local_reason(text)
    private = local in ("persoenlich", "pronomen")
    if local in ("trinity", "gedaechtnis", "anschluss"):        # braucht Gedächtnis, Verlauf oder Trinitys Wissen
        return Decision("lokal", "regel", local)
    # Klasse vor „persönlich“: „Ich habe einen KeyError“ ist eine Code-Frage — das Persönliche entscheidet nur,
    # ob sie den PC verlassen darf (private), nicht, welche Art Aufgabe sie ist
    if _CODE_RE.search(text):
        return Decision("code", "regel", "Code-Wort", private=private)
    if _THINK_RE.search(text):
        return Decision("denken", "regel", "Rechnen/Logik", private=private)
    if local == "persoenlich" or _SMALLTALK_RE.search(text):
        return Decision("lokal", "regel", local or "gespraech", private=private)
    if not use_model or jev is None or not getattr(jev, "enabled", False):
        return Decision("lokal", "rueckfall", "ohne Modell")
    try:
        choice = jev.choose(
            "Welche Art Aufgabe ist diese Nachricht an einen persönlichen Assistenten?",
            {key: CLASSES[key] for key in ("lokal", "wissen", "denken", "code")},
            context=f'Nachricht: "{text[:600]}"', timeout=4,
        )
    except Exception:  # noqa: BLE001
        return Decision("lokal", "rueckfall", "Modellfehler")
    if not getattr(choice, "usable", False) or choice.option not in CLASSES:
        return Decision("lokal", "rueckfall", "Modell unsicher")
    if float(choice.confidence) < JEV_THRESHOLD:
        return Decision("lokal", "rueckfall", f"Modell nur {choice.confidence:.2f} für {choice.option}",
                        float(choice.confidence))
    return Decision(str(choice.option), "modell", "Jev", float(choice.confidence), private=private)
