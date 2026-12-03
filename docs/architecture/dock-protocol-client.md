# Trinity Dock Protocol v1.0 — Client-Integration (Trinity Personal)

- **Status:** `IMPLEMENTIERT` (2026-12-03)
- **Abgrenzung:** Dieses Dokument beschreibt ausschließlich die optionale Client-Seite in **Trinity (Personal)**. **Trinity Workspace** bleibt ein separates Produkt; im Standalone-Betrieb ohne konfigurierte Dock-Variablen bleibt die Integration vollständig inaktiv.

## 1. Konfiguration & Secret-Schutz

Unterstützte Umgebungsvariablen (`.env` oder Prozessumgebung, Vorrang: `os.environ` > `.env` > `settings.json` `dock.*`):

| Variable | Zweck | Beispiel / Format |
|---|---|---|
| `TRINITY_WORKSPACE_URL` | Basis-URL des Trinity Workspace Backends | `http://127.0.0.1:8000` |
| `TRINITY_WORKSPACE_WEB_ORIGIN` | Erlaubter Web-Origin für Iframe-CSP und `postMessage` | `http://127.0.0.1:3000` |
| `TRINITY_DOCK_PAIRING_CODE` | Einmaliger Pairing-Code für den ersten Handshake | `trp_...` |
| `TRINITY_DOCK_TOKEN` | Dauerhaftes Bearer-Token nach dem Handshake | `trd_...` |
| `TRINITY_DOCK_WEBHOOK_SECRET` | HMAC-SHA256-Secret für Event-Signaturen | `whsec_...` |

**Persistenz & Schutz:**
- `.env` und `.env.*` (außer `.env.example`) sind in `.gitignore` ausgeschlossen und durch `file_access.py` für Modelle/Module gesperrt.
- Nach einem erfolgreichen Handshake werden `bridge_token` und `webhook_secret` über `config.update_settings({"dock": ...})` im geschützten Schlüsselspeicher (`keystore.py`: Windows-Anmeldeinformationsverwaltung bzw. `config/keys.enc`) abgelegt; in `settings.json` steht nur `@keystore`.
- `data_gate.py` erkennt zusätzlich `trp_`, `trd_` und `whsec_`-Präfixe sowie registrierte Laufzeit-Secrets, damit kein Token in externe Modellaufrufe oder Logs gelangt.

## 2. Backend-Dock-Client (`backend/services/dock_client.py`)

Der Client setzt alle sechs Protokollfunktionen um:

1. **Discovery (optional beim Start):** `GET {TRINITY_WORKSPACE_URL}/api/v1/dock/manifest`
2. **Pairing-Handshake:** `POST {TRINITY_WORKSPACE_URL}/api/v1/dock/handshake` (nur wenn `pairing_code` gesetzt und noch kein `dock_token` vorhanden ist)
3. **Authentifizierung:** `Authorization: Bearer {TRINITY_DOCK_TOKEN}` für alle weiteren API-Aufrufe
4. **Heartbeat:** `POST {TRINITY_WORKSPACE_URL}/api/v1/dock/heartbeat` beim Start und periodisch alle 60 s (`"connected"` oder `"degraded"`)
5. **Event-Push:** `POST {TRINITY_WORKSPACE_URL}/api/v1/dock/events` mit `X-Trinity-Dock-Signature: sha256=<HMAC-SHA256-Hex über raw_body>`
6. **Workspace-Kontext:** `GET {TRINITY_WORKSPACE_URL}/api/v1/dock/context`

**Einbindung in `TrinityCore` (`backend/main.py`):**
- Abgeschlossene eigene Agentenläufe (`AgentRunner`) und angenommene Workflows (`WorkflowService`) senden strukturierte, geheimnisfreie Events (`trinity.agent.completed`, `trinity.workflow.completed`) über den Executor — niemals rohe private Chat- oder Vault-Inhalte.
- Der globale Not-Aus (`stop_all` / `resume_all`) stoppt bzw. reaktiviert Heartbeats und Event-Pushes sofort.
- Alle Handshake- und Event-Aktionen werden ohne Klartext-Geheimnisse im Audit-Log (`logs/audit.jsonl`) erfasst.
- `health.py` ergänzt bei aktivem Dock einen Statuspunkt (`verbunden` / `eingeschränkt` / `nicht gekoppelt`).

## 3. Dashboard-Embedding & `postMessage`-Bridge

Das bestehende Web-Dashboard (`backend/dashboard/`) dient als Iframe-fähiges Frontend für `/dock`:

- **Frame-Header (`backend/dashboard/server.py`):** HTTP-Middleware setzt `Content-Security-Policy: frame-ancestors 'self' <validierte Workspace-Origins>` (bei Loopback inkl. `127.0.0.1` und `localhost` auf demselben Port) und verhindert `X-Frame-Options: DENY`.
- **Sichere Frontend-Konfiguration:** `GET /api/dock/config` liefert ausschließlich `{ enabled, workspace_origin, connected }` ohne Tokens oder Secrets.
- **`postMessage`-Bridge (`backend/dashboard/static/dock-bridge.js`):**
  - Sendet beim Mounten im Iframe (`window.parent !== window`) `{ type: "trinity-dock:ready" }` strikt an `expectedWorkspaceOrigin`.
  - Akzeptiert eingehende `trinity-dock:context`-Nachrichten nur nach strikter Prüfung von `event.origin === expectedWorkspaceOrigin` und `event.source === window.parent`.
  - Blendet im Embedded-Modus (`body.dock-embedded`) redundante Header/Navigation aus und zeigt den aktiven Workspace-Kontext im kompakten `#dock-banner` (per `textContent`).
  - Unterstützt `trinity-dock:notify`, `trinity-dock:navigate` (strikt nur relative Pfade mit führendem `/`, ohne `//` oder Steuerzeichen) und `trinity-dock:open-task`.
