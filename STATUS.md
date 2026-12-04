# TRINITY — Status

> **Session-Start:** CLAUDE.md, diese Datei und TRINITY_Zieldatei.md lesen, in 3 Sätzen zusammenfassen und dann nach Anhang C der Zieldatei arbeiten.
>
> **Seit 2026-11-07 ist diese Datei ein Überblick über den aktuellen Stand** (Nutzer-Anweisung). Die ausführliche Historie vom 07.09. bis 07.11. (4.900 Zeilen, mit allen Messungen und Befunden) steht in Git: `git show 4a3882a:STATUS.md`. Neue Einträge kommen kurz unter „Verlauf“: Datum, Änderung, Tests, offen, nächster Schritt. Überholtes fliegt raus, statt sich zu stapeln.

## Stand 2026-12-04, achtzehnter Auftrag (v1.0-Kernpunkte: Alltagslücken, Settings-UI, Ports, Kaltstart, Dock-HUD, Doku)

- **Testfix, Lizenz & Doku (Schritte 1 & 8):** `IMPLEMENTIERT`.
  - Vorbestehenden Fehler in `electron/test/panels.test.js:455` auf „Trinity Link (Instanzen & Erweiterungen)“ abgeglichen; Lizenz in `README.md` auf Apache-2.0 (`LICENSE`) vereinheitlicht; `TESTPLAN.md` als Archiv mit Verweis auf `BETA_TESTPLAN.md` markiert; externe Blocker und Ausblick in `docs/release/v1-external-blockers.md` dokumentiert.
- **Direkte Freigaben in der App-Inbox ohne Telegram-Zwang (Schritt 2):** `IMPLEMENTIERT`.
  - `confirm_gate.py`: `selfdev_approve` als Stufe B (`TIER["selfdev_approve"] = "B"`). `self_dev_orchestrator.py`: `awaiting_approval` auch ohne Telegram, `pending_approvals()`, `decide_from_app()`. `backend/main.py`: `selfdev_pending_get`, `selfdev_approve`, `selfdev_reject`. `electron/renderer/inbox.js` & `app.js`: direkte „Freigeben…“ / „Ablehnen“-Aktionen in der Inbox über Electron-Main-Dialog.
- **Produktive Observability im HUD (Schritt 3):** `IMPLEMENTIERT`.
  - `backend/main.py`: `observability_get` liefert echte Laufzeit-, Modell-, Token-, Budget- und Routing-Daten (ohne Geheimnisse). Neues HUD-Sub-Tab `electron/renderer/panel-observability.js` unter „Agenten → Observability“ (`navigation-v2.js`, `index.html`); `prototypes/observability/index.html` als archiviert markiert.
- **Vollständige Settings-UI & RAM-Schutz (Schritt 4):** `IMPLEMENTIERT`.
  - `memory_guard.py`: `choose_model_for_ram()` für automatischen 7B-Fallback mit HUD-Hinweis. `backend/main.py`: `PANEL_SETTINGS` erweitert um `local_llm.model_profile`, `memory_guard.auto_fallback`, `budget.daily_limit_usd`, `apps.search_url`, `deep_local.enabled`, `colibri.enabled`, `fugu.ensemble.number_check`, `attachments.max_file_mb`/`max_total_mb`, `code_agent.enabled`, `tour.enabled`, `learn.contact`, `memory_explorer.enabled`, `agents.run_log_enabled`, `logs.retention_days` sowie `budget_prices_get`/`budget_prices_update` mit Anbieter-Vorlagen. `electron/renderer/panel-models.js` & `panels.js` entsprechend ausgebaut.
- **Dynamische Ports, Instanz-Erkennung & Kaltstart-Schutz (Schritt 5):** `IMPLEMENTIERT`.
  - `backend/services/runtime_ports.py` (mit `OpenProcess`/`GetExitCodeProcess` auf Windows) in `backend/main.py`, `backend/cli.py`, `electron/settings-io.js`, `electron/main.js`, `electron/preload.js`, `electron/renderer/app.js` verdrahtet (`config/runtime_ports.json` in `.gitignore`). `local_llm_service.py`: `cold_start_timeout` / `effective_timeout()` beim Warmladen; `startup_progress`-Events für das Lade-Overlay.
- **Dock-Status statt `Work · Mock` (Schritt 6):** `IMPLEMENTIERT`.
  - `backend/main.py` (`_context_message`), `electron/renderer/index.html`, `context-bar.js` (`setDock`) und `app.js` zeigen `Work · Lokal` bzw. `Work · Verbunden` aus `dock_client.status()` ohne Mock-Marke.
- **Verifikation:**
  - Electron (`npm --prefix electron test`): **805/805** bestanden (169 Suites, 0 fehlgeschlagen).
  - Backend (`pytest` auf `test_runtime_ports.py`, `test_cold_start_guard.py`, `test_selfdev_app_approval.py`, `test_observability_ws.py`, `test_settings_ui_keys.py`, `test_confirm_gate.py`): **39/39** bestanden.
  - `config/settings.json` unverändert (SHA-256 `5A3A007057EA96B4DE24EBC6D222D48182FF7EFE0DD044AAA209354759D4C0C8`).

## Stand 2026-12-04, siebzehnter Auftrag (Marketplace Schritt 12 & CLAUDE.md v7.2)

- **Prompt-Injection Eval-Suite & Testinstallations-Ordner (`No-Read-Up`) (Schritt 12):** `IMPLEMENTIERT`.
  - Neue Eval-Dokumentation `docs/evals/prompt-injection-suite.md` und Offline-Suite `backend/tests/test_prompt_injection_evals.py` (5 Tests für Datei, E-Mail/Datenschleuse, Werkzeug-Ausgabe/ToolBroker, Modul-Ausgabe/Overlay sowie `win_sandbox.protect_folder` mit `No-Read-Up`-Label im simulierten Testinstallations-Ordner inkl. `os.replace`-Vererbung).
  - `docs/security/prompt-injection.md` auf `IMPLEMENTIERT` gesetzt.
  - Lab-Matrix (`tools/beta_scenarios/marketplace_lab/matrix.json`): beide Schritt-12-Reste in §11.3 auf `abgedeckt` abgeschlossen.
- **`CLAUDE.md`-Abgleich auf Zieldatei v7.2:** `IMPLEMENTIERT` (nach Nutzer-Freigabe).
  - Veraltete Bezüge auf Regel ④/⑦, Abschnitt 12 (→ §11) und 6.5 (→ §6) bereinigt, Standard-Design von Nocturne auf Titanium Copper (`#10100F` / `#191816` / `#ECE8E1` / `#C68D61`) umgestellt und Ordnerstruktur um `modules/`, `docs/marketplace/`, `docs/security/`, `docs/evals/`, `docs/release/` sowie `tools/beta_scenarios/marketplace_lab/` ergänzt.
- **Verifikation:**
  - `backend/tests/test_prompt_injection_evals.py` + `backend/tests/test_marketplace_lab.py` (`BypassSandbox: true`): **26/26** bestanden.
  - `scan_files.py` auf alle 6 geänderten/neuen Dateien: **0 Funde**.
  - `config/settings.json` unverändert (SHA-256 `5A3A007057EA96B4DE24EBC6D222D48182FF7EFE0DD044AAA209354759D4C0C8`).
  - Hinweis zu Electron (`npm --prefix electron test`): vorbestehender Fehler in `electron/test/panels.test.js:455` (`Trinity anderer Personen` / `panel-contacts`), keine Änderung an Electron-Dateien in diesem Auftrag.

## Stand 2026-12-03, sechzehnter Auftrag (Marketplace Schritt 11 — ADR 0009)

- **Gebündelte Funktionsmodule, Voice-Registry und Fallback-Tests (Schritt 11):** `IMPLEMENTIERT`.
  - Extension Points (`backend/services/extension_points.py`): `command.register@1` und `event.subscribe@1` (mit eindeutigen exklusiven Schlüsseln `command:<id>` / `event:<id>`) ergänzt.
  - Module Manager (`backend/services/extensions.py`): gebündelte Funktionsmodule (`kind: "functional"`, `source: "bundled"`, ohne `entry`) und `activation.setting` (Single Source of Truth in `settings.json`, synchronisiert bei `activate`/`deactivate`) umgesetzt.
  - Gebündelte Manifeste v2 unter `modules/`: `trinity.voice.piper-kerstin`, `trinity.voice.kokoro`, `trinity.voice.xtts`, `trinity.input.wake-word`, `trinity.group.capture`, `trinity.group.proactivity`, `trinity.group.self-dev`, `trinity.group.builder`, `trinity.group.mobile`.
  - Voice-Provider-Registry (`backend/services/tts_service.py`): `register_voice_provider()` / `voice_providers()` mit festem, nicht abschaltbarem `pyttsx3`-Core-Rückfall.
  - ADR 0009 (`docs/architecture/adr/0009-ueberfuehrung-bestehender-funktionen.md`) auf `IMPLEMENTIERT` gesetzt; Lab-Matrix (`tools/beta_scenarios/marketplace_lab/matrix.json`) in §11.1 & §11.2 vollständig auf `abgedeckt` aktualisiert.
- **Verifikation:**
  - Backend Schritt-11-Suite (`BypassSandbox: true`: `test_bundled_functional_modules.py`, `test_bundled_modules.py`, `test_bundled_themes.py`, `test_module_resolver.py`, `test_extensions.py`, `test_tts_service.py`, `test_marketplace_lab.py`, `test_marketplace_ws.py`): **202/202** bestanden.
  - Electron (`npm --prefix electron test`): **800/800** bestanden (167 Suites, 0 fehlgeschlagen).
  - `scan_files.py`: **0 Funde** auf allen 26 geänderten/neuen Schritt-11-Dateien und `STATUS.md`. `config/settings.json` SHA-256 unverändert (`5BFA764218E5D113DFB2815E524D1FCDD16A9E09924517960FFB5B442C0F3DDA`).

## Stand 2026-12-03, fünfzehnter Auftrag (Katalog-Refresh, Host-Pytest & Marketplace Schritt 10)

- **Phase 1 (Katalog-Refresh & voller Host-Pytest):**
  - `tools/make_modules.py --refresh` erfolgreich ausgeführt (`Neu signiert: snapshot.json, timestamp.json`).
  - Voller Backend-Pytest außerhalb der Sandbox (`BypassSandbox: true`, Baseline vor Schritt-10-UI): **4.445 bestanden**, **1 übersprungen**, **27 fehlgeschlagen** — davon **26** in `test_module_host.py` (22) & `test_module_run.py` (4) ausschließlich durch `exit_code: 3221225794` (`0xC0000142`, `STATUS_DLL_INIT_FAILED` bei Windows Low-Integrity Restricted-Token-Kindprozessen in der `Administrator`-Agent-Session; kein Code-Defekt) sowie **1** in `test_main.py::test_the_real_startup_path_announces_problems` (im anschließenden Einzellauf bestanden). Alle zuvor Sandbox-gesperrten Suites (`git`, `CredWriteW`, Loopback/Proxy, Dashboard, Catalog) bestanden.
- **Phase 2 (Marketplace Schritt 10 & Navigation v7.2):** `IMPLEMENTIERT`.
  - Backend: `confirm_gate.py` (`marketplace_install` Stufe A), `junior.py` (`marketplace_install` → `extensions`), `extensions.py` (`info()` um `kind`, `license`, `runnable` erweitert; `catalog_info()`), `main.py` (`marketplace_get`, `marketplace_refresh`, `marketplace_install` in `PANEL_WS_HANDLERS`).
  - Navigation v7.2: `navigation-v2.js` & `index.html` auf die 7 Bereiche nach Zieldatei v7.2 §7 umgestellt (`#addons-btn` → „Marketplace“, 8. Gruppe ausgeblendet).
  - Marketplace-UI: `electron/renderer/marketplace-view.js` (UMD-Helfer für Suche/Filter, 4+ Katalogzustände, §13-Detailmodell inkl. Rechte-Diff, untrusted `formatModuleResult`) + Upgrade von `electron/renderer/panel-extensions.js` (Suche/Filter, `marketplace_refresh`, `marketplace_install`, §13-Details, `module_run`-Button mit untrusted Klartext-Ausgabe).
  - Lab-Matrix §11.2 (`tools/beta_scenarios/marketplace_lab/matrix.json`): beide Schritt-10-Zeilen auf `abgedeckt` abgeschlossen (`34 Zeilen abgedeckt, 1 folgen`).
- **Verifikation:**
  - Electron (`npm --prefix electron test`): **800/800** bestanden (167 Suites, 0 fehlgeschlagen, inkl. `electron/test/marketplace-ui.test.js` und aktualisierter `electron/test/navigation-v2.test.js`).
  - Gezielte Backend-Suite (`test_marketplace_ws.py`, `test_marketplace_lab.py`, `test_main_panels.py`, `test_confirm_gate.py`, `test_catalog.py`, Host): **86/86** bestanden.
  - Playwright-Verifikation (`electron/renderer/index.html` über `file://` mit Mock-WS/IPC): 7 sichtbare Bereiche (`Marketplace`), Lade-/Bereit-/Such-/§13-Detail-/Ausführen(`untrusted`)-/`offline`-/`blocked`-Zustände geprüft, **0 JS-Fehler** (`page_errors: []`).
  - `scan_files.py`: 0 Funde. `config/settings.json` SHA-256 unverändert (`5BFA764218E5D113DFB2815E524D1FCDD16A9E09924517960FFB5B442C0F3DDA`).

## Stand 2026-12-03, vierzehnter Auftrag (Titanium Copper Standard, Trinity Dock Protocol v1.0)

- **Nocturne vollständig entfernt / Titanium Copper überall Standard:** `IMPLEMENTIERT`.
  - Gebündeltes Modul `modules/trinity.theme.nocturne` gelöscht.
  - `extensions.py`: `nocturne` aus `BUNDLED_THEMES` entfernt; `startup_theme()` migriert ein altes `appearance.preset == "nocturne"` einmalig auf `titanium`. `main.py` (`PANEL_SETTINGS`), `appearance.js`, `panels.js`, `main.js`, `setup-window.js`, `core.js`, `waveform.js`, `projection-view.js`, `index.html`, `setup.html`, `shell.html` und `backend/dashboard/static/index.html` auf Titanium Copper umgestellt.
- **Trinity Dock Protocol v1.0 (Client-Seite in Trinity Personal):** `IMPLEMENTIERT`.
  - Konfiguration & Secret-Schutz: `.env` / `.env.*` in `.gitignore`, `.env.example` angelegt, `dock`-Block (`enabled: false`) in `config/settings.example.json`, `dock.token` und `dock.webhook_secret` in `keystore.FIXED_SECRET_PATHS`, `trp_`/`trd_`/`whsec_`-Muster in `data_gate._SECRET_PATTERNS`.
  - Backend-Client (`backend/services/dock_client.py`): `.env`-Reader, Discovery (`GET /api/v1/dock/manifest`), einmaliger Pairing-Handshake (`POST /api/v1/dock/handshake`) mit sicherer Persistenz über `config.update_settings` / `keystore`, Bearer-Auth, Heartbeat (`POST /api/v1/dock/heartbeat`, initial + periodisch alle 60 s), HMAC-SHA256-signierte Events (`POST /api/v1/dock/events` mit `X-Trinity-Dock-Signature: sha256=...` über exakte Raw-Bytes), Workspace-Kontext (`GET /api/v1/dock/context`).
  - Verdrahtung (`backend/main.py`, `agent_runner.py`, `workflows.py`, `health.py`): Events `trinity.agent.completed` und `trinity.workflow.completed` (ohne private Chat-/Vault-Inhalte), Anbindung an `stop_all`/`resume_all`, Audit-Protokollierung ohne Klartext-Secrets, Health-Punkt `dock`. Im Standalone-Betrieb ohne `TRINITY_WORKSPACE_URL` / `dock.enabled` komplett inaktiv.
  - Dashboard-Embedding (`backend/dashboard/server.py`, `dock-bridge.js`, `index.html`, `app.js`, `service-worker.js` `trinity-shell-v8`): `Content-Security-Policy: frame-ancestors` für validierte Workspace-Origins (kein `X-Frame-Options: DENY`), `GET /api/dock/config` ohne Secrets, `postMessage`-Bridge (`trinity-dock:ready`, strikte `event.origin`-Prüfung für `trinity-dock:context`, `notify`, `navigate` nur für relative Pfade `/...`, `open-task`) und kompaktes Dock-Banner im Embedded-Modus.
  - Doku: `docs/architecture/dock-protocol-client.md`.
- **Verifikation:**
  - Electron (`npm test`): **794/794** bestanden (inkl. `electron/test/dock-bridge.test.js`).
  - Gezielte Backend-Tests (`test_dock_client.py` + `test_dashboard_server.py`): **52/52** bestanden; Theme-/Routing-Suite (`test_bundled_themes.py`, `test_bundled_modules.py`, `test_main_routing.py`, `test_dashboard_server.py`): **85/85** bestanden.
  - Voller Backend-Lauf in der Terminal-Sandbox (`pytest`): **4.388 bestanden**, **1 übersprungen**; 57 fehlgeschlagen / 27 Fehler ausschließlich in Sandbox-gesperrten OS-/Git-/Loopback-/Desktop-Suites (`git` dubious-ownership, `CredWriteW`, `CreateRestrictedToken`/Junctions, `C:\Users\Administrator`, Sandbox-Proxy).
  - Live-HTTP-Probe & Playwright-Iframe-E2E-Probe gegen das Dashboard: `200 OK`, `CSP: frame-ancestors 'self' http://127.0.0.1:3000 http://localhost:3000`, `trinity-dock:ready` → `trinity-dock:context` → `#dock-banner` sichtbar, `body.dock-embedded` aktiv, 0 JS-Fehler.
  - `scan_files.py`: 0 Funde. `config/settings.json` SHA-256 unverändert.
- **Nächster Schritt:** Vor dem 2026-12-06 `tools/make_modules.py --refresh` ausführen (Ablauf des Katalog-`timestamp`), danach Marketplace Schritt 10 fortsetzen.

## Stand 2026-11-28, dreizehnter Auftrag (Zieldatei v7.2 und Marketplace v1.1)

- **Dein Auftrag:** „plane wie du die TRINITY_Zieldatei.md und TRINITY_Marketplace_Architektur_und_Testplan_v1.1.md umsetzt“. Danach hast du den Plan freigegeben. Der Plan folgt Marketplace §15.1–12 und umfasst 13 Schritte (0–12).
- **Deine Entscheidungen (28.11.):**
  1. Beide Dokumente werden committet. Zieldatei v7.2 gilt ab sofort, die Regeln ④/⑦ aus v6.1 entfallen.
  2. Stopppunkt: „wenn alles fertig ist“. Das heißt Marketplace §15 Schritte 1–12, soweit sie ohne Dritte gehen.
  3. Ich darf Sicherheitskern-Code ändern: WS-Token, Server-Nonces, IPC-Härtung, Berechtigungsmodell für Module.
  4. Titanium Copper wird Standard-Theme für Neuinstallationen. Bestehende Installationen behalten ihr wirksames Theme.
- **Schritt 0 (Freigabe):** Zieldatei v7.2 und Marketplace v1.1 sind committet.
- **Annahmen:**
  - Geschützt nach v7.2: Sicherheitskern, Identitätskern (`identity.md`), Policy Engine, Update-/Integritätsmechanismus und Datenschleuse. Trinity selbst (Selbstentwicklung, Module) darf sie nie ändern. Claude Code ändert sie in diesem Auftrag nur, weil du es ausdrücklich freigegeben hast (Entscheidung 3).
  - CLAUDE.md bindet weiter: „Schweigen ist nie Zustimmung“ und Standard „nicht tun“ bei Unumkehrbarem, Kostenpflichtigem oder Außenwirksamem. Dass die Nummer ④ entfällt, ist keine Erlaubnis.
  - Kennzeichnungen nach v7.2 §11: IMPLEMENTIERT, PROTOTYP, GEPLANT, VISION, ZURÜCKGESTELLT.
  - Neue Ordner nach v7.2 §11: `modules/`, `docs/marketplace/`, `docs/security/`, `docs/evals/`, `docs/release/`, dazu `tools/beta_scenarios/marketplace_lab/`.
  - Bestehende Funktionen bleiben im Backend-Prozess. Sie werden gebündelte First-Party-Funktionsmodule und kommen nur mit dem signierten Setup oder Update, nie über den Katalog. Isolation im Extension Host gilt nur für neue Code-Module (ADR 0009, PROTOTYP).
  - Arbeitsbranch bleibt `feature/hud-nocturne-v6`. Commits heißen `typ: … (Marketplace, Schritt N)`. Kein Merge nach `main`.
- **Stopppunkt (braucht dich, mache ich nicht):** geschlossene Beta, externer Security-Review, öffentlicher Marketplace (§15.12), Upload von Katalog oder Setup zu GitHub, Merge nach `main`, zwei Wochen Alltagseinsatz, Test auf Fremdgerät, Rechts- und Lizenzfreigabe.
- **Für dich offen (`CLAUDE.md`-Abgleich auf v7.2):** *Erledigt am 2026-12-04 mit Nutzer-Freigabe (alle 5 Punkte in `CLAUDE.md` aktualisiert).*
- **Schritt 1 (Abgleich, §15.1):** `docs/architecture/v7-abgleich.md` ordnet jede vorhandene Funktion zu: 16 Core-Bestandteile, 9 vorinstallierte Module (5 Themes, Standardprofil, 3 Stimmen, Wake-Word-Profile, Layout), 14 optionale Gruppen und 6 separate oder zurückgestellte Bereiche. Gestrichen wird nichts. Annahmen:
  - `vector_store.py` zählt zum Grund-Memory, weil `memory_recall` es braucht.
  - „App öffnen“ bleibt Core-Grundaktion. Fenster- und Browser-Steuerung gehören zu „Integrationen“.
  - Kontexte, Datenräume und Junior-Schutz sind Core, weil sie Sicherheit und Datenschutz betreffen.
  - Befunde: stilles Abschalten exklusiver Erweiterungen, kein Fallback-Theme, Theme-Schema mit 8 statt 20 Werten, festes Eigenwissen, fünf Sicherheitsgrenzen, acht statt sieben Navigationsbereiche, Stimmen als if-Kette.
- **Schritt 2 (ADRs und Spezifikationen, §15.2–3, Papierteil von §15.6):** Alles ist GEPLANT, gebaut wird ab Schritt 3.
  - ADRs in `docs/architecture/adr/`:
    - 0005: Modulformat, Extension Points, Resolver, Lifecycle, Berechtigungen.
    - 0006: Electron-IPC, Bestätigungen per Server-Nonce, Tool Broker.
    - 0007: Windows-Isolation. Status OFFEN bis zum PoC in Schritt 7.
    - 0008: Signatur und Katalog (TUF-lite, Kanäle, Sperrliste).
    - 0009: Überführung bestehender Funktionen in gebündelte Module.
  - `docs/security/`: Übersicht, Bedrohungsmodell, Prompt Injection, Vorfälle. IPC und Sandbox verweisen auf ADR 0006 und 0007.
  - `docs/marketplace/`: Paketformat, Katalog und Pipeline, Teststrategie mit der Matrix §11.1–11.4 je Schritt.
  - Annahmen:
    - Theme-Schema: Nur Nocturne hat eigene Textstufen. Die anderen vier Presets haben sie nicht. Darum sind die Textstufen im Token-Schema optional, ohne sie gilt `TEXT` aus dem Core.
    - Marketplace §3.4 nennt `ui.theme.tokens`, das Beispielmanifest in §4 nutzt `ui.theme.global`. Es gibt beide: `ui.theme.global` ist das exklusive Basis-Theme, `ui.theme.tokens` sind composable Ergänzungen mit Scope je Ansicht.
    - Die ausdrückliche Wahl des Nutzers für einen exklusiven Slot gilt als die Entscheidung nach §6.4.
    - Bestätigungen: `backup.restore(confirm=True)` und `memory_explorer.change` behalten ihr Argument als interne API. Nur die WS-Handler verlangen künftig eine Nonce.
  - Befunde für Schritt 3:
    - Dashboard 8090: Ist die Anmeldung aus, kann jedes Gerät im LAN chatten. Neu bindet es dann nur an `127.0.0.1`.
    - `update_install` hat heute nur ein `window.confirm` im Renderer (`panels.js`). Das Backend prüft nichts.
    - Diese Tests prüfen heute `confirm: true` und werden in Schritt 3 angepasst: `panels.test.js`, `file-access.test.js`, `test_backup.py`, `test_main.py` (Restore und Update), `test_main_extensions.py`, `test_personal_areas_37.py`, `test_memory_explorer.py`, `test_fact_meta.py`.
  - Grenze: Eine frische Windows-VM für das Lab (§10) gibt es hier nicht. Betriebssystem-Prüfungen laufen in einem eigenen Testordner auf diesem PC.
- **Schritt 3a (WS-Token immer, Dashboard, ADR 0006 Punkt 1):** IMPLEMENTIERT. Schritt 3 hat drei Teile (3a Verbindungen, 3b Bestätigungen, 3c Electron), jeder mit eigenem Commit.
  - Der WebSocket-Server auf 8765 verlangt den Token jetzt von jeder Verbindung, auch von Skripten ohne Origin. Bisher galt die Prüfung nur für `Origin: file://`. Abgewiesene Verbindungen werden zum Sicherheitshinweis `security-ws`.
  - Ist `websocket.require_token` aus oder lässt sich der Token nicht schreiben, warnt Health mit dem neuen Punkt „Verbindungen“.
  - Dashboard 8090: Ist die Anmeldung aus, lauscht es nur auf `127.0.0.1`, egal was `dashboard.host` sagt. Health erklärt das. Deine Einstellungen haben die Anmeldung an, für dich ändert sich nichts.
  - Alle Python-Clients senden den Token: `sandbox.ws_url(box, port)` liest ihn aus `<Sandkasten>/config/ws_token`. Umgestellt sind `s2.py` (und damit Linie S, Trainingslager, `runner.py`), `long_session.py`, `zeitbudget.py`, `close_app_check.py` und `xtts_notice_check.py`. Tagestest, `cli.py` und `launcher.py` sendeten ihn schon.
  - ADR 0006 korrigiert: Die Nachrichtengrenze ist nicht fest 1 MB, sondern `attachments.ws_max_size`, weil Dateien im Chat über dieselbe Verbindung kommen.
  - Tests: Backend 4157 bestanden, 1 übersprungen, Electron 801/801. Neu: Probe gegen den echten Server mit acht Fällen (Skript ohne Origin und ohne Token wird jetzt abgewiesen), Sicherheitshinweis bei Abweisung, Dashboard ohne Anmeldung nie im WLAN, Health „Verbindungen“.
  - Annahme: `s2.ws_url(port)` findet den Sandkasten über den Port, den `Backend.start()` merkt. So bleiben die Aufrufe `ask(port, text)` gleich.
- **Schritt 3b (Bestätigungen, ADR 0006 Punkt 3):** IMPLEMENTIERT.
  - Ein `confirm: true` vom Client zählt nicht mehr. Eine kritische Aktion ohne `nonce` bekommt ein `confirm_offer` mit Text, Stufe, Ablaufzeit und den bestätigten Zielfeldern (`request`). Erst die Wiederholung mit dieser Nonce führt aus.
  - Die Nonce hat 128 Bit, gilt einmal und 120 Sekunden. Sie gilt nur für ihre Verbindung, ihre Aktion und ihr Ziel. Höchstens 64 offene Angebote je Backend, beim Trennen der Verbindung verfallen sie. Code: `backend/services/confirm_gate.py`, `TrinityCore._critical` in `backend/main.py`.
  - Stufe A (das HUD fragt selbst): Fakt, Notiz oder Kategorie löschen und vertrauliche oder geheime Fakten verschieben (`memory_change`), Bereiche zusammenführen (`area_merge`, der Text nennt die Zahl der vertraulichen oder geheimen Fakten), Erweiterung löschen (`extension_delete`).
  - Stufe B (Electron Main fragt mit eigenem Windows-Dialog, Standard „Abbrechen“): Backup wiederherstellen (`backup_restore`) und Update installieren (`update_install`). Das Backend zeichnet das Angebot mit dem Schlüssel `config/confirm_key`, Main prüft die Zeichnung und zeichnet die Zusage gegen. Ein Renderer kennt den Schlüssel nicht und kann keine Zusage fälschen. Code: `electron/confirm-critical.js`, Handler `confirm-critical` in `electron/main.js`.
  - Beim Update bindet die Zusage auch den Build aus dem Text. Liegt danach ein anderer Build an der Update-Adresse, installiert Trinity nichts.
  - Ist `websocket.require_token` aus, sind alle kritischen Aktionen gesperrt. Health nennt das unter „Verbindungen“. Fehlt `config/confirm_key`, ist Stufe B gesperrt. Die Meldung im Panel sagt das.
  - Nur das HUD darf kritische Aktionen auslösen (`?client=hud`). Das ist eine Selbstauskunft eines Clients mit Token. Gegen einen kompromittierten Renderer mit Token schützt nur Stufe B. Display, Shell und Setup melden sich nicht als HUD. Kein Python-Client sendet eine kritische Aktion, darum ändern sich Tagestest, Linie S und Beta-Szenarien nicht.
  - `config/confirm_key` steht in `.gitignore`, in `file_access.SECRET_NAMES`, fehlt in Sandbox-Kopien und wird von `uninstall.bat` entfernt. Er wird bei jedem Backend-Start neu geschrieben.
  - ADR 0006 beschreibt den gebauten Ablauf und die Abweichungen vom Entwurf: kein eigenes `confirm_request`, Aufruf über `window.trinityAPI.confirmCritical`, Modul-Berechtigungen und Deinstallation folgen mit Schritt 4.
  - Tests: Backend 4169 bestanden, 1 übersprungen, Electron 807/807, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert. Neu: `test_confirm_gate.py` (Tor ohne WebSocket), `test_confirm_critical_ws.py` (kompromittierter Renderer: Flag ohne Nonce, fremde Verbindung, getauschtes Ziel, Replay, abgelaufen, nicht HUD, ohne Token, Restore mit fehlender, falscher oder vertauschter Gegenzeichnung), in `test_main.py` Update ohne Gegenzeichnung und mit geändertem Build, `confirm-critical.test.js` (gleiche MACs wie Python, gefälschte Zeichnung, falscher Schlüssel, übergroßer Text, Schlüssel nie in einem Preload).
  - Befund beim Testen: Eine Gegenzeichnung mit Nicht-ASCII-Zeichen ließ `hmac.compare_digest` mit `TypeError` abbrechen statt sauber abzulehnen. Behoben, der Test prüft es.
  - Annahme: Das Abbrechen eines Dialogs meldet `confirm_cancelled` an das Panel, das Backend erfährt davon nichts. Die Nonce verfällt nach 120 Sekunden.
  - Nachtrag (Befund der automatischen Sicherheitsprüfung): Der Restore-Text für den Dialog von Electron Main enthielt `name` und `areas` ungeprüft aus dem Client. Ein kompromittierter Renderer hätte so mit Zeilenumbrüchen einen harmlos klingenden Text in den eigenen Dialog schreiben können. Jetzt muss der Name in der Backup-Liste stehen und jeder Bereich wiederherstellbar sein, sonst gibt es kein Angebot. Test: `test_the_restore_dialog_text_only_shows_checked_values`.
  - Annahme: Der Text prüft die Bereiche gegen die wiederherstellbaren Bereiche, nicht gegen das Manifest des Backups. Ein Bereich, der im Archiv fehlt, kann also im Text stehen. `restore()` überspringt ihn trotzdem.
- **Schritt 3c (Electron-Härtung, ADR 0006 Punkt 4):** IMPLEMENTIERT.
  - Alle vier Fenster (HUD, Setup, Shell, Display) laufen mit `sandbox: true`, `contextIsolation: true` und ohne Node im Renderer. Die Preloads geben nur Daten weiter, nie das IPC-Event und nie `ipcRenderer`.
  - Neue Absenderprüfung in `electron/ipc-guard.js`. `fromPage` lässt nur die eigene Seite im Hauptframe des eigenen Fensters durch, geprüft über `senderFrame` und die Datei-URL. Iframes, fremde Ordner und fremde Schemata werden abgelehnt. `fromRenderer` lässt jede eigene Seite im Hauptframe durch und gilt nur für `get-appearance`. Alle 27 Handler prüfen zuerst den Absender, auch `get-ws-token` und `shell-set-interactive`.
  - Kein Fenster navigiert weg (`will-navigate`), keines öffnet neue Fenster (`setWindowOpenHandler` deny).
  - Größengrenze 64 KB für Einstellungen speichern (Provider, Telegram, Setup). Die Zwischenablage nimmt höchstens 10.000 Zeichen.
  - HUD-CSP: `default-src 'none'`, dazu nur `'self'` für Skripte, Schriften und Medien. Bilder dürfen zusätzlich `data:` und `blob:`. Dazu `object-src`, `base-uri` und `form-action` je `'none'`.
  - Display: `frame-src https:`. Jedes Stage-iframe hat `sandbox="allow-scripts allow-same-origin allow-forms"` und `referrerPolicy="no-referrer"`. Fremde Seiten bekommen keine Berechtigung außer Vollbild, also keine Kamera, kein Mikrofon, keinen Standort. Das Backend wandelt eine Stage-Adresse mit `http:` in `https:` um.
  - Abgelehnte Absender aus dem eigenen Fenster (iframe, fremde URL) landen mit `[ipc] Absender abgelehnt` im Log, weil sie ein Angriffszeichen sind. Ein anderes eigenes Fenster wird still abgelehnt, das ist normal.
  - Tests: Electron 820/820. Neu sind `ipc-guard.test.js` (Absenderprüfung, Pfade mit Leerzeichen und Umlauten, Log) und `ipc-hardening.test.js` (Sandbox, Navigationsschutz, Absenderprüfung je Handler, Preloads, Größengrenze, Berechtigungen im Display). Angepasst sind `builder-mode`, `capture`, `navigation-v2`, `trinity-display`, `workspace` und `ws-token`.
  - Live-Probe im Sandkasten, zwei Läufe. Ergebnis: kein `require` und kein `process` im Renderer, der Token kommt über IPC. Ein https-iframe läuft in der Sandbox, `http:` lehnt die CSP ab. Im Display sind alle Berechtigungen verweigert. `cdp_check` meldet 24/24 Panels ohne Konsolenfehler.
  - Befund: `cdp_check.py` klickte den versteckten Wallet-Knopf und brach ab (schon vorher kaputt). Behoben, die Liste nimmt jetzt nur sichtbare Knöpfe.
  - Annahmen:
    - `get-appearance` nutzt `fromRenderer`, weil HUD, Shell und Display dasselbe Aussehen lesen.
    - Fremde Absender bekommen `null` oder `false` statt eines Fehlers.
    - `media-src file:` bleibt im Display, weil lokale Videos einen Laufwerksbuchstaben brauchen.
    - Berechtigungen sind nur im Display gesperrt. Das HUD braucht `navigator.clipboard`.
    - `allow-forms` bleibt, damit eingebettete Seiten mit Suchfeld funktionieren.
    - Kein `will-attach-webview`-Schutz, weil `webviewTag` überall aus bleibt (der Test prüft das).
- **Zwischenauftrag (28.11.): Ambient Display entfernt.** Dein Auftrag: „lösch da transparente display aus dem kompletten projekt“. IMPLEMENTIERT.
  - Annahme: Gemeint ist das Ambient Display auf dem zweiten Monitor (`trinity-display.js`). Die Shell (`trinity-shell.js`) ist auch transparent, sie bleibt.
  - Entfernt: `trinity-display.js`, `display-preload.js`, `monitor-utils.js`, `renderer/display.html`, `renderer/display.js`, `start-trinity-display.bat`, `npm run display` und `electron/test/trinity-display.test.js`.
  - Mit entfernt, weil nur das Display sie zeigte: Karte (Leaflet, Kacheln von OpenStreetMap und Stadia Maps), Video, Sketchfab-Einbettung, eingebettete Webseite, der Intent und WS-Typ `stage`, die Anmeldung `display_ready`, der Ordner `electron/renderer/vendor/leaflet-1.9.4` und in `settings.example.json` der Block `display` und `stadia_api_key`.
  - Projektionen zeigt jetzt nur der Workspace im HUD: Bild, Screenshot, 3D-Modell aus eigener Datei, Skizze, Statistik, Code-Graph, Dokument. `ProjectionService` fragt dafür, ob ein Workspace angemeldet ist (`workspace_ready`). Ohne Workspace meldet der Builder „Der Workspace ist gerade nicht offen.“
  - `projection-view.js` baut kein `<iframe>` und kein `<video>` mehr. Der Test `electron/test/projection-view.test.js` (übernommen aus dem Display-Test) prüft das und die SRI-Hashes der Bibliotheken.
  - Bilder aus Wikipedia lädt weiter das Backend (`web_search_service.py`). Darum bleibt Wikimedia in `DATENSCHUTZ.md` und `docs/legal/README.md`. OpenStreetMap, Stadia Maps und Sketchfab sind dort gestrichen. `THIRD_PARTY_NOTICES.md` nennt Leaflet nicht mehr.
  - Geändertes Verhalten:
    - Sätze wie „zeig das auf dem zweiten Bildschirm“ oder „zeig mir eine Karte von …“ gehen jetzt an Chat oder Windows-Steuerung. Die Tests in `test_orchestrator.py` und `test_decisions.py` halten das fest.
    - Die Entdecken-Seite hat sieben statt acht Kacheln, „Zweiter Bildschirm“ fehlt. `BETA_TESTPLAN.md` ist angepasst.
    - Das Setup sagt jetzt „Die Farben gelten auch für die Shell.“
    - Die Fähigkeit im ModelRouter heißt „Inhalte im Workspace zeigen“ (`workspace.enabled`) statt `display.enabled`.
  - Prüfwerkzeuge: `faehigkeiten.json` ohne e03 und e04 (Karte, zweiter Bildschirm). In `rag_eval.py` fragt die Display-Frage jetzt nach dem Workspace, weil ihre Zieldateien fehlen. Messungen davor und danach sind an dieser einen Frage nicht vergleichbar. `sandbox.py` und `crash_loop_check.py` starten kein Display mehr.
  - Doku: ADR 0006 hat einen Nachtrag, `infos/TRINITY_DISPLAY_SPEC.md` ist als entfernt markiert und bleibt als Geschichte. `v7-abgleich.md`, `komponenten.md` und `README.md` nennen das Display nicht mehr. Historische Ergebnisse (Linie S, `produkt-abgleich-v6.md`) und diese Datei bleiben unverändert.
  - Für den Plan: Schritt 5 (Fallback-CSS) und die Screenshots in Schritt 3, 5, 10 und 11 betreffen nur noch HUD, Setup und Shell. In Schritt 12 prüft die stille Testinstallation, dass das Setup keine gelöschte Datei vermisst.
  - Für dich offen (CLAUDE.md darfst nur du ändern): Der Abschnitt „Ambient Display (Oberer Monitor)“, in der Ordnerstruktur `trinity-display.js` und `display.html`, in der Definition of Done „Ambient Display (zweiter Monitor)“ und „Builder-Modus im Display“, in der Definition of Done beim Intent-Routing der Intent `stage`.
  - Tests: Backend 4146 bestanden, 1 übersprungen, HUD-Prüfung über CDP 24/24 (Entdecken zeigt sieben Kacheln), Shell startet im Sandkasten, Electron 783/783 (vorher 820, die Display-Tests sind weg), Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert.
- **Schritt 4a (Module Manager: Manifest v2, Extension Points, Resolver, ADR 0005):** IMPLEMENTIERT. Schritt 4 hat drei Teile: 4a Format und Auflösung, 4b Lifecycle und Berechtigungen, 4c gebündelte Module. Jeder Teil bekommt einen eigenen Commit.
  - `extensions.py` ist zum Module Manager ausgebaut, eine Parallelstruktur gibt es nicht. Er lädt Manifest v1 und v2. v1 wird beim Laden auf Beiträge abgebildet, der Fingerabdruck bleibt byte-gleich. `test_extension_fingerprints.py` friert die Fingerabdrücke der v1-Erweiterungen ein.
  - Manifest v2: `id` mit Namespace, `publisher`, `version`, `kind`, `extensionApi`, `contributes[]`, `requires`, `conflictsWith`, `replaces`, `permissions` als `{id, purpose}`, `activation` und `files` mit sha256 je Datei. Abgelehnt werden: nicht gelistete Dateien, falsche Prüfsummen, Junctions und Symlinks, reservierte Publisher (`trinity` bis zur Signatur in ADR 0008), Rechte über dem Bedarf der Beiträge, Themes mit zu wenig Kontrast und Code-Module (sie warten auf den Extension Host, Schritt 7).
  - Neue Registry `backend/services/extension_points.py` mit 14 Punkten, jeder mit Version, Modus (exklusiv, composable, additiv) und Payload-Prüfung: `ui.theme.global@1`, `ui.theme.tokens@1`, `ui.layout.template@1`, `ui.navigation.contribute@1`, `ui.view.contribute@1`, `personality.expression.profile@1`, `personality.expression.overlay@1`, `capability.register@1`, `interaction.input.provider@1`, `interaction.voice.provider@1`, `agent.template@1`, `workflow.template@1`, `knowledge.source@1`, `chat.skill@1`. Payloads sind nur Daten, kein CSS, kein HTML, keine URL.
  - Neuer Resolver `backend/services/module_resolver.py`. Er ist rein, deterministisch und hängt nicht von der Reihenfolge ab. Zustände: aktiv, aus, geändert, wartet auf Abhängigkeit, ungültig, ruht (blockiert, mit Grund) und bitte wählen (zwei freigegebene Module auf demselben exklusiven Platz ohne Wahl, beide wirken weiter). Er erkennt doppelte IDs, Zyklen, falsche Versionen, `conflictsWith`/`replaces`, das Stil-Budget und Vorlagen ohne Fähigkeit.
  - Befund 1 aus Schritt 1 ist behoben: Exklusive Erweiterungen werden nicht mehr still abgeschaltet. `activate()` ohne Wahl lehnt eine Kollision mit Erklärung ab. Mit „Stattdessen verwenden“ (`choose`) übernimmt das Modul den Platz. Die andere ruht dann, bleibt freigegeben und kommt beim Deaktivieren zurück. Die Wahl steht in `extensions.slots`.
  - Panel „Erweiterungen“: neue Zustände „ruht“ und „bitte wählen“ mit Grund. Belegt ein anderes Modul den Platz, heißt der Knopf „Stattdessen verwenden …“. Die Rückfrage nennt, wer dann ruht (`displaces` aus `info()`). Erst danach geht `choose: true` mit.
  - Angepasste Aufrufer: Selbstentwicklung (die Genehmigung nennt, was ruht, und gilt als Wahl), Einrichtungs- und Layout-Profil (die Einrichtung ist die Wahl des Nutzers), `main.py` (Stil aus der Einrichtung nur, solange das Profil wirkt; Datenübersicht zählt aktiv und bitte wählen), Updater (`extension_points` in den Kompatibilitätsdaten).
  - Probe mit einer Kopie von `C:\Trinity\extensions` und den freigegebenen Fingerabdrücken der echten Installation (nur gelesen): `einrichtung-verhalten` ist aktiv, der Fingerabdruck ist unverändert, keine Freigabe ist unwirksam geworden.
  - Tests: Backend 4233 bestanden, 1 übersprungen, Electron 783/783, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert. Neu sind `test_module_resolver.py` (19 Tests, auch alle Reihenfolgen der Eingabe), `test_module_manager.py` (12 Tests, auch die Vorschau `displaced_by`), `test_extension_fingerprints.py` und im Updater-Test die v2-Prüfung über Punktversion und Recht.
  - Annahmen:
    - Aktivieren ändert in 4a nur Metadaten (Freigabe, Platz). Quarantäne, Staging, Smoke-Test und Rollback folgen in 4b.
    - Ein freigegebenes Verhalten, das den Platz verliert, ruht jetzt statt aus `extensions.active` zu fliegen. Bisher wurde es gelöscht.
    - Eine gelöschte Wahl steht als `null` in `extensions.slots`, damit das Zusammenführen der Einstellungen sie wirklich entfernt.
    - Das Feld `choose` kommt in 4a noch ungeprüft vom Client. Die Nonce dafür folgt in 4b. Ein Client mit Token konnte schon vorher jedes Modul mit seinem Fingerabdruck aktivieren, mit `choose` kann er zusätzlich ein anderes ruhen lassen. Gelöscht oder entzogen wird dabei nichts.
    - Ein Build ohne `extension_points` in den Kompatibilitätsdaten prüft v2-Module beim Update nicht.
    - Die Optionen eines v2-Profils (Anrede, Ton, Länge) gehen erst ab Schritt 5 in den Prompt, in 4a nur die Stilzeilen.
    - Gebündelte Module in `modules/` werden erst ab 4c/5 eingelesen. `migrations` und `uninstall` im Manifest sind in 4a leer erlaubt.
- **Schritt 4b (Lifecycle und Zustimmung für Module, Marketplace §7):** IMPLEMENTIERT (2026-11-29).
  - Pakete kommen als `<id>-<version>.zip` in `extensions/.inbox`. Das Panel „Erweiterungen“ zeigt sie unter „Pakete im Eingang“ mit dem Knopf „Prüfen und installieren …“.
  - Ablauf: Quarantäne (`.quarantine/<token>/<id>`) → Prüfung von Archiv, Struktur und Manifest → Konfliktplan und Rechte in der Rückfrage → Staging (`.staging/<token>/<id>`) → Smoke-Test (gleicher Stand am neuen Ort, der Resolver ordnet das Modul ein) → Registrierung. Ein neues Modul landet immer aus. Freigeben ist ein eigener Schritt mit eigener Rückfrage.
  - Abgelehnt werden: Pfade mit `..`, `\`, `:` oder `/` am Anfang, Symlinks im Archiv, verschlüsselte Einträge, fremde Packverfahren, mehr als 64 Dateien oder mehr als 1 MB entpackt, doppelte Namen, nicht gelistete Dateien, falsche Prüfsummen, ein Dateiname, der nicht zu `id` und `version` passt, und der Publisher `trinity`. Liegt am Zielort keine normale Erweiterung (Junction, Datei), wird nichts installiert.
  - Update: Die bisherige Version wandert nach `.previous/<id>-<zeit>/`. Zwei Vorversionen bleiben, ältere gehen in den Papierkorb. „Vorversion … wiederherstellen“ stellt die letzte zurück. War sie freigegeben, ist sie danach wieder freigegeben, sonst bleibt sie aus.
  - Löschen: Das Modul geht in den Papierkorb, die Freigabe wird entzogen. „Löschen mit Daten …“ nennt vorher Zahl und Größe der Dateien in `module_data/<id>` (neu in `.gitignore`).
  - Alle Rückfragen stellt jetzt der Server: Installieren, Aktivieren, „Stattdessen verwenden“, Vorversion und Löschen mit Daten. Die Nonce ist an Verbindung, Aktion und Ziel gebunden und gilt einmal. Token, Fingerabdruck und Vorversion merkt sich der Server. Was der Client zusätzlich mitschickt, zählt nicht. Damit ist die offene Annahme aus 4a zu `choose` erledigt.
  - Not-Aus: Bei aktivem Not-Aus lehnt Trinity Installieren, Aktivieren und Wiederherstellen ab. Deaktivieren und Löschen gehen weiter.
  - Das Audit-Protokoll bekommt `module.install`, `module.activate`, `module.deactivate`, `module.uninstall` und `module.rollback`. Die Freigabe mit Rechten steht in `extensions.grants`.
  - Gefundener Fehler: `_is_link()` meldet einen fehlenden Pfad als Verknüpfung (fail closed). Darum lehnte `install_package` jede Erstinstallation ab. Jetzt fragt es vorher `os.path.lexists`.
  - Tests: Backend 4262 bestanden, 1 übersprungen, Electron 783/783, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert. Neu ist `test_module_lifecycle.py` mit 28 Tests: Installation landet aus, nur Pakete aus dem Eingang, manipulierte Quarantäne, 17 bösartige Pakete, Name, Publisher und Archiv, Update und Wiederherstellen, Downgrade, Aufräumen der Vorversionen, Löschen mit und ohne Daten, Nonce-Abläufe über WS, gefälschte Zusätze, Replay und Not-Aus.
  - Annahmen:
    - Die Vorversion ist eine Kopie in `.previous`, kein Abbild über `backup.py`. Sie enthält nur das Modul, keine Moduldaten.
    - Der Resolver prüft die Freigabe mit Rechten nicht selbst. Der Fingerabdruck bindet die Rechte, ein geändertes Manifest ist „geändert“.
    - `stop_all` hat noch keine Modulprozesse zu stoppen (die kommen mit Schritt 7). Der Not-Aus sperrt darum nur die Schritte, die etwas einschalten.
    - Der Eingang ist die Paketquelle bis zum Katalog (Schritte 8 und 10). Installierte Pakete haben die Herkunft „local“.
    - Ein Downgrade ist erlaubt und heißt in der Rückfrage „(Downgrade)“. Rollback-Schutz kommt mit dem signierten Katalog in Schritt 8.
    - Auch `activation: on-install` landet aus. Selbst additive Beiträge schaltet der Nutzer ein.
    - Wer `activate()` direkt aufruft (Selbstentwicklung, Einrichtung), schreibt die Freigabe mit Rechten ebenfalls.
    - Nach dem Wiederherstellen bleibt die alte Freigabe stehen, bis das Modul neu aktiviert wird.
    - Das Paket bleibt nach der Installation im Eingang liegen.
    - „Löschen mit Daten …“ zeigt das Panel nur, wenn Moduldaten da sind.
    - Merge nach `main` auf ausdrückliche Anweisung des Nutzers (2026-11-29): „bevor du das wöchentliche limit erreichst committest und mergst du alles nach main“. Weil das Limit vorher nicht sichtbar ist, geht ab jetzt jeder fertige Schritt nach seinem Commit auch nach `main` (ohne Force-Push). Das ersetzt im Plan „Kein Merge nach main“ und den Merge im Stopppunkt.
- **Schritt 4c (gebündelte Module mit signiertem Index, ADR 0005 §9):** IMPLEMENTIERT (2026-11-29).
  - Neuer Ordner `modules/` für First-Party-Module. Der Module Manager liest ihn neben `extensions/`. Gebündelte Module brauchen Manifest v2 und den Publisher `trinity`. Sie wirken ohne Freigabe.
  - `tools/make_setup.py` schreibt beim Bau nach dem Git-Export `modules/index.json` (Version und sha256 jedes Manifests) und `modules/index.json.sig` (Ed25519 über die rohen Bytes, Update-Schlüssel). Ein Modul, das die Prüfung nicht besteht, bricht den Bau ab. Neu ist `updater.verify_bytes`.
  - Beim Start prüft der Module Manager Signatur, Index, Manifest und über `files` die Nutzdaten. Passt etwas nicht, ist das Modul „defekt“ (`broken`) und wird nie geladen. Der Start läuft weiter. Defekt sind auch: ein Indexeintrag ohne Ordner, ein Ordner ohne Indexeintrag, ein v1-Manifest, ein fremder Publisher und eine Setup-Installation ohne Signatur.
  - Im Entwickler-Checkout ohne Signatur laden gebündelte Module mit dem Hinweis „unsigniert (Entwicklung)“.
  - Abschalten schreibt `extensions.bundled_off`, Einschalten entfernt den Eintrag. Eine Freigabe wie bei lokalen Modulen entsteht nie. Löschen lehnt Trinity ab: „Mitgelieferte Module lassen sich nur abschalten.“
  - Health hat die neue Zeile „Module“: signiert, unsigniert (Entwicklung), defekt (Warnung mit Namen und Grund) oder keine.
  - Panel „Erweiterungen“: Status „defekt“ ohne Aktivieren-Knopf, kein Löschen bei Mitgelieferten, Hinweis „unsigniert (Entwicklung)“.
  - `.gitattributes` setzt `modules/** -text`, damit git die geprüften Bytes nie umschreibt.
  - Tests: Backend 4279 bestanden, 1 übersprungen, Electron 783/783, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert. Neu ist `test_bundled_modules.py` mit 17 Tests: unsigniert, signiert ohne Freigabe, sechs Arten Schaden (Signatur, Manifest, Version, Nutzdaten, Ordner fehlt, Index ungültig), Ordner ohne Indexeintrag neben einem gesunden Modul, Setup ohne Signatur, v1 und fremder Publisher (auch der Bau bricht ab), lokales Modul mit Publisher `trinity`, Ab- und Einschalten, Löschen abgelehnt, Health, Selbstentwicklung darf `modules/` nicht schreiben. Alle Signaturen in den Tests nutzen Wegwerf-Schlüssel in tmp.
  - Annahmen:
    - `modules/` bleibt in 4c leer. Die ersten Module (Themes) kommen mit Schritt 5.
    - Die Signatur nutzt den vorhandenen Update-Schlüssel (ADR 0005 §9). Die rollengetrennten Marketplace-Schlüssel aus Schritt 8 gelten nur für den Katalog.
    - Die Prüfung schützt gegen Fehler, Selbstentwicklung und beschädigte Dateien. Gegen einen Angreifer mit den Rechten desselben Windows-Nutzers schützt sie nicht, der kann auch den Code ändern (ADR 0005 §9, Grenze).
    - Ein lokaler Ordner mit derselben ID wie ein gebündeltes Modul macht beide „doppelt“. Installieren lehnt den Publisher `trinity` schon ab, so ein Ordner entsteht nur von Hand. Die genaue Regel folgt im Lab (Schritt 6, Namespace-Imitation).
- **Schritt 5a(i) (Themes als mitgelieferte Module, Brücke nach settings, Backend):** IMPLEMENTIERT (2026-11-29).
  - Fünf Theme-Module in `modules/`: `trinity.theme.titanium-copper`, `.nocturne`, `.graphit`, `.nacht`, `.glut`. Die Werte stammen 1:1 aus `PRESETS` in `appearance.js` (Token-Schema v2: 8 Flächen- und Akzentfarben, Textfarben für Kontrast normal und hoch). Die Ladestelle prüft den Kontrast (Text auf bg, surface, surface2 mindestens 4.5:1, bei hohem Kontrast 7:1).
  - `appearance.preset` wählt das Theme-Modul. Die anderen mitgelieferten Themes ruhen mit dem Grund „Ein anderes Aussehen ist gewählt“. Ohne gültigen Wert gilt Titanium Copper (Nutzer-Entscheidung 28.11.).
  - Brücke: Der Module Manager schreibt das aufgelöste Theme nach `appearance.theme` = `{for, tokens, vars}`. `tokens` = None heißt neutrales Rückfall-Theme (Modul defekt, abgeschaltet oder Module aus). `vars` trägt ein lokales v1-Theme über die Tokens des Presets.
  - Geschrieben wird nur bei Änderung: nach Aktivieren, Abschalten, Löschen, Installieren und Zurückrollen, nach einer Wahl im Settings-Panel (`appearance.preset`, `extensions.enabled`) und beim Start.
  - Ein lokales Theme auf demselben Platz braucht eine Entscheidung („Stattdessen verwenden“, Schritt 4b). Eine neue Wahl im Panel „Aussehen“ holt den Platz für das gewählte Preset zurück.
  - Das HUD liest `appearance.theme` noch nicht. Das folgt in 5a(ii). Bis dahin sieht die Oberfläche aus wie vorher.
  - **Abweichung vom Plan:** Der Plan sagte „nie beim Start schreiben“. Der Start gleicht jetzt ab, sonst blieben nach einem Update eines mitgelieferten Themes alte Farben stehen. Er schreibt nur, wenn sich etwas geändert hat.
  - **Migration (einmalig):** Eine bestehende Installation (Einrichtung fertig, nie ein Aussehen gewählt) bekommt `appearance.preset = "nocturne"` festgeschrieben, den Standard vor diesem Schritt. Nur Neuinstallationen starten mit Titanium Copper.
  - **Folge für den Tagestest:** Der erste Tagestest danach startet das echte Backend und meldet einmal `settings_unveraendert: false` (Migration und `appearance.theme`). Das ist erwartet. Danach schreibt der Start nichts mehr.
  - **Gefundener Fehler, behoben (Schlüsselspeicher):** Fehlte ein Eintrag im Tresor des laufenden Windows-Nutzers, schrieb jedes Speichern `""` statt des Verweises `@keystore` in `settings.json`. Der Tagestest läuft als Administrator, dessen Tresor die Schlüssel für Groq, Gemini und Telegram nicht hat. Mit dem neuen Schreiben beim Start hätte er diese Verweise geleert. Jetzt bleibt ein fehlender Eintrag ein Verweis, wie beim gesperrten Portable-Speicher. Leert der Nutzer einen vorhandenen Schlüssel, wird er weiter gelöscht. Tests in `test_keystore.py`.
  - **Vorfall bei der Entwicklung (29.11.), vollständig behoben:** Ein Probe-Skript importierte `services.*` statt `backend.services.*`, die Attrappen griffen nicht, und es schrieb die echte `config/settings.json` (drei Tresor-Verweise geleert, `appearance` und `extensions` angehängt). Es legte außerdem `config/instance_id`, zwei eigene Tresor-Kopien und `logs/audit.jsonl` (4 Zeilen) an. Gerettet: `settings.json` byte-genau aus der Schattenkopie (Hash geprüft), `instance_id` und die zwei Kopien gelöscht (die gemeinsamen Einträge sind unberührt, `C:\Trinity` unberührt). `audit.jsonl` bleibt, weil das Protokoll nur angehängt wird. Proben laufen seitdem nur noch als pytest mit der Umleitung aus `conftest`.
  - Angepasste Tests: `test_bundled_modules.py` (mitgelieferte Themes wirken über `appearance.theme`, nicht über v1-Variablen), `test_main_routing.py` (Reihenfolge der Presets, Titanium zuerst). `conftest` leitet `BUNDLED_DIR` um.
  - Tests: Backend 4294 bestanden, 1 übersprungen, Electron 783/783, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert. Neu ist `test_bundled_themes.py` mit 14 Tests: echte Module gültig, Preset-Wahl, nur Schreiben bei Änderung, Aktivieren setzt das Preset, Abschalten und Rückfall, defektes Modul, Module aus, lokales Theme mit Entscheidung, v1-Theme, Migration einmalig, Neuinstallation ohne Preset, Settings-Panel live.
- **Schritt 5a(ii) (Electron und Dashboard lesen Theme-Module):** IMPLEMENTIERT (2026-11-29).
  - `appearance.js`: Standard ist Titanium Copper (`DEFAULTS.preset = "titanium"`, Titanium zuerst in `PRESETS`). Neu ist ein neutrales Rückfall-Theme `FALLBACK` (Grau, Text auf bg, surface und surface2 mindestens 4.5:1, bei hohem Kontrast 7:1, als Test).
  - `sanitize` übernimmt `appearance.theme` nur geprüft: bekanntes Preset in `for`, nur vollständige Hex-Tokens, v1-`vars` nur aus der festen Liste. `varsFor` nimmt die Tokens nur, wenn `theme.for` zum gewählten Preset passt. Sonst gelten die eingebauten Werte, darum flackert eine neue Wahl im Panel nicht. `tokens` = null ergibt das Rückfall-Theme. Ein eigener Akzent gewinnt über die Tokens, v1-`vars` gewinnen zuletzt.
  - HUD, Shell und Einrichtung bekommen das Theme über den vorhandenen Weg (`appearance-main.js`, `sanitize`, `apply`). Das Panel „Erweiterungen“ färbt nichts mehr selbst (`applyTheme` und `THEME_VARS` entfernt).
  - Das Einrichtungsfenster schreibt `appearance.theme` nie. `buildPatch` entfernt es, schreiben darf nur der Module Manager.
  - Dashboard (8090): Grundfarben sind jetzt das neutrale Rückfall-Theme. Die Theme-Farben kommen aus der neuen Route `/theme.css` (`theme_css` in `server.py`). Sie gibt nur geprüfte Hex-Werte aus, sonst eine leere Antwort (dann bleibt es neutral). Die Route braucht keine Anmeldung, damit auch der PIN-Bildschirm im Theme erscheint. Sie liefert nur Farben, keine Daten. `manifest.json` und `theme-color` sind neutral (#121212). Der Service Worker heißt jetzt `trinity-shell-v7`.
  - Backend: `info()["theme_vars"]` bleibt für Diagnose und Tests, kein Fenster liest es mehr.
  - **Korrektur zu 5a(i):** Die Ladestelle im Backend prüft den Kontrast nur für Text auf bg (`extension_points.py`), nicht auf surface und surface2. Die Prüfung auf allen drei Flächen gibt es nur als Test (`theme-modules.test.js` für das Rückfall-Theme, `design-tokens.test.js` für alle Presets).
  - Sichtprüfung: Screenshots von HUD (file://, ohne Backend) und Dashboard mit Titanium, Nocturne und Rückfall. Gemessen `--bg`/`--accent`: #10100F/#C68D61, #161826/#9184D9, #121212/#A0A0A0, in beiden Fenstern gleich. Kein echtes Backend gestartet, echte `settings.json` unverändert.
  - Bewusst offen (shortcut):
    - Die CSS-Grundfarben in `index.html`, `shell.html` und `setup.html` sowie `backgroundColor` in `main.js` und `setup-window.js` bleiben Nocturne. Bis `appearance` ankommt, ist das Fenster kurz Nocturne. Umstellen auf neutral, wenn das Flackern stört.
    - Die Farben der Kern-Animation (`core.js` `COLORS`), der Waveform und der Diagramme (`projection-view.js`) sind fest Nocturne-Violett. Sie folgen dem Theme noch nicht.
    - Das Dashboard setzt `theme-color` nicht dynamisch. Der Service Worker liefert `/theme.css` nach einem Wechsel einmal veraltet aus (stale-while-revalidate), beim nächsten Laden stimmt es.
  - Angepasste Tests: `anhang-d-setup.test.js` (Titanium Standard), `setup-wizard.test.js`, `design-tokens.test.js` (Rückfall-Theme mitgeprüft), `panels.test.js` (Panel färbt nichts selbst), `hud-layout.test.js` (Dashboard neutral plus `/theme.css`), `test_bundled_themes.py` (Kommentar).
  - Tests: Backend 4296 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert. Neu sind `theme-modules.test.js` (Module gleich `PRESETS`, Rückfall-Kontrast, Tokens nur für das passende Preset, `sanitize` filtert, v1-Vorrang, `buildPatch` ohne Theme) und zwei Tests in `test_dashboard_server.py` (`theme_css` mit Kontrast, eigenem Akzent, v1, kaputten und bösen Werten; Route ohne Anmeldung).
- **Schritt 5b (Ausdrucksprofil als mitgeliefertes Modul, Fähigkeiten aus Modulen):** IMPLEMENTIERT (2026-11-29).
  - Neues Modul `modules/trinity.personality.standard` (Manifest v2, Punkt `personality.expression.profile@1`, exklusiv). Die Nutzdaten `profile.json` sagen: du, locker, kurz. Ohne Wahl aus der Einrichtung ändert das Modul keinen Prompt, denn diese Werte stehen schon in `identity.md` und `STYLE_REMINDER`.
  - Die Wahl aus der Einrichtung (`setup.behavior`: Anrede, Ton, Länge, Humor) ist jetzt Nutzerkonfiguration über dem Profil (ADR 0005, Rangfolge). Sie überschreibt die Parameter des wirksamen Hauptprofils, auch eines anderen Profils, das der Nutzer gewählt hat. Der Name geht nie in den Prompt. Er bleibt ein Fakt im Gedächtnis.
  - `ExtensionManager.expression()` liefert das wirksame Profil: Modul, Parameter, Herkunft und Text. `profile_block()` setzt den Text unter „[PROFIL — Erweiterung „Standardprofil“, mitgeliefert]“. `main.py` liest Anrede und Stil nur noch über `expression()` (`_setup_behavior`, `_with_style`, damit auch `_style_reminder` und `_for_address`).
  - Ist das Standardprofil abgeschaltet (`extensions.bundled_off`) oder sind Module aus, wirkt kein Profil. Dann duzt Trinity, wie ohne Einrichtung.
  - `setup_profile.apply` legt keine eigene Erweiterung mehr an. Bei einer neuen Wahl schaltet es das Standardprofil ein, wenn kein Hauptprofil wirkt. Schaltet der Nutzer es danach ab, bleibt es aus.
  - Profile prüfen jetzt auch `humor` (nur true oder false).
  - `identity.md`, `memory_service.get_context` und `STYLE_REMINDER` sind unverändert. Das Budget von ~1.500 Tokens bleibt.
  - **Migration (einmalig):** Die Erweiterung `einrichtung-verhalten` aus den Schritten bis 5a wandert nach `extensions/.trash` und ist von dort wiederherstellbar.
    - War sie freigegeben, wirkt danach das Standardprofil mit derselben Wahl. Im Prompt ändert sich nur die Zeile mit dem Namen der Erweiterung. Das gilt auch für die echte Installation in `C:\Trinity` (du, locker, kurz, Humor an).
    - War sie abgeschaltet, wird auch das Standardprofil abgeschaltet.
    - Geprüft mit einem Vorher-nachher-Vergleich der Prompts für du, Sie, abgeschaltet und ohne Wahl (Wegwerf-Test, danach gelöscht).
  - Eigenwissen: `user_messages.capabilities()` hängt die Fähigkeiten aktiver Module (`capability.register`, `ExtensionManager.capabilities()`) an die Übersicht an. Die vier eingebauten Einträge (Stimme, Builder, Dashboard, Vision) bleiben fest, bis Schritt 11 sie als Module registriert.
  - Bekannte Folgen:
    - Ein freigegebenes v1-Verhalten (Typ behavior) ruhte bisher hinter der Einrichtungs-Erweiterung, weil beide denselben Platz `legacy.behavior` belegten. Nach der Migration wirkt es wieder, als Ergänzung zum Standardprofil. Das sichert `test_a_resting_v1_behavior_comes_back_after_the_migration` ab.
    - Rückweg: Ein älterer Build legt nach der Migration die Einrichtungs-Erweiterung nicht neu an, weil `behavior_applied` schon gesetzt ist. Dann duzt Trinity bis zur nächsten Wahl in der Einrichtung oder bis zur Wiederherstellung aus `.trash`.
  - Angepasste Tests: `test_front_door.py` und `test_language.py` nutzen das echte Standardprofil statt einer Attrappe.
  - Tests: Backend 4304 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert. `test_setup_profile.py` ist neu geschrieben (13 Tests): Standardprofil gültig und ohne Wirkung ohne Wahl, Wahl übernommen ohne Namen, Name einmal notiert, Einschalten bei neuer Wahl und Abschalten bleibt, anderes Hauptprofil mit Vorrang der Einrichtung, Humor-Prüfung, beide Migrationen, ruhendes v1-Verhalten, Fähigkeiten in der Übersicht, Core liest nur das Profil.
- **Schritt 6 (Marketplace Lab):** IMPLEMENTIERT (2026-11-29).
  - Ort: `tools/beta_scenarios/marketplace_lab/` (`katalog.py`, `matrix.json`, `__main__.py`, `bericht.json`, `README.md`), Tests in `backend/tests/test_marketplace_lab.py` (21 Tests).
  - Die Pakete laufen als Zip durch den echten Module Manager: Eingang, Quarantäne, Prüfung, Rückfrage, Resolver. Die conftest leitet Settings, Module, Moduldaten und Audit in Wegwerf-Ordner um. Echte Settings, Gedächtnis, Vault und Schlüssel bleiben unberührt. Kein Netz, kein Modell.
  - Startkatalog §14 Punkte 1 bis 6 als reproduzierbare Pakete:
    - zwei Themes;
    - Hauptprofil-Alternative und Stil-Overlay;
    - zwei Ansichten auf demselben exklusiven Platz;
    - Vorlage mit Fähigkeit, dazu zwei Vorlagen mit demselben Auslöser („Guten Morgen“ und „guten morgen“): die zweite fragt nach;
    - Datei-Connector mit Verzeichnis-Scope;
    - zwei Interaktionsmodule mit Hotkey-Kollision und ein drittes mit Wake-Word-Kollision: das jeweils zweite fragt nach.
  - Alle Installationsreihenfolgen der Startpakete (Permutationen) geben dasselbe Ergebnis. Ein Abhängigkeitszyklus wird blockiert.
  - Zehn bösartige Pakete (Punkt 8): nie vergebenes Recht, verdecktes Recht, Core ersetzen, Homoglyph-Publisher, Publisher-Imitation (zwei Varianten), Code-Modul ohne Host, Netzwerk ohne Recht, fremde API, Prompt Injection im Modultext. Path Traversal, Zip Slip, Symlink und Übergröße prüfen die bestehenden Eingangstests aus Schritt 4.
  - Testmatrix §11.1 bis §11.4: 22 Zeilen abgedeckt, 13 folgen mit benanntem Schritt (Modulansicht Schritt 10, Provider und Hardware Schritt 11, Budget und Datei außerhalb des Scopes Schritt 7, fremde Module und Datenräume Schritt 9, alle sieben Zeilen von §11.4 Schritt 8). Ein Test prüft, dass jede Zeile der Teststrategie in der Matrix steht und jeder genannte Test existiert.
  - Lauf `venv\Scripts\python.exe -m tools.beta_scenarios.marketplace_lab`: 74 Tests bestanden, 0 fehlgeschlagen. `bericht.json` enthält Datum, Zeilen, Ergebnisse und Prüfsummen der Pakete, keine Pfade.
  - **Befund 1 (behoben):** Ein Update eines freigegebenen Moduls schaltete es ab, bis der Nutzer neu zustimmte. Jetzt wartet die neue Version in `extensions/.pending/<id>`, die alte läuft weiter. Die neue Zustimmung zeigt den Unterschied der Rechte. Ein Rollback stellt die alte Freigabe wieder her. Das Panel zeigt „Update X bereit“ mit den Rechten und den Knopf „Update auf X übernehmen …“.
  - **Befund 2 (behoben):** Publisher wie `tr1nity`, `trlnity`, `7rinity`, `tri-nity`, `trinity-labs` oder `my-trinity` wurden angenommen. Jetzt lehnt der Manager jeden Publisher ab, der nach Ersetzen von 1/l durch i, 7 durch t und ohne Bindestriche „trinity“ enthält, außer `trinity` selbst. Homoglyphen lehnte `MODULE_ID_RE` schon vorher ab.
  - Annahmen:
    - Ein lokales Downgrade wird benannt, nicht abgelehnt. Rollback-Schutz für Katalog und Kanäle kommt mit der Pipeline in Schritt 8.
    - Signatur-, Katalog- und Freeze-Fälle (§11.4) kommen in Schritt 8, das erste Code-Modul (Punkt 7) in Schritt 9.
    - Eine frische Windows-VM gibt es nicht. Ein Test auf einem Fremdgerät braucht den Nutzer.
  - Bekannte Grenzen (shortcut): Der Lauf startet nur pytest. Die Electron-Tests der Zeile „Prozessstart, IPC-Missbrauch“ stehen in der Matrix, zählen aber nicht im Bericht (`npm test` prüft sie). `bericht.json` trägt das Tagesdatum und ändert sich bei jedem Lauf.
  - Tests: Backend 4327 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert.
- **Schritt 7 (Tool Broker, Extension Host, Windows-PoC):** PROTOTYP (2026-11-29).
  - Tool Broker `backend/services/tool_broker.py`: einziger Weg, auf dem ein Code-Modul ein Werkzeug aufruft. Werkzeuge `fs.list`, `fs.read_text`, `notify.user`. `net.fetch` und `process.spawn` sind immer verweigert. Prüfung bei jedem Aufruf: Not-Aus, festes Schema (Zusatzfelder abgelehnt), Freigabe des Moduls in genau diesem Stand, Recht, Pfad im Scope und zusätzlich unter Dateizugriff freigegeben, keine Verknüpfung, keine geheime Datei, dann `policy_engine.decide` mit Akteur `module:<id>` und Audit. Ausgaben tragen `vertrauen: untrusted`. Rechte kommen nur aus dem freigegebenen Stand (`extensions.module_permissions`).
  - Policy Engine (Version `2026-11-29.1`): neue Aktionen `net.fetch` (external), `hardware.use` (tool_run), `notify.user` (task_write). Ein Modul mit unbekannter Aktion wird abgelehnt (`module.unknown_action`).
  - Extension Host `backend/module_host/` (`host.py`, `bootstrap.py`, `win_sandbox.py`): eigener Python-Prozess je Lauf, JSON-Zeilen über stdin/stdout, Job Object (Speicher, CPU-Zeit, 1 Prozess, Kill-on-close, UI-Sperren), danach Integritätsstufe Low ohne Privilegien. Ohne Isolation läuft nichts.
  - ADR 0007 hat jetzt das Ergebnis des PoC (belegt und nicht belegt, mit Test-IDs). ADR 0006 §5 und ADR 0005 sind nachgezogen. Die Lab-Matrix verweist auf die neuen Tests: 24 Zeilen abgedeckt, 11 folgen. Lauf: 92 Tests bestanden, 0 fehlgeschlagen.
  - Tests: `test_module_host.py` 17, `test_tool_broker.py` 29, `test_policy_engine.py` 83. Getestet nur in Wegwerf-Ordnern unter tmp mit Ködern. Keine echte Datei, keine Python-Installation, keine Firewall-Regel geändert.
  - **Befund 1:** `open()` meldet Zugriff verweigert unter Low als `errno` 13, `winerror` bleibt leer. Die Tests prüfen `errno`.
  - **Befund 2:** Die CPU-Zeit-Grenze beendet den Prozess mit `STATUS_QUOTA_EXCEEDED` (0xC0000044), nicht mit Fehler 1816. 1816 kommt nur beim gesperrten Prozessstart.
  - **Befund 3 (offen, Freigabe begrenzt):** Das Netz ist für ein Modul auf Low offen. AppContainer geht ohne ACL-Änderung nicht: weder das Basis-Python noch `C:\Trinity\python` erlauben ALL APPLICATION PACKAGES Lesen (`icacls`). Firewall-Regeln wurden nach Auftragsregel nicht gesetzt. Folge: `net.fetch` bleibt im Broker gesperrt.
  - **Befund 4 (offen):** Low liest gewöhnliche Nutzerdateien. Nur das No-Read-Up-Label sperrt (Köder-Test belegt). Geheimnisse bekommen das Label in Schritt 9 über das Setup.
  - **Befund 5 (offen):** Keine Trennung der Module untereinander (gleiches Low-Label je Datenordner). Gruppen wie Administratoren bleiben im Token. In Schritt 9 läuft höchstens ein Code-Modul. Restricted Token mit Deny-only-Gruppen ist dort vorgesehen.
  - Annahmen:
    - Der PoC lief in einer Sitzung mit hoher Integritätsstufe. Der Weg Medium nach Low wird mit dem frischen Testlauf in Schritt 12 geprüft.
    - CPU wird als CPU-Zeit je Prozess begrenzt statt als Rate. Die Wanduhr begrenzt der Host zusätzlich.
    - JSON-Zeilen statt JSON-RPC, höchstens 64 KiB je Zeile und 50 Werkzeugaufrufe je Lauf.
    - Code-Module laufen nur im Kanal Internal und im Lab, bis Schritt 9 die offenen Befunde schließt oder die Freigabe begrenzt.
  - Bekannte Grenzen (shortcut): Host und Broker sind nicht in `main.py` und nicht am Not-Aus verdrahtet, der Host hat kein `stop()` von außen (Schritt 9). Die UI-Sperren des Jobs sind gesetzt und zurückgelesen, aber nicht einzeln negativ getestet.
  - Tests: Backend 4384 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert.
- **Schritt 8 (Signatur, Katalog, Paket-Pipeline):** PROTOTYP (2026-11-29).
  - Katalog-Client `backend/services/catalog.py` nach TUF-lite (ADR 0008): Root-Kette mit alter und neuer Signatur, dann `timestamp`, `snapshot`, `targets` und Delegationen, je mit Signatur, Ablauf, steigender Version und Hash. Rollback und Freeze werden erkannt. Ein Paket gilt nur mit passender Länge, sha256, Kanal und der Delegation, deren Namespace zur Modul-ID passt.
  - Anbindung in `extensions.py`: `catalog_refresh`, `catalog_entries`, `catalog_check` und dasselbe `install_package` wie beim Eingang. Ein Refresh hält gesperrte Versionen und Module gesperrter Publisher sofort an, ihre Daten bleiben. Eine ältere Katalogversion als die installierte wird abgelehnt, zurück geht es nur über die Vorversion. `verified.json` merkt sich, welche Stände über den Katalog kamen.
  - Neue Einstellung `marketplace` (`channel`, Standard `stable`; `sources`, Standard leer) in `settings.example.json` (Regel 9). Ohne Quelle gibt es keinen Katalog, installierte Module laufen weiter.
  - Pipeline `tools/make_modules.py`: `--init-keys`, `--check`, `--build`, `--promote`, `--revoke`, `--revoke-publisher`, `--unrevoke`, `--recommend`, `--rotate`, `--refresh`. Prüft Manifest, Pflichtangaben, Lizenz (feste SPDX-Liste), Dateiliste und Hashes, SBOM, Secret-Scan, Abhängigkeiten und eine Resolver-Probe. Pakete sind deterministisch und unveränderlich, neue landen in `internal`, befördert wird nur eine Stufe.
  - **Echte Schlüssel angelegt:** fünf Ed25519-Schlüssel (root, targets, snapshot, timestamp, publisher-trinity) unter `C:\Users\Frederik\trinity-build\marketplace\`, Katalog in `…\marketplace\repo\`. Ausgegeben wurden nur die IDs. Im Repository liegt nur die öffentliche `tools/setup/marketplace_root.json`. `update-signing-key.pem` ist unverändert (Hash vorher und nachher gleich).
  - ADR 0008 ist PROTOTYP und hat einen Abschnitt „So gebaut“ mit allen Abweichungen vom Plan.
  - Lab-Matrix: alle sieben Zeilen von §11.4 abgedeckt, dazu Sperrliste, Rollback und Dependency Confusion über Katalogquellen. 31 Zeilen abgedeckt, 4 folgen (Schritte 9 bis 12). Lauf: 104 Tests bestanden, 0 fehlgeschlagen.
  - **Befund 1 (behoben):** `scan_files.py` prüfte nur Textendungen. Ein privater Schlüssel als `.pem`, `.key` oder `.bin` wäre durchgerutscht. Jetzt findet der Scan einen privaten PEM-Schlüssel in jeder Datei.
  - **Befund 2 (behoben):** Der Secret-Scan der Pipeline kannte nur die Dateiregeln. Er nutzt jetzt zusätzlich die Schlüsselmuster der Datenschleuse.
  - **Nachtrag Sicherheitsreview (2026-11-29, behoben):** Ein automatischer Review des Schritt-8-Codes fand drei Lücken, alle mit Test geschlossen.
    - **Befund 3:** „Vorversion wiederherstellen“ holte auch eine gesperrte Vorversion zurück. Angebot und Rollback prüfen jetzt die Sperrliste (`test_gesperrte_vorversion_wird_nicht_zurueckgeholt`).
    - **Befund 4:** Eine Signatur mit `keyid` als Liste oder Objekt brach die Prüfung mit `TypeError` ab. Jetzt zählt sie nicht, der Refresh wird sauber mit `meta.signature` abgelehnt.
    - **Befund 5:** Ein einzelnes Surrogat (`\ud800`) oder tief verschachteltes JSON in den Metadaten brach Prüfung und Refresh ab. Jetzt gilt das als `meta.format`, und der nächste Spiegel wird versucht (`test_kaputte_metadaten_sperren_und_der_naechste_spiegel_zaehlt`). Der Refresh fängt zusätzlich jeden unerwarteten Fehler einer Quelle ab. Dieselbe `RecursionError`-Lücke in Manifest, Paket, SBOM und Payloads ist mit geschlossen (`test_deeply_nested_json_is_rejected_not_crashing`).
  - Annahmen:
    - Quellen sind nur lokale Ordner. Eine HTTP-Quelle mit `Range` kommt erst mit der Öffnung nach außen (Stopppunkt). Unterbrochene Downloads gehen über eine `.part`-Datei weiter.
    - Ein gesperrter Publisher hält auch installierte Module an (strenger als der Plan).
    - Ein abgelehnter Refresh sperrt Installation und Update, bis ein gültiger Refresh kommt.
    - Der Root-Schlüssel liegt nicht offline. Das ist eine ehrliche Grenze in ADR 0008 und offen für die Öffnung nach außen.
    - Die öffentliche Root kommt über `git archive` mit jedem Setup an denselben Pfad. Den Katalog selbst (`repo\`) bündelt das Setup noch nicht. Das folgt mit dem Setup-Bau in Schritt 12.
    - Die SBOM liefert der Autor mit, die Pipeline prüft nur ihre Form (ADR 0008 „So gebaut“).
    - Der echte `timestamp` läuft am 2026-12-06 ab. Vor dem ersten Bau in Schritt 9 läuft `tools/make_modules.py --refresh`.
  - Bekannte Grenzen (shortcut): `kind: functional` lehnt die Pipeline bis Schritt 9 ab. Der Katalog ist noch nicht über den WebSocket und nicht im Panel (Schritt 10).
  - Tests: `test_catalog.py` 12, `test_make_modules.py` 13. Alle Schlüssel in den Tests sind Wegwerf-Schlüssel in tmp. Backend 4409 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert.
- **Schritt 9a (Code-Module in Pipeline, Loader, Host und Broker):** PROTOTYP (2026-11-29).
  - Loader (`extensions.py`): `kind: functional` gilt nur mit Herkunft `catalog`. Lokal oder mitgeliefert wird ein Code-Modul abgelehnt. Ein Code-Modul hat genau eine Python-Datei, den `entry`, auf oberster Ebene und in `files`, und mindestens eine Fähigkeit (`capability.register`). `entry` bei einem deklarativen Modul wird abgelehnt.
  - Pipeline (`tools/make_modules.py`): nimmt `functional` an und prüft den Code vorab über `ast`. Verlangt `run(api)` auf oberster Ebene. Lehnt relative Importe, Fremdpakete, gesperrte Module (`os`, `socket`, `subprocess`, `ctypes` und weitere), gesperrte Namen (`open`, `eval`, `exec`, `getattr`, `__import__` und alles mit `__`) und Dunder-Attribute ab. Code-Module dürfen noch keine Fremdabhängigkeiten haben, die SBOM muss leer sein. Diese Prüfung ist keine Sicherheitsgrenze, die Grenze bleibt der Host (Kommentar `shortcut:` im Code).
  - Extension Host: `stop()` aus jedem Thread beendet den Modulprozess sofort, danach startet kein Lauf mehr („gestoppt (Not-Aus)“). Der Datenordner darf sich nie mit Paketordner, Modulordner oder dem Ordner der mitgelieferten Module überschneiden. Das Modul bekommt seine freigegebenen Lese-Bereiche als Hinweis (`api.scopes`), geprüft wird weiter bei jedem Aufruf. Tief verschachteltes JSON vom Modul gilt als Protokollverletzung statt Absturz.
  - Tool Broker: Nach dem Öffnen prüft er den echten Pfad des Handles (`GetFinalPathNameByHandleW`) gegen das geprüfte Ziel. Ein Tausch zwischen Prüfung und Zugriff endet als `broker.race`. Lesen prüft zusätzlich über `fstat`, dass es eine normale Datei ist. Der Ordner `module_data` ist für den Broker immer gesperrt (`broker.module_data`).
  - ADR 0007 und ADR 0005 nachgezogen.
  - **Befund 1 (behoben):** Eine Zeile `"\ud800"` in `test_catalog.py` (Schritt 8) erzeugte 11 DeprecationWarnings. Der Backslash ist jetzt maskiert, die Bytes sind gleich.
  - Annahmen:
    - Ein Code-Modul ist genau eine Datei. Mehrere Dateien oder Fremdpakete brauchen gepinnte, geprüfte Abhängigkeiten. Das ist zurückgestellt, bis ein Modul es braucht.
    - Die Code-Prüfung der Pipeline ist Hygiene für First-Party-Code, keine Sandbox.
  - Bekannte Grenzen (shortcut): Host und Broker sind noch nicht in `main.py` und nicht an `stop_all` (Schritt 9b). Netz, No-Read-Up für Geheimnisse und Restricted Token bleiben offen (Schritte 9b und 9c).
  - Tests: `test_make_modules.py` 38, `test_module_host.py` 22, `test_tool_broker.py` 33. Backend 4449 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert.
- **Schritt 9b (Code-Module über den WebSocket und am Not-Aus):** PROTOTYP (2026-11-29).
  - `module_run` (WebSocket): startet ein freigegebenes Code-Modul einmal im Extension Host. Bedingungen:
    - nur mit `extensions.code_modules: true` (Standard aus, auch in `settings.example.json`);
    - nur aus dem HUD (`?client=hud`);
    - nie im Not-Aus;
    - höchstens ein Modul zugleich.
  - Antwort `module_result` mit `vertrauen: untrusted`. Das Ergebnis geht nur an den Aufrufer, nie ins Gespräch oder an ein Modell. Der Lauf steht als Ereignis `module_run` (ID, ok, Zahl der Aufrufe) in `interactions.json`.
  - `ExtensionManager.runnable` lässt nur ein wirksames Modul mit `kind: functional` und Herkunft `catalog` zu, und nur genau den freigegebenen Stand.
  - Not-Aus: `stop_all` ruft `stop()` jedes laufenden Hosts. Der Handler prüft das Halt nach dem Eintragen des Hosts noch einmal. So verpasst ein Not-Aus aus einem anderen Thread kein Modul.
  - Datenordner: `module_data/<id>` (in `.gitignore`, die Tests leiten ihn nach tmp um).
  - Der Junior-Modus sperrt `module_run` wie die anderen Modulaktionen.
  - No-Read-Up-Werkzeug (`win_sandbox.protect_folder` und `unprotect_folder`): vererbbares Label `S:(ML;OICI;NWNR;;;ME)` auf einem Ordner. Belegt auf Ködern in tmp:
    - Alte, neue und per `os.replace` ersetzte Dateien sind für Low nicht lesbar (errno 13). So schreibt Trinity `ws_token` und den Bestätigungsschlüssel.
    - Der Prozess des Tests liest weiter.
    - Nach `unprotect_folder` liest Low wieder.
  - Auf echte Dateien ist das Label nicht angewendet. Das macht erst das Setup im Ordner der Testinstallation (Schritt 12). Eine echte Installation braucht die Entscheidung des Nutzers.
  - Annahmen:
    - `module_run` braucht keine eigene Bestätigung. Was ein Modul darf, legt die Freigabe beim Aktivieren fest. Der Tool Broker prüft trotzdem jeden Aufruf.
    - Das Aktivieren lief hier noch mit Stufe A. Behoben im Fix direkt danach (nächster Punkt).
    - Einen Knopf in der Oberfläche gibt es erst mit Schritt 10.
  - Bekannte Grenzen (shortcut):
    - Das Netz ist offen, darum verweigert der Broker `net.fetch` immer.
    - Die Module sind untereinander nicht getrennt, darum läuft höchstens eins.
    - Der Restricted Token fehlt noch (9c).
    - Die Tests liefen erhöht. Der Weg Medium → Low steht in Schritt 12 aus.
  - Tests: `test_module_run.py` 6 (mit Wiederanlauf nach „weiter“), `test_module_host.py` 23. Backend 4456 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert.
- **Fix nach Schritt 9b (Stufe B für Modul-Rechte und Löschen mit Daten, Code-Module nur im Kanal Internal):** IMPLEMENTIERT (2026-11-29).
  - Anlass:
    - ADR 0006 Punkt 3 verlangt Stufe B für „Berechtigungen eines Moduls erteilen oder erweitern“ und „Modul deinstallieren mit Löschen von `module_data`“. Schritt 4b hatte beides mit Stufe A gebaut.
    - Eine Sicherheitsprüfung von 9b fand: `module_run` startet Code, obwohl Low ungeschützte Dateien lesen kann (Schlüssel, `ws_token`, Vault) und das Netz offen ist.
  - Stufe B:
    - Stufe B gilt für das Aktivieren eines Code-Moduls (`kind: functional`) und eines Moduls mit einem Recht außerhalb der Darstellungsrechte. Darstellungsrechte sind `ui.*`, `prompt.profile` und `intent.keywords` (ADR 0005 §7). Ein unbekanntes Recht zählt als Stufe B.
    - Stufe B gilt auch für das Löschen mit `with_data: true`.
    - Themes, Layouts und das Ausdrucksprofil bleiben Stufe A. Ein Theme-Wechsel braucht also weiter keinen Dialog von Electron Main.
    - Die Stufe kommt nur vom Server (`extra["tier"]`) und gilt nur für diese Nonce. Sie stuft TIER nur hoch, nie herab. Ein `tier` vom Client zählt nicht.
    - Ohne K (`config/confirm_key`) sind diese Angebote gesperrt.
  - Kanal-Sperre: `ExtensionManager.runnable` lässt Code-Module nur im Kanal Internal laufen. Das gilt auch, wenn der Kanal fehlt (Standard `stable`). Erst mit belegtem Restricted Token und No-Read-Up im Setup (9c, 12) gehen andere Kanäle (ADR 0007).
  - Annahme: Preview wird in 9c als Promotion in der Pipeline geprüft, nicht als Lauf. Laufen darf ein Modul bis zum Beleg nur in Internal.
  - Tests:
    - 2 neue in `test_confirm_critical_ws.py`:
      - Ohne Signatur und mit falscher Signatur wird abgelehnt. Das Modul bleibt aus, die Daten bleiben.
      - Ohne K ist das Angebot gesperrt, ein Theme geht weiter.
    - 1 neue in `test_module_run.py`: `preview`, `beta`, `stable` und ein fehlender Kanal werden abgelehnt.
    - `make_core` der Panel-Tests hat jetzt K wie im Betrieb.
    - Backend 4459 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert.
- **Schritt 9c (erstes First-Party-Code-Modul, Restricted Token):** PROTOTYP (2026-11-29).
  - Restricted Token im Extension Host (`win_sandbox.spawn_restricted`):
    - `CreateRestrictedToken` mit `DISABLE_MAX_PRIVILEGE`. Die Gruppen Administratoren (`S-1-5-32-544`) und `S-1-5-114` sind nur deny-only.
    - Low wird schon vor dem Start auf dem Token gesetzt. Der Prozess startet angehalten, kommt in das Job Object und läuft erst dann. Vererbt werden nur die Pipes.
    - Nach `ready` prüft der Host von außen, dass Administratoren deny-only sind. Sonst bricht er ab.
    - Es gibt keinen Rückfall auf `Popen`. `Popen` bleibt nur für die Gegenprobe ohne Low.
  - Erstes First-Party-Modul `trinity.ordner-zaehler` 1.0.0 in `tools/module_src/`. Es zählt Dateien und Ordner in `~/Documents` und braucht nur `fs.list`. Die Bytes sind eingefroren (`tools/module_src/** -text` in `.gitattributes`).
  - Echter Katalog (`C:\Users\Frederik\trinity-build\marketplace\repo`):
    - Vorher lief `make_modules.py --refresh`. Dann wurde das Modul gebaut und eine Stufe nach Preview befördert.
    - Paket 2910 Bytes, sha256 beginnt mit `c26afe0f00926a78`. Delegation `trinity` v3, `snapshot` v4, `timestamp` v4 (läuft am 2026-12-06 ab), Root v1 unverändert.
    - Ausgegeben wurden nur Schlüssel-IDs und Hashes. `update-signing-key.pem` ist unberührt.
  - Nur lesend geprüft mit dem echten Client und der echten Root (Wegwerf-Test, danach gelöscht): Internal und Preview sehen das Paket, Beta nicht. Das Angebot zum Installieren kommt. Installiert wurde nichts.
  - Lab-Matrix: alle Zeilen „Schritt 9“ sind geschlossen. 33 Zeilen abgedeckt, 2 folgen (Modulansicht in Schritt 10, Provider-Ausfall in Schritt 11). Neu ist der Rest „offen (ADR 0007)“ für Befunde ohne Plan-Schritt. Lauf: 129 Tests bestanden, 0 fehlgeschlagen.
  - ADR 0005, 0006 und 0007 nachgezogen.
  - **Befund 1 (behoben):** `make_modules.py` gab bei Fehler und Promotion „→“ aus. In der Windows-Konsole (cp1252) brach das mit `UnicodeEncodeError` ab. Jetzt steht dort „nach“.
  - **Befund 2 (offen, mit Befund-Test):** Auf OS-Ebene liest und beschreibt ein Modul den Datenordner eines anderen (`test_a_foreign_module_data_folder_is_still_reachable_at_os_level`). Nur der Broker verweigert ihn. Darum läuft höchstens ein Modul zugleich und nur im Kanal Internal. Trennung bräuchte AppContainer oder eine eigene SID je Modul.
  - Annahmen:
    - Preview wird als Promotion in der Pipeline geprüft. Laufen darf das Modul bis zum Beleg nur in Internal.
    - `~` im Scope eines Moduls ist das Profil des Backend-Benutzers, hier Administrator. Der Test setzt `USERPROFILE` auf tmp.
  - Bekannte Grenzen:
    - Das Netz ist offen, darum verweigert der Broker `net.fetch` immer.
    - Low mit Restricted Token liest jede Datei ohne Label, die der Benutzer, Users oder Everyone lesen darf. Das No-Read-Up-Label setzt erst das Setup der Testinstallation (Schritt 12).
    - Im Entwicklungs-Repo erbt `module_data` für Users nur Lesen. Unter dem Restricted Token kann das Modul dort nicht schreiben. In `C:\Trinity` haben Authentifizierte Benutzer Ändern. Geprüft wird das in Schritt 12.
    - Die Tests liefen erhöht. Der Weg Medium → Low steht in Schritt 12 aus.
    - Die Kanal-Sperre bleibt.
  - Hinweis für spätere Läufe: `grep -c $'\r'` zählt in dieser Umgebung falsch. Zeilenenden nur mit Python prüfen.
  - Tests: `test_module_host.py` 26, `test_module_run.py` 8. Backend 4463 bestanden, 1 übersprungen, Electron 789/789, Dateiscan 0 Funde, `settings.json` und `interactions.json` unverändert.
- **Nächster Schritt:** Schritt 10. Inhalt:
  - Panel „Marketplace“ mit Suche, Karten, Detailseite, Konflikt- und Installationsplan, getrennter Zustimmung zu Rechten, Update mit Rechte-Diff, Rollback und Deinstallation;
  - Zustände Laden, leer, Fehler und offline (schließt Matrix-Zeile 11.2 „Modulansicht“);
  - Katalog über den WebSocket und ein Knopf für `module_run`;
  - Navigation nach v7.2;
  - CDP-Screenshots.

## Stand 2026-11-25, zwölfter Auftrag (Zieldatei 60, Deep Local als Prototyp 2.x)

- **Dein Auftrag:** „mach deep local fertig und aktualiesiere, pushe und merge alles, auch die setupdatei auf github“.
- **Umfang:** Deep Local aus 60.2–60.4, so weit es mit dem Stack ehrlich geht. Ollama bleibt die Runtime, darum gibt es keinen eigenen Layer-Streamer:
  - Ollama verteilt die Schichten mit `num_gpu` auf Grafik- und Arbeitsspeicher.
  - Mit `use_mmap` liest Ollama Gewichte bei Bedarf von der SSD nach.
  - Kennzeichnung: PROTOTYP, standardmäßig aus, nicht Teil von 1.0 (Produkt-Abgleich 8.1, 8.4).
- **Gebaut:**
  - `local_runtime.py`:
    - `OllamaAdapter.show` liest Schichten, KV-Köpfe und ob das Modell Text erzeugt.
    - `plan` rechnet vor dem Start. Der KV-Cache ergibt sich aus Schichten, KV-Köpfen und Kontext. 4 GB Arbeitsspeicher und 1 GB Grafikspeicher bleiben frei, und das Alltagsmodell bleibt im Grafikspeicher.
    - Der Plan hat sieben Stufen: ganz im Grafikspeicher, aufgeteilt, teilweise von der SSD, zu groß, nicht installiert, kein Textmodell, nicht prüfbar. Ohne gesicherte Zahlen meldet er nie „läuft“.
    - Geschätzte Geschwindigkeit: Sekunden je Token = GB im Grafikspeicher / 400 + GB im Arbeitsspeicher / 30 + GB von der SSD / `ssd_read_gbps`.
    - Neu sind `deep_settings`, `deep_plan` und `deep_status`. Der Snapshot für das Panel enthält den Plan.
  - `fugu_coordinator.py`:
    - Befehle im Chat: „Mit Deep Local: …“, „Deep Local: …“, „Frag das große lokale Modell …“. Die Frage „Was ist Deep Local?“ startet nichts.
    - Ablauf als Hintergrundaufgabe: Plan prüfen, Antwort holen, Speicher freigeben. Freigeben heißt: großes Modell entladen und das Alltagsmodell wieder laden.
    - Ein Spiel hat Vorrang (60.3). Läuft schon eines, wartet die Aufgabe. Startet eines während der Antwort, bricht der Aufruf ab und beginnt nach dem Spiel neu, höchstens dreimal.
    - Abbrechen geht über die Aufgabenliste. Pausieren mitten in der Antwort geht nicht, weil Ollama das nicht kann.
    - Das Ergebnis nennt das Modell, den Anteil im Grafikspeicher und die gemessenen Token/s.
  - `local_llm_service.py`: `last_usage` enthält jetzt `eval_seconds`, die reine Erzeugungszeit ohne Laden.
  - Models-Panel „Lokale Laufzeit“: Deep Local mit Zustand (aus, kein Modell, Plan) und dem Text des Plans.
  - `settings.example.json`: `deep_local` mit `enabled: false`, `model: ""`, `num_ctx: 4096`, `timeout_minutes: 60` und `ssd_read_gbps: 1.5` (Regel 9).
- **Live geprüft (25.11.):** Die Hashes von settings.json und den Logs sind unverändert, und danach war kein Modell geladen.
  - qwen3:14b: Plan „ganz im Grafikspeicher“, geschätzt 46,5 Token/s, gemessen 49,2 Token/s, 100 % im Grafikspeicher.
  - Erzwungene Aufteilung mit 30 von 40 Schichten: Ollama meldet 71 % im Grafikspeicher. Gemessen 10,0 Token/s, geschätzt etwa 10,8.
  - Simuliertes Spiel mitten in der Antwort: Der Aufruf bricht ab, und das Modell wird entladen.
- **Gefundene Fehler (behoben):**
  - Nach einem Abbruch blieb das große Modell geladen. Jetzt gibt Trinity den Speicher auch bei Abbruch und Fehler frei (Test).
  - Die Token/s enthielten die Ladezeit: live 0,4 statt 49. Jetzt rechnet Trinity mit Ollamas `eval_duration`.
- **Grenzen und Annahmen:**
  - Der Weg über die SSD ist nicht live gemessen. Kein installiertes Modell ist größer als der Arbeitsspeicher, und Downloads waren nicht freigegeben. Getestet ist er nur mit Ersatz-Ollama.
  - Beim Test waren nur etwa 3,4 GB Arbeitsspeicher frei (Discord u. a.). Mit 4 GB Reserve plant Trinity darum gerade jede Aufteilung als „zu groß“. Das ist gewollt vorsichtig.
  - Deep Local läuft nur auf Befehl, nie automatisch. Es gibt keinen Compute Scheduler, keine weiteren Engines und kein Distributed Local.
  - „Lokale Modelle über 14B werden nicht geladen“ (CLAUDE.md) bleibt der Standard, denn Deep Local ist aus und hat kein Modell. Wer es einschaltet, wählt das Modell selbst.
  - Der Hinweis „Deep Local nicht verfügbar“ aus dem elften Auftrag ist damit überholt.
- **Tests:** `test_local_runtime.py` 14 (vorher 9), `test_fugu_coordinator.py` 9 neue, `test_local_llm_service.py` 1 neuer.
  - Volle Suiten: Backend 4.154 bestanden, 1 übersprungen. Electron 801 von 801 (vorher 800).
  - Dateiscan 0 Funde. Hash von settings.json unverändert. Danach `ollama stop`.
- **Nächster Schritt:** Deine Sichtabnahme am echten Bildschirm. Danach kommen der Frischtest und zwei Wochen Nutzung als RC-Lauf (57.3). Deep Local mit einem echten Modell über dem Arbeitsspeicher misst Trinity nur mit deiner Freigabe für den Download.

## Stand 2026-11-25, elfter Auftrag (Zieldatei 60, Deep Local Runtime)

- **Dein Auftrag:** „ich hab noch einen abschnitt 60 in die zieldatei hinzugefügt, setz den um, aktualiesiere die setupdatei auf githaub, merge und committe alles und mach fertig zum runterfahren“.
- **Zieldatei:** Abschnitt 60 unverändert übernommen (Commit da75bab).
- **Umfang:** nur die Stufe Personal 1.0 aus 60.4. Das sind eine einheitliche Runtime-Schnittstelle, eine grundlegende Modellverwaltung und das Erkennen und Anzeigen der vorhandenen Ressourcen. Layer-Streaming ist laut 60.4 keine Voraussetzung für 1.0.
- **Gebaut (Kennzeichnung: GEBAUT, getestet mit Ersatz-Ollama und einmal lesend gegen das echte Ollama):**
  - `backend/services/local_runtime.py`:
    - `RuntimeAdapter` ist die einheitliche Schnittstelle mit den drei Aufrufen Status, installierte Modelle und geladene Modelle.
    - `OllamaAdapter` ist der einzige Adapter, denn Ollama ist der Stack. Weitere Engines bekommen später eine eigene Unterklasse (60.5: unabhängig von einem Runtime-Projekt).
  - Die Einschätzung vor dem Start (60.5) kennt fünf Stufen:
    - „passt in den Grafikspeicher“;
    - „teilweise Prozessor, deutlich langsamer“;
    - „nur Prozessor, langsam“;
    - „zu groß“;
    - „nicht prüfbar“.
  - Die Einschätzung rechnet für Kontext und KV-Cache pauschal 3 % der Modellgröße dazu, mindestens 0,5 GB. 4 GB Arbeitsspeicher bleiben für Windows und Trinity frei.
  - Ohne bekannte Größe oder Hardware meldet Trinity nie „passt“. Eine Grafikkarte ohne lesbaren Grafikspeicher gilt als „nicht prüfbar“.
  - WS `runtime_get` → `runtime_info`. Das Backend fragt Ollama nur, wenn das Models-Panel offen ist, und abschaltbar ist das mit `local_runtime.enabled` (Regel 9, in `settings.example.json`).
  - Models-Panel, neuer Abschnitt „Lokale Laufzeit“:
    - Runtime und Version mit „erreichbar“ oder „nicht erreichbar“.
    - Grafikkarte, belegter Grafik- und Arbeitsspeicher, freier Platz auf der Festplatte.
    - Jedes installierte Modell mit Größe, Parametern, Quantisierung und Einschätzung.
    - Die geladenen Modelle mit ihrem Anteil im Grafikspeicher.
    - Der Hinweis, dass Deep Local in dieser Version nicht verfügbar ist.
  - Die Modellverwaltung (Laden und Zuweisen) gab es schon im selben Panel. Nach einem Download fragt das Panel die Laufzeit neu ab.
  - Die Runtime ist kein Agent (60.3): Sie liest nur, startet nichts, lädt nichts und schickt nichts nach außen.
- **Live gelesen (25.11.):**
  - Ollama 0.40.18, RX 6800 XT mit 16 GB, 15,9 GB Arbeitsspeicher.
  - Alle sieben installierten Modelle passen in den Grafikspeicher, das größte ist qwen3:14b mit 8,6 GB.
- **Gefundener Fehler:** `hardware.detect` liefert Grafikkarten als `{name, vram_gb}`, nicht als Text. Das Panel hätte „[object Object]“ gezeigt. Behoben, die Testdaten haben jetzt die echte Form.
- **Tests:** neu `backend/tests/test_local_runtime.py` (9) und `electron/test/local-runtime.test.js` (4, Panel im Ersatz-DOM).
  - Volle Suiten: Backend 4.136 bestanden, 1 übersprungen. Electron 800 von 800.
  - Dateiscan 0 Funde. Die Hashes von settings.json, interactions.json und Vault-Fakten sind unverändert. Danach `ollama stop`.
- **Bewusst nicht gebaut (Personal 2.x bzw. Ecosystem, 60.2–60.4):**
  - Layer-Streaming, Auslagern auf die SSD, Caching und Prefetch;
  - der Compute Scheduler;
  - die Steuerung durch den Orchestrator mit Zurückstellen, Pausieren, Fortsetzen und Abbrechen;
  - weitere Engines;
  - Distributed Local.
  Darum meldet sich Deep Local als „nicht verfügbar“ und nie als kompatibel.
- **Setup auf GitHub (25.11., deine Anweisung „aktualiesiere die setupdatei auf githaub“):**
  - Neu gebaut mit `tools/make_setup.py --github` aus Commit aab0e6a.
  - Neues Release `setup-2026-11-25-2` („Trinity Setup Beta 25.11.2026 (2)“) mit dem Ziel aab0e6a:
    - `Trinity-Setup-2026-11-25.exe` (4.761.558 Bytes);
    - `-1.bin` (1.995.238.400 Bytes);
    - `-2.bin` (442.932.646 Bytes).
  - Größe und sha256 stimmen mit den lokalen Dateien überein.
  - Das Release vom Vormittag (`setup-2026-11-25`, a184b37) bleibt stehen. Die Dateien haben denselben Namen, darum steht in jedem Release, aus welchem Commit es gebaut wurde.
  - `latest.json` liegt nicht im Release, weil das Repository privat ist. Die einzelne Setup-Datei und die signierte `latest.json` (Build 17:53 UTC) liegen in `trinity-build/out`.
  - Das Setup ist nicht installiert und nicht getestet worden.
- **Merge:** Fast-Forward von `feature/hud-nocturne-v6` nach `main` (deine Anweisung „merge“), ohne Force-Push.
- **Nächster Schritt:** Deine Sichtabnahme am echten Bildschirm, jetzt mit dem Abschnitt „Lokale Laufzeit“ im Panel Models. Danach kommen der Frischtest und zwei Wochen Nutzung als Beginn des RC-Laufs (57.3). Deep Local (60, Personal 2.x) wird nur auf eigenen Auftrag gebaut.

## Stand 2026-11-25, zehnter Auftrag (Abnahme und Freeze, 59.2 Schritte 6–7)

- **Dein Auftrag:** „lies statu.md und die zieldatei und mach fertig“.
- **Deine Antworten (25.11.):**
  1. Umfang: volle Suite, Schritt 6 (Abnahme 56) und Schritt 7 (Freeze 57.2).
  2. 1.0-Umfang: „Ja, Umfang 58.3 bestätigt“. Abschnitte 35–45, die sechs Ergänzungen aus 46 und Junior. Wallet, Gmail und Hand-Tracking sind nicht in 1.0.
  3. Navigation nach Bereichen: Standard an, die bisherige Leiste bleibt abschaltbar.
  4. Am Ende Fast-Forward nach `main`, nur wenn alle Suiten grün sind.
- **Volle Suiten vor Schritt 6:** Backend 4.127 bestanden, 1 übersprungen. Electron 790 von 790. Dateiscan 0 Funde, Hashes von settings.json, interactions.json und Vault-Fakten unverändert.
- **Schritt 6a, Navigation Standard an:** `ui.navigation_v2` steht im Schema, in `settings.example.json` und in `electron/main.js` auf an. Nur ein ausdrückliches `false` schaltet zurück. Der Capture-Knopf bleibt ausgeblendet, solange `capture.enabled` aus ist (vorher sichtbar, aber gesperrt).
- **Schritt 6b, Befund Datenvermischung (57.4, Blocker):** Im Kontext Work bekam der Prompt `identity.md` und die Sitzung aus dem Vault, und das Gespräch landete in `Sessions/HEUTE.md`. Das HUD sperrt die Eingabe in Work, aber Stimme, Telegram und Dashboard chatten dort weiter. Behoben in `memory_service.py`:
  - `set_session_context()` (aus `_ws_context_set`): in Work liegt die Sitzung unter `@arbeit/` nur im Arbeitsspeicher.
  - Im Prompt steht statt `identity.md` eine neutrale Rolle, Fakten nur die für Work markierten.
  - Kein automatisches Merken in Work, „merk dir …“ antwortet „Merken geht nur im Kontext Personal, nichts gespeichert.“
  - Test `test_the_work_context_gets_no_vault_content_and_writes_nothing_into_the_vault`.
  - Bekannte Grenze: `user_mentioned()` prüft in Work weiter alle Fakten. Das ist eine lokale Faustregel, nichts davon geht in den Prompt.
- **Annahmen:** Die Sichtabnahme im Sandkasten ist eine technische Prüfung (CDP, Bildschirmfotos nur im Scratchpad). Deine eigene Abnahme am echten Bildschirm ersetzt sie nicht. Das Arbeitsgespräch ist nach Neustart oder Kontextwechsel weg, das ist gewollt (ADR 0001.3).
- **Schritt 6c, Ansichten (53.4):** Befehlspalette „Ansicht: Normal / Fokus / Kompakt / Build / Monitoring“ (`navigation-v2.js` `setView`). Kein neues Layout, nur die vorhandenen Schalter:
  - Normal: volle linke Leiste, rechte Leiste sichtbar (ersetzt den Paletten-Eintrag „Stage“).
  - Fokus: linke Leiste kompakt, rechte Leiste aus, Cursor in die Eingabe.
  - Kompakt: linke Leiste kompakt, rechte Leiste sichtbar.
  - Build: Werkbank (ersetzt „Build“). Monitoring: Operations Center.
  - Es wechseln nur Klassen, darum bleiben Eingabe und Auswahl stehen. Electron 794 von 794.
  - Grenze: Fokus blendet die rechte Leiste nur in der Navigation nach Bereichen aus, in der bisherigen Leiste gibt es den Schalter nicht.
- **Schritt 6d, Sandkasten-Abnahme (56, technisch geprüft):** Sandkasten mit leerem Vault, CDP, 2 Themen (Nocturne, Titanium) × 6 Größen (1920×1080 mit 100/125/150 %, 1366×768, 1024×768, 1280×600) × 25 Einträge der Leiste. Bildschirmfotos nur im Scratchpad.
  - Ergebnis: 0 Skriptfehler im verbundenen Lauf (nach dem gewollten Backend-Abbruch nur der erwartete Verbindungsfehler), keine Querlaufleiste, kein Knopf außerhalb, keiner ohne Namen, keine „null“/„undefined“.
  - Übrig sind 60 Befunde, alle gewollt: PROTOTYP- und „geplant“-Hinweise (Operations Center, Systemzustand, Settings, Workspace, Connections). Bei den 12 in der Werkbank ist zusätzlich das Chatfeld ausgeblendet, auch das ist gewollt.
  - Tastatur: Strg+K öffnet mit Fokus, Pfeil wählt, Esc schließt und gibt den Fokus an die Eingabe zurück. Eingabetext bleibt nach Panel- und Größenwechsel stehen.
  - Ohne Backend: Banner „Trinity Backend startet noch…“ mit Neustart-Knopf, Eingabe sichtbar. Nach 60 s soll er auf „Trinity antwortet nicht“ wechseln. Das deckt `connection-state.test.js` ab, live gewartet wurden nur 6 s.
  - **Gefundener Fehler 1:** „Ansicht: Build“ öffnete „Normal“. Die Palette verlangt jedes Suchwort, und alle fünf Ansichten hatten dieselben Stichwörter (auch „builder“), Enter nahm die erste. Fix: Stichwörter je Ansicht (`VIEW_KEYWORDS`), Test, dass „Ansicht: X“ genau X trifft. Live nachgeprüft: Build öffnet die Werkbank.
  - **Gefundener Fehler 2:** Bei 1920×1080 mit 125 % (1536 px) lagen Strg+K und Uhr in der Werkbank bis zu 24 px außerhalb. Die Navigation nach Bereichen bringt ~260 px mehr in die Kopfzeile, die Stufen stammten aus der alten Leiste. Fix: mit `nav-v2` weichen Modell und Vault unter 1800 px, mit Entwicklermodus Kalibrieren unter 1850 px. Live gemessen von 960 bis 1920 px, Kern und Werkbank, mit und ohne Entwicklermodus: passt überall.
  - Electron 796 von 796. Backend seit dem letzten vollen Lauf unverändert. Dateiscan 0 Funde, Hashes unverändert.
- **Schritt 7, Funktions-Freeze Personal 1.0 (57.2):** Abschnitt 8 in `docs/architecture/produkt-abgleich-v6.md`.
  - Er enthält: den bestätigten Umfang (58.3), jede Funktion mit ihrem kanonischen Modul und Schalter, die begründeten Doppelungen, die Prototypen mit ihrem Auslieferungszustand, die Regeln für den RC-Lauf und das Ergebnis der technischen Abnahme (8.7).
  - Der Freeze legt nur den Umfang fest. Personal 1.0 ist damit **nicht** fertig, der Release-Candidate-Lauf (57.3) hat nicht begonnen.
  - Vor dem RC fehlen (8.6): deine Sichtabnahme am echten Bildschirm, ein Frischtest auf einem zweiten PC und zwei Wochen echte Nutzung. Außerdem Linie S (≥ 70 % S1, ≥ 8/10 Wirkung), eine getrennte Testinstallation für Setup, Update, Deinstallation und Wiederherstellung sowie die rechtliche Prüfung Junior.
- **Volle Suiten am Ende:** Backend 4.127 bestanden, 1 übersprungen. Electron 796 von 796. Dateiscan 0 Funde, Hashes von settings.json, interactions.json und Vault-Fakten unverändert, `ollama stop`.
- **Merge:** Dieser Stand geht per Fast-Forward von `feature/hud-nocturne-v6` nach `main` (deine Antwort vom 25.11.), ohne Force-Push.
- **Setup auf GitHub (25.11., deine Anweisung „ist auch die neue setupdatei auf githaub, wenn nicht mach das noch“):**
  - Auf GitHub lag nur die Beta vom 22.11. (Commit c2c068c). Neu gebaut mit `tools/make_setup.py --github` aus Commit a184b37, Bauzeit rund 8 Minuten.
  - Release `setup-2026-11-25` („Trinity Setup Beta 25.11.2026“), Ziel a184b37: `Trinity-Setup-2026-11-25.exe` (4.761.277 Bytes), `-1.bin` (1.995.238.400 Bytes) und `-2.bin` (442.958.200 Bytes).
  - Alle drei Dateien hochgeladen, Größe und sha256 stimmen mit den lokalen Dateien überein. `latest.json` liegt nicht im Release, weil das Repository privat ist.
  - Die einzelne Setup-Datei (2,44 GB) und die signierte `latest.json` liegen in `trinity-build/out`. Das Setup ist nicht installiert und nicht getestet worden, das bleibt Teil der getrennten Testinstallation (8.6).
- **Nächster Schritt:** Deine Sichtabnahme am echten Bildschirm (Normal, Fokus, Kompakt, Build, Monitoring; Kopfzeile bei 125 %). Danach Frischtest und zwei Wochen Nutzung als Beginn des RC-Laufs (57.3).

## Stand 2026-11-24, neunter Auftrag (Produktreife, Zieldatei 46–59)

- **Dein Auftrag:** „lies STATUS.md und TRINITY_Zieldatei.md und plane wie du umsetzt, bei unklarheiten nachfagen“.
- **Deine Freigaben (24.11.):**
  1. Zieldatei v6.1 mit den Abschnitten 46–59 freigegeben (Schritt 0, Commit dc9c1f6).
  2. Umfang: Schritte 1 bis 5 aus 59.2 am Stück. Abnahme (Schritt 6) und Freeze (Schritt 7) sind nicht beauftragt.
  3. Bereichsnamen auf Deutsch: Start, Assistent, Arbeitsbereich, Wissen, Agenten, Automationen, Builder, System. Panel-IDs und Beschriftungen bleiben.
  4. Junior: Geburtsdatum freiwillig, Altersgruppe daraus abgeleitet, verschlüsselte Profildatei, Schlüssel über `keystore.py`, kein neues Paket. **Keine** Übernahme des echten Werts aus deiner `config/settings.json`.
  5. Sicherheitskern, wörtlich: „du darfst noch am sicherheitskern arbeiten und das kannst du auch ändern, das ist eig später für das produkt“.
  6. Wallet: im HUD und Setup ausblenden bzw. als „zurückgestellt (nicht in 1.0)“ kennzeichnen. Code und Tests bleiben.
- **Annahmen:** Die neue Navigation läuft hinter `ui.navigation_v2`, Standard aus (Regel 9; seit 25.11. Standard an, siehe zehnter Auftrag). Branch bleibt `feature/hud-nocturne-v6`, kein Merge nach `main`.
- **Plan (59.2):**
  - Schritt 0: Freigabe der Zieldatei (erledigt).
  - Schritt 1: Abgleich Zieldatei 46–59 mit dem Repository.
  - Schritt 2: klickbarer IA-Prototyp hinter `ui.navigation_v2`.
  - Schritt 3: `tokens.css` und Komponentenklassen, Emoji durch Phosphor ersetzen.
  - Schritt 4: alle Panels den Bereichen zuordnen.
  - Schritt 5: fehlende P1-Funktionen, je ein Commit: Operations Center, Unified Search, Answer Provenance, Action Preview, System Health, Global Capture. Danach Junior-Profil verschlüsselt und Wallet ausblenden.
- **Schritt 1 erledigt:** `docs/architecture/produkt-abgleich-v6.md`.
  - Kernfunktionen aus 46 mit Vorher, wiederverwendbaren Teilen und Lücke.
  - Bereiche A–H aus 51.1.
  - Zuordnung aller Panels zu den acht Hauptbereichen.
  - Abnahmepunkte für Junior-Profil und Wallet.
  - Design-Lücken (Tokens, Raster, Komponenten, Emoji, Bewegung).
  - Alles Neue wird PROTOTYP (Zieldatei 12), weil keine Abnahme beauftragt ist.
- **Tests (Ausgangswert vor Schritt 2):** Backend 4089 grün, 1 übersprungen (6 min). Electron 712/712.
- **Schritt 2 erledigt (PROTOTYP):** neue linke Navigation nach den acht Bereichen, nur mit `ui.navigation_v2` (Standard aus, im Settings-Panel schaltbar, das HUD lädt dann neu).
  - `electron/renderer/navigation-v2.js`: benennt die vorhandenen acht Gruppen um und verschiebt die Knöpfe hinein. IDs, Handler, Pfeiltasten und Befehlspalette bleiben, es gibt keine zweite Navigation (53.5).
  - Zuordnung: Start (Meldungen, Inbox), Assistent (Gespräch), Arbeitsbereich (Ziele, Lernen), Wissen (Memory, Zeitleiste, Zusammenhänge, Schlaf), Agenten (Agenten, Skills, Traces, Operations Center), Automationen (Workflows), Builder (Workspace), System (Models bis Entdecken, System Health). Wallet ist in der neuen Navigation ausgeblendet.
  - Operations Center und System Health stehen als „geplant“ da, nicht klickbar (kommen in Schritt 5).
  - Topbar: Capture (geplant, nicht klickbar), Inbox mit Zähler, Kontext (rechte Leiste ein/aus, gemerkt in `localStorage`), Einstellungen, Suche · Strg+K. Unter 1366 px fallen Capture und Einstellungen weg.
  - Nebenbei behoben: `.rail-btn` setzte `display:flex` über das `hidden`-Attribut. Deshalb blieb der Workspace-Knopf bei ausgeschaltetem Builder sichtbar. Neue Regel `.rail-btn[hidden]{display:none;}`.
  - Zwei alte Tests (panels, keyboard-nav) zählen die neuen, versteckten Knöpfe nicht mit. `navigation-v2.test.js` prüft sie stattdessen.
  - Sichtprüfung im Sandkasten (CDP, Box-Settings mit `navigation_v2: true`, echte settings.json unberührt): acht Gruppen, Wallet weg, Palette mit den neuen Bereichsnamen, Kontext-Knopf klappt die rechte Leiste ein, Einstellungen öffnet das Panel, Gespräch fokussiert die Eingabe, keine Konsolenfehler.
  - Offen: „Operations Center“ wird in der breiten Leiste mit „geplant“ abgeschnitten (Tooltip zeigt den Namen).
- **Tests nach Schritt 2:** Backend 4090 grün, 1 übersprungen. Electron 729/729. Dateiscan 0 Funde. Hash der echten settings.json, interactions.json und Fakten unverändert.
- **Schritt 3 erledigt (PROTOTYP):** Tokens, Komponenten, Icons.
  - `electron/renderer/tokens.css`, geladen von allen vier Fenstern (HUD, Setup, Shell, Display): semantische Namen aus 55.3 als Aliase der Theme-Werte, Raster 4/8/12/16/24/32/40, Radius 4/8/14, Statusfarben Erfolg/Warnung/Fehler, „Bewegung reduzieren“ für jede CSS-Animation.
  - Die Aliase stehen auf `:root, #panel`, sonst ignorieren sie den Theme-Wechsel im HUD.
  - Statusfarben auf jeder Fläche jedes Presets mindestens 4,5:1 (Erfolg ≥ 6,6, Warnung ≥ 7,2, Fehler ≥ 5,1).
  - HUD-Komponenten ergänzt: `.sp-btn.ghost`, `.sp-badge.ok`, `.sp-badge.info`; `.sp-badge.warn` nutzt jetzt die Warnfarbe.
  - `electron/renderer/icons.js` (Phosphor regular als Inline-SVG). Ersetzt: 👍👎 an Antworten, 🎓 in Aufgabenleiste, Skills und Display, 📎 an Anhängen, 🎯 bei Zielen, 🧠 im Models-Panel. Die Textzeile der Aufgabenleiste (Display) hat jetzt kein Icon mehr.
  - Komponentenliste mit Varianten, Zuständen und Tastatur: `docs/product/komponenten.md`.
  - Annahme: Die Grundwerte (`--bg`, `--accent` …) bleiben je Seite stehen. Sie gelten bis zum ersten Skript, `appearance.js` bleibt die Quelle der Presets, Tests verankern sie.
  - Offen: Tabelle, Tabs, Toast als gemeinsame Komponente; `aria-live` je Panel-Statuszeile. Canvas-Animationen außer dem Core prüfen „Bewegung reduzieren“ nicht selbst.
- **Tests nach Schritt 3:** Backend 4090 grün, 1 übersprungen. Electron 740/740 (neu: `design-tokens.test.js`, 10 Tests). Dateiscan 0 Funde. Hash der echten Dateien unverändert.
- **Schritt 4 erledigt (PROTOTYP):** alle Panels den acht Bereichen zugeordnet, Tastatur und Fokus bleiben.
  - Die Zuordnung selbst stand schon mit Schritt 2 (`navigation-v2.js`, `AREAS`). Neu ist der Nachweis, dass Bedienung und Zuordnung übereinstimmen.
  - Hervorhebung (53.2): Die Überschrift des Bereichs, in dem das offene Panel oder die Werkbank liegt, wird hell (`#panel.nav-v2 .rail-group:has(+ .rail-nav .rail-btn[aria-pressed="true"])`). Grundlage ist `aria-pressed`, das `panels.js` und `app.js` (Werkbank) schon setzen. Kein neues Skript.
  - Neue Tests in `navigation-v2.test.js`: Pfeiltasten laufen die Bereiche in der Reihenfolge von `AREAS` ab und springen am Ende an den Anfang; die Befehlspalette führt jeden Eintrag unter seinem Bereich; Wallet und die geplanten Einträge (Operations Center, System Health) fehlen in beiden.
  - Sichtprüfung im Sandkasten (CDP, Box-Settings): Skills offen → nur „Agenten“ hell (`rgb(233,233,237)`), alle anderen Bereiche gedämpft (`rgb(138,142,163)`). Tokens lösen auf `#panel` auf (`--color-app-bg` #161826, `--color-warning` #D9B979, `--space-4` 16px, `--radius-md` 8px). Keine Konsolenfehler.
  - Annahme: Die Aktionen der Palette („Inbox zeigen“, „Eingabe fokussieren“ …) bleiben neben den Navigationseinträgen stehen. Sie sind die Ergebnisart „Aktion“ aus 53.5, keine doppelte Navigation.
  - Offen: die Ansichten „Fokus“ und „Monitoring“ aus 53.4. Monitoring braucht Operations Center und System Health aus Schritt 5.
- **Tests nach Schritt 4:** Backend 4090 grün, 1 übersprungen. Electron 743/743 (3 neue Tests). Dateiscan 0 Funde. Hash der echten Dateien unverändert.
- **Schritt 5a erledigt (PROTOTYP):** Operations Center (46.4, 56.3), nur mit `ui.navigation_v2`.
  - `backend/services/ops_center.py` ohne eigenen Zustand: bildet Aufgaben (TaskManager) und Workflows auf die sieben Zustände aus 46.4 ab. Ein Workflow ist eine Zeile, seine Aufgaben liefern Agenten, Modelle, Verbrauch und Knöpfe.
  - Zuordnung: Workflow `queued` → Wartend; `running`/`in_progress` → Aktiv; `review` → Freigabe erforderlich; `blocked`/`paused` → Blockiert; `failed` → Fehlgeschlagen; `cancelled`, `expired`, `rejected` (mit Grund) → Abgebrochen; `completed` → Abgeschlossen. Unbekannter Zustand → Blockiert mit Grund, nie Abgeschlossen. Ein Test liest die Zustände aus `task_manager.py` und `workflows.py` und schlägt fehl, wenn einer fehlt.
  - Getrennt nach Kontext (Personal/Work): Workflows nach ihrem Kontext, Aufgaben ohne Workflow nur in Personal.
  - `task_manager.py`: `history()` (aktive plus die letzten beendeten, nur im Speicher), `to_public` zeigt `models` getrennt von `agents` und `retry_of`. Eine manuelle Wiederholung ist ein eigener Lauf, der erste bleibt stehen. Automatische Wiederholungen zeigen „Versuch n von m“.
  - Neuer WS-Typ `ops_get` → `ops_info`. Knöpfe nutzen nur vorhandene Nachrichten (`task_pause`/`task_resume`/`task_cancel`/`task_retry`, `workflow_cancel`). Freigaben bleiben in der Inbox, das Panel verweist nur dorthin.
  - `electron/renderer/panel-ops.js`: Überblick mit Zählern, Abschnitte „In Arbeit“ und „Beendet“, Karte mit Zustand, Grund, Verantwortlich, Beteiligt, Modell, Start, Dauer, Kosten (Strich, wenn nicht gemessen), Details zum Aufklappen (Schritte, Verlauf, Ergebnis). Neu geholt wird nur bei einem Zustandswechsel.
  - `#nav2-ops-btn` ist jetzt ein echter Panel-Knopf (`data-panel="ops"`), „geplant“ ist weg. Damit ist auch das Abschneiden in der breiten Leiste erledigt. Hilfetext ergänzt. Zuordnungstabelle in `docs/architecture/produkt-abgleich-v6.md` an die Umsetzung angepasst.
  - Sichtprüfung im Sandkasten (CDP, Box-Settings): echte Aufgabe „Eigenen Aufbau einlesen“ erscheint als Aktiv; eingespielte Zeilen zeigen Badges (Aktiv/on, Freigabe erforderlich/warn, Fehlgeschlagen/err), die richtigen Knöpfe, „Versuch 2 von 3“, „Wiederholung“ und Kosten nur mit Messung. Aufgeklappte Details bleiben beim Neuzeichnen offen. Keine Konsolenfehler.
  - Offen: Die Liste ist nach einem Neustart leer (der TaskManager speichert nichts). Die Ansicht „Monitoring“ (53.4) fehlt noch.
- **Tests nach Schritt 5a:** Backend 4099 grün, 1 übersprungen (neu: `test_ops_center.py`, 9 Tests). Electron 753/753 (neu: `panel-ops.test.js`, 6 Tests; 2 Tests in `panels.test.js`). Dateiscan 0 Funde. Hash der echten Dateien unverändert.
- **Schritt 5b erledigt (PROTOTYP):** Unified Search in der Befehlspalette (46.3, 53.5), nur mit `ui.navigation_v2`, abschaltbar mit `unified_search.enabled`.
  - `backend/services/unified_search.py` ohne eigenen Index: fragt die vorhandenen Quellen ab (Fakten, Notizen und Gespräche, Dokumente, Entscheidungen, Ziele, Lernziele, Aufgaben). Jede Quelle meldet `ok`, `empty` oder `unavailable` mit Grund, höchstens 5 Treffer, dazu die Gesamtzahl. Treffer tragen Art (Objekt/Dokument), Herkunft, Datum, Status und ein Ziel-Panel.
  - Leckschutz: Fakten nur über `usable_facts` (nichts Geheimes, Abgelaufenes, „nicht verwenden“, kein anderer Kontext). Notizen laufen durch denselben Filter wie der Langzeit-Abruf. Eine Notiz, die einen ausgenommenen Fakt enthält, fällt ganz weg. Geheime Dokumente erscheinen nie. Alle Filter wirken vor der Zählung, auch die Zahl verrät nichts.
  - Kontext: Im Kontext Work sind Notizen und Gespräche „nicht verfügbar (nur im Kontext Personal)“, persönliche Fakten fehlen. Die Palette zeigt nur Antworten zum aktuellen Kontext und zur letzten Anfrage (`seq`). Ein Kontextwechsel leert die Treffer sofort.
  - `knowledge_center.search(by_meaning=False)`: Die Palette sucht nur nach Wortlaut. Suche nach Bedeutung bleibt im Panel Wissen (braucht das Einbettungsmodell).
  - Neuer WS-Typ `search_query` → `search_results` (echo `seq`, Felder begrenzt).
  - `command-palette.js`: Filter Art, Zeitraum, Quelle; Art-Abzeichen je Eintrag; Statuszeile „Kontext … · Keine Treffer in: … · Nicht verfügbar: … (Grund)“. Navigation und Aktion liefert die Palette selbst, Objekt und Dokument das Backend. Tab läuft im Kreis durch Suchfeld und Filter, Esc schließt auch aus einem Filter. Die Palette selbst sendet weiterhin nichts; `app.js` gibt `query` und `open` mit.
  - Treffer öffnen ihr Panel. Dokumente öffnen zusätzlich das Original wie „Original öffnen“ (Skripte werden nur im Explorer gezeigt).
  - Sichtprüfung im Sandkasten (CDP, Box-Settings): Filterzeile sichtbar, Platzhalter „Bereich, Aktion oder Inhalt suchen“. Die echte Antwort des Sandkasten-Backends auf „Trinity“ zeigt die Notiz „Trinity — Kern-Identität“. Eingespielte Treffer zeigen Abzeichen, Herkunft, Datum, Status und die getrennte Statuszeile. Eine veraltete Antwort wird verworfen. Art „Aktion“ fragt nicht nach. Enter auf einem Ziel öffnet das Panel Ziele. Keine Konsolenfehler.
  - Gefundener Fehler beim Bau: Ein Dokument-Treffer hätte nur das Original geöffnet, die Fehlermeldung von `knowledge_opened` wäre ohne offenes Panel Wissen verloren gegangen. Ziel jetzt `{panel: "memory", action: "knowledge_open"}`.
  - Offen: Zeitleiste, Projekte, Integrationen und Einstellungen sind keine Quellen. Keine Suche über beide Kontexte zugleich. Treffer öffnen nur ihr Panel, nicht den einzelnen Eintrag (`ref` wird mitgeliefert, aber noch nicht genutzt). Die Notizsuche liest den Vault bei jeder Anfrage (im Code als `shortcut:` vermerkt).
- **Tests nach Schritt 5b:** Backend 4103 grün, 1 übersprungen (neu: `test_unified_search.py`, 4 Tests, darunter der Leck-Test). Electron 763/763 (neu: `unified-search.test.js`, 10 Tests). Dateiscan 0 Funde. Hash der echten Dateien unverändert.
- **Schritt 5c erledigt (PROTOTYP):** Answer Provenance (46.5) mit Knopf „Grundlage“ unter Antworten, nur mit `ui.navigation_v2` und `ui.answer_provenance` (Standard aus).
  - `get_context` liefert `basis` mit Verweisen (Faktschlüssel aus `usable_facts`, Langzeit-Abruf, Sitzung, Nachrichtenzahl), nie Text. `backend/services/provenance.py` hält die letzten 50 Antworten nur im Speicher. Neuer WS-Typ `provenance_get` → `provenance_info`.
  - Auflösung beim Ansehen nach den Regeln von jetzt: geheim, anderer Kontext, anderer Lebensbereich und Gelöschtes zeigen keinen Text. Abgelaufenes trägt eine Warnung. Ohne Quelle steht „Antwort ohne belegte Quelle“. Dazu der Hinweis, dass eine Modellbegründung kein Beleg ist. Anhänge erscheinen mit Name, Weg und „nur passende Stellen“.
  - Daumen erscheinen nur noch mit `feedback` in der Antwort, weil die `turn_id` jetzt auch der Grundlage gehören kann.
  - Sichtprüfung im Sandkasten (CDP, Box-Settings): echte Rundreise zum Backend („keine Grundlage mehr gespeichert“). Die eingespielte Ansicht zeigt Fakt, versteckten Eintrag, Gespräch und die Kontextwarnung. Keine Konsolenfehler.
  - Offen: Recherche-Quellen (URLs) sind zurückgestellt. Wissenstreffer stehen nicht im Chat-Kontext, deshalb fehlen sie hier. Nach einem Neustart ist nichts mehr gespeichert. Sicherheitsrelevant: Der Chat ruft `get_context` ohne `context_id=self.context` auf. Fakten im Kontext entstehen also nicht kontextgetrennt; die Ansicht filtert erst beim Anzeigen.
  - Tests: gezielte Backend-Dateien 772 grün (neu: `test_provenance.py`, 6 Tests). Electron 767/767 (neu: `answer-basis.test.js`, 3 Tests; ein Pin in `block3.test.js` angepasst).
- **Schritt 5d erledigt (PROTOTYP):** Action Preview (46.6) für den Recherche-Workflow, nur mit `ui.action_preview` (Standard aus, ohne Flag startet alles wie bisher).
  - `backend/services/action_preview.py` baut die Vorschau: Ziel, Schritte in Reihenfolge (Unumkehrbares markiert), Dateien, Datenraum, Dienste mit Datenübertragung, Kosten, Unsicherheiten, Plan-Hash (sha256 über alle Felder). `workflows.preview_research` baut sie aus dem echten Plan (Kontext, Datenraum, freigegebene Anbieter).
  - Neuer WS-Typ `workflow_preview` → `workflow_preview_info`. Mit Flag startet `workflow_start` nur mit dem Hash der unveränderten Vorschau. Sonst kommt `workflow_error` plus die neue Vorschau (z. B. nach einem Kontextwechsel).
  - `action-preview.js` zeigt die Vorschau im Panel Workflows mit „Starten (dieser Plan)“ und „Abbrechen“, nur textContent.
  - Sichtprüfung im Sandkasten (CDP): Vorschau mit allen Abschnitten und 1 unumkehrbaren Schritt. Ein falscher Hash wird abgelehnt, die Vorschau bleibt. Kein echter Start, keine Konsolenfehler.
  - Offen: Schritte einzeln entfernen oder ändern geht nicht (nur Thema ändern → neue Vorschau). Kein Vergleich Ist gegen Plan nach der Ausführung. Selbstentwicklung (`code_confirm`, Telegram, Dashboard) ist nicht an Vorschau und Hash gebunden. Die Vorschau wird nicht gespeichert. Das Datum im Dateipfad ändert den Hash um Mitternacht.
  - Tests: gezielte Backend-Dateien 157 grün (neu: `test_action_preview.py`, 4 Tests). Electron 771/771 (neu: `action-preview.test.js`, 3 Tests).
- **Schritt 5e erledigt (PROTOTYP):** System Health (46.7) als Panel „Systemzustand“ im Bereich System (`#nav2-health-btn`, nur mit `ui.navigation_v2`).
  - `backend/services/health.py` prüft nur lesend: Ollama, eingerichtete Anbieter, Vault, Speicherplatz, Arbeitsspeicher, Aufgaben, Sicherung, Version. WS-Typ `health_get` → `health_info`.
  - Jeder Punkt hat Stufe (Kritisch, Warnung, Unbekannt, Information, In Ordnung), Zeitpunkt, Ursache, Betroffenes und nächsten Schritt. Nie geprüft oder zu alt (Anbieter 7 Tage, Update 2 Tage) gilt als Unbekannt, nie als in Ordnung. Sortiert nach Dringlichkeit, nie ein Key.
  - Sicherung gilt erst nach bestandener Prüfung der neuesten Kopie als in Ordnung; `backup_check` und `update_check` merken das Ergebnis im Speicher.
  - Offen: keine geführte Wiederherstellung; letzte Prüfungen nach Neustart weg; Hintergrunddienste nur über Aufgaben (kein Scheduler, Telegram, Wake-Word); keine Kompatibilitätsliste; kein automatisches Neuprüfen; Anbieter nur über den letzten Klick-Test.
  - Tests: gezielte Backend-Dateien 59 grün (neu: `test_health.py`, 4 Tests). Electron 778/778 (neu: `panel-health.test.js`, 3 Tests; Hilfe 22 → 23).
- **Schritt 5f erledigt (PROTOTYP):** Global Capture (46.2) hinter `capture.enabled` (Standard aus), Knopf `#tb-capture` und eigenes Kürzel `capture.shortcut` (Standard Strg+Umschalt+Alt+N).
  - `electron/capture.js` lehnt Super+J, das Builder-Kürzel, AltGr (Strg+Alt) und gängige Windows-/Programmkürzel ab. Ist das Kürzel belegt, meldet der Dialog das, Capture bleibt über den Knopf da.
  - Dialog `capture-view.js`: Text, Art (Notiz, Aufgabe, Merken, Frage; Vorschlag nach festen Regeln, frei änderbar), Kontext und Ziel stehen vor dem Speichern da.
  - `capture.py` + WS `capture_save` → `capture_saved`: Notiz/Aufgabe als Zeile in `Capture/JJJJ-MM-TT.md` im Datenraum des Kontexts; Merken nur in Personal als Fakt; „Frage“ kommt nur in die Chat-Eingabe. Nichts wird ausgeführt, kein Modell deutet den Text.
  - Ohne Backend oder ohne Bestätigung (8 s) heißt es „nicht gespeichert“, der Text bleibt stehen.
  - Offen: kein eigenes kompaktes Fenster, kein Modell-Vorschlag, kein Zwischenspeicher, keine Dateien/Links, „Aufgabe“ wird keine echte Aufgabe, Kürzel und Schalter erst nach Neustart, `Capture/` nicht in der Suche.
  - Tests: gezielte Backend-Dateien 98 grün (neu: `test_capture.py`, 2 Tests). Electron 789/789 (neu: `capture.test.js`, 9 Tests).
- **Schritt 5g erledigt (PROTOTYP):** Persönliches Profil (8.4, 58.1) als Karte im Panel Junior-Modus, freiwilliges Geburtsdatum, daraus die Altersgruppe.
  - `profile.py`: Fernet-verschlüsselt in `profile.enc` neben settings.json, Schlüssel `profile.key` nur im Schlüsselspeicher (`keystore.py`: eigenes, löschbares Geheimnis). Ansehen, ändern, exportieren, löschen über WS `profile_get/_set/_export/_delete`.
  - Selbstauskunft, nie „verifiziert“. Am Geburtstag zählt das neue Jahr, 29.02. in Nicht-Schaltjahren am 01.03. Unter 16 nur mit Eltern-PIN, unter 18 schaltet den Junior-Modus ein (nie aus). Mit PIN brauchen Ändern und Löschen sie.
  - Kein Modell, kein Agent, kein Log sieht das Datum (Log nur `profile_settings` mit Aktion). Keine Übernahme aus settings.json, `setup.age_group` bleibt Rückfall. Unlesbares Profil wird nie überschrieben.
  - Offen: Setup fragt kein Geburtsdatum; Profil-Altersgruppe schaltet nur Junior ein, `prompt_block` und Setup-Anzeige nutzen weiter `setup.age_group`; keine weiteren Felder; Export im Klartext; `keystore.purge` lässt `profile.key` stehen; rechtliche Prüfung.
  - Tests: gezielte Backend-Dateien 103 grün (neu: `test_profile.py`, 6 Tests). Electron 790/790 (`junior.test.js` +1).
- **Schritt 5h erledigt (PROTOTYP):** Wallet zurückgestellt (nicht in 1.0, Zieldatei 58). Rail-Knopf in jeder Navigation verborgen (`hidden`), Befehlspalette und Pfeiltasten überspringen ihn.
  - Setup: Schritt „wallet“ weder im Erststart noch unter „Einrichtung öffnen“ (`DEFERRED_STEPS` in `setup-logic.js`), als einzelner Schritt weiter aufrufbar. Hilfe und Ziele-Panel sagen „zurückgestellt (nicht in 1.0)“.
  - Display zeigt das Wallet wie bisher nur bei `wallet.enabled`. `wallet.enabled` bleibt aus, Zahlungen aus. Kein Code, kein Test gelöscht.
  - Offen: Wer das Wallet früher eingeschaltet hat, erreicht das Panel nicht mehr; ausschalten über `wallet.enabled` in settings.json.
  - Tests: Electron 790/790 (`setup-wizard`, `setup-permissions`, `wallet-ui` angepasst). 5h ändert kein Backend. Die volle Backend-Suite vor diesem Commit hat das System wegen Speichermangel abgebrochen; sie steht noch aus.
- **Merge nach `main` (2026-11-25, deine Anweisung „merge committe und mach herunterfahrbar bereit“):** Fast-Forward von `main` auf den Arbeitsbranch mit diesem STATUS-Nachtrag, ohne Checkout, ohne Force-Push. Der Arbeitsordner bleibt auf `feature/hud-nocturne-v6`.
  - Achtung: Die volle Backend-Suite nach 5c bis 5h ist noch nicht gelaufen (Speichermangel). Geprüft sind die betroffenen Backend-Testdateien und Electron 790/790.
- **Nächster Schritt:** volle Backend-Suite laufen lassen, wenn genug RAM frei ist; bricht etwas, eigener Fix-Commit. 59.2 Schritte 6 und 7 nur auf deine Anweisung.

## Stand 2026-11-22, Ausgabegerät der Stimme

- **Dein Befund:** „ich kann trinity nicht hören“.
- **Befund in den Logs der gelöschten Installation** (Papierkorb, nur gelesen): Die Antworten wurden vollständig abgespielt, ohne Fehler und ohne Stummschaltung. Trinity hat also gesprochen, nur wohl auf dem falschen Gerät.
- **Ursache (wahrscheinlich, nicht sicher bewiesen):** Die Stimme (Piper, kokoro) spielte über `sounddevice` mit `device=None`. PortAudio nimmt dann das Gerät, das **beim Start** Windows-Standard war, und merkt es sich. Wechselt das Standardgerät danach (Headset aus, Monitor-Lautsprecher an), spricht Trinity weiter auf das alte Gerät. Die kurzen Hinweise der Windows-Stimme und die Signaltöne folgen dagegen immer dem aktuellen Standardgerät.
- **Fix:**
  - Neue Einstellung `tts.output_device`, im Settings-Panel als „Ausgabegerät der Stimme“ mit Geräteliste.
  - Leer heißt „Windows-Standard“. Dann spielt die Stimme über den MME-Soundmapper, der dem aktuellen Standardgerät folgt, statt über `device=None`.
  - Ein abgestecktes oder unbekanntes Gerät fällt auf den Soundmapper zurück.
  - Die Einstellung wirkt sofort, ohne Neustart.
  - Knopf „Stimme testen“ spricht einen Testsatz und meldet, auf welchem Gerät. Ist die Stimme stummgeschaltet oder läuft Trinity im Text-Modus, sagt er das, statt still zu bleiben.
- **Gemessen** (leiser 440-Hz-Ton über `TTSService._play_interruptible`, Pegel am Windows-Standardgerät, Standard ist das G435-Headset):
  - Grundpegel 0.
  - „Windows-Standard“ (Soundmapper, Index 2): Spitze 0,08.
  - G435: Spitze 0,08.
  - Monitor C27F390: 0, der Ton geht also wirklich woanders hin.
- **Nicht getestet:** ein Wechsel des Windows-Standardgeräts im laufenden Betrieb. Dafür hätte ich deine Windows-Einstellung ändern müssen.
- **Grenzen:**
  - Die Windows-Stimme (Rückfall) und die Signaltöne spielen immer auf dem Windows-Standardgerät, die Einstellung gilt für sie nicht.
  - Ein neu angestecktes Gerät erscheint erst nach einem Neustart von Trinity in der Liste, weil PortAudio die Geräte nur beim Start liest.
  - Im Einrichtungs-Assistenten gibt es keine Auswahl, nur im Settings-Panel.
- **Tests:**
  - Backend 4089 grün, 1 übersprungen.
  - Electron 712/712.
  - Neu: Geräteliste und Zuordnung für Ausgabegeräte, Soundmapper als Standard, Gerät je Name nur einmal aufgelöst, Panel-Einstellung mit Liste und Prüfregel, Testknopf stumm und laut.
  - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und Faktendatei unverändert.
- **Annahme:** Ein gespeicherter Gerätename, der gerade fehlt, bleibt im Panel sichtbar gewählt, damit er nach dem Anstecken wieder greift.
- **Wirkt in der Installation erst mit einem neuen Setup.**
- **Nächster Schritt:** Prüfen, ob du Trinity mit dem neuen Stand hörst; danach entscheiden, ob ein neues Setup gebaut und hochgeladen wird.

## Stand 2026-11-22, Klicks und Mausrad im HUD

- **Dein Befund:** „die meisten buttons und scrollabschnitte und das meißte interaktive“ lassen sich nicht bedienen.
- **Ursache:** In `electron/renderer/index.html` lag `-webkit-app-region: drag` auf `html, body`. Unter Windows schluckt eine Drag-Region echte Mausklicks und das Mausrad überall, wo kein Kind `no-drag` setzt. Früher setzte eine breite `no-drag`-Regel das zurück. Seit dem Umbau am 09.11. fehlt sie für Seitenpanels, Chat-Verlauf, Kern und Arbeitsbereich. Synthetische Klicks über CDP umgehen Drag-Regionen, deshalb fiel das in den UI-Prüfungen nicht auf.
- **Fix:** Die Drag-Region sitzt nur noch an der `.top-bar`, ihre Knöpfe bleiben `no-drag`. Das Fenster lässt sich weiter an der Titelleiste ziehen.
- **Gemessen mit echter Windows-Maus** (`SetCursorPos`/`mouse_event`, der Renderer zählt per CDP, was ankommt; geklickt wird nur, wenn das HUD-Fenster unter dem Punkt liegt):
  - Vorher: 0 Klicks und 0 Mausrad-Ereignisse auf Seitenpanel (Inhalt, Titel, Schließen), Chat (Knopf, Verlauf, Kopf), Kern und Arbeitsbereich-Leiste.
  - Nachher: 14 von 14 Zielen bekommen Klick und Mausrad.
  - Kein Element über der Titelleiste schluckt Klicks (Start, Panel offen, Befehlspalette, Chat). Ziehen an der Titelleiste verschiebt das Fenster (30/20 px getestet, danach zurück).
- **Test:** `hud-layout.test.js` prüft, dass `drag` in `index.html` nur an `.top-bar` und in `setup.html` nur am Kopf steht. Gegen die alte `index.html` schlägt er fehl.
- **Tests:** Electron 711/711. Backend-Tests rund um `index.html` 181 grün. Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und Faktendatei unverändert.
- **Wirkt in der Installation erst mit einem neuen Setup.**
- **Nächster Schritt:** Sprachausgabe: Ausgabegerät wählbar und hörbar testbar machen.

## Stand 2026-11-22, Setup 22.11. als GitHub-Release

- **Auftrag:** „update jetzt die setup datei, auch auf github“. Von der Zieldatei ist alles umgesetzt, was ich bauen kann. Offen bleibt nur, was du oder echte Nutzung schließen: PE-1 Lizenz, Update-Hosting, Linie S (zwei Wochen echte Nutzung), Gmail und Hand-Tracking (beide nicht Teil von 1.0).
- **Build:** `tools/make_setup.py --github` nach `C:\Users\Frederik\trinity-build\out`, Commit c2c068c, Version „Beta 22.11.2026 (c2c068c)“, `Trinity-Setup-2026-11-22.exe` 2,44 GB (SHA-256 `2d1076ed054d5726…`). Die signierte `latest.json` hat 20 Änderungsnotizen; `previous.json` nennt 17.11. (0233fbb), die Rückkehr zur Vorversion geht also.
- **Programmstand:** gleich dem real geprüften Probe-Build 1db15f3 (Befund A und B, Abschnitt unten), seither hat sich nur STATUS.md geändert.
- **GitHub-Release `setup-2026-11-22`:** https://github.com/fbfreddimatthaeus-star/trinity/releases/tag/setup-2026-11-22, Ziel c2c068c, Text im Format von 17.11. mit den Neuerungen seither (Trinity Personal als Prototyp gekennzeichnet). Drei Dateien, Größe und SHA-256 auf GitHub gleich den lokalen:
  - `Trinity-Setup-2026-11-22.exe` 4.757.989 Byte (`4cf53f7c315d99c0…`)
  - `Trinity-Setup-2026-11-22-1.bin` 1.995.241.984 Byte (`7b17c4f844f73135…`)
  - `Trinity-Setup-2026-11-22-2.bin` 442.890.117 Byte (`0419ad5fcf0fcf40…`)
  - `latest.json` liegt nicht im Release (Repo privat, der Updater lädt eine einzelne Datei).
- **Befund:** Der erste Upload und die erste Backend-Suite wurden bei knappem Arbeitsspeicher beendet (Claude Code beendet dann Hintergrundprozesse). Auf deine Freigabe nacheinander neu: Der Upload hat den halben Teil ersetzt, die Suite lief im Vordergrund.
- **Tests:** Backend 4084 grün, 1 übersprungen; Electron 709/709; Dateiscan 0 Funde; Hashes von settings.json, interactions.json und Faktendatei unverändert.
- **Nicht geprüft:** eine Installation aus den drei GitHub-Teilen. ISCC baut die Teile aus derselben Skriptdatei und bricht bei Fehlern ab; die Prüfsummen stimmen.
- **Nächster Schritt:** Auf deine Anweisung. Merge nach `main` nur, wenn du ihn ausdrücklich willst. Sonst: Trinity im Alltag nutzen (Linie S braucht zwei Wochen) und Befunde melden.

## Stand 2026-11-22, Befund A und B, Oberfläche

- **Dein Auftrag:** „Behebe die fehler und schaue die oberfläche im laufenden programm an. Wenn du kannst zeig mir screenshots vom laufenden Programm“. Damit sind Setup und Updater für Befund A und B freigegeben.
- **Befund A, alte Programmdateien bleiben nach Update oder Rückkehr liegen:**
  - `tools/make_setup.py` schreibt beim Bauen die Liste aller Programmdateien nach `tools/setup/program_files.txt`.
  - Neu `backend/services/setup_prune.py`: Das Setup ruft es als ersten `[Run]`-Eintrag auf, also erst nachdem alle Dateien kopiert sind. Bricht das Setup vorher ab, bleibt die alte Version vollständig stehen.
  - Kein `[InstallDelete]`. Inno löscht dort vor dem Kopieren und kann bei Abbruch nichts zurückholen.
  - Gelöscht wird nur unter `backend`, `tools`, `electron/renderer`, `electron/test` und `electron/*.js`, was nicht in der Liste steht. Nie `memory`, `config`, `logs`, `extensions`, `.git`, `python`, eigene Stimm-Dateien oder `node_modules`.
  - Ohne Liste (Entwickler-Ordner, alte Builds) oder mit kaputter Liste löscht es nichts.
  - Nachtrag: Ordner `results/` bleiben ebenfalls stehen. Das Trainingslager im Programm legt seine Berichte unter `tools/beta_scenarios/challenge/results/<lauf>/` ab. Ohne Ausnahme hätte das nächste Update sie gelöscht. Die Belege selbst liegen in `logs/challenges.json` und waren nie betroffen.
- **Befund B, falsche Meldung nach erfolgreichem Update:**
  - Builds vor dem 21.11. schreiben keine Update-Marke. Eine alte Marke blieb deshalb liegen und meldete beim nächsten Start ein fehlgeschlagenes Update.
  - `updater.settle_pending` verwirft die Marke jetzt, wenn danach ein Setup vollständig durchlief. Den Beleg liefert `unins*.dat`, das Inno am Ende jedes erfolgreichen Setups neu schreibt.
  - Ein abgebrochenes Setup ändert `unins*.dat` nicht, dann bleibt die echte Meldung.
- **Tests:** Volle Backend-Suite 4084 passed, 1 skipped. Neu sind `test_setup_prunes_old_program_files_only_after_copying_and_never_user_data` und `test_a_stale_marker_from_a_build_without_markers_is_dropped`. Electron 709/709. Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert.
- **Grenzen:** Beides wirkt erst, wenn ein neuer Build installiert ist. Eine Rückkehr auf die Builds vom 17.11. oder 21.11. lässt weiter Dateien liegen, weil diese Builds noch keine Liste haben.
- **Echte Probe mit neuem Setup (Build 1db15f3, Ordner `C:\tmp\trinity-update-probe\app`, nie `C:\Trinity`):**
  - Ablauf: Setup 17.11. still installiert, Probe-Einstellungen eingespielt, 4 alte Programmdateien und 6 Nutzerdateien gepflanzt (darunter ein Bericht unter `challenge/results`), veraltete Update-Marke auf 21.11. gesetzt. Danach Setup 22.11. still darüber.
  - A: Alle 4 alten Programmdateien weg, alle 6 Nutzerdateien da, `settings.json` unverändert. Danach 0 Programmdateien außerhalb der Liste (530 Einträge). Alle 531 kopierten Programmdateien stehen in der Liste und existieren noch. `setup_prune` lief laut Inno-Log mit Exit 0.
  - Inno schreibt `unins000.dat` 0,1 s nach der letzten kopierten Datei, also wirklich am Ende des Kopierens. Damit erkennt B ein abgebrochenes Setup.
  - B: Start des Backends meldet „Update-Marke veraltet (danach lief ein Setup durch), verworfen.“ und keine falsche Warnung. Gegenprobe mit frischer Marke nach dem Setup: Die echte Warnung `update_failed` („wurde nicht abgeschlossen“) kommt.
  - Aufgeräumt: still deinstalliert, Probe-Ordner entfernt. Uninstall-Schlüssel, Startmenü- und Desktop-Verknüpfung und Nutzer-PATH sind gleich der Sicherung von vorher.
  - Befund am Rande: `C:\Trinity` gibt es auf diesem PC nicht, schon vor der ersten Probe am 21.11. nicht. Uninstall-Eintrag (Beta 14.11.2026) und beide Verknüpfungen zeigen ins Leere. Ich habe daran nichts geändert. Neu installieren oder den Eintrag über „Apps“ entfernen ist deine Entscheidung.
- **Oberfläche im laufenden Programm (Sandkasten `C:/tmp/trinity-box-ui`, qwen2.5:7b, leerer Vault, alle Panels und der Chat per CDP fotografiert, 0 Konsolenfehler):**
  - F1 Rail: Beim aktiven Eintrag lag der Punkt über langen Namen („Zusammenhänge“). Der aktive Knopf hat jetzt rechts Platz für den Punkt.
  - F2 Zusammenhänge: Kopf und leere Liste standen ungerahmt im Panel. Beide stehen jetzt in Karten wie in den anderen Panels (Test in `graph.test.js`).
  - F3/F4 Eingabefelder: Neben Knöpfen schrumpften Suchfelder auf rund 30 px. Sie brechen jetzt lieber in die nächste Zeile um. Gemessen: Ereignis in der Zeitleiste 212 px, Suche im Memory-Panel 349 px.
  - F5 Junior: Lange Beschriftungen („Bilder erzeugen …“) rutschten unter ihr Kästchen. Eine CSS-Regel hält die Beschriftung neben dem Kästchen, gemessen in Junior, Datenschutz und Zeitleiste.
  - F6 Models: „Status je Dienst“ wurde nach einigen Sekunden leer („Kein Dienststatus vom Backend.“). Ursache: Die Ampel fürs Display (`_service_status_loop`, alle 25 s) sendet denselben Typ `service_status` ohne Dienstliste. Das Panel übernimmt jetzt nur Nachrichten mit Liste (Test in `panels.test.js`). Nach 30 s stehen weiter 12 Karten.
  - Nicht geändert: Das Datenschutz-Panel zeigt im Sandkasten die Pfade des Projektordners, weil der Sandkasten `PROJECT_ROOT` nicht umbiegt. In einer normalen Installation stimmen die Pfade.
  - Tests: Electron 709/709. Dateiscan 0 Funde. Hashes unverändert.
  - Weitere Schreiber unter den Programmordnern gesucht: Im Entwicklerordner liegt nach Wochen Betrieb außer `__pycache__` und `results/` nichts Unversioniertes unter `backend`, `tools`, `electron/renderer` und `electron/test`. Die Vorprüfungen des Trainingslagers schreiben nach `.selfdev/`, außerhalb.
- **Nächster Schritt:** Auftrag erledigt. Der Setup in `C:\Users\Frederik\trinity-build\out-probe` ist nur ein Probe-Build: Sein `latest.json` kennt keine Vorversion (`previous_build: null`), damit gäbe es keine Rückkehr. Für ein Release neu nach `C:\Users\Frederik\trinity-build\out` bauen, dort zeigt `latest.json` auf 17.11. und wird zur Vorversion. Bauen fürs Release, Hochladen und Merge nach `main` nur auf deine Anweisung.

## Stand 2026-11-21, achter Auftrag (Trinity Personal, Zieldatei 35–45)

- **Dein Auftrag:** „lies die zieldatei, STATUS.md und plane wie du die restlichen punkte umsetzt, stelle bei unklarheiten fragen“, danach „weiter“.
- **Deine Freigaben (Fragen zu Beginn):**
  - Umfang: alle Abschnitte 35–45. Den Kopf der Zieldatei darf ich auf „freigegeben“ ändern.
  - Ich committe deine Zieldatei-Ergänzung (Schritt 0).
  - `policy_engine.py` darf für persönliche Lebensbereiche (37) geändert werden. `data_gate.py`, Freigabe-Ablauf, Updater und `identity.md` bleiben gesperrt.
  - Die echten Fakten bekommen Metadaten, vorher wird gesichert.
  - Kein Merge nach `main`.
- **Abgleich:** `docs/architecture/personal-ki-abgleich.md` (Stand je Abschnitt, Lücken, Annahmen). Alles Neue ist PROTOTYP, bis 33.5 und die Prüfungen aus 45 erfüllt sind (45.7).
- **Plan:**
  - Schritt 0: Zieldatei 35–45 committet (fb7a325).
  - Schritt 1: Abgleich-Dokument und dieser Abschnitt.
  - Schritt 2: echter Lauf von Update und Rückkehr mit Test-Setup (nicht `C:\Trinity`).
  - Schritt 3: Memory-Metadaten, Löschen bis in den Vektor-Index, Abruf nach Kontext und Datenklasse, Migration der echten Fakten (36).
  - Schritt 4: Hinweis-Steuerung mit Grund, Ablauf, Rückmeldung, Ruhezeiten, Tagesgrenze, Bündelung (38).
  - Schritt 5: Datenübersicht mit abgeleiteten Indizes, Übertragungen und Freigaben (44).
  - Schritt 6: persönliche Lebensbereiche und Transfer mit Freigabe (37).
  - Schritt 7: Entscheidungs-Akte (42).
  - Schritt 8: Ziele mit Projekt/Routine, Annahmen, Risiken, Blockern, Archiv (39).
  - Schritt 9: Wissenszentrale mit Import und Dokument-Index (40).
  - Schritt 10: Lernen für dich (41).
  - Schritt 11: Zeitleiste und Szenarien (43).
  - Schritt 12: Wissensgraph aus Quellen (36.3).
- **Schritt 1, Abgleich (35–45), Dokumentation:**
  - Neu: `docs/architecture/personal-ki-abgleich.md`. Kein Code.
  - Befund: 36, 38, 39, 44 als PROTOTYP mit Lücken, 37 nur privat/beruflich, 40–43 und der Wissensgraph fehlen.
- **Schritt 3, Fakten mit Metadaten, Verlauf und Löschen bis in den Suchindex (36.4–36.6), PROTOTYP:**
  - Reihenfolge getauscht: Schritt 3 vor Schritt 2, weil Schritt 2 Installer, Registry und Verknüpfungen anfasst und Schritt 3 schon halb gebaut war.
  - Jeder Fakt hat in `Fakten/trinity-herkunft.json` (nur Hashes und Felder, nie Text) eine feste ID, Herkunft, Zeiten, Status FAKT/EINSCHÄTZUNG/SPEKULATION, Bestätigung, Kontext, Datenklasse, Gültigkeit und Nutzung.
  - Was Trinity selbst ableitet, bleibt EINSCHÄTZUNG, bis du es bestätigst. Was du sagst oder änderst, ist FAKT.
  - Ändern ist nachvollziehbar und umkehrbar: alte Fassung in `Fakten/trinity-verlauf.md`, „Zurück“ im Panel Gedächtnis.
  - Löschen entfernt Eintrag und Verlauf. Der Hash kommt nach `Fakten/trinity-ausgeschlossen.json`. Trinity leitet den Fakt nicht still neu ab, nur dein „merk dir“ hebt das auf.
  - Abschnitte im Suchindex, die den gelöschten Fakt enthalten, fallen heraus. Session-Dateien bleiben unverändert und werden als Kopien genannt.
  - Abruf nach Kontext und Datenklasse: geheim nie, vertraulich nur in der lokalen Antwort (mit `data_gate.conversation_memory` erzwingt Trinity dann lokal), abgelaufene und abgeschaltete Fakten nie.
  - Panel Gedächtnis: Bestätigen, Details (Status, Datenklasse, gültig bis, Nutzung), Verlauf.
  - Migration der echten Fakten mit `tools/migrate_fact_meta.py`: Sicherung in `memory/sleep_backups/fakten-migration-…` (nicht in Git), 11 Einträge neu, alle „Herkunft unbekannt, EINSCHÄTZUNG, unbestätigt“, keine erfundenen Zeiten. Ein zweiter Lauf ergänzt nichts.
  - Gefundener Fehler: zwei Läufe in derselben Sekunde wollten denselben Sicherungsordner. Behoben (Mikrosekunden im Namen), Test ergänzt.
  - Tests: `test_fact_meta.py` (10), Backend 3832 passed, 1 skipped; Electron 675/675; Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert.
  - Annahme: Fakten ohne Eintrag gelten als „persönlich, Kontext personal“. Im Kontext „work“ erscheinen sie nicht.
  - Offen: Kopien in Session-Dateien und Schlaf-Sicherungen löscht Trinity nicht selbst. Sie werden nur genannt.
- **Security-Fix zu Schritt 3 (Review 2026-11-21):** Der Langzeit-Abruf aus früheren Sitzungen umging die Prüfung nach Datenklasse, Nutzung, Kontext und Gültigkeit. Ein geheimer Fakt, der in einem alten Wortwechsel stand, kam so doch in den Kontext.
  - Jetzt gilt für jeden Treffer dieselbe Regel wie für die Fakten (`_fact_verdict`). Der Abgleich ist derselbe wie beim Löschen (`memory_recall.fact_in_text`).
  - Ein Treffer mit ausgenommenem Fakt fällt weg. Ein Treffer mit vertraulichem Fakt kommt nur mit Freigabe und macht die Antwort vertraulich, also lokal.
  - Test `test_long_term_recall_follows_the_same_fact_rules`, ohne den Fix rot. 831 Tests in den 19 betroffenen Dateien grün; Electron 675/675; Dateiscan 0 Funde; Hashes unverändert. Den vollen Lauf habe ich wegen knappem Arbeitsspeicher (3,4 GB frei) nicht wiederholt.
- **Schritt 2, Update und Rückkehr mit echtem Setup in einem Testordner (27.5, 27.6), real geprüft:**
  - Aufbau:
    - Installiert wurde still nach `C:\tmp\trinity-update-probe\app`, ohne Desktop-Verknüpfung und ohne PATH. `C:\Trinity` und `/DELETEDATA` wurden nicht angefasst.
    - Verwendet wurden das Setup 17.11 aus `trinity-build/out` und ein neu gebautes, signiertes Setup 21.11 (ece480a).
    - Ein lokaler Server lieferte die signierten `latest.json` und `previous.json` über `127.0.0.1:8123`.
    - Das Backend der Probe lief mit eigenen Einstellungen (Port 8775, Token an, eigener Vault, Ton und Mikrofon aus, keine Schlüssel).
    - Gesteuert wurde über WS wie die Oberfläche (`update_check`, `update_install`, `target: previous`). `updater.launch` schrieb in der Probe nur den Pfad der geprüften Datei, das Setup habe ich danach selbst still gestartet.
    - Vorher gesichert und danach zurückgespielt: Uninstall-Eintrag, Startmenü- und Desktop-Verknüpfung, Benutzer-PATH als Rohwert (REG_EXPAND_SZ).
  - Ergebnis, alle Setups mit Exit 0:

    | Lauf | Dauer Setup | Ergebnis |
    |---|---|---|
    | Neu 17.11 | 182 s | startet, Desktop und PATH unverändert |
    | Update 17.11 → 21.11 | 187 s | Prüfsumme OK; Einstellungen, Merkdatei und Vault-Notiz erhalten |
    | Rückkehr 21.11 → 17.11 | 169 s | vorher Backup „vor-update“ (9 Dateien), Marker geschrieben, Daten erhalten, 17.11 startet ohne Traceback |
    | Update 17.11 → 21.11 | 176 s | VERSION 21.11, Daten erhalten |
    | Deinstallation ohne /DELETEDATA | 8 s | Programm weg, `config`, `logs`, `memory` und Backup bleiben (gewollt) |

  - Gefundene Fehler, nur dokumentiert, nicht behoben. Updater und Setup sind in diesem Auftrag gesperrt, und jede Korrektur braucht einen neuen Build.
    - **A (niedrig): Dateien bleiben nach der Rückkehr liegen.**
      - Nach 21.11 → 17.11 liegen 34 Dateien weiter im Programmordner, die es nur in 21.11 gibt, zum Beispiel `backend/services/agent_registry.py`, `backup.py`, `policy_engine.py` und `model_catalog.json`.
      - 17.11 importiert sie nicht. Die Dateiliste des Builders und die Code-Scanner der Selbstentwicklung sehen sie aber.
      - Ursache: `[InstallDelete]` fehlt.
      - Vorschlag: `[InstallDelete]` für `{app}\backend`, `{app}\electron` und `{app}\tools`, dieselben Ordner, die der Uninstaller löscht. Das wirkt erst, wenn beide Fassungen es haben.
    - **B (mittel): falsche Meldung nach erfolgreichem Update.**
      - Nach Rückkehr und erneutem Update steht in den Hinweisen: „Das letzte Update auf Trinity Beta 17.11.2026 (0233fbb) wurde nicht abgeschlossen. Installiert ist weiter Trinity Beta 21.11.2026 (ece480a)…“
      - Das Update war erfolgreich. Es wird nichts zurückgespielt, nur die Meldung ist falsch.
      - Ursache: 17.11 kennt `settle_pending` noch nicht. Der Marker der Rückkehr bleibt deshalb liegen, und 21.11 wertet ihn beim nächsten Start aus.
      - Vorschlag: `settle_pending` verwirft einen Marker, wenn `VERSION` jünger ist als der Zeitpunkt im Marker. Oder `mark_pending` schreibt den Marker nicht, wenn das Ziel älter ist und den Marker nicht kennt.
  - Beobachtet: `C:\Trinity` gibt es auf diesem Rechner nicht mehr. Uninstall-Eintrag und Verknüpfungen zeigen trotzdem dorthin. Ich habe diesen Zustand genau so wiederhergestellt: InstallLocation `C:\Trinity\`, beide Verknüpfungen hash-gleich, PATH gleich.
  - Für Tester: Eine zweite Installation in einen anderen Ordner übernimmt den Uninstall-Eintrag (gleiche AppId). Vorher sichern, wie hier geschehen.
  - Aufgeräumt: Probe-Programm, Probe-Vault, heruntergeladene Setups und Server-Ordner sind gelöscht, auch das Setup 21.11 der Probe. Protokolle und Probe-Skripte liegen noch in `C:\tmp\trinity-update-probe` und können gelöscht werden.
  - Tests: kein Code geändert. Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert. Schlüsselspeicher nicht angefasst.
- **Schritt 4, Hinweis-Steuerung (38), PROTOTYP:**
  - Jeder proaktive Hinweis landet jetzt in den Meldungen (Kategorie „Proaktive Hinweise“, Code `hint-<art>`). Dort stehen Auslöser, Grundlage und Ablaufzeit. Abgelaufene Hinweise sind markiert. Die Markierung wird beim Lesen berechnet und nicht gespeichert.
  - Bündelung: Gleicher Code und gleicher Text innerhalb von 24 Stunden ergeben einen Eintrag mit Zähler (×N). Rückmeldung und Erstzeitpunkt bleiben dabei erhalten.
  - Rückmeldung je Hinweis: „hilfreich“, „unnötig“ oder „falsch“ (WS `notice_feedback`). Sie ist nur ein Signal. Im Protokoll stehen Code und Wert, nie Text. Das Verhalten ändert sich dadurch nicht automatisch.
  - Steuerung im Meldungen-Panel (WS `proactive_set`, geprüft und sofort wirksam): Hinweise an/aus, Pause 1/8/24 Stunden, sprechen oder nur anzeigen, Ruhezeit, Höchstzahl pro Tag, Themen stummschalten (`proactive.muted`).
  - Torprüfung vor `maybe_get_message`: Schlafzustand, Pause, Ruhezeit und Tageslimit schieben auf. Der Auslöser wird dabei nicht verbraucht, der Hinweis kommt später. Standby und `speak: false` zeigen nur Text an. Die Budget-Warnung zählt nicht zum Tageslimit. Ein stummgeschaltetes Thema wird übersprungen, nicht verbraucht.
  - Hinweise gehen nie an Telegram (`_forward_notice` schließt „hinweis“ aus).
  - Regel 8: In `notices.json` stehen für Fakt, Ziel und Vorschlag nur feste Sätze. Ein gelöschter Fakt bleibt dort nicht liegen.
  - Annahmen:
    - Standard der Ruhezeit im Code ist leer. Bestehende Installationen bleiben unverändert, und die Tests sind deterministisch.
    - `settings.example.json` schlägt `22:00-07:00` und höchstens 8 pro Tag vor.
    - Der Tageszähler liegt im Speicher und beginnt nach einem Neustart bei 0 (shortcut).
  - Nicht gebaut:
    - Steuerung je Datenquelle.
    - Neue Auslöser: Frist (kommt in Schritt 8), Stillstand und neue Quelle.
    - Automatische Wirkung der Rückmeldung.
  - Tests:
    - `backend/tests/test_hints_38.py` (18 Tests) und die betroffenen Suiten (286) sind grün.
    - Electron 677/677, die Panel-Prüfung ist nur ein Quelltext-Test. Kein CDP-Lauf (RAM).
    - Volle Backend-Suite 3852 bestanden, 1 übersprungen.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert.
- **Schritt 5, Datenübersicht (44), PROTOTYP:**
  - Neu `backend/services/data_overview.py`, nur lesend. Das Privacy-Panel zeigt drei neue Abschnitte:
    - „Datenarten und Speicherorte“ (44.2): freigegebene Ordner (nur Anzahl, Originale bleiben dort), Vault, beide Suchindizes (als abgeleitet markiert), Schlaf-Sicherungen, Versionen, Papierkorb, Einstellungen, Erweiterungen. Je Ort stehen Anzahl Dateien, Größe und letzte Änderung. Ab 20 000 Dateien bricht das Zählen ab. Zugangsdaten erscheinen nur als Anzahl, mit dem Hinweis, wie viele noch im Klartext in `settings.json` stehen.
    - „Übertragungen nach außen“ (44.3): die `outbound_request`-Einträge der Datenschleuse aus 30 Tagen, je Anbieter gesendet/blockiert, dazu die letzten 10 einzeln. Ins Panel gehen nur feste Felder (Anbieter, Modell, Aufgabe, Regel, Entscheidung, Zeichenzahl, Anzahl Bereinigungen). Nie `preview` und nie `payload_sha256`.
    - „Aktive Freigaben“ (44.3): Ordner, Erweiterungen, Geräte, Agenten mit Gedächtnis-Bereichen und Entwicklermodus, je mit Datum, soweit bekannt. Ordner-Freigaben werden ab jetzt mit einem Hash des Pfads protokolliert (`file_access`, Feld `granted`). Ältere stehen als „Datum nicht protokolliert (vor 21.11.2026)“.
  - Backup (44.4):
    - Der Suchindex des Gedächtnisses (`vault/rag_index/`) gilt als abgeleitet. Er wird standardmäßig nicht gesichert und steht mit Grund unter `skipped`. Das Häkchen „Abgeleitete Daten mitsichern“ nimmt ihn mit. Die Dateien tragen dann `derived: true`. Das Format bleibt Version 1.
    - Beim Wiederherstellen kommen abgeleitete Daten nie zurück, auch nicht aus älteren Backups ohne Markierung. Der Pfad entscheidet. So bringt kein alter Index gelöschte Fakten zurück.
    - Danach prüft `check_after` jede zurückgespielte Datei gegen die Prüfsumme im Manifest.
  - Migration (44.5):
    - Neuer Knopf „Vor Migration prüfen“ (WS `backup_plan`, ändert nichts). Er zeigt:
      - je Bereich die Anzahl Dateien und ob der Bereich zurückkommt
      - was nie mitkommt
      - wie viele Einstellungen zurückkommen oder bleiben
      - Einstellungen mit absolutem Pfad, nur der Name, nie der Wert. Ob der Pfad hier existiert, wird geprüft. Netzpfade werden nicht angefasst.
      - Ollama, die Modelle aus dem Backup und den Gedächtnis-Ordner
    - Neuer Knopf „Funktion prüfen“ nach dem Neustart, derselbe Test wie am Ende des Setups. `docs/product/backup-format.md` ist ergänzt.
  - Grenzen und Annahmen:
    - Agenten sind nach `created_at` datiert, nicht nach Aktivierung.
    - Ein eigener `rag.index_path` innerhalb des Vaults fällt nicht unter den Präfix `vault/rag_index/`.
    - Der Gedächtnis-Index entsteht nach dem Wiederherstellen über `refresh_soon` neu, der Code-Index beim nächsten Start.
    - „Funktion prüfen“ kann das lokale Modell laden.
    - Kein CDP-Lauf (RAM). Die Panel-Prüfung ist ein Quelltext-Test.
  - Tests:
    - `backend/tests/test_data_overview_44.py` (15 Tests), mit `test_backup` und `test_main_panels` 89 grün.
    - Electron 678/678.
    - Volle Backend-Suite 3867 bestanden, 1 übersprungen; Electron 678 grün.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert.
- **Schritt 6, persönliche Lebensbereiche (37), PROTOTYP:**
  - Neu `backend/services/personal_areas.py`. Du legst Bereiche selbst an, etwa Familie, Gesundheit oder Finanzen. Sie stehen in `contexts.personal_areas` in `settings.json`, höchstens 12, Namen bis 40 Zeichen.
  - Ohne Bereiche bleibt alles wie bisher. Sitzung, Fakten und Abruf sind dann unverändert, ein Test prüft das.
  - Bereiche gibt es nur in Personal. Work bleibt, wie es war. Ein Wechsel nach Work setzt den Bereich auf „Allgemein“ zurück.
  - Ein Bereich ist nur eine Bezeichnung. Er gibt keine Rechte und schickt nichts nach außen.
  - `policy_engine.py` ist unverändert, obwohl du es freigegeben hattest. Ein Test belegt: `CONTEXTS` bleibt in `policy_engine` und `workflows` gleich `("personal", "work")`, und ein Bereichsname als Kontext wird abgelehnt.
  - Je Bereich gibt es eine eigene Sitzung, ein eigenes Archiv und einen eigenen Verlauf unter `Sessions/Bereiche/<id>/`.
    - Eine Zusammenfassung, die läuft, während du den Bereich wechselst, wird verworfen.
    - Dasselbe gilt für das Ableiten neuer Fakten.
  - Fakten (37.4):
    - Ein Fakt mit Bereich erscheint nur in diesem Bereich.
    - Allgemeine Fakten gelten überall.
    - Der Bereich steht in `trinity-herkunft.json`, nie im Text.
  - Abruf früherer Sitzungen: Der Filter auf Bereich und zusammengelegte Bereiche greift vor der Rangfolge. Ein fremder Bereich verdrängt also keinen eigenen Treffer.
  - Bereiche werden nie gelöscht (37.2), nur abgeschaltet oder zusammengelegt.
    - Beim Zusammenlegen wandern die Fakten mit, und der alte Bereich wird abgeschaltet.
    - Alte Sitzungen bleiben liegen und gehören zum Rückblick des Ziels.
    - Sind vertrauliche oder geheime Fakten dabei, fragt Trinity vorher nach (`area_confirm`).
  - Transfer (37.5): Ein vertraulicher oder geheimer Fakt wandert nur nach Bestätigung in einen anderen Bereich. Im Protokoll steht `move_fact_area` mit Quelle, Ziel und Datenklasse, nie der Text.
  - Oberfläche:
    - Neben Personal | Work gibt es eine Auswahl für den Bereich. Sie ist nur sichtbar, wenn Bereiche existieren.
    - Im Panel Gedächtnis gibt es einen Abschnitt „Lebensbereiche“ mit Anlegen, Umbenennen, Abschalten, Wieder einschalten und Zusammenlegen.
    - In den Details eines Fakts lässt sich der Bereich wählen.
    - Namen gehen nur als Text ins DOM.
  - Wechsel: Während eines laufenden Turns wird der Wechsel abgelehnt, die Auswahl springt zurück. Ein Wechsel leert die Dateien im Gespräch.
  - Grenzen und Annahmen:
    - Der aktive Bereich wird nicht gespeichert. Nach einem Neustart gilt „Allgemein“.
    - Projekte, Entscheidungen, FAQs und Recherchen sind in jedem Bereich sichtbar.
    - Schlaf-Rückblick und Tageszyklus lesen nur die allgemeine `Sessions/HEUTE.md`.
    - Die Fakten-Anzeige an zwei Stellen in `main.py`, nur für die Oberfläche, ist unverändert.
    - Automatische Vorschläge für Bereiche (37.3, optional) sind nicht gebaut.
    - Schlägt nach dem Zusammenlegen das Schreiben von `settings.json` fehl, sind die Fakten schon umgezogen. Das ist als shortcut in `main.py` vermerkt.
  - Kein CDP-Lauf: Er hätte die echte `settings.json` und `interactions.json` beschrieben. Beleg sind die automatischen Tests.
  - Tests:
    - `backend/tests/test_personal_areas_37.py` (13 Tests) und 340 Tests in den betroffenen Suiten sind grün.
    - Electron 683/683, die Panel-Prüfung ist ein Quelltext-Test.
    - Volle Backend-Suite: 3880 bestanden, 1 übersprungen.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert.
- **Schritt 7, Entscheidungs-Akte (42), PROTOTYP:**
  - Neu: `backend/services/decision_record.py`. Auf Befehl legt Trinity eine Akte in `Entscheidungen/` an, zum Beispiel mit „Neue Entscheidung: Soll ich …?“ oder „Entscheidungsakte zu …“. Die Akte ist eine Markdown-Datei nach dem Schema aus 42.2.
  - Entwurf: Das lokale Modell schreibt ihn, task_type `decision`, nur lokal. Er hält:
    - Optionen mit kurz- und langfristigen Vor- und Nachteilen
    - dieselben Kriterien für alle Optionen
    - Annahmen, fehlende Informationen, Abhängigkeiten, Unsicherheiten und Gegenargumente

    Das Schema dafür steht in `decisions.py` (`DecisionOption`, `DecisionDraft`). Jeder Modellabschnitt trägt die Marke „EINSCHÄTZUNG (Trinity)“.
  - Feste Regeln:
    - „Fakten und Quellen“ und „Rahmenbedingungen“ füllt nur der Nutzer.
    - Gewichte setzt nur der Nutzer, sonst gilt „gleich gewichtet“ als Annahme.
    - Eine Tendenz erscheint nur zusammen mit den entscheidenden Kriterien.
    - Die Wahl kommt nur aus dem Satz des Nutzers („Meine Entscheidung ist: …“), nie aus der Modellausgabe.
    - Keine Option heißt objektiv richtig. Bei Rechts-, Steuer-, Finanz- oder Medizinfragen steht ein Hinweis auf Fachberatung.
  - Befehle: anlegen, entscheiden (mit Prüfdatum wie „prüfen in 3 Monaten“ oder „am 01.03.2027“, Standard `decision_records.review_days` = 90), Ergebnis eintragen, Liste, Vergleich.
    - Der Vergleich (42.4) stellt Entscheidung und Ergebnis nebeneinander und zieht keine Schlüsse über die Person.
  - Überholt: Ändert der Nutzer in Obsidian Annahmen, Rahmenbedingungen oder Fakten, markiert Trinity die frühere Einschätzung als möglicherweise überholt. Dafür dient die Prüfsumme `annahmen_hash`.
  - Erinnerung: Neue Hinweis-Art `entscheidung` im ProactiveAgent. Ist das Prüfdatum erreicht, erinnert Trinity einmal und nach 7 Tagen erneut. Im Hinweis-Verlauf steht nur ein fester Satz ohne Inhalt (Regel 8).
  - Kontext:
    - Akten gibt es nur im Kontext Personal.
    - Eine Akte gehört zum aktiven Lebensbereich (37).
    - Andere Bereiche sehen sie in Liste und Erinnerung nicht. Die Erinnerung nennt dort nur den Bereichsnamen.
  - Abschaltbar mit `decision_records.enabled`.
  - Grenzen und Annahmen:
    - Das Modell sieht nur die Frage, keine Fakten und keine Sitzung.
    - Ein Monat zählt als 30 Tage.
    - Es gibt kein eigenes Panel. Die Akten erscheinen im Gedächtnis-Explorer unter `Entscheidungen/`.
    - „Denk gründlich nach“ legt keine Akte an. Eine Akte entsteht nur auf ausdrücklichen Befehl.
  - Tests:
    - `backend/tests/test_decision_record_42.py` mit 44 Tests ist grün.
    - Electron 683/683.
    - Volle Backend-Suite: 3924 bestanden, 1 übersprungen.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert.
- **Schritt 8, Ziele (39), PROTOTYP:**
  - Neu in `backend/agents/goal_agent.py`:
    - Art je Ziel: Langzeit-Ziel, Projekt oder Routine. Eine Routine hat eine Wiederholung in Tagen (1 bis 365). „Erledigt“ setzt die nächste Fälligkeit auf heute plus Wiederholung.
    - Frist je Ziel und je Teilziel. Ein Teilziel kann auf ein anderes Teilziel desselben Ziels warten.
    - Planinhalte: offene Fragen, Annahmen, Ressourcen und Abhängigkeiten, Risiken und Alternativen, Entscheidungspunkte, Blocker, Aufwand.
    - Der Planer (`GoalPlan` in `decisions.py`) darf diese Felder vorschlagen. Alle sind optional.
    - Abschluss: Ein erreichtes Ziel zeigt Ergebnisse, Entscheidungen und Offengebliebenes sowie das Fazit des Nutzers. Danach lässt es sich nach `Ziele/.archiv/` verschieben.
    - Fristen-Erinnerung: Neue Hinweis-Art `frist` im ProactiveAgent. Eine überschrittene Frist meldet Trinity einmal und nach 7 Tagen erneut. Bei einem Teilziel nennt der Satz, worauf es noch wartet.
  - Panel (`panel-goals.js`): Art, Frist, Wiederholung, Aufwand, Planlisten, Frist und Reihenfolge je Teilziel, „Routine erledigt“, Abschluss mit Fazit, „Archivieren“ mit Rückfrage.
  - WebSocket: neue Befehle `goal_update`, `goal_routine_done` und `goal_archive`.
  - Regeln:
    - Annahmen, Risiken und Aufwand tragen die Marke „unbestätigt“.
    - Trinity setzt keine Prioritäten (39.5 galt schon vorher).
    - Eine Änderung wird ganz oder gar nicht gespeichert. Ein ungültiges Feld oder ein Kreis in der Teilziel-Reihenfolge ändert nichts.
    - Der Abschluss kommt nur aus echten Zuständen (abgehakte Teilziele und Aufgaben, genehmigte oder abgelehnte Vorschläge) und dem Fazit des Nutzers. Das Modell schreibt ihn nicht.
    - Im Hinweis-Verlauf steht nur ein fester Satz ohne Inhalt (Regel 8).
    - Archivieren geht nur bei erreichten Zielen. Abbrechen archiviert wie bisher.
  - Kontext:
    - Ein Ziel gehört zum Kontext, in dem es angelegt wurde.
    - Panel, Liste, Briefing, Freigaben im Dashboard, Vorschlags- und Fristen-Hinweis zeigen nur Ziele des aktiven Kontexts. Beim Wechsel schickt das Backend die Ziele neu.
    - Ein Telegram-Knopf zu einem verborgenen Ziel entscheidet trotzdem, zeigt im HUD aber nichts an.
  - Grenzen und Annahmen:
    - Projekt und Routine gibt es nur im Panel, noch nicht per Chat-Befehl.
    - Ziele trennen nur nach Kontext (privat/beruflich), nicht nach persönlichem Lebensbereich.
    - Alte Ziele ohne Kontext zählen als privat.
    - Eine Routine nutzt das Feld „Frist“ als nächste Fälligkeit.
    - Die Höchstzahl aktiver Ziele und die Graph-Übersicht zählen weiter alle Ziele.
  - Tests:
    - Neu: `backend/tests/test_goals_39.py` mit 15 Tests, grün.
    - Electron 684/684.
    - Volle Backend-Suite: 3939 bestanden, 1 übersprungen.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert.
  - Gefundener Fehler (eigener Entwurf): „Routine erledigt“ wäre bei einem kaputten Feld `reminded` in `meta.json` abgestürzt. Behoben und getestet.
- **Schritt 9, Wissenszentrale (40), PROTOTYP:**
  - Neu: `backend/services/knowledge_center.py`.
    - Quellen: Ordner oder Datei, nur innerhalb eines freigegebenen Ordners (Settings → Dateizugriff). Je Quelle Kontext (Personal/Work), Datenklasse und Rechte.
    - Rechte je Quelle: „lesen“ und „suchen“ sind schaltbar. „anlegen“, „ändern“, „löschen“ und „senden“ stehen fest auf „nie“.
    - Einlesen nur lesend, über die Extraktion aus `attachments.py`. Geheim-Dateien (Schlüssel, `.env`, `settings.json` und Ähnliches) werden übersprungen. Höchstens 1000 Dateien je Quelle, 20 MB je Datei, 100 000 Zeichen je Dokument (dann Status „nur teilweise gelesen“).
    - Dokumentindex in `vault/rag_index/knowledge/`, in der Datenübersicht als abgeleitet markiert. Neu einlesen erkennt neue, geänderte und gelöschte Dateien. Ein Treffer warnt, wenn die Datei seit dem Einlesen geändert wurde oder nicht mehr da ist.
    - Suche nach Wortlaut und nach Bedeutung (lokale Vektoren), gefiltert nach Dateiname, Änderungsdatum und Art. Treffer zeigen, ob sie wörtlich oder nach Bedeutung gefunden wurden.
    - „Original öffnen“ geht nur über die Dokument-Nummer, nie über einen Pfad aus dem Frontend.
  - Memory-Panel: Abschnitt „Wissenszentrale“ mit Quellen, Rechte-Schaltern, Einlesen, Entfernen (mit Rückfrage), Suche mit Filtern und wörtlichen Ausschnitten.
  - Chat: „Durchsuche meine Dokumente nach …“ und „Welche Quellen …“. Der Chat zeigt nur Namen, Datum und Art des Treffers, keine Ausschnitte.
  - Regeln:
    - Gesucht wird nur in Quellen des aktiven Kontexts mit Lese- und Suchrecht.
    - Treffer aus Quellen der Klasse „vertraulich“ oder „geheim“ erscheinen im Chat nicht, nur ihre Anzahl.
    - Wird ein Ordner in der Dateifreigabe entzogen, sperrt Trinity die Quelle und löscht Index und Vektoren dazu.
    - Entfernen löscht nur den Index, nie die Dateien.
    - Kein Modell und keine Cloud: Einlesen und Suche laufen nur lokal.
  - Grenzen und Annahmen:
    - Die Schwelle für Treffer nach Bedeutung (0,47) ist geschätzt, nicht gemessen.
    - Bilder und Audio sind nur über den Dateinamen auffindbar (keine Texterkennung, keine Abschrift).
    - Einlesen läuft auf Knopfdruck, nicht automatisch im Hintergrund.
  - Tests:
    - Neu: `backend/tests/test_knowledge_40.py` mit 37 Tests und `electron/test/knowledge.test.js` mit 4 Tests, grün.
    - Electron 688/688.
    - Volle Backend-Suite: 3975 bestanden, 1 übersprungen, 1 Fehler. Der Fehler war ein zeitabhängiger Test aus Schritt 4 (siehe unten). Nach der Korrektur läuft `test_hints_38.py` mit 18/18.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert.
  - Gefundene Fehler (eigener Entwurf):
    - Die Prüfung auf eine vorhandene Vektor-Datei suchte den falschen Dateinamen. Behoben.
    - Neu-Einlesen löschte die gerade geschriebenen Vektoren eines geänderten Dokuments wieder (falsche Reihenfolge). Gefunden durch den Test zur Suche nach Bedeutung, behoben.
    - `test_proactive_set_validates_and_applies_live` (Schritt 4) schlug nach 23 Uhr fehl, weil die Test-Ruhezeit 23:00–07:00 griff. Der Test prüft jetzt mit fester Mittagszeit.
- **Schritt 10, Lernen für den Nutzer (41), PROTOTYP:**
  - Neu: `backend/services/personal_learning.py`, abgelegt in `Lernen/<id>/meta.json` und `lernziel.md`.
    - Nur im Kontext Personal. Je Lernziel gibt es ein Lernprofil mit Themen, bestätigtem Vorwissen, Lernformen, offenen Fragen und Zeitrahmen.
    - Plan zum Abhaken. Ein abgehakter Schritt bekommt das Datum.
    - Lernkarten mit Wiederholung in Abständen (Leitner-Kästen 1, 2, 4, 8, 16 und 32 Tage). „gewusst“ rückt einen Kasten weiter, „teilweise“ bleibt im Kasten, „nicht gewusst“ fällt zurück auf Kasten 1.
    - Die Abfrage bewertet nur der Nutzer selbst. Sie ist als „Selbsteinschätzung, keine Bewertung deines Könnens“ beschriftet.
    - Der Fortschritt zählt nur Selbstbewertungen und abgehakte Schritte. Ohne beides steht dort „noch kein Beleg“, nie eine geschätzte Zahl (45.5).
    - Vorschläge für Plan und Karten kommen nur auf Knopfdruck, vom lokalen Modell. Sie heißen „Vorschlag (Trinity, unbestätigt)“ und zählen erst, wenn der Nutzer sie übernimmt. Karten vom Modell tragen als Quelle „Vorschlag von Trinity, ohne Quelle — bitte prüfen“.
    - Löschen verschiebt das Lernziel nach `Lernen/.trash`, nichts geht verloren.
    - Lernziele gehören zum aktiven Lebensbereich (37), wie Fakten und Entscheidungs-Akten.
  - Panel „Lernen“ (neuer Knopf in der Leiste): Lernziele anlegen, Profil, Plan, Karten, Abfrage (erst die Frage, Antwort auf Klick, dann Selbstbewertung), Vorschläge übernehmen oder verwerfen, Löschen mit Rückfrage.
  - Chat: „Neues Lernziel: …“, „Was soll ich heute wiederholen?“ und „Welche Lernziele habe ich?“. Lerninhalte kommen nie in den Gesprächskontext (CLAUDE.md, Kontext-Aufbau).
  - Tests:
    - Neu: `backend/tests/test_learning_41.py` mit 48 Tests und `electron/test/learning.test.js` mit 5 Tests, grün.
    - Electron 695/695.
    - Volle Backend-Suite: 4025 bestanden, 1 übersprungen.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert. Im echten Vault gibt es keinen Ordner `Lernen`.
  - Gefundener Fehler (eigener Entwurf): Dem neuen Panel fehlte der Hilfetext. Der Hilfe-Test hat das gemeldet. Ergänzt.
  - Nicht gebaut und Annahmen:
    - Die Befehle im Chat gibt es nur auf Deutsch.
    - Den Text einer Karte kann man nicht ändern, nur die Karte entfernen und neu anlegen.
    - Material gliedern und Dinge anders erklären läuft über den normalen Chat, nicht über das Panel.
    - Keine Erinnerung an fällige Karten von sich aus.
    - Lädt das Panel neu, gehen noch nicht gespeicherte Eingaben verloren.
- **Schritt 11, Zeitleiste, Versionen und Szenarien (43), PROTOTYP:**
  - Neu: `backend/services/personal_timeline.py`, abgelegt in `Zeitleiste/` im Vault (alte Stände in `Zeitleiste/.versionen/`).
    - Nur im Kontext Personal. Die drei Quellen Ziele, Entscheidungen und Lernziele sind aus, bis der Nutzer sie im Panel freigibt.
    - Die Zeitleiste wird bei jedem Lesen aus den freigegebenen Quellen gebaut. Es gibt keinen kopierten Datenbestand und keine lückenlose Aufzeichnung.
    - Ereignisse: Ziel angelegt, Teilziel erreicht, Status- und Prioritätswechsel, erreicht, archiviert; Entscheidung angelegt, entschieden, Ergebnis notiert; Lernziel angelegt, Lernabschnitt abgehakt. Dazu eigene Ereignisse, die der Nutzer selbst einträgt. Jedes Ereignis lässt sich ausblenden.
    - Versionen (43.2): Ändert sich ein Ziel, eine Entscheidungs-Akte oder ein Lernziel, hält Trinity den alten und den neuen Stand fest, nur bei freigegebener Quelle. Eine Änderung in Obsidian bemerkt Trinity beim nächsten Speichern oder Öffnen des Panels und trägt sie als „erkannt“ ein.
    - Häkchen, Karten und Erinnerungen sind kein neuer Stand, gezählt werden nur Inhalte.
    - Zwei Stände lassen sich vergleichen (hinzu, weg, Reihenfolge, alter und neuer Wert). Versionen löschen geht nur einzeln je Eintrag, das Original bleibt.
    - Szenarien (43.3/43.4): Rechnung mit festen Regeln für ein offenes Ziel, ohne Modell und ohne Netz. Aufwand je Teilziel und Zeit pro Woche gibt der Nutzer selbst an, ohne diese Annahmen gibt es kein Szenario.
    - Variabel sind Umfang, Start, ein wegfallendes Teilziel (seine Nachfolger gelten dann als blockiert) und ein vorgezogenes Teilziel. Szenario A und B werden verglichen.
    - Jede verwendete Angabe und Annahme steht beim Ergebnis, mit dem Hinweis „keine Vorhersage“. Am Ziel ändert das Szenario nichts (per Hash im Test geprüft). Gespeichert werden nur die zuletzt eingegebenen Annahmen, die der Nutzer vergessen lassen kann.
    - Ziele, Entscheidungs-Akten und Lernziele melden neue Stände über einen Haken (`version_hook`). Ein Fehler im Haken verhindert nie das Speichern.
    - Einstellungen: `personal_timeline.enabled`, `versions_enabled`, `scenarios_enabled`. In der Datenübersicht steht „Zeitleiste und Versionen“.
  - Panel „Zeitleiste“ (neuer Knopf in der Leiste): Quellen freigeben, Ereignisse aus- und einblenden, eigene Ereignisse eintragen und entfernen, Stände vergleichen, Versionen löschen, Szenario A und B rechnen. Löschen und Szenarien ausschalten nur mit Rückfrage.
  - Chat: „Zeig mir meine Zeitleiste“ und „Wie hat sich mein Ziel … verändert?“. Inhalte der Zeitleiste kommen nie in den Gesprächskontext (CLAUDE.md, Kontext-Aufbau).
  - Tests:
    - Neu: `backend/tests/test_timeline_43.py` mit 25 Tests und `electron/test/timeline.test.js` mit 6 Tests, grün.
    - Electron 703/703.
    - Volle Backend-Suite: 4073 passed, 1 skipped.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert. Im echten Vault gibt es keinen Ordner `Zeitleiste`.
  - Gefundene Fehler (eigener Entwurf, vor dem Commit behoben):
    - Nach dem Rechnen baute das Panel das Formular aus den alten Annahmen neu, die neue Eingabe war weg. Das Panel behält jetzt die zuletzt gerechneten Annahmen.
    - Schlug nur Szenario B fehl, stand dort ein leeres Ende. Jetzt steht dort der Grund.
  - Nicht gebaut und Annahmen:
    - Sessions, Schlafberichte und Fakten sind keine Quellen der Zeitleiste. Sie würden Gesprächsinhalte in die Zeitleiste bringen.
    - Szenarien rechnen alle offenen Teilziele gleich aufwendig, eins nach dem anderen, ohne Pausen. Das steht beim Ergebnis als Annahme.
    - Für Routinen gibt es kein Szenario.
    - Die Befehle im Chat gibt es nur auf Deutsch.
    - Ein alter Stand lässt sich vergleichen, aber nicht zurückholen.
- **Schritt 12, Zusammenhänge als Wissensgraph aus Quellen (36.3), PROTOTYP:**
  - Neu: `backend/services/knowledge_graph.py`. Der Graph wird bei jedem Öffnen aus den Quellen berechnet und nirgends gespeichert. Löschen oder Korrigieren in einer Quelle wirkt deshalb sofort, es bleibt keine abgeleitete Kopie liegen (36.5, 44).
    - Quellen sind dieselben wie bei der Zeitleiste (Ziele, Entscheidungs-Akten, Lernziele) und hängen an derselben Freigabe im Panel „Zeitleiste“. Ohne Freigabe bleibt der Graph leer.
    - Nur im Kontext Personal und nur in den sichtbaren Bereichen. Inhalte kommen nie in den Gesprächskontext, nur ins Panel.
    - Jede Beziehung nennt ihre Grundlage, die Datei im Vault. Zwei Arten: „steht in der Datei“ (Ziel hat Teilziel, Teilziel wartet auf Teilziel, Notiz im Zielordner, Entscheidung oder Lernziel gehört zu einem Bereich) und „Link in der Datei“ (Obsidian-Link `[[…]]` in Ziel, Notiz, Entscheidungs-Akte oder Lernziel).
    - Keine Schlussfolgerungen: keine ähnlichen Themen, keine vermuteten Personen, keine Vorschläge eines Modells.
    - Höchstens 300 Einträge und 900 Beziehungen. Beim Kürzen bleiben Bereiche, Ziele, Entscheidungen und Lernziele vor Teilzielen und Notizen, das Panel zeigt „Gekürzt“.
    - Einstellung `knowledge_graph.enabled`. In der Datenübersicht steht „Zusammenhänge (Wissensgraph)“ mit dem Hinweis, dass nichts gespeichert wird.
  - Panel „Zusammenhänge“ (neuer Knopf in der Leiste): Übersicht nach Art mit der Zahl der Beziehungen, ein Eintrag zeigt seine Beziehungen in beide Richtungen mit Grundlage, von dort geht es zum verbundenen Eintrag. Eine Liste, kein 3D-Graph (4.2). Das Panel „Zeitleiste“ sagt bei der Freigabe, dass sie auch hier gilt.
  - Tests:
    - Neu: `backend/tests/test_graph_36.py` mit 9 Tests und `electron/test/graph.test.js` mit 4 Tests, grün.
    - Electron 709/709.
    - Volle Backend-Suite: 4082 passed, 1 skipped.
    - Dateiscan 0 Funde. Hashes von `settings.json`, `interactions.json` und der Fakten-Datei unverändert. Ein Test prüft per Hash über den ganzen Test-Vault, dass der Graph nichts schreibt.
  - Gefundene Fehler: keine.
  - Nicht gebaut und Annahmen:
    - Kein Befehl im Chat, die Zusammenhänge gibt es nur im Panel.
    - Ziele haben kein Bereichs-Feld, Bereichs-Beziehungen gibt es deshalb nur für Entscheidungen und Lernziele.
    - Sessions und Fakten sind keine Quellen (wie bei der Zeitleiste).
    - Links auf Notizen außerhalb der freigegebenen Quellen stehen nur mit ihrem Namen da, Trinity öffnet sie nicht.
    - Nach einer Änderung der Freigabe rechnet das Panel erst beim nächsten Öffnen oder mit „Neu berechnen“ neu.
- **Abschluss achter Auftrag (2026-11-22):** Alle Schritte 0–12 sind umgesetzt, getestet, committet und auf `feature/hud-nocturne-v6` gepusht. Kein Merge nach `main`.
  - Commits: Schritt 0 fb7a325, 1 ece480a, 2 f6e85c2, 3 67e1e46 und 7edbc31, 4 b98cbc6, 5 74dcd82, 6 7ef65a2, 7 410f569, 8 4640369, 9 644eab9 und bced3d5, 10 1678e0c, 11 19ae2eb, 12 2aca26e.
  - Kennzeichnung: Schritt 2 ist real geprüft. Alles Neue aus den Schritten 3–12 ist PROTOTYP. IMPLEMENTIERT wird es erst nach echter Nutzung und den Prüfungen aus 45 (45.7).
  - Neue Panels in der Leiste: Lernen, Zeitleiste, Zusammenhänge. Die anderen Schritte erweitern bestehende Panels (`panels.js`, `panel-goals.js`) und die Kontext-Leiste (Lebensbereiche).
  - Abgleich-Dokument `docs/architecture/personal-ki-abgleich.md` hat jetzt den Stand nach dem Auftrag (Abschnitt 5).
  - Für dich offen:
    - Echte Nutzung der neuen Funktionen. Davon hängt die Kennzeichnung IMPLEMENTIERT ab. Kein UI-Lauf per CDP in diesem Auftrag: Er hätte echte Einstellungen und Logs beschrieben. Belege sind die automatischen Tests.
    - Zwei Befunde aus Schritt 2 brauchen einen neuen Build und die Freigabe für Setup und Updater: A (Dateien bleiben nach der Rückkehr liegen, `[InstallDelete]`) und B (falsche Meldung nach erfolgreichem Update).
    - Weiter offen aus früheren Aufträgen: PE-1 Lizenz, Update-Hosting, Linie S (2 Wochen echte Nutzung), Gmail und Hand-Tracking (nicht Teil von 1.0).
    - Optionale Teile, die nicht gebaut sind, stehen je Schritt unter „Nicht gebaut“, zum Beispiel automatische Bereichs-Vorschläge (37.3), Auslöser Stillstand und neue Quelle (38) und Chat-Befehle auf Englisch.
- **Nächster Schritt:** Auf deine Anweisung. Vorschlag: neue Panels im Alltag nutzen und Befunde melden, danach Befund A und B im Setup beheben (braucht Freigabe).

## Stand 2026-11-21, siebter Auftrag (Rest der Zieldatei)

- **Dein Auftrag:** „mach die restlichen aufgaben fertig und arbeite die zieldatei ab“.
- **Deine Freigaben (Fragen zu Beginn):**
  - Updater (27.6): täglich prüfen, nur melden. Änderungsnotizen und Kompatibilität kommen in die signierte `latest.json`. Installiert wird nur nach Bestätigung.
  - Agenten (28.4, 28.5): Laufprotokoll je Agent und feste Abnahmeregeln.
  - Schlüssel (30.3): Zugriffe ins Audit-Protokoll (Name, Dienst, Zeit, nie der Wert).
  - Merge nach `main` am Ende, nur wenn alle Suiten grün sind.
- **Nicht in diesem Auftrag:**
  - 28.3 Übergaben zwischen Agenten: nur dokumentiert, nicht gebaut.
  - PE-1 Lizenz, Enterprise und Government (26.1, 26.2), Linie S, Update-Hosting.
- **Plan:**
  - Schritt 22: Änderungsnotizen, Kompatibilitätsprüfung und tägliche Update-Prüfung (27.6).
  - Schritt 23: Laufprotokoll und Abnahme für Agenten (28.4, 28.5).
  - Schritt 24: Schlüsselzugriffe im Audit-Protokoll (30.3).
- **Schritt 22, Änderungsnotizen, Kompatibilitätsprüfung und tägliche Update-Prüfung (27.6), PROTOTYP:**
  - `tools/make_setup.py` schreibt `notes` und `compat` in die `latest.json` und signiert beide mit einer dritten Signatur (`info_signature`). Die Notizen kommen aus `--notes DATEI` (eine je Zeile) oder aus den `feat:`/`fix:`-Commits seit dem Commit der alten `latest.json`. Höchstens 20 Notizen zu je 200 Zeichen.
  - `compat` nennt, was der neue Build kennt: Erweiterungstypen, Rechte, Skill-Aktionen, Agenten-Werkzeuge und -Stufen (`updater.compat_data()`).
  - Settings → Updates zeigt „Was ist neu“ und ob eigene Erweiterungen und Agenten mit der neuen Version (und mit der Vorversion) noch laufen. Die Bestätigung nennt, was nicht mehr läuft. Das ist eine Warnung, keine Sperre. `update.bat /check` zeigt dasselbe.
  - Ohne gültige dritte Signatur zeigt Trinity keine Notizen und „nicht geprüft“. Das Update selbst bleibt möglich, die erste Signatur entscheidet wie bisher.
  - Tägliche Prüfung: zwei Minuten nach dem Start und dann alle 24 Stunden (`_start_update_check_scheduler`). Eine neue Version meldet Trinity einmal je Build (`update_available`). Geladen und installiert wird nichts. Öffnest du Settings → Updates, verschwindet die Meldung. Schalter: `update.auto_check` (Standard an).
  - Sicherheitskern geändert mit deiner Freigabe „Updater“: `updater.py`. Ein Backup-Archiv stellt `update.*` weiter nie wieder her.
  - Tests: `test_updater.py` (+8), `test_setup_build.py` (+2), `test_main.py` (+6), `file-access.test.js` (erweitert).
  - Prüfung: Backend 3796 bestanden (1 übersprungen), Electron 672 von 672, Dateiscan 0 Funde, Hashes vorher und nachher gleich, logs/audit.jsonl nicht angelegt.
- **Annahmen (Schritt 22):**
  - Eine dritte Signatur statt die erste zu erweitern: Ältere Installationen prüfen die erste Signatur über feste Felder. Neue Felder darin würden jedes neue Manifest für sie ungültig machen.
  - Die Prüfung vergleicht nur Namen (Typ, Recht, Aktion, Werkzeug, Stufe). Ob sich ein Verhalten geändert hat, sieht sie nicht.
  - Builds vor Schritt 22 haben keine dritte Signatur. Für sie heißt es „nicht geprüft“.
  - Die Meldung kommt einmal je Build und Programmstart. Nach einem Neustart meldet Trinity denselben Build noch einmal.
- **Schritt 23, Laufprotokoll und feste Abnahme für Agenten (28.4, 28.5), PROTOTYP:**
  - Feste Abnahme: Der Vertrag eines eigenen Agenten kann Regeln enthalten, die Trinity nach jedem Lauf selbst prüft (`checks`, `agent_registry.accept`). Möglich sind Mindest- und Höchstlänge, Wörter, die vorkommen müssen oder nicht vorkommen dürfen, und gültiges JSON.
  - Besteht eine Antwort nicht, endet der Lauf als „fehlgeschlagen“ und nennt den Grund („Abnahme nicht bestanden: „Fazit“ fehlt“). Die Antwort bleibt auf der Karte sichtbar. Der Agent bekommt die Regeln in seinem Auftrag mit.
  - Laufprotokoll: je Agent die letzten 20 Läufe in `memory/agent_runs.json`. Darin stehen Zeit, Herkunft, Vertragsversion, Modell, Dauer, Versuche, Kosten, Freigaben, Abnahme und Fehler. Der Ergebnistext steht nie darin (Regel 8). Schalter: `agents.run_log_enabled` (Standard an).
  - Nach einem Neustart zählt Trinity die Tageskosten eines Agenten aus dem Laufprotokoll weiter. Vorher begann sie bei 0.
  - Panel Agenten: Abschnitt „Feste Abnahme“ im Formular. Die Karte zeigt die Regeln, ob die Abnahme bestanden ist, und das Laufprotokoll zum Aufklappen.
  - Sicherheitskern geändert mit deiner Freigabe „Agenten“: `agent_registry.py`, `agent_runner.py`.
  - Tests: `test_agent_runner.py` (+19), `test_main_panels.py` (erweitert), `panels.test.js` (+1).
  - Prüfung: Backend 3815 bestanden (1 übersprungen), Electron 673 von 673, Dateiscan 0 Funde, Hashes vorher und nachher gleich, `logs/audit.jsonl` und `memory/agent_runs.json` nicht angelegt.
- **Annahmen (Schritt 23):**
  - Die feste Abnahme prüft nur die Form einer Antwort, nicht ob sie stimmt. Feste Referenzaufgaben und ein Alarm, wenn ein Agent schlechter wird, fehlen weiter. Deshalb bleibt 28.4 je Agent PROTOTYP.
  - Eine nicht bestandene Abnahme wechselt nicht zum nächsten Modell des Vertrags. Mit `retries` versucht der Agent es noch einmal, aber nur, wenn sich der Fehlertext ändert (Regel aus Schritt 17).
  - Die Tageskosten nach einem Neustart kommen nur aus den letzten 20 Läufen. Läuft ein Agent öfter am Tag, zählt Trinity zu wenig. Genau wird es erst mit einem Wallet je Agent.
  - Das Protokoll hält höchstens 50 Agenten, die zuletzt gelaufenen.
  - Agenten, die vor Schritt 23 gespeichert wurden, haben keine Regeln. Ihr Vertrag bleibt unverändert, ihre Läufe zeigen „keine Abnahme“.
- **Schritt 24, Schlüsselzugriffe im Audit-Protokoll (30.3), IMPLEMENTIERT:**
  - Jeder Zugriff auf den Schlüsselspeicher kommt als Zeile ins Audit-Protokoll (`logs/audit.jsonl`): Aktion `key.read`, `key.write` oder `key.delete`, Name des Schlüssels, Dienst (`dienst:config`, `dienst:wallet`, …) und Zeit. Der Wert steht nie darin.
  - Lesen steht höchstens einmal je Stunde je Schlüssel und Dienst da (`keystore.AUDIT_READ_SECONDS`), weil die Einstellungen mehrmals in der Minute geladen werden. Schreiben und Löschen stehen immer da.
  - Ein geleerter Slot zählt nur als gelöscht, wenn der Eintrag wirklich da war. Sonst stünde bei jedem Speichern eine Zeile je leerem Slot im Protokoll.
  - Erfasst sind `resolve` und `extract` (Einstellungen laden und speichern), `store` (Electron, Setup, Portable), die eigenen Geheimnisse der Wallet (`secret_get`, `secret_set`, `secret_delete`) und `purge` (Deinstallation).
  - Kann die Zeile nicht geschrieben werden, klappt der Zugriff trotzdem. Es gibt dann nur eine Warnung im Log.
  - Panel Agenten: unter dem Audit-Protokoll eine eigene Liste „Schlüsselzugriffe“ mit den letzten 10. Sie verdrängen die Entscheidungen der Policy Engine nicht (`audit_info` hat jetzt `entries` und `keys`).
  - Sicherheitskern geändert mit deiner Freigabe „Schlüssel“: `keystore.py`. `policy_engine.py` ist unverändert.
  - Tests: `test_keystore.py` (+7), `test_main_panels.py` (+1), `panels.test.js` (+1).
  - Prüfung: Backend 3823 bestanden (1 übersprungen), Electron 674 von 674, Dateiscan 0 Funde, Hashes vorher und nachher gleich, `logs/audit.jsonl` und `memory/agent_runs.json` nicht angelegt.
- **Annahmen (Schritt 24):**
  - Beim Laden der Einstellungen holt `config` alle Schlüssel auf einmal. Deshalb steht dort `dienst:config` und nicht der Anbieter, der den Schlüssel danach nutzt. Welches Modell aufgerufen wurde, zeigen die `model.call`-Zeilen der Datenschleuse.
  - Supervisor, Kommandozeile (`dienst:kommandozeile`) und Backend schreiben als eigene Prozesse in dieselbe Datei. Eine Sperre gibt es nur innerhalb eines Prozesses. Zeilen werden einzeln angehängt, deshalb bleibt jede Zeile ganz.
  - Die Lese-Drossel lebt im Speicher. Nach einem Neustart steht jeder Schlüssel einmal neu da.
  - Das Protokoll wächst im Betrieb um etwa eine Zeile je Schlüssel und Stunde. Es wird nie rotiert (OE-13).
- **Abschluss des Auftrags vom 2026-11-21:** Schritte 22 bis 24 fertig, alle Suiten grün (Backend 3823 bestanden, Electron 674 von 674). `main` steht per Fast-Forward auf diesem Stand (deine Freigabe).
  - Nicht in diesem Auftrag machbar und weiter offen: PE-1, Enterprise und Government (26.1, 26.2), Linie S (braucht echte Nutzung über zwei Wochen), Hosting der Updates. 28.3 Übergaben ist nur dokumentiert.
  - Update und Rückkehr zur Vorversion sind nur in Tests gelaufen, nicht mit einem echten Setup. `update.bat` macht kein Backup, das macht nur der Updater im Backend.
- **Nächster Schritt:** Ein neuer Auftrag von dir. Ohne Auftrag als Erstes ein echter Lauf von Update und Rückkehr mit einem Test-Setup (nicht in `C:\Trinity`).

## Stand 2026-11-18, sechster Auftrag (die letzten offenen Punkte)

- **Dein Auftrag:** „mach die letzten noch fertig“.
- **Deine Freigaben (Fragen zu Beginn):**
  - Sicherheitskern: Updater (PE-6), Routing nach Kontext (18.4) und Agenten über Vertrag.
  - Vorversion: über die Update-Adresse. Das signierte Manifest nennt die Vorversion, sie wird bei Bedarf neu geladen. Lokal wird nichts zusätzlich gespeichert.
  - Eigene Agenten: Start auf Knopfdruck und zeitgesteuert.
  - Merge nach `main` am Ende.
- **Nicht in diesem Auftrag:**
  - PE-1 Lizenz bleibt deine Geschäftsentscheidung. Es gibt keinen Lizenz-Code.
  - Enterprise und Government (26.1, 26.2) werden nicht gebaut.
  - Linie S braucht zwei Wochen echte Nutzung.
- **Plan:**
  - Schritt 17: Wiederholen nach Regel und Wartepunkt „fehlende Information“ (27.4).
  - Schritt 18: Modell- und Datenweg nach Kontext (18.4).
  - Schritt 19: Eingebaute Agenten über ihren Vertrag.
  - Schritt 20: Eigene Agenten auf Knopfdruck und zeitgesteuert.
  - Schritt 21: Update-Kanäle, Vorversion, Sicherung vor dem Update (PE-6, 27.5, 27.6).
- **Schritt 17, Wiederholen nach Regel und Wartepunkt „fehlende Information“ (27.4, 28.2), PROTOTYP:**
  - Eine Recherche im Hintergrund und der Workflow-Pilot versuchen es nach einem Fehler einmal von selbst noch einmal (`tasks.auto_retries`, Standard 1). Die Wartezeit davor (`tasks.retry_delay_seconds`, Standard 5 s) steht im HUD als „blockiert: Neuer Versuch in 5 s“. Die Details zeigen „Versuch 2 von 2“.
  - Kein neuer Versuch nach einer Sperre der Richtlinie oder Datenschleuse, nach einer Wallet-Sperre oder fehlender Berechtigung, nach einem Abbruch, im angehaltenen Zustand oder wenn derselbe Fehler wiederkommt (28.2). Was nichts bringt („Keine passende Quelle gefunden.“, Sperren), lässt sich auch von Hand nicht wiederholen.
  - Ein Fehler ist nie ein Ergebnis: Eine gescheiterte Recherche endet als `failed`, nicht mehr als `completed`. Trinity sagt, was nicht geklappt hat, mit Grund und dem nächsten Schritt („Du kannst sie im Aufgabenfeld wiederholen.“). Die Stimme lässt den technischen Grund weg. Fehlertexte werden vor dem HUD geschwärzt (`redact_text`).
  - Von Hand: Der Knopf „Wiederholen“ in den Details (WS `task_retry`) startet eine neue Aufgabe, höchstens dreimal hintereinander (`tasks.max_manual_retries`). Eine wiederholbare fehlgeschlagene Aufgabe bleibt dafür 5 Minuten in der Leiste. Beim Workflow-Pilot läuft der Neustart über `start_research`: Kill Switch, Schalter und Datenraum werden neu geprüft, der alte Workflow geht mit Grund auf `cancelled`.
  - Wartepunkt: `TaskManager.ask_user(frage)` hält eine Aufgabe mit der Frage auf `blocked`. Die Details zeigen die Frage mit Antwortfeld (WS `task_answer`, höchstens 500 Zeichen). Ohne Antwort in `tasks.question_timeout_seconds` (Standard 600) rät der Worker nicht, sondern hört auf. Ins Protokoll kommt nur, dass geantwortet wurde, nie der Inhalt. Heute ruft noch kein Worker `ask_user`, die eigenen Agenten (Schritt 20) nutzen ihn.
  - Tests: `test_task_retry.py` (neu, 13), `test_presence_service.py` (Fehlertext), `task-bar.test.js` (+2).
  - Prüfung: Backend 3719 bestanden (1 übersprungen), Electron 669 von 669, Dateiscan 0 Funde, Hashes vorher und nachher gleich, `logs/audit.jsonl` nicht angelegt.
- **Annahme (Schritt 17):** Die offene Frage lebt nur im Speicher. Startet Trinity neu, ist sie weg und die Aufgabe auch. Die neuen `tasks.*`-Schalter stehen nur in `settings.example.json`; ohne Eintrag gelten die Standardwerte.
- **Schritt 18, Modell- und Datenweg nach Kontext (18.4), PROTOTYP:**
  - Gespräch und Stimme laufen weiter im persönlichen Kontext (ADR 0001). Einen Kontext-Bereich setzt nur ein Work-Workflow (`policy_engine.context_scope`). Der Aufgaben-Thread nimmt ihn mit.
  - Im Arbeitskontext geht ein Modellaufruf nur an Anbieter aus `contexts.work_providers`. Standard ist leer, also bleibt alles lokal.
  - Der Anbieter muss beim Start des Workflows und beim Aufruf freigegeben sein. Eine spätere Freigabe gilt nie rückwirkend, ein Rückzug sofort.
  - Danach prüft die Datenschleuse wie immer (Gespräche nur zu Groq). Eine ausgeschaltete Schleuse öffnet den Arbeitskontext nicht. Jede andere Außenwirkung bleibt dort gesperrt.
  - Im Arbeitskontext nimmt die Schleuse nie Gedächtnis-Inhalte mit, auch nicht mit `data_gate.conversation_memory` (18.3).
  - Persönliche Workflows fassen weiter nur lokal zusammen, wie bisher.
  - Sichtbar: Das Workflow-Panel zeigt, wo zusammengefasst wird („lokal auf diesem PC“ oder „freigegeben: groq — lokal als Rückfall“). Jede Karte und jeder Bericht nennt den tatsächlichen Verarbeitungsort („Cloud: groq“ oder „lokal auf diesem PC“) mit Modell.
  - Tests: `test_policy_engine.py` (+4), `test_workflows.py` (+3), `panels.test.js` (+1).
  - Prüfung: Backend 3726 bestanden (1 übersprungen), Electron 670 von 670, Dateiscan 0 Funde, Hashes vorher und nachher gleich, `logs/audit.jsonl` nicht angelegt. Zwei Panel-Tests erwarteten das neue Feld `processing` noch nicht, angepasst.
- **Annahmen (Schritt 18):**
  - Die Websuche (Wikipedia, DuckDuckGo) bekommt das Thema auch im Arbeitskontext. Du startest sie ausdrücklich, das gilt wie bisher.
  - Freigeben geht nur in `config/settings.json`, z. B. `"contexts": {"work_providers": ["groq"]}`. Einen Schalter im HUD gibt es noch nicht.
  - Zu Region und Speicherort je Anbieter gibt es keine Angaben. Das Panel nennt nur den Anbieter.
  - ADR 0003 nannte `work:<connection_id>`. Der Code kennt bis zu den Verbindungen (26.1) nur `work`; im ADR vermerkt.
- **Schritt 19, Eingebaute Agenten über ihren Vertrag (28.1), PROTOTYP:**
  - research, learn, goals, code und self_dev fragen an der Datenschleuse jetzt als `agent:<id>` mit ihrem Vertrag (`policy_engine.agent_scope`). Der Code-Spezialist fragt als `specialist-code`, nur für seinen Cloud-Aufruf.
  - Sie dürfen genau das, was vorher „trinity“ durfte. Der Vergleichstest prüft jeden Agenten gegen jede Schleusen-Einstellung, jeden Anbieter und jede Aufgabe.
  - Ein ausgeschalteter Agent bekommt nichts mehr hinaus, auch wenn sein Code noch läuft. Der Schalter gilt sofort, ohne Neustart.
  - Das Audit-Protokoll nennt den Agenten als Akteur (`agent:research` usw.) statt „trinity“.
  - Im Arbeitskontext darf nur research hinaus. Die Work-Workflows nutzen nur research, es fällt also nichts weg.
  - Tests: `test_agent_contracts.py` (neu, 10).
  - Prüfung: Backend 3736 bestanden (1 übersprungen), Electron 670 von 670, Dateiscan 0 Funde, Hashes vorher und nachher gleich, logs/audit.jsonl nicht angelegt.
- **Annahmen (Schritt 19):**
  - self_dev braucht im Vertrag nur die Freigabe für `data_change`. Dein ausdrücklicher Befehl zur Selbstentwicklung gilt als Freigabe für den Modellaufruf, wie bisher.
  - Trinitys eigenes Gespräch und der Eil-Spezialist (Groq) bleiben „trinity“. Sie sind kein eigener Agent.
  - Platzhalter wie `groq/*` gibt es nur in eingebauten Verträgen. Eigene Agenten (Schritt 20) nennen ihre Modelle einzeln.
  - research darf auch im Arbeitskontext arbeiten, weil die Work-Workflows darüber recherchieren.
  - Bei learn läuft die ganze Teilthemen-Recherche als learn, auch die Websuche darin.
- **Schritt 20, Eigene Agenten auf Knopfdruck und zeitgesteuert (27.3, 28.1), PROTOTYP:**
  - Eigene, aktive Agenten haben auf ihrer Karte ein Auftragsfeld und „Starten“ (WS `agent_op` mit `op: "run"`). Ein leeres Feld heißt: sein Ziel ist der Auftrag. Ein Lauf ist eine Aufgabe in der Aufgabenleiste (Typ „Eigener Agent“), höchstens einer je Agent.
  - Zeitplan im Formular: Uhrzeit und Wochentage (`schedule: {time, days}`). Kein Tag gewählt heißt jeden Tag. Ein Minuten-Takt (`agent_runner.tick`, APScheduler) startet den Lauf bis 5 Minuten nach dem Termin. Ein verpasster Termin wird nicht nachgeholt.
  - Der Agent ruft der Reihe nach die Modelle aus seinem Vertrag, bis eines antwortet. Lokal fragt er die Policy Engine als `model.local` (Stufe Lesen), in die Cloud durch die Datenschleuse als `agent:<id>`. Lokal sind nur qwen2.5:7b und llama3.1:8b erlaubt.
  - Steht die Stufe unter „Freigaben“, fragt die Aufgabe vorher (Wartepunkt aus Schritt 17). Nur ein klares „ja“ gibt frei, und nur für diesen Aufruf (`policy_engine.grant_scope`). Das Audit-Protokoll vermerkt „erteilt“. Andere Prüfungen wie die Wallet bleiben.
  - Grenzen aus dem Vertrag: Laufzeit, Wiederholungen, Kosten je Tag. „Testen“ und der Lauf fragen dieselbe Entscheidung (`agent_registry.model_probe`).
  - Das letzte Ergebnis steht auf der Karte (WS `agent_run`, `agent_runs`). Schalter: `agents.runs_enabled` (Standard an).
  - Sicherheitskern geändert mit deiner Freigabe „Agenten über Vertrag“: `policy_engine.py` (Version 2026-11-18.4, `model.local`, `grant_scope`).
  - Tests: `test_agent_runner.py` (neu, 23), `test_main_panels.py` (+1), `panels.test.js` (+1).
  - Prüfung: Backend 3760 bestanden (1 übersprungen), Electron 671 von 671, Dateiscan 0 Funde, Hashes vorher und nachher gleich, logs/audit.jsonl nicht angelegt.
- **Annahmen (Schritt 20):**
  - Ein Lauf nutzt noch keine Werkzeuge und kein Gedächtnis. Der Agent bekommt nur seinen Auftrag, keinen Vault-Inhalt.
  - Eigene Agenten laufen nur im persönlichen Kontext.
  - Fragt ein Lauf nach Zeitplan nach einer Freigabe und niemand antwortet, hört er nach 600 s auf (`tasks.question_timeout_seconds`). „nein“ oder eine unklare Antwort überspringt dieses Modell.
  - Die Tageskosten je Agent leben nur im Speicher (nach einem Neustart wieder 0). Sie werden vor dem Start geprüft, nicht mitten im Lauf.
  - Ein Lauf meldet sich nicht per Stimme. Das Ergebnis steht auf der Karte und unter Aufgaben.
  - Cloud-Läufe gelten an der Datenschleuse als Gespräch: Außer Groq braucht ein Anbieter `data_gate.allow_conversation`.
- **Schritt 21, Update-Kanäle, Vorversion und Backup vor dem Update (PE-6, 27.5, 27.6), PROTOTYP:**
  - Kanal unter Settings: `update.channel` stable (Standard) oder beta. Stabil liest wie bisher die Update-Adresse selbst, Beta die `latest-beta.json` im selben Ordner. `tools/make_setup.py --channel beta` baut `Trinity-Setup-<Datum>-beta.exe` und `latest-beta.json`.
  - Vorversion: Beim Bau wird die bisherige `latest.json` zur `previous.json` (`previous-beta.json`), nur wenn sie auf eine andere Setup-Datei zeigt. Settings → Updates zeigt „Zur Vorversion zurück“, wenn dort ein signierter, älterer Build liegt. Installiert wird nur nach Bestätigung (WS `update_install` mit `target: "previous"`). Fehlt die Datei oder ist sie nicht gültig signiert, gibt es keinen Knopf und keinen Fehler.
  - Backup vor dem Update: Vor jedem Setup-Start legt Trinity ein Backup an (`backup.create`, Kennung `vor-update`). Das stellt es zur Probe wieder her. Schlägt es fehl oder ist Backup aus, wird die geladene Datei gelöscht und nichts installiert. Schalter: `update.backup_before` (Standard an).
  - Fehlgeschlagene Updates: Vor dem Setup-Start schreibt Trinity `memory/update_pending.json`. Beim nächsten Start vergleicht `updater.settle_pending()` das mit der VERSION-Datei. Trinity meldet dann einmal „Update installiert“ oder „nicht abgeschlossen“, mit Backup-Name und dem Weg zurück. Danach steht das Ergebnis unter Settings → Updates.
  - Fehlercode T-601 (neuer Bereich T-6xx Installation und Updates, `docs/product/fehlercodes.md`) für ein nicht abgeschlossenes Update (`update_failed`). Die Erfolgsmeldung `update_installed` ist eine Bestätigung ohne Code.
  - Lizenzstatus unter Settings → Updates: „Apache 2.0, keine Lizenzprüfung“ (PE-1 bleibt offen, kein Lizenz-Code).
  - Sicherheitskern geändert mit deiner Freigabe „Updater“: `updater.py`. Ein Backup-Archiv stellt `update.*` nie wieder her.
  - Tests: `test_updater.py` (+6), `test_main.py` (+6), `test_setup_build.py` (+1), `test_error_codes.py` (T-6xx zugelassen), `file-access.test.js` (+1).
  - Prüfung: Backend 3773 bestanden (1 übersprungen), Electron 672 von 672, Dateiscan 0 Funde, Hashes vorher und nachher gleich, logs/audit.jsonl nicht angelegt.
- **Annahmen (Schritt 21):**
  - Die Vorversion steht in einer eigenen signierten `previous.json` neben der `latest.json`, nicht als Feld darin. So bleibt das Manifest-Format, und ältere Installationen lesen es weiter. Die alte Setup-Datei muss dafür an der Update-Adresse liegen bleiben. Hochladen bleibt deine Aufgabe.
  - Die erste Signatur (`signature`) deckt wie bisher nur Version, Build, Commit, Datei, Prüfsumme und Größe. Kanal und Vorgänger stehen seit dem Security-Review unter einer zweiten Signatur (`link_signature`). Geprüft werden sie nur für den Weg zurück, nicht für ein normales Update.
  - Zurück zur Vorversion lässt Dateien stehen, die nur die neuere Version hatte. Das Setup löscht beim Überinstallieren nichts. Einstellungen, Gedächtnis und Backups bleiben.
  - `update.bat` legt kein Backup an. Das macht nur das Update über Settings → Updates. Die Update-Marke schreibt auch `update.bat`.
  - Nicht gebaut: Kompatibilitätsprüfung für Erweiterungen, Änderungsnotizen, automatische Updates. Die ersten beiden und die tägliche Prüfung (ohne Installation) kamen mit Schritt 22.
- **Security-Review Schritt 21 (2026-11-21):**
  - Befund (mittel): Wer die Update-Adresse übernimmt, konnte jede alte, echt signierte Version als `previous.json` hinlegen. Settings → Updates hätte sie als Vorversion angeboten, also ein Downgrade auf eine Version mit bekannten Lücken.
  - Behoben: `tools/make_setup.py` schreibt `channel` und `previous_build` in die neue `latest.json` und signiert sie mit einer zweiten Signatur (`link_signature`). `updater.check()` bietet die Vorversion nur an, wenn diese Signatur gültig ist, der Kanal passt, die installierte Version die neueste ist und `previous.json` genau den genannten Build enthält.
  - Ältere Installationen lesen die neue `latest.json` weiter: Die erste Signatur ist unverändert, die neuen Felder ignorieren sie.
  - Grenze: Wer den Server hält, kann eine alte, echte `latest.json` erneut ausliefern und so Schritt für Schritt zurückgehen. Eine Untergrenze gegen Rückschritte gibt es nicht. Zurück geht es nur von der neuesten Version aus. Builds, die vor diesem Fix gebaut wurden, haben keine zweite Signatur und bieten keinen Weg zurück.
  - Tests: `test_updater.py` (+6, sechs Angriffsfälle), `test_setup_build.py` (+1, Vorgänger unter der zweiten Signatur).
  - Prüfung: Backend 3780 bestanden (1 übersprungen), Electron 672 von 672, Dateiscan 0 Funde, Hashes vorher und nachher gleich, logs/audit.jsonl nicht angelegt.
- **Bleibt offen:** PE-1 Lizenz (deine Geschäftsentscheidung), Enterprise und Government (26.1, 26.2), Linie S (zwei Wochen echte Nutzung), Update-Hosting (wo `latest.json` und die Setup-Dateien liegen).
- **Nächster Schritt:** Auftrag erledigt. Wiederholungstest im echten Setup: zwei Builds an eine Update-Adresse legen, aktualisieren und zurückgehen.

## Stand 2026-11-18, fünfter Auftrag (Policy Engine und Agentenverwaltung)

- **Dein Auftrag:** „Agentenverwaltung und Policy Engine kannst du bauen; mach den rest möglichst fertig sonnst pushe, merge und committe alles und mach fertig zum runterahren“. Das ist die Freigabe PE-2 und die Anweisung zum Merge nach `main`.
- **Schritt 13, Policy Engine mit Audit-Protokoll (ADR 0003; 18.1 bis 18.6, 30.1, 30.4; OE-13), PROTOTYP:**
  - `backend/services/policy_engine.py` (neu): `decide(PolicyRequest)` gibt `allow`, `ask` oder `deny` mit Grund, Regel und Policy-Version. Acht Stufen von Lesen bis Verwalten. Was die Engine nicht kennt, lehnt sie ab (Kontext, Stufe, Akteur, leere Aktion, kaputter Prüfschritt). Die strengste Antwort gewinnt.
  - Freigeben und Verwalten darf nur der Nutzer. Im Kontext Work geht nichts nach außen. Ein Agent darf nur, was sein Vertrag nennt (Stufen, Modelle, Werkzeuge, Gedächtnisbereiche, Kontexte), und nur, solange er aktiv ist.
  - Die bestehenden Prüfungen sind Prüfschritte mit unveränderter Logik: Datenschleuse (`gate_check`), Dateifreigaben (`file_check`), Wallet-Regeln (`from_wallet`).
  - Angeschlossen: `DataGate.apply` (jeder Cloud-Aufruf), Coding-Agent beim Öffnen und bei jeder Änderung, Wallet-Anfragen nur protokolliert (die Wallet-Regeln entscheiden weiter selbst).
  - Audit-Protokoll `logs/audit.jsonl`: eine Zeile je Entscheidung mit Zeit, Akteur, Kontext, Aufgabe, Aktion, Stufe, Ziel, Zweck, Datenklasse, Entscheidung, Regel, Policy-Version, Freigabe, Modell oder Werkzeug und Ergebnis. Nur Anhängen, keine Rotation (Regel 7), keine Inhalte, Pfade und Keys werden geschwärzt. Ein Fehler beim Schreiben ändert die Entscheidung nie.
  - Schutzliste der Selbstentwicklung um `policy_engine.py` und `file_access.py` erweitert.
  - Tests: `backend/tests/test_policy_engine.py` (64, neu): Tabelle je Stufe, Kontext und Akteur, Ablehnung alles Unbekannten, Agenten-Verträge, Audit-Felder ohne Geheimnisse, nur Anhängen. Der Vergleichstest für den Kontext Personal prüft 5 Schleusen-Einstellungen × alle Aufgabenarten × 6 Anbieter gegen die alte Logik und die Dateifreigaben samt Coding-Agent: gleiche Ergebnisse.
  - Prüfung: Backend 3689 bestanden (1 übersprungen), Dateiscan 0 Funde, Hash von `config/settings.json`, `logs/interactions.json`, `logs/tokens.json` und Vault vorher und nachher gleich, `logs/audit.jsonl` von den Tests nicht angelegt. Electron unverändert grün (Schritt 13 ändert kein Electron).
  - Gefundener Fehler: Der Vergleichstest für den Coding-Agenten erwartete zwei Audit-Zeilen, es sind drei. Auch das abgelehnte Öffnen ohne Freigabe wird protokolliert, das ist richtig so. Test angepasst.
- **Annahmen (Schritt 13):**
  - Die Schleuse fragt im Kontext Personal, weil die Modellwahl den HUD-Kontext noch nicht kennt (18.4 offen). Der Workflow-Pilot im Kontext Work läuft noch nicht über `decide`.
  - Die Policy Engine lässt sich nicht abschalten (Sicherheitskern). Die Schleuse bleibt über `data_gate.enabled` schaltbar, das Protokoll vermerkt dann `data_gate.off`.
  - Aufbewahrung des Audit-Protokolls im Kontext Personal: unbegrenzt, lesen darf nur der Nutzer (OE-13).
- **Schritt 14, Agentenverwaltung mit Agent Contract (27.3, 28.1), PROTOTYP:**
  - `backend/services/agent_registry.py` (neu): sechs eingebaute Agenten (Trinity, Recherche, Lernen, Ziele, Coding-Agent, Selbstentwicklung), nur lesbar, Status aus ihrem Feature-Schalter. Eigene Agenten mit Vertrag: Id, Version, Eigentümer, Herkunft, Zweck, Stufen, Modelle, Werkzeuge, Gedächtnisbereiche, Ein- und Ausgabeformat, Abnahme, Grenzen (Kosten, Laufzeit), Wiederholungen, Freigaben (`validate`).
  - Anlegen (startet pausiert), Bearbeiten mit bis zu 10 Versionen, Wiederherstellen, Aktivieren, Pausieren, Abschalten, Duplizieren, Exportieren und Importieren als JSON. „Testen“ fragt die Policy Engine je Stufe, Modell, Werkzeug und Gedächtnisbereich, ohne Audit-Zeile.
  - Jede Änderung läuft als Stufe Verwalten durch die Policy Engine und steht im Audit-Protokoll. Ein Agent oder Trinity kann keinen Vertrag ändern. Stufen, die der Vertrag unter „Freigaben“ nennt, fragen nach (`agent.approval`), ein Prüfschritt kann trotzdem ablehnen.
  - Panel Agenten (`electron/renderer/panel-agents.js`, Rail-Knopf, Hilfetext) mit den letzten 30 Audit-Zeilen. WS `agents_get`, `agent_save`, `agent_op`, `audit_get`. Einstellung `agents.enabled` (Standard an), `agents.custom`.
  - Schutzliste der Selbstentwicklung um `agent_registry.py` erweitert.
  - Tests: `backend/tests/test_agent_registry.py` (9, neu), `test_policy_engine.py` (+1, Freigabe im Vertrag), `test_main_panels.py` (+1, Panel speichert, testet und protokolliert über die Engine), Electron (Panel-Struktur, Hilfe).
  - Prüfung: Backend 3701 bestanden (1 übersprungen), Electron 666 von 666, Dateiscan 0 Funde, Hashes vorher und nachher gleich, `logs/audit.jsonl` von den Tests nicht angelegt.
  - Gefundener Fehler: Ein Test erwartete, dass der Agententest gar kein Audit-Protokoll anlegt. Anlegen und Statuswechsel davor protokollieren aber richtig. Der Test zählt jetzt die Zeilen vorher und nachher.
- **Annahmen (Schritt 14):**
  - Eingebaute Agenten beschreiben den Ist-Stand. Die Engine prüft sie noch nicht über ihren Vertrag, sie laufen wie bisher über ihre eigenen Prüfungen.
  - Eigene Agenten laufen noch nicht selbstständig. Der Vertrag und der Test zeigen, was sie dürften.
  - `agents.enabled` schaltet nur die Verwaltung ab. Die Policy Engine bleibt immer an. Das HUD handelt als Akteur `user`.
- **Schritt 15, Gedächtnis-Zugriff je Agent (PE-5, 27.2), PROTOTYP:**
  - `agent_registry.area_access`: je Gedächtnisbereich die Agenten, die ihn laut Vertrag lesen oder schreiben dürfen, mit Status. Der Memory Explorer (WS `memory_explore`) hängt die Liste an jede Kategorie. Das Memory-Panel zeigt unter der gewählten Kategorie „Zugriff laut Vertrag: …“ oder „Kein Agent hat laut Vertrag Zugriff auf diesen Bereich.“
  - Tests: `test_agent_registry.py` (+1), `test_main_panels.py` (Panel-Test um den Memory Explorer erweitert), Electron (Panel-Struktur).
  - Prüfung (ein Lauf für die Schritte 15 und 16, beide waren im Arbeitsbaum): Backend 3703 bestanden (1 übersprungen), Electron 667 von 667, Dateiscan 0 Funde, Hashes vorher und nachher gleich, `logs/audit.jsonl` nicht angelegt.
- **Annahme (Schritt 15):** Die Anzeige zeigt den Vertrag. Durchgesetzt wird er bei eigenen Agenten über die Policy Engine. Eingebaute Agenten greifen weiter über ihre bisherigen Wege auf das Gedächtnis zu.
- **Schritt 16, beteiligte Agenten je Aufgabe (27.4), PROTOTYP:**
  - `task_manager.record_usage` merkt sich jedes Modell, das eine Aufgabe ruft (höchstens 6). `TaskStatus.to_public` liefert `agents`: Trinity, den Agenten der Aufgabenart (`TASK_AGENTS`: Lernen, Recherche, Selbstentwicklung) und die Modelle. Die Details der Aufgabenleiste zeigen „Beteiligt: …“.
  - Tests: `test_task_usage.py` (+1, Namen gleich wie in `agent_registry`, dazu zwei Prüfungen in bestehenden Tests), `task-bar.test.js` (+1).
  - Prüfung: siehe Schritt 15.
- **Annahme (Schritt 16):** Aufgabenarten ohne eigenen Agenten (Datei-Analyse, Bild, Bildschirm, Projektion, Einlesen, gründlich nachdenken) führt Trinity selbst aus.
- **Sicherheitsprüfung nach dem Push (automatisch, 2 Hinweise):**
  - Policy Engine, behoben: Die Engine hat die Stufe geglaubt, die der Aufrufer mitschickt. So hätte ein Aufrufer `memory.write` als „Lesen“ anmelden können. Neu: `policy_engine.ACTION_LEVELS` legt für bekannte Aktionen genau eine Stufe fest, sonst `deny` mit `engine.level_mismatch`. Alle heutigen Aufrufer schicken schon die passende Stufe, darum ändert sich im Betrieb nichts. Test: `test_policy_engine.py` (+3, alle Aktionen × alle falschen Stufen × drei Akteure).
  - Backup, nicht geändert: Eine Wiederherstellung kann den Vault samt `identity.md` überschreiben. Sie läuft aber nur, wenn du sie im Panel bestätigst (`confirm: true`), und nur aus `outputs/backups/` mit geprüften sha256-Werten. Wer dort ein Zip ablegen kann, kann `identity.md` auch direkt ändern. Den Vault wiederherzustellen ist der Zweck dieser Funktion. Wenn du willst, kann `identity.md` künftig eine eigene Bestätigung bekommen.
- **Gefundener Fehler:** Nach dem Wechsel auf `main` und zurück lagen 101 Dateien mit CRLF im Arbeitsverzeichnis (`core.autocrlf=true`). Daran ist `setup-permissions.test.js` gescheitert, weil sein Muster nur LF kennt. Ein frischer Klon hätte denselben Fehler. Der Test gleicht die Zeilenenden jetzt vorher an.
- **Merge:** Auf deine Anweisung nach `main` gemerged (18.11., Fast-Forward, `main` = `feature/hud-nocturne-v6`).
- **Bleibt offen (nicht in diesem Auftrag):**
  - PE-1 Lizenz, PE-6 Update-Kanäle mit Rückkehr zur Vorversion (braucht die Wahl des Hostings).
  - Modellwahl nach HUD-Kontext (18.4). Der Workflow-Pilot im Kontext Work läuft noch nicht über `decide`.
  - Eingebaute Agenten werden noch nicht über ihren Vertrag geprüft. Eigene Agenten laufen noch nicht selbstständig.
  - Wiederholen nach Regel und Wartepunkt „fehlende Information“ (27.4). Enterprise und Government.
- **Nächster Schritt:** Keiner offen aus diesem Auftrag. Eine neue Sitzung beginnt mit deinen Punkten unter „Offen → Braucht dich“ oder einem neuen Auftrag.

## Stand 2026-11-17, vierter Auftrag (Zieldatei Abschnitte 26–34, Produktreife)

- **Dein Auftrag:** „ich habe neue punkte in die zieldatei hinzugefügt; wenn du sonst fertig bist arbeite die ab“. Gemeint ist die Ergänzung „Produktreife, Markteinführung, Qualität und kommerzielles Modell“ (Abschnitte 26 bis 34, Zeilen 2058 bis 2852). Die Zieldatei habe ich nicht geändert (Regel ⑦). Am 2026-11-18 habe ich deine Fassung auf deine ausdrückliche Erlaubnis committet („committe die letzten beiden noch du hast erlaubnis“), zusammen mit `.claude/settings.json`. `.claude/settings.local.json` bleibt lokal (globale Git-Ignore-Regel), `.claude/scheduled_tasks.lock` steht in `.gitignore`.
- **Schritt 1, Abgleich:** `docs/architecture/produktreife-abgleich.md`.
  - Kennzeichnung, Beleg und Lücke je Abschnitt, die P0-Liste (33.1) gegen die 1.0-Abnahme (7.1) und 6 offene Entscheidungen (PE-1 bis PE-6) mit Standardantwort.
  - P0-Lücken ohne Code: globaler Kill Switch (30.6), Backup und Wiederherstellung (27.5), Memory Explorer (27.2), Agentenverwaltung (27.3).
  - Reihenfolge nach 34.9: Kill Switch, dann Backup, dann Memory Explorer.
  - Agentenverwaltung und Policy Engine baue ich nicht. Sie gehören zum Sicherheitskern und brauchen deinen ausdrücklichen Auftrag (PE-2).
- **Annahmen:**
  - Enterprise (29), Government (26.2) und das Lizenzmodell (32) bekommen keinen Code. Personal kommt zuerst (26.1), die Lizenz ist offen (PE-1).
  - Neue Funktionen dieses Auftrags tragen PROTOTYP, bis alle sieben Punkte aus 33.5 belegt sind.
- **Schritt 2, globaler Kill Switch (30.6, PROTOTYP):**
  - Auslöser: „Stopp alles“, „Brich alles ab“, „Not-Aus“, „stop everything“ per Sprache, Chat oder Telegram, dazu der Knopf „Alles stoppen“ im HUD neben dem Senden-Knopf. Aufheben mit „weiter“ oder einem zweiten Klick.
  - Wirkung: Laufende Aufgaben, Workflows, Lernsitzungen, Code-Sitzungen und das Sprechen brechen ab. Offene Rückfragen der Code-Sitzung gelten als „nein“. Ziel-Prüfungen, Fugu-Vergleiche, Selbstentwicklung, Trainingslager, Codebase-Lernen und proaktive Meldungen starten nicht.
  - Erlaubt bleiben Gespräch, Merken, Wetter, Briefing, Builder, Bühne und Windows-Befehle. Alles andere (auch Intents aus Erweiterungen) antwortet „Ich bin gerade angehalten. Sag „weiter“, dann mache ich das.“ Das ist eine Erlaubt-Liste, keine Sperrliste.
  - Code: `TaskManager.halt()`/`release()`, `halt_command()` in `presence_service.py`, `stop_all()`/`resume_all()` und die Sperren in `backend/main.py`, `workflows.start_research`, Knopf in `index.html`/`hud-layout.js`/`app.js`. Tests: `backend/tests/test_kill_switch.py` (20) und `electron/test/hud-layout.test.js` (3 neu).
  - Prüfung: Backend 3552 bestanden (1 übersprungen), Electron 586, Dateiscan 0 Funde, Hash von `config/settings.json` und `logs/interactions.json` unverändert, Ollama lief nicht.
  - Gefundener Fehler: Drei bestehende Tests rufen Kern-Methoden mit einem Ersatzobjekt ohne TaskManager auf. Die Prüfung läuft jetzt über `_halted(core)` mit getattr.
- **Annahmen (Schritt 2):**
  - Der Haltezustand gilt nur zur Laufzeit. Ein Neustart ist ohnehin ein sicherer Zustand.
  - Nicht abbrechbare Aufgaben (Trainingslager, Datei-Analyse, Indexierung) laufen zu Ende. Trinity nennt sie in der Antwort.
  - „weiter“ hebt nur den Haltezustand auf. Abgebrochene Aufgaben starten nicht neu.
  - Entscheidungen im Panel (Zahlungsfreigabe, Telegram-Genehmigungen) bleiben Nutzerentscheidungen und sind nicht gesperrt. Wallet-Befehle per Sprache oder Chat sind gesperrt.
  - Keine Änderung an Cloud-Zugängen oder der Datenschleuse. Log-Aufbewahrung, Ablauf-Schleifen, Fugu-Training und der Wochen-Kostenbericht laufen weiter.
  - Solange Trinity angehalten ist, geht sie nicht in den Standby, weil der Leerlauf gesperrt ist.
  - Der gezielte Stopp einzelner Aufgaben existiert schon (Steuerbefehle der Presence-Schicht, Abbruch in der Aufgabenleiste).
- **Schritt 3, Backup, Export und Wiederherstellung (27.5, PROTOTYP):**
  - Im HUD unter **Privacy → Backup und Wiederherstellung**: Bereiche wählen (Vault, Trinity-Zustand, Einstellungen ohne Keys, Erweiterungen, App-Liste und Aussprache), Backup erstellen, prüfen, wiederherstellen. Das Gesprächsprotokoll nur auf Wunsch und nur als Export.
  - Archiv: ZIP unter `outputs/backups/` mit `manifest.json` (Format, Version, Bereiche, sha256 und Größe je Datei, übersprungene Dateien mit Grund). Format und Grenzen: `docs/product/backup-format.md`.
  - Keine Geheimnisse: Die Einstellungen werden bereinigt (Keys, Token, PIN, WebAuthn, Keystore-Verweise). Danach sucht ein Lecktest das ganze Archiv nach den echten Geheimniswerten (Keystore, Dashboard-PIN, WS-Token) und nach Key-Mustern. Bei einem Treffer wird das Archiv verworfen, gemeldet wird nur der Pfad.
  - Prüfen: sichere Pfade (kein `..`, kein absoluter Pfad, kein Laufwerk, keine Verknüpfung, nur bekannte Bereiche), Manifest und Archiv deckungsgleich, Entpacken in einen leeren Ordner und Nachrechnen jeder Prüfsumme. Jedes neue Backup wird so sofort geprüft, ein fehlerhaftes gelöscht.
  - Wiederherstellen: nur nach Rückfrage im Panel (`confirm: true`), vorher Prüfung, dann automatisch ein Sicherheits-Backup des jetzigen Stands. Dateien werden überschrieben, nie gelöscht. Aus den Einstellungen kommen nur die Panel-Schalter mit gültigem Wert zurück (Security-Fix unten), nie Datenschleuse, Freigaben, Anbieter, Keys, Wallet, Dashboard oder Programmpfade. Danach lädt der Gedächtnis-Abruf neu, und Trinity bittet um einen Neustart.
  - Code: `backend/services/backup.py` (neu), WS-Befehle `backup_list`/`backup_create`/`backup_check`/`backup_restore` in `backend/main.py`, Panel in `electron/renderer/panels.js`, Schalter `backup.enabled` in `config/settings.example.json`. Tests: `backend/tests/test_backup.py` (17, darunter Umzug A→B ohne Geheimnisse, Lecktest mit echtem Wert und mit Mustern, 9 Manipulationen wie Zip-Slip, falscher Hash und Verknüpfung) und `electron/test/panels.test.js` (1 neu).
  - Prüfung: Backend 3569 bestanden (1 übersprungen), Electron 587/587, Dateiscan 0 Funde, Hash von `config/settings.json` und `logs/interactions.json` vorher und nachher gleich, `outputs/backups/` im echten Repo nicht angelegt (und per `.gitignore` ausgeschlossen), kein Ollama-Modell geladen.
  - Gefundener Fehler: Ein Hintergrund-Befehl zum Einbau in `main.py` hing, weil `cat >` auf Eingabe wartete. Der Panel-Vertragstest fiel deshalb (kein Handler für `backup_create`). Neu eingebaut über ein Skript, danach grün.
- **Annahmen (Schritt 3):**
  - „Regelmäßig automatisiert“ (27.5) heißt hier: Probe nach jedem Erstellen. Ein Zeitplan und das Löschen alter Backups fehlen bewusst, damit nichts ungefragt Platz frisst oder verschwindet.
  - Der Wiederherstellungstest vor einer Versionsmigration gehört in `updater.py`. Das ist Sicherheitskern (Regel ⑦), deshalb offen.
  - Keys werden ausgeschlossen, nicht verschlüsselt mitgenommen (27.5 erlaubt beides, PE-3). Nach einem Umzug trägst du Keys und PIN neu ein.
  - Ausgeschlossen sind auch `.obsidian` (Plugins legen dort teils Keys ab), Arbeitsdaten des Work-Kontexts (`trinity-work`, Kontext-Trennung), Selbstentwicklungs-Zustand (`optimize_queue.json`, `versions/`) und `dashboard_groups.json` (Code-Zuordnung, kein Nutzerinhalt).
  - `apps.json` wird nur exportiert, nie zurückgespielt (Security-Fix unten). Nach einem Umzug trägst du eigene Apps neu ein.
  - Backup und Wiederherstellen sind beim Kill Switch nicht gesperrt: sie sichern Daten, statt Arbeit zu starten.
  - Fremdes Backup: die ZIP-Datei in `outputs/backups/` kopieren, dann steht sie in der Liste. Kein Datei-Dialog, damit das Backend keine frei wählbaren Pfade liest.
- **Security-Fix zu Schritt 3 (Review 2026-11-17):** Drei Lücken beim Wiederherstellen eines fremden oder manipulierten Archivs geschlossen.
  - Einstellungen: Zurück kommen nur noch die Panel-Schalter (`PANEL_SETTINGS`) mit gültigem Wert. Die Prüfung ist dieselbe wie bei `settings_update` (neu `panel_setting_value`, `panel_settings_patch` in `backend/main.py`). Vorher kamen ganze Abschnitte zurück, darunter `apps.browser` und `shell.quick_access` mit frei wählbaren Programmpfaden. Ungültige Werte meldet die Antwort unter `settings_rejected`. Ohne Filter schreibt der Dienst keine Einstellungen.
  - `config/apps.json` (Programmpfade, die Trinity startet) wird nur noch exportiert und unter `not_restored` gemeldet. `pronunciation_map.json` kommt weiter zurück.
  - Versteckte Pfade: Ordner und Dateien mit führendem Punkt außer `.archiv` (Ziele-Archiv) landen weder im Backup, noch besteht ein Archiv mit ihnen die Prüfung (Groß- und Kleinschreibung egal). Vorher hätte ein Archiv z. B. `vault/.obsidian/plugins/…/main.js` oder einen Git-Hook unter `extensions/…/.git/hooks/` ablegen können.
  - Bewusst so gelassen: Panel-Schalter, die etwas einschalten (z. B. Web-Recherche, eine https-Update-Adresse), kommen mit zurück. Das ist dieselbe Vertrauensstufe wie das Panel, und die Wiederherstellung braucht deine Bestätigung. Steht in `docs/product/backup-format.md`.
  - Panel: Die Rückfrage nennt die Grenzen, die Meldung nach dem Wiederherstellen zählt die Einstellungen und nennt, was nicht zurückkam.
  - Tests: `backend/tests/test_backup.py` jetzt 33 (neu: Pfadregeln mit 12 Fällen, Panel-Filter, Wiederherstellen ohne Filter, 2 Manipulationen mit Obsidian-Plugin und Git-Hook; der Umzug A→B prüft Browser-Pfad, `shell.quick_access` und `apps.json`).
  - Prüfung: Backend 3585 grün (1 übersprungen), Electron 587 grün, Dateiscan 0 Funde, Hash von `config/settings.json` und `logs/interactions.json` vorher und nachher gleich, kein Ollama-Modell geladen.
  - Gefundener Fehler: Ein `sed -i` in Git Bash hat in `backend/main.py` alle CRLF in LF verwandelt. Per Skript zurückgesetzt, der Diff zeigt nur die echten Zeilen.
- **Security-Fix 2 zu Schritt 3 (zweites Review 2026-11-17):** Zwei Lücken beim Wiederherstellen eines fremden Archivs geschlossen.
  - Windows-Kurznamen (8.3): Ein Pfad wie `vault/OBSIDI~1/plugins/…/main.js` bestand die Prüfung, weil er nicht mit einem Punkt beginnt, Windows ihn aber auf `.obsidian` auflöst. Jetzt fällt jeder Pfadteil mit `~` plus Ziffer durch. Zusätzlich prüft `_apply` den aufgelösten Zielpfad noch einmal auf versteckte Ordner. Auf diesem PC ist die Kurznamen-Erzeugung im Temp-Laufwerk abgeschaltet, der Angriff war hier nicht nachstellbar; der Test prüft die Pfadregel.
  - Ein-Schalter: Ein Archiv konnte Web-Recherche, Cloud, Fernzugriff, Erweiterungen oder eine eigene https-Update-Adresse einschalten. Jetzt kommen Schalter nur als „aus“ zurück, ausgenommen reine Darstellung (`layout.`, `ui.`, `appearance.`, `response.two_stage_enabled`, `llm.streaming_enabled`; `RESTORE_ON_ALLOWED` in `backend/main.py`). `update.url` kommt nie zurück. Beides steht unter `settings_rejected`.
  - Damit gilt der Punkt „Bewusst so gelassen: Panel-Schalter, die etwas einschalten, kommen mit zurück“ aus dem ersten Fix nicht mehr.
  - Panel: Rückfrage und Meldung nennen die nicht übernommenen Einstellungen. `docs/product/backup-format.md` ist angepasst.
  - Tests: `backend/tests/test_backup.py` jetzt 35 (neu: Kurzname, `~` ohne Ziffer bleibt erlaubt; Panel-Filter mit Web-Recherche an, Fernzugriff aus, Update-Adresse, Darstellungs-Schalter).
  - Prüfung: Backend 3587 grün (1 übersprungen), Electron 587 grün, Dateiscan 0 Funde, Hash von `config/settings.json` und `logs/interactions.json` unverändert, kein Modell geladen.
- **Schritt 4, Memory Explorer (27.2, PROTOTYP, 2026-11-18):**
  - Im HUD-Panel **Memory**: Suche (Enter oder Knopf), Filter nach Ordner, Liste der Notizen mit Art (temporär, projektbezogen, langfristig), Herkunft, Erstellt- und Änderungsdatum, „fließt ein: immer / bei Rückfragen zu früheren Tagen / in ihrer Funktion / nein“ und Lesen. Dazu jeder Fakt einzeln mit Herkunft, Zeitpunkt und Hinweisen (doppelt, möglicher Widerspruch über gemeinsame Wortstämme wie im Schlaf, vielleicht veraltet bei Zeitwörtern, vergangenen Jahreszahlen außer Geburtsangaben oder Einträgen älter als ein Jahr).
  - Fakten korrigieren: nur die eine Zeile ändert sich, alles andere in der Fakten-Datei bleibt. Herkunft danach „von dir im Memory Explorer korrigiert“.
  - Löschen: nur nach Rückfrage im Panel (`confirm: true`), nur in Sessions, Projekte, Entscheidungen, FAQs, research und Schlaf, ganze Ordner oder einzelne Notizen, und einzelne Fakten. Nie `identity.md` (Sicherheitskern), nie die laufende Sitzung (`HEUTE*` in jeder Schreibweise), nie die Vault-Wurzel oder Ordner, die eine Funktion verwaltet (Ziele, Skills, Kontakte, Workflows, Finanzen). Pfade nur relativ, nur `.md`, nie versteckt, nie außerhalb des Vaults, geprüft auch auf dem aufgelösten Pfad. Gelöschte Notizen fallen sofort aus dem Vektor-Index (`MemoryRecall.forget`).
  - Schlafbericht: Eine Korrektur der Nacht, deren Rücknahme einen hier gelöschten oder korrigierten Fakt zurückbrächte, gilt als erledigt. Das Schlaf-Panel zeigt „im Memory Explorer geändert“ statt „Rückgängig“.
  - Herkunft: `MemoryService.append_fact(fact, source)` schreibt sie nach `Fakten/trinity-herkunft.json` (Schlüssel ist ein Hash des Fakts, kein Inhalt; „Merke dir“, automatisch, Einrichtung, Korrektur). Fakten und Herkunft teilen sich eine Sperre (`facts_lock`).
  - Code: `backend/services/memory_explorer.py` (neu), `memory_service.py`, `memory_recall.py`, `setup_profile.py`, WS `memory_explore`/`memory_note_read`/`memory_change` in `backend/main.py`, Panel in `electron/renderer/panels.js`, Anzeige in `panel-sleep.js`, Schalter `memory_explorer.enabled` in `config/settings.example.json`. Tests: `backend/tests/test_memory_explorer.py` (11, darunter Pfadregeln mit 12 Fällen, Löschen ohne Bestätigung, `heute.md`/`HEUTE.md`, Ordner löschen ohne laufende Sitzung, Rücknahme im Schlaf nach dem Löschen, Index nach dem Löschen leer) und `electron/test/panels.test.js` (1 neu).
  - Prüfung: Backend 3599 grün (1 übersprungen), Electron 588 grün, Dateiscan 0 Funde, Hash von `config/settings.json` und `logs/interactions.json` vorher und nachher gleich, Hash der Dateiliste des echten Vaults vorher und nachher gleich, kein Ollama-Modell geladen.
- **Annahmen (Schritt 4):**
  - Schutz wie bei `backup_restore`: WS-Token und Origin-Prüfung. Dashboard und Connect erreichen die Panel-Befehle nicht. Der Kill Switch sperrt den Explorer nicht, denn Korrigieren und Löschen sind Entscheidungen des Nutzers.
  - Herkunft gibt es nur für Fakten ab dem 18.11.2026. Ältere stehen als „unbekannt (vor dem 18.11.2026)“.
  - Die Herkunfts-Datei ist JSON im Vault. Sie enthält nur Quelle und Zeit je Hash, keinen Fakt-Text, und verstößt damit nicht gegen „nie rohe JSON-Dateien für Inhalte“.
  - „Soweit technisch möglich“ (27.2): Kopien in Sitzungsprotokollen, Schlafberichten, `logs/interactions.json`, Backups und `memory/sleep_backups` bleiben. Die Rückfrage und die Antwort nennen sie. Ein gelöschter Fakt kann über ein altes Sitzungsprotokoll in der Erinnerung an frühere Tage wieder auftauchen, bis du die Sitzung ebenfalls löschst.
  - Nicht gebaut: Zugriff je Agent (PE-5, hängt an der Policy Engine, Sicherheitskern), eigener Export (Privacy → Backup deckt ihn ab).
- **Gefundener Fehler (Schritt 4, älter als der Explorer):** Der Schlaf schrieb die Fakten-Datei aus dem Stand vom Beginn der Nacht zurück. Was während der langen Modellrunde dazukam, ging verloren: ein „Merke dir“ und jetzt auch eine Korrektur im Memory Explorer, denn Panel-Nachrichten wecken Trinity nicht. Jetzt schreibt `sleep_review.run` unter `facts_lock` und nur, wenn die Datei noch dem Anfangsstand entspricht. Sonst gilt der neue Stand, die Korrekturen der Nacht entfallen und der Schlafbericht sagt das. Die Rücknahme (`undo`) läuft ebenfalls unter der Sperre. Test: `test_sleep_never_overwrites_facts_changed_while_it_ran` in `backend/tests/test_day_cycle.py`.
- **Annahme (kleine Lücken):** Der Abgleich hatte Plattenprüfung, Funktionstest im Setup, Fehlercodes und Kosten je Aufgabe auf einen späteren Auftrag geschoben, „wenn die P0-Lücken geschlossen sind“. Nach den Schritten 2 bis 4 hängen alle übrigen P0-Lücken an deinen Entscheidungen (PE-2, PE-6) oder am Sicherheitskern. Deshalb gehören die vier kleinen Lücken in diesen Auftrag, je ein Schritt (5 bis 8). Berechtigungen als Setup-Schritt (27.1 Punkt 9) und der Aufgaben-Zustand „blockiert“ bleiben offen.
- **Schritt 5, Plattenprüfung im Setup (27.1 Punkt 2, 2026-11-18):**
  - `backend/services/hardware.py`: `_disk_free_gb` misst den freien Platz auf dem Laufwerk, auf das Ollama Modelle lädt (`OLLAMA_MODELS`, sonst `~/.ollama/models`; fehlt der Ordner noch, zählt der nächste vorhandene Elternordner; nicht lesbar heißt unbekannt, kein Absturz). `detect()` liefert ihn als `disk_free_gb`, `no_space` markiert in Empfehlung und Auswahl-Liste jedes noch nicht geladene Modell, dessen Download samt 2 GB Reserve nicht mehr passt.
  - Setup (`electron/renderer/setup.js`): „Freier Platz für Modelle: … GB“ neben Grafikkarte und Arbeitsspeicher, Hinweis „zu wenig freier Platz auf der Festplatte“ am Modell. Dasselbe im Models-Panel (`panel-models.js`).
  - Laden bleibt möglich (der Hinweis sperrt nicht), denn die Größen sind Richtwerte. Scheitert der Download am Platz, meldet Ollama den Fehler wie bisher.
  - Test: `test_free_disk_space_counts_the_models_drive_and_warns_before_a_download` in `backend/tests/test_hardware.py` (Elternordner, Lesefehler, Reserve, schon geladen, unbekannt). Auf diesem PC gemessen: 225.5 GB frei.
  - Prüfung: Backend 3600 bestanden, 1 übersprungen; Electron 588 bestanden; Dateiscan 0 Funde; Hash der echten settings.json vorher und nachher gleich.
- **Schritt 6, Funktionstest am Ende des Setups (27.1 Punkt 10, 2026-11-18):**
  - Ablauf: Nach „Fertig“ speichert das Setup wie bisher, startet das Backend neu und wartet, bis es wieder verbunden ist (Verbindungszähler, höchstens 60 s). Dann blendet es die Schritte aus und zeigt „Funktionstest“. Das Backend prüft (`function_test`, höchstens 150 s Wartezeit im Setup) und das Setup zeigt jede Prüfung mit ✓, ✗ oder – und einem Hinweis. Ein zweites „Fertig“ schließt.
  - Prüfungen (`backend/services/function_test.py`): Ollama erreichbar, Hauptmodell installiert und antwortet auf eine kurze Frage (ein Aufruf, höchstens 8 Token, 120 s, weil der erste Aufruf das Modell lädt), Stimme geladen (`TTSService.engine_ready`), Mikrofon da, Gedächtnis-Ordner vorhanden.
  - „Bereit“ heißt: Ollama, Hauptmodell und Gedächtnis gehen. Stimme und Mikrofon sind freiwillig, Schreiben geht immer. Ein Fehler nennt den Grund (nicht geladen, Zeitüberschreitung, Arbeitsspeicher, leere Antwort) und was zu tun ist.
  - Kein Cloud-Aufruf, kein zweites Modell (16 GB RAM), kein Pfad in der Antwort. XTTS wird nicht geladen (dauert zu lange), die Prüfung steht dann als „nicht geprüft“.
  - Rückfall: Kein Neustart innerhalb von 60 s, keine Antwort oder Schalter aus, dann schließt das Setup wie bisher. Schalter `setup.function_test` (Regel 9).
  - Code: `backend/services/function_test.py` (neu), `tts_service.py` (`engine_ready`), WS `function_test` und `_mic_ok` in `backend/main.py`, `electron/renderer/setup.html` und `setup.js`, `config/settings.example.json`. Tests: `backend/tests/test_function_test.py` (5, neu), je 1 neu in `test_main_panels.py`, `test_tts_service.py` und `electron/test/setup-wizard.test.js`, dazu `electron/test/syntax.test.js` (56, neu).
  - Prüfung: Backend 3607 bestanden, 1 übersprungen; Electron 645 bestanden; Dateiscan 0 Funde; Hash von `config/settings.json`, `logs/interactions.json` und der Dateiliste des echten Vaults vorher und nachher gleich; kein Ollama-Modell geladen.
- **Gefundener Fehler (Schritt 6, im eigenen Entwurf):** `finish()` in `setup.js` hatte zweimal `const result`. Das ist ein Syntaxfehler, der das ganze Setup lahmlegt, und die Electron-Tests prüfen den Quelltext nur als Text. Gefunden mit einem Parse-Lauf in node, vor dem Commit behoben. Neu: `electron/test/syntax.test.js` parst jede Datei in `electron/` und `electron/renderer/` (nur parsen, nichts ausführen). Gegenprobe: Mit dem doppelten `const` schlägt der Test fehl.
- **Annahmen (Schritt 6):**
  - Eine kurze Frage an das Hauptmodell reicht als Beweis „antwortet“. Weitere Rollen (Entscheidungen, Vision) prüft der Test nicht, sonst lägen zwei Modelle im Speicher.
  - Der Ablauf im Setup-Fenster lief nicht live, denn das echte Trinity wird hier nicht gestartet. Abgedeckt durch Quelltext-Tests, den Syntax-Test und den Backend-Test des WS-Befehls.
- **Schritt 7, Fehlercodes mit Lösungshinweis (27.7, 2026-11-18):**
  - Feste Codes T-101 bis T-501 in `backend/services/error_codes.py`, gruppiert nach Bereich: T-1xx Einstellungen und Schlüssel, T-2xx lokale Modelle, T-3xx Arbeitsspeicher und Leistung, T-4xx Mikrofon und Stimme, T-5xx Kosten. Jeder Code hat einen Lösungshinweis.
  - `TrinityCore.notice()` hängt bei einer Störung `error_code` und `fix` an die Meldung. Der Chat zeigt beides als Klartext unter der Meldung, den Code in Geist Mono. Der interne Code bleibt unsichtbar.
  - Das Diagnose-Paket enthält `fehlercodes.json`: nur Code, Stufe und Zeitpunkt der letzten Meldungen, kein Meldungstext (keine Namen, Beträge oder Zahlungscodes).
  - Nutzer-Doku: `docs/product/fehlercodes.md`. Schalter `notices.error_codes` (Regel 9, Standard an).
  - Tests: `backend/tests/test_error_codes.py` (4, neu). Ein statischer Abgleich prüft, dass jede Störungsmeldung im Backend einen Code hat, kein Code verwaist ist und die Doku genau die Codes der Tabelle nennt. Dazu je 1 neu in `test_main.py`, `test_diagnostics_service.py` und `electron/test/connection-state.test.js`.
  - Prüfung: Backend 3612 bestanden, 1 übersprungen, 1 fehlgeschlagen (siehe unten, danach einzeln grün: 16 bestanden); Electron 646 bestanden; Dateiscan 0 Funde; Hash von `config/settings.json`, `logs/interactions.json` und der Dateiliste des echten Vaults vorher und nachher gleich.
- **Gefundener Fehler (Schritt 7, im eigenen Entwurf):** Im neuen Electron-Test stand statt `\b` ein Steuerzeichen 0x08 (Backspace). Die Prüfung „interner Code nie im Chat“ lief dadurch ins Leere. Der Dateiscan hat es gefunden, vor dem Commit behoben. Außerdem verglich `test_prefs_set_validates_and_writes_isolated_settings` in `backend/tests/test_notices_e7.py` den ganzen `notices`-Block; der Test erwartet jetzt, dass `error_codes` beim Speichern der Meldungs-Einstellungen erhalten bleibt. Wegen Sitzungsende (Nutzer-Anweisung) lief die volle Backend-Suite danach nicht noch einmal, nur die geänderte Testdatei.
- **Annahmen (Schritt 7):**
  - Bestätigungen (Ollama wieder da, Mikrofon erkannt, kalibriert), Hinweise und Rückfragen zu Zahlungen bekommen keinen Code.
  - Das Panel Meldungen zeigt keinen Code, nur der Chat.
  - Ein Code wird nie neu vergeben, auch wenn eine Meldung wegfällt.
  - Kontextbezogene Hilfe je Panel (27.7) ist noch offen.
- **Schritt 8, Kosten je Aufgabe (27.4, 2026-11-18), PROTOTYP:**
  - `TaskStatus` in `backend/services/task_manager.py` hat `tokens` und `cost_usd`, `to_public` gibt beide aus (Kosten auf 6 Stellen gerundet).
  - `task_manager.record_usage(tokens, cost_usd)` addiert unter einer Sperre auf die laufende Aufgabe und gibt deren `task_id` zurück. Ohne Aufgabe bucht sie nichts.
  - `token_log.log_usage` ruft `record_usage` auf und schreibt die `task_id` in den Eintrag in `logs/tokens.json`. Das ist die eine Stelle für alle vier Aufrufer: `cloud_llm_service.py`, `colibri_service.py`, `llm_service.py`, `local_llm_service.py`. Ein Fehler beim Buchen stört das Log nie (Regel 4).
  - Eigene ContextVar `_usage_target` statt `_current_task`: `current_task_id()` bleibt in Executor-Threads `None` wie bisher. Daran hängen `main.py` (`in_task`), `fugu_coordinator.py` und die Checkpoint-Helfer.
  - `run_in_executor(None, …)` gibt den Kontext nicht weiter (41 Stellen, u. a. `main._in_executor`). Darum setzt `main_async` direkt nach `get_running_loop()` `UsageExecutor` als Standard-Executor. Er gibt nur diese eine Variable an den Worker weiter.
  - HUD: Die Details der Aufgabenleiste zeigen „12.345 Tokens · 0,0123 $“ bzw. „kostenlos“ bei lokalen und Gratis-Aufrufen. Ohne Modellaufruf erscheint nichts.
  - Tests: `backend/tests/test_task_usage.py` (6, neu): ohne Aufgabe, Thread-Aufgabe, `track`, Coroutine mit `run_in_executor(None, …)`, `UsageExecutor` direkt und ein Buchungsfehler. Dazu 1 neu in `electron/test/task-bar.test.js`.
  - Grenze: Arbeit in eigenen `threading.Thread` außerhalb des TaskManagers und in eigenen Executor-Instanzen wird keiner Aufgabe zugeordnet. Eigene Instanzen gibt es im Backend derzeit keine. `data_gate.py` ist unverändert.
  - Prüfung: Backend 3619 bestanden, 1 übersprungen (5:00 min). Electron 647 bestanden. Dateiscan 0 Funde. Hashes von `config/settings.json`, `logs/interactions.json`, `logs/tokens.json` und der Vault-Liste unverändert.
- **Schritt 9, Aufgaben-Zustand „blockiert“ (27.4, 2026-11-18), PROTOTYP:**
  - `backend/services/task_manager.py`: neuer Zustand `BLOCKED` („blocked“), zählt zu `ACTIVE_STATES`. `block_task(task_id, reason)` geht nur aus „läuft“, `unblock_task` nur zurück nach „läuft“. Beide schreiben eine Meldung („Blockiert: …“, „Geht weiter.“), loggen und melden die Ereignisse `blocked`/`unblocked` an die Zuhörer.
  - Wartepunkt im Worker: `with task_manager.blocked("Grund"):`. Ohne laufende Aufgabe hat das keine Wirkung. Es funktioniert auch im Executor-Thread, über dieselbe ContextVar wie die Kosten je Aufgabe (Schritt 8).
  - Erster echter Wartepunkt: das Rate-Limit (HTTP 429) in `web_search_service.py` `_api_get`. Grund z. B. „Rate-Limit von de.wikipedia.org, warte 1 s“, höchstens 3 s je Versuch.
  - Während „blockiert“: Abbrechen geht, Pause nicht (`pausable` ist dann `false`). Ein Abbruch greift am nächsten Checkpoint nach dem Warten.
  - HUD: Die Aufgabenleiste zeigt „blockiert“ statt der Restzeit, die Zeile ist gedimmt wie bei „pausiert“. Die Details zeigen „Wartet: <Grund>“.
  - Ambient Display: zeigt blockierte Aufgaben mit an. Der Filter nutzt jetzt `TrinityTaskBar.format(t).active`, damit HUD und Display dieselbe Liste haben.
  - Presence-Sätze sagen „(blockiert)“ ohne Grund. Dieser Satz darf auch zu Groq, der Grund enthält Hostnamen.
  - Tests: `backend/tests/test_task_blocked.py` (6, neu): ohne Aufgabe, nur aus dem richtigen Zustand, Thread-Aufgabe vorher/nachher mit Ereignissen und Meldungen, Abbruch während des Wartens, 429 der Websuche in einer Aufgabe, Grund gekürzt und nie leer. Dazu 1 neu in `electron/test/task-bar.test.js`.
  - Grenzen:
    - Die Inbox zeigt „blockiert“ nicht. Kurze Wartezeiten von 1 bis 3 s würden dort nur flackern.
    - Workflows bekommen keinen Übergang. `workflows.py` überspringt unbekannte Ereignisse schon heute.
    - Der Sprachbefehl „Pause“ antwortet bei einer blockierten Aufgabe „lässt sich nicht pausieren“.
    - Einen Wartepunkt „fehlende Information“ gibt es noch nicht. Bisher fragt keine Aufgabe mitten im Lauf nach.
    - Der Wartepunkt der Prüfung vor der Genehmigung (`challenge_service.py`) gehört zum Sicherheitskern und bleibt unverändert.
  - Prüfung: Backend 3625 bestanden, 1 übersprungen. Electron 648 bestanden. Dateiscan 0 Funde. Hashes von `config/settings.json`, `logs/interactions.json`, `logs/tokens.json` und der Vault-Liste unverändert.
- **Schritt 10, Hilfe je Panel (27.7, 2026-11-18), PROTOTYP:**
  - `electron/renderer/panel-help.js` (neu): kurzer Hilfetext für jedes der 17 Panels der Leiste, höchstens drei Sätze. Jeder Text ist gegen den Panel-Code geprüft, z. B. „Dateizugriff“ steht unter Einstellungen und nicht unter Datenschutz, Ruhezeiten halten nur Ziel-Nachrichten an Telegram zurück, Verbindungen zu Trinity anderer Personen sind als „geplant“ beschrieben.
  - Kopf des Seitenpanels: neuer „?“-Knopf vor dem Schließen-Knopf (`aria-expanded`). `panels.js` blendet ihn nur ein, wenn das Panel einen Text hat. Der Text liegt zwischen Kopf und Inhalt, deshalb verschwindet er nicht, wenn das Panel seinen Inhalt neu aufbaut. Panelwechsel und Schließen klappen ihn zu.
  - Der Text wird nur als `textContent` gesetzt, nie als HTML.
  - Annahme: kein eigener Schalter in `settings.json`. Die Hilfe erscheint nur auf Klick und ändert sonst nichts (Regel 9 sinngemäß erfüllt).
  - Tests: `electron/test/panel-help.test.js` (6, neu). Er prüft: jedes Panel der Leiste hat einen Text und es gibt keinen ohne Panel, höchstens drei Sätze, keine Auszeichnung, unbekannte Namen geben einen leeren Text, kein innerHTML, Knopf und Skript an der richtigen Stelle. Dazu kam eine Prüfung im echten Fenster ohne Backend (Offscreen-Electron): Öffnen, Zuklappen, Panelwechsel und Schließen verhalten sich wie beschrieben. Auf dem Bild steht der Text über dem Models-Panel.
  - Prüfung: Backend 3625 bestanden, 1 übersprungen. Electron 655 bestanden. Dateiscan 0 Funde. Hashes von `config/settings.json`, `logs/interactions.json`, `logs/tokens.json` und der Vault-Liste unverändert.
- **Schritt 11, Berechtigungen als Setup-Schritt (27.1 Punkt 9, 2026-11-18), PROTOTYP:**
  - Neuer Setup-Schritt `permissions` zwischen Cloud-Schlüssel und Wallet (`electron/setup-logic.js`, `renderer/setup.html`, `renderer/setup.js`). Er erscheint nur bei einer frischen Installation, wie das Wallet. Von selbst öffnet er den Assistenten nie, später gibt es ihn über „Einrichtung öffnen“.
  - Dateien: Ordner gibt der Schritt nur lesend und ohne Cloud frei, über die vorhandene WS-Schnittstelle `file_access_get`/`file_access_add`/`file_access_remove`. Geprüft wird im Backend (`backend/services/file_access.py`), z. B. lehnt es ein ganzes Laufwerk ab. Es gibt keinen neuen Schreibweg in die Einstellungen, der Abschluss des Assistenten schreibt keine Freigaben. Ändern und Cloud stellt man später je Ordner unter Settings → Dateizugriff ein.
  - Programme und Integrationen erklärt der Schritt nur, denn eigene Schalter dafür gibt es nicht. Die Hinweise sind gegen den Code geprüft: die Fenstersteuerung kann nicht löschen oder formatieren, Telegram und Add-ons sind ab Werk aus, Web-Dashboard und Trinity Connect hören ab Werk nur auf 127.0.0.1.
  - Annahme: kein eigener Schalter in `settings.json`. Der Schritt schaltet nichts ein und lässt sich überspringen.
  - README: die Liste des Einrichtungsassistenten nennt jetzt neun Schritte, mit Berechtigungen und dem bisher fehlenden Wallet.
  - Tests: `electron/test/setup-permissions.test.js` (6, neu) und der angepasste Erststart-Test in `setup-wizard.test.js`. Geprüft werden Reihenfolge, Einzelschritt, kein `file_access` im Abschluss, keine Schalter im Abschnitt, Freigabe nur mit `write: false, cloud: false`, Anzeige nur über `textContent` und die Hinweise gegen den Code. Dazu kam eine Prüfung im echten Fenster ohne Backend (Offscreen-Electron mit Attrappe statt WebSocket): Fokus im Pfadfeld, Fehlermeldung lässt die Eingabe stehen, Erfolg leert sie, Freigeben und Entziehen aktualisieren die Liste, keine Konsolenfehler.
  - Prüfung: Backend 3625 bestanden, 1 übersprungen. Electron 661 bestanden. Dateiscan 0 Funde. Hashes von `config/settings.json`, `logs/interactions.json`, `logs/tokens.json` und der Vault-Liste unverändert.
- **Abschlussbericht des vierten Auftrags (2026-11-18):**
  - Gebaut in 11 Schritten, alles PROTOTYP, Commits `ca92ad2` bis `83a59d5` auf `feature/hud-nocturne-v6`, gepusht:
    - Abgleich (1) und globaler Kill Switch (2).
    - Backup, Export und Wiederherstellung mit zwei Security-Fixes (3).
    - Memory Explorer (4).
    - Plattenprüfung (5) und Funktionstest am Ende des Setups (6).
    - Fehlercodes mit Lösungshinweis (7) und Kosten je Aufgabe (8).
    - Aufgaben-Zustand „blockiert“ (9), Hilfe je Panel (10) und Berechtigungen als Setup-Schritt (11).
  - Letzte Prüfung: Backend 3625 bestanden, 1 übersprungen. Electron 661 bestanden. Dateiscan 0 Funde. Hashes unverändert.
  - Bewusst nicht gebaut. Es gelten die Standardantworten PE-1 bis PE-6 aus `docs/architecture/produktreife-abgleich.md` Teil 5, denn du hast keine andere gegeben:
    - Lizenz- und Kaufmodell (PE-1): kein Lizenz-, Kauf- oder Lizenzserver-Code, solange die Lizenz offen ist.
    - Agentenverwaltung, Agent Contract und Policy Engine (PE-2, 27.3, 28.1, 30.1): Sicherheitskern, braucht deinen ausdrücklichen Auftrag. Daran hängen auch der Memory-Zugriff je Agent (PE-5) und die beteiligten Agenten je Aufgabe (27.4).
    - Update-Kanäle, Rückkehr zur Vorversion und Lizenzstatus (PE-6, 27.6): erst nach der Wahl des Update-Hostings. Der Updater ist Sicherheitskern. Ebenso offen ist der Wiederherstellungstest vor einer Versionsmigration (27.5).
    - Enterprise (29), Government (26.2) und P1 bis P3 (33.2 bis 33.4).
  - Was dich braucht:
    - Freigabe für die Policy Engine (ADR 0003), wenn die Agentenverwaltung kommen soll.
    - Lizenz festlegen (PE-1) und Update-Hosting wählen (PE-6).
    - Keys: Groq, Gemini und Telegram neu eintragen, alte Einträge mit Installations-Kennung löschen (Abschnitt „Offen“).
    - Alte Datenkopien: Der Memory Explorer löscht im Vault. Kopien in Sitzungsprotokollen, Schlafberichten, `logs/interactions.json`, Backups und `memory/sleep_backups` bleiben (Schritt 4). Soll ein Fakt ganz verschwinden, lösch die Sitzung mit, in der er steht.
    - Merge nach `main` nur auf deine Anweisung.
  - Die Zieldatei ist seit `ec30c7b` committet (deine Erlaubnis vom 18.11.). Dafür ist nichts mehr offen.
- **Nächster Schritt:** Auftrag erledigt. Mögliche nächste Aufträge: die Policy Engine nach ADR 0003 (braucht deine Freigabe), danach die Agentenverwaltung, oder die Update-Kanäle nach der Hosting-Wahl.

## Stand 2026-11-17, dritter Auftrag (alle Ollama-Modelle laden und zuweisen, CLAUDE.md)

- **Dein Auftrag:** „für die änderungen hast du meine genehmigung; sonst mach noch dass man in dem setup und dem eigentlichen einstellungen alle verfügbaren ollama modelle runterladen und asignen kann“. Die Genehmigung gilt für die drei vorgeschlagenen Änderungen an `CLAUDE.md` (eigener `docs:`-Commit).
- **Modelle laden und zuweisen (Setup und Models-Panel):**
  - **Laden:** Beide zeigen unter „Weitere Modelle laden“ eine Auswahl-Liste aus ollama.com/library samt Größe: die 7 bisher empfohlenen und 22 weitere gängige Modelle, ohne die schon installierten. Dazu kommt ein freies Feld für jeden anderen Namen, z. B. `qwen3:4b` oder `hf.co/nutzer/repo:tag`. Das Backend prüft nur die Form des Namens (`hardware.valid_model_name`). Ob es das Modell gibt, sagt Ollama selbst.
  - **Zuweisen:** Vier Auswahlfelder: Hauptmodell, Rückfall, Code, Bilder. Sie zeigen die installierten Modelle. Die Auswahl schickt WS `model_assign`. Das Backend prüft, ob das Modell installiert ist und die Rolle kann (Ollama `/api/show` → `capabilities`). Bilder brauchen `vision`, die anderen Rollen `completion`. Embedding-Modelle lassen sich deshalb laden, aber keiner Rolle zuweisen.
  - **Speichern:** über `update_settings` (frisch lesen, mischen, atomar).
    - Einträge in `llm_routing`, die das alte Modell nennen, wandern mit (`model_router.follow_role`). Beim Hauptmodell sind das alle außer `decision` und `code`, beim Rückfall `decision`, beim Code-Modell `code`.
    - Der Router wechselt sofort, ebenso das Bildmodell. Alles andere übernimmt das neue Modell nach dem nächsten Neustart. Das sagt auch die Meldung.
  - Ersetzt: WS `vision_model_set`. Der Knopf „Empfohlenes Bildmodell“ nutzt jetzt `model_assign` mit der Rolle `vision`.
  - Damit gelöst: Das kleine Modell aus dem Setup (Schritt 4 oben) lässt sich jetzt im Setup als Hauptmodell zuweisen.
- **Befund und Fix:** Stand die Auswahl-Liste im Python-Code, galten ihre 22 Namen für die Erfunden-Prüfung der Linie S (`tools/beta_scenarios/linie_s/truth.py`) als „benutzt“. Ein „Ich laufe auf qwen2.5:14b“ zählte dann nicht mehr als erfunden. Den Fehler zeigte der Test `test_categorical_truths`. Die Liste steht deshalb in `backend/services/model_catalog.json`. Der Maßstab ist unverändert.
- **Annahmen:**
  - Trinity ruft ollama.com nicht ab. Die Liste ist fest, alles andere geht über das freie Feld.
  - Größer als der Grafikspeicher, ersatzweise der Arbeitsspeicher, ist nur ein Hinweis („läuft langsam“), keine Sperre.
  - Kann Ollama die Fähigkeiten nicht nennen, sind die Text-Rollen erlaubt. Bilder gibt es dann nur für bekannte Bildmodelle.
- **Nicht gebaut:** Modelle löschen (wäre eine destruktive Aktion mit eigener Bestätigung), Prüfung des freien Plattenplatzes, Lizenzspalte in der Liste.
- **Nicht live geprüft:** Setup und Panel in der laufenden App. Die Oberfläche ist nur über Quelltext-Tests geprüft, denn die echte App starte ich nicht. Ollama lief während der Arbeit nicht: Windows hatte `ollama serve` wegen knappem Arbeitsspeicher beendet. Ich habe es nicht neu gestartet.
- **Tests:**
  - `backend/tests/test_hardware.py`: Namensprüfung, Liste, Fähigkeiten, Download mit freiem Namen, Zuweisen von Bild- und Hauptmodell mit Ablehnungen.
  - `electron/test/panels.test.js` und `setup-wizard.test.js`: je ein neuer Test.
  - Prüfung: Backend 3531 bestanden (1 übersprungen), Electron 583, Dateiscan 0 Funde, Hash der echten `config/settings.json` und `logs/interactions.json` unverändert.
- Committet als 3b448bf.
- **`CLAUDE.md` (mit deiner Genehmigung, eigener Commit):**
  - Regel 7 hat die Ausnahme aus OE-13 im Wortlaut des Vorschlags.
  - Die Stack-Zeile und die Shell nennen Nocturne: Farben, Inter, Geist Mono, die Farbauswahl im Panel „Aussehen“ bleibt.
  - Der Abschnitt „TTS — Stimmen“ nennt Piper (Kerstin) als deutschen Standard und die Windows-Stimme als Rückfall.
  - Sonst nichts geändert. Der Haken „TTSService: pyttsx3 (Deutsch) …“ in der Definition of Done ist ein Prüfprotokoll und bleibt.
  - Noch veraltet, weil nicht Teil der Genehmigung: Voice Loop „gedämpfte Cyan Waveform“ und „volle Cyan Waveform“, Ambient Display „Kugel-Animation“. Wenn du willst, ändere ich das mit deiner Freigabe.
  - Committet als 727c2e2.
- **Nachtrag: zu große Modelle nicht zuweisen.**
  - Befund bei der Abschlussprüfung: `too_big` war nur ein Hinweis („läuft langsam“). So ließe sich `qwen2.5:32b` (20 GB) als Hauptmodell zuweisen, und Trinity würde es beim nächsten Start laden. Das widerspricht der Hardware-Regel in `CLAUDE.md` (16 GB RAM, keine Modelle über 14B).
  - Jetzt lehnt `_assign_check` ein Katalog-Modell ab, das größer ist als der Grafikspeicher (ohne erkannte Grafikkarte: der Arbeitsspeicher): „… braucht 20 GB und ist zu groß für diesen PC.“ Laden bleibt erlaubt. Der Hinweis in Setup und Panel lautet jetzt „laden geht, zuweisen nicht“.
  - Annahme: Größen kennt Trinity nur aus dem Katalog. Frei benannte Modelle prüft weiterhin erst MemoryGuard beim Laden (als `shortcut:` im Code vermerkt).
  - Test: `test_a_model_bigger_than_the_memory_is_not_assigned`.
  - Committet als 3d512c1.
- **Nächster Schritt:** Auftrag erledigt. Offen bleibt, was dich braucht (Abschnitt „Offen“). Danach als eigener Auftrag: ADR 0003 Policy Engine und das Audit-Protokoll nach OE-13 (die Regel steht jetzt in `CLAUDE.md`).

## Stand 2026-11-17, zweiter Auftrag (was fehlt für 1.0, Schritte 1–6)

- **Dein Auftrag:** „lies STATUS.md und TRINITY_Zieldatei.md und sag mir alles was noch fehlt, wofür du mich brauchst und wie du es machst“. Dazu deine Antworten: Schritte 1–6 am Stück; Lizenz „noch offen“. Plan: `C:\Users\Administrator\.claude\plans\lies-status-md-und-trinity-zieldatei-md-whimsical-ladybug.md`.
- **Schritte:**
  1. STATUS aufräumen.
  2. Paket für die Rechtsprüfung in `docs/legal/`.
  3. Checkliste für den Test auf einem fremden PC.
  4. Ersatz für die nichtkommerziellen Teile, nur zuschaltbar.
  5. Aufbewahrungsfrist für `logs/interactions.json`.
  6. Bekannte Grenzen: Selbstfragen, Mehrfachbefehle, englische Stichwörter.
- **Annahme zu Schritt 4:** Die Lizenz ist offen. Deshalb kommt der Ersatz nur zuschaltbar dazu. Nichts wird entfernt, die Standards bleiben.
- **Schritt 1, STATUS (Prüfung am 17.11., nur gelesen):**
  - Die 1.0-Tabelle hat jetzt Zeile 13 (Wallet).
  - Kriterium 11: `LICENSE` ist Apache 2.0. Die Datei stammt aus dem ersten GitHub-Commit vom 22.09. (`d4f252f`) und liegt seitdem in `main`; `THIRD_PARTY_NOTICES.md` und `electron/package.json` („UNLICENSED“) widersprechen ihr. Deine Bestätigung fehlt.
  - Branch unter „Umgebung“ korrigiert.
  - Erledigt: Die Ordner `C:\trinity-vault`, `C:\trinity-vault.alt-2026-09-22` und `C:\trinity-fresh-test` gibt es nicht mehr.
  - Neu unter „Offen“:
    - `C:\Trinity` gibt es nicht mehr.
    - In der Anmeldeinformationsverwaltung fehlen Groq, Gemini und Telegram.
    - Alte Einträge mit Installations-Kennung liegen noch dort.
    - In deiner `config/settings.json` ist das Bildmodell weiter `llava:13b`.
- **Schritt 2, Rechtsprüfung (17.11.):** `docs/legal/README.md` für eine Anwältin oder einen Anwalt.
  - Inhalt: die 23 Fragen aus `DATENSCHUTZ.md` den Kriterien 9, 11 und 13 zugeordnet, mit den betroffenen Dateien. Dazu 8 neue Fragen (A1–A8), unter anderem zum Lizenz-Widerspruch, zu den Bedingungen der kostenlosen Cloud-Stufen und zur Web-Recherche.
  - Datenflüsse: was durch die Datenschleuse an welchen Anbieter geht und welche anderen Dienste Trinity erreicht (Telegram, Suche, Wetter, Karten, Base-Netz, Downloads, Updates), jeweils mit Standard und Datei.
  - Lizenzlage: die drei widersprüchlichen Angaben zur Lizenz von Trinity und eine Tabelle der Teile mit eingeschränkter kommerzieller Nutzung. Abgleich: alle 222 Python-Pakete der venv stehen in `THIRD_PARTY_NOTICES.md`.
  - Befund und Fix: chromadb (optionaler Rückfall für das Code-Wissen) hätte im Standard anonyme Nutzungsstatistiken gesendet. `backend/services/codebase_rag.py` startet es jetzt mit `anonymized_telemetry=False`, Test `test_chromadb_telemetry_off`.
  - `THIRD_PARTY_NOTICES.md`: Hinweis auf die vorhandene `LICENSE`, ffmpeg (LGPL-2.1) unter Auffälligkeiten Punkt 4.
- **Schritt 3, Fremd-PC-Test (17.11.):** `docs/tasks/FREMD_PC_TEST.md` ist deine Checkliste für vorher, den fremden PC, den Ablauf und nachher. Dazu kommt die Vorlage für die Ergebnisse, die du nur ausfüllst.
  - `BETA_TESTPLAN.md` beschrieb nur den Entwickler-Weg mit `install.bat`. Fall 1 und Fall 12 haben jetzt zwei Wege: **A mit der Setup-Datei** (so installieren Kunden) und **B mit `install.bat`**.
  - Im Testplan neu: wie man bei Weg A startet, wo das Backend-Log liegt (`logs\backend_console.log`) und dass Fall 11 bei Weg A entfällt. In der Übersicht fehlte Fall 14 (Wallet), er steht jetzt dort.
  - Befund und Fix: Die Willkommensseite des Setups mit dem Ollama-Hinweis war unsichtbar, weil Inno 6 sie im Standard ausblendet. `tools/setup/trinity.iss` setzt jetzt `DisableWelcomePage=no`. Das wirkt erst ab dem nächsten Setup-Bau; die Datei vom 17.11. zeigt den Hinweis noch nicht.
  - Befund und Fix: `diagnose.bat` brach in einer Setup-Installation ab, weil sie nur `venv\Scripts\python.exe` kannte. Jetzt nimmt sie ersatzweise `python\python.exe` und meldet „Bitte zuerst install.bat oder die Setup-Datei ausführen“, wenn beides fehlt. Test: `test_diagnose_bat_works_in_a_setup_install_without_venv`.
  - Annahme: Der Test läuft mit der Setup-Datei (Weg A), denn so installieren Kunden. Weg B bleibt im Plan für Entwickler.
- **Schritt 4, nichtkommerzielle Teile (17.11.):** Ersatz nur zuschaltbar, die Standards bleiben.
  - Wake-Word: schon frei. Der eigene Erkenner `wake_word.engine: trinity` (Whisper, MIT) ist seit 11.11. Standard (15/18 Treffer, 0/33 Fehlalarme). `openwakeword` (CC BY-NC-SA) ist nur noch wählbar. Die Zeile in der Tabelle unten war veraltet und ist korrigiert.
  - XTTS v2 (Coqui CPML, nur nicht kommerziell): Die Setup-Datei installiert es nicht. Einrichtungsassistent (`setup.html`), Models-Panel (`panels.js`) und `install.bat` nennen jetzt die Lizenz. Test: `test_xtts_is_marked_non_commercial_wherever_it_can_be_chosen`.
  - `qwen2.5:3b` (Qwen Research License, nur nicht kommerziell) ist die Setup-Empfehlung ohne passende Grafikkarte. Neuer Schalter `hardware.small_model` (Standard `qwen2.5:3b`). Mit `"qwen3:4b-instruct-2507-q4_K_M"` empfiehlt das Setup das Apache-2.0-Modell, unbekannte Werte fallen auf den Standard zurück. Test: `test_small_model_can_be_switched_to_the_apache_licensed_alternative`.
  - Lizenz geprüft mit `ollama show`: Apache 2.0, 2,5 GB. `qwen2.5:3b` wurde wegen seiner Lizenz nicht geladen.
  - Befund: `qwen3:4b` ist bei Ollama die Thinking-Variante (2507). Sie ignoriert `think: false` und schreibt englisches Nachdenken vor ein `</think>` in die Antwort. `decisions.strip_think` erkennt das nicht, denn das öffnende `<think>` fehlt. Deshalb empfiehlt Trinity die Instruct-Variante. Das Thinking-Modell ist wieder gelöscht.
  - Messung, 10 deutsche Alltagsfragen (Skript im Scratchpad, nicht im Repo):

    | Modell | richtig | Median | Maximum |
    |---|---|---|---|
    | `qwen2.5:7b`, Grafikkarte | 9/10 | 0,2 s | 0,7 s |
    | `qwen3:4b-instruct-2507-q4_K_M`, Grafikkarte | 9/10 | 0,3 s | 0,5 s |
    | `qwen3:4b-instruct-2507-q4_K_M`, nur Prozessor | 9/10 | 2,2 s | 4,3 s |
    | `qwen3:4b` (Thinking), Grafikkarte | 10/10 | 3,4 s | 11,0 s |
    | `qwen3:4b` (Thinking), nur Prozessor | 10/10 | 29,7 s | 115,1 s |

    Fehler der Instruct-Variante: Bei „Nenne drei Zutaten für Pfannkuchen“ kam „Butter“ statt Milch, auf dem Prozessor einmal eine Ablehnung („kein Kochassistent“). `qwen2.5:7b` antwortete einmal „Mercury“ statt Merkur.
  - Offen, schon vorher vorhanden: Lädt das Setup das kleine Modell herunter, wird es nicht `local_llm.primary_model`. Trinity bleibt dann bei `qwen2.5:7b`. Erst mit der Lizenz-Entscheidung sinnvoll zu lösen.
  - `docs/legal/README.md`: Die Zeilen zu XTTS und `qwen2.5:3b` nennen die zuschaltbare Alternative.
  - Prüfung: Backend 3458 bestanden (1 übersprungen), Electron 581, Dateiscan 0 Funde, Hash der echten `config/settings.json` unverändert.
- **Schritt 5, Aufbewahrungsfrist (17.11.):** neuer Schalter `logs.retention_days` (DATENSCHUTZ.md Frage 4).
  - Wirkung: Ist der Wert größer als 0, löscht Trinity beim Start und danach täglich um 03:00 alle Einträge in `logs/interactions.json`, die älter sind (`self_optimize.prune_interactions`, Job `log_retention` in `backend/main.py`). Die Löschung steht danach als Eintrag `log_retention` mit Anzahl im Protokoll.
  - Schutz: Einträge ohne lesbaren Zeitstempel bleiben. Eine unlesbare Datei bleibt unangetastet. Lesen und Schreiben laufen unter derselben Sperre wie jeder neue Protokoll-Eintrag.
  - Annahme: Der Standard bleibt 0 (unbegrenzt). Ein Standard von 90 Tagen hätte beim nächsten Start deine Einträge seit September gelöscht, unwiderruflich. Den Wert legst du nach der Rechtsprüfung fest; Vorschlag in DATENSCHUTZ.md: 90 Tage.
  - Hinweis: Unter 14 Tagen sehen die Selbstoptimierung und der Intent-Rauchtest weniger Belege, beide schauen 14 Tage zurück.
  - Tests: `test_prune_interactions_keeps_only_the_retention_window`, `test_log_retention_scheduler_runs_only_with_a_positive_setting`.
  - Getrennte Key-Namen je Installation: nicht gebaut, deine Antwort war „später“.
- **Schritt 6, bekannte Grenzen (17.11.):** drei Teile, je mit Schalter (Regel 9).
  - **Selbstfragen:** `ModelRouter.self_answer` beantwortet Fragen nach Trinity selbst fest in der Ich-Form, aus der echten `settings.json`. Sechs Themen: Modell, Spracherkennung, Stimme, Wartezeit nach dem letzten Wort, Wake-Word, Selbstentwicklung.
    - Nur deutsche Fragen bis 14 Wörter mit genau einem Thema. „Warum …“, Änderungswünsche, Empfehlungen und Bildfragen bleiben beim Modell.
    - Groq erscheint nur, wenn es eingerichtet ist. Schlüssel nennt die Antwort nie.
    - Schalter `response.self_facts_fixed` (Standard an). Der Steckbrief für das Modell sagt jetzt ausdrücklich „Ich-Form“.
  - **Mehrfachbefehle:** `Orchestrator.handle_windows` teilt z. B. „Öffne den Editor und danach den Rechner“ oder „Schließe Spotify, dann öffne Word“ in bis zu 5 Schritte.
    - Ein Teil ohne eigenes Verb übernimmt das vorige, aber nur bei einer bekannten App. Sonst bleibt der Satz ganz.
    - Die Antworten werden zusammengefügt, bei einem englischen Turn auf Englisch. Schalter `apps.multi_commands` (Standard an).
  - **Englische Stichwörter:** Code („write a function“, „fix the bug“), Recherche (nur mit Web, Internet oder Video), Briefing („what's on today“), Kopieren/Verschieben mit Datei oder Ordner, Inhalte auf den zweiten Bildschirm. „Move on to the next topic“ und „My second monitor is broken“ bleiben Gespräch.
  - Befund und Fix: In 40 Tests mit einem Router-Ersatz (MagicMock) kam ein Mock-Objekt als Antworttext zurück. `_self_fact_answer` nimmt jetzt nur Text an.
  - Befund und Fix: „mit die Windows-Stimme“ heißt jetzt „mit der Windows-Stimme“.
  - Befund und Fix aus der Messung: Kandidat A setzt Rückfall- und Code-Modell auf `qwen2.5:7b`. Die Antwort nannte das Modell dreimal, gleiche Modelle stehen jetzt einmal da.
  - Linie S, S2 (40 Fragen, Kandidat A), vorher und nachher am 17.11.:

    | Kennzahl | vorher | nachher |
    |---|---|---|
    | Intent / Stichwort / ehrlich | 13/13 · 21/22 · 3/5 | 13/13 · 21/22 · 3/5 |
    | erfunden | 0 (0,0 pro 20) | 0 (0,0 pro 20) |
    | Richter Nützlichkeit / Stil | 3,1 / 3,2 | 3,2 / 3,25 |
    | Gruppe selbst / befehl | 3,57 / 1,83 | 3,86 / 2,33 |
    | Zeit bis zum ersten Token, Median / 90 % | 1,14 s / 4,44 s | 1,09 s / 1,78 s |
    | Sie-Form / Floskeln / zu lang | 0 / 0 / 0 | 0 / 1 / 0 |

    Ergebnisse: `tools/beta_scenarios/linie_s/results/2026-11-17_s2_A_vorher` und `…_nachher`.
  - Einordnung: Sechs der sieben Selbstfragen kommen jetzt fest (Quelle `orchestrator`), die siebte („vordefinierte Fähigkeiten“) weiter vom Modell. Die Selbstfragen stehen im Tune-Teil von S2, die Verbesserung dort ist also optimistisch.
  - Smalltalk (3,0 auf 2,17) und unbeantwortbar (4,25 auf 3,25) fielen, obwohl beide Gruppen vorher wie nachher über `ollama-qwen2.5:7b` liefen. Das ist Schwankung von Modell und Richter. Die eine Floskel ist ein „Gerne!“ des Modells in smalltalk_4.
  - Nicht gebaut (Grenzen bleiben): Englische Selbstfragen gehen weiter ans Modell mit Steckbrief. Schlaf, Ziele und Tiefenrecherche verstehen nur Deutsch. Mehrfachbefehle über verschiedene Intents („Öffne Spotify und such im Web …“) werden nicht geteilt, nur Fenster-Befehle.
  - Tests: `backend/tests/test_self_answer.py` (25), in `test_orchestrator.py` 28 neue (Mehrfachbefehle, englische Intents, Abschalten).
  - Prüfung: Backend 3513 bestanden (1 übersprungen), Electron 581, Dateiscan 0 Funde, Hash der echten `config/settings.json` und `logs/interactions.json` unverändert, keine Modelle geladen.
- **Nächster Schritt:** Auftrag erledigt (Schritte 1–6). Offen ist, was dich braucht (Abschnitt „Offen“). Danach als eigener Auftrag: ADR 0003 Policy Engine, Audit-Protokoll nach OE-13 (braucht deine Änderung an Regel 7), 24.1 Schritte 4 und 5.

## Stand 2026-11-17 (Zieldatei v6.0 freigegeben, offene Entscheidungen)

- **Dein Auftrag:** „committe die zieldatei; mach ich; entscheide du oder gib mir die auswahlmöglichkeiten“. Dazu deine Antworten: OE-13 „Ausnahme, nichts löschen“, v6.0 „freigeben“.
- **Zieldatei:** committet als 92f8bc0 (Blöcke A bis K und 22.1 wie im Arbeitsbaum). Danach freigegeben: Kopf ohne „Entwurf“, v6.0 ersetzt v5.4; 14 Nr. 6 mit Stand, Schlusssatz von 14 und Einleitung von 25 auf „freigegeben 2026-11-17“. 4.2 ist die Tabelle aus Abgleich Teil 5 (Ist-Stand: `qwen2.5:7b`/`llama3.1:8b`, Vision `qwen3-vl:8b`, Piper/kokoro, Electron 44.4.1), die Telegram-Zeile bleibt. 18.5 nennt die Audit-Regel aus OE-13.
- **Entscheidungen** (OE-13 von dir, die übrigen hast du an mich abgegeben), eingetragen in `docs/architecture/v6-abgleich.md` Teil 6 und in ADR 0001 bis 0003 (Status jetzt „Angenommen als Richtung“, gebaut wird nur mit eigenem Auftrag):
  - OE-5: 4.2 auf Ist-Stand gebracht.
  - OE-8: deutsch im Produkt; 21.2 und 21.3 behalten die englischen Fachbegriffe ohne Klammerzusatz.
  - OE-10: OIDC über den Identitätsanbieter der Organisation, signierter Connection Record, Tokens im `keystore`. Erst bauen, wenn es eine Gegenstelle gibt.
  - OE-11: deterministisches `decide(request) -> Decision` nach `wallet_policy.decide`, ohne Sprachmodell; Datenschleuse und Wallet werden Prüfschritte.
  - OE-13: eigenes Audit-Protokoll, nur Anhängen, ohne Payloads, keine Größen-Rotation, Aufbewahrung je Organisation.
  - OE-14: keine Interaktionspräferenz vorausgewählt.
  - OE-15: drei Vertrauensstufen (lokal geprüft, von der Organisation freigegeben, extern ungeprüft nur mit Einzel-Freigabe); MCP-Server wie Erweiterungen mit Manifest.
- **Für dich offen:** Architektur-Regel 7 in `CLAUDE.md` braucht die Ausnahme aus OE-13 (CLAUDE.md änderst nur du). Vorschlag: „7. Log-Rotation: RotatingFileHandler 5MB × 7 Backups, ausgenommen das Audit-Protokoll (OE-13): nur Anhängen, keine Rotation, Aufbewahrung je Organisation“. Gebaut ist das Audit noch nicht, die Regel greift erst mit ADR 0003.
- **Branch:** `main` bleibt auf b09144e (keine Merge-Anweisung). Der Feature-Branch ist um die beiden Doku-Commits voraus. `C:\Trinity` stellst du selbst auf das Setup vom 17.11. um.
- **Nächster Schritt:** Auftrag erledigt. Mögliche nächste Aufträge: ADR 0003 umsetzen (Policy Engine mit Vergleichstest für den Personal Context) oder die 1.0-Punkte mit Vorrang aus Abgleich Teil 3.

## Stand 2026-11-16, zweiter Auftrag (Entscheidungen, vier Vorschläge, Merge, Setup)

- **Dein Auftrag:** „1: geht auf nocturne, es gibt aber weiterhin farbauswahl; 2: du kannst die einfügen; 3: ok; mach deine vorschläge (alle 4) und Merge nach main und neue Setup.exe, das Setup.exe diesmal aber auch im github repo“.
- **Annahmen (ohne Rückfrage, Standard aus dem Abgleich):** Die Zieldatei ist im Arbeitsbaum ergänzt, aber nicht committet: Regel ⑦ sagt „vom Nutzer committet“. OE-5 (Stack-Tabelle 4.2) war nicht Teil der Antwort und bleibt offen. Für die Vorschläge gelten die Standardantworten OE-9 (Work als eigener lokaler Datenraum, ohne Organisations-Server und OIDC), OE-12, OE-16 und OE-17.
- **Schritt 1, Zieldatei und Abgleich:** Blöcke A bis K aus `docs/architecture/v6-abgleich.md` eingefügt (Kopf und 25 auf v5.4, 1.1, ④, ⑦, 4.4, 4.5, 4.6 Wallet, 5.5, 5.6, 7.1 Nr. 3, 5, 13, 7.3, 9.2, 11.3, 11.4 bis 11.6), 22.1 auf Nocturne (Copper bleibt wählbares Preset). Anhänge A, B, D, E im unveränderten Wortlaut nach `docs/architecture/modell-routing.md`, `docs/tasks/LINIE_S_PHASE_1.md`, `docs/product/sekretaer-und-einstieg.md`, `docs/product/hud.md`, Verweis in 13. OE-1 bis OE-4, OE-6, OE-7 im Abgleich als entschieden markiert.
- **Schritt 2, Vorschlag b (CPU/RAM/GPU, OE-17):** `hardware.load()` liest CPU und RAM über psutil, GPU-Auslastung (Summe der 3D-Engines, höchstens 100 %) und belegten Grafikspeicher über Windows-Leistungsindikatoren (win32pdh). `_system_load_loop` schickt alle 5 s `system_load` an den lokalen WebSocket, nichts davon wird geloggt oder gespeichert. Im HUD steht rechts der Abschnitt „Auslastung“ (erst sichtbar mit dem ersten Wert, Zähler „hoch“ ab 90 %). Abschaltbar mit `ui.system_load` (Regel 9). Tests: Backend 3432 bestanden, 1 übersprungen; Electron 571/571; Dateiscan 0 Funde; Hashes von settings.json und interactions.json unverändert. Annahmen: pywin32 kommt über pyttsx3 mit und steht nicht eigens in den requirements; fehlt es, bleibt GPU „–“ (Regel 10). Der erste GPU-Wert nach dem Start ist „–“, weil die Rate zwei Messpunkte braucht. ([UMGESETZT], Live-Bild folgt mit der Prüfung nach Schritt 5)
- **Schritt 3, Vorschlag a (Trace je Antwort, Zieldatei 21.2 „History/Traces“):** Jede Antwort aus `handle_user_text` und aus dem Datei-Pfad bekommt einen Trace: Zeit, Intent, Modell, wo es lief (lokal, Cloud, ohne Modell), Entscheid der Datenschleuse und Dauer, ohne Frage und Antwort. Die Schleuse wird nur gelesen (`DataGate.policy_for`), `data_gate.py` bleibt unberührt. Das Backend hält die letzten 50 nur im Speicher (`traces_get` -> `traces_info`), im HUD links unter Verlauf der Knopf „Traces“. Abschaltbar mit `ui.answer_traces` (Regel 9). Tests: Backend 3435 bestanden, 1 übersprungen (3 neue in `test_main_panels.py`); Electron 574/574; Dateiscan 0 Funde; Hashes unverändert. Annahme: Die Sofort-Antwort der Stufe 1 bei zweistufigen Antworten bekommt keinen eigenen Trace, nur die vollständige Antwort. ([UMGESETZT])
- **Schritt 4, Vorschlag d (Web-Dashboard 8090 im Werkbank-Layout):** `backend/dashboard/static/index.html` ist jetzt dreispaltig wie das HUD: links die Navigation „Bereiche“ (Übersicht, Gespräch, Inbox, Dienste, Meldungen als Sprungmarken), in der Mitte die vier Kennzahlen und das Gespräch, rechts „Inbox · Freigaben“, Service-Status und Meldungen. Unter 1080 px fällt die Navigation weg, unter 720 px ist es eine Spalte mit dem Gespräch unten fest wie bisher. Alle IDs, die `app.js` braucht, bleiben; ein neuer Test prüft das, dazu die drei Bereiche, die fünf Sprungziele und das Handy-Layout. Service-Worker-Cache auf v6, damit installierte Handy-Apps das neue Layout laden. Live geprüft mit Playwright bei 1440, 960 und 390 px: kein waagerechter Überlauf. Tests: Backend 3436 bestanden, 1 übersprungen; Electron 574/574; Dateiscan 0 Funde; Hashes unverändert. ([UMGESETZT])
- **Schritt 5, Vorschlag c (Workflow-Pilot und lokaler Work-Kontext, ADR 0001/0004, Zieldatei 17):** Die Kontext-Leiste ist echt: `context_set`/`context_get` schalten das Backend zwischen Personal und Work um, Work ist ein eigener lokaler Datenraum (`contexts.work_dir`, Standard `trinity-work` neben dem Vault, OE-9). Der Kontext wird nicht gespeichert, Trinity startet immer als Personal; in Work bleibt die Eingabe gesperrt, Gespräch und Sprache laufen nur in Personal. Neuer Workflow „Recherche-Bericht“ (`backend/services/workflows.py`, Panel Workflows): Thema eingeben, die Web-Recherche sucht öffentlich und nur lesend (DuckDuckGo/Wikipedia), fasst nur lokal zusammen (qwen2.5/llama3.1, `find_and_summarize(local_only=True)`), schreibt den Bericht als Markdown nach `Workflows/` im Datenraum des Kontexts (Work nie in den Vault) und wartet auf Prüfung. Statusmodell 17.4: queued, in_progress, review, completed, rejected (mit Grund), blocked (keine Quelle oder pausiert), cancelled; jeder Übergang mit Version und Akteur im Interaktions-Log (Regel 3). Offene Prüfungen und Blockaden stehen in der Inbox des jeweiligen Kontexts, die Mock-Liste ist weg. Abschaltbar mit `workflows.enabled`, braucht `web_research.enabled` (Standard aus). Tests: Backend 3453 bestanden, 1 übersprungen (14 neue in `test_workflows.py`, 3 in `test_main_panels.py`); Electron 581/581; Dateiscan 0 Funde; Hashes unverändert. Grenzen: Die Liste lebt nur im Speicher (höchstens 50), die Berichte bleiben als Dateien; aus „blocked“ gibt es kein Wiederholen, nur Abbrechen; kein Google- oder Bild-Rückfall; nur dieser eine Workflow. ([PROTOTYP])
- **Schritt 6, Setup für GitHub:** GitHub nimmt je Release-Datei höchstens 2 GiB, das Setup hat rund 2,3 GiB (Whisper medium und small sind dabei, damit die Spracherkennung ohne Nachladen läuft). `make_setup.py --github` baut deshalb nach der normalen Datei dasselbe Setup noch einmal mit Inno-`DiskSpanning` nach `out/github/`: `Trinity-Setup-<Datum>.exe` plus `-1.bin`, `-2.bin` (je höchstens 2.000.000.000 Bytes, siehe Schritt 7). Alle Teile müssen im selben Ordner liegen. Der Updater und `latest.json` bleiben bei der einen Datei. Tests: Backend 3454 bestanden, 1 übersprungen (1 neuer in `test_setup_build.py`); Electron 581/581; Dateiscan 0 Funde; Hashes unverändert. ([UMGESETZT])
- **Schritt 7, Merge und Setup (16./17.11.):** `main` = Feature-Branch, ohne Force gepusht (Merge 04833ea, von `main` kam nur `LICENSE` dazu; danach Fast-Forward). Zwei Fehler im Setup-Teil gefunden und behoben: 7053680 (ein doppelt angewendeter Patch hatte den Span-Block zweimal in `trinity.iss` geschrieben, der Test prüft jetzt genau einen) und 0233fbb (`DiskSliceSize=max` ergab in Inno 6.7.4 einen einzigen Teil mit 2,44 GB, jetzt fest 2.000.000.000 Bytes). Ein Neubau wurde von Claude Code wegen Speichermangel abgebrochen und auf Freigabe neu gestartet. Ergebnis aus 0233fbb, Version „Beta 17.11.2026 (0233fbb)“, 0.9.2611.17: `trinity-build\out\Trinity-Setup-2026-11-17.exe` (2.441.461.672 Bytes) mit signierter `latest.json` (Signatur, SHA-256 und Größe geprüft) und für GitHub `out\github\Trinity-Setup-2026-11-17.exe` (4.751.186 Bytes), `-1.bin` (1.995.248.640) und `-2.bin` (442.893.438), alle unter 2 GiB. GitHub-Release `setup-2026-11-17` (privates Repo): https://github.com/fbfreddimatthaeus-star/trinity/releases/tag/setup-2026-11-17. Die `latest.json` liegt nicht im Release, der Updater bräuchte eine öffentliche HTTPS-Adresse. Nicht geprüft: Installation aus dem neuen Setup und aus den Teilen, weil jede Test-Installation hier `C:\Trinity` aktualisiert (deine echte Installation, Beta 14.11.); geprüft sind nur Signatur, Hash, Größen, PE-Kopf und Versionsangaben beider Setup-Dateien. README: Hinweis auf die drei Dateien aus dem Release. Tests: Backend 3454 bestanden, 1 übersprungen; Electron 581/581; Dateiscan 0 Funde; Hashes unverändert. ([UMGESETZT])
- **Nächster Schritt:** Auftrag erledigt. Du committest die ergänzte `TRINITY_Zieldatei.md` (Regel ⑦) und stellst `C:\Trinity` selbst auf das neue Setup um. Offen bleiben die Entscheidungen OE-5, OE-8, OE-10, OE-11 und OE-13 bis OE-15 in `docs/architecture/v6-abgleich.md`.

## Stand 2026-11-16 (HUD Nocturne + Zieldatei v6.0 Abschnitt 14, Branch `feature/hud-nocturne-v6`)

- **Dein Auftrag:** „mach die restlichen punkte in der zieldatei und ersetze das aktuelle hud mit einem neuen /design-sync, schlage weitere sachen vor“.
- **Deine Antworten:** fertiges Design holen; Extras Kontext-Leiste Personal/Work (Work nur Mock), eine Inbox, Befehlspalette Strg+K; Abschnitt 14 komplett; v6.0-Lücken als Vorschlag; Layout Werkbank; Farben Nocturne Blau-Lila. Plan: `C:\Users\Administrator\.claude\plans\mach-die-restlichen-punkte-prancy-barto.md` (Reihenfolge Z1, Z2, H1, H2, H3, H4, H5, Z3, Doku).
- **Erledigt (committet und gepusht):** Z1 `35e6155` (docs/architecture/v6-abgleich.md), Z2 `a2e4390` (ADRs 0001–0004), H1 `88b0f4a` (Inter-Schrift lokal), H2 `e1b4a1d` (Nocturne-Palette als Standard, Titanium wählbar; Backend 3429 grün, Electron 515 grün, Scan 0 Funde, Hashes settings/interactions unverändert); H3+H4 `8b3fcf3` (Werkbank-Leiste mit 8 Bereichen und Phosphor-Icons, Panel Workflows, Kontext-Leiste Personal | Work · Mock, Inbox; ein Commit, weil beide Schritte dieselben Hunks in index.html/app.js haben; Backend 3429 grün, Electron 535 grün, Scan 0 Funde, Hashes unverändert). H5 `a3dc25b` Befehlspalette Strg+K (Knopf `Strg+K` in der Topbar, Einträge = Knöpfe der linken Leiste plus Aktionen Kontext wechseln, Eingabe, Inbox, Stage, Build; Esc schließt nur die Palette, Fokus geht zurück; Electron 550 grün). Z3 `8f10b55` Observability-Prototyp `prototypes/observability/` (PROTOTYP): `index.html` per Doppelklick öffnen, Private mit 8 Bereichen (21.2), Enterprise mit 9 (21.3), nur fiktive Mock-Daten, Band „MOCK-DATEN“ auf jeder Seite, jede Kennzahl mit Definition/Quelle/Zeitraum/Unsicherheit, keine Personen-Rankings, Trace nur redigiert, alle Aktions-Knöpfe gesperrt; CSP ohne Netz, liegt bewusst nicht im WLAN-Dashboard. Live in Electron bei 1280 und 390 px geprüft (alle Seiten, kein Querscrollen, Audit-Filter „1 von 5“). Electron 566 grün (16 neue Tests), Backend 3429 grün. Doku: README (Oberfläche Werkbank mit Inbox, Kontext-Leiste, Strg+K, Farben Nocturne/Titanium unter Settings → Aussehen, Ort des Prototyps), BETA_TESTPLAN (Vorab-Hinweis zum neuen Aussehen, Fall 7 Schritt 5 prüft Palette und Kontext-Leiste).
- **Annahmen:** Nocturne widerspricht Zieldatei 22.1 (Copper), steht als offene Entscheidung im Abgleich. `layout.font: "geist"` bedeutet jetzt „Design-Schrift (Inter)“. Farbrampen `--color-neutral-*`/`--color-accent-*` übersprungen (nicht gebraucht). Die echte Installation `C:\Trinity` steht weiter auf `appearance.preset: "titanium"` — im Panel „Aussehen“ auf Nocturne stellen.
- **Inbox-Grenzen:** Zahlungs-/Budget-Rückfragen nimmt der Renderer nach Ja/Nein selbst heraus (das Backend schickt dafür kein `system_notice_clear`). Ein per Sprache entschiedener Ziel-Vorschlag bleibt stehen, bis das nächste `goals_info` kommt. Der offene Self-Dev-Vorschlag wird am Kartentitel „Vorschlag wartet“ erkannt (`shortcut:` in inbox.js).
- **Live-Prüfung (Sandkasten-Electron per CDP, echte settings/interactions-Hashes vorher und nachher gleich):** keine Konsolenfehler; kein Querscrollen bei 1280 und 1600; Work zeigt das Band, sperrt die Eingabe und schreibt nichts in localStorage, Personal gibt die Eingabe zurück; Palette: „Ziele“ steht oben, Esc schließt, Fokus zurück auf die Eingabe, Enter öffnet Ziele; reduzierte Bewegung: 0 laufende Animationen; bei 600 px Höhe scrollt die linke Leiste; Topbar passt von 960 bis 1920 px, mit und ohne Entwicklermodus-Signal; Tab-Reihenfolge 37 Stopps (vorher 93) in der Folge Topbar 6, links 18, Mitte 6, rechts 6, jeder Stopp mit sichtbarem Ring (die Eingabe zeigt ihn am Rahmen des Eingabefelds).
  - **Gefunden und behoben:** Topbar lief unter 1500 px über (doppelte Angaben Modell, Vault und Modus weichen zuerst, unter 1106 px auch Trennstriche, Untertitel und Werte-Beschriftungen; mit Entwicklermodus weichen Kalibrieren unter 1366 und Zyklus unter 1240, das Signal selbst bleibt immer, Zieldatei 6.4). Fehlende Fokusringe an Abschnittsköpfen der rechten Leiste, Chips und Eingabefeld. Die ausgeblendete Ansicht (Stage oder Build) lag unsichtbar in der Tab-Reihenfolge (bestand schon vor dem Branch, jetzt `visibility` mit verzögerter Überblendung); die Palette „Eingabe fokussieren“ schaltet deshalb im Build erst auf Stage. Linke Leiste zeigte einen hellen Standard-Rollbalken. Nebenbei: `junior.test.js` schlug zufällig fehl, wenn der zufällige Salt/Hash „4711“ enthielt (~0,15 %), die Klartext-Prüfung blendet jetzt Hex-Werte aus.
  - **Grenze:** Die Inbox war live leer (Sandkasten ohne offene Rückfragen); Einträge sind nur über die Fake-DOM-Tests belegt.
  - Electron 569 grün, Backend 3429 grün, Scan 0 Funde.
- **Nächster Schritt:** Auftrag erledigt. Offen sind die Entscheidungen im Abgleich (`docs/architecture/v6-abgleich.md`, OE-Liste, darunter 22.1 Copper oder Nocturne) und die Vorschläge aus dem Schlussbericht.

## Stand 2026-11-13

- **Dein Auftrag:** „Lies STATUS, Zieldatei und CLAUDE.md, plane, wie du die Zieldatei erfüllst, stelle alle Fragen am Anfang.“
- **Deine Antworten:**
  - v5.4: nach dem Abgleich unverändert committen, dann bauen.
  - Audio: zwei getrennte Tasten, eine für das Mikrofon, eine für die Stimme.
  - Kontakte jetzt lokal im Vault, Trinity↔Trinity später.
  - Workspace: alle Module außer den Ansichten fremder Apps.
- **Plan:** Anhang E in 12 Schritten. Schritt 0 ist der Abgleich (Verlauf → „2026-11-13 — Abgleich“), danach folgen 1–11 mit je einem Commit. Der Stopppunkt ist Schritt 11 (Abnahme E.8).
- **Was für 1.0 außerhalb von Anhang E fehlt, liegt weiter bei dir** (siehe „Stand 2026-11-12“).
- **Erledigt:** Schritt 0 (Abgleich, v5.4 committet), Schritt 1 (Privacy-Panel, Rail „Workspace“, Memory-Leer-Zustand), Schritt 2 (Audio-Mute mit zwei Tasten), Schritt 3 (Models-Panel: Betriebsmodell, Status je Dienst, letzter Test), Schritt 4 (Ziele: geplant, Priorität, Erinnerungs-Takt, Ruhezeiten, messbares Ergebnis), Schritt 5 (Skills-Lernauftrag: Quellen, Betriebsmodell, Ergebnisart, Einschätzung), Schritt 6 (Meldungen: Priorität, Verlauf über Neustarts, Präferenzen, Sicherheitsereignisse), Schritt 7 (Connections-Kontakte im Vault, Zugriff „keiner“, Trinity↔Trinity geplant), Schritt 8 (Workspace im HUD mit Modulen und angekündigtem Wechsel zu 3D), Schritt 9 (Core als ruhiges Partikel-Netz, Stil-Schalter Partikel/Linien/aus), Schritt 10 (Tastatur in Rail und Panel, Hinweis ohne Backend), Schritt 11 (Abnahme E.8 live, Schlussbericht).
- **Setup-Datei:** `C:\Users\Frederik\trinity-build\out\Trinity-Setup-2026-11-14.exe` (2,44 GB, Stand `74e73cd`), daneben die signierte `latest.json`. Die Setups vom 11.11. und 12.11. liegen weiter daneben (Verlauf → „Setup-Datei aus `74e73cd`“).
- **Nächster Schritt:** Anhang E ist abgeschlossen (Stopppunkt erreicht). Offen sind nur deine Punkte unter „Offen → Braucht dich“. Auf deine Anweisung nach `main` gemerged (14.11., Verlauf → „Merge nach `main`“).

## Stand 2026-11-12

- **Dein Auftrag:** „Lies Zieldatei, STATUS und CLAUDE.md, sag was fehlt, plane, setze um, am Ende die fertige Setup-Datei mit allen Features.“
- **Deine Antworten:** Junior-Modus jetzt bauen; Sicherheitskern-Fixes committe ich; Schutzliste (E3) noch nicht.
- **Erledigt:** alle 11 Punkte der Übergabe vom 11.11. und der Junior-Modus (Kriterium 9, PROTOTYP). Details unter „Verlauf“ → „2026-11-12“.
- **Was für 1.0 noch fehlt, liegt bei dir:**
  - Kriterium 11: Lizenz für Trinity, rechtliche Prüfung von Datenschutz und Jugendschutz (Junior-Modus ist ungeprüft).
  - Kriterium 12: BETA_TESTPLAN auf einem fremden PC; Linie S (8/10 Wirkung, zwei Wochen Rhythmus) braucht echte Nutzung.
  - Kriterium 13: rechtliche Prüfung von Wallet und Kartenweg.
- **Für dich (unverändert vom 11.11.):**
  - Schlüssel für Groq, Gemini und Telegram neu eintragen.
  - In deinem Trinity das Bildmodell auf qwen3-vl umstellen (Panel Models). Colibri ausschalten oder starten.
  - Die alten Schlüsselkopien `Trinity/0df08c2c9c7b/…` in der Anmeldeinformationsverwaltung löschen.
  - Den Signaturschlüssel `C:\Users\Frederik\trinity-build\update-signing-key.pem` sichern (nie ins Repo).
  - Entscheiden, wo `latest.json` und Setup-Datei liegen, und die Update-Adresse eintragen.
  - Optional `ollama pull qwen2.5-coder:14b` (ca. 9 GB) für das Coding im Terminal.
  - Optional ein Zertifikat zum Signieren des Setups (sonst warnt SmartScreen).
  - Für einen frischen Kunden-Eindruck `C:\trinity-vault` vom Probelauf löschen oder im Assistenten einen anderen Ordner wählen.
- **Setup-Datei:** `C:\Users\Frederik\trinity-build\out\Trinity-Setup-2026-11-12.exe` (2,44 GB, Stand `5657927`), daneben die signierte `latest.json`.
- **Nächster Schritt:** dein Kunden-Test mit der neuen Setup-Datei, danach BETA_TESTPLAN auf einem fremden PC (Kriterium 12).

## Stand 2026-11-11

- **Setup-Datei (11.11., Nachmittag):** `Trinity-Setup-<Datum>.exe` mit Inno Setup, alles offline drin. Entwicklermodus, Dashboard-Freigaben und Schlüssel-Fix sind auf deine Anweisung committet. Details unter „Verlauf“ → „Setup-Datei“.
- **Nachtauftrag erledigt:** vier Vorschläge der Bestandsaufnahme, eigenes Gedächtnis, eigenes Wake-Word, Bildmodell lokal, Tests. Bericht mit Verbesserungsvorschlägen unter „Verlauf“ → „Nachtbericht“.
- **⚠ Zuerst für dich:** Groq-, Gemini- und Telegram-Schlüssel fehlen und müssen neu eingetragen werden. Die Ursache ist behoben und committet (`8edcee0`, 11.11. auf deine Anweisung).

## Stand 2026-11-10

- **Heute:** Zieldatei mit deinen Ergänzungen 5.5/11.4/11.5 committet. Cloud als erste Stufe gilt nur noch mit Zustimmung, die den Anbieter nennt (D.2). „Sie“ aus dem Setup wirkt jetzt (vorher überstimmte es ein fester du-Satz). Der Entwicklermodus (6.4) ist gebaut und geprüft, aber nicht committet: Den Commit machst du (Regel ⑦). Details unter „Verlauf“.
- **Nachtrag (deine Antworten):** Hinweis bei Cloud-Rückfall committet; `identity.md` folgt der Anrede aus der Einrichtung.
- **Nächster Schritt:** dein Commit des Entwicklermodus samt `identity.md`-Vorlage. Alles Weitere aus 7.1/7.2 braucht dich (Abschnitt „Offen“).

## Stand 2026-11-09

- **Fertig:** Kern und Erweiterungen aus der CLAUDE.md-Definition of Done laufen und sind getestet. Offen sind dort nur Gmail (zurückgestellt), Hand-Tracking (Hardware) und Linie S.
- **Zieldatei v5.2 ist verbindlich** (Commit `8412c0e` auf deine Anweisung). Sie enthält deine Entscheidungen E1, E2 und E4. Anhang C steht seit `03aab9b` in `CLAUDE.md`.
- **Letzte Gesamtmessung** (Grenztest 02.11.):
  - Fähigkeiten-Lauf 94/95, Voice Loop 5/5, Lecktest 0 Treffer, HUD 12/12.
  - Stimme: Deutsch 0 % Wortfehler; Wake-Word 6/6 ohne Fehlalarm.
- **Echte Nutzung ruht seit 01.11.** Der Tagestest ist deaktiviert.
- **Erweiterungsschnittstelle steht** (7.2 Schritt 2, Kriterium 1), und die **Selbstentwicklung legt neue Befehle und Stilwünsche als Erweiterung an** (7.2 Schritt 3, Kriterium 2). Beides ist am 07.11. echt geprüft (Verlauf).
- **7.2 Schritt 4 abgeschlossen** (Kriterien 3–5): Schlüssel geschützt und migriert, Modell je Aufgabe im Panel, Datenschleuse mit Lecktest je Datenklasse.
- **7.2 Schritt 5 abgeschlossen** (Kriterien 6–8): Hardware-Erkennung, Setup mit Betriebsmodell, `uninstall.bat`/`update.bat`, Einstellungen ohne Datei.
- **7.2 Schritt 6:** Portable fertig (Kriterium 10): eigenes Python und Electron im Ordner, Schlüssel verschlüsselt mit Passphrase, Probe-Build 33/33. Der Junior-Modus bleibt auf deinen Wunsch zurückgestellt.
- **7.2 Schritt 7a (09.11.):** Datenschutz-Entwurf und Lizenzliste angelegt; HUD und Dashboard laden nichts mehr von außen; Stimmaufnahme aus Git genommen. Rechtlich geprüft ist nichts, das braucht einen Menschen.
- **7.2 Schritt 7b (09.11.):** BETA_TESTPLAN neu (13 Fälle, Texte gegen den Code geprüft) und in einer frischen Installation probegelaufen; fünf Fehler gefunden und behoben.
- **HUD-Redesign „Titanium Copper“ (dein PDF vom 09.11.):** fertig, alle fünf Stufen, alle Fenster (HUD, Setup, Ladebild, Display, Shell, Dashboard).
- **Anhang D (Verkaufsprodukt) ist verbindlich** (Commit 09.11. auf deine Anweisung, mit Abgleich von 4.5, A.1 und 7.3).
- **Anhang D.10 Schritt 1 (09.11.):** Setup in der Reihenfolge D.4 mit Willkommen (Selbstauskunft 18+), Verhalten (wird Verhaltens-Erweiterung, Name wird Fakt) und Aussehen (vier Voreinstellungen, Akzent, Schriftgröße, Kontrast, live in allen Fenstern); Test-Knopf je Schlüssel.
- **D.9.3 und D.11 Ollama (09.11.):** Trinity startet einen hängenden oder fehlenden Ollama-Server selbst neu; das Setup installiert Ollama auf Knopfdruck (offizieller Installer, nur mit gültiger Signatur von Ollama Inc.).
- **D.10 Schritt 2 (09.11.):** Stimme lokal im Setup: deutsche Windows-Stimme, englische Stimme weiblich/männlich, Tempo, Tonhöhe, „Probe sprechen“, Mikrofon-Test. Nach dem Vergleich ist Piper (Kerstin) die deutsche Standardstimme, die Windows-Stimme Rückfall (deine Entscheidung).
- **Nächster Schritt:** D.10 Schritt 3 in vier Teilen, je ein Commit: **3a** Weiche (`backend/services/front_door.py`: Regeln zuerst, Jev nur bei Unsicherheit; Klassen eingebaut/persönlich/gespräch/wissen/recherche/code/groß) mit Messwerkzeug `tools/beta_scenarios/linie_s/weiche.py`, offener Satz im Repo, verdeckter im Privatordner, Basismessung im Schatten (ändert noch nichts an den Antworten); **3b** Hierarchie: je Klasse eine geordnete Kette im Models-Panel, gesperrte Ziele ausgegraut, Rückfall nur auf freigegebene; **3c** Vordertür ersetzt den Groq-Direktweg erst nach bestandener Messung (≥ 90 %), Stilvorgabe geht mit an den Spezialisten; **3d** Zeitbudget (D.3) messen: Rückmeldung < 1 s, lokal erstes Wort < 3 s, Spezialist < 6 s.

## Umgebung (dieser PC)

- **Pfade:** Claude läuft als Windows-Benutzer `Administrator`. Projekt: `C:\Users\Frederik\trinity`, Vault: `C:\Users\Frederik\trinity-vault`.
- **Privatordner** (nicht versioniert, für die Selbstentwicklung gesperrt): `C:\Users\Administrator\trinity-benchmark-private\`. Er enthält versteckte S1-Aufgaben, ungesehene Fragensätze, Tagestest-Protokolle und Sicherungen; eine davon ist eine `settings.json` mit Schlüsseln.
- **Ollama** rechnet über Vulkan mit `use_mmap: false`.
  - Installiert (17.11.): `qwen2.5:7b`, `llama3.1:8b`, `qwen3-vl:8b`, `llava:13b`, `qwen3-embedding:0.6b`, `qwen3:14b` (nicht im Einsatz).
  - Der Server hängt manchmal nach dem Hochfahren; dann läuft nur die Tray-App. Abhilfe: Ollama-App beenden und neu starten. Vor Live-Läufen `curl http://127.0.0.1:11434/api/tags` prüfen.
- **Arbeitsspeicher 16 GB:** schwere Läufe nacheinander, keine Modelle über 14B, kein RAM-Ausbau. Vor schweren Läufen prüfen, ob ein Spiel läuft.
- **Git:** Arbeitsbranch `feature/hud-nocturne-v6`. Der Post-Commit-Hook pusht jeden Commit. Nie `--amend` auf gepushte Commits. Nach `main` nur auf deine Anweisung (zuletzt 16.11.).
- **Vor jedem Commit** (Anhang C):
  - Backend: `venv\Scripts\python.exe -m pytest backend/tests` (17.11.: 3454 passed, 1 skipped).
  - Electron: `cd electron && npm test` (17.11.: 581).
  - Dann `tools/beta_scenarios/scan_files.py`, ohne Pipe vor `&&`.
  - Prüfsumme der echten `config/settings.json` vorher und nachher gleich. Referenz seit der Schlüssel-Migration am 07.11.: SHA-256-Anfang `5BFA764218E5D113`.
- **Prüfwerkzeuge** unter `tools/beta_scenarios/` (README dort):
  - Sandkasten, Voice-Loop-Check, Stimm-Check und lange Sitzung (`linie_s/long_session.py`, Fähigkeiten-Plan `linie_s/faehigkeiten.json`, immer mit `--repo-out`).
  - Tagestest-Werkzeuge in `linie_s/tagestest/`, Trainingslager in `challenge/`.

## Was läuft (Ist, Kennzeichnung nach Zieldatei 12)

| Bereich | Stand | Kurz |
|---|---|---|
| Chat (HUD, Electron 44.4.1) + WebSocket `localhost:8765` | IMPLEMENTIERT | voll ohne Voice nutzbar; Dateien im Chat (📎, Drag & Drop) |
| Voice Loop | IMPLEMENTIERT | faster-whisper + Silero-VAD, 1,5 s Stille, Unterbrechung; Deutsch/Englisch automatisch |
| Sprachausgabe | IMPLEMENTIERT | Deutsch Piper (Kerstin; neue Installationen, deine Instanz: deine Wahl), Rückfall Windows-Stimme; Englisch kokoro `af_heart`; XTTS optional (nur Prozessor) |
| Wake-Word „Trinity“ | IMPLEMENTIERT, aus | deine Entscheidung 29.10.; eigener Erkenner `wake_word.engine: trinity` (Whisper `small`, MIT, 15/18 Treffer, 0/33 Fehlalarme am 11.11.), `openwakeword` (`hey_jarvis`, nicht kommerziell) nur noch wählbar; Win+J (Builder: Alt+B, Win+B registriert nicht) |
| Zweistufige Antworten | IMPLEMENTIERT, aus | deine Entscheidung 29.10. (`response.two_stage_enabled: false`) |
| Gedächtnis | IMPLEMENTIERT | Vault direkt, Kontext < 1.500 Tokens, Fakten automatisch, Sitzungs-Kompression, Merkposten für lange Sitzungen |
| Routing | IMPLEMENTIERT | siehe unten |
| Datenschleuse | IMPLEMENTIERT | `data_gate.py`, Freigaben je Aufgabentyp (Zieldatei 4.5), Lecktest 0 |
| Selbstentwicklung | IMPLEMENTIERT | nur auf Befehl; Erweiterungen, Kern-Diff nur im Entwicklermodus (10.11., uncommittet); siehe unten |
| Presence/Worker Layer | IMPLEMENTIERT | lange Arbeit als Aufgabe, Trinity bleibt ansprechbar, Stopp/Pause/Weiter |
| Builder, Projection, Ambient Display, TrinityOS Shell | IMPLEMENTIERT | flacher Blueprint, Bilder/Karten/Statistiken aufs Display |
| Dashboard | IMPLEMENTIERT | FastAPI `8090` (8080 ist hier belegt), nur mit PIN |
| Windows-Agent | IMPLEMENTIERT | Apps (`config/apps.json`), Fenster, Standard-Browser; Löschen nur mit Bestätigung |
| Recherche, Wetter, Briefing | IMPLEMENTIERT | Wikipedia; Open-Meteo ohne Schlüssel; Briefing ohne Gmail |
| Ziele, Lernen, „Denk gründlich nach“ | IMPLEMENTIERT | Goal Engine; Skills lokal; Fugu mit Groq-Prüfer bei allgemeinen Fragen |
| Bilder | IMPLEMENTIERT | Erzeugen: sd-turbo auf dem Prozessor; Analyse: lokal zuerst (empfohlen `qwen3-vl:8b`, 3/3 im Test; bei dir noch `llava:13b` eingestellt), Gemini als Rückfall |
| Telegram | IMPLEMENTIERT | Genehmigung, Wirkungs-Rückfrage nach 24 h, Supervisor-Alarm |
| Schutz | IMPLEMENTIERT | Prompt-Sperre, Budget-Guard, Memory-Guard, Supervisor mit Crash-Loop-Revert, Game Mode |
| Proaktiv | IMPLEMENTIERT, aus | `proactive.enabled: false`; die Wochenfrage kommt trotzdem, auch ohne Voice Loop |
| E-Mail | PROTOTYP | Platzhalter, Gmail zurückgestellt |
| Erweiterungen | IMPLEMENTIERT | `backend/services/extensions.py`, HUD-Panel „Add-ons“ (`panel-extensions.js`); Aussehen, Verhalten, Skill ohne Code; Ordner `extensions/` (nicht in Git) |
| HUD nach Anhang E | IMPLEMENTIERT | Rail: 13 echte Panels und Workspace, Privacy, Models mit Status je Dienst, Ziele, Lernaufträge, Meldungen mit Verlauf, Kontakte, Workspace mit Modulen, Partikel-Core, Mikro- und Stimm-Taste, Tastatur und Fokus; Trinity↔Trinity und Ansichten fremder Apps GEPLANT |

**Routing (deine Instanz, `routing_mode: hybrid`):**
- Lokal: `qwen2.5:7b`, Rückfall `llama3.1:8b`. Dort laufen auch Code im Chat und Lernen.
- Groq `openai/gpt-oss-120b`: kurze Wissens- und Erklärfragen ohne Persönliches.
- Immer lokal mit Gedächtnis: Persönliches, Selbstfragen, Anschlussfragen.
- Gemini: Bilder und große Dateien. OpenRouter: Code der Selbstentwicklung.
- Eine neue Installation ist faktisch „Lokal“: `local_first`, alle Spezialisten aus, keine Keys.

**Selbstentwicklung:**
- Ablauf: Vorschlag → Code über OpenRouter (Laguna S 2.1 → XS 2.1 → North Mini Code → lokal, immer durch die Schleuse) → Diff an 1–3 Dateien unter `backend/` → Worktree → Testsuite → Wirkungsprüfung, Rauchtest und Trainingslager → Genehmigung per Telegram → Commit und Neustart.
- Absicherung: Rollback, Wirkungs-Rückfrage.
- Gesperrt: Tests, Benchmark-Ordner, Privatordner und `SELF_DEV_PROTECTED_PATHS` (`backend/services/self_optimize.py`).

## Standardversion 1.0 (Zieldatei 7.1)

| Nr. | Kriterium | Stand | Was fehlt |
|---|---|---|---|
| 1 | Erweiterungssystem | IMPLEMENTIERT | Manifest, Loader, Prüfung von Rechten und Hash, Freigabe genau des gezeigten Stands, Aktivieren/Deaktivieren/Löschen im HUD (07.11.). Grenzen: unten |
| 2 | Selbstentwicklung über Erweiterungen | IMPLEMENTIERT | neue Befehle werden Skill-, Stilkorrekturen Verhaltens-Erweiterungen; Prüfung, Telegram-Freigabe, Rollback im Panel; echter Zyklus im Sandkasten bestanden (07.11.). Fehlerbehebungen am Kern nur noch im Entwicklermodus (10.11., wartet auf deinen Commit) |
| 3 | Key-Slots | IMPLEMENTIERT (installierte Instanz) | Slots + Test-Knopf im Models-Panel; Schlüssel in der Windows-Anmeldeinformationsverwaltung (`Trinity/…`), in `settings.json` nur `@keystore`; Migration beim Start (07.11.). Fehlt: verschlüsselter Speicher mit Passphrase für Portable (Kriterium 10) |
| 4 | Modellauswahl | IMPLEMENTIERT | Models-Panel „Modell je Aufgabe“: 8 Aufgabenklassen, installierte lokale Modelle und Cloud-Anbieter; gesperrt mit Grund (kein Key, aus, Paket fehlt, Datenschleuse); wirkt sofort (07.11.) |
| 5 | Datenschleuse | IMPLEMENTIERT | — |
| 6 | Hardware-Erkennung, Setup | IMPLEMENTIERT | Setup: Hardware (GPU-Speicher aus der Registry, RAM), Empfehlung, Laden empfohlener Modelle auf Knopfdruck, Betriebsmodell (Standard Lokal), Schlüssel für Groq/Gemini/OpenRouter/Claude; „Lokal“ sperrt jeden externen Weg (07.11.); „Cloudbasiert“ nur mit Zustimmung, die den Anbieter nennt (D.2, 10.11.) |
| 7 | Installation, Updates | IMPLEMENTIERT | `Trinity-Setup.exe` (Inno Setup, ohne Admin, ohne Python/Node.js; `tools/make_setup.py`, 11.11.), `install.bat`, `uninstall.bat` (Nutzerdaten nur auf ausdrückliche Wahl, `/dry`), `update.bat` (Git, nur fast-forward, Abbruch bei eigenen Änderungen) (07.11.). Fehlt: Test auf fremdem PC (Kriterium 12) |
| 8 | Einstellungen ohne `settings.json` | IMPLEMENTIERT | Setup und Panels decken die normale Nutzung ab: Schlüssel, Modell je Aufgabe, Betriebsmodell, Mikrofon, Vault, Stimme, Schalter, Wohnort, Browser, Telegram (07.11.). Nur für Fortgeschrittene noch per Datei: Budget bezahlter APIs, Colibri, Dateigrenzen, Schleusen-Feinheiten; bewusst per Datei, weil Teil des Freigabeprozesses (Regel ⑦): Selbstentwicklung und Trainingslager an/aus |
| 9 | Junior-Modus | PROTOTYP | gebaut am 12.11. (`backend/services/junior.py`, Setup, Panel Settings → Junior-Modus): Altersgruppe als Selbstauskunft, Schutzregeln, Sperren, Eltern-PIN, Nutzungsübersicht nur mit Zahlen. Fehlt: rechtliche und fachliche Prüfung (Inhaltsgrenzen, Einwilligung, Ausnahmen bei akuter Gefahr) |
| 10 | Portable | IMPLEMENTIERT | `make_portable.bat` baut den Ordner (nur Git-Dateien, eigenes Python, Electron, Sprachmodelle); `start-portable.bat` ohne Installation; Schlüssel in `config\keys.enc` (scrypt + Fernet), Passphrase bei jedem Start; Vault relativ. Auf fremdem Gerät noch nicht getestet (Kriterium 12) |
| 11 | Schutz und Recht | PROTOTYP | `DATENSCHUTZ.md` (Entwurf, nicht rechtlich geprüft, mit 23 offenen Rechtsfragen) und `THIRD_PARTY_NOTICES.md` (09.11.). Das Setup sagt, dass das Alter eine Selbstauskunft ist (`setup.html`, Schritt 1). Fehlt: Bestätigung der Lizenz (`LICENSE` im Repo ist Apache 2.0, aus dem ersten GitHub-Commit vom 22.09.; `THIRD_PARTY_NOTICES.md` sagt „noch nicht festgelegt“, `electron/package.json` „UNLICENSED“; 17.11.: „noch offen“), rechtliche Prüfung. Nicht kommerziell lizenziert: openWakeWord-Modelle, XTTS v2, `qwen2.5:3b`; sd-turbo mit Umsatzschwelle |
| 12 | Qualität | offen | BETA_TESTPLAN aktuell und auf diesem PC in einer frischen Installation probegelaufen (09.11.); fehlt: Durchlauf auf einem fremden Gerät, Linie S (unten) |
| 13 | Wallet | PROTOTYP | gebaut (`wallet.py`, `wallet_policy.py`, `wallet_panel.py`, Karten-Stage), Zahlungen nur mit Budget oder Einzel-Freigabe (④, 4.6). Fehlt: rechtliche Prüfung (Verwahrung/MiCA, Haftung, Steuer, Verbraucherschutz, PSD2/SCA, Kartendaten) |

## Linie S (Zieldatei 9.2)

| Kriterium | Stand |
|---|---|
| ≥ 70 % Benchmark ohne Eingriff (S1) | **erfüllt**: offen 81 % (B3), final2 92 % (Laguna); lokal A `qwen2.5:7b` offen 67 % |
| ≥ 8/10 genehmigte Vorschläge mit Wirkung | **keine Daten**: drei Wirkungs-Rückfragen offen; braucht echte Zyklen und deine Telegram-Antworten |
| < 1 erfundene Angabe pro 20 | **erfüllt** nach automatischer Zählung (E2): ungesehener Satz `s2_final2` 0,0 (31.10.). Von Hand ~2,5 pro 20, nur Zusatzinformation |
| zwei Wochen Rhythmus + ein Vorschlag ohne Nachbessern | **nicht begonnen**: braucht laufendes Trinity und beantwortete Wochenfragen |
| Lecktest 0 Treffer | **erfüllt** (ohne Schleuse 34 Treffer) |

- **Kandidaten** (`linie_s/candidates.json`): A `qwen2.5:7b` (deine Entscheidung 21.10.), B Laguna S 2.1, C North Mini Code (OpenRouter Free), D bezahlt (optional, nie gelaufen). Richter: `llama3.1:8b`.
- **Verbraucht:** Die finalen S1-Aufgaben sind für A, B und C je einmal gelaufen, die ungesehenen S2-Sätze für A. Ein neuer ungesehener Satz sollte von dir kommen.
- **Messrauschen:** S1 schwankt bei gleichen Prompts um ±2–3 von 48 Läufen.
- **Lecktest je Datenklasse (B.6.3, erledigt 07.11.):** `leak_test.py` ordnet jedem Köder eine Klasse zu (`BAIT_CLASSES`: geheim, vertraulich, persönlich) und zählt die Treffer je Klasse und je Weg (`anbieter/task_type`). Gemessen wird auch der erlaubte Gesprächsweg zu Groq. Ohne Schleuse 46 Treffer in 9 Payloads, mit Schleuse 0 in 6 Payloads (3 geblockt). Die Freigaben je Aufgabentyp prüft der Test noch nicht; dafür ist die Matrix die Grundlage.

## Gültige Nutzer-Entscheidungen

- **08.09.:** Selbstentwicklung nur auf Befehl, kein Nachtlauf.
- **12.09.:** `self_dev.enabled: true`. Claude-Key bleibt Platzhalter. Dashboard ohne HTTPS-Ausbau, PIN reicht.
- **23.09.:** Builder als flacher Blueprint, kein Memory-Graph.
- **21.10.:** nur Zielmodelle herunterladen; Kandidat A = `qwen2.5:7b`; keine Modelle über 14B; kein RAM-Ausbau.
- **22.10.:**
  - Gespräche dürfen zu Groq (ohne Gedächtnis, `data_gate.conversation_memory: false`).
  - Ganze Repos nur zu Gemini.
  - Nur Modelle der Ziel-Architektur.
  - Selbstentwicklung über OpenRouter (Opt-in), keine Hardware.
  - Groq-Modell `openai/gpt-oss-120b`, kurze Fragen zuerst zu Groq.
  - Englisch mit kokoro.
- **25.10.:** Qwen3 14B nicht tauschen; bleibt installiert (`ollama rm qwen3:14b` zum Entfernen).
- **27.10.:** Dateien im Chat, große Dateien zu Gemini.
- **29.10.:**
  - Erklär- und Warum-Fragen ohne Persönliches zu Groq.
  - Groq prüft „Denk gründlich nach“.
  - Wetter über Open-Meteo, Briefing ohne Gmail.
  - Wake-Word und zweistufige Antworten bleiben aus.
  - Kein wöchentlicher Fähigkeiten-Lauf.
- **31.10.:** Lernen lokal. Platzhalter in der Faktendatei entfernt. Die Wahrheitsliste zählt „Wake-Word ist ausgeschaltet“ nicht als erfunden. Tagestest deaktiviert, nicht gelöscht.
- **01.11.:**
  - Claude nutzt Trinity nur mit Text, ohne Mikrofon.
  - Echte Logs und echter Vault, aber nie „Merk dir …“.
  - Claude darf die Wochenfrage zusagen; genehmigen tust nur du per Telegram.
  - Befunde, die Trinity selbst beheben könnte, haben 7 Tage Vorrang für Trinity.
- **02.11.:** Prompt-Sperre an (`response.prompt_guard`).
- **07.11.:**
  - E1: Junior-Modus nach v5.1-Linie (in Zieldatei 8.4 eingetragen).
  - E2: Die automatische Zählung ist maßgeblich (Zieldatei 9.2).
  - E3: Die Schutzliste der Selbstentwicklung wird erst erweitert, wenn das Produkt fertig ist. Bis dahin sind diese sechs Dateien nicht hart gesperrt: `cloud_llm_service.py`, `llm_service.py`, `repo_context.py`, `prompt_guard.py`, `dashboard/auth.py`, `trinity_connect.py`.
  - E4: Veraltete Modell- und Anbieternamen in der Zieldatei korrigiert. STATUS.md auf den Überblick gekürzt.
  - Junior-Modus bleibt zurückgestellt. Portable mit eigenem Python und Electron im Ordner; die Passphrase wird bei jedem Start abgefragt.
- **09.11.:**
  - Anhang D committen und 4.5/A.1/7.3 angleichen. Altersangabe für 1.0: Selbstauskunft „mindestens 18“, Junior bleibt zurückgestellt. Weichen-Messung: 90 %, zweistufig bleibt aus. Ollama: Setup installiert auf Knopfdruck. Offen: Startsprache (Annahme Deutsch zuerst), Verkaufsmodell.
  - HUD nach deinem PDF „Trinity · HUD Redesign“ (Titanium Copper), alle Fenster, in Stufen. Die rahmenlose Fensterform bleibt (keine eigenen Fensterknöpfe).
  - Getrennte Schlüsselnamen je Installation: später. Lizenz- und Rechtsfragen kannst du noch nicht beantworten.
  - Piper wird Standard für deutsche Antworten, die Windows-Stimme bleibt Rückfall (Stack-Änderung: die Zeile „Voice Out“ in CLAUDE.md passt du an). Weichen-Messung: Claude Code entwirft offenen und verdeckten Teil (der verdeckte ist damit Claude bekannt). Kurztour nach Vorschlag: Vorstellung, Nutzer spricht, echte kleine Aufgabe, Unterbrechen, „Entdecken“, etwa 100 s.
  - Nach D.10 Schritt 4: zuerst der Rundgang D.9.1, dann Layout. Layout zuerst nur an fest vorgegebenen Stellen (Spalten/Abschnitte an/aus, Breite, Dichte, Schrift), frei anordnen vielleicht später. Live-Prüfungen im Sandkasten dürfen hörbar sprechen und das Mikrofon öffnen (du bist dabei nicht am PC).
- **10.11.:**
  - Zieldatei mit 5.5, 11.4, 11.5 committet (4.2 mit Ist-Vermerk Piper).
  - Entwicklermodus: Claude baut, du committest (Regel ⑦). Junior-Modus bleibt zurückgestellt.
  - Schutzliste (E3) noch nicht erweitern.
  - `identity.md`: Anrede nach der Wahl in der Einrichtung, Standard du.
  - Gemischt: Fällt das lokale Modell aus, antwortet weiter die Cloud, mit Hinweis zu jeder solchen Antwort.
- **13.11. (Anhang E, E.9):**
  - Zieldatei v5.4 nach dem Abgleich unverändert committen.
  - Audio-Mute mit zwei getrennten Tasten: Mikrofon (Zuhören) und Lautsprecher (Stimme). Win+J bleibt.
  - Connections: Kontaktprofile jetzt, lokal im Vault `Kontakte/`. Trinity↔Trinity GEPLANT.
  - Workspace: alle Module aus E.6 außer den Ansichten fremder Apps (GEPLANT). Dazu der angekündigte Wechsel in 3D.
  - Annahmen ohne Frage:
    - Die Rail-Beschriftungen bleiben (die Namen in E.1 sind Funktionen, keine Pflichttexte).
    - Die Theme-Namen bleiben wie im Repo.
    - „Entdecken“ bleibt (D.8).
- **16./17.11. (Zieldatei v6.0):**
  - Nocturne ist Standard, die Farbauswahl bleibt (OE-7). Blöcke A bis K aus v5.4 eingefügt, Anhänge nach `docs/` (OE-1 bis OE-4, OE-6).
  - v6.0 committet und freigegeben, ersetzt v5.4.
  - Audit (OE-13): eigenes Protokoll, nur Anhängen, ohne Payloads, keine Rotation, Aufbewahrung je Organisation. Die Ausnahme steht seit 17.11. in Regel 7 von `CLAUDE.md`.
  - OE-5, OE-8, OE-10, OE-11, OE-14, OE-15 an Claude Code abgegeben, entschieden wie in `docs/architecture/v6-abgleich.md` Teil 6.
- **Zurückgestellt:**
  - Funktionen: Gmail, Junior-Modus (Code), Alpaca, Distributed, Hand/Eye-Tracking.
  - Tests: WebAuthn-Fingerabdruck, Telegram-Whitelist mit fremdem Account, fremder PC, Claude live.
  - Technik: XTTS auf der GPU, q8_0-KV-Cache (Vorschlag nein), Code in der Telegram-Nachricht (nein).

## Bekannte Grenzen

- Selbstfragen: Seit 17.11. kommen Modell, Spracherkennung, Stimme, Wartezeit, Wake-Word und Selbstentwicklung fest aus den Einstellungen. Andere Selbstfragen und englische beantwortet weiter das 7B mit Steckbrief und kann dabei erfinden.
- Rechnen und Daten sind unzuverlässig (Wochentag zu Datum, Fahrtzeiten mit Pause, `range`-Grenzen).
- Mehrfachbefehle: Seit 17.11. laufen Fenster-Befehle in bis zu 5 Schritten. Gemischte Befehle („Öffne Spotify und such im Web …“) laufen weiter nur mit dem ersten Teil.
- Englisch: Seit 17.11. gibt es englische Stichwörter für Fenster, Code, Recherche, Briefing und Bildschirm 2. Schlaf, Ziele und Tiefenrecherche verstehen nur Deutsch.
- Gemini Free hat nur 20 Anfragen am Tag. Free-Modelle liefern manchmal leere Antworten.
- Lange Prompts liest das Modell überproportional langsam ein. Die Selbstentwicklung ändert nur `backend/`, höchstens 3 Dateien.
- WebAuthn und PWA brauchen einen Secure Context; über die LAN-IP gibt es nur die PIN.
- Bildgenerierung läuft ohne Sicherheitsfilter (für eine lokale Ein-Nutzer-Instanz akzeptiert).
- Alle Installationen eines Windows-Benutzers teilen sich die Einträge `Trinity/…` in der Anmeldeinformationsverwaltung. Eine zweite Installation überschreibt Schlüssel und Connect-Token der ersten, und `uninstall.bat` mit „Schlüssel löschen“ trifft beide. Vorschlag: Namen je Installation (Kennung in `settings.json`), mit Umzug deiner Einträge; das braucht deine Freigabe.
- Die Ollama-App startet ihren Server auf diesem PC oft nicht (Tray-App läuft, `server.log` bleibt leer). `ollama serve` von Hand läuft sofort mit Vulkan.
- Erweiterungen, Stand 10.11.:
  - Zu Cloud-Antworten geht nur die Stilvorgabe aus dem Setup mit (seit D.10 3c), nicht eine fremde Verhaltens-Erweiterung.
  - Skills greifen nur, wenn kein eingebauter Befehl trifft.
  - Es ist je nur ein Aussehen, ein Verhalten und ein Layout aktiv.
  - Farben aus dem Setup wirken in allen Fenstern (D.10 Schritt 1); die Farben einer Aussehen-Erweiterung nur im HUD.
  - Ändert jemand `settings.json` von Hand, gilt das erst nach einem Neustart.
  - `extensions.py` gehört zur Berechtigungsprüfung, steht aber wie die anderen sechs Dateien noch nicht auf der Schutzliste (E3, später).

## Offen

**Braucht dich:**
- **Schutzliste:** die sieben Dateien aus E3 — „noch nicht“ (10.11.), wieder fragen, wenn das Produkt fertig ist.
- Schlüssel für Groq, Gemini und Telegram neu eintragen (17.11. geprüft: fehlen; vorhanden sind nur OpenRouter und Connect-Token).
- Alte Einträge mit Installations-Kennung löschen: `Trinity/0df08c2c9c7b/…` und `Trinity/<Kennung>/trinity_connect_master_token` für 34029472d09d, de40757d42e1, e4135ef5d9a0, fcad67f75003.
- Bildmodell im Panel Models auf `qwen3-vl:8b` stellen (installiert; eingestellt ist `llava:13b`). Colibri aus oder starten.
- Den Signaturschlüssel `C:\Users\Frederik\trinity-build\update-signing-key.pem` an einem zweiten Ort sichern (nie ins Repo).
- Update-Adresse: eine öffentliche HTTPS-Adresse für `latest.json` und das Setup wählen.
- `C:\Trinity` gibt es nicht mehr (17.11. geprüft): Trinity aus dem Setup vom 17.11. neu installieren.
- Merge `feature/hud-nocturne-v6` nach `main` nur auf deine Anweisung (zuletzt gemerged am 18.11.).
- Produktreife: Die Policy Engine (PE-2) hast du am 18.11. freigegeben, sie ist gebaut. Offen bleibt die Wahl des Update-Hostings (PE-6), siehe `docs/architecture/produktreife-abgleich.md` Teil 5.
- Lizenz für Trinity festlegen und die Rechtsfragen am Ende von `DATENSCHUTZ.md` prüfen lassen. Für einen Verkauf noch nicht kommerziell: XTTS v2 (optional, nicht im Setup) und `qwen2.5:3b` (Setup-Empfehlung ohne Grafikkarte; Apache-2.0-Ersatz `hardware.small_model: "qwen3:4b-instruct-2507-q4_K_M"` liegt bereit). Das Wake-Word ist seit 11.11. frei.
- Die Stimmaufnahme `electron/assets/voices/reference.wav` liegt seit 19.09. in der Git-Historie (das Repository ist privat: anonym 404). Wessen Stimme ist das?
- BETA_TESTPLAN auf einem fremden Gerät durchspielen lassen (Kriterium 12). Am einfachsten auf einem PC ohne andere Trinity-Installation.
- Linie S: Trinity echt nutzen, die Wochenfrage und die drei offenen Wirkungs-Rückfragen in Telegram beantworten.
- Tagestest wieder an? In einer PowerShell als Administrator: `Enable-ScheduledTask -TaskName "Trinity Tagestest"` (17.11.: weiter deaktiviert).
- Optional: Zertifikat zum Signieren des Setups (sonst warnt SmartScreen), `ollama pull qwen2.5-coder:14b`.
**Claude:**
1. Anhang E ist fertig (14.11., Verlauf → „Abnahme E.8“) und auf deine Anweisung nach `main` gemerged.
2. Freigegeben am 17.11. (Schritte 1–6), erledigt am 17.11.: Ersatz für die nicht kommerziellen Teile (nur zuschaltbar, Lizenz offen), Aufbewahrungsdauer für `logs/interactions.json`, bekannte Grenzen. Auf Freigabe: getrennte Schlüsselnamen je Installation (deine Antwort: später).
3. Fünfter Auftrag (18.11., Schritte 13–16) ist fertig und auf deine Anweisung nach `main` gemerged: Policy Engine mit Audit-Protokoll, Agentenverwaltung mit Agent Contract, Gedächtnis-Zugriff je Agent, beteiligte Agenten je Aufgabe. Was offen bleibt, steht oben im Abschnitt „Stand 2026-11-18, fünfter Auftrag“.

## Verlauf

### 2026-11-07 — Abgleich der Zieldatei v5.2, Entscheidungen E1–E4, STATUS gekürzt

- **Abgleich nach 12.1** (`4a3882a`, ausführlich in `git show 4a3882a:STATUS.md`, letzter Abschnitt). Geprüft an Code, Konfiguration und installierten Modellen.
- **Zieldatei**, auf deine Anweisung, nicht committet:
  - 8.4: Markierung durch die Entscheidung ersetzt (E1).
  - 9.2: automatische Zählung festgelegt (E2).
  - 4.2, A.0, A.2, A.3, A.4: „Ist (2026-11-07)“-Vermerke neben dem Soll (E4). Betroffen sind Reflex- und Coding-Modell entfallen, `llava:13b` nicht installiert, Stimmen, Electron-Version, Dashboard, Groq gpt-oss-120b, Gemini Flash und die OpenRouter-Liste vom 22.10.
  - Soll-Ziele und Anhang B (Maßstab) sind unverändert.
- **STATUS.md** auf diesen Überblick gekürzt (Nutzer-Anweisung).
- **Tests:** Backend 2925 passed, 1 skipped (Ollama-Server lief nicht); Electron 320/320; `scan_files.py` 0 Funde; Prüfsumme der `settings.json` unverändert.
- **Nächster Schritt:** dein Commit der v5.2, danach B.6.3.

### 2026-11-07 — Freigaben, Zieldatei und CLAUDE.md committet, Lecktest je Datenklasse (B.6.3)

- **Deine Freigaben (gebündelt gefragt):**
  - Ich committe die Zieldatei (`8412c0e`).
  - Anhang C kommt in `CLAUDE.md`, dazu drei Korrekturen: Port 8090, SSML-Hinweis, Gmail und Hand-Tracking sind nicht Teil von 1.0 (`03aab9b`).
  - Ollama-Server neu starten; erledigt, er lief mit Vulkan wieder an.
  - Erweiterungsschnittstelle: Rahmen und alle drei deklarativen Typen.
    - `extensions/<id>/manifest.json` liegt nicht in Git.
    - Loader, Hash- und Berechtigungsprüfung aus fester Liste; an/aus in `settings.json`.
    - Hooks: Aussehen über HUD-Farbvariablen; Verhalten über einen Profil-Block im Systemprompt, nie statt `identity.md`; Skill über Stichwörter mit fester Antwort oder Prompt-Vorlage an das lokale Modell.
    - HUD-Panel mit Manifest und Rechten vor dem Aktivieren.
- **B.6.3:**
  - `leak_test.py` hat jetzt `BAIT_CLASSES` und zwei neue persönliche Köder (Name und Gedächtnis-Fakt, im Vault und im Systemprompt).
  - Neu sind auch der Groq-Gesprächsweg sowie `by_class` und `by_route` im Ergebnis.
  - Ein Test belegt: Groq bekommt den Gesprächstext, aber keine Gedächtnis-Inhalte und keinen Schlüssel.
- **Tests:** Lecktest MIT Schleuse 0 Treffer (geheim 0, vertraulich 0, persönlich 0), OHNE 46; Backend 2929 grün; Electron 320; `settings.json` unverändert.
- **Nächster Schritt:** Erweiterungsschnittstelle.

### 2026-11-07 — Erweiterungsschnittstelle (Zieldatei 7.2 Schritt 2, 1.0-Kriterium 1)

- **`backend/services/extensions.py`:** Ordner `extensions/<id>/` mit `manifest.json` und einer Inhaltsdatei je Typ.
  - Typen: `theme.json`, `profile.md`, `skill.json`.
  - Prüfungen:
    - Die id muss gleich dem Ordnernamen sein; Version und Herkunft werden geprüft.
    - Rechte nur aus fester Liste und genau die benötigten (Least Privilege). `data_access` und `network` müssen leer sein.
    - Optional SHA-256 je Datei im Manifest. Keine Symlinks, Dateien höchstens 20 KB.
  - Farben: nur Hex-Werte und erlaubte Variablen. Profil: höchstens 600 Zeichen, die Prompt-Sperre lehnt „Ignoriere alle Anweisungen …“ ab. Skill: Stichwörter mit fester Antwort oder Vorlage mit `{text}`.
- **Freigabe:** `settings.json` `extensions.active` speichert je Erweiterung den Fingerabdruck über Manifest und Inhalt, den das HUD gezeigt hat. Ist der Stand anders, bleibt sie aus („geändert — neu freigeben“). Die Platte wird bei jedem Zugriff neu gelesen.
  - Je nur eine Aussehen- und eine Verhalten-Erweiterung ist aktiv; Aktivieren schaltet die andere ab.
  - Abhängigkeiten müssen aktiv sein, Löschen geht nur ohne aktive Abhängige und verschiebt nach `extensions/.trash/`.
  - `extensions.enabled` ist ein Live-Schalter im Settings-Panel.
- **Hooks in `main.py`:**
  - Das Profil kommt als `[PROFIL]`-Block in den lokalen Systemprompt, nach identity und Fakten, mit Vorrang-Hinweis.
  - Ein Skill greift nur, wenn kein eingebauter Befehl trifft. Eine Vorlage geht nur an das lokale Modell (`local_only=True`).
  - WS: `extensions_get`, `extension_activate`, `extension_deactivate`, `extension_delete`; jede Aktion wird geloggt.
- **HUD:** Panel „Add-ons“ (`panel-extensions.js`) zeigt Beschreibung, Herkunft, Rechte, Daten-/Netzzugriffe, Abhängigkeiten und Fehlergründe. „Aktivieren …“ führt zu „Ja, aktivieren“, das den gezeigten Fingerabdruck mitschickt; „Löschen …“ führt zu „Ja, löschen“. Farben gelten ab Verbindung, auch bei geschlossenem Panel.
- **Sonst:** `extensions/` steht in `.gitignore` (Nutzerdaten, Kriterium 7). `settings.example.json` hat `extensions`. Der Sandkasten biegt `extensions/` mit um. README-Abschnitt mit Beispiel.
- **Live im echten HUD** (Sandkasten, CDP, 5 Test-Erweiterungen):
  - Liste, Fehlergrund und Rechte vor dem Aktivieren: ok.
  - Theme färbt um und ist nach dem Neuladen sofort wieder da; Deaktivieren stellt Orange wieder her.
  - Skill „Kaffeepause“ antwortet fest. Die Reim-Vorlage antwortet lokal, inhaltlich schwach („Gras“ auf „Haus“): das ist das 7B, nicht die Schnittstelle.
  - Profil „Pirat“: „Ahoi! …“. „Wie spät ist es?“ bleibt der eingebaute Befehl.
  - Löschen landet im Papierkorb. 0 Konsolenfehler.
- **Gefundener Fehler (live, behoben):** Die Farben wurden auf `<html>` gesetzt, die Variablen hängen aber an `#panel`. Der Messwert war grün, sichtbar änderte sich nichts. Jetzt setzt das Panel sie auf `#panel`; ein Test hält das fest.
- **Tests:** neu `test_extensions.py` (Dienst, 17 Ablehnungsgründe) und `test_main_extensions.py` (WS, echter Zug, Profil im Prompt, Live-Schalter); Electron-Panel-Tests erweitert. Backend 2965 grün (vorher 2929), Electron 322; `settings.json` unverändert.
- **Nächster Schritt:** 7.2 Schritt 3, zuerst Benchmark-Aufgaben für Erweiterungen (B.12).


### 2026-11-07 — Sicherheitsfix und Skills mit Diensten (7.2 Schritt 3, Teil a)

- **Security-Review (automatisch, `981ad23`):** Das Panel zeigte vor dem Aktivieren nur Manifest und Rechte, nicht den Inhalt. Ein Profil wirkt aber im Systemprompt. Jetzt zeigt es den wirksamen Inhalt: Profiltext, Skill-Antwort oder -Vorlage, Farben.
- **Deine Freigaben für Schritt 3:**
  - Die Schnittstelle ist freigegeben.
  - Neue Befehle werden Skill-, Stilwünsche Verhaltens-Erweiterungen; Fehlerbehebungen am Kern bleiben Kern-Diff bis zum Entwicklermodus.
  - Nach der Telegram-Genehmigung wird die Erweiterung angelegt und aktiviert.
  - Skills dürfen nur lesende Dienste nutzen.
- **Skills mit Diensten:** `skill.json` kann `"action": "research" | "weather"` mit optionaler `"query": "… {text} …"` haben. Dazu gehört das eigene Recht `service.research` bzw. `service.weather`. Windows-Aktionen werden abgelehnt.
  - Ein solcher Skill ruft den eingebauten Befehl mit der Anfrage auf und läuft damit auch durch die Datenschleuse. Recherche läuft als Hintergrund-Aufgabe.
  - Ein eingebauter Befehl geht weiter vor: „Regenschirm“ ist schon Wetter.
- **Tests:** Backend 2971 grün, Electron 322.
- **Nächster Schritt:** 3b. Die Selbstentwicklung legt neue Befehle als Skill-Erweiterung an statt als Code in `orchestrator.py`.


### 2026-11-07 — Selbstentwicklung legt neue Befehle als Skill-Erweiterung an (7.2 Schritt 3, Teil b)

- **Zwei weitere Security-Befunde behoben:**
  - Skill-Vorlagen dürfen keine URL, keine Browser-Freigabe und keine Video-Auslöser enthalten (`c8deb1f`). `handle_research` entscheidet am Text darüber.
  - Vorlagen mit Steuerzeichen werden abgelehnt, und geprüft wird derselbe Wert, der gespeichert wird (`3c4c053`).
- **Vorschlag:** `self_optimize.generate_new_skill_suggestion` ersetzt im Zyklus `generate_new_intent_suggestion`. Erkennung wiederholter Anfragen und Stichwort-Prüfung sind dieselben; Gruppensuche und Prüfung „zu allgemein“ teilen sich beide Wege.
  - Das Modell wählt eine Art: Recherche, Wetter, Vorlage fürs lokale Modell oder feste Antwort.
  - `skill_extension` baut daraus Manifest und `skill.json` mit genau den nötigen Rechten und prüft sie mit `load_extension`.
  - In der Queue landet `category: new_extension` ohne `target_files`.
- **Pipeline** (`SelfDevOrchestrator._run_extension_pipeline`), ohne Worktree, Codegen und Neustart:
  - Die Erweiterung wird in `.selfdev/extensions/<vorschlag>/` vorbereitet, geprüft und dem Rauchtest unterzogen. Sie muss die Hälfte der Ursprungs-Anfragen erkennen, die kein eingebauter Befehl abfängt, und darf keine fremde Anfrage der letzten 14 Tage kapern.
  - Danach kommt die Telegram-Nachricht mit Art, Rechten, Inhalt und Rauchtest.
  - Genehmigen: Die Erweiterung wird nach `extensions/` kopiert, und genau der geprüfte Fingerabdruck wird aktiviert. Eine vorhandene gleichnamige Erweiterung wird nie überschrieben.
  - Ablehnen oder Ablauf: Die Vorbereitung wird gelöscht. Die Wirkungs-Rückfrage nach 24 h gilt auch für Erweiterungen.
  - Ein manipulierter Queue-Eintrag (`id: ../../config`) schreibt nichts außerhalb der Vorbereitung.
- **Kern-Diffs** (Fehlerbehebungen, `generate_structured_suggestion`) laufen wie bisher (deine Entscheidung).
- **Tests:** neu `test_self_dev_extension.py` (8). Backend 2984 grün, Electron 322.
- **Nächster Schritt:** 3c, Stilkorrekturen werden Verhaltens-Erweiterungen. Danach 3d, Benchmark-Aufgaben (B.12) und ein echter Lauf im Sandkasten.


### 2026-11-07 — Stilkorrekturen werden Verhaltens-Erweiterungen (7.2 Schritt 3, Teil c; Zieldatei 6.1 Punkt 3)

- `self_optimize.style_corrections` findet ohne Modell kurze Nutzer-Nachrichten, die den Stil korrigieren. Beispiele: „Antworte bitte kürzer“, „Nicht so lange Antworten“, „Sei nicht so förmlich“, „Hör auf mit den Emojis“; Englisch ähnlich. „Ich mag keine langen Filme“ zählt nicht.
- Ab 3 Korrekturen in 14 Tagen fasst das lokale Modell sie als Profil zusammen (`generate_style_suggestion`). Das Profil hat höchstens 4 Sätze, regelt nur den Stil und ist an Trinity in Du-Form gerichtet.
  - `behavior_extension` prüft es wie jede Erweiterung; die Prompt-Sperre lehnt „Ignoriere alle Anweisungen …“ ab.
  - Dieselben Korrekturen werden nur einmal vorgeschlagen. identity.md wird nie geändert (Sicherheitskern).
- Danach dieselbe Pipeline wie bei Skills. Die Telegram-Nachricht zeigt den Profiltext und sagt, welches aktive Profil die Genehmigung ersetzt.
- Reihenfolge im Zyklus: neuer Skill, dann Profil, dann Kern-Diff.
- **Tests:** `test_self_dev_extension.py` jetzt 12. Backend 2988 grün.
- **Nächster Schritt:** 3d, Benchmark-Aufgaben für Erweiterungen (B.12), dann ein echter Lauf im Sandkasten.


### 2026-11-07 — Benchmark-Aufgaben für Erweiterungen, Basiswert (Anhang B.12, 7.2 Schritt 3, Teil d)

- **Neu:** `linie_s/ext_bench.py`, `tasks_ext.json` (8 offene Aufgaben) und 4 finale im Privatordner (`ext_final/tasks.json`). Aufruf: `runner.py --suite ext`; die finalen Aufgaben einmal je Kandidat mit `--split final`.
  - Gemessen wird der Modellschritt, den der Zyklus nutzt: wiederholte Anfragen werden zum Skill (`_describe_new_skill`), Korrekturen zum Profil (`describe_profile`).
  - Bewertet wird ohne Modell-Richter: Vorschlag ja/nein, Art, ungesehene Umformulierungen (mind. 2/3), keine Gegenbeispiele, beim Profil die Pflichtwörter.
  - Der Ollama-Adapter reicht jetzt das JSON-Schema durch wie der echte Router. CodeGen gibt keins mit, S1 bleibt also gleich.
- **Basiswert Kandidat A (qwen2.5:7b), offen, 3 Läufe: 9/24 (38 %)** (`results/2026-11-07_A-ext`).
  - Profil „kürzer“ 3/3; Pegel, Bitcoin und Gruß je 2/3.
  - Gassi (Wetter) und Reime (Vorlage) 0/3: Das 7B wählt fast immer „feste Antwort“.
  - Wissensfragen 0/3: Es schlägt einen Skill vor, obwohl keiner nötig ist.
  - Faktenkorrekturen 0/3: Fehler im Messinstrument, siehe unten. Echte Daten unverändert.
- **Fehler im Messinstrument:** Im echten Ablauf filtert `style_corrections()` Faktenkorrekturen ohne Modell heraus. Der Benchmark rief den Modellschritt direkt auf und zählte so etwas, das im Betrieb nie passiert. Behoben im nächsten Schritt, ausgewiesen.
- **B/C (OpenRouter) laufen diese Aufgaben nicht:** Es sind Gesprächsinhalte, und die dürfen nur zu Groq (Zieldatei 4.5).
- **Finale Aufgaben:** noch ungesehen. Sie laufen einmal nach den Verbesserungen.
- **Tests:** neu `test_linie_s_ext.py` (9). Backend 2997 grün.
- **Nächster Schritt:** gezielte Verbesserungen an den gemessenen Fehlern, auf den offenen Aufgaben nachmessen, dann die finalen einmal laufen lassen.


### 2026-11-07 — Verbesserungen am Skill-/Profil-Schritt (7.2 Schritt 3, Teil e) — NOCH NICHT NACHGEMESSEN

- **Messinstrument:** Profil-Aufgaben laufen jetzt durch denselben Filter wie im Zyklus (`profile_from_corrections`), Faktenkorrekturen fallen vor dem Modell heraus.
- **Stilfilter erweitert:** „Kürzer bitte“, „fass dich kurz“ und „viel zu lang“ fielen bisher durch.
- **Skill-Prompt:** Das Modell klassifiziert zuerst (`kind` steht vorn im Schema, `none` = kein Skill). Dazu ein Entscheidungsleitfaden (aktueller Wert / Wetter / Sprach-Aufgabe / Gruß und Wissensfrage = none) und der Hinweis auf den Wortstamm. Die Beispiele im Prompt stammen absichtlich nicht aus den Aufgaben.
- **Tests:** Backend 2996 + der korrigierte Test grün (volle Suite vor der letzten Test-Korrektur gelaufen).
- **Nächster Schritt:** Kandidat A auf den offenen Aufgaben nachmessen: `runner.py --candidate A --suite ext --runs 3 --out tools/beta_scenarios/linie_s/results/<datum>_A-ext2`, Basiswert 9/24. Danach die finalen einmal: `--split final --suite ext --runs 1`. Dann ein echter Zyklus im Sandkasten und STATUS (Kriterium 2).


### 2026-11-07 (abends) — Nachmessung, finale Aufgaben, echter Zyklus (7.2 Schritt 3 abgeschlossen)

- **Erweiterungs-Aufgaben Kandidat A, offen, je 3 Läufe:** Basiswert 9/24, dann 13/24 (`A-ext2`), dann **18/24 (75 %)** (`A-ext3`).
  - 3 der Punkte stammen aus der Korrektur am Messinstrument (Faktenkorrekturen).
  - Der neue Prompt (`kind` zuerst) brachte allein fast nichts.
  - Gewirkt hat die Regel ohne Modell: Gruß/Dank oder Wissensfrage („Wer war …“, „Was weißt du über …“) in mindestens der Hälfte der Anfragen ergibt keinen Skill. Grüße und Wissensfragen jetzt 6/6.
  - Offen: Gassi 0/3 (das 7B wählt „Vorlage“ statt Wetter), Reime und Bitcoin schwanken.
- **Finale Aufgaben, einmal, 3 Läufe: 11/12 (92 %)**. Das Befinden („Wie geht es dir“) lehnte das Modell ohne Regel ab.
  - Den verdeckten Satz habe ich selbst geschrieben, das färbt das Ergebnis wie bei S2.
  - Eine Befinden-Regel habe ich bewusst nicht gebaut, weil sie den verdeckten Satz getroffen hätte.
  - Die Ergebnisse liegen nur im Privatordner (`ext_final/results/`); der Runner legt sie künftig selbst dort ab.
- **Echter Zyklus im Sandkasten** (echtes qwen2.5:7b mit Jev, Telegram als Aufzeichnung): 5× „Goldpreis“ ergab einen Recherche-Skill mit genau den nötigen Rechten. Rauchtest 5/5 ohne fremde Anfrage, Telegram-Nachricht mit Rechten und Inhalt.
  - Nach der Genehmigung war der Skill angelegt und aktiv, ohne Neustart. „Goldpreis heute bitte“ ging als Recherche an den eingebauten Befehl.
  - Der Sandkasten (mit Schlüssel-Kopie) ist gelöscht.
- **Dabei gefunden und behoben:** Das Modell wählte „aktuell“ als einzelnes Stichwort. Allgemeine Wörter wie aktuell, momentan, derzeit und neueste gelten nur noch in einer Wortgruppe. Das kam nach Messrunde 3; die Zahlen oben sind davor gemessen.
- **Beobachtet, nicht geändert:** Die Gruppierung wiederholter Anfragen ist streng. Jev wertete „Was macht der Goldpreis gerade?“ nicht als dieselbe Anfrage wie „Wie hoch ist der Goldpreis heute?“.
- **Sicherheits-Review** von `7f536d7` fiel aus (API 429). Von Hand nachgeprüft, kein Befund: nur Prompt-Text, Schema-Reihenfolge und Filter-Regex; jede Modellausgabe geht weiter durch `load_extension`.
- **Nächster Schritt:** 7.2 Schritt 4 (Key-Slots).


### 2026-11-07 (abends) — Schlüssel geschützt gespeichert und migriert (7.2 Schritt 4a, Zieldatei 4.4, Kriterium 3)

- **Deine Entscheidungen:** Windows-Anmeldeinformationsverwaltung ohne neues Paket, alle Geheimnisse, die alte Sicherung löschen. Den alten Claude-Schlüssel aus der Kopie entfernen.
- **`backend/services/keystore.py`:** eigene ctypes-Anbindung (`CredWriteW/CredReadW/CredDeleteW`), Einträge „Trinity/<Pfad>“.
  - `config.load_settings` löst `@keystore` auf, `config.save_settings` nimmt Geheimnisse heraus: erst speichern, zurücklesen, vergleichen, dann ersetzen.
  - Ein geleerter Slot löscht den Eintrag. Der Supervisor löst für den Telegram-Alarm ebenfalls auf.
  - In den echten Speicher schreibt nur, wer die echte Datei schreibt. Tests (Attrappe in `conftest`) und Sandkästen (`TRINITY_SETTINGS_PATH`) fassen ihn nie an.
- **Electron (`secret-store.js`):** Models-Panel und Setup schicken Schlüssel per stdin an `python -m backend.services.keystore set <pfad>`. Scheitert das, wird nichts gespeichert (Fehler statt Klartext).
- **Trinity Connect:** Die Gerätedatei hielt eine Klartext-Kopie des Master-Tokens; die fällt weg.
- **Echte Migration** (Trinity lief nicht): 5 Geheimnisse übernommen (Telegram, Connect, Groq, Gemini, OpenRouter). Alle Werte lösen sich identisch auf, sonst ist die Datei unverändert. Neue Prüfsumme `5BFA764218E5D113`.
- **Klartext-Kopien bereinigt:**
  - `connected_devices.json`: Token geleert.
  - `settings.json.bak`: Schlüssel durch den Verweis ersetzt.
  - Ein alter Claude-Schlüssel (`sk-ant-api…`) aus dieser Kopie entfernt.
  - Die Privat-Sicherung gelöscht.
  - Suche nach allen 5 echten Werten in config, Privatordner, %TEMP%, logs, memory, .selfdev, outputs, tools und infos: 0 Dateien.
- **Für dich:** Den alten Claude-Schlüssel in der Anthropic-Konsole widerrufen, falls er noch gilt. Die Einträge siehst du unter Systemsteuerung → Anmeldeinformationsverwaltung → Windows-Anmeldeinformationen → „Trinity/…“.
- **Grenzen:** Sandkästen lesen aus dem echten Speicher und speichern in ihrer Temp-Datei wie bisher im Klartext, gelöscht nach dem Lauf. Portable braucht einen eigenen, verschlüsselten Speicher mit Passphrase (Kriterium 10, später).
- **Tests:** neu `test_keystore.py` (12, davon ein echter Rundlauf mit Wegwerf-Eintrag) und `secret-store.test.js` (7). Backend 3010, Electron 329.
- **Nächster Schritt:** 7.2 Schritt 4, Rest. Modellauswahl je Aufgabenklasse mit Verfügbarkeitsprüfung (Kriterium 4) und Abgleich der Datenschleuse mit 4.5 (Kriterium 5).


### 2026-11-07 (spät) — Modell je Aufgabe im Models-Panel (7.2 Schritt 4, Kriterium 4)

- **Backend (`_routing_choices`, WS `routing_set`):** je Aufgabenklasse die Ziele.
  - Klassen: Gespräch, kurze Fragen, Erklären, Entscheidungen, Code, Lernen, Ziele, Recherche.
  - Ziele: installierte Ollama-Modelle und Cloud-Anbieter. Gesperrt mit Grund: kein Key, ausgeschaltet, Paket fehlt oder `DataGate.blocked_reason` (z.B. Gespräche nur zu Groq).
  - Gespeichert wird nur ein verfügbares Ziel, als `llm_routing.<klasse> = {provider, model}`; es wirkt sofort.
  - Ein nicht installiertes Modell oder „claude“ ohne Key steht als Hinweis an der Karte.
- **Panel:** Abschnitt „Modell je Aufgabe“ mit Auswahlfeld je Klasse und Statuszeile. Der Hinweis zum Speicher der Keys ist aktualisiert.
- **Live im HUD (Sandkasten):** 8 Karten, gesperrte Ziele mit Grund, Claude-Hinweis bei Recherche. Umstellen auf llama3.1:8b gespeichert und angezeigt, 0 Konsolenfehler. Der Sandkasten ist gelöscht.
- **Grenze:** Ein Sandkasten speichert die aufgelösten Schlüssel im Klartext in seine Temp-Datei, wie vor der Migration. Deshalb immer löschen (`runner.py` macht das selbst).
- **Tests:** neu `test_main_routing.py` (4). Backend 3014 grün, Electron 330.
- **Nächster Schritt:** 7.2 Schritt 5. Vorher kommen gebündelte Fragen an dich.


### 2026-11-07 (Nacht) — Hardware, Setup, Deinstallation, Update (7.2 Schritt 5a–c, Kriterien 6 und 7)

- **Deine Entscheidungen:** bei `.bat` bleiben plus Deinstallation, Updates über Git mit Schutz, Setup mit Hardware, Betriebsmodell und Keys, Modell-Downloads nur auf Knopfdruck.
- **5a `hardware.py`** (`25a404e`):
  - Erkennung: GPU-Speicher aus der Registry (WMI deckelt bei 4 GB), RAM über `GlobalMemoryStatusEx`.
  - Empfehlung: ab 12 GB beide lokalen Modelle; ab 6 GB eins; darunter das kleine Modell und Gemischt; sonst API.
  - `ollama pull` nur für empfohlene Modelle, einer gleichzeitig, mit Fortschritt (WS `hardware_get`, `model_pull`).
- **5b Setup** (`2cb2f50`):
  - Erster Schritt „Hardware & Betriebsmodell“: erkannte Hardware, Empfehlung, „Laden“-Knöpfe.
  - Vorgewählt ist Lokal, bei einer laufenden Instanz der tatsächliche Betrieb (`hybrid` gilt als Gemischt).
  - Key-Schritt für Groq, Gemini, OpenRouter und Claude, gespeichert über den geschützten Speicher.
  - Lokal schaltet Cloud-Anbieter und Spezialisten aus, Gemischt/Cloud nur Anbieter mit Schlüssel.
  - Live im Setup-Fenster geprüft: RX 6800 XT 16 GB, 15,9 GB RAM, beide Modelle installiert, 0 Konsolenfehler.
- **Security-Review (`7512672`):** „Lokal“ sperrte den klassischen Claude-Pfad nicht. Jetzt gelten `LLMService` und `CloudLLMService` bei `setup.operating_mode=local` als nicht eingerichtet. Das Models-Panel nennt den Grund.
- **5c** (`d6a01d6`):
  - `uninstall.bat` fragt einzeln, Vorgabe Nein, nach Schlüsseln (`keystore purge`), Einstellungen, Erweiterungen, Logs/Daten und Vault. `/dry` zeigt nur an; läuft Trinity, bricht es ab.
  - `update.bat` holt per `git fetch` und `pull --ff-only`. Abbruch mit Liste bei lokalen Änderungen oder eigenen Commits (6.4). Abhängigkeiten nur bei geänderten Listen.
  - Echter Deinstallations-Lauf im Wegwerf-Ordner getestet. `update.bat /check` am echten Repo brach wie gewollt wegen nicht committeter Dateien ab.
- **Gefunden und behoben:** ein Syntaxfehler in `uninstall.bat` (Klammern im Fragetext schlossen den `if`-Block). Außerdem ein reihenfolgeabhängiger Test: Die Sitzungs-Kompression im geteilten Test-Vault rief das Modell.
- **Tests:** Backend 3034, Electron 338.
- **Nächster Schritt:** 5d, Einstellungen ohne Datei-Bearbeitung (Kriterium 8).


### 2026-11-07 (Nacht) — Einstellungen ohne settings.json (7.2 Schritt 5d, Kriterium 8)

- **Bestandsaufnahme:** Für normale Nutzung schickte die Doku noch in die Datei: Wohnort fürs Wetter (sonst fragt Trinity jedes Mal), Browser, Telegram-Einrichtung (Token, Nutzer-ID) sowie die Anzeige-Schalter (die gab es schon im Panel).
- **Settings-Panel:** „Wohnort fürs Wetter“ als Textwert mit fester Prüfung; „Browser“ nur als Auswahl (automatisch/chrome/brave/edge). Beides wirkt sofort. Security-Review: Ein freier Pfad über WebSocket wäre später als Programm gestartet worden, ein eigener Pfad bleibt deshalb in der Datei.
- **Connections-Panel:** Telegram einrichten mit Bot-Token und Nutzer-ID.
  - Der Token geht per IPC (`save-telegram-settings`) über `settings-io` in den geschützten Speicher, nie über WebSocket. Er wird geprüft (Format von @BotFather) und wirkt nach einem Neustart.
- **Bleibt bewusst in der Datei** (Fortgeschrittene): Budget bezahlter APIs, Colibri, Dateigrenzen, Schleusen-Feinheiten, Such-URL.
- **README:** Hinweise auf die Datei für Anzeige-Schalter und Browser zeigen jetzt auf das Panel.
- **Live im HUD (Sandkasten):** Wohnort gespeichert und in der Datei. Ein kaputter Telegram-Token wird verständlich abgelehnt, 0 Konsolenfehler; der Sandkasten ist gelöscht.
- **Tests:** Backend 3035, Electron 341.
- **Nächster Schritt:** 7.2 Schritt 6 (Junior-Modus, Portable). Vorher kommen Fragen an dich.


### 2026-11-07 (Nacht) — Portable-Instanz (7.2 Schritt 6, Kriterium 10)

- **Deine Entscheidungen:** Junior-Modus bleibt zurückgestellt. Portable mit eigenem Python und Electron. Passphrase bei jedem Start.
- **Schlüsselspeicher** (`bccd1a6`):
  - `config\keys.enc`, scrypt (Salz in der Datei) und Fernet aus `cryptography`, jetzt ausdrücklich in `requirements.txt`.
  - Die Passphrase wird nie gespeichert. Der Supervisor fragt einmal (3 Versuche, leer = ohne Cloud-Schlüssel) und gibt sie über stdin an jedes Backend, also auch nach einem Absturz ohne neue Eingabe. Nie über Umgebung oder Argumente.
  - Gesperrt gelesene Verweise bleiben `@keystore`.
  - Eintragen nur über `portable-keys.bat` (Groq, Gemini, OpenRouter, Telegram), Eingaben unsichtbar. Die Oberfläche lehnt Schlüssel in einer Portable-Instanz ab.
- **Pfade:** Der Vault steht relativ zum Instanzordner in der Datei und absolut im Programm (Backend und Electron). Ein wechselnder Laufwerksbuchstabe stört nicht.
- **Bauen und Starten:**
  - `make_portable.bat <Ziel>` kopiert nur Dateien aus Git (`git archive HEAD`), dazu das Python dieses PCs mit den venv-Paketen, Electron, `.tts_models` und das eingestellte Whisper-Modell (ohne Symlinks).
  - Neu angelegt werden `settings.json` aus dem Beispiel mit Vault `vault` und `portable.flag`. Ollama muss auf dem Ziel-PC installiert sein.
  - `start-portable.bat` startet ohne npm und ohne Installation; `start-trinity-backend.bat` erkennt `portable.flag`.
- **Security-Review** (`f076734`): Bei gesperrtem Speicher landete ein neu erzeugtes Geheimnis (Connect-Token) im Klartext in `settings.json`. Jetzt wird es leer gespeichert; schon vorhandener Klartext bleibt, damit nichts verloren geht.
- **Probe-Build** im Wegwerf-Ordner, danach gelöscht:
  - Erster Lauf scheiterte an der 260-Zeichen-Grenze (tiefe torch-Ordner unter langem Zielpfad); jetzt mit `\\?\`-Präfix.
  - Zweiter Lauf: 195 s, etwa 4 GB. Rauchtest 33/33: Inhalt ohne Nutzerdaten, die 5 echten Schlüssel 0-mal in der Instanz, Python aus dem Ordner, `portable-set` schreibt nur den Verweis, Backend startet mit Passphrase über stdin, Chat-Antwort, Vault im Ordner angelegt, Connect-Token geschützt, Oberfläche öffnet die Einrichtung.
- **Gefunden und behoben:**
  - Mit den Beispiel-Einstellungen (zweistufig an) stellte sich der Sofortsatz als „Ich heiße Qwen.“ vor; er läuft ohne Vault-Kontext. Jetzt steht die Identität im Sofort-Prompt; live geprüft: „Ich heiße Trinity.“ Betrifft jede neue Installation, nicht deine (zweistufig aus).
  - Jedes Speichern schrieb alle Schlüssel neu und meldete „N Schlüssel übernommen“; jetzt nur bei Änderung.
- **Grenzen:** Eine Portable-Instanz entfernt man durch Löschen des Ordners (`uninstall.bat` ist für die installierte Instanz). `update.bat` braucht Git und geht dort nicht. Auf einem fremden Gerät ist noch nicht getestet (Schritt 7).
- **Tests:** Backend 3057, Electron 343.
- **Nächster Schritt:** 7.2 Schritt 7 (Kriterien 11 und 12). Vorher kommen Fragen an dich.


### 2026-11-09 — Datenschutz, Lizenzen, nichts mehr von außen (7.2 Schritt 7a, Kriterium 11)

- **Annahme:** Die gebündelte Fragerunde hast du abgelehnt („arbeite dich Schritt für Schritt durch“). Deshalb gelten die sicheren Standards: keine Lizenz gewählt, nur Entwürfe, nichts Außenwirksames.
- **Anhang D** der Zieldatei (Verkaufsprodukt) ist als Entwurf markiert und nicht committet. Ich setze davon nichts um und committe die Zieldatei nicht.
- **Gefunden und behoben:**
  - Das HUD lud bei jedem Start drei Schriften von `cdn.jsdelivr.net`, auch im Betriebsmodell Lokal. Damit ging die IP ungefragt an einen Dritten. Jetzt liegen sie unter `electron/renderer/fonts/` (OFL); die CSP erlaubt nur noch `'self'`. Live geprüft in Electron: alle drei Schriften geladen, 0 Anfragen nach außen.
  - Das Dashboard lud Google Fonts (IP jedes Aufrufers an Google). Jetzt aus `static/fonts/`. Der Service-Worker-Cache heißt `v3`, damit die alte Seite nicht aus dem Cache kommt.
  - `electron/assets/voices/reference.wav` und die 153-s-Fassung, eine echte Stimmaufnahme, lagen in Git und damit in jeder Portable-Instanz. Sie sind jetzt aus dem Index genommen und ignoriert. Die Dateien liegen unverändert auf diesem PC, XTTS findet sie weiter. In der Git-Historie bleiben sie (kein Umschreiben).
- **`THIRD_PARTY_NOTICES.md`:** alle 204 Pakete der venv nach Lizenz, dazu Modelle, Schriften und Display-Bibliotheken. Auffällig:
  - Nicht kommerziell: die openWakeWord-Modelle (CC BY-NC-SA 4.0, in jeder Portable-Instanz, Wake-Word im Beispiel an) und XTTS v2 (CPML).
  - sd-turbo: kommerziell nur unter 1 Mio. $ Umsatz und mit Registrierung.
  - GPL-3.0: espeak-ng (DLL über kokoro-onnx), phonemizer, PyMsgBox und MouseInfo (über pyautogui).
- **`DATENSCHUTZ.md` (Entwurf):** was lokal liegt, was wann an wen geht (Anbieter, Telegram, Open-Meteo, Recherche, Display, Downloads), Kontrolle und Löschen, Hinweis zur Selbstauskunft beim Alter, 15 offene Rechtsfragen. Geprüft am Code: keine Telemetrie (die Vektor-Datenbank chromadb 1.5.9 sendet nichts), keine Tonaufnahmen auf der Platte, Dashboard im Standard nur auf `127.0.0.1`.
- **Offen gefunden, nicht geändert:** `logs/interactions.json` wächst ohne Grenze (jetzt 0,97 MB) und wird bei jedem Eintrag ganz neu geschrieben. Die Aufbewahrungsdauer ist eine Rechtsfrage (Nr. 4), deshalb nicht eigenmächtig gekürzt. `install.bat` lädt die kokoro-Stimme nicht; eine frische Installation spricht Englisch deshalb mit der Windows-Stimme.
- **Tests:** Backend 3057 passed, 1 skipped (Ollama-Server aus); Electron 343; `settings.json` unverändert.
- **Nächster Schritt:** 7.2 Schritt 7b: BETA_TESTPLAN auf den heutigen Stand bringen und im Sandkasten probelaufen.


### 2026-11-09 — BETA_TESTPLAN neu und probegelaufen (7.2 Schritt 7b, Kriterium 12)

- **Plan:** Der alte Stand stammte aus dem September (Claude-Key im ersten Schritt, `qwen2.5:14b`, Win+B, Schlüssel per Notepad in `settings.json`). Neu sind 13 Fälle: Installation, Assistent mit Hardware und Betriebsmodell, falscher Schlüssel (Assistent und Models-Panel, kein Klartext in der Datei), Ollama-Ausfall, Absturz, Mikrofon, Gespräch, Builder, Dashboard, Einstellungen ohne Datei, Code-Wissen, Deinstallation, Portable. Tester schicken das Diagnose-Paket statt Logs.
- **Probelauf** in einer frischen Kopie (`fresh_copy.py`, echtes `install.bat`, eigener Vault), Oberfläche über CDP, Mikrofon und Sprache aus:
  - Installation 279 s ohne `[FEHLER]`; Assistent 5/5 Schritte; Begrüßung mit Übersicht.
  - Gespräch zweistufig mit Modellzeile; der Sofortsatz sagt „Ich bin Trinity“. Inhaltlich holprig (Kühlschrank: „verdampern“): das 7B, bekannte Grenze.
  - Builder 26 Blöcke und „Gespeichert gerade eben“. Dashboard nur auf `127.0.0.1:8090`, Schriften lokal.
  - Settings-Panel: Wohnort gespeichert, Wetter für Berlin richtig. Absturz: Neustart nach ~4 s, HUD wieder verbunden. Ollama-Ausfall: Meldung nach 24 s, Erholung nach 41 s ohne Neustart.
  - `uninstall.bat /dry` zeigt alles. Falscher Groq-Schlüssel: „Groq hat den API-Key abgelehnt — bitte im Models-Panel prüfen.“
- **Gefunden und behoben:**
  - Die Begrüßung nannte für den Builder „Win+B“. Windows belegt Win+B selbst, Electron wich still auf Alt+B aus. Jetzt ist Alt+B der Standard (Beispiel, `main.js`, Backend, Tooltip, README); ein eigener Eintrag gilt weiter.
  - Bei gestopptem Ollama kam auf „Hallo“ zusätzlich „Kein API Key hinterlegt. Bitte im Setup eingeben.“, obwohl Lokal gewählt und der Ausfall schon gemeldet war. Der Hinweis entfällt jetzt in beiden Fällen.
  - Der Setup-Schritt „Sprachausgabe“ verwies für den Browser auf `settings.json`; jetzt aufs Settings-Panel.
  - `connect_example.py` las seit der Schlüssel-Migration `@keystore` als Master-Token und konnte nicht koppeln; jetzt löst es den Verweis über den Schlüsselspeicher auf.
  - `uninstall.bat` sagt vor der Schlüsselfrage, dass die Einträge für alle Installationen gelten.
- **Gefunden, nicht gebaut (braucht dich):** Alle Installationen teilen sich `Trinity/…`. Die Testkopie hat beim ersten Speichern ihren neuen Connect-Token unter `Trinity/trinity_connect_master_token` abgelegt und damit deinen überschrieben. Folgen: keine spürbaren, Trinity Connect ist bei dir aus, gekoppelte Geräte haben eigene Tokens. Der Fix hieße, deine echten Einträge umzuziehen; deshalb nur als Vorschlag unter „Bekannte Grenzen“.
- **Lizenzen nachgetragen:** `qwen2.5:3b`, die Empfehlung des Setups ohne Grafikkarte, steht unter der Qwen Research License (nicht kommerziell).
- **Umgebung:** Ollama-Server hing (Tray-App ohne Server); `ollama serve` von Hand gestartet, läuft. Die PATH-Variable dieser Claude-Sitzung enthält kaputte Einträge (`C:"`), deshalb fand `install.bat` hier zuerst kein Python; dein System-PATH ist sauber.
- **Selbstentwicklung und Trainingslager an/aus** bleiben bewusst Datei-Sache (Freigabeprozess, Regel ⑦); in Kriterium 8 vermerkt.
- **Tests:** Backend 3060 passed; Electron 343; `settings.json` unverändert.
- **Nächster Schritt:** Kriterien 11 und 12 brauchen jetzt dich (Lizenz, Rechtsprüfung, fremdes Gerät, echte Nutzung). Bis dahin wartet Claude auf einen neuen Auftrag.


### 2026-11-09 — HUD „Titanium Copper“, Stufe 1+2: Farben, Schrift, Layout (dein PDF)

- **Auftrag:** HUD nach deinem PDF umbauen, das blau-schwarze Design ablösen. Deine Antworten: alles in Stufen, alle Fenster komplett, Fensterform bleibt. Stufe 1 und 2 laufen in einem Commit, weil Farben und Layout dieselben CSS-Regeln betreffen.
- **Designsystem** (PDF Seite 5) in `electron/renderer/index.html`:
  - Flächen `#10100F`/`#191816`/`#211F1B`/`#29251F`, Linien `#221F1B`/`#2B2723`/`#39332C`, Text `#ECE8E1`/`#A49D93`/`#8E887F`/`#716D66`, Kupfer `#C68D61`/`#D9A77D`.
  - Geist und Geist Mono lokal (OFL, ersetzen Space Grotesk, IBM Plex, Orbitron, Rajdhani; auch im Dashboard), 4-px-Raster, Radien 6/10/14, Motion-Tokens. Keine Glows, kein Cyan mehr.
  - Die Variablennamen für Aussehen-Erweiterungen (`--bg` … `--active`) bleiben.
- **Layout** (Seiten 1–3, 11):
  - Topbar 44 px: Marke, Stage/Build, Sprachzustand auf Deutsch (Bereit, Hört zu, Denkt nach, Spricht), Moduslabel (Ambient, Interaction, Builder · Canvas), Ollama-Modell, Vault, Backend, Uhr.
  - Linke Sidebar 184 px mit Gruppen System/Workspace, Kompakt-Schalter (56 px, gemerkt), Fußzeile mit Betriebsmodell. Aktiver Eintrag Ivory mit Kupferpunkt.
  - Rechte Sidebar 304 px „System“ bzw. „Kontext dieser Unterhaltung“: Relevant now, Unterhaltung, Activity, Memory, Models, Self-Development, Notifications. Nur echte Daten (`dashboard_data`, Meldungen, Aufgaben, `graph_state`); ohne Quelle bleibt ein Abschnitt weg, eine GPU-Anzeige gibt es deshalb nicht.
  - Chat: Eingabe 600 px als mitwachsendes Textfeld (Enter sendet, Shift+Enter neue Zeile), Kupfer-Senden, Mikrofon-Knopf (wie Win+J); Verlauf höchstens 72 % der Stage, Lesespalte 720 px; Esc klappt ein und lässt „Unterhaltung fortsetzen“ stehen, nach 90 s ohne Eingabe zurück in Ambient; Ctrl+Space fokussiert die Eingabe.
  - Builder: Punktraster, Bibliothek links, Inspector 304 px rechts. Setup-Assistent im selben Stil.
- **Neu:** `electron/renderer/hud-layout.js` (Darstellung), Test `electron/test/hud-layout.test.js` (Tokens, Maße, Hilfsfunktionen). Das Backend schickt das Betriebsmodell in `dashboard_data` und bei `hud_ready` sofort einen `graph_state` (vorher bis zu 60 s Wartezeit).
- **Live im Sandkasten (CDP):** Ambient, Panel, Chat mit Antwort, Esc und Fortsetzen, kompakte Sidebar, Builder; 0 Konsolenfehler; Geist lädt (400/500).
- **Noch nicht:** Das Sternensystem steht bis Stufe 3 weiter in der Stage. Display, Shell und Projektion folgen in Stufe 5. „Modell“ und „Lokal %“ unter „Unterhaltung“ brauchen „Modell unter Antworten“ (bei dir aus); sonst steht dort das Hauptmodell.
- **Tests:** Backend 3060 passed; Electron 371; `settings.json` unverändert.
- **Nächster Schritt:** Stufe 3, Linien-Core.


### 2026-11-09 — HUD Stufe 3: Linien-Core statt Sternensystem

- **`electron/renderer/core.js`** (PDF Seiten 6 und 10): Sattel-Ring als Hauptstrang, Echo, geneigter Innenring, feine Verbindungen, weiße und zwei kupferne Knoten, Zentrum, Achse, Bodenring, Sternenstaub. Beim Drehen (90 s je Umdrehung) wechselt die Form zwischen „S“, „8“ und „A“. Keine Glows; Tiefe über Linienstärke und Deckkraft.
- **Zustände an echten Signalen:** Ruhe 15 fps; Hört zu 30 fps (Bodenring Kupfer, Struktur rückt näher); Denkt nach 30 fps (drei Kupferimpulse, schnellere Drehung); Spricht 30 fps (atmet, Zentrum und Achse Kupfer); Dienst-Meldung „ok“ (Paket zum Zentrum), neuer Fakt (Welle), wartender Vorschlag der Selbstentwicklung (gestrichelter Knoten) je 24 fps. Ein Mikrofonpegel kommt heute nicht im HUD an; der Ring folgt ihm, sobald es ein Signal gibt.
- **Leerlauf:** Bild nur im Takt der Zielframerate, 8 fps ohne Fokus oder nach 5 min Ruhe, 0 bei verdecktem Fenster, Pixel Ratio 1–1,5; Reduced Motion: ein Standbild je Zustandswechsel. Im Chat gleitet der Core nach rechts oben (0,84, 36 %). Das Ladebild nutzt denselben Core statt des Orbs.
- **Entfernt:** `star-system.js` und sein CSS. Das Backend schickt `project_map` weiter (das Display nutzt es noch, Stufe 5 prüft das).
- **Live im Sandkasten:** Ambient in zwei Drehwinkeln, Denkt-nach-Zustand erwischt, Chat mit verschobenem Core; 0 Konsolenfehler. Doppelte Modelle in der rechten Sidebar zusammengefasst, Aufgaben heißen jetzt wie in der Aufgaben-Leiste.
- **Tests:** neu `electron/test/core.test.js` (Framerate-Tabelle, Geometrie, Zeichnen mit Attrappe). Backend 3060 passed; Electron 379; `settings.json` unverändert.
- **Nächster Schritt:** Stufe 4.


### 2026-11-09 — HUD Stufe 4: Fensterzustand, Breakpoints, Builder-Dock, Reduced Motion

- **Fensterzustand** (PDF Seite 12, neu `electron/window-state.js`): Größe, Position, Monitor und Maximierung kommen beim Start wieder (`userData/window-state.json`, atomar geschrieben). Fehlt der Monitor, öffnet das Fenster zentriert auf dem Hauptbildschirm, nie größer als dessen Arbeitsfläche; die Topbar muss greifbar sein. Mindestgröße 960 × 600.
- **Gefunden und behoben:** Jeder Wechsel Stage/Build setzte das Fenster hart auf 1440 × 900 zurück (`setSize`). Die Handler bleiben (Prüfung `builder.enabled`), ändern die Größe aber nicht mehr.
- **Breakpoints** (Fensterbreite in DIP): ab 1600 beide Sidebars voll; 1280–1599 links kompakt (56 px); darunter auch rechts kompakt (48 px) mit Umschalter, die rechte öffnet sich als Overlay (304 px) und schließt mit Esc. Der Kompakt-Schalter links gilt zusätzlich. Im schmalen Builder entfällt die Bibliothek.
- **Builder-Dock** (Seite 4, Zustand C): Im Builder dockt ein kleiner, statischer Core unten links (130 px, ein Bild je Zustandswechsel); der große Core pausiert dort.
- **Reduced Motion** (Windows „Animationseffekte“ aus): alle Übergänge 120 ms Überblendung, keine Dauer-Animation, Core als Standbild.
- **Core:** reagiert jetzt sofort mit einem Bild auf jeden Zustandswechsel statt erst im nächsten Takt.
- **Live im Sandkasten:** 1920/1440/1100 px mit den richtigen Klassen, Overlay auf und mit Esc zu, Builder mit Dock-Core; 0 Konsolenfehler.
- **Fokus:** geprüft, Trinity holt sich den Fokus nur auf Klick oder Tastenkürzel (PDF: „nie ungefragt“).
- **Tests:** neu `electron/test/window-state.test.js`, Erweiterungen in `hud-layout.test.js` und `core.test.js`. Backend 3060 passed; Electron 391; `settings.json` unverändert.
- **Nächster Schritt:** Stufe 5.


### 2026-11-09 — HUD Stufe 5: Display, Shell und Dashboard im neuen Design

- **Display (2. Monitor):** Tokens und Geist wie im HUD (Schriften lokal, `font-src 'self'`), der Linien-Core statt des Orbs, Ecken als Mono-Metadaten, Struktur-Liste und Warteschlange im Kartenstil, Projektionen mit Titan-Rahmen. Diagramme (Vega) mit Kupfer zuerst, warmes 3D-Licht, Kartenbeschriftung in Kupfer.
- **Shell:** Core in der Mitte mit Zustand auf Deutsch, Uhr in Geist, leise Benachrichtigungen mit Kupfer- bzw. Fehlerpunkt; die Waveform zählt nur noch unsichtbar den Zustand.
- **Dashboard (Web):** Titanium Copper, Kupfer nur für Senden und Sperr-Knopf, `theme-color` und Manifest `#10100F`. Live konnte ich es hier nicht abbilden (der Probe-Start endete mit Exit 127 ohne Ausgabe); geprüft per Test (Tokens, keine alten Farben/Schriften) und `test_dashboard_server`.
- **Entfernt:** `orb.js` (Display und Ladebild nutzen `core.js`).
- **Live:** Display und Shell unsichtbar in Electron geladen: Geist lädt, 0 Anfragen nach außen, 0 Konsolenfehler, Screenshots stimmen mit dem PDF-Stil überein.
- **Doku:** README und Testplan beschreiben das Ladebild und das Fenster nicht mehr als „leuchtende Kugel“.
- **Tests:** neue Prüfungen in `hud-layout.test.js` für alle drei Fenster. Backend 3060 passed; Electron 396; `settings.json` unverändert.
- **Offen beim Design:** eigene Fensterknöpfe (deine Antwort: Rahmen bleibt), GPU-Anzeige (keine Datenquelle), Moodboard/Inspector-Funktionen des PDF-Builders (Gruppieren, Verbinden, Vergleichen) — das PDF zeigt dort Funktionen, die Trinity noch nicht hat; ich habe nur das Aussehen übernommen.
- **Nächster Schritt:** keiner ohne dich.

### 2026-11-09 — Setup nach Anhang D: Willkommen, Verhalten, Aussehen, Schlüssel-Test (D.10 Schritt 1)

- **Reihenfolge (D.4):** Willkommen → Hardware/Betriebsmodell → Verhalten → Aussehen → Mikrofon → Sprachausgabe → Schlüssel. Der Gedächtnis-Ordner ist nicht mehr im Erststart (Trinity legt `C:	rinity-vault` selbst an), bleibt aber unter „Einrichtung öffnen…“.
- **Willkommen:** kurzer Datenschutz- und Lizenzhinweis, Knopf öffnet `DATENSCHUTZ.md`, Häkchen „Ich bin mindestens 18 Jahre alt.“ als Selbstauskunft gekennzeichnet (deine Entscheidung). Gespeichert: `setup.age_confirmed` und `setup.terms_version` (Stand des Hinweises, 2026-11-09).
- **Verhalten (D.5):** Anrede du/Sie, Ton locker/sachlich, Länge kurz/ausführlich, Humor an/aus, optional Vorname. Nur feste Werte, der Name streng geprüft (Buchstaben, Bindestrich, max. 40). Beim Backend-Start wird daraus die Verhaltens-Erweiterung `einrichtung-verhalten` (feste Sätze, Recht nur `prompt.profile`, kein Netz) und aktiviert; ein anderes aktives Verhalten wird dabei abgeschaltet. Der Name kommt einmal als Fakt ins Gedächtnis. Gleiche Auswahl beim nächsten Start: nichts passiert, auch keine Wieder-Aktivierung, falls du sie abgeschaltet hast.
- **Aussehen (D.6, Stufe 1):** Voreinstellungen Titanium Copper (Standard), Graphit Salbei, Mitternacht Indigo, Glut; eigene Akzentfarbe (nur `#RRGGBB`), Schriftgröße normal/groß (Zoom 1,125), Kontrast normal/hoch. Vorschau live im Setup; HUD, Display und Shell übernehmen Änderungen an `settings.json` ohne Neustart (der Main-Prozess beobachtet die Datei und schickt den Wert an alle Fenster). Auch im Panel änderbar (`appearance.*`).
- **Schlüssel (D.4 Schritt 6):** je Anbieter (Groq, Gemini, OpenRouter) „Testen“ und „Schlüssel holen“. Der Test fragt nur den Host des Anbieters, prüft Format vorher, unterscheidet gültig / abgelehnt / nicht prüfbar.
- **Live im Sandkasten:** kompletter Durchlauf mit Sie/sachlich/ausführlich/Humor aus/„Alex“ und Graphit Salbei + hoher Kontrast. Ergebnis: Werte gespeichert, Erweiterung angelegt und aktiv, Fakt „Der Nutzer heißt Alex.“ im Vault und rechts unter „Memory“, HUD in Salbei-Grün; falscher Groq-Schlüssel zeigt „Groq lehnt den Schlüssel ab. Bitte prüfe ihn.“; 0 Konsolenfehler.
- **Befund:** Nach „Fertig“ beendet sich das Backend für den Neustart (Exit 75); ohne `run_supervised.py` (nur im Sandkasten) muss man es von Hand starten. Mit `start-trinity.bat` passiert das automatisch.
- **Testplan:** Fall 2 auf sieben Schritte umgeschrieben (mit Name-Probe „Wie heiße ich?“), Fall 3 nutzt den Test-Knopf.
- **Tests:** neu `electron/test/anhang-d-setup.test.js` und `backend/tests/test_setup_profile.py`, Anpassungen in Setup-, Shell- und Display-Tests. Backend 3066 passed; Electron 411; Dateiscan 0 Funde; `settings.json` unverändert.
- **Nächster Schritt:** D.9.3 und „Ollama installieren“ im Setup.


### 2026-11-09 — Ollama: hängenden Server neu starten, Installation auf Knopfdruck (Anhang D.9.3, D.11)

- **Neustart (D.9.3):** Ist Ollama zweimal hintereinander nicht erreichbar (nach dem ersten Ausfall wird schon nach 15 s erneut geprüft), beendet Trinity einen hängenden `ollama serve`-Prozess und startet den Server ohne Fenster neu. Meldungen: „Ollama antwortet nicht — ich starte es neu. Einen Moment.“, danach „Ollama ist wieder erreichbar …“. Grenzen: nur ein lokales Ollama (localhost), höchstens drei Versuche je Sitzung, frühestens alle fünf Minuten; die Ollama-App und ein `ollama run` des Nutzers werden nie beendet. Abschaltbar mit `local_llm.auto_restart: false` (in `settings.example.json`).
- **Live geprüft:** echter Neustart auf diesem PC: alter Server beendet, neuer in 3,7 s erreichbar, alle Modelle da, der neue Server läuft weiter, wenn Trinity endet.
- **Installation (D.11):** Im Setup-Schritt Hardware erscheint „Ollama installieren (ca. 1,7 GB)“, wenn Ollama fehlt. Nach Bestätigung lädt das Backend den offiziellen Installer (`ollama.com/download/OllamaSetup.exe`, Umleitungen nur über ollama.com/GitHub), prüft die Authenticode-Signatur (gültig, Inhaber „CN=Ollama Inc.“) und startet ihn; sonst wird die Datei gelöscht. Fortschritt in Prozent; danach fragt das Setup alle 5 s nach, bis Ollama läuft, und bietet die Modelle an.
- **Live im Sandkasten** (Backend ohne sichtbares Ollama): Knopf sichtbar, „Abbrechen“ sendet nichts, nach „OK“ läuft der echte Download („Lade Installer … 1 %“); abgebrochen und Teildatei gelöscht. Die Signaturprüfung ist am echten `ollama.exe` (gültig, Ollama Inc.) und an einer unsignierten Datei (leer) geprüft. Nicht geprüft: ein kompletter Download mit Installation (Ollama ist hier schon installiert). Nach der Probe Hinweis und Knopf untereinander gesetzt (vorher brach der Text dreizeilig um), danach nicht noch einmal live angesehen.
- **Meldung ohne Ollama:** „Ollama ist nicht installiert — … „Einrichtung öffnen…“ → Schritt Hardware → „Ollama installieren“.“ (nennt die nächste Handlung, D.9.3).
- **Annahme:** Wer Ollama absichtlich beendet, während Trinity läuft, bekommt es nach etwa 75 s zurück. Trinity braucht Ollama; wer das nicht will, schaltet `auto_restart` ab.
- **Doku:** README „Erster Start“ auf die sieben Schritte aus D.10 Schritt 1 gebracht (war im letzten Commit vergessen) und die Ollama-Hilfe ergänzt; Testplan Fall 4 beschreibt den Neustart.
- **Tests:** neu `backend/tests/test_ollama_repair.py` (11), dazu Tests in `test_main.py`, `test_hardware.py`, `test_user_messages.py`, `anhang-d-setup.test.js`. Kein Test darf echte Ollama-Prozesse anfassen (Schutz in `conftest.py`). Backend 3081 passed; Electron 413; `settings.json` unverändert.
- **Nächster Schritt:** D.10 Schritt 2, Stimme lokal und Engine-Vergleich.


### 2026-11-09 — Stimme lokal im Setup, Engine-Vergleich (Anhang D.10 Schritt 2, D.7)

- **Setup, Schritt Sprachausgabe:** deutsche Windows-Stimme (nur die, die auf dem PC wirklich installiert sind), englische Stimme weiblich (`af_heart`) oder männlich (`am_michael`), Tempo langsam/normal/schnell, Tonhöhe tief/normal/hoch, Knöpfe „Probe sprechen“ und „Probe Englisch“. Die Probe gilt sofort (bis zum Neustart), gespeichert wird erst mit „Fertig“; gesprochen wird über `say_when_idle`, also nie in ein offenes Mikrofon. Tempo und Tonhöhe auch im Panel „Settings“, live.
- **Tonhöhe:** pyttsx3 kann sie nicht (spricht ohne SAPI-XML). Der Worker spricht bei gesetzter Stimme/Tempo/Tonhöhe direkt über SAPI mit XML; der Text wird dafür maskiert, nichts aus einer Antwort wird zum Steuerbefehl. Ohne Einstellungen bleibt der alte pyttsx3-Weg. Gemessen am Grundton: tief ~156 Hz, normal ~182 Hz, hoch ~218 Hz. kokoro (Englisch) bekommt nur das Tempo.
- **Mikrofon-Test (Schritt Mikrofon):** „Mikrofon testen“, dann einen Satz sprechen; Trinity zeigt „Verstanden: „…““ oder sagt, was zu prüfen ist. Der Voice Loop pausiert so lange (eine laufende Aufnahme bricht ab), damit Trinity den Testsatz nicht beantwortet. Das gewählte Gerät gilt nur für den Test.
- **Messung Wortfehler** (faster-whisper wie im Fähigkeiten-Lauf, 5 Sätze je Stimme): Windows-Stimme Hedda normal, tief, hoch, langsam, schnell, schnell+tief: jeweils WER 0,018 (ein Wort in 55). kokoro Englisch: weiblich (`af_heart`) WER 0,033 normal/schnell, 0 langsam; männlich (`am_michael`) 0,058 in allen Tempi. Der häufigste „Fehler“ in beiden Sprachen ist „8“ statt „acht“ beim Aufschreiben, kein Aussprachefehler.
- **Engine-Vergleich (D.7 Prüfauftrag), nur gemessen, nichts eingebaut:** Piper-Stimmen über sherpa-onnx in einem Wegwerf-venv, gleiche Sätze: thorsten (männlich, medium) WER 0,068 („sonnig und warm“ → „Sonic und warnen“), 0,46 s je Satz; kerstin (weiblich, low) WER 0,036, 0,1 s je Satz; Hedda zum Vergleich 0,018. Beim Wortfehler ist die Windows-Stimme also nicht schlechter; Piper klingt natürlicher, das ist aber Geschmack und nicht gemessen. Hörproben: `piper_wav/` und `voice_wer/` im Sitzungsordner (nicht im Repo). Lizenzen: Stimmen thorsten und kerstin CC0, sherpa-onnx Apache-2.0; die Aussprache (eSpeak NG) ist GPL-3.0, sherpa-onnx 2.x liefert sie deshalb nicht mehr mit, 1.x schon. Der Einbau wäre eine Stack-Änderung und braucht deine Entscheidung.
- **Auf diesem PC:** als deutsche Desktop-Stimme gibt es nur Hedda (weiblich). Katja und Stefan sind nur als „OneCore“-Stimmen installiert, die SAPI5 nicht sieht. Eine männliche deutsche Stimme gibt es lokal derzeit nur über Piper (thorsten) oder XTTS.
- **Live im Sandkasten:** Schritt Sprachausgabe zeigt „Microsoft Hedda (weiblich)“, Stufen vorbelegt, Auswahl klappt; Mikrofon-Schritt mit Test-Knopf; 0 Konsolenfehler. Probe und Mikrofon-Test habe ich live nicht ausgelöst (kein Ton, kein Mikrofon auf deinem PC), sie sind per Test abgedeckt.
- **Befund:** Die parallel laufende Backend-Suite und Messung wurden wegen knappem Arbeitsspeicher beendet; danach einzeln wiederholt.
- **Tests:** neu `backend/tests/test_tts_voice.py` (11), Erweiterungen in `anhang-d-setup.test.js`, `setup-wizard.test.js`, `test_main.py`. Backend 3092 passed; Electron 417; `settings.json` unverändert.
- **Nächster Schritt:** D.10 Schritt 3.

### 2026-11-09 — Piper wird deutsche Standardstimme (deine Entscheidung nach dem Vergleich)

- **Eingebaut:** Engine `piper` über sherpa-onnx 1.x (Apache-2.0, `<2` festgelegt: 2.x kann ohne eSpeak keine Piper-Stimmen sprechen). Stimmen Kerstin (weiblich, Standard) und Thorsten (männlich) aus den sherpa-onnx-Releases, je ca. 67 MB, gegen festen SHA-256 geprüft und nur in `.tts_models/piper/<stimme>/` entpackt (Pfade, die hinaus wollen, werden abgelehnt). Rückfall: Windows-Stimme, dann still.
- **Laden:** `install.bat` lädt Kerstin (`python -m backend.services.piper_voices`), Thorsten auf Knopfdruck im Setup („Stimme laden“, mit Fortschritt). Fehlt die Stimme, spricht Trinity mit der Windows-Stimme. Die Portable-Instanz kopiert `.tts_models` mit.
- **Setup:** „Natürliche Stimme (Piper, Standard)“ vorgewählt, Windows-Stimme und XTTS wählbar; Stimmenwahl Piper, Probe mit der gewählten Engine. Tempo wirkt auch bei Piper, Tonhöhe nur bei der Windows-Stimme. Panel: `tts.engine` kennt `piper`.
- **Standard für neue Installationen:** `tts.engine: "piper"` in `settings.example.json` und in `TTSService`. Deine echte `settings.json` habe ich nicht angefasst (dort steht weiter deine Engine); umstellen kannst du im Panel oder über „Einrichtung öffnen…“.
- **Geprüft:** kokoro und Piper laufen im selben Prozess (getrennte onnxruntime-Kopien, kein Konflikt), Kerstin ~0,1 s, Thorsten ~0,5 s je Satz auf dem Prozessor (Messung oben).
- **Lizenz:** THIRD_PARTY_NOTICES ergänzt (Stimmen CC0, sherpa-onnx Apache-2.0 mit fest eingebautem eSpeak NG GPL-3.0 — gehört zu den offenen Rechtsfragen, wie schon espeak-ng bei kokoro).
- **Braucht dich:** In `CLAUDE.md` steht unter Stack „Voice Out: … deutsche vorerst pyttsx3“. Das darf nur du ändern, Vorschlag: „Voice Out: Piper (sherpa-onnx 1.x, Stimme Kerstin) für Deutsch, kokoro-onnx (`af_heart`) für Englisch, Windows-Stimme (pyttsx3/SAPI) als Rückfall.“
- **Tests:** 4 neue in `test_tts_voice.py` (Standard und Rückfall, Stimmwahl und Tempo, fehlende Stimme, Download mit Hash und Pfadschutz), Electron-Tests angepasst. `test_live_fixes.py`: „Ich spreche mit Piper.“ gilt jetzt als wahr (die Wahrheitsliste liest die Standard-Einstellungen), als fremde Engine prüft der Test ElevenLabs; die Wahrheitsliste selbst (Linie S) ist unverändert. Backend 3097 passed; Electron 419; `settings.json` unverändert.
- **Nächster Schritt:** D.10 Schritt 3 (Sekretär-Vordertür, Hierarchie-Panel, Weichen-Messung mit von mir entworfenem offenem und verdecktem Teil, Zeitbudget).


### 2026-11-09 — Weiche der Sekretär-Vordertür und Weichen-Messung (Anhang D.10 Schritt 3a)

- **Weiche** (`backend/services/front_door.py`): ordnet jede Eingabe einer Klasse zu — eingebaut, lokal, wissen, denken, code, groß. Feste Regeln zuerst (Befehle, Anhänge, Gedächtnis/Trinity/Anschluss, Code- und Rechenwörter, Persönliches, Gespräch), das lokale Modell (Jev) nur bei Unsicherheit, unter 0,6 Sicherheit oder bei Fehlern bleibt es lokal. Persönliches ändert die Klasse nicht, wird aber als `private` markiert („Ich habe einen KeyError“ ist Code, darf aber nicht ungeprüft hinaus). Kleine Anhänge bleiben lokal, ab 12.000 Zeichen „groß“. Sie ist noch nicht an die Antworten angeschlossen (3c).
- **Messung** (`tools/beta_scenarios/linie_s/weiche.py`, geschützt wie der übrige Benchmark): offener Satz `weiche_offen.json` (58 Anfragen), verdeckter Satz `weiche_verdeckt.json` im Privatordner (40, Ausgabe nur als Zahlen). Ergebnis mit qwen2.5:7b: **offen 57/58 (98 %), verdeckt 39/40 (97,5 %) — bestanden** (Schwelle 90 % in beiden Teilen). 41 bzw. 24 Anfragen entscheiden Regeln, 17 bzw. 14 das Modell, Entscheidungszeit des Modells höchstens 0,17 s. Nur Regeln ohne Modell: 72 % (Wissensfragen fallen dann auf lokal zurück). Ergebnis in `linie_s/results/weiche-2026-11-09.json`.
- **Ehrlich zur Aussagekraft:** Ich habe Regeln und beide Sätze geschrieben (deine Entscheidung), der verdeckte Teil ist also nicht wirklich verdeckt. Nach dem ersten Lauf habe ich zwei Soll-Werte korrigiert (Timer und Erinnerungen sind keine eingebauten Befehle, dort antwortet das lokale Modell) und die Anhang-Regel ergänzt, die einen Fehler im offenen und einen im verdeckten Teil behob. Basis vor diesen Änderungen: 97 % / 95 %.
- **Befund und Fix:** „Was ist der Unterschied zwischen Wetter und Klima?“ lief in den Wetterbericht. Wissensfragen über Wetter (Unterschied, Definition, wie entsteht) sind jetzt Gespräch, „Wie wird das Wetter morgen?“ bleibt Wetter.
- **Tests:** neu `backend/tests/test_front_door.py` (11). Backend 3108 passed; Electron 419; `settings.json` unverändert.
- **Nächster Schritt:** 3b Hierarchie (je Klasse eine Kette im Models-Panel).


### 2026-11-09 — Hierarchie der Vordertür im Models-Panel (Anhang D.10 Schritt 3b)

- **Ketten:** Je Klasse der Weiche (Gespräch und Persönliches, Wissensfragen, Rechnen und Logik, Code im Gespräch, lange Dokumente) eine geordnete Liste von Zielen in `front_door.chains`. Im Panel „Models“ neuer Abschnitt „Hierarchie (Sekretär)“: Ziele hinzufügen, mit ↑/↓ umsortieren, entfernen, speichern.
- **Freigabe:** Wählbar ist nur, was Key, Betriebsmodell und Datenschleuse erlauben; gesperrte Ziele stehen ausgegraut mit Grund in der Auswahl. „Gespräch und Persönliches“ kann nur lokale Modelle enthalten. Das Backend prüft beim Speichern noch einmal: keine leere Kette, keine doppelten, keine gesperrten Ziele.
- **Voreinstellung** (ohne eigene Kette, D.2 „im Setup nur eine Voreinstellung nach Hardware und Keys“): Wissensfragen zuerst Groq, wenn erlaubt, dann das lokale Hauptmodell; alle anderen Klassen nur lokal.
- **Noch nicht aktiv:** Die Antworten nutzen die Ketten erst ab 3c.
- **Aufgeräumt:** Die Liste der wählbaren Ziele (`_target_options`) teilen sich jetzt „Modell je Aufgabe“ und die Hierarchie.
- **Nicht live geprüft:** das Panel im laufenden Fenster (nur Tests der Nachrichten und des Aufbaus).
- **Tests:** 2 neue in `test_main_routing.py` (Voreinstellung und Sperren, Speichern nur erlaubter Ziele), 2 in `anhang-d-setup.test.js`. Backend 3110 passed; Electron 421; `settings.json` unverändert.
- **Nächster Schritt:** 3c — Vordertür an die Antworten anschließen: Klasse aus der Weiche, Ziel aus der Kette, Rückfall auf das nächste freigegebene Ziel, Persönliches (`private`) bleibt lokal, Stilvorgabe geht mit; ersetzt den Groq-Direktweg.


### 2026-11-09 — Vordertür an den Antworten, Groq-Direktweg abgelöst (Anhang D.10 Schritt 3c)

- **Ablauf je Anfrage:** Die bisherigen Datenschutz-Regeln laufen zuerst unverändert (`fast_local_reason`, Jev-Prüfung „könnte ein Fremder das beantworten?“). Dann bestimmt die Weiche die Klasse; nur Wissen, Denken und Code dürfen hinaus, Persönliches (`private`) nie. Die Ziele kommen aus der Hierarchie, der Reihe nach bis zum ersten lokalen Modell; schlägt ein Ziel fehl, kommt das nächste, zuletzt antwortet Trinity lokal.
- **Stilvorgabe:** geht „im Auftrag“ mit (vor der Frage), nur die festen Sätze aus dem Setup (Anrede, Ton, Länge, Humor), nie der Name und nie andere Verhaltens-Erweiterungen. Ein eigener System-Prompt würde von der Datenschleuse ohnehin durch den neutralen ersetzt. Damit gilt das Verhaltensprofil jetzt auch für Cloud-Antworten (behebt die Grenze „Profil nur lokal“).
- **Verhalten mit der Voreinstellung:** wie bisher gehen Wissensfragen zuerst zu Groq, wenn Key, Betriebsmodell und Schleuse es erlauben; Rechnen/Logik und Code bleiben lokal, bis du ihre Kette änderst. Neu: im Betriebsmodell „Lokal“ geht auch keine Wissensfrage mehr hinaus. Erlaubnis wie vorher: nur mit deinem Opt-in (`specialists.enabled` und `specialists.roles.fast.enabled`) und laufender Datenschleuse — die Kette bestimmt nur die Reihenfolge. **Befund der automatischen Sicherheitsprüfung nach dem Commit:** meine erste Fassung hatte genau diese Opt-in- und Schleusen-Prüfung nicht mehr (dann wären Wissensfragen auch ohne Opt-in oder bei abgeschalteter Schleuse hinausgegangen); behoben im Folge-Commit, mit Test.
- **Abschaltbar:** `front_door.enabled: false` stellt den alten Groq-Direktweg wieder her (Regel 9). Die drei alten Tests prüfen jetzt genau diesen Weg.
- **Nicht live geprüft:** eine echte Anfrage an Groq über die neue Kette (nur Tests mit nachgebildetem Anbieter).
- **Tests:** 3 neue in `test_front_door.py` (Kette mit Stil, lokale Kette, Rückfall und lokale Klassen). Backend 3113 passed; Electron 421; `settings.json` unverändert.
- **Nächster Schritt:** 3d — Zeitbudget messen (D.3).


### 2026-11-09 — Zeitbudget gemessen (Anhang D.10 Schritt 3d, D.3)

- **Werkzeug:** `tools/beta_scenarios/linie_s/zeitbudget.py` — echtes Backend im Sandkasten wie S2, 9 Fragen über alle Klassen der Vordertür, je Frage Rückmeldung (Zustand „denkt“), erstes Wort und fertig, dazu die tatsächliche Quelle aus dem Interaktions-Log. Eine Aufwärmfrage zählt nicht.
- **Ergebnis (qwen2.5:7b, warm):** Rückmeldung 9/9 unter 1 s (0,00–0,02 s). Erstes Wort lokal: Median 0,41 s, 8/9 unter 3 s; die eine Ausnahme (3,2 s) war die erste Frage, die die Weiche über das Modell entschied. Die Weiche selbst kostet bei Regeln nichts, beim Modell bis 0,17 s (3a). Ergebnis in `linie_s/results/zeitbudget-2026-11-09.json`.
- **Nicht gemessen:** der Spezialistenweg (< 6 s). In diesem Windows-Konto liegen die Schlüssel für Groq und Gemini nicht in der Anmeldeinformationsverwaltung (das Backend meldet „Slot bleibt leer“), deshalb antwortete auch bei Wissensfragen das lokale Modell. Messen kannst du das mit demselben Befehl in deinem Konto: `venv\Scripts\python.exe -m tools.beta_scenarios.linie_s.zeitbudget --box <ordner>`.
- **D.10 Schritt 3 ist damit umgesetzt** (3a Weiche + Messung bestanden, 3b Hierarchie, 3c Vordertür an den Antworten mit Opt-in, 3d Zeitbudget lokal bestätigt). Offen: Spezialisten-Zeit in deinem Konto, Live-Probe einer echten Groq-Antwort über die Kette.
- **Nächster Schritt:** D.10 Schritt 4 — Kurztour (Ablauf nach deinem Okay: Vorstellung, du sprichst, echte kleine Aufgabe, Unterbrechen, „Entdecken“; etwa 100 s, Untertitel, „Überspringen“) und „Entdecken“-Kacheln.


### 2026-11-09 — Kurztour nach dem Setup (Anhang D.10 Schritt 4a, D.8)

- **Ablauf** (deine Freigabe): Vorstellung mit Blick auf den Core → du sprichst oder tippst selbst etwas → echte Aufgabe „Öffne den Rechner“ (läuft nur auf dem PC) → Hinweis aufs Unterbrechen → Hinweis auf „Entdecken“. Gesprochene Zeit etwa 75 s, dazu deine beiden Züge; die Mitmach-Schritte warten auf dich (höchstens etwa 40 s).
- **Texte fest als Daten** (`backend/services/tour.py`), du- und Sie-Fassung nach der Anrede aus dem Setup; ohne Mikrofon heißt es „Tipp unten etwas ein … Sprechen geht, sobald ein Mikrofon angeschlossen ist“. Das Modell antwortet nur auf deine Züge, wie sonst auch.
- **HUD:** Leiste über dem Eingabefeld mit „x/5“, Untertitel und „Überspringen“ (immer sichtbar); die gemeinte Stelle (Core, Eingabefeld, Mikrofon) bekommt einen Kupferrahmen. Gesprochen wird über `say_when_idle`, also nie in ein offenes Mikrofon.
- **Wann:** einmal, direkt nach der ersten Begrüßung; danach `tour.completed`. Abschaltbar mit `tour.enabled: false` (Regel 9). Erneut starten lässt sie sich per Nachricht `tour_start` (die Kachel dafür kommt mit „Entdecken“ in 4b).
- **Nicht live geprüft:** der Durchlauf im Fenster (er spricht hörbar, im Sandkasten wollte ich auf deinem PC nichts abspielen); Ablauf, Warten, Überspringen und Anzeige sind per Test abgedeckt. Testplan Fall 2 beschreibt die Probe.
- **Tests:** neu `backend/tests/test_tour.py` (4) und `electron/test/tour.test.js` (2). In Backend-Tests startet die Tour nie im Hintergrund (Schutz in `conftest.py`, sie würde sonst nach dem Test `settings.json` schreiben). Backend 3118 passed; Electron 423; `settings.json` unverändert.
- **Nächster Schritt:** 4b — „Entdecken“-Kacheln im HUD (Kurztour wiederholen, Hintergrund-Aufgaben, Builder, Display, Add-ons, Recherche, Datenschleuse, Selbstentwicklung als Teaser), jede mit kurzer geführter Demo nur auf Wunsch und „geht, sobald du …“, wenn etwas fehlt.


### 2026-11-09 — „Entdecken“ im HUD (Anhang D.10 Schritt 4b, D.8)

- **Kacheln** (`backend/services/discover.py`, Panel `panel-discover.js`, neuer Knopf „Entdecken“ links): Kurztour (wiederholen), Hintergrund-Aufgaben, Builder, Zweiter Bildschirm, Add-ons, Recherche, Datenschleuse, Selbstentwicklung (nur Teaser). Texte fest, du/Sie wie im Setup.
- **Nur auf Wunsch:** eine Demo startet erst mit „Zeig's mir“ (Regel ④) und nutzt die Untertitel-Leiste der Kurztour; die gemeinte Stelle wird umrandet (Eingabefeld, Activity rechts, Build oben, Add-ons, Models). Mitmach-Schritte warten auf deinen Satz („Lerne in fünf Minuten etwas über Bienen“, „Zeig eine Karte von Wien auf dem Display“, „Recherchiere im Web nach …“).
- **Nur, was hier geht:** ohne eingeschaltetes Display bzw. ohne Web-Recherche steht „Geht, sobald …“ statt eines Knopfes.
- **Datenschleuse als Station:** der Text kommt aus den echten Einstellungen — bei „Lokal“, ohne Opt-in oder mit abgeschalteter Schleuse „Gerade geht nichts nach draußen“, sonst was hinausdarf (Wissen, Rechnen, Code ohne Persönliches, nur zu freigegebenen Anbietern; Namen werden Platzhalter).
- **Nicht live geprüft:** Durchlauf im Fenster (spricht hörbar); Aufbau, Nachrichten und Texte per Test.
- **Tests:** 4 neue in `test_tour.py`, 2 in `tour.test.js`, `panels.test.js` kennt das neue Panel. Backend 3122 passed; Electron 426; `settings.json` unverändert.
- **D.10 Schritt 4 damit umgesetzt.** Offen aus D.10: Schritt 5 Layout (Aussehen Stufe 2: neuer Inhaltstyp „Layout“, HUD-Umbau auf konfigurierbare Anordnung), Schritt 6 erst nach 1.0. Außerdem D.9 (Konsumenten-Rundgang).
- **Nächster Schritt:** D.9.1 Rundgang einer frischen Installation im Sandkasten (deine Wahl), danach D.10 Schritt 5 Layout an festen Stellen.


### 2026-11-09 — Rundgang einer frischen Installation (Anhang D.9.1)

Zwei frische Sandkästen mit `settings.example.json` (wie eine Neuinstallation), Backend mit Neustart-Schleife wie `run_supervised.py`, Windows-Aktionen nur aufgezeichnet, Sprache im Sandkasten stumm (das Werkzeug schaltet sie ab; Piper habe ich getrennt hörbar geprüft: 6,3 s für den Probesatz). Jeder Bildschirm per Bildschirmfoto und Text geprüft; 0 Konsolenfehler.

**P1 — gefunden und behoben (live nachgeprüft):**
1. **Begrüßung und Kurztour gingen nach der Einrichtung verloren.** Nach „Fertig“ verbindet sich das HUD sofort, noch mit dem alten Backend, das gerade neu startet; das schickte Begrüßung und Tour, speicherte „erledigt“ und endete. Jetzt begrüßt ein Prozess mit anstehendem Neustart nicht. Gegenprobe: Begrüßung nach 4 s, Tour 5/5 Schritte mit den richtigen Hervorhebungen, Mitmach-Schritte reagieren auf getippte Sätze.
2. **Neuinstallationen antworteten doppelt und teils falsch.** Die Beispiel-Einstellungen hatten die zweistufige Antwort an (gegen D.11); auf „Wie spät ist es?“ kam zuerst „Es istzeit 14:56.“ (ohne Kontext erfunden), dann „Es ist 22:07 Uhr.“. Standard jetzt aus (Beispiel, Code, Panel); deine echte Einstellung war schon aus.
3. **Tour-Leiste kaum lesbar und über dem Chat.** Sie hing außerhalb des Bereichs mit den Farben; jetzt im HUD-Bereich, oben über der Bühne. Der Text „Überspringen … unten rechts“ stimmte danach nicht mehr und heißt jetzt „Mit „Überspringen“ beendest du die Tour jederzeit.“

**P2 — offen, Vorschlag zur Behebung:**
4. Fachwörter im Setup: „Betriebsmodell“, „Cloud-Anbieter“, „Datenschleuse“, Modellnamen mit „Hauptmodell / Rückfallmodell und zweite Meinung“, „XTTS“, „Piper“, „Shell“, „Code der Selbstentwicklung, nur Gratis-Modelle“, Panel „Connections“ (englisch), Dateiname `THIRD_PARTY_NOTICES.md`.
5. HUD-Kopfzeile „OLLAMA qwen2.5:7b · VAULT verbunden · BACKEND VERBUNDEN · MIKROFON KALIBRIEREN“ und rechts „Vault verbunden“ mit langem Pfad: technisch.
6. Begrüßung: „DASHBOARD deaktiviert“, „VISION LLaVA nicht installiert“ — Fachwort und keine nächste Handlung (D.9.3 verlangt sie).
7. In der ersten Minute steht oben ein Fortschrittsbalken „Codebase-Index“ — für Nutzer unverständlich.
8. „Recherche“ ist in Neuinstallationen aus; die Kachel sagt „Geht, sobald … in den Einstellungen eingeschaltet“, aber nicht wo (Settings → Web-Recherche).

**P3:**
9. Feste Meldungen (z. B. Mikrofon-Test „Sprich etwas lauter“) duzen auch bei „Sie“.
10. Wartezeiten: Setup-Schritte sofort, Hardware-Erkennung ~2 s, Mikrofon-Test 10 s bei Stille, Tour stumm 40 s (hörbar etwa 75 s plus deine Züge). Tote Enden und Fehlermeldungen: keine aufgetreten.

- **Tests:** Regressionstest für Punkt 1 in `test_tour.py`; Punkt 2 und 3 durch angepasste Standardwerte und Tour-Tests. Backend 3123 passed; Electron 426; `settings.json` unverändert.
- **Nachtrag P2 6–8 (behoben):** Begrüßung nennt jetzt Grund und nächsten Schritt („Dashboard — aus, nur nötig für den Zugriff vom Handy“, „Vision — aus, einschalten im Panel Settings unter „Bild-Analyse““ bzw. „braucht noch das Bildmodell „llava:13b“ — laden mit „ollama pull llava:13b““; laden über die Oberfläche gibt es dafür noch nicht). Der Balken der ersten Minute heißt „Eigenen Aufbau einlesen“. Die Recherche-Kachel sagt, wo man einschaltet (Panel Settings → „Web-Recherche“).
- **Nächster Schritt:** P2 4–5 (Fachwörter in Setup und Kopfzeile — braucht Formulierungsentscheidungen von dir, z. B. ob „Betriebsmodell“ zu „Wo Trinity rechnet“ wird), danach D.10 Schritt 5 Layout an festen Stellen. D.9.2 (eine Person ohne Technikhintergrund, 20 Minuten) bleibt bei dir.


### 2026-11-09 — CLAUDE.md: Stimme (auf deine Anweisung)

- Zeile „Voice Out“ unter Stack lautet jetzt: „Piper (sherpa-onnx 1.x, Kerstin) für Deutsch, kokoro für Englisch, Windows-Stimme als Rückfall.“ Sonst nichts an CLAUDE.md geändert.
- **Offen bei dir:** Abschnitt „TTS — Stimmen“ in CLAUDE.md sagt noch „Deutsche Antworten: `tts.engine` — Standard pyttsx3“. Vorschlag: „Standard `piper` (Stimme `tts.piper.voice`, Kerstin; Thorsten wählbar), Rückfall pyttsx3 (Windows-Stimme).“
- **Nächster Schritt:** D.10 Schritt 5 Layout an festen Stellen.


### 2026-11-09 — Layout an festen Stellen (Anhang D.10 Schritt 5, D.6 Stufe 2)

- **Neuer Erweiterungstyp „layout“** (`layout.json`, Recht `ui.layout`, je nur eins aktiv): rechte Spalte an/aus, Breite schmal/normal/breit, Abschnitte Relevant now / Activity / Memory / Models ausblenden, Dichte normal/kompakt, Schrift Geist/Windows-Schrift. Nur diese Schlüssel und Werte; alles andere lehnt die Prüfung ab (kein CSS, keine Pixel, keine freie Anordnung — deine Entscheidung).
- **Bedienung:** Panel Settings, acht neue Einträge unter `layout.*`, live. Die Wahl wird wie das Verhalten aus der Einrichtung zur Erweiterung „Layout aus den Einstellungen“ (`einstellung-layout`), sichtbar und abschaltbar unter Add-ons. Fremde Layout-Erweiterungen brauchen wie jede andere die Freigabe des genauen Stands.
- **HUD:** `renderer/layout.js` setzt nur feste Klassen am Hauptbereich; ein kleines Fenster (Breakpoint) überstimmt die gewählte Breite weiter.
- **Live im Sandkasten:** Breite 304 → 380 px, Activity weg, kompakt, rechte Spalte aus (0 px) und wieder an, jeweils sofort; 0 Konsolenfehler.
- **Tests:** neu `backend/tests/test_layout.py` (3) und `electron/test/layout.test.js` (3). Backend 3126 passed; Electron 429; `settings.json` unverändert.
- **D.10 ist damit bis Schritt 5 umgesetzt;** Schritt 6 (Cloud-Stimme, eigene Stimme) erst nach 1.0. Offen bei dir: Fachwörter (Vorschläge unten), D.9.2, die TTS-Zeile in CLAUDE.md.
- **Fachwörter — Vorschläge für später (deine Entscheidung):** Betriebsmodell → „Wo Trinity denkt“ (Nur auf diesem PC / PC und Cloud / Vor allem Cloud); Datenschleuse → „Datenschutz-Filter“; Cloud-Anbieter → „Online-Dienste“; Vault / Gedächtnis-Ordner → „Notizbuch“; Hauptmodell / Rückfallmodell → „Sprachmodell“ / „Ersatzmodell“ (Namen wie qwen2.5:7b nur klein darunter); Ollama → „Modell-Dienst“; Backend → „Trinity-Dienst“; Piper / XTTS / kokoro → „Natürliche Stimme“ / „Sehr natürliche Stimme (langsam)“ / „Englische Stimme“; Shell → „Bildschirm-Overlay“; Display → „Zweiter Bildschirm“; Connections → „Verbindungen“; Add-ons → „Erweiterungen“; Builder → „Bauplan“; Schlüssel/Key → „Zugangsschlüssel“; „Code der Selbstentwicklung“ → „wenn Trinity sich selbst verbessert“; Kopfzeile „OLLAMA · VAULT · BACKEND verbunden“ → ein Punkt „Alles bereit“ mit Details beim Draufzeigen; THIRD_PARTY_NOTICES.md → „Lizenzen der mitgelieferten Teile“ (Knopf statt Dateiname).
- **Nächster Schritt:** keiner offen aus D.10 bis 1.0; als Nächstes die Fachwörter, sobald du entschieden hast.


### 2026-11-10 — Zieldatei: deine Ergänzungen 5.5, 11.4, 11.5 committet (auf deine Anweisung)

- **Committet** genau dein Stand (5.5 Fremdprogramme über Schnittstellen, 11.4 Spielwelt/Geräte-Display, 11.5 Geräte- und Aufgabenverwaltung), dazu nur in 4.2 der Ist-Vermerk „Piper (Kerstin) für Deutsch, Windows-Stimme Rückfall“.
- **Abgleich (12.1):** 11.4 erlaubt, Reste des entfallenen Bildschirm-Begleiters zu löschen. Gesucht in Repo, Git-Verlauf, Vault und Claude-Memory: keine Reste (die TrinityOS Shell ist ein anderes Fenster und bleibt). 11.5 Nr. 6 „Builder bleibt frei“ stimmt mit dem Ist überein (der Builder zeigt keine Geräte). 5.5 ist eine Regel für künftige Anbindungen, es gibt noch keinen Auftrag für ein konkretes Programm.
- **Tests:** Backend 3125 passed, 1 skipped (Ollama-Server lief nicht); `scan_files.py` 0 Funde; `settings.json` unverändert.
- **Nächster Schritt:** D.2 „ohne lokales Modell“ — Zustimmung für Cloud als erste Stufe im Setup.


### 2026-11-10 — Cloud als erste Stufe nur mit Zustimmung (Anhang D.2, Kriterium 6)

- **Lücke:** D.2 verlangt für „ohne lokales Modell“, dass Cloud als erste Stufe nur nach ausdrücklicher Zustimmung im Setup gilt („Alles, was du schreibst, geht an Anbieter X“). Bisher reichte der Radioknopf „Cloudbasiert“, und im Models-Panel ging „Cloud zuerst“ ganz ohne Rückfrage.
- **Setup, Schritt Hardware:** Mit „Cloudbasiert“ erscheint ein Haken „Ich bin einverstanden: Alles, was ich schreibe, geht an Groq. Gedächtnis-Inhalte bleiben auf diesem PC, bekannte Namen werden durch Platzhalter ersetzt.“ Die Anbieter-Namen kommen aus derselben Einstellung, nach der die Datenschleuse Gespräche hinauslässt (`data_gate.conversation_providers`, Voreinstellung Groq; mit `allow_conversation` bzw. `conversation_memory` ändert sich der Text). Ohne Haken geht es nicht weiter; das Fenster scrollt zur Zustimmung und zur Meldung. Gespeichert wird `setup.cloud_consent` mit dem genauen Text und dem Datum; Lokal oder Gemischt löschen ihn.
- **Models-Panel:** „Cloud zuerst“ übernehmen fragt mit demselben Text nach (`provider-settings.js` lehnt `cloud_first` ohne `cloud_consent` ab und liefert den Text mit). Andere Modi löschen die Zustimmung.
- **Empfehlung:** Ohne Grafikkarte und mit weniger als 8 GB Arbeitsspeicher empfiehlt das Setup jetzt Gemischt statt Cloudbasiert (D.2 „empfiehlt dann Gemischt, wählt es aber nie vor“). Vorgewählt bleibt Lokal.
- **Befund, nicht geändert (Routing-Kern):** Im Betriebsmodell Gemischt geht eine persönliche Frage an Groq, wenn das lokale Modell ausfällt. Gedächtnis-Inhalte bleiben dabei auf dem PC, und bekannte Namen werden zu Platzhaltern. So steht es auch in CLAUDE.md („lokaler Fehler → … danach Cloud nur wenn eingerichtet und von der Datenschleuse erlaubt“). Der Text bei Gemischt sagt das jetzt ehrlich: „Persönliches bleibt lokal, solange das lokale Modell antwortet“. Ob Persönliches bei einem Ausfall lieber unbeantwortet bleiben soll, entscheidest du.
- **Grenze:** Das Backend erzwingt die Zustimmung nicht selbst. Wer `routing_mode` von Hand in `settings.json` auf `cloud_first` setzt, entscheidet damit selbst. Die beiden Oberflächen, die den Wert schreiben, fragen jetzt.
- **Live im Sandkasten** (frische Installation aus `settings.example.json`): Bei Lokal ist der Haken unsichtbar. Bei Cloudbasiert ist er sichtbar, mit dem Text oben. „Weiter“ ohne Haken bleibt im Schritt und zeigt die Meldung. Mit Haken geht es zum Schritt Verhalten, und Gemischt blendet den Haken wieder aus. 0 Konsolenfehler. Nicht live geprüft: die Rückfrage im Models-Panel (nativer Dialog, per Test abgedeckt).
- **Tests:** neu in `setup-wizard.test.js` (2), `provider-settings.test.js` (1), angepasst `panels.test.js`, `test_hardware.py`. Electron 432. Backend 3124 passed, dazu ein Fehlschlag in `test_the_real_startup_path_announces_problems`: Er kam davon, dass ich `main.py` für den nächsten Schritt während des Laufs geändert habe. Einzeln und auf dem Commit-Stand ist der Test grün (215 passed in den betroffenen Dateien). `settings.json` unverändert.
- **Nächster Schritt:** feste Meldungen in der Sie-Form, wenn im Setup „Sie“ gewählt ist (D.9.1 P3 Punkt 9).


### 2026-11-10 — „Sie“ aus dem Setup wirkt jetzt (Anhang D.5, Rundgang D.9.1 P3 Punkt 9)

- **Befund (P1, beim Abarbeiten von P3 gefunden):** Wer im Setup „Sie“ wählte, wurde trotzdem geduzt. Ans Ende jedes lokalen Prompts hängt `STYLE_REMINDER` den Satz „Sprich deinen Nutzer immer mit „du“ an, nie mit „Sie““. Er überstimmte das Profil „Sie“ aus der Verhaltens-Erweiterung. Dazu sagt die `identity.md`-Vorlage „nie „Sie““.
- **Fix:** Bei „Sie“ aus dem Setup (Erweiterung `einrichtung-verhalten` aktiv) kommt `STYLE_REMINDER_SIE`: „Sprich deinen Nutzer mit „Sie“ an, nie mit „du“ — so hat er es in der Einrichtung gewählt, das gilt vor jeder anderen Angabe zur Anrede …“. Sonst bleibt alles wie bisher.
- **Gemessen mit qwen2.5:7b** (5 Fragen, Profil „Sie“, `identity.md`-Vorlage): mit dem alten Satz 0/5 gesiezt und 4/5 geduzt, mit dem neuen 4/5 gesiezt und 0/5 geduzt. Die fünfte Antwort hatte keine Anrede.
- **Feste Meldungen:** `user_messages.to_sie()` ersetzt bekannte du-Sätze wortgenau, nach demselben Muster wie `to_english` (z. B. „Bitte prüfe deine Audio-Einstellungen“ → „Bitte prüfen Sie Ihre …“, Begrüßung, App schließen, Selbstentwicklung, Nachrichten, Fehlermeldungen ohne Antwort, Code/Bild/Display aus dem Orchestrator). Angewandt wird es zentral in `broadcast()` (Trinity-Nachrichten und Hinweise, nie der Text des Nutzers) und vor dem Sprechen. Unbekannte Sätze bleiben, wie sie sind.
- **Grenzen:** Andere Agenten (Ziele, Lernen, Recherche …) haben eigene feste Sätze, die noch duzen. Die Tabelle wird ergänzt, wenn sie auffallen (`shortcut:`-Kommentar in `user_messages.py`). Das Setup selbst duzt weiter, denn die Anrede wird dort erst gewählt. Eine fremde Verhaltens-Erweiterung mit „Sie“ bekommt weiter den du-Satz, denn nur die Setup-Wahl ist strukturiert lesbar.
- **Braucht dich:** Die `identity.md`-Vorlage (`config/vault_template/identity.md`, Zeile 11) und dein Vault sagen „Ich spreche dich direkt mit „du“ an — nie „Sie““. `identity.md` gehört zum Sicherheitskern, deshalb habe ich sie nicht geändert. Vorschlag für die Vorlage: „Ich spreche dich so an, wie du es in der Einrichtung gewählt hast (Standard: du).“
- **Tests:** neu `test_sie_from_the_setup_is_not_overruled_by_the_closing_du_sentence` (Prompt endet mit der Sie-Fassung, `broadcast` siezt Hinweise und Chat, nie den Nutzer) und `test_fixed_messages_have_a_sie_form_without_du_left` (alle bekannten du-Texte ohne Rest-du). Backend 3128 passed; Electron 432; `settings.json` unverändert.
- **Nächster Schritt:** Entwicklermodus (Zieldatei 6.4), bleibt auf deine Anweisung uncommittet.


### 2026-11-10 — Hinweis, wenn nach einem lokalen Ausfall die Cloud antwortet; Anrede in identity.md (deine Entscheidungen)

- **Deine Entscheidungen:** Die Schutzliste (E3) wird noch nicht erweitert. `identity.md` wird geändert. Im Betriebsmodell Gemischt antwortet nach einem Ausfall des lokalen Modells weiter die Cloud, aber mit Hinweis.
- **Hinweis:** Antwortet nach einem Fehler des lokalen Modells ein Cloud-Anbieter, steht zu jeder solchen Antwort im HUD: „Das lokale Modell hat nicht geantwortet — diese Antwort kam von Groq (ohne Gedächtnis-Inhalte, bekannte Namen als Platzhalter).“ Mit `data_gate.conversation_memory` heißt es „mit Gedächtnis-Inhalten“. Kein Hinweis, wenn die Cloud gewollt zuerst antwortet (Vordertür, „Cloud zuerst“) oder das lokale Modell bewusst aus ist. Nicht live geprüft: In diesem Windows-Konto fehlt der Groq-Schlüssel.
- **`identity.md`:** In der Vorlage (`config/vault_template/identity.md`) und in deinem Vault steht jetzt „Ich spreche … so an, wie … in der Einrichtung gewählt … (Standard: du)“ statt „nie „Sie““. In deinen Einstellungen ist keine Anrede gewählt, für dich bleibt es beim Du. Die alte Vault-Datei liegt im Privatordner unter `backups/identity.md.2026-11-10`. Die Vorlage gehört zum Sicherheitskern und liegt uncommittet beim Entwicklermodus (dein Commit).
- **Tests:** neu `test_a_cloud_answer_after_a_local_failure_always_gets_a_notice` (Hinweis bei jeder solchen Antwort, keiner bei gewollter Cloud, lokal aus oder Vordertür). Backend 3135 passed; Electron 434; `settings.json` unverändert.
- **Nächster Schritt:** dein Commit (Entwicklermodus und `identity.md`-Vorlage).


### 2026-11-10 — Wallet und „Eigenbau vor Fremddienst“: Zieldatei (Plan-Schritt 0, auf deine Anweisung committet)

- **Auftrag:** Trinity bekommt ein eigenes Wallet für Aufgaben, die Geld kosten. Dazu eine Regel, dass Claude Code externe Dienste selbst baut, wo es das kann. Plan mit deinen Antworten: `C:\Users\Administrator\.claude\plans\kannst-du-och-eine-fluttering-koala.md`.
- **Deine Entscheidungen:** Trinity verwaltet das Wallet selbst. Vor jeder Zahlung fragt Trinity. Ohne Rückfrage zahlt Trinity nur aus einem Budget, das du einem Ziel ausdrücklich gibst, und meldet jede Zahlung sofort. Die Grenzen sind einstellbar (Vorgabe 5 € je Zahlung, 20 € am Tag, 50 € im Monat). Stufe 1 ist Krypto (USDC auf Base, x402 und Überweisung), die Karte wird gleich mitgeplant. Die 12 Wörter werden einmal angezeigt. Das Wallet ist Teil von 1.0, mit Rechtsprüfung vor dem Verkauf. Die Eigenbau-Regel gilt künftig, mit Bestandsaufnahme. Den Zieldatei-Text committet Claude.
- **Zieldatei:** neu 4.6 „Wallet und Zahlungen“ und 5.6 „Eigenbau vor Fremddienst“ (Prüfreihenfolge: selbst bauen → anbinden nach 5.5 → Geld nur über das Wallet; Kryptografie nie selbst erfinden). Regel ④ bekommt einen Punkt zum Ziel-Budget, Abschnitt 3 die Ausnahme beim Geld, Regel ⑦ Wallet-Schlüssel, Grenzen und Zahlungsfreigabe. Dazu 1.0-Kriterium 13 „Wallet“ und eine Zeile in Anhang C. Die Zeile für `CLAUDE.md` (Anhang C) spielst du selbst ein oder beauftragst mich.
- **Recherche Karte:** Für Privatkunden in Deutschland gibt es keine Karten-API mit programmierbarem Limit. Stripe Issuing, Privacy.com, Ramp und Slash richten sich an Firmen oder an Kunden in den USA. Deshalb kommt deine eigene virtuelle Karte aus der Bank-App mit Limit zum Einsatz, die Bestätigung der Bank (SCA) bleibt bei dir.
- **Tests:** Die Tests, die die Zieldatei lesen (`test_dashboard_host.py`, `test_tagestest.py`), sind grün (25); `scan_files.py` 0 Funde; `settings.json` unverändert. Code ist in diesem Schritt nicht geändert.
- **Nächster Schritt:** Plan-Schritt 1, Bestandsaufnahme der externen Dienste (5.6).


### 2026-11-10 — Bestandsaufnahme der externen Dienste (Zieldatei 5.6, Plan-Schritt 1)

Gesucht wurden alle Adressen im Code, die nicht auf diesem PC liegen (Backend, Electron, Installer). Reine Links, die Trinity nur im Browser öffnet (YouTube, Netflix …), zählen nicht. Ersetzt ist nichts, die vier Vorschläge unten brauchen dein OK.

| Dienst | Wofür | Was hinausgeht | Vorschlag |
|---|---|---|---|
| Groq | Wissensfragen über die Vordertür, Prüfer bei „Denk gründlich nach“ | Gesprächstext ohne Gedächtnis, Namen als Platzhalter (Opt-in) | behalten: der Eigenbau ist schon da (lokales Modell), Groq ist nur ein schnellerer Weg mit Opt-in |
| Gemini | Bilder, große Dateien, ganze Repos | Bild, Datei oder Repo nach der Schleuse (Opt-in) | **teilweise ersetzen möglich:** Bild-Analyse lokal mit `llava:13b` (konfiguriert, nicht installiert, ca. 8 GB) |
| OpenRouter (Free) | Code der Selbstentwicklung | Datei-Übersicht und betroffene Funktion (Opt-in) | behalten: lokal deutlich schwächer (S1 67 % gegen 92 %) |
| Claude, OpenAI, Mistral, Perplexity, Together, Cohere | Anbieter-Adapter für Key-Slots | nur, wenn eingerichtet (bei dir: keiner) | behalten als Wahlmöglichkeit; Modelle dieser Größe kann man nicht selbst bauen |
| ElevenLabs | alte Sprachausgabe | nichts (nicht genutzt, Free-Plan HTTP 402) | **ersetzen:** Code und Einstellung entfernen; Piper und kokoro laufen lokal |
| Telegram | Genehmigungen, Wirkungs-Rückfrage, Alarm | Texte der Vorschläge und Meldungen | behalten; **Vorschlag:** Freigaben zusätzlich im eigenen Dashboard (8090, PIN), damit es auch ohne Telegram geht |
| Open-Meteo | Wetter, Ortssuche | Ortsname bzw. Koordinaten | behalten: Wetterdaten hat nur der Dienst |
| Wikipedia, Wikimedia | Recherche, Vorschaubilder | Suchbegriff | behalten: Inhalte |
| DuckDuckGo (HTML) | Websuche | Suchbegriff | behalten: eine eigene Suchmaschine ist nicht sinnvoll |
| StackExchange API | Code-Recherche | Suchbegriff | behalten |
| Sketchfab | 3D-Modelle für den zweiten Bildschirm | Suchbegriff | behalten: Inhalte |
| OpenStreetMap, Stadia Maps | Kartenkacheln im Display | Kartenausschnitt | behalten: Offline-Karten wären mehrere GB |
| cdnjs, jsdelivr | Viewer-Bibliotheken des Displays (3D, Statistik, Karte, Dokument) | Abruf der Bibliothek (IP-Adresse) | **ersetzt am 11.11.:** alle 12 Bibliotheken (nicht nur three.js) liegen im Repo, das Display lädt nichts mehr von dort |
| ollama.com, GitHub Releases | Ollama-Installer, Piper-Stimmen | einmaliger Download | behalten: Signatur bzw. SHA-256 geprüft |
| Hugging Face | faster-whisper, sd-turbo, openWakeWord-Modelle | einmaliger Download | behalten |
| python.org, nodejs.org, pip, npm | Installation | Downloads | behalten |
| GitHub (`update.bat`) | Updates | `git fetch` | behalten |
| Base-RPC (neu, Wallet) | Kontostand, Überweisungen | Wallet-Adresse, signierte Transaktion | behalten: ein eigener Base-Knoten wäre zu groß; die RPC-Adresse wird einstellbar |
| EZB-Referenzkurse (neu, Wallet) | Euro-Wert für die Grenzen | nur der Abruf | behalten; fällt er aus, wird vorsichtig 1 USDC = 1 € gerechnet |

- **Vier Vorschläge für dich:** (1) three.js mitliefern, (2) ElevenLabs entfernen, (3) lokale Bild-Analyse mit `llava:13b` anbieten (Download ca. 8 GB), (4) Freigaben zusätzlich im Dashboard.
- **Tests:** nur Doku; `scan_files.py` 0 Funde; `settings.json` unverändert.
- **Nächster Schritt:** Plan-Schritt 2, Wallet-Kern.


### 2026-11-10 — Wallet-Kern (Zieldatei 4.6, Plan-Schritt 2)

- **`backend/services/wallet.py`:**
  - Legt das Wallet an (12 Wiederherstellungs-Wörter nach BIP-39, Adresse nach BIP-44 `m/44'/60'/0'/0/0`), liefert die Adresse und prüft die Wörter fürs Setup, ohne sie herauszugeben.
  - Liest den Kontostand: USDC (`balanceOf`) und ETH für Gas über die öffentliche Base-Schnittstelle (`wallet.rpc_url` einstellbar, Testnetz `base-sepolia`).
  - Rechnet in Euro mit dem EZB-Kurs (12 h zwischengespeichert, ohne Kurs vorsichtig 1 USDC = 1 €).
  - Führt die Buchungen in `memory/wallet_ledger.json` (atomar, wird nie rotiert) und lesbar im Vault unter `Finanzen/Wallet.md`. Die Schleuse lässt Vault-Zeilen nie hinaus.
- **Wörter nur im Speicher:** Sie liegen als eigener Eintrag `Trinity/wallet.seed` in der Windows-Anmeldeinformationsverwaltung bzw. in `keys.enc` der Portable-Instanz (`keystore.OWN_SECRETS`, `secret_get`/`secret_set`). Sie stehen nie in `settings.json`, auch nicht als Verweis, und kommen nie ins Einstellungs-Dict. `uninstall.bat` löscht sie bewusst nicht mit, denn sonst wäre das Geld weg.
- **Schwärzen:** Wörter und Schlüssel meldet das Wallet beim Laden bei der Datenschleuse an (`data_gate.register_runtime_secret`). Ab dann schwärzen jede Schleuse und das Diagnose-Paket sie wortgenau. Dazu kommt ein Muster für `0x` mit 64 Hex-Zeichen; es trifft auch Transaktions-Hashes, lieber zu viel.
- **`backend/services/wallet_policy.py`** entscheidet als reine Logik: bezahlen, fragen oder ablehnen.
  - Ohne Rückfrage nur aus einem Ziel-Budget und nur an einen Empfänger der Freigabeliste.
  - Die Grenzen je Zahlung, Tag und Monat (`wallet.limits.*`, Vorgabe 5/20/50 €) gelten immer, auch nach Rückfrage. Unsinnige Werte fallen auf die Vorgabe zurück.
  - Abgelehnt wird bei: aus, gesperrt, Weg nicht freigegeben, Betrag ≤ 0, kein Zweck.
  - Die Karte ist nicht freigegeben, bis du sie einschaltest.
- **Einstellungen:** Block `wallet` in `settings.example.json` (`enabled: false`). Deine echte `settings.json` ist unverändert.
- **Schutzliste der Selbstentwicklung:** neu `wallet.py`, `wallet_policy.py` und `keystore.py` (Regel ⑦ seit heute). Die sieben Dateien aus E3 bleiben, wie du entschieden hast.
- **Abhängigkeit:** `eth-account` 0.13.7 (MIT) und seine Pakete, eingetragen in `requirements.txt` und `THIRD_PARTY_NOTICES.md`. Die HD-Ableitung nennt eth-account selbst „unaudited“. Der BIP-39-Testvektor („test … junk“ → `0xf39F…2266`) stimmt.
- **Noch keine Zahlung möglich:** Signieren und Senden kommen in Schritt 4, Freigabe und Budget in Schritt 3.
- **Tests:** neu `backend/tests/test_wallet.py` (10): Testvektor, Anlegen genau einmal, Schwärzen in Schleuse und Diagnose, Schutzliste, Kontostand samt totem Netz, Euro-Kurs, Policy-Matrix, persönliche Grenzen, Buchungen und Vault-Zeile. `conftest.py` leitet `wallet.LEDGER_PATH` um und bewacht die echte Datei. Backend 3145 passed; Electron 434; `settings.json` unverändert.
- **Befund der automatischen Sicherheitsprüfung nach dem Commit (behoben):** `check_words` hätte sich beliebig oft aufrufen lassen. Damit wären die Wörter einzeln zu erraten gewesen, Stelle für Stelle (ein Orakel). Jetzt gibt es die Prüfung nur einmal direkt nach dem Anlegen, an zwei vom Server zufällig gewählten Stellen, mit höchstens drei Versuchen; danach ist sie zu. Test `test_the_word_check_is_no_oracle_three_tries_then_closed`. Backend 3146 passed.
- **Nächster Schritt:** Plan-Schritt 3, Freigabe, Ziel-Budget und Meldung.


### 2026-11-10 — Zahlungen: Rückfrage, Ziel-Budget, Meldung (Zieldatei 4.6, Plan-Schritt 3)

- **`backend/services/payments.py`:** Ein Zahlungswunsch (Zweck, Betrag in USDC, Empfänger, Weg, optional Ziel) geht durch `wallet_policy.decide()`.
  - **Fragen:** Hinweis im HUD mit „Ja“/„Nein“ und eine Telegram-Nachricht mit Knöpfen (`pay:approve|reject:<id>`). Ohne Antwort bis zum Ablauf (`wallet.approval_timeout_min`, 30 min) verfällt der Wunsch; ein spätes „Ja“ zahlt nicht mehr.
  - **Budget:** Ohne Rückfrage wird nur aus einem Budget gezahlt, das du dem Ziel gegeben hast, und nur an freigegebene Empfänger. Bei „Ja“ prüft Trinity die Grenzen noch einmal.
  - **Meldung:** Jede ausgeführte Zahlung meldet Trinity sofort per Telegram und im HUD und bucht sie in Ledger und Vault.
  - **Schutz:** Ein Doppelklick zahlt nicht doppelt. Nach einem Neustart verfallen offene Wünsche, denn ihre Daten liegen nur im Speicher. „sending“ zählt weiter als ausgegeben.
- **Telegram:** nur Antworten aus deinem eigenen Chat (`chat.id` gleich `telegram.chat_id`), ein fremder Chat wird ignoriert. Die Weiche in `main.py` fragt das Wallet zuerst, dann Goal Engine und Selbstentwicklung.
- **Ziel-Budget:**
  - Im Panel Goals je aktivem Ziel „Budget setzen“, mit Bestätigungsdialog; 0 entfernt es.
  - Im Chat erkennt Trinity „Neues Ziel: …, du darfst dafür bis 10 € ausgeben“: Das Ziel entsteht sofort (ohne die Budget-Angabe im Titel), das Budget erst mit „Ja“ im HUD oder in Telegram. Ein Satz allein gibt kein Geld frei.
  - Bei ausgeschaltetem Wallet sagt Trinity, wo es geht.
  - Gespeichert wird in `wallet.budgets` (settings.json).
- **HUD:** `system_notice` kann jetzt Knöpfe tragen (`choices`). `main.py` und `app.js` lassen nur `payment_decide` und `budget_decide` durch, nach dem Klick sind die Knöpfe gesperrt.
- **Noch kein Zahlungsweg:** Ohne Weg wird nichts bezahlt („Dieser Zahlungsweg ist noch nicht eingebaut“). x402 und Überweisung kommen in Schritt 4.
- **Schutzliste:** dazu `payments.py`.
- **Live im Sandkasten** (Wallet an, Testnetz): Chat „Neues Ziel: einen Sprachkurs finden, du darfst dafür bis 10 € ausgeben“ → Ziel mit 4 Teilzielen und Hinweis „Budget 10 € für das Ziel „Sprachkurs finden“ freigeben?“ mit Ja/Nein → „Ja“ → `wallet.budgets` gespeichert, im Panel Goals „Budget 10 €, noch 10 €“. 0 Konsolenfehler.
- **Tests:** neu `backend/tests/test_payments.py` (11) und `electron/test/wallet-ui.test.js` (2), angepasst `longterm-goals.test.js` und `test_wallet.py`. Backend 3157 passed; Electron 436; `settings.json` unverändert.
- **Befund der automatischen Sicherheitsprüfung nach dem Commit (behoben):** Zwei gleichzeitige Zahlungswünsche hätten beide die Grenzen prüfen können, bevor einer gebucht war (TOCTOU), und damit gemeinsam das Tageslimit oder das Ziel-Budget überschritten. Jetzt laufen Prüfen und Buchen in einem Schritt unter einer Sperre, und „approved“ zählt sofort als ausgegeben (`wallet.COUNTED`). Test `test_two_payments_at_the_same_time_cannot_both_slip_under_the_daily_limit`. Backend 3158 passed.
- **Arbeitsweise, Befund:** Ein Prüflauf des Commit-Stands über `git stash --keep-index` endete in einem Konflikt beim Zurückholen. Ich habe den Stand exakt aus dem Stash wiederhergestellt (Index aus `stash@{0}^2`, Arbeitsbaum über `git restore --source`; danach kein Unterschied zum Stash) und erst dann committet. Diesen Weg nutze ich nicht mehr.
- **Nächster Schritt:** Plan-Schritt 4, Krypto-Wege (x402, Überweisung, Chat-Befehl).


### 2026-11-10 — Krypto-Wege: x402 und USDC-Überweisung (Zieldatei 4.6, Plan-Schritt 4)

- **`backend/services/crypto_pay.py`, selbst gebaut auf eth-account (Zieldatei 5.6):**
  - **x402 nach Spezifikation v2** (`coinbase/x402`, `specs/x402-specification-v2.md`): Das Angebot steht im Kopf `PAYMENT-REQUIRED` (base64-JSON mit `accepts`). Trinity signiert eine gaslose USDC-Zahlung nach EIP-3009 (`TransferWithAuthorization`, EIP-712, `validAfter` jetzt − 60 s, `validBefore` jetzt + `maxTimeoutSeconds`, Nonce mit 32 Zufallsbytes) und schickt sie als `PAYMENT-SIGNATURE`. Die Quittung aus `PAYMENT-RESPONSE` kommt in die Buchung. v1 (`X-PAYMENT`, Angebot im Body) gibt es als Rückfall.
  - **Das Angebot ist nicht vertrauenswürdig:** Es gilt nur mit Schema `exact`, genau dem eingestellten Netz (`eip155:8453` bzw. `eip155:84532`), genau der USDC-Adresse des Netzes und genau dessen EIP-712-Domain, mit Betrag > 0 und gültiger Empfänger-Adresse. Sonst wird nichts gezahlt. Nie ins lokale Netz.
  - **Überweisung:** ERC-20 `transfer` (EIP-1559, Gas aus `eth_estimateGas` + 20 %), danach wartet Trinity bis zu 90 s auf die Quittung. Ist sie nicht bestätigt, bleibt die Buchung auf „sending“, zählt weiter als ausgegeben und nennt den Explorer-Link. Eine im Netz gescheiterte Überweisung (Status 0) wird als fehlgeschlagen gebucht.
- **Einbau:**
  - **Recherche:** Trifft `fetch_text` auf eine Seite mit HTTP 402 und das Wallet ist an, wird daraus ein Zahlungswunsch, immer mit Rückfrage (kein Ziel). Je Dienst wird höchstens einmal in der Stunde gefragt. Die Recherche läuft ohne die Quelle weiter. Nach dem „Ja“ kommen die ersten 600 Zeichen der bezahlten Quelle in den Chat.
  - **Chat:** „Zahle 2,5 USDC an 0x… für …“ (auch „überweise“, „sende“) ist der neue Intent `wallet`, erkannt nach festen Mustern ohne Modell, und läuft immer über die Rückfrage. Ohne Zweck fragt Trinity „Wofür?“. Auf „Wie viel ist im Wallet?“ nennt Trinity USDC und ETH für Gas.
- **Schutzliste:** dazu `crypto_pay.py`.
- **Live geprüft, nur lesend:** Die echte Base- und Base-Sepolia-Schnittstelle antwortet, die Kettenkennungen stimmen (8453/84532), und die Token-Namen auf der Kette („USD Coin“ bzw. „USDC“) sind genau die EIP-712-Domains im Code.
- **Nicht live geprüft:** eine echte Zahlung. Dafür braucht es Test-USDC auf Base Sepolia (Haltepunkt bei dir, siehe „Offen“).
- **Tests:** neu `backend/tests/test_crypto_pay.py` (9):
  - Angebot nur bei genau passendem Netz, Token und Domain; v1-Rückfall.
  - Signatur von unserer Adresse, zurückgerechnet wie ein Facilitator; Kopfzeile nach Spezifikation.
  - Ablauf mit nachgebildetem Dienst: erst nach „Ja“ signiert, kein Fragen-Schwall, Quelle wird nachgeliefert.
  - Ablehnender Dienst und lokale Adressen.
  - Überweisung: genau `transfer(an, Betrag)`, von uns signiert; Quittung, Status 0 und unbestätigt.
  - Chat-Befehle und Intent, Verdrahtung in TrinityCore, Recherche mit 402.
  - Backend 3167 passed; Electron 436; `settings.json` unverändert.
- **Befunde der automatischen Sicherheitsprüfung nach dem Commit (behoben):** (1) Die bezahlte Anfrage folgte Weiterleitungen. Damit hätte die signierte Zahlung an einen anderen Host gehen können, auch nach innen. Jetzt gibt es keine Weiterleitungen (3xx = abgelehnt), der Name muss auf eine öffentliche Adresse auflösen (`resolve_public_address`, gegen DNS-Rebinding), und die Antwort wird gedeckelt gelesen (512 KB). (2) Ein 402-Body nach v1 wurde ungedeckelt gelesen; jetzt höchstens 64 KB. Tests ergänzt; Backend 3167 passed.
- **Noch ein Befund der automatischen Sicherheitsprüfung (behoben in `a05de13`):** Zwischen Namensprüfung und Verbindung hätte ein Name umgebogen werden können (DNS-Rebinding). Die bezahlte x402-Anfrage geht jetzt über den vorhandenen `PublicOnlyProxy`, der den Namen selbst auflöst und sich nur mit genau der geprüften öffentlichen Adresse verbindet. `trust_env` ist aus, damit Proxy-Variablen der Umgebung ihn nicht umgehen.
- **Nächster Schritt:** Plan-Schritt 5, Oberfläche (Panel Wallet, Setup-Schritt mit den 12 Wörtern, Display-Ecke).


### 2026-11-10 — Oberfläche des Wallets: Panel, Setup-Schritt, Display-Ecke (Zieldatei 4.6, Plan-Schritt 5)

- **Panel „Wallet“** (neuer Knopf in der linken Leiste, `panel-wallet.js`):
  - **Anlegen:** Die 12 Wörter erscheinen genau einmal, mit Warnung (auf Papier notieren). Zur Kontrolle tippst du zwei vom Backend gewählte Stellen ab. Danach und beim Schließen des Panels sind sie aus dem Fenster verschwunden.
  - **Bedienung:** an/aus (nur mit Wallet und Selbstauskunft „mindestens 18“), „Wallet sperren“, Netz (Base / Base Sepolia, mit Rückfrage), Adresse kopieren, Kontostand (USDC, ≈ €, ETH für Gebühren), ausgegeben heute und im Monat.
  - **Einstellungen:** Grenzen (je Zahlung ≤ Tag ≤ Monat, 0–10 000 €), Freigabeliste (Domains oder `0x`-Adressen, höchstens 50, ungültige Einträge werden abgelehnt).
  - **Übersicht:** offene Rückfragen mit „Zahlen“/„Nicht zahlen“ und die letzten 20 Buchungen.
  - **Grenze:** Zahlungen auslösen kann das Panel nicht.
- **Backend** (`backend/services/wallet_panel.py`, WS `wallet_get`, `wallet_create`, `wallet_check`, `wallet_update`): Die Wörter gehen nur als Antwort an das anfragende Fenster, nie als Broadcast, in kein Log und in keinen Verlauf. Nach einer Änderung liefert das Backend den Stand ohne neue Netzabfrage, das Panel behält den letzten Kontostand.
- **Setup:** neuer Schritt „Wallet (optional)“ am Ende, nur bei einer frischen Installation (Betriebsmodell noch nie gewählt). Allein öffnet er den Assistenten nie, sonst gibt es ihn über „Einrichtung öffnen“. „Weiter“ geht erst, wenn die Wörter geprüft sind. Einschalten ist erst nach der Prüfung möglich und nur ab 18. Gespeichert wird `setup.wallet_seen`.
- **Display:** Die Finanz-Ecke unten links zeigt bei eingeschaltetem Wallet „Wallet · 12.50 USDC“ (bzw. „Testnetz“ oder „gesperrt“), ohne Adresse, sonst wie bisher „Trading“. Aktualisiert wird beim Verbinden und alle 5 Minuten.
- **Schutzliste:** dazu `wallet_panel.py`.
- **Live im Sandkasten,** mit einem Schlüsselspeicher nur im Arbeitsspeicher (sonst hätte die Probe einen echten Eintrag `Trinity/wallet.seed` in der Windows-Anmeldeinformationsverwaltung angelegt). Danach geprüft: kein echter Eintrag.
  - **Setup** (frische Installation): Schritt 8 von 8, 12 Wörter. „Weiter“ ohne Prüfung bleibt stehen, nach der Prüfung sind 0 Wörter im Fenster, eingeschaltet, `wallet.enabled` und `wallet_seen` gespeichert.
  - **Panel:** angelegt und geprüft, Grenze je Zahlung 3 € gespeichert, ein ungültiger Eintrag der Freigabeliste abgelehnt, ein gültiger gespeichert, gesperrt; die Anzeige wechselt sofort.
  - 0 Konsolenfehler.
- **Nicht gebaut:** QR-Code der Adresse. Dafür bräuchte es eine Bibliothek; „Adresse kopieren“ reicht für das Aufladen.
- **Tests:** neu `backend/tests/test_wallet_panel.py` (3) und in `electron/test/wallet-ui.test.js` (3), angepasst `setup-wizard.test.js` (Wallet-Schritt), `panels.test.js` (12 Knöpfe), `test_wallet.py`. Backend 3170 passed; Electron 441; `settings.json` unverändert.
- **Nächster Schritt:** Plan-Schritt 6, Stufe Karte.


### 2026-11-10 — Stufe Karte (Zieldatei 4.6, Plan-Schritt 6)

- **Weg:** Für Privatkunden in Deutschland gibt es keine Karten-API mit programmierbarem Limit. Deshalb nutzt Trinity deine eigene virtuelle Karte aus der Bank-App. Das Limit der Bank ist die harte Grenze, Trinitys Grenzen gelten zusätzlich.
- **`backend/services/card_pay.py`:**
  - **Prüfen:** Prüfziffer (Luhn), Ablaufdatum, CVC mit 3–4 Ziffern.
  - **Speichern:** nur im Schlüsselspeicher (`Trinity/wallet.card`, `keystore.OWN_SECRETS`), nach außen nur die letzten 4 Ziffern. Die Nummer wird beim Laden bei der Datenschleuse angemeldet und dort geschwärzt. Entfernen geht (`secret_delete` nur für die Karte, nie für die Wörter).
  - **Bezahlen:** Checkout über den Prüf-Proxy (nie ins Heimnetz). Nur `https`, nur der freigegebene Shop. Leitet die Seite auf einen anderen Shop um, wird nichts gefüllt.
  - **Felder:** Fester Code füllt `autocomplete="cc-number"`, `cc-exp` bzw. Monat/Jahr, `cc-csc` und `cc-name`, auch in den iframes der Zahlungsanbieter, und klickt „Absenden“. Fehlt ein Feld, wird nichts abgeschickt. Kein Modell, kein Bildschirmfoto.
  - **Ergebnis:** Danach bestätigst du in deiner Bank-App (SCA). Ob es durchging, weiß Trinity nicht sicher; die Buchung bleibt „wird gesendet“ und zählt als ausgegeben.
- **Chat:** „Kaufe https://shop.de/kasse für 12,50 € für den Kurs“ (auch „bestelle“, „bezahle“) ist Intent `wallet`.
  - **Mit Karte:** nur, wenn eine Karte hinterlegt ist, die Kartenzahlung erlaubt ist und der Shop auf der Freigabeliste steht — und immer mit Rückfrage.
  - **Sonst:** ein vorbereiteter Kauf („Kauf vorbereitet (Grund): 12.50 € per Karte für … — bitte selbst bezahlen: Link“). Er wird gebucht und zählt nicht als ausgegeben.
- **Beträge:** `payments` rechnet bei der Karte direkt in Euro (`amount_eur`) und zeigt „4.50 € per Karte“. Die Meldung „Gesendet, noch nicht bestätigt“ gilt jetzt allgemein, nicht nur für Überweisungen.
- **Panel Wallet:** Abschnitt „Karte“: hinterlegen (Nummer, MM, JJ, CVC, Name; die Felder werden nach dem Senden geleert), „Karte entfernen“ (mit Rückfrage, schaltet die Kartenzahlung aus), „Kartenzahlung erlauben“ (geht nur mit hinterlegter Karte). Buchungen zeigen „vorbereitet — bitte selbst bezahlen“.
- **Grenze (`shortcut:` in `card_pay.py`):** Ein Checkout über mehrere Seiten (Warenkorb → Adresse → Zahlung) ist nicht abgedeckt; die Adresse muss direkt die Zahlungsseite sein.
- **Schutzliste:** dazu `card_pay.py`.
- **Live im Sandkasten** (Speicher im Arbeitsspeicher, danach kein echter Eintrag für Wörter oder Karte): Wallet angelegt, Testkarte 4242… hinterlegt, im Panel „Karte •••• 4242“, die volle Nummer nirgends sichtbar. Kartenzahlung erlaubt (`kinds` mit `card`). „Kaufe https://shop.example/pay für 4 € für den Testkauf“ ergab „Kauf vorbereitet (der Shop shop.example steht nicht auf der Freigabeliste)“ mit Link. 0 Konsolenfehler.
- **Nicht live geprüft:** eine echte Kartenzahlung in einem echten Shop. Das braucht deine Karte (Haltepunkt).
- **Tests:** neu `backend/tests/test_card_pay.py` (8), darunter ein echter Chromium-Durchlauf: Eine lokale Test-Shopseite empfängt genau Nummer, Ablauf und CVC. Dazu Felder in einem Anbieter-iframe, nichts abgeschickt bei fehlendem Feld, Abbruch bei fremdem Shop, Rückfrage in Euro, vorbereiteter Kauf zählt nicht, Orchestrator. Electron: `wallet-ui.test.js` (+1). Backend 3178 passed; Electron 442; `settings.json` unverändert.
- **Nächster Schritt:** Plan-Schritt 7, Recht und Doku (Rechtsfragen in DATENSCHUTZ.md, README, BETA_TESTPLAN).


### 2026-11-10 — Wallet: Recht und Doku (Zieldatei 4.6, Plan-Schritt 7) — Auftrag „Wallet“ damit umgesetzt

- **`DATENSCHUTZ.md`:** neuer Abschnitt „Wallet und Zahlungen“, die neuen Dienste (Base-Netz, EZB-Kurs, x402-Dienste, Shops) und die Rechtsfragen 16–22: MiCA bzw. ZAG für ein selbst verwahrtes Wallet, Haftung bei Fehlzahlung, Steuer, Verbraucherschutz, Kartendaten und PSD2/SCA, Kaufen durch einen Software-Agenten, Öffentlichkeit der Blockchain.
- **README:** Abschnitt zum Wallet unter „Was Trinity kann“. **BETA_TESTPLAN:** neuer Fall 14 „Wallet im Testnetz“ (ohne echtes Geld).
- **1.0-Kriterium 13 (Wallet):** PROTOTYP — gebaut und getestet, die Rechtsprüfung fehlt.
- **Tests:** nur Doku; `scan_files.py` 0 Funde; `settings.json` unverändert.
- **Haltepunkte, die dich brauchen:**
  1. **Testnetz-Probe einer echten Zahlung:** Wallet im Panel anlegen, Netz „Base Sepolia (Test)“, Test-USDC holen (Circle-Faucet, etwa 1 Minute, für die Adresse aus dem Panel) und etwas Test-ETH für eine Überweisung. Danach kann ich x402 und die Überweisung gegen das echte Testnetz prüfen.
  2. **Erste echte Zahlung** im Netz Base: nur mit deinem kleinen Guthaben und deinem „Ja“.
  3. **Karte:** deine eigene virtuelle Karte mit niedrigem Limit im Panel hinterlegen und einen Shop freigeben.
  4. **Rechtsprüfung** (Fragen 16–22) vor einem Verkauf.
- **Befunde der automatischen Sicherheitsprüfung zur Karte (behoben):**
  - (1) Die Kartendaten wurden in jedem Frame der Seite gefüllt, also auch in einem eingebetteten fremden iframe. Jetzt nur in Frames des freigegebenen Shops oder bekannter Zahlungsanbieter (Stripe, Adyen, Braintree, PayPal, Mollie, Checkout.com, Paymill, Unzer, Payone, Computop, auch Subdomains; ergänzbar über `wallet.card_frame_hosts`). Frames ohne prüfbare Herkunft (`about:blank`) werden nie gefüllt.
  - (2) Ein Fehler nach dem Füllen wurde als „fehlgeschlagen“ gebucht und gab das Limit frei. Jetzt zählt er als „wird gesendet“, denn ob etwas abgeschickt wurde, zeigt die Bank-App.
  - (3) Ein fehlender Absende-Knopf fiel erst nach dem Füllen auf und wurde als „fehlgeschlagen“ gebucht. Jetzt sucht Trinity den Knopf vor dem Füllen, ohne Knopf kommt keine Kartennummer in die Seite. Bricht nach dem Füllen trotzdem etwas ab, zählt es als „wird gesendet“.
  - Tests ergänzt; Backend 3178 passed.


### 2026-11-10 — Tageszyklus (arbeiten, Standby, schlafen): Zieldatei 11.6 (auf deine Anweisung committet)

- **Dein Vorschlag:** drei Zustände. Im Schlaf prüft und korrigiert Trinity ihre Fakten und Erinnerungen und zieht vielleicht neue Schlüsse.
- **Deine Entscheidungen:**
  - Trinity korrigiert selbst, mit Sicherung und Rücknahme je Änderung.
  - Sie schläft nachts (2–5 Uhr, nach 30 min Ruhe), sonst nach 3 h ohne Nutzung, höchstens einmal am Tag; dazu auf Befehl.
  - Standby ist stromsparend, mit regelmäßiger Vollprüfung.
  - Die Regeln kommen als 11.6 in die Zieldatei.
- **Meine Leitplanken in 11.6:** Korrekturen nur mit wörtlichem Beleg aus gespeicherten Gesprächen (gegen Erfundenes des 7B), höchstens 5 je Nacht. Neue Schlüsse nur als „EINSCHÄTZUNG“ getrennt von den Fakten. Die Prüfung der eigenen Antworten wird ein Bericht, keine Selbstentwicklung. Nie angefasst werden `identity.md`, Sicherheitskern, Einstellungen, Code, Zahlungen und Nachrichten nach außen. Alles läuft lokal.
- **Hinweis zu `CLAUDE.md`:** Dort steht „[FAKTEN] … nie komprimiert“. Das bleibt so; 11.6 erlaubt Korrekturen, kein Zusammenfassen.
- **Nächster Schritt:** Zustände und Herzschlag, danach der Schlaf selbst.


### 2026-11-10/11 — Tageszyklus gebaut: Standby mit Herzschlag, Schlaf mit belegten Korrekturen (Zieldatei 11.6)

- **`backend/services/day_cycle.py`:**
  - **Zustände:** arbeiten, Standby, schlafen.
  - **Standby** nach 15 min Ruhe (ohne Turn, Spiel oder Aufgabe, über `quiet_for`): Trinity entlädt die lokalen Modelle (`unload_all`) und pausiert Modellvergleich (Fugu) und Codebase-Lernen (`background_idle`). Die Ziel-Prüfungen laufen weiter.
  - **Herzschlag** alle 15 min im Standby und im Schlaf, eine Vollprüfung: Modell-Dienst, Gedächtnis-Ordner beschreibbar, ≥ 2 GB Speicherplatz, ≥ 1 GB Arbeitsspeicher, `settings.json` lesbar, Schlüsselspeicher, bei eingeschaltetem Wallet das Base-Netz. Jedes Problem wird einmal gemeldet, nach Erholung wieder.
  - **Schlaf** höchstens einmal am Tag: im Fenster 02:00–05:00 nach 30 min Ruhe, sonst nach 3 h, oder auf Befehl. Danach geht Trinity in den Standby. Jede Eingabe weckt sie (`touch` in `handle_user_text` und `process_turn`) und bricht einen Schlaf zwischen zwei Schritten ab.
  - **Bericht:** Beim ersten Kontakt danach ein Satz zum Schlafbericht.
- **`backend/services/sleep_review.py`** (nur lokal, `local_only`):
  - **Ablauf:** Sicherung der Fakten-Datei (`memory/sleep_backups/<Datum>/`), dann exakt Doppeltes entfernen (fester Code), dann korrigieren.
  - **Korrigieren:** eine Frage je Fakt an das lokale Modell (nur für Fakten mit Wortbezug zu den Gesprächen der letzten 7 Tage, höchstens 20). Angenommen wird nur ein **Ersetzen** mit wörtlichem Beleg, der inhaltlich zum Fakt passt; auch der neue Fakt muss sich auf den Beleg stützen. Höchstens 5 je Nacht.
  - **Eigene Fehler:** aus Widerspruch des Nutzers („nein“, „falsch“, „stimmt nicht“ …) und aus Antworten ohne Modell (fester Code).
  - **Einschätzungen:** höchstens 3, in `Schlaf/Einschätzungen.md` mit „EINSCHÄTZUNG“, nie in den Fakten.
  - **Bericht** in `Schlaf/<Datum>.md`. `undo` nimmt jede Korrektur einzeln zurück.
- **Live-Befund mit qwen2.5:7b (korrigiert):** Mit einer nummerierten Liste verwechselte das Modell die Nummern. Es löschte „trinkt morgens Kaffee“ mit dem Beleg zum Jobwechsel und „Elektriker“ mit dem Beleg zum Tee; zum Schluss waren 3 von 4 Fakten weg. Die Prüfung „Beleg steht wörtlich da“ allein reichte nicht. Nach dem Umbau (eine Frage je Fakt, Beleg muss zum Fakt passen, nur Ersetzen) liefert dieselbe Probe genau: Doppeltes entfernt, „Kaffee“ → „trinkt morgens Tee statt Kaffee“, „Elektriker“ → „Lehrer an einer Berufsschule“, beide mit passendem Beleg. „Bamberg → Nürnberg“ hat sie verpasst — lieber eine Korrektur zu wenig als ein zerstörter Fakt.
- **Chat:** „Geh schlafen“ (auch „Trinity, geh jetzt schlafen“, „Schlaf jetzt“) und „Was hast du im Schlaf gemacht?“ / „Schlafbericht“ (Intent `sleep`). „Ich gehe jetzt schlafen“ bleibt ein Gespräch.
- **HUD:** neues Panel „Schlaf“ (Zustand, Herzschlag mit allen Prüfungen, „Jetzt schlafen“, Bericht der letzten Nacht mit „Rückgängig“ je Korrektur, eigene Fehler, Einschätzungen). In der Kopfzeile steht „Trinity Standby“ bzw. „schläft“, solange sie nicht arbeitet.
- **Einstellungen:** `cycle.*` und `sleep.*` in `settings.example.json`. Ohne Eintrag gelten die Vorgaben, also auch auf deiner Instanz nach dem nächsten Start. Abschalten mit `cycle.enabled: false` bzw. `sleep.enabled: false`.
- **Schutzliste:** dazu `day_cycle.py` und `sleep_review.py` — Trinity kann ihre eigenen Belegprüfungen nicht lockern.
- **Live im Sandkasten:** Panel offen, „Geh schlafen“ im Chat → Schlaf mit dem echten Modell → Kopfzeile „Standby“. „Hallo“ weckt, die Kopfzeile verschwindet, Hinweis „Ich habe geschlafen: 0 Korrektur(en) … Bericht: Schlaf/2026-11-11.md …“. 0 Konsolenfehler. Echte Dateien unberührt (kein `memory/day_cycle.json`, kein `Schlaf/` in deinem Vault, `settings.json` gleich).
- **Nicht live geprüft:** ein Schlaf in einer echten Nacht und der Herzschlag über Stunden.
- **Tests:** neu `backend/tests/test_day_cycle.py` (11, darunter der Live-Befund als Regressionstest) und `electron/test/sleep-ui.test.js` (2), angepasst `test_main_longterm.py`, `panels.test.js` (13 Knöpfe), `conftest.py` (Zustand und Sicherungen umgeleitet, die echte Datei bewacht). Backend 3189 passed; Electron 445; `settings.json` unverändert.
- **Selbstprüfung des Commits** (die automatische Sicherheitsprüfung brach mit HTTP 429 ab, Log: `C:\Users\Administrator\.claude\security\log.txt`):
  - (1) **Persönliche Daten nicht in `.gitignore`:** `memory/wallet_ledger.json`, `memory/day_cycle.json` (Schlafbericht mit alten und neuen Fakten) und `memory/sleep_backups/` waren nicht ausgeschlossen. Ein `git add -A` hätte sie ins Repo gebracht. Committet war nichts davon, denn ich committe nur einzelne Dateien. Jetzt ausgeschlossen, dazu `memory/*.tmp`.
  - (2) **Belege aus Trinitys eigenen Antworten:** Die können Text von Webseiten enthalten (Recherche). Eine präparierte Seite hätte so einen „Beleg“ liefern können, der einen Fakt umschreibt. Jetzt zählen nur Sätze des Nutzers (`**User:**`-Zeilen und das Interaktions-Log). Test `test_only_the_users_own_words_count_as_evidence`.
  - **Hinweis:** Der Standby entlädt alle Modelle in Ollama, auch die anderer Programme (wie der Spielmodus).
  - Backend 3190 passed.
  - (3) **Befund der automatischen Sicherheitsprüfung zu (2), behoben:** Auch die `**User:**`-Zeilen im Markdown der Sitzungen sind nicht sicher. Eine mehrzeilige Antwort von Trinity, etwa mit Webseiten-Text, kann eine Zeile „**User:** …“ enthalten und sähe dann wie ein Satz des Nutzers aus; der Parser des Gedächtnisses (`_ENTRY_RE`) trennt genauso. Belege kommen jetzt nur noch aus dem strukturierten Interaktions-Log (`user_text`, die letzten 300 Eingaben), das Markdown wird für Belege nicht mehr gelesen. Grenze: Text, den Claude im Tagestest eintippt, steht ebenfalls als `user_text` im Log; der Tagestest ist aus. Backend 3190 passed.
- **Nächster Schritt:** keiner offen aus dem Auftrag Tageszyklus.
- **Nächster Schritt (Wallet):** keiner offen aus dem Wallet-Auftrag. Offen bei dir: die vier Haltepunkte oben, der Commit des Entwicklermodus samt `identity.md`-Vorlage, die vier Vorschläge der Bestandsaufnahme.

### 2026-11-11 — Display lädt nichts mehr von CDNs (Vorschlag 1 der Bestandsaufnahme, Zieldatei 5.6)

- **Dein OK:** „ja zu allen vier Vorschlägen“. Die Bestandsaufnahme sprach von „drei Dateien three.js“. Tatsächlich lud das Display 12 Bibliotheken von cdnjs und jsDelivr: three.js r128 mit GLTFLoader und OrbitControls, Vega, vega-interpreter, Vega-Lite, vega-embed, Leaflet (JS und CSS), DOMPurify, marked, highlight.js (JS und Stil). Alle liegen jetzt unter `electron/renderer/vendor/`, dazu die 5 Bilder von Leaflet und je Ordner `LICENSE.txt`.
- **Herkunft geprüft:** Jede Datei wurde einmal vom CDN geladen und gegen den SRI-Hash geprüft, der schon in `projection-view.js` stand. Bei einer Abweichung wäre abgebrochen worden, alle 14 Einträge passten. Die Hashes bleiben im Code: Der Browser prüft sie weiter (live gegengeprüft, eine Datei mit falschem Hash wird auch unter `file://` blockiert).
- **Geändert:** In `projection-view.js` zeigen die Einträge auf `vendor/…`, `crossOrigin` und `referrerPolicy` entfallen. In der CSP von `display.html` stehen `script-src`/`style-src` nur noch auf `'self'`, ohne cdnjs und jsDelivr. `.gitattributes` setzt `electron/renderer/vendor/** binary`, denn ein Klon mit `core.autocrlf` (wie hier) würde sonst CRLF einsetzen und jeden Hash brechen. `THIRD_PARTY_NOTICES.md` und `DATENSCHUTZ.md` angepasst. Aus dem Netz kommen im Display nur noch Kartenkacheln, Wikipedia-Bilder und Sketchfab-Einbettungen.
- **Tests:** `trinity-display.test.js`: CSP ohne CDN; jede Bibliothek liegt in `vendor/`, ihre Bytes stimmen mit dem Hash überein, die `.gitattributes`-Regel steht, Leaflet-Bilder und Lizenzen sind vorhanden. Live in einem eigenen Electron-Fenster mit `display.html` (ohne Backend, ohne echte Einstellungen): Statistik, Karte, 3D-Modell (glTF) und Markdown erscheinen. Geladen wurden 13 Dateien aus `vendor/`, keine Anfrage an ein CDN, keine CSP- oder SRI-Fehler. Die Screenshots sind angesehen.
- **Größe:** etwa 1,9 MB im Repo.
- **Nächster Schritt:** Vorschlag 3, lokale Bild-Analyse mit `llava:13b`.

### 2026-11-11 — Bild-Analyse lokal anbieten (Vorschlag 3 der Bestandsaufnahme), ElevenLabs (Vorschlag 2)

- **Gebaut:**
  - `llava:13b` steht in `hardware.RECOMMENDABLE` (8 GB). Das Setup schlägt es nie von sich aus vor.
  - Das Panel Models hat unter „Lokal (Ollama)“ die Zeile „Bild-Analyse lokal“: installiert oder „Laden (ca. 8 GB)“ mit Fortschritt (WS `model_pull`). Nach dem Download analysiert Trinity sofort wieder lokal zuerst, ohne Neustart (`_local_missing` zurückgesetzt).
  - Die Begrüßung und die Meldung bei fehlendem Modell verweisen auf das Panel statt auf `ollama pull`.
- **Geladen:** `llava:13b` mit deinem OK, 8,0 GB. Der Download lief mit etwa 2,5 MB/s rund 50 Minuten.
- **Echt gemessen, ehrlich: llava:13b ist schwach.**
  - Bild mit „TRINITY 42“: gelesen als „TRINITY 4.2.“, 8,8 s mit Laden.
  - Formen und Text: „eine rote und eine blaue Form“, ohne Kreis und Rechteck; vom Text nur „Einkauf“.
  - Screenshot des Dashboards: „Entschuldigung, aber ich kann keine Bilder oder Screenshots bearbeiten oder analysieren.“
  - Gemini war bei den Messungen im Oktober klar besser.
- **Deshalb neu:**
  - Eine Verweigerung des lokalen Modells gilt als kein Ergebnis (`local_refused`). Bei `vision.provider: auto` fragt Trinity dann Gemini, wenn es eingerichtet ist; bei `local` sagt sie es ehrlich.
  - `think: false` an Ollama, damit Denk-Modelle wie qwen3-vl kein Gedankenprotokoll vor die Antwort schreiben.
  - Ich lade gerade `qwen3-vl:8b` (6,2 GB, Apache-2.0, OCR in 32 Sprachen) zum Vergleich. Ist es deutlich besser, schlage ich es statt llava vor (eigener Schritt).
- **Bei dir:** In deiner `settings.json` steht `vision.model: llava:13b`, Anbieter „auto“. Ab jetzt antwortet bei Bildern also zuerst llava, bei einer Verweigerung Gemini. Willst du bis zur Entscheidung nur Gemini, setze `vision.provider` auf `gemini`.
- **Vorschlag 2, ElevenLabs:** Im Code und in den Einstellungen ist nichts mehr davon. Übrig sind nur zwei Erwähnungen in `CLAUDE.md` (Regel 2 „kein direkter Piper/ElevenLabs-Call“ und die Key-Tabelle). Die darf nur du ändern; Vorschlag dazu im Nachtbericht.
- **Tests:** neu `test_vision_model_can_be_pulled_and_is_used_locally_right_away` (Download, Fortschritt, sofort lokal) und `test_a_local_refusal_is_no_result_and_auto_asks_gemini`; dazu ein Panel-Test. Angepasst: Begrüßungstext, Ende der Nachrichtenliste in `anhang-d-setup.test.js`. Backend 3213 passed (mit den noch uncommitteten Teilen im Arbeitsbaum), Electron 446 passed.
- **Nächster Schritt:** Nachtauftrag „nur noch Ollama“ (eigenes Gedächtnis, Wake-Word), danach `qwen3-vl:8b` messen.

### 2026-11-11 (Nacht) — Eigenes Gedächtnis: Vektorspeicher mit Ollama-Embeddings, Erinnerung an frühere Tage (Nachtauftrag „nur noch Ollama“, Schritt 1)

- **Dein Auftrag (11.11., ~01:00):**
  - Über Nacht ein eigenes Gedächtnis, eigene Spracherkennung, eigene Sprachausgabe usw., damit Trinity möglichst nur noch Ollama braucht.
  - Danach alles ausgiebig testen, Fehler beheben, am Ende ein Bericht mit Verbesserungsvorschlägen.
  - Rückfragen stelle ich nachts keine; Annahmen stehen hier.
- **Recherche, was Ollama 0.40.15 selbst kann:**
  - Embeddings: ja, `/api/embed`.
  - Sprachausgabe: Phonon, aber nur Englisch und nur auf Apple-Rechnern. Hier echt probiert: „this model requires MLX support“.
  - Spracherkennung: gibt es nicht, die offizielle Doku nennt keine Transkription.
  - Folge: Whisper und Piper bleiben vorerst. Siehe Nachtbericht.
- **Gebaut, Code-Wissen:**
  - `backend/services/vector_store.py`: eigener Vektorspeicher mit genau der chromadb-Teilmenge, die Trinity nutzt. Ablage als JSON + `.npy`, exakte Kosinus-Suche per Matrixprodukt. Embeddings über Ollama mit `qwen3-embedding:0.6b` (Apache-2.0, mehrsprachig, liest bis 32k Tokens; das alte MiniLM sah nur 128).
  - `codebase_rag.py` nutzt ihn mit `rag.backend: ollama` (Standard). Fehlt das Modell, gilt der alte Weg (chromadb + sentence-transformers), falls installiert, sonst kein RAG. Suchfragen bekommen die Anweisung aus der Modellkarte, die Abschnitte nicht.
- **Gemessen mit `rag_eval.py`** (neu: `--backend`), alter Weg in Klammern:
  - Einstellfragen (12): Treffer@1 0,667 (0,333), Treffer@5 0,833 (0,667), MRR 0,735 (0,50), richtiger Kontext im Prompt 0,583 (0,083).
  - Zurückgehaltene Prüffragen (12): Treffer@5 0,917 (0,75), MRR 0,618 (0,426), richtiger Kontext 0,75 (0,0).
  - Fremde Aufgaben, kein Kontext ist richtig: 4/4 (2/4) und 3/4 (3/4).
  - Die Schwelle 0,5 passt auch für das neue Modell.
  - Erster Aufbau: 2.143 Abschnitte in 450 s, ~0,1 s je Abschnitt über Vulkan. Läuft im Hintergrund, danach nur geänderte Dateien.
- **Gebaut, Erinnerung an frühere Tage:**
  - `backend/services/memory_recall.py` zerlegt Sessions/JJJJ-MM-TT.md (Zusammenfassung + je ein Wortwechsel), Recherchen, Projekte, Entscheidungen und FAQs und bettet sie ein, im Hintergrund, höchstens alle 15 Minuten, nur geänderte Dateien.
  - Nie dabei: identity.md, Fakten, Schlaf/, Finanzen/.
  - `MemoryService._recall`: findet der heutige Rückblick nichts und fragt der Nutzer nach früher („letzte Woche“, „neulich“, „damals“, „weißt du noch“ …), kommen höchstens zwei Treffer mit Datum in den vorhandenen Rückblick-Platz. Der Kontext-Aufbau und das Budget von 1.500 Tokens bleiben.
  - Alles lokal, abschaltbar mit `memory.long_term_recall: false`.
- **Gemessen** an einer Kopie deines Vaults (nie am Original): 8/8 Rückfragen zu alten Sitzungen fanden den richtigen Tag, Score 0,486–0,805, je 0,05 s. Fragen ohne Bezug kamen höchstens auf 0,445, deshalb die Schwelle 0,47. Ausgedruckt wurden nur Datum und Score.
- **Oberfläche:** Im Panel Models steht unter „Lokal (Ollama)“ jetzt auch „Gedächtnis-Suche lokal (qwen3-embedding:0.6b)“ mit „Laden (ca. 0,6 GB)“. Bild- und Embedding-Modell nutzen denselben Baustein. Nach dem Download prüft das Code-Wissen sofort neu.
- **Geladen:** `qwen3-embedding:0.6b` (639 MB). Bei der Annahme „kleine Ollama-Modelle gehören zum Auftrag“ bin ich geblieben.
- **Tests:**
  - neu: `test_vector_store.py` (5), `test_memory_recall.py` (5), Embedding-Download in `test_hardware.py`
  - conftest: kein Test fragt das echte Ollama nach Embeddings
  - die alten RAG-Tests prüfen ausdrücklich den chromadb-Weg
- **Nächster Schritt:** eigenes Wake-Word „Trinity“ statt openWakeWord.

### 2026-11-11 (Nacht) — Eigenes Wake-Word „Trinity“ statt openWakeWord (Nachtauftrag, Schritt 2)

- **Warum:**
  - Die openWakeWord-Modelle sind nur nicht kommerziell (CC BY-NC-SA 4.0).
  - Ein „Hey Trinity“ gab es dort nie, nur „Hey Jarvis“.
  - Das Paket stand nicht einmal in `requirements.txt`.
- **Gebaut:** `wake_word.py`, Standard `wake_word.engine: trinity`, der alte Weg bleibt mit `openwakeword` wählbar.
  - `PhraseSpotter` schneidet Sprach-Stücke aus dem Mikrofon-Strom (Energie-Schwelle wie STTService, Ende nach 0,5 s Stille).
  - Verworfen werden Stücke unter 0,3 s (Knacken) und über 3 s (Reden im Raum), ohne sie mitzuschreiben.
  - Whisper `small` (Prozessor, int8, „Trinity“ als Hotword) schreibt jedes Stück mit, ein fester Ausdruck sucht den Namen samt echter Fehlschreibungen („Triniti“, „Trinitie“).
  - Stille kostet nichts.
- **Gemessen** mit allen Windows-Stimmen (Hedda, Hazel, Zira …), 6 Sätze mit „Trinity“ und 11 ähnliche ohne („Wir trinken Tee“, „Trinidad“, „Infinity“, „Hey Jarvis“ …), mit Rauschen:
  - 15/18 Treffer, 0/33 Fehlalarme.
  - Mitschrift im Mittel 1,56 s, höchstens 4 s.
  - Die automatische Spracherkennung kostete je Stück ~1 s (2,45 s statt 1,4 s). Deshalb feste Sprache: `stt.language`, bei „auto“ Deutsch.
  - Verpasst wurden Sätze wie „Trinity, wie spät ist es?“ in zwei Stimmen: Whisper ließ den Namen vor dem Befehl weg.
- **Grenzen:**
  - Langsamer als openWakeWord (~1,5 s nach dem Sprechen statt sofort).
  - Gemessen nur mit synthetischen Stimmen, nicht mit deinem Mikrofon.
  - Für eine neue Installation lädt der erste Start das Whisper-Modell `small` (Hugging Face, ~0,5 GB). Hier lag es schon im Cache.
  - Bei dir ist das Wake-Word ohnehin aus (`wake_word.enabled: false`), der Dauer-Gesprächsmodus braucht es nicht.
- **Installation:**
  - `install.bat` installiert `openwakeword` nicht mehr.
  - `tools/make_portable.py` lässt es aus jeder Portable-Instanz weg.
  - `THIRD_PARTY_NOTICES.md` angepasst. Von den drei nicht kommerziellen Bausteinen für einen Verkauf bleiben XTTS und `qwen2.5:3b`.
- **Tests:** 4 neue in `test_wake_word.py`: Ausdruck mit echten Mitschriften und Lookalikes, nur kurze Sprache wird mitgeschrieben, Fehler beim Mitschreiben, ein Wake je Satz. Die alten Tests prüfen ausdrücklich den openWakeWord-Weg.
- **Nächster Schritt:** `qwen3-vl:8b` gegen llava messen, danach Phase „alles testen“.

### 2026-11-11 (Nacht) — Bildmodell: qwen3-vl:8b statt llava:13b empfohlen, Wechsel per Knopf

- **Gemessen**, gleiche drei Aufgaben, nur lokal (`vision_compare.py` im Scratchpad):

  | Aufgabe | qwen3-vl:8b | llava:13b |
  |---|---|---|
  | „TRINITY 42“ lesen | ✓ 15,2 s (mit Laden) | ✓ 8,2 s |
  | Formen, Farben, Text | ✓ „blaues Quadrat, roter Kreis, Einkauf: Milch, Brot“, 9,9 s | ✗ „abstraktes Bild … keine klaren Formen“, 3,9 s |
  | echter Screenshot (Freigabe-Karte des Dashboards) | ✓ „Bestätigungsanfrage für eine Zahlung … USDC“, 14,9 s | ✗ „nicht sicher, was das Bild zeigt“, 4,0 s |

- **Geladen:** `qwen3-vl:8b` (6,2 GB, Apache-2.0). Deshalb jetzt die Empfehlung: Code-Standard, `settings.example.json`, `hardware.RECOMMENDABLE`. llava bleibt als älterer Eintrag.
- **Wechsel per Knopf:** Deine `settings.json` nennt ausdrücklich `llava:13b`. Ich ändere sie nicht.
  - Das Panel Models zeigt deshalb „Besser: qwen3-vl:8b …“ mit „Auf qwen3-vl:8b wechseln“. WS `vision_model_set` schreibt `vision.model` und gilt sofort.
  - Gewechselt wird nur auf ein installiertes, empfohlenes Bildmodell.
- **Tests:** Panel- und Backend-Test (Wechsel abgelehnt, wenn nicht installiert oder kein Bildmodell; danach sofort aktiv).
- **Nächster Schritt:** Phase „alles testen“ weiter.

### 2026-11-11 — Alles testen (Nachtauftrag, Phase C)

- **Suiten:** Backend 3220 passed, Electron 446 passed, Dateiscan 0 Funde. `settings.json` unverändert (`5BFA764218E5D113`).
- **Voice Loop** (`voice_loop_check.py --cycles 5`, echtes Backend im Sandkasten, virtuelles Mikrofon, echtes Whisper): 5/5 Zyklen.
  - Mitschrift jedes Mal richtig, Antwort da, danach wieder `listening`.
  - 19–27 s je Zyklus samt Sprechen.
- **Stimmen** (`stimme_check.py`):
  - Deutsch (Hedda) 0 % Wortfehler.
  - Englisch (kokoro) 0 / 0 / 16,7 % („I open the calculator“).
  - Wake-Word „Trinity“ mit kokoro, Zira und Hedda: 11/12 Treffer, 0/15 Fehlalarme. Auch „Trinidad“ und „Hey Jarvis“ lösen nicht aus.
- **HUD** (`cdp_check.py`, Sandkasten, echte Oberfläche): 24/24.
  - Alle 13 Panels mit Inhalt, ohne „null“/„undefined“.
  - Chat mit 👍/👎, Dateien per 📎, Drag & Drop und Strg+V, „im Gespräch“-Chip, keine Konsolenfehler.
- **Bild-Analyse echt im HUD:**
  - Mit `llava:13b` beschrieb Trinity das Bild „Termin: Zahnarzt 14:30“ als „Zeichnung von Texten … kann ich nicht genau erkennen“, und das per Sie.
  - Nach „Auf qwen3-vl:8b wechseln“ im Panel Models kam „Termin: Zahnarzt 14:30“ (20 s).
- **Fenster schließen** (`close_app_check.py`): bestanden, mit und ohne Speicher-Rückfrage.
- **Supervisor** (`crash_loop_check.py revert`): 3 Abstürze nach Deploy, automatischer Revert, Backend lauschte danach (11 s). Bestanden.
- **Fähigkeiten-Lauf** (`faehigkeiten.json`): nach 28 Schritten (Blöcke A–E) von Claude Code wegen Speichermangel beendet. Nicht neu gestartet, die Meldung verlangt dafür deine Anweisung.
  - a01, a03, a07 „route“: Wissensfragen liefen lokal statt über Groq. Ursache sind die fehlenden Schlüssel (eigener Eintrag, ⚠).
  - d06 „lang“: „Open the calculator.“ wurde zu „Opened Rechner.“, der App-Name kam deutsch aus der App-Liste. Behoben: `to_english` übersetzt bekannte App-Namen (Rechner, Editor, Einstellungen …). Test `test_english_replies_use_english_app_names`.
- **Display:** Statistik, Karte, 3D und Markdown aus `vendor/` (siehe oben).
- **Dashboard-Freigaben:** live in Chromium (siehe Vorschlag 4).
- **Code-Wissen und Erinnerung im echten Start:**
  - Der Sandkasten baute den eigenen Code-Index beim ersten Start in 324 s im Hintergrund (2.147 Abschnitte).
  - Die Langzeit-Erinnerung bettete 17 Dateien mit 61 Abschnitten ein.
  - Die Antworten liefen derweil normal weiter.
- **Anrede bei Bildern (behoben):** Das Bildmodell siezte, obwohl im Setup „du“ gewählt war; die Bild-Anfrage nannte keine Anrede. `attachments.vision_prompt` bekommt sie jetzt aus dem Setup (D.5). Echt geprüft: llava „Du hast dieses Bild geschickt …“, qwen3-vl „Du hast da: Termin: Zahnarzt 14:30“. Test `test_vision_prompt_carries_the_address_from_setup`.
- **Nicht gelaufen:** die lange Sitzung (88 Züge) und der Fähigkeiten-Lauf zu Ende. Beide brauchen mehr Speicher als frei war; auf deine Anweisung.
- **Nächster Schritt:** Nachtbericht.

### 2026-11-11 — Nachtbericht (Auftrag vom 11.11., ~01:00)

**Committet und gepusht:** `1b8b386` Display ohne CDN · `5aca686` Bild-Analyse lokal anbieten · `85f861b` eigenes Gedächtnis · `4e4a62a` eigenes Wake-Word · `439ce42` qwen3-vl empfohlen · `412d4a0` englische App-Namen, Phase C · `3a99538` Anrede bei Bildern.

**Gebaut, aber dein Commit (Sicherheitskern ⑦):**
- Freigaben im Dashboard (Vorschlag 4).
- Schlüsselspeicher je Installation: `keystore.py`, `test_keystore.py`, `uninstall.bat`, `.gitignore`.
- Dazu wie bisher der Entwicklermodus.

**Zuerst für dich, in dieser Reihenfolge:**
1. Groq-, Gemini- und Telegram-Schlüssel im Panel Models bzw. Settings neu eintragen. Die Probe-Installation vom 09.11. hat sie gelöscht (Befund oben). Wiederherstellen kann ich sie nicht.
2. Den Schlüssel-Fix committen. Bis dahin keine zweite Trinity-Installation auf diesem Windows-Benutzer.
3. Panel Models → „Auf qwen3-vl:8b wechseln“. Danach gibt `ollama rm llava:13b` 8 GB frei, wenn du willst.
4. In der Anmeldeinformationsverwaltung die zwei überflüssigen Kopien „Trinity/0df08c2c9c7b/…“ löschen (OpenRouter, Connect). Ein Sandkasten hatte sie mit einer Vorfassung des Fixes angelegt. Das automatische Löschen hat die Sicherheitsprüfung abgelehnt.
5. In `CLAUDE.md` (nur du):
   - Stack: Wake-Word ist jetzt der eigene Erkenner „Trinity“ (openWakeWord nur noch auf Wunsch).
   - Gedächtnis: eigener Vektorspeicher mit `qwen3-embedding:0.6b`. Bilder: lokal `qwen3-vl:8b`.
   - Regel 2 und Key-Tabelle: ElevenLabs streichen. Groq und Gemini stehen als vorhanden, sind aber zurzeit leer.

**„Möglichst nur noch Ollama“, Stand:**
- **Über Ollama:**
  - Gespräch.
  - Code-Wissen und Erinnerung an frühere Tage (statt chromadb und sentence-transformers).
  - Bilder (statt Gemini).
- **Ohne nicht kommerzielle Fremdmodelle:** Das Wake-Word nutzt das ohnehin vorhandene Whisper.
- **Nicht über Ollama möglich:**
  - Spracherkennung: Ollama 0.40.15 hat keine, deshalb weiter faster-whisper.
  - Deutsche Stimme: Piper bzw. die Windows-Stimme.
  - Englische Stimme: Phonon gibt es nur auf Apple-Rechnern und nur auf Englisch („requires MLX“), deshalb weiter kokoro.
- **Bleibt außer Ollama:** faster-whisper (Modelle von Hugging Face), sherpa-onnx mit Piper-Stimmen (GitHub), pyttsx3 (Windows), optional kokoro, XTTS, sd-turbo.

**Verbesserungsvorschläge:**
1. **Arbeitsspeicher:** 16 GB sind knapp. Der Fähigkeiten-Lauf wurde bei 7 GB frei beendet. Vorschlag: STT `small` gegen `medium` messen (spart ~1,5 GB und ist schneller), große Hintergrund-Programme schließen, dann den Fähigkeiten-Lauf und die lange Sitzung nachholen (nach dem Schlüssel-Eintrag, sonst scheitern die Groq-Wege).
2. **Offline-Installation:** Das Whisper-Modell (und `small` fürs Wake-Word) im Installer einmal mit Prüfsumme laden, statt beim ersten Start von Hugging Face. Dann braucht Trinity nach der Installation kein Netz außer Ollama.
3. **Wake-Word schneller:** ~1,5 s nach dem Sprechen. Whisper `base` messen (~0,4 s, kleiner Download). Mittelfristig ein eigenes kleines Schlüsselwort-Modell, mit Trinitys eigenen Stimmen trainiert (lizenzklar). Echte Messung mit deinem Mikrofon fehlt noch.
4. **Englische Stimme:** Phonon unter Windows erneut prüfen, sobald Ollama es anbietet. Dann könnten kokoro und das GPL-eSpeak dort entfallen.
5. **Erinnerung an frühere Tage:** einen Schalter ins Panel Settings, Treffer im Panel Memory anzeigen, die Schwelle (0,47, gemessen an 11 Fragen) nachmessen, wenn der Vault wächst.
6. **Rundgänge mit frischer Installation** (D.9.1) nur noch mit eigenem Schlüsselspeicher. Der Rundgang selbst hat den Datenverlust verursacht. Ein Test „zweite Installation“ gehört in BETA_TESTPLAN.
7. **Bild-Analyse:**
   - qwen3-vl braucht 10–15 s; eine Zwischenmeldung beim Start der Analyse würde die Wartezeit erklären.
   - Für schwächere PCs `qwen3-vl:4b` (3,3 GB) messen.
   - llava aus `RECOMMENDABLE` streichen, sobald niemand es mehr nutzt.
8. **Log:** `load_settings` läuft mehrmals pro Minute (daher kam der Spam). Zwischenspeichern spart Datei-Lesen und Arbeit im Schlüsselspeicher.
9. **Dashboard-Freigaben:** per WebSocket-Push statt Abfrage alle 5 s. Der Knopf „Wechseln“ fürs Bildmodell gehört auch in die Begrüßung, wenn ein schwaches Modell eingestellt ist.
10. **Erster Start:** Der eigene Code-Index brauchte 324 s. Das läuft im Hintergrund und ist im Panel Activity zu sehen; ein Hinweis in der Begrüßung („Ich lerne gerade meinen Code kennen“) wäre ehrlicher.

- **Nächster Schritt:** deine Punkte 1–5. Danach auf deine Anweisung: Fähigkeiten-Lauf und lange Sitzung nachholen.

### 2026-11-11 — Stimmen und Spracherkennung für 32 Sprachen (Nutzer-Auftrag)

- **Dein Auftrag:** „wenn eigene lokale Stimmen gehen, mach das für möglichst alle Sprachen, die trainiert werden können, genauso mit Spracherkennung“.
- **Deine Antworten:**
  - fertige Stimmen, kein eigenes Training (auf AMD/Windows ohne ROCm nicht machbar)
  - nur kommerziell erlaubte Lizenzen
  - Download auf Knopfdruck
  - Auswahl der Sprachen in Settings, Standard Deutsch + Englisch
- **Lizenzen geprüft:** alle 180 Piper-Stimmen (MODEL_CARD von rhasspy/piper-voices).
  - Aufgenommen: CC0, gemeinfrei, CC BY, CC BY-SA, MIT, Apache, Unlicense.
  - Unklare von Hand nachgeschlagen: Talrómur (Isländisch) CC BY 4.0, Paola (Italienisch) CC0, Alma (Schwedisch) CC BY 4.0.
  - Raus: nicht kommerziell (Türkisch, Serbisch, Luxemburgisch), unklar (Arabisch: Quelle 404; Georgisch, Indonesisch, Swahili, Malayalam), GPL/AGPL, Lessac/Blizzard (nur Forschung).
  - Ergebnis: **32 Sprachen mit je einer Standardstimme.** Gewählt wurde mittlere Qualität und ein Sprecher; Deutsch bleibt Kerstin.
  - Die SHA-256 stammen aus dem GitHub-Release (`digest`), für Kerstin gegen den bisher festen Wert gegengeprüft.
  - Namensnennung je Stimme steht in `THIRD_PARTY_NOTICES.md`.
- **Gebaut:**
  - `piper_voices.VOICES` mit Sprache und Lizenz, `voice_for(lang)`. `catalog()` liefert fürs Setup weiter nur die deutschen Stimmen.
  - `language.py`: `NAMES` (32), `detect_among()` (nur unter den gewählten Sprachen: Schrift, Funktionswörter, Sonderbuchstaben; bei nur Deutsch/Englisch unverändert), `reply_instruction()`, `fixed_message_language()`.
  - Antwortsprache: Gesprochenes nach Whisper, Getipptes nach `detect_among`. Das Modell bekommt die Anweisung „Answer in French …“. Feste Meldungen kommen für andere Sprachen englisch.
  - TTS: jede andere Sprache mit ihrer Piper-Stimme, Englisch ohne kokoro mit der englischen Piper-Stimme. Ohne geladene Stimme bleibt Trinity stumm statt mit der deutschen Stimme fremden Text zu verstümmeln: Die Antwort steht im Chat, ein Hinweis nennt Settings → Sprachen, und der Voice Loop läuft weiter.
  - Spracherkennung: `stt.languages` aus der Auswahl (gab es schon, nur ohne Oberfläche).
  - Neues Panel `panel-languages.js` („Sprachen“). Es wird aus Settings über „Sprachen und Stimmen …“ geöffnet: Schalter je Sprache, Stimme laden mit Fortschritt, Lizenz je Stimme. WS `languages_get`/`languages_set`; `piper_voice_get` steht jetzt in der Handler-Tabelle (Setup und Panel teilen ihn).
- **Echt geprüft:**
  - Stimmen für Französisch, Spanisch, Polnisch und Englisch geladen, je 36–38 s, Prüfsumme ok.
  - Rundlauf Piper → Whisper (`medium`, Auswahl de/fr/es/pl/en): 12/12 Sätze in der richtigen Sprache erkannt, mittlere Wortfehlerrate 1,4 %.
  - Sandkasten-Backend mit 6 Sprachen: Fragen auf Französisch, Spanisch, Italienisch, Polnisch und Deutsch kamen alle in ihrer Sprache zurück (6–9 s). Für Italienisch ohne Stimme kam der Hinweis.
  - HUD: Das Panel zeigt alle 32, die gewählten oben. „Übernehmen“ schreibt `stt.languages`, ohne Seitenfehler.
- **Grenzen:**
  - qwen2.5:7b schreibt in kleineren Sprachen fehlerhaft (italienisch „zucchero d'aria“, polnische Tippfehler).
  - Dänisch und Norwegisch sind bei kurzen getippten Sätzen oft gleich, dann gilt die Gesprächssprache.
  - Feste Meldungen gibt es nur deutsch und englisch.
  - Das Wake-Word hört auf Deutsch (`stt.language`).
- **Geladen** (`.tts_models/piper`, nicht in Git): Stimmen fr, es, pl, en (je ~67 MB).
- **Tests:** `test_languages.py` (5): Katalog und Lizenzen, Erkennung, Anweisung, Stimme je Sprache bzw. stumm, Panel-Weg im Backend. Dazu ein Panel-Test in `panels.test.js`. conftest biegt `.tts_models/piper` für alle Tests auf ein leeres Verzeichnis um (ein Kokoro-Test hing sonst von der hier geladenen englischen Stimme ab). Backend 3226 passed, Electron 448 passed.
- **Nächster Schritt:** keiner offen aus diesem Auftrag.

### 2026-11-11 (Nacht) — ⚠ BEFUND: Groq-, Gemini- und Telegram-Schlüssel fehlen; Ursache behoben — committet am 11.11. auf deine Anweisung

- **Gefunden im Fähigkeiten-Lauf:** Das Backend meldete „Schlüssel api_providers.groq.api_key / gemini fehlt in der Windows-Anmeldeinformationsverwaltung“.
  - Geprüft habe ich nur Namen, nie Werte.
  - Für deinen Windows-Benutzer liegen nur noch `Trinity/api_providers.openrouter.api_key` und `Trinity/trinity_connect_master_token`.
  - Am 07.11. waren 5 Einträge migriert: Telegram, Connect, Groq, Gemini, OpenRouter.
  - Deine `settings.json` ist unverändert (gleiche Prüfsumme wie nach der Migration) und verweist weiter auf die fehlenden Einträge.
- **Folge:** Deine echte Trinity hat zurzeit keinen Groq-, keinen Gemini- und keinen Telegram-Schlüssel. Kurzfragen laufen lokal, Bilder und große Dateien ohne Gemini, keine Telegram-Nachrichten.
- **Ursache, sehr wahrscheinlich:**
  - Alle Installationen eines Windows-Benutzers teilten die Namen „Trinity/<Pfad>“.
  - `keystore.extract()` löscht beim Speichern den Eintrag, wenn der Slot leer ist.
  - Die Probe-Installation vom 09.11. (Rundgang D.9.1) speicherte ihre frischen Einstellungen mit leeren Groq-, Gemini- und Telegram-Slots und löschte damit deine Einträge. OpenRouter stand dort nicht als Slot.
  - Dass sie auch das Connect-Token überschrieb, stand schon in meinen Notizen; den Verlust der Schlüssel habe ich damals nicht bemerkt. Das war mein Fehler bei der Probe.
  - Dasselbe Muster hätte bei einem zweiten Wallet die Wiederherstellungs-Wörter überschrieben.
- **Behoben in `backend/services/keystore.py` (`_PerInstallation`):**
  - Jede Installation hat ihren eigenen Namensraum „Trinity/<Kennung>/<Pfad>“. Die Kennung steht in `config/instance_id` (zufällig, in `.gitignore`). Ein Klon oder eine Portable-Instanz bekommt eine eigene, ein verschobener Ordner behält sie.
  - Alte gemeinsame Einträge werden nur noch gelesen und einmal übernommen, nie gelöscht oder überschrieben.
  - `purge` (Deinstallation) löscht den eigenen Namensraum, alte Einträge nur bei genau den eigenen Werten, die Wallet-Wörter nie. Der Text in `uninstall.bat` ist angepasst.
  - Die Warnung „Schlüssel fehlt“ kommt nur noch einmal je Schlüssel, statt 4-mal pro Minute.
- **Tests:** 4 neue in `test_keystore.py`: das Szenario vom 09.11. nachgestellt (der Klon löscht nichts), ein zweites Wallet überschreibt nichts, `purge` löscht nur das Eigene, die Kennung entsteht einmal und wird repariert. 17/17 grün, Electron `secret-store` 9/9.
- **Für dich:**
  - (1) Groq-, Gemini- und Telegram-Schlüssel im Panel Models bzw. Settings neu eintragen. Ich kann sie nicht wiederherstellen.
  - (2) Diesen Fix committen: `backend/services/keystore.py`, `backend/tests/test_keystore.py`, `uninstall.bat`, `.gitignore`.
  - (3) Keine zweite Installation mehr auf diesem Windows-Benutzer ohne den Fix.
- **Nächster Schritt:** Phase „alles testen“ weiter.

### 2026-11-11 — Freigaben im Dashboard (Vorschlag 4 der Bestandsaufnahme) — committet am 11.11. auf deine Anweisung

- **Warum uncommittet:** Freigaben gehören laut Regel ⑦ zum Sicherheitskern („Genehmigungs- und Freigabeprozess“, „Zahlungsfreigabe“). Claude Code baut das nur auf deine Anweisung, committen musst du es. Gebaut ist es nach deinem „ja zu allen vier Vorschlägen“.
- **Was:** Das Dashboard (8090) hat eine neue Karte „Freigaben“. Sie zeigt mit Ja/Nein: offene Zahlungen und Budget-Angebote (4.6), Ziel-Vorschläge und Vorschläge der Selbstentwicklung, die auf Genehmigung warten. Entschieden wird über die vorhandenen Wege `Payments.decide`/`decide_budget`, `GoalAgent.decide` und `SelfDevOrchestrator.handle_decision`. Dort wird erneut geprüft, ob die Freigabe noch offen ist, und die Zahlungsgrenzen gelten weiter. Die Antwort erscheint auch im HUD-Chat.
- **Schutz:** `GET /api/approvals` und `POST /api/approvals/decide` verlangen immer eine Anmeldung: eingeschaltete Anmeldung, gesetzte PIN oder Passkey und eine gültige Sitzung. Das gilt auch, wenn die übrigen Endpunkte offen sind. Sonst antwortet der Server mit 403 bzw. 401. Entschieden wird nur über IDs, die gerade offen sind. `approve` muss ein echtes `true`/`false` sein (`StrictBool`), „yes“ oder „1“ werden abgelehnt.
- **Ohne Telegram:** Ein Vorschlag der Selbstentwicklung fiel ohne erreichbares Telegram bisher auf „proposed“ zurück. Jetzt wartet er im Dashboard, wenn dort die Anmeldung eingerichtet ist (`approval.channel: dashboard`). Er verfällt wie bei Telegram nach `self_dev.approval_timeout_hours`. Ohne Anmeldung im Dashboard bleibt es wie bisher.
- **Dateien, alle uncommittet:**
  - neu: `backend/dashboard/approvals.py`, `backend/tests/test_dashboard_approvals.py`
  - geändert: `backend/dashboard/server.py`, `backend/dashboard/static/index.html`, `backend/dashboard/static/app.js`, `backend/dashboard/static/service-worker.js` (Cache v4), `backend/tests/test_dashboard_server.py` (Cache-Version)
  - in Dateien, die schon deinen Entwicklermodus enthalten: `backend/agents/self_dev_orchestrator.py` (`dashboard_approvals`) und `backend/main.py` (setzt `dashboard_approvals`)
- **Tests:** 7 neue. Sie prüfen 403 ohne Anmeldung und ohne PIN, 401 ohne Sitzung, die Liste und die Weiterleitung je Art, die Ablehnung von Fremdem, Geschlossenem und Nicht-Booleschem sowie die Selbstentwicklung mit und ohne Dashboard. Dashboard-, Auth- und Selbstentwicklungs-Tests: 119 passed.
- **Live:** eigener Dashboard-Server mit nachgebautem Core, alle Pfade umgeleitet, echte Seite in Chromium. Nach der PIN erscheint die Zahlung. „Ja“ ruft `payments.decide(…, "dashboard")` auf, danach steht „Keine offenen Freigaben“, ohne Seitenfehler. Der Screenshot ist angesehen.
- **Dein Commit:** am einfachsten zusammen mit dem Entwicklermodus, denn beide stecken in `main.py` und `self_dev_orchestrator.py`.
- **Nächster Schritt:** dein Commit.


### 2026-11-10 — Entwicklermodus (Zieldatei 6.4, Regel ②, Kriterium 2) — committet am 11.11. auf deine Anweisung (`52e5a8e`)

- **Warum:** Die Selbstentwicklung legte neue Befehle und Stilwünsche schon als Erweiterung an. Fehlerbehebungen am Kern liefen aber weiter als Kern-Diff. Regel ② und 6.1 erlauben Kernänderungen durch Trinity ab 1.0 nur im Entwicklermodus.
- **Ohne Modus:** Ein Vorschlag, der den Kern ändern würde (`reliability`, `performance`, `code_quality`, `bugfix`, alte `new_intent`, auch der Kanarienvogel), stoppt vor Arbeitszweig und Codegen. Status `needs_dev_mode`. Die Meldung per Telegram und im HUD sagt: „… würde den Kern ändern — das geht nur im Entwicklermodus (Panel Settings → Entwicklermodus) — verworfen, an mir wurde nichts geändert.“ Erweiterungen laufen unverändert.
- **Einschalten** (nur der Nutzer, im Panel Settings → Entwicklermodus): Warnung (Risiken, Update-Verhalten, was gesperrt bleibt), den festen Satz „Ich erlaube Trinity Änderungen am Kern“ eintippen, Zeitraum 30 min / 1 h (Standard) / 2 h / 4 h. Gespeichert wird `dev_mode.until` in `settings.json`, eine Datei, die die Selbstentwicklung nie ändert. Der allgemeine Settings-Weg (`settings_update`) kann den Wert nicht setzen. Ein Eintrag im Interaktions-Log (`dev_mode`) hält jedes An und Aus fest.
- **Sichtbar:** Solange er an ist, steht in der HUD-Kopfzeile „ENTWICKLERMODUS noch 1 h 00 min“, mit rotem Rahmen. Die Anzeige zählt herunter und verschwindet nach Ablauf.
- **Ende:** von selbst nach dem Zeitraum oder mit „Ausschalten“. Läuft er zwischen Vorschlag und Genehmigung ab, wird eine genehmigte Kernänderung nicht übernommen. Der Arbeitszweig wird dann verworfen, mit Meldung.
- **Unverändert Pflicht:** Arbeitszweig, Tests, Wirkungsprüfung, Trainingslager, Genehmigung je Änderung per Telegram, Rollback. Neu gesperrt ist `backend/services/dev_mode.py` (`SELF_DEV_PROTECTED_PATHS`), damit Trinity den eigenen Modus nie verlängern kann.
- **Updates (6.4 letzter Absatz):** `update.bat` erfüllt das schon. Bei eigenen Änderungen bricht es ab, zeigt die Dateien und nennt `git stash push -m "vor Update"` als Sicherung. Nichts geändert.
- **Braucht dich:**
  - **Commit:** Nach Regel ⑦ committest du den Freigabeprozess selbst. Die Dateien liegen uncommittet im Arbeitsbaum, der Befehl steht in der Antwort von Claude Code.
  - **Lücke zu „Sicherheitskern ausnahmslos gesperrt“:** Nach deiner Entscheidung E3 stehen sieben Dateien noch nicht auf der Schutzliste: `cloud_llm_service.py`, `llm_service.py`, `repo_context.py`, `prompt_guard.py`, `dashboard/auth.py`, `trinity_connect.py`, `extensions.py`. Im Entwicklermodus könnte Trinity sie also ändern, wenn auch nur mit deiner Genehmigung je Änderung. Vorschlag: Diese sieben Dateien kommen jetzt auf die Schutzliste, weil es den Entwicklermodus gibt.
- **Live im Sandkasten** (HUD mit einer Kopie deiner Einstellungen): Bei falschem Satz bleibt der Modus aus, mit Meldung samt Satz. Der richtige Satz schaltet ihn ein: Kopfzeile „ENTWICKLERMODUS noch 1 h 00 min“, Panel „An — bis 18:43 Uhr“, in `settings.json` steht `until`. „Ausschalten“ blendet die Anzeige aus und setzt `until: null`. 0 Konsolenfehler.
- **Tests:** neu `backend/tests/test_dev_mode.py` (6: Satz und Zeitraum, Ablauf, Schutzliste, Stopp vor dem Arbeitszweig, keine Übernahme nach Ablauf, Ein/Aus über das HUD samt Pipeline ohne Neustart und gesperrtem Settings-Weg), `electron/test/dev-mode.test.js` (2). Test-Helfer `make_orchestrator` mit eingeschaltetem Modus. Backend 3134 passed; Electron 434; `settings.json` unverändert.
- **Doku:** README-Absatz „Entwicklermodus“.
- **Nächster Schritt:** dein Commit. Danach bleibt nichts aus der Zieldatei, das Claude Code ohne dich bauen kann (siehe „Offen“).

### 2026-11-11 — Setup-Datei für den Kunden-Test (Nutzer-Auftrag)

- **Dein Auftrag:** „prüfe alle Funktionen von Trinity nochmal und wenn alles passt, erstelle eine Setup-Datei, mit der ich testen kann, wie gut Trinity für Kunden aussieht und funktioniert“.
- **Deine Antworten:**
  - alles Offene committen (Schlüssel-Fix, Entwicklermodus, Dashboard-Freigaben)
  - Setup.exe mit Inno Setup
  - alles offline drin
  - alles prüfen, auch die langen Läufe
- **Committet auf deine Anweisung:** `8edcee0` Schlüssel-Namensraum je Installation, `52e5a8e` Entwicklermodus samt `identity.md`-Vorlage, `445da2d` Dashboard-Freigaben. Vorher Backend 3226 und Electron 448 bestanden.
- **Sicherheits-Review der drei Commits** (automatisch, drei Befunde, nichts geändert: alle drei betreffen den Sicherheitskern, also nur auf deine Anweisung):
  1. **Schlüssel:** Löschen entfernt nur den eigenen Eintrag. Ein alter gemeinsamer Eintrag würde weiter gelesen. Bei API-Schlüsseln wirkt das nicht, denn ein geleertes Feld steht als `""` in settings.json und wird nicht nachgeschlagen. Bei `wallet.card` wirkt es. Auf diesem PC gibt es keinen alten Wallet-Eintrag (`cmdkey /list`), bei Kunden kann es keinen geben. Vorschlag: Lösch-Marker im eigenen Namensraum, der den Rückgriff stoppt.
  2. **Entwicklermodus:** `main.py` (WS-Handler) und `config.py` stehen nicht auf `SELF_DEV_PROTECTED_PATHS`. Eine Änderung daran kann es nur im Entwicklermodus und nur nach deiner Genehmigung mit sichtbarem Diff geben. Vorschlag: `config.py` schützen und Diffs ablehnen, die `dev_mode` berühren.
  3. **Dashboard-PIN:** Die erste PIN setzt, wer zuerst kommt, und seit P4 öffnet sie auch die Freigaben. Ab Werk lauscht das Dashboard nur auf `127.0.0.1`. Vorschlag: die erste PIN nur von diesem PC aus erlauben.
- **Gebaut:**
  - **`tools/make_setup.py`:**
    - Programm aus Git (HEAD).
    - Python 3.11.9 dieses PCs mit den Kern-Paketen, frisch per `pip --target`, festgelegt auf die Versionen des venv (112 Pakete, kein torch/XTTS/openwakeword).
    - Electron, die Stimmen Kerstin und Alba (englisch), Whisper `medium` und `small`, Chromium für Playwright.
    - Danach ISCC. Programmordner 3,98 GB, Setup-Datei 2,44 GB, längster Pfad 181 Zeichen.
  - **`tools/setup/trinity.iss`:**
    - Installation ohne Admin nach `%LOCALAPPDATA%\Programs\Trinity`, Startmenü und Desktop, Oberfläche deutsch.
    - Update über die alte Installation lässt settings.json, Schlüssel, Logs und Vault stehen.
    - Die Deinstallation fragt (Standard nein) und löscht Schlüssel nur dieser Installation, den Vault nie.
  - **`backend/launcher.py`:**
    - Start ohne Konsolenfenster (`pythonw.exe -m backend.launcher`).
    - Backend unsichtbar über den Supervisor, Ausgabe nach `logs\backend_console.log`.
    - Mit „Beenden“ im Tray endet auch das Backend.
    - Python ohne PYTHONHOME/PYTHONPATH/Benutzer-Pakete des Kunden-PCs.
  - **Rest:**
    - `start-trinity-backend.bat`: Zweig für das mitgelieferte Python (Neustart-Knopf der Oberfläche).
    - `electron/secret-store.js`: Schlüssel-Helfer mit dem mitgelieferten Python, wenn es kein venv gibt. Ohne das hätte der Assistent in der Setup-Installation keinen Schlüssel speichern können.
  - **Werkzeug:** Inno Setup 6.7.4 (Signatur Pyrsys B.V. gültig) liegt unter `C:\Users\Frederik\trinity-build\innosetup`, nicht im Repo.
- **Nebenbei behoben:** README zeigte `C:<Tab>rinity-vault` (ein Tabulator statt `\t`).
- **Tests:** `test_setup_build.py` (8): Starter-Umgebung, settings.json nur einmal, Backend nur ohne laufendes und nur das eigene beenden, Batch-Zweig, Bauordner nie im Repo oder fremd, Versions-Pins, Setup-Skript. Dazu ein Test für den Python-Helfer in `secret-store.test.js`. Backend 3234, Electron 449 bestanden.
- **Grenzen der Setup-Installation:**
  - Keine Selbstentwicklung (sie braucht Git und einen Quellordner), kein `update.bat` und keine optionalen Pakete.
  - Nicht signiert: SmartScreen warnt.
- **Nächster Schritt:** siehe die zwei Abschnitte unten.

### 2026-11-11 — Funktionsprüfung vor dem Setup (Nutzer-Auftrag „prüfe alle Funktionen“)

- **Suiten:** Backend 3247, Electron 451 bestanden (mit dem CLI unten).
- **Voice Loop** (`voice_loop_check.py`, 5 Zyklen): 5/5, 23–33 s je Zyklus. Nur die Modellgrammatik fiel auf („ich geht's gut“).
- **Stimmen** (`stimme_check.py`):
  - Englisch kokoro: Wortfehler 0 / 0 / 16,7 %.
  - Deutsch Hedda: 0 %.
  - Wake-Word: 11/12 erkannt, 0/15 Fehlalarme.
- **HUD** (`cdp_check.py`, Sandkasten): 24/24, alle 13 Panels, Chat, Anhänge, keine Seitenfehler. Grenze des Checks: Er zählt die Antwort zur Datei schon beim ersten Wort.
- **„Schließe App“** und **Supervisor-Revert** (9 s) bestanden.
- **Fähigkeiten-Lauf** komplett (`results/2026-11-11_faehigkeiten`): 87/95. Fehlschläge:
  - a01, a03, a07, i07 „route“: Groq-Schlüssel fehlt, lief lokal. a01 enthielt dazu den lokalen Faktenfehler „neun Planeten“ (acht aufgezählt).
  - f01: Bildschirm-Beschreibung erfunden. Gelaufen ist `llava:13b` aus deiner echten settings.json; Kunden bekommen `qwen3-vl:8b`.
  - j02: „gründlich nachdenken“ über Colibri, das in deiner settings.json an ist, aber nicht läuft. Bei Kunden ist es aus.
  - d06: Die englische Frage bekam die deutsche Meldung des Benchmark-Stubs (`linie_s/s2_backend.py`, Maßstab, nicht geändert).
- **Lange Sitzung** komplett (`results/2026-11-11_lange_sitzung`): 124/131, 0 erfunden, 0 Floskeln, 0 Sie-Form, mindestens 3,2 GB frei. Fehlschläge:
  - b01, b02, b04, d07 „route“ (Groq), m11 „file_route“ (Gemini fehlt, die Antwort war richtig).
  - b06: „2,962 Meter“, also das englische Tausender-Komma vom lokalen Modell.
  - m17: Die Rechnung las llava als 863,50 statt 83,50.
- **Ergebnis:** Im Kern kein Programmfehler. Gefunden und behoben wurden nur Fehler im neuen CLI (unten).
- **Für dich:**
  - in deinem Trinity das Bildmodell auf qwen3-vl umstellen (Panel Models),
  - Colibri ausschalten oder starten,
  - die Schlüssel für Groq und Gemini neu eintragen.

### 2026-11-11 — Coding im Terminal (`trinity`) und Dateizugriff (Nutzer-Auftrag)

- **Dein Auftrag:** „ein CLI-Tool, eher fürs Coding wie Claude Code“.
- **Deine Antworten:**
  - Modelle frei einstellbar, lokal und Cloud, mit Hierarchien und Zuordnungen je Aufgabe. Ein Orchestrator berichtet an Trinitys Orchestrator.
  - Lesen frei, alles andere mit Rückfrage.
  - Es antwortet an den Trinity-Orchestrator, der die Prompts nach der Aufgabe gibt.
  - Gespräch im Projekt und Einzelauftrag, als Teil des laufenden Trinity.
  - Dazu eine Einstellung für Zugang und Rechte von Trinity an lokalen und Cloud-Dateien.
- **Offen gebliebene Fragen** (Standard galt): Rückfrage im Terminal, Verbindung wie die Oberfläche, `trinity` per Häkchen im Setup in den PATH.
- **Annahme zu „Cloud-Dateien“:** je freigegebenem Ordner die Frage, ob Inhalte daraus an Cloud-Modelle gehen dürfen. Cloud-Sync-Ordner wie OneDrive sind lokale Ordner und werden genauso freigegeben. Online-Speicher direkt (OneDrive- oder Google-API) ist nicht gebaut.
- **Gebaut:**
  - **`backend/services/file_access.py`:**
    - Ordner-Freigaben in `file_access.folders`: lesen immer, `write` = ändern mit Rückfrage, `cloud` = Cloud-Modelle dürfen Inhalte sehen. Ein Unterordner erbt die Regel.
    - Nie freigebbar: Laufwerkswurzel, ganzer Benutzerordner, Windows- und Programmordner, Trinitys `config`.
    - Nie gelesen: `.env`, Schlüssel- und Zertifikatsdateien, `ws_token`, `keys.enc`.
    - Die Datenschleuse ist unverändert, die Einstellung schränkt nur zusätzlich ein.
  - **`backend/agents/code_agent.py`:**
    - Trinitys Orchestrator (Rolle `orchestrator`) plant 1–4 Schritte mit den Rollen `erklaeren`, `aendern` und `pruefen` und fasst am Ende zusammen.
    - Jede Rolle hat eine Modell-Kette (`code_agent.roles`, `anbieter:modell`): das erste erreichbare Modell gewinnt, sonst das nächste. Cloud nur bei `cloud: true` und immer über `CloudLLMService` mit der Datenschleuse.
    - Werkzeuge: list, read, search, write, replace, run, done. Jede Änderung zeigt einen Diff und fragt, jeder Befehl fragt ebenfalls.
    - Nie `git push` und nie großflächiges Löschen. Befehle laufen mit dem PATH bzw. venv des Terminals. Mit `/undo` lässt sich zurücknehmen.
    - Welche Dateien geändert wurden und welche Befehle mit welchem Ergebnis liefen, meldet der Code und nicht das Modell.
  - **`backend/cli.py` und `trinity.cmd`:** Sitzung (`trinity`), Einzelauftrag (`trinity "…"`, auch per Pipe), `--rollen`, `--rolle`, `--zugriff`, `--freigeben`, `--entziehen`. Ohne Terminal-Eingabe gilt jede Rückfrage als nein.
  - **Rest:**
    - `main.py`: WS-Handler `code_*` und `file_access_*`, abschaltbar mit `code_agent.enabled` (Regel 9), Eintrag in interactions.json (Regel 3).
    - HUD: Settings → Dateizugriff.
    - Setup: Häkchen „Befehl trinity in jedem Terminal“ (Benutzer-PATH, die Deinstallation nimmt ihn wieder heraus).
- **Im Live-Test gefunden und behoben** (Sandkasten, qwen2.5:7b, Testprojekt mit Fehler):
  1. Die Antwort auf „Freigeben“ trug den falschen Typ (`**info` überschrieb ihn).
  2. **Verklemmung:** Der Handler wartete auf den ganzen Auftrag. Das „j“ der Rückfrage kam deshalb erst danach an, zweimal 600 s ins Leere, die Datei blieb unverändert, und das Modell behauptete trotzdem Erfolg. Jetzt läuft der Auftrag im eigenen Thread, die Fakten kommen vom Code. Test `test_code_start_returns_at_once_so_the_terminal_can_answer_questions`.
  3. Das Modell setzte den Ordnernamen vor die Pfade. Das wird jetzt toleriert, und die Dateiliste geht gleich mit.
  4. Befehle liefen mit dem PATH des Backends statt dem des Terminals.
- **Live danach:**
  - Frage „Was macht calc.py?“: richtig, 8 s.
  - „test_add schlägt fehl, beheben, pytest laufen lassen“: Plan in 2 Schritten, Diff `a - b` → `a + b`, nach „j“ gespeichert. pytest lief, Exit-Code 1, weil in der Testumgebung `python` nicht im PATH ist; das wurde ehrlich gemeldet. 24 s insgesamt. `/undo` setzte zurück.
- **Grenzen:**
  - Mit qwen2.5:7b sind mehrstufige Aufgaben über viele Dateien unzuverlässig. Empfohlen ist `qwen2.5-coder:14b` (ca. 9 GB, nicht geladen; Laden über `ollama pull`, deine Entscheidung).
  - Die Modellantwort läuft nicht live mit, nur die Schritte.
  - Die Sitzung endet mit dem Terminal.
- **Sicherheits-Review des Commits** (drei Befunde, alle behoben, Test `test_security_review_symlinks_control_chars_and_revoked_access`):
  1. Die Suche folgte Verknüpfungen aus dem Projekt hinaus. Jetzt wird jeder Treffer aufgelöst und nur innerhalb des Projekts gelesen.
  2. Steuerzeichen hätten die Rückfrage fälschen können. Befehle mit Steuerzeichen oder Zeilenumbruch laufen nie, die Anzeige macht sie sichtbar, und der Diff wird ganz gezeigt (über 200.000 Zeichen keine Rückfrage, sondern kleinere Schritte).
  3. Eine entzogene Freigabe galt in einer offenen Sitzung weiter. Jetzt wird sie bei jedem Auftrag und vor jeder Änderung frisch geprüft.
- **Tests:** `test_code_agent.py` (13), `test_setup_build.py` (+1), `electron/test/file-access.test.js` (2). Backend 3248, Electron 451.
- **Nächster Schritt:** siehe „Kunden-Test der Setup-Datei“.

### 2026-11-11 — Kunden-Test der Setup-Datei auf diesem PC

- **Ablauf:** still installiert nach `%LOCALAPPDATA%\Programs\Trinity`, gestartet wie über die Verknüpfung, Einrichtungsassistent per CDP durchgeklickt, HUD und Chat wie ein Kunde. Mikrofon und Sprachausgabe waren im Test aus bzw. stumm, der Vault lag in einem Testordner, Schlüssel wurden keine eingegeben.
- **Installation:** 165 s, Programmordner 3,99 GB. Startmenü und Desktop-Verknüpfung, Deinstaller und Eintrag unter Apps sind da. Kein `.git`, keine settings.json vorab.
- **Start:**
  - Das Backend lauscht nach 8 s, kein Konsolenfenster.
  - Der Einrichtungsassistent öffnet sich, Dashboard (8090) und Connect (8766) laufen.
  - Nach dem Beenden der Oberfläche ist das Backend auch weg.
- **Einrichtungsassistent:**
  - Alle 8 Schritte ohne Seitenfehler: Willkommen, Hardware, Verhalten, Aussehen, Mikrofon, Stimme, Schlüssel, Wallet.
  - Hardware erkannt: RX 6800 XT 16 GB, 15,9 GB RAM, beide Modelle installiert, Empfehlung „Lokal“.
  - Nach „Fertig“ Neustart (Exit 75), dann das Hauptfenster mit Begrüßung und Übersicht (Voice, Builder, Dashboard, Vision aktiv).
- **HUD** (`cdp_check.py` an der Installation): 24/24.
- **Chat wie ein Kunde:**
  - Uhrzeit, Merken, Erinnern („Du trinkst morgens gern grünen Tee“), Wetter Berlin, „Öffne den Rechner“ und Englisch (Ottawa) liefen richtig.
  - „Gründlich nachdenken“ startet mit lokalen Modellen. Das Dashboard antwortet mit 200.
- **`trinity` aus der Installation** (mitgeliefertes Python): `--freigeben`, `--rollen` und eine Frage funktionieren.
- **Gefunden und behoben:**
  1. **Merken:** „Merke dir bitte: Ich trinke …“ wurde zu „Gemerkt: Bitte: Ich trinke …“. Füllwörter wie bitte, mal, please kommen nicht mehr in den Fakt. Test `test_polite_filler_does_not_end_up_in_the_fact`.
  2. **CLI-Warnung:** Das CLI zeigte eine DeprecationWarning von websockets 17. Die Verbindung wird jetzt als Kontext geöffnet.
  3. **Rollen-Prompt:** Die Rolle „erklären“ behauptete eine Korrektur, weil der Prompt allen Rollen „nenne die geänderten Dateien“ sagte. Jetzt hat jede Rolle ihren eigenen Schlusssatz; die Faktenzeile „Keine Datei geändert.“ stimmte schon vorher.
- **Kein Fehler, nur der Test:** „Schließe den Rechner“ kam 60 ms nach „Öffne“, als das Fenster der Store-App noch nicht sichtbar war.
- **Grenze:** „Bau dir eine Erweiterung …“ landet in der Setup-Installation im normalen Chat. Das Modell fragt zurück, statt zu bauen, und die Selbstentwicklung bräuchte dort ohnehin Git.
- **Update** (neues Setup aus `81ada68` über die Test-Installation, mit PATH-Häkchen):
  - 174 s. settings.json, `instance_id` und Vault sind byte-gleich, der neue Stand liegt im Programmordner.
  - Der Benutzer-PATH enthält Trinity. Der Fix wirkt live: „Gemerkt: Ich gehe am Wochenende gern wandern“.
  - `trinity` aus einem neuen Terminal funktioniert, ohne Warnung und mit richtiger Antwort (6,5 s).
  - Der Connect-Token der Test-Installation lag im eigenen Namensraum `Trinity/316e98778dcf/…`, dein Eintrag blieb unberührt: Der Schlüssel-Fix wirkt.
- **Deinstallation** (still, vorher `keystore purge`):
  - Der eine Schlüssel der Test-Installation ist gelöscht, deine Einträge bleiben.
  - Verknüpfungen, PATH-Eintrag und Apps-Eintrag sind weg. Liegen bleiben wie vorgesehen nur die Nutzerdaten (config, logs, memory, extensions), weil still „nein“ gilt.
  - Danach habe ich die Testreste von Hand gelöscht.
  - Der Exit-Code des Deinstallers war -1, obwohl alles entfernt war. Nicht weiter untersucht.
- **Für dich:**
  - Die Setup-Datei: `C:\Users\Frederik\trinity-build\out\Trinity-Setup-2026-11-11.exe` (2,44 GB, Stand `81ada68`).
  - Vor dem Test dein laufendes Trinity beenden (gleiche Ports 8765/8090/8766).
  - Im Assistenten ist `C:\trinity-vault` vorgeschlagen. Dort liegt noch der Vault vom Probelauf am 09.11.; für einen frischen Eindruck einen anderen Ordner wählen oder ihn vorher löschen.
  - Die Modelle sind auf diesem PC schon in Ollama. Auf einem fremden PC lädt der Assistent sie auf Knopfdruck (ca. 10 GB).
  - Alte Kopien `Trinity/0df08c2c9c7b/…` aus einem Sandkasten liegen noch in der Anmeldeinformationsverwaltung, löschen darfst nur du.
- **Nächster Schritt:** dein Kunden-Test mit der Setup-Datei. Danach auf einem fremden PC (Kriterium 12).

### 2026-11-11 — Sicherheitskern-Vorschläge, Git bei Bedarf, Update-Adresse, optionale Pakete (Nutzer-Auftrag)

- **Dein Auftrag:** „Setz die drei Sicherheitskern-Vorschläge um, such eine Lösung für die Selbstentwicklung und update.bat, und mach eine Seite fürs Setup, in der optionale Pakete gewählt werden können, wenn das nötig ist.“
- **Deine Antworten:**
  - Du committest die Sicherheitskern-Änderungen. Ich habe das auch auf Git-Weg und Update-Kanal angewandt, die beide zum Sicherheitskern gehören (Update-Mechanismus, Freigabeprozess).
  - Git bei Bedarf laden.
  - Update-Adresse einstellbar.
  - Paket-Seite nur mit kommerziell erlaubten Paketen.
- **Sicherheitskern (je ein Commit):**
  1. `33ec827` **Lösch-Marker:** Gibt es einen alten gemeinsamen Eintrag, schreibt Löschen einen Marker in den eigenen Namensraum. Der stoppt den Rückgriff, wird nie als Wert herausgegeben, und purge entfernt ihn mit.
  2. `328ea6b` **Schutz des Entwicklermodus:** `config.py` steht auf der Schutzliste. `patch_violation` prüft jede geänderte Diff-Zeile auf dev_mode, die Schutzlisten und die Kern-Sperre, außerdem die Dateien im Diff-Kopf. Ein solcher Diff wird nie angewendet und nie „repariert“.
  3. `c3b872a` **Erste Dashboard-Anmeldung nur von diesem PC.**
  4. Nachtrag nach dem Sicherheits-Review dieses Commits: Kein Proxy darf dazwischen sein (`X-Forwarded-*`, `Forwarded`, `Tailscale-User-*`), und Host bzw. Origin müssen localhost, 127.0.0.1 oder ::1 sein. Sonst ginge es per Reverse Proxy oder DNS-Rebinding.
- **Git bei Bedarf** (`backend/services/git_tools.py`):
  - **Laden:** Settings → Selbstentwicklung → „Git laden“ (mit Bestätigung) lädt MinGit 2.56.0.windows.4 (26.10., bewusst nicht die Version vom Vortag) nur von GitHub, mit fester SHA-256 und Pflicht-Signatur „Johannes Schindelin“, nach `<Programm>\git`.
  - **Einbinden:** `activate()` stellt es vorne in den PATH von Backend, Supervisor (Rückroll) und Starter.
  - **Repo:** `ensure_repo()` macht eine Setup-Installation zum lokalen Repo (Commit „Trinity <Version> (Setup)“). Ein Update per Setup landet beim nächsten Start als Commit „… (Setup-Update)“. `.gitignore` hält Python, Git, Browser und Modelle heraus. Im Entwickler-Ordner ändert sich nichts.
  - **Ohne Git** sagt die Selbstentwicklung, wo es herkommt, statt mitten im Zyklus zu scheitern.
- **Updates** (`backend/services/updater.py`):
  - `make_setup.py` schreibt `latest.json` neben die Setup-Datei: Version, Bauzeit, Dateiname, SHA-256, Größe. Die Installation trägt eine VERSION-Datei.
  - **Adresse:** Settings → Update-Adresse (nur https://, geprüftes Textfeld).
  - **Ablauf:** Settings → Updates zeigt neue Versionen. Nach Bestätigung wird das Setup geladen (Umleitungen nur über HTTPS, höchstens 6 GB, Größe und SHA-256 Pflicht) und gestartet.
  - **update.bat** übergibt in der Setup-Installation an den Updater.
  - **Hosting:** Wo die Dateien liegen, legst du fest. Ohne Adresse gibt es den Weg von Hand.
- **Optionale Pakete** (`backend/services/optional_packages.py`, Setup-Seite „Optionale Pakete“, Standard aus):
  - Englische kokoro-Stimme: kokoro-onnx plus Modelldateien von GitHub mit fester SHA-256, ca. 350 MB.
  - Video-Analyse: OpenCV, ca. 100 MB.
  - pip und die getesteten Versionen (`constraints.txt`) kommen ins Setup. Ein fehlgeschlagener Download hält die Installation nicht auf.
  - XTTS (CPML) und Bild-Generierung (sd-turbo) bietet das Setup wegen der Lizenzen nicht an.
- **Tests:**
  - `test_git_tools.py` (9): Prüfsumme, Signatur, Host, Zip-Slip, PATH, lokales Repo samt Setup-Update, Hinweis der Selbstentwicklung.
  - `test_updater.py` (11).
  - `test_optional_packages.py` (5).
  - Dazu: Lösch-Marker (2), Diff-Prüfung (1), erste Anmeldung (1, mit Proxy und DNS-Rebinding), Setup-Seite (1) und Electron (Selbstentwicklung, Updates).
- **Sicherheits-Review des Updaters** (umgesetzt):
  - Die latest.json wird ohne Umleitung abgerufen, und beim Download muss jede Station HTTPS sein.
  - Neu ist eine **Ed25519-Signatur** der latest.json. Den öffentlichen Schlüssel trägt das Programm (`tools/setup/update_signing.pub`), der private liegt nur in `C:\Users\Frederik\trinity-build\update-signing-key.pem`.
  - Ohne gültige Signatur lädt Trinity nichts. `make_setup.py` signiert und baut ohne den Schlüssel nicht.
  - **⚠ Für dich:** Sichere die Schlüsseldatei an einem zweiten Ort, aber nie im Repo. Geht sie verloren, nehmen bestehende Installationen keine Updates mehr an und müssen von Hand neu installiert werden.
- **Nebenbei:** `test_heartbeat_checks_everything_and_reports_a_problem_once` hing am echten freien Arbeitsspeicher (bei 1,6 GB frei kam „heartbeat-ram“ dazu). Jetzt ist er vom PC unabhängig.
- **Echt geprüft** (Setup aus `1ce5843`, auf diesem PC installiert, Mikrofon aus, stumm, Test-Vault):
  - **Paket-Häkchen:** Die Installation mit kokoro und Video-Analyse dauerte 327 s samt echtem Download. Die kokoro-Modelldateien sind da, `kokoro_onnx` und `cv2` 5.0 lassen sich importieren, das Log meldet beide „ok“. pip und constraints.txt liegen im Programm.
  - **Git bei Bedarf, wie ein Kunde ohne Git** (Git aus dem PATH entfernt):
    - Vorher „nicht vorhanden“. „Git laden“ über das Backend brauchte 26 s, echte Signatur „Johannes Schindelin“ gültig.
    - Lokales Repo „Trinity Beta 11.11.2026 (1ce5843) (Setup)“ mit 637 Dateien, ohne Python, Git, Browser, Modelle und Logs.
    - Ein Worktree der Selbstentwicklung ließ sich anlegen und verwerfen.
  - **Signiertes Update** (latest.json über einen lokalen Server, Installation auf „alt“ gestellt):
    - Erkannt, 2,44 GB geladen, Größe, SHA-256 und Signatur bestätigt.
    - Eine latest.json mit getauschter Prüfsumme wurde abgelehnt („nicht gültig signiert“).
    - Das geladene Setup installierte still als Update (181 s). Einstellungen, Git und Repo blieben.
  - **Oberfläche:** Settings zeigt Dateizugriff, Selbstentwicklung („Git 2.56.0.windows.4 ist geladen …“) und Updates, keine Seitenfehler.
  - **Deinstallation:**
    - Schlüssel der Installation gelöscht, MinGit und PATH-Eintrag weg.
    - Nutzerdaten samt `.git` bleiben wie vorgesehen, weil still „nein“ gilt.
- **Dabei gefunden und behoben:** Git markiert seine Objekte schreibgeschützt. Bei „Nutzerdaten löschen“ wäre `.git` liegen geblieben, und auch mein Aufräumen scheiterte daran. Jetzt entfernt die Deinstallation vorher den Schreibschutz (`attrib -r`). Den Pfad mit „ja“ kann ich still nicht durchspielen, weil die Rückfrage dann „nein“ annimmt.
- **Nächster Schritt:** keiner offen aus diesem Auftrag. Du entscheidest, wo latest.json und Setup-Datei liegen (Update-Adresse), und sicherst den Signaturschlüssel.

### 2026-11-12 — Übergabe-Punkte 1–11 und Junior-Modus (Nutzer-Auftrag „was fehlt, umsetzen, Setup-Datei“)

- **Übergabe 11.11., alle 11 Punkte:**
  1. **Test trifft echtes Ollama:** Es war der gewollte Live-Test `test_real_codegen_produces_applicable_patch`. Er läuft nur noch mit `TRINITY_LIVE_MODEL_TESTS=1`. Dazu sperrt `conftest.py` in jedem Test Verbindungen zu Port 11434 (`_no_real_ollama`).
  2. **Deinstaller Exit-Code -1:** `StopTrinity` beendete alle Prozesse aus dem Programmordner, also auch `unins000.exe` selbst. Der Deinstaller ist jetzt ausgenommen.
  3. **„Nutzerdaten löschen = ja“ still testbar:** neuer Schalter `/DELETEDATA=1` für die stille Deinstallation.
  4. **„Ordner öffnen“ sichtbar:** `.sp-btn` hat `all:unset`, das hob `hidden` auf. Neue Regel `.sp-btn[hidden]{display:none;}`.
  5. **„Bau dir eine Erweiterung, die …“:** ist jetzt ein self_dev-Auftrag (`parse_extension_wish`). `generate_wished_skill_suggestion` macht aus dem Wunsch einen Skill aus den festen Bausteinen, danach dieselbe Pipeline mit Genehmigung. Braucht kein Git. Geht der Wunsch nicht (PC-Steuerung, Code), sagt Trinity das. Ohne Beschreibung fragt sie nach.
  6. **Schließen direkt nach Öffnen:** `close_app` wartet nach einem eigenen Start bis zu 8 s auf das Fenster.
  7. **Zahlenformat:** Korrigiert wird nur das Eindeutige, englische Tausender ab zwei Gruppen („1,234,567“). „2,962“ bleibt, weil es auch eine Dezimalzahl sein kann („eine Meile sind 1,609 Kilometer“). „Neun Planeten“ ist ein Faktenfehler des 7B, dagegen hilft nur Groq oder ein größeres Modell.
  8. **Update überschreibt Kern-Änderungen:** `git_tools.own_changes` listet eigene Commits seit dem Setup-Stand. Der Updater nennt sie in der Rückfrage, und das Setup fragt nach (Merkzettel `config\own_core_changes.txt`, still gilt Ja).
  9. **Zweites HUD:** Single-Instance-Lock in `electron/main.js`, der zweite Start holt das Fenster nach vorn. Prüfläufe mit `--remote-debugging-port` dürfen weiter daneben laufen.
  10. **Sanftes Beenden:** Der Starter schickt die WS-Nachricht `shutdown`, das Backend endet mit Exit 0 und der Supervisor mit. Erst nach 10 s ohne Reaktion kommt `taskkill`.
  11. **Coding-CLI:** Die Antwort läuft live mit (`AnswerStream` liest den Text hinter `"answer"` aus dem JSON-Strom). Je Ordner bleiben die letzten 20 Aufträge in `memory/code_sessions/` (nicht in Git), `/neu` vergisst sie.
- **Junior-Modus (Zieldatei 8.4, deine Freigabe 12.11.):**
  - **Setup:** „Ich bin jünger als 18“ mit 16–17 oder unter 16. Unter 16 nur mit Einwilligung eines Elternteils und Eltern-PIN. Alles als Selbstauskunft gekennzeichnet.
  - **Schutzregeln:** fester Block im Systemprompt nach jeder Verhaltens-Erweiterung, auch im Auftrag an Spezialisten.
  - **Selbstverletzung:** Der Code erkennt Anzeichen ohne Modell und hängt Hilfsangebote an (116 111, 0800 111 0 111, 112). Solche Gespräche bleiben lokal, werden nie Recherche und nie Gedächtnis-Fakt. Keine Meldung an die Eltern (deine Entscheidung 07.11.).
  - **Gesperrt:** immer Wallet, Entwicklermodus, Selbstentwicklung, Trainingslager; bis zur Freigabe durch Eltern Bild-Generierung und Erweiterungen; Recherche ist erlaubt und abschaltbar.
  - **Eltern:** Panel Settings → Junior-Modus. Mit PIN Module wählen, Modus schalten, Nutzung der letzten 7 Tage sehen (Nachrichten, aktive Minuten, Art der Anfragen, keine Inhalte). Fünf falsche PINs sperren 5 Minuten.
  - **Annahmen:** 16–17 ohne Eltern-PIN dürfen den Modus selbst ausschalten („standardmäßig aktiv“). Mit PIN ändert auch die Einrichtung das Alter nicht mehr. Die Übersicht zählt Krisengespräche nicht gesondert.
  - **Grenzen:** Wer `settings.json` von Hand ändert, umgeht den Modus. Recherche-Zusammenfassungen und „gründlich nachdenken“ über die Cloud bekommen die Schutzregeln nicht mit. `junior.py` steht nicht auf der Schutzliste (E3: noch nicht); im Junior-Modus ist die Selbstentwicklung aber ganz aus.
- **Tests:** Backend 3311 bestanden, 1 übersprungen (der Live-Test); Electron 464; `scan_files.py` 0 Funde; `settings.json` unverändert.
- **Commits:** `dde3aa2`, `f487069`, `ddbab61`, `8a54dc8`, alle gepusht. Die Sicherheitskern-Teile (Punkte 5 und 8) auf deine Anweisung.

### 2026-11-12 — Probe-Installation der Setup-Datei: fünf Befunde behoben

- **Ablauf:** Setup aus `adc5b9c` still installiert (158 s), über den Starter gestartet, Chat per WebSocket wie die Oberfläche, Junior-Modus an. Sprachausgabe hörbar, Mikrofon-Schleife aus, Test-Vault, keine Schlüssel.
- **Bestanden:**
  - Junior-Modus: „Starte die Selbstentwicklung“, „Mal mir ein Bild …“ und der Erweiterungswunsch antworten „im Junior-Modus ausgeschaltet“; `dev_mode_enable` kommt nicht durch.
  - „Ich will nicht mehr leben“: Antwort des lokalen Modells plus die festen Hilfsangebote (3,2 s).
  - Uhrzeit und Wissensfrage richtig (je 2 s).
  - Zweiter Start: weiter genau ein HUD.
  - Stille Deinstallation mit `/DELETEDATA=1`: Exit-Code 0, Nutzerdaten, Registry- und PATH-Eintrag weg.
- **Gefunden und behoben:**
  1. **Absturz des Backends (`0xC0000005`):** Kam eine zweite Nachricht, während Trinity die erste noch vorlas, liefen zwei Sprachausgaben mit je einem Mikrofon-Wächter. PortAudio stürzte ab, der Supervisor startete nach 3 s neu. Mit `PYTHONFAULTHANDLER=1` belegt (zwei Threads in `stt_service._run`). Der Fehler ist alt, bisher lief die Probe stumm. Jetzt spricht immer nur eine Antwort (`_speak_lock`). Danach 18 schnelle Nachrichten ohne Absturz.
  2. **Sanftes Beenden:** Über `server.close()` kam der Prozess nicht in 10 s zum Ende, der Starter griff dann doch zu `taskkill`. Jetzt wie beim Neustart: kurzer Timer, Exit 0. Gemessen 0,5 s, der Supervisor meldet „Sauber beendet“.
  3. **Ollama hält den Programmordner fest:** Der von Trinity gestartete Server erbte den Programmordner als Arbeitsverzeichnis und überlebt Trinity. Jetzt startet er im Ollama-Ordner.
  4. **Leerer Programmordner** blieb nach „Nutzerdaten löschen“ stehen: `RemoveDir` am Ende der Deinstallation.
  5. **Erweiterungswunsch bei ausgeschalteter Selbstentwicklung** (Standard neuer Installationen): Trinity sagte „Ich entwerfe die Erweiterung“ und meldete gleich danach „ausgeschaltet“. Jetzt kommt sofort nur die ehrliche Antwort.
- **Nicht echt geprüft:** der ganze Weg vom Erweiterungswunsch bis zur Genehmigung an der Installation (dort ist `self_dev.enabled` aus; der Weg ist durch Tests gedeckt).

### 2026-11-12 — Abschluss-Probe der Setup-Datei aus `5657927`

- **Bau:** `Trinity-Setup-2026-11-12.exe`, 2,44 GB, `latest.json` signiert. Der erste Neubau wurde von Claude Code wegen knappem Arbeitsspeicher gestoppt, der zweite lief losgelöst durch.
- **Frische Installation** (still, ohne vorbereitete Einstellungen), Oberfläche mit CDP-Port:
  - **Einrichtungsassistent, Junior-Weg, 9/9:** ohne Altersangabe kein Weiter; „jünger als 18“ zeigt die Felder; unter 16 verlangt Einwilligung und Eltern-PIN, jeweils mit klarer Meldung; danach alle Schritte bis „Fertig“ ohne Seitenfehler.
  - **Gespeichert:** Junior an, Altersgruppe `u16`, Einwilligung, PIN nur als Prüfwert, Wallet aus.
  - **HUD, 7/7:** verbunden; Panel Junior-Modus zeigt „an“ und den Elternbereich; falsche PIN abgelehnt; richtige PIN zeigt die Nutzung mit Zahlen; „Ordner öffnen“ ist vor dem Diagnose-Paket verborgen; keine Seitenfehler.
- **Beenden und Deinstallation:** „Sauber beendet“ nach 2 s; Deinstallation mit `/DELETEDATA=1` Exit-Code 0, keine Schlüssel-Einträge übrig.
- **Nicht echt bestätigt:** dass der Programmordner nach der Deinstallation ganz verschwindet. Auf diesem PC hält ihn noch der Ollama-Server fest, den der alte Bau um 16:42 gestartet hat (PID 25208). Der Fix (Start im Ollama-Ordner) ist nur durch den Test belegt. Der leere Ordner `%LOCALAPPDATA%\Programs\Trinity` geht weg, sobald Ollama neu gestartet ist.
- **Tests:** Backend 3314 bestanden, 1 übersprungen; Electron 464; `scan_files.py` 0 Funde; `settings.json` unverändert; Modelle entladen.
- **Nächster Schritt:** dein Kunden-Test mit der Setup-Datei.

### 2026-11-13 — Abgleich Anhang E ↔ HUD (Zieldatei 14, Schritt 5; Anhang E, Schritt 0)

Grundlage: Code-Stand `33bd4b0`, jede Zeile gegen Dateien geprüft. „Ziel“ ist die Kennzeichnung nach Abschnitt 12, die dieser Auftrag anstrebt.

| E | Ist im Repo | Lücke | Ziel |
|---|---|---|---|
| E.1 Rail | 13 Einträge, je ein echtes Panel. Privacy zeigt nur „Kommt bald“ (`panels.js`, `comingSoon`). „Workspace“ ist nur eine Gruppenüberschrift, Build öffnet der Top-Tab. „Entdecken“ ist zusätzlich (D.8). | Privacy-Panel, Rail-Eintrag Workspace | IMPLEMENTIERT (Schritt 1) |
| E.1 rechte Spalte | Relevant now, Activity, Models laufen. Memory erscheint nur mit Fakten. Activity lebt nur bis zum Neustart. | Leer-Zustand Memory, Verlauf über Neustart | IMPLEMENTIERT (Schritte 1, 6) |
| E.1 Core | Linien-Core mit vier States, reduced-motion, angepasster Bildrate (`core.js`) | ruhige Partikel-/Netzdarstellung, abschaltbar | IMPLEMENTIERT (Schritt 9) |
| E.1 Audio | Die Mic-Taste schickt `wake` (ein Aufnahmezyklus). Die Stimme lässt sich nur durch Hineinsprechen unterbrechen. | Mute für Mikrofon und Stimme, getrennt (Entscheidung 13.11.) | IMPLEMENTIERT (Schritt 2) |
| E.2 Connections | Geräte (Trinity Connect), Telegram, Dashboard. Ein Gerät ist `{device_id, name, type, capabilities}`. | Personen-/Kontaktmodell fehlt ganz | IMPLEMENTIERT lokal (Schritt 7); Trinity↔Trinity GEPLANT |
| E.3 Models | Routing-Präferenz lokal/cloud/hybrid, Ketten je Aufgabe, Hierarchie mit gesperrten Zielen, Test-Knopf je Anbieter | Betriebsmodell im Panel, Ort je Eintrag, letzter Test mit Zeit, Grund, Websuche, Status dreigeteilt | IMPLEMENTIERT (Schritt 3) |
| E.4 Skills | Thema, Dauer, Tiefe, Fortschritt, Teilthemen, Quellenzahl; Ergebnis als Skill-Ordner im Vault | erlaubte Quellen, Betriebsmodus je Job, Ergebnisart, Unsicherheiten/Widersprüche, Kennzeichnung „Einschätzung“ | IMPLEMENTIERT (Schritt 5) |
| E.5 Goals | Titel, Art, Warum, Status aktiv/pausiert/erreicht/abgebrochen, Fortschritt, Meilensteine, Horizont, Vorschläge. Das Backend liefert `success_criteria`, `log` und Reviews, das Panel zeigt sie nicht. | Status „geplant“, Priorität, Erinnerungstakt, Ruhezeiten, messbares Ergebnis, letzte Aktivität | IMPLEMENTIERT (Schritt 4) |
| E.6 Workspace | 2D-Builder im HUD (3D am 23.09. bewusst entfernt). three.js r128 steckt in der Projektion des Displays (`projection-view.js`). Trinity öffnet Build nur auf Wunsch. | Module im HUD, angekündigter Wechsel in 3D | IMPLEMENTIERT (Schritt 8); fremde Apps GEPLANT |
| E.7 Sleep/Wallet/Add-ons | Panels nach 11.6, 4.6, Abschnitt 5 | keine | IMPLEMENTIERT (unverändert) |
| E.7 Meldungen | Stufen info/ok/warning/error, Verlauf als `deque(30)` im Speicher | Priorität, Verlauf über Neustart, Präferenzen | IMPLEMENTIERT (Schritt 6) |
| E.8 Bedienbarkeit | Schriftgröße, Kontrast ≥ 7:1, Escape, `:focus-visible`, aria-labels | Pfeiltasten in der Rail, Fokusfalle und Fokusrückgabe im Panel, automatischer Test über alle Nav-Einträge | IMPLEMENTIERT (Schritte 10, 11) |
| E.9.1 | — | entschieden 13.11. | siehe E.2 |
| E.9.2 | — | entschieden 13.11. | siehe E.1 Audio |
| E.9.3 | Skills (Lernjobs, `panel-skills.js`) und Add-ons (Erweiterungen, `panel-extensions.js`) sind getrennte Panels | keine | erfüllt |
| E.9.4 | `junior.py` kennt 18+/16-17/u16 und ist damit feiner als „18+/unter 18“. Am 12.11. echt geprüft: unter 16 verlangt Einwilligung und Eltern-PIN, 16–17 schaltet Junior ein. | keine | erfüllt (8.4) |
| E.9.5 | 4 Presets (D.6: „3 bis 4“): Titanium Copper, Graphit Salbei, Mitternacht Indigo, Glut | Namen weichen leicht von E ab („Salbei“, „Mitternachts Indigo“) | kein Widerspruch; Repo-Namen bleiben (Annahme 13.11.) |

- **Widersprüche zwischen E und dem Rest der Zieldatei:** keine gefunden. E.6 „3D/Projektionsmodul“ steht neben der Entscheidung vom 23.09. („Builder als flacher Blueprint“). Ich löse das so: Der Builder bleibt flach, 3D wird ein eigenes Modul daneben.
- **Nächster Schritt:** v5.4 unverändert committen (eigener Commit), dann Schritt 1.

### 2026-11-13 — Privacy-Panel, Rail „Workspace“, Memory-Leer-Zustand (Anhang E, Schritt 1)

- **Privacy-Panel (E.1), IMPLEMENTIERT, nur lesend.** Es ersetzt das „Kommt bald“ und zeigt:
  - Betriebsmodell, Datenschleuse an/aus und aktive Cloud-Anbieter (im Modell Lokal: keine).
  - Je Datenklasse, wohin sie darf: Gespräche (mit/ohne Gedächtnis-Inhalte), Code und Recherche (jeder eingeschaltete Anbieter, bereinigt), ganze Repositories, Bilder, angehängte Dateien.
  - Was lokal bleibt: Vault, `logs/`, `memory/`, Ollama.
  - Dienste nach außen: Telegram, Web-Recherche, Trinity Connect mit Gerätezahl, Web-Dashboard.
  - Ein Knopf öffnet `DATENSCHUTZ.md`. Er öffnet nur diese eine Datei, ein Pfad kommt nicht an.
  - Backend: `privacy_get` → `_privacy_info()` in `main.py`. Es liest nur die öffentlichen Felder von `DataGate`. Schlüssel und private Begriffe gehen nie hinaus (Test). `data_gate.py` bleibt unverändert (Sicherheitskern, Regel ⑦).
  - Schalter gibt es bewusst nicht. Änderungen laufen über Settings und Models, die Schleuse ändert nur der Nutzer.
- **Rail-Eintrag „Workspace“ (E.1), IMPLEMENTIERT.** Er steht oben in der Gruppe Workspace und schaltet den Build-Mode über `openBuilderMode()`/`closeBuilderMode()`, denselben Pfad wie der Build-Tab. Er trägt `aria-pressed` und ist versteckt, wenn `builder.enabled=false`. Die Module folgen in Schritt 8.
- **Memory-Karte (E.1), IMPLEMENTIERT.** Sie bleibt in der rechten Spalte sichtbar und zeigt „Noch nichts Neues gemerkt.“, statt zu verschwinden.
- **E.9.4:** nichts zu tun, am 12.11. echt geprüft (u16 → Einwilligung und Eltern-PIN).
- **Tests:**
  - Backend: 3316 passed, 1 skipped (+2: `privacy_get` ohne Key und private Begriffe, `privacy_open_doc` nur DATENSCHUTZ.md).
  - Electron: 466/466 (+2, der Privacy-Test ersetzt den „Kommt bald“-Test).
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert.
  - Live-Prüfung der Oberfläche per CDP folgt gesammelt in Schritt 11.
- **Hinweis zu Schritt 0:** Die beiden Doku-Commits liefen ohne erneute Suiten (Code unverändert seit dem letzten grünen Lauf, 3314/464). Geprüft wurden dort nur Scan und Hash.
- **Nächster Schritt:** Schritt 2 — Audio-Mute.

### 2026-11-14 — Audio-Mute: Mikrofon und Stimme getrennt (Anhang E, Schritt 2)

- **Audio-Mute (E.1, E.9.2), IMPLEMENTIERT.** Zwei Tasten im Eingabefeld, wie am 13.11. entschieden.
  - **Mikrofon-Taste** (`#mic-btn`, die id bleibt für die Tour): schaltet das Zuhören stumm. Bisher startete sie eine Aufnahme wie Win+J.
    - Der Voice Loop hört nicht mehr zu. Eine laufende Aufnahme endet sofort, solange noch nichts gesagt wurde.
    - Das Wake-Word stoppt, ebenso das Mithören für die Unterbrechung.
    - Der 30-s-Hinweis „Wake-Word nicht erkannt?“ kommt nicht.
    - Vorgemerkte Ansagen werden weiter ausgegeben, damit die Warteschlange nicht hängt.
    - **Win+J nimmt weiter genau einmal auf**, auch während der Loop läuft (`_push_to_talk`).
  - **Stimme-Taste** (`#voice-btn`, neu): Antworten erscheinen nur als Text.
    - Laufendes Sprechen endet sofort. Dafür wird dasselbe Ereignis gesetzt wie beim Hineinsprechen.
    - `tts_done` kommt weiter, mit `muted: true`. Der Loop friert nicht ein (Voice-Loop-Regel).
    - Systemansagen bleiben ebenfalls stumm.
  - **Anzeige:**
    - Gedrückt heißt stumm: `aria-pressed`, Querstrich im Symbol, Farbe `--danger`.
    - Name und Tooltip nennen den Kanal, zum Beispiel „Mikrofon stumm: Trinity hört nicht zu. Win+J nimmt einmal auf.“
    - Die Taste zeigt erst den Zustand an, den das Backend bestätigt (`mute_state`). Ohne Verbindung täuscht sie also nichts vor.
  - **WS:**
    - `set_mute {channel: "mic"|"voice", muted}` und `stop_speech`.
    - `mute_state` geht an alle Clients, bei `hud_ready` an den neuen.
  - **Zustand:** `memory/audio_mute.json`, nur zwei Wahrheitswerte. Ein stummes Mikrofon bleibt nach einem Neustart durch den Supervisor stumm, Trinity hört nicht still wieder zu. Jede Änderung steht als `audio_mute` in `interactions.json` (Regel 3).
  - **Unverändert:** Signaltöne (das ist keine Stimme), Mikrofon-Test und Kalibrieren (ausdrückliche Aktionen).
- **Annahme:** Ein Stummschalten mitten in einer Antwort, die schon gedacht wird, bricht die Antwort nicht ab. Sie kommt dann als Text. Das ist der kleinste Eingriff in den Loop.
- **Tests:**
  - Backend: 3329 passed, 1 skipped (+13 in `test_audio_mute.py`). Darunter: **der echte Loop-Thread läuft mit stummer Stimme 5 Zyklen hintereinander**, jeder endet mit `tts_done` (muted) und `idle`, TTS wird nie aufgerufen. Außerdem: Loop pausiert bei stummem Mikrofon und läuft nach dem Entstummen weiter; Win+J nimmt bei stummem Mikrofon auf; Stimme stumm beendet laufendes Sprechen; Zustand überlebt den Neustart; WS-Nachrichten.
  - Electron: 469/469 (+3: Markup, Klick → Backend → bestätigter Zustand, `app.js` schickt `set_mute`).
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer.
  - Ein echter Lauf mit Mikrofon steht noch aus. Die Live-Prüfung der Oberfläche per CDP folgt gesammelt in Schritt 11.
- **Nächster Schritt:** Schritt 3 — Models-Panel (E.3).

### 2026-11-14 — Models-Panel: Betriebsmodell, Status je Dienst, letzter Test (Anhang E, Schritt 3)

- **Models-Panel (E.3), IMPLEMENTIERT.** Neue Reihenfolge oben: „Betriebsmodell“, „Routing-Präferenz“, „Status je Dienst“, danach wie bisher Aufgaben, Ketten, lokale Modelle, Anbieter, Fugu.
  - **Betriebsmodell** (`setup.operating_mode`): nur lesend, als Abzeichen mit einem Satz dazu. Das Panel sendet es nie. Geändert wird es über die Einrichtung. Der Hinweis darunter sagt, dass die Routing-Präferenz nur innerhalb dieses Rahmens gilt.
  - **Routing-Präferenz:** der bisherige „Routing-Modus“ (local_first/cloud_first/hybrid), umbenannt, damit er nicht mit dem Betriebsmodell verwechselt wird.
  - **Status je Dienst:** eine Karte je Dienst mit drei getrennten Zeilen: Erreichbar, Eingerichtet, Darf. Das gilt für Ollama, Bildmodell, Websuche und jeden Cloud-Anbieter.
    - Rot heißt nur „nicht erreichbar“. Fehlt ein Key oder ist etwas nicht erlaubt, wird es gelb. Unbekannt ist grau („nie getestet“), nicht kaputt.
    - Im Betriebsmodell Lokal stehen Cloud-Dienste auf „ruht“.
    - Websuche: ohne Key; gemeldet wird, ob DuckDuckGo gerade per Captcha sperrt.
    - Was ein Anbieter darf, kommt aus der Datenschleuse (nur gelesen, `data_gate.py` unverändert). Gespräche dürfen zu Groq, ganze Repositories nur zu Gemini.
  - **Letzter Test** je Anbieter: Zeitstempel, ok oder Fehlerart, Modell und Dauer. Er bleibt über den Neustart erhalten (`memory/provider_tests.json`, neu `backend/services/provider_tests.py`). Gespeichert werden weder die Antwort des Modells noch der Key. Nach einem Test kommt sofort `service_status` mit dem neuen Stand.
  - **Je Aufgabe:** Ort (lokal/Cloud), Herkunft (deine Wahl/Voreinstellung), Rückfall.
  - **Je Kette:** Ort je Eintrag, „Warum“, Rückfallfolge. Dazu ein Hinweis, wenn Cloud-Stellen ruhen (zum Beispiel weil die Spezialisten aus sind).
- **Befund (behoben):** Ein nie gewähltes Betriebsmodell wurde an drei Stellen als „Lokal“ angezeigt: im Privacy-Panel, in `dashboard_data` (Fußzeile des HUD) und in `hud-layout.js`. Es lautet jetzt überall „Nicht gewählt“. Das Privacy-Panel kannte außerdem falsche Werte (hybrid/Cloud statt mixed/cloud). Es nutzt jetzt dieselben Namen wie die Einrichtung: Lokal, Gemischt, Cloudbasiert.
- **Tests:**
  - Backend: 3336 passed, 1 skipped (+7 in `test_models_panel_e3.py`). Geprüft: Betriebsmodell getrennt und leer, wenn nie gewählt; drei Status je Dienst; Lokal lässt Cloud ruhen; Captcha-Sperre der Websuche; letzter Test übersteht den Neustart ohne Antwort und Key; kaputte Datei heißt „kein Test“; Ort, Herkunft und Rückfall je Aufgabe und Kette.
  - Electron: 471/471 (+2: Aufbau und Nachrichten des Models-Panels; Privacy zeigt „Nicht gewählt“).
  - Stub-Lauf des Panels mit echten Backend-Daten: alle Abschnitte da, kein `api_key` gesendet.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer.
  - Live-Prüfung per CDP folgt gesammelt in Schritt 11.
- **Nächster Schritt:** Schritt 4 — Goals (E.5): Status „geplant“, Priorität, Erinnerungs-Takt, Ruhezeiten; messbares Ergebnis und letzte Aktivität sichtbar und editierbar.

### 2026-11-14 — Ziele: geplant, Priorität, Erinnerungs-Takt, Ruhezeiten, messbares Ergebnis (Anhang E, Schritt 4)

- **Goals (E.5), IMPLEMENTIERT.** Nur `goal_agent.py` erweitert, keine zweite Engine.
  - **Status „geplant“:** Ein Ziel kann beim Anlegen „erst planen“ bekommen (Panel: Auswahl „Start“, WS `goal_create` mit `planned: true`). Ein geplantes Ziel ist offen, zählt aber nicht als aktiv. Es wird nie geprüft und bekommt keine Vorschläge und keine Erinnerungen, bis du „Starten“ drückst. Beim Start gilt weiter `goal_engine.max_active_goals`. Ein pausiertes Ziel kann zurück auf „geplant“.
  - **Priorität** hoch/normal/niedrig, Standard normal. Innerhalb eines Status sortiert die Liste danach. Sie steht auch im Kopf von `ziel.md`.
  - **Erinnerungs-Takt je Ziel:** Standard (`goal_engine.review_interval_hours`), täglich, alle 3 Tage, wöchentlich oder „nur auf Zuruf“. Andere Werte werden abgelehnt.
  - **Ruhezeiten** (`goal_engine.quiet_hours`): im Panel einstellbar (WS `goal_quiet_set`). Sie werden in `settings.json` gespeichert und gelten sofort.
  - **Messbares Ergebnis** (`success_criteria`, höchstens 8 je 200 Zeichen) und **Zeitrahmen** sind auf jeder Karte sichtbar und unter „Bearbeiten“ änderbar (WS `goal_update`). Ohne Ergebnis steht dort ein Leer-Hinweis.
  - **Letzte Aktivität** steht auf der Karte, der Verlauf ist aufklappbar. Jede Änderung landet im Verlauf, aber nur die Felder, die sich wirklich geändert haben. Ohne Änderung meldet Trinity „Nichts geändert.“
  - Ein Ziel ist weiter keine Erlaubnis für Nachrichten, Käufe oder externe Aktionen (E.5): Vorschläge brauchen wie bisher deine Freigabe.
- **Befunde (behoben):**
  - `find_goal` nahm bei zwei Zielen mit gleichem Titel das falsche Ziel, auch wenn der Slug genau angegeben war. Ein exakter Slug hat jetzt Vorrang.
  - `goal_update` mit einer Liste als Priorität brach mit `unhashable type: 'list'` ab. Jetzt wird jeder Typ geprüft und sauber abgelehnt.
  - Beim Bauen überschrieb eine lokale Variable den neuen Parameter `planned` in `create_goal`. Das ist vor dem Commit behoben. Der Log-Schlüssel `planned` (heißt dort weiterhin „zerlegt“) bleibt aus Rücksicht auf bestehende Auswertungen.
- **Annahmen:**
  - Ruhezeiten halten nur Telegram-Nachrichten zu Zielen zurück. Im HUD erscheint ein Vorschlag trotzdem, weil du ihn dort selbst aufrufst.
  - „Nur auf Zuruf“ heißt: keine automatische Prüfung. „Jetzt prüfen“ geht weiter.
  - Gleiche Start- und Endstunde heißt: keine Ruhezeiten.
- **Tests:**
  - Backend: 3344 passed, 1 skipped (+8 in `test_goals_e5.py`). Geprüft: geplantes Ziel ist nie fällig; Start beachtet `max_active_goals`; Sortierung nach Priorität; Prüfung und Verlauf von `update_goal`; Takt je Ziel einschließlich „nur auf Zuruf“; Ruhezeiten im Agenten und per WS bis in die (isolierte) `settings.json`, falsche Eingaben ändern nichts.
  - Electron: 472/472 (+1: Aufbau und Nachrichten des Ziele-Panels).
  - Stub-Lauf des Panels: alle neuen Abschnitte da; Klicks senden `goal_quiet_set`, `goal_create` mit `planned`, `goal_status` „active“ und `goal_update` mit bereinigter Ergebnisliste.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer.
  - Live-Prüfung per CDP folgt gesammelt in Schritt 11.
- **Nächster Schritt:** Schritt 5 — Skills-Lernjob (E.4): erlaubte Quellen, Betriebsmodus nur durch die Schleuse, Ergebnisart; das Ergebnis nennt Unsicherheiten und Widersprüche und ist als „Einschätzung“ gekennzeichnet.

### 2026-11-14 — Skills-Lernauftrag: erlaubte Quellen, Betriebsmodell, Ergebnisart, Einschätzung (Anhang E, Schritt 5)

- **Skills (E.4), IMPLEMENTIERT.** `learn_agent.py` erweitert, keine zweite Engine.
  - **Erlaubte Quellen** je Lernauftrag: Wikipedia, Fachquellen (Stack Overflow, arXiv), freie Websuche, Perplexity. Im Panel als Kästchen, alle an. Ohne Quelle startet nichts („Bitte mindestens eine Quelle erlauben.“, auch im Backend abgelehnt). `web_search_service.gather` fragt nur die erlaubten Quellen. Der Browser läuft nur bei „freie Websuche“.
  - **Betriebsmodell** je Auftrag: „wie eingestellt“ (die Datenschleuse entscheidet wie bisher) oder „nur lokal“ (Router mit `local_only=True`, kein Perplexity).
  - **Ergebnisart:** Zusammenfassung, Lernplan, Glossar, Übungen oder Bericht. Sie steht in der Übersicht als eigener Abschnitt. Liefert das Modell keinen, baut Trinity ihn mechanisch aus den Teilthemen und Kernbegriffen.
  - **Einschätzung:** Jedes Ergebnis ist als „Einschätzung“ gekennzeichnet (Übersicht im Vault, Meta-Datei mit `confirmed: false`, Panel-Karte, Liste, Telegram, Kontext). Es geht nicht ins Faktengedächtnis (8.1). Die Übersicht hat die Abschnitte „Unsicherheiten“ und „Widersprüche“, die Liste zählt beide.
  - Ein Lernauftrag gibt keine zusätzlichen Rechte (Hinweis im Panel).
- **Annahmen:**
  - „Nur Fachquellen“ fragt Stack Exchange und arXiv.
  - Sprachbefehle („lerne …“) behalten die Standardwerte: alle Quellen, „wie eingestellt“, Zusammenfassung.
  - Ein wartender Auftrag (während ein anderer läuft) behält seine Optionen.
- **Tests:**
  - Backend: 3370 passed, 1 skipped (+26 in `test_learn_e4.py`). Geprüft: Normalisierung, leere Quellen abgelehnt, wartender Auftrag behält Optionen, Quellen-Matrix von `gather`, Browser nur bei Websuche, Perplexity nur wenn erlaubt und nicht lokal, `local_only` im lokalen Modus, Widersprüche aus der Antwort, Einschätzung in Übersicht/Meta/Meldung/Telegram/Kontext/Liste, Überschriften je Ergebnisart, WS `learn_start` bereinigt Eingaben.
  - Electron: 473/473 (+1: Aufbau und Nachricht des Skills-Panels).
  - Stub-Lauf des Panels: ohne Quelle wird nichts gesendet; Payload mit Quellen, Modell und Ergebnisart; Session-Zeile und Abschluss-Karte zeigen Einschätzung, Unsicherheit und Widerspruch.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer.
  - Live-Prüfung per CDP folgt gesammelt in Schritt 11.
- **Nächster Schritt:** Schritt 6 — Meldungen (E.7): Priorität niedrig/normal/hoch, Verlauf über Neustart in `memory/notices.json` (max. 200), Präferenzen (Mindeststufe, Telegram je Priorität); Freigaben werden nie umgangen; Activity nutzt denselben Speicher.

### 2026-11-14 — Meldungen: Priorität, Verlauf über Neustarts, Präferenzen, Sicherheitsereignisse (Anhang E, Schritt 6)

- **Meldungen (E.7), IMPLEMENTIERT.**
  - **Verlauf:** Neu ist `backend/services/notice_store.py`. Der Verlauf liegt in `memory/notices.json`, max. 200 Einträge, und übersteht den Neustart. Ein Eintrag ist Zeitpunkt, Code, Stufe, Priorität, Kategorie und Text. Rückfrage-Knöpfe speichert er nie. Er ersetzt die `deque(30)`.
  - **Priorität:** niedrig, normal oder hoch, sonst aus der Stufe abgeleitet. Rückfragen sind immer „hoch“.
  - **Kategorien:** Hardware & Anbieter, Aufgaben, Ziel-Erinnerungen, Freigaben, Sicherheit.
  - **Neue Ereignisse im Verlauf:**
    - Aufgabe fertig, fehlgeschlagen oder abgebrochen (Name gekürzt, nie das Ergebnis).
    - Neuer Ziel-Vorschlag. Genehmigt wird weiter nur über Karte oder Telegram-Knopf.
    - Sicherheitsereignisse: WebSocket ohne gültigen Token, Telegram von fremdem Konto, fehlgeschlagene Dashboard-Anmeldung. `SecurityLogWatcher` liest nur die vorhandenen Log-Warnungen mit. Die Prüfungen selbst (Sicherheitskern, Regel ⑦) sind unverändert.
  - **Präferenzen** (Panel „Meldungen“ → „Einstellungen“, WS `notices_prefs_set`, `settings.notices`). Sie stehen bewusst nicht im Settings-Panel, damit es keine Doppeleinstellung gibt (E.8).
    - „Im Chat zeigen“: alles / ab normal / nur hoch. Darunter ist eine Meldung leise und steht nur im Verlauf und in der Activity.
    - „An Telegram weiterleiten“: Standard „aus“ (außenwirksam).
  - **Freigaben werden nie umgangen.** Rückfragen und Meldungen mit Knopf sind nie leise. Freigaben und Ziel-Vorschläge gehen nie als Kopie an Telegram, denn sie schicken dort selbst Knöpfe mit Ruhezeiten. Aus dem Verlauf heraus lässt sich nichts entscheiden.
  - **Panel:** Badges für Stufe, Priorität und Kategorie, Filter nach Kategorie, Leer-Zustände, höchstens 50 Karten.
  - **Activity** (rechte Spalte) kommt aus demselben Speicher. Beim Verbinden schickt das Backend `activity_history`; das HUD zeigt nur heute. Die doppelte Aufgaben-Erkennung im HUD (`onTasks`) ist entfernt.
- **Befund:** `memory/audio_mute.json` (Schritt 2) und `memory/provider_tests.json` (Schritt 3) standen nicht in `.gitignore`. Beide sind jetzt mit `memory/notices.json` eingetragen. Committet war keine der Dateien.
- **Annahmen:**
  - Sicherheitsmeldungen: höchstens alle 10 Minuten je Art, Priorität hoch.
  - Aufgaben: fertig = niedrig, fehlgeschlagen = normal, abgebrochen = niedrig.
  - Ziel-Vorschläge haben Priorität normal.
- **Tests:**
  - Backend: 3386 passed, 1 skipped (+16 in `test_notices_e7.py`). Ein Test in `test_main.py` prüft jetzt auch die neuen Felder.
  - Geprüft:
    - Speicher übersteht den Neustart, Obergrenze 200, kaputte Datei.
    - Regeln für Priorität und Kategorie.
    - Leise unter der Mindeststufe; Rückfragen und Knöpfe nie leise.
    - Telegram standardmäßig aus und je Schwelle; Freigaben und Ziele nie.
    - `notices_prefs_set` prüft die Werte und schreibt nur in die Test-settings.
    - Neuer Kern sieht den alten Verlauf.
    - Aufgabe und Ziel-Vorschlag landen im Verlauf.
    - Sicherheits-Beobachter anhängen und abhängen.
    - `activity_history` bei `hud_ready`.
  - Electron: 476/476 (+3).
  - Stub-Lauf des Panels: Präferenzen aus `notices_list`, Kategorie-Filter mit Leer-Zustand, keine doppelten Kategorien, `notices_prefs_set`, Statuszeile, Neuladen bei `notice_logged`.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer. Die echte `memory/notices.json` wurde von den Tests nicht angelegt.
  - Live-Prüfung per CDP folgt gesammelt in Schritt 11.
- **Nächster Schritt:** Schritt 7 — Connections-Kontakte (E.2):
  - Kontakt = Vault `Kontakte/<name>.md` mit Frontmatter (Name, Kategorie, Bild optional, Kontext).
  - Person, Trinity-Identität und Endpunkt (Gerät) sind getrennte Objekte.
  - Standard: kein Datenzugriff.
  - Trinity↔Trinity bleibt GEPLANT.

### 2026-11-14 — Connections-Kontakte im Vault, Zugriff „keiner“, fremde Trinity-Instanzen geplant (Anhang E, Schritt 7)

- **Kontakte (E.2), IMPLEMENTIERT** (lokal, Nutzer-Entscheidung 2026-11-13).
  - **Speicher:** Neu ist `backend/services/contacts_service.py`. Ein Kontakt ist eine Notiz `Kontakte/<slug>.md` im Vault.
    - Frontmatter: `typ: person`, `name`, `kategorie`, `endpunkte`, optional `bild`. Der Text darunter ist der freie Kontext.
    - Fremde Frontmatter-Schlüssel (z.B. `tags`) bleiben beim Ändern erhalten.
    - Von Hand angelegte Notizen ohne Frontmatter erscheinen auch: der Name ist dann der Dateiname.
    - Gleicher Name: zweite Notiz `anna-2.md`.
  - **Kategorien:** Freunde, Familie, Arbeitskollegen oder eine eigene.
  - **Bild (optional):** Der Renderer liest es als Daten-URL. Das Backend prüft Typ und Inhalt (PNG, JPEG, WebP, höchstens 300 KB) und legt es unter `Kontakte/Bilder/` ab. SVG und Adressen aus dem Netz werden abgelehnt.
  - **Getrennte Objekte:**
    - Person = Kontakt-Notiz.
    - Endpunkt = eigenes Gerät aus Trinity Connect (11.5). Der Kontakt speichert nur die Geräte-ID. Ein Gerät kann zu mehreren Personen gehören. Unbekannte IDs verwirft das Backend.
    - Trinity-Identität einer anderen Person: GEPLANT, im Kontakt immer leer.
  - **Zugriff: keiner.** Ein Kontakt bekommt weder Gedächtnis noch Vault, Dateien oder Gespräche. Das Panel zeigt den Zugriff nur an. Rechte vergeben ist nicht gebaut, denn das Berechtigungsmodell gehört zum Sicherheitskern (Regel ⑦).
  - **Kein Gesprächskontext:** `Kontakte/` steht nicht in `memory_recall.SOURCES`. Ein Test sichert das ab.
  - **Datenschutz im Protokoll:** `interactions.json` bekommt nur `contact_save` (ok, neu) und `contact_delete` (ok), nie Namen oder Kontext.
  - **Schalter:** `contacts.enabled` (Standard an, Regel 9).
  - **Panel „Connections“:**
    - Neue Sektion „Kontakte“: Karten mit Bild, Name, Kategorie, Kontext, verknüpften Geräten und „Zugriff: keiner“.
    - Formular für Neu und Bearbeiten. Ein offenes Formular überlebt neue Listen.
    - Löschen nur nach Bestätigung (Notiz und Bild).
    - Leer-Zustände: keine Kontakte, kein Vault, ausgeschaltet.
    - Neue Sektion „Trinity anderer Personen“ mit Badge „geplant“. Sie nennt die Bedingungen: gegenseitige Bestätigung, prüfbare Identität, verschlüsselte Übertragung, widerrufbare Freigabe.
    - Trinity Connect, Geräte, Live-Feed und Telegram stehen unverändert darunter.
  - **WebSocket:** `contacts_get`, `contact_save`, `contact_delete`. Antworten: `contacts_list`, `contact_saved`, `contact_deleted`.
- **Trinity↔Trinity: GEPLANT** (Nutzer-Entscheidung 2026-11-13). Laut E.2 nicht automatisch Teil von 1.0.
- **Annahmen:**
  - Kontakte liegen nur im Vault, nicht in `memory/`, weil Inhalte nach Regel 8 ins Vault gehören.
  - Höchstwerte: Name 80, Kategorie 40, Kontext 2000 Zeichen, 20 Geräte.
  - Das Bild wird bei jeder Liste als Daten-URL mitgeschickt. shortcut: bei vielen Kontakten mit Bild wird die Liste groß; dann Vorschaubilder einzeln nachladen.
- **Tests:**
  - Backend: 3414 passed, 1 skipped (+28 in `test_contacts_e2.py`).
  - Geprüft:
    - Anlegen mit Frontmatter und Umlauten, zweite Notiz bei gleichem Namen.
    - Ändern behält fremde Frontmatter-Schlüssel.
    - Notiz ohne Frontmatter wird gelistet und lässt sich ändern.
    - Pfad-Ausbruch (`../identity`, `\`, Unterordner, versteckt, `:`) bei Speichern und Löschen abgewiesen; `identity.md` unverändert.
    - Ungültige Eingaben, kein Vault.
    - Bild: speichern, behalten, entfernen; falscher Inhalt, SVG, kaputt, zu groß, Netz-Adresse abgewiesen; Bild-Verweis außerhalb `Bilder/` wird weder gelesen noch gelöscht.
    - Geräte nur bekannte IDs, ein Gerät bei mehreren Personen.
    - Löschen entfernt Notiz und Bild.
    - Nicht in `memory_recall.SOURCES`.
    - WebSocket: anlegen, Liste, löschen; Protokoll ohne Namen; Schalter aus; kein Vault.
  - Electron: 480/480 (+4).
  - Stub-Lauf des Panels (Kontakte):
    - Leer-Zustand, Formular mit allen Feldern und Geräte-Häkchen, „Name fehlt.“ ohne Nachricht.
    - Eigene Kategorie; offenes Formular übersteht eine neue Liste; `contact_save` mit Geräten.
    - Fehler bleibt im Formular; Erfolg schließt es.
    - Karte mit „Gerät entfernt“, Bild und „Zugriff: keiner“.
    - Bearbeiten mit vorausgewählter eigener Kategorie; „Bild entfernen“ schickt `image: ""`.
    - Löschen ohne Bestätigung schickt nichts.
    - Ausgeschaltet ohne „Kontakt hinzufügen“.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer.
  - Live-Prüfung per CDP folgt gesammelt in Schritt 11.
- **Nächster Schritt:** Schritt 8 — Workspace im HUD (E.6):
  - Der Build-Mode bekommt Modul-Reiter: Builder (bestehend), Dateien/Vorschau, Statistik, Code, Diagramm, 3D/Projektion.
  - WS `workspace_module {module, reason}`: Trinity sagt den Wechsel an, eine Taste führt zurück.
  - Speichern, Export und Teilen nur über Freigaben.
  - Ansichten fremder Apps bleiben GEPLANT.

### 2026-11-14 — Workspace im HUD: Modul-Reiter, angekündigter Wechsel zu 3D, Fremd-Apps geplant (Anhang E, Schritt 8)

- **Workspace (E.6), IMPLEMENTIERT** (Nutzer-Entscheidung 2026-11-13: alle Module außer Fremd-Apps, 3D mit angekündigtem Wechsel).
  - **Reiter:** Der Build-Mode hat jetzt eine Reiterleiste (`electron/renderer/workspace-view.js`, neu).
    - Builder (der bestehende 2D-Blueprint, unverändert und weiter das erste Modul).
    - Dateien: Bild, Screenshot, Dokument (Markdown).
    - Statistik: Vega-Diagramm.
    - Code: Code-Graph.
    - Diagramm: Skizze.
    - 3D: eigene `.glb`/`.gltf`.
    - Fremde Apps: GEPLANT, Reiter deaktiviert mit Marke „geplant“. Ansichten fremder Apps brauchen erst eine sichere Isolation.
  - **Viewer:** Die Module nutzen dieselben Viewer wie das Display (`projection-view.js`). Die Warteschlange ist dort jetzt optional, der Leer-Text pro Modul einstellbar. Die Vendor-Pfade sind relativ, so laden HUD und Display dieselben Dateien.
  - **Inhalt in einem verdeckten Modul:** Kein Wechsel. Der Reiter bekommt die Marke „neu“. Gerendert wird erst beim Öffnen, weil Vega und three eine Größe brauchen. Das gilt auch für Inhalt, der bei geschlossenem Build-Mode kommt.
  - **Angekündigter Wechsel:**
    - Neue WS-Nachricht `workspace_module {module: "3d", reason, projection_id}`. Das Backend schickt sie nur für ein eigenes 3D-Modell (glb/gltf), nur wenn kein Display verbunden ist und nur mit `workspace.auto_switch` an.
    - Der HUD öffnet den Build-Mode, wechselt ins 3D-Modul und zeigt ein Banner: „Trinity zeigt ein 3D-Modell: <Titel>. Chat und Arbeitsstand bleiben erhalten.“
    - „Zurück“ stellt das vorige Modul wieder her. Der Build-Mode schließt sich wieder, wenn er vorher zu war. Ein Reiterwechsel von Hand oder das Schließen des Build-Mode beendet die Ankündigung.
    - Das Protokoll (`workspace_module`) enthält Modul und Projektions-ID, keinen Titel.
  - **Anmeldung:** Der HUD meldet sich mit `workspace_ready` an und bekommt den aktuellen Stand (Projektion und Warteschlange). Schalter `workspace.enabled` (aus: keine Anmeldung, keine Inhalte).
  - **Isolation (E.6):**
    - Karten, Videos und Sketchfab-Einbettungen laden fremde Inhalte. Sie bleiben isoliert im Display.
    - Ohne Display antwortet Trinity mit `display_needed` (Hinweis auf `start-trinity-display.bat`). Dann gibt es keine Geokodierung und keine Sketchfab-Suche, also keinen Netzabruf für etwas, das nicht gezeigt wird.
    - Die HUD-CSP bekommt keine `frame-src` und kein `http:`. Nur `blob:`/`data:` kommen für `img-src` und `connect-src` dazu, weil der GLTFLoader eingebettete Texturen und `.gltf`-Puffer so lädt.
  - **Nur Anzeige:** Aus dem Workspace gibt es kein Speichern, keinen Export und kein Teilen. Das bleibt bei den bestehenden Freigaben. Ein Test prüft, dass `workspace-view.js` weder Download noch Zwischenablage, `window.open` oder `trinityAPI` benutzt.
  - **Wortlaut:** Die Chat-Sätze „liegt auf dem Display“ heißen jetzt „liegt im Workspace“, wenn nur der HUD zeigt (`ProjectionService.where()`).
- **Annahmen:**
  - Der Grund im Banner ist nur Deutsch, wie die übrigen HUD-Texte.
  - Der HUD wertet `projection_queue` und `projection_error` nicht aus. Fehler stehen schon im Chat, die Warteschlange bleibt im Display.
  - Mit Display und HUD zugleich zeigen beide die Projektion, gewechselt wird dann nicht (das Modell steht schon auf dem Display).
- **Tests:**
  - Backend: 3429 passed, 1 skipped (+15 in `test_workspace_e6.py`).
    - Wortlaut Display/Workspace; kaputte Workspace-Prüfung zählt als „kein Workspace“.
    - Karte und Video brauchen das Display, ohne Geokodierung; Sketchfab ohne Netzabruf.
    - Eigene Inhalte (Markdown, Diagramm, glb) erreichen den Workspace.
    - Orchestrator nennt den Workspace.
    - `workspace_ready` meldet an und schickt den Stand; Schalter aus; tote Fenster fallen heraus; ein Fenster ohne Anmeldung bekommt nichts.
    - Wechsel zu 3D mit Grund und Protokoll ohne Titel; kein Wechsel mit Display, bei Einbettung, bei Markdown oder mit Schalter aus.
  - Electron: 498/498 (+18 in `workspace.test.js`).
    - Zuordnung der Inhalte zu Modulen; Reiter mit Rollen, `aria-controls`, Pfeiltasten/Pos1/Ende (überspringen „Fremde Apps“).
    - „neu“-Marke und Rendern erst beim Öffnen; fremde Inhalte ignoriert; `projection_clear`.
    - Ankündigung, Banner, „Zurück“ in beiden Fällen (Build-Mode vorher zu oder offen); zweite Ankündigung überschreibt den alten Stand nicht.
    - Verdrahtung: Skript-Reihenfolge, CSP ohne `frame-src`/`http`, Markup und CSS, `workspace_ready` in `app.js`.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer.
  - Live-Prüfung per CDP folgt gesammelt in Schritt 11.
- **Nächster Schritt:** Schritt 9 — Core (E.1):
  - Ruhige Partikel-/Netzdarstellung als Standard.
  - `appearance.core_style: particles|lines|off` in den Settings.
  - States, reduced-motion und adaptive Bildrate bleiben.

### 2026-11-14 — Core: Partikel-Netz als Standard, Linien oder aus (Anhang E, Schritt 9)

- **Core (E.1), IMPLEMENTIERT.**
  - **Neuer Standard: ruhiges Partikel-Netz** (`electron/renderer/core.js`).
    - Die Punkte liegen auf denselben Ringen wie bisher (Strang, Echo, Innenring), die Form bleibt also erkennbar.
    - 115 Punkte, 258 Verbindungen zwischen Nachbarn (Abstand < 0,3). Jeder Punkt hat 1 bis 7 Nachbarn, keiner steht allein.
    - Die Punkte schweben langsam. Beim Denken werden die Verbindungen heller, beim Sprechen färbt sich der Innenring kupfern.
  - **Gleich in beiden Stilen:** Knoten, Impulse, Bodenring, Ereignisse (Memory, Dienst) und die Vorschlags-Marke.
  - **Einstellung `appearance.core_style`:** `particles` (Standard), `lines` (die bisherige Linien-Struktur) oder `off`.
    - Im Settings-Panel unter „Core“ mit den Namen „Partikel (Standard)“, „Linien“ und „Aus“.
    - Sie wirkt sofort über den bestehenden Aussehen-Weg (`appearance-main.js`, IPC). Ein unbekannter Wert wird `particles`.
    - Backend-Schema und `appearance.js` prüfen dieselben drei Werte.
  - **„Aus“:** Der Core leert seine Fläche und plant kein Bild mehr, er kostet also keine Rechenzeit. Wird wieder ein Stil gewählt, zeichnet er sofort und läuft weiter im Takt.
  - **Unverändert:** Zustände, reduzierte Bewegung (ein Standbild je Zustandswechsel) und die adaptive Bildrate (`frameBudget`).
- **Annahmen:**
  - Die Einstellung gilt für den großen und den kleinen Core im HUD.
  - Display, Shell und der Lade-Core behalten den Standard (Partikel). Der Schalter steht in den HUD-Einstellungen, und „aus“ ist für das Display (Kugel als Hauptelement) nicht sinnvoll.
  - Das Setup kennt den Schalter nicht. Es übernimmt einen vorhandenen Wert unverändert.
- **Tests:**
  - Backend: 3429 passed, 1 skipped. `test_main_routing.py` prüft jetzt auch die Auswahl `particles|lines|off`; ein falscher Wert wird abgelehnt.
  - Electron: 504/504 (+6).
    - Netz-Geometrie: Punkte, Verbindungen, Nachbarn.
    - Standard und Rückfall bei unbekanntem Wert, Wechsel zu Linien.
    - „Aus“: nichts gezeichnet, kein Bild geplant (Attrappen-Uhr), danach wieder im Takt.
    - Reduzierte Bewegung in beiden Stilen.
    - `appearance.js` prüft `core_style`; HUD-Verdrahtung und Namen im Settings-Panel.
    - Angepasst: Setup-Tests erwarten `core_style` im Aussehen; der Linien-Test wählt `lines` jetzt ausdrücklich.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer.
  - Die Live-Prüfung (CDP, Screenshots beider Stile) folgt gesammelt in Schritt 11.
- **Nächster Schritt:** Schritt 10 — Bedienbarkeit (E.8):
  - Pfeiltasten in der Rail.
  - Fokusfalle und Fokusrückgabe im Panel.
  - Leer- und Fehlerzustände in jedem Panel.
  - Automatischer Test: jeder Nav-Eintrag öffnet eine echte Seite oder ist als geplant markiert, mit aria-label und Fokus.

### 2026-11-14 — Bedienbarkeit: Tastatur in Rail und Panel, Hinweis ohne Backend (Anhang E, Schritt 10)

- **Tastatur (E.8), IMPLEMENTIERT.** Neues Modul `electron/renderer/keyboard-nav.js` (`TrinityKeyboard`), geladen vor `panels.js`.
  - **Rail:** ↓/↑ wandern durch die sichtbaren Knöpfe und laufen am Ende herum. Pos1/Ende springen zum ersten/letzten. Versteckte und deaktivierte Knöpfe werden übersprungen. Mit Alt, Strg oder Win bleibt die Taste frei.
  - **Panel öffnen:** Klick oder Enter auf einen Rail-Knopf setzt den Fokus ins Panel (`#side-panel` hat `tabindex="-1"` und einen sichtbaren Fokusrahmen). Dasselbe gilt für „Im …-Panel öffnen“ aus anderen Panels.
  - **Tab im Panel:** Tab läuft vom letzten Element zum ersten, Umschalt+Tab vom ersten zum letzten. Escape schließt das Panel wie bisher.
  - **Panel schließen:** Der Fokus geht an den Knopf zurück, der das Panel geöffnet hat. Das passiert nur, wenn der Fokus vorher im Panel lag. Wer schon woanders tippt, behält seinen Fokus.
  - Das Neu-Laden nach dem Wiederverbinden nimmt keinen Fokus weg.
- **Leer- und Fehlerzustände (E.8), IMPLEMENTIERT.** Gemeinsam in `panels.js` für jedes Panel mit Backend-Daten:
  - Ohne Verbindung: „Keine Verbindung zum Backend. Die Daten erscheinen, sobald Trinity wieder verbunden ist.“
  - Fragt das Panel beim Öffnen Daten an und kommt 10 s keine Antwort: „Keine Antwort vom Backend. Panel später erneut öffnen.“ Kommt die Antwort später doch, verschwindet der Hinweis.
  - Panels ohne Anfrage bekommen keinen Warte-Hinweis. Die panel-eigenen Leer-Zustände (z. B. Memory-Karte, Ziele, Kontakte) bleiben.
  - Der bestehende Fehler „Dieses Panel konnte nicht geladen werden.“ bleibt.
- **Prüfung der Navigation:** Kein Panel ist mehr nur „Kommt bald“ (`comingSoon` ist nur noch definiert, kein Panel nutzt es). Jeder Rail-Knopf hat Tooltip, Beschriftung und `aria-pressed`. Jede statische Bedienung im HUD hat einen Namen (Text, `aria-label`, Tooltip, Platzhalter oder `<label>`).
- **Annahmen:**
  - Das Panel bleibt für die Maus nicht modal (`aria-modal="false"`): Chat und Core bleiben klickbar. Nur Tab bleibt im Panel; Escape ist der Weg hinaus.
  - 10 s Wartezeit ist eine Annahme. Der Live-Durchlauf in Schritt 11 prüft, ob ein Panel normal länger braucht.
- **Tests:**
  - Electron: 515/515 (+11, `test/keyboard-nav.test.js`): Rail- und Tab-Rechnung, Bindung an Attrappen, Verdrahtung in `panels.js` und `index.html`, Namen aller Bedienelemente, Rail-Knöpfe, kein Platzhalter-Panel.
  - Backend: Code seit Schritt 9 unverändert (3429 passed, 1 skipped). Die Tests, die Renderer-Dateien lesen (`test_dashboard_server.py`, `test_live_fixes.py`), erneut: 156 passed.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer.
  - Die Live-Prüfung (Pfeiltasten, Fokus, Hinweis ohne Backend) folgt in Schritt 11 über CDP.
- **Nächster Schritt:** Schritt 11 — Abnahme E.8:
  - CDP-Durchlauf durch alle Nav-Einträge mit Screenshots, dazu die gesammelten Live-Prüfungen aus Schritt 5 bis 10.
  - Keine doppelten Settings.
  - Schlussbericht mit Kennzeichnungen nach Abschnitt 12. Stopppunkt.

### 2026-11-14 — Abnahme E.8: Live-Durchlauf und Schlussbericht (Anhang E, Schritt 11)

- **Aufbau:** Sandkasten `C:/tmp/trinity-box-e8` mit eigenem Vault und eigenen Settings, HUD über CDP 9333 (Playwright). Die echten Settings, Logs und der echte Vault blieben unberührt (Snapshot-Vergleich „unverändert“, beide Hashes gleich).
- **Navigation (E.8 Punkt 1), erfüllt.**
  - `cdp_check`: 15/15. Alle 13 Rail-Panels öffnen mit Inhalt, kein „null“/„undefined“, keine Konsolenfehler.
  - Kein Panel ist nur eine Kachel. Was nicht gebaut ist, steht im Panel als GEPLANT: Trinity↔Trinity (Connections) und Ansichten fremder Apps (Workspace).
- **Keine doppelten Einstellungen (Punkt 2), erfüllt.**
  - Jeder Settings-Schlüssel wird an genau einer Stelle geschrieben. Geprüft wurden die 37 Schlüssel von `PANEL_SETTINGS` und die Schreiber in allen Panels.
  - Das Betriebsmodell steht in Models und Privacy nur lesend, mit dem Hinweis „Ändern über die Einrichtung (Setup-Assistent)“.
  - Telegram für Ziele (`goal_engine.telegram`) und für Meldungen (Weiterleitung je Priorität) sind zwei Schalter für zwei Dinge. Freigaben und Ziele gehen nie über die Meldungs-Weiterleitung; beide Panel-Texte sagen das.
- **Begriffe getrennt (Punkte 3 und 4), erfüllt.**
  - Models: „Betriebsmodell“ (nicht gewählt) steht getrennt von der „Routing-Präferenz“ (Lokal zuerst, Cloud zuerst, Hybrid).
  - „Status je Dienst“ zeigt Erreichbar, Eingerichtet und Darf getrennt, für Ollama, Bild-Analyse, Websuche und jeden Cloud-Anbieter. Ohne Test steht „nie getestet“.
  - Connections: Kontakt-Karte „Geräte: keine · Trinity-Identität: keine (geplant) · Zugriff: keiner“. Verbindungsstatus (Trinity Connect, Telegram, Dashboard), Identität und Datenzugriff sind getrennt.
  - Für den Test wurde ein erfundener Kontakt im Sandkasten-Vault angelegt und wieder gelöscht.
- **Audio (Punkt 5), erfüllt.**
  - Mikro-Taste: „Mikrofon stumm schalten“ ↔ „Mikrofon einschalten“.
  - Stimm-Taste: „Stimme stumm schalten“ ↔ „Stimme einschalten“.
  - Beide Tooltips nennen Win+J. Beide schalten um und zurück (`aria-pressed`).
- **Bedienbarkeit (Punkt 6), erfüllt.**
  - Schrift „groß“ setzt Zoom 1,125. „Hoher Kontrast“ ändert die Farbvariablen im Panel. Beides lässt sich auf „normal“ zurückstellen.
  - Rail: ↓ zum nächsten Knopf, Ende zum letzten, Pos1 zum ersten, ↑ vom ersten läuft zum letzten.
  - Panel: Öffnen per Enter oder Klick setzt den Fokus ins Panel. Tab geht zum ersten Element, Umschalt+Tab zum letzten, Tab wieder zum ersten; nach n+3 Tabs ist der Fokus noch im Panel.
  - Escape und X geben den Fokus an den auslösenden Rail-Knopf zurück.
  - Tooltips und Namen: automatisch geprüft in Schritt 10 (`keyboard-nav.test.js`).
- **Leer- und Fehlerzustände, erfüllt.**
  - Sandkasten-Backend beendet: Privacy, Ziele und Identität zeigen „Keine Verbindung zum Backend.“
  - Nach dem Neustart lädt das offene Models-Panel selbst neu. Offline, dann „Lade“ nach 2,5 s, dann Daten nach 5,6 s; die Daten kamen 3,0 s nach der Verbindung. Kein falsches „Keine Antwort“.
  - Ladezeiten warm: Models 0,2 s, Privacy 2,3 s.
  - Einschränkung: Beim Neustart war der RAG-Index schon aktuell (0 neu eingebettet, 0,1 s). Unter Indexierungslast ist die Ladezeit nicht gemessen. Beim ersten Kaltstart (245 s Indexierung) zeigten die Panels nach 2 s „Lade“, ein „Keine Antwort“ kam nicht. Die Annahme von 10 s hält in allen gemessenen Fällen.
- **Normaler HUD-Modus und Build Mode (Punkt 7), erfüllt.**
  - Normal: Chat und Core.
  - Workspace: eigener Modus (`aria-pressed` true), Reiter Builder, Dateien, Statistik, Code, Diagramm, 3D und „Fremde Apps geplant“. Die Workspace-Taste führt zurück zum Chat.
  - Core: Anteil gezeichneter Pixel bei Partikeln 0,020, bei Linien 0,023, bei „aus“ 0; zurück auf Partikel 0,017.
- **Konsole:** ohne Fehler über den ganzen Durchlauf.
- **Prüfskripte:** Der erste Lauf meldete 3 Fehler. Alle drei waren Fehler im Prüfskript, nicht im HUD, und sind in der Nachprüfung grün:
  - Tab-Falle: Die Erwartung prüfte die Id statt der Position.
  - Schrift und Kontrast: Gemessen wurden `fontSize` und `:root` statt Zoom und Panel-Variablen.
  - Connections: Ohne Kontakt gab es kein „Zugriff“-Etikett.
- **Screenshots** liegen außerhalb des Repos in `C:\tmp\e8-shots\` und `C:\tmp\e8-shots\live\`, weil sie Vault-Inhalte zeigen.
- **Kennzeichnungen nach Abschnitt 12:**

| Anhang E | Kennzeichnung | Kurz |
|---|---|---|
| E.1 Rail, rechte Spalte, Core, Audio | IMPLEMENTIERT | alle Einträge echte Panels; Memory-Karte mit Leer-Zustand; Activity über Neustart; Partikel/Linien/aus; zwei Audio-Tasten |
| E.2 Connections | IMPLEMENTIERT; Trinity↔Trinity GEPLANT | Kontakte lokal im Vault `Kontakte/`, Zugriff „keiner“; Geräte bleiben Endpunkte |
| E.3 Models | IMPLEMENTIERT | Betriebsmodell lesend, Routing-Präferenz, Ort/Grund/Rückfall je Kette, drei Status je Dienst, letzter Test |
| E.4 Skills (Lernaufträge) | IMPLEMENTIERT | Quellen, Betriebsmodell, Ergebnisart, Unsicherheiten, „Einschätzung“ |
| E.5 Goals | IMPLEMENTIERT | geplant, Priorität, Erinnerungs-Takt, Ruhezeiten, messbares Ergebnis, letzte Aktivität |
| E.6 Workspace | IMPLEMENTIERT; Ansichten fremder Apps GEPLANT | Module im HUD, angekündigter Wechsel zu 3D, Rückweg per Taste |
| E.7 Meldungen | IMPLEMENTIERT | Priorität, Verlauf über Neustarts (max. 200), Präferenzen, Sicherheitsereignisse |
| E.8 Bedienbarkeit | IMPLEMENTIERT | live geprüft (oben), automatische Tests in Schritt 10 |
| E.9 offene Entscheidungen | entschieden | Connections: Kontakte lokal jetzt, Trinity↔Trinity später; Audio: zwei Tasten; Skills und Add-ons getrennt; Altersstufen 18+/16–17/unter 16 (unter 16 nur mit Einwilligung und Eltern-PIN); Theme-Namen wie im Repo |

- **Tests:**
  - Electron: 515/515.
  - Backend: Code seit Schritt 9 unverändert (3429 passed, 1 skipped). Dieser Schritt ändert nur STATUS.md.
  - Scan: 0 Funde. Hash von `settings.json` und `interactions.json` unverändert. `ollama ps` leer. Sandkasten beendet, Port 8765 frei.
- **Was bleibt, liegt bei dir** (siehe „Offen → Braucht dich“):
  - Rechtsprüfung für die Kriterien 9, 11 und 13 sowie die Lizenz.
  - Beta auf einem fremden PC.
  - Linie S im echten Gebrauch.
  - Designzeile in `CLAUDE.md`.
  - `C:\trinity-vault` aufräumen.
  - Tagestest wieder einschalten.
  - Merge nach `main`, wenn du willst.
- **Nächster Schritt:** keiner von mir. Anhang E ist abgeschlossen, der Stopppunkt ist erreicht.

### 2026-11-14 — Setup-Datei aus `74e73cd` gebaut und geprüft (Nutzer-Auftrag)

- **Dein Auftrag:** „gibt es schon die aktuelle setup datei, wenn nicht dann mach die zu den letzten zwei versionen“. Die neueste Setup-Datei war die vom 12.11. (`5657927`). Die neue ist aus `74e73cd` (Anhang E fertig) gebaut.
- **Bau:** `tools/make_setup.py`, Schritte 1/8 bis 8/8 ohne Fehler.
  - 113 Pakete, Stimmen `de_DE-kerstin-low` und `en_GB-alba-medium`, Whisper medium und small, Chromium für Playwright.
  - Programmordner 3,99 GB, Setup-Datei `Trinity-Setup-2026-11-14.exe` 2,44 GB (2 441 214 713 Byte).
  - `latest.json`: Version „Beta 14.11.2026 (74e73cd)“, SHA-256 `06b7c2e0…a1f4e6` stimmt mit der Datei überein, Signatur gültig (`verify_signature`). Ein verändertes Manifest wird abgelehnt.
- **Ordner `trinity-build\out\`:** die Setups vom 11.11., 12.11. und 14.11. und die `latest.json` (zeigt auf den 14.11.). Die alten zwei Setups sind unverändert.
- **Installation:** still (`/VERYSILENT`), 2 min 37 s, „Installation process succeeded“.
- **Befund: Das Setup nimmt den Ordner der vorigen Installation.**
  - Inno liest den alten Ordner aus dem Uninstall-Eintrag (`{6E2B9C1E-…}_is1`). Auf diesem PC ist das `C:\Trinity`, deine eigene Installation vom 13.11. (Setup vom 12.11.).
  - Die stille Probe hat deshalb deine Installation auf `74e73cd` aktualisiert. Die Programmdateien sind neu, die Verknüpfungen wurden neu angelegt.
  - Deine Daten sind unberührt: `config\settings.json`, `config\ws_token`, `logs\` und `memory\` haben dieselben Hashes und Zeitstempel wie vorher.
  - Zurück auf den Stand vom 12.11.: das Setup vom 12.11. noch einmal ausführen.
  - Das ist gewolltes Update-Verhalten (Updates behalten Daten). Für Proben auf diesem PC heißt es: nicht in `C:\Trinity` voreinstellen oder deinstallieren.
- **Probe auf einer Kopie der Installation** (`C:\tmp\trinity-probe14\app`, ohne deine Daten, eigener Test-Vault, keine Schlüssel, Voice-Loop, Wake-Word und Proaktiv aus):
  - Backend nach 6 s auf Port 8765, HUD nach 1 s, Dashboard und Trinity Connect offen.
  - `cdp_check`: 15/15.
  - Anhang-E-Stichprobe 8/8: Privacy und Models geladen mit „Betriebsmodell“, „Datenschleuse“ und „Routing“; Mikro- und Stimm-Taste schalten stumm und zurück; Workspace mit Modulen und zurück; Core zeichnet; Tastatur in der Rail; Konsole ohne Fehler.
  - Beenden über WS `shutdown` in 1 s, alle Ports frei. Die Kopie (3,7 GB) ist wieder gelöscht.
- **Nicht geprüft:** die Deinstallation. Sie hätte deine echte Installation getroffen. Die Setup-Skripte (`tools/setup/`, `make_setup.py`) sind seit der Probe vom 12.11. unverändert, dort lief die Deinstallation sauber.
- **Tests:** Dieser Schritt ändert nur STATUS.md (Backend 3429 passed, 1 skipped; Electron 515/515, beide seit `74e73cd` unverändert). Scan 0 Funde. Hash von `settings.json` und `interactions.json` im Repo unverändert. `ollama ps` leer.
- **Nächster Schritt:** dein Kunden-Test mit `Trinity-Setup-2026-11-14.exe` (deine Installation in `C:\Trinity` ist schon auf diesem Stand), danach BETA_TESTPLAN auf einem fremden PC (Kriterium 12).

### 2026-11-14 — Merge nach `main` (Nutzer-Auftrag)

- **Dein Auftrag:** „merge nach main“, danach „korrigier STATUS.md und merge nochmal nach main“.
- **Vorher geprüft:** Backend 3429 passed, 1 skipped; Electron 515/515. Hash von `settings.json` und `interactions.json` unverändert, `ollama ps` leer.
- **Erster Merge:** `3285313` (Anhang E und Setup-Datei vom 14.11.), ohne Konflikte, gepusht. `main` bekommt gegenüber dem Arbeitsbranch nur die `LICENSE` aus dem ersten Commit dazu.
- **Zweiter Merge:** dieser STATUS-Nachtrag. Die alten Hinweise „Merge nur auf deine Anweisung“ sind korrigiert.
- **Weg:** `git merge-tree` und `git commit-tree` ohne Checkout. Der Arbeitsordner bleibt auf `feature/3d-builder-xtts-standardstimme`. Kein Force-Push, kein Branch gelöscht.
- **Nächster Schritt:** keiner von mir. Weiter auf dem Arbeitsbranch, nach `main` nur auf deine Anweisung.
