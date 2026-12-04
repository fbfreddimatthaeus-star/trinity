# TRINITY — Claude Code Projektanker (Clean Restart)

> Neue Session: Lies diese Datei + STATUS.md. Fasse in 3 Sätzen zusammen was fertig ist, was offen ist, und womit du anfängst. Dann arbeite ohne weitere Bestätigung.

---

Arbeitsweise: ein Auftrag, ein Durchlauf. Klärungsfragen nur am Anfang, danach selbstständig arbeiten, nach jedem Schritt testen, committen, dokumentieren und pushen. Details: Abschnitt „Arbeitsanweisungen für Claude Code“ unten (aus TRINITY_Zieldatei.md, Anhang C).

## Projekt-Übersicht

Persönlicher KI-Assistent als Windows Desktop-App. Electron Frontend + Python Backend via WebSocket. Voice-First — Trinity hört dauerhaft zu, antwortet natürlich, handelt proaktiv. Kein Wake-Word nötig nach dem ersten Start. Immer präsent, nie im Weg.

---

## Stack (nie ändern ohne explizite Anweisung)

- **Frontend:** Electron (Windows), HTML/CSS/JS, Standard-Design Titanium Copper (Grund #10100F, Fläche #191816, Text #ECE8E1, Akzent #C68D61 nur für Bedeutung; Inter für Text, Geist Mono für Zahlen und Code). Andere Paletten (Graphit Salbei, Mitternacht Indigo, Glut) bleiben im Panel „Aussehen“ wählbar.
- **Backend:** Python 3.11+, venv, WebSocket Server localhost:8765
- **KI:** Lokaler Orchestrator entscheidet, kostenlose APIs als Spezialisten (OpenRouter, Gemini, Groq), siehe “Ziel-Architektur”. Anbindung nur über Cloud-Dienst mit Datenschleuse.
- **Lokales LLM (primär):** Qwen 2.5 7B Instruct via Ollama (Orchestrator)
- **Lokales LLM (Fallback 1):** Llama 3.1 8B als lokaler Vergleich.
- **Voice Out:** Piper (sherpa-onnx 1.x, Kerstin) für Deutsch, kokoro für Englisch, Windows-Stimme als Rückfall.
- **Voice In:** faster-whisper lokal — NUR über STTService. Silero-VAD aktiv gegen Halluzinationen. Deutsch/Englisch automatisch erkannt (`stt.language: auto`), Trinity antwortet in der gesprochenen Sprache
- **Wake-Word:** openwakeword "hey_jarvis" (kein vortrainiertes "Hey Trinity" verfügbar — Win+J als zuverlässiger Alternativweg)
- **Gedächtnis:** Obsidian Vault (direkter Dateizugriff, kein MCP-Prozess nötig)
- **Benachrichtigungen:** Telegram Bot API
- **Scheduler:** APScheduler
- **Browser-Steuerung:** Playwright
- **Fenster-Steuerung:** pygetwindow

---

## Ordnerstruktur (nicht abweichen)

```
trinity/
├── electron/
│   ├── main.js
│   ├── preload.js
│   ├── trinity-shell.js          # TrinityOS Shell (fullscreen overlay)
│   ├── trinity-display.js        # Ambient Display (oberer Monitor)
│   ├── provider-settings.js      # Models-Panel: prüft, was in settings.json geschrieben wird
│   ├── settings-io.js
│   ├── assets/
│   │   └── voices/               # Referenz-Audio (.wav) für XTTS Stimm-Klonen hier ablegen
│   └── renderer/
│       ├── index.html            # Haupt-HUD (Panels: panels.js, panel-models.js, panel-goals.js, …)
│       ├── shell.html            # TrinityOS Shell UI
│       └── display.html          # Ambient Display UI (builder-view.js)
├── backend/
│   ├── main.py
│   ├── run_supervised.py         # Neustart nach Absturz
│   ├── dashboard/                # Web-Dashboard http://trinity.local:8090 (Zieldatei Block 10)
│   ├── services/
│   │   ├── llm_service.py        # Claude (Regel 1)
│   │   ├── local_llm_service.py  # Ollama
│   │   ├── cloud_llm_service.py  # Cloud-Anbieter (OpenRouter, Gemini, Groq, …) — nur durch die Datenschleuse
│   │   ├── data_gate.py          # Datenschleuse (S1.6)
│   │   ├── specialists.py        # Spezialisten der Ziel-Architektur (Rollen, alles aus bis freigeschaltet)
│   │   ├── repo_context.py       # ganzes Repo als Kontext (nur für Gemini)
│   │   ├── language.py           # Deutsch/Englisch erkennen
│   │   ├── model_router.py
│   │   ├── decisions.py          # Jev (strukturierte Entscheidungen des lokalen Modells)
│   │   ├── fugu_router.py        # gelernter Router (Schatten-Modus)
│   │   ├── tts_service.py
│   │   ├── stt_service.py
│   │   ├── wake_word.py
│   │   ├── memory_service.py
│   │   ├── memory_guard.py       # RAM-Schutz
│   │   ├── self_optimize.py      # Vorschläge, Maßstab-Schutz
│   │   ├── code_gen_service.py   # Codegen der Selbstentwicklung
│   │   ├── change_check.py       # Wirkungsprüfung
│   │   ├── intent_probe.py       # Rauchtest neuer Intents
│   │   ├── challenge_service.py  # Trainingslager (Sandkasten-Lauf, Belege, Prüfung vor der Genehmigung)
│   │   ├── attachments.py        # Dateien im Chat (lesen, Auszug, Datei im Gespräch; große Dateien/Bilder über Gemini)
│   │   ├── codebase_rag.py
│   │   ├── windows_agent.py
│   │   ├── proactive_agent.py
│   │   ├── telegram_service.py
│   │   ├── token_log.py
│   │   ├── budget_guard.py
│   │   └── audio_cues.py
│   └── agents/
│       ├── orchestrator.py       # Intent-Routing (E-Mail/Briefing sind Handler hier)
│       ├── self_dev_orchestrator.py
│       ├── learn_agent.py
│       ├── goal_agent.py
│       ├── fugu_coordinator.py
│       └── web_research_agent.py
├── modules/                      # Gebündelte First-Party-Module (Themes, Stimmen, Gruppen)
├── docs/
│   ├── marketplace/              # Paketformat, Katalog-Pipeline, Teststrategie
│   ├── security/                 # Übersicht, Bedrohungsmodell, Prompt Injection, Vorfälle
│   ├── evals/                    # Offline-Eval-Suiten (z. B. Prompt Injection)
│   └── release/                  # Release-Checklisten und -Hinweise
├── tools/beta_scenarios/         # Prüf-Werkzeuge; linie_s/ = Benchmark, challenge/ = Trainingslager (gesperrt), marketplace_lab/ = Lab-Matrix
├── config/
│   ├── settings.json             # NICHT in Git
│   ├── settings.example.json
│   └── pronunciation_map.json    # Englische Wörter → phonetische Aussprache
├── memory/
│   ├── optimize_queue.json
│   └── versions/
├── logs/
│   ├── interactions.json
│   ├── tokens.json
│   └── budget_state.json
├── outputs/
├── STATUS.md
├── CLAUDE.md                     # Diese Datei — nicht ändern
└── .gitignore
```

---

## Architektur-Regeln (immer einhalten)

1. Alle Claude-Aufrufe NUR über `LLMService` — kein direkter API-Call in Agenten
2. Alle TTS-Ausgaben NUR über `TTSService` — kein direkter Piper/ElevenLabs-Call
3. Alle Interaktionen werden in `logs/interactions.json` geloggt
4. Jeder externe API-Call hat Try/Except mit Fallback — kein Absturz durch API-Ausfall
5. API-Keys NUR aus `config/settings.json` — nie hardcoden
6. Keine E-Mail wird ohne explizite Bestätigung gesendet
7. Log-Rotation: RotatingFileHandler 5MB × 7 Backups, ausgenommen das Audit-Protokoll (OE-13): nur Anhängen, keine Rotation, Aufbewahrung je Organisation
8. Obsidian Vault für Gedächtnis — nie rohe JSON-Dateien für Inhalte
9. Jedes Feature einzeln deaktivierbar via settings.json
10. Kein Absturz wenn Hardware fehlt (Webcam, Mikrofon, zweiter Monitor)
11. Jeder Aufruf an ein externes Modell läuft durch die Datenschleuse (`backend/services/data_gate.py`, S1.6): nie Schlüssel oder settings.json; Selbstentwicklung und Recherche nur bereinigt; Gespräche nur zu Groq (ohne Gedächtnis-Inhalte, außer `data_gate.conversation_memory`); ganze Repositories nur zu Gemini (Nutzer-Entscheidung 2026-10-22)

---

## Kontext-Aufbau für jeden Trinity-Call (nie anders implementieren)

```
[SYSTEM]     identity.md aus Obsidian — ~300 Tokens — nie komprimiert
[FAKTEN]     /Fakten/trinity-fakten.md — ~400 Tokens — nie komprimiert
[SESSION]    /Sessions/HEUTE.md komprimiert — ~200 Tokens
[AKTIV]      Letzte 8 Nachrichten — ~600 Tokens
GESAMT:      ~1.500 Tokens konstant
```

---

## Voice Loop — dauerhafter Gesprächsmodus

**Das ist das Herzstück. Hier lagen alle bisherigen Bugs. Genau so implementieren:**

```
START → STTService läuft in Endlosschleife
      → Silence Detection: unter 1.5s Stille wird ignoriert
      → Nach 1.5s Stille: Eingabe gilt als abgeschlossen → Backend verarbeitet
      → TTSService spricht Antwort
      → TTSService sendet `tts_done` Event via WebSocket
      → Backend empfängt `tts_done` → State = listening → STTService startet sofort neu
      → ZURÜCK ZU START
```

**State-Maschine (Electron zeigt diese States):**
- `idle` — Trinity wartet (gedämpfte Cyan Waveform)
- `listening` — Trinity hört zu (volle Cyan Waveform)
- `thinking` — Trinity verarbeitet (Pulsieren)
- `speaking` — Trinity spricht (weiße Waveform)

**Unterbrechung:** Wenn Trinity spricht und Nutzer anfängt zu reden → TTSService stoppt sofort → State wechselt zu `listening`

**Kritische Regel:** Der Loop darf NIE nach einer Antwort einfrieren. Nach jedem `tts_done` muss STTService neu starten. Alle State-Übergänge in `logs/interactions.json` loggen.

---

## Antwort-Verhalten (Two-Stage)

Trinity antwortet in zwei Stufen bei komplexen Fragen:

- **Stufe 1 (sofort):** 1 Satz, direkt. Kein "Natürlich!", kein "Gerne!", kein "Selbstverständlich"
- **Stufe 2 (nach 2-4s):** Vollständige Antwort, ruhig und durchdacht

Two-Stage aktiviert wenn: Frage länger als 8 Wörter ODER task_type `research`/`decision`/`code`
Two-Stage deaktiviert wenn: Frage kürzer als 8 Wörter ODER task_type `windows`/`remember`

Konfigurierbar: `response.two_stage_enabled` und `response.two_stage_word_threshold` in settings.json

---

## Persönlichkeit (in identity.md verankern)

- Trinity antwortet wie ein intelligenter Freund, nicht wie ein Assistent
- Kurze Sätze. Direkt zur Sache. Maximal 3-4 Sätze außer explizit mehr gewünscht
- Trinity darf widersprechen, eigene Meinung haben, Dinge hinterfragen
- Trinity stimmt nicht automatisch zu
- Keine SSML-Tags: keine Engine (pyttsx3, kokoro, XTTS) kennt sie, `<break …/>` wird vor Anzeige und Sprache entfernt — Pausen über Satzzeichen
- Gelegentliche Füllwörter: "Also...", "Ich würde sagen...", "Ehrlich gesagt..."

---

## ModelRouter — Routing-Logik

```
task_type = code                → Selbstentwicklung: Laguna S 2.1 → Laguna XS 2.1 → North Mini Code (OpenRouter Free, durch die Datenschleuse) → qwen2.5:7b lokal; Code im Chat: qwen2.5:7b lokal
task_type = reasoning (warum/wieso/erklär) → Groq openai/gpt-oss-120b wie kurze Wissensfragen, wenn nichts Persönliches (Nutzer-Entscheidung 2026-10-29); persönlich/Anschluss → qwen2.5:7b lokal
task_type = decision            → llama3.1:8b lokal
alle anderen                    → qwen2.5:7b lokal (Orchestrator)
lokaler Fehler/Timeout          → llama3.1:8b (Rückfall), danach Cloud nur wenn eingerichtet und von der Datenschleuse erlaubt
kurze Alltags-/Wissensfragen    → Groq openai/gpt-oss-120b (Ziel-Architektur Rolle 5, specialists.roles.fast), bei Fehler lokal
Persönliches, Trinity selbst,   → lokal mit Gedächtnis (specialists.fast_local_reason)
Gedächtnis, Anschlussfragen
Budget erschöpft                → keine Claude-Eskalation mehr heute (lokal weiter)
```

Timeout für lokale Modelle: 40s — danach automatische Eskalation

Spezialisten (`backend/services/specialists.py`, alles aus bis freigeschaltet): nur die Modelle der Ziel-Architektur — Code: Poolside Laguna S 2.1 / XS 2.1, Cohere North Mini Code (OpenRouter Free); große Kontexte/Repos: Gemini; Recherche: DeepSeek-R1 / Qwen3 (OpenRouter Free); Eilfragen: openai/gpt-oss-120b (Groq — Llama 3.3 70B bietet Groq nicht mehr an, Nutzer-Entscheidung 2026-10-22); Extraktion: Liquid LFM 2.5; Bewertung: Respan; Entscheidungen: Mercury. Ist ein Modell nicht (mehr) gratis gelistet, bleibt die Rolle lokal.

---

## TTS — Stimmen

- **Englische Antworten:** kokoro-onnx (82M, Prozessor) mit `tts.kokoro.voice_en` (Standard `af_heart`), satzweise, unterbrechbar. Gemessen 0 % Wortfehler (faster-whisper), ~1 s je Satz. Abschaltbar mit `tts.english_engine: "same"`.
- **Deutsche Antworten:** `tts.engine` — Standard `"piper"` (sherpa-onnx, Stimme Kerstin, `tts.piper.voice` = `de_DE-kerstin-low`), Rückfall ist die Windows-Stimme (pyttsx3). Optional `"pyttsx3"`, `"kokoro"` (deutsche Stil-Datei `.tts_models/kokoro-thorsten/thorsten.npy`, gemessen noch schlechter verständlich als pyttsx3) oder `"xtts"` (nur Prozessor, ~20 s je Antwort; Stimm-Klonen über `tts.speaker_wav`, Referenz-.wav in `assets/voices/`). PyTorch hat unter Windows kein ROCm.
- Fallback-Kette: gewählte Engine → Windows-Stimme (pyttsx3) → still. Piper- und kokoro-Dateien liegen in `.tts_models/` (nicht in Git).

Aussprache englischer Wörter in deutschen Antworten: Preprocessing via `config/pronunciation_map.json` — Mapping von englischen Begriffen zu phonetisch korrekter deutscher Schreibweise. Manuell erweiterbar. Gilt nicht für englische Antworten.

---

## Windows-Steuerung (WindowsAgent)

Intent `windows` — Keywords: "öffne", "starte", "wechsle zu", "zeig mir", "kopiere", "verschiebe"

Fähigkeiten:
- App öffnen: `subprocess` / `os.startfile`
- Fenster steuern: `pygetwindow`
- Dateien: `shutil`
- Browser: `playwright`
- Clipboard: `pyperclip`

Sicherheitsregel: Keine destruktiven Aktionen (löschen, formatieren) ohne Panel-Bestätigung

---

## TrinityOS Shell

Electron-Fenster das dauerhaft über dem Windows-Desktop liegt:
- Fullscreen, always-on-top, kein Rahmen, kein Taskbar-Eintrag
- Transparenter Hintergrund wo kein Trinity-Element liegt (`setIgnoreMouseEvents` mit `forward: true`)
- Hintergrund: #10100F (Titanium-Copper-Grund), ~95% opaque
- Aktivierbar via `shell_enabled: true` in settings.json
- Zeigt: Uhrzeit (Inter, oben rechts), Datum (Geist Mono), Waveform-Animation, HUD-Overlays statt Windows-Toasts

---

## Ambient Display (Oberer Monitor)

Separates Electron-Fenster (`trinity-display.js`) für zweiten Monitor:
- Start via `npm run display` oder `start-trinity-display.bat`
- Drei Modi: `ambient` (Standard), `builder` (Win+B), `stage` (Inhalte projizieren)
- Kugel-Animation die auf State reagiert (idle/listening/thinking/speaking)
- Vier Ecken: Uhr+Datum (oben links), Service-Status (oben rechts), Finanz (unten links), Kosten+Jobs (unten rechts)
- Inhalte auf Bildschirm 2 via WS-Typ `stage`: Bilder, URLs, Videos, Vault-Notes
- Farben: Grund #10100F, Fläche #191816, Text #ECE8E1, Akzent #C68D61

---

## Proaktives Verhalten (ProactiveAgent)

Trinity meldet sich von sich aus:
- Self-Optimize-Vorschlag vorhanden → erwähnt es morgens beim ersten Kontakt
- Budget-Warnung ausgelöst → erwähnt es beim nächsten Turn
- Letzte Interaktion vor mehr als 4h → "Ich bin noch da. Brauchst du was?"
- Neue Fakten extrahiert → kurze Bestätigung was gemerkt wurde

Proaktive Nachrichten: 1 Satz, nie während ein Turn läuft.
Konfigurierbar: `proactive.enabled` in settings.json

---

## Obsidian Vault Struktur

```
C:\Users\Frederik\trinity-vault\
├── identity.md              # ~300 Tokens, nie komprimiert, nie geändert durch Optimize
├── Fakten/
│   └── trinity-fakten.md    # ~400 Tokens, nie komprimiert
├── Sessions/
│   ├── HEUTE.md             # Aktuelle Session, wird komprimiert nach 10 Msgs
│   └── YYYY-MM-DD.md        # Archiv vergangener Sessions
├── Projekte/
├── Entscheidungen/
└── FAQs/
```

---

## Arbeitsanweisungen

- **Arbeite eine Phase vollständig durch** — frage nicht ob du weitermachen sollst
- **Teste jeden Service** bevor du zum nächsten gehst
- **Wenn etwas nicht funktioniert:** fix es, berichte danach kurz
- **Nach jedem abgeschlossenen Service:** STATUS.md updaten
- **Voice Loop zuerst testen:** 5 Zyklen hintereinander ohne manuellen Eingriff bevor du weiterbaust

---

## Arbeitsanweisungen für Claude Code (Zieldatei v5.2, Anhang C)

> Eingespielt am 2026-11-07 auf Nutzer-Anweisung, Wortlaut aus TRINITY_Zieldatei.md Anhang C.

**Grundhaltung: ein Auftrag, ein Durchlauf.** Claude Code arbeitet einen Auftrag am Stück ab, ohne Zwischenfragen, committet, dokumentiert und synchronisiert selbst. Der Nutzer wird nur am Anfang und am vereinbarten Ende gebraucht.

**Session-Start, immer:**

1. Lies CLAUDE.md, STATUS.md und TRINITY_Zieldatei.md.
2. Fasse in 3 Sätzen zusammen: was fertig ist, was offen ist, womit du weitermachst.
3. Stelle EINMAL gebündelt alle Klärungsfragen, die du für den ganzen Auftrag brauchst (maximal 6), jede mit einem Vorschlag als Standardantwort. Dazu gehören Freigaben, die später nötig werden könnten (Downloads, Keys, Hardware-Zugriff, externe Dienste). Antwortet der Nutzer nicht, gilt der Vorschlag. Bei allem Unumkehrbaren, Kostenpflichtigen oder Außenwirksamen ist der Standard "nicht tun". Schweigen ist nie Zustimmung.
4. Danach keine Rückfragen mehr, bis der Auftrag erledigt ist.

**Während der Arbeit:**

- Alle Schritte des Auftrags nacheinander durcharbeiten, nie fragen, ob du weitermachen sollst.
- Jeden Schritt testen, bevor der nächste beginnt. Wenn etwas nicht funktioniert: fixen, kurz im STATUS vermerken, weiter.
- Nach 3 erfolglosen Versuchen an derselben Stelle: Problem mit Befund dokumentieren, den Teil überspringen und mit den unabhängigen Schritten weitermachen. Nicht anhalten.
- Unklarheit im Lauf: sinnvollste Annahme treffen und in STATUS.md festhalten. Sicherheitsrelevante Unklarheit: den betroffenen Teil nicht bauen, dokumentieren, weitermachen.
- Weiche nie vom Stack ab. Ändere nie die Dateien, die nur der Nutzer ändern darf: Zieldatei, CLAUDE.md, Benchmark-Maßstab und den geschützten Sicherheitskern (Zieldatei v7.2 §6).

**Harte Haltepunkte (die einzigen):**

- Ein Schritt würde Daten oder Zustand zerstören, die nicht wiederherstellbar sind.
- Ein echter Schlüssel, Token oder personenbezogene Daten würden in Repo, Log oder Ausgabe landen.
- Der Auftrag verlangt etwas, das eine Architektur-Regel verletzt.
- Der im Auftrag benannte Stopppunkt ist erreicht.

**Fortsetzbarkeit:** Eine Sitzung kann enden (Kontext, Zeit). Deshalb nach jedem Schritt STATUS.md aktualisieren, mit "Nächster Schritt: ..." am Ende des Abschnitts. Eine neue Sitzung macht dort ohne Rückfrage weiter.

**Commit, Dokumentation, Synchronisation (selbstständig, nach jedem Schritt):**

1. Vor dem Commit: Backend- und Electron-Suiten grün, Dateiscan ohne Funde (`tools/beta_scenarios/scan_files.py`), Hash der echten `config/settings.json` unverändert, danach `ollama stop`.
2. Ein Commit pro abgeschlossenem Schritt auf dem Arbeitsbranch, Nachricht nach dem Muster `typ: Kurzbeschreibung (Linie S, Schritt N)`.
3. Dokumentation im selben Schritt: neuer STATUS.md-Abschnitt (Datum, Zahlen, gefundene Fehler, Annahmen, nächster Schritt). README nur, wenn sich für Nutzer etwas ändert. BETA_TESTPLAN nur, wenn Tester etwas anders tun müssen.
4. Synchronisieren: pushen auf den Arbeitsbranch (der Post-Commit-Hook erledigt das, fehlt er: `git push`). Nie nach `main` mergen, nie force-pushen, nie einen schon gepushten Commit mit `--amend` ändern, nie Branches löschen. Ein Merge nach `main` nur auf ausdrückliche Anweisung.
5. Schlägt ein Push fehl (Netz, Rechte): weiterarbeiten, im STATUS vermerken, beim nächsten Schritt erneut versuchen.

**Definition of Done pro Feature:**

- Läuft ohne Fehler.
- Hat automatisierten Test oder manuell verifizierbaren Beweis.
- Ist in STATUS.md als abgeschlossen markiert, mit einer der Kennzeichnungen aus Zieldatei v7.2 §11 (IMPLEMENTIERT, PROTOTYP, GEPLANT, VISION, ZURÜCKGESTELLT).
- Folgt allen Architektur-Regeln der Zieldatei.

**Neu seit v5.x (aus der Zieldatei übernehmen):**

- Entwicklungsfreigabe für Claude Code ist keine Erlaubnis für Trinity, sich selbst zu verändern (Zieldatei v7.2 §6).
- Keine Aktion mit externem Anbieter ohne Opt-in des Nutzers und ohne Datenschleuse. Standard-Betriebsmodell ist Lokal.
- Keys nie in Repo, Log, Testbericht oder Ausgabe.
- Alte Datums-, Modell- und Benchmarkangaben gelten nicht als aktuell, sie werden gegen Repository und Tests geprüft.

---

## Definition of Done — Neustart

### Kern (zuerst, alles andere darauf aufbauend)
- [x] venv aktiv, .gitignore korrekt, git init
- [x] Electron startet, Tray-Icon sichtbar, Win+J funktioniert
- [x] Python WebSocket-Server läuft, Electron verbindet sich
- [x] LLMService + ModelRouter: Routing auf qwen2.5:7b/llama3.1:8b lokal, Cloud nur durch die Datenschleuse — lokal real bestätigt (Linie S), OpenRouter real im Benchmark (22.10.); Claude nie live (Key bewusst Platzhalter)
- [x] TTSService: pyttsx3 (Deutsch) und kokoro (Englisch) sprechen, Fallback pyttsx3 getestet, `tts_done` Event wird gesendet
- [x] STTService: Whisper transkribiert, Silero-VAD aktiv
- [x] **Voice Loop: 5 Zyklen hintereinander ohne Einfrieren** ← kritischster Test (real mit Mikrofon, STATUS.md Phase 7.1)
- [x] Waveform-Animation: alle 4 States korrekt
- [x] MemoryService: Vault verbunden, get_context() < 1.500 Tokens
- [x] Two-Stage Antworten: kurz bei einfachen Fragen, zweistufig bei komplexen
- [x] Persönlichkeit: direkt, kein "Gerne!", eigene Meinung

### Erweiterungen (nach stabilem Kern)
- [x] SelfOptimizeService + Selbstentwicklung auf Befehl (chat-/sprachgesteuerter self_dev-Intent, kein automatischer Nightly-Job mehr, siehe STATUS.md 2026-09-08)
- [x] Orchestrator + Intent-Routing (chat/email/briefing/remember/windows/stage) — email/briefing sind Platzhalter (Gmail zurückgestellt)
- [x] WindowsAgent: App öffnen, Fenster steuern, Browser via Playwright
- [x] ProactiveAgent: proaktive Meldungen nach Regeln
- [x] Telegram Bot (Token vorhanden, Chat-ID: einmal Bot anschreiben dann automatisch)
- [x] Budget-Guard + Kosten-Tracking
- [x] TrinityOS Shell (fullscreen overlay)
- [x] Ambient Display (zweiter Monitor)
- [ ] Gmail OAuth (credentials.json aus Google Cloud Console nötig) — zurückgestellt (Nutzer-Anweisung); laut Zieldatei v5.2 (7.3) nicht Teil von 1.0
- [x] Builder-Modus im Display
- [ ] Hand-Tracking via MediaPipe (Hardware nötig) — laut Zieldatei v5.2 (7.3) nicht Teil von 1.0
- [x] Datenschleuse (Lecktest 0 Funde)
- [x] Linie-S-Benchmark (Basiswert, Phase-3-Messung, Kandidaten der Ziel-Architektur)
- [x] Deutsch/Englisch: Spracherkennung, Antwort in der gesprochenen Sprache, englische kokoro-Stimme
- [ ] Linie S fertig (≥70 % S1, ≥8/10 Wirkung, <1 erfunden/20, 2 Wochen Rhythmus)

---

## API-Keys Status

| Key | Status |
|---|---|
| Ollama (qwen2.5:7b, llama3.1:8b) | ✅ lokal, kein Key |
| OpenRouter | ✅ vorhanden — nur `:free`-Modelle, Ausgabelimit 0 $; Code-Spezialist der Selbstentwicklung (an) |
| Gemini (Google AI Studio) | ✅ vorhanden — Lern-Modus, große Kontexte/Repos |
| Groq | ✅ vorhanden — openai/gpt-oss-120b für kurze Alltags- und Wissensfragen (Persönliches bleibt lokal) |
| Anthropic API | ⬜ bewusst Platzhalter (Nutzer-Entscheidung) |
| ElevenLabs | ⚠️ Free-Plan, HTTP 402 — nicht genutzt |
| Telegram Bot Token | ✅ vorhanden — Chat-ID: Bot einmal anschreiben |
| Gmail credentials.json | ⬜ aus Google Cloud Console holen |
| Obsidian Vault | ✅ C:\Users\Frederik\trinity-vault\ |

---

## Hardware

- **Haupt-PC:** AMD RX 6800 XT (16GB VRAM) — qwen2.5:7b und llama3.1:8b passen gleichzeitig in den VRAM; Ollama rechnet über **Vulkan** (nicht ROCm), Modelle ohne mmap (`local_llm.use_mmap: false`)
- **RAM:** 16 GB — lange Läufe einzeln, nicht parallel; lokale Modelle über 14B werden nicht geladen
- **Vault:** C:\Users\Frederik\trinity-vault\
- **Projekt:** C:\Users\Frederik\trinity\
