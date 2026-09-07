# TRINITY — Build Status

> Claude Code: Lies diese Datei + CLAUDE.md + TRINITY_Zieldatei.md am Anfang jeder Session. Fasse in 3 Sätzen zusammen was fertig ist, was offen ist, und womit du weitermachst. Dann arbeite ohne weitere Bestätigung.

## Priorität: TRINITY_Zieldatei.md

Seit 2026-09-07 gilt **TRINITY_Zieldatei.md** als Maßstab für Priorität und Reihenfolge — sie definiert den einen Zielpunkt (autonome Selbstentwicklung) und stuft Voice-Politur (ROCm/GPU, Mikro-Kalibrierung, Wake-Word-Live-Test) explizit als "zurückgestellt bis Chat stabil" ein. **CLAUDE.md bleibt in Kraft** für Architektur-Stil, Ordnerstruktur und die zehn Architektur-Regeln — beide Dateien widersprechen sich dort nicht. Diese STATUS.md ist ab jetzt nach den Blöcken 1-5 der Zieldatei gegliedert statt nach der alten "Neustart Phase 1-4"-Struktur. Der vollständige Umsetzungsplan liegt als Roadmap vor (Phasen 0-6, siehe Git-Historie/Claude-Code-Session vom 2026-09-07).

Die frühere Referenz auf eine `SESSION_START_PROMPT.md` (in einer älteren Fassung dieser Datei) verwies auf eine Datei, die nie im Repo existiert hat — der Verweis wurde entfernt. CLAUDE.md + TRINITY_Zieldatei.md sind die einzigen kanonischen Anker-Dokumente.

**2026-09-07 — Aufräumen vor dem Weiterbauen:** Der Arbeitsbaum enthielt ~85 unkommittete Änderungen aus einer vorherigen Session (3D-Builder-Graph, XTTS-Standardstimme, dauerhafter Gesprächsmodus, zweistufige Antworten, plus das Entfernen toter Services). Diese wurden in mehrere logische Commits aufgeteilt und committet. Vier Dokumente, die dabei ohne Ersatz von der Festplatte verschwunden waren (`infos/TRINITY_Capabilities.docx`, `infos/TRINITY_MVP_f1nal.docx`, `infos/TRINITY_DISPLAY_SPEC.md`, `infos/Trinity_Hardware_Vision.md`), sowie das gelöschte `README.md`, wurden aus der Git-Historie wiederhergestellt — sie sind wertvoller Kontext, ihr Verlust war keine bewusste Entscheidung der Zieldatei.

---

## Ist-Zustand gegen TRINITY_Zieldatei.md

Verifiziert durch tatsächliches Lesen des aktuellen Codes (nicht aus einer älteren Status-Fassung übernommen).

### Block 1 — Fundament

| Feature | Level | Status | Notiz |
|---|---|---|---|
| Electron Shell + Tray-Icon | KERN | ✅ | `electron/main.js` — Tray, Win+J, zeigt/versteckt Hauptfenster |
| Python WebSocket Server | KERN | ✅ | `backend/main.py`, `TrinityCore`, localhost:8765, stabil |
| Chat-Interface (Text) | KERN | ✅ | `index.html`/`app.js` — voll nutzbar **ohne** Voice, kein Mikro-Code in Electron |
| LLMService (Claude Sonnet) | KERN | ⚠️ | Code echt & funktionsfähig (`llm_service.py`), aber Platzhalter-Key in `settings.json` — noch nie mit echtem Key gegen Claude getestet |
| Schnelle Text-Antworten <2s | KERN | ⚠️ | Two-Stage gilt jetzt für **jede** Chat-Nachricht (nicht mehr nur ab 8 Wörtern, `backend/main.py::_should_two_stage`) — real gegen 3 Zyklen verifiziert. **Ehrliche Einschränkung**: auf der echten Hardware (RX 6800 XT, warmes `qwen2.5:14b`, 100% GPU) liegt selbst die kurze Stufe-1-Antwort bei ~2,4-3,5s (Time-to-first-Token real gemessen), nicht <2s — ein literales <2s-Ziel würde entweder Token-Streaming in die UI oder ein zusätzliches, sehr kleines Reflex-Modell erfordern (Stack-Änderung, nicht ohne Rücksprache) |
| API-Keys aus settings.json | KERN | ✅ | `config.py`, kein Hardcoding |
| Log-Rotation | KERN | ✅ | `logger.py`, RotatingFileHandler 5MB×7 |

### Block 2 — Memory

| Feature | Level | Status | Notiz |
|---|---|---|---|
| Obsidian Vault verbunden | KERN | ✅ | Direkter Dateizugriff, `memory_service.py` |
| Kontext-Aufbau <1500 Tokens | KERN | ✅ | Hartes Trunkieren ergänzt: bei Überschreitung werden älteste aktive Nachrichten gekürzt (identity.md/Fakten bleiben unangetastet). Real getestet: 8 lange Nachrichten + Budget 100 Tokens → auf 2 gekürzt, 91 Tokens, kein Crash |
| Session-Komprimierung | KERN | ✅ | Nach 10 Nachrichten, getestet |
| Fakt-Extraktion "automatisch" | KERN | ✅ | Neuer, vom "merke dir"-Pfad getrennter Mechanismus (`MemoryService.maybe_extract_fact()`, läuft als Hintergrund-Thread pro Chat-Turn, verzögert die Antwort nicht). Real gegen Ollama kalibriert: klare Fakten ("Mein Name ist Frederik.", "Ich arbeite als Elektriker.") werden korrekt gespeichert, Small-Talk ("Ich habe gerade Hunger.") korrekt verworfen. `ProactiveAgent` bestätigt neu gemerkte Fakten einmalig ("Kurz notiert: …") |
| Kontext-Relevanz (Trinity entscheidet) | GATE | ✅ | `MemoryService._select_relevant_facts()` — bei >5 Fakten wählt ein LLM-Call nur die für die aktuelle Nachricht relevanten aus (Auswahl, kein Umformulieren). Real getestet: 7 Fakten, Frage nach dem Beruf → korrekt nur der Berufs-Fakt behalten. Bei Fehler/Timeout: alle Fakten unverändert (nie stillschweigend Kontext verlieren) |

### Block 3 — Orchestrator & Agenten

| Feature | Level | Status | Notiz |
|---|---|---|---|
| Orchestrator + Agent-Routing | KERN | ✅ | `classify_intent()` — chat/remember/**code**/windows/email(-stub)/briefing(-stub)/stage(-stub) |
| Allgemeiner Coding-Agent | KERN | ✅ | Neuer `code`-Intent (`orchestrator.handle_code()`) routet über `task_type="code"` (qwen2.5-coder). Antwort hat zwei getrennte Texte: voller Code/Markdown geht in den Chat, gesprochen wird nur "Ich hab dir Code geschrieben — schau ins Chat-Fenster." Real getestet: `classify_intent()` 8/8 Beispielsätze korrekt, End-to-End-Aufruf liefert echten, lauffähigen Code im Chat, TTS bekommt nur den Kurzsatz |
| Self-Optimize-Logging | KERN | ✅ | `logs/interactions.json`, echte Nutzungsdaten vorhanden |
| Nightly Job 03:30 | KERN | ✅ | APScheduler, geplant und geloggt |
| Telegram Bot | SUPPORT | ⚠️ | Senden weiterhin real getestet. **Neu**: `start_polling()`/`stop_polling()` — Long-Poll-Infrastruktur zum Empfangen (Daemon-Thread, Offset persistiert in `logs/telegram_offset.json` VOR Callback-Aufruf, `telegram.allowed_user_id`-Whitelist). Getestet mit gemocktem `requests.get` (echter Bot-Token/Chat fehlt weiterhin) — Whitelist filtert korrekt, Offset persistiert korrekt, kein Endlos-Spam bei leeren Ergebnissen, No-Op ohne Token. Noch nicht in `TrinityCore` verdrahtet (kein Konsument bis Block 5) |

### Block 4 — 3D Builder Visualisierung

| Feature | Level | Status | Notiz |
|---|---|---|---|
| Three.js Builder Panel | GATE | ✅ | `trinity-builder.js` + `builder3d.js`. **`builder.enabled` jetzt standardmäßig `true`** (in `settings.example.json` UND der echten `config/settings.json`) — real per Playwright/Electron-Screenshot verifiziert (siehe unten), keine Konsolen-/Seiten-Fehler |
| Agenten-/Service-Netzwerk visualisiert | GATE | ✅ | `graph_state_service.py` — Nodes für Orchestrator/Services/Modelle/Vault. Real verifiziert: 17 Nodes/13 Edges, echte Live-Daten (z.B. "BudgetGuard $0.00 / $2.00 heute") |
| Datenflows sichtbar | GATE | ✅ | Animierte Flow-Kugeln entlang aktiver Kanten |
| Memory-Graph (Vault-Struktur) | GATE | ✅ | Neuer `vault_graph`-Broadcast (`GraphStateService.vault_snapshot()`) — echte Vault-Struktur (identity.md, Fakten/Sessions/Projekte/Entscheidungen/FAQs + Dateien darin) als radialer Baum, inkl. echter Obsidian-`[[Wikilink]]`-Kanten zwischen Notizen. Umschaltbar per neuem "Memory anzeigen"-Button im Builder-Fenster (`builder.js`/`builder3d.js`, eigene VAULT-Layout-Spalte). Real gegen den echten Vault verifiziert: 12 Nodes/11 Edges, korrektes radiales Rendering (Screenshot bestätigt) |
| Builder aus Chat/Sprache aufrufbar | GATE | ✅ | Neuer `builder`-Intent ("öffne den Builder", "zeig mir den Graphen") broadcastet `type:'open_builder'`, das Electron-seitig denselben Pfad wie der Button auslöst. Zusätzlich neues Tastenkürzel **Win+B** (`electron/main.js`, analog zu Win+J). Real end-to-end getestet: Chat-Text → `open_builder`-Broadcast bestätigt |

### Block 5 — Selbstentwicklung (der Endpunkt)

| Feature | Level | Status | Notiz |
|---|---|---|---|
| SelfOptimizeService vollständig | GATE | ❌ | Liefert aktuell nur einen einzelnen Textsatz-Vorschlag, keine strukturierten, umsetzbaren Vorschläge |
| Code-Generierung (qwen2.5-coder) | GATE | ❌ | Nicht gebaut |
| Automatisierte Tests | GATE | ❌ | Nicht gebaut — es existiert aktuell **kein einziger** Backend-Test |
| Test-Beweis-Präsentation | GATE | ❌ | Nicht gebaut |
| Telegram Genehmigungsflow | GATE | ❌ | Nicht gebaut |
| Stabiler Genehmigungszyklus (≥3×) | GATE | ❌ | Nicht gebaut |
| Rollback bei Ablehnung | GATE | ❌ | Nicht gebaut |

---

## Phase 1 — Block 1 (Fundament): abgeschlossen

- **<2s-Erstantwort**: `_should_two_stage()` löst nicht mehr nur ab >8 Wörtern aus, sondern für jede `chat`-Nachricht (sofern `response.two_stage_enabled`). Real gegen laufendes Ollama getestet: eine 5-Wort-Nachricht ("Wie spät ist es gerade?") löst jetzt korrekt Stufe 1 + Stufe 2 aus, vorher wäre sie in den langsameren Ein-Schritt-Pfad gelaufen. 3 Voice-Loop-Zyklen (kanonische Text-Ersetzung statt Mikro) liefen fehlerfrei durch, Status-Sequenz `listening → thinking → idle` korrekt, keine Hänger.
- Echte Hardware-Messung (wichtig für künftige Erwartungen): kalter `qwen2.5:14b`-Aufruf ~34s, warmer Aufruf ~3-3,5s Gesamtzeit / ~2,4s bis zum ersten Token (auch mit Streaming) — physikalische Untergrenze auf dieser Hardware mit dem aktuellen 14B-Modell-Stack, nicht durch Two-Stage allein unterschreitbar.
- **Claude-Key-Verifikation**: weiterhin blockiert — `anthropic.api_key` in `config/settings.json` ist noch der Platzhalter `sk-ant-DEIN-KEY`. Sobald ein echter Key hinterlegt ist, einmal `LLMService.ask()` + `logs/tokens.json`-Eintrag live verifizieren.
- Restliche Block-1-Punkte (Electron/Tray, WebSocket, Chat-Interface, Keys-aus-Settings, Log-Rotation) waren bereits grün, keine Änderung nötig.

## Phase 2 — Block 2 (Memory): abgeschlossen

Alle drei offenen Punkte real gegen laufendes Ollama getestet (siehe Tabelle oben für Details): hartes Token-Budget, automatische Fakt-Extraktion (getrennt vom expliziten "merke dir"), Kontext-Relevanz-Filter für Fakten. `get_context()` hat jetzt die Signatur `get_context(current_message="", model_router=None)` — beide Parameter optional, alte Aufrufer ohne Argumente funktionieren unverändert (Fallback: keine Relevanz-Filterung, nur harte Truncation).

## Phase 3 — Block 3 (Orchestrator & Agenten): abgeschlossen

Neuer `code`-Intent + Telegram-Long-Poll-Infrastruktur (Details siehe Tabelle oben). 5-Zyklen-Regressionstest über alle Intents (chat/code/remember/windows/chat) real durchgelaufen: State-Sequenz `listening → thinking → idle` 5× korrekt, kein Einfrieren. Dabei ein echter, transienter Ollama-Timeout bei Zyklus 1 beobachtet (`Read timed out` bei primärem UND Fallback-Modell) — der ModelRouter/Two-Stage-Fallback hat das genau wie vorgesehen abgefangen (Antwort blieb auf Stufe 1 begrenzt, kein Crash, kein Hänger). Zyklus 4 ("Öffne den Taschenrechner") hat real den Windows-Taschenrechner geöffnet (echter, gewollter Seiteneffekt des Windows-Agenten, kein Bug).

## Phase 4 — Block 4 (3D Builder): abgeschlossen

Alle drei offenen GATE-Punkte geschlossen (Details siehe Tabelle oben). Real end-to-end mit einem echten laufenden Backend + einem via Playwright gesteuerten echten Electron-Builder-Fenster verifiziert (native Windows-Anwendung, kein Headless-Trick nötig): Services-Graph rendert mit 17 echten Nodes/13 Edges, Umschalten auf "Memory anzeigen" rendert den Vault-Graphen mit 12 Nodes/11 Edges (radialer Baum: Vault-Wurzel → Ordner → Dateien), Knoten-Klick + Inspector funktionieren in beider Ansicht, keine Konsolen-/Seiten-Fehler in beiden Ansichten. `builder.enabled` steht jetzt standardmäßig auf `true` (sowohl `settings.example.json` als auch die echte `config/settings.json`).

## Bekannte Probleme

- Kein echter Anthropic-Key hinterlegt — Claude-Eskalation nicht live getestet (Nutzer-Aktion nötig).
- Kein echter Telegram Bot-Token/Chat-ID hinterlegt — Senden nur gegen fehlende Konfiguration getestet.
- `README.md` enthält noch veraltete Verweise (z.B. Piper statt XTTS als Standardstimme) — Aktualisierungspass steht aus, kosmetisch, keine Funktionsauswirkung.
- `npm audit` meldet 3 Schwachstellen (1 moderate, 2 high) in Electron-Abhängigkeiten — nicht adressiert, keine bekannte konkrete Ausnutzung, sollte vor Produktiveinsatz geprüft werden.
- Kein Backend-Test existiert bisher (`pytest` nicht eingerichtet) — wird in Block-5-Arbeit nachgeholt, da die Selbstentwicklungs-Pipeline echte Tests zum Prüfen eigener Code-Änderungen braucht.
- Voice-Loop-Feinschliff (ROCm/GPU-Entscheidung für XTTS, Mikro-Energie-Schwellwerte, Wake-Word-Live-Test) bewusst zurückgestellt — siehe Zieldatei-Priorität oben.

## Nächste Schritte

Reihenfolge gemäß Roadmap: Block-1/2/3-KERN-Lücken schließen (klein) → Block-4-GATE-Lücken schließen (mittel) → Block 5 Selbstentwicklung bauen (groß, der eigentliche Zielpunkt) → Qualitäts-Gate-Verifikation. Details in der aktuellen Claude-Code-Plan-Session.
