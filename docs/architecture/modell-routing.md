> Ausgelagert aus `TRINITY_Zieldatei.md` v5.4, Anhang A (Stand Commit 3c1e6d9), am 2026-11-16 nach Nutzer-Entscheidung OE-4 (`docs/architecture/v6-abgleich.md`). Wortlaut unverändert. Verweise auf Abschnitte meinen die Zieldatei; bei Konflikten gilt die Zieldatei.

# Anhang A — Modell-Routing: Ziel-Architektur und Freigaben

> Ausgelagert ursprünglich aus der Zieldatei v4.0 (Abschnitt "Ziel-Architektur — Modell-Routing"), um die Freigaben je Aufgabentyp aus S1.6 ergänzt, jetzt als Anhang in dieser Datei.
> **Status:** Vorbelegung des Setup-Wizards ab Standardversion 1.0, kein Zwang. Der Nutzer kann jeden Slot ändern (Zieldatei 4.3).
> **Wichtig:** Alle Modell- und Anbieternamen sind Kandidaten aus dem Entwurf. Sie sind nicht garantiert verfügbar, kostenlos oder für die Aufgabe geeignet. Verfügbarkeit, Preis, Limits und Free-Tier-Status werden zur Laufzeit geprüft. Externe Leistungswerte gelten als unbestätigt.
> **Standard-Betriebsmodell ist Lokal** (Zieldatei 1.1). Alles unten, was einen externen Anbieter nennt, ist nur nach aktivem Opt-in des Nutzers und nur durch die Datenschleuse wirksam.

## A.0 Übersicht

```
                               ┌─ [ 0. Sprache (STT / TTS) ] ──> Faster-Whisper & Kokoro-82M (en) / pyttsx3 (de) (Lokal)
                               ├─ [ 1. Orchestration & Local ] ─> Qwen 2.5 7B Instruct (Lokal)
                               ├─ [ 2. Code & Software ] ───────> Poolside Laguna S 2.1 (OpenRouter Free)
DEINE EINGABE (STT/Text) ──────┼─ [ 3. Riesige Kontexte/Bilder] ─> Gemini Flash, aktuell gemini-flash-latest (Google AI Studio)
                               ├─ [ 4. Deep Research & Logik ] ─> DeepSeek-R1 (OpenRouter, 2026-10-22 nicht gratis)
                               ├─ [ 5. Echtzeit-Eilfragen ] ────> openai/gpt-oss-120b (Groq Free)
                               └─ [ 6. Spezial-Gimmicks ] ──────> Liquid LFM / Respan / Inception (OpenRouter)
```

## A.1 Freigaben je Aufgabentyp (Entscheidung vom 2026-10-22)

Maßgeblich ist die Tabelle in Zieldatei 4.5. Hier die Zuordnung zu den Kandidaten der Vorbelegung:

| Aufgabentyp | Erlaubter Inhalt | Erlaubtes Ziel (Voreinstellung) | Opt-in |
|---|---|---|---|
| Selbstentwicklung / Code | Datei-Übersicht und betroffene Funktion | Code-Spezialist (Klasse 2) | ja |
| Recherche | nur die Suchfrage | Reasoning-Spezialist (Klasse 4) | ja |
| Gespräch | Gesprächstext, ohne Gedächtnis-Inhalte, außer ausdrücklich freigegeben | nur Groq (Klasse 5) | ja |
| Ganze Repositories | Repository-Inhalt nach Prüfung durch die Schleuse | nur Gemini (Klasse 3) | ja |

Vorher greifen immer die festen Regeln der Schleuse: Schlüssel, Tokens, Pfade, Vault und `settings.json` verlassen den Rechner nie. Danach darf ein lokales Modell auf das Nötigste kürzen. Es ist nie der alleinige Schutz.

Zum Direktweg „Gespräch → Groq“ und zum späteren Aufgabentyp „Sprachausgabe“ siehe den Abgleich in 4.5 und Anhang D (D.2, D.7).

## A.2 Lokale Sprachverarbeitung (STT / TTS)

- **STT:** faster-whisper (small / medium). Läuft lokal im VRAM (ca. 1–2 GB). Wandelt gesprochene Sprache (Deutsch/Englisch) schnell und ohne Cloud-Latenz in Text um.
- **TTS:** kokoro-onnx (82M). Natürliche Sprachausgabe, läuft auf CPU/GPU und verbraucht fast keinen VRAM. Ist (2026-11-07): kokoro spricht englische Antworten (`af_heart`), deutsche Antworten gehen über pyttsx3, weil kokoro auf Deutsch schlechter verständlich war. XTTS ist optional (nur Prozessor, ~20 s je Antwort).

## A.3 Orchestrator und privates Basis-Modell

- **Hauptmodell:** Qwen 2.5 7B Instruct (lokal via Ollama / llama-cpp). Entscheidet, welcher Task an welchen Spezialisten geht. Erstellt JSON/Function Calling, filtert sensible Daten und beantwortet kleine Alltagsfragen direkt offline. VRAM-Bedarf ca. 5–6 GB. Ist (2026-11-07): Keine Konfiguration nutzt `qwen2.5:14b` mehr.
- **Backup (lokal):** Llama 3.1 8B Instruct. Stark bei Prompt- und System-Rollen-Einhaltung, zweites lokales Vergleichsmodell.

## A.4 Spezialisten (externe Kandidaten, nur nach Opt-in)

**Code und Software-Entwicklung**

- Hauptmodell: Poolside Laguna S 2.1 (OpenRouter Free). Agentisches Coding, Multi-File-Abhängigkeiten, Unit-Tests, hartnäckige Bugs.
- Backup: Mistral Codestral (Mistral Free Tier) oder Cohere North Mini Code (OpenRouter Free).
- Ist (2026-11-07): Kette Laguna S 2.1 → Laguna XS 2.1 → North Mini Code → lokal `qwen2.5:7b`. North Mini Code am 2026-10-22 gemessen, Codestral nicht eingebunden.

**Riesige Kontexte, Multimodalität und Dokumente**

- Hauptmodell: Gemini Flash (Google AI Studio Free), aktuell `gemini-flash-latest`. Gemini 2.5 Flash ist seit 2026-09-26 für neue Nutzer abgeschaltet. Kontextfenster 1M+ Tokens: Repositories, PDF-Bücher, Audio, Screenshots, Screen-Videos.
- Backup: Gemini 1.5 Pro (Google AI Studio Free), Verfügbarkeit ungeprüft. Tieferes Kontextverständnis (2M Tokens) für schwere Dokumentenanalysen.

**Deep Research und komplexe Logik**

- Hauptmodell: DeepSeek-R1 (OpenRouter Free / Groq Free). Reasoning mit Chain-of-Thought: Algorithmen, Mathematik, Recherche. Ist (2026-11-07): Auf OpenRouter war DeepSeek-R1 am 2026-10-22 nicht gratis. Die Rolle ist aus; Recherche läuft über Wikipedia und das lokale Modell.
- Backup: Qwen 2.5 Max / Qwen3 Reasoning (OpenRouter Free).

**Echtzeit-Eilfragen und Voice-Antworten**

- Hauptmodell: `openai/gpt-oss-120b` (Groq Free, Nutzer-Entscheidung 2026-10-22). Hohe Token-Rate, verhindert Pausen im Sprachchat. Llama 3.3 70B und Mixtral 8x7B bietet Groq nicht mehr an (HTTP 404, 2026-10-22).
- Backup: lokal (`qwen2.5:7b`).

**Spezial- und "Gimmick"-Modelle**

- Liquid AI LFM 2.5 (OpenRouter Free): strukturierte JSON-Daten aus Freitext. Am 2026-10-22 gratis gelistet.
- Respan Behavioral Eval (OpenRouter Free): Analyse von Unterhaltungen, Tonfall und Prompts vor dem Absenden. Am 2026-10-22 nicht auf OpenRouter gelistet.
- Inception / Mercury Decide (OpenRouter Free): Wahrscheinlichkeiten und Unsicherheiten für Entscheidungen. Am 2026-10-22 nicht gratis.
- Ist (2026-11-07): Die Rollen `extract`, `evaluate` und `decide` sind aus und haben kein Modell.

## A.5 Zugänge (Key-Slots in der Standardversion)

Drei Schlüssel für die Vorbelegung: Google AI Studio (Gemini), OpenRouter (Code, Reasoning, Spezialmodelle), Groq (Eilfragen und Gespräch). Weitere Slots (z. B. Claude, OpenAI) legt der Nutzer selbst an. Ein leerer Slot bedeutet: Anbieter aus, kein Fehler, kein automatischer Wechsel (Regel ⑤).

## A.6 Betriebsregeln (OpenRouter Free, S1.7)

- Nur `:free`-Modelle. Limit sind Anfragen pro Zeit (20/min, 1.000/Tag laut Nutzer-Account).
- Lokaler Tageszähler, Pause bei Limit, kein Retry-Sturm, Modellliste abfragen statt feste Namen, lokaler Fallback nur wenn freigegeben.
- Keine Zusatz-Accounts.
