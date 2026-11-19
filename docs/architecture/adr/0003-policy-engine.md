# ADR 0003: Policy Engine

- **Status:** Gebaut 2026-11-18 (Nutzer-Auftrag „Agentenverwaltung und Policy Engine kannst du bauen“): `backend/services/policy_engine.py`, Tests `backend/tests/test_policy_engine.py`. Angeschlossen sind Datenschleuse (`DataGate.apply`), Dateizugriff im Coding-Agenten (Öffnen, Ändern) und das Wallet (nur Audit). Seit Schritt 18 (2026-11-18) angeschlossen: der Modell- und Datenweg nach Kontext (18.4), siehe „Umsetzung Schritt 18“. Seit Schritt 19 fragen die eingebauten Agenten an der Datenschleuse mit ihrem Vertrag, siehe „Umsetzung Schritt 19“.
- **Zieldatei:** v6.0 15.3, 18.1 bis 18.6, 24.1 Schritt 3, 24.3
- **Entscheidungen:** OE-11, OE-13, OE-15 (entschieden 2026-11-17), siehe `docs/architecture/v6-abgleich.md`

## Kontext

Jeder Zugriff und jede Aktion im Work Context wird vor der Ausführung durch eine Policy Engine geprüft. Das Modell darf sie nicht überschreiben (18.1). Bei fehlenden oder widersprüchlichen Angaben gilt `deny by default`. Rechte sind in acht Ebenen getrennt, und keine Ebene schließt eine andere ein (18.2). Jede Entscheidung wird ohne sensible Payloads auditiert (18.5). Schweigen gilt nie als Zustimmung (18.6, Regel ④).

## Ist-Stand im Code

Drei deterministische Prüfungen gibt es schon, jede für sich:

| Prüfung | Ort | Form |
|---|---|---|
| Datenschleuse | `backend/services/data_gate.py:214` `DataGate` | `blocked_reason(provider, task_type)` (Zeile 248), `apply(...)` (Zeile 338). Sie protokolliert jeden Ausgang als `outbound_request` mit `payload_sha256` (Zeile 404). |
| Wallet | `backend/services/wallet_policy.py:60` `decide()` | reine Funktion ohne Netz und Modell. `Request(amount_eur, kind, recipient, purpose, goal_id)` wird zu `Decision(action, reason)` mit `action` aus `pay`, `ask`, `refuse`. Die Datei liegt im Sicherheitskern. |
| Ordnerfreigaben | `backend/services/file_access.py:30` | `FolderRule(path, write, cloud)` |

Dazu kommen die Freigaben im Dashboard (`backend/dashboard/approvals.py`). Sie entscheiden nur über die vorhandenen idempotenten Wege und nur mit PIN oder Passkey.

Es fehlen: Rechteebenen, Organisations-Policy, ein gemeinsames Entscheidungsformat und ein Audit nach 18.5.

## Entscheidung (Vorschlag)

1. **Eine reine Funktion nach dem Muster von `wallet_policy.decide`.** Sie heißt `decide(request) -> PolicyDecision` und arbeitet ohne Netz, ohne Modell und ohne Seiteneffekte außer dem Audit-Eintrag.

   ```python
   @dataclass(frozen=True)
   class PolicyRequest:
       context_id: str          # "personal" | "work:<connection_id>" (ADR 0001)
       actor: str               # Nutzer oder agent_id
       level: str               # eine der acht Ebenen aus 18.2
       action: str              # z. B. "task.accept", "tool.run", "model.call"
       resource: str            # Referenz, kein Inhalt
       data_class: str          # aus data_gate (gespraech, code, recherche, ...)
       provider: str | None     # Modellanbieter und Ort, falls ein Modell beteiligt ist
       task_id: str | None
       purpose: str

   @dataclass(frozen=True)
   class PolicyDecision:
       action: str              # allow | ask | deny
       reason: str
       rule_id: str
       policy_version: str
   ```

2. **Deny by default.** Ein unbekannter Kontext, eine unbekannte Ebene, eine fehlende Verbindung, ein abgelaufener Record oder ein leeres Pflichtfeld führen zu `deny`.

3. **Acht Ebenen als feste Liste:** `read`, `task_write`, `delegate`, `tool_run`, `data_change`, `external`, `approve`, `admin`. Eine Freigabe gilt für genau eine Ebene.

4. **Strengste Regel gewinnt.** Im Work Context zählt die Schnittmenge aus der Organisations-Policy (signierter Record, ADR 0002) und den Freigaben des Nutzers. Ein Konflikt endet als `deny` mit sichtbarem Grund, nicht als stille Erweiterung (16.2).

5. **Bestehende Prüfungen werden Prüfschritte.** `decide()` ruft Datenschleuse, Wallet-Regeln und Ordnerfreigaben auf. Ihre Logik bleibt unverändert. Im Personal Context ändert sich dadurch nichts: Das Ergebnis ist dasselbe wie heute, nur zusätzlich auditiert.

6. **Modell schlägt vor, `decide()` entscheidet.** Das gilt wie heute für Zahlungen. `ask` endet nur durch eine ausdrückliche Antwort. Zeitablauf wird zu `deny`.

7. **Audit** mit den Feldern aus 18.5: Identität, Task-ID, Aktionstyp, Ressourcenreferenz, Entscheidung, Freigabestatus, Modell- oder Tool-ID, Zeit, Ergebnis. Payloads stehen nie darin, nur ein Hash wie heute in `outbound_request`. Gespeichert wird in einem eigenen Protokoll, an das nur angehängt wird. Es läuft nicht über die Größen-Rotation aus Architektur-Regel 7, weil sonst Nachweise still verschwinden (OE-13).

8. **Sicherheitskern.** Vorschlag an den Nutzer: Das neue Modul kommt in die Liste aus Regel ⑦ und in `SELF_DEV_PROTECTED_PATHS` (`backend/services/self_optimize.py:68`). Diese Liste ändert nur der Nutzer.

## Alternativen

- **Externe Engine (z. B. OPA/Rego oder Cedar):** Sie ist ausgereift, bringt aber einen neuen Prozess oder eine neue Abhängigkeit. Für die Enterprise-Seite beim Server ist sie später denkbar. Für die persönliche Instanz ist sie zu schwer.
- **Prüfung durch ein Sprachmodell:** Das ist ausgeschlossen durch 18.1 und 24.3 („nicht durch Prompt-Anweisungen allein“).
- **Jedes Modul prüft weiter für sich:** Das ist der Ist-Stand. Es gäbe kein gemeinsames Audit, kein Ebenenmodell und keinen Ort für die Organisations-Policy.
- **Gewählt:** eine reine Funktion im Repo, die die vorhandenen Prüfungen bündelt.

## Folgen

- Tabellengetriebene Tests je Ebene und Kontext, dazu eine Eigenschaft: Jede unbekannte Eingabe ergibt `deny`.
- Der Personal Context wird durch einen Vergleichstest abgesichert: dieselben Fälle wie heute, dieselben Ergebnisse.
- Externe Tools und MCP-Server laufen erst durch `decide()`, wenn die Registry Vertrauensstufen hat (OE-15).

## Offene Punkte

- OE-11, entschieden 2026-11-17: deterministisches `decide(request) -> Decision` wie oben, ohne Sprachmodell.
- OE-13, entschieden 2026-11-17 (Nutzer): eigenes Audit-Protokoll, nur Anhängen, ohne Payloads, keine Rotation nach Architektur-Regel 7, Aufbewahrung je Organisation einstellbar (Zieldatei 18.5).
- OE-15, entschieden 2026-11-17: drei Vertrauensstufen (lokal geprüft mit Manifest und Hash, von der Organisation freigegeben, extern ungeprüft nur mit Einzel-Freigabe). MCP-Server gelten als Erweiterung mit Manifest.
- Wer Audit-Daten lesen darf, ist selbst eine Policy-Frage (18.5, letzter Satz). Vorschlag: Ebene `admin` der jeweiligen Organisation; im Personal Context nur der Nutzer.

## Umsetzung 2026-11-18

- `decide(request, checks=…, agent=…)` prüft in dieser Reihenfolge: Form (alles Unbekannte `deny`), Freigeben/Verwalten nur durch den Nutzer, Grundregel je Kontext (Arbeitskontext ohne Verbindung: `external` = `deny`), Agenten-Vertrag, dann die Prüfschritte (erstes `deny` gewinnt, `ask` schlägt `allow`). Ein Fehler in einem Prüfschritt ergibt `deny`.
- Prüfschritte mit unveränderter Logik: `gate_check` (DataGate.blocked_reason mit dem rohen task_type), `file_check` (Settings → Dateizugriff), `wallet_check`/`from_wallet` (pay/ask/refuse = allow/ask/deny).
- Audit: `logs/audit.jsonl`, eine JSON-Zeile je Entscheidung (Zeit, Akteur, Kontext, Aufgabe, Aktion, Stufe, Ressource und Zweck geschwärzt, Entscheidung, Regel, Policy-Version, Freigabe, Modell/Werkzeug, Ergebnis), nur Anhängen, keine Rotation. Ein Schreibfehler ändert die Entscheidung nie. Lesen: `read_audit()` nur für den Nutzer.
- Vergleichstest: alle task_types (auch leer, None, unbekannt) × Anbieter × fünf Schleusen-Einstellungen (auch Schleuse aus) ergeben dasselbe wie vorher.
- `policy_engine.py` und `file_access.py` stehen in `SELF_DEV_PROTECTED_PATHS`.

## Umsetzung Schritt 18 (18.4, 2026-11-18)

- Gespräch und Stimme bleiben im persönlichen Kontext (ADR 0001). Einen Bereich setzt nur ein Work-Workflow: `context_scope(context_id, providers)` mit einer ContextVar. Der TaskManager nimmt sie in den Aufgaben-Thread mit. Ohne Bereich gilt `personal`.
- Grundregel Arbeitskontext: `external` bleibt `deny`. Ausnahme ist nur `model.call` an einen Anbieter aus `contexts.work_providers`, der beim Start des Workflows und beim Aufruf freigegeben ist (Momentaufnahme ∩ aktuelle Einstellung). Eine spätere Freigabe wirkt nie rückwirkend, ein Rückzug sofort. Die Prüfschritte (Datenschleuse) gelten danach unverändert. Eine ausgeschaltete Schleuse öffnet den Arbeitskontext nicht.
- Im Arbeitskontext nimmt die Schleuse keine Gedächtnis-Inhalte mit, auch nicht mit `data_gate.conversation_memory` (18.3).
- Abweichung vom Entwurf oben: `context_id` ist `"work"`, nicht `"work:<connection_id>"`. Verbindungen je Organisation (26.1) gibt es noch nicht.

## Umsetzung Schritt 19 (28.1, 2026-11-18)

- `agent_scope(agent_id)` setzt eine ContextVar. `DataGate.apply` fragt darin als `agent:<id>` mit dem Vertrag aus `agent_registry.contract`, sonst wie bisher als `trinity`.
- Angeschlossen sind die Modellaufrufe von research (Zusammenfassung), learn (auch Perplexity und die Teilthemen-Recherche), goals (Recherche, Notiz), code (ModelChain), self_dev (Codegen) und specialist-code (nur der Cloud-Aufruf; der lokale Rückfall läuft wieder als self_dev).
- Eingebaute Verträge mit Cloud-Zugang nennen je Anbieter `<anbieter>/*`. `_model_listed` erlaubt so jedes Modell dieses Anbieters. Eigene Verträge nennen Modelle einzeln, `validate()` wirft Platzhalter heraus. Der Code-Spezialist nennt genau sein eingestelltes Modell oder `openrouter/*`.
- Der Vertrag folgt den Schaltern ohne Neustart: `set_settings_source(load_settings)` in `main.py`. Ist die Datei unlesbar, gilt die Momentaufnahme beim Start.
- Vergleichstest: jeder eingebaute Agent × drei Schleusen-Einstellungen × alle Anbieter × fünf Aufgaben entscheidet wie vorher `trinity`. Ein ausgeschalteter Agent bekommt `agent.inactive`, ein unbekannter `agent.no_contract`.
- Im Arbeitskontext darf nur research hinaus (Work-Workflows recherchieren). Die übrigen eingebauten Verträge nennen nur `personal`.

## Umsetzung Schritt 20 (27.3, 28.1, 2026-11-19)

- `backend/services/agent_runner.py`: Ein Lauf ist eine Aufgabe im TaskManager (Typ `agent`). Je Modell aus dem Vertrag fragt er dieselbe Entscheidung wie „Testen“ (`agent_registry.model_probe`): lokal `model.local` (neu, Stufe Lesen), sonst `model.call` durch die Datenschleuse in `agent_scope`.
- `grant_scope(agent_id, levels)` ist eine ContextVar. Sie überspringt die Freigabe-Frage (`agent.approval`) für genau diesen Agenten und diese Stufen. Gesetzt wird sie nur nach einem klaren „ja“ auf `TaskManager.ask_user`, und nur für den einen Aufruf. Alle anderen Prüfungen (Wallet, Datenschleuse, Kontext) bleiben. Das Audit vermerkt `approval: erteilt`.
- Eigene Verträge erlauben lokal nur die eingestellten Modelle (`LOCAL_MODELS`). So lädt kein Lauf ein größeres Modell (16 GB RAM).
- Der Zeitplan steht im Vertrag (`schedule: {time, days}`) und wird in `validate()` geprüft. Ein Minuten-Takt in `main.py` (`_start_agent_scheduler`) ruft `tick()`. Ein Takt statt einem Job je Agent: Ein geänderter Zeitplan gilt sofort.
- Policy-Version `2026-11-18.4`.
