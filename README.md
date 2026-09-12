# TRINITY

Persönlicher KI-Assistent als Windows-Desktop-App. Electron-Frontend + Python-Backend über WebSocket (`localhost:8765`), mit einem lokalen LLM (Ollama) als Standard und Claude als Eskalation für schwierige Aufgaben. Chat ist vollständig eigenständig nutzbar (Text tippen, sofort Antwort) — Sprache (Wake-Word "Hey Jarvis" oder Win+J) ist der bevorzugte, aber nicht der einzige Weg rein. Das Hauptfenster hat zwei Modi: **Voice/Chat** (Standard) und **Builder** (live Node-Graph des Backends, Win+B) — siehe unten.

> Aktueller Entwicklungsstand, offene Punkte und alle real getesteten Details: [CLAUDE.md](CLAUDE.md) (Architektur-Anker) und [STATUS.md](STATUS.md) (laufender Build-Status).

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

Das installiert u.a. `anthropic`, `coqui-tts` (aktiv gepflegter `TTS`-Fork, siehe Kommentar in `requirements.txt`), `pyttsx3`, `faster-whisper`, `playwright` und `APScheduler`. Der erste `pip install` lädt einige hundert MB (v.a. `torch`, `ctranslate2`). Gesprochenes Wake-Word ("Hey Jarvis") braucht zusätzlich `pip install openwakeword` — bewusst nicht in `requirements.txt` erzwungen, ohne das Paket fällt Trinity sauber auf **Win+J** als Einstieg zurück (Regel 10, kein Absturz bei fehlender optionaler Abhängigkeit).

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
| `anthropic.api_key` | [console.anthropic.com](https://console.anthropic.com) → API Keys | Empfohlen — ohne echten Key läuft Trinity komplett lokal über Ollama, Claude-Eskalation (research/komplexe Anfragen) bleibt dann im Fallback-Modus |
| `telegram.bot_token` + `chat_id` + `allowed_user_id` | [@BotFather](https://t.me/BotFather) / [@userinfobot](https://t.me/userinfobot) in Telegram | Nein — für Benachrichtigungen, Wochen-Kosten-Report und die Selbstentwicklungs-Genehmigung (Block 5) |
| `memory.vault_path` | frei wählbarer Ordnerpfad | Nein — Standardpfad wird automatisch angelegt, kein Obsidian nötig |

`config/settings.json` ist in `.gitignore` und wird **nie** committet — jeder PC hat seine eigenen Keys.

## 5. Lokales LLM einrichten (optional, aber empfohlen)

Ohne diesen Schritt läuft Trinity automatisch komplett über die Claude-API — der Rest der App funktioniert identisch, nur teurer. Mit lokalem LLM beantwortet ein Modell auf der eigenen GPU/CPU die meisten Anfragen kostenlos, Claude springt nur bei `research`/`complex`-Anfragen oder als letzter Fallback ein (siehe `llm_routing` in `config/settings.json`).

```bash
# Ollama installieren: ollama.com/download (Windows-Installer, danach automatisch im Hintergrund aktiv)
ollama pull qwen2.5:14b
ollama pull deepseek-r1:14b
ollama pull qwen2.5-coder:14b   # optional — nur für den Coding-Agenten (task_type "code")
ollama pull qwen2.5:0.5b        # optional — nur fürs Reflex-Modell (Stufe-1-Sofortantwort <1s, siehe unten)
ollama pull llava:13b           # optional — nur für Bild-/Screenshot-Analyse (siehe unten)
```

`local_llm.enabled: true` ist in `settings.example.json` bereits Standard. Modellgröße anpassen: Auf schwächerer Hardware z.B. `qwen2.5:7b` statt `14b` verwenden (Namen in `local_llm.primary_model`/`fallback_model`/`code_model` UND in `llm_routing` ändern — Letzteres ist laut `model_router.py` die eigentliche Konfigurationsstelle).

**GPU-Nutzung prüfen:** `ollama ps` nach einer Anfrage — `PROCESSOR: 100% GPU` bedeutet volle Beschleunigung, `CPU` bedeutet Software-Fallback (funktioniert, ist aber langsam bei 14B-Modellen).

## 6. Sprachausgabe (optional)

Trinity spricht standardmäßig über die schnelle Windows-Systemstimme (`pyttsx3`, `tts.engine` in `settings.json`). XTTS v2 (deutlich natürlicher klingend, GPU-beschleunigt wo verfügbar) ist vollständig eingebaut (`TTSService`, kein separater Server nötig — lädt das Modell beim ersten Gebrauch automatisch über die `TTS`-Python-Bibliothek, ~2GB Download) und lässt sich mit `"tts.engine": "xtts"` aktivieren. **Ehrlicher Hinweis aus echten Messungen** (siehe STATUS.md Phase 7): ohne unterstütztes GPU-Backend (PyTorch hat unter Windows keine ROCm/HIP-Wheels für AMD — Ollama ist davon unabhängig und nutzt AMD-GPUs weiterhin voll) läuft XTTS auf der CPU mit ca. 2x Realtime-Faktor, eine kurze Antwort braucht dann 9-12s reine Sprachsynthese. Auf einer unterstützten NVIDIA-GPU (`"tts.device": "cuda"`) ist XTTS spürbar schneller.

Eigene Stimme klonen (optional, XTTS-only): eine 6-30s saubere Sprachaufnahme (`.wav`, kein Hintergrundgeräusch) nach `electron/assets/voices/reference.wav` legen — wird automatisch erkannt, kein Pfad in `settings.json` nötig (ein expliziter `tts.speaker_wav` hat weiterhin Vorrang). Ohne eigene Aufnahme nutzt XTTS die eingebaute Stimme `tts.speaker` (Standard: `"Ana Florence"`). Genaue Aufnahme-Anforderungen: [electron/assets/voices/README.md](electron/assets/voices/README.md).

## 7. Starten

Zwei Terminals gleichzeitig offen halten:

```bash
# Terminal 1 — Backend
venv\Scripts\activate
python -m backend.run_supervised
```

**Nicht** direkt `python -m backend.main` aufrufen — `run_supervised.py` ist der Standard-Einstieg, weil nur der Supervisor-Prozess den Crash-Loop-Schutz und den kontrollierten Neustart nach einem genehmigten Selbstentwicklungs-Deploy (Block 5) überhaupt greifen lässt (siehe `backend/run_supervised.py`).

```bash
# Terminal 2 — Electron-App
cd electron
npm start
```

Danach **Win+J** drücken — das Hauptfenster erscheint. Sprechen (Wake-Word oder einfach reden, sobald die Waveform reagiert) oder Text eintippen. **Win+J** blendet das Fenster wieder aus/ein; **Win+B** wechselt zwischen Voice- und Builder-Modus im selben Fenster (siehe unten).

## Fehlersuche

| Problem | Lösung |
|---|---|
| Backend startet nicht, `FileNotFoundError: config/settings.json` | Schritt 4 nicht gemacht — `settings.example.json` kopieren |
| Electron-Fenster bleibt leer/verbindet nicht | Backend muss zuerst laufen (Terminal 1 vor Terminal 2 starten) |
| Antworten dauern sehr lange (30s+) | Normal beim ersten Aufruf nach Backend-Start (Modell lädt ins VRAM) oder wenn `local_llm.enabled: true` aber Ollama nicht installiert/gestartet ist — dann läuft es automatisch über Claude |
| `ollama ps` zeigt `CPU` statt `GPU` | GPU wird von Ollama nicht erkannt/unterstützt — App funktioniert trotzdem, nur langsamer |
| Keine/falsche Sprachausgabe | `tts.engine` in `settings.json` prüfen (`pyttsx3` = Windows-Systemstimme, `xtts` = siehe Schritt 6) — letzter Fallback ist immer eine stille, aber protokollierte Antwort (kein Absturz, Regel 4) |
| Wake-Word reagiert nicht | Es heißt aktuell **"Hey Jarvis"**, nicht "Hey Trinity" (kein vortrainiertes Modell dafür verfügbar) — Paket installiert? (`pip install openwakeword`, siehe Schritt 2). Bis dahin **Win+J** als zuverlässiger Alternativweg nutzen |
| Dashboard (`http://localhost:8080`, Standard-Port aus `dashboard.port`) nicht erreichbar | Ein anderer Prozess belegt den konfigurierten Port (real so auf einer Testmaschine passiert, siehe STATUS.md) — `netstat -ano` prüfen, `dashboard.port` in `settings.json` anpassen |

## Weitere Funktionen

Alles hier läuft automatisch mit demselben Backend-Prozess aus Schritt 7 — kein separater Start nötig, jedes Feature einzeln über `settings.json` abschaltbar (Regel 9).

**Windows-Steuerung** — sag oder tippe "Öffne Notepad", "Wechsle zu Chrome", "Kopiere X nach Y". Bekannte App-Namen stehen in `config/apps.json` (frei erweiterbar). Destruktive Befehle ("Lösche...", "Formatiere...") werden immer abgelehnt.

**Coding-Agent** — eine Code-Frage stellen ("Schreib eine Python-Funktion für Quicksort") routet automatisch auf `qwen2.5-coder:14b` (falls gepullt und genug VRAM frei ist, sonst Ausweichen auf das normale Modell — nie auf Claude, siehe `model_router.py`).

**Builder-Modus** — **Win+B** (Standard; über `shortcuts.builder` in `settings.json` änderbar, z.B. auf `"Alt+B"` — Trinity fällt automatisch auf `Alt+B` zurück, falls Win+B auf einer Maschine nicht registrierbar ist) oder "Trinity, öffne den Builder" zeigt einen live aus dem Backend gespeisten Node-Graph (vis-network, Agenten/Services/Modelle/Vault-Struktur inkl. echtem Live-Status) im selben Fenster statt des Chats. Nochmal derselbe Shortcut (oder das ✕ im Builder) schaltet zurück.

**Selbstentwicklung** — Trinity kann eigene Verbesserungsvorschläge generieren, Code dafür über das lokale Coding-Modell schreiben, automatisiert testen und dir das Ergebnis per Telegram zur Genehmigung vorlegen (nie ohne dein Okay deployt). Auslösen: "Starte Selbstentwicklung" / "Prüf dich selbst" im Chat. Gesteuert über `self_dev.enabled` in `settings.json` — Standard in `settings.example.json` ist `false` (ein sicherheitsrelevanter Autonomie-Schalter, bewusst nicht ungefragt aktiviert); ob es auf deiner Maschine dauerhaft läuft, ist deine eigene Entscheidung.

**Bild-/Screenshot-Analyse** (`vision.enabled`, Modell `vision.model`, Standard `llava:13b`) — "Trinity, schau dir meinen Bildschirm an" (oder "was siehst du") macht einen Screenshot des gerade aktiven Fensters und lässt ein lokales Vision-Modell (LLaVA via Ollama) beschreiben, was zu sehen ist. Das Modell wird nach jeder Analyse wieder aus dem VRAM entladen (teilt sich sonst den Speicher mit dem Chat-Modell).

**Schnellere Antworten** (Block A) — zwei unabhängig zuschaltbare Beschleunigungen für die zweistufige Antwort (siehe CLAUDE.md "Antwort-Verhalten"):
- `llm.streaming_enabled` (Standard `true`): Text erscheint Wort für Wort statt erst nach vollständiger Generierung.
- `response.reflex_enabled` (Standard `true`, Modell `response.reflex_model`, Standard `qwen2.5:0.5b`): die sofortige Stufe-1-Antwort läuft über ein eigenes, sehr kleines Modell statt über das normale Chat-Modell — dadurch kann Stufe 2 sofort parallel starten, statt auf Stufe 1 zu warten. Ist das Modell nicht gepullt, überspringt Trinity Stufe 1 sauber (kein Absturz) und antwortet einstufig.

**Game Modus** — erkennt ein laufendes Vollbild-Spiel (`game_mode.process_list`, erweiterbar) und entlädt dafür alle lokalen Modelle aus dem VRAM, damit Trinity das Spiel nicht ausbremst; nur Wake-Word bleibt als Einstieg aktiv.

**Dashboard** — ein zusätzliches Web-Interface (FastAPI, Standard-Port `8080`, siehe `dashboard.port`), erreichbar unter `http://localhost:<port>` (vom selben PC) oder `http://trinity.local:<port>`/der LAN-IP (von anderen Geräten im selben Netzwerk). Zeigt Status/Metriken/Chat/Alerts, per PIN oder (nur über `localhost`, siehe Fehlersuche/CLAUDE.md) Fingerabdruck/Face-ID absicherbar (`dashboard.auth.enabled`). Für echtes HTTPS (Fingerabdruck + volle Offline-PWA auch vom Handy, nicht nur PIN) optional über Tailscale einrichtbar — Anleitung: [infos/TAILSCALE_SETUP.md](infos/TAILSCALE_SETUP.md), Schalter: `dashboard.https_enabled` + `dashboard.tailscale_url`.

**Ältere, vor dem Projekt-Neustart (2026-09-07) gebaute Erweiterungen** — `electron/trinity-shell.js` (`npm run shell`, dediziertes Vollbild-Overlay) und `electron/trinity-display.js` (`npm run display`, Ambient-Display fürs zweite Monitor, Spezifikation in `infos/TRINITY_DISPLAY_SPEC.md`) existieren weiterhin im Repo und starten nie automatisch mit. Sie stammen aus der Zeit vor dem in `STATUS.md` dokumentierten Clean Restart und sind seitdem nicht erneut gegen den aktuellen Backend-Code verifiziert worden — Stand vor dem Ausprobieren immer `STATUS.md` prüfen.

## Projektstruktur & Architektur

Details zu Stack, Architektur-Regeln und Entwicklungsstand: [CLAUDE.md](CLAUDE.md) (Projektanker, ändert sich nicht), [STATUS.md](STATUS.md) (laufender Build-Status, wird nach jedem Entwicklungsschritt aktualisiert), [TRINITY_Zieldatei.md](TRINITY_Zieldatei.md) und [TRINITY_Zieldatei_v2.md](TRINITY_Zieldatei_v2.md) (Priorität/Reihenfolge des Ausbaus). Ältere Vision-Dokumente (Langzeit-Konzepte, teils vor dem Clean Restart entstanden): [infos/TRINITY_Capabilities.docx](infos/TRINITY_Capabilities.docx), [infos/Trinity_Hardware_Vision.md](infos/Trinity_Hardware_Vision.md).
