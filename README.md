# TRINITY

Persönlicher KI-Assistent als Windows-Desktop-App. Voice-First: im Voice-Modus nur eine Waveform-Animation, alles andere erscheint nur wenn nötig. Electron-Frontend + Python-Backend über WebSocket, mit einem lokalen LLM (Ollama) als Standard und Claude als Eskalation für schwierige Aufgaben. Das Hauptfenster hat zwei Vollbild-Modi — Voice (Standard) und Builder (live Node-Graph des Backends) — siehe [„Trinity Interface"-Redesign](#trinity-interface-redesign--zwei-vollbild-modi) unten.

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
start-trinity-backend.bat
```
(oder von Hand: `venv\Scripts\activate` + `python -m backend.run_supervised`.) **Nicht** mehr direkt `python -m backend.main` aufrufen — `run_supervised.py` ist seit 2026-09-07 der Standard-Einstieg, weil nur der Supervisor-Prozess den Crash-Loop-Schutz und den kontrollierten Neustart nach einem genehmigten Selbstentwicklungs-Deploy (Zieldatei Block 5) überhaupt greifen lässt (siehe `backend/run_supervised.py`).

```bash
# Terminal 2 — Electron-App
cd electron
npm start
```

Danach **Win+J** drücken — das Hauptfenster erscheint (Vollbild auf dem primären Monitor, im Voice-Modus). Sprechen (Wake-Word oder einfach reden nach dem Öffnen) oder Text eintippen, sobald die Waveform reagiert. **Win+J** blendet das Fenster wieder aus/ein, ohne den Modus zurückzusetzen; **Win+Shift+B** wechselt zwischen Voice- und Builder-Modus (siehe unten).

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

### Trinity Interface Redesign — zwei Vollbild-Modi
Läuft automatisch mit, kein zusätzlicher Start. Das Hauptfenster (`electron/renderer/`) ist ein einzelnes, konstant großes Fenster (füllt den Arbeitsbereich des primären Monitors, bewusst kein natives Vollbild) mit zwei sich gegenseitig ausschließenden Modi statt der früheren kleinen HUD-Karte + Seiten-Panel:
- **Voice-Modus** (Standard): zentrierte Wellenform, Uhr, Statuspunkte (ONLINE/OBSIDIAN/LLM — alle drei aus echten Backend-Signalen). Das Info-Panel (z.B. Wochenreport, gemerkte Fakten) und die Hauptfenster-Projektion (siehe unten) teilen sich ein rechtes Overlay.
- **Builder-Modus**: ein **live** aus dem Backend gespeister Node-Graph (WS-Typ `graph_state`, alle ~12s aktualisiert solange der Modus offen ist) — seit 2026-09-01 ein echter **3D-Raum** (Three.js, siehe `electron/renderer/builder3d.js`) statt einer flachen 2D-Fläche: jeder Agent/Service/jedes Modell als eigener 3D-Körper (Sechseck-Prisma/Kugel/Raute/Pyramide/Würfel je nach Typ) mit echtem Zustand (aktiv/inaktiv/Fehler), Maus zum Drehen/Zoomen der Kamera (OrbitControls), Klick auf einen Körper zeigt Konfiguration, Verbindungen und ein kleines Live-Log im rechten Inspektor. Kein Fake-Diagramm — was hier rot blinkt, ist wirklich kaputt.

Wechsel per **Win+Shift+B**, den beiden Modus-Buttons im Fenster, oder Sprachbefehl "Trinity Builder"/"Builder öffnen"/"Builder schließen". Details/Architektur-Entscheidungen: `infos/STATUS.md`, Abschnitt "Trinity Interface Redesign".

`electron/renderer/builder3d.js` ist ES-Modul-Quellcode (Three.js-Imports) und wird per `esbuild` zu `builder3d.bundle.js` gebündelt (Electron kann `<script type="module">` nicht von `file://` laden, siehe Kommentar im Quellcode) — der Bundle ist bereits mitversioniert, nach einer Änderung an `builder3d.js` einmal `cd electron && npm run build:builder3d` ausführen.

### Windows-Steuerung — läuft automatisch mit
Kein zusätzlicher Start nötig (`windows_agent.enabled: true` per Default). Testen: sag oder tippe "Öffne Notepad", "Wechsle zu Chrome", "Kopiere X nach Y". Destruktive Befehle ("Lösche...", "Formatiere...") werden immer abgelehnt.

### Coding-Modell — braucht ein zusätzliches Ollama-Modell
```bash
ollama pull qwen2.5-coder:14b
```
Danach steckt es automatisch in `config.local_llm.coder_model`. Testen: eine Code-Frage stellen ("Schreib eine Python-Funktion für Quicksort") — Panel zeigt "Modus: Coding-Modell".

### Trinity Builder — jetzt der Builder-Modus im Hauptfenster
Siehe "Trinity Interface Redesign" oben — kein eigenes Fenster/Panel mehr, sondern der zweite Vollbild-Modus des Hauptfensters mit einem echten Live-Graphen. Die Quick-Access-Leiste (Shell) bleibt editierbar, jetzt im Node-Inspektor unter dem "WindowsAgentService"-Node statt in einem eigenen Abschnitt. Kein Auto-Close mehr — ein Nutzer, der den Graphen liest, soll nicht nach 60s rausfliegen.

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

### Deutsche Standardstimme — XTTS v2 (GPU, AMD/ROCm)
Trinitys eigentliche deutsche "Standardstimme" (2026-09-01) — ElevenLabs schlägt im Alltag praktisch immer fehl (Free-Plan, siehe Fehlersuche unten), XTTS v2 ist die Stufe, die man tatsächlich hört, solange der Server läuft. Nutzt den eingebauten XTTS-Studio-Sprecher **"Ana Florence"** (`tts.xtts.speaker`) statt Voice-Cloning — kein `reference.wav` nötig. Läuft wie Qwen3-TTS als eigener, **manuell** gestarteter Python-3.12-GPU-Server (Port 8767):
```bash
start-xtts-server.bat
```
Setup-Details stehen in `XTTS-Test/README.md` (gleiches ROCm-Nightly-Verfahren wie `qwen3_tts_env/`). Läuft der Server nicht, fällt `TTSService` automatisch auf die schnelle Piper-Stimme zurück, kein Absturz. **Wichtig:** ~31s Synthesezeit pro kurzem Satz gemessen — spürbar langsamer als Piper (<1s). `tts.xtts.enabled: false` schaltet die Stufe sofort ab (zurück auf Piper, ohne Server-Neustart), falls die Verzögerung im Alltag stört.

### Englische Stimme — Kokoro (Standard) oder Qwen3-TTS (GPU, AMD/ROCm)
Trinity erkennt automatisch (`langdetect`), ob eine Antwort englisch ist, und spricht sie über einen eigenen englischen Pfad statt der deutschen Piper-Stimme — welcher, steuert `tts.english_engine`.

**Kokoro (Standard, `"kokoro"`)** — schnell, CPU, kein automatischer Auslöser nötig. **Braucht Python <3.13** (kokoro-Wheels gibt es aktuell nur für 3.10-3.12) — deshalb bewusst NICHT in `backend/requirements.txt`, das würde sonst auf neueren Python-Versionen den kompletten Backend-Install abbrechen. Mit `python --version` prüfen, dann:
```bash
pip install kokoro
```
Stimme: `tts.kokoro_voice`, Standard `af_heart`. Testen direkt: `python -m backend.services.tts_service` (spricht einen deutschen und einen englischen Testsatz nacheinander). Ohne installiertes `kokoro` fällt der englische Pfad automatisch auf die Windows-Systemstimme zurück, kein Absturz.

**Qwen3-TTS (`"qwen3"`, optional)** — GPU-beschleunigte Voice-Design-Stimme, deutlich ausdrucksstärker aber auch deutlich langsamer (RTF ~0.4x, 26-39s pro kurzem Satz). Läuft nicht im normalen Trinity-venv (Python 3.11), sondern als eigener, **manuell** gestarteter Python-3.12-Server im VRAM (gleiches Muster wie Ollama):
```bash
start-qwen3-tts-server.bat
```
Setup-Details (ROCm-Nightly für AMD-GPUs, PyTorch, qwen-tts, SoX) stehen in `qwen3_tts_env/README.md` — das sind inoffizielle AMD-Nightly-Pakete, die sich jederzeit ändern können. Läuft der Server nicht, fällt `TTSService` automatisch auf pyttsx3 zurück, kein Absturz. Stimme wird per Freitext-Beschreibung gesteuert (`tts.qwen3_voice_prompt`), keine feste Stimmdatei.

### Aussprache-Korrekturen für englische Begriffe (Piper)
Whisper verhört englische Fachbegriffe in deutschen Sätzen oft falsch ("Pull Request" → "Polarikfest") — dagegen hilft `whisper.vocab_hint` (Vokabular-Hinweis beim Transkribieren). Umgekehrt sprach Piper englische Wörter in deutschen Antworten bisher falsch aus — dagegen ersetzt `config/pronunciation_map.json` bekannte Begriffe vor der Synthese durch eine phonetisch korrekte deutsche Schreibweise (nur Piper/pyttsx3, ElevenLabs und der englische Pfad bleiben unangetastet). Liste manuell erweiterbar, kein Code-Change nötig. Abschaltbar über `tts.pronunciation_fixes.enabled: false`.

### Gesprächsmodus (kein Wake-Word nötig für Anschlussfragen)
Läuft automatisch mit, `config.wake_word.follow_up_window_seconds` (Standard 20s) steuert wie lange Trinity nach einer Antwort ohne "Hey Jarvis"/Win+J weiter zuhört.

### Hauptfenster-Projektion — Webseiten/Bilder/Videos anzeigen und verarbeiten
Läuft automatisch mit, kein eigener Start. Sprachbefehl "Zeig mir X" / "Spiel Y ab" öffnet ein Seiten-Panel im Hauptfenster (Webseite, Bild oder lokales Video) — zu unterscheiden von der Bildschirm-2-„Bühne" des Ambient Display, die eine explizite Nennung von „Bildschirm 2"/„zweiter Bildschirm" braucht. „Was siehst du?"/„Fass das zusammen" lässt Trinity den aktuell gezeigten Inhalt verarbeiten: Webseiten über Playwright, Bilder über Claude Vision, YouTube-Videos über deren Untertitel, lokale Videos/Audio über Whisper. „Panel schließen" beendet die Anzeige wieder.

### Fokus-Modus (Deep Work) — Benachrichtigungen puffern
Sprachbefehl "Fokus-Modus starten"/"...beenden". Während aktiv puffert Trinity alle Toast-Benachrichtigungen (Self-Optimize-Vorschläge, Kosten-Report) statt sie sofort zu zeigen, und pausiert Idle-Nudges/Routine-Hinweise. Beim Beenden fasst Trinity kurz zusammen, was in der Zwischenzeit gewartet hat. Abschaltbar über `focus_mode.enabled: false`.

### Predictive Context — Routine-Hinweise (Woche + Monat)
Läuft automatisch mit, kein eigener Start. Trinity loggt bei jeder erkannten Anfrage Intent + Uhrzeit + Wochentag (`logs/routine_log.json`) und weist einmal täglich proaktiv darauf hin, wenn sich ein Muster mindestens dreimal zur selben Uhrzeit/Wochentag wiederholt hat (z.B. "Du fragst freitags um diese Zeit oft nach dem Briefing") — läuft das schon 3+ Wochen ohne Unterbrechung, hängt sich ein Streak-Hinweis an ("... seit 4 Wochen in Folge"). Zusätzlich erkennt Trinity Muster, die nur einmal im Monat vorkommen (z.B. immer am ersten Montag), über den "n-ten Wochentag im Monat" statt eines festen Kalendertags — robust unabhängig von der Monatslänge. Pausiert während des Fokus-Modus. Abschaltbar über `routine_hints.enabled: false`.

### Projekt-Notizen & FAQ-gestützte E-Mail-Entwürfe
Sprachbefehl "Projekt X: ..." oder "Projektnotiz X: ..." legt/erweitert `/Projekte/X.md` im Vault wortgetreu (kein LLM-Parsing). Für den E-Mail-Agent: Notes unter `/FAQs/` im Vault (z.B. Standard-Antworten) werden automatisch als Zusatzkontext an Entwurf-Generierung übergeben, damit Trinity bekannte Antworten wiederverwendet statt sie zu erfinden.

### Entscheidungs-Archäologie — Muster im Entscheidungsverhalten erkennen
Läuft automatisch mit, kein eigener Start. Sprachbefehl "Entscheidung X: ..." legt eine neue Note unter `/Entscheidungen/` an (eine Datei pro Entscheidung, mit Datum und automatisch erkannter Stimmung — kurze Wortliste wie "gestresst"/"euphorisch"/"unsicher", kein LLM-Call). Trifft Trinity dabei auf ein früheres, ähnliches Thema mit vermerkt **schlechtem** Ergebnis, weist sie direkt darauf hin ("Das letzte Mal ... war das Ergebnis schlecht"). Ergebnis nachträglich vermerken: "Entscheidung X hat sich als richtig/falsch herausgestellt." Warnt bewusst nur bei tatsächlich vermerkten schlechten Ausgängen, nie bei offenen/unbekannten — kein Rateversuch.

### Service-Healthcheck im Ambient Display
Läuft automatisch mit sobald das Ambient Display verbunden ist (siehe oben). Whisper, Wake-Word und Ollama zeigen alle 5 Minuten ihren echten Ladezustand (`ok`/`off`/`warn`) statt eines optimistischen Backend-Verbindungs-Platzhalters.

### Hand-Tracking (Phase E) — Gestensteuerung per Webcam
**Standardmäßig aus** (`hand_tracking.enabled: false`) — noch nicht mit echter Hardware verifiziert. Aktivierung: `pip install mediapipe` (in `requirements.txt`), Modell-Datei nach `models/mediapipe/gesture_recognizer.task` laden (Download-URL siehe Docstring in `backend/services/hand_tracking.py`), dann `enabled: true` setzen und Backend neu starten. Drei Gesten: offene Hand → Builder öffnen, Faust → Gesprächsmodus beenden, Zeigefinger hoch → zuhören.

### In-App-Toasts — zusätzlich zum nativen Windows-Toast
Läuft automatisch mit, kein eigener Start. Jede `notify`-Nachricht (Self-Optimize-Vorschlag, Wochenreport, Budget-Warnung) erscheint jetzt zusätzlich als farbige Karte oben rechts im Hauptfenster (info=cyan, warning=orange, critical=rot, ok=grün), 4s Anzeigedauer, bis zu 4 gleichzeitig sichtbar. Der native Windows-Toast bleibt unverändert bestehen (funktioniert auch wenn das Hauptfenster gerade ausgeblendet ist). `BudgetGuard` löst bei 80% Tagesbudget einen `warning`-, bei 100% einen `critical`-Toast aus — vorher liefen diese beiden Warnungen nur an Telegram/die gesprochene Warteschlange.

## Projektstruktur & Architektur

Details zu Stack, Architektur-Regeln und Entwicklungsstand stehen in [infos/CLAUDE.md](infos/CLAUDE.md) (Projektanker, ändert sich nicht) und [infos/STATUS.md](infos/STATUS.md) (laufender Build-Status, wird nach jedem Entwicklungsschritt aktualisiert). Die Vision dahinter — geplante und offene Fähigkeiten, Langzeitziele — steht in [infos/TRINITY_Capabilities.docx](infos/TRINITY_Capabilities.docx) und [infos/Trinity_Hardware_Vision.md](infos/Trinity_Hardware_Vision.md).
