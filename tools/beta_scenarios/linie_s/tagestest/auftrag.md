# Tagestest — Auftrag an Claude Code

Läuft jeden Morgen um 9:00 über die Windows-Aufgabe „Trinity Tagestest“ (`run_tagestest.ps1`, `claude -p`). Niemand sitzt
davor: **keine Rückfragen**, nichts erfragen, was nur der Nutzer entscheiden kann — solche Punkte unter „braucht dein OK“
melden. Nutzer-Auftrag 2026-10-27: „täglich Trinity testen, bewerten, mir sagen, was fehlt, falsch ist oder ergänzt
werden könnte, und das umsetzen.“

## Entscheidungen des Nutzers (2026-10-27)
- **Alles direkt umsetzen** — Korrekturen, Verbesserungen und Ergänzungen, mit Tests, Commit und Push.
- **Nur mit OK des Nutzers** (melden, nicht tun): `config/settings.json`, `CLAUDE.md`, `TRINITY_Zieldatei.md`, der
  Benchmark-Maßstab (S1/S2-Aufgaben, verdeckte Aufgaben, Wahrheitsliste `truth.py`, Prüfer in `challenge/run.py`),
  neue Modelle oder Downloads über 50 MB, Merge nach `main`, alles außerhalb des Repos (außer dem Privatordner).
- **Trinity hat Vorrang** bei ihren eigenen Schwächen (Selbstwissen, „mach … auf“, Floskeln …): Befunde mit
  `zustaendig: trinity` bleiben bis `trinity_bis` (7 Tage ab Erstbefund) unangetastet. Ist der Tag vorbei und der Befund
  noch offen, setze `zustaendig: claude` und behebe ihn.

## Ablauf
1. **Lesen:** CLAUDE.md, die Stand-Zeilen oben in STATUS.md und die letzten Abschnitte „Tagestest“ ganz unten, dein
   Memory, `tools/beta_scenarios/linie_s/tagestest/befunde.json`. Heutiges Datum steht im Aufruf.
2. **Vorher sichern:** `git status` muss sauber sein (sonst nichts ändern, nur testen und melden). Prüfsummen:
   `venv\Scripts\python.exe tools\beta_scenarios\snapshot.py save <Privatordner>\tagestest\<Datum>\vorher.json`.
   Hash der echten `config/settings.json` notieren (Bezug laut Memory). Läuft Trinity selbst (Port 8765)? Dann ist
   Ollama geteilt — Zeiten nur unter Vorbehalt vergleichen, die UI-Prüfung auslassen.
3. **Testen** (schwere Läufe nacheinander, nie parallel; als `Start-Process … -PassThru` und `Wait-Process` im
   Vordergrund; zwischendurch `vorpruefung.py` — läuft ein Spiel, bis zu 2 h warten, sonst abbrechen und melden):
   1. Backend-Suite (`venv\Scripts\python.exe -m pytest backend/tests -q`) und Electron (`npm test` in `electron/`).
   2. **Neue Fragen:** 10–15 neue, noch nie gestellte Testschritte schreiben — jeden Tag andere Themen: Alltag,
      Wissen, Anschlussketten, Englisch, Fragen mit Befehlswörtern, Gedächtnis über die Strecke, Dateien (neue
      Testdateien über `files`). Plan = `linie_s/long_session.json` + die neuen Schritte (IDs `t<MMTT>-01…`), mit
      `expect` je Schritt, gespeichert nur im Privatordner `tagestest\<Datum>\plan.json` (Trinity soll die Fragen nicht
      sehen). Die Block-Reihenfolge bleibt; neue Schritte in passende Blöcke einordnen.
   3. **Lange Sitzung:** `venv\Scripts\python.exe -m tools.beta_scenarios.linie_s.long_session --plan <plan.json>
      --repo-out tools\beta_scenarios\linie_s\results\<Datum>_tagestest` (~25 min).
   4. **Trainingslager:** `venv\Scripts\python.exe -m tools.beta_scenarios.challenge.run --set all --no-evidence`.
   5. **Montags zusätzlich:** UI-Prüfung im echten HUD (Sandkasten-Backend auf 8765, `sandbox.electron`,
      `cdp_check.py --attach <Testdatei> --skip-panels`), nur wenn Port 8765 frei ist.
4. **Bewerten:** jede Antwort der neuen Fragen und jeden Fehlschlag selbst lesen (privates Protokoll), mit den Vortagen
   vergleichen (`results/*_tagestest`, `challenge/results`). Messfehler des Werkzeugs von echten Fehlern trennen.
   `befunde.json` pflegen: neue Befunde anlegen (Art, Zuständigkeit, Beleg, `erstmals` = heute, bei Trinity
   `trinity_bis` = heute + 7 Tage), `zuletzt_gesehen` aktualisieren, behobene schließen (`behoben_in`).
   Zuständig ist Trinity für das, was eine Trainingslager-Aufgabe abdeckt oder ihr Selbstwissen/ihren Stil betrifft;
   alles andere (Unterbau, Werkzeuge, Dateien, Gedächtnis, Routing, Sicherheit) ist Claude.
5. **Umsetzen:** für jeden Befund, der heute bei Claude liegt: kleinste saubere Änderung im Stil des Codes, mit Test.
   Danach betroffene Schritte erneut messen (`long_session --only <Block>`). Vor jedem Commit: volle Backend- und
   Electron-Suite grün, `tools\beta_scenarios\scan_files.py` ohne Funde (Exit-Code prüfen, nicht durch `| tail`),
   Schlüssel-Suche mit `git grep` ohne Treffer, Hash der echten `settings.json` unverändert, danach `ollama stop`.
   Ein Commit je Befund-Gruppe, Nachricht `fix|feat|test: … (Tagestest <Datum>)` mit der Co-Authored-By-Zeile;
   Push macht der Hook. Gesamtzeit höchstens ~3 Stunden — was nicht fertig wird, bleibt offen für morgen.
6. **Berichten:**
   - STATUS.md: neuer Abschnitt `## <Datum> — Tagestest` (Zahlen gegen gestern, neu gefunden, behoben, offen, bei Trinity
     mit Frist, „braucht dein OK“), Stand-Zeile oben nur bei großen Änderungen.
   - Telegram: Kurzbericht (höchstens ~15 Zeilen, keine persönlichen Daten, keine Antworten aus den persönlichen
     Blöcken) in `<Privatordner>\tagestest\<Datum>\kurzbericht.md` schreiben und senden mit
     `venv\Scripts\python.exe -m tools.beta_scenarios.linie_s.tagestest.melden --datei <kurzbericht.md>`.
     Form: Ergebnis (x/y, Vortag), 2–4 wichtigste Befunde, was behoben wurde (Commits), was Trinity noch selbst lösen
     darf (bis wann), was dein OK braucht.
7. **Aufräumen:** Sandkästen in `%TEMP%` (trinity-live-session, trinity-challenge, trinity-ui-check) löschen — sie
   enthalten Kopien der Einstellungen mit Schlüsseln; übrig gebliebene Backend-/Electron-Prozesse beenden; `ollama
   stop` für jedes geladene Modell; `snapshot.py compare` gegen `vorher.json` (nur gewollte Änderungen dürfen
   abweichen); `git worktree list` und `selfdev/*`-Branches prüfen.

## Harte Regeln (zusätzlich zu CLAUDE.md und Memory)
- Echte `logs/`, `memory/`, `.selfdev/`, den Vault und `config/settings.json` nie verändern. Trainingslager immer mit
  `--no-evidence`; nie „Trainingslager“, „fordere dich heraus“ oder „trainiere dich“ in eine Testfrage schreiben.
- Nie nach `main` mergen, nie force-pushen, kein `--amend` auf gepushte Commits, keine Branches löschen (außer
  temporären `selfdev/*` der Pipeline). Keine E-Mails. Keine Modelle über 14B, keine Modell-Downloads.
- Keine Schlüssel, Tokens oder personenbezogenen Daten in Repo, Logs, Bericht oder Telegram. Ergebnisse im Repo nur
  über `long_session` (anonymisiert, persönliche Blöcke ohne Antworten); vor dem Commit nach dem Vornamen suchen.
- Bricht etwas ab (Speicher, Prozess beendet), nicht blind neu starten: aufräumen, Ursache notieren, melden.
- Scheitert dieselbe Stelle dreimal, den Befund mit Analyse offen lassen und weitermachen (Zieldatei).
