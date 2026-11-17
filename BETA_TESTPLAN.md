# Trinity — Beta-Testplan

> Stand 2026-11-17. Alle erwarteten Texte sind gegen den Code geprüft. Am 09.11. in einer frischen Installation probegelaufen: Fälle 1, 2 (ohne Ton), 3 Teil B (Prüffunktion direkt), 4, 5 Teil A, 7 (Text), 8, 9 (Seite und Erreichbarkeit), 10, 11 (nur ohne optionale Pakete) und 12 (Probelauf). Nicht probegelaufen: 6 (Mikrofon abschalten), 13 (Portable, Rauchtest am 07.11.). Seit 17.11. beschreiben Fall 1 und Fall 12 zwei Wege: **A mit der Setup-Datei** (so installieren Kunden) und **B mit `install.bat`** (Entwickler-Weg).

Danke, dass du Trinity testest! Dieser Plan führt dich durch **14 Fälle** (11, 13 und 14 sind optional). Jeder Fall sagt dir, **was du tust**, **was du sehen und hören solltest** und **wann er als bestanden gilt**. Rechne mit ca. 90–120 Minuten. Du musst nichts programmieren und keine Datei von Hand bearbeiten.

Es geht nicht darum, dass alles klappt, sondern dass wir erfahren, **wo es hakt**. Wenn etwas anders aussieht als beschrieben: Screenshot machen und uns schicken (siehe unten).

---

## Vorbereitung

| Was | Warum |
|---|---|
| Windows 10 oder 11, ca. 20 GB freier Speicherplatz | Trinity (ca. 1 GB, mit optionalen Paketen ca. 3 GB), zwei KI-Modelle (zusammen ca. 10 GB), Spracherkennung (ca. 1,5 GB) |
| 16 GB Arbeitsspeicher empfohlen | Ist wenig frei, meldet Trinity „Wenig freier Arbeitsspeicher“. Das ist der eingebaute Schutz, kein Fehler; bitte trotzdem notieren |
| Eine Grafikkarte mit mindestens 6 GB Speicher (empfohlen, nicht Pflicht) | Ohne passende Grafikkarte laufen die lokalen Modelle langsam; das Setup sagt dir das und empfiehlt etwas anderes |
| **Weg A:** die Setup-Datei `Trinity-Setup-<Datum>.exe` (ca. 2,4 GB, z. B. auf einem USB-Stick) | sie bringt Python und die Oberfläche selbst mit; Ollama installiert der Einrichtungsassistent auf Knopfdruck |
| **Nur Weg B:** [Python 3.11 oder neuer](https://www.python.org/downloads/), beim Installieren **„Add python.exe to PATH“** anhaken | `install.bat` richtet damit Trinity ein |
| **Nur Weg B:** [Node.js](https://nodejs.org/) (LTS) | für die Oberfläche |
| **Nur Weg B:** [Ollama](https://ollama.com/download), installiert und gestartet (Lama-Symbol im Infobereich) | die lokalen KI-Modelle. Die Modelle selbst lädst du im Setup per Knopf |
| Ein Mikrofon (optional, siehe Fall 6) | zum Sprechen mit Trinity |
| **Nur Weg B:** ein **frisch entpackter Ordner**, z. B. `C:\Trinity Test` (mit Leerzeichen, das ist Absicht) | wir testen die Installation von null |
| Internet beim ersten Start | Trinity lädt einmalig die Spracherkennung (ca. 1,5 GB) und, wenn du sie wählst, die KI-Modelle |

**Wichtig:** Teste auf einem PC, auf dem **keine andere Trinity-Installation** unter deinem Windows-Benutzer liegt. Alle Installationen eines Benutzers teilen sich die geschützten Schlüssel; eine Testinstallation würde die der anderen überschreiben.

**Notiere dir vorab:** Windows-Version, Arbeitsspeicher, Grafikkarte, ob du Schlüssel für Groq, Gemini oder OpenRouter hast (freiwillig).

## Was du uns schickst

- Die ausgefüllte Tabelle unten (✔ bestanden / ✘ nicht bestanden + ein Satz).
- Bei ✘: einen **Screenshot** und das **Diagnose-Paket**: Doppelklick auf `diagnose.bat` im Trinity-Ordner (oder im Trinity-Fenster links „Settings“ → „Diagnose-Paket erstellen“). Es entsteht eine ZIP-Datei unter `outputs\diagnose\`. Sie enthält Logs und Versionen, aber **keine Schlüssel, keinen Gesprächsverlauf und nichts aus deinem Gedächtnis-Ordner**.
- **Schicke niemals** `config\settings.json`, `logs\interactions.json` (dein Gesprächsverlauf) oder Dateien aus dem Gedächtnis-Ordner.

## Übersicht

| # | Fall | Ergebnis | Notiz |
|---|---|---|---|
| 1 | Frische Installation | ☐ | |
| 2 | Einrichtungsassistent und Begrüßung | ☐ | |
| 3 | Falscher Schlüssel | ☐ | |
| 4 | Ollama nicht erreichbar | ☐ | |
| 5 | Backend-Absturz | ☐ | |
| 6 | Kein Mikrofon | ☐ | |
| 7 | Erste Unterhaltung | ☐ | |
| 8 | Builder (Alt+B) | ☐ | |
| 9 | Dashboard (localhost:8090) | ☐ | |
| 10 | Einstellungen ohne Datei | ☐ | |
| 11 | Trinity kennt sich selbst (optional) | ☐ | |
| 12 | Deinstallation | ☐ | |
| 13 | Portable vom USB-Stick (optional) | ☐ | |
| 14 | Wallet im Testnetz (optional) | ☐ | |

> **Gute Reihenfolge:** 1 → 2 → 7 (damit Trinity einmal richtig läuft), dann 8, 9, 10 und 11, danach die Störungs-Fälle 3, 4, 5, 6 und zum Schluss 12.

> **Starten:** Weg A über Startmenü oder Desktop → **„Trinity“**; Weg B mit `start-trinity.bat`. Wo unten `start-trinity.bat` steht, startest du bei Weg A über das Startmenü.

> **Zwei Fenster, nicht verwechseln (Weg B):** Beim Start öffnen sich das schwarze Fenster **„Trinity Backend“** (läuft im Hintergrund, bitte offen lassen; dort stehen Meldungen) und das eigentliche **Trinity-Fenster**. Bei Weg A läuft das Backend unsichtbar; seine Meldungen stehen in `logs\backend_console.log` im Programmordner (`%LOCALAPPDATA%\Programs\Trinity`). Das Trinity-Fenster ist dunkel mit blau-lila Akzenten: links die Bereiche, in der Mitte eine feine Linien-Struktur und das Gespräch, rechts die Inbox, unten die Eingabe.

---

## Fall 1 — Frische Installation

**Ziel:** Von einem leeren Ordner zu einem startbereiten Trinity, ohne Vorkenntnisse.

### Weg A — mit der Setup-Datei

**Schritte**
1. **Doppelklick auf `Trinity-Setup-<Datum>.exe`.** Zeigt Windows „Der Computer wurde durch Windows geschützt“, klicke auf **„Weitere Informationen“ → „Trotzdem ausführen“** (die Datei ist noch nicht signiert).
2. Klicke dich mit **„Weiter“** durch. Den vorgeschlagenen Ordner lässt du. Bei den Aufgaben lässt du die Häkchen, wie sie sind; die optionalen Pakete (englische kokoro-Stimme, Video-Analyse) bleiben aus.
3. Auf der letzten Seite bleibt **„Trinity jetzt starten“** angehakt → **„Fertigstellen“**.

**Das solltest du sehen**
- **Keine** Frage nach Administrator-Rechten.
- Auf der ersten Seite: „Dieses Programm installiert Trinity, deinen persönlichen KI-Assistenten, auf deinem Computer.“ und den Hinweis, dass der Einrichtungsassistent Ollama nach dem ersten Start auf Knopfdruck installiert. (Erst in Setup-Dateien, die nach dem 17.11. gebaut sind; die vom 17.11. beginnt direkt mit dem Ordner oder den Aufgaben.)
- Bei den Aufgaben „Symbol auf dem Desktop anlegen“, „Befehl „trinity“ in jedem Terminal …“ und die zwei optionalen Pakete (ohne Häkchen).
- Nach „Fertigstellen“: der Einrichtungsassistent (Fall 2). Fehlt Ollama, zeigt er in Schritt 2 „Ollama fehlt …“ mit dem Knopf **„Ollama installieren (ca. 1,7 GB)“**. Klicke ihn und folge dem Ollama-Installer.
- Im Startmenü und auf dem Desktop ein Eintrag „Trinity“.

**Bestanden, wenn** das Setup ohne Fehlermeldung durchläuft und der Einrichtungsassistent öffnet, ohne dass du Python, Node.js oder Ollama vorher selbst installiert hast.

### Weg B — mit `install.bat`

**Schritte**
1. Entpacke Trinity in einen neuen Ordner (z. B. `C:\Trinity Test`).
2. **Doppelklick auf `install.bat`.**
3. Warte. Kurz vor Schluss fragt das Fenster nach den **optionalen Paketen** (ca. 2 GB): englische Stimme, natürlichere Stimme (XTTS), Bilder erzeugen und „Trinity kennt ihren eigenen Code“ (Fall 11). Beantworte die Frage mit **J**, wenn du Fall 11 testen willst, sonst mit **N**. Je nach Internet dauert alles **5–20 Minuten**.
4. Danach **Doppelklick auf `start-trinity.bat`.**
5. *(Optional)* Führe `install.bat` ein zweites Mal aus.

**Das solltest du sehen**
- Ein Fenster „TRINITY - Installation“ mit den Schritten `[1/4] Suche Python …`, `[2/4] Suche Node.js …`, `[3/4] Suche Ollama …`, `[4/4] Richte Trinity ein …` und jeweils einer Zeile, was gefunden wurde.
- Die Frage „Jetzt mitinstallieren [J,N]?“; ohne Antwort geht es nach 30 Sekunden mit N weiter.
- Am Ende: **„Installation abgeschlossen. Starte Trinity mit start-trinity.bat“**.
- Nach `start-trinity.bat`: zwei neue Fenster (Backend und Trinity). Kurz danach öffnet sich der Einrichtungsassistent (Fall 2).
- Beim zweiten `install.bat`-Lauf: „schon vorhanden“ und **keine** erneute lange Installation.

**Bestanden, wenn** kein `[FEHLER]` erscheint und nach `start-trinity.bat` der Einrichtungsassistent öffnet, ohne dass du etwas in der Eingabeaufforderung tippen musstest.

**Wenn nicht:** den `[FEHLER]`-Text abfotografieren. Steht dort „Python … wurde nicht gefunden“, wurde beim Installieren von Python vermutlich „Add python.exe to PATH“ nicht angehakt.

---

## Fall 2 — Einrichtungsassistent und Begrüßung

**Ziel:** Die Ersteinrichtung ist verständlich, und Trinity begrüßt dich **genau einmal**.

**Schritte** (der Assistent „TRINITY · EINRICHTUNG“ öffnet sich beim allerersten Start von selbst; oben steht „Schritt 1 von 7“)
1. **Schritt 1 „Willkommen bei Trinity“:** Lies die kurzen Abschnitte. Klicke **„Weiter“ ohne** Häkchen — es muss ein Hinweis erscheinen und der Schritt bleiben. Klicke **„Datenschutzhinweis öffnen“** (die Datei `DATENSCHUTZ.md` öffnet sich), setze dann das Häkchen **„Ich bin mindestens 18 Jahre alt.“** → „Weiter“.
2. **Schritt 2 „Hardware & Betriebsmodell“:** Lies, was Trinity über deinen PC sagt. Fehlt bei einem empfohlenen Modell „installiert“, klicke auf **„… GB herunterladen“** und warte. Lass das Betriebsmodell auf **„Lokal (Standard)“** und klicke „Weiter“.
3. **Schritt 3 „Wie soll Trinity mit dir reden?“:** Wähle **„Sie“**, **„Sachlich“**, **„Kurz“**, **„Humor aus“** und trage bei „Dein Name“ einen Vornamen ein → „Weiter“.
4. **Schritt 4 „Aussehen“:** Klicke auf **„Graphit Salbei“** — das Fenster färbt sich sofort grünlich. Klicke wieder auf **„Titanium Copper“** → „Weiter“.
5. **Schritt 5 „Mikrofon“:** Wähle dein Mikrofon (im Zweifel „Standard-Mikrofon (Windows)“). Klicke **„Mikrofon testen“** und sag einen Satz, z. B. „Heute ist ein schöner Tag.“ → „Weiter“.
6. **Schritt 6 „Sprachausgabe“:** „Natürliche Stimme (Piper, Standard)“ lassen, Stimme „Kerstin (weiblich)“. Klicke **„Probe sprechen“**. Wähle „Thorsten (männlich)“ → **„Stimme laden“** (ca. 67 MB) → „Probe sprechen“. Wähle dann „Windows-Stimme“, **Tempo „Schnell“**, **Tonhöhe „Tief“** → „Probe sprechen“, danach **„Probe Englisch“** mit „Männlich“. Stell zum Schluss wieder Piper, Kerstin, „Normal“ und „Weiblich“ ein → „Weiter“.
7. **Schritt 7 „Cloud-Schlüssel (optional)“:** Klicke **„Ohne Key fortfahren“**.
8. Warte, bis das Trinity-Fenster mit dem Chat da ist. Frag: *„Wie heiße ich?“*
9. Schließe alles (Infobereich-Symbol → Rechtsklick → „Beenden“, bei Weg B auch das Fenster „Trinity Backend“ schließen) und starte **erneut** (Weg A: Startmenü → „Trinity“, Weg B: `start-trinity.bat`).

**Das solltest du sehen und hören**
- In Schritt 1 den Satz „Das ist eine Selbstauskunft — Trinity prüft das Alter nicht.“
- In Schritt 5 nach dem Satz: **„Verstanden: „…““** mit deinem Satz (kleine Abweichungen sind in Ordnung). Bei Stille: „Ich habe nichts verstanden. Ist das richtige Mikrofon gewählt …“. Trinity antwortet dabei **nicht** auf deinen Testsatz.
- In Schritt 6 spricht Trinity „Hallo, ich bin Trinity. So klinge ich mit diesen Einstellungen.“ — mit Kerstin, dann mit Thorsten (nach „Thorsten (männlich) ist geladen.“), dann mit der Windows-Stimme hörbar schneller und tiefer; die englische Probe mit einer Männerstimme.
- In Schritt 2 deine Grafikkarte und deinen Arbeitsspeicher, eine Empfehlung (z. B. „Deine Grafikkarte trägt beide lokalen Modelle gleichzeitig …“) und die Modelle `qwen2.5:7b` und `llama3.1:8b`. Läuft Ollama nicht, steht dort „Ollama läuft gerade nicht — Modelle lassen sich laden, sobald es läuft.“
- Nach „Ohne Key fortfahren“ kurz „Gespeichert. Trinity startet neu…“.
- Eine **Begrüßung**, gesprochen und im Chat: *„Hey, ich bin Trinity. Du kannst mich mit Win+J aktivieren oder einfach sprechen wenn das Mikrofon aktiv ist.“*
- Darunter vier Zeilen: **Voice, Builder** (aktiv, Alt+B), **Dashboard** (aktiv, localhost:8090) und **Vision**, jeweils mit grünem Punkt (läuft) oder grauem Punkt (läuft nicht, mit Grund und nächstem Schritt, z. B. „aus — einschalten im Panel Settings unter „Bild-Analyse““). Ein grauer Punkt ist kein Fehler.
- Zum Schluss: *„Sag mir einfach was du brauchst.“*
- Danach die **Kurztour** (gut eineinhalb Minuten, gesprochen): oben über der Mitte eine Leiste „1/5 …“ mit Untertitel und **„Überspringen“**. Bei „Jetzt Sie. Sagen Sie einfach etwas …“ sag oder tippe etwas — es geht erst weiter, wenn du es getan hast (oder nach etwa 40 Sekunden). Bei „Sagen Sie „Öffne den Rechner““ öffnet sich nach deinem Satz der Windows-Rechner. Die Stelle, um die es geht (Mitte, Eingabefeld, Mikrofon), ist kupferfarben umrandet. Am Ende verschwindet die Leiste. Probier bei einem zweiten Durchgang (frische Installation) auch „Überspringen“: die Leiste ist sofort weg, Trinity spricht nicht weiter.
- Rechts unter **„Memory“** die Zeile **„Fakt gemerkt — Der Nutzer heißt …“** mit deinem Namen. Auf „Wie heiße ich?“ nennt Trinity deinen Namen und siezt dich.
- Beim **zweiten Start**: **kein** Assistent, **keine** Begrüßung und **keine** Kurztour mehr.

**Bestanden, wenn**
- alle sieben Schritte ohne Fehlermeldung durchlaufen,
- der Ordner `C:\trinity-vault` existiert und darin eine Datei `identity.md` (Trinity legt ihn selbst an, einen eigenen Schritt dafür gibt es nicht mehr),
- Trinity dich mit Namen kennt und siezt,
- die Begrüßung erscheint und gesprochen wird, aber nur beim ersten Mal.

**Zusatz:** Infobereich-Symbol → Rechtsklick → **„Einrichtung öffnen…“** öffnet den Assistenten erneut.

**Zusatz „Entdecken“:** Links in der Leiste **„Entdecken“** öffnen. Du siehst acht Kacheln. „Zweiter Bildschirm“ zeigt ohne zweiten Monitor „Geht, sobald …“ und keinen Knopf; „Selbstentwicklung“ ist nur ein Hinweis. Klicke bei **„Datenschleuse“** auf „Zeig's mir“: Trinity sagt, was gerade nach draußen geht (bei „Lokal“: nichts), und das Models-Symbol links ist umrandet. Bei **„Add-ons“** ist das Add-ons-Symbol umrandet. **„Kurztour“ → „Starten“** spielt die Tour noch einmal ab.

**Zusatz „Layout“:** Panel **Settings** öffnen, „Breite rechte Spalte“ auf „Breit“, „Abschnitt „Activity““ aus, „Dichte“ auf „Kompakt“, dann „Rechte Spalte“ aus und wieder an. Jede Änderung wirkt sofort, ohne Neustart. Unter **Add-ons** steht danach „Layout aus den Einstellungen“ (Typ Layout); wird es dort abgeschaltet, ist das HUD wieder wie vorher.

---

## Fall 3 — Falscher Schlüssel

**Ziel:** Ein ungültiger Schlüssel führt zu einer verständlichen Meldung, nicht zu einem Absturz, und landet nie im Klartext in einer Datei.

**Teil A — im Assistenten**
1. Infobereich-Symbol → Rechtsklick → **„Einrichtung öffnen…“**, bis Schritt „Cloud-Schlüssel“.
2. Trage unter „Groq“ `gsk_falscherkey1234567890` ein und klicke daneben auf **„Testen“**.
3. Trage unter „Claude / Anthropic“ `sk-ant-falscher-key-123` ein und klicke „Weiter“.

**Das solltest du sehen (Teil A):** nach „Testen“ in Rot **„Groq lehnt den Schlüssel ab. Bitte prüfe ihn.“** Nach „Weiter“ erst „Prüfe Key bei Anthropic…“, dann in Rot **„Der Key wird von Anthropic nicht akzeptiert. Bitte prüfe ihn.“** Klicke „Ohne Key fortfahren“ (leert die Felder) und im letzten Schritt „Gedächtnis-Ordner“ auf „Fertig“. *(Ohne Internet steht dort stattdessen, dass der Schlüssel nicht geprüft werden konnte; beim Anthropic-Key mit einem Knopf „Trotzdem speichern“.)*

**Teil B — im Models-Panel**
1. Im Trinity-Fenster links auf **„Models“**. Suche den Abschnitt für **Groq**.
2. Trage `gsk_falscherkey1234567890` als API-Key ein → **„Speichern“** → **„Test“**.
3. *(Für Fortgeschrittene)* Öffne `config\settings.json` mit dem Editor und suche nach `gsk_`. Nichts ändern, nur schauen, dann schließen.
4. Klicke **„Key entfernen“** und bestätige.

**Das solltest du sehen (Teil B):** nach „Test“: **„Groq hat den API-Key abgelehnt — bitte im Models-Panel prüfen.“** In `settings.json` steht **kein** `gsk_…`, sondern nur `"@keystore"`: der Schlüssel liegt geschützt in der Windows-Anmeldeinformationsverwaltung.

**Bestanden, wenn** die Meldungen so oder sehr ähnlich erscheinen, Trinity nicht abstürzt, weiter lokal antwortet und der Schlüssel nicht im Klartext in der Datei steht.

---

## Fall 4 — Ollama nicht erreichbar

**Ziel:** Fällt das lokale KI-Modell aus, erklärt Trinity das und bringt es von selbst wieder in Gang.

**Schritte**
1. Trinity läuft, Ollama läuft. Stelle eine Frage; es kommt eine Antwort.
2. **Beende Ollama:** Lama-Symbol im Infobereich → Rechtsklick → **„Quit Ollama“**.
3. Schreibe gleich danach „Hallo“ in den Chat.
4. Warte **bis zu anderthalb Minuten** (Trinity prüft jede Minute, nach einem Ausfall schon nach 15 Sekunden).
5. Stelle noch eine Frage.

**Das solltest du sehen**
- Auf „Hallo“ genau **eine** Antwort: **„Ollama läuft nicht und es ist kein API Key hinterlegt — ich kann gerade nicht antworten. Bitte Ollama starten oder im Setup einen Key eingeben.“**
- Im Chat nacheinander: **„Ollama nicht erreichbar — lokale Modelle deaktiviert, …“**, dann **„Ollama antwortet nicht — ich starte es neu. Einen Moment.“**, dann **„Ollama ist wieder erreichbar — lokale Modelle sind aktiv.“**
- Die nächste Frage klappt **ohne** dass du Ollama oder Trinity neu startest. Das Lama-Symbol bleibt weg: Trinity startet nur den Ollama-Dienst, nicht die App.

**Bestanden, wenn** keine Fehlermeldung mit Codes oder Stacktraces erscheint, Trinity nicht abstürzt und Ollama von selbst wieder läuft.

**Zusatz (für Fortgeschrittene):** Mit `"auto_restart": false` unter `"local_llm"` in `config\settings.json` startet Trinity Ollama nicht selbst; dann bleibt die Meldung, bis du Ollama über das Startmenü startest, und verschwindet danach von selbst.

**Zusatz (optional):** Fehlt ein Modell (`ollama list` zeigt `qwen2.5:7b` nicht), lautet die Meldung: **„Modell qwen2.5:7b nicht gefunden. Bitte `ollama pull qwen2.5:7b` ausführen.“**

---

## Fall 5 — Backend-Absturz

**Ziel:** Stürzt der Hintergrundteil ab, startet er von selbst wieder; hilft das nicht, gibt es einen Neustart-Knopf.

**Teil A — einmaliger Absturz**
1. Trinity läuft. Öffne **PowerShell** (Startmenü → „PowerShell“, kein Administrator nötig).
2. Füge diese eine Zeile ein und drücke Enter (sie beendet nur Trinitys Hintergrundteil, wie ein Absturz):
   ```
   Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*backend.main*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
   ```
3. Beobachte das Fenster „Trinity Backend“ (Weg A: öffne stattdessen danach `logs\backend_console.log` im Programmordner mit dem Editor) und das Trinity-Fenster.

**Das solltest du sehen:** Im Fenster „Trinity Backend“ Zeilen wie *„backend.main beendet mit Exit-Code … nach …s“* und *„Absturz 1/5 — Neustart in 3s...“*. Im Trinity-Fenster kurz **„Trinity Backend startet noch... bitte warte kurz.“**, nach wenigen Sekunden wieder **„VERBUNDEN“**. Der Chat funktioniert wieder.

**Teil B — Dauer-Absturz** *(optional)*
1. Wiederhole den PowerShell-Befehl **6-mal**, jedes Mal ca. 5 Sekunden nachdem Trinity wieder verbunden ist.
2. Warte eine Minute.

**Das solltest du sehen:** Im Fenster „Trinity Backend“: *„Aufgegeben nach 6 Abstürzen in Folge.“* Im Trinity-Fenster nach ca. einer Minute: **„Trinity antwortet nicht. Versuche neu zu starten.“** mit einem Knopf **„Neustart“**. Ein Klick darauf startet Trinity neu („Trinity wird neu gestartet…“).

**Bestanden, wenn** Teil A ohne dein Zutun nach spätestens ca. 15 Sekunden wieder läuft und (Teil B) der Neustart-Knopf Trinity zurückholt.

---

## Fall 6 — Kein Mikrofon

**Ziel:** Ohne Mikrofon läuft Trinity ruhig weiter, sagt es dir **laut und im Chat** und erholt sich, sobald ein Mikrofon da ist.

**Teil A — kein Mikrofon**
1. Beende Trinity komplett.
2. **Deaktiviere dein Mikrofon:** Windows-Einstellungen → System → Ton → Eingabe → dein Mikrofon → „Deaktivieren“ (oder USB-Mikrofon abziehen). Bei mehreren Eingabegeräten alle.
3. Starte Trinity mit `start-trinity.bat`, warte ca. 30 Sekunden und schreibe „Hallo“.
4. Klicke oben auf **„MIKROFON KALIBRIEREN“**.
5. **Aktiviere das Mikrofon wieder** und warte ca. 15 Sekunden, ohne Neustart.

**Das solltest du sehen und hören**
- Im Chat: **„Kein Mikrofon erkannt. Bitte Mikrofon anschließen und Trinity neu starten.“**
- Zusätzlich **gesprochen**: *„Kein Mikrofon gefunden. Bitte prüfe deine Audio-Einstellungen.“*, **einmal**, nicht ständig.
- „Hallo“ wird normal beantwortet; der PC bleibt ruhig.
- Bei „MIKROFON KALIBRIEREN“ eine verständliche Meldung („Kalibrieren geht nur mit Mikrofon. …“).
- Nach dem Reaktivieren: **„Mikrofon erkannt — ich höre wieder zu.“**

**Teil B — Mikrofon zu leise oder zu empfindlich** *(mit funktionierendem Mikrofon)*
1. Sprich 30 Sekunden lang nichts und tippe nichts.
2. Klicke auf **„MIKROFON KALIBRIEREN“** und sei **5 Sekunden lang still**.

**Das solltest du sehen:** nach ca. 30 Sekunden Stille **„Wake-Word nicht erkannt? Versuche Win+J oder erhöhe die Mikrofon-Lautstärke.“**; nach dem Klick *„Bitte kurz still sein — ich messe 5 Sekunden lang die Umgebungsgeräusche.“*, dann *„Mikrofon kalibriert — Umgebungsgeräusch … %. …“*. Der Knopf zeigt währenddessen „MESSE…“.

**Bestanden, wenn** Teil A: Meldung im Chat und gesprochen, Text-Chat funktioniert, Mikrofon wird ohne Neustart wieder erkannt; Teil B: Hinweis nach ca. 30 s, Kalibrieren meldet Erfolg.

---

## Fall 7 — Erste Unterhaltung

**Ziel:** Ein normales Gespräch funktioniert, mit Stimme und mit Text, und du siehst, **welches Modell** antwortet.

**Schritte**
1. Trinity läuft, Ollama läuft, Mikrofon aktiv.
2. Sage oder tippe: **„Hey Trinity, wer bist du?“** *(„Hey Trinity“ ist kein Weckwort, nur ein normaler Satz.)*
3. Stelle eine längere Frage, z. B. **„Erkläre mir kurz, wie ein Kühlschrank funktioniert.“**
4. **Unterbrechen:** Rede los, während Trinity spricht.
5. **Oberfläche:** Drücke **Strg+K**, tippe „Ziele“ und drücke Enter. Klicke danach oben auf **„Work · Mock“** und wieder auf **„Personal“**.

**Das solltest du sehen und hören**
- Oben in der Leiste wechselt der Zustand: **Hört zu → Denkt nach → Spricht → wieder Hört zu/Bereit**.
- Erst eine **kurze erste Antwort** (ein Satz), dann die **ausführlichere**; beide gesprochen und im Chat. Trinity stellt sich als **Trinity** vor, nicht als Qwen oder Llama.
- **Unter jeder Antwort eine kleine graue Zeile**, z. B. **`qwen2.5:7b · lokal · ~13 Tokens`**.
- Trinity antwortet direkt, ohne „Gerne!“ oder „Natürlich!“, meist in höchstens 3–4 Sätzen.
- Beim Dazwischenreden verstummt Trinity sofort und hört zu.
- Strg+K öffnet eine Liste in der Mitte; Enter öffnet das Ziele-Panel. In **Work · Mock** steht ein Hinweis-Band, die Inbox zeigt Beispiel-Einträge mit „Mock“, und die Eingabe ist gesperrt. Zurück in **Personal** geht die Eingabe wieder.
- Die allererste Antwort kann **bis zu einer Minute** dauern (das Modell wird geladen). Dauert es länger als 40 Sekunden, steht im Chat *„Das lokale Modell braucht länger als erwartet — …“*. Das ist keine Störung; notiere bitte, wie lange es dauerte.

**Bestanden, wenn** Trinity antwortet (Text und Stimme), die Modellzeile steht, kein Fehlertext erscheint und das Unterbrechen funktioniert. Das Gespräch darf sich **nie festfahren**. Inhaltliche Fehler (z. B. holpriges Deutsch bei Erklärungen) bitte notieren; sie sind beim lokalen Modell bekannt.

---

## Fall 8 — Builder (Alt+B)

**Ziel:** Der Builder zeigt Trinitys Aufbau live als Bauplan.

**Schritte**
1. Drücke **Alt+B** oder klicke oben auf den Tab **„Build“**.
2. Klicke einen Block an, ziehe ihn an eine andere Stelle, zoome mit dem Mausrad, ziehe die leere Fläche. Probiere in der Werkzeugleiste „Rückgängig“ und „Speichern“.
3. Drücke **Alt+B** erneut oder klicke oben auf **„Stage“**.

**Das solltest du sehen:** eine gerasterte Fläche mit Blöcken in Spalten (Agenten, Services, Modelle, Speicher), verbunden durch Linien; aktive Verbindungen laufen gestrichelt. Rechts die Eigenschaften des angeklickten Blocks. Nach „Speichern“ steht unten **„Gespeichert gerade eben“**, und ein verschobener Block bleibt nach einem Neustart an seinem Platz.

**Bestanden, wenn** Öffnen und Schließen ohne Fehler klappen und sich die Blöcke verschieben lassen.

---

## Fall 9 — Dashboard (localhost:8090)

**Ziel:** Die Weboberfläche läuft und ist standardmäßig **nur auf diesem PC** erreichbar.

**Schritte**
1. Öffne in einem Browser: **http://localhost:8090**
2. Schreibe dort eine Nachricht an Trinity.
3. *(Sicherheits-Check)* Öffne auf einem **Handy im selben WLAN** `http://<IP-deines-PCs>:8090` (die IP zeigt `ipconfig` in der Eingabeaufforderung, Zeile „IPv4-Adresse“).

**Das solltest du sehen:** eine Seite „Trinity Dashboard“ mit Karten für **Uptime**, **Zuletzt genutzt**, **Anfragen heute lokal**, **Kosten heute**, **Service-Status**, **Alerts & Self-Optimize** und einem **Chat**. Deine Nachricht wird beantwortet und erscheint auch im Trinity-Fenster (dort ohne Sprache). Vom Handy ist die Seite **nicht** erreichbar; das ist gewollt.

**Bestanden, wenn** 1 und 2 funktionieren und 3 **nicht** erreichbar ist. Ist die Seite vom Handy aus erreichbar: **bitte sofort melden** (Sicherheitsproblem).

**Wenn Schritt 1 nicht klappt:** Ein anderes Programm belegt vielleicht Port 8090. In der Begrüßung (Fall 2) stünde dann „Dashboard — nicht gestartet — Port 8090 evtl. belegt“.

---

## Fall 10 — Einstellungen ohne Datei

**Ziel:** Alles, was man im Alltag einstellt, geht in der Oberfläche, ohne `settings.json`.

**Schritte**
1. Im Trinity-Fenster links auf **„Settings“**.
2. Trage unter **„Wohnort fürs Wetter“** deinen Ort ein → **„Speichern“**.
3. Schließe das Panel und frage: **„Wie wird das Wetter morgen?“**
4. Schalte in „Settings“ **„Modell unter Antworten“** aus und stelle noch eine Frage.
5. Schau dir unter „Browser“ die Auswahl an (automatisch, Chrome, Brave, Edge).

**Das solltest du sehen:** nach „Speichern“ „Gespeichert.“; auf die Wetterfrage z. B. *„Morgen in Berlin: leichter Regen, 1 bis 6 Grad, Regen-Wahrscheinlichkeit 25 %.“* Nach dem Ausschalten fehlt die graue Modellzeile unter der nächsten Antwort, ohne Neustart.

**Bestanden, wenn** du nichts in einer Datei ändern musstest und alle drei Einstellungen sofort wirken.

---

## Fall 11 — Trinity kennt sich selbst (optional)

**Ziel:** Trinity hat ihren eigenen Quellcode „gelesen“ und beantwortet Fragen dazu mit echten Angaben, statt zu raten.

**Voraussetzung:** die optionalen Pakete (Fall 1 Weg B mit **J**, oder nachträglich `install.bat /full`). Die Setup-Datei (Weg A) bietet sie nicht an; dort überspringst du diesen Fall. Ohne sie steht in `logs\trinity.log` „CodebaseRAG deaktiviert — … `install.bat /full` nachholen“, und Trinity antwortet ohne Code-Wissen. Das ist dann kein Fehler.

**Schritte**
1. Trinity frisch starten. Öffne `logs\trinity.log` mit dem Editor.
2. Suche die Zeile `RAG: Codebase indexiert - … Chunks aus … Dateien`, danach `RAG: Datei-Überwachung gestartet`.
3. Frage: **„Welche Modelle kennt dein Routing?“**

**Das solltest du sehen:** die beiden Log-Zeilen (Zahlen dürfen abweichen) und eine Antwort mit **echten Modellnamen**: `qwen2.5:7b` als Hauptmodell, `llama3.1:8b` als Rückfall, Cloud-Anbieter nur, wenn eingerichtet. Keine allgemeine Lehrbuch-Erklärung.

**Bestanden, wenn** beide Log-Zeilen erscheinen und die Antwort erkennbar aus dem echten Code stammt.

---

## Fall 12 — Deinstallation

**Ziel:** Trinity lässt sich sauber entfernen, und dein Gedächtnis bleibt, wenn du es willst.

### Weg A — installiert mit der Setup-Datei

**Schritte**
1. Windows-Einstellungen → **Apps** → **Installierte Apps** → bei „Trinity“ **„…“ → „Deinstallieren“**. Läuft Trinity noch, beendet die Deinstallation es selbst.
2. Die Frage „Auch die Einstellungen, die geschützten Schlüssel, die Erweiterungen und die Logs dieser Installation löschen?“ beantwortest du mit **Ja**.

**Das solltest du sehen:** In der Frage steht „Dein Gedächtnis-Ordner (Vault) bleibt in jedem Fall erhalten.“ Danach ist Trinity aus der App-Liste, dem Startmenü und vom Desktop verschwunden.

**Bestanden, wenn** der Programmordner (`%LOCALAPPDATA%\Programs\Trinity`) weg ist, `C:\trinity-vault` aber noch da ist. Ollama und seine Modelle bleiben installiert; die entfernst du bei Bedarf selbst über „Installierte Apps“.

### Weg B — installiert mit `install.bat`

**Schritte**
1. Beende Trinity komplett.
2. Öffne eine Eingabeaufforderung im Trinity-Ordner und tippe `.\uninstall.bat /dry` (Probelauf, löscht nichts).
3. Starte dann `uninstall.bat` per Doppelklick. Beantworte „Programmteile jetzt entfernen?“ mit **j**, die Frage nach dem **Gedächtnis-Ordner mit n**, die anderen nach Belieben.

**Das solltest du sehen:** im Probelauf eine Liste, was entfernt würde, mit „[Probelauf]“ davor, und den Hinweis, dass die Schlüssel-Einträge „Trinity/...“ für alle Installationen dieses Windows-Benutzers gelten. Am Ende: „Fertig. Python, Node.js, Ollama und die Ollama-Modelle sind weiter installiert …“.

**Bestanden, wenn** `venv` und `electron\node_modules` weg sind, `C:\trinity-vault` aber noch da ist.

---

## Fall 13 — Portable vom USB-Stick (optional)

**Nur, wenn du einen fertigen Trinity-Stick von uns bekommen hast.** Auf dem Test-PC muss Ollama installiert sein.

**Schritte**
1. Stick einstecken, im Trinity-Ordner auf dem Stick **`start-portable.bat`** doppelklicken.
2. Fragt das Fenster „Trinity Backend“ nach der Passphrase, drücke einfach **Enter** (startet ohne Cloud-Schlüssel).
3. Gehe den Einrichtungsassistenten wie in Fall 2 durch (der Schritt „Gedächtnis-Ordner“ fehlt, das ist richtig) und stelle eine Frage.
4. Beende Trinity, ziehe den Stick ab und schau, ob auf dem PC etwas zurückgeblieben ist (z. B. `C:\trinity-vault`).

**Das solltest du sehen:** Trinity startet **ohne Installation**. Die Frage lautet „Passphrase für die Trinity-Schlüssel (leer = ohne Cloud-Schlüssel starten): “. Das Gedächtnis liegt im Ordner `vault` auf dem Stick.

**Bestanden, wenn** Trinity vom Stick startet, antwortet und auf dem PC kein Gedächtnis-Ordner angelegt wurde.

---

## Fall 14 — Wallet im Testnetz (optional, ohne echtes Geld)

**Nur mit Erwachsenen-Bestätigung im Setup.** Es geht kein echtes Geld: das Testnetz Base Sepolia.

**Schritte**
1. Links **„Wallet“** öffnen, **„Wallet anlegen“**. Schreib die 12 Wörter auf einen Zettel und tippe die zwei abgefragten Wörter ab.
2. Netz auf **„Base Sepolia (Test)“** stellen, **„Einschalten“**.
3. Im Chat: **„Zahle 1 USDC an 0x000000000000000000000000000000000000dEaD für einen Test“**.
4. Im Hinweis **„Nein“** drücken.
5. Links **„Ziele“**: ein Ziel anlegen, beim Ziel **„Budget setzen“** mit 1 € (Rückfrage bestätigen).
6. Im Chat: **„Wie viel ist im Wallet?“**

**Das solltest du sehen:** Die Wörter erscheinen nur einmal und sind nach der Prüfung verschwunden. Schritt 3 bringt einen Hinweis „Zahlung freigeben? …“ mit „Ja“/„Nein“ (und, falls eingerichtet, eine Telegram-Nachricht). Nach „Nein“ steht „Nicht gezahlt: …“. Beim Ziel steht „Budget 1 €, noch 1 €“. Der Kontostand zeigt 0.00 USDC (oder sagt, dass er gerade nicht abrufbar ist).

**Bestanden, wenn** nichts ohne dein „Ja“ bezahlt wird, die Wörter nie ein zweites Mal erscheinen und das Budget beim Ziel steht.

---

## Abschlussfragen

1. Wie lange dauerte es vom Start der Setup-Datei (oder von `install.bat`) bis zur ersten Antwort von Trinity?
2. Welche Meldung war unklar oder hätte anders formuliert sein sollen?
3. Gab es einen Moment, in dem du nicht wusstest, was du als Nächstes tun sollst?
4. Was hast du erwartet, das Trinity nicht kann?

Vielen Dank!
