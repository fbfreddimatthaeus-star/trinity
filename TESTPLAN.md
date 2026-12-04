# TRINITY — Testplan (Archiviert: Block A/B/C, 2026-09-12)

> **Hinweis (Archiv):** Dieser frühe Testplan wurde durch den aktuellen [BETA_TESTPLAN.md](BETA_TESTPLAN.md) abgelöst und bleibt nur als historische Referenz erhalten. Für aktuelle Tests und Beta-Abnahmen bitte ausschließlich `BETA_TESTPLAN.md` verwenden.

> Für dich zum Selbst-Durchklicken. Jeder Punkt: Voraussetzung → Schritte → Erwartetes Ergebnis → Bestanden-Kriterium. Bei einem Fehlschlag: sag mir was genau passiert ist (Fehlermeldung, Verhalten) — nicht raten, ich schau mir das dann an.

Backend + Electron müssen für die meisten Punkte laufen:
```bash
# Terminal 1
venv\Scripts\activate
python -m backend.run_supervised

# Terminal 2
cd electron
npm start
```

---

## 1. Streaming — Text erscheint live in der UI

**Voraussetzung:** `llm.streaming_enabled: true` in `config/settings.json` (ist bereits Standard). Backend + Electron laufen.

**Schritte:**
1. Win+J drücken, damit das Hauptfenster erscheint.
2. Eine etwas längere Frage eintippen oder sprechen, z.B. "Erklär mir kurz was Photosynthese ist."
3. Beobachten, wie die Trinity-Antwort im Chat-Verlauf erscheint.

**Erwartetes Ergebnis:** Der Antworttext baut sich Wort für Wort/Fragment für Fragment auf, nicht erst als kompletter Block nach ein paar Sekunden Stille.

**Bestanden, wenn:** Du den Text sichtbar wachsen siehst (nicht "erst nichts, dann alles auf einmal"). Zwei Sprechblasen nacheinander sind normal (Stufe 1 kurz, Stufe 2 ausführlicher) — beide sollten sich einzeln aufbauen.

---

## 2. Reflex-Modell — Zeit bis zur ersten Reaktion messen

**Voraussetzung:** `response.reflex_enabled: true` (Standard) und `ollama list` zeigt `qwen2.5:0.5b` (bereits gepullt in dieser Session). Backend läuft.

**Schritte:**
1. Eine Frage stellen (Sprache oder Text), z.B. "Wie viele Bundesländer hat Deutschland?"
2. Mit der Uhr/Handy-Stoppuhr die Zeit vom Absenden bis zur ERSTEN sichtbaren/hörbaren Reaktion stoppen.

**Erwartetes Ergebnis:** Real auf dieser Maschine gemessen (siehe STATUS.md Phase 11): ca. 2-2,5s bis zur ersten Reaktion bei bereits geladenem Reflex-Modell — **nicht** die ursprünglich angepeilten <1s, das ist ein bekanntes, dokumentiertes Ergebnis, kein Fehler.

**Bestanden, wenn:** Die erste Reaktion spürbar SCHNELLER kommt als die frühere Vollantwort (vorher: bis zu ~3-3,5s bzw. bei ungünstigem Timing deutlich mehr) und die zweite, ausführlichere Antwort kurz danach folgt, ohne dass Trinity dazwischen "einfriert". Ein inhaltlich mal falscher Stufe-1-Satz (das 0.5B-Modell ist sehr klein und manchmal ungenau), der von Stufe 2 richtiggestellt wird, zählt NICHT als Fehlschlag — das ist ein bekanntes Qualitäts-Trade-off, kein Bug.

---

## 3. Game Modus — mit einem tatsächlich laufenden Spiel

**Voraussetzung:** Eines der Spiele aus `game_mode.process_list` installiert (u.a. Steam, Elden Ring, CS2, Valorant, League of Legends, Fortnite, Cyberpunk 2077, **War Thunder — `aces.exe`, neu ergänzt**, The Witcher 3, Rocket League). Backend läuft, Voice Loop aktiv.

**Schritte:**
1. Eines der Spiele starten, ins Vollbild/Hauptmenü wechseln.
2. Bis zu 30 Sekunden warten (`game_mode.check_interval_seconds`).
3. Beobachten/hören, ob Trinity "Game Modus aktiv." ansagt.
4. `ollama ps` in einem Terminal prüfen — sollte leer sein (Modelle entladen).
5. Spiel beenden/minimieren, bis zu 30 Sekunden warten.
6. Beobachten/hören, ob Trinity "Ich bin wieder da." ansagt.

**Erwartetes Ergebnis:** Zwei Ansagen (rein/raus), VRAM wird beim Reingehen sichtbar frei (`ollama ps` leer), Voice Loop pausiert während des Spiels (kein Mikro-Eingriff mehr, nur noch "Hey Jarvis"/Win+J), läuft danach normal weiter.

**Bestanden, wenn:** Beide Ansagen kommen, das Spiel dabei nicht spürbar ruckelt/friert (kein Fokus-Klau — das war der reale Vorfall aus Phase 8, den Game Modus genau verhindern soll), und der Voice Loop nach dem Beenden ohne Neustart weiterläuft.

---

## 4. Claude API live — echter research-Task nach Key-Eintrag

**Voraussetzung:** Du hast einen echten Anthropic-Key (`sk-ant-...`) in `config/settings.json::anthropic.api_key` eingetragen (ersetzt den Platzhalter `sk-ant-DEIN-KEY`). **Das ist B1 — ich habe diesen Schritt bewusst nicht ausgeführt, wie besprochen.** Sag mir Bescheid, sobald der Key drin ist, dann kann ich die restlichen B1-Schritte (Budget-Guard-Test, Routing-Verhältnis dokumentieren) übernehmen.

**Schritte (für dich, danach übernehme ich den Rest):**
1. Key eintragen, Backend neu starten.
2. Eine research-artige Frage stellen, z.B. "Recherchier mir Informationen über die Geschichte von Python als Programmiersprache."
3. In `logs/tokens.json` (oder im Dashboard unter "Metriken") nachschauen, ob ein Eintrag mit `source: "claude"` erscheint.

**Erwartetes Ergebnis:** Die Antwort kommt jetzt tatsächlich von Claude Sonnet (nicht mehr lokal), erkennbar an Qualität/Stil und am `claude`-Log-Eintrag.

**Bestanden, wenn:** Ein echter `claude`-Eintrag in `logs/tokens.json` auftaucht und die Antwort inhaltlich zur Frage passt.

---

## 5. Win+B — aus einem anderen Programm heraus (z.B. Brave)

**Voraussetzung:** Backend + Electron laufen (Electron muss einmal gestartet worden sein, damit der Shortcut registriert ist).

**Schritte:**
1. Electron-App einmal minimieren/wegklicken (nicht schließen).
2. Ein anderes Fenster fokussieren, z.B. Brave/Chrome.
3. **Win+B** drücken.
4. Falls das nichts tut: **Alt+B** probieren (automatischer Fallback, falls Win+B auf dieser Maschine vom OS blockiert ist — siehe unten).

**Erwartetes Ergebnis:** Das Trinity-Fenster kommt in den Vordergrund und wechselt in den Builder-Modus (Node-Graph statt Chat).

**Bestanden, wenn:** Mindestens EINE der beiden Kombinationen funktioniert. **Ehrlicher Hinweis:** In der Entwicklungsumgebung dieser Session hat `Super+B` (Win+B) die Registrierung nachweislich verweigert (Konsole zeigte `Super+B konnte nicht registriert werden — versuche Alt+B als Ausweiche`, danach real erfolgreich `Alt+B` registriert) — das kann an dieser speziellen Sitzung liegen, auf deinem echten Desktop könnte Win+B durchaus funktionieren. Prüfe im Terminal, das `npm start` ausgeführt hat, welche Zeile erscheint (`Builder-Tastenkürzel aktiv: ...`), das verrät dir, welche Kombination auf deiner Maschine tatsächlich aktiv ist.

**Update nach deinem ersten Test:** Du hast bestätigt, dass Alt+B funktioniert, aber angemerkt, dass sich der Graph nicht drehen lässt — das war korrekt (vis-network war 2D). Seitdem gefixt: der Builder ist jetzt ein echter 3D-Raum (`ForceGraph3D`). Nochmal testen: Builder öffnen, mit gedrückter linker Maustaste über den Graphen ziehen (dreht die Kamera), Mausrad zum Zoomen, rechte Maustaste zum Verschieben, ein Node anklicken (fliegt die Kamera hin, hebt ihn weiß hervor).

---

## 6. Dashboard vom Handy — trinity.local aufrufen, Chat senden

**Voraussetzung:** Handy im selben WLAN wie der PC. Backend läuft (Dashboard startet automatisch mit, Port aus `dashboard.port`, Standard `8080` — auf dieser Entwicklungsmaschine `8090`, siehe `config/settings.json`).

**Schritte:**
1. Am PC: IP-Adresse prüfen (`ipconfig`, meist `192.168.x.x`) oder `http://trinity.local:<port>` probieren (mDNS).
2. Am Handy-Browser: `http://<PC-IP>:<port>` oder `http://trinity.local:<port>` öffnen.
3. Eine Chat-Nachricht über die Weboberfläche senden.

**Erwartetes Ergebnis:** Die Seite lädt (Iron-Man-HUD-Look), die Nachricht bekommt eine echte Antwort im Transkript, der PC bleibt dabei STUMM (Trinity spricht nicht laut, siehe `speak=False`-Pfad).

**Bestanden, wenn:** Antwort kommt an. **Ehrlicher Hinweis (unverändert seit Phase 10):** Fingerabdruck/Face-ID und die "echte" installierbare Offline-PWA funktionieren darüber NICHT (Browser-Sicherheitsregel, kein Trinity-Bug) — nur PIN-Login und eine einfache Home-Bildschirm-Verknüpfung. Für echtes HTTPS vom Handy aus: [infos/TAILSCALE_SETUP.md](infos/TAILSCALE_SETUP.md) (optional, von dir einzurichten).

---

## 7. Vision — "Trinity, schau dir meinen Bildschirm an"

**Voraussetzung:** `vision.enabled: true` (Standard) und `ollama list` zeigt `llava:13b` (bereits fertig gepullt in dieser Session, 8GB). Backend läuft.

**Schritte:**
1. Irgendein Fenster mit sichtbarem Inhalt in den Vordergrund holen (z.B. einen Texteditor mit etwas Text, oder ein Bild).
2. Sagen oder tippen: "Trinity, schau dir meinen Bildschirm an." (oder "Was siehst du?", "Beschreib das Bild.")
3. Warten — real auf dieser Hardware gemessen: ca. 17-19s bis zur fertigen Beschreibung.

**Erwartetes Ergebnis:** Trinity beschreibt sinnvoll (nicht unbedingt perfekt), was im gerade aktiven Fenster zu sehen war. Real getestet (siehe STATUS.md Phase 11): bei einer echten Multi-Monitor-Coding-Umgebung kam eine treffende Beschreibung ("mehrere Monitore mit Code..."); bei einem einfachen, abstrakten Testbild (Kreis + Text) hat LLaVA einmal komplett danebengelegen (halluzinierte "Ishihara-Farbtest" statt Kreis+Text zu erkennen) — LLaVA ist kein perfektes Vision-Modell, grobe Übereinstimmung mit echten Fotos/Screenshots ist der realistische Maßstab, nicht Perfektion bei abstrakten Testbildern.

**Bestanden, wenn:** Eine inhaltlich plausible Beschreibung kommt UND `ollama ps` danach wieder leer ist (Modell wurde entladen, kein dauerhafter VRAM-Verbrauch). Falls Trinity mit "ich sehe kein Bild" antwortet: das war ein real gefundener und bereits gefixter Bug (unplausible Fenster-Position in einer Remote-Session, siehe STATUS.md) — sollte auf deiner normalen Desktop-Session nicht mehr auftreten, aber sag Bescheid falls doch.

---

## 8. Stimm-Klonen — reference.wav aufnehmen und einbinden

**Voraussetzung:** `tts.engine` muss auf `"xtts"` stehen (aktuell `"pyttsx3"` auf dieser Maschine, siehe README "Sprachausgabe") — ohne XTTS hat diese ganze Sektion keine hörbare Wirkung.

**Schritte:**
1. Genaue Anforderungen an die Aufnahme: [electron/assets/voices/README.md](electron/assets/voices/README.md) (6-30s, `.wav`, ruhiger Raum, normale Sprechgeschwindigkeit).
2. Aufnahme als `reference.wav` in `electron/assets/voices/` ablegen.
3. `config/settings.json`: `"tts": {"engine": "xtts", ...}` setzen (falls noch nicht geschehen).
4. Backend neu starten.
5. Eine beliebige Chat-Nachricht senden/sprechen.

**Erwartetes Ergebnis:** Trinity antwortet in der geklonten Stimme statt der Standardstimme "Ana Florence". **Ehrlicher Hinweis:** Auf dieser Maschine läuft XTTS nur auf CPU (kein ROCm-Support unter Windows/PyTorch für AMD-GPUs) — eine kurze Antwort braucht dann real ca. 9-12s reine Sprachsynthese (siehe STATUS.md Phase 7), spürbar langsamer als die aktuelle `pyttsx3`-Standardstimme.

**Bestanden, wenn:** Die Stimme hörbar anders klingt als "Ana Florence" UND grob nach der Referenzaufnahme klingt (keine perfekte 1:1-Kopie nötig, XTTS-Klonen ist nie perfekt).

---

## Offene Rückmeldung an mich

Nach dem Durchklicken: sag mir kurz für jeden Punkt "bestanden" / "nicht bestanden + was genau passiert ist". Bei B1 (Punkt 4) zusätzlich: sobald der Key drin ist, gib mir Bescheid, dann übernehme ich Budget-Guard-Test und Routing-Dokumentation.
