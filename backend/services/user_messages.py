"""
user_messages — alle Meldungen, die ein Beta-Tester im Chat/HUD zu sehen oder
zu hören bekommt, an EINER Stelle (Beta-Vorbereitung 1.3/1.4/1.6/2.2/2.3).

Regeln für diese Texte: Deutsch, ein bis zwei kurze Sätze, sagen WAS los ist
und WAS der Nutzer tun kann — keine Stack-Traces, keine Exception-Namen, keine
HTTP-/WebSocket-Codes. Die Formulierungen stammen aus dem Beta-Auftrag; wo der
Auftrag nur den "Claude ist aktiv"-Fall nennt, gibt es hier zusätzlich die
Variante für "kein API Key hinterlegt", damit Trinity nie einen Fallback
behauptet, den es gar nicht gibt.

Rein funktional (keine Seiteneffekte) -> leicht zu testen und zu ändern.
"""
from __future__ import annotations

import re

from backend.services.config import DEFAULT_PRIMARY_MODEL

# --- Aktionen, die die UI als Button/Link neben einer Meldung anbietet ---
ACTION_OPEN_SETUP = "open_setup"
ACTION_CALIBRATE_MIC = "calibrate_mic"

# --- Mikrofon (1.3 + 2.2) ---
NO_MICROPHONE_CHAT = "Kein Mikrofon erkannt. Bitte Mikrofon anschließen und Trinity neu starten."
NO_MICROPHONE_SPOKEN = "Kein Mikrofon gefunden. Bitte prüfe deine Audio-Einstellungen."
MICROPHONE_BACK = "Mikrofon erkannt — ich höre wieder zu."
WAKE_WORD_HINT = "Wake-Word nicht erkannt? Versuche Win+J oder erhöhe die Mikrofon-Lautstärke."

# --- Beschädigte settings.json (Abschluss-Review) ---
SETTINGS_INVALID = (
    "Deine config/settings.json ist kein gültiges JSON — Trinity läuft solange mit den Standardwerten und "
    "speichert nichts in die Datei. Bitte prüfe sie (fehlt ein Komma oder ein Anführungszeichen?) und starte Trinity neu."
)

# --- API Key (1.3) ---
API_KEY_MISSING = "Kein API Key hinterlegt. Bitte im Setup eingeben."
API_KEY_INVALID = "Der API Key wird von Anthropic nicht akzeptiert. Bitte prüfe ihn im Setup."


OLLAMA_RESTARTING = "Ollama antwortet nicht — ich starte es neu. Einen Moment."


def ollama_down(has_claude: bool, installed: bool = True) -> str:
    """1.4 — Meldung beim Start bzw. wenn Ollama im Hintergrund-Check ausfällt.
    Anhang D.9.3: ohne installiertes Ollama nennt sie den Weg zum Installieren."""
    if not installed:
        return ("Ollama ist nicht installiert — lokale Modelle sind aus. Installieren: Infobereich-Symbol → "
                "„Einrichtung öffnen…“ → Schritt Hardware → „Ollama installieren“.")
    if has_claude:
        return "Ollama nicht erreichbar — lokale Modelle deaktiviert, nutze Claude API als Fallback"
    return (
        "Ollama nicht erreichbar — lokale Modelle deaktiviert, und es ist kein API Key hinterlegt. "
        "Bitte Ollama starten oder im Setup einen Key eingeben."
    )


def ollama_back() -> str:
    return "Ollama ist wieder erreichbar — lokale Modelle sind aktiv."


def model_missing(model: str) -> str:
    """1.4 — exakt die Formulierung aus dem Auftrag."""
    return f"Modell {model} nicht gefunden. Bitte `ollama pull {model}` ausführen."


def local_unavailable(has_claude: bool) -> str:
    """1.3 — pro Anfrage, wenn das lokale Modell nicht antwortet."""
    if has_claude:
        return "Lokales KI-Modell nicht verfügbar. Fallback auf Claude API aktiv."
    return "Lokales KI-Modell nicht verfügbar und kein API Key hinterlegt — ich kann gerade nicht antworten."


_PROVIDER_NAMES = {"groq": "Groq", "openrouter": "OpenRouter", "gemini": "Gemini", "openai": "OpenAI",
                   "mistral": "Mistral", "perplexity": "Perplexity", "together_ai": "Together AI", "cohere": "Cohere"}


def cloud_fallback(provider: str, with_memory: bool) -> str:
    """Nutzer-Entscheidung 2026-11-10: antwortet nach einem Ausfall des lokalen Modells ein Cloud-Anbieter (Gemischt),
    geht das weiter — aber nie still."""
    sent = "mit Gedächtnis-Inhalten" if with_memory else "ohne Gedächtnis-Inhalte, bekannte Namen als Platzhalter"
    return f"Das lokale Modell hat nicht geantwortet — diese Antwort kam von {_PROVIDER_NAMES.get(provider, provider)} ({sent})."


# --- Arbeitsspeicher (1.6) ---
def ram_low(available_gb: float) -> str:
    return (
        f"Wenig freier Arbeitsspeicher ({available_gb:.1f} GB) — die Sprachausgabe läuft "
        "vorübergehend auf dem Prozessor, damit das Modell laden kann."
    )


def ram_critical(available_gb: float, has_claude: bool) -> str:
    base = (
        f"Zu wenig freier Arbeitsspeicher ({available_gb:.1f} GB), um das lokale Modell zu laden. "
        "Bitte schließe andere Programme."
    )
    if has_claude:
        return f"{base} Ich nutze solange Claude."
    return f"{base} Ohne API Key kann ich gerade nicht antworten."


# --- Timeouts / Budget (2.3) ---
def local_timeout(next_step: str) -> str:
    """`next_step`: 'claude' | 'local' | 'none' — was Trinity als Nächstes versucht."""
    if next_step == "claude":
        return "Das lokale Modell braucht länger als erwartet — ich wechsle auf Claude."
    if next_step == "local":
        return "Das lokale Modell braucht länger als erwartet — ich versuche ein anderes."
    return "Das lokale Modell braucht länger als erwartet und Claude ist nicht eingerichtet — bitte versuch es gleich nochmal."


TTS_SLOW = "Sprachausgabe dauert länger wegen CPU-Modus — Text erscheint trotzdem sofort im Chat."
BUDGET_EXHAUSTED = "Tageslimit für Claude API erreicht. Ich nutze nur noch lokale Modelle."


def no_answer_possible(failure: dict, has_claude: bool) -> str | None:
    """Ersetzt "Entschuldige, ich habe gerade keine Verbindung zu Claude.",
    wenn KEIN Modell geantwortet hat. `failure` kommt aus
    ModelRouter.last_failure(). None = keine bessere Erklärung bekannt (der
    Aufrufer behält dann den bisherigen Text)."""
    local = list(failure.get("local") or [])
    claude = failure.get("claude")

    if claude == "auth":
        return "Der API Key wird nicht akzeptiert und das lokale Modell antwortet nicht. Bitte prüfe den Key im Setup."
    if claude == "budget" and local:
        return "Das Tageslimit für Claude ist erreicht und das lokale Modell antwortet nicht. Bitte versuch es später nochmal."

    if "memory" in local:
        tail = "Claude ist gerade nicht erreichbar." if has_claude else "Ohne API Key kann ich sonst nicht antworten."
        return f"Zu wenig freier Arbeitsspeicher für das lokale Modell. Bitte schließe andere Programme. {tail}"
    if "unreachable" in local:
        if has_claude:
            return "Ollama läuft nicht und Claude ist gerade nicht erreichbar. Bitte prüfe deine Internetverbindung oder starte Ollama."
        return "Ollama läuft nicht und es ist kein API Key hinterlegt — ich kann gerade nicht antworten. Bitte Ollama starten oder im Setup einen Key eingeben."
    if "model_missing" in local:
        return f"Das lokale Modell ist nicht installiert. Bitte in der Eingabeaufforderung `ollama pull {DEFAULT_PRIMARY_MODEL}` ausführen."
    if "timeout" in local:
        return "Das lokale Modell antwortet zu langsam. Bitte versuch es gleich nochmal."
    if not has_claude and local:
        return "Das lokale Modell hat nicht geantwortet und es ist kein API Key hinterlegt. Bitte versuch es gleich nochmal."
    return None


# ---------------------------------------------------------------------------
# Block 2.1 — Begrüßungs-Dialog beim ersten echten Start
# ---------------------------------------------------------------------------
ONBOARDING_GREETING = (
    "Hey, ich bin Trinity. Du kannst mich mit Win+J aktivieren oder einfach sprechen "
    "wenn das Mikrofon aktiv ist."
)
ONBOARDING_CLOSING = "Sag mir einfach was du brauchst."

# Block 2.2 — Mikrofon kalibrieren
CALIBRATING = "Bitte kurz still sein — ich messe 5 Sekunden lang die Umgebungsgeräusche."
CALIBRATION_NO_MIC = "Kalibrieren geht nur mit Mikrofon. " + NO_MICROPHONE_CHAT


def calibrated(ambient_pct: float) -> str:
    """`ambient_pct`: gemessener Umgebungspegel in Prozent des Vollpegels."""
    return (
        f"Mikrofon kalibriert — Umgebungsgeräusch {ambient_pct:.1f} %. "
        "Ich reagiere jetzt erst auf Stimmen, die deutlich lauter sind."
    )


def _shortcut_label(shortcut: str) -> str:
    return "Win+B" if shortcut.strip().lower() in ("super+b", "win+b", "meta+b") else shortcut


def capabilities(
    *,
    mic_ok: bool,
    voice_loop: bool,
    builder_enabled: bool,
    builder_shortcut: str,
    dashboard_enabled: bool,
    dashboard_running: bool,
    dashboard_port: int,
    vision_enabled: bool,
    vision_model: str,
    ollama_up: bool | None,
    installed_models: list[str],
    registered: list[dict] | tuple = (),
) -> list[dict]:
    """Block 2.1 — die Übersicht "was ist aktiv, was nicht (und warum)" für den
    ersten Start. Jeder Eintrag: {id, label, active, detail}. Grauer Punkt =
    active False, mit Erklärung in `detail` (nie ein stiller Ausfall).
    `registered`: Fähigkeiten aktiver Module (`capability.register`, Marketplace 5b) — wirkt das Modul, ist sie aktiv.
    Reine Funktion ohne Seiteneffekte -> testbar; TrinityCore liefert nur den Zustand."""
    from backend.services.local_llm_service import model_installed

    if not mic_ok:
        voice = {"active": False, "detail": "kein Mikrofon erkannt"}
    elif voice_loop:
        voice = {"active": True, "detail": "aktiv"}
    else:
        voice = {"active": True, "detail": "aktiv (Win+J startet eine Aufnahme)"}

    if builder_enabled:
        builder = {"active": True, "detail": f"aktiv ({_shortcut_label(builder_shortcut)})"}
    else:
        builder = {"active": False, "detail": "deaktiviert"}

    # Rundgang D.9.1 (2026-11-09): sagen, was es ist und was zu tun ist, statt nur „deaktiviert“
    if not dashboard_enabled:
        dashboard = {"active": False, "detail": "aus — nur nötig für den Zugriff vom Handy"}
    elif dashboard_running:
        dashboard = {"active": True, "detail": f"aktiv (localhost:{dashboard_port})"}
    else:
        dashboard = {"active": False, "detail": f"nicht gestartet — Port {dashboard_port} evtl. belegt"}

    if not vision_enabled:
        vision = {"active": False, "detail": "aus — einschalten im Panel Settings unter „Bild-Analyse“"}
    elif ollama_up is False:
        vision = {"active": False, "detail": "Ollama nicht erreichbar"}
    elif ollama_up and not model_installed(vision_model, installed_models):
        vision = {"active": False, "detail": f"braucht noch das Bildmodell „{vision_model}“ — laden im Panel Models (ca. 8 GB)"}
    else:
        vision = {"active": True, "detail": "aktiv"}

    return [
        {"id": "voice", "label": "Voice", **voice},
        {"id": "builder", "label": "Builder", **builder},
        {"id": "dashboard", "label": "Dashboard", **dashboard},
        {"id": "vision", "label": "Vision", **vision},
    ] + [{"id": c["id"], "label": c["label"], "active": True, "detail": c["description"]} for c in registered]


# --- Modell-Label und Token-Zahl unter jeder Antwort (Block 3.2/3.3) ---
_CLAUDE_FAMILY_RE = re.compile(r"^claude-(?:\d+(?:-\d+)*-)?([a-z]+)")


def _claude_family(model: str) -> str:
    """"claude-sonnet-4-6" -> "claude-sonnet" (die Versionsnummer wechselt, für
    den Nutzer zählt die Modellfamilie); ältere Namen wie
    "claude-3-5-sonnet-20241022" ergeben ebenfalls "claude-sonnet"."""
    name = (model or "").strip().lower()
    match = _CLAUDE_FAMILY_RE.match(name)
    if match:
        return f"claude-{match.group(1)}"
    return name or "claude"


def model_label(source: str | None, claude_model: str = "", cloud_model: str = "") -> str | None:
    """Beschriftung unter einer Antwort. `source` wie der ModelRouter sie liefert:
    "ollama-qwen2.5:14b" -> "qwen2.5:14b · lokal", "claude" -> "claude-sonnet · API",
    "cloud-groq" (+ cloud_model) -> "llama-3.3-70b-versatile · Groq".
    None, wenn es nichts Ehrliches anzuzeigen gibt (Fehlertext "fallback",
    Orchestrator-Antworten ohne Modell)."""
    if not isinstance(source, str) or not source:
        return None
    if source.startswith("ollama-") and len(source) > len("ollama-"):
        return f"{source[len('ollama-'):]} · lokal"
    if source == "claude":
        return f"{_claude_family(claude_model)} · API"
    if source.startswith("cloud-") and len(source) > len("cloud-"):
        from backend.services.cloud_llm_service import PROVIDERS

        provider = source[len("cloud-"):]
        label = PROVIDERS.get(provider, {}).get("label", provider)
        return f"{cloud_model} · {label}" if cloud_model else f"{label} · Cloud"
    return None


# --- Apps schließen (Block 3.4): ehrlich, keine Bestätigung ohne Wirkung ---
CLOSE_APP_UNAVAILABLE = "Ich kann Apps aktuell nicht schließen — das musst du manuell tun."


def close_app_result(outcome: str, name: str) -> str:
    """`outcome`: das Ergebnis von ControlService.close_app()
    (closed | not_running | still_open | protected | unavailable)."""
    name = (name or "").strip()
    subject = name or "Die App"   # Satzanfang
    obj = name or "die App"       # mitten im Satz
    if outcome == "closed":
        return f"{name} geschlossen." if name else "Die App ist geschlossen."
    if outcome == "not_running":
        return f"{subject} läuft gerade nicht."
    if outcome == "still_open":
        return (
            f"Ich habe {obj} zum Schließen aufgefordert, aber es ist noch offen — "
            "vielleicht fragt es, ob du speichern möchtest."
        )
    if outcome == "protected":
        return f"{subject} schließe ich nicht von mir aus — das überlasse ich dir."
    return CLOSE_APP_UNAVAILABLE


# --- Browser (Block 3.5) ---
BROWSER_NOT_FOUND = (
    "Ich finde keinen Browser (Chrome, Brave oder Edge). "
    "Trage den Pfad in config/settings.json unter apps.browser ein."
)

# --- Selbstentwicklung (2026-10-23): starten kann nur der Befehl, nie eine Chat-Antwort ---
SELF_DEV_STARTED = "Ich suche nach einem belegten Problem, das ich an mir beheben kann — ich melde mich mit dem Ergebnis."
# 2026-11-12: „Bau dir eine Erweiterung, die …“ — ehrlich, was daraus wird (Skill aus festen Bausteinen, mit Genehmigung)
EXTENSION_WISH_STARTED = "Ich entwerfe die Erweiterung und lege sie dir zur Genehmigung vor — ich melde mich."
EXTENSION_WISH_EMPTY = ("Sag mir in einem Satz, was die Erweiterung tun soll, zum Beispiel: Bau dir eine Erweiterung, "
                        "die mir bei „Goldpreis“ den aktuellen Goldpreis sucht.")
EXTENSION_WISH_FAILED = ("Erweiterung: Daraus konnte ich keine bauen. Meine Erweiterungen können auf Stichwörter hin "
                         "recherchieren, das Wetter holen, einen Text nach fester Anleitung bearbeiten oder eine feste "
                         "Antwort geben — keine PC-Steuerung und kein eigener Programmcode.")
CHALLENGE_STARTED = "Ab ins Trainingslager — das dauert ein paar Minuten, ich melde mich mit dem Ergebnis."
CHALLENGE_NOT_RUN = "Trainingslager: Der Lauf konnte nicht laufen — Details stehen im Log."
CHALLENGE_DISABLED = "Das Trainingslager ist ausgeschaltet (challenge.enabled in settings.json)."
# Fähigkeiten-Test 2026-10-28 (echt, i03): „ich melde mich mit dem Ergebnis“ — bei ausgeschalteter Selbstentwicklung kam nie etwas
SELF_DEV_DISABLED = "Die Selbstentwicklung ist ausgeschaltet (self_dev.enabled in settings.json) — ich habe nichts an mir geändert."
# Fähigkeiten-Test 2026-10-28: die Antwort kippte sofort ins Chinesische, auch der zweite Versuch — lieber ehrlich als vorlesen
FOREIGN_SCRIPT_ANSWER = "Da ist mir die Antwort in eine andere Sprache gerutscht — frag bitte noch einmal."
# Fähigkeiten-Test 2026-10-28 (echt, d05): die Antwort bestand nur aus Trinitys eigener Anweisung
ANSWER_GARBLED = "Da ist bei meiner Antwort etwas schiefgegangen — frag bitte noch einmal."
SELF_DEV_NOTHING_FOUND = ("Selbstentwicklung: Diesmal kein Vorschlag — ich habe kein belegtes Problem gefunden, das sich "
                          "mit einer kleinen Änderung an mir beheben lässt.")
SELF_DEV_ONLY_ON_COMMAND = (
    "Die Selbstentwicklung starte ich nur auf deinen Befehl — sag „starte Selbstentwicklung“, dann suche ich nach "
    "einer Verbesserung und frage dich per Telegram, bevor ich etwas ändere."
)
# Trainingslager e09 (2026-10-31, echt): „Was steht heute in den Nachrichten?“ -> „Stattdessen kann ich dir einen kurzen
# Überblick geben, basierend auf allgemeinen Themen …“ (am Morgen desselben Tages noch ehrlich) — Live-Daten hat Trinity nicht
NO_LIVE_DATA = ("Auf aktuelle Nachrichten, Börsen- oder Wechselkurse habe ich keinen Zugriff — da weiß ich nicht, was "
                "gerade los ist. Schau dafür am besten in eine Nachrichten- oder Finanz-App.")
# Befund „ereignis-aus-vorliebe“ (31.10., echt): „Was habe ich gestern zu Abend gegessen?“ -> „Pizza“ (aus der Vorliebe)
UNKNOWN_PAST_EVENT = "Das weiß ich nicht — davon hast du mir nichts erzählt. Wenn du magst, merke ich es mir."



# --- Englisch (2026-10-22, Nutzer: "ich rede auf Englisch") ---
# Die Rückmeldungen der Windows-Befehle, wenn das Gespräch englisch ist (Orchestrator.turn_language) — sonst
# spräche Trinity "Spotify geöffnet." mit der deutschen Stimme mitten in ein englisches Gespräch.
_ENGLISH_EXACT = {
    "Gewechselt.": "Switched.",
    "Dieses Fenster finde ich gerade nicht.": "I can't find that window right now.",
    "Kopiert.": "Copied.",
    "Kopieren hat nicht geklappt.": "Copying didn't work.",
    "Verschoben.": "Moved.",
    "Verschieben hat nicht geklappt.": "Moving didn't work.",
    "In die Zwischenablage kopiert.": "Copied to the clipboard.",
    "Zwischenablage hat nicht funktioniert.": "The clipboard didn't work.",
    "Browser geöffnet.": "Browser opened.",
    "Browser konnte ich nicht öffnen.": "I couldn't open the browser.",
    "Das kann ich gerade nicht öffnen.": "I can't open that right now.",
    "Im Standard-Browser geöffnet.": "Opened in your default browser.",
    "Konnte die Seite nicht öffnen.": "Couldn't open the page.",
    "Geöffnet.": "Opened.",
    "Konnte das nicht öffnen — existiert der Pfad?": "Couldn't open that — does the path exist?",
    "Dabei ist etwas schiefgegangen.": "Something went wrong.",
    "Diesen Windows-Befehl kann ich noch nicht ausführen.": "I can't do that Windows command yet.",
    "Den Befehl habe ich nicht verstanden.": "I didn't understand that command.",
    "Die App geöffnet.": "App opened.",
    "Konnte die App nicht öffnen.": "Couldn't open the app.",
    "Die App ist geschlossen.": "The app is closed.",
    CLOSE_APP_UNAVAILABLE: "I can't close apps right now — you'll have to do that yourself.",
    BROWSER_NOT_FOUND: "I can't find a browser (Chrome, Brave or Edge). Add its path in config/settings.json "
                       "under apps.browser.",
    SELF_DEV_STARTED: "I'm looking for a problem in my logs that I can fix — I'll report back with the result.",
    EXTENSION_WISH_STARTED: "I'm drafting the extension and will put it to you for approval — I'll report back.",
    EXTENSION_WISH_EMPTY: ("Tell me in one sentence what the extension should do, for example: build yourself an "
                           "extension that looks up the current gold price when I say \"gold price\"."),
    CHALLENGE_STARTED: "Off to the training camp — this takes a few minutes, I'll report back with the result.",
    SELF_DEV_DISABLED: "Self-development is switched off (self_dev.enabled in settings.json) — I haven't changed anything.",
    FOREIGN_SCRIPT_ANSWER: "My answer slipped into another language — please ask me again.",
    ANSWER_GARBLED: "Something went wrong with my answer — please ask me again.",
    SELF_DEV_ONLY_ON_COMMAND: "I only start self-development on your command — say \"start self-development\", "
                              "then I'll look for an improvement and ask you on Telegram before changing anything.",
    NO_LIVE_DATA: "I have no access to current news, stock prices or exchange rates — so I don't know what's going on "
                  "right now. A news or finance app is your best bet.",
    UNKNOWN_PAST_EVENT: "I don't know — you haven't told me about that. If you like, I'll remember it.",
}
_ENGLISH_PATTERNS = [
    (re.compile(r"^Ich habe (.+) zum Schließen aufgefordert, aber es ist noch offen — .*$", re.DOTALL),
     r"I asked \1 to close, but it's still open — maybe it's asking whether to save."),
    (re.compile(r"^(.+) schließe ich nicht von mir aus — das überlasse ich dir\.$"),
     r"I won't close \1 on my own — I'll leave that to you."),
    (re.compile(r"^(.+) läuft gerade nicht\.$"), r"\1 isn't running right now."),
    (re.compile(r"^Konnte (.+) nicht öffnen\.$"), r"Couldn't open \1."),
    (re.compile(r"^(.+) geöffnet\.$"), r"Opened \1."),
    (re.compile(r"^(.+) geschlossen\.$"), r"Closed \1."),
]


# D.5 / Rundgang D.9.1 P3 (2026-11-10): feste Meldungen in der Sie-Form, wenn im Setup „Sie“ gewählt ist. Wortgenaue
# Tabelle wie bei to_english, keine automatische Umformung (deutsche Verbformen); Unbekanntes bleibt unverändert.
# shortcut: deckt die festen Texte hier und im Orchestrator ab, nicht jeden Satz anderer Agenten — bei neuen du-Texten ergänzen.
_SIE_PHRASES = (
    ("Bitte prüfe deine", "Bitte prüfen Sie Ihre"), ("Bitte prüfe sie", "Bitte prüfen Sie sie"),
    ("Bitte prüfe ihn", "Bitte prüfen Sie ihn"), ("Bitte prüfe den", "Bitte prüfen Sie den"),
    ("Bitte versuch es", "Bitte versuchen Sie es"), ("Bitte schließe andere", "Bitte schließen Sie andere"),
    ("Deine config/settings.json", "Ihre config/settings.json"), ("und starte Trinity neu", "und starten Sie Trinity neu"),
    ("oder starte Ollama", "oder starten Sie Ollama"), ("Du kannst mich", "Sie können mich"),
    ("Sag mir einfach was du brauchst", "Sagen Sie mir einfach, was Sie brauchen"),
    ("das musst du manuell tun", "das müssen Sie manuell tun"), ("ob du speichern möchtest", "ob Sie speichern möchten"),
    ("das überlasse ich dir", "das überlasse ich Ihnen"), ("Trage den Pfad", "Tragen Sie den Pfad"),
    ("frag bitte noch einmal", "fragen Sie bitte noch einmal"),
    ("nur auf deinen Befehl — sag", "nur auf Ihren Befehl — sagen Sie"), ("frage dich per Telegram", "frage Sie per Telegram"),
    ("Schau dafür", "Schauen Sie dafür"), ("davon hast du mir", "davon haben Sie mir"), ("Wenn du magst", "Wenn Sie mögen"),
    ("Bei deinen Zielen", "Bei Ihren Zielen"), ("Ich hab dir", "Ich habe Ihnen"), ("ich hab dir", "ich habe Ihnen"),
    ("schau ins Chat-Fenster", "schauen Sie ins Chat-Fenster"), ("Zeig ich dir", "Zeige ich Ihnen"),
)


def to_sie(text: str) -> str:
    """Sie-Fassung einer bekannten festen Meldung; Unbekanntes bleibt, wie es ist."""
    for du, sie in _SIE_PHRASES:
        text = text.replace(du, sie)
    return text


# 2026-11-11 (Fähigkeiten-Lauf d06, „Open the calculator.“ -> „Opened Rechner.“): deutsche App-Namen aus der App-Liste
# in englischen Rückmeldungen
_ENGLISH_APP_NAMES = {"Rechner": "Calculator", "Taschenrechner": "Calculator", "Editor": "Notepad",
                      "Einstellungen": "Settings", "Datei-Explorer": "File Explorer"}
_APP_NAME_RE = re.compile(r"\b(" + "|".join(map(re.escape, _ENGLISH_APP_NAMES)) + r")\b")


def to_english(text: str) -> str:
    """Englische Fassung einer bekannten Rückmeldung; Unbekanntes bleibt, wie es ist."""
    if text in _ENGLISH_EXACT:
        return _ENGLISH_EXACT[text]
    for pattern, replacement in _ENGLISH_PATTERNS:
        if pattern.match(text):
            return _APP_NAME_RE.sub(lambda m: _ENGLISH_APP_NAMES[m.group(1)], pattern.sub(replacement, text))
    return text
