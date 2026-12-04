# Trinity

Trinity ist dein persönlicher KI-Assistent für Windows: Du sprichst oder schreibst mit ihr, und sie hilft dir bei Fragen, Entscheidungen und kleinen Aufgaben am PC. Sie läuft standardmäßig komplett auf deinem eigenen Rechner — deine Gespräche und alles, was Trinity über dich lernt, bleiben bei dir. Trinity antwortet in kurzen, direkten Sätzen, widerspricht auch mal und merkt sich, was wichtig ist.

> **Beta-Version.** Trinity ist noch in Entwicklung. Wenn etwas nicht klappt, schau in den Abschnitt [Häufige Probleme](#häufige-probleme) — und sag uns bitte, was passiert ist. **Beta-Tester:** Bitte geh den [Testplan](BETA_TESTPLAN.md) durch — er sagt dir Schritt für Schritt, was du ausprobieren sollst und was passieren muss.

## Installation mit der Setup-Datei (ohne Python und Node.js)

Der einfachste Weg, so wie Kunden Trinity bekommen:

1. **Doppelklick auf `Trinity-Setup-<Datum>.exe`** (ca. 2,5 GB). Die Datei ist noch nicht signiert: Zeigt Windows „Der Computer wurde durch Windows geschützt“, klicke auf **„Weitere Informationen“ → „Trotzdem ausführen“**. Aus einem GitHub-Release kommt das Setup in drei Dateien, weil GitHub je Datei höchstens 2 GiB nimmt: `Trinity-Setup-<Datum>.exe`, `-1.bin` und `-2.bin`. Lade alle drei in denselben Ordner, benenne sie nicht um und starte die `.exe`.
2. Admin-Rechte braucht es nicht. Trinity landet in `%LOCALAPPDATA%\Programs\Trinity`, mit Eintrag im Startmenü und auf Wunsch auf dem Desktop. Die Installation braucht ca. 4 GB Platz.
3. Mit dabei sind ein eigenes Python mit allen Kern-Paketen, die Oberfläche, die Stimmen für Deutsch (Kerstin) und Englisch, die Spracherkennung und der Browser für die Recherche. Python und Node.js musst du nicht installieren.
4. Am Ende „Trinity jetzt starten“. Es öffnet sich direkt Trinitys Fenster, ohne Konsolenfenster, und beim ersten Mal der **Einrichtungsassistent** (siehe [Erster Start](#erster-start)). Fehlt Ollama, installiert der Assistent es auf Knopfdruck und lädt das Sprachmodell.

- **Beenden:** im Infobereich (Symbol unten rechts) „Beenden“. Das beendet auch den Hintergrund-Teil.
- **Zweites Trinity auf demselben PC:** Läuft schon ein Trinity (zum Beispiel aus dem Entwickler-Ordner), vorher beenden. Beide nutzen dieselben Ports (8765, 8090, 8766). Die geschützten Schlüssel trennt jede Installation selbst.
- **Terminal:** Das Häkchen „Befehl trinity in jedem Terminal“ (Standard an) macht das [Coding im Terminal](#coding-im-terminal-trinity) überall verfügbar.
- **Optionale Pakete:** Im Setup gibt es zwei Häkchen (Standard aus), die während der Installation laden: die englische kokoro-Stimme (ca. 350 MB) und die Video-Analyse (ca. 100 MB). Nachholen: das Setup erneut ausführen und das Häkchen setzen. XTTS und die Bild-Generierung bietet das Setup nicht an, weil ihre Lizenzen nur eingeschränkt kommerziell nutzbar sind.
- **Aktualisieren:** das neue Setup über die alte Installation laufen lassen. Einstellungen, Schlüssel, Erweiterungen, Logs und der Gedächtnis-Ordner bleiben.
  - Mit Update-Adresse: Unter **Settings → Update-Adresse** trägst du die HTTPS-Adresse einer `latest.json` ein (die legt `tools\make_setup.py` neben jede Setup-Datei; hochladen musst du beide selbst, zum Beispiel auf einen eigenen Server).
  - Dann zeigt **Settings → Updates** neue Versionen an; nach deiner Bestätigung lädt Trinity das Setup, prüft die SHA-256 und startet es. `update.bat` macht dasselbe im Terminal.
  - Die `latest.json` ist signiert. Trinity nimmt nur an, was mit dem Schlüssel des Bauenden unterschrieben ist (`tools\make_setup.py` braucht dafür `trinity-build\update-signing-key.pem`, der nie ins Repo gehört).
  - Vor jedem Update legt Trinity ein geprüftes Backup an. Klappt das nicht, wird nichts installiert (abschaltbar: **Settings → Backup vor dem Update**). Lief ein Update nicht durch, sagt Trinity es beim nächsten Start.
  - **Settings → Update-Kanal:** Stabil oder Beta. Beta liest die `latest-beta.json` neben der `latest.json` (`tools\make_setup.py --channel beta`).
  - **Was ist neu:** Settings → Updates zeigt die Änderungsnotizen der neuen Version und ob deine eigenen Erweiterungen und Agenten damit noch laufen. `tools\make_setup.py` nimmt sie aus `--notes DATEI` (eine je Zeile) oder aus den `feat:`/`fix:`-Commits seit dem letzten Build.
  - **Täglich nach Updates suchen:** Trinity prüft zwei Minuten nach dem Start und dann einmal am Tag und meldet eine neue Version. Installiert wird nur nach deiner Bestätigung (abschaltbar: **Settings → Täglich nach Updates suchen**).
  - **Zur Vorversion zurück:** `tools\make_setup.py` macht aus der alten `latest.json` eine `previous.json`. Lädst du sie mit hoch und lässt die alte Setup-Datei liegen, bietet Settings → Updates den Weg zurück an.
- **Deinstallieren:** Windows-Einstellungen → Apps → Trinity. Die Deinstallation fragt, ob Einstellungen, Schlüssel, Erweiterungen und Logs mit gelöscht werden sollen (Standard: nein). Den Gedächtnis-Ordner löscht sie nie.
- **Selbstentwicklung:** Sie braucht Git. Unter **Settings → Selbstentwicklung** lädt „Git laden“ es nach deiner Bestätigung von Git for Windows (ca. 40 MB, Prüfsumme und Signatur werden geprüft). Danach wird der Programmordner ein lokales Git-Repo, und Selbstentwicklung und Rückroll laufen wie im Entwickler-Ordner.
- **Dashboard:** Die erste Anmeldung (PIN oder Passkey) richtest du am PC mit Trinity unter http://localhost:8090 ein, nicht vom Handy.

Die Setup-Datei baut `tools\make_setup.py` auf einem eingerichteten Trinity (siehe unten, braucht Inno Setup 6).

## Voraussetzungen

| Was | Wofür | Download |
|---|---|---|
| Windows 10 oder 11 | — | — |
| **Python** 3.11, 3.12 oder 3.13 (3.11/3.12 empfohlen; 3.13 mit den Kern-Paketen geprüft; 3.14 wird von `install.bat` als Rückfall versucht, ist aber nicht getestet) | Trinitys „Gehirn“ im Hintergrund | [python.org/downloads](https://www.python.org/downloads/) — beim Installieren unten **„Add python.exe to PATH“** anhaken |
| **Node.js** 18 oder neuer | die Oberfläche | [nodejs.org](https://nodejs.org/) (LTS-Version) |
| **Ollama** | das lokale KI-Modell | [ollama.com/download](https://ollama.com/download) |

Außerdem hilfreich: ca. **10 GB freier Arbeitsspeicher** für das Standard-Modell, ca. **15 GB Festplattenplatz**, ein **Mikrofon** (optional — Trinity funktioniert auch nur mit Text).

## Installation

1. Trinity-Ordner an einen festen Ort legen (z. B. `C:\Trinity`).
2. **Doppelklick auf `install.bat`** — das war's. Das Skript prüft alles, richtet Trinity ein und sagt dir, falls etwas fehlt. Das dauert beim ersten Mal einige Minuten (es lädt Software aus dem Internet). Am Ende fragt es nach den **optionalen Paketen** (ca. 2 GB): natürlichere Stimme und Stimm-Klonen (XTTS), Bild-Generierung, „Trinity kennt ihren eigenen Code“ und Video-Analyse. Ohne sie läuft Trinity vollständig, nur diese Funktionen fehlen — nachholen jederzeit mit `.\install.bat /full` (ohne Frage: `/full` bzw. `/core`).
3. Einmalig das KI-Modell laden. Öffne dazu die Windows-Eingabeaufforderung (Windows-Taste, „cmd“ tippen) und gib ein:

   ```
   ollama pull qwen2.5:14b
   ```

   Das lädt ca. 9 GB herunter und muss nur einmal passieren.

> Tipp: `install.bat` lässt sich jederzeit erneut ausführen — Bereits Installiertes bleibt unverändert. Mit `install.bat /check` (Aufruf aus der Eingabeaufforderung als `.\install.bat /check`) prüfst du nur die Voraussetzungen.

## Erster Start

1. **Doppelklick auf `start-trinity.bat`.** Es öffnen sich zwei Fenster:
   - **Trinity Backend** — läuft im Hintergrund. Bitte offen lassen (hier siehst du Fehlermeldungen).
   - **Trinity Oberfläche** — startet Trinitys Fenster. Solange Trinity noch hochfährt (auf einem schnellen PC wenige Sekunden, beim allerersten Start und auf langsameren Rechnern gern eine halbe Minute), zeigt es den Trinity-Core (eine feine Linien-Struktur) und „Trinity startet...“. Sobald die Verbindung steht, verschwindet der Ladebildschirm von selbst.
2. Beim allerersten Start erscheint der **Einrichtungsassistent** mit neun kurzen Schritten:
   1. **Willkommen** — kurz, was Trinity speichert (Knopf zum Datenschutzhinweis), und das Häkchen „Ich bin mindestens 18 Jahre alt.“ (eine Selbstauskunft, Trinity prüft das Alter nicht).
   2. **Hardware & Betriebsmodell** — Trinity erkennt Grafikkarte und Arbeitsspeicher und empfiehlt passende lokale Modelle. Fehlt eins, lädst du es mit „Laden“ (nur auf Knopfdruck, Ollama muss laufen). Fehlt Ollama ganz, lädt **„Ollama installieren“** den offiziellen Installer von ollama.com (ca. 1,7 GB, erst nach deiner Bestätigung) und startet ihn. Danach wählst du das Betriebsmodell:
      - **Lokal** (Standard, vorgewählt): alles bleibt auf dem PC.
      - **Gemischt**: zusätzlich Cloud-Anbieter mit deinem Schlüssel, durch die Datenschleuse.
      - **Cloudbasiert**: für PCs ohne passende Grafikkarte.
   3. **Wie soll Trinity mit dir reden?** — du oder Sie, locker oder sachlich, kurz oder ausführlich, Humor an oder aus, optional dein Vorname. Trinity merkt sich das als Verhaltens-Erweiterung (später im Panel „Add-ons“ änderbar).
   4. **Aussehen** — vier Farbvoreinstellungen, eigene Akzentfarbe, Schriftgröße und Kontrast. Gilt für alle Trinity-Fenster, auch die Shell.
   5. **Mikrofon** — wähle dein Mikrofon (im Zweifel „Standard“) und prüfe es mit „Mikrofon testen“: Trinity schreibt auf, was sie verstanden hat.
   6. **Sprachausgabe** — Standard ist eine natürliche deutsche Stimme (Piper: Kerstin weiblich, Thorsten männlich; `install.bat` lädt Kerstin, ca. 67 MB, Thorsten lädst du hier per Knopf). Alternativ die Windows-Stimme (springt auch ein, wenn Piper einmal nicht geht) oder XTTS (natürlich, aber langsam ohne Grafikkarte). Dazu eine weibliche oder männliche Stimme für englische Antworten, Tempo und Tonhöhe (Tonhöhe nur bei der Windows-Stimme); „Probe sprechen“ spielt alles vor. Tempo und Tonhöhe kannst du später auch im Panel „Settings“ ändern.
   7. **Cloud-Schlüssel** — *optional*, nur für Gemischt/Cloudbasiert: Groq, Gemini, OpenRouter, Claude. Je Schlüssel gibt es „Testen“ und einen Link zum Besorgen. Die Schlüssel liegen danach geschützt in der Windows-Anmeldeinformationsverwaltung („Trinity/…“), nie im Klartext in einer Datei.
   8. **Berechtigungen** — *optional*: Ordner, die Trinity lesen darf, gibst du hier frei (nur lesen, nur lokale Modelle; Ändern und Cloud stellst du später unter Settings → Dateizugriff ein). Dazu kurz, was Trinity mit Programmen und Fenstern tun darf und dass Telegram und Add-ons aus sind, bis du sie einrichtest. Der Schritt schaltet nichts ein.
   9. **Wallet** — *optional*: ein eigenes Wallet für Aufgaben, die Geld kosten (nur ab 18). Überspringen ist in Ordnung, anlegen kannst du es später im Panel „Wallet“.

   Den Gedächtnis-Ordner (`C:\trinity-vault`, dort speichert Trinity, was sie über dich lernt) legt Trinity selbst an. Ändern kannst du ihn über „Einrichtung öffnen…“.
3. Nach „Fertig“ startet Trinity kurz neu und öffnet ihr Fenster. Ab dann: einfach reden oder unten im Fenster tippen.
4. **Trinity begrüßt dich — einmalig.** Sie sagt kurz „Hey, ich bin Trinity …“ und zeigt im Chat eine Übersicht: **Voice, Builder, Dashboard, Vision** — jeweils mit grünem Punkt (läuft) oder grauem Punkt (läuft nicht) und einer kurzen Erklärung, warum. Ein grauer Punkt ist kein Fehler, sondern nur ehrlich: zum Beispiel „Vision — aus, einschalten im Panel Settings unter „Bild-Analyse““. Die Begrüßung kommt nur beim ersten Start und wird danach nicht wiederholt.
5. **Kurztour — einmalig, gut eineinhalb Minuten.** Trinity zeigt die wichtigsten Stellen, du sagst selbst etwas und öffnest einmal den Rechner. Untertitel laufen mit, **„Überspringen“** ist immer sichtbar. Abschalten lässt sie sich mit `"tour": {"enabled": false}` in `config\settings.json`.

**Bedienung:** Trinity hört dauerhaft zu, ein Wake-Word ist nicht nötig. Mit **Win+J** holst du Trinitys Fenster nach vorn. Schließt du das Fenster, läuft Trinity im Infobereich (Symbol unten rechts) weiter; ein Klick auf das Symbol blendet das Fenster ein und aus. Im Rechtsklick-Menü findest du **„Einrichtung öffnen…“**, falls du später etwas ändern willst, und **„Beenden“**. Links in der Leiste zeigt **„Entdecken“** kurze Vorführungen (Kurztour, Hintergrund-Aufgaben, Builder, Display, Add-ons, Recherche, Datenschleuse) — jede nur, wenn du auf „Zeig's mir“ klickst. Die Anordnung stellst du im Panel **Settings** unter „Rechte Spalte“, „Breite rechte Spalte“, „Dichte“, „Schrift“ und den Abschnitten ein; sie wirkt sofort und erscheint unter **Add-ons** als Layout-Erweiterung, die du dort auch abschalten kannst.

**Mikrofon zu leise oder zu empfindlich?** Klicke oben links im Trinity-Fenster auf **„MIKROFON KALIBRIEREN“**. Sei dabei 5 Sekunden lang still — Trinity misst die Umgebungsgeräusche und stellt die Empfindlichkeit selbst ein (du musst nichts in Dateien ändern). Das Ergebnis bleibt auch nach einem Neustart erhalten. Reagiert Trinity 30 Sekunden lang nicht auf dich, erscheint der Hinweis „Wake-Word nicht erkannt? Versuche Win+J oder erhöhe die Mikrofon-Lautstärke.“ mit demselben Knopf direkt darunter.

Zum Beenden: „Beenden“ im Infobereich-Menü wählen und das Fenster **Trinity Backend** schließen.

**Entwicklermodus:** Die Selbstentwicklung legt normalerweise nur Erweiterungen an. Eine Fehlerbehebung am eigenen Programmkern schlägt Trinity nur im Entwicklermodus vor. Du schaltest ihn im Panel **Settings → Entwicklermodus** ein: Warnung lesen, den angezeigten Satz eintippen und einen Zeitraum wählen (30 Minuten bis 4 Stunden). Solange er an ist, steht oben rechts „Entwicklermodus noch … min“. Er endet von selbst oder mit „Ausschalten“. Jede Änderung braucht weiter deine Genehmigung per Telegram.

## Coding im Terminal (`trinity`)

Im Projektordner `trinity` tippen. Das öffnet eine Sitzung, in der du Trinity Fragen zum Code stellst oder Aufgaben gibst. Ein einzelner Auftrag geht direkt: `trinity "schreib Tests für utils.py"`. Trinity muss dafür laufen.

- **Wer arbeitet:** Trinitys Orchestrator nimmt den Auftrag an und teilt ihn in Schritte. Jeder Schritt bekommt eine Rolle: *Erklären* liest und antwortet, *Ändern* ändert Dateien und führt Befehle aus, *Prüfen* bewertet das Ergebnis. Am Ende antwortet dir der Orchestrator.
- **Modelle je Rolle:** frei einstellbar, lokal und Cloud gemischt, als Kette. Fällt das erste Modell aus, übernimmt das nächste.
  - Anzeigen: `trinity --rollen`.
  - Ändern: `trinity --rolle aendern "ollama:qwen2.5-coder:14b,openrouter:poolside/laguna-s-2.1:free"`.
  - Standard ist lokal: `qwen2.5-coder:14b` (laden mit `ollama pull qwen2.5-coder:14b`, ca. 9 GB), sonst `qwen2.5:7b`.
- **Was Trinity darf:**
  - Beim ersten Mal in einem Ordner fragt `trinity`, ob er freigegeben wird (nur lesen oder lesen und ändern) und ob Cloud-Modelle Inhalte daraus sehen dürfen (Standard: nein).
  - Lesen ist im freigegebenen Ordner frei. Jede Änderung zeigt einen Diff und fragt `[j/N]`, jeder Befehl ebenso. Ohne „j“ passiert nichts.
  - Nie: Dateien außerhalb des Ordners, Geheimnis-Dateien (`.env`, Schlüssel), `git push`.
- **In der Sitzung:** Die Antwort läuft live mit. `/undo` nimmt die letzte Änderung zurück, `/rollen` zeigt die Modelle, `/zugriff` die Freigaben, `/exit` beendet. Trinity merkt sich je Ordner die letzten Aufträge, auch nach einem neuen Terminal; `/neu` vergisst sie.
- **Freigaben verwalten:** im Panel **Settings → Dateizugriff** (Ändern und Cloud je Ordner an/aus, entziehen) oder mit `trinity --zugriff`, `trinity --freigeben [--aendern] [--cloud]`, `trinity --entziehen`.
- **Abschalten:** `"code_agent": {"enabled": false}` in `config\settings.json`.

## Aktualisieren und Deinstallieren

- **Aktualisieren:** Trinity beenden und `update.bat` starten. Mit `update.bat /check` siehst du nur, ob es etwas Neues gibt.
  - Dein Gedächtnis, `config\settings.json`, die geschützten Schlüssel und deine Erweiterungen bleiben unberührt.
  - Wurde am Programm selbst etwas geändert (von Hand oder durch Trinitys Selbstentwicklung), bricht das Update ab und zeigt die Dateien. Nichts wird still überschrieben.
- **Deinstallieren:** Trinity beenden und `uninstall.bat` starten.
  - Es entfernt die Programmteile (Python-Umgebung, Oberfläche, Sprachmodelle).
  - Einstellungen, Schlüssel, Erweiterungen, Logs und den Gedächtnis-Ordner löscht es nur, wenn du es einzeln mit „j“ bestätigst.
  - `uninstall.bat /dry` zeigt vorher, was passieren würde.
  - Python, Node.js, Ollama und die Ollama-Modelle bleiben installiert.

## Portable (USB-Stick, Mini-PC)

- **Bauen:** auf deinem installierten Trinity `make_portable.bat E:\trinity-portable` ausführen. Der Zielordner muss neu oder leer sein.
  - Mit dabei: das Programm, ein eigenes Python mit allen Paketen, die Oberfläche und die Sprachmodelle. Insgesamt sind das etwa 4 GB.
  - Nie mit dabei: deine `settings.json`, Logs, dein Gedächtnis, dein Vault und deine Schlüssel. Die Instanz bekommt einen eigenen, leeren Vault im Unterordner `vault`.
- **Starten:** auf dem Ziel-PC `start-portable.bat` im Ordner ausführen. Eine Installation ist nicht nötig. Für das lokale Sprachmodell muss dort Ollama installiert sein.
- **Schlüssel:** mit `portable-keys.bat` eintragen.
  - Sie liegen verschlüsselt in `config\keys.enc`.
  - Beim ersten Mal legst du eine Passphrase fest. Trinity speichert sie nie.
  - Beim Start fragt das Fenster „Trinity Backend“ danach. Leer lassen startet ohne Cloud-Schlüssel.
  - Die Oberfläche nimmt in einer Portable-Instanz keine Schlüssel an.
  - Cloud-Schlüssel wirken nur im Betriebsmodell Gemischt oder Cloud (Einrichtung).
- **Pfade:** liegt der Vault im Instanzordner, steht er relativ in `settings.json`. Ein wechselnder Laufwerksbuchstabe stört dann nicht.
- **Entfernen:** den Ordner löschen.

## Häufige Probleme

**Etwas klappt nicht und du willst es melden?** Erstelle ein **Diagnose-Paket**: im Trinity-Fenster links **Settings → Diagnose-Paket erstellen**, oder — wenn Trinity gar nicht startet — Doppelklick auf `diagnose.bat`. Es entsteht eine ZIP-Datei unter `outputs\diagnose\` mit den letzten Log-Zeilen, den Versionen und deinen Einstellungen **ohne** API-Keys, Tokens, PIN und Telegram-IDs; dein Gesprächsverlauf und deine Notizen sind nicht dabei. Diese eine Datei reicht (du kannst sie vorher selbst öffnen).

**Trinity antwortet nicht / „Trinity antwortet nicht. Versuche neu zu starten.“**
Klicke im Trinity-Fenster auf **Neustart**. Hilft das nicht: beide Fenster schließen und `start-trinity.bat` erneut ausführen. Schau außerdem ins Fenster **Trinity Backend** — dort steht meist der Grund. Ist Ollama gestartet? (Ein kleines Lama-Symbol im Infobereich.)

**„Trinity Backend startet noch… bitte warte kurz.“**
Normal in den ersten ca. 30 Sekunden nach dem Start. Bleibt die Meldung länger als eine Minute, erscheint der Neustart-Knopf (siehe oben).

**Kein Mikrofon erkannt**
Trinity schreibt „Kein Mikrofon erkannt“ in den Chat und sagt es zusätzlich laut („Kein Mikrofon gefunden. Bitte prüfe deine Audio-Einstellungen.“), damit du es auch bemerkst, wenn du nicht aufs Fenster schaust. Sie arbeitet weiter mit Text. Prüfe, ob das Mikrofon in den Windows-Einstellungen unter *System → Ton → Eingabe* auftaucht und nicht stummgeschaltet ist. Danach genügt es meist, es einzustecken — Trinity probiert es alle paar Sekunden erneut. Mikrofon wechseln: Infobereich-Symbol → **„Einrichtung öffnen…“**.

**Das Modell wird nicht gefunden / „Modell qwen2.5:14b nicht gefunden“**
Das KI-Modell fehlt noch. In der Eingabeaufforderung `ollama pull qwen2.5:14b` ausführen. Trinity bemerkt es von selbst, ein Neustart ist nicht nötig.

**„Ollama nicht erreichbar“**
Ollama ist nicht gestartet oder hängt. Trinity versucht dann selbst, Ollama neu zu starten (Meldung „Ich starte es neu“). Klappt das nicht, starte **Ollama** über das Startmenü. Sobald es läuft, meldet Trinity sich von selbst — ein Neustart ist nicht nötig. Ist Ollama gar nicht installiert, sagt Trinity das und verweist auf „Ollama installieren“ in der Einrichtung. Solange nutzt Trinity Claude, *falls* du einen API Key eingegeben hast.

**„Das lokale Modell braucht länger als erwartet — ich wechsle auf Claude.“**
Das lokale Modell hat nicht innerhalb von 40 Sekunden geantwortet. Trinity sagt dir, wie es weitergeht: Mit Claude API Key springt Claude ein, ohne Key steht dort „Claude ist nicht eingerichtet — bitte versuch es gleich nochmal“. Meist liegt es daran, dass das Modell gerade erst geladen wird (siehe nächster Punkt).

**„Sprachausgabe dauert länger wegen CPU-Modus“**
Du hast XTTS als Stimme gewählt, aber es läuft ohne Grafikkarte-Unterstützung auf dem Prozessor. Der Text erscheint trotzdem sofort im Chat, nur die Stimme braucht ein paar Sekunden. Schneller geht es mit der Windows-Stimme: Infobereich-Symbol → **„Einrichtung öffnen…“** → Sprachausgabe.

**„Tageslimit für Claude API erreicht. Ich nutze nur noch lokale Modelle.“**
Das eingestellte Tagesbudget für Claude ist aufgebraucht. Trinity arbeitet mit den lokalen Modellen weiter; morgen ist Claude wieder verfügbar. Das Limit steht in `config\settings.json` unter `budget` → `daily_limit_usd`.

**Kosten anderer Cloud-Anbieter (OpenAI, Gemini, Groq …)**
Trinity zählt deren Tokens immer mit, kennt aber ihre Preise nicht (sie ändern sich, Gratis-Kontingente kosten nichts). Wer Kosten sehen will, trägt die Preise des Anbieters (US-Dollar je 1 Million Tokens) in `config\settings.json` unter `budget` → `prices` ein, z.B. `"prices": {"gemini": {"input_per_m": 0.3, "output_per_m": 2.5}, "openai/gpt-4o": {"input_per_m": 2.5, "output_per_m": 10}}` („anbieter/modell“ gilt vor „anbieter“). Dann erscheinen die Kosten im Wochenbericht, zählen ins Tagesbudget, und ist es aufgebraucht, pausiert auch dieser Anbieter bis morgen.
Das Gratis-Kontingent von Gemini ist ein Tageslimit je Modell (z.B. 20 Anfragen). Meldet Google, dass es aufgebraucht ist, fragt Trinity dieses Modell bis zum Reset (Mitternacht Pazifikzeit = 9:00 Uhr bei uns) nicht mehr an und antwortet lokal; das Models-Panel zeigt dann „Tageslimit — Pause bis 09:00“. Speichern im Models-Panel (z.B. nach einem Tarifwechsel) hebt die Pause sofort auf.

**Die erste Antwort dauert sehr lange**
Beim ersten Mal (und nach längerer Pause) muss das Modell erst geladen werden — das kann bis zu einer Minute dauern. Auch die Spracherkennung lädt beim allerersten Sprechen einmalig ca. 1,5 GB herunter. Danach geht es deutlich schneller.

**„Wenig freier Arbeitsspeicher“**
Das Standard-Modell braucht ca. 10 GB freien Arbeitsspeicher. Schließe andere große Programme (Browser mit vielen Tabs, Spiele). Reicht dein PC nicht aus, nutze ein kleineres Modell: `ollama pull qwen2.5:7b`, dann in `config\settings.json` mit einem Texteditor (Suchen & Ersetzen) alle `qwen2.5:14b` durch `qwen2.5:7b` ersetzen und Trinity neu starten. Der RAM-Schutz richtet sich nach der Modellgröße: ein kleineres Modell darf auch mit weniger freiem Speicher laden.

**„Deine config/settings.json ist kein gültiges JSON“ (roter Hinweis im Chat)**
Beim Bearbeiten von `config\settings.json` ist ein Komma oder ein Anführungszeichen verrutscht. Trinity läuft solange mit den Standardwerten und **überschreibt die Datei nie** (dein Key und deine Einstellungen bleiben, wie du sie hinterlassen hast). Öffne die Datei im Editor und korrigiere die Stelle: Jeder Eintrag außer dem letzten in einem Block braucht ein Komma dahinter, Texte stehen in "Anführungszeichen". Danach Trinity neu starten. Notfalls die Datei umbenennen — `start-trinity.bat` legt sie dann aus der Vorlage neu an (Einstellungen und Key sind dann weg).

**`install.bat` oder `start-trinity.bat` wird in der Eingabeaufforderung „nicht gefunden“**
Führe die Datei per **Doppelklick** aus, oder tippe `.\install.bat` (mit Punkt und Backslash davor).

## Was Trinity kann

- **Sprache:** Trinity hört dauerhaft zu, antwortet laut und lässt sich beim Sprechen unterbrechen — du kannst auch einfach „Hey Trinity, wer bist du?“ sagen.
- **Chat:** Du kannst Trinity im Fenster alles fragen, sie merkt sich Wichtiges über dich, schreibt Code und erledigt Kleinigkeiten am PC („Öffne Notepad“, „Wechsle zu …“, „Schließe Notepad“). Unter jeder Antwort steht klein, **welches Modell** geantwortet hat (`qwen2.5:14b · lokal` oder `claude-sonnet · API`) und **wie lang** die Antwort etwa war (`~240 Tokens`; fährst du mit der Maus darüber, siehst du zusätzlich, wie viele Tokens Frage und Gedächtnis dazu beigesteuert haben). Beides schaltest du im Panel **Settings** (linke Leiste) aus.
- **Apps öffnen und schließen:** „Öffne den Browser“ startet den Browser, den du im Panel **Settings** unter „Browser“ eingetragen hast (Name wie `edge` oder voller Pfad zur `.exe`). Ohne Eintrag nimmt Trinity **Chrome, sonst Brave, sonst Edge**. Webadressen („Öffne github.com“) gehen an deinen Standard-Browser — außer du hast `apps.browser` gesetzt. Bekannte Seiten gehen auch ohne Adresse („Mach YouTube auf“, „Öffne Netflix“); ein Name ohne Adresse, den Trinity nicht kennt, wird zu einer Websuche (DuckDuckGo, eine andere Suchmaschine unter `apps` → `search_url`, z. B. `https://www.google.com/search?q={query}`). „Schließe Chrome“ bittet die Fenster **höflich** zum Schließen (wie das ✕) und sagt dir ehrlich, was passiert ist: geschlossen, läuft gar nicht, oder noch offen, weil die App zum Beispiel nachfragt, ob du speichern willst. Trinity beendet nie ein Programm mit Gewalt und lässt Windows-Oberfläche, Eingabeaufforderungen und sich selbst in Ruhe.
- **Dateien einfügen:** Klick auf die **Büroklammer 📎** neben dem Eingabefeld, zieh Dateien ins Fenster oder füge sie mit **Strg+V** ein (bis zu 3 Dateien, je höchstens 20 MB). Dann deine Frage tippen („Was ist der dritte Punkt?“) oder einfach senden, dann fasst Trinity die Datei zusammen. Trinity liest Text- und Code-Dateien, **PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx)**, **Bilder** und **Audio-Dateien** (die schreibt sie lokal mit). Eingescannte PDFs ohne Text liest sie per Texterkennung über Gemini; Summen in Tabellen rechnet sie genau aus, statt zu schätzen. Auch im Dashboard (und damit vom Handy) gibt es die 📎-Taste. Kleine Dateien bleiben auf deinem PC, das lokale Modell liest sie. Große Dateien und Bilder gehen bereinigt zu **Gemini** (ohne Schlüssel, Pfade und Gedächtnis). Die Datei bleibt ein paar Fragen lang im Gespräch, angezeigt als „im Gespräch“ über dem Eingabefeld; mit ✕ nimmst du sie heraus. In Chatverlauf und Logs steht nur der Dateiname, nie der Inhalt. Video, Archive (.zip), Programme und alte Office-Formate (.doc, .xls) liest Trinity nicht und sagt dir das. Einstellungen: `config\settings.json` unter `attachments`.
- **Oberfläche („Werkbank“):** Links stehen die Bereiche (Übersicht, Agenten, Aufgaben, Workflows, Modelle & Verbrauch, Verlauf, Marktplatz, Einstellungen), in der Mitte das Gespräch.
  - **Inbox (rechts oben):** sammelt alles, was auf dich wartet: Freigaben, Rückfragen zu Zielen, hängende oder fehlgeschlagene Aufgaben. „Öffnen“ springt dorthin, wo du heute entscheidest; die Inbox selbst hat keine Ja/Nein-Knöpfe.
  - **Kontext-Leiste oben:** **Personal** und **Work · Mock**. Work ist nur eine Vorschau mit Beispiel-Einträgen. Gespräche laufen nur in Personal, und Trinity startet immer in Personal.
  - **Strg+K** öffnet die Befehlspalette: tippen filtert, ↑/↓ wählt, Enter führt aus, Esc schließt.
  - **Farben:** Standard ist „Nocturne“ (Blau-Lila). Das bisherige Kupfer heißt „Titanium Copper“ und ist unter **Settings → Aussehen** wählbar.
- **Observability-Prototyp:** `prototypes\observability\index.html` per Doppelklick öffnen. Er zeigt, wie Private- und Enterprise-Übersicht aussehen könnten, nur mit erfundenen Beispiel-Daten und ohne Verbindung zu Trinity.
- **Builder:** Mit **Alt+B** (oder dem Tab „Build“ oben) zeigt Trinity als Bauplan, aus welchen Teilen sie besteht und was gerade arbeitet — Blöcke lassen sich verschieben, Dienste an- und abschalten.
- **Dashboard:** Im Browser unter [http://localhost:8090](http://localhost:8090) siehst du Status und kannst mit Trinity schreiben — standardmäßig nur an diesem PC.
- **Langzeit-Ziele:** „Neues Ziel: in einem Jahr einen Halbmarathon laufen“ — Trinity zerlegt das Ziel in Teilziele, prüft es regelmäßig im Hintergrund und schlägt dir jeweils **einen** konkreten nächsten Schritt vor (Recherche, Lernen, Notiz oder Aufgabe). Umgesetzt wird nur, was du genehmigst — im Ziele-Panel (linke Leiste), per Telegram-Knopf oder mit „genehmige den Vorschlag“. Die Ziele liegen im Obsidian-Vault unter `Ziele\`; Teilziele kannst du dort auch direkt abhaken. Findet eine Recherche keine passende Quelle, steht in der Notiz offen „Keine Quellen gefunden — nur Einschätzung“ statt erfundener Belege.
- **Gründlich nachdenken:** „Denk gründlich nach: Wärmepumpe oder Pellets?“ — mehrere Modelle arbeiten zusammen (eins plant, eins antwortet, eins prüft). Das dauert ein, zwei Minuten; Trinity meldet sich mit dem Ergebnis. Die angezeigte Note vergibt das prüfende Modell — sie senkt das Fehlerrisiko, ist aber keine Garantie. Stehen Zahlen in der Frage, rechnet ein zweiter Prüfdurchgang jede Zahl der Antwort nach und schickt sie bei einem Fehler zur Überarbeitung (abschaltbar mit `fugu.ensemble.number_check: false`); bei wichtigen Rechnungen trotzdem selbst nachrechnen.
- **Erweiterungen (Panel „Add-ons“ in der linken Leiste):** Kleine Ergänzungen ohne eigenen Code, je ein Ordner unter `extensions\<id>\` mit einer `manifest.json`.
  - Drei Arten: **Aussehen** (`theme.json`, Farben der Oberfläche), **Verhalten** (`profile.md`, ein kurzer Stil-Hinweis für lokale Antworten, höchstens 600 Zeichen) und **Skill** (`skill.json`, Stichwörter plus feste Antwort oder Vorlage für das lokale Modell).
  - Vor dem Aktivieren zeigt das Panel Beschreibung, Herkunft und Rechte. Netz- und Datenzugriffe gibt es nicht.
  - Ändert sich eine Erweiterung, ist sie aus, bis du sie neu freigibst. Löschen verschiebt sie nach `extensions\.trash\`.
  - Eingebaute Befehle gehen immer vor. Abschalten: `extensions.enabled: false` oder der Schalter im Settings-Panel.
- **Trinity Personal (Prototyp, seit 2026-11-22):** Alles läuft lokal. Die Befehle im Chat gibt es nur auf Deutsch.
  - **Fakten im Panel Memory:** Jeder Fakt hat Status, Datenklasse, Gültigkeit und Verlauf. Du kannst ihn bestätigen, ändern und mit „Zurück“ die alte Fassung holen. Löschen entfernt ihn auch aus dem Suchindex.
  - **Lebensbereiche:** Im Panel Memory legst du Bereiche wie Familie oder Gesundheit an, neben Personal | Work wählst du den Bereich. Sitzungen und Fakten bleiben je Bereich getrennt. Ein Bereich gibt keine Rechte.
  - **Hinweise im Panel Meldungen:** Jeder proaktive Hinweis nennt Auslöser und Grundlage. Dort stellst du Pause, Ruhezeit, Höchstzahl pro Tag und stumme Themen ein und meldest zurück: hilfreich, unnötig oder falsch.
  - **Datenübersicht im Panel Privacy:** Speicherorte (abgeleitete Daten markiert), Übertragungen nach außen der letzten 30 Tage und aktive Freigaben mit Datum.
  - **Entscheidungs-Akte:** „Neue Entscheidung: Soll ich …?“ legt eine Akte in `Entscheidungen/` an. „Meine Entscheidung ist: …“ trägt die Wahl mit Prüfdatum ein, Standard 90 Tage.
  - **Ziele:** Im Panel Ziele gibt es Art (Langzeit-Ziel, Projekt, Routine), Fristen, Annahmen, Risiken, Blocker, Abschluss mit Fazit und ein Archiv.
  - **Wissenszentrale im Panel Memory:** Ordner oder Dateien aus freigegebenen Ordnern als Quellen eintragen, einlesen und durchsuchen. Trinity liest nur, ändert und sendet nichts. Im Chat: „Durchsuche meine Dokumente nach …“.
  - **Lernen (neues Panel):** Lernziele mit Profil, Plan und Karten zum Wiederholen in Abständen. Im Chat: „Neues Lernziel: …“ und „Was soll ich heute wiederholen?“.
  - **Zeitleiste (neues Panel):** Ziele, Entscheidungen und Lernziele über die Zeit, sobald du diese Quellen dort freigibst. Dazu Versionen mit Vergleich und Szenarien A und B. Im Chat: „Zeig mir meine Zeitleiste“.
  - **Zusammenhänge (neues Panel):** Welche Ziele, Entscheidungen und Lernziele zusammenhängen, jede Beziehung mit der Datei, in der sie steht. Es gilt dieselbe Freigabe wie bei der Zeitleiste.

  Beispiel für einen Skill (`extensions\kaffee\manifest.json` plus `skill.json`):

  ```json
  {"id": "kaffee", "name": "Kaffeepause", "version": "1.0.0", "origin": "self", "type": "skill",
   "description": "Erinnert an die Pause", "permissions": ["intent.keywords"], "data_access": [], "network": [], "depends": []}
  ```
  ```json
  {"keywords": ["kaffeepause"], "answer": "Zeit für einen Kaffee — fünf Minuten weg vom Bildschirm."}
  ```

  Mit `"prompt": "… {text} …"` statt `"answer"` antwortet das lokale Modell mit der Vorlage. Dafür braucht der Skill zusätzlich das Recht `"model.local"`.
  Mit `"action": "research"` oder `"action": "weather"` (optional `"query": "… {text} …"`) nutzt ein Skill Trinitys Recherche oder Wetterdienst. Das braucht das Recht `"service.research"` bzw. `"service.weather"`. Nach außen geht dann nur die Suchfrage bzw. der Ort.
- **Trinity lernt, welches Modell wofür am besten ist:** Unter jeder Antwort kannst du mit 👍/👎 bewerten. Daraus (und aus Korrekturen wie „nein, das stimmt nicht“) lernt ein kleiner Router, welches Modell welche Art Frage am besten beantwortet. Er beobachtet zunächst nur („Schatten“-Modus); im Models-Panel siehst du, was er gelernt hat, und kannst ihn aktiv schalten.
- **Eigenes Wallet für Aufgaben, die Geld kosten** (im Standard aus, nur ab 18): Links **„Wallet“** → „Wallet anlegen“. Die 12 Wiederherstellungs-Wörter erscheinen **nur einmal** — schreib sie auf Papier. Aufladen machst du selbst: USDC (Netz Base) an die angezeigte Adresse, für Überweisungen etwas ETH für Gebühren.
  - **Vor jeder Zahlung fragt Trinity** (Hinweis mit „Ja“/„Nein“ im Chat und in Telegram). Ohne Antwort wird nicht gezahlt.
  - **Ohne Rückfrage** nur aus einem **Budget**, das du einem Ziel gibst (Panel „Ziele“ → „Budget setzen“, oder im Chat „Neues Ziel: …, du darfst dafür bis 10 € ausgeben“ und dann bestätigen), nur an **freigegebene Empfänger** und innerhalb deiner **Grenzen** (Vorgabe 5 € je Zahlung, 20 € am Tag, 50 € im Monat, änderbar). Jede Zahlung meldet Trinity sofort.
  - **Wege:** Dienste mit Bezahl-Schnittstelle (x402, z. B. bezahlte Quellen bei der Recherche), „Zahle 2 USDC an 0x… für …“, und mit deiner eigenen virtuellen Karte aus der Bank-App (Limit dort einstellen) „Kaufe https://shop.de/kasse für 12,50 € für …“ — nur auf freigegebenen Shops, die Bestätigung machst du in der Bank-App. Sonst bereitet Trinity den Kauf nur vor.
  - **„Wallet sperren“** im Panel stoppt alle Zahlungen sofort.
- **Tageszyklus — arbeiten, Standby, schlafen:** Nach 15 Minuten ohne Nutzung geht Trinity in den Standby: Sie entlädt die Modelle (spart Strom und Grafikspeicher) und prüft alle 15 Minuten einmal alles (Modell-Dienst, Gedächtnis-Ordner, Speicherplatz, Arbeitsspeicher, Schlüsselspeicher). Ein Problem meldet sie einmal. Höchstens einmal am Tag schläft sie: nachts zwischen 2 und 5 Uhr nach 30 Minuten Ruhe, sonst nach 3 Stunden ohne Nutzung, oder wenn du „Geh schlafen“ sagst. Im Schlaf geht sie, nur lokal, ihre Fakten durch: Doppeltes fliegt raus, Veraltetes korrigiert sie, aber nur mit einem wörtlichen Beleg aus euren Gesprächen. Dazu notiert sie, wo sie danebenlag, und neue Schlüsse als „Einschätzung“ (nie als Fakt). Den Bericht findest du im Panel **„Schlaf“** und im Gedächtnis-Ordner unter `Schlaf/`; jede Korrektur lässt sich dort einzeln zurücknehmen. Jede Eingabe weckt sie sofort.
- **Erinnerung an frühere Tage:** Fragst du „Was hatten wir letzte Woche über … gesagt?“, sucht Trinity in den früheren Sitzungen und Notizen deines Gedächtnisses und nennt das Datum. Die Suche läuft auf diesem PC mit dem kleinen Modell `qwen3-embedding:0.6b` (0,6 GB, im Panel **Models** unter „Gedächtnis-Suche lokal“ laden). Dasselbe Modell braucht Trinity, um ihren eigenen Code zu kennen.
- **Weitere Sprachen:** Unter **Settings → Sprachen und Stimmen …** wählst du, in welchen Sprachen Trinity dich erkennt und antwortet (gesprochen und getippt), und lädst dazu je Sprache eine lokale Stimme (ca. 67 MB). Es gibt 32 Sprachen, von Albanisch bis Vietnamesisch, alle mit Stimmen, die auch kommerziell genutzt werden dürfen. Ohne geladene Stimme antwortet Trinity in der Sprache als Text. Weniger gewählte Sprachen heißt weniger Verwechslungen bei kurzen Sätzen.
- **Junior-Modus (unter 18):** Wer im Setup „jünger als 18“ wählt, bekommt Trinity mit Schutzregeln und ohne Wallet, Entwicklermodus und Selbstentwicklung. Unter 16 braucht es die Einwilligung eines Elternteils und eine Eltern-PIN. Unter **Settings → Junior-Modus …** wählen Eltern mit der PIN die Module (Bilder, Erweiterungen, Recherche) und sehen eine Nutzungsübersicht mit Zahlen, nie mit Gesprächen. Das Alter ist eine Selbstauskunft, und der Modus ist noch nicht rechtlich und fachlich geprüft.
- **Erweiterung auf Wunsch:** „Bau dir eine Erweiterung, die mir bei ‚Goldpreis‘ den aktuellen Goldpreis sucht“ — Trinity entwirft daraus einen Skill aus festen Bausteinen (Recherche, Wetter, Text nach Anleitung, feste Antwort), prüft ihn und legt ihn dir zur Genehmigung vor. PC-Steuerung und eigener Programmcode gehen so nicht.
- **Lokale Laufzeit:** Unter **Models → Lokale Laufzeit** siehst du, welche Version von Ollama läuft und welche Grafikkarte erkannt ist. Dort steht auch, wie viel Grafik-, Arbeits- und Festplattenspeicher belegt bzw. frei ist. Zu jedem installierten Modell zeigt Trinity, ob es in den Grafikspeicher passt, nur teilweise oder gar nicht.

## Was noch nicht geht

- **Deep Local (große lokale Modelle über Grafik-, Arbeitsspeicher und SSD):** ist ein Prototyp und standardmäßig aus. Zum Einschalten setzt du in `config/settings.json` `deep_local.enabled` auf `true` und unter `deep_local.model` ein installiertes Ollama-Modell. Dann startest du im Chat mit „Mit Deep Local: …“ oder „Frag das große lokale Modell …“. Vorher prüft Trinity den Speicher. Den Plan siehst du unter **Models → Lokale Laufzeit**: ganz im Grafikspeicher, aufgeteilt auf Grafik- und Arbeitsspeicher oder teilweise von der SSD gelesen, mit geschätzter Geschwindigkeit. Passt das Modell nicht, startet Trinity nicht. Läuft ein Spiel, wartet die Antwort. Startet ein Spiel mitten in der Antwort, bricht Trinity ab und fängt danach neu an. Danach gibt Trinity den Speicher wieder frei. Die Geschwindigkeiten sind Schätzungen. Der Weg über die SSD ist noch nicht an einem echten, zu großen Modell gemessen.
- **XTTS-Stimme:** läuft nur über den Prozessor und braucht dadurch mehrere Sekunden pro Satz (die Windows-Stimme ist Standard). Der Text erscheint trotzdem sofort im Chat.
- **Dashboard-Login per Fingerabdruck:** funktioniert nur an diesem PC (localhost), nicht vom Handy. Vom Handy nur mit PIN — und nur, wenn du den Zugriff im Netzwerk bewusst freischaltest.
- **E-Mail (Gmail) und Tagesbriefing:** noch nicht eingerichtet.
- Trinity läuft nur unter **Windows**.

## Datenschutz und Lizenzen

- **`DATENSCHUTZ.md`** sagt, welche Daten auf deinem PC liegen und was wann an wen geht. Es ist ein Entwurf, noch nicht rechtlich geprüft.
- **Backup:** Unter **Privacy → Backup und Wiederherstellung** sicherst du Vault, Gedächtnis, Erweiterungen und Einstellungen in eine ZIP-Datei (ohne Keys und PIN), prüfst sie und spielst sie zurück, auch auf einem anderen Rechner. Format und Grenzen: `docs/product/backup-format.md`.
- **Memory Explorer:** Im Panel **Memory** siehst du, was Trinity über dich gespeichert hat: Notizen nach Ordner, durchsuchbar, mit Herkunft, Datum und ob sie in Antworten einfließen, dazu jeden Fakt einzeln. Hinweise zeigen doppelte Fakten, mögliche Widersprüche und Veraltetes. Fakten korrigierst du direkt dort. Löschen geht nur nach Rückfrage, und nur für Sitzungen, Projekte, Entscheidungen, FAQs, Recherchen und Schlafberichte; `identity.md` und die laufende Sitzung bleiben. Gelöschtes fällt sofort aus der Erinnerung an frühere Tage. Kopien in Backups, alten Sitzungsprotokollen und im Gesprächsprotokoll nennt die Rückfrage, sie bleiben bestehen. Ausschalten: `memory_explorer.enabled`.
- **Agenten und Policy Engine:** Im Panel **Agenten** siehst du jeden Agenten mit seinem Vertrag: Stufen, Modelle, Werkzeuge, Gedächtnisbereiche, Grenzen und wobei er dich vorher fragt. „Testen“ zeigt, was die Policy Engine ihm wirklich erlaubt. Eigene Agenten legst du dort an. Sie starten pausiert, jede Änderung wird eine neue Version, die du wiederherstellen kannst, dazu Duplizieren, Exportieren und Importieren. Verträge ändern kannst nur du, nie Trinity oder ein Agent. Eingebaute Agenten sind nur lesbar. Eigene Agenten starten auf Knopfdruck oder nach ihrem Zeitplan. Nach jedem Lauf prüft Trinity die feste Abnahme aus dem Vertrag (Länge, Wörter, JSON). Die letzten 20 Läufe stehen im Laufprotokoll auf der Karte, ohne Ergebnistext (`memory/agent_runs.json`, abschaltbar: `agents.run_log_enabled`). Darunter steht das Audit-Protokoll (`logs/audit.jsonl`): jede Entscheidung der Policy Engine, ohne Inhalte, nur Anhängen. Eine eigene Liste zeigt die Schlüsselzugriffe: welcher Dienst welchen Schlüssel gelesen, gespeichert oder gelöscht hat, nie den Wert. Lesen steht höchstens einmal je Stunde da. Ausschalten der Verwaltung: `agents.enabled`. Die Policy Engine selbst bleibt immer an.
- **`THIRD_PARTY_NOTICES.md`** listet die Lizenzen aller mitgelieferten Pakete, Modelle und Schriften.
- **Lizenz:** Trinity steht unter der **Apache-2.0-Lizenz** (siehe [LICENSE](LICENSE)).

## Für Fortgeschrittene

Manueller Start (zwei getrennte Eingabeaufforderungen im Trinity-Ordner):

```
venv\Scripts\activate
python -m backend.run_supervised
```

```
cd electron
npm start
```

Das Backend wird **immer** über `python -m backend.run_supervised` gestartet — dieser Startweg startet es nach einem Absturz automatisch neu (nach 3 Sekunden, höchstens 5 Versuche, danach Benachrichtigung per Telegram, falls eingerichtet). Alle Einstellungen stehen in `config\settings.json` (wird beim ersten Start aus `config\settings.example.json` angelegt und nie weitergegeben). Einrichtungsassistent erzwingen: `npm start -- --setup` im Ordner `electron`.

**Colibri (sehr großes Modell, optional):** [Colibri](https://github.com/JustVugg/colibri) lässt GLM-5.2 (744 Milliarden Parameter) ohne Grafikkarte laufen, indem es die Experten von der SSD streamt — sehr langsam, aber für Fragen ohne Zeitdruck. GLM-5.2 braucht ~372 GB freien Platz auf einer schnellen NVMe-SSD und mindestens 16 GB RAM (24 GB empfohlen). In `config\settings.json` unter `colibri`: `enabled: true`, `base_url` (Standard `http://127.0.0.1:8000`; darf auch ein anderer Rechner im Netz sein, auf dem `coli serve --model <ordner> --host 0.0.0.0` läuft) und — wenn Trinity den Server selbst starten soll — `auto_start: true`, `binary_path` (Pfad zu `coli.cmd`) und `ssd_path` (Modellordner). Danach: „Frag das große Modell: …“. Für Ziele lässt sich Colibri mit `"goal_planning": {"provider": "colibri"}` unter `llm_routing` nutzen.

**Wikipedia & Co. (Lernen, Recherche):** Trinity fragt Wikipedia, Stack Overflow und arXiv über deren offizielle Schnittstellen ab und schickt dabei keine persönlichen Angaben mit. Wikimedia drosselt Programme ohne Kontaktangabe allerdings stärker; wer möchte, trägt unter `learn` → `contact` eine Web- oder E-Mail-Adresse ein, die dann im User-Agent mitgeschickt wird. Wird trotzdem gedrosselt, wartet Trinity kurz und versucht es erneut.

Technische Details, Architektur und Entwicklungsstand: [CLAUDE.md](CLAUDE.md) und [STATUS.md](STATUS.md).
