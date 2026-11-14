# Beta-Szenarien — Werkzeuge

Werkzeuge, um Trinity echt zu testen (echte Modelle, echte Oberfläche), ohne die echten Daten anzufassen. Entstanden aus den Beta-Tests (2026-09-21/22) und den Live-Tests der Langzeit-Ziele (2026-09-26); vorher lagen sie nur im Sitzungs-Scratchpad und gingen verloren. Aufruf immer mit dem Projekt-Python: `venv\Scripts\python.exe`.

| Werkzeug | Wofür |
|---|---|
| `snapshot.py` | Prüfsummen von `logs/`, `memory/`, `config/`, `.selfdev/` und dem Vault vorher/nachher — Beweis, dass ein Test nichts Echtes verändert hat |
| `sandbox.py` | echtes Backend + echte Oberfläche gegen eine Kopie von Einstellungen und Vault; biegt **jeden** Schreibpfad um |
| `cdp_check.py` | Oberflächen-Check im echten Electron: verbunden, alle Panels, optional eine Chat-Antwort, keine Konsolenfehler; `--attach DATEI` prüft Dateien im Chat (📎-Knopf, Drag & Drop, Strg+V, Antwort, „im Gespräch“-Chip mit ✕) |
| `virtual_mic/sounddevice.py` | virtuelles Mikrofon mit einstellbarem Pegel (oder „kein Mikrofon“); spielt mit `wav:<pfad>#<nr>` einen gesprochenen Satz ein |
| `voice_loop_check.py` | Voice Loop Ende-zu-Ende ohne Mikrofon: N gesprochene Sätze (Windows-Stimme) → echtes Whisper + LLM im Sandkasten, prüft Transkript, Antwort und dass Trinity danach wieder zuhört |
| `stimme_check.py` | Stimme und Wake-Word ohne Mikrofon: kokoro (Englisch) und die Windows-Stimme (Deutsch) sprechen feste Sätze, der echte STTService schreibt sie wieder auf (Wortfehlerrate, erkannte Sprache); das openWakeWord-Modell bekommt „Hey Jarvis“ von drei Stimmen und Gegenproben („Hey Trinity“) — Treffer und Fehlalarme gegen die Schwelle |
| `fresh_copy.py` | Frisch-Installation wie beim Tester: `git clone` des committeten Stands + echtes `install.bat`, danach aufräumen |
| `scan_files.py` | vor dem Commit: Steuerzeichen, gemischte Zeilenenden, kaputte `.bat` |
| `xtts_notice_check.py` | echtes XTTS (Prozessor, `reference.wav`) im Sandkasten, stumm: kommt die Meldung „Sprachausgabe dauert länger“ rechtzeitig, und wie lange dauert ein Satz kalt/warm |
| `close_app_check.py` | „Schließe <App>“ echt: eine kleine HTA-Anwendung ohne und mit „Speichern?“-Rückfrage — Trinity muss „geschlossen“ bzw. ehrlich „noch offen“ melden |
| `codegen_benchmark.py` | Trefferquote der Selbstentwicklung: 6 feste Code-Aufgaben (Funktion, Methode ändern/ergänzen, Dict-Eintrag, neuer Intent, große Datei) gegen das echte qwen2.5-coder:14b, geprüft wird das Verhalten des geänderten Codes; `--impl` misst eine andere Fassung. Braucht ~8 GB freien Arbeitsspeicher |
| `rag_eval.py` | Trefferqualität der Codebase-Suche an festen deutschen Selbstfragen (+ fremde Code-Aufgaben, bei denen gar kein Kontext richtig ist): Rang der richtigen Datei und was im Prompt landen würde. Eigener Index-Ordner (`--index`), nie der echte; `--rerank` mit dem echten lokalen Modell; Sets `tune`/`check`/`final` getrennt halten, sonst stellt man nur auf die Messfragen ein |
| `crash_loop_check.py` | Supervisor echt: kaputter „Deploy“ → automatischer `git revert`; mit `alarm --telegram` eine echte Telegram-Nachricht bei Crash-Schleife (Wegwerf-Kopie) |
| `linie_s/` | **Linie-S-Benchmark** (Zieldatei): `runner.py --candidate A` misst S1 (24 Code-Aufgaben in 6 Stufen, bewertet ohne Modell-Richter: Patch, `compile`, verstecktes Verhaltensskript, Wirkungsprüfung, Rauchtest, Testsuite) und S2 (40 Fragen über den echten WebSocket, Wahrheitsliste gegen erfundene Angaben, Hilfsrichter, Zeit bis zum ersten Token). `validate_tasks.py` prüft die Aufgaben selbst, `leak_test.py` die Datenschleuse. `long_session.py` (2026-10-27) führt EINE lange Unterhaltung ohne Zurücksetzen (`long_session.json`, ~88 Züge samt Dateien im Chat) mit Monitoring (RAM, CPU, Ollama, Latenz je Weg, Kompression, Budget-Kürzungen) gegen eine Vault-Kopie; volles Protokoll nur im Privatordner. Versteckte Prüfskripte und die 8 finalen Aufgaben liegen in `%USERPROFILE%\trinity-benchmark-private\`, nie im Repo; der Ordner ist für die Selbstentwicklung gesperrt |
| `linie_s/faehigkeiten.json` | Fähigkeiten-Lauf (2026-10-28): jeder Intent einmal über den echten WebSocket — `long_session.py --plan …faehigkeiten.json --repo-out results/<datum>_faehigkeiten`; Block J (`--only H,J`) wartet auf Lernen, gründliches Nachdenken und Ziel-Vorschläge. Windows-Aktionen nur aufgezeichnet, die Bildanalyse sieht ein Testbild statt des Desktops |

## Typischer Ablauf (Oberfläche live prüfen)

```bat
venv\Scripts\python.exe tools\beta_scenarios\snapshot.py save %TEMP%\vorher.json
venv\Scripts\python.exe tools\beta_scenarios\sandbox.py prepare --box %TEMP%\trinity-box --model qwen2.5:0.5b
start "" venv\Scripts\python.exe tools\beta_scenarios\sandbox.py run --box %TEMP%\trinity-box
venv\Scripts\python.exe tools\beta_scenarios\sandbox.py electron --box %TEMP%\trinity-box
venv\Scripts\python.exe tools\beta_scenarios\cdp_check.py --chat "Hallo Trinity" --shots %TEMP%\shots
venv\Scripts\python.exe tools\beta_scenarios\sandbox.py stop
venv\Scripts\python.exe tools\beta_scenarios\snapshot.py compare %TEMP%\vorher.json
```

Eigene Probe-Skripte (ohne Oberfläche) gehen mit `enter_sandbox(box)` aus `sandbox.py` — vor dem ersten Import eines Dienstes aufrufen.

## Lehren (jede hat einmal einen Lauf gekostet oder Daten gefährdet)

- **RAM:** ein geladenes 14B-Modell belegt ~10 GB System-RAM. Für Oberflächen-Tests `--model qwen2.5:7b` (0.5b ist seit 21.10. nicht mehr installiert), nach Läufen mit 14B `ollama stop <modell>`.
- **Hintergrund-Threads** (Goal Engine, Fugu) schreiben nach dem Ende eines Tests weiter — deshalb biegt `sandbox.py` Pfade für den ganzen Prozess um und `snapshot.py compare` kommt immer ans Ende.
- **Ollama über `localhost`** kostet auf diesem PC 2 s pro Verbindung (IPv6 zuerst) — in Skripten `127.0.0.1`.
- **Wikipedia** drosselt Serien schneller Anfragen (HTTP 429 für eine Minute).
- **Panels blenden ein:** erst nach ~2 s fotografieren. Direkt nach einem Chat-Turn beantwortet das Backend Panel-Anfragen verspätet.
- **Frisch-Kopie:** `.\install.bat` braucht den Punkt-Backslash (`NoDefaultCurrentDirectoryInExePath=1`); ein angelegter `C:\trinity-vault` erst prüfen (`fresh_copy.py cleanup` sagt, ob nur die Vorlage drin ist), dann von Hand löschen.
- **Zeilenenden:** die meisten Projektdateien sind CRLF; Skripte, die Dateien umschreiben, auf Bytes arbeiten lassen und danach `scan_files.py` laufen lassen.
