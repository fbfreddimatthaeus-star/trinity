# ADR 0001: Kontexte und Datenräume

- **Status:** Angenommen als Richtung (2026-11-17, Zieldatei v6.0 freigegeben, Entscheidungen unten). Gebaut wird nur mit eigenem Auftrag.
- **Zieldatei:** v6.0 15.1, 15.2, 16.4, 18.3, 24.1 Schritt 1, 24.2
- **Entscheidungen:** OE-9 (angenommen 2026-11-16), OE-14 (entschieden 2026-11-17), siehe `docs/architecture/v6-abgleich.md`

## Kontext

v6.0 trennt eine persönliche Instanz in einen Personal Context und beliebig viele Work Contexts, einen je Organisation (16.4). Zwischen Kontexten gibt es keine automatische Daten- oder Memory-Übertragung. Retrieval muss nach Tenant, Datenraum, Projekt und Berechtigung filtern, bevor Inhalte an ein Modell gehen (18.3). Die Oberfläche muss den aktiven Kontext eindeutig zeigen (24.2).

Begriffe aus 24.1 Schritt 1, die diese ADR festlegt: Personal Context, Work Context, Tenant, Work Endpoint, Project Memory, Agent Identity.

## Ist-Stand im Code

- Eine Instanz kennt genau einen Kontext: den Nutzer. Kein `tenant_id`, kein `context_id`, keine Organisation im Backend.
- Gedächtnis ist der Obsidian Vault (Architektur-Regel 8): `identity.md`, `Fakten/`, `Sessions/`, `Projekte/`, `Entscheidungen/`, `FAQs/`, Ziele in `Ziele/` (`backend/agents/goal_agent.py:68`).
- Die Datenschleuse ordnet nach **Aufgabentyp**, nicht nach Kontext: `backend/services/data_gate.py:56` `TASK_POLICIES`. Sie kennt schon einen Filter gegen Vault-Inhalte: `data_gate.py:266` `vault_lines()` sammelt Zeilen, die das Gerät nie verlassen dürfen.
- Ordnerfreigaben haben die Form `FolderRule(path, write, cloud)` (`backend/services/file_access.py:30`).
- Im Renderer gibt es keine Kontexttrennung. Das neue HUD (Schritt H3) zeigt Personal und Work nur als Vorschau: Work ist Mock, der Zustand lebt nur im Renderer und wird nicht gespeichert.

## Entscheidung (Vorschlag)

1. **Begriffe**

   | Begriff | Festlegung |
   |---|---|
   | Personal Context | `context_id = "personal"`. Das heutige Verhalten, unverändert. |
   | Work Context | `context_id = "work:<connection_id>"`, genau einer je Organisationsverbindung (ADR 0002). |
   | Tenant | `organization_id` aus dem Connection Record. Ein Work Context gehört zu genau einem Tenant. |
   | Work Endpoint | Der authentifizierte Ein- und Ausgang einer Verbindung für Tasks und Statusmeldungen. Es gibt nur einen je Verbindung. |
   | Project Memory | Wissen eines Projekts der Organisation. Es liegt bei der Organisation und wird über den Work Endpoint gelesen, nicht im Vault gespiegelt. |
   | Agent Identity | `agent_id` plus Eigentümer (Nutzer oder Organisation) plus Scope. Der persönliche Hauptagent hat im Work Context eine eigene, von der Organisation sichtbare Identität, die keine privaten Daten trägt. |

2. **Kontext ist Pflichtfeld.** Jeder Modellaufruf, jede Gedächtnis-Abfrage, jeder Durchlauf der Datenschleuse und jede Task trägt einen `context_id`. Fehlt er, gilt `"personal"`. Damit ändert sich für Personal nichts, und bestehende Aufrufer laufen weiter.

3. **Datenräume als getrennte Speicherorte**

   | Datenraum (18.3) | Ort | Zugriff |
   |---|---|---|
   | Personal Memory | bestehender Vault | nur `personal` |
   | Work Context Cache | eigener Ordner je Verbindung außerhalb des Vaults, z. B. `work/<connection_id>/cache/`, mit Ablaufzeit | nur der zugehörige Work Context |
   | Project, Department, Enterprise Memory | bei der Organisation | nur über den Work Endpoint, gefiltert durch die Policy Engine (ADR 0003) |
   | External / Partner Context | bei der Organisation, mit eigenem Scope und Ablaufdatum | nach 24.1 Schritt 11, nicht in dieser Stufe |

4. **Retrieval filtert vor dem Modell.** Die Gedächtnis-Abfrage bekommt den `context_id` und liefert nur den passenden Raum. Im Work Context gehen weder `identity.md` noch `Fakten/` noch `Sessions/` in den Prompt. Es gehen nur die Interaktionspräferenzen hinein, die der Nutzer feldweise geteilt hat (16.3, OE-14).

5. **Leckschutz wiederverwenden.** Für Work-Aufrufe sperrt die Datenschleuse alle Zeilen aus `vault_lines()`, wie sie es heute für Cloud-Aufrufe tut. Ein Lecktest je Kontext belegt: Kein Vault-Inhalt erscheint in einem Work-Payload.

6. **Wechsel nur durch den Nutzer.** Trinity wechselt den Kontext nie selbst. Der aktive Kontext steht immer sichtbar in der Topbar. Sprachbefehle laufen im Personal Context, bis entschieden ist, wie ein Wechsel per Sprache bestätigt wird.

## Alternativen

- **Eigene Instanz je Organisation** (wie Portable): Das trennt am stärksten, widerspricht aber 16.4 („ein persönlicher Agent, mehrere Arbeitskontexte“). Außerdem verdoppelt es Modelle und RAM, was bei 16 GB nicht passt.
- **Ein Vault mit Markierungen je Kontext:** Das ist einfach, aber eine vergessene Markierung reicht für ein Leck. Es widerspricht 18.3 („keine implizite Vererbung“).
- **Gewählt:** eine Instanz, getrennte Speicherorte, Kontext als Pflichtfeld mit Personal als Standard.

## Folgen

- Die Signaturen von Gedächtnis-Abfrage, Datenschleuse und Task-Verwaltung bekommen einen optionalen Parameter `context_id`.
- Personal bleibt Vollprodukt (v6.0 23.1). Ohne Organisationsverbindung existiert kein Work Context, und kein Code-Pfad ändert sein Verhalten.
- Neue Tests: Lecktest je Kontext. Ein Wechsel ohne Nutzeraktion ist unmöglich. Der Work Cache wird beim Trennen gelöscht (ADR 0002).

## Offene Punkte

- OE-9: Ort des Work Context (Vorschlag oben).
- OE-14, entschieden 2026-11-17: Keine Interaktionspräferenz ist vorausgewählt.
- Ablaufzeit des Work Context Cache: zu entscheiden mit der Organisation, Standardvorschlag 7 Tage.
- Kontextwechsel per Sprache: Bestätigungsweg offen.
