"""
Orchestrator — Intent-Routing für den Voice Loop (siehe CLAUDE.md
"Orchestrator + Intent-Routing").

Intents: chat / remember / code / builder / windows / email / briefing / stage / self_dev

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
- `builder`: öffnet das TrinityOS-Builder-Fenster (Zieldatei Block 4, GATE
  "Builder aus Chat aufrufbar") — der Orchestrator selbst kennt Electron
  nicht, `handle_builder()` liefert nur die gesprochene Bestätigung;
  TrinityCore.process_turn() broadcastet zusätzlich `type:'open_builder'`,
  das die Electron-Seite (app.js) tatsächlich öffnet (identischer Pfad wie
  der bestehende "3D Builder"-Button, siehe electron/main.js openBuilder()).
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

Intent-Erkennung ist bewusst reine Keyword-Heuristik, kein LLM-Call — schnell
und deterministisch für den Normalfall. Nur die eigentliche Windows-Befehls-
Interpretation (WAS genau soll geöffnet/verschoben werden) und die Code-
Generierung selbst brauchen das LLM, weil natürliche Sprache zu variabel für
feste Keywords ist.
"""
from __future__ import annotations

import json
import logging
import re

logger = logging.getLogger("trinity.orchestrator")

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
    "builder": [
        "öffne den builder", "oeffne den builder", "zeig mir den builder",
        "zeig den builder", "zeig mir den graphen", "zeig den graphen",
        "3d builder", "trinityos builder", "öffne den 3d-graphen", "oeffne den 3d-graphen",
    ],
    # Muss vor "windows" geprüft werden — "starte selbstentwicklung" enthält
    # sonst das windows-Schlüsselwort "starte" und würde falsch klassifiziert.
    "self_dev": [
        "starte selbstentwicklung", "selbstentwicklung starten", "starte die selbstentwicklung",
        "prüf dich selbst", "pruef dich selbst", "überprüf dich selbst", "ueberpruef dich selbst",
        "verbessere dich selbst", "verbessere dich", "optimier dich selbst", "optimiere dich selbst",
        "such nach verbesserungen", "suche nach verbesserungen", "selbst-optimierung starten",
        "such nach einem verbesserungsvorschlag", "mach einen verbesserungsvorschlag",
    ],
    "windows": [
        "öffne", "oeffne", "starte", "wechsle zu", "zeig mir", "kopiere",
        "verschiebe", "browser auf", "google auf",
    ],
    "email": ["e-mail", "email", "mails"],
    "briefing": ["briefing", "was steht heute an", "tageszusammenfassung"],
    "stage": ["projiziere", "zeig auf dem bildschirm", "auf den monitor"],
}

WINDOWS_ACTIONS = {"open_app", "switch_window", "copy_file", "move_file", "clipboard_set", "open_browser"}

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def classify_intent(text: str) -> str:
    lowered = text.lower()
    for intent, keywords in INTENT_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return intent
    return "chat"


class Orchestrator:
    def __init__(self, model_router, memory_service, windows_agent):
        self.router = model_router
        self.memory = memory_service
        self.windows_agent = windows_agent

    # ------------------------------------------------------------------
    def handle_remember(self, text: str) -> str:
        fact = text
        for kw in INTENT_KEYWORDS["remember"]:
            idx = text.lower().find(kw)
            if idx != -1:
                fact = text[idx + len(kw):].strip(" ,:.")
                break
        if not fact:
            return "Ich habe nicht verstanden, was ich mir merken soll."

        try:
            self.memory.append_fact(fact)
            logger.info("Fakt gemerkt: %s", fact)
            return f"Gemerkt: {fact}"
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
        system_prompt = (
            "Du bist Trinitys Coding-Agent. Schreibe, erkläre oder debugge "
            "Code klar und knapp. Nutze Markdown-Codeblöcke wo sinnvoll — "
            "das hier wird nur im Text-Chat angezeigt, nicht vorgelesen. "
            "Steig direkt mit der Sache ein, kein 'Gerne!', kein "
            "'Natürlich!', kein 'Selbstverständlich' am Anfang."
        )
        result = self.router.ask(system_prompt, [{"role": "user", "content": text}], task_type="code")
        chat_text = result["text"].strip() or "Dazu ist mir gerade kein Code eingefallen."
        return {
            "chat": chat_text,
            "speech": "Ich hab dir Code geschrieben — schau ins Chat-Fenster.",
        }

    # ------------------------------------------------------------------
    def handle_builder(self, text: str) -> str:  # noqa: ARG002
        """Reine Bestätigung — das eigentliche Öffnen passiert per
        `type:'open_builder'`-Broadcast in TrinityCore.process_turn(), siehe
        Modul-Docstring oben."""
        return "Öffne den Builder."

    # ------------------------------------------------------------------
    def handle_self_dev(self, text: str) -> str:  # noqa: ARG002
        """Reine Bestätigung — der eigentliche Zyklus läuft nicht-blockierend
        über TrinityCore.trigger_self_dev_cycle(), siehe Modul-Docstring
        oben. Ob überhaupt etwas passiert (self_dev.enabled), entscheidet
        sich dort — hier gibt es bewusst keinen Zugriff auf den Enabled-
        Status, um die Trennung Orchestrator (kennt kein TrinityCore) /
        TrinityCore (kennt Electron/Broadcast/self_dev) nicht aufzuweichen."""
        return "Ich schau mir an, ob mir was zur Verbesserung einfällt — melde mich, falls ja."

    # ------------------------------------------------------------------
    def handle_windows(self, text: str) -> str:
        parse_prompt = (
            "Du bist ein Befehls-Parser für Windows-Steuerung. Analysiere den "
            "folgenden Nutzer-Befehl und gib AUSSCHLIESSLICH ein einzeiliges "
            "JSON-Objekt zurück (keine Erklärung, kein Markdown, keine "
            "Code-Fences) mit den Feldern 'action' und 'args'. Erlaubte "
            "actions: open_app (args: name), switch_window (args: title), "
            "copy_file (args: src, dst), move_file (args: src, dst), "
            "clipboard_set (args: text), open_browser (args: url). Passt der "
            "Befehl zu keiner Aktion, gib {\"action\": \"unknown\"} zurück."
        )
        result = self.router.ask(parse_prompt, [{"role": "user", "content": text}], task_type="code")
        raw = result["text"].strip()

        fence_match = _JSON_FENCE_RE.search(raw)
        if fence_match:
            raw = fence_match.group(1).strip()

        try:
            parsed = json.loads(raw)
            action = parsed.get("action", "unknown")
            args = parsed.get("args", {}) or {}
        except (json.JSONDecodeError, AttributeError) as exc:
            logger.warning("Windows-Befehl konnte nicht geparst werden (%s): %r", exc, raw)
            return "Den Befehl habe ich nicht verstanden."

        if action not in WINDOWS_ACTIONS:
            return "Diesen Windows-Befehl kann ich noch nicht ausführen."

        return self._execute_windows_action(action, args)

    def _execute_windows_action(self, action: str, args: dict) -> str:
        agent = self.windows_agent
        try:
            if action == "open_app":
                ok = agent.open_app(args.get("name", ""))
                return f"{args.get('name', 'Die App')} geöffnet." if ok else f"Konnte {args.get('name', 'die App')} nicht öffnen."
            if action == "switch_window":
                ok = agent.switch_to_window(args.get("title", ""))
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
        except Exception as exc:  # noqa: BLE001 — Regel 4: nie crashen
            logger.error("Windows-Aktion '%s' fehlgeschlagen: %s", action, exc)
            return "Dabei ist etwas schiefgegangen."
        return "Diesen Windows-Befehl kann ich noch nicht ausführen."

    # ------------------------------------------------------------------
    def handle_email(self, text: str) -> str:  # noqa: ARG002
        return "E-Mail-Funktionen sind noch nicht eingerichtet — es fehlt der Gmail-Zugang."

    def handle_briefing(self, text: str) -> str:  # noqa: ARG002
        return "Das Morning Briefing ist in dieser Version noch nicht eingerichtet."

    def handle_stage(self, text: str) -> str:  # noqa: ARG002
        return "Projektion auf einen zweiten Bildschirm gibt es in dieser Version noch nicht."
