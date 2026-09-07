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
| Telegram Genehmigungsflow | GATE | ⚠️ | Inline-Keyboard-Mechanik vollständig gebaut + unit-getestet. Basis-Sende-/Empfangsinfrastruktur jetzt real bestätigt (siehe unten), aber der Genehmigungsflow selbst (Inline-Buttons klicken) wurde **noch nie live durchgeklickt** — braucht `self_dev.enabled: true`, was der Nutzer heute bewusst noch nicht angefordert hat ("nicht weiterbauen bis Senden und Empfangen bestätigt sind") — siehe "Blockiert" unten |
| Stabiler Genehmigungszyklus (≥3×) | GATE | ⚠️ | **3 echte, erfolgreiche Kanarienvogel-Zyklen** durchlaufen (automatisch genehmigt, kein Telegram nötig für diesen Modus) — ein echter Telegram-genehmigter UND ein echter Telegram-abgelehnter Zyklus stehen noch aus (Credentials sind jetzt vorhanden, aber `self_dev.enabled` weiterhin `false` — siehe "Blockiert") |
| Rollback bei Ablehnung | GATE | ⚠️ | Mechanismus vollständig gebaut + unit-getestet (`handle_decision("reject")`, Crash-Loop-Auto-Revert in `run_supervised.py`) — noch nicht mit einem echten Telegram-Klick demonstriert |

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

## Phase 5 — Block 5 (Selbstentwicklung): Pipeline gebaut, real getestet, Telegram-Basis jetzt real verifiziert, Genehmigungsflow-Klick noch aus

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

Bewusst **nicht** angefasst (Nutzer-Anweisung: "nicht weiterbauen bis Senden und Empfangen bestätigt sind"): `self_dev.enabled` bleibt `false`, `run_supervised.py` ist weiterhin nicht die Start-Methode, der eigentliche Genehmigungsflow (Inline-Buttons klicken) wurde nicht angerührt.

### Blockiert — braucht Nutzer-Aktion

- ~~Echter Telegram Bot-Token + Chat-ID~~ — erledigt, siehe oben.
- **Backend-Start auf `python -m backend.run_supervised` umstellen**, damit der Crash-Loop-Schutz überhaupt greifen kann (kein bestehendes Start-Skript im Repo gefunden, das automatisch anzupassen wäre).
- **`self_dev.enabled` auf `true` setzen** (aktuell `false`, Standard) — erst sinnvoll, sobald der obige Punkt erledigt ist.
- Danach ausstehend: mindestens 1 echter Telegram-genehmigter Zyklus + 1 echter Telegram-abgelehnter Zyklus, um die Zieldatei-Anforderung "≥3 stabile Zyklen" vollständig (inkl. des menschlichen Klicks) abzuschließen — die 3 Kanarienvogel-Zyklen oben beweisen die Pipeline-Mechanik bereits vollständig, aber ohne Telegram-Beteiligung.

## Bekannte Probleme

- Kein echter Anthropic-Key hinterlegt — Claude-Eskalation nicht live getestet (Nutzer-Aktion nötig).
- Telegram Bot-Token/Chat-ID sind jetzt real hinterlegt und verifiziert (siehe Phase-5-Abschnitt oben) — der Block-5-Genehmigungsflow selbst (Inline-Buttons live durchklicken) ist aber weiterhin blockiert, jetzt nur noch durch `run_supervised.py`-Umstellung + `self_dev.enabled`.
- Backend-Start läuft noch nicht über `run_supervised.py` — Crash-Loop-Schutz greift erst nach dieser Umstellung.
- `README.md` enthält noch veraltete Verweise (z.B. Piper statt XTTS als Standardstimme) — Aktualisierungspass steht aus, kosmetisch, keine Funktionsauswirkung.
- `npm audit` meldet 3 Schwachstellen (1 moderate, 2 high) in Electron-Abhängigkeiten — nicht adressiert, keine bekannte konkrete Ausnutzung, sollte vor Produktiveinsatz geprüft werden.
- Voice-Loop-Feinschliff (ROCm/GPU-Entscheidung für XTTS, Mikro-Energie-Schwellwerte, Wake-Word-Live-Test) bewusst zurückgestellt — siehe Zieldatei-Priorität oben.
- Reale Erfolgsquote der Code-Generierung bei einem einzelnen, mehrfach hintereinander bearbeiteten File liegt nach allen Fixes bei ca. 3 von 5 Versuchen (2 `codegen_failed` beobachtet) — kein Sicherheitsproblem (jeder Fehlschlag wird sauber abgefangen, siehe Phase-5-Abschnitt), aber ein ehrliches Maß für die aktuelle Zuverlässigkeit von qwen2.5-coder:14b bei diesem Anwendungsfall.

## Nächste Schritte

Kern-Roadmap (Block 1-5) ist vollständig durchgearbeitet und real getestet. Was noch offen ist:

1. **Block 5 fertig scharf schalten**: Telegram-Credentials sind jetzt vorhanden und verifiziert (erledigt) — offen: `run_supervised.py` als Start-Methode einrichten, dann `self_dev.enabled: true` setzen, dann mindestens 1 echten Telegram-genehmigten + 1 echten Telegram-abgelehnten Zyklus durchführen (siehe Phase-5-Abschnitt "Blockiert").
2. **Phase 6 — Qualitäts-Gate-Verifikation**: 48h-Beobachtungszeitraum ohne unbehandelten Fehler, dann den Nutzer aktiv fragen ("Soll ich die autonome Selbstentwicklung aktivieren?").
3. Bekannte kosmetische Probleme oben nach Bedarf.
