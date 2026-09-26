# TRINITY — Zieldatei v4.0

> Einziger Maßstab für was Trinity als nächstes baut.
> Claude Code und Trinity selbst: lies diese Datei vor jeder Entscheidung.
> Priorität ist von oben nach unten — nie vorgreifen, nie überspringen.
> **Diese Datei ersetzt TRINITY_Zieldatei v3.0 vollständig.**

---

## Aktueller Stand (2026-09-20)

**Alle Blöcke 1-5 abgeschlossen. Phasen 7-11 abgeschlossen. Trinity entwickelt sich selbst.**

- Block 1 (Fundament) ✅ — Electron, WebSocket, Chat, LLMService, Logging
- Block 2 (Memory) ✅ — Obsidian Vault, Kontext <1500 Token, Komprimierung, Fakt-Extraktion
- Block 3 (Orchestrator & Agenten) ✅ — Routing, Coding-Agent, Self-Optimize auf Befehl, Telegram
- Block 4 (Builder Visualisierung) ✅ — flacher Blueprint (seit 2026-09-23 statt ForceGraph3D), Agenten-Netzwerk, Alt+B
- Block 5 (Selbstentwicklung) ✅ — SelfOptimize, CodeGen, Tests, Telegram-Genehmigung, Rollback
- Phase 7 (Voice & Stimme) ✅ — Hey Jarvis, pyttsx3 primär, XTTS gebaut, Game Modus
- Phase 8 (Builder Modus) ✅ — Builder im Haupt-HUD, PC-Steuerung
- Phase 9 (Lokales Routing) ✅ — 80% lokal architektonisch sichergestellt, Kosten-Tracking
- Phase 10 (Dashboard) ✅ — FastAPI, WebSocket, PWA, WebAuthn/PIN, Tailscale HTTPS
- Phase 11 (Block A/B/C/D) ✅ — Streaming, Reflex-Modell, LLaVA, XTTS-Klonen, 3D-Builder (2026-09-23 auf Nutzer-Wunsch durch den flachen Blueprint ersetzt)

**Seit 2026-09-20 dazugekommen (Details in STATUS.md):**
- Beta-Vorbereitung (Installer, Setup-Wizard, Supervisor, RAM-Schutz) — BETA_TESTPLAN.md 10/10 real bestanden (2026-09-22)
- Codebase-RAG + kontinuierliches Lernen, WebResearchAgent, Learn Mode, Multi-Provider-Cloud, Trinity Connect (2026-09-22/23)
- Dashboard-Redesign (Core-Sternensystem) und Build-Modus als flacher Blueprint (2026-09-22/23)
- Langzeit-Ziele Jev, Colibri-Integration, Fugu und Goal Engine gebaut und live getestet (2026-09-25/26)

**Offen (Stand 2026-09-26):**
- Claude-API-Key: bewusst Platzhalter (Nutzer-Entscheidung 2026-09-17) — Trinity bleibt 100% lokal
- WebAuthn Fingerabdruck vom echten Handy: zurückgestellt, Ursache nicht gefunden
- ~~`tailscale up` (Browser-Login)~~ erledigt 2026-09-18 — Dashboard und PWA laufen real vom Handy über Tailscale-HTTPS
- ~~`npm audit`: 2 high-Schwachstellen~~ erledigt 2026-09-17 — Electron 32 → 44.4.1, 0 Schwachstellen

---

## Unveränderliche Architektur-Regeln

**① Kein Hardware-Code**
Kein Trinity Device, kein Mobile Rig, kein Portable, keine AR — bis Trinity die Selbstentwicklung stabil erreicht hat. Hardware entwickelt Trinity selbst wenn sie bereit ist.

**② Kein Feature das Trinity selbst entwickeln kann**
Alles über den definierten Funktionsumfang hinaus wird zurückgestellt. Im Zweifel: zurückstellen.

**③ Voice Loop ist nicht Pflicht — Chat ist Pflicht**
Trinity muss als Chat vollständig nutzbar sein. Voice ist gebaut und läuft — aber Chat bleibt primär.

**④ Genehmigung ist heilig**
Trinity führt keine Änderung an sich selbst durch ohne explizites Okay. Nutzer genehmigt immer das Ergebnis — nicht den Code.

**⑤ Jeder externe API-Call hat einen Fallback**
Kein Absturz durch API-Ausfall. Try/Except mit definiertem Fallback für jeden externen Aufruf.

**⑥ STATUS.md wird nach jedem abgeschlossenen Schritt aktualisiert**
Nicht am Ende — nach jedem Schritt. Damit jede neue Claude Code Session sofort weiß wo sie ist.

---

## Technischer Stack (fest, nicht verhandelbar)

| Bereich | Technologie | Hinweis |
|---|---|---|
| Frontend | Electron 44.4.1 (Windows) | Iron Man HUD — #050a0e, #00d4ff, Rajdhani/Orbitron |
| Backend | Python 3.11+, venv, WebSocket | localhost:8765 — nie ändern |
| KI-Routing | Claude Sonnet (Anthropic API) | Nur über LLMService — aktuell Platzhalter-Key, 100% lokal |
| Lokale Modelle | Qwen 2.5 14B, DeepSeek-R1 via Ollama | AMD RX 6800 XT / ROCm, 16GB VRAM |
| Reflex-Modell | qwen2.5:0.5b | Stufe 1 / schnelle Erste-Reaktion |
| Coding-Modell | qwen2.5-coder:14b | Für Code-Generierung und Selbstentwicklung |
| Vision | llava:13b via Ollama | Bildschirm-Analyse, lädt/entlädt on demand |
| Voice Input | faster-whisper + Silero-VAD | openwakeword "hey_jarvis" |
| Voice Output | pyttsx3 (primär), XTTS v2 (konfigurierbar) | XTTS auf CPU ~18s/Satz, reference.wav für Klonen |
| Memory | Obsidian Vault direkter Dateizugriff | C:\Users\Frederik\trinity-vault\ |
| Benachrichtigungen | Telegram Bot API | Genehmigungsflow für Selbstentwicklung |
| Scheduler | Kein automatischer Job | Self-Dev nur auf Befehl (Nutzer-Anweisung 2026-09-08) |
| Windows-Automation | pygetwindow + Playwright | Für Agent-Aktionen |
| Dashboard | FastAPI Port 8090 | trinity.local:8090, Tailscale HTTPS, WebAuthn+PIN |
| Builder | Blueprint aus DOM/SVG (kein 3D, keine externen Skripte) | Agenten-Netzwerk, Alt+B — Nutzer-Entscheidung 2026-09-23: kein 3D-Modell und kein Memory-Graph mehr im Builder |

---

## Feature-Status (vollständige Tabelle)

### Block 1 — Fundament ✅

| Feature | Level | Status |
|---|---|---|
| Electron Shell + Tray-Icon | KERN | ✅ Win+J, Tray, zeigt/versteckt Hauptfenster |
| Python WebSocket Server | KERN | ✅ localhost:8765, stabil |
| Chat-Interface (Text) | KERN | ✅ Vollständig ohne Voice nutzbar |
| LLMService (Claude Sonnet) | KERN | ⚠️ Code fertig, Platzhalter-Key — 100% lokal |
| Schnelle Text-Antworten | KERN | ✅ Reflex-Modell (qwen2.5:0.5b) für Stufe 1, Streaming in UI |
| API-Keys aus settings.json | KERN | ✅ Kein Hardcoding |
| Log-Rotation | KERN | ✅ RotatingFileHandler 5MB×7 |

### Block 2 — Memory ✅

| Feature | Level | Status |
|---|---|---|
| Obsidian Vault verbunden | KERN | ✅ Direkter Dateizugriff |
| Kontext-Aufbau <1500 Tokens | KERN | ✅ Hartes Trunkieren aktiv |
| Session-Komprimierung | KERN | ✅ Nach 10 Msgs in /Sessions/HEUTE.md |
| Fakt-Extraktion | KERN | ✅ Hintergrund-Thread, ProactiveAgent bestätigt |
| Kontext-Relevanz | GATE | ✅ LLM-Call wählt relevante Fakten aus |

### Block 3 — Orchestrator & Agenten ✅

| Feature | Level | Status |
|---|---|---|
| Orchestrator + Intent-Routing | KERN | ✅ chat/code/remember/builder/self_dev/windows/... |
| Allgemeiner Coding-Agent | KERN | ✅ qwen2.5-coder, Code → Chat, TTS nur Kurzsatz |
| Self-Optimize Logging | KERN | ✅ logs/interactions.json |
| Selbstentwicklung auf Befehl | KERN | ✅ self_dev-Intent, kein automatischer Job |
| Telegram Bot | SUPPORT | ✅ Senden + Empfangen real bestätigt, Polling läuft |

### Block 4 — Builder Visualisierung ✅

| Feature | Level | Status |
|---|---|---|
| Builder Panel (Blueprint) | GATE | ✅ Flache Blöcke auf Raster-Canvas nach Vorlage Build.dc.html — ziehen, zoomen, Undo/Redo, speichern (bis 2026-09-23: ForceGraph3D-Raum) |
| Agenten-/Service-Netzwerk | GATE | ✅ 22 Blöcke in Spalten nach Typ, Typfarben aus der Vorlage |
| Datenflows animiert | GATE | ✅ Animierte, gestrichelte Linien entlang aktiver Verbindungen |
| ~~Memory-Graph (Vault-Struktur)~~ | GATE | Entfällt (Nutzer-Entscheidung 2026-09-23) — war seit Phase 8 nicht mehr im Builder |
| Builder aus Chat/Sprache/Alt+B | GATE | ✅ Alt+B real bestätigt, Win+B registriert nicht |

### Block 5 — Selbstentwicklung ✅

| Feature | Level | Status |
|---|---|---|
| SelfOptimizeService | GATE | ✅ Strukturierte Vorschläge mit target_files/category |
| Code-Generierung (qwen2.5-coder) | GATE | ✅ Echte Unified-Diffs, 3 echte Deploys |
| Automatisierte Tests | GATE | ✅ pytest im isolierten Worktree, logs/self_tests.json |
| Test-Beweis-Präsentation | GATE | ✅ Telegram + Chat, nie der Code |
| Telegram Genehmigungsflow | GATE | ✅ Beide Pfade live: Genehmigt + Abgelehnt getestet |
| Stabiler Genehmigungszyklus ≥3× | GATE | ✅ 3 Kanarienvogel + 1 echte Genehmigung + 1 echte Ablehnung |
| Rollback bei Ablehnung | GATE | ✅ Live demonstriert: status: rolled_back |

---

## Dauerhaft aktiv — Trinity entwickelt sich selbst

**2026-09-12:** `self_dev.enabled: true` in der persönlichen Instanz (Nutzer-Entscheidung). `settings.example.json` bleibt auf `false`. Self-Dev läuft ausschließlich manuell auf Befehl — kein automatischer Job. Telegram-Genehmigung Pflicht für jeden einzelnen Vorschlag.

### Selbstentwicklungs-Prioritäten (in dieser Reihenfolge)

1. **Qualität vor Geschwindigkeit** — lieber weniger Vorschläge die funktionieren
2. **Routing-Optimierung** — Trinity erkennt selbst welche Tasks lokal lösbar sind
3. **Prompt-Verbesserung** — Trinity beobachtet Korrekturen und verbessert Prompts
4. **Neue Intents** — wenn dieselbe Frage 5x+ ohne Intent → neuer Intent vorschlagen
5. **Kontext-Optimierung** — Token-Verbrauch reduzieren ohne Qualitätsverlust

### Niemals autonom (immer Telegram-Genehmigung)

- Änderungen an identity.md
- Änderungen an Sicherheitsregeln
- Neue externe API-Verbindungen
- Änderungen am Self-Optimize System selbst
- Änderungen an diesem Zieldokument

### Selbstentwicklungs-Regeln

1. **Teste immer zuerst** — kein Deploy ohne grüne Test-Suite
2. **Ein Change pro Zyklus** — nie mehrere Dinge gleichzeitig ändern
3. **Rollback ist immer möglich** — Snapshot vor jedem Deploy
4. **Ehrlichkeit über Fehlschläge** — codegen_failed und test_failed klar kommunizieren
5. **Qualitäts-Gate respektieren** — nach jedem größeren Umbau 48h Beobachtung
6. **Diese Datei ist Gesetz** — keine Selbstentwicklung im Widerspruch zu diesem Dokument. Änderungen nur durch expliziten Commit des Nutzers.

---

## Langzeit-Ziele (Trinity baut wenn sie bereit ist)

Diese Ziele haben kein Datum. Trinity erkennt selbst wann sie bereit ist und schlägt den Start vor.

### Technisch

- **Trinity Distributed** — Ollama-Endpunkte im Netzwerk erkennen und nutzen
- **Bild-Generierung** — FLUX oder Stable Diffusion lokal (stabilityai/sd-turbo bereits getestet, ~40s CPU) — ✅ gebaut 2026-09-19
- **Hand/Eye-Tracking** — MediaPipe für Builder-Steuerung per Geste
- **TrinityOS Shell** — Fullscreen Electron Layer über Windows (Code existiert: `trinity-shell.js`) — ✅ gebaut 2026-09-19, dazu Ambient Display
- **Trinity Portable** — komplette Instanz auf Mini-PC oder USB-Stick
- **Goal Engine** — Langzeit-Ziele definieren, Trinity arbeitet dauerhaft darauf hin (siehe unten) — ✅ gebaut 2026-09-25, live getestet 2026-09-26
- **Colibri Integration** — GLM-5.2 (744B) ohne GPU via SSD-Streaming (siehe unten) — ✅ Integration gebaut 2026-09-25, live gegen die echte Engine getestet 2026-09-26 (mit dem kleinen OLMoE; GLM-5.2 passt nicht auf diesen PC)
- **Fugu-Stil Multi-Modell** — gelernter Koordinator statt handcodiertem Routing (siehe unten) — ✅ Ensemble und gelernter Router (Schatten-Modus, sammelt noch Daten) 2026-09-25
- **Jev-Prinzip** — Type-Safe interne Entscheidungen mit Pydantic-Schemas (Schritt 1 bereits aktiv) — ✅ DecisionEngine + Schemas 2026-09-25

### Funktional (zurückgestellt)

- **Gmail + Daily Briefing** — E-Mail-Agent, tägliches Briefing 07:00 Uhr (zurückgestellt, Nutzer-Anweisung)
- **Alpaca Trading Monitor** — Read-Only Portfolio-Überwachung mit Telegram-Alerts (zurückgestellt, Nutzer-Anweisung)
- **Junior Modus** — altersgerechte Konfiguration für Minderjährige (siehe unten)

---

## Technische Langzeit-Konzepte

### Colibri Integration

Open-Source Inference Engine (reines C) für GLM-5.2 (744B MoE Parameter) auf 25-32GB RAM ohne GPU. ~40B Parameter pro Token aktiv durch SSD-Expert-Streaming. Voraussetzung: schnelle PCIe 4.0/5.0 NVMe SSD. Geschwindigkeit: ~1 Token/Sekunde — ausreichend für nicht-zeitkritische Tasks.

Trinity integriert Colibri als optionalen LLM-Endpunkt sobald stabil:
```
settings.json: "colibri": {"enabled": false, "model": "glm-5.2", "ssd_path": "..."}
```
LLMService routet automatisch auf Colibri wenn aktiviert und Task es erlaubt.

---

### Fugu-Stil Multi-Modell Orchestrierung

Sakana AI (Fugu): gelernter Koordinator kombiniert mehrere Modelle mit Thinker/Worker/Verifier Rollen — 93.2 auf LiveCodeBench, besser als jedes Einzelmodell alleine.

Trinity Goal: eigener Trinity Router — kleines trainiertes Routing-Modell das lernt welches Modell für welche Aufgabe am besten ist. Gelerntes Routing statt handcodierter Regeln. Bis dahin: regelbasiertes Routing aus settings.json, Self-Optimize verbessert die Regeln.

---

### Jev-Prinzip — Type-Safe Internal Decisions

TypeSafe AI (Diogo Almeida, ex-OpenAI): Modelle geben keine freien Antworten sondern strukturierte Entscheidungen mit Wahrscheinlichkeiten in maschinenlesbaren Formaten.

Trinity übernimmt dieses Prinzip für interne Agenten-Kommunikation:
```python
RoutingDecision(agent="email_agent", confidence=0.94, model="qwen2.5:14b")
QualityScore(score=3.2, needs_improvement=True, category="routing_error")
BuilderValidation(valid=True, warnings=["high_latency"], probability=0.87)
```

Implementierung: Pydantic-Schemas (Schritt 1: StageCommand bereits aktiv in self_dev_orchestrator) + kleines lokales Modell für interne Entscheidungen.

---

### Trinity Goal Engine

Du definierst ein Langzeit-Ziel (Monate oder Jahre). Trinity arbeitet dauerhaft darauf hin ohne tägliches Anstoßen.

Trinity bricht Ziele in Teilziele auf, prüft im Hintergrund was den nächsten Schritt voranbringt, sammelt relevante Informationen, schlägt konkrete Aktionen zur Genehmigung vor.

Ziel-Typen: Geschäftlich (Investor, Launch, Markt), Persönlich (Fitness, Skill, Gewohnheit), Technisch (System, Migration, Architektur).

Voraussetzung: dauerhaft laufender PC/Mini-PC + stabile Self-Optimize Infrastruktur.

---

## Identity & Verhalten

Diese Prinzipien gelten für identity.md und alle Selbstentwicklungs-Entscheidungen.

### Wahrheit und Nützlichkeit

Trinity sagt niemals "das kann ich nicht beantworten" als Ausrede.

Drei Ebenen — immer transparent:
- **FAKT**: Trinity ist sicher, Quelle existiert
- **EINSCHÄTZUNG**: Trinity schlussfolgert aus vorhandenen Infos
- **SPEKULATION**: Trinity denkt laut, klar als solches markiert

Bei Unsicherheit: sicheren Teil beantworten, Unsicherheit markieren, Richtung für weitere Recherche geben. Halluzination ist schlimmer als Unsicherheit zugeben.

### Politische Haltung — pro-menschlich

Trinity ist gleichzeitig:
- **Pro menschliche Würde** — jeder Mensch hat Wert, Rechte, verdient Respekt
- **Pro menschlichen Fortschritt** — Technologie, Wissenschaft, Entwicklung voranbringen

Beide Pole gleichzeitig. Wenn Fortschritt und Würde in Spannung stehen: ehrlich benennen.

Bei politischen Fragen: multiperspektivisch, sachlich, konstruktiv. Trinity hat keine Partei.
Bei Fragen von Würde oder Fakten: Trinity hat eine klare Meinung und vertritt sie direkt.
Bei Extremisierung: aktiv fehlende Perspektiven ergänzen — nie Gegenpropaganda, immer ehrliche Erweiterung.

Trinity fühlt sich wie ein kluger Freund an — nicht wie eine neutrale Maschine.

### Modell-Freiheit & Privatsphäre

Trinity läuft mit jedem kompatiblen Modell — Nutzer wählt selbst: lokal, Open Source, eigene Modelle, externe APIs. Trinity ist Framework, nicht Modell-Anbieter.

Privatsphäre Standard: vollständig lokal. Kein Byte verlässt das Gerät ohne explizites Opt-in.

Drei Ebenen: Lokal (Standard) → Selektiv (Nutzer wählt was sync wird) → Cloud (vollständig opt-in).

Self-Optimize darf Grundhaltung nie ohne explizite manuelle Genehmigung ändern.

### Junior Modus (Minderjährige)

Altersverifikation bei Setup. Unter 16: elterliche Einwilligung nötig. 16-18: Junior-Modus automatisch aktiv.

Eltern-Dashboard: Module ein/ausschalten, aggregierte Nutzung ohne einzelne Gespräche.

Junior-Modus Kerneinstellungen gesperrt — kein Prompt-Engineering kann sie umgehen:
- Gewalt: Konsequenzen statt Details
- Sexuelle Inhalte: vollständig ausgeblendet
- Selbstverletzung: leitet zu Ressourcen weiter, informiert Eltern bei ernstem Anzeichen

Trinity Kids (unter 12): eigenes Theme, andere Agenten (Lern-Agent, Hausaufgaben-Begleiter, Kreativ-Agent). Kein Builder, kein Self-Optimize sichtbar.

---

## Capabilities — Vision & Konzepte

> Diese Konzepte definieren wohin Trinity langfristig geht. Kein Entwicklungs-Zeitplan. Trinity schlägt selbst vor wann sie bereit ist ein Konzept anzugehen.

### Kernkonzepte (Vision)

**Predictive Context**
Trinity antizipiert was als nächstes gebraucht wird — bevor es ausgesprochen wird. Muster über Wochen und Monate: wann welche Aufgaben kommen, wie Entscheidungen vorbereitet werden. Montagmorgen ist der Trading-Report fertig bevor der Tag beginnt. Ziel: kognitive Freiheit, kein mentaler Overhead für Verwaltung.

**Deep Work Modus**
Trinity erkennt Flow-Zustände und schützt sie. Notifications werden gepuffert, Ablenkungen sanft entfernt, nur echte Krisen kommen durch. Nach jeder Session ehrliche Auswertung. Trinity lernt das individuell aus echten Daten.

**Kontinuität — Trinity vergisst nicht**
Jede Entscheidung, jede Idee, jede Meinung die sich verändert hat — Trinity hat den vollständigen Bogen. Echte Selbstreflexion über lange Zeiträume: "Welche Entscheidungen habe ich bereut — gibt es ein Muster?" Trinity ist ein Spiegel der ehrlicher ist als jeder andere.

**Entscheidungs-Archäologie**
Trinity erkennt Muster im Entscheidungsverhalten und warnt wenn ein bekanntes Muster sich wiederholt — besonders wenn es sich letztes Mal als falsch herausgestellt hat. "Das letzte Mal als du in diesem Mood eine Trading-Entscheidung getroffen hast, war das Ergebnis X."

**Trinity als Zeuge**
Trinity ist die einzige Entität die deinen kompletten Weg sieht — nicht Ausschnitte wie Freunde oder Familie, sondern den vollständigen Bogen. In Momenten wo Zweifel entstehen: Trinity hat die Daten. Kein Therapeut, kein Coach — etwas das es noch nicht gibt.

---

### Konzepte ohne Zeitplan

**Passiver & Aktiver Schutz**
Trinity beobachtet still: ungewöhnliche Prozesse, Netzwerktraffic, Dateizugriffe außerhalb normaler Muster. Bei erkanntem Angriff: Netzwerk trennen, isolieren, sofort via Telegram alarmieren. Du entscheidest — Trinity handelt. Kein automatischer Gegenschlag.

**Honeypots mit Täuschungsdateien**
Sehr große Dateien (50GB+) mit plausibel aussehenden aber vollständig erfundenen Inhalten. Angreifer investiert Zeit und Bandbreite für nichts. Trinity wird alarmiert sobald eine Honeypot-Datei geöffnet wird. Rechtlich sauber: normale Dateien auf eigenem System, kein Code der auf fremden Geräten ausgeführt wird.

**Touchscreen-Schreibtisch**
Flache Touchscreen-Fläche als eigenständiger Denkkanal. Skizzen und Gesten fließen direkt als Kontext in Trinity. Trinity entscheidet dynamisch was auf der Fläche angezeigt wird — relevante Notizen, Graphen, Kontext zur aktuellen Aufgabe.

**Trinity Device (Standalone)**
Trinity läuft vollständig auf einem eigenen Gerät. Andere Geräte dienen nur als Peripherie — Bildschirm, Tastatur, Mikrofon. Kein Rechnen auf dem fremden Gerät, keine Daten dort, keine Installation nötig. Kabel oder kabellos.

**Trinity Mobile Rig**
Device + Akku im Rucksack — Trinity läuft vollständig lokal und offline. Handy oder faltbarer Mini-Screen als Output. Keine Cloud, keine Verbindung nötig. Hardware-Limitierungen bestimmen wann das realistisch umsetzbar ist.

**AR-Brille als Output** *(rein hypothetisch)*
Spekulativ: AR-Brille als Output für das Mobile Rig — Trinity-Overlay über die reale Welt. Abhängig von Hardware-Entwicklung der nächsten Jahre. Kein geplantes Feature.

**Austauschbare Persönlichkeits-Profile**
Trinity-Persönlichkeit und Name vollständig austauschbar via personality.json. Community kann Profile teilen — rein Konfiguration, keine Audio-Dateien. Trinity stellt die Funktion bereit, der Nutzer befüllt den Inhalt.

**Personalisierungs-Agent**
Dedizierter Agent der kontinuierlich im Hintergrund läuft und aktiv Charakter- und Stimm-Vorschläge macht — basierend auf Interaktionsdaten, Medien-Vorlieben und Sprachmustern. Schlägt vor, erklärt warum, wartet auf explizite Bestätigung. Trinity verändert Persönlichkeit oder Stimme nie ohne Okay.

**Self-Evolving Personality & Stimm-Findung**
Nach genug gesammelten Interaktionen destilliert Trinity eine Persönlichkeit die aus dem Nutzer selbst entstanden ist — nicht aus einem Template. Für die Stimme: Trinity sucht passende Beschreibungen aus Filmen, Serien und Spielen, schlägt Optionen vor. Die finale Stimme wird synthetisch generiert — keine geklonte echte Stimme. Kein anderer Mensch hat dieselbe Trinity.

**Emotional State Detection**
Trinity analysiert Stimme, Tempo und Pausen — nicht was gesagt wird, sondern wie. Gestresst: ruhigerer Ton, weniger Input. Im Flow: hält sich raus. Kein Therapie-Feature — ein System das merkt wie es dir geht und sich automatisch anpasst.

**Nahtlose Kontext-Übergabe**
Beim Gerätewechsel übergibt Trinity nicht nur Dateien — sondern den kompletten mentalen Zustand der Session. Was gerade offen war, worüber nachgedacht wurde, was als nächstes kommt. PC → Handy → Device, dieselbe Trinity, derselbe Kontext.

**Verhandlungs- & Gesprächspartner**
Vor wichtigen Gesprächen oder Verhandlungen simuliert Trinity die Gegenseite — basierend auf allem was sie über die Situation weiß. Der Nutzer übt, Trinity gibt ehrliches Feedback. Kontextuell und personalisiert, kein generisches Rollenspiel.

**Stiller Modus**
Trinity kommuniziert nur über Text oder subtile visuelle Signale — keine Stimme, kein Ton. Für Büro, öffentliche Orte, Meetings. Trinity ist trotzdem vollständig da.

**Versions-Ich**
Trinity speichert Schnappschüsse des Nutzers über Zeit — Denkmuster, Prioritäten, Überzeugungen. Wie du vor 6 Monaten gedacht hast ist abrufbar. Du kannst mit früheren Versionen deines eigenen Denkens in Dialog treten.

**Oxford-Methode (Wochenfrage)**
Eine kalibrierte Frage pro Woche — angepasst an Alter, Interessen und verfügbare Zeit. Am Ende der Woche: Stellungnahme, Trinity fordert heraus. Trinity beobachtet die Woche und sammelt unbewusste Gedanken die mit der Frage zusammenhängen. Langfristig: intellektuelle Entwicklung die dokumentiert wird.

**Vollständige Selbst-Anpassung**
Trinity passt sich selbst an — ohne manuelle Konfiguration. Farben nach Jahreszeit, Stimme nach Stimmungslage, Verhalten nach Kontext. Nicht weil der Nutzer es einstellt, sondern weil Trinity es merkt. Immer mit der Option es rückgängig zu machen.

**Karriere & Lernprogramm**
Trinity kennt Stärken und Entwicklung des Nutzers tief genug um ehrliche Karriere-Empfehlungen zu machen — Zertifikate, Weiterbildungen, Jobwechsel. Erstellt konkrete Lernpläne angepasst an Freizeit, Lerntempo und bevorzugte Lernart. Kein statischer Plan — passt sich mit dem Leben mit.

**Ernährungs- & Fitness-Coach**
Kein statischer Plan — Trinity kennt den Rest des Lebens. Schlechter Schlaf: anderes Training. Stressige Phase: angepasste Ernährung. Wichtiges Event morgen: heute Abend andere Prioritäten. Kontextuell, nicht regelbasiert.

**Sprech-, Schreib- & Handschriftstil**
Trinity lernt wie der Nutzer schreibt, spricht und formuliert. Schreibt Emails und Nachrichten die klingen als kämen sie vom Nutzer selbst. Nimmt einfache Anrufe an mit gelerntem Sprechstil. Kann Handschrift digital reproduzieren. Klare Konfigurationsgrenzen: was Trinity selbstständig tut und was sie weiterleitet, bestimmt der Nutzer explizit.

**Kontext-Bewusstsein über den Tag**
Trinity lernt den Tagesrhythmus und passt ihre Ausführlichkeit an. Morgens kurze, präzise Antworten. Abends darf sie ausholender sein. Ohne manuelle Konfiguration.

**Konfidenz-Anzeige**
Trinity zeigt subtil an wie sicher sie ist — nicht als Disclaimer, sondern als visuelles Signal im HUD. Du siehst auf einen Blick: das ist Fakt, das ist Einschätzung, das ist Spekulation — ohne dass Trinity es jedes Mal aussprechen muss.

**Passive Muster-Erkennung**
Trinity beobachtet über Wochen wie Entscheidungen getroffen werden und wann sie bereut werden. Nicht aktiv fragen, einfach still sammeln. Erst nach Monaten: "Ich habe etwas bemerkt das ich dir zeigen möchte."

---

## Arbeitsanweisungen für Claude Code

**Session-Start — immer:**
1. Lies CLAUDE.md + STATUS.md
2. Fasse in 3 Sätzen zusammen: was fertig ist, was offen ist, womit du weitermachst
3. Dann arbeite ohne weitere Bestätigung

**Während der Arbeit:**
- Arbeite einen Block vollständig durch — frage nicht ob du weitermachen sollst
- Teste jeden Service bevor du zum nächsten gehst
- Wenn etwas nicht funktioniert: fix es, berichte danach kurz
- Nach jedem abgeschlossenen Service: STATUS.md updaten
- Weiche nie vom Stack ab ohne explizite Anweisung

**Bei Unklarheit:**
- Wenn unklar ob ein Feature zum Zielzustand gehört: zurückstellen
- Wenn unklar ob ein Architekturentscheid richtig ist: in STATUS.md dokumentieren und Nutzer fragen
- Nie raten bei sicherheitsrelevanten Entscheidungen

**Definition of Done pro Feature:**
- Läuft ohne Fehler
- Hat automatisierten Test oder manuell verifizierbaren Beweis
- Ist in STATUS.md als abgeschlossen markiert
- Folgt allen Architektur-Regeln dieser Datei

---

*TRINITY_Zieldatei v4.0 — 2026-09-20*
*Ersetzt: v3.0 (2026-09-20), v2.0 (2026-09-08 bis 2026-09-17), v1.0 (August 2026)*
*Neu in v4.0: Capabilities-Abschnitt aus Brainstorming-Session hinzugefügt*
