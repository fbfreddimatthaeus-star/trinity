# TRINITY — Claude Code Projektanker

## Projekt-Übersicht
Persönlicher KI-Assistent als Windows Desktop-App. Electron Frontend + Python Backend via WebSocket. Voice-First Interface — standardmäßig nur Waveform-Animation, alles andere erscheint nur wenn nötig.

## Stack (nie ändern ohne explizite Anweisung)
- **Frontend:** Electron (Windows), HTML/CSS/JS, Iron Man HUD Design (#050a0e, #00d4ff, Rajdhani/Orbitron)
- **Backend:** Python 3.11+, venv, WebSocket Server localhost:8765
- **KI:** Anthropic API claude-sonnet-4-6 — NUR über LLMService
- **Voice Out:** ElevenLabs — NUR über TTSService (3-stufiger Fallback)
- **Voice In:** faster-whisper lokal — NUR über STTService
- **Wake-Word:** openwakeword "Hey Trinity" (kostenlos, lokal, kein Account)
- **Hardware:** AMD RX 6800 XT (16GB VRAM) — DeepSeek-R1 14B läuft komplett im VRAM
- **Gedächtnis:** Obsidian Vault via obsidian-mcp
- **Lokales LLM:** DeepSeek-R1-Distill-Qwen-14B via Ollama (AMD ROCm) — Fallback: Qwen 2.5 14B. enabled:false bis Ollama eingerichtet.
- **Benachrichtigungen:** Telegram Bot API
- **Scheduler:** APScheduler

## Ordnerstruktur (nicht abweichen)
```
trinity/
├── electron/          # Electron App
├── backend/
│   ├── main.py
│   ├── services/      # llm_service, tts_service, stt_service, wake_word, memory_service, self_optimize
│   └── agents/        # orchestrator, email_agent, briefing_agent
├── config/
│   ├── settings.json        # NICHT in Git
│   └── settings.example.json
├── memory/
│   ├── optimize_queue.json
│   └── versions/
├── logs/
├── outputs/
├── STATUS.md          # Nach jedem Schritt updaten
├── CLAUDE.md          # Diese Datei — nicht ändern
└── .gitignore
```

## Architektur-Regeln (immer einhalten)
1. Alle Claude-Aufrufe NUR über `LLMService` — kein direkter API-Call in Agenten
2. Alle TTS-Ausgaben NUR über `TTSService` — kein direkter ElevenLabs-Call
3. Alle Interaktionen werden in `logs/interactions.json` geloggt (für Self-Optimize)
4. Jeder externe API-Call hat Try/Except mit Fallback — kein Absturz durch API-Ausfall
5. API-Keys NUR aus `config/settings.json` — nie hardcoden
6. Keine E-Mail wird ohne explizite Bestätigung gesendet
7. Log-Rotation: RotatingFileHandler 5MB × 7 Backups
8. Obsidian Vault für Gedächtnis — nie rohe JSON-Dateien für Inhalte

## Kontext-Aufbau für jeden Trinity-Call (nie anders implementieren)
```
[SYSTEM]     identity.md aus Obsidian — ~300 Tokens — nie komprimiert
[FAKTEN]     /Fakten/trinity-fakten.md — ~400 Tokens — nie komprimiert  
[SESSION]    /Sessions/HEUTE.md komprimiert — ~200 Tokens
[AKTIV]      Letzte 8 Nachrichten — ~600 Tokens
GESAMT:      ~1.500 Tokens konstant
```

## Arbeitsanweisungen für Claude Code
- **Arbeite eine Phase vollständig durch** — frage nicht ob du weitermachen sollst
- **Teste jeden Service** bevor du zum nächsten gehst
- **Wenn etwas nicht funktioniert:** fix es, berichte danach kurz
- **Nach jedem abgeschlossenen Service:** STATUS.md updaten
- **Neue Session:** Lies zuerst CLAUDE.md + STATUS.md, fasse in 3 Sätzen zusammen was du weißt, dann weiterarbeiten

## Definition of Done pro Phase

### Phase 1 — DONE wenn:
- [ ] venv aktiv, .gitignore korrekt, git init
- [ ] Electron startet, Tray-Icon sichtbar, Win+J funktioniert
- [ ] Python WebSocket-Server läuft, Electron verbindet sich
- [ ] LLMService: Claude antwortet, Token-Log in logs/tokens.json
- [ ] TTSService: ElevenLabs spricht, Fallback auf pyttsx3 getestet
- [ ] STTService: Whisper transkribiert Sprache korrekt
- [ ] Porcupine: "Hey Trinity" aktiviert die Aufnahme
- [ ] Waveform-Animation: Zuhören (Cyan) / Sprechen (weiß) korrekt
- [ ] MemoryService: Obsidian Vault verbunden, Ordnerstruktur angelegt
- [ ] MemoryService: get_context() gibt <1.500 Tokens zurück
- [ ] SelfOptimizeService: Interaktion wird in logs/interactions.json geloggt
- [ ] Nightly Job 03:30 Uhr registriert (APScheduler)
- [ ] End-to-End Test: "Hey Trinity" → Antwort → Obsidian Session gespeichert

### Phase 2 — DONE wenn:
- [ ] Orchestrator routet korrekt zu Sub-Agenten
- [ ] Info-Panel fährt rein/raus, zeigt strukturierte Daten
- [ ] Hotkey Win+J aus jedem Programm heraus
- [ ] Windows Toast-Benachrichtigungen funktionieren
- [ ] Telegram Bot sendet und empfängt Nachrichten
- [ ] Session-Komprimierung: nach 10 Msgs automatisch in Obsidian
- [ ] Fakt-Extraktion: neue Fakten landen in /Fakten/trinity-fakten.md

### Phase 3 — DONE wenn:
- [ ] Gmail OAuth authentifiziert
- [ ] E-Mail-Agent liest, kategorisiert, erstellt Entwürfe
- [ ] Entwürfe erscheinen im Panel zur Bestätigung (nie automatisch senden)
- [ ] Daily Briefing läuft täglich 07:00 Uhr automatisch
- [ ] Briefing: ElevenLabs + Telegram + Panel gleichzeitig
- [ ] Self-Optimize: erster Telegram-Vorschlag mit [Genehmigen]/[Ablehnen] getestet
