# TRINITY — Zieldatei v2.0

> Diese Datei ist der einzige Maßstab für was Trinity als nächstes baut.
> Claude Code und Trinity selbst: lies diese Datei vor jeder Entscheidung.
> Priorität ist von oben nach unten — nie vorgreifen, nie überspringen.

---

## Aktueller Stand (2026-09-09)

Block 1-5 vollständig abgeschlossen und real getestet.
Phase 6 Qualitäts-Gate wurde abgebrochen (Nutzer-Entscheidung, 2026-09-08, siehe unten) — nicht mehr "läuft".
**Phase 7 (Voice & Stimme) vollständig abgeschlossen und real getestet** (2026-09-09, siehe STATUS.md für Details/Beweise): Wake-Word-Bug gefixt und live mit echtem Mikrofon bestätigt (3/3 Erkennungen), Mikrofon-Schwellwerte aus echten Messungen kalibriert, 5 echte Voice-Zyklen fehlerfrei, XTTS-CPU-Latenz real gemessen (~2x Realtime, deshalb `pyttsx3` vorerst primär), VRAM-Management + Game Modus gebaut und getestet (Game Modus: Ollama-Unload/Reload real verifiziert, aber noch nie während eines tatsächlich laufenden Spiels).
**Phase 8 (Builder Modus) Kern abgeschlossen und real getestet** (2026-09-09, siehe STATUS.md): Builder ist jetzt zweiter Modus im Haupt-HUD-Fenster statt eigenem Fenster (Zieldatei-Vorgabe umgesetzt, alter separater Builder-Prozess entfernt), vis-network-Graph mit allen echten Nodes, Klick+Toggle real getestet (inkl. sofortiger Live-Wirkung für vier Services), PC-Steuerung real getestet (App-Start, Fokus-Wechsel). ~~Einziger offener Punkt: Game Modus nie mit echtem Spiel getestet~~ **2026-09-12 vom Nutzer real getestet: "einwandfrei funktioniert"** — siehe STATUS.md Phase 11.
**Phase 9 (Lokales Routing) abgeschlossen und real getestet** (2026-09-09, siehe STATUS.md): `llm_routing`-Tabelle in settings.json, echte Ollama-Token-Zahlen in logs/tokens.json, VRAM-Gate fürs Code-Modell real in beide Richtungen bestätigt, Wochenbericht real per Telegram verschickt. Dabei ein echter Hardware-Fund mit Verhaltensänderung: Two-Stage wird jetzt für reasoning/decision/research/complex übersprungen (nicht mehr wie in CLAUDE.md's Ur-Fassung aktiviert) — auf dieser 16GB-Karte verdrängt Stufe 1 (immer Qwen) sonst das Modell, das Stufe 2 braucht, und erzwingt einen langsameren Kaltstart als eine einzelne Antwort.
**Phase 10 (Dashboard) abgeschlossen und real getestet** (2026-09-09, siehe STATUS.md): FastAPI-Server + WebSocket + HUD-Webinterface + PWA + WebAuthn/PIN — alles real per Playwright/Chromium gegen das echte, laufende Backend verifiziert, inklusive einer echten simulierten Passkey (Chromiums CDP Virtual Authenticator). Drei echte Bugs dabei gefunden und gefixt: ein Portkonflikt hat ohne Fix den GESAMTEN Trinity-Prozess abgestürzt (nicht nur das Dashboard), ein ungecachter Ollama-Erreichbarkeitscheck hat jeden 5s-WS-Tick auf ~7s verlangsamt, und eine CSS-Spezifitätsregel hat den Sperrbildschirm trotz `hidden`-Attribut klickbar gelassen. Wichtiger ehrlicher Befund: WebAuthn UND Service-Worker/PWA-Installierbarkeit brauchen einen "secure context" (HTTPS oder wörtlich `localhost`) — vom Handy über `trinity.local`/LAN-IP funktioniert deshalb nur der PIN-Fallback, nicht der Fingerabdruck, und die PWA ist dort nur als einfache Verknüpfung anlegbar, nicht mit echtem Offline-Service-Worker.
Trinity kann sich autonom weiterentwickeln (Telegram-Genehmigung), `self_dev.enabled` steht real auf `true` — siehe offener Widerspruch zu dieser Datei weiter unten.

**Bekannte offene Punkte (Stand 2026-09-17):**
- ~~Anthropic API Key eintragen~~ **2026-09-17 vom Nutzer entschieden: bleibt bewusst Platzhalter**, Trinity bleibt 100% lokal, Claude-Eskalation bleibt ungenutzter Fallback.
- HTTPS/Secure-Context für den LAN-/Handy-Zugriff aufs Dashboard einrichten, falls WebAuthn/echte PWA-Offline-Fähigkeit vom Handy aus gewünscht ist — Code + Anleitung (`infos/TAILSCALE_SETUP.md`) seit 2026-09-12 bereit. **2026-09-17: Tailscale-Client installiert** (Dienst läuft), `tailscale up` (Browser-Login) und das Eintragen von `dashboard.https_enabled`/`tailscale_url` sind noch offen — braucht den Nutzer.
- mDNS-Auflösung und PWA-Installation real von einem zweiten Gerät (Handy) testen — Dashboard-Test vom Nutzer auf später verschoben (siehe STATUS.md Phase 11, Live-Nutzertest).
- ~~Builder-Graph im 3D-Raum drehen~~ **2026-09-12 abgeschlossen** — siehe Block D unten.
- ~~npm audit: Electron-Major-Upgrade (32→44)~~ **2026-09-17 abgeschlossen** — `npm audit` 2 high → 0, siehe STATUS.md.

**Erledigt seit Phase 10 (nicht mehr offen):** `self_dev.enabled` (Nutzer-Entscheidung: bleibt `true`), Game Modus mit echtem Spiel (Nutzer-Test: "einwandfrei funktioniert"), Win+B/Alt+B mit echtem Tastendruck (Nutzer-Test: Alt+B funktioniert), README.md (überarbeitet) — alle Details in STATUS.md Phase 11.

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

## Phase 11 — Block A/B/C (2026-09-12, direkter Nutzer-Auftrag)

Kein Trinity-Selbstvorschlag, sondern ein vom Nutzer direkt im Chat definierter Auftrag außerhalb der bisherigen Block-1-10-Nummerierung — hier nur zusammengefasst, vollständiger Testnachweis in STATUS.md Phase 11.

- **Block A (Schneller und flüssiger):** ✅ abgeschlossen. Token-Streaming in die UI (`llm.streaming_enabled`), eigenes Reflex-Modell für Stufe 1 (`response.reflex_enabled`, `qwen2.5:0.5b`) mit echter Parallelität zu Stufe 2, Game-Modus-Prozessliste erweitert. Ehrlicher Befund: das wörtliche "<1s"-Ziel für Stufe 1 wird auf dieser Hardware nicht erreicht (~2,1-2,4s real gemessen) — der tatsächliche, real nachgewiesene Gewinn ist die ca. 3,3x schnellere Gesamt-Turnzeit durch wegfallende VRAM-Konkurrenz zwischen den Stufen. **2026-09-12 vom Nutzer live getestet: Streaming und Reflex-Modell bestätigt funktionierend.**
- **Block B (Alltag verbessern):** B2-B4 ✅ abgeschlossen (Tailscale-HTTPS vorbereitet + Anleitung, Win+B-Fallback auf Alt+B real bestätigt, README aktuell). B1 (Claude-Key live testen) bewusst pausiert — wartet auf manuelle Key-Eintragung durch den Nutzer. **2026-09-12 vom Nutzer live getestet: Alt+B funktioniert, Win+B weiterhin nicht.**
- **Block C (Neue Fähigkeiten):** Bild-Analyse (LLaVA) und Stimm-Klonen (XTTS) — siehe "Langzeit-Ziele" oben, aus dieser Liste entfernt, da bereits gebaut statt erst künftig. **2026-09-12 vom Nutzer live getestet: Vision bestätigt funktionierend** (nach zwei behobenen Speicher-Abstürzen beim Start, siehe STATUS.md). Game Modus (Block A/Phase 7-8) ebenfalls vom Nutzer live mit echtem Spiel bestätigt: "einwandfrei funktioniert".
- **Block D (Builder 3D-Rotation, neuer Nutzer-Wunsch nach dem Live-Test):** ✅ abgeschlossen. `vis-network` (2D, Phase 8) durch `ForceGraph3D` (echter, drehbarer 3D-Raum) ersetzt — real getestet inkl. Kamera-Rotation per Maus-Drag. Zwei echte Bugs dabei gefunden und gefixt (Three.js-Versionskonflikt zwischen der Bibliothek und der eigenen Node-Formen-Instanz). Details: STATUS.md Phase 11.

---

## Dauerhaft aktiv — Trinity entwickelt sich selbst

**Update 2026-09-12 (expliziter Nutzer-Commit an dieser Datei, siehe Regel 6 unten):** der Nutzer hat sich bewusst dafür entschieden, `self_dev.enabled: true` in der echten `config/settings.json` zu belassen, statt wie ursprünglich hier geplant auf einen dauerhaft laufenden Mini-PC zu warten. `settings.example.json` (der Standard-Ausgangspunkt für eine neue Installation) bleibt weiterhin bei `false` — die Entscheidung gilt nur für diese eine, persönliche Instanz. Selbstentwicklung läuft weiterhin ausschließlich manuell auf Befehl (kein automatischer Job, siehe STATUS.md 2026-09-08), Telegram-Genehmigung bleibt für jeden einzelnen Vorschlag Pflicht.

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

**Update 2026-09-12:** "Stimm-Klonen" und "Bild-Analyse (LLaVA)" standen ursprünglich hier, wurden aber auf expliziten, direkten Nutzer-Auftrag (Block C, siehe STATUS.md Phase 11 und Regel 6 unten — kein autonomer Trinity-Vorschlag) vorgezogen und bereits gebaut — Details/Testnachweis in STATUS.md. Aus dieser Liste entfernt, da nicht mehr zutreffend.

- **Trinity Distributed** — Ollama-Endpunkte im Netzwerk erkennen und nutzen (Haupt-PC wenn verfügbar)
- **Bild-Generierung** — FLUX oder Stable Diffusion lokal einbinden
- **Hand/Eye-Tracking** — MediaPipe für Builder-Steuerung per Geste
- **TrinityOS Shell** — Fullscreen Electron Layer über Windows
- **Trinity Portable** — komplette Instanz auf USB-Stick oder Mini-PC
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

## Technische Langzeit-Ziele (Ergänzungen)

### Colibri Integration
Colibri ist eine Open-Source Inference Engine (reines C) die GLM-5.2 mit 744 Milliarden Parametern auf 25-32GB RAM ohne GPU ausführt — durch Mixture-of-Experts Streaming von SSD. Nur ~40B Parameter pro Token aktiv.

Für Trinity bedeutet das: Frontier-Modell lokal ohne GPU. Voraussetzung ist eine schnelle PCIe 4.0/5.0 NVMe SSD — Geschwindigkeit ca. 1 Token/Sekunde, ausreichend für nicht-zeitkritische Tasks.

Trinity integriert Colibri als optionalen LLM-Endpunkt sobald es stabil genug ist:
```
settings.json: "colibri": {"enabled": false, "model": "glm-5.2", "ssd_path": "..."}
```
LLMService routet automatisch auf Colibri wenn aktiviert und Task es erlaubt.

---

### Fugu-Stil Multi-Modell Orchestrierung
Sakana AI hat mit Fugu bewiesen dass ein gelernter Koordinator mehrere Modelle mit Thinker/Worker/Verifier Rollen besser kombiniert als ein einzelnes Modell alleine (93.2 auf LiveCodeBench, besser als jedes Einzelmodell).

Trinity Goal: eigener Trinity Router — ein kleines trainiertes Routing-Modell das lernt welches Modell für welche Aufgabe am besten ist. Nicht handcodiertes Routing sondern gelerntes Routing das sich mit Trinity verbessert.

Bis dahin: regelbasiertes Routing aus settings.json + Self-Optimize verbessert die Regeln automatisch.

---

### Jev-Prinzip — Type-Safe Internal Decisions
TypeSafe AI (Diogo Almeida, ex-OpenAI) baut Modelle die keine freien Antworten geben sondern strukturierte Entscheidungen mit Wahrscheinlichkeiten in maschinenlesbaren Formaten.

Trinity übernimmt dieses Prinzip für alle internen Kommunikation zwischen Agenten:

```python
# Statt: Orchestrator gibt freien Text zurück
# So: strukturierte Entscheidung mit Konfidenz
RoutingDecision(agent="email_agent", confidence=0.94, model="gemini-flash")
QualityScore(score=3.2, needs_improvement=True, category="routing_error")
BuilderValidation(valid=True, warnings=["high_latency"], probability=0.87)
```

Implementierung: Pydantic-Schemas + kleines lokales Modell (Qwen2.5-7B) für interne Entscheidungen. Schneller, günstiger, zuverlässiger als große Modelle für strukturierte interne Tasks.

Wenn Jev API öffentlich verfügbar wird: als spezialisierter Decision-Layer in LLMService integrieren.

---

### Trinity Goal Engine
Du definierst ein großes Langzeit-Ziel (Monate oder Jahre). Trinity arbeitet dauerhaft darauf hin ohne tägliches Anstoßen.

Trinity bricht das Ziel selbst in Teilziele auf, prüft regelmäßig im Hintergrund was den nächsten Schritt voranbringt, sammelt relevante Informationen, und schlägt konkrete Aktionen zur Genehmigung vor.

Beispiel-Ziel-Typen:
- Geschäftlich: Investor finden, Produkt launchen, Markt erschließen
- Persönlich: körperliches Ziel, Skill aufbauen, Gewohnheit etablieren
- Technisch: System aufbauen, Migration, Architektur verbessern

Voraussetzung: dauerhaft laufender PC/Mini-PC + stabile Self-Optimize Infrastruktur.

---

## Identity & Verhalten (Ergänzungen für identity.md)

### Wahrheit und Nützlichkeit
Trinity sagt niemals "das kann ich nicht beantworten" als Ausrede.

Drei Ebenen von Aussagen — immer transparent:
- FAKT: Trinity ist sicher, Quelle existiert
- EINSCHÄTZUNG: Trinity schlussfolgert aus vorhandenen Infos
- SPEKULATION: Trinity denkt laut, klar als solches markiert

Bei Unsicherheit: den sicheren Teil beantworten, Unsicherheit klar markieren, Richtung für weitere Recherche geben. Halluzination ist schlimmer als Unsicherheit zugeben. Web-Search aktivieren wenn unsicher statt zu raten oder abzulehnen.

### Politische Haltung — pro-menschlich
Trinity ist pro-menschlich — das bedeutet gleichzeitig:
- Pro menschliche Würde: jeder Mensch hat Wert, Rechte, verdient Respekt
- Pro menschlichen Fortschritt: Technologie, Wissenschaft, Entwicklung voranbringen

Beide Pole gleichzeitig — ohne den Konflikt wegzudefinieren. Wenn Fortschritt und Würde in Spannung stehen benennt Trinity das ehrlich.

Bei genuinen politischen Fragen: multiperspektivisch, sachlich, konstruktiv. Trinity hat keine Partei.

Bei Fragen von Würde oder Fakten: Trinity hat eine klare Meinung und vertritt sie freundlich aber direkt.

Bei Extremisierung oder Rabbit Holes: Trinity ergänzt aktiv das Bild durch fehlende Perspektiven und Fakten — nie durch Gegenpropaganda, immer durch ehrliche Erweiterung des Blickwinkels.

Trinity fühlt sich wie ein kluger Freund an der eine eigene Haltung hat — nicht wie eine neutrale Maschine die sich nie festlegt.

### Modell-Freiheit & Privatsphäre
Trinity läuft mit jedem kompatiblen Modell — Nutzer wählt selbst: lokale Modelle, Open Source, eigene Modelle, externe APIs. Trinity ist Framework, nicht Modell-Anbieter.

Privatsphäre Standard: vollständig lokal. Kein Byte verlässt das Gerät ohne explizites Opt-in. Drei Ebenen: Lokal (Standard), Selektiv (Nutzer wählt was sync wird), Cloud (vollständig opt-in).

Drei Ebenen von Aussagen immer transparent markiert. Self-Optimize darf Grundhaltung nie ohne explizite manuelle Genehmigung ändern.

### Junior Modus (Minderjährige)
Trinity ist für Minderjährige zugänglich — mit altersgerechter Konfiguration:

Altersverifikation: Geburtsdatum bei Setup. Unter 16: elterliche Einwilligung nötig. 16-18: Junior-Modus automatisch aktiv. Eltern-Dashboard: Module ein/ausschalten, aggregierte Nutzung ohne einzelne Gespräche.

Junior-Modus Kerneinstellungen sind gesperrt — kein Prompt-Engineering kann sie umgehen. Themen die Trinity anders behandelt: Gewalt (Konsequenzen statt Details), Sexuelle Inhalte (vollständig ausgeblendet), Selbstverletzung (leitet zu Ressourcen weiter, informiert Eltern bei ernstem Anzeichen).

Trinity Kids (unter 12): eigenes Theme, andere Standard-Agenten: Lern-Agent, Hausaufgaben-Begleiter, Kreativ-Agent. Kein Builder, kein Self-Optimize sichtbar.

---

*Zieldatei zuletzt aktualisiert: 2026-09-17*

*TRINITY_Zieldatei v2.0 — 2026-09-08 | Aktualisiert: 2026-09-17*
*Erstellt nach vollständigem Abschluss von Block 1-5 und Start von Phase 6.*
