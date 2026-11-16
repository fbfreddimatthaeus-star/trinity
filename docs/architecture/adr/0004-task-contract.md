# ADR 0004: Task Contract

- **Status:** Vorgeschlagen (Claude Code, 2026-11-16). Gilt erst nach Freigabe durch den Nutzer.
- **Zieldatei:** v6.0 17.1 bis 17.6, 24.1 Schritt 4, 24.2, 24.3
- **Offene Entscheidungen:** OE-12, OE-16 (`docs/architecture/v6-abgleich.md`)

## Kontext

Unternehmensaufgaben kommen als strukturierte Tasks (24.2). Das Task-Objekt hat feste Felder (17.3) und zwölf Zustände (17.4). Jede Statusänderung wird mit Zeit, Akteur, Grund und Version protokolliert. Doppelarbeit wird über Owner, Lease und Versionierung verhindert, nicht über Absprachen zwischen Modellen. Wiederholte Events werden idempotent verarbeitet (17.5). Der Abschlussbericht hat ein festes Format (17.6). Geheimnisse gehören nie in eine Task.

## Ist-Stand im Code

- **Interne Aufgaben** (`backend/services/task_manager.py`): fünf Zustände `running`, `paused`, `completed`, `failed`, `cancelled` (Zeile 34). `TaskStatus` (Zeile 92) hat `task_id`, `task_type`, `description`, `status`, `progress`, `current_step`, `started_at`, `estimated_completion`, `result`, `error`, `updates`, `finished_at` und Schalter für Ansage, Abbruch und Pause. Acht Typen stehen in `TASK_TYPES`, darunter Lernen, Recherche, Code, Selbstentwicklung und Trainingslager. Start und Ende stehen in `logs/interactions.json` (Regel 3). Der Zustand lebt im Speicher.
- **Ziele** (`backend/agents/goal_agent.py:70`): `planned`, `active`, `paused`, `achieved`, `cancelled`, gespeichert als Notizen im Vault unter `Ziele/`.
- **Freigaben** (`backend/dashboard/approvals.py`): Arten `payment`, `budget`, `goal`, `self_dev`.
- Es fehlen: Tenant, Owner, Akzeptanzkriterien, Abhängigkeiten, Versionen, Events mit IDs, Lease und Ergebnisbericht.

## Entscheidung (Vorschlag)

1. **Eigener Vertrag neben der internen Aufgabe.** Ein `TaskContract` mit allen Feldern aus 17.3 plus `schema_version`. Die interne `TaskStatus` bleibt der Ausführungsmotor für lokale Arbeit. Führt Trinity eine Work-Task aus, verweist der Vertrag auf den lokalen Lauf (`local_task_id`). HUD, Presence-Schicht und Tests der internen Aufgaben ändern sich dadurch nicht.

2. **Zustände und erlaubte Übergänge**

   | Von | Nach |
   |---|---|
   | `draft` | `queued`, `cancelled` |
   | `queued` | `offered`, `cancelled`, `expired` |
   | `offered` | `accepted`, `rejected`, `expired`, `cancelled` |
   | `accepted` | `in_progress`, `cancelled` |
   | `in_progress` | `blocked`, `review`, `approval_required`, `cancelled` |
   | `blocked` | `in_progress`, `cancelled`, `expired` |
   | `approval_required` | `in_progress`, `rejected`, `cancelled`, `expired` |
   | `review` | `completed`, `rejected`, `in_progress` |
   | `completed`, `rejected`, `cancelled`, `expired` | keine (Endzustände) |

   Jeder andere Übergang wird abgewiesen. Jeder Übergang erzeugt ein Event `{event_id, task_id, version, from, to, actor, reason, at}`.

3. **Abbildung des Ist-Stands**

   | Heute | Task Contract |
   |---|---|
   | `running` | `in_progress` |
   | `paused` (durch den Nutzer) | `blocked`, Grund „pausiert“ |
   | wartet auf Freigabe (`approvals.py`) | `approval_required` |
   | `completed` | `review`, dann `completed`, wenn die Akzeptanzkriterien geprüft sind |
   | `failed` | technischer Fehler wird `blocked` mit Grund, fachliche Ablehnung wird `rejected` (OE-12) |
   | `cancelled` | `cancelled` |
   | Ziel `planned` | `draft` |
   | Ziel `active` | `in_progress` |
   | Ziel `paused` | `blocked` |
   | Ziel `achieved` | `completed` |
   | Ziel `cancelled` | `cancelled` |

   Private Tasks bekommen `tenant_id = "personal"`.

4. **Idempotenz und Versionen.** Jedes Event hat eine `event_id`. Ein Empfänger merkt sich verarbeitete IDs und ignoriert Wiederholungen. Jede Änderung nennt die Version, auf der sie beruht. Weicht diese ab, wird die Änderung abgewiesen und als Konflikt sichtbar. Es gibt keine automatische Zusammenführung.

5. **Lease statt stiller Übernahme.** `in_progress` hat einen Owner und `lease_until`. Läuft die Lease ab, wird die Task als Konflikt markiert und nicht von einem anderen Agenten übernommen (17.5).

6. **Ergebnisbericht** als eigenes Objekt mit den Feldern aus 17.6. Artefakte, Quellen und Tests stehen nur als Referenzen darin, nie als Kopie vertraulicher Dokumente. Schlüssel oder Tokens stehen nie darin. Ein Test prüft das mit demselben Scanner wie die Datenschleuse.

7. **Keine stille Übernahme ins private Gedächtnis.** Ein Ergebnis aus einem Work Context geht nie automatisch in den Vault (17.6, letzter Absatz). Die Policy Engine (ADR 0003) prüft eine bewusste Übernahme als eigene Aktion.

8. **Annehmen, ablehnen, zurückstellen** (24.2). Diese Aktionen bietet die Inbox im HUD (Schritt H4), sobald es echte Work-Tasks gibt. Bis dahin zeigt die Inbox nur interne Freigaben, Rückfragen und Aufgaben sowie klar markierte Mock-Einträge.

## Alternativen

- **`TaskStatus` um alle Felder erweitern:** Das vermischt den lokalen Ausführungsmotor mit einem Vertrag zwischen Parteien. Es würde HUD, Presence-Schicht und viele Tests brechen.
- **Ein fremdes Task-Format übernehmen**, z. B. das Task-Objekt aus A2A (zu verifizieren: Zustände und Felder des aktuellen Standes): Das bringt Austauschbarkeit, deckt aber `offered`, `review` und `expired` nicht sicher ab. Vorschlag: Eine Abbildung auf A2A kommt erst mit 24.1 Schritt 11.
- **Gewählt:** eigener, versionierter Vertrag mit fester Übergangstabelle. Der lokale Motor bleibt unverändert.

## Folgen

- Neue Tests: Übergangstabelle (jeder verbotene Übergang wird abgewiesen), Idempotenz (doppeltes Event ändert nichts), Versionskonflikt, Bericht ohne Geheimnisse.
- Der Pilot nach 24.4 kann auf `web_research_agent.py` und `task_manager.py` aufsetzen (OE-16).

## Offene Punkte

- OE-12: Abbildung von `failed` (Vorschlag oben).
- OE-16: Pilot-Workflow.
- Dauer einer Lease und wer einen Konflikt entscheidet: legt die Organisation fest. Vorschlag für private Tasks: der Nutzer.
