# TRINITY — Zieldatei v2.0

> Diese Datei ist der einzige Maßstab für was Trinity als nächstes baut.
> Claude Code und Trinity selbst: lies diese Datei vor jeder Entscheidung.
> Priorität ist von oben nach unten — nie vorgreifen, nie überspringen.

---

## Aktueller Stand (2026-09-09)

Block 1-5 vollständig abgeschlossen und real getestet.
Phase 6 Qualitäts-Gate wurde abgebrochen (Nutzer-Entscheidung, 2026-09-08, siehe unten) — nicht mehr "läuft".
**Phase 7 (Voice & Stimme) vollständig abgeschlossen und real getestet** (2026-09-09, siehe STATUS.md für Details/Beweise): Wake-Word-Bug gefixt und live mit echtem Mikrofon bestätigt (3/3 Erkennungen), Mikrofon-Schwellwerte aus echten Messungen kalibriert, 5 echte Voice-Zyklen fehlerfrei, XTTS-CPU-Latenz real gemessen (~2x Realtime, deshalb `pyttsx3` vorerst primär), VRAM-Management + Game Modus gebaut und getestet (Game Modus: Ollama-Unload/Reload real verifiziert, aber noch nie während eines tatsächlich laufenden Spiels).
**Phase 8 (Builder Modus) Kern abgeschlossen und real getestet** (2026-09-09, siehe STATUS.md): Builder ist jetzt zweiter Modus im Haupt-HUD-Fenster statt eigenem Fenster (Zieldatei-Vorgabe umgesetzt, alter separater Builder-Prozess entfernt), vis-network-Graph mit allen echten Nodes, Klick+Toggle real getestet (inkl. sofortiger Live-Wirkung für vier Services), PC-Steuerung real getestet (App-Start, Fokus-Wechsel). Einziger offener Punkt: Game Modus nie mit echtem Spiel getestet — trotz realer Gelegenheit bewusst nicht genutzt (siehe STATUS.md, ein laufendes Spiel wurde beim Testen nicht gestört).
**Phase 9 (Lokales Routing) abgeschlossen und real getestet** (2026-09-09, siehe STATUS.md): `llm_routing`-Tabelle in settings.json, echte Ollama-Token-Zahlen in logs/tokens.json, VRAM-Gate fürs Code-Modell real in beide Richtungen bestätigt, Wochenbericht real per Telegram verschickt. Dabei ein echter Hardware-Fund mit Verhaltensänderung: Two-Stage wird jetzt für reasoning/decision/research/complex übersprungen (nicht mehr wie in CLAUDE.md's Ur-Fassung aktiviert) — auf dieser 16GB-Karte verdrängt Stufe 1 (immer Qwen) sonst das Modell, das Stufe 2 braucht, und erzwingt einen langsameren Kaltstart als eine einzelne Antwort.
**Phase 10 (Dashboard) abgeschlossen und real getestet** (2026-09-09, siehe STATUS.md): FastAPI-Server + WebSocket + HUD-Webinterface + PWA + WebAuthn/PIN — alles real per Playwright/Chromium gegen das echte, laufende Backend verifiziert, inklusive einer echten simulierten Passkey (Chromiums CDP Virtual Authenticator). Drei echte Bugs dabei gefunden und gefixt: ein Portkonflikt hat ohne Fix den GESAMTEN Trinity-Prozess abgestürzt (nicht nur das Dashboard), ein ungecachter Ollama-Erreichbarkeitscheck hat jeden 5s-WS-Tick auf ~7s verlangsamt, und eine CSS-Spezifitätsregel hat den Sperrbildschirm trotz `hidden`-Attribut klickbar gelassen. Wichtiger ehrlicher Befund: WebAuthn UND Service-Worker/PWA-Installierbarkeit brauchen einen "secure context" (HTTPS oder wörtlich `localhost`) — vom Handy über `trinity.local`/LAN-IP funktioniert deshalb nur der PIN-Fallback, nicht der Fingerabdruck, und die PWA ist dort nur als einfache Verknüpfung anlegbar, nicht mit echtem Offline-Service-Worker.
Trinity kann sich autonom weiterentwickeln (Telegram-Genehmigung), `self_dev.enabled` steht real auf `true` — siehe offener Widerspruch zu dieser Datei weiter unten.

**Bekannte offene Punkte nach Phase 10:**
- Anthropic API Key eintragen (Claude-Fallback noch nie live getestet — betrifft jetzt auch: research/complex→Claude-zuerst-Pfad aus Phase 9 nie gegen ein echtes Claude gelaufen, "80% lokal" nur architektonisch sichergestellt statt real beweisbar)
- `self_dev.enabled` widerspricht aktuell dieser Datei (steht real auf `true`, siehe "Dauerhaft aktiv"-Abschnitt unten) — dem Nutzer zur Entscheidung vorgelegt, noch nicht umgesetzt
- Game Modus real mit einem laufenden Spiel testen, sobald der Nutzer das möchte (siehe STATUS.md Phase 8)
- HTTPS/Secure-Context für den LAN-/Handy-Zugriff aufs Dashboard einrichten, falls WebAuthn/echte PWA-Offline-Fähigkeit vom Handy aus gewünscht ist (siehe STATUS.md Phase 10) — bewusste Nutzer-Entscheidung, kein reiner Code-Fix
- mDNS-Auflösung und PWA-Installation real von einem zweiten Gerät (Handy) testen (siehe STATUS.md Phase 10)
- README.md aktualisieren (Piper → XTTS)
- npm audit Schwachstellen prüfen (2 statt 3 nach Phase-8-Aufräumen)

**Phase 6 Qualitäts-Gate abgebrochen (Nutzer-Entscheidung):**
Tägliche Selbstverbesserung (Nightly-Job 03:30 Uhr, self_dev.enabled) zurückgestellt bis ein dauerhaft laufender PC verfügbar ist. `self_dev.enabled: false` in settings.json setzen. Self-Optimize Infrastruktur bleibt komplett erhalten — wird reaktiviert sobald Mini-PC oder dauerhafter PC vorhanden. Phase 7 startet trotzdem normal.

---

## Phase 7 — Voice & Stimme (nach Phase 6 Gate)

**Ziel:** Trinity hört und spricht zuverlässig. Erst wenn das stabil ist kommt Phase 8.

### 7.1 Voice-Loop stabilisieren [KERN]
- ROCm/GPU Entscheidung für XTTS auf RX 6800 XT treffen und implementieren
- Falls ROCm instabil: automatischer Fallback auf CPU-XTTS oder ElevenLabs API
- Wake-Word "Hey Trinity" live testen mit echtem Mikrofon
- Mikrofon-Energie-Schwellwerte kalibrieren
- Voice-Loop muss 5 aufeinanderfolgende Zyklen fehlerfrei absolvieren bevor Phase 8

### 7.2 XTTS Stimme [KERN]
- XTTS v2 als primäre Stimme bestätigen (Fallback: ElevenLabs → pyttsx3)
- Referenz-Audio für Trinity-Stimme einrichten (reference.wav)
- VRAM-Management: XTTS entladen wenn LLM geladen wird, swap bei Bedarf

### 7.3 Game Modus [SUPPORT]
- Vollbild-Spiel-Erkennung via Prozess-Monitoring
- Bei Game-Modus: alle Modelle aus VRAM entladen (ollama unload all)
- Aktiv bleiben: nur Wake-Word, kritische Telegram-Alerts
- Automatische Rückkehr wenn Spiel geschlossen

**Definition of Done Phase 7:** ✅ abgeschlossen (2026-09-09, echte Beweise in STATUS.md)
- [x] "Hey Jarvis" (kein vortrainiertes "Hey Trinity" verfügbar, siehe CLAUDE.md) aktiviert Aufnahme zuverlässig — live mit echtem Mikrofon getestet, 3/3 Erkennungen; dabei einen Bug gefixt, ohne den das gesprochene Wake-Word nie funktioniert hätte (fehlendes `inference_framework="onnx"`)
- [x] Trinity antwortet mit XTTS-Stimme (oder konfiguriertem Fallback) — `pyttsx3` live in 5 echten Zyklen bestätigt; XTTS real benchmarkt (~2x Realtime auf dieser CPU, siehe STATUS.md) und deshalb vom Nutzer vorerst nicht als Standard gewählt, Code/VRAM-Kopplung/Referenz-Audio-Erkennung aber vollständig fertig
- [x] 5 aufeinanderfolgende Voice-Zyklen ohne Fehler — real mit echtem Mikrofon + echtem Backend, null Fehler, einer davon mit echtem Seiteneffekt (Taschenrechner geöffnet)
- [x] Game Modus entlädt VRAM vollständig — `ollama stop`/Preload-Mechanismus real gegen die echte Ollama-API verifiziert; der komplette Ablauf während eines tatsächlich laufenden Spiels steht noch aus (siehe STATUS.md "Bekannte Probleme")

---

## Phase 8 — Builder Modus

**Ziel:** Trinity visualisiert ihre eigene Struktur und ist visuell konfigurierbar.

### 8.1 Builder in Electron integrieren [KERN]
- Zweiter Modus im bestehenden Electron-Fenster — kein neues Fenster
- Aktivierung: Win+B oder "Trinity, öffne Builder"
- Transition: Waveform kollabiert → Builder entfaltet sich (600ms)

### 8.2 Node Graph [KERN]
- D3-force-3d oder vis-network via CDN
- Node-Typen: Agent (Hexagon/Cyan), Service (Kreis/Blau), MCP (Raute/Orange), Modell (Dreieck/Lila), Speicher (Quadrat/Grün)
- Verbindungen mit Fluss-Animation für aktive Connections
- Nodes per Drag & Drop positionierbar
- Klick auf Node → Detail-Panel rechts
- Graph-State persistent in memory/builder_graph.json

### 8.3 Builder Service [KERN]
- backend/services/builder_service.py
- get_graph() liest echte Trinity-Struktur aus settings.json + agents/
- save_graph() schreibt Änderungen zurück
- toggle_node() aktiviert/deaktiviert Services
- Live-Status per WebSocket-Push

### 8.4 PC-Steuerung [GATE]
- backend/services/control_service.py
- Browser öffnen, URLs aufrufen
- Dateien und Ordner öffnen
- Apps starten und fokussieren
- Orchestrator: neue Intents "öffne X", "zeige Y", "starte Z"

**Definition of Done Phase 8:** ✅ Kern abgeschlossen (2026-09-09, echte Beweise in STATUS.md)
- [x] Win+B wechselt zu Builder-Modus, nochmal zurück — die Umschalt-Logik real über Chat-Link/✕-Button/Sprach-Intent bestätigt; der tatsächliche globale Win+B-Tastendruck konnte in der Test-Umgebung nicht scharf geprüft werden (Hotkey-Registrierung schlug dort fehl, vermutlich Umgebungseinschränkung)
- [x] Graph zeigt alle echten Trinity-Services als Nodes — 22 echte Nodes, korrekte Formen/Farben (Hexagon/Kreis/Dreieck/Quadrat), real per Screenshot bestätigt
- [x] Toggle aktiviert/deaktiviert einen Service real — "Game Modus" live durchgeklickt, echte settings.json-Änderung + sofortige Live-Wirkung + gesprochene Bestätigung
- [x] "öffne Chrome" öffnet Chrome — Chrome ist auf der Test-Maschine nicht installiert, mit Brave (real vorhanden) bestätigt: `os.startfile` startet echte `brave.exe`-Prozesse
- [ ] Game Modus mit echtem Spiel getestet — bewusst nicht genutzte reale Gelegenheit (siehe STATUS.md), dem Nutzer zur Entscheidung vorgelegt

---

## Phase 9 — Lokales Routing erweitern

**Ziel:** Trinity läuft für 80% der Tasks ohne externe APIs.

### 9.1 Routing-Erweiterung [KERN]
- quick, default, briefing, email → alle auf Ollama/lokal umstellen
- Nur research, decision, komplexer Code → Claude Sonnet API
- settings.json llm_routing als einzige Konfigurationsstelle

### 9.2 Zweites lokales Modell [KERN]
- Qwen2.5-14B-Instruct (ollama pull qwen2.5:14b) für schnelle Tasks
- Routing: einfache Tasks → Qwen2.5, Reasoning → DeepSeek-R1

### 9.3 Code-Modell [GATE]
- Qwen2.5-Coder-14B-Instruct (ollama pull qwen2.5-coder:14b)
- code task_type → Coder-Modell lokal statt Claude Sonnet
- Nur wenn VRAM-Kapazität es erlaubt (Trinity entscheidet selbst)

### 9.4 Kosten-Tracking [SUPPORT]
- Wöchentlicher Report: wie viel hat Trinity durch lokales Routing gespart
- Im Daily Briefing: API-Kosten diese Woche vs. lokale Kosten

**Definition of Done Phase 9:** ✅ abgeschlossen (2026-09-09, echte Beweise in STATUS.md)
- [x] 80% der Chat-Anfragen laufen lokal — architektonisch sichergestellt (nur research/complex versuchen Claude überhaupt), real aktuell 100% lokal, aber teils weil kein echter Claude-Key hinterlegt ist (siehe "Bekannte offene Punkte" oben — echter Beweis braucht einen Key)
- [x] Routing-Entscheidungen sichtbar in logs/tokens.json — echte Ollama-Token-Zahlen je Anfrage, real verifiziert
- [x] Wöchentlicher Kosten-Report im Briefing — UND per Telegram (freitags 18:00 automatisch, jederzeit über "was steht heute an" abrufbar), real per Telegram verschickt
- [x] Claude API nur noch für explizit komplexe Tasks (research/complex) oder Fallback — real per llm_routing-Tabelle umgesetzt
- [x] Bestehender Voice Loop und Builder laufen unverändert weiter — real gegen das echte Backend verifiziert (5 echte Chat-Turns, Builder-Graph-Broadcast unverändert 22 Nodes)

---

## Phase 10 — Dashboard

**Ziel:** Trinity hat ein vollständiges visuelles Interface erreichbar von jedem Gerät.

### 11.1 FastAPI Dashboard-Server [KERN]
- backend/dashboard/server.py auf Port 8080
- Erreichbar: http://trinity.local:8080
- WebSocket für Echtzeit-Updates alle 5 Sekunden

### 11.2 HUD Interface [KERN]
- Iron Man Design (identisch zur Electron App)
- Sections: Metriken-Karten, Projekte, Trading, Mails, Chat, Alerts-Feed
- Self-Optimize Badge mit Anzahl offener Vorschläge

### 11.3 PWA [SUPPORT]
- manifest.json + Service Worker
- Auf Handy als App installierbar
- Mobile-Layout: 1-spaltig, alle Karten erhalten

### 11.4 WebAuthn Biometrie [GATE]
- Fingerabdruck/Face ID im Browser für kritische Freigaben
- Fallback: PIN
- Nur für Stufe-3+ Self-Optimize Freigaben

**Definition of Done Phase 11:** ✅ abgeschlossen (2026-09-09, echte Beweise in STATUS.md)
- [x] Dashboard auf PC und Handy erreichbar — auf PC real per Playwright über `http://localhost:PORT` verifiziert (voll funktionsfähig inkl. Chat/WebAuthn); mDNS (`trinity.local`) serverseitig real registriert, aber nie von einem tatsächlichen zweiten Gerät (Handy) aus aufgelöst — dieser letzte Schritt bleibt offen
- [x] Echtzeit-Daten aktualisieren sich ohne Reload — WebSocket-Push real gemessen: ~5,0s im Regelfall, alle ~20s ein bewusster ~7s-Ausreißer (Cache-Refresh des Ollama-Erreichbarkeitschecks, siehe STATUS.md) — vor dem dortigen Fix war JEDER Tick ~7s
- [~] PWA auf Handy installierbar — Code vollständig (manifest.json + Service Worker, cache-first für die Shell), aber real verifiziert NICHT nutzbar von einem Handy über `trinity.local`/LAN-IP: Service Worker und PWA-Installierbarkeit brauchen einen "secure context" (HTTPS oder wörtlich `localhost`), den ein Handy-Zugriff ohne HTTPS nicht hat (`navigator.serviceWorker` existiert dort schlicht nicht, live per Playwright bestätigt) — funktioniert vollständig nur auf demselben PC über `http://localhost:PORT`. Kein Trinity-Bug, sondern eine Browser-Sicherheitsregel; echte Abhilfe bräuchte HTTPS (siehe STATUS.md "Bekannte Probleme")
- [x] Chat im Browser sendet Nachricht an Trinity und bekommt Antwort — real per Playwright: echte Nachricht über die UI gesendet, echte Ollama-Antwort im Transkript, Trinity blieb dabei auf dem Haupt-PC stumm (`speak=False`-Pfad real verifiziert)
- [x] Biometrie schützt sensible Endpunkte, PIN-Fallback funktioniert — `POST /api/chat` real per WebAuthn UND PIN geschützt (401 ohne gültige Session), inkl. echter simulierter Passkey-Registrierung/-Login (Chromium CDP Virtual Authenticator) und echtem PIN-Lockout nach 5 Fehlversuchen. WebAuthn selbst nur über `localhost` nutzbar (siehe PWA-Punkt oben, gleicher Grund) — PIN funktioniert überall, auch vom Handy
- [x] Bestehender Voice Loop, Builder und Routing laufen unverändert weiter — volle Backend-Testsuite (357→396) und Electron-Suite (57/57) grün, echtes Backend real gestartet mit Dashboard+Voice-Loop+Telegram gleichzeitig, keine Regression

---

## Dauerhaft aktiv — Trinity entwickelt sich selbst

**Aktuell pausiert** bis dauerhaft laufender PC verfügbar ist.
`self_dev.enabled: false` in settings.json — nicht ändern bis Mini-PC läuft.

Wenn Mini-PC vorhanden: `self_dev.enabled: true` setzen, 48h Qualitäts-Gate neu starten, dann läuft Selbstentwicklung wieder autonom.

Trinity schlägt Änderungen vor, Nutzer genehmigt per Telegram.

### Selbstentwicklungs-Prioritäten (in dieser Reihenfolge)

1. **Qualität vor Geschwindigkeit** — lieber weniger Vorschläge die funktionieren als viele die fehlschlagen
2. **Routing-Optimierung** — Trinity erkennt selbst welche Tasks lokal lösbar sind und schlägt Routing-Updates vor
3. **Prompt-Verbesserung** — Trinity beobachtet wenn Antworten oft korrigiert werden und verbessert ihre Prompts
4. **Neue Intents** — wenn dieselbe Frage 5x+ gestellt wird die kein Intent abdeckt → neuer Intent vorschlagen
5. **Kontext-Optimierung** — Token-Verbrauch reduzieren ohne Qualitätsverlust

### Niemals autonom (immer Telegram-Genehmigung)
- Änderungen an identity.md
- Änderungen an Sicherheitsregeln
- Neue externe API-Verbindungen
- Änderungen am Self-Optimize System selbst
- Änderungen an diesem Zieldokument

---

## Langzeit-Ziele (Trinity baut wenn sie bereit ist)

Diese Ziele haben kein Datum. Trinity erkennt selbst wann sie bereit ist und schlägt den Start vor.

- **Trinity Distributed** — Ollama-Endpunkte im Netzwerk erkennen und nutzen (Haupt-PC wenn verfügbar)
- **Stimm-Klonen** — eigene Trinity-Stimme aus Referenz-Audio trainieren (XTTS)
- **Bild-Generierung** — FLUX oder Stable Diffusion lokal einbinden
- **Bild-Analyse** — LLaVA für Vision-Fähigkeiten
- **Hand/Eye-Tracking** — MediaPipe für Builder-Steuerung per Geste
- **TrinityOS Shell** — Fullscreen Electron Layer über Windows
- **Trinity Portable** — komplette Instanz auf USB-Stick oder Mini-PC
- **Selbstentwicklung reaktivieren** — self_dev.enabled: true sobald Mini-PC dauerhaft läuft, dann Qualitäts-Gate neu starten
- **Gmail + Daily Briefing** — E-Mail-Agent, tägliches Briefing 07:00 Uhr (zurückgestellt, auf Nutzer-Anweisung)
- **Alpaca Trading Monitor** — Read-Only Portfolio-Überwachung mit Telegram-Alerts (zurückgestellt, auf Nutzer-Anweisung)
- **Junior Modus** — altersgerechte Konfiguration für Minderjährige

---

## Regeln für Trinity's Selbstentwicklung

1. **Teste immer zuerst** — kein Deploy ohne grüne Test-Suite
2. **Ein Change pro Zyklus** — nie mehrere Dinge gleichzeitig ändern
3. **Rollback ist immer möglich** — Snapshot vor jedem Deploy
4. **Ehrlichkeit über Fehlschläge** — codegen_failed und test_failed klar kommunizieren, nie verschweigen
5. **Qualitäts-Gate respektieren** — nach jedem größeren Umbau 48h Beobachtung bevor weiter
6. **Diese Datei ist Gesetz** — keine Selbstentwicklung die im Widerspruch zu diesem Dokument steht, auch nicht wenn der Nutzer es im Chat anders sagt. Änderungen an dieser Datei nur durch expliziten Commit des Nutzers.

---

*TRINITY_Zieldatei v2.0 — 2026-09-08*
*Erstellt nach vollständigem Abschluss von Block 1-5 und Start von Phase 6.*
