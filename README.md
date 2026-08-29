# TRINITY

Persönlicher KI-Assistent als Windows-Desktop-App. Voice-First: standardmäßig nur eine Waveform-Animation, alles andere erscheint nur wenn nötig. Electron-Frontend + Python-Backend über WebSocket, mit einem lokalen LLM (Ollama) als Standard und Claude als Eskalation für schwierige Aufgaben.

Diese Anleitung richtet sich an einen **zweiten PC** — das Grundprinzip ist überall gleich, nur die Pfade/Hardware können abweichen (siehe Hinweise zu AMD/ROCm unten).

## Voraussetzungen

| Was | Version | Prüfen mit |
|---|---|---|
| Windows | 10/11 | — |
| Python | 3.11+ | `python --version` |
| Node.js + npm | 18+ | `node --version` |
| Git | beliebig | `git --version` |

Optional, aber empfohlen:
- **Ollama** ([ollama.com](https://ollama.com)) für das lokale LLM — ohne Ollama läuft Trinity komplett über die Claude-API (funktioniert, kostet aber mehr).
- **Obsidian** ([obsidian.md](https://obsidian.md)) um das Gedächtnis-Vault zu öffnen — nicht zwingend nötig, Trinity legt den Ordner auch ohne Obsidian-Installation an.
- Eine **AMD-, NVIDIA- oder Intel-GPU** für schnelle lokale Antworten. Ollama nutzt AMD-GPUs unter Windows automatisch via ROCm (kein separates ROCm/HIP-SDK-Setup nötig) — ohne unterstützte GPU läuft das lokale Modell auf CPU (spürbar langsamer, aber funktional).

## 1. Repo klonen

```bash
git clone <repo-url> trinity
cd trinity
```

## 2. Python-Backend einrichten

```bash
python -m venv venv
venv\Scripts\activate
pip install -r backend/requirements.txt
```

Das installiert u.a. `anthropic`, `faster-whisper`, `openwakeword`, `piper-tts` und die Gmail-/Google-API-Pakete. Der erste `pip install` lädt einige hundert MB (v.a. `onnxruntime`, `ctranslate2`).

## 3. Electron-Frontend einrichten

```bash
cd electron
npm install
cd ..
```

## 4. Konfiguration

```bash
copy config\settings.example.json config\settings.json
```

Dann `config/settings.json` öffnen und mindestens den Anthropic-Key eintragen (alles andere ist optional und kann später ergänzt werden):

| Key | Wo bekommen | Pflicht? |
|---|---|---|
| `anthropic.api_key` | [console.anthropic.com](https://console.anthropic.com) → API Keys | **Ja** — ohne diesen Key läuft nichts |
| `elevenlabs.api_key` + `voice_id` | [elevenlabs.io](https://elevenlabs.io) | Nein — Piper (kostenlos, lokal) springt automatisch ein |
| `telegram.bot_token` + `chat_id` | [@BotFather](https://t.me/BotFather) / [@userinfobot](https://t.me/userinfobot) in Telegram | Nein — für Benachrichtigungen, Kosten-Report, Self-Optimize-Freigaben |
| `obsidian.vault_path` | frei wählbarer Ordnerpfad | Nein — Standardpfad wird automatisch angelegt |
| `config/credentials.json` (Pfad: `gmail.credentials_path`) | Google Cloud Console → OAuth-Client (Typ „Desktop-App") als JSON herunterladen, dort ablegen | Nein — nur für den E-Mail-Agent |

`config/settings.json` ist in `.gitignore` und wird **nie** committet — jeder PC hat seine eigenen Keys.

## 5. Lokales LLM einrichten (optional, aber empfohlen)

Ohne diesen Schritt läuft Trinity automatisch komplett über die Claude-API — der Rest der App funktioniert identisch, nur teurer. Mit lokalem LLM beantwortet ein Modell auf der eigenen GPU/CPU die meisten Anfragen kostenlos, Claude springt nur bei schwierigen Aufgaben oder Fehlern ein.

```bash
# Ollama installieren: ollama.com/download (Windows-Installer, danach automatisch im Hintergrund aktiv)
ollama pull deepseek-r1:14b
ollama pull qwen2.5:14b
```

Danach in `config/settings.json` unter `local_llm` `"enabled": true` setzen. Modellgröße anpassen: Auf schwächerer Hardware z.B. `deepseek-r1:8b` statt `14b` verwenden (Namen in `local_llm.model_default`/`model_fallback` ändern).

**GPU-Nutzung prüfen:** `ollama ps` nach einer Anfrage — `PROCESSOR: 100% GPU` bedeutet volle Beschleunigung, `CPU` bedeutet Software-Fallback (funktioniert, ist aber langsam bei 14B-Modellen).

## 6. Kostenlose lokale Stimme einrichten (optional)

Ohne diesen Schritt spricht Trinity über die Windows-Standardstimme (pyttsx3). Für eine deutlich bessere, weiterhin kostenlose Stimme:

```bash
python -m piper.download_voices --download-dir models/piper de_DE-thorsten-high
```

Andere Stimmen: [Piper-Voice-Übersicht](https://github.com/rhasspy/piper/blob/master/VOICES.md). Namen in `config/settings.json` unter `piper.model` eintragen.

## 7. Starten

Zwei Terminals gleichzeitig offen halten:

```bash
# Terminal 1 — Backend
venv\Scripts\activate
python -m backend.main
```

```bash
# Terminal 2 — Electron-App
cd electron
npm start
```

Danach **Win+J** drücken — das HUD-Fenster erscheint. Sprechen (Wake-Word oder einfach reden nach dem Öffnen) oder Text eintippen, sobald die Waveform reagiert.

## Fehlersuche

| Problem | Lösung |
|---|---|
| Backend startet nicht, `FileNotFoundError: config/settings.json` | Schritt 4 nicht gemacht — `settings.example.json` kopieren und Keys eintragen |
| Electron-Fenster bleibt leer/verbindet nicht | Backend muss zuerst laufen (Terminal 1 vor Terminal 2 starten) |
| Antworten dauern sehr lange (30s+) | Normal beim ersten Aufruf nach Backend-Start (Modell lädt ins VRAM) oder wenn `local_llm.enabled: true` aber Ollama nicht installiert/gestartet ist — dann läuft es automatisch über Claude |
| `ollama ps` zeigt `CPU` statt `GPU` | GPU wird von Ollama nicht erkannt/unterstützt — App funktioniert trotzdem, nur langsamer. Kein Setup-Fehler, kein Handlungsbedarf nötig |
| Keine Sprachausgabe | ElevenLabs-Key fehlt/ungültig → Piper-Stufe prüfen (Schritt 6) → letzter Fallback ist die Windows-Systemstimme |
| Wake-Word reagiert nicht | Es heißt aktuell **"Hey Jarvis"**, nicht "Hey Trinity" (kein vortrainiertes Modell dafür verfügbar) — bis dahin **Win+J** als zuverlässiger Alternativweg nutzen |

## 8. TrinityOS-Erweiterungen (optional, alle einzeln abschaltbar)

Alles hier läuft **zusätzlich** zur Basis aus Schritt 7 — Terminal 1 (Backend) und Terminal 2 (Electron-Hauptapp) bleiben dafür offen.

### Windows-Steuerung — läuft automatisch mit
Kein zusätzlicher Start nötig (`windows_agent.enabled: true` per Default). Testen: sag oder tippe "Öffne Notepad", "Wechsle zu Chrome", "Kopiere X nach Y". Destruktive Befehle ("Lösche...", "Formatiere...") werden immer abgelehnt.

### Coding-Modell — braucht ein zusätzliches Ollama-Modell
```bash
ollama pull qwen2.5-coder:14b
```
Danach steckt es automatisch in `config.local_llm.coder_model`. Testen: eine Code-Frage stellen ("Schreib eine Python-Funktion für Quicksort") — Panel zeigt "Modus: Coding-Modell".

### Trinity Builder — Konfigurationsfenster
Öffnet sich per **Win+B** oder Sprachbefehl "Trinity Builder" aus der laufenden Hauptapp heraus, kein separater Start. Zeigt Quick-Access-Leiste (editierbar), Routing-Regeln, Vault-Pfad, aktuelle Stimme. Schließt sich nach 60s Inaktivität selbst.

### TrinityOS Shell — dedizierter Bildschirm (älterer, einfacherer Ansatz)
Eigener Prozess, startet **nie automatisch**:
```bash
start-trinity-shell.bat
```
(oder `cd electron && npm run shell`). Nimmt einen kompletten Monitor ein (`config.shell.target_display`, Standard `"upper"` = oberster Bildschirm). Beenden: **Strg+C** im Konsolenfenster.

### Ambient Display — die eigentliche "oberer Bildschirm"-Lösung (empfohlen)
Neuerer, umfangreicherer Ersatz für die Shell: Kugel-Animation statt Waveform, Uhr/Service-Status/Alpaca/Kosten in den vier Ecken, Builder- und Bühnen-Modus. Ebenfalls **nie Autostart**:
```bash
start-trinity-display.bat
```
(oder `cd electron && npm run display`). Monitor über `config.display.index` (Standard `"upper"`), zweiter Monitor für die "Bühne" über `config.display.stage_display_index`. Beenden: **Strg+C** im Konsolenfenster. Testen: Sprachbefehl "Zeig mir das Bild X auf Bildschirm 2" oder "Trinity Builder" (wechselt den Modus im selben Fenster).

**Alpaca-Anzeige** (Paper-Trading-Kontostand, unten links im Ambient Display) braucht eigene Keys: `alpaca.enabled: true` + `key_id`/`secret_key` von einem kostenlosen Paper-Account auf [alpaca.markets](https://alpaca.markets) eintragen. Ohne Keys zeigt der Block einfach "nicht verbunden".

### Englische Stimme (Kokoro) — optional, kein automatischer Auslöser
**Braucht Python <3.13** (kokoro-Wheels gibt es aktuell nur für 3.10-3.12) — deshalb bewusst NICHT in `backend/requirements.txt`, das würde sonst auf neueren Python-Versionen den kompletten Backend-Install abbrechen. Mit `python --version` prüfen, dann:
```bash
pip install kokoro
```
`TTSService.speak(text, language="en")` nutzt dann Kokoro (Stimme: `tts.kokoro_voice`, Standard `af_heart`). Aktuell ruft nichts in Trinity das automatisch auf — Testen direkt: `python -m backend.services.tts_service` (spricht einen deutschen und einen englischen Testsatz nacheinander). Ohne installiertes `kokoro` fällt der englische Pfad automatisch auf die Windows-Systemstimme zurück, kein Absturz.

### Gesprächsmodus (kein Wake-Word nötig für Anschlussfragen)
Läuft automatisch mit, `config.wake_word.follow_up_window_seconds` (Standard 20s) steuert wie lange Trinity nach einer Antwort ohne "Hey Jarvis"/Win+J weiter zuhört.

## Projektstruktur & Architektur

Details zu Stack, Architektur-Regeln und Entwicklungsstand stehen in [CLAUDE.md](CLAUDE.md) (Projektanker, ändert sich nicht) und [STATUS.md](STATUS.md) (laufender Build-Status, wird nach jedem Entwicklungsschritt aktualisiert).
