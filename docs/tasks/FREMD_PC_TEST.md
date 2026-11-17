# Test auf einem fremden PC (Kriterium 12)

> Stand 2026-11-17. Für dich, nicht für die testende Person. Sie bekommt `BETA_TESTPLAN.md`; diese Datei ist deine Checkliste und die Vorlage für die Ergebnisse.

## 1. Vorher, an deinem PC

- [ ] **Setup-Datei:** am besten eine neu gebaute nach dem letzten Commit (`venv\Scripts\python.exe tools\make_setup.py`, ca. 25 Minuten). Die vom 17.11. (`C:\Users\Frederik\trinity-build\out\Trinity-Setup-2026-11-17.exe`) geht auch, ihr fehlen aber zwei Korrekturen vom 17.11.: die Willkommensseite mit dem Ollama-Hinweis und `diagnose.bat` ohne `venv`.
- [ ] Die eine `.exe` (ca. 2,4 GB) auf einen USB-Stick mit mindestens 4 GB kopieren. Die drei GitHub-Teile (`out\github\…`) nur, wenn die testende Person Zugriff auf das private Repository hat.
- [ ] `BETA_TESTPLAN.md` mitgeben, ausgedruckt oder als Datei.
- [ ] **Nichts von deinem PC mitgeben:** kein `config\settings.json`, keinen Vault, keine Schlüssel. Cloud-Schlüssel der testenden Person sind freiwillig; der Plan sagt in Fall 2 „Ohne Key fortfahren“.

## 2. Der fremde PC

- [ ] Windows 10 oder 11, mindestens 20 GB frei, 16 GB Arbeitsspeicher empfohlen.
- [ ] **Keine andere Trinity-Installation** unter diesem Windows-Benutzer, denn alle Installationen eines Benutzers teilen sich die geschützten Schlüssel. Prüfen: Unter „Installierte Apps“ steht kein Trinity, und `cmdkey /list | findstr Trinity` gibt nichts aus.
- [ ] **Ollama nicht vorher installieren.** Fall 1 Weg A prüft genau den Knopf „Ollama installieren“ im Einrichtungsassistenten.
- [ ] Internet mit Zeit für ca. 15 GB Download: Ollama 1,7 GB, zwei Modelle ca. 10 GB, Spracherkennung ca. 1,5 GB.
- [ ] Am besten testet eine Person, die Trinity nicht kennt. Du schaust zu, hilfst nur, wenn sie festhängt, und notierst die Stelle.

## 3. Ablauf

- Reihenfolge: 1 (Weg A) → 2 → 7 → 8, 9, 10 → 3, 4, 5, 6 → 14 (optional) → **Diagnose-Paket sichern** → 12 (Weg A).
- Fall 11 entfällt bei Weg A (das Setup bietet die nötigen Pakete nicht an). Fall 13 nur mit einem Portable-Stick (`make_portable.bat`).
- Dauer: 90–120 Minuten plus Downloads.

## 4. Nachher

- [ ] **Vor Fall 12** das Diagnose-Paket erstellen (Settings → „Diagnose-Paket erstellen“ oder `diagnose.bat` im Programmordner `%LOCALAPPDATA%\Programs\Trinity`) und die ZIP aus `outputs\diagnose\` auf den Stick kopieren. Die Deinstallation mit „Ja“ löscht den Programmordner samt `outputs\`.
- [ ] Die Vorlage unten ausfüllen und als eigene Datei speichern, z. B. `fremd-pc-ergebnis-<Datum>.md`. Gib sie mir in einer neuen Sitzung zusammen mit den Screenshots. Ich trage das Ergebnis bei Kriterium 12 in STATUS ein und mache aus jedem ✘ einen Fix mit Test.
- [ ] Die Diagnose-ZIP und die Screenshots nicht ins Repository legen; sie enthalten Logs und Bildschirm des fremden PCs.

## 5. Vorlage für die Ergebnisse

```text
Datum:
Setup-Datei:          Trinity-Setup-__________.exe
Testende Person:      (kein Name nötig) — kennt Trinity: ja / nein

Gerät
  Windows-Version:
  Arbeitsspeicher:
  Grafikkarte (Speicher):
  Freier Speicher vorher:
  Mikrofon:            ja / nein      Zweiter Monitor: ja / nein
  Ollama vorher da:    ja / nein      Cloud-Schlüssel eingetragen: keine / Groq / Gemini / OpenRouter

Zeiten (Minuten, Antwort in Sekunden)
  Setup-Start bis Einrichtungsassistent:
  Ollama-Installation über den Knopf:
  Download der Modelle:
  Assistent-Start bis erste Antwort:
  Antwortzeit auf „Hallo“ (Sekunden):

Fälle (✔ bestanden / ✘ nicht bestanden / – nicht getestet)
  #    Fall                                   Ergebnis  Notiz (ein Satz)
  1A   Frische Installation (Setup-Datei)
  2    Einrichtungsassistent und Begrüßung
  3    Falscher Schlüssel
  4    Ollama nicht erreichbar
  5    Backend-Absturz
  6    Kein Mikrofon
  7    Erste Unterhaltung
  8    Builder (Alt+B)
  9    Dashboard (localhost:8090)
  10   Einstellungen ohne Datei
  11   Trinity kennt sich selbst              –         entfällt bei Weg A
  12A  Deinstallation (Setup-Datei)
  13   Portable vom USB-Stick (optional)
  14   Wallet im Testnetz (optional)

Stellen, an denen die Person festhing (Fall, was sie erwartet hat, was geholfen hat):
  -

Funde (je ✘ einer)
  Nr  Fall  Was passiert ist  Was erwartet war  Screenshot / Diagnose-Datei
  1

Abschlussfragen (BETA_TESTPLAN)
  1. Dauer vom Setup-Start bis zur ersten Antwort:
  2. Unklare Meldung:
  3. Moment ohne nächsten Schritt:
  4. Erwartet, aber nicht gekonnt:
```
