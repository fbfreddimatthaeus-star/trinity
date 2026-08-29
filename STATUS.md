# TRINITY — Build Status

> Claude Code: Lies diese Datei am Anfang jeder Session. Fasse in 3 Sätzen zusammen was fertig ist, was offen ist, und womit du weitermachst. Dann arbeite ohne weitere Bestätigung.

## Aktueller Stand
**Phase:** **TrinityOS-Ausbau A-D abgeschlossen + Nutzer-Redesign "Ambient Display" umgesetzt** — nächster Schritt: Phase E (Hand-/Eye-Tracking) nur nach Rückmeldung, siehe unten
**Phase A Ergebnis:** Stimm-Architektur erweitert (`assets/voices/` + `tts.voice_file`, Standardstimme läuft unverändert weiter, getestet) und Coding-Modell-Routing gebaut (`task_type="code"` im ModelRouter → `qwen2.5-coder:14b`, mit Fallback-Kette Coder→DeepSeek-R1→Claude, alles getestet).
**Phase B Ergebnis:** `WindowsAgentService` (App öffnen, Fenster wechseln, Dateien kopieren/verschieben, Zwischenablage, Browser via Playwright) + neuer `windows`-Intent im Orchestrator mit LLM-Befehlsparsing und hartem Sicherheitsnetz gegen destruktive Aktionen (kein `delete_file()` möglich). Alles getestet — zwei Punkte laufen nur mit Einschränkung, vermutlich Sandbox-spezifisch, siehe Abschnitt "Phase B" unten.
**Phase C Ergebnis:** TrinityOS Shell gebaut, dann per Nutzer-Redesign auf einen dedizierten Monitor umgestellt (siehe "Ambient Display" unten) statt eines Overlays über dem ganzen Desktop. Kein Windows-Autostart, komplettes Schließprotokoll über Strg+C in der Startkonsole. Details siehe Abschnitt "Phase C" unten.
**Phase D Ergebnis:** Trinity-Builder-Fenster gebaut (Win+B oder Sprachbefehl "Trinity Builder", 800px, Auto-Close nach 60s Inaktivität) — Quick-Access-Leiste editierbar, Routing-Regeln/Vault-Pfad/Stimmdatei als Anzeige+Anleitung. Hand-Tracking-Interface für Phase E vorbereitet (noch inaktiv). Vollständig getestet (E2E + Regression). Details siehe Abschnitt "Phase D" unten. Der Builder-Modus lebt inzwischen zusätzlich als Modus im Ambient Display, das eigenständige Builder-Fenster (Win+B) bleibt daneben bestehen.
**Gesprächsmodus + Zwischenmeldungen (Nutzerwunsch):** Trinity bleibt nach einer Interaktion für `wake_word.follow_up_window_seconds` (Default 20s) ohne erneutes Wake-Word im Zuhör-Modus, ein Kontext-Check entscheidet ob wirklich sie gemeint ist. Bei Antwortverzögerung >1.4s spricht sie eine kurze Zwischenmeldung ("Ich prüfe das kurz."). Details siehe Abschnitt "Gesprächsmodus" unten.
**Ambient Display (Nutzer-Redesign, TRINITY_DISPLAY_SPEC.md):** Neuer dritter Renderer für den oberen Monitor — Marmorkugel-Animation (Canvas 2D) statt Waveform, vier Ambient-Ecken (Uhr, Service-Status, Alpaca-Paper-Trading, Kosten/Jobs), Builder-Modus (Struktur-Graph + Karten) und Stage-Modus (Bild/URL/Datei/Notiz auf einem zweiten Monitor anzeigen). Details siehe Abschnitt "Ambient Display" unten.
**Wichtiger Hinweis zum weiteren Vorgehen:** Mehrere Punkte sind in dieser Sandbox nicht vollständig verifizierbar (nur ein Monitor hier, keine echte Windows-Konsole für Strg+C-Signale, keine echten Alpaca-Keys) — jeweils klar markiert, bitte auf dem echten PC gegenprüfen. Phase E (Hand-/Eye-Tracking) braucht laut Nutzervorgabe eine vorher stabile Phase D und zusätzliche Hardware-Abwägungen (Webcam, ggf. Tobii/GazePointer) — hier wird vor Beginn von Phase E eine kurze Rückmeldung eingeholt statt automatisch weiterzumachen.

## Gesprächsmodus + Zwischenmeldungen
| Punkt | Status | Notizen |
|---|---|---|
| Gesprächsmodus ("muss immer zuhören und aus dem Kontext erschließen") | ✅ Fertig, Logik getestet | Nach einer Wake-Word-Interaktion bleibt Trinity `wake_word.follow_up_window_seconds` (Default 20s, 0=aus) im aktiven Zuhör-Modus ohne erneutes "Hey Trinity". `_is_addressed_to_trinity()`: Namensnennung = sicherer Treffer, sonst kurzer Ja/Nein-Klassifikations-Call über den ModelRouter (lokal). Jede echte Interaktion verlängert das Fenster, bei Fehler im Check wird sicherheitshalber geantwortet statt zu schweigen. **Nicht mit echtem Mikrofon testbar in dieser Sandbox** — Code-Pfad und Klassifikations-Logik geprüft, echtes Hörverhalten bitte auf dem echten PC verifizieren. |
| Zwischenmeldungen ("muss schneller werden oder sowas sagen") | ✅ Fertig, E2E getestet | `handle_user_text` startet den Orchestrator-Call in einem Thread; antwortet er nicht binnen 1.4s, spricht Trinity eine kurze Zwischenmeldung ("Ich prüfe das kurz." u.ä.), bevor die eigentliche Antwort folgt. Schnelle lokale Antworten bleiben unberührt. E2E bestätigt: Mechanismus löst zuverlässig aus, wenn die Antwort länger als 1.4s braucht. |
| Nebenbefund: ElevenLabs-Konto | ⚠️ Nutzer-Handlungsbedarf | Der konfigurierte Voice-ID erfordert ein bezahltes Abo (HTTP 402 "paid_plan_required" für Library-Voices im Free-Tier). Jeder TTS-Aufruf fällt aktuell auf Piper zurück — funktioniert, kostet aber unnötig Latenz (ein fehlgeschlagener Netzwerk-Roundtrip pro Ausgabe). Nicht behoben (Konto-/Plan-Entscheidung), aber klar im Log sichtbar. |

## Lokale TTS-Stimmen recherchiert: Kokoro vs. XTTS v2
| Punkt | Status | Notizen |
|---|---|---|
| Kokoro | ❌ Kein Deutsch (verifiziert im Quellcode), ✅ aber für Englisch integriert | Offizielle Sprachliste: en/es/fr/hi/it/pt/ja/zh — kein `de`. `TTSService.speak(text, language="en")` nutzt Kokoro jetzt für englische Ausgaben (RTF ~0.4x auf CPU, schneller als Echtzeit), mit pyttsx3-Fallback. Stimme: `tts.kokoro_voice`, **auf Nutzerwunsch `af_heart`** (aus 6 Beispielen ausgewählt: af_heart/af_bella, am_adam/am_fenrir, bf_emma, bm_george). Deutscher Standardpfad (`speak(text)` ohne Parameter) bleibt unverändert Piper/ElevenLabs, keine Regression. |
| XTTS v2 (Coqui) | ✅ Deutsch funktioniert, nicht weiter verfolgt | Getestet: Deutsch dabei, 16 eingebaute Stimmen, zwei Hörproben (Ana Florence, Damien Black) an Nutzer geschickt. RTF ~2.5x auf CPU (deutlich langsamer als Echtzeit) — auf dem echten PC vermutlich ähnlich, da PyTorch unter Windows kein natives ROCm hat (RX 6800 XT würde also nicht automatisch beschleunigen). Lizenz: Coqui Public Model License (nicht-kommerziell, für privaten Assistenten unproblematisch). Nutzer hat sich für Kokoro entschieden, XTTS v2 bleibt unintegriert (nur zu Testzwecken installiert: `coqui-tts`, `transformers==4.57.6` gepinnt wegen API-Bruch in transformers 5.x). |

## Ambient Display (Nutzer-Redesign, TRINITY_DISPLAY_SPEC.md)
| Punkt | Status | Notizen |
|---|---|---|
| Kugel-Animation (Canvas 2D) | ✅ Fertig, visuell verifiziert | `electron/renderer/orb.js`: Hof, Marmor-Schlieren (screen/source-over-Layering), Adern-Kontrast, Kugel-Shading, Randlicht — plus separate Hintergrund-Licht-Canvas mit 5 unregelmäßig driftenden Feldern (10 nicht ganzzahlig verwandte Frequenzen). Zustände kommen 1:1 aus dem bestehenden `state`-Broadcast. In einer Browser-Vorschau visuell bestätigt: Kugel rendert korrekt, Zustandswechsel sichtbar, Hintergrund driftet erkennbar unregelmäßig. Farbnuancen sind eine Annäherung an die in der Spec genannten Werte, kein direkter Pixel-Vergleich mit einer Original-Design-Datei möglich (lag nicht im Ordner). |
| Drei Modi (ambient/builder/stage) in einem Fenster | ✅ Struktur fertig, builder/stage nicht screenshot-verifiziert | `renderer/display.html/.js/-styles.css`. Übergang groß⇄klein rein CSS-getrieben (Canvas-Element wird nie neu erzeugt). Ambient-Ecken (Uhr/Datum/Sitzungsdauer, Service-Status, Alpaca, Kosten/Jobs) und Builder-Graph (SVG, feste Knoten-Koordinaten) sind implementiert und syntaktisch geprüft, aber nur der Kugel-Teil wurde tatsächlich visuell im Browser angeschaut — Builder-Graph-Layout und Stage-Vorschau bitte beim ersten echten Start gegenprüfen. |
| Monitor-Auswahl (oberer Bildschirm komplett übernommen) | ✅ Fertig | `electron/monitor-utils.js` (neu, gemeinsam von Shell und Display genutzt): `config.display.index` = 'upper' (Standard, kleinster y), 'primary', oder Display-Index. Bildschirm gehört komplett Trinity (kein Klick-Durchleitung mehr wie in der ursprünglichen Shell-Overlay-Variante). In dieser Sandbox nur mit einem Monitor testbar (Fallback-Pfad bestätigt, Mehrmonitor-Auswahl selbst nicht). |
| Kein Auto-Start + Schließprotokoll über Strg+C | ✅ Fertig, gleiches Muster wie Shell | `trinity-display.js`: kein Autostart, Start über `start-trinity-display.bat`/`npm run display`, `shutdownDisplay()` bei SIGINT/SIGTERM schließt Display- UND Bühnen-Fenster sauber. Gleiche Einschränkung wie bei der Shell: echte Strg+C-Signalzustellung nicht in dieser Sandbox verifizierbar. |
| Alpaca-Paper-Trading-Anzeige | ✅ Fertig, getestet (ohne echte Keys) | `backend/services/alpaca_service.py` (neu): nur `GET /v2/account`, `/v2/positions`, `/v2/clock` — bewusst KEINE Order-Endpunkte (wie fehlender `gmail.send`-Scope). `enabled:false` per Default, degradiert nachweislich sauber zu "nicht verbunden" ohne Keys. Polling-Thread in `main.py` broadcastet `finance` an alle Clients. **Noch offen:** mit echten Alpaca-Paper-Keys durchtesten (hier nicht vorhanden). |
| Bildschirm-2-Bühne | ✅ Orchestrator-Teil getestet, Anzeige auf echtem 2. Monitor ungetestet | Neuer `stage`-Intent (geprüft vor `windows`), bewusst enger gefasst als die Rohliste aus der Spec (siehe Kommentar in `orchestrator.py` — "design"/"screenshot" allein hätten normale Chat-Sätze falsch geroutet). E2E getestet: korrektes Parsing zu `{action, kind, src, title}` und WS-Broadcast. Zweites `BrowserWindow` (`stage-output.html`) zeigt Bild/Datei (`<img>`), URL (`<webview>`) oder Notiz (Text) — Code-seitig fertig, aber **keine Möglichkeit hier, die tatsächliche Anzeige auf einem echten zweiten Monitor zu sehen** (nur ein Monitor in dieser Sandbox). Bitte auf dem echten PC verifizieren. |
| Service-Status-Punkte (Ecke oben rechts) | ⚠️ Teilweise nur Config-basiert | Backend-Status kommt live vom WS-Verbindungsstatus, "Ollama"/Modellname aus der Config (`local_llm.enabled`/`model_default`). Whisper und Wake-Word haben noch **keinen echten Live-Healthcheck** vom Backend — sie zeigen "ok" sobald das Backend verbunden ist, das ist ein bekannter, dokumentierter Platzhalter, kein Bug. Ein echter Healthcheck-Kanal wäre ein sinnvoller Folgeschritt. |

## Phase C — TrinityOS Shell (TrinityOS-Ausbau)
| Punkt | Status | Notizen |
|---|---|---|
| Overlay-Fenster (Vollbild, transparent, always-on-top) | ✅ Fertig | Neuer eigenständiger Prozess `electron/trinity-shell.js`, läuft parallel zur bestehenden Tray-App (`main.js` unverändert, bleibt Fallback). `alwaysOnTop('screen-saver')`, `skipTaskbar`, `setVisibleOnAllWorkspaces`. Nur die HUD-Karten (Uhr, Waveform, Quick-Access) haben einen ~95% opaken Hintergrund, der Rest ist vollständig transparent. |
| Klick-Durchleitung ("nur über dem normalen Windows") | ✅ Fertig | `setIgnoreMouseEvents(true, {forward:true})` als Standard, per IPC (`shell:set-interactive`) umgeschaltet sobald die Maus über einem echten Trinity-Element steht (Uhr-Box, Waveform-Card, Quick-Access-Leiste). Desktop und Taskleiste bleiben darunter jederzeit voll klickbar. |
| Shell-UI (Uhr/Datum, Waveform, Quick-Access, HUD-Benachrichtigungen) | ✅ Fertig | `renderer/shell.html/.js/.css`. Uhr+Datum oben rechts, zentrale Mini-Waveform mit denselben `state`-Events wie die Hauptapp (idle/listening/speaking), Quick-Access-Leiste aus `config.shell.quick_access_apps` (Klick sendet `"Öffne <Name>"` über den bereits getesteten `windows`-Intent aus Phase B — keine neue Logik nötig), Benachrichtigungen laufen als HUD-Karten statt Windows-Toast (Vorgabe erfüllt), verschwinden nach 8s automatisch. |
| Kein Auto-Start (explizite Nutzervorgabe, weicht vom Original-Plan ab) | ✅ Fertig | Kein `setLoginItemSettings`-Aufruf oder sonstige Autostart-Verdrahtung für die Shell irgendwo im Code — startet nie von selbst, weder mit Windows noch mit der Tray-App. Start ausschließlich manuell: `start-trinity-shell.bat` (Projekt-Root, Doppelklick) oder `npm run shell` in `electron/`. `config.shell.enabled` bleibt rein informativ (kein automatischer Trigger, den es zu deaktivieren gäbe). |
| Komplettes Schließprotokoll über Strg+C (explizite Nutzervorgabe) | ⚠️ Code korrekt, End-to-End in dieser Sandbox nicht verifizierbar | `process.on('SIGINT'/'SIGTERM')` in `trinity-shell.js` ruft `shutdownShell()`: Klick-Durchleitung zurücksetzen, Fenster zerstören, 3s-Sicherheitsnetz falls etwas hängt, sauberes `app.exit(0)` — schließt NUR die Shell, Backend/Tray-App laufen unabhängig weiter. Bewusst **kein globaler System-Hotkey** auf Strg+C registriert (hätte den normalen Windows-"Kopieren"-Shortcut systemweit überschrieben, Widerspruch zu "läuft nur über dem normalen Windows") — Strg+C in der Startkonsole ist der Standardweg, einen Konsolenprozess sauber zu beenden (wie bei npm/node Dev-Servern). Getestet: Prozess startet sauber (Fenster/Renderer/GPU-Prozess korrekt erzeugt, nur harmlose GPU-Cache-Warnungen durch Sandbox-Rechte), Konfiguration wird korrekt gelesen, SIGINT-Handler-Logik isoliert mit reinem Node.js bestätigt korrekt. **Aber:** `kill -INT` aus der Git-Bash-Sandbox heraus erreicht native Windows-Prozesse (sowohl Electron als auch einen reinen `node`-Testprozess) hier nachweislich NICHT zuverlässig als echtes Konsolen-Signal — das ist eine Einschränkung dieser Sandbox, kein Hinweis auf einen Code-Fehler. **Bitte auf dem echten PC verifizieren:** `start-trinity-shell.bat` doppelklicken, kurz warten, dann Strg+C im Konsolenfenster drücken — sollte "Sauber beendet" zeigen und das Overlay verschwindet. Falls cmd.exe zusätzlich "Terminate batch job (Y/N)?" fragt: normale cmd.exe-Eigenheit bei .bat-Dateien, mit Y/Enter bestätigen. |
| Mehrere Clients gleichzeitig (Shell + Hauptapp) | ✅ Fertig (bereits vorhandene Backend-Funktionalität) | `main.py` broadcastet `state`/`response`/`notify` bereits an alle verbundenen WebSocket-Clients — keine Backend-Änderung für Phase C nötig, Shell und Tray-Fenster können parallel laufen und zeigen denselben Zustand. |

## Phase D — Trinity Builder + Hand-Tracking-Platzhalter (TrinityOS-Ausbau)
| Punkt | Status | Notizen |
|---|---|---|
| Builder-Fenster (Win+B / Sprachbefehl) | ✅ Fertig | `electron/main.js`: `createBuilderWindow()`, 800×540px, frameless/transparent/always-on-top wie die Hauptapp, zentriert. Öffnet per `globalShortcut.register('Super+B', ...)` oder per neuem `builder`-Intent im Orchestrator (Sprachbefehl "Trinity Builder"/"öffne den Builder") — muss in `classify_intent()` VOR dem `windows`-Intent geprüft werden, sonst würde "öffne den Builder" fälschlich als App-Öffnen-Befehl interpretiert. E2E getestet: Sprachbefehl über WebSocket löst korrekt gebroadcastetes `open_builder`-Signal aus. |
| Auto-Close nach 60s Inaktivität | ✅ Fertig | Timer im Main-Prozess, wird bei Maus-/Tastatur-Events im Builder-Fenster zurückgesetzt (`builder:activity`-IPC, im Renderer auf 4s throttled). |
| Quick-Access-Leiste konfigurieren | ✅ Fertig | Chips zum Hinzufügen/Entfernen, schreibt gezielt nur `shell.quick_access_apps` in `settings.json` zurück (Parse-Validierung vorher, kein Schreibversuch bei kaputter Datei) — alle anderen Schlüssel inkl. API-Keys bleiben unangetastet. |
| Routing-Regeln / Vault-Status / Stimmdatei anzeigen | ✅ Fertig | Reine Anzeige + Anleitung (kein Datei-Browser, wie vorgegeben): lokales Modell/Fallback/Coder-Modell, Feature-Flags (lokales LLM/Windows-Steuerung/Shell aktiv), Obsidian-Vault-Pfad, aktuelle `tts.voice_file`. |
| Hand-Tracking-Interface (Vorbereitung für Phase E) | ✅ Fertig, bewusst inaktiv | `backend/services/hand_tracking.py` (neu): definiert Gesten→Aktionen-Mapping (`open_hand`→Builder öffnen, `fist`→stoppen, `index_up`→zuhören), `enabled` liest `config.hand_tracking.enabled` (Default `false`). `mediapipe` wurde in dieser Session bewusst NICHT installiert (erst für Phase E gebraucht, Sandbox-Bandbreite sparen) — getestet, dass der Service ohne mediapipe sauber auf inaktiv zurückfällt statt abzustürzen. |
| Bestehende Funktionalität unverändert | ✅ Verifiziert | Regressionstest nach den Orchestrator-Änderungen: Windows-Intent (Phase B, "Öffne Notepad"), destruktive Ablehnung, und `remember`-Intent laufen unverändert korrekt. |

## Phase B — Windows-Steuerung / Trinity als Operator (TrinityOS-Ausbau)
| Punkt | Status | Notizen |
|---|---|---|
| App öffnen | ✅ Fertig | `WindowsAgentService.open_app()` via `subprocess.Popen`, Alias-Tabelle (Chrome/Firefox/Notepad/Obsidian/VS Code/...) + `config.windows_agent.app_aliases` erweiterbar. Getestet über WebSocket-E2E: "Öffne Notepad" → korrekt gestartet. |
| Dateien kopieren/verschieben | ✅ Fertig | `shutil.copy2`/`shutil.move`, getestet. Keine `delete_file()`-Methode vorhanden — strukturell unmöglich, nicht nur Verhaltensregel (gleiches Prinzip wie fehlender `gmail.send`-Scope). |
| Zwischenablage | ✅ Fertig | `pyperclip` lesen/schreiben, getestet. |
| Sicherheitsnetz (keine Löschung/Formatierung) | ✅ Fertig | `DESTRUCTIVE_KEYWORDS` im Orchestrator fängt destruktive Formulierungen VOR jedem LLM-Aufruf ab, auch ohne "öffne/wechsle"-Triggerwort im Satz. E2E getestet: "Lösche die Datei wichtig.docx" → explizite Ablehnung + Panel, keine Aktion ausgeführt. |
| LLM-Befehlsparsing | ✅ Fertig | Sprachbefehl → JSON `{action, target, src, dst}` über den ModelRouter, getestet für alle vier Aktionen (open_app/switch_window/copy_file/move_file). |
| Fensterwechsel | ⚠️ Mechanismus korrekt, visuell in dieser Sandbox nicht bestätigt | `pygetwindow` + Standard-Workaround gegen Windows' Anti-Focus-Stealing (kurzer Alt-Tastendruck via `win32api.keybd_event` vor `activate()`). Der Workaround behebt zuverlässig eine irreführende pygetwindow-Exception ("Error code from Windows: 0" bei tatsächlichem Erfolg), aber `GetForegroundWindow()` zeigte in dieser Remote-/Sandbox-Session auch danach nicht den Zielfenster-Wechsel. TOPMOST-Style als Ursache ausgeschlossen (`GWL_EXSTYLE` geprüft). Vermutlich eine Einschränkung dieser spezifischen Remote-Session, kein Code-Defekt — **bitte auf dem echten PC neu verifizieren**, bevor darauf vertraut wird. |
| Browser-Steuerung (Playwright) | ⚠️ Sichtbarer Modus scheitert hier, automatischer Fallback funktioniert | `browser_open_url()`/`browser_read_text()` implementiert. Sichtbarer Start (`headless=False`, volles `chrome.exe`) scheitert in dieser Sandbox mit `spawn UNKNOWN` (Ursache nicht abschließend geklärt, vermutlich eingeschränktes Prozess-Spawning in der Remote-Session). `_ensure_browser()` fängt das jetzt ab und startet automatisch headless (`chrome-headless-shell.exe`) — getestet, funktioniert einwandfrei (Seite laden + Text lesen). **Auf dem echten PC vermutlich unnötig**, da der sichtbare Modus dort funktionieren sollte — der Fallback ist reine Absicherung nach Architektur-Regel 4, kein Ersatz für den sichtbaren Modus. |

## Phase A — Stimme + Coding-Modell (TrinityOS-Ausbau)
| Punkt | Status | Notizen |
|---|---|---|
| Stimm-Architektur | ✅ Fertig | `assets/voices/` (neu, root-level, README mit Anleitung) für eigene Piper-`.onnx`-Dateien. `TTSService._resolve_voice_model_path()`: `config.tts.voice_file` hat Vorrang, sonst bleibt die Standardstimme (`piper.model`) aktiv. Getestet: leer → Standard laeuft unveraendert; fehlende Datei → Warnung + Fallback; gueltige eigene Datei → wird korrekt geladen. `tts.voice_file` in `settings.example.json` dokumentiert (Vorbereitung fuer Phase D Builder-UI). |
| Coding-Modell (qwen2.5-coder:14b) | ⚠️ Routing fertig, Download läuft noch | `ollama pull qwen2.5-coder:14b` im Hintergrund (Sandbox-Bandbreite variabel, siehe "Lokales LLM"). `ModelRouter.ask()` hat neuen `task_type`-Parameter: `task_type="code"` nutzt `config.local_llm.coder_model`, loggt mit `provider="ollama-coder"`. Fallback-Kette Coder → DeepSeek-R1 (lokal) → Claude bereits vollständig getestet — sogar den Claude-Endpunkt der Kette explizit erzwungen und verifiziert, obwohl der Coder-Download noch nicht fertig war. Neuer `code`-Intent im Orchestrator (Keywords: code/programmier/funktion/skript/debug/refactor/python/javascript/...), damit das Coding-Modell auch über die App erreichbar ist. **Noch zu tun:** sobald der Download fertig ist, verifizieren dass `qwen2.5-coder:14b` tatsächlich selbst antwortet (aktuell antwortet mangels Modell der Fallback DeepSeek-R1). |

## Verbesserungs-Batch (2026-08-28, zweite Session-Hälfte)
| Punkt | Status | Notizen |
|---|---|---|
| Wake-Word-Bug: Dauerzuhören | ✅ Fertig | `wake_word.py`: `on_wake()` läuft jetzt in eigenem Thread statt die Erkennungs-Schleife zu blockieren. Vorher: waehrend eines Turns (10-60s) hoerte Trinity effektiv nicht zu, Mikro-Puffer lief ungeleert weiter. Jetzt: Stream wird durchgehend ausgelesen, `busy`-Flag verhindert nur ueberlappende Erkennung waehrend eines laufenden Turns. |
| Akustische Signaltöne | ✅ Fertig | `audio_cues.py` (neu): `activation` (Aufnahme startet) + `thinking` (Verarbeitung startet) — programmatisch erzeugte WAV-Toene, kein externes Asset. In `handle_wake()` verdrahtet, respektieren die neue Mute-Funktion. Hörproben an Nutzer geschickt. |
| Windows-Toast-Benachrichtigungen | ✅ Fertig | War Phase-2-Planziel, nie umgesetzt. Electrons eingebaute `Notification`-API, `AppUserModelID` gesetzt (sonst zeigt Windows "Electron" statt "Trinity"). Neuer WS-Typ `notify`, angebunden an Self-Optimize-Vorschläge + wöchentlichen Kosten-Report. |
| Tray-Menü erweitert | ✅ Fertig | "Stumm schalten" (Checkbox → WS-Typ `mute`, unterdrückt TTS+Töne, Panel/Text laufen weiter — getestet) und "Einstellungen öffnen" (settings.json im Editor). |
| Auto-Start Windows | ✅ Fertig | `app.setLoginItemSettings` basierend auf `settings.json app.auto_start_windows`, nur in der gepackten .exe aktiv (nicht im Dev-Modus). |
| Vault-Struktur vervollständigt | ✅ Fertig | Bisher fehlten `/Projekte/`, `/Entscheidungen/`, `/FAQs/` aus dem MVP-Plan (Abschnitt 4.3) — jetzt automatisch angelegt. Neue Methode `save_project_note()` vorhanden, aber noch nicht an einen Intent angebunden. |
| Budget-Check | ✅ Fertig | `budget_guard.py` (neu): nutzt echte Kosten-Daten aus `token_log.py`. Bei 80% Tagesbudget → einmalige Telegram-Warnung. Bei 100% → `ModelRouter` verweigert weitere Claude-Eskalationen für den Rest des Tages (lokal bleibt uneingeschränkt). Zustand in `logs/budget_state.json` gegen Doppel-Warnungen. |

### Aus dem MVP-Plan geprüft, aber bewusst NICHT umgesetzt (außer Abschnitt 11)
- **Abschnitt 11 "Trinity Portable"** — explizit ausgeschlossen laut Nutzeranfrage.
- **10.1-10.3 Langzeitziele** (Trading-Bot-Integration, lokale Vektordatenbank, vollständige Autonomie) — bewusst vage/aspirational im Plan formuliert ("kein Datum"), keine konkreten, jetzt umsetzbaren Aufgaben.
- **Rollback via Telegram-Befehl** (Self-Optimize) — ergibt aktuell keinen Sinn, da `auto_apply_level1` immer `false` bleibt und Self-Optimize nie automatisch Code ändert; ohne automatische Änderungen gibt es nichts zurückzurollen.
- **FAQ-gestützte E-Mail-Entwürfe** — `/FAQs/`-Ordner existiert jetzt, EmailAgent liest ihn aber noch nicht beim Entwurf-Erstellen. Wäre eine sinnvolle Erweiterung, aber eigener Umfang.

## electron-builder / Windows-Installer (Phase 4, Punkt 4)
- **Config:** `electron/package.json` → `build`-Block, NSIS-Target (x64), `appId com.frederik.trinity`, Desktop-/Startmenü-Verknüpfung. Neuer Befehl: `npm run dist` (electron-builder --win).
- **Icon-Problem gelöst:** Das ursprüngliche Platzhalter-Icon war nur 32x32 (aus Phase 1) — electron-builder verlangt für Windows-Installer mindestens 256x256 in der `.ico`. Neu erstellt: Multi-Resolution-ICO (16/32/48/256px), verifiziert mit `System.Drawing.Icon`.
- **Getestet:** `npm run dist` erfolgreich durchgelaufen (erster Versuch schlug am Icon-Problem fehl, zweiter erfolgreich). Ergebnis: `electron/dist/Trinity Setup 0.1.0.exe`, 76MB, gültige PE-Datei mit korrekten Metadaten (ProductName "Trinity"). Gepackte `Trinity.exe` (`win-unpacked/`) startet ohne Absturz (Smoke-Test).
- **Wichtige Einschränkung:** Der Installer packt nur die Electron-GUI. Das Python-Backend läuft weiterhin separat (siehe README.md, Schritt 7) — eine vollständige Ein-Datei-Lösung (z.B. via PyInstaller fürs Backend) wäre ein groesseres Folgeprojekt, war nicht Teil dieser Aufgabe.
- `electron/dist/` ist bereits in `.gitignore` (Build-Output, nicht versioniert).

### Phase 4 — Ziele (vom Nutzer vorgegeben, 2026-08-28)
| # | Ziel | Status |
|---|---|---|
| 1 | Qwen 2.5 14B als zweites lokales Fallback-Modell verifizieren + in ModelRouter einbinden | ✅ Fertig — sogar zum primären Modell gemacht (schneller als DeepSeek-R1), siehe "Lokales LLM"-Abschnitt |
| 2 | Wöchentliches Kosten-Tracking: Freitags via Telegram lokal vs. API + Ersparnis | ✅ Fertig, siehe "Kosten-Tracking"-Abschnitt |
| 3 | README.md — Setup-Anleitung für einen zweiten PC | ✅ Fertig |
| 4 | electron-builder für Windows-Installer (.exe) konfigurieren | ✅ Fertig |

## Kosten-Tracking (Phase 4, Punkt 2)
- **`backend/services/token_log.py`** (neu): gemeinsames Nutzungs-Log fuer `LLMService` (Claude) und `LocalLLMService` (Ollama). Schema: `{timestamp, provider, model, input_tokens, output_tokens, cost_eur}`. Ollama liefert echte Token-Counts (`prompt_eval_count`/`eval_count`) mit — die werden jetzt mitgeloggt (cost_eur=0, aber die Volumen fliessen in den Ersparnis-Vergleich ein). Alte Log-Eintraege ohne `provider`-Feld (vor dieser Aenderung) werden rueckwirkend als `"claude"` behandelt — abwaertskompatibel, kein Datenverlust.
- **`backend/services/cost_report.py`** (neu, `CostReportService`): `build_report(since_days=7)` liest `logs/tokens.json`, summiert lokal vs. Claude (Anfragen, Tokens), berechnet die tatsaechlichen Claude-Kosten UND schaetzt, was die lokal beantworteten Anfragen bei Claude gekostet haetten (= Ersparnis). `format_message()` baut einen lesbaren deutschen Telegram-Text. Preise konfigurierbar in `config/settings.json` unter `cost_report.pricing_eur_per_million` (Default: Claude Sonnet Preisklasse, grobe EUR-Naeherung, keine exakte Abrechnung).
- **Scheduler:** `register_weekly_job()` registriert freitags 18:00 Uhr (konfigurierbar) via APScheduler in `main.py`. Ohne Telegram-Chat-ID wird der Report nur geloggt, nicht versendet (Regel 4: kein Absturz, sauberer Fallback) — sobald die Chat-ID da ist, geht der erste echte Report automatisch raus.
- Getestet: isolierter Modultest, echter `main.py`-Start (Job-Log bestaetigt "fri 18:00 Uhr registriert"), End-to-End ueber eine echte `TrinityCore`-Instanz inkl. Claude- und Ollama-Aufruf, die beide korrekt mit `provider`-Feld geloggt wurden.

### Aus früheren Phasen noch offen
- ElevenLabs-Plan upgraden (optional — TTS läuft bereits gut über Piper als kostenlose lokale Stufe, siehe unten)
- Telegram-Chat-ID (auf Nutzerwunsch zurückgestellt)
- Gmail credentials.json (auf Nutzerwunsch zurückgestellt)
- Qwen 2.5 14B Fallback-Modell fertig laden lassen (läuft, siehe "Lokales LLM")

## End-to-End-Test (2026-08-28)
> Vollstaendiger Systemtest angefordert vom Nutzer, ohne Telegram/Gmail (die bleiben zurueckgestellt).

| Bereich | Ergebnis | Notizen |
|---|---|---|
| Backend-Start | ✅ | Alle Services laden sauber, beide Scheduler-Jobs (Nightly Self-Optimize, Daily Briefing) registriert, Warmup laedt lokales Modell ins VRAM. |
| Chat-Intent | ✅ | Lokal beantwortet ("Paris ist die Hauptstadt von Frankreich."), 35.8s bei kaltem Modell (16h Pause seit letzter Nutzung). |
| Merk-dir-Intent | ✅ | Schneller Regex-Pfad ohne LLM-Call, 3.6s, Panel korrekt. |
| E-Mail-Intent (ohne Gmail) | ✅ | Sauberer Hinweis statt Absturz, Panel korrekt. |
| Briefing-Intent | ✅ | Lokal beantwortet, inkl. korrektem Rueckbezug auf vorher gemerkte Fakten (Kontext funktioniert). |
| Hintergrund-Threads | ✅ | Fakt-Extraktion und Session-Kompression liefen sichtbar im Hintergrund weiter (auch nach Verbindungsende), inkl. einer sauberen Selbstheilung: ein leerer lokaler Response eskalierte automatisch an Claude statt zu haengen. |
| Kontext-Budget | ✅ | `get_context()` lieferte ~430 Tokens (Ziel <1500). |
| Kosten-Tracking | ✅ | Von der gesamten Testreihe nur 1 echter neuer Claude-Call in `logs/tokens.json` (die eine Selbstheilungs-Eskalation) — Rest lief kostenlos lokal. |
| Fazit | Kein Crash, kein haengender Request, alle Architektur-Regeln (v.a. Regel 4: Fallback statt Absturz) eingehalten. Einzige Einschraenkung: Antwortzeiten 4-65s je nach Frage/Modell-Zustand, siehe "Lokales LLM". |

### Danach eigenstaendig abgearbeitet (vom Nutzer beauftragt)
1. **Whisper-VAD gegen Halluzinationen** ✅ — `faster-whisper`s eingebauter Silero-VAD-Filter aktiviert (`vad_filter=True`). Getestet: echte Sprache weiterhin korrekt erkannt; synthetische Stille UND leises Rauschen liefern jetzt zuverlaessig `""` statt potenzieller Halluzination. Strukturelle Loesung (Stille erreicht den Decoder gar nicht mehr), kein blosses Nachbessern.
2. **Electron-WebSocket-Reconnect** ✅ — Root Cause gefunden: Chromium drosselt Timer/Netzwerk in verstecken Fenstern, Trinitys HUD ist standardmaessig versteckt. Das legte sowohl den WebSocket als auch den eigenen 2s-Reconnect-Timer lahm (beobachtet: Trennung nach ~114s, danach 3+ Min kein Reconnect trotz Code-Timer). Fix: `backgroundThrottling:false` + zusaetzlicher Ping/Pong-Heartbeat (15s-Intervall, 5s-Timeout) als zweite Absicherung. Verifiziert: 4m32s+ durchgehend verbunden ohne einen einzigen Disconnect (vorher spaetestens nach ~114s).
3. **Qwen 2.5 14B verifizieren** ⬜ **Noch nicht möglich** — Download ist beim Session-Wechsel abgebrochen (Netzwerkfehler) und beim Neustart NICHT von den vorherigen 60% resumed, sondern bei 0% neu gestartet. Aktuell ~10% (894MB/9GB), ETA ~2h bei aktueller Rate. Läuft im Hintergrund weiter (`ollama pull qwen2.5:14b`) — DeepSeek-R1 bleibt bis dahin voll funktionsfähiges Hauptmodell, Qwen ist nur die zweite Sicherheitsstufe. Verifikation folgt in einer künftigen Session, sobald der Download durch ist.

## Lokales LLM (Ollama + DeepSeek-R1-Distill-Qwen-14B)
| Punkt | Status | Notizen |
|---|---|---|
| Ollama installiert | ✅ | Version 0.33.1, offizieller Windows-Installer (silent `/S`). Erster Versuch haengte sich unerklaerlich auf (0 CPU-Zeit ueber 40+ Min) — zweiter Versuch mit `/LOG=` lief in unter einer Minute durch. |
| DeepSeek-R1-Distill-Qwen-14B geladen | ✅ | 9.0 GB, per `ollama pull deepseek-r1:14b`. |
| Qwen 2.5 14B geladen + verifiziert | ✅ **Jetzt primaeres Modell** | Fertig geladen (9.0GB, nach Neustart des Downloads komplett durchgelaufen). Direkter Vergleich: Qwen antwortet warm in ~0.65s (kein `<think>`-Block, kein Reasoning-Overhead) gegenueber 5-15s bei DeepSeek-R1 fuer dieselbe einfache Frage — **Faktor 10-20x schneller**. Deshalb getauscht: `local_llm.model_default` = `qwen2.5:14b`, `model_fallback` = `deepseek-r1:14b` (staerkeres Reasoning, aber langsamer, springt bei Fehlern lokal ein bevor Claude eskaliert wird). Fallback-Kette explizit getestet (Qwen-Fehler erzwungen → DeepSeek-R1 antwortete lokal korrekt). |
| Latenz-Optimierungen | ✅ | (1) Fakt-Extraktion + Session-Kompression laufen jetzt in Hintergrund-Threads statt die Antwort zu blockieren (vorher bis zu 3 sequenzielle LLM-Calls pro Turn). (2) Warmup-Call beim Backend-Start laedt das Modell direkt ins VRAM. (3) `keep_alive=30m` verhindert Entladen nach 5 Min Pause. (4) Eskalation laeuft nur noch ueber Fehler/Timeout statt einer Selbsteinschaetzungs-Anweisung im Prompt (die liess DeepSeek-R1 selbst bei trivialen Fragen laenger nachdenken). Ergebnis: 1 statt bis zu 3 Aufrufe pro Turn, Timeout bei 40s (DeepSeek-R1 "denkt" prinzipbedingt 150-200+ Tokens pro Antwort). |
| Piper TTS (kostenlose lokale Stimme) | ✅ | Neue Stufe 2 im TTS-Fallback (ElevenLabs → **Piper** → pyttsx3 → still). Stimme `de_DE-thorsten-high` (114MB, `models/piper/`, nicht in Git). Getestet: erzeugt echte, hoerbare Audiodatei, Nutzer hat Hoerprobe erhalten. |
| GPU-Nutzung (ROCm) verifiziert | ✅ **100% GPU** | `ollama ps` zeigt `PROCESSOR: 100% GPU` — kein separates ROCm/HIP-SDK noetig, Ollama bringt die AMD-Unterstuetzung selbst mit. Warme Antwort in ~5.5s (14B-Modell). |
| LocalLLMService (`backend/services/local_llm_service.py`) | ✅ | Ollama-HTTP-Client. Bug gefunden+gefixt: DeepSeek-R1s interner `<think>`-Block verbrauchte bei kleinem `num_predict` das ganze Budget → leere Antwort. Fix: zusaetzliches Token-Budget (`THINKING_HEADROOM=300`) fuer die Denkphase reservieren. `"think": false` wird vom Modell-Template nicht zuverlaessig respektiert, daher nicht als alleinige Loesung genutzt. |
| ModelRouter (`backend/services/model_router.py`) | ✅ | Lokal-zuerst mit `ESCALATE`-Sentinel + automatischem Fallback auf Claude bei Fehlern. Getestet: einfacher Prompt → lokal beantwortet; komplexe Rust-Quicksort-Aufgabe → sauber an Claude eskaliert; Ollama absichtlich gestoppt → sauberer Fallback auf Claude ohne Absturz/Haenger (Regel 4). |
| Verdrahtung (main.py) | ✅ | Alle Agenten/Services (Orchestrator, EmailAgent, BriefingAgent, MemoryService-Kompression/Fakt-Extraktion, SelfOptimizeService) nutzen jetzt den Router statt direkt Claude. Regressionsgetestet: Chat, Fakt-Extraktion, Panel-Routing funktionieren unveraendert, jetzt aber lokal beantwortet — `logs/tokens.json` zeigt nur noch echte Claude-Eskalationen (Kosteneinsparung sichtbar). |
| config/settings.json | ✅ | `local_llm.enabled: true` gesetzt nach erfolgreicher Verifikation. |

### Entscheidung: llm_routing-Block nicht mehr genutzt
Der `llm_routing`-Block in `settings.json` (quick/default → gemini-flash, research/code/decision → claude-sonnet, classify → local) wurde nie implementiert — Gemini ist nicht Teil des CLAUDE.md-Stacks. Er ist jetzt durch die dynamische Eskalation im ModelRouter ersetzt (lokal-zuerst, Claude nur bei Bedarf), was besser zu "Claude nur fuer sehr Schweres" passt als eine starre Task-Typ-Tabelle. Der Block bleibt unveraendert im JSON stehen (keine Breaking-Change-Loeschung), wird aber nirgends mehr gelesen.

---

## Phase 1 — Fundament
| Service | Status | Notizen |
|---|---|---|
| venv + .gitignore + git init | ✅ Fertig | Python 3.11.9 venv, git-Repo lokal initialisiert, erster Commit erstellt. |
| Electron Shell + Tray + Win+J | ✅ Fertig | Frameless HUD-Fenster, Tray-Icon (electron/assets), Win+J global-shortcut per Screenshot-Test verifiziert. WebSocket-Verbindungsabbruch (Chromium-Timer-Drosselung bei verstecktem Fenster) am 2026-08-28 behoben — siehe "End-to-End-Test". |
| Python WebSocket Server | ✅ Fertig | `backend/main.py`, läuft auf ws://localhost:8765, Electron verbindet sich automatisch. |
| LLMService | ✅ Fertig | Claude antwortet (claude-sonnet-4-6), Token-Log in logs/tokens.json, Try/Except-Fallback getestet. |
| TTSService + Fallback | ✅ Fertig | 4-stufig: ElevenLabs (402, Free-Plan-Limit) → **Piper** (kostenlos, lokal, funktioniert) → pyttsx3 → still. Piper am 2026-08-28 ergänzt, siehe "Lokales LLM"-Abschnitt. |
| STTService (Whisper) | ✅ Fertig | faster-whisper "small" lokal, Testsatz 1:1 korrekt transkribiert. Silero-VAD-Filter gegen Stille-Halluzinationen am 2026-08-28 ergänzt und verifiziert. |
| Wake-Word (openWakeWord) | ✅ Fertig (mit Abweichung) | Kein "Hey Trinity"-Modell vortrainiert verfügbar → Interims-Wakeword "hey_jarvis" (in settings.json hinterlegt). Siehe "Entscheidungen & Abweichungen". |
| Waveform-Animation | ✅ Fertig | Canvas-Waveform, idle (gedämpftes Cyan) / listening (Cyan) / speaking (weiß) — per Screenshot verifiziert. |
| MemoryService + Obsidian Vault | ✅ Fertig | Vault unter C:\jarvis-vault angelegt (identity.md, Fakten/, Sessions/HEUTE.md), get_context() liefert ~150 Tokens (Ziel <1500). |
| SelfOptimizeService | ✅ Fertig | Interaktionen werden in logs/interactions.json geloggt, Nightly-Job 03:30 Uhr via APScheduler registriert (auto_apply bleibt aus). |
| End-to-End Voice Loop Test | ✅ Fertig | Win+J → Aufnahme → Transkription → Claude-Antwort → Sprachausgabe → Obsidian-Session gespeichert. Live per Screenshot + Logs verifiziert. |

## Phase 2 — Orchestrator + Panel
| Service | Status | Notizen |
|---|---|---|
| Orchestrator + Routing | ✅ Fertig | Keyword-basierte Intent-Klassifikation (chat/email/briefing/remember) — bewusst ohne LLM-Call fürs Routing selbst (Kostenkontrolle). Per WebSocket-Test für alle 4 Intents bestätigt. |
| Info-Panel Slide-In | ✅ Fertig | HUD-Fenster auf 400px Höhe erweitert, Panel fährt per CSS max-height/opacity rein/raus, zeigt Titel + Key/Value-Felder, schließt automatisch nach 12s oder bei neuem "listening"-State. Per Live-Vorschau verifiziert. |
| Telegram Bot | ⚠️ Teilweise | send_message/get_updates/listen() implementiert und getestet (Bot-Token gültig: @Tsbrujdndkejrhbot). Chat-ID noch unbekannt — du musst dem Bot einmal schreiben, dann wird sie automatisch erkannt und gespeichert. |
| Session-Komprimierung | ✅ Fertig | Nach 10 Nachrichten im Verlauf fasst LLMService die ältesten automatisch in eine "## Zusammenfassung" zusammen, die letzten 8 bleiben roh — getestet, funktioniert. |
| Fakt-Extraktion | ✅ Fertig | Nach jedem Chat-Turn prüft ein LLM-Call, ob neue dauerhafte Fakten erwähnt wurden, und speichert sie dedupliziert. Explizite "Merk dir..."-Formulierungen laufen zusätzlich über einen schnellen Regex-Pfad ohne LLM-Call. |

## Phase 3 — Gmail + Briefing
| Service | Status | Notizen |
|---|---|---|
| Gmail OAuth + MCP | ⚠️ Code fertig, wartet auf dich | `backend/services/gmail_service.py`: InstalledAppFlow-OAuth (readonly + compose-Scope, KEIN send-Scope — technisch unmöglich zu senden). Braucht `config/credentials.json` aus Google Cloud Console (OAuth-Client, Typ "Desktop-App"). Danach `python -m backend.services.gmail_service` einmal manuell ausführen und im sich öffnenden Browser den Google-Login bestätigen (das kann/darf ich nicht automatisieren). |
| E-Mail-Agent | ✅ Fertig | Liest bis zu 8 Inbox-Mails, lässt Claude kategorisieren (Wichtig/Antwort nötig/Newsletter/Sonstiges), legt für "Antwort nötig" automatisch Entwürfe an (`gmail.create_draft`, sendet nie). Übersicht erscheint im Panel. Ohne credentials.json meldet der Agent das sauber statt abzustürzen (getestet). |
| Daily Briefing Agent | ✅ Fertig | Kombiniert Obsidian-Kontext + E-Mail-Übersicht (falls Gmail verbunden) zu einem kurzen gesprochenen Briefing. Täglicher APScheduler-Job (Standard 07:00, aus settings.briefing.time) ruft `TrinityCore.run_daily_briefing()` auf, die gleichzeitig über TTS spricht, an Telegram sendet und das Panel befüllt. Job-Registrierung + manueller Trigger getestet. |
| Self-Optimize Telegram-Test | ⚠️ Teilweise | Nightly-Job lässt Claude die letzten Interaktionen analysieren und einen konkreten Verbesserungsvorschlag formulieren (getestet, funktioniert gut — siehe Beispiel unten), Genehmigen/Ablehnen aktualisiert `memory/optimize_queue.json` korrekt (End-to-End im Code getestet). `auto_apply_level1` bleibt immer False — Genehmigung markiert nur für manuelle Umsetzung in einer künftigen Session. Live-Test des echten Telegram-Button-Klicks fehlt noch (braucht Chat-ID). |

---

## Entscheidungen & Abweichungen
> Claude Code: Trage hier ein wenn du eine Architektur-Entscheidung triffst die vom Plan abweicht, und warum.

- **Wake-Word:** openWakeWord bietet kein vortrainiertes "Hey Trinity"-Modell. Nutze interimsweise "hey_jarvis" (bereits in config/settings.json als `wake_word.model` hinterlegt). Ein eigenes Modell kann später via `custom_model_path` nachtrainiert und eingehängt werden, ohne Code zu ändern (siehe backend/services/wake_word.py Docstring). Win+J bleibt der zuverlässige Alternativweg.
- **TTS-Audiowiedergabe:** ElevenLabs-Antwort wird als raw PCM (24kHz) angefragt und mit dem stdlib `wave`-Modul in eine temporäre WAV verpackt, dann per `winsound` abgespielt — keine zusätzliche Audio-Library nötig.
- **Obsidian-Anbindung:** MemoryService schreibt direkt als Markdown in den Vault-Ordner (identity.md, Fakten/trinity-fakten.md, Sessions/HEUTE.md) statt über einen separaten obsidian-mcp-Serverprozess — einfacher für den Python-Backend-Kontext, Vault bleibt aber ein normaler Obsidian-Vault-Ordner.
- **Session-Archivierung:** Wenn HEUTE.md von einem Vortag stammt, wird sie automatisch nach `Sessions/<Datum>.md` archiviert und eine neue HEUTE.md begonnen.
- **Intent-Routing ohne LLM-Call:** Der Orchestrator klassifiziert Intents (chat/email/briefing/remember) per Keyword-Regex statt per Claude-Aufruf — spart Kosten und Latenz fürs reine Routing. Nur die eigentliche Antwort (und die Fakt-Extraktion) geht durch LLMService.
- **EmailAgent/BriefingAgent als Stubs:** Beide sind bereits vom Orchestrator korrekt erreichbar (Phase-2-Anforderung), liefern aber noch keine echten Gmail-/Kalenderdaten — das ist explizit Phase 3. BriefingAgent nutzt aber schon den Obsidian-Kontext für eine sinnvolle Kurzantwort.
- **Telegram als zweiter Eingabekanal:** Nachrichten, die der Bot empfängt, laufen durch denselben Orchestrator wie Sprache/Text — aber ohne lokale TTS-Ausgabe (der Nutzer ist ggf. nicht am Rechner).
- **Gmail-Sicherheit doppelt abgesichert:** GmailService fordert nur `gmail.readonly` + `gmail.compose` an (kein `gmail.send`-Scope) — Senden ist damit technisch unmöglich, nicht nur eine Verhaltensregel. EmailAgent legt ausschließlich Entwürfe an; Versand bleibt manuell in Gmail.
- **optimize_queue.json Schema respektiert:** Die Datei lag schon mit `{"queue": [...], "version": "1.0"}` vor (aus dem ursprünglichen Scaffold) statt einer bloßen Liste — SelfOptimizeService liest/schreibt jetzt über `_load_queue()`/`_save_queue()` in diesem Schema statt es zu überschreiben.
- **Self-Optimize ohne Auto-Apply:** Auch eine "genehmigte" Vorschlag-Aktion ändert nie automatisch Code — sie markiert den Vorschlag nur als `approved` für eine manuelle Umsetzung in einer künftigen Claude-Code-Session (config.self_optimize.auto_apply_level1 bleibt immer False).
- **Fakt-Extraktion & Session-Kompression asynchron:** Beide liefen urspruenglich synchron im Antwort-Pfad — bei DeepSeek-R1 (Reasoning-Modell) bedeutete das bis zu 3 sequenzielle LLM-Calls pro Turn. Jetzt laufen beide in Hintergrund-Threads (mit `threading.Lock` in MemoryService gegen Race Conditions bei der Session-Datei); Panel-Updates fuer neu gefundene Fakten kommen per Callback nach, statt die Antwort zu blockieren.
- **Eskalation ohne Selbsteinschaetzung:** Der ModelRouter liess das lokale Modell urspruenglich selbst einschaetzen, ob eine Aufgabe zu schwer ist (`ESCALATE`-Sentinel im Prompt). Getestet: genau diese Meta-Anweisung liess DeepSeek-R1 bei JEDER Anfrage laenger nachdenken. Jetzt eskaliert der Router nur noch bei Fehlern/Timeout — das Timeout (40s) wirkt als impliziter Schwierigkeitsgrad-Trigger.
- **Lokale Nutzung wird trotz Kostenlosigkeit geloggt:** `token_log.py` schreibt auch Ollama-Calls in `logs/tokens.json` (cost_eur=0). Grund: ohne diese Volumen-Daten koennte der woechentliche Kosten-Report keine Ersparnis berechnen — "lokal vs. Claude" braucht beide Seiten im selben Log.
- **Qwen 2.5 statt DeepSeek-R1 als primaeres lokales Modell — bewusster Trade-off:** Qwen ist massiv schneller (kein Reasoning-Overhead), hat aber dadurch auch keinen "laengeres Nachdenken = vermutlich schwer"-Nebeneffekt mehr, der bei DeepSeek-R1 als primaerem Modell teilweise zufaellig zur Claude-Eskalation bei harten Fragen fuehrte (via Timeout). Mit Qwen als Standard beantwortet das lokale Modell JEDE Frage schnell, auch schwierige — ob die Qualitaet dabei ausreicht, wird nicht mehr indirekt ueber die Denkzeit erkannt. Eskalation bleibt weiterhin rein fehler-/timeout-basiert (siehe vorherige Entscheidung). Entschieden zugunsten von Geschwindigkeit, da das die wiederholt geaeusserte Nutzer-Prioritaet war; DeepSeek-R1 bleibt als lokaler Fallback erhalten und kann bei Bedarf leicht wieder zum Standard gemacht werden (`local_llm.model_default` in settings.json).

## Bekannte Probleme
> Claude Code: Trage hier offene Bugs oder Probleme ein die noch gelöst werden müssen.

- **ElevenLabs HTTP 402:** Der hinterlegte API-Key ist ein Free-Plan-Key; Library-Voices sind über die API nur mit bezahltem Plan nutzbar. TTS läuft komplett über Piper (kostenlose lokale Stufe, klingt deutlich besser als pyttsx3) — kein akuter Handlungsbedarf mehr, ElevenLabs-Upgrade bleibt rein optional. ✅ Umgangen (2026-08-28)
- ~~Whisper-Halluzination bei Stille~~ ✅ **Behoben (2026-08-28):** Silero-VAD-Filter aktiviert, siehe "End-to-End-Test"-Abschnitt.
- ~~Electron WebSocket kurz getrennt nach Start~~ ✅ **Behoben (2026-08-28):** Root Cause (Chromium-Timer-Drosselung) gefunden und gefixt, siehe "End-to-End-Test"-Abschnitt.
- **Qwen 2.5 14B Download startete nach Session-Wechsel bei 0% statt bei den vorherigen 60% neu** — noch offen, siehe "End-to-End-Test"-Abschnitt Punkt 3. Kein funktionales Problem (DeepSeek-R1 laeuft unabhaengig davon), nur der zweite lokale Fallback fehlt noch.

## API-Keys Status
| Key | Vorhanden | Getestet |
|---|---|---|
| Anthropic API | ✅ | ✅ Funktioniert |
| ElevenLabs API + Voice ID | ✅ | ⚠️ HTTP 402 (Free-Plan-Limit, siehe oben) |
| Porcupine Access Key | ⬜ | — (nicht genutzt, stattdessen openWakeWord) |
| Telegram Bot Token + Chat ID | ⚠️ Nur Token | ✅ Token getestet (getMe OK) — ⬜ Chat-ID: schreib deinem Bot einmal in Telegram, dann wird sie automatisch erkannt |
| Gmail OAuth credentials.json | ⬜ Fehlt noch | ⬜ Code fertig, wartet auf credentials.json + deine OAuth-Bestätigung im Browser |
| Obsidian MCP konfiguriert | ✅ (direkter Dateizugriff) | ✅ Vault unter C:\jarvis-vault angelegt und beschrieben |
