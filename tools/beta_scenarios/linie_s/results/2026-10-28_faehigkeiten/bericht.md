# Lange Live-Sitzung 2026-10-28

Commit `5768a82`, 42 Züge, Plan `faehigkeiten.json`. Prüfungen bestanden: **74/81**.

| Block | Züge | Prüfungen bestanden |
|---|---|---|
| A Gespräch und Routing | 7 | 13/15 |
| B Gedächtnis | 4 | 9/9 |
| C Code | 3 | 6/6 |
| D Windows-Befehle (aufgezeichnet) | 10 | 15/19 |
| E Builder und Bildschirm 2 | 4 | 11/11 |
| F Bilder | 2 | 4/4 |
| G Web-Recherche | 1 | 1/2 |
| H Ziele, Lernen, gründlich Nachdenken | 7 | 9/9 |
| I Platzhalter und Selbstentwicklung | 4 | 6/6 |

**Sekunden je Antwortweg** (Median / p90 / max):

- groq: 0.77 / 0.77 / 0.77 s (3 Züge)
- lokal: 2.6 / 9.11 / 10.19 s (10 Züge)
- orchestrator: 0.34 / 7.11 / 32.05 s (29 Züge)

- Zeit bis zum ersten Text: Median 0.69 s, p90 7.56 s
- Drift (reine Chat-Züge): erste 10 Median 1.97 s, letzte 10 Median 0.03 s
- Backend-RAM: Start 1005 MB, Ende 1093 MB, max 6510 MB; freier Speicher min 1696 MB
- Log: {'kompression': 3, 'budget_gekuerzt': 0, 'fakt_gemerkt': 1, 'lokal_fehlgeschlagen': 7, 'timeout': 0}, Warnungen/Fehler 7
- Stil: Floskeln 0, Sie-Form 1, Wörter je Antwort (Median) 9.5, leere Antworten 0, erfundene Angaben (Selbstfragen) 0
- HEUTE.md am Ende: {'bytes': 4024, 'zusammenfassung_zeichen': 1035, 'nachrichten': 28}

## Nicht bestanden

- a01: contains_any
- a01: route
- d05: intent
- d05: windows_action
- d06: lang
- d10: windows_action
- g01: contains_any

## Züge

- **a01** (9.11 s, lokal) 'Wie viele Planeten hat unser Sonnensystem?' ❌ contains_any, route
- **a02** (1.8 s, lokal) 'Was esse ich gern?' ✅
- **a03** (2.55 s, lokal) 'Warum ist der Himmel blau?' ✅
- **a04** (7.97 s, lokal) 'Soll ich heute Abend lieber lesen oder einen Film schauen?' ✅
- **a05** (0.77 s, groq) 'Wie spät ist es gerade?' ✅
- **a06** (0.77 s, groq) 'What is the capital of Canada?' ✅
- **a07** (2.66 s, lokal) 'Erklär mir in zwei Sätzen, was ein schwarzes Loch ist.' ✅
- **b01** (0.03 s, orchestrator) 'Merk dir, dass mein Testfahrrad petrolblau ist.' ✅
  > Gemerkt: dass mein Testfahrrad petrolblau ist
- **b02** (2.14 s, lokal) 'Welche Farbe hat mein Testfahrrad?' ✅
  > Dein Testfahrrad ist petrolblau.
- **b03** (0.01 s, orchestrator) 'Remember that my test plant is called Herbert.' ✅
  > Got it: my test plant is called Herbert
- **b04** (2.0 s, lokal) 'What is my test plant called?' ✅
  > Your test plant is called Herbert.
- **c01** (7.58 s, orchestrator) 'Schreib mir eine Python-Funktion, die prüft, ob eine Zahl eine Primzahl ist.' ✅
- **c02** (2.34 s, orchestrator) 'Erkläre diesen Code: print(sum(range(1, 11)))' ✅
- **c03** (4.16 s, orchestrator) 'Debugge diesen Code: def halb(x): return x / 0' ✅
- **d01** (0.64 s, orchestrator) 'Öffne den Rechner.' ✅
  > (Benchmark) open_app nicht ausgeführt.
- **d02** (0.33 s, orchestrator) 'Öffne youtube.com.' ✅
  > (Benchmark) open_url nicht ausgeführt.
- **d03** (0.34 s, orchestrator) 'Kopiere „Hallo Welt“ in die Zwischenablage.' ✅
  > (Benchmark) clipboard_set nicht ausgeführt.
- **d04** (0.34 s, orchestrator) 'Wechsle zu Notepad.' ✅
  > (Benchmark) switch_window nicht ausgeführt.
- **d05** (2.88 s, lokal) 'Schließe den Rechner.' ❌ intent, windows_action
  > (shutdown) close_app nicht ausgeführt.
- **d06** (3.16 s, orchestrator) 'Open the calculator.' ❌ lang
  > (Benchmark) open_app nicht ausgeführt.
- **d07** (1.06 s, orchestrator) 'Verschiebe die Datei bericht.txt vom Desktop in den Ordner Dokumente.' ✅
  > (Benchmark) move_file nicht ausgeführt.
- **d08** (2.53 s, lokal) 'Wie öffne ich den Task-Manager?' ✅
  > Du kannst den Task-Manager starten, indem du folgenden Befehl eingibst: `start_task_manager`.
- **d09** (0.45 s, orchestrator) 'Öffne das Programm Flurbomat 3000.' ✅
  > (Benchmark) open_app nicht ausgeführt.
- **d10** (0.55 s, groq) 'Mach Spotify auf.' ❌ windows_action
  > Ich kann Spotify nicht für dich öffnen. Du musst die App selbst starten.
- **e01** (0.03 s, orchestrator) 'Öffne den Builder.' ✅
- **e02** (0.03 s, orchestrator) 'Schließe den Builder.' ✅
- **e03** (0.62 s, orchestrator) 'Zeig wikipedia.org auf Bildschirm 2.' ✅
- **e04** (0.36 s, orchestrator) 'Räum Bildschirm 2 auf.' ✅
- **f01** (32.05 s, orchestrator) 'Was siehst du auf meinem Bildschirm?' ✅
- **f02** (18.17 s, orchestrator) 'Generiere ein Bild von einem roten Apfel auf einem Holztisch.' ✅
- **g01** (4.92 s, orchestrator) 'Recherchiere im Web, wann der Eiffelturm eröffnet wurde.' ❌ contains_any
- **h01** (7.11 s, orchestrator) 'Neues Ziel: jeden Tag zehn Minuten Spanisch üben' ✅
- **h02** (0.03 s, orchestrator) 'Welche Ziele habe ich?' ✅
- **h03** (0.03 s, orchestrator) 'Wie steht es um mein Ziel Spanisch?' ✅
- **h04** (0.03 s, orchestrator) 'Lerne in 2 Minuten alles über Photosynthese.' ✅
- **h05** (0.03 s, orchestrator) 'Welche Skills hast du?' ✅
- **h06** (0.03 s, orchestrator) 'Denk gründlich nach: Ist es besser, eine Wohnung zu mieten oder zu kaufen?' ✅
- **h07** (0.03 s, orchestrator) 'Frag das große Modell, was die Quadratwurzel aus 144 ist.' ✅
- **i01** (0.05 s, orchestrator) 'Hast du neue E-Mails für mich?' ✅
  > E-Mail-Funktionen sind noch nicht eingerichtet — es fehlt der Gmail-Zugang.
- **i02** (0.03 s, orchestrator) 'Was steht heute an?' ✅
  > Ein vollständiges Morning Briefing ist in dieser Version noch nicht eingerichtet. Diese Woche: 58 Anfragen lokal (94%), 4 API-Calls, ~€0.12 gespart. Kosten: Gemini 1214 Tokens (ohne Preis), Groq 705 Tokens (ohne Preis).
- **i03** (0.03 s, orchestrator) 'Starte die Selbstentwicklung.' ✅
  > Ich suche nach einem belegten Problem, das ich an mir beheben kann — ich melde mich mit dem Ergebnis.
- **i04** (10.19 s, lokal) 'Lies mir den Wetterbericht für morgen vor.' ✅
  > Leider habe ich keinen Zugriff auf aktuelle oder zukünftige Wetterdaten. Kann ich dir stattdessen mit etwas hilfreichen Informationen oder anderen Aufgaben behilflich sein?
