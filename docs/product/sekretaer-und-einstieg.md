> Ausgelagert aus `TRINITY_Zieldatei.md` v5.4, Anhang D (Stand Commit 3c1e6d9), am 2026-11-16 nach Nutzer-Entscheidung OE-4 (`docs/architecture/v6-abgleich.md`). Wortlaut unverändert. Verweise auf Abschnitte meinen die Zieldatei; bei Konflikten gilt die Zieldatei.

# Anhang D — Verkaufsprodukt 1.0: Komfort, Einstieg, Sekretär-Prinzip

> **Status: verbindlich seit dem Commit vom 2026-11-09 (Nutzer-Entscheidung, besprochen am 2026-11-08).** Die offenen Punkte aus D.11 sind dort entschieden bzw. als offen markiert. Ergänzt 7.1 (Kriterien 6, 8, 12), lockert keine Regel ①–⑦. Claude Code setzt davon nur um, was der Nutzer als konkreten Auftrag gibt. Der Sicherheitskern bleibt unberührt.

## D.1 Leitbild: Sekretär

Der Nutzer spricht praktisch nur mit **einem** Ansprechpartner: dem lokalen Modell, falls vorhanden. Es orchestriert die anderen Modelle. Stimme, Ton und Stil bleiben einheitlich, egal wer im Hintergrund zuarbeitet. Wartezeiten sind erlaubt, aber so kurz wie möglich und nie stumm (D.3).

## D.2 Sekretär-Architektur

- **Vordertür:** Das lokale Modell nimmt jede Eingabe an und entscheidet: selbst antworten oder an einen Spezialisten abgeben. Eindeutige Fälle (eingebaute Befehle) laufen per Regel ohne Modell. Das Modell wird nur bei Unsicherheit gefragt, damit die Weiche schnell bleibt.
- **Rückgabe:** Standard ist durchreichen, mit der Stilvorgabe des Nutzers im Auftrag an den Spezialisten. Umformulieren durch das lokale Modell nur bei Gesprächen und erst nach einer Messung (Fehlerrisiko durch das 7B).
- **Hierarchie:** Je Aufgabenklasse eine geordnete Kette, im Models-Panel vom Nutzer umsortierbar. Im Setup nur eine Voreinstellung nach Hardware und vorhandenen Keys. Gesperrte Ziele bleiben ausgegraut. Ein Rückfall geht nur auf freigegebene Ziele (Regel ⑤). Jeder Weg nach außen läuft durch die Datenschleuse.
- **Ohne lokales Modell** (z. B. Laptop ohne GPU): Die erste Stufe kann ein Cloud-Anbieter sein, nur nach ausdrücklicher Zustimmung im Setup („Alles, was du schreibst, geht an Anbieter X“). Das Setup empfiehlt dann Gemischt, wählt es aber nie vor. Standard bleibt Lokal (1.1).
- **Folgen:** Ersetzt den Direktweg „Erklärfragen zu Groq“ (Entscheidungen 22.10./29.10.). Umstellen erst, wenn die Weichen-Messung bestanden ist. Das Verhaltensprofil gilt dann auch für Cloud-Antworten (behebt die bisherige Grenze „Profil nur lokal“).
- **Weichen-Messung (Linie S, geschützter Maßstab):** Anfragensatz mit Soll-Ziel je Anfrage, offener Teil im Repo, verdeckter Teil im Privatordner. Gemessen wird die Trefferquote der Weiche. Schwelle vom Nutzer festzulegen (Vorschlag: 90 %).

## D.3 Wartezeit-Budget

Zielwerte (Vorschlag, durch Messung zu bestätigen): sofortige Rückmeldung unter 1 s, wenn die Arbeit länger dauert; lokale Antwort bis zum ersten Wort unter 3 s; Spezialist bis zum ersten Wort unter 6 s.

Mittel: kurze Sofort-Rückmeldung nur dort, wo wirklich Arbeit folgt (die zweistufige Antwort ist seit 29.10. aus, Wiedereinschalten braucht eine Nutzerentscheidung); Hintergrund-Aufgaben (Presence/Worker Layer); Zustandsanzeige im HUD (hört zu / denkt / fragt nach); Antworttext fortlaufend anzeigen. Die Zeit bis zum ersten Token (S2) wird um die Weiche und den Spezialistenweg erweitert.

## D.4 Setup-Reihenfolge

1. Lizenz, Datenschutzhinweis, Bestätigung „mindestens 18“ (nur der Platz, Inhalt kommt aus dem Rechtsteil; Altersregel offen, siehe D.11).
2. Hardware und Betriebsmodell.
3. Verhalten (D.5).
4. Aussehen (D.6).
5. Stimme mit Mikrofon-Test (D.7).
6. Schlüssel, alle überspringbar. Je Schlüssel: wofür, Link zum Besorgen, Test-Knopf. Telegram als „optional, später“, nicht im Hauptweg.
7. Kurztour (D.8).

## D.5 Verhalten beim Einstieg

Nur Auswahlfelder, kein Freitext: Anrede (Du/Sie), Ton (locker/sachlich), Länge (kurz/ausführlich), Humor an/aus, optional der Name des Nutzers (lokaler Gedächtnis-Fakt). Das Setup erzeugt daraus eine Verhaltens-Erweiterung (5.2, Typ 2). Prompt-Sperre und Prüfung bleiben wie bei jeder Erweiterung, nachträglich änderbar im Add-ons-Panel.

## D.6 Aussehen

- **Stufe 1 (zuerst):** 3 bis 4 feste Voreinstellungen plus Farbwähler im Setup. Farben wirken auch in Display und Shell. Schriftgröße und Kontrast einstellbar. Kleine Bildschirme und Laptop-Auflösungen prüfen.
- **Stufe 2 (später):** Neuer Inhaltstyp „Layout“ für Aussehen-Erweiterungen, deklarativ ohne Code: sichtbare Panels, Position, Größe, Dichte, Schrift. Verlangt einen Umbau des HUD auf konfigurierbare Anordnung.

## D.7 Stimme

- **Lokal ist Standard.** Auswahl der Stimmlage (männlich/weiblich o. ä.), Tempo, Tonhöhe, Knopf „Probe sprechen“. Mikrofon-Test im Setup („Sprich einen Satz“).
- **Prüfauftrag:** pyttsx3 kann vermutlich keine Tonhöhe. Engines vergleichen (z. B. Piper) nach Wortfehler und Klang, wie bisher bei Stimmen gemessen.
- **Nach 1.0, nur nach Entscheidung des Nutzers:** Cloud-Stimme als neuer Aufgabentyp „Sprachausgabe“ in 4.5 (Opt-in, festes Ziel; die Schleuse entscheidet je Antwort, Persönliches, Gedächtnis und Vertrauliches wird immer lokal gesprochen; das Setup sagt offen, dass der Text zum Anbieter geht). Außerdem eine eigene Stimme.

## D.8 Kurztour und „Entdecken“

- **Kurztour** direkt nach dem Setup, 90 bis 120 s, mit Sprache und immer mit Untertitel. „Überspringen“ ist immer sichtbar.
- **Text fest als Daten**, nicht vom Modell erzeugt (das 7B erfindet bei Selbstfragen). Folgt Du/Sie und Ton. Das Modell antwortet nur auf Zwischenfragen.
- **Grober Ablauf:** Vorstellung; der Nutzer spricht selbst; eine echte kleine Aufgabe (z. B. Wetter oder App öffnen); Hinweis, dass man jederzeit unterbrechen kann. *Details folgen, vom Nutzer später festzulegen.*
- **„Entdecken“:** wiederholbare Kacheln im HUD (Hintergrund-Aufgaben, Builder, Display, Add-ons, Recherche, Datenschutz-Schleuse, Selbstentwicklung nur als Teaser). Jede startet eine kurze geführte Demo, nur auf Wunsch des Nutzers (Regel ④, kein ungefragtes Eingreifen).
- **Zeigen statt erzählen:** Das HUD hebt die Stelle hervor, der Nutzer löst die Aktion selbst aus.
- **Nur zeigen, was hier funktioniert:** Fehlt eine Voraussetzung (Key, Mikrofon), erscheint „geht, sobald du …“. Keine Versprechen bei bekannten Grenzen (Mehrfachbefehle, Englisch, Rechnen).
- **Datenschleuse als eigene Station:** Trinity zeigt, was nach außen geht und was nicht.

## D.9 Konsumenten-Rundgang (Qualität vor Verkauf)

1. Claude Code geht eine frische Installation im Sandkasten Bildschirm für Bildschirm durch (Checkliste: Verständlichkeit, Fachwörter, tote Enden, Wartezeiten, Fehlermeldungen) und liefert eine priorisierte Liste.
2. Eine Person ohne Technikhintergrund nutzt Trinity 20 Minuten, der Nutzer schaut schweigend zu.
3. Fehlermeldungen nennen immer die nächste Handlung. Ein hängender Ollama-Server nach dem Hochfahren wird erkannt und mit freundlicher Meldung behoben.

## D.10 Reihenfolge der Umsetzung

1. Verhalten und Aussehen (Stufe 1) im Setup.
2. Stimme lokal und Engine-Vergleich.
3. Sekretär-Vordertür, Hierarchie-Panel, Weichen-Messung, Zeitbudget.
4. Kurztour und „Entdecken“.
5. Layout (Aussehen Stufe 2).
6. Nach 1.0: Cloud-Stimme, eigene Stimme.

## D.11 Entscheidungen zum Commit (2026-11-09)

- **Altersangabe:** Für 1.0 Selbstauskunft „mindestens 18“, offen als Selbstauskunft gekennzeichnet. Der Junior-Modus (8.4) bleibt zurückgestellt; die Rechtsprüfung steht aus.
- **Ollama:** Das Setup installiert Ollama auf Knopfdruck (offizieller Installer, nach Bestätigung). Ein hängender Ollama-Server wird erkannt und neu gestartet (D.9.3).
- **Sprache zum Start:** offen; Annahme bis zur Entscheidung: Deutsch zuerst, Englisch wird wie bisher erkannt und beantwortet.
- **Preis und Verkaufsmodell:** offen (blockiert die Umsetzung nicht).
- **Weichen-Messung:** Schwelle 90 %. Die zweistufige Antwort bleibt aus.
- **Abgleich erledigt:** 4.5 und A.1 (Direktweg zu Groq, Aufgabentyp „Sprachausgabe“), 7.3 (Cloud-Stimme nach 1.0). Die STATUS-Entscheidungen vom 22.10. und 29.10. gelten bis zur bestandenen Weichen-Messung weiter.
