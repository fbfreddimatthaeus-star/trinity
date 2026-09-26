# Trinity — Beta-Testplan

Danke, dass du Trinity testest! Dieser Plan führt dich durch **10 Fälle**. Jeder Fall sagt dir, **was du tust**, **was du sehen und hören solltest** und **wann er als bestanden gilt**. Rechne mit ca. 70–100 Minuten. Du musst nichts programmieren — wo eine Datei bearbeitet werden soll, reicht der Windows-Editor (Notepad).

Es geht nicht darum, dass alles klappt, sondern dass wir erfahren, **wo es hakt**. Wenn etwas anders aussieht als beschrieben: Screenshot machen und uns schicken (siehe unten).

---

## Vorbereitung

| Was | Warum |
|---|---|
| Windows 10 oder 11, ca. 15 GB freier Speicherplatz | Trinity, KI-Modell und Sprachpakete |
| Mindestens 16 GB Arbeitsspeicher (das Standard-Modell braucht ca. 10 GB **frei**) | sonst meldet Trinity „Wenig freier Arbeitsspeicher“ oder „Zu wenig freier Arbeitsspeicher …“. Das ist kein Fehler, sondern der eingebaute Schutz — bitte trotzdem notieren, wenn es bei dir passiert |
| [Ollama](https://ollama.com/download) installiert und `ollama pull qwen2.5:14b` ausgeführt (ca. 9 GB) | das lokale KI-Modell |
| Ein Mikrofon (optional, siehe Fall 6) | zum Sprechen mit Trinity |
| Ein **frisch entpackter Ordner** für Fall 1, z. B. `C:\Trinity Test` (mit Leerzeichen — das ist Absicht) | wir testen die Installation von null |
| Internetverbindung beim **allerersten** Start (Fall 10) | Trinity lädt sich dann einmalig ein ca. 470 MB großes Sprachmodell herunter, mit dem sie ihren eigenen Code durchsuchbar macht — danach läuft das offline weiter, genau wie beim XTTS-Sprachmodell |

**Notiere dir vorab:** Windows-Version, Arbeitsspeicher, Grafikkarte, ob du einen Claude-API-Key hast.

**Wenn du `config\settings.json` bearbeitest** (Fälle 3, 7, 8 und 10): nur die Werte ändern, Anführungszeichen und Kommas stehen lassen. Erscheint danach im Chat ein roter Hinweis **„Deine config/settings.json ist kein gültiges JSON …“**, ist beim Bearbeiten etwas verrutscht — das ist kein Fehler von Trinity. Sie überschreibt die Datei nicht; korrigiere die Stelle und starte neu.

## Was du uns schickst

- Die ausgefüllte Tabelle unten (✔ bestanden / ✘ nicht bestanden + ein Satz).
- Bei ✘: einen **Screenshot** und die Dateien `logs\trinity.log` und `logs\supervisor.log` aus dem Trinity-Ordner (die letzten ca. 200 Zeilen genügen).
- **Schicke niemals `config\settings.json`** — dort steht ein eventueller API-Key drin.

## Übersicht

| # | Fall | Ergebnis | Notiz |
|---|---|---|---|
| 1 | Frische Installation | ☐ | |
| 2 | Einrichtungsassistent und Begrüßung | ☐ | |
| 3 | Falscher API-Key | ☐ | |
| 4 | Ollama nicht erreichbar | ☐ | |
| 5 | Backend-Absturz | ☐ | |
| 6 | Kein Mikrofon | ☐ | |
| 7 | Erste Unterhaltung | ☐ | |
| 8 | Builder (Win+B) | ☐ | |
| 9 | Dashboard (localhost:8090) | ☐ | |
| 10 | Trinity kennt sich selbst (Codebase-Wissen) | ☐ | |

> **Gute Reihenfolge:** 1 → 2 → 7 (damit Trinity einmal richtig läuft), dann 10, 8 und 9, danach die „Störungs-Fälle" 3, 4, 5, 6.

> **Zwei Fenster, nicht verwechseln:** Beim Start öffnen sich das schwarze Fenster **„Trinity Backend"** (läuft im Hintergrund, bitte offen lassen — dort stehen Meldungen) und das eigentliche **Trinity-Fenster** (blau leuchtend, mit Kugel/Wellenform und Chat).

---

## Fall 1 — Frische Installation

**Ziel:** Von einem leeren Ordner zu einem startbereiten Trinity — ohne Vorkenntnisse.

**Schritte**
1. Entpacke Trinity in einen neuen Ordner (z. B. `C:\Trinity Test`).
2. **Doppelklick auf `install.bat`.** (In einer Eingabeaufforderung müsstest du `.\install.bat` tippen — Doppelklick ist einfacher.)
3. Warte. Kurz vor Schluss fragt das Fenster nach den **optionalen Paketen** (ca. 2 GB) — für diesen Test mit **J** beantworten (sonst fehlt in Fall 10 das Code-Wissen). Das dauert je nach Internet **5–20 Minuten** (Python-Pakete ca. 0,5 GB Kern + ca. 2 GB optional, Oberfläche ca. 130 MB).
4. Danach **Doppelklick auf `start-trinity.bat`.**
5. *(Optional)* Führe `install.bat` ein zweites Mal aus.

**Das solltest du sehen**
- Ein Fenster „TRINITY - Installation" mit den Schritten `[1/4] Suche Python …`, `[2/4] Suche Node.js …`, `[3/4] Suche Ollama …`, `[4/4] Richte Trinity ein …` und jeweils „gefunden: …".
- Am Ende: **„Installation abgeschlossen. Starte Trinity mit start-trinity.bat"**.
- Nach `start-trinity.bat`: zwei neue Fenster (Backend und Trinity). Das Trinity-Fenster zeigt zuerst eine **leuchtende Kugel mit „Trinity startet..."**, dann erscheint der Einrichtungsassistent (Fall 2).
- Kurz vor Schluss die Frage „Jetzt mitinstallieren [J,N]?“ — ohne Antwort geht es nach 30 Sekunden mit N weiter.
- Beim zweiten `install.bat`-Lauf: „schon vorhanden" und **keine** erneute lange Installation.

**Bestanden, wenn** kein `[FEHLER]` erscheint und nach `start-trinity.bat` der Einrichtungsassistent öffnet, ohne dass du etwas in der Eingabeaufforderung tippen musstest.

**Wenn nicht:** den `[FEHLER]`-Text abfotografieren; bei Problemen mit „Oberfläche" zusätzlich `logs\install-electron.log`.

---

## Fall 2 — Einrichtungsassistent und Begrüßung

**Ziel:** Die Ersteinrichtung ist verständlich, und Trinity begrüßt dich — **genau einmal**.

**Schritte** (Der Assistent öffnet sich beim allerersten Start von selbst.)
1. **Schritt 1 „Claude API Key":** Lass das Feld leer und klicke **„Ohne Key fortfahren"** (der Key ist freiwillig; Trinity läuft auch rein lokal).
2. **Schritt 2 „Mikrofon":** Im Dropdown erscheinen deine Mikrofone. Wähle deins (im Zweifel „Standard-Mikrofon").
3. **Schritt 3 „Gedächtnis-Ordner":** Übernimm den Vorschlag `C:\trinity-vault` und klicke „Weiter".
4. **Schritt 4 „Sprachausgabe":** „Windows-Stimme (Standard)" lassen → „Fertig".
5. Trinity startet kurz neu. Warte, bis das Trinity-Fenster mit dem Chat da ist.
6. Schließe alles (Infobereich-Symbol → Rechtsklick → „Beenden", Fenster „Trinity Backend" schließen) und starte **erneut** mit `start-trinity.bat`.

**Das solltest du sehen und hören**
- Nach „Fertig": „Einrichtung gespeichert — Trinity startet kurz neu…", dann Ladebildschirm, dann der Chat.
- Eine **Begrüßung**, gesprochen und im Chat: *„Hey, ich bin Trinity. Du kannst mich mit Win+J aktivieren oder einfach sprechen wenn das Mikrofon aktiv ist."*
- Darunter eine Übersicht mit vier Zeilen — **Voice, Builder, Dashboard, Vision** — jeweils mit **grünem Punkt** (läuft) oder **grauem Punkt** (läuft nicht, mit Grund, z. B. „Vision — deaktiviert" oder „LLaVA nicht installiert"). Ein grauer Punkt ist kein Fehler, nur ehrlich.
- Zum Schluss: *„Sag mir einfach was du brauchst."*
- Beim **zweiten Start** (Schritt 6): **kein** Assistent und **keine** Begrüßung mehr.

**Bestanden, wenn**
- alle vier Schritte ohne Fehlermeldung durchlaufen,
- der Ordner `C:\trinity-vault` existiert und darin eine Datei `identity.md`,
- die Begrüßung erscheint **und** gesprochen wird — aber nur beim ersten Mal,
- der Assistent und die Begrüßung beim zweiten Start nicht wiederkommen.

**Zusatz:** Infobereich-Symbol → Rechtsklick → **„Einrichtung öffnen…"** öffnet den Assistenten erneut (nur die Schritte, die du noch nicht selbst angepasst hast).

---

## Fall 3 — Falscher API-Key

**Ziel:** Ein ungültiger Key führt zu einer verständlichen Meldung, nicht zu einem Absturz.

**Teil A — im Assistenten**
1. Infobereich-Symbol → Rechtsklick → **„Einrichtung öffnen…"**.
2. In Schritt 1 trage `sk-ant-falscher-key-123` ein und klicke „Weiter".

**Das solltest du sehen (Teil A):** erst „Prüfe Key bei Anthropic…", dann in Rot: **„Der Key wird von Anthropic nicht akzeptiert. Bitte prüfe ihn."** Du kommst nicht weiter, außer du löschst den Key und klickst „Ohne Key fortfahren". *(Ohne Internet stünde dort stattdessen „Der Key konnte nicht geprüft werden (keine Internetverbindung?). Du kannst ihn trotzdem speichern." mit einem Knopf „Trotzdem speichern".)*

**Teil B — im Chat** *(optional, für Fortgeschrittene)*
1. Beende Trinity. Öffne `config\settings.json` mit Notepad, suche `"api_key"` unter `"anthropic"` und trage dort `sk-ant-falscher-key-1234567890` ein. Speichern.
2. Beende Ollama (siehe Fall 4, Schritt 2), damit Trinity Claude fragen *muss*. Starte Trinity und schreibe „Hallo".

**Das solltest du sehen (Teil B):** im Chat eine Meldung **„Der API Key wird von Anthropic nicht akzeptiert. Bitte prüfe ihn im Setup."** mit einem Knopf **„Setup öffnen"**. Ein Klick darauf öffnet den Assistenten bei Schritt 1.
*Danach den Key wieder entfernen (Feld leeren) und Ollama wieder starten.*

**Bestanden, wenn** die Meldungen so oder sehr ähnlich erscheinen, Trinity nicht abstürzt und ohne Key weiter lokal antwortet.

---

## Fall 4 — Ollama nicht erreichbar

**Ziel:** Fällt das lokale KI-Modell aus, erklärt Trinity das — und erholt sich von selbst.

**Schritte**
1. Trinity läuft, Ollama läuft. Stelle eine Frage → es kommt eine Antwort.
2. **Beende Ollama:** Kleines Lama-Symbol im Infobereich → Rechtsklick → **„Quit Ollama"**.
3. Warte **bis zu einer Minute** (Trinity prüft jede Minute).
4. Schreibe „Hallo" in den Chat.
5. **Starte Ollama wieder** (Startmenü → Ollama). Warte bis zu einer Minute.
6. Stelle noch eine Frage.

**Das solltest du sehen**
- Nach spätestens ca. einer Minute im Chat (gestrichelte Meldung): **„Ollama nicht erreichbar — lokale Modelle deaktiviert, und es ist kein API Key hinterlegt. Bitte Ollama starten oder im Setup einen Key eingeben."** *(Mit eingetragenem Key stattdessen: „… nutze Claude API als Fallback".)*
- Auf „Hallo": **„Ollama läuft nicht und es ist kein API Key hinterlegt — ich kann gerade nicht antworten. Bitte Ollama starten oder im Setup einen Key eingeben."** — **nicht** „keine Verbindung zu Claude".
- Nach dem Start von Ollama: **„Ollama ist wieder erreichbar — lokale Modelle sind aktiv."**, und die nächste Frage klappt **ohne** Neustart von Trinity.

**Bestanden, wenn**
- keine Fehlermeldung mit Codes oder Stacktraces erscheint,
- Trinity nicht abstürzt,
- die Meldung von selbst verschwindet, sobald Ollama wieder läuft,
- **Gedächtnis bleibt sauber:** In `C:\trinity-vault\Fakten\trinity-fakten.md` steht **kein** Satz wie „Entschuldige, ich habe gerade keine Verbindung zu Claude." (Ein früherer Fehler hatte solche Sätze als „Fakten" gespeichert.)

**Zusatz (optional):** Fehlt das Modell (`ollama list` zeigt `qwen2.5:14b` nicht), lautet die Meldung: **„Modell qwen2.5:14b nicht gefunden. Bitte `ollama pull qwen2.5:14b` ausführen."** — nur testen, wenn du das Modell notfalls neu laden kannst.

---

## Fall 5 — Backend-Absturz

**Ziel:** Stürzt der Hintergrundteil ab, startet er von selbst wieder — und wenn das nicht hilft, gibt es einen Neustart-Knopf.

**Teil A — einmaliger Absturz**
1. Trinity läuft. Öffne **PowerShell** (Startmenü → „PowerShell", kein Administrator nötig).
2. Füge diese eine Zeile ein und drücke Enter (sie beendet nur Trinitys Hintergrundteil, wie ein Absturz):
   ```
   Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*backend.main*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
   ```
3. Beobachte das Fenster „Trinity Backend" und das Trinity-Fenster.

**Das solltest du sehen:** Im Fenster „Trinity Backend" Zeilen wie *„backend.main beendet mit Exit-Code … nach …s"* und *„Absturz 1/5 — Neustart in 3s..."*. Im Trinity-Fenster kurz das Banner **„Trinity Backend startet noch... bitte warte kurz."**, nach wenigen Sekunden wieder **„VERBUNDEN"**. Der Chat funktioniert wieder.

**Teil B — Dauer-Absturz** *(optional)*
1. Wiederhole den PowerShell-Befehl **6-mal** hintereinander, jedes Mal ca. 5 Sekunden nachdem Trinity wieder verbunden ist.
2. Warte eine Minute.

**Das solltest du sehen:** Im Fenster „Trinity Backend": *„Aufgegeben nach 6 Abstürzen in Folge."* Im Trinity-Fenster nach ca. einer Minute: **„Trinity antwortet nicht. Versuche neu zu starten."** mit einem Knopf **„Neustart"**. Ein Klick darauf startet Trinity neu („Trinity wird neu gestartet…"), danach ist alles wieder da.

**Bestanden, wenn** Teil A ohne dein Zutun nach spätestens ca. 15 Sekunden wieder läuft, und (Teil B) der Neustart-Knopf Trinity zurückholt.

---

## Fall 6 — Kein Mikrofon

**Ziel:** Trinity ohne Mikrofon läuft ruhig weiter, sagt es dir **laut und im Chat**, und erholt sich, sobald ein Mikrofon da ist.

**Teil A — kein Mikrofon**
1. Beende Trinity komplett (Infobereich → „Beenden", Fenster „Trinity Backend" schließen).
2. **Deaktiviere dein Mikrofon:** Windows-Einstellungen → System → Ton → Eingabe → dein Mikrofon → „Deaktivieren" (oder USB-Mikrofon abziehen). Bei mehreren Eingabegeräten alle deaktivieren.
3. Starte Trinity mit `start-trinity.bat`.
4. Warte ca. 30 Sekunden. Schreibe dann „Hallo" in den Chat.
5. Klicke oben links auf **„MIKROFON KALIBRIEREN"**.
6. **Aktiviere das Mikrofon wieder** (Einstellungen → „Aktivieren"). Warte ca. 15 Sekunden — ohne Neustart.

**Das solltest du sehen und hören**
- Im Chat: **„Kein Mikrofon erkannt. Bitte Mikrofon anschließen und Trinity neu starten."**
- Zusätzlich **gesprochen** (Windows-Stimme): *„Kein Mikrofon gefunden. Bitte prüfe deine Audio-Einstellungen."* — **einmal**, nicht ständig wiederholt.
- Der Status bleibt „IDLE"; das Fenster „Trinity Backend" läuft **nicht** wild voll; der PC bleibt ruhig (kein Lüfter-Hochdrehen).
- „Hallo" im Chat wird normal beantwortet (Text geht auch ohne Mikrofon).
- Bei „MIKROFON KALIBRIEREN": eine verständliche Meldung („Kalibrieren geht nur mit Mikrofon. …") statt Stille.
- Nach dem Reaktivieren: **„Mikrofon erkannt — ich höre wieder zu."**

**Teil B — Mikrofon zu leise oder zu empfindlich** *(mit funktionierendem Mikrofon)*
1. Sprich 30 Sekunden lang nichts und tippe nichts.
2. Klicke danach auf **„MIKROFON KALIBRIEREN"** (oder auf den gleichnamigen Knopf in der Meldung) und sei **5 Sekunden lang still**.

**Das solltest du sehen:** Nach ca. 30 Sekunden Stille die Meldung **„Wake-Word nicht erkannt? Versuche Win+J oder erhöhe die Mikrofon-Lautstärke."** mit dem Knopf „Mikrofon kalibrieren". Nach dem Klick: *„Bitte kurz still sein — ich messe 5 Sekunden lang die Umgebungsgeräusche."*, dann *„Mikrofon kalibriert — Umgebungsgeräusch … %. Ich reagiere jetzt erst auf Stimmen, die deutlich lauter sind."* — ohne technische Zahlen wie „RMS" oder „Threshold". Der Knopf ist während der Messung kurz gesperrt („MESSE…").

**Bestanden, wenn** Teil A: Meldung im Chat **und** gesprochen, Trinity ruhig, Text-Chat funktioniert, Mikrofon wird ohne Neustart wieder erkannt; Teil B: Hinweis erscheint nach ca. 30 s, Kalibrieren liefert die Erfolgsmeldung. Danach reagiert Trinity spürbar besser auf deine Stimme (oder zumindest nicht schlechter — sag uns, wie es sich anfühlt).

---

## Fall 7 — Erste Unterhaltung

**Ziel:** Ein normales Gespräch funktioniert — mit Stimme, mit Text, und du siehst, **welches Modell** antwortet.

**Schritte**
1. Trinity läuft, Ollama läuft, Mikrofon aktiv.
2. Sage oder tippe: **„Hey Trinity, wer bist du?"**
   *(„Hey Trinity" ist kein Weckwort — Trinity hört ohnehin zu; es ist nur ein ganz normaler Satz.)*
3. Stelle eine zweite, etwas längere Frage, z. B. **„Erkläre mir kurz, wie ein Kühlschrank funktioniert."**
4. **Unterbrechen:** Rede los, während Trinity spricht.
5. *(Optional)* Öffne `config\settings.json`, setze unter `"ui"` `"show_model_label": false`, starte neu — die kleine Zeile unter den Antworten verschwindet.

**Das solltest du sehen und hören**
- Der Status oben wechselt: **LISTENING → THINKING → SPEAKING → wieder LISTENING/IDLE**.
- Erst eine **kurze erste Antwort** (ein Satz, nach ca. 1–4 Sekunden), dann die **ausführlichere** — beide werden **gesprochen** und stehen im Chat.
- **Unter jeder Antwort eine kleine graue Zeile**, z. B. **`qwen2.5:14b · lokal · ~85 Tokens`** (bei Claude: `claude-sonnet · API`). Fährst du mit der Maus darüber, siehst du, wie viele Tokens Frage und Gedächtnis dazu beigesteuert haben.
- Trinity antwortet **direkt** — kein „Gerne!" oder „Natürlich!" — und meist in höchstens 3–4 Sätzen.
- Beim Dazwischenreden: Trinity **verstummt sofort** und hört dir zu.
- Die allererste Antwort kann **bis zu einer Minute** dauern (das Modell wird erst geladen). Danach sind es wenige Sekunden. Dauert es länger als 40 Sekunden, steht im Chat: *„Das lokale Modell braucht länger als erwartet — …"* — das ist normal und **keine** Störung, wir möchten aber wissen, wie lange es bei dir war.

**Bestanden, wenn** Trinity antwortet (Text **und** Stimme), die Modell-Zeile unter den Antworten steht, kein Fehlertext erscheint und das Unterbrechen funktioniert. Das Gespräch darf sich **nie festfahren** — nach jeder Antwort muss Trinity wieder zuhören.

---

## Fall 8 — Builder (Win+B)

**Ziel:** Der Builder zeigt Trinitys Aufbau live als Bauplan (Blueprint).

**Schritte**
1. Drücke **Win+B**. *(Klappt das nicht, weil Windows die Tastenkombination belegt: **Alt+B**, oder klicke oben links auf den Tab „BUILD".)*
2. Klicke einen Block an, ziehe ihn an eine andere Stelle, zoome mit dem Mausrad, ziehe die leere Fläche, um die Ansicht zu bewegen. Probiere unten in der Werkzeugleiste „Rückgängig" und „Speichern".
3. Drücke **Win+B** erneut (oder klicke oben auf „CORE").

**Das solltest du sehen:** In der Mitte eine gerasterte Fläche mit Blöcken, sortiert in Spalten (Agenten, Services, Modelle, Speicher), verbunden durch Linien — aktive Verbindungen laufen orange gestrichelt. Links eine Liste aller Bausteine, rechts „Eigenschaften" des angeklickten Blocks (mit grünem/grauem/rotem Punkt für aktiv/ruhig/Fehler). Der ausgewählte Block hat einen gestrichelten orangen Rahmen. Die Leiste ganz links und die Kopfzeile mit „CORE/BUILD" bleiben sichtbar. Nach „Speichern" steht unten „Gespeichert gerade eben", und ein verschobener Block bleibt auch nach einem Neustart an seinem Platz.

**Bestanden, wenn** Öffnen und Schließen ohne Fehler klappen, die Blöcke sichtbar sind und sich verschieben lassen. *Der Builder braucht kein Internet mehr (bis 2026-09-23 wurden 3D-Bibliotheken nachgeladen).*

**Zusatz (optional):** Trage in `config\settings.json` unter `"builder"` `"enabled": false` ein und starte neu: Der Tab „BUILD" verschwindet, Win+B tut nichts, und die Übersicht in Fall 2 zeigt „Builder — deaktiviert" mit grauem Punkt.

---

## Fall 9 — Dashboard (localhost:8090)

**Ziel:** Die Weboberfläche läuft — und ist standardmäßig **nur auf diesem PC** erreichbar.

**Schritte**
1. Öffne in einem Browser: **http://localhost:8090**
2. Schreibe dort eine Nachricht an Trinity.
3. *(Sicherheits-Check)* Öffne auf einem **Handy im selben WLAN** `http://<IP-deines-PCs>:8090` (die IP findest du in der Eingabeaufforderung mit `ipconfig`, Zeile „IPv4-Adresse").

**Das solltest du sehen:** Eine Seite „Trinity Dashboard“ mit Karten für **Uptime**, **Zuletzt genutzt** (welches Modell zuletzt geantwortet hat), **Anfragen heute lokal**, **Kosten heute**, **Service-Status** und einem **Chat** unten. Deine Nachricht wird beantwortet, und die Unterhaltung erscheint auch im Trinity-Fenster (Trinity spricht sie dabei nicht laut aus). Vom Handy ist die Seite **nicht** erreichbar — das ist gewollt (`dashboard.host` steht auf `127.0.0.1`). *(Ist ein PIN-/Fingerabdruck-Schutz eingerichtet, erscheint zuerst ein Sperrbildschirm — standardmäßig ist er aus.)*

**Bestanden, wenn** 1 und 2 funktionieren und 3 **nicht** erreichbar ist. Ist die Seite vom Handy aus erreichbar: **bitte sofort melden** (Sicherheitsproblem).

**Wenn Schritt 1 nicht klappt:** Ein anderes Programm belegt vielleicht den Port 8090. In der Begrüßung (Fall 2) stünde dann „Dashboard — nicht gestartet — Port 8090 evtl. belegt", und in `logs\trinity.log` „Dashboard-Server: Start nach 3s nicht bestätigt".

---

## Fall 10 — Trinity kennt sich selbst (Codebase-Wissen)

**Ziel:** Trinity hat ihren eigenen Quellcode „gelesen" und kann Fragen dazu mit echten Zitaten beantworten, statt zu raten. Sie lernt außerdem im Hintergrund aus euren bisherigen Coding-Gesprächen dazu.

**Voraussetzung:** die optionalen Pakete (Fall 1, Frage mit **J** beantwortet — oder nachträglich `install.bat /full`). Ohne sie steht im Log „CodebaseRAG deaktiviert … `install.bat /full` nachholen", und Trinity antwortet ohne Code-Wissen — das ist dann kein Fehler.

**Schritte**
1. Trinity frisch starten (mit `start-trinity.bat`). Öffne `logs\trinity.log` mit dem Editor.
2. Suche die Zeile `RAG: Codebase indexiert - … Chunks aus … Dateien` — sie erscheint automatisch, ohne dass du etwas tun musst. Direkt danach `RAG: Datei-Überwachung gestartet`. Etwas weiter oben im Log (nur beim allerersten Mal seit einem Neustart nötig) steht außerdem `Learner: … neue Interaktionen zum RAG-Index hinzugefügt` — auch das läuft von selbst.
3. Frag ganz normal: **„Welche Modelle kennt dein Routing?"**
4. *(Optional)* Eine zweite beiläufige Frage, z. B. **„Wie funktioniert dein TTS-Service?"** — oder ausdrücklich mit Signalwort: **„Erkläre diesen Code: wie funktioniert deine Selbstentwicklung?"**

**Das solltest du sehen und hören**
- Die beiden Log-Zeilen aus Schritt 2 (Zahlen dürfen anders sein — wichtig ist, dass sie überhaupt auftauchen und keine Fehlermeldung danebensteht).
- Auf die Frage aus Schritt 3: eine Antwort mit **konkreten, echten Modellnamen und der tatsächlichen Reihenfolge** (ein primäres und ein sekundäres lokales Modell, ein eigenes Modell nur für Code, Claude als allerletzte Option) — keine allgemeine Lehrbuch-Erklärung, wie ein „Modell-Router" theoretisch funktionieren könnte.
- **Seit 2026-09-26** reicht eine beiläufige Frage an Trinity über sich selbst („dein Routing", „deine Stimme", „wie bist du gebaut"). Mit Signalwort („Erkläre diesen Code:", „code review" …) antwortet das Code-Modell, ohne das normale Chat-Modell — beide bekommen den Code-Ausschnitt. Findet Trinity keinen ausreichend passenden Ausschnitt (z. B. bei „Wie speicherst du Fakten?"), antwortet sie wie vorher ohne Code-Wissen.

**Bestanden, wenn** beide Log-Zeilen erscheinen **und** die Antwort auf Schritt 3 erkennbar aus dem echten Code stammt statt generisch zu klingen.

**Zusatz (optional):** Trage in `config\settings.json` unter `"rag"` `"enabled": false` ein und starte neu: die beiden Log-Zeilen aus Schritt 2 bleiben aus, und dieselbe Frage aus Schritt 3 liefert wieder eine allgemeine statt einer code-zitierenden Antwort — kein Fehler, das Feature ist dann bewusst aus.

**Falls die Antwort generisch bleibt** (kam bei der Sprachausgabe-Frage vor der Nachbesserung vom 2026-09-22 vor, sollte jetzt behoben sein): notier einfach die genaue Frage, das hilft beim Nachjustieren — kein Absturz, nur eine noch nicht perfekte Trefferquote bei dieser einen Formulierung.

---

## Abschlussfragen

1. Wie lange dauerte es von `install.bat` bis zur ersten Antwort von Trinity?
2. Welche Meldung war unklar oder hätte anders formuliert sein sollen?
3. Gab es einen Moment, in dem du nicht wusstest, was du als Nächstes tun sollst?
4. Was hast du erwartet, das Trinity nicht kann?

Vielen Dank!
