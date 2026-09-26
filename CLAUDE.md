# TRINITY — Claude Code Projektanker (Clean Restart)

> Neue Session: Lies diese Datei + STATUS.md. Fasse in 3 Sätzen zusammen was fertig ist, was offen ist, und womit du anfängst. Dann arbeite ohne weitere Bestätigung.

---

## Projekt-Übersicht

Persönlicher KI-Assistent als Windows Desktop-App. Electron Frontend + Python Backend via WebSocket. Voice-First — Trinity hört dauerhaft zu, antwortet natürlich, handelt proaktiv. Kein Wake-Word nötig nach dem ersten Start. Immer präsent, nie im Weg.

---

## Stack (nie ändern ohne explizite Anweisung)

- **Frontend:** Electron (Windows), HTML/CSS/JS, Iron Man HUD Design (#050a0e, #00d4ff, Rajdhani/Orbitron)
- **Backend:** Python 3.11+, venv, WebSocket Server localhost:8765
- **KI:** claude-sonnet-4-6 — NUR über LLMService
- **Lokales LLM (primär):** Qwen 2.5 14B via Ollama (AMD ROCm, RX 6800 XT, 16GB VRAM)
- **Lokales LLM (Fallback 1):** DeepSeek-R1-Distill-Qwen-14B via Ollama
- **Lokales LLM (Code):** qwen2.5-coder:14b via Ollama — automatisch bei task_type `code`
- **Fallback wenn alle lokalen Modelle ausfallen:** Claude Sonnet via API
- **Voice Out:** XTTS v2 (Coqui) — NUR über TTSService. Läuft lokal via `TTS` Python-Library (`pip install TTS`). Modell: `tts_models/multilingual/multi-dataset/xtts_v2`. Standardmäßig eine vortrainierte Stimme — später erweiterbar auf geklonte Stimme via `tts.speaker_wav` in settings.json (6-30s Referenz-Audio genügt). Fallback: pyttsx3
- **Voice In:** faster-whisper lokal — NUR über STTService. Silero-VAD aktiv gegen Halluzinationen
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
│   ├── assets/
│   │   └── voices/               # Referenz-Audio (.wav) für XTTS Stimm-Klonen hier ablegen
│   └── renderer/
│       ├── index.html            # Haupt-HUD
│       ├── shell.html            # TrinityOS Shell UI
│       └── display.html          # Ambient Display UI
├── backend/
│   ├── main.py
│   ├── services/
│   │   ├── llm_service.py
│   │   ├── local_llm_service.py
│   │   ├── model_router.py
│   │   ├── tts_service.py
│   │   ├── stt_service.py
│   │   ├── wake_word.py
│   │   ├── memory_service.py
│   │   ├── self_optimize.py
│   │   ├── windows_agent.py
│   │   ├── proactive_agent.py
│   │   ├── token_log.py
│   │   ├── budget_guard.py
│   │   ├── cost_report.py
│   │   ├── audio_cues.py
│   │   └── hand_tracking.py      # Placeholder, aktivierbar via settings.json
│   └── agents/
│       ├── orchestrator.py
│       ├── email_agent.py
│       └── briefing_agent.py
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
7. Log-Rotation: RotatingFileHandler 5MB × 7 Backups
8. Obsidian Vault für Gedächtnis — nie rohe JSON-Dateien für Inhalte
9. Jedes Feature einzeln deaktivierbar via settings.json
10. Kein Absturz wenn Hardware fehlt (Webcam, Mikrofon, zweiter Monitor)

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
- SSML-Pausen via `<break time="300ms"/>` an natürlichen Stellen (Piper unterstützt SSML)
- Gelegentliche Füllwörter: "Also...", "Ich würde sagen...", "Ehrlich gesagt..."

---

## ModelRouter — Routing-Logik

```
task_type = code       → qwen2.5-coder:14b (Ollama)
task_type = andere     → Qwen 2.5 14B (Ollama, primär)
Ollama Fehler/Timeout  → DeepSeek-R1-Distill-Qwen-14B (Ollama, Fallback 1)
Alle lokalen Fehler    → Claude Sonnet via API (letzter Fallback)
Budget erschöpft       → Keine Claude-Eskalation mehr heute (lokal weiter)
```

Timeout für lokale Modelle: 40s — danach automatische Eskalation

---

## TTS — XTTS v2 Stimme

**Standard (vortrainiert):** XTTS v2 läuft sofort mit einer eingebauten Stimme. Keine weitere Konfiguration nötig.

**Späteres Stimm-Klonen:** Nutzer legt eine 6-30s saubere Sprachaufnahme (.wav, kein Hintergrundgeräusch) in `assets/voices/` ab und trägt den Pfad in settings.json ein:
```json
"tts": {
  "speaker_wav": "assets/voices/referenz.wav",
  "language": "de"
}
```
Kein Code-Change nötig, nur Backend-Neustart. In settings.example.json dokumentiert.

**Wichtig für Claude Code:** XTTS v2 läuft auf der AMD RX 6800 XT via ROCm. Beim ersten Start lädt es das Modell herunter (~2GB). GPU-Nutzung sicherstellen — CPU-Fallback ist zu langsam für Echtzeit-TTS.

Aussprache englischer Wörter: Preprocessing via `config/pronunciation_map.json` — Mapping von englischen Begriffen zu phonetisch korrekter deutscher Schreibweise. Manuell erweiterbar.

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
- Hintergrund: #050a0e, ~95% opaque
- Aktivierbar via `shell_enabled: true` in settings.json
- Zeigt: Uhrzeit (Orbitron oben rechts), Datum, Waveform-Animation, HUD-Overlays statt Windows-Toasts

---

## Ambient Display (Oberer Monitor)

Separates Electron-Fenster (`trinity-display.js`) für zweiten Monitor:
- Start via `npm run display` oder `start-trinity-display.bat`
- Drei Modi: `ambient` (Standard), `builder` (Win+B), `stage` (Inhalte projizieren)
- Kugel-Animation die auf State reagiert (idle/listening/thinking/speaking)
- Vier Ecken: Uhr+Datum (oben links), Service-Status (oben rechts), Finanz (unten links), Kosten+Jobs (unten rechts)
- Inhalte auf Bildschirm 2 via WS-Typ `stage`: Bilder, URLs, Videos, Vault-Notes
- Farben: Grund #161826, Fläche #232532, Text #e9e9ed, Akzent #9184d9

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

## Definition of Done — Neustart

### Kern (zuerst, alles andere darauf aufbauend)
- [x] venv aktiv, .gitignore korrekt, git init
- [x] Electron startet, Tray-Icon sichtbar, Win+J funktioniert
- [x] Python WebSocket-Server läuft, Electron verbindet sich
- [ ] LLMService + ModelRouter: Routing auf Qwen/DeepSeek/Claude funktioniert — Qwen/DeepSeek real bestätigt; Claude nie live (Key bewusst Platzhalter, siehe STATUS.md)
- [x] TTSService: Piper spricht, Fallback pyttsx3 getestet, `tts_done` Event wird gesendet (Piper ersetzt durch pyttsx3 als Standard und XTTS v2, siehe Stack)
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
- [ ] Gmail OAuth (credentials.json aus Google Cloud Console nötig) — zurückgestellt (Nutzer-Anweisung)
- [x] Builder-Modus im Display
- [ ] Hand-Tracking via MediaPipe (Hardware nötig)

---

## API-Keys Status

| Key | Status |
|---|---|
| Anthropic API | ⬜ bewusst Platzhalter (Nutzer-Entscheidung, Trinity läuft 100 % lokal) |
| Piper TTS | — nicht mehr genutzt (pyttsx3 / XTTS v2, lokal, kein Key nötig) |
| Ollama (Qwen 2.5 14B) | ✅ läuft, 100% GPU |
| Ollama (DeepSeek-R1 14B) | ✅ läuft, Fallback |
| Ollama (qwen2.5-coder:14b) | ✅ installiert |
| ElevenLabs | ⚠️ Free-Plan, HTTP 402 — nicht genutzt |
| Telegram Bot Token | ✅ vorhanden — Chat-ID: Bot einmal anschreiben |
| Gmail credentials.json | ⬜ aus Google Cloud Console holen |
| Obsidian Vault | ✅ C:\Users\Frederik\trinity-vault\ |

---

## Hardware

- **Haupt-PC:** AMD RX 6800 XT (16GB VRAM) — alle 14B Modelle laufen komplett im VRAM via ROCm
- **Vault:** C:\Users\Frederik\trinity-vault\
- **Projekt:** C:\Users\Frederik\trinity\
