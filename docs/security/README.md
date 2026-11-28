# Sicherheit: Übersicht

Status: GEPLANT (Marketplace, Schritt 2, 2026-11-28). Diese Dokumente
beschreiben das Ziel für den Marketplace nach Zieldatei v7.2 und
Marketplace-Plan v1.1. Was gebaut ist, steht in STATUS.md mit der Kennzeichnung
nach v7.2 §11.

Die Entscheidungen stehen in den ADRs. Diese Dokumente verweisen dorthin und
wiederholen sie nicht.

| Thema | Dokument |
|---|---|
| Bedrohungsmodell, Vertrauenszonen, Annahmen | [threat-model.md](threat-model.md) |
| Electron-IPC, WebSocket, Bestätigungen, Tool Broker | [ADR 0006](../architecture/adr/0006-electron-ipc-und-tool-ausfuehrung.md) |
| Sandbox für Code-Module unter Windows | [ADR 0007](../architecture/adr/0007-windows-isolation.md) |
| Berechtigungen der Module | [ADR 0005](../architecture/adr/0005-modulformat.md) Punkt 7 |
| Signatur, Katalog, Sperrliste | [ADR 0008](../architecture/adr/0008-signatur-und-katalog.md) |
| Prompt Injection | [prompt-injection.md](prompt-injection.md) |
| Vorfälle, Sperren, Notfall | [incident-response.md](incident-response.md) |
| Policy Engine und Audit | [ADR 0003](../architecture/adr/0003-policy-engine.md) |
| Datenschleuse (Regel 11) | `backend/services/data_gate.py` |
| Testmatrix Sicherheit (Marketplace §11.3) | [../marketplace/teststrategie.md](../marketplace/teststrategie.md) |

## Geschützter Kern (v7.2 §6)

Kein Modul und keine Selbstentwicklung von Trinity darf diese Teile ändern,
abschalten oder umgehen: Sicherheitskern, Policy Engine, Datenschleuse,
Kill-Switch, Update- und Integritätsprüfung, Identitätskern (`identity.md`),
Junior-Schutz. Claude Code ändert sie nur auf ausdrückliche Anweisung des
Nutzers.
