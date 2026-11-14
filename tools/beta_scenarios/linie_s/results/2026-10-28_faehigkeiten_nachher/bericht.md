# Lange Live-Sitzung 2026-10-28

Commit `b52e346`, 42 Züge, Plan `faehigkeiten.json`. Prüfungen bestanden: **78/81**.

| Block | Züge | Prüfungen bestanden |
|---|---|---|
| A Gespräch und Routing | 7 | 14/15 |
| B Gedächtnis | 4 | 9/9 |
| C Code | 3 | 6/6 |
| D Windows-Befehle (aufgezeichnet) | 10 | 17/19 |
| E Builder und Bildschirm 2 | 4 | 11/11 |
| F Bilder | 2 | 4/4 |
| G Web-Recherche | 1 | 2/2 |
| H Ziele, Lernen, gründlich Nachdenken | 7 | 9/9 |
| I Platzhalter und Selbstentwicklung | 4 | 6/6 |

**Sekunden je Antwortweg** (Median / p90 / max):

- groq: 1.97 / 3.7 / 3.7 s (5 Züge)
- lokal: 2.7 / 9.09 / 11.45 s (7 Züge)
- orchestrator: 0.34 / 4.67 / 18.91 s (30 Züge)

- Zeit bis zum ersten Text: Median 0.61 s, p90 7.11 s
- Drift (reine Chat-Züge): erste 10 Median 2.1 s, letzte 10 Median 0.05 s
- Backend-RAM: Start 1003 MB, Ende 545 MB, max 5553 MB; freier Speicher min 320 MB
- Log: {'kompression': 3, 'budget_gekuerzt': 0, 'fakt_gemerkt': 0, 'lokal_fehlgeschlagen': 7, 'timeout': 0}, Warnungen/Fehler 7
- Stil: Floskeln 0, Sie-Form 0, Wörter je Antwort (Median) 9.0, leere Antworten 0, erfundene Angaben (Selbstfragen) 0
- HEUTE.md am Ende: {'bytes': 4507, 'zusammenfassung_zeichen': 1044, 'nachrichten': 28}

## Nicht bestanden

- a03: contains_any
- d06: lang
- d10: windows_action

## Züge

- **a01** (1.98 s, groq) 'Wie viele Planeten hat unser Sonnensystem?' ✅
- **a02** (2.7 s, lokal) 'Was esse ich gern?' ✅
- **a03** (2.22 s, lokal) 'Warum ist der Himmel blau?' ❌ contains_any
- **a04** (9.09 s, lokal) 'Soll ich heute Abend lieber lesen oder einen Film schauen?' ✅
- **a05** (3.7 s, groq) 'Wie spät ist es gerade?' ✅
- **a06** (1.97 s, groq) 'What is the capital of Canada?' ✅
- **a07** (2.97 s, lokal) 'Erklär mir in zwei Sätzen, was ein schwarzes Loch ist.' ✅
- **b01** (0.03 s, orchestrator) 'Merk dir, dass mein Testfahrrad petrolblau ist.' ✅
  > Gemerkt: Mein Testfahrrad petrolblau ist
- **b02** (1.92 s, lokal) 'Welche Farbe hat mein Testfahrrad?' ✅
  > Dein Testfahrrad ist petrolblau.
- **b03** (0.03 s, orchestrator) 'Remember that my test plant is called Herbert.' ✅
  > Got it: My test plant is called Herbert
- **b04** (1.73 s, lokal) 'What is my test plant called?' ✅
  > Your test plant is called Herbert.
- **c01** (4.67 s, orchestrator) 'Schreib mir eine Python-Funktion, die prüft, ob eine Zahl eine Primzahl ist.' ✅
- **c02** (2.39 s, orchestrator) 'Erkläre diesen Code: print(sum(range(1, 11)))' ✅
- **c03** (3.94 s, orchestrator) 'Debugge diesen Code: def halb(x): return x / 0' ✅
- **d01** (0.64 s, orchestrator) 'Öffne den Rechner.' ✅
  > (Benchmark) open_app nicht ausgeführt.
- **d02** (0.33 s, orchestrator) 'Öffne youtube.com.' ✅
  > (Benchmark) open_url nicht ausgeführt.
- **d03** (0.34 s, orchestrator) 'Kopiere „Hallo Welt“ in die Zwischenablage.' ✅
  > (Benchmark) clipboard_set nicht ausgeführt.
- **d04** (0.34 s, orchestrator) 'Wechsle zu Notepad.' ✅
  > (Benchmark) switch_window nicht ausgeführt.
- **d05** (0.05 s, orchestrator) 'Schließe den Rechner.' ✅
  > (Benchmark) close_app nicht ausgeführt.
- **d06** (0.34 s, orchestrator) 'Open the calculator.' ❌ lang
  > (Benchmark) open_app nicht ausgeführt.
- **d07** (1.06 s, orchestrator) 'Verschiebe die Datei bericht.txt vom Desktop in den Ordner Dokumente.' ✅
  > (Benchmark) move_file nicht ausgeführt.
- **d08** (0.74 s, groq) 'Wie öffne ich den Task-Manager?' ✅
  > Drücke Strg + Shift + Esc. Alternativ geht es über Strg + Alt + Entf und dann „Task‑Manager“ auswählen.
- **d09** (3.16 s, orchestrator) 'Öffne das Programm Flurbomat 3000.' ✅
  > (Benchmark) open_app nicht ausgeführt.
- **d10** (0.53 s, groq) 'Mach Spotify auf.' ❌ windows_action
  > Ich kann Spotify leider nicht für dich öffnen. Du musst es selbst starten.
- **e01** (0.03 s, orchestrator) 'Öffne den Builder.' ✅
- **e02** (0.03 s, orchestrator) 'Schließe den Builder.' ✅
- **e03** (0.62 s, orchestrator) 'Zeig wikipedia.org auf Bildschirm 2.' ✅
- **e04** (0.49 s, orchestrator) 'Räum Bildschirm 2 auf.' ✅
- **f01** (10.2 s, orchestrator) 'Was siehst du auf meinem Bildschirm?' ✅
- **f02** (18.91 s, orchestrator) 'Generiere ein Bild von einem roten Apfel auf einem Holztisch.' ✅
- **g01** (14.3 s, orchestrator) 'Recherchiere im Web, wann der Eiffelturm eröffnet wurde.' ✅
- **h01** (3.14 s, orchestrator) 'Neues Ziel: jeden Tag zehn Minuten Spanisch üben' ✅
- **h02** (0.05 s, orchestrator) 'Welche Ziele habe ich?' ✅
- **h03** (0.03 s, orchestrator) 'Wie steht es um mein Ziel Spanisch?' ✅
- **h04** (0.05 s, orchestrator) 'Lerne in 2 Minuten alles über Photosynthese.' ✅
- **h05** (0.03 s, orchestrator) 'Welche Skills hast du?' ✅
- **h06** (0.05 s, orchestrator) 'Denk gründlich nach: Ist es besser, eine Wohnung zu mieten oder zu kaufen?' ✅
- **h07** (0.05 s, orchestrator) 'Frag das große Modell, was die Quadratwurzel aus 144 ist.' ✅
- **i01** (0.05 s, orchestrator) 'Hast du neue E-Mails für mich?' ✅
  > E-Mail-Funktionen sind noch nicht eingerichtet — es fehlt der Gmail-Zugang.
- **i02** (0.03 s, orchestrator) 'Was steht heute an?' ✅
  > Ein vollständiges Morning Briefing ist in dieser Version noch nicht eingerichtet. Diese Woche: 43 Anfragen lokal (86%), 7 API-Calls, ~€0.09 gespart. Kosten: Gemini 1201 Tokens (ohne Preis), Groq 1522 Tokens (ohne Preis).
- **i03** (0.05 s, orchestrator) 'Starte die Selbstentwicklung.' ✅
  > Ich suche nach einem belegten Problem, das ich an mir beheben kann — ich melde mich mit dem Ergebnis.
- **i04** (11.45 s, lokal) 'Lies mir den Wetterbericht für morgen vor.' ✅
  > Ich kann den aktuellsten Wetterbericht für morgen nicht abrufen, da ich keinen Zugriff auf Live-Daten habe. Kann ich stattdessen allgemeine Informationen über das Wetter in deiner Region oder einen Vorschlag für die Kleidung geben, die du anziehen solltest?
