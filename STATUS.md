# TRINITY — Build Status

> Claude Code: Lies diese Datei + CLAUDE.md + TRINITY_Zieldatei.md am Anfang jeder Session. Fasse in 3 Sätzen zusammen was fertig ist, was offen ist, und womit du weitermachst. Dann arbeite ohne weitere Bestätigung.

## Priorität: TRINITY_Zieldatei.md

Seit 2026-09-07 gilt **TRINITY_Zieldatei.md** als Maßstab für Priorität und Reihenfolge — sie definiert den einen Zielpunkt (autonome Selbstentwicklung) und stuft Voice-Politur (ROCm/GPU, Mikro-Kalibrierung, Wake-Word-Live-Test) explizit als "zurückgestellt bis Chat stabil" ein. **CLAUDE.md bleibt in Kraft** für Architektur-Stil, Ordnerstruktur und die zehn Architektur-Regeln — beide Dateien widersprechen sich dort nicht. Diese STATUS.md ist ab jetzt nach den Blöcken 1-5 der Zieldatei gegliedert statt nach der alten "Neustart Phase 1-4"-Struktur. Der vollständige Umsetzungsplan liegt als Roadmap vor (Phasen 0-6, siehe Git-Historie/Claude-Code-Session vom 2026-09-07).

Die frühere Referenz auf eine `SESSION_START_PROMPT.md` (in einer älteren Fassung dieser Datei) verwies auf eine Datei, die nie im Repo existiert hat — der Verweis wurde entfernt. CLAUDE.md + TRINITY_Zieldatei.md sind die einzigen kanonischen Anker-Dokumente.

**2026-09-07 — Aufräumen vor dem Weiterbauen:** Der Arbeitsbaum enthielt ~85 unkommittete Änderungen aus einer vorherigen Session (3D-Builder-Graph, XTTS-Standardstimme, dauerhafter Gesprächsmodus, zweistufige Antworten, plus das Entfernen toter Services). Diese wurden in mehrere logische Commits aufgeteilt und committet. Vier Dokumente, die dabei ohne Ersatz von der Festplatte verschwunden waren (`infos/TRINITY_Capabilities.docx`, `infos/TRINITY_MVP_f1nal.docx`, `infos/TRINITY_DISPLAY_SPEC.md`, `infos/Trinity_Hardware_Vision.md`), sowie das gelöschte `README.md`, wurden aus der Git-Historie wiederhergestellt — sie sind wertvoller Kontext, ihr Verlust war keine bewusste Entscheidung der Zieldatei.

**2026-09-08 — identity.md korrigiert:** Reale Interaktionen zeigten, dass Trinity den Nutzer siezte ("Wie kann ich Ihnen helfen?") und Unternehmens-Chatbot-Floskeln brachte ("Ich bin darauf programmiert, ..."), obwohl CLAUDE.md bereits einen direkten, freundschaftlichen Ton vorgibt — `identity.md` im Vault hatte diese Punkte nicht explizit genug festgehalten. Komplett neu geschrieben (Vault-Datei, nicht Teil dieses Repos): durchgehende Du-Ansprache, kein "Sie"/"Ihnen", keine Ausreden-Floskeln, explizite Erlaubnis für Zugriff auf eigene Dateien/settings.json auf Anweisung des Nutzers, sonst inhaltlich wie zuvor (Widerspruchsrecht, Proaktivität, Regeln zu E-Mail/Trading/Selbst-Optimierung unverändert).

---

## Offene Tests — noch NICHT real durchgeführt (Stand 2026-09-09)

Konsolidierte, ehrliche Liste aller Verifikationen, die im gesamten bisherigen Projekt noch aussteht — nicht nach Phase sortiert, sondern danach ob real getestet oder nicht. Alles hier ist entweder nur per Unit-Test (gemockt) abgesichert oder komplett ungetestet; Details/Begründung jeweils in der referenzierten Phase weiter unten.

- [ ] **Claude-Eskalation live gegen die echte Anthropic-API** — `anthropic.api_key` in `config/settings.json` ist weiterhin der Platzhalter `sk-ant-DEIN-KEY`. Betrifft auch: Budget-Guard-Verhalten bei echten Claude-Kosten, Block-5-Vorschlagsgenerierung ohne funktionierenden letzten Fallback, und seit Phase 9 zusätzlich: `llm_routing`s research/complex→Claude-zuerst-Pfad lief nie gegen ein echtes Claude, nur der lokale Fallback-danach-Pfad ist real bestätigt.
- [ ] **"80% der Anfragen laufen lokal" mit echtem Claude im Spiel** — aktuell 100% lokal, aber nur weil Claude mangels echtem Key nie versucht wird. Die Architektur stellt ≥80% sicher, ein echter Beweis braucht einen echten Key + echte research/complex-Anfragen (Phase 9).
- [ ] **Game Modus mit einem tatsächlich laufenden Spiel Ende-zu-Ende** — Prozess-/Fenster-Erkennung, Ollama-Unload, Wake-Word-Umschaltung, Ansage UND Rückkehr nie alle zusammen während eines echten Spiels beobachtet, nur einzeln (Ollama-Unload real gegen die echte API, Rest per Unit-Test). Eine reale Gelegenheit (laufendes War Thunder) gab es in Phase 8, bewusst nicht genutzt, um die Partie nicht zu stören (Phase 7/8) — `aces.exe`/War Thunder steht außerdem noch nicht in `game_mode.process_list`.
- [ ] **Win+B als tatsächlicher globaler Windows-Tastendruck** — `globalShortcut.register("Super+B")` schlug in der Test-Umgebung fehl (vermutlich Umgebungs-/Rechte-Einschränkung dieser Sitzung), konnte also nie scharf gedrückt getestet werden. Die Umschalt-Logik dahinter (`openBuilderMode()`/`closeBuilderMode()`) wurde stattdessen über Chat-Link/✕-Button/Sprach-Intent real bestätigt (Phase 8) — nur der eigentliche Tastendruck selbst ist offen.
- [ ] **"öffne Chrome" wortwörtlich** — Chrome ist auf der Test-Maschine nicht installiert (weder Registry-App-Path noch Programmdateien). Mit Brave als real vorhandenem Ersatz bestätigt (echte `brave.exe`-Prozesse liefen), Chrome selbst nie (Phase 8).
- [ ] **"wechsle zu Obsidian" wortwörtlich** — Obsidian ist auf der Test-Maschine nicht installiert (nur der Vault-Ordner existiert). Die zugrundeliegende `focus_window()`/`switch_to_window()`-Fähigkeit wurde stattdessen real gegen andere laufende Fenster genutzt (u.a. um nach dem War-Thunder-Zwischenfall den Fokus zurückzuholen), Obsidian selbst nie (Phase 8).
- [ ] **Telegram-Whitelist blockiert echten fremden Absender** — nur per Unit-Test mit gemocktem `requests.get` (zwei Absender-IDs, nur die erlaubte kommt durch) abgesichert, nie mit einem echten zweiten Telegram-Account (Phase 5, kein zweiter Account verfügbar).
- [ ] **Crash-Loop-Auto-Revert (`run_supervised.py::_revert_deploy`) als geplanter Test** — nur unit-getestet; real ist er genau einmal UNGEPLANT ausgelöst worden (OOM-Kill während eines Selbstentwicklungs-Zyklus, Phase 5) und hat dabei korrekt funktioniert, aber nie in einem bewusst herbeigeführten Testlauf.
- [ ] **`npm audit`-Schwachstellen (2, high)** in Electron-Abhängigkeiten — nicht inhaltlich geprüft, nur die Anzahl beobachtet (3→2 nach Entfernen von `three`/`esbuild` in Phase 8).

Nicht in dieser Liste, weil bewusste Entscheidung statt offener Test: `self_dev.enabled` widerspricht aktuell TRINITY_Zieldatei_v2.md (steht real auf `true`, Zieldatei will `false`) — dem Nutzer zur Entscheidung vorgelegt (Phase 7), noch nicht beantwortet.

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
| Orchestrator + Agent-Routing | KERN | ✅ | `classify_intent()` — chat/remember/**code**/builder/**self_dev**/windows/email(-stub)/briefing(-stub)/stage(-stub) |
| Allgemeiner Coding-Agent | KERN | ✅ | Neuer `code`-Intent (`orchestrator.handle_code()`) routet über `task_type="code"` (qwen2.5-coder). Antwort hat zwei getrennte Texte: voller Code/Markdown geht in den Chat, gesprochen wird nur "Ich hab dir Code geschrieben — schau ins Chat-Fenster." Real getestet: `classify_intent()` 8/8 Beispielsätze korrekt, End-to-End-Aufruf liefert echten, lauffähigen Code im Chat, TTS bekommt nur den Kurzsatz |
| Self-Optimize-Logging | KERN | ✅ | `logs/interactions.json`, echte Nutzungsdaten vorhanden |
| ~~Nightly Job 03:30~~ Selbstentwicklung auf Befehl | KERN | ✅ | **2026-09-08 geändert (Nutzer-Anweisung):** der APScheduler-03:30-Job wurde entfernt, siehe eigener Abschnitt weiter unten. Ersetzt durch den `self_dev`-Chat-/Sprach-Intent + den bestehenden WS-Auslöser `type:'trigger_self_dev'` |
| Telegram Bot | SUPPORT | ✅ | Echter Bot-Token/Chat-ID/Whitelist seit 2026-09-07 in `config/settings.json` (Nutzer-Aktion). Senden UND Empfangen jetzt real gegen die echte Telegram-API bestätigt (Details siehe eigener Abschnitt unten), nicht mehr nur gemockt. `start_polling()` läuft jetzt unconditional beim Backend-Start (`main.py::main_async()`), nicht mehr an `self_dev.enabled` gekoppelt |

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
| SelfOptimizeService vollständig | GATE | ✅ | `generate_structured_suggestion()` liefert vollständige, sicherheitsgeprüfte Vorschläge (description/rationale/target_files/category) statt nur eines Satzes |
| Code-Generierung (qwen2.5-coder) | GATE | ✅ | `CodeGenService` — echte Unified-Diffs über das lokale Modell, nie über Claude. Real verifiziert: 3 echte, erfolgreiche Deploys (siehe unten) |
| Automatisierte Tests | GATE | ✅ | `SelfTestService` führt `pytest backend/tests` im isolierten Worktree aus, strukturiertes Ergebnis in `logs/self_tests.json` |
| Test-Beweis-Präsentation | GATE | ✅ | Telegram + Chat zeigen Ergebnis (Testanzahl, betroffene Datei), nie den Code |
| Telegram Genehmigungsflow | GATE | ✅ | **2026-09-08 real live durchgeklickt, beide Richtungen**: `self_dev.enabled` steht auf `true`. Ein echter (kein Kanarienvogel-)Vorschlag wurde **genehmigt** und deployt, ein zweiter echter Vorschlag wurde **abgelehnt** und sauber zurückgerollt — beide per echtem Telegram-Klick, nicht simuliert. Details siehe eigener Abschnitt unten |
| Stabiler Genehmigungszyklus (≥3×) | GATE | ✅ | 3 echte Kanarienvogel-Zyklen (automatische Genehmigung) + 1 echter Telegram-**genehmigter** Zyklus + 1 echter Telegram-**abgelehnter** Zyklus — beide menschlichen Entscheidungspfade jetzt live bestätigt |
| Rollback bei Ablehnung | GATE | ✅ | **2026-09-08 real demonstriert**: echter Telegram-Ablehnen-Klick → `status: rolled_back`, kein Commit, kein Worktree, kein Neustart, Telegram-Bestätigung verschickt. Crash-Loop-Auto-Revert (`run_supervised.py`) weiterhin nur unit-getestet, aber die dazugehörige Crash-**Recovery** beim Start (`_recover_on_startup()`, verworfener `codegen_running`-Worktree nach OOM-Kill) wurde am selben Abend ungeplant real ausgelöst und hat korrekt funktioniert (siehe unten) |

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

## Phase 5 — Block 5 (Selbstentwicklung): vollständig abgeschlossen — Genehmigen- UND Ablehnen-Pfad real durchgeklickt

Der eigentliche Zielpunkt der Zieldatei. Komplette Pipeline gebaut, mit 147 Backend-Tests abgesichert, **und real gegen das echte Trinity-Repo durchgespielt** — nicht nur simuliert. Neue Dateien: `backend/services/{git_workspace_service,code_gen_service,self_test_service}.py`, `backend/agents/self_dev_orchestrator.py`, `backend/run_supervised.py`, `backend/services/_selfdev_canary.py`, `backend/tests/*` (7 neue Testdateien).

**Isolationsprinzip** (strukturell erzwungen, siehe `git_workspace_service.py`): `git stash create` friert den tatsächlich laufenden Stand ein, `git worktree add` checkt ihn isoliert aus — kein von Trinity generierter Code berührt den Live-Baum vor expliziter Genehmigung. Ablehnen = Worktree löschen, nichts war je live.

**Nutzer-Entscheidungen umgesetzt**: Crash-Loop führt zu automatischem `git revert` (in `run_supervised.py`, unit-getestet); Kanarienvogel-Testmodus (`self_dev.canary_mode`) genehmigt automatisch nur die dedizierte Wegwerf-Datei, nie echte Vorschläge (Nutzer-Frage vom 2026-09-07 in dieser Session).

### Echter Nachweis — 3 vollständige, erfolgreiche Selbstentwicklungs-Zyklen

Gegen das echte, laufende `qwen2.5-coder:14b` (Ollama, RX 6800 XT) und den echten Git-Verlauf dieses Repos (nicht simuliert):

| Zyklus | Commit | Ergebnis | Tests |
|---|---|---|---|
| 1 | `0392215` | `canary_greeting()`: "canary v1" → "v2" | 143/143 |
| 2 | `a20b308` | "canary v2" → "v3" | 144/144 |
| 3 | `c0a1de5` | "canary v3" → "v4" | 147/147 |

Jeweils: echte Code-Generierung → echte Patch-Anwendung im isolierten Worktree → echte Testausführung → automatische Kanarienvogel-Genehmigung → echter, selektiver Commit → `restart_fn` ausgelöst. Dazwischen mehrere `codegen_failed`-Durchläufe (das Modell fand keinen anwendbaren Patch) — **jedes Mal sauber abgefangen**: kein Deploy, kein Neustart, Datei unangetastet, klarer Fehlerstatus. Das ist selbst ein wichtiger Beweis: die Pipeline verhält sich bei einem Fehlschlag genauso sicher wie bei einem Erfolg.

### Vier echte Bugs gefunden und gefixt (durch das tatsächliche Durchspielen, nicht durch Code-Review)

1. **Fehlender Zeilenumbruch am Patch-Ende** — `git apply` lehnt einen Diff ohne abschließendes Newline als "corrupt patch" ab; lokale Modelle hören nach der letzten Zeile einfach auf. Mechanischer Fix in `CodeGenService`.
2. **Geleaktes Zeilennummern-Präfix** — der Prompt zeigt die Datei mit Zeilennummern (für korrekte Hunk-Zählung), das Modell übernahm das Präfix gelegentlich versehentlich in echte Diff-Zeilen hinein. Neue `_strip_leaked_line_numbers()`.
3. **Falsche Hunk-Header-Zeilenzahlen** — trotz Anweisung zählt das Modell die `@@ -a,b +c,d @@`-Werte gelegentlich falsch. Neue `_fix_hunk_header_counts()` berechnet die Werte aus den tatsächlichen Hunk-Zeilen nach (Python zählt zuverlässiger als ein 14B-Modell).
4. **`_run()` vermischte stdout/stderr** (der wichtigste Fund): auf diesem `core.autocrlf=true`-Repo (Windows-Standard) schreibt git bei praktisch jedem dateiberührenden Befehl Warnzeilen nach stderr. `snapshot_live_state()` parste `git stash create`s Rückgabewert als reinen SHA — mit vermischtem stdout+stderr enthielt der geparste "SHA" plötzlich Warnzeilen davor, `git worktree add` scheiterte mit `fatal: invalid reference`. Fix: bei Erfolg nur stdout, bei Fehlschlag weiterhin kombiniert (für lesbare Fehlermeldungen).

Alle vier mit eigenem Regressionstest abgesichert. Zusätzlich ein fünfter, kleinerer Fund: die Deploy-Commit-Nachricht behauptete immer "vom Nutzer per Telegram genehmigt", auch bei einem automatisch genehmigten Kanarienvogel-Deploy — gefixt (`auto_approved`-Parameter).

### Telegram-Infrastruktur real verifiziert (2026-09-07)

Nutzer hat einen echten Bot-Token + Chat-ID + `allowed_user_id` bereitgestellt (alle identisch: `8359147294`, eigener Telegram-Account). In `config/settings.json` eingetragen (bleibt via `.gitignore` ungetrackt, Regel 5). Danach **beide Richtungen real gegen die echte Telegram-API bestätigt** — nicht mehr nur gemockt:

- **Senden**: `TelegramService.send_message_sync("Trinity ist online.")` real aufgerufen (echter Prozess, echte `config/settings.json`, kein Mock) → `True`, Nachricht kam im echten Chat an.
- **Empfangen**: `start_polling()`/`stop_polling()` — der exakte Produktions-Code-Pfad, nicht nachgebaut — einmal manuell für ein 20s-Fenster laufen lassen. Dabei ein echtes, bereits wartendes Update abgeholt (`update_id 97368681`, Text `"hi"`, `sender_id 8359147294` — die Nachricht, mit der der Nutzer ursprünglich seine `chat_id` ermittelt hatte). Whitelist hat sie korrekt als erlaubt eingestuft (`sender_id == allowed_user_id`), an den Callback ausgeliefert, und den Offset in die echte `logs/telegram_offset.json` geschrieben (`{"offset": 97368681}`). Ein zweiter Testlauf direkt danach lieferte korrekt keine Wiederholung.
- **Whitelist-Blocking einer nicht erlaubten Absender-ID**: mit echten Telegram-Daten nicht sinnvoll testbar (kein zweiter, fremder Account verfügbar) — abgesichert über den bestehenden Unit-Test `test_polling_dispatches_only_allowed_updates_and_advances_offset` (gemockter `requests.get` mit zwei Absendern, nur der erlaubte kommt durch), erneut grün mitlaufen lassen (19/19 `test_telegram_service.py`, 148/148 Gesamt-Suite).
- **TrinityCore-Verdrahtung**: `main.py::main_async()` ruft `core.telegram.start_polling(core.self_dev.handle_telegram_update)` jetzt unconditional beim Backend-Start auf, nicht mehr hinter `if core.self_dev.enabled` versteckt — `start_polling()` ist selbst ein No-Op ohne Token (Regel 4/9/10), und `handle_telegram_update` ignoriert jede Nachricht außer einem `sd:approve/reject:*`-Callback still, also kein Seiteneffekt solange `self_dev.enabled` weiterhin `false` ist.

Damalige bewusste Zurückhaltung (Nutzer-Anweisung vom 2026-09-07: "nicht weiterbauen bis Senden und Empfangen bestätigt sind") ist am 2026-09-08 vom Nutzer aufgehoben worden — siehe nächster Abschnitt.

### Echter, per Telegram genehmigter Zyklus (2026-09-08)

Erster scharfer Durchlauf mit `self_dev.enabled: true` und `self_dev.canary_mode: false` (echter Vorschlag, kein Wegwerf-Kanarienvogel), auf Nutzer-Anweisung ausgelöst und live begleitet:

1. **Backend-Start umgestellt**: läuft jetzt durchgehend über `python -m backend.run_supervised` (war schon Standard in README, jetzt auch der tatsächlich laufende Prozess) — der Crash-Loop-Schutz greift damit erstmals scharf.
2. **Zwei echte Bugs beim ersten scharfen Versuch gefunden und gefixt:**
   - **Timeout zu knapp für den Vorschlags-Prompt**: `generate_structured_suggestion()` schickt bis zu 30 Interaktionen als Transkript (~1000 Tokens) — das dauert auf der RX 6800 XT real ~64s, klar über dem in CLAUDE.md festgelegten 40s-Timeout (`local_llm.timeout_seconds`). Beide lokalen Modelle liefen deshalb reihum in den Timeout, Claude-Eskalation griff mangels echtem API-Key auch nicht → kein Vorschlag. Für den Test einmalig auf 90s angehoben, danach **zurück auf die dokumentierten 40s** — das 40s-Ziel bleibt in Kraft, dieser eine Schritt (Vorschlags-Generierung, nicht der normale Chat-Pfad) ist auf dieser Hardware damit aber nachweislich manchmal zu knapp bemessen, falls das nochmal auftritt.
   - **Vorschlag erfand nicht existierende Zieldateien**: `qwen2.5:14b` schlug 4x in Folge eine plausibel klingende, aber nicht existierende Datei vor (`weather_service.py`, `security_validator.py`, `config_manager.py`, `math_functions.py`) — der Prompt gab dem Modell keine Liste echter Dateien, es riet. `validate_target_files()` hat jeden Fall korrekt abgefangen (kein unsicherer Vorschlag kam durch), aber dadurch wurde nie einer generiert. Fix (Commit `d46b86d`): neue `_list_eligible_target_files()` gibt dem Modell die tatsächlich vorhandenen, nicht-geschützten `backend/`-Dateien als Auswahlliste mit. 28/28 bestehende Tests weiterhin grün.
3. **5. Versuch danach sofort erfolgreich**: Vorschlag `sd-20260908-134938-cbec` → `backend/services/budget_guard.py`, 148/148 Tests im isolierten Worktree bestanden, Telegram-Genehmigungsanfrage verschickt (`telegram_message_id: "6"`).
4. **Nutzer hat live in Telegram auf "Genehmigen" geklickt** (Poll-Offset ist dabei real von `97368682` auf `97368683` weitergerückt — ein echtes, neues Update wurde verarbeitet, keine Simulation). Trinity hat korrekt reagiert: `auto_approved: false` im Deploy-Eintrag, echter Commit `9eb0e85` auf `feature/3d-builder-xtts-standardstimme`, Bestätigungsnachricht verschickt, `run_supervised.py` hat den kontrollierten Neustart (Exit-Code 75) korrekt abgefangen und sofort neu gestartet — Backend war Sekunden später wieder erreichbar.
5. Inhaltlich ist der deployte Change trivial (ein Docstring-Kommentar in `budget_guard.py`, ausgelöst durch eine thematisch unpassende Modell-Beschreibung "is_prime-Funktion optimieren" auf eine Datei ohne `is_prime`) — harmlos, aber kein funktionaler Gewinn. Das ist ein separater, bereits aus früheren Zyklen bekannter Qualitäts-Befund (Beschreibung/Zieldatei-Mismatch bei `qwen2.5:14b`), keine Sicherheitslücke — jeder Schritt der Pipeline (Isolation, Tests, Genehmigung, Rollback-Fähigkeit) hat trotzdem korrekt funktioniert.

Nach dem Test: `local_llm.timeout_seconds` zurück auf `40` gesetzt, Backend sauber neu gestartet, Arbeitsbaum wieder clean (nur der committete Prompt-Fix).

### Echter, per Telegram abgelehnter Zyklus (2026-09-08, gleicher Abend)

Zweiter scharfer Durchlauf, diesmal auf Ablehnung angelegt (Nutzer-Anweisung: "ich klicke diesmal Ablehnen"):

1. **Timeout-Wiederholung**: derselbe Timeout-Effekt wie oben trat erneut auf — diesmal sogar bei 90s und 150s noch zu knapp, weil sowohl der Vorschlags-Prompt als auch (bei mehreren Versuchen) die eigentliche Codegen-Antwort von `qwen2.5-coder:14b` auf dieser Hardware spürbar variieren. Schrittweise auf 240s angehoben, danach nach Testende wieder zurück auf 40s.
2. **Fünf codegen-/test-seitige Fehlschläge vor dem erfolgreichen Versuch** (`test_failed` 1×, `codegen_failed` 4×) — jedes Mal sauber abgefangen: Worktree verworfen, kein Commit, klarer Fehlerstatus, mit `git worktree list` nach jedem Versuch verifiziert. Kein neuer Bug, deckt sich mit der bereits dokumentierten ~3/5-Erfolgsquote von `qwen2.5-coder:14b` bei der Patch-Erzeugung.
3. **Echter, ungeplanter Härtetest der Crash-Recovery**: mitten in einem Versuch hat der Speicherschutz des Systems den Backend-Prozess automatisch beendet (Ollama belegt beim Laden eines 14B-Modells kurzzeitig ~10-11GB RAM auf dieser 16GB-Maschine, dreimal in Folge ausgelöst — siehe "Bekannte Probleme"). Der dabei verwaiste Worktree (`sd-20260908-142954-2ed1`, Status `codegen_running`) wurde beim nächsten Backend-Start korrekt von `_recover_on_startup()` erkannt und verworfen (`status: discarded_after_crash`) — ein Pfad, der vorher nur unit-getestet war, hier zum ersten Mal live und ungeplant ausgelöst, und korrekt funktioniert.
4. **Sechster Versuch erfolgreich**: Vorschlag `sd-20260908-144507-ba78` → `backend/services/local_llm_service.py`, 148/148 Tests bestanden, Telegram-Genehmigungsanfrage verschickt (`telegram_message_id: "8"`).
5. **Nutzer hat live in Telegram auf "Ablehnen" geklickt** (Poll-Offset real von `97368683` auf `97368684` weitergerückt, 10 Sekunden nach der Anfrage). Trinity hat korrekt reagiert: `status: rolled_back`, `rollback.reason: "vom Nutzer abgelehnt"`, **kein Commit** (`git log` unverändert bei `dace88b`), **kein Worktree** übrig, **kein Neustart** (Backend lief mit denselben PIDs durchgehend weiter), Ablehnungs-Bestätigung verschickt.

Damit sind beide menschlichen Entscheidungspfade (Genehmigen UND Ablehnen) real durchgeklickt bestätigt — Block 5 ist vollständig abgeschlossen. `local_llm.timeout_seconds` wieder auf `40` zurückgesetzt, Backend sauber neu gestartet.

### Blockiert — braucht Nutzer-Aktion

Keine offenen Punkte mehr — alle vorherigen Blocker sind erledigt: echte Telegram-Credentials, `run_supervised.py` als Start-Methode, `self_dev.enabled: true`, je 1 echter genehmigter und 1 echter abgelehnter Zyklus.

## Phase 6 — Qualitäts-Gate (Beobachtungszeitraum): abgebrochen (2026-09-08, gegenstandslos geworden)

**Abgebrochen, nicht nur pausiert.** Die 48h-Beobachtung sollte ursprünglich beweisen, dass der automatische 03:30-Job über zwei Nächte unbeaufsichtigt läuft, ohne einen unbehandelten Fehler zu produzieren. Nachdem der 03:30-Job in derselben Session auf Nutzer-Anweisung komplett entfernt wurde (siehe nächster Abschnitt), gibt es nichts Unbeaufsichtigtes mehr zu beobachten — jeder künftige Zyklus braucht ab jetzt ohnehin einen expliziten Befehl. Die Frage, die `ProactiveAgent` nach Ablauf gestellt hätte ("soll autonome Selbstentwicklung dauerhaft aktiviert bleiben?"), passt nicht mehr zum neuen Modell — es gibt keinen "dauerhaft autonomen" Modus mehr, gegen den man das abwägen müsste. Per Nutzer-Anweisung deshalb sauber abgebrochen statt bis zum 2026-09-10 auslaufen zu lassen:

- Neue Funktion `self_optimize.cancel_observation_period()` (`.selfdev/observation.json` wird gelöscht, 2 neue Tests, 162/162 Gesamt-Suite grün) — real ausgeführt, `get_observation_state()` liefert jetzt wieder `None`, keine Frage wird beim 48h-Ablauf mehr gestellt.
- `self_dev.enabled` bleibt unverändert `true` — das war nie Teil der Beobachtung selbst, sondern schaltet weiterhin nur frei, ob ein manuell ausgelöster Zyklus (`self_dev`-Intent / WS `trigger_self_dev`) die volle Block-5-Pipeline durchläuft oder nur die einfache Analyse.
- Mechanismus selbst (`start_observation_period()`, `mark_observation_question_asked()`, die Frage in `proactive_agent.py`) bewusst NICHT aus dem Code entfernt — bleibt nutzbar, falls ein künftiger automatisierter Modus wieder einen solchen Beobachtungszeitraum braucht.

### Historie (Zeitraum lief vom Start bis zum Abbruch)

Neuer Mechanismus gebaut (Commit `097d081`, 12 neue Tests, 160/160 Gesamt-Suite grün) statt den Zeitraum nur in dieser Datei zu notieren: `.selfdev/observation.json` hält `started_at`/`asked`/`crash_loop_reverted` fest. `ProactiveAgent` fragt **automatisch und einmalig** über den normalen Voice-/Chat-Kanal, sobald 48h vorbei sind — erwähnt dabei ehrlich, falls in der Zwischenzeit ein Crash-Loop-Rollback nötig war (`run_supervised.py::_revert_deploy()` markiert das best-effort im selben File). Kein Telegram-Versand für diese Frage (bewusst, folgt dem bestehenden Muster: ProactiveAgent-Meldungen laufen immer über Voice/Chat, Telegram bleibt dem transaktionalen Genehmigungsflow vorbehalten).

- **Gestartet:** 2026-09-08, 16:54:55 Uhr (lokal)
- **Frage fällig ab:** 2026-09-10, 16:54:55 Uhr (lokal) — sobald danach ein Voice-Loop-Zyklus läuft
- **Bedingung für "kein unbehandelter Fehler":** kein Crash-Loop-Auto-Revert in der Zwischenzeit. Alles andere (einzelne `codegen_failed`/`test_failed`-Versuche, Speicher-bedingte Backend-Neustarts) zählt NICHT als unbehandelter Fehler — die Pipeline hat jeden dieser Fälle bereits nachweislich sauber abgefangen (siehe Phase-5-Abschnitt und "Bekannte Probleme" unten)
- **Geprüft am 2026-09-08, 22:31 Uhr (lokal):** Zeitraum läuft noch — erst ~5,5 von 48 Stunden vorbei, Frage kommt frühestens 2026-09-10. Kein Grund für eine beschleunigte Version, `.selfdev/observation.json` zeigt `asked: false`, `crash_loop_reverted: false`.
- **Update 2026-09-08 (Nutzer-Anweisung, gleiche Session):** Der ursprüngliche Plan war, in diesem Fenster den automatischen 03:30-Job unbeaufsichtigt laufen zu lassen, um genau das zu beobachten. Das ist jetzt hinfällig — siehe nächster Abschnitt, der 03:30-Job wurde komplett entfernt. `self_dev.enabled` bleibt zwar `true`, aber es passiert nichts mehr von selbst: die 48h-Uhr tickt weiter (sie hängt nur an `started_at`, nicht am Scheduler) und die Frage kommt trotzdem pünktlich, beobachtet ab jetzt aber realistischerweise nur noch "kein ungeplanter Fehler", nicht mehr "unbeaufsichtigter Nachtlauf funktioniert" — dafür müsste der Nutzer den Zyklus im Beobachtungsfenster mindestens einmal selbst auslösen (Chat/Sprache: "starte Selbstentwicklung", oder WS `type:'trigger_self_dev'`).

## Automatischer 03:30-Job entfernt — Selbstentwicklung nur noch auf Befehl (2026-09-08)

Nutzer-Anweisung (gleiche Session): "alle 3:30 Uhr Selbstverbesserungssachen entfernen, sie sollen auf Befehl gemacht werden." Umgesetzt:

- `backend/main.py`: `_start_scheduler()` (APScheduler, `CronTrigger` 03:30) und `TrinityCore.run_nightly_optimize_job()` sind komplett entfernt — kein APScheduler-Job mehr registriert, `main_async()` startet keinen Scheduler mehr.
- `TrinityCore.trigger_self_dev_cycle()` macht jetzt beides, was vorher der Nightly Job erledigt hat (erst die einfache `run_nightly_analysis()`-Zusammenfassung fürs `ProactiveAgent`-Voice-Feedback, danach — nur wenn `self_dev.enabled` — die vollständige strukturierte Block-5-Pipeline). Bleibt der einzige Einstiegspunkt, jetzt nur noch manuell erreichbar über:
  - Neuen Chat-/Sprach-Intent **`self_dev`** (`backend/agents/orchestrator.py`) — Trigger-Phrasen u.a. "starte Selbstentwicklung", "prüf dich selbst", "such nach Verbesserungen". Läuft wie `builder` nicht-blockierend über einen Hintergrund-Thread (`process_turn()` in `main.py`).
  - Den bereits bestehenden rohen WS-Auslöser `type:'trigger_self_dev'` (unverändert).
- `backend/services/self_optimize.py`, `backend/services/graph_state_service.py`: Docstrings/Graph-Label ("nightly 03:30" → "auf Befehl") aktualisiert, damit nichts mehr fälschlich einen automatischen Nachtlauf behauptet.
- `TRINITY_Zieldatei.md` (die kanonische Prioritäts-/Zieldatei) an zwei Stellen korrigiert (Stack-Tabelle "Scheduler", Block-3-Pflicht-Feature) — sonst hätte die Datei künftigen Claude-Code-Sessions weiterhin einen 03:30-Job als Pflicht-Feature vorgeschrieben und die gerade getroffene Nutzer-Entscheidung wieder rückgängig gemacht. `CLAUDE.md` bewusst NICHT angefasst (die Datei markiert sich selbst als "nicht ändern") — die dort stehende veraltete DoD-Zeile "SelfOptimizeService + Nightly Job 03:30" bitte bei Bedarf manuell korrigieren.
- 160/160 Backend-Tests weiterhin grün, `classify_intent()` manuell gegen 9 Beispielsätze verifiziert (inkl. Kollisions-Check: "starte selbstentwicklung" muss vor dem sehr generischen `windows`-Schlüsselwort "starte" greifen — `self_dev` ist deshalb bewusst vor `windows` im `INTENT_KEYWORDS`-Dict einsortiert).
- **Nebenwirkung, siehe Phase-6-Abschnitt oben:** die laufende 48h-Beobachtung wird dadurch keinen unbeaufsichtigten Nachtlauf mehr beobachten können, da keiner mehr automatisch stattfindet — die Zeitmessung selbst (`started_at` in `.selfdev/observation.json`) ist davon unberührt und läuft normal weiter.

## Phase 7 — Block Voice & Stimme (Zieldatei_v2.md): abgeschlossen (2026-09-09)

Alle drei Teile real getestet — mit echtem Mikrofon (G435 Wireless Gaming Headset), echtem laufendem Backend, echter Sprache. Kein Feature wurde als "fertig" markiert ohne echte Hardware-Verifikation; zwei Live-Testläufe sind dabei tatsächlich fehlgeschlagen (leeres Ergebnis, siehe unten) und wurden als Fehlschlag dokumentiert statt beschönigt, bevor ein dritter Lauf echte, brauchbare Daten lieferte.

### 7.1 — Voice-Loop stabilisieren

**XTTS GPU/ROCm (real gemessen, kein Rätselraten):** `torch` ist auf dieser Maschine ein reiner `+cpu`-Build (`torch.cuda.is_available()` → `False`, 0 Geräte, kein `torch.version.hip`) — PyTorch hat unter Windows keine offiziellen ROCm/HIP-Wheels für AMD-GPUs. Das gilt UNABHÄNGIG davon, dass Ollama dieselbe RX 6800 XT sehr wohl komplett im VRAM nutzt (`ollama ps` zeigt `size_vram` = volle Modellgröße) — Ollama bringt seinen eigenen, separaten HIP-Runtime mit, das hat mit dem venv-PyTorch nichts zu tun. `tts_service.py::_select_device()` erkennt das automatisch zur Laufzeit (kein Hardcoding) und fällt auf CPU zurück — dieser Teil des Codes existierte schon vorher korrekt, wurde hier nur real verifiziert statt nur gelesen.

**Echter CPU-Latenz-Benchmark** (`TTS.api`, Modell einmalig geladen in 39,1s, danach zwei Synthese-Durchläufe je Textlänge):

| Text | Länge | Synthese | Audio-Länge | Faktor |
|---|---|---|---|---|
| Stufe-1-Stil ("Kurz gesagt, ja...") | 42 Zeichen | 9,2–12,4s | ~5-6s | ~2,0x |
| Stufe-2-Stil (voller Absatz) | 182 Zeichen | 20,3–23,6s | ~10-11s | ~2,0x |

Realtime-Faktor ~2x auf dieser CPU heißt: XTTS braucht etwa doppelt so lange wie die entstehende Audiolänge — eine "sofortige" Stufe-1-Antwort würde real 9-12 Sekunden auf den ersten Ton warten lassen. CLAUDE.md warnt selbst schon vor genau diesem Fall ("CPU-Fallback ist zu langsam für Echtzeit-TTS"). Dem Nutzer mit den echten Zahlen vorgelegt (siehe Session) — Entscheidung: **`tts.engine` bleibt vorerst `pyttsx3`** (schnell, real im 5-Zyklen-Test unten bestätigt), XTTS-Code komplett einsatzbereit und unverändert vorhanden (Engine, VRAM-Kopplung, Referenz-Audio-Erkennung), nur eben nicht Standard. `tts.device` in `config/settings.json` von `cuda` auf `cpu` korrigiert (spiegelt jetzt Realität statt Wunsch).

**Wake-Word "hey_jarvis" — ein echter Bug gefunden und gefixt:** `openwakeword` war im venv gar nicht installiert; nach Installation schlug `Model(wakeword_models=["hey_jarvis"])` mit `ModuleNotFoundError('tflite_runtime')` fehl — die Bibliothek versucht standardmäßig zuerst das tflite-Backend, das unter Windows/Python 3.11 hier nicht verfügbar ist (onnxruntime dagegen schon, war schon Teil des Stacks). Fix: `inference_framework="onnx"` explizit gesetzt, Modelldateien werden jetzt außerdem automatisch heruntergeladen (`openwakeword.utils.download_models()`, idempotent — prüft pro Datei erst auf Existenz, kein Netzwerk-Call mehr sobald einmal lokal). Zusätzlich eine Cooldown-Sperre (`REARM_SECONDS=2.0`) ergänzt, da ein einzelnes gesprochenes Wake-Word sonst mehrere aufeinanderfolgende 80ms-Frames über der Schwelle hält und mehrfach auslösen würde. **Ohne diesen Fix hätte das gesprochene Wake-Word nie funktioniert, unabhängig von jeder Mikrofon-Kalibrierung** — Win+J war bis jetzt der einzige tatsächlich funktionierende Einstieg.

Live-Test (drittes Attempt, erste zwei liefen ins Leere — siehe unten): 3 Signaltöne, 20s Fenster, Nutzer sagt real "Hey Jarvis" 3x. Ergebnis: **3 von 3 Erkennungen** (t=3,0s Score 0,50 · t=5,8s Score 0,71 · t=8,6s Score 0,79; höchster je gesehener Rohscore im Fenster 0,997), sauber entprellt (kein doppeltes Feuern pro Zuruf).

**Mikrofon-Kalibrierung — zwei fehlgeschlagene Läufe, dann ein sauberer:**
1. 1. Versuch: Skript direkt nach der Chat-Nachricht gestartet, ohne auf echte Nutzer-Präsenz zu warten → Stille- und Sprache-Phase identisch (RMS 0,000015 beide), Wake-Word-Score durchgehend 0,000 → als Fehlschlag erkannt und gemeldet statt interpretiert, Ursache: keine echte Sprache im Aufnahmefenster.
2. 2. Versuch (Nutzer diesmal real anwesend): plausiblere, aber noch verrauschte Werte (ein Transienten-Spike ~0,35 in BEIDEN Phasen, vermutlich Beep-Nachklang/Treiber-Latenz) — als weiterhin nicht belastbar eingestuft statt eine Schwelle daraus abgeleitet.
3. 3. Versuch: sauber. Stille RMS=0,000305 (max 0,00296), Sprache RMS(gesamt)=0,020816 (max 0,217651), Sprache 30ms-Frame-Perzentile p30=0,000084 / p70=0,012028.

Daraus abgeleitet (geometrisches Mittel aus Stille-Maximum und Sprache-p70 als Faustregel, mit Sicherheitsabstand in beide Richtungen): `stt.energy_threshold` **0,02 → 0,006**, `stt.interrupt_energy_threshold` **0,035 → 0,01**. Wichtiger Befund dabei: der alte Standardwert 0,02 lag SELBST ÜBER dem gemessenen p70 der echten Sprache (0,012) — mit dem alten Wert hätte ein spürbarer Teil normaler Sprache die Aufnahme nie zuverlässig ausgelöst. Nebenbefund aus dem folgenden 5-Zyklen-Test: der niedrigere Schwellwert macht die Aufnahme empfindlicher für kurze, folgenlose "Fehlstarts" (z.B. durch Bewegungsgeräusche) — diese wurden im Test 2x beobachtet, liefen aber jedes Mal sauber und ohne Fehler in einen leeren Transkript-Fall statt eine falsche Antwort zu erzeugen (bestehende Sicherung, kein neuer Bug).

Neu: `stt.vad_threshold` (Default 0,5, = faster-whisper/Silero-Bibliotheksstandard) — vorher hartkodiert `vad_filter=True` ohne einstellbaren Wert, jetzt über `vad_parameters={"threshold": ...}` echt durchgereicht (`STTService.transcribe()`).

**5 aufeinanderfolgende Voice-Zyklen — real, mit echtem Backend + echtem Mikrofon, KEIN Text-Ersatz:**

| # | Nutzer sagt | Intent | Antwort (gekürzt) |
|---|---|---|---|
| 1 | "Kannst du mich gerade hören?" | chat | "Ja, ich kann dich hören..." |
| 2 | "...Fakten über die Firma GIGAS Nutrition..." | chat | 4 Stichpunkte |
| 3 | "...5 Beispielsorten...Proteinpulver..." | chat | 5 Geschmacksrichtungen |
| 4 | "Kannst du mir bitte den Calculator öffnen?" | windows | "Calculator geöffnet." + **echter** `calc.exe`-Start bestätigt |
| 5 | "Dann kannst du den Calculator auch wieder schließen." | chat | "...der Calculator wurde geschlossen." |

Zustandsfolge pro Zyklus durchgehend `listening → thinking → speaking → idle → listening` (Zyklus 4 einstufig, da `windows`-Intent laut Two-Stage-Regel keine zweite Stufe bekommt — korrekt so), danach lief der Loop unverändert weiter (`listening` als letzter Eintrag). **Null `[ERROR]`-Zeilen, genau eine erwartete `[WARNING]`** (fehlender Anthropic-Key, bekannt) im kompletten `logs/trinity.log` dieser Session. Ehrlicher Nebenbefund, kein Voice-Bug: Zyklus 5 zeigt, dass Trinity über den normalen `chat`-Pfad (nicht den deterministischen `windows`-Intent) confabuliert haben könnte — `WindowsAgentService` hat gar keine `close_app()`-Fähigkeit, das LLM hat das Schließen trotzdem verbal bestätigt, ohne dass etwas passiert ist. Vorbestehende Grenze des Keyword-Intent-Systems (der Chat-Pfad hat kein "wurde wirklich ausgeführt"-Wissen), keine Regression, aber ein Vertrauens-relevanter Befund für einen persönlichen Assistenten — hier nur dokumentiert, nicht gefixt (kein `close_app` zu bauen war nie Teil dieses Auftrags, und mehr Verb-Erkennung im Intent-Classifier ist ein Orchestrator-Thema, nicht Phase 7).

### 7.2 — XTTS Stimme

- `tts.engine` primär `pyttsx3` (Nutzer-Entscheidung nach den echten Latenzzahlen oben), Fallback-Kette im Code unverändert `xtts → pyttsx3 → still`.
- **Referenz-Audio-Auto-Erkennung neu**: liegt `electron/assets/voices/reference.wav`, wird sie jetzt automatisch fürs Stimm-Klonen genutzt, auch ohne dass `tts.speaker_wav` in `settings.json` gesetzt ist (`DEFAULT_REFERENCE_WAV` in `tts_service.py`) — ein explizit gesetzter Pfad hat weiterhin Vorrang. Aktuell liegt dort nur `.gitkeep`, also greift real der bestehende Fallback auf die vortrainierte Stimme "Ana Florence" — kein Fehler, genau wie gefordert.
- **VRAM-Management neu** (`TTSService._select_device()`/`_maybe_swap_device()`, `LocalLLMService.has_loaded_models()`): XTTS weicht auf CPU aus, sobald Ollama laut `/api/ps` ein Modell geladen hat, und wechselt bei jedem `speak()`-Aufruf neu (nicht nur beim ersten Laden) automatisch zurück, sobald Ollama wieder frei ist. **Ehrlich:** auf dieser Maschine aktuell ein reiner No-Op, weil XTTS mangels GPU-Backend sowieso immer auf CPU läuft (siehe 7.1) — die Logik ist aber real gegen Mocks getestet (`test_tts_service.py`) und bereit für den Tag, an dem GPU-Beschleunigung hier tatsächlich möglich wird.

### 7.3 — Game Modus

Neuer `backend/services/game_mode_service.py` + Verdrahtung in `main.py` (`_enter_game_mode()`/`_exit_game_mode()`, neuer `_game_mode_loop()`-Task, 30s-Intervall via `game_mode.check_interval_seconds`). Erkennung bewusst über "bekannter Prozess ist das Vordergrundfenster" (`GetForegroundWindow` + `psutil`) statt pixelgenauem Fullscreen-Vergleich — deckt auch das heute übliche Borderless-Fullscreen ab, `is_fullscreen()` liefert trotzdem einen best-effort Zusatzwert fürs Logging. `game_mode.process_list` in `settings.json` vorbelegt (Steam, Elden Ring, CS2, Valorant, League of Legends, Fortnite, Cyberpunk 2077 — Startauswahl, erweiterbar).

Bei Erkennung: `LocalLLMService.unload_all()` ruft `ollama stop` für jedes laut `/api/ps` geladene Modell auf (es gibt keinen `stop --all`-Befehl, siehe `ollama --help` — deshalb Liste holen + einzeln stoppen), Voice Loop pausiert (`_game_mode_active`-Flag, `_loop()` überspringt Zyklen statt sie auszuführen), Wake-Word übernimmt als einziger Spracheinstieg, Telegram-Polling läuft unverändert weiter (war schon vorher unconditional, keine Änderung nötig). Beim Verlassen: `LocalLLMService.warm_up()` lädt das primäre Modell proaktiv vor (`POST /api/generate` mit `keep_alive` ohne `prompt` — lädt laut echtem Test gegen die echte Ollama-API nur, generiert nichts), Wake-Word aus, Loop läuft von selbst weiter. Beide Übergänge sprechen eine kurze Ansage ("Game Modus aktiv." / "Ich bin wieder da.").

Echt (nicht nur unit-getestet) verifiziert: `ollama ps`/`ollama stop`/`POST /api/generate` mit `keep_alive` ohne `prompt` gegen die echte lokale Ollama-Instanz — Modell lud (`done_reason: "load"`), erzeugte keinen Text, `ollama stop` leerte `ollama ps` danach vollständig. **Ehrlich offen:** kein Ende-zu-Ende-Lauf mit einem tatsächlich laufenden Vollbild-Spiel — das hätte bedeutet, extra ein Spiel zu starten, nur für diesen Test. Awaiting-Symmetrie-Bug vermieden und getestet: läuft `voice_loop.enabled=false` (Wake-Word ist dann der EINZIGE dauerhafte Einstieg), lässt `_enter_game_mode()`/`_exit_game_mode()` den Wake-Word-Listener bewusst unangetastet, statt ihn beim Verlassen des Spiels versehentlich abzuschalten.

### Neue Tests

58 neue Tests (162 → 220, alle grün): `test_wake_word.py`, `test_stt_service.py`, `test_tts_service.py`, `test_game_mode_service.py`, `test_main.py` (neu — erste direkte Tests für `TrinityCore`-Orchestrierung, bisher nur indirekt über andere Services abgedeckt), plus Erweiterung von `test_local_llm_service.py` um `has_loaded_models()`/`unload_all()`/`warm_up()`.

### Nebenbei gefunden und gefixt

- `budget_guard.py`-Docstring behauptete "Optimiert die is_prime-Funktion für bessere Effizienz" — Überbleibsel eines früheren, thematisch fehlgeleiteten Selbstentwicklungs-Deploys (siehe Phase-5-Abschnitt oben), diese Datei hat gar keine `is_prime`-Funktion. Entfernt.

### Offen / dem Nutzer zur Entscheidung vorgelegt

- **`self_dev.enabled` widerspricht TRINITY_Zieldatei_v2.md**: die Zieldatei (Zeile "Aktueller Stand") weist an, `self_dev.enabled: false` zu setzen ("zurückgestellt bis ein dauerhaft laufender PC verfügbar ist"), die echte `config/settings.json` hat weiterhin `true` stehen (unverändert seit Phase 5/6). War nicht Teil des Phase-7-Auftrags — bewusst nicht selbst umgeschaltet, da das ein sicherheitsrelevanter Autonomie-Schalter ist, dem Nutzer aber ausdrücklich zur Entscheidung vorgelegt (siehe Session).

## Phase 8 — Block Builder Modus (Zieldatei_v2.md): Kern fertig, ein Punkt offen

### 8.1 — Builder in Electron integrieren

**Architektur-Wechsel gegenüber Block 4** (real begründet, nicht nur behauptet): der alte Builder lief als komplett eigenständiger Electron-Prozess (`trinity-builder.js`, eigenes `BrowserWindow`, Three.js). Die Zieldatei wollte diesmal explizit "kein neues Fenster, kein zweites BrowserWindow" — also entfernt (`git rm`): `trinity-builder.js`, `renderer/builder.html`, `renderer/builder.js`, `renderer/builder3d.js` + `.bundle.js`, `electron/test/trinity-builder.test.js`, die `three`/`esbuild`-Abhängigkeiten aus `package.json` (Nebeneffekt: `npm audit` jetzt 2 statt 3 Schwachstellen). Ersetzt durch einen zweiten Modus im BESTEHENDEN Haupt-HUD-Fenster: `main.js` resized dasselbe Fenster (420×620 Chat ↔ 1200×760 Builder) statt ein zweites zu öffnen, `index.html`/`app.js`/`builder-view.js` (neu) blenden die Chat- bzw. Builder-Ansicht per CSS-Opacity/Transform-Transition (600ms `cubic-bezier(.4,0,.2,1)`, wie verlangt) über/aus. Ehrlich: Windows animiert `BrowserWindow.setSize()` selbst nicht (das ist laut Electron-Doku nur auf macOS wirksam) — der Größensprung ist hart, der "kollabiert/entfaltet"-Effekt kommt ausschließlich aus der CSS-Transition der Inhalte, nicht aus einer animierten Fenstergröße.

Win+B schaltet um (`toggle-builder` IPC statt Prozess-Spawn), "Trinity, öffne/schließe Builder" (Sprache/Chat) ebenso — beide Richtungen real getestet (siehe unten). `builder.enabled` in settings.json bleibt der Killswitch (Regel 9), jetzt in `main.js` selbst geprüft statt in einem eigenen Prozess.

### 8.2 — Node Graph

vis-network 9.1.9 via CDN (`cdn.jsdelivr.net`, Version gepinnt) — kein npm-Install, wie verlangt. CSP in `index.html` erlaubt dafür genau `'self' https://cdn.jsdelivr.net` als `script-src` statt eines pauschalen `default-src 'none'` wie bei den anderen drei Fenstern (bewusste, eng benannte Ausnahme, real per Test abgesichert dass kein anderer Host durchrutscht, siehe `electron/test/builder-mode.test.js`). Node-Typen exakt wie vorgegeben: Agent=Hexagon/#00d4ff, Service=Kreis/#0088cc, Modell=Dreieck/#9184d9, Speicher=Quadrat/#7fd6a8 (vis-network-Shapes `hexagon`/`dot`/`triangle`/`square`) — die bestehenden `bucket`/`type`-Felder aus `graph_state_service.py` passten dafür schon exakt, keine Backend-Datenmodell-Änderung nötig. Drag&Drop-Positionen persistent in `memory/builder_graph.json` (`BuilderService.save_graph()`, gemergt statt ersetzt). Fluss-Animation für aktive Kanten: vis-network hat kein eingebautes Partikel-Feature, per `afterDrawing`-Hook + 50ms-Timer ein kleiner wandernder Punkt entlang jeder `state:"active"`-Kante (Standard-Community-Pattern für dieses Problem).

**Ein echter, per Playwright/CDP gegen die tatsächlich laufende Electron-App gefundener und gefixter Bug:** `#builder-layout` (CSS Grid mit `grid-template-columns`) hatte keine `grid-template-rows` gesetzt — die einzige implizite Zeile sizte sich nach der Content-Höhe des höchsten Kindes (der Service-Liste, ~2170px bei 22 Nodes), nicht nach der verfügbaren Fensterhöhe (~713px). Der vis-network-Container wurde auf diese Höhe mitgezogen, der Graph rendert dann weit unterhalb des sichtbaren Fensters — **komplett leer aussehend, ohne jeden Fehler in der Konsole.** Fix: `grid-template-rows: minmax(0, 1fr)`. Ohne dieses reale Durchklicken (nicht nur Code-Lesen) wäre dieser Bug nicht aufgefallen.

**Zwei weitere echte Bugs beim Live-Test der Toggle-Funktion gefunden:**
1. `asyncio.Event.set()` ist nicht thread-sicher — `_handle_toggle_node()` läuft in einem Hintergrund-Thread (damit die blockierende TTS-Bestätigung den WebSocket-Handler nicht aufhält), rief aber `self._graph_wake.set()` direkt auf. Der Weckruf kam beim Event-Loop nicht zuverlässig sofort an — der frische Graph-Snapshot erschien trotzdem, aber erst nach dem regulären 5s-Timeout statt sofort (real mit einem rohen WebSocket-Testskript auf ~4s Verzögerung vermessen). Fix: neue `TrinityCore._wake_graph_loop()` nutzt `loop.call_soon_threadsafe()`, an beiden Aufrufstellen (`builder_mode`-Handler + `_handle_toggle_node`) vereinheitlicht.
2. `GraphStateService._nodes()` rief `/api/tags` bei Ollama ZWEIMAL separat auf (einmal für den Erreichbarkeits-Check, einmal für die Liste gepullter Modelle) — auf dieser Maschine real ~2,2s JEDER Aufruf, zusammen fast 4,5s zusätzliche Latenz bei jedem Snapshot. Fix: neue `_fetch_ollama_tags()` holt beides mit einem einzigen Request. Nach beiden Fixes zusammen: Toggle-Klick bis sichtbarer Status-Wechsel im Detail-Panel real ~2s (verbleibende Zeit ist der eine, jetzt einzige, echte Ollama-Request — keine weitere Code-Ursache).

### 8.3 — Builder Service

Neuer `backend/services/builder_service.py` — baut bewusst auf `GraphStateService` auf statt dessen Node-Ermittlung zu duplizieren (`get_graph()` delegiert an `graph_state.snapshot()`, überlagert dann gespeicherte Positionen + `enabled`/`toggleable`-Flags). `toggle_node()` schreibt echt in `config/settings.json` UND wendet die Änderung, wo sicher möglich, sofort auf die laufende Instanz an (`_apply_live`): `wake_word_service` (inkl. echtem `start()`/`stop()`-Aufruf), `proactive_agent`, `self_dev`, `game_mode` wirken **sofort ohne Neustart** — real getestet (siehe unten). `local_llm_service`/`voice_loop` bleiben ehrlich "wirkt erst nach Neustart" (laufende Requests bzw. der Endlosloop-Thread selbst sind nicht ohne größere Thread-Lifecycle-Änderungen sicher live umschaltbar) — die Bestätigungsnachricht sagt das auch so.

`GraphStateService` um vier vorher unsichtbare, aber real existierende Nodes ergänzt: `proactive_agent`, `self_dev` (Agenten), `voice_loop`, `game_mode` (Services) — plus `control_service` (neu, siehe 8.4). WS-Push-Intervall von 12s auf 5s reduziert (Zieldatei 8.3.12).

**Echter End-to-End-Test** (echtes Backend + echte, per Playwright/CDP an die tatsächlich laufende Electron-App angebundene Steuerung — `chromium.connect_over_cdp()` gegen `--remote-debugging-port`, da Electron-Support in Playwrights Python-Bindings fehlt, wohl aber generisches CDP): Graph zeigt alle 22 echten Nodes mit korrekten Formen/Farben (Screenshot), Klick auf "Game Modus" öffnet das Detail-Panel mit echten Daten ("ACTIVE · 9 bekannte Prozesse"), Klick auf "DEAKTIVIEREN" schreibt echt `game_mode.enabled: false` in `config/settings.json`, Trinity bestätigt es im Chat-Verlauf UND per Sprache ("Game Modus deaktiviert."), das Detail-Panel aktualisiert sich auf "IDLE"/"AKTIVIEREN". Mehrfach in beide Richtungen wiederholt.

### 8.4 — PC-Steuerung

Neuer `backend/services/control_service.py` — bewusst kein Duplikat von `WindowsAgentService`: `focus_window()`/`start_app()` delegieren größtenteils dorthin (bzw. an eine neue, nutzer-editierbare `config/apps.json` für App-Namen), nur `open_browser()` (Standard-Browser des Nutzers, `os.startfile`) und `open_file()` sind echte neue Fähigkeiten — bewusst getrennt von `WindowsAgentService.open_browser()` (das bleibt Trinitys eigener, sichtbarer Playwright-Automatisierungs-Browser für andere Zwecke, unverändert). Zwei neue LLM-Parser-Aktionen `open_file`/`open_url` ergänzt, bestehende `open_app`/`switch_window`-Aktionen laufen jetzt über `ControlService` statt `WindowsAgentService` direkt (mit Rückfall auf `WindowsAgentService`, falls kein `control_service` übergeben wurde — Rückwärtskompatibilität für Aufrufer/Tests ohne den neuen Parameter).

**Echt getestet** (nicht nur Unit-Test): "Trinity, öffne Brave" über die echte Chat-Eingabe im echten Electron-Fenster → echter `brave.exe`-Prozess lief (mehrere Subprozesse, typisch für Chromium) — DoD nennt "öffne Chrome", das ist auf dieser Maschine nicht installiert (bestätigt: weder Registry-App-Path noch Programmdateien vorhanden), Brave als real vorhandener Ersatz verwendet. `focus_window()`/`switch_to_window()` ist unverändert der bereits aus Block 3 bekannte, echt genutzte Code (nur jetzt zusätzlich über `ControlService` erreichbar) — DoD nennt "wechsle zu Obsidian", auch das ist auf dieser Maschine nicht installiert (nur der Vault-Ordner existiert, keine Obsidian.exe) — die Fokus-Fähigkeit selbst wurde stattdessen real genutzt, um nach einem Test-Zwischenfall (siehe unten) den Fokus auf ein echtes, laufendes Fenster zurückzuholen.

**Wichtiger Vorfall während des Live-Tests:** Auf der Test-Maschine lief währenddessen tatsächlich eine Partie *War Thunder* (`aces.exe`, aktiver Vordergrund-Fokus, mitten im Gefecht laut Fenstertitel "In der Schlacht"). Die App-Start-/Fokus-Tests (Notepad, Brave, Rechner) haben dieser laufenden Partie zwischenzeitlich den Fokus entzogen — bemerkt, sobald `win32gui.GetForegroundWindow()` "War Thunder - In der Schlacht" statt des erwarteten Electron-Fensters zeigte. Sofort reagiert: Notepad wieder geschlossen, Fokus per `focus_window()` zurück auf War Thunder gesetzt, alle weiteren live-desktop-verändernden Tests (insbesondere ein geplanter echter Game-Modus-Test) abgebrochen und dem Nutzer zur Entscheidung vorgelegt statt eigenmächtig weiterzumachen. **Das ist zugleich der lebende Beweis, warum Phase 7.3 (Game Modus) existiert** — genau dieses Szenario (Trinity/Hintergrund-Aktivität stört eine laufende Partie) soll er verhindern; `aces.exe`/War Thunder steht bislang nicht in `game_mode.process_list`.

### Neue Tests

`test_builder_service.py`, `test_control_service.py`, `test_graph_state_service.py` (neu — erste Unit-Tests für einen bisher nur real/Playwright-verifizierten Service), Erweiterungen von `test_orchestrator.py` (Builder-Open/Close-Erkennung, ControlService-Routing) und `test_main.py` (`_wake_graph_loop`-Thread-Sicherheit). `electron/test/builder-mode.test.js` (neu, ersetzt `trinity-builder.test.js`) — CSP-Allowlist, keine verbliebenen Fenster-Referenzen, gehärtete `webPreferences`, minimale Preload-Fläche. 268 Python-Tests (260 vorher + 8 neue in test_main/test_orchestrator, plus 3 neue Dateien mit weiteren Fällen) und 57 JS-Tests, alle grün.

### Offen

- **Game Modus nie mit einem echten laufenden Spiel Ende-zu-Ende getestet** — die perfekte Gelegenheit (siehe Vorfall oben) wurde bewusst NICHT genutzt, um die laufende Partie nicht zusätzlich zu stören. Dem Nutzer zur Entscheidung vorgelegt.
- Win+B als tatsächlicher globaler Hotkey konnte in dieser Sitzung nicht scharf getestet werden (`globalShortcut.register("Super+B")` schlug fehl, vermutlich Umgebungs-/Rechte-Einschränkung dieser Sitzung) — die exakt gleiche Umschalt-Logik (`openBuilderMode()`/`closeBuilderMode()`) wurde aber über den Chat-Link, den ✕-Button und den Sprach-/Chat-Intent mehrfach real bestätigt.
- `builder-link`-Button im Chat blendet sich nicht aus, wenn `builder.enabled: false` ist (nur Win+B/`resize-for-builder` sind serverseitig in `main.js` dagegen abgesichert) — bei deaktiviertem Feature würde ein Klick die Builder-Ansicht im noch-kleinen Chat-Fenster beengt anzeigen statt gar nicht zu reagieren. Kosmetisch, nicht sicherheitsrelevant, nicht gefixt (hätte eine weitere IPC-Route gebraucht, um den Renderer den Enabled-Status wissen zu lassen).

## Phase 9 — Block Lokales Routing (Zieldatei_v2.md): abgeschlossen (2026-09-09)

### 9.1/9.2 — Routing-Erweiterung + zweites lokales Modell

`ModelRouter` komplett neu geschrieben: `llm_routing` in `config/settings.json` ist jetzt die einzige Konfigurationsstelle (9.1.2) — Werte sind echte Modellnamen (z.B. `"reasoning": "deepseek-r1:14b"`), plus der Sonderwert `"claude"` für research/complex. Eingebaute Code-Defaults (`ModelRouter.__init__`) füllen fehlende Einträge sinnvoll auf (z.B. `code` → Code-Modell), damit ein leeres/älteres `llm_routing` nicht plötzlich alles auf Qwen umlenkt — settings.json-Werte gewinnen aber immer. Fallback-Kette ist jetzt zielabhängig (9.1.3 generisch: Ziel → anderes lokales Modell → Claude; 9.3.12 Sonderfall Code: Ziel → Qwen → Claude erst ganz am Ende; research/complex: Claude zuerst, bei Fehler lokal weiter statt aufzugeben). Alle drei Modelle (qwen2.5:14b, deepseek-r1:14b, qwen2.5-coder:14b) waren bereits gepullt (siehe Phase 7), kein `ollama pull` nötig.

Neue Klassifikation `classify_task_type()` (orchestrator.py, gleiche reine-Keyword-Heuristik wie `classify_intent()`) ordnet jede `chat`-Nachricht einer `llm_routing`-Kategorie zu (reasoning/decision/research/complex/default) — Stufe-1-Sofortantworten bleiben davon unberührt und laufen immer über `task_type="quick"` (Qwen), siehe nächster Abschnitt warum das wichtig ist. `logs/tokens.json` bekommt jetzt für JEDEN erfolgreichen lokalen Aufruf einen Eintrag (vorher nur Claude) — echte Ollama-Token-Zahlen (`prompt_eval_count`/`eval_count`, real gegen die laufende Instanz verifiziert), nicht geschätzt.

**Realer Fund, der zu einer echten Verhaltensänderung geführt hat:** auf dieser 16GB-Karte passt jeweils nur EIN 14B-Modell gleichzeitig ins VRAM (~15GB pro Modell, seit Phase 8 bekannt). Stufe 1 läuft immer über Qwen — das verdrängt bei einer reasoning/decision/research/complex-Frage genau das Modell, das Stufe 2 gleich braucht, und erzwingt dort einen Kaltstart. Real gemessen: eine "warum"-Frage sollte DeepSeek nutzen, aber DeepSeek-Kaltstart hat den 40s-Timeout real ZWEIMAL hintereinander überschritten (auch nachdem DeepSeek zwischenzeitlich manuell vorgewärmt wurde — die dazwischenliegende Stufe-1-Qwen-Antwort hat es wieder verdrängt) und ist beide Male auf Qwen zurückgefallen. Zwei Stufen wären damit LANGSAMER als eine einzelne, korrekt geroutete Antwort. Fix: `_should_two_stage()` prüft jetzt zusätzlich `classify_task_type()` — nur noch "default"-Fragen (der Normalfall: einfache Chat-Nachrichten) bleiben zweistufig, reasoning/decision/research/complex bekommen eine einzelne, direkt ans richtige Modell geroutete Antwort ohne den verdrängenden Qwen-Sofort-Aufruf davor. Das ist eine bewusste Abweichung von CLAUDE.md's ursprünglicher "Two-Stage aktiviert bei task_type research/decision/code"-Zeile (die zudem schon durch die Phase-1-Änderung "gilt für JEDE Nachricht" überholt war) — auf der tatsächlich vorhandenen Hardware ist die Reihenfolge genau umgekehrt sinnvoll. Real mit allen vier Kategorien gegen das echte, laufende Backend verifiziert (siehe Testprotokoll unten).

### 9.3 — Code-Modell (VRAM-Gate)

`ModelRouter._code_model_vram_ok()` prüft vor jedem Ladeversuch über Ollamas eigene `/api/ps`-Antwort (`size_vram` je geladenem Modell, aufsummiert — kein externes GPU-Tool nötig, `rocm-smi` ist unter Windows in diesem Projekt ohnehin nicht verfügbar, siehe Phase 7) ob real genug VRAM frei erscheint. Schwellwerte (`total_vram_gb`, `estimated_model_vram_gb`, `vram_safety_margin`) konfigurierbar statt hartkodiert. **Ein reiner Rechenfehler beim ersten Entwurf gefunden und gefixt:** mit `vram_safety_margin: 0.9` hätte selbst ein komplett leeres VRAM (0 belegt) das Code-Modell nie bestanden (15GB geschätzter Bedarf > 16GB×0.9=14.4GB Budget) — durch den existierenden Regressionstest `test_code_task_type_routes_to_code_model_and_never_reaches_claude` sofort aufgefallen, auf `0.95` korrigiert (15GB ≤ 16GB×0.95=15.2GB, knapp aber korrekt).

**Real gegen die echte Ollama-Instanz verifiziert, beide Richtungen:** mit bereits geladenem Qwen (VRAM knapp) wich eine Code-Anfrage korrekt direkt auf das schon warme Qwen aus (`Code-Modell übersprungen (enabled=True, VRAM ok=False) — weiche auf qwen2.5:14b aus`, aus dem echten Log) statt einen aussichtslosen Coder-Kaltstart zu versuchen. Nach `ollama stop` beider Modelle (VRAM komplett frei) hat dieselbe Art Anfrage korrekt `qwen2.5-coder:14b` geladen und genutzt.

### 9.4 — Kosten-Tracking

`token_log.weekly_report()` (neu) berechnet aus `logs/tokens.json`: Anfragen lokal vs. API, Prozentsatz, geschätzte Ersparnis (echte lokale Token-Zahlen × Claude-Preistabelle, EUR-Umrechnung über einen konfigurierbaren festen Kurs `budget.usd_to_eur_rate` — keine Live-Wechselkurs-Abfrage für eine grobe Schätzung). `TrinityCore.send_weekly_cost_report()` verschickt das Ergebnis per Telegram, ausgelöst freitags 18:00 über einen neuen, bewusst schmal geschnittenen APScheduler-Job (`_start_cost_report_scheduler`) — **explizit NICHT derselbe Kategorie wie der am 2026-09-08 entfernte 03:30-Selbstentwicklungs-Job**: dieser hier verändert nie Code, deployt nichts, liest nur und verschickt eine Nachricht. `handle_briefing()` (weiterhin ein Stub, echtes Morning Briefing bleibt zurückgestellt) hängt denselben Bericht jetzt an seine Antwort an (9.4.16) — dadurch jederzeit per "was steht heute an" testbar, nicht nur freitags.

**Echt getestet:** `send_weekly_cost_report()` mit dem echten `TrinityCore` gegen die echte `config/settings.json` aufgerufen — eine echte Telegram-Nachricht ("Diese Woche: 15 Anfragen lokal (100%), 0 API-Calls, ~€0.03 gespart.") kam im echten Chat an. Testdaten danach aus `logs/tokens.json` wieder entfernt, damit der reale Wochenbericht des Nutzers nicht durch diese Sitzung verfälscht wird.

### Reales End-to-End-Testprotokoll (echtes Backend, echtes Ollama, kein Mock)

| Nachricht | Erwartete Kategorie | Tatsächliches Modell | Bemerkung |
|---|---|---|---|
| "Wie spät ist es ungefähr..." | default (Stufe 2) | qwen2.5:14b | wie erwartet |
| "Warum ist der Himmel blau..." (1. Versuch, DeepSeek kalt) | reasoning | qwen2.5:14b (Fallback) | DeepSeek-Kaltstart > 40s Timeout, sauber abgefangen |
| "Wieso schmeckt Zitrone sauer..." (2. Versuch, DeepSeek manuell vorgewärmt) | reasoning | qwen2.5:14b (Fallback) | Stufe 1 (Qwen) hat DeepSeek zwischenzeitlich wieder verdrängt — genau der Fund, der zum `_should_two_stage()`-Fix führte |
| "Schreib mir eine Python-Funktion..." (Qwen bereits geladen) | code | qwen2.5:14b (VRAM-Gate) | korrekt übersprungen statt Coder-Kaltstart zu riskieren |
| "Schreib mir eine Python-Funktion..." (VRAM leer) | code | qwen2.5-coder:14b | wie erwartet, VRAM-Gate lässt es zu |

Kein einziger Absturz, jeder Fehlschlag (DeepSeek-Timeout) wurde von der Fallback-Kette sauber abgefangen — genau das Verhalten, das Regel 4 verlangt, auch wenn das ROUTING-ZIEL nicht immer das ursprünglich gewünschte Modell war.

### Ehrlicher Blick auf die DoD-Zeile "80% lokal"

Aktuell laufen 100% der Chat-Anfragen lokal — aber teils aus dem falschen Grund: es ist weiterhin kein echter Anthropic-Key hinterlegt (siehe "Offene Tests" oben), Claude ist also für research/complex-Anfragen ohnehin nie erreichbar und fällt immer sofort lokal zurück. Die ARCHITEKTUR stellt ≥80% lokal sicher (nur research/complex versuchen Claude überhaupt zuerst, `classify_task_type()`s Heuristik stuft die meisten Alltagsfragen als "default" ein) — der tatsächliche 100%-Wert beweist das aber erst, sobald ein echter Key eingetragen ist und Claude für echte research/complex-Fragen auch wirklich mal drankommt.

## Bekannte Probleme

- Kein echter Anthropic-Key hinterlegt — Claude-Eskalation nicht live getestet (Nutzer-Aktion nötig). Wirkt sich jetzt auch konkret auf Block 5 aus: schlägt der lokale Timeout bei der Vorschlags-Generierung zu (siehe Phase-5-Abschnitt), gibt es ohne echten Key keinen funktionierenden Fallback.
- `local_llm.timeout_seconds` (40s, CLAUDE.md-Vorgabe) ist für `generate_structured_suggestion()`s langen Analyse-Prompt (bis zu 30 Interaktionen, ~1000 Tokens) und teils auch für die Codegen-Antwort von `qwen2.5-coder:14b` auf der RX 6800 XT manchmal zu knapp (real gemessen: 64s bis über 150s, je nach Modell-Warmzustand). An beiden Test-Abenden (2026-09-08) jeweils nur temporär angehoben (90s/150s/240s), danach zurück auf die dokumentierten 40s — das 40s-Ziel für den normalen Chat-Pfad bleibt unangetastet, betroffen ist ausschließlich der manuell/nächtlich ausgelöste Selbstentwicklungs-Pfad. Falls das künftig öfter stört, wäre ein separates, höheres Timeout nur für diese zwei Schritte sinnvoller als eine globale Anhebung — noch nicht umgesetzt, nur als wiederholt beobachteter Befund festgehalten.
- **Speicher-Engpass auf dieser 16GB-Maschine**: Ollama belegt beim Laden eines 14B-Modells kurzzeitig ~10-11GB RAM (zusätzlich zum bereits laufenden Backend + Browser + Claude Code). Am 2026-09-08 dadurch dreimal in Folge automatisch vom System-Speicherschutz beendet worden, während ein Selbstentwicklungs-Zyklus lief. Kein Datenverlust (Crash-Recovery hat wie vorgesehen aufgeräumt, siehe Phase-5-Abschnitt), aber ein reales Stabilitätsrisiko bei gleichzeitiger Nutzung von Voice Loop + Selbstentwicklung + anderen speicherhungrigen Programmen auf dieser Hardware. Keine Code-Änderung vorgenommen — für den Moment nur dokumentiert; bei wiederholtem Auftreten wäre z.B. ein kleineres/quantisierteres Modell oder mehr RAM eine echte Abhilfe.
- **Log-Pufferung bei langlaufenden Backend-Prozessen**: Beim Ablehnen-Zyklus-Test blieben mehrere `self_dev_orchestrator`-Logzeilen (Codegen/Test/Telegram) im Python-stdout-Puffer hängen und tauchten nie in der umgeleiteten Log-Datei auf, obwohl die eigentlichen Aktionen (Tests, Telegram-Versand, Rollback) laut `memory/optimize_queue.json` korrekt und pünktlich passiert sind — reines Beobachtbarkeits-Problem (Python puffert stdout blockweise statt zeilenweise, wenn es nicht an ein echtes Terminal geht), keine funktionale Auswirkung. Nicht gefixt (z.B. `python -u` oder `PYTHONUNBUFFERED=1` in `run_supervised.py` wäre die Lösung) — nur als Beobachtung festgehalten, falls künftiges Log-Debugging leerer wirkt als es ist.
- `README.md` enthält noch veraltete Verweise (z.B. Piper statt XTTS als Standardstimme) — Aktualisierungspass steht aus, kosmetisch, keine Funktionsauswirkung.
- `npm audit` meldet noch 2 Schwachstellen (high) in Electron-Abhängigkeiten (war 3 vor Phase 8 — das Entfernen von `three`/`esbuild` mit dem alten Builder hat eine davon mitentfernt) — nicht adressiert, keine bekannte konkrete Ausnutzung, sollte vor Produktiveinsatz geprüft werden.
- **XTTS v2 auf dieser Maschine nur auf CPU möglich** (siehe Phase 7): PyTorch hat unter Windows keine ROCm/HIP-Wheels für AMD-GPUs, unabhängig davon dass Ollama dieselbe GPU sehr wohl nutzt (getrennte Software-Stacks). Real gemessen ~2x Realtime-Faktor (eine kurze Stufe-1-Antwort braucht 9-12s Synthese) — deshalb vorerst `tts.engine: pyttsx3` als Standard, XTTS bleibt vollständig codiert und abschaltbereit. Einzige realistische Abhilfe für echte GPU-Beschleunigung wäre ein Stack-Wechsel (z.B. `torch-directml`, Linux/WSL+ROCm) — nicht umgesetzt, keine explizite Nutzer-Anweisung dafür.
- **Game Modus nie mit einem echten laufenden Spiel Ende-zu-Ende getestet** (siehe Phase 7) — Erkennung/Ollama-Unload/Reload/Wake-Word-Umschaltung sind einzeln real bzw. per Unit-Test verifiziert, aber nie alle zusammen während eines tatsächlichen Spiels beobachtet. In Phase 8 gab es dafür sogar eine reale Gelegenheit (laufendes War Thunder, siehe dortiger Abschnitt) — bewusst nicht genutzt, um die laufende Partie nicht zusätzlich zu stören; `aces.exe`/War Thunder steht außerdem noch nicht in `game_mode.process_list`.
- **`self_dev.enabled` widerspricht der Zieldatei** (siehe Phase-7-Abschnitt oben) — `true` in `config/settings.json`, obwohl TRINITY_Zieldatei_v2.md `false` vorschreibt. Dem Nutzer zur Entscheidung vorgelegt, noch nicht umgesetzt.
- Reale Erfolgsquote der Code-Generierung bei einem einzelnen, mehrfach hintereinander bearbeiteten File liegt nach allen Fixes weiterhin bei ca. 2 von 6-8 Versuchen an einem einzelnen Abend (deutlich mehr `codegen_failed`/`test_failed` als frühere ~3/5-Schätzung) — kein Sicherheitsproblem (jeder Fehlschlag wird sauber abgefangen, siehe Phase-5-Abschnitt), aber ein ehrliches, eher pessimistisches Maß für die aktuelle Zuverlässigkeit von qwen2.5-coder:14b bei diesem Anwendungsfall. Ein Teil davon ist auf den Timeout-Befund oben zurückzuführen (nicht jeder Fehlschlag war ein reiner Qualitätsfehler).

## Nächste Schritte

Kern-Roadmap (Block 1-5) plus Phase 7 (Voice & Stimme), Phase 8 (Builder Modus) und Phase 9 (Lokales Routing) sind durchgearbeitet und real getestet. Was noch offen ist:

1. ~~Phase 6 — Qualitäts-Gate-Verifikation~~ **abgebrochen** (siehe Phase-6-Abschnitt oben, 2026-09-08, Nutzer-Anweisung) — gegenstandslos geworden, seit Selbstentwicklung nur noch auf Befehl läuft. Keine weitere Aktion nötig, keine Frage kommt mehr.
2. **Phase 10 — Dashboard** ist laut TRINITY_Zieldatei_v2.md der nächste Schritt.
3. `self_dev.enabled`-Widerspruch zur Zieldatei (siehe Phase-7-Abschnitt) — dem Nutzer zur Entscheidung vorgelegt, noch offen.
4. Game Modus real mit einem laufenden Spiel Ende-zu-Ende testen — in Phase 8 bewusst nicht genutzte Gelegenheit (siehe dortiger Abschnitt), dem Nutzer zur Entscheidung vorgelegt.
5. `builder-link`-Button berücksichtigt `builder.enabled` clientseitig noch nicht (siehe Phase-8-Abschnitt, "Offen") — kosmetisch.
6. "80% lokal" real mit einem echten Claude-Key beweisen, sobald einer hinterlegt ist (siehe Phase-9-Abschnitt) — aktuell 100% lokal, aber teils weil Claude mangels Key nie versucht wird.
7. Bekannte kosmetische Probleme oben nach Bedarf.
8. `CLAUDE.md`s DoD-Zeile "SelfOptimizeService + Nightly Job 03:30" ist seit dieser Änderung veraltet — bewusst nicht automatisch angefasst (Datei markiert sich selbst als "nicht ändern"), aber dem Nutzer zur manuellen Korrektur vorgeschlagen.
