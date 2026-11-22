# Abgleich Zieldatei Abschnitte 35 bis 45 (Trinity Personal) mit dem Repository

> Stand 2026-11-21, achter Auftrag, Abschnitt 5 nachgetragen am 2026-11-22. Grundlage: `TRINITY_Zieldatei.md`
> Abschnitte 35–45 (seit Commit fb7a325 zur Umsetzung freigegeben) und ein
> Code-Abgleich des Arbeitsbranches `feature/hud-nocturne-v6`.
> Kennzeichnungen nach Zieldatei Abschnitt 12. Nach 45.7 wird nichts aus
> diesem Auftrag als IMPLEMENTIERT geführt, bevor 33.5 und die passenden
> Prüfungen aus Abschnitt 45 bestanden sind. Neues ist daher PROTOTYP.

## 1. Kurzfassung

- Trinity hat schon viele Bausteine einer persönlichen KI: Fakten-Datei mit
  Herkunft, Schlaf-Prüfung mit Rücknahme, Erinnerungssuche über den Vault,
  Ziele mit Meilensteinen und Aufgaben, Hinweis-Speicher mit Priorität,
  Datenschutz-Panel, Sicherung mit Prüfung und Rückspielen.
- Es fehlen die Querschnitts-Eigenschaften, die Abschnitt 45 prüft:
  Metadaten je Erinnerung (Status, Kontext, Datenklasse, Gültigkeit,
  Verlauf), das Durchreichen von Löschungen in abgeleitete Strukturen,
  Begründung und Rückmeldung bei Hinweisen, eine Datenübersicht mit
  abgeleiteten Indizes und Übertragungen.
- Ganz neu sind: persönliche Lebensbereiche (37), Entscheidungs-Akten (42),
  Wissenszentrale mit Import und Dokumentindex (40), Lernen für den Nutzer
  (41), Zeitleiste und Szenarien (43), Wissensgraph (36.3).
- Reihenfolge nach 34.9: zuerst Datenschutz und Richtigkeit (36, 38, 44, 37),
  dann neue Funktionen (42, 39, 40, 41, 43, 36.3).

## 2. Stand je Abschnitt

| Abschnitt | Thema | Kennzeichnung vorher | Beleg / Lücke |
|---|---|---|---|
| 35 | Zielbild Trinity Personal | VISION (Leitbild) | Leitbild ohne eigene Funktion. Erfüllt sich über 36–45. 35.2 (eine Instanz, eine Schnittstelle) gilt schon: ein Backend, ein HUD, Sprache und Chat. |
| 36.1/36.2 | Memory-Arten getrennt | PROTOTYP | Fakten `memory_service` (`Fakten/<datei>.md`, eine Zeile je Fakt), Sitzungen `Sessions/`, Einschätzungen `Schlaf/Einschätzungen.md` (`sleep_review._conclusions`), Projekte/Entscheidungen/FAQs als Ordner. Lücke: keine einheitliche Kennzeichnung der Art je Eintrag. |
| 36.3 | Wissensgraph | fehlt | Kein Graph. Nur Ordnerstruktur und Ziel-Verknüpfungen. |
| 36.4 | Herkunft, Sicherheit, Gültigkeit | PROTOTYP | `Fakten/trinity-herkunft.json` speichert je Text-Hash `{source, time}` (`memory_service.note_fact_origin`). Lücke: keine feste ID (Hash ändert sich beim Bearbeiten), kein Status FAKT/EINSCHÄTZUNG/SPEKULATION, keine Bestätigung, kein Kontext, keine Datenklasse, keine Gültigkeit, kein Verlauf alter Fassungen. Echter Vault hat noch keine Herkunftsdatei. |
| 36.5 | Widersprüche, Aktualisierung, Löschung | PROTOTYP | `memory_explorer.facts` zeigt „doppelt“, „möglicher Widerspruch“, „vielleicht veraltet“; `memory_explorer.change` bearbeitet und löscht mit Bestätigung und nennt `OTHER_COPIES`. Schlaf korrigiert höchstens 5 Fakten mit Beleg, Rücknahme über `sleep_review.undo`. Lücke: Löschen eines Fakts erreicht den Vektor-Index nicht (`memory_recall`, `vector_store`), Sitzungs-Kopien werden nicht gemeldet. |
| 36.6 | Retrieval und Nutzung | PROTOTYP | `memory_service._select_relevant_facts`, `MemoryRecall.search` (Top 2, Wert > 0,47). Lücke: kein Filter nach Kontext oder Datenklasse, Herkunft des Treffers nicht im Kontext sichtbar. |
| 37.1–37.3 | Persönliche Kontexte, Auswahl | PROTOTYP (nur privat/beruflich) | `policy_engine.CONTEXTS = ("personal","work")`, `workflows.CONTEXTS` gleich, HUD `context-bar.js`, `_ws_context_set`. Lücke: keine persönlichen Lebensbereiche (Gesundheit, Familie, Finanzen …), kein Vorschlag eines Bereichs, aktiver Kontext nur im Speicher. |
| 37.4 | Schutz vor Vermischung | PROTOTYP | Datenräume privat/beruflich in `policy_engine.context_scope`, Datenschleuse `current_scope`. Lücke: innerhalb von „privat“ keine Trennung. |
| 37.5 | Bewusster Transfer | fehlt | Kein Übernahme-Ablauf mit Freigabe zwischen Bereichen. |
| 38.1/38.2 | Auslöser proaktiver Hinweise | PROTOTYP | `proactive_agent.maybe_get_message` (Optimierungsvorschlag, Budget, 4 h Stille, Wochenfrage), Ziel-Prüfungen `goal_agent.due_goals`. Lücke: Auslöser Frist, Stillstand, neue Quelle fehlen; Auslöser wird nicht gespeichert. |
| 38.3 | Priorisierung, Disziplin | PROTOTYP | `notice_store.PRIORITIES`, `notices.min_priority`, Ruhezeiten nur für Ziele (`goal_agent._quiet_now`). Lücke: keine globalen Ruhezeiten, keine Tagesgrenze, keine Bündelung, kein Ablaufdatum, `_maybe_speak_proactive_message` prüft den Tageszyklus nicht. |
| 38.4 | Hinweis ≠ Handlung | IMPLEMENTIERT (bestehend) | Freigaben laufen über den Freigabe-Ablauf; Hinweise lösen nichts aus. Test fehlt als eigener Nachweis für 45.4. |
| 38.5 | Nutzerkontrolle | PROTOTYP | `proactive.enabled`, Not-Aus `_halted`, Kategorie-Filter im Panel. Lücke: keine Rückmeldung „hilfreich / unnötig / falsch“, keine Pause für eine Zeit. |
| 39.1/39.2 | Objekttypen Ziel/Projekt/Aufgabe/Routine | PROTOTYP | `Ziele/<slug>/meta.json`, `goal_type` business/personal/technical, Meilensteine, Aufgaben. Lücke: Projekt und Routine fehlen als Typ. |
| 39.3 | Vom Ziel zum Plan | PROTOTYP | `GoalPlan` (`decisions.py`), Vorschläge mit Genehmigung. Lücke: Annahmen, Risiken, Abhängigkeiten, Fälligkeiten. |
| 39.4 | Fortschritt und Anpassung | PROTOTYP | `goal_agent.progress` zählt abgehakte Punkte, `review_goal`. Lücke: Blocker, Fälligkeit, Archiv erreichter Ziele mit Ergebnis (nur abgebrochene werden archiviert). |
| 39.5 | Autonomie, Prioritäten | PROTOTYP | Vorschläge nur mit Genehmigung, `priority`. Ausreichend für PROTOTYP. |
| 40 | Personal Knowledge Center | fehlt (Bausteine) | `attachments.py` liest Dateien nur fürs Gespräch, `file_access.py` setzt Ordner-Rechte, `codebase_rag.py` nur Code. Lücke: Import-Ablauf, Dokument-Index, Suche nach Name/Pfad/Datum, Rechte je Quelle, Quellenbeleg in Antworten. |
| 41 | Personal Learning | fehlt | `learn_agent.py` lernt für Trinity (`Skills/`). Lücke: Lernprofil des Nutzers, Lernplan, Wiederholung in Abständen, bewertete Selbsttests. |
| 42 | Entscheidungsunterstützung | fehlt | `decisions.py` ist Jev (Modell-Entscheidungen), `Entscheidungen/` leer, „Denk gründlich nach“ (`fugu_coordinator`) speichert nichts. Lücke: Entscheidungs-Akte mit Optionen, Kriterien, Annahmen, Unsicherheit, Empfehlung getrennt von Nutzer-Entscheidung, Rückblick-Termin. |
| 43 | Timeline, Szenariomodell | fehlt | Nur Rohstoff: Ziel-Log, Sitzungen, Schlafberichte. |
| 44.1/44.2 | Datenhoheit, Datenarten | PROTOTYP | `main._privacy_info`, `backup.AREAS`. Lücke: abgeleitete Daten (Vektor-Index, Code-Index) nicht als solche ausgewiesen. |
| 44.3 | Zugriffe und Datenflüsse | PROTOTYP | Audit-Ansicht (`policy_engine.read_audit`), Agenten-Zugriff `agent_registry.area_access`. Lücke: Liste vergangener Übertragungen nach außen (Ereignis `outbound_request` wird geloggt, aber nicht gezeigt), Freigaben ohne Datum. |
| 44.4 | Export, Migration, Wiederherstellung | PROTOTYP | `BackupService.create/check/restore`, `docs/product/backup-format.md`. Lücke: abgeleitete Daten werden mitgesichert statt markiert, keine Prüfung vor und nach einer Migration. |
| 44.5 | Keine Datenbindung | IMPLEMENTIERT (bestehend) | Vault ist Markdown, Sicherung ist ZIP mit offenem Format. |
| 45 | Qualität und Abnahme | — | Prüfliste. Je Schritt unten genannt, welche Punkte aus 45 als Test vorliegen. |

## 3. Schritte dieses Auftrags

Ein Commit je Schritt, Muster `typ: … (Trinity Personal, Schritt N)`.

| Schritt | Inhalt | Abschnitt | Prüfung aus 45 |
|---|---|---|---|
| 0 | Zieldatei 35–45 committet, Kopf auf „freigegeben“ | — | — |
| 1 | Dieses Dokument, STATUS-Abschnitt | alle | — |
| 2 | Echter Lauf Update und Rückkehr mit Test-Setup (nicht `C:\Trinity`) | 7.x Rest | — |
| 3 | Memory-Metadaten (ID, Status, Bestätigung, Kontext, Datenklasse, Gültigkeit, Verlauf), Löschen bis in den Vektor-Index, Abruf nach Kontext/Datenklasse, echte Migration mit Sicherung | 36.4–36.6 | 45.2 |
| 4 | Hinweis-Steuerung: Grund, Datenbasis, Ablauf, Rückmeldung, Tageszyklus, Ruhezeiten, Tagesgrenze, Bündelung, Auslöser Frist/Stillstand | 38 | 45.4 |
| 5 | Datenübersicht: Quellen, abgeleitete Indizes, Übertragungen, Freigaben mit Datum, Sicherung markiert abgeleitete Daten, Migrations-Prüfung | 44 | 45.3 (Teil) |
| 6 | Persönliche Lebensbereiche unter „privat“, Sichtbarkeit, Abruf je Bereich, Transfer mit Freigabe | 37 | 45.3 |
| 7 | Entscheidungs-Akte in `Entscheidungen/`, Rückblick-Termin | 42 | 45.5 |
| 8 | Ziele: Projekt/Routine, Annahmen, Risiken, Abhängigkeiten, Blocker, Fälligkeit, Archiv erreichter Ziele | 39 | 45.5 |
| 9 | Wissenszentrale: Import, Dokument-Index, Suche nach Name/Pfad/Datum, Rechte je Quelle | 40 | 45.2/45.3 |
| 10 | Lernen für den Nutzer: Profil, Wiederholung in Abständen, bewertete Selbsttests | 41 | 45.5 |
| 11 | Zeitleiste, Versionen, Szenarien | 43 | 45.5 |
| 12 | Wissensgraph, nur aus Quellen abgeleitet | 36.3 | 45.2 |
| Ende | Abschlussbericht in STATUS.md, kein Merge nach `main` | — | — |

## 4. Entscheidungen (Nutzer, 2026-11-21) und Annahmen

Entscheidungen des Nutzers:

- Umfang: alle Abschnitte 35–45. Der Kopf der Zieldatei sagt jetzt
  „zur Umsetzung freigegeben“.
- Claude Code committet die Zieldatei-Ergänzung des Nutzers (Schritt 0).
- `policy_engine.py` darf für die persönlichen Lebensbereiche (Schritt 6)
  geändert werden. `data_gate.py`, Freigabe-Ablauf, Update- und
  Integritätsmechanismus und `identity.md` bleiben gesperrt.
- Die echten Fakten bekommen ihre Metadaten mit vorheriger Sicherung.
- Kein Merge nach `main`.

Annahmen von Claude Code (mit Vorschlag, gelten bis der Nutzer etwas anderes
sagt):

- **Metadaten getrennt vom Text.** Die Fakten-Datei bleibt Byte für Byte
  gleich. Metadaten stehen in `Fakten/trinity-herkunft.json` (nur Felder,
  kein Inhalt). Alte Fassungen eines Fakts stehen als Markdown-Notiz im
  Vault (Regel 8: Inhalte nie in rohem JSON).
- **Neue Felder starten als „unbestätigt“.** Status FAKT nur, wenn der
  Nutzer den Fakt selbst gesagt hat (`remember`, `edit`, `setup`). Aus
  Gesprächen gezogene Fakten (`auto`) sind EINSCHÄTZUNG, bis der Nutzer sie
  bestätigt.
- **Kontexte bleiben zwei.** `CONTEXTS` bleibt `personal`/`work`.
  Persönliche Lebensbereiche sind eine eigene Liste unter `personal` und
  geben keine neuen Rechte. Ein Bereich mit dem Namen „work“ oder „Arbeit“
  wird nie zum beruflichen Kontext (Test).
- **Abgeleitete Daten sind ersetzbar.** Vektor-Index und Dokument-Index
  werden aus den Quellen neu gebaut. Löschen einer Quelle löscht ihre
  abgeleiteten Einträge. Eine Sicherung kann sie auslassen.
- **Neue Funktionen sind PROTOTYP.** Kennzeichnung IMPLEMENTIERT erst nach
  echter Nutzung und den Prüfungen aus 45 (45.7).
- **Keine Cloud für Neues.** Alles aus diesem Auftrag läuft lokal. Ein
  externer Aufruf, falls nötig, nur durch die Datenschleuse und nur mit den
  bestehenden Opt-ins.

## 5. Stand nach dem Auftrag (2026-11-22)

Alle Schritte 0–12 sind umgesetzt, getestet und committet. Neues ist
PROTOTYP (45.7). Was je Schritt nicht gebaut wurde, steht in STATUS.md
unter „Nicht gebaut“.

| Abschnitt | Kennzeichnung nachher | Schritt | Rest offen |
|---|---|---|---|
| 35 | VISION (Leitbild) | — | Erfüllt sich über 36–45. |
| 36.1/36.2 | PROTOTYP | 3 | Jeder Fakt trägt seine Art (FAKT, EINSCHÄTZUNG, SPEKULATION). |
| 36.3 | PROTOTYP | 12 | Panel „Zusammenhänge“, nur aus freigegebenen Quellen, jede Beziehung mit Datei, nichts gespeichert. Keine Schlussfolgerungen (gewollt), kein Chat-Befehl. |
| 36.4 | PROTOTYP | 3 | ID, Status, Bestätigung, Kontext, Datenklasse, Gültigkeit, Verlauf. Echte Fakten mit Sicherung migriert. |
| 36.5 | PROTOTYP | 3 | Löschen erreicht den Suchindex. Kopien in Session-Dateien und Schlaf-Sicherungen werden nur genannt. |
| 36.6 | PROTOTYP | 3 | Abruf nach Datenklasse, Nutzung, Kontext und Gültigkeit, auch im Langzeit-Abruf (Fix 7edbc31). |
| 37.1–37.3 | PROTOTYP | 6 | Lebensbereiche unter „privat“, ohne neue Rechte. Automatische Bereichs-Vorschläge nicht gebaut. |
| 37.4 | PROTOTYP | 6 | Sitzungen und Fakten je Bereich getrennt. |
| 37.5 | PROTOTYP | 6 | Vertrauliche und geheime Fakten wechseln den Bereich nur nach Bestätigung, protokolliert ohne Text. |
| 38.1/38.2 | PROTOTYP | 4, 8 | Auslöser und Grundlage je Hinweis, Frist-Hinweis (Schritt 8). Auslöser Stillstand und neue Quelle fehlen. |
| 38.3 | PROTOTYP | 4 | Ruhezeit, Tagesgrenze, Bündelung, Ablauf, Prüfung des Tageszyklus. Tageszähler nur im Speicher. |
| 38.4 | IMPLEMENTIERT (bestehend) | — | Unverändert. |
| 38.5 | PROTOTYP | 4 | Rückmeldung hilfreich/unnötig/falsch, Pause, Themen stumm. Rückmeldung wirkt noch nicht automatisch. |
| 39.1–39.5 | PROTOTYP | 8 | Projekt/Routine, Fristen, Annahmen, Risiken, Blocker, Reihenfolge, Abschluss und Archiv. Projekt und Routine nur im Panel. |
| 40 | PROTOTYP | 9 | Quellen mit Rechten, Einlesen, Dokument-Index, Suche nach Wortlaut und Bedeutung mit Filter nach Dateiname, Datum und Art, nur lokal. |
| 41 | PROTOTYP | 10 | Lernprofil, Plan, Karten mit Wiederholung in Abständen, Selbstbewertung. Keine Erinnerung an fällige Karten. |
| 42 | PROTOTYP | 7 | Entscheidungs-Akte in `Entscheidungen/` mit Prüfdatum und Erinnerung. Kein eigenes Panel. |
| 43 | PROTOTYP | 11 | Zeitleiste aus freigegebenen Quellen, Versionen mit Vergleich, Szenarien als Rechnung aus Annahmen. Alter Stand nicht zurückholbar. |
| 44.1/44.2 | PROTOTYP | 5 | Speicherorte mit abgeleiteten Daten markiert. |
| 44.3 | PROTOTYP | 5 | Übertragungen nach außen (30 Tage) und Freigaben mit Datum. |
| 44.4 | PROTOTYP | 5 | Sicherung lässt abgeleitete Daten aus, Prüfung vor einer Migration. |
| 44.5 | IMPLEMENTIERT (bestehend) | — | Unverändert. |
| 45 | — | alle | Je Schritt automatische Tests. Echte Nutzung steht aus, davon hängt IMPLEMENTIERT ab. |
