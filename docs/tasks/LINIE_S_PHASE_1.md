> Ausgelagert aus `TRINITY_Zieldatei.md` v5.4, Anhang B (Stand Commit 3c1e6d9), am 2026-11-16 nach Nutzer-Entscheidung OE-4 (`docs/architecture/v6-abgleich.md`). Wortlaut unverändert. Verweise auf Abschnitte meinen die Zieldatei; bei Konflikten gilt die Zieldatei.

# Anhang B — AUFTRAG: Linie S, Benchmark bauen (Phase 1: Rahmen + Basiswert)

> Ausgelagert ursprünglich aus der Zieldatei v4.0 (Abschnitt "Linie S"). Inhalt unverändert übernommen, außer den markierten Stellen **[v5.2]**. Verbindliche Ziele und Abnahmekriterien stehen in dieser Zieldatei, Abschnitt 9.
> Dieses Dokument gehört zum geschützten Benchmark-Maßstab (Regel ⑦). Es ändert nur der Nutzer bzw. Claude Code auf ausdrückliche Anweisung, nie Trinity selbst.

Lies zuerst CLAUDE.md, STATUS.md und TRINITY_Zieldatei.md (Abschnitt 9, "Linie S"), fasse in 3 Sätzen zusammen und arbeite dann ohne weitere Rückfrage bis zum Stopppunkt.

## B.1 ZIEL

Wiederholbarer Benchmark, der misst, wie gut Trinity (a) sich selbst programmiert (S1) und (b) sich unterhält (S2), und Modelle vergleichbar macht. Messen vor Bauen: In dieser Phase wird nichts an Trinitys Verhalten verbessert, nur gemessen. Ausnahme: Schritt 6 (Wirkungs-Rückfrage), weil er die Kennzahl erst messbar macht.

**[v5.2] Einordnung:** Die Aufgabenstufen unten messen die Kern-Diff-Variante der Selbstentwicklung und bleiben als Basiswert erhalten (auch für den Entwicklermodus). Aufgaben für Erweiterungen (Theme bauen, Skill anlegen, Verhalten per Regel-Datei ändern) kommen in Phase 2, sobald die Erweiterungs-Schnittstelle steht.

## B.2 RAHMEN

- Ort: tools/beta_scenarios/linie_s/, Konventionen wie rag_eval.py und codegen_benchmark.py (Sandkasten über sandbox.enter_sandbox, umgeleitete Logs, Ergebnisse als JSON + Tabelle).
- Echte logs/, memory/, .selfdev/, config/ und der echte Vault bleiben unberührt: Hash-Vergleich vor und nach jedem Lauf. Nach jedem Lauf mit 14B-Modell: ollama stop.
- Keine Keys in Code, Ergebnissen oder Logs. Keine Modelle herunterladen ohne meine Freigabe.
- RAM: Ich rüste nicht auf (16 GB). Lokale Modelle über 14B werden NICHT geladen. Jeder lokale Lauf läuft mit dem bestehenden RAM-Schutz (memory_guard).

## B.3 MASSSTAB-SCHUTZ (wichtig)

- Versteckte Prüfskripte und die 8 finalen Aufgaben liegen NICHT im Repo, sondern in %USERPROFILE%\trinity-benchmark-private\ (außerhalb von Repo und Vault). Der Runner liest sie von dort; fehlt der Ordner, laufen nur die offenen Aufgaben.
- tools/beta_scenarios/linie_s/ und der Privatordner sind für Selbstentwicklung gesperrt: nicht als Zieldatei wählbar (validate_target_files bzw. Schutzliste), nicht im Codebase-RAG (rag.extra_skip_dirs prüfen), nicht im Worktree-Snapshot-Inhalt, den das Modell sieht.
- Test dafür: ein Vorschlag mit Ziel in diesen Pfaden wird abgelehnt.

## B.4 TEIL 1, S1 (Selbst programmieren)

1. 24 Aufgaben in 6 Stufen à 4: (1) neue Funktion samt Aufruf, (2) Verhalten einer bestehenden Methode ändern, (3) Fehler beheben mit vorhandenem rotem Test, (4) Änderung über zwei Dateien, (5) neuer Intent (INTENT_KEYWORDS + handle_<name>), (6) Test zu bestehendem Code schreiben. Die 6 Aufgaben aus codegen_benchmark.py übernehmen (Stufen 1, 2, 5).
2. Jede Aufgabe: Beschreibung, Zieldatei(en), Ausgangszustand (kleines Fixture-Repo oder Patch gegen festen Commit) plus VERSTECKTES Verhaltensskript.
3. Bewertung ohne Modell als Richter: Patch wendet sich an, compile() ok, verstecktes Skript besteht, Testsuite grün (ohne Live-Modell-Test), change_check ok, bei Intents zusätzlich intent_probe.
4. Pro Aufgabe 3 Läufe. Erfasse: bestanden im ersten Versuch, nach einem Reparaturversuch, Dauer, Tokens, Anfragen, Fehlergrund.
5. Aufteilung: 16 "tune" (im Repo-Ordner), 8 "final" (im Privatordner). Finale nie zum Einstellen benutzen.

## B.5 TEIL 2, S2 (Unterhaltung)

1. 40 Fragen in 7 Gruppen: Smalltalk, Wissen, Selbstfragen zu Trinitys Aufbau, Bezug auf Gedächtnis/Fakten, Mehrschritt-Gespräche, Befehl-oder-Gespräch, nicht beantwortbare Fragen. Quelle: echte Fragen aus logs/interactions.json (anonymisiert: keine Namen, Pfade, Schlüssel); fehlende Gruppen synthetisch ergänzen und kennzeichnen.
2. Erfundene Angaben automatisch zählen: Wahrheitsliste aus dem Repo (Standardwerte aus settings.example.json, Dateinamen, Modellnamen, Konstanten). Jede Zahl/Datei/Einstellung in einer Selbstfrage-Antwort, die nicht passt, zählt. Ziel: unter 1 pro 20 Antworten.
3. Hilfsrichter nur für Nützlichkeit (1 bis 5) und Stil, anhand der Kriterien in config oder GESPRAECHSKRITERIEN.md (liefere ich nach; bis dahin diese Entwurfsliste: direkt, ehrlich bei Unwissen, Du-Form, kurz bei einfachen Fragen, keine Floskeln). Richter nie dasselbe Modell wie der Kandidat; 20 Stichproben zur manuellen Gegenprüfung durch mich ablegen.
4. Messe auch die Zeit bis zum ersten Token.

## B.6 TEIL 3, Datenschleuse (S1.6), nur Lecktest + Schnittstelle

1. Lecktest: Köder im Kontext (falsche Schlüssel, Tokens, Pfade mit Benutzernamen, ein Vault-Auszug). Das protokollierte Ausgangs-Payload darf null Treffer enthalten. Ohne Schleuse erwartungsgemäß rot; der Test muss nur korrekt messen.
2. Die Schleuse selbst NICHT bauen. Nur die Schnittstelle: eine Funktion, die jeden Cloud-Aufruf passiert (Platz in cloud_llm_service.py), standardmäßig durchlässig.
3. **[v5.2]** Köder zusätzlich je Datenklasse aus Zieldatei 4.5 anlegen (persönlich, vertraulich, geheim), damit der Test später die Freigaben je Aufgabentyp prüfen kann. Gebaut wird die Klassifizierung in dieser Phase nicht.

## B.7 RUNNER

1. Adapter für Ollama und für OpenRouter über cloud_llm_service.py (base_url https://openrouter.ai/api/v1, nur Modell-IDs mit :free). Modell-IDs zur Laufzeit aus der Modellliste ziehen (die Liste rotiert); Modell-ID, Datum, Ollama-Version und Temperatur ins Ergebnis schreiben. Liste auch die gelisteten Free-Coder-Modelle ab 30B auf (für Phase 2). **[v5.2]** Modellnamen aus Entwürfen (z. B. Poolside Laguna) sind Kandidaten, keine Annahme: nur verwenden, was die Liste zur Laufzeit tatsächlich ausgibt.
2. Limiter: 20 pro Minute, Tageszähler (Standard 900, konfigurierbar, mein Limit ist 1.000), Pause bei 429, kein Retry-Sturm (Fehlversuche können zählen), sofortiger Abbruch bei 402.
3. Kandidaten konfigurierbar. A qwen2.5-coder:14b lokal (Referenz), B großer Coder über OpenRouter (falls gelistet), C weiteres Free-Modell, D bezahltes API-Modell optional. In Phase 1 läuft NUR A.

## B.8 SCHRITT 6: WIRKUNGS-RÜCKFRAGE (S1.8)

Nach jedem Deploy sendet Trinity nach einer konfigurierbaren Wartezeit (Standard 24 h) eine Telegram-Nachricht mit zwei Buttons "Ja / Nein" ("Hat es getan, was du wolltest?"). Antwort wird im Vorschlag gespeichert (effect_confirmed, confirmed_at). Nur Whitelist-User, idempotent, Telegram-Attrappe in Tests. Fehlt Telegram, bleibt es still (Regel ⑤).

## B.9 TESTS

Unit-Tests für Bewertung, Wahrheitsliste, Limiter (Zeit gemockt), Adapter (gemockt), Lecktest-Messung, Maßstab-Schutz und Wirkungs-Rückfrage. Alle bisherigen Suiten bleiben grün. Neue Tests nutzen weder echte Logs noch echte Modelle.

## B.10 REIHENFOLGE

1. S1-Aufgaben + Prüfskripte (inkl. Privatordner-Mechanik und Schutz)
2. S2-Fragen + Wahrheitsliste
3. Runner + Adapter + Limiter
4. Lecktest + Schleusen-Schnittstelle
5. Basislauf mit Kandidat A (S1 tune + S2), Bericht
6. Wirkungs-Rückfrage

## B.11 STOPPPUNKT

Danach STATUS.md aktualisieren (neuer Abschnitt: Datum, Zahlen, beim Bauen gefundene Fehler), committen, HALTEN. Nicht die finalen Aufgaben auswerten, nicht B bis D laufen lassen, keine Schleuse bauen. Zeige mir den Basiswert und schlage die nächsten Kandidaten vor.

## B.12 SPÄTER (Phase 2, nicht jetzt)

- Ergebnisse der Mehrmodell-Läufe in einem für Fugu lesbaren Format exportieren; NICHT in memory/fugu_router.json schreiben, bevor ich es freigebe.
- Entscheidungsschwellen: großes Modell ≥15 Punkte über A und höchstens 10 Punkte unter der besten Cloud-Option → Hardware lohnt sich (Zieldatei 9.3, Entscheidungshilfe, keine automatische Entscheidung).
- **[v5.2]** Benchmark-Aufgaben für Erweiterungen ergänzen, sobald die Erweiterungs-Schnittstelle steht.

## B.13 REGELN

Architektur-Regeln der Zieldatei gelten. TRINITY_Zieldatei.md und CLAUDE.md nicht ändern, auch die Doku-Vorschläge aus P1.4 nicht übernehmen, bevor ich es freigebe. Unklarheiten: sinnvollste Annahme treffen, in STATUS.md dokumentieren.
