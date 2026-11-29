# ADR 0006: Electron-IPC, Bestätigungen und Tool-Ausführung

- **Status:** GEPLANT, entschieden 2026-11-28 (Marketplace, Schritt 2). Der Bau der Härtung folgt in Schritt 3, der Tool Broker in Schritt 7. Weicht der Bau ab, wird dieses ADR im selben Commit nachgezogen. Punkt 1 und 2 sind seit Schritt 3a IMPLEMENTIERT (die Tabelle „Ist-Stand“ zeigt den Stand davor). Punkt 3 ist seit Schritt 3b IMPLEMENTIERT, mit den Abweichungen unter „So gebaut (Schritt 3b)“. Punkt 4 ist seit Schritt 3c IMPLEMENTIERT, mit den Abweichungen unter „So gebaut (Schritt 3c)“. Die Modul-Aktionen der Stufe B folgen mit dem Module Manager in Schritt 4. Punkt 5 (Tool Broker) ist seit Schritt 7 PROTOTYP, mit den Abweichungen unter „So gebaut (Schritt 7)“.
- **Zieldatei:** v7.2 §6 (geschützter Kern), §9 (Vertrauenszonen, Tool Broker), §10 (Release-Gates). Marketplace-Plan v1.1 §5, §9.1, §9.2.
- **Entscheidungen:** Nutzer-Antwort 3 vom 2026-11-28: Sicherheitskern-Code darf für diese Härtung geändert werden.

## Kontext

Marketplace §9.2 verlangt ein ADR für IPC und Tool-Ausführung, bevor Code-Module kommen. Ein Modul, eine präparierte Webseite in der Stage oder ein Fehler im Renderer darf nie eine kritische Aktion auslösen, die der Nutzer nicht gesehen und bestätigt hat. Heute hängen mehrere Bestätigungen an einem Flag, das der Renderer selbst setzt.

## Ist-Stand im Code

**Kanäle zum Backend**

| Kanal | Weg | Prüfung heute |
|---|---|---|
| HUD (`renderer/index.html`) | WebSocket `ws://localhost:8765` | Token über `get-ws-token`, Prüfung nur bei `Origin == "file://"` (`backend/main.py:262` `make_ws_token_check`) |
| Display, Shell, Setup | WebSocket wie HUD | wie HUD |
| Python-Clients | WebSocket ohne Origin | `backend/cli.py:68` und `tagestest/nutzen.py:81,120` senden das Token. `long_session.py:279,321`, `close_app_check.py`, `linie_s/s2.py`, `linie_s/zeitbudget.py` und `xtts_notice_check.py` senden keins und werden heute angenommen. |
| Dashboard 8090 | HTTP | `backend/dashboard/server.py:199` `_require_auth` lässt alles durch, wenn `dashboard.auth.enabled` aus ist. Bind ist `dashboard.host`, Standard im Code `0.0.0.0` (`main.py:6951`). Ohne Anmeldung können Geräte im LAN `/api/status`, `/api/metrics`, `/api/interactions` lesen und über `/api/chat` einen Turn starten. `/api/approvals*` verlangt immer eine Anmeldung. |
| Telegram | Bot-API | `main.py:6086` `_handle_telegram_update` reicht nur Zahlungs-, Ziel- und Selbstentwicklungs-Freigaben weiter, keine der kritischen Aktionen unten |

**Bestätigungen heute**

| Aktion | WS-Typ | Bestätigung |
|---|---|---|
| Backup wiederherstellen | `backup_restore` | Flag `confirm: true` vom Client (`main.py:4584`, `backup.py:462`), gesendet von `panels.js:1380` |
| Update oder Vorversion installieren | `update_install` | nur `window.confirm` im Renderer (`panels.js:505,516`). Das Backend prüft die Signatur des Setups, aber nicht, ob der Nutzer zugestimmt hat. |
| Erweiterung löschen | `extension_delete` | keine (`main.py:5861`), Ordner geht nach `.trash` |
| Gedächtnis ändern oder löschen | `memory_change` | Flag `confirm: true` (`memory_explorer.py:299,316`, `panels.js:706,1066`) |
| Bereiche zusammenführen | `area_merge` | Flag `confirm: true` (`main.py:6261`, `panels.js:1058`) |
| Code-Assistent | `code_confirm` | Rückfrage des Servers mit eigener ID (`main.py:5369–5448`), schon heute serverseitig |

**Electron**

| Stelle | Heute |
|---|---|
| `webPreferences` | `contextIsolation: true`, `nodeIntegration: false` in allen Fenstern. `sandbox` wird nirgends gesetzt. Alle Preloads (`preload.js`, `display-preload.js`, `setup-preload.js`, `shell-preload.js`) brauchen nur `contextBridge` und `ipcRenderer`. |
| `preload.js:4,7,22` | reicht das rohe `IpcRendererEvent` an den Renderer weiter |
| Absenderprüfung | über `event.sender`. `get-ws-token` (`main.js:233`, `trinity-display.js:109`, `trinity-shell.js:76`) und `shell-set-interactive` (`trinity-shell.js:78`) prüfen keinen Absender. |
| Navigation | kein `will-navigate`, kein `setWindowOpenHandler`, kein `will-attach-webview` |
| CSP | `index.html` nutzt `default-src 'self'`. `display.html` erlaubt `frame-src *`. |
| `ipcMain`-Handler | 26 Handler in `main.js`, `setup-window.js`, `trinity-display.js`, `trinity-shell.js`, `appearance-main.js`. Darunter schreiben `save-provider-settings`, `save-telegram-settings` und `setup-save` Schlüssel in die Settings. |

## Entscheidung

### 1. WebSocket

- Das Token ist für jede Verbindung Pflicht, unabhängig vom Origin. `websocket.require_token` bleibt als Schalter (Regel 9). Ist er aus, meldet Health eine Warnung, und alle kritischen Aktionen aus Punkt 3 werden abgelehnt.
- Ein Origin ist nur erlaubt, wenn er fehlt (Python-Clients) oder `file://` ist. Jeder andere Origin wird abgelehnt, auch mit gültigem Token. Das schließt Webseiten im Browser und in der Stage aus.
- Alle Python-Clients lesen das Token über `ws_token_path()` (`main.py:242`). Die Liste oben wird in Schritt 3 im selben Commit umgestellt. Tests nutzen ein Token in einem tmp-Ordner.
- Übergroße Nachrichten werden ohne Verarbeitung verworfen (`max_size` am Server). Die Grenze ist nicht fest 1 MB: Dateien im Chat kommen base64-kodiert über dieselbe Verbindung, darum gilt `attachments.ws_max_size` (`attachments.max_total_mb` × 1,37 plus 1 MiB, `backend/services/attachments.py`). Felder werden je Handler auf Typ und Länge geprüft, wie es die meisten Handler schon tun.

### 2. Dashboard

- Ist `dashboard.auth.enabled` aus, bindet das Dashboard nur an `127.0.0.1`, egal was in `dashboard.host` steht. Health nennt den Grund.
- Ist die Anmeldung an, bleibt `dashboard.host` wirksam. Das ist der heutige Zustand der echten Installation.
- Das Dashboard bekommt keine kritische Aktion aus Punkt 3.

### 3. Server-Nonces und Gegenzeichnung

Kein Client-Flag ist eine Zustimmung. `confirm: true` wird ignoriert. Fehlt eine gültige Nonce, antwortet das Backend mit einer Bestätigungsanfrage statt die Aktion auszuführen.

**Stufe A: Nonce.** Für Aktionen, die Daten ändern, aber rückholbar sind:
- `memory_change` mit Löschen, `area_merge`, `extension_delete` ohne Datenlöschen, `move_area_facts` mit Übertragung.
- Ablauf: Der Client fragt mit `confirm_request {action, target}`. Das Backend prüft das Ziel und antwortet mit `{nonce, text, expires}`. Der Client sendet die Aktion mit `nonce`.
- Die Nonce ist zufällig (128 Bit), einmalig, 120 Sekunden gültig und gebunden an Aktion, `sha256` des kanonischen Ziels und die WebSocket-Verbindung.

**Stufe B: Nonce mit Gegenzeichnung durch Main.** Für die vier kritischen Aktionen:
1. Backup wiederherstellen.
2. Update oder Vorversion installieren.
3. Berechtigungen eines Moduls erteilen oder erweitern (ADR 0005 Punkt 7).
4. Modul deinstallieren mit Löschen von `module_data`.

Ablauf:
1. Der Renderer sendet `confirm_request {action, target}`.
2. Das Backend prüft das Ziel und baut den Text. Der Text nennt das konkrete Ziel: Backup-Name, Datum und Bereiche; Modul-ID mit Berechtigungs-Diff; Update von Version X auf Version Y.
3. Das Backend antwortet mit `{nonce, text, mac_b, expires}`, dabei ist `mac_b = HMAC-SHA256(K, "req:" + nonce + ":" + sha256(text))`.
4. Der Renderer ruft `window.trinity.confirmCritical({nonce, text, mac_b})`. Ein einziger generischer Handler `confirm-critical` in `main.js` nimmt das an.
5. Main prüft den Absender (Punkt 4) und `mac_b`. Dann zeigt Main `dialog.showMessageBox` modal am HUD-Fenster mit genau diesem Text. Die Standardtaste ist „Abbrechen“.
6. Bei Zustimmung gibt Main `sig = HMAC-SHA256(K, "ok:" + nonce)` zurück, sonst nichts.
7. Der Renderer sendet die Aktion mit `nonce` und `sig`. Das Backend prüft die Nonce (unbenutzt, nicht abgelaufen, gleiche Verbindung, Aktion und Ziel passen) und `sig`.

**Bestätigungsschlüssel K:** 32 zufällige Bytes. Das Backend schreibt ihn bei jedem Start neu als Datei neben das WS-Token, mit derselben Methode wie `write_ws_token()` (`main.py:246`). Main liest ihn aus der Datei. K geht nie über IPC oder WebSocket und steht nie in Logs.

**Was das schützt:** Ein kompromittierter Renderer kann keinen Dialogtext fälschen, weil `mac_b` fehlt. Er kann keine Zustimmung erzeugen, weil `sig` nur Main bilden kann. Er kann keine alte Zustimmung wiederverwenden, weil die Nonce einmalig ist.

**Was das nicht schützt:** Ein Prozess, der als derselbe Windows-Nutzer läuft, kann K und das WS-Token lesen. Deshalb muss der Extension Host (ADR 0007) so eingeschränkt sein, dass er beide Dateien nicht lesen kann. Ohne diesen Nachweis gilt die Gegenzeichnung nur gegen Renderer und Webinhalte. **Stand Schritt 9c:** Der Host läuft auf Low mit Restricted Token. Eine Datei ohne No-Read-Up-Label kann das Modul weiter lesen, wenn der Benutzer sie lesen darf. Darum laufen Code-Module nur im Kanal Internal, bis das Setup das Label setzt (ADR 0007, Schritt 12).

**Welcher Kanal was darf:**

| Kanal | Stufe A | Stufe B |
|---|---|---|
| HUD | ja | ja |
| Display, Shell | nein | nein |
| Setup-Fenster | nein | nein |
| Dashboard | nein | nein |
| Telegram | nein | nein |
| Python-Clients, Tagestest | nur mit Test-Schlüssel im tmp-Ordner | nur mit Test-Schlüssel im tmp-Ordner |

**Tests, die sich in Schritt 3 ändern:** `panels.test.js:116-117`, `file-access.test.js:42,48`, `test_backup.py:318`, `test_main.py:2612-2663` (`run_update_install`), `test_main_extensions.py:42-43`, `test_personal_areas_37.py:154-157,240`, `test_memory_explorer.py` und `test_fact_meta.py:24`. `backup.restore(confirm=True)` und `memory_explorer.change` behalten ihr Argument als interne Schnittstelle. Nur die WS-Handler verlangen die Nonce. Der Tagestest sendet keine dieser Aktionen und ist nicht betroffen.

**So gebaut (Schritt 3b, 2026-11-28).** Code: `backend/services/confirm_gate.py`, `TrinityCore._critical` in `backend/main.py`, `electron/confirm-critical.js`, Handler `confirm-critical` in `electron/main.js`, `answerOffer` in `electron/renderer/panels.js`. Abweichungen vom Entwurf oben:

- **Kein eigenes `confirm_request`.** Die Aktion ohne `nonce` ist die Anfrage. Das Backend antwortet mit `confirm_offer {action, nonce, text, tier, expires_in, request, mac_b?}`. `request` enthält nur die Zielfelder aus `TARGET_FIELDS`. Nur diese Felder werden bestätigt und danach ausgeführt, alles andere aus der Anfrage kommt nicht an. Das HUD schickt `{...request, nonce, sig?}` zurück.
- **Stufe A heute:** `memory_change` beim Löschen (Fakt, Notiz, Kategorie) und beim Verschieben vertraulicher oder geheimer Fakten, `area_merge` immer, `extension_delete` ohne Daten, `extension_activate` für Module, die nur Darstellungsrechte haben (`ui.*`, `prompt.profile`, `intent.keywords`, ADR 0005 §7). Der Text von `area_merge` nennt die Zahl der vertraulichen oder geheimen Fakten, die mitwandern.
- **Stufe B heute:** `backup_restore` und `update_install`. Beim Update bindet die Nonce zusätzlich den Build, den der Text nennt. Liegt nach der Zusage ein anderer Build an der Update-Adresse, installiert Trinity nichts.
- **Stufe B seit dem Fix nach Schritt 9b:** `extension_activate` für ein Code-Modul (`kind: functional`) oder für ein Modul mit einem Recht außerhalb der Darstellungsrechte, auch einem unbekannten (Punkt 3.3). `extension_delete` mit `with_data: true` (Punkt 3.4). Die Stufe legt der Server beim Beschreiben fest (`extra["tier"]`). Sie gilt nur für diese Nonce und kann TIER nur hochstufen. Ein `tier` vom Client zählt nie. Ohne K ist so ein Angebot gesperrt, ein Theme lässt sich weiter wechseln.
- **Aufruf im Renderer:** `window.trinityAPI.confirmCritical({nonce, text, mac_b})`, nicht `window.trinity`. Nur `preload.js` (HUD) bietet ihn an. Die Absenderprüfung läuft bis Schritt 3c über `isFromMainWindow(event)`, danach über `senderFrame`.
- **Schlüssel K:** `config/confirm_key`, hex, bei jedem Backend-Start neu. Er steht in `.gitignore`, in `file_access.SECRET_NAMES`, fehlt in Backups, in Sandbox-Kopien und wird von `uninstall.bat` entfernt. Fehlt K, ist Stufe B gesperrt. Ist `websocket.require_token` aus, ist jede kritische Aktion gesperrt.
- **Kanal HUD:** Das HUD meldet sich mit `?client=hud` an der WebSocket-Adresse. Das ist eine Selbstauskunft: Jeder Client mit Token kann sie behaupten. Gegen einen Client ohne Token hält Punkt 1. Gegen einen kompromittierten Renderer mit Token hält nur Stufe B, weil `sig` nur Main bilden kann. Display, Shell und Setup melden sich nicht als HUD, das Dashboard hat keine WebSocket, Telegram ruft diese Handler nicht auf. Kein Python-Client sendet eine kritische Aktion. Tests bilden `sig` mit einem Test-Schlüssel im Prozess (`ConfirmGate(bytes(range(32)))`).
- **Negativtests:** `backend/tests/test_confirm_gate.py`, `backend/tests/test_confirm_critical_ws.py`, `test_main.py` (Update ohne Gegenzeichnung, geänderter Build), `electron/test/confirm-critical.test.js` (gleiche MACs wie Python, gefälschter MAC, falscher Schlüssel, übergroßer Text).

### 4. Electron-Fenster und IPC

- **Sandbox:** `sandbox: true` wird in jedem `BrowserWindow` ausdrücklich gesetzt. Die Preloads sind dafür schon geeignet.
- **Preload:** Kein Callback bekommt das `IpcRendererEvent`. Weitergereicht werden nur die Daten (`(_event, ...args) => cb(...args)`).
- **Absender:** Ein Helfer `isTrustedSender(event, win, page)` prüft, dass `event.senderFrame` der Hauptframe von `win.webContents` ist und dass seine URL die erwartete Datei ist (`file://…/renderer/<page>.html`). Jeder `ipcMain`-Handler nutzt ihn, auch `get-ws-token`, `shell-set-interactive`, `display-set-interactive` und `get-appearance`. Ein fremder Absender bekommt einen Fehler oder `null` und wird geloggt.
- **Navigation:** In jedem Fenster verhindert `will-navigate` jede Navigation weg von der eigenen Datei. `setWindowOpenHandler` gibt `{action: "deny"}` zurück. Externe Links laufen nur über die bestehenden geprüften Handler (`setup-open-external`). `will-attach-webview` wird verhindert. Ein `setPermissionRequestHandler` lehnt alles ab, was die Seite nicht braucht.
- **CSP:**
  - `index.html` bekommt `default-src 'none'` mit ausdrücklichen Quellen, dazu `object-src 'none'`, `base-uri 'none'` und `form-action 'none'`.
  - `display.html` bekommt `frame-src https:`. Jedes Stage-iframe erhält `sandbox="allow-scripts allow-same-origin"` und `referrerpolicy="no-referrer"`. `allow-same-origin` ist hier vertretbar, weil das iframe einen https-Origin hat und nicht `file://`.
- **Größen:** IPC-Argumente werden auf Typ und Länge geprüft (Text höchstens 64 KB, Settings-Eingaben nach Schema).

**So gebaut (Schritt 3c, 2026-11-28).** Code: `electron/ipc-guard.js` (`fromPage`, `fromRenderer`, `sizeOk`, `MAX_SETTINGS_PAYLOAD`), die vier Fenster-Dateien (`main.js`, `setup-window.js`, `trinity-shell.js`, `trinity-display.js`), `appearance-main.js`, die vier Preloads, `renderer/projection-view.js`, `renderer/index.html`, `renderer/display.html` und `handle_stage` in `backend/agents/orchestrator.py`. Abweichungen vom Entwurf oben:

- **Name des Helfers:** `fromPage(event, win, page)` statt `isTrustedSender`. Jedes Fenster hat seinen Kurzaufruf (`isFromMainWindow`, `isFromWizard`, `isFromShell`, `isFromDisplay`). `ipc-guard.js` lädt kein `electron`, damit die Prüfung mit nachgebauten Events testbar ist.
- **Aussehen:** `get-appearance` nutzt die schwächere Prüfung `fromRenderer`: irgendeine eigene Seite aus `renderer/` im Hauptframe. Der Handler wird einmal für alle Fenster registriert, liefert nur Lesewerte und kein Geheimnis.
- **Antwort an fremde Absender:** `null` oder `false`, kein Fehler. Geloggt (`console.warn`, nur die URL) wird nur eine Ablehnung aus dem eigenen Fenster, also ein iframe oder eine weggelenkte Seite. Fragt ein anderes eigenes Fenster (Wizard und HUD teilen `get-ws-token`), ist das kein Angriff und erscheint nicht im Log.
- **Größen:** `sizeOk` (als JSON gemessen, höchstens 64 KB) in `save-provider-settings`, `save-telegram-settings` und `setup-save`. Text-Argumente prüfen `copy-to-clipboard` (höchstens 10.000 Zeichen) und `confirm-critical` (Schritt 3b) schon vorher. Alle anderen Handler nehmen keine Argumente oder nur Wahrheitswerte.
- **Kein `will-attach-webview`:** `webviewTag` bleibt aus (Standard). Ein Test verbietet `webviewTag: true` in jedem Fenster. Damit kann kein `<webview>` entstehen.
- **Berechtigungen nur im Display:** Nur das Display zeigt fremde Seiten. Sein `setPermissionRequestHandler` und `setPermissionCheckHandler` erlauben nur `fullscreen` (Videos). Live geprüft: Standort, Benachrichtigung, Kamera und Mikrofon stehen auf `denied`. HUD, Shell und Setup laden nur eigene Dateien und behalten die Electron-Vorgabe, weil das HUD `navigator.clipboard` braucht.
- **iframe-Sandbox:** `allow-scripts allow-same-origin allow-forms`. `allow-forms` kommt dazu, damit Suchfelder auf eingebetteten Seiten funktionieren. Popups, Navigation des Displays und Downloads bleiben gesperrt. `referrerPolicy = "no-referrer"` wird wie geplant gesetzt, vor der Adresse.
- **Nur https auch im Backend:** `handle_stage` macht aus `http://` ein `https://`, ergänzt `https://` ohne Schema und lehnt alles andere ab (`file:`, `javascript:`, `ftp:`). Das Display lehnt `http:` zusätzlich selbst ab.
- **`media-src file:` im Display bleibt:** Lokale Videos sind nur mit Laufwerksbuchstabe und Endung `.mp4` oder `.webm` erlaubt (`projection-view.js`).
- **HUD-CSP:** `default-src 'none'` mit `img-src 'self' data: blob:`, `media-src 'self'`, `connect-src ws://localhost:8765 blob: data:`, dazu `object-src 'none'`, `base-uri 'none'` und `form-action 'none'`. Kein `frame-src`, das HUD bettet keine fremden Seiten ein.
- **Tests:** `electron/test/ipc-guard.test.js` (Absender, iframe, fremde URL, Pfade mit Umlauten, Log), `electron/test/ipc-hardening.test.js` (Sandbox, Navigation, Absenderprüfung in jedem Handler, Preloads ohne Event, Größen, Berechtigungen), `test_orchestrator.py::test_handle_stage_url_only_ever_sends_https`. Live im Sandkasten: HUD, Shell und Display mit `sandbox: true`, ohne `require` und `process`, Token über IPC, Bühne mit https-iframe in der Sandbox, `http:` abgelehnt.

### 5. Tool Broker

`backend/services/tool_broker.py` ist der einzige Weg, auf dem ein Modul oder ein Agent ein Werkzeug aufruft.

- **Schema:** Jedes Werkzeug hat ein festes JSON-Schema für seine Argumente. Die Prüfung läuft außerhalb des Modells. Unbekannte Felder werden abgelehnt.
- **Policy:** Jeder Aufruf geht durch `policy_engine.decide` mit Akteur, Aktion, Ziel, Datenraum und Scope. Akteure sind `user`, `trinity`, `agent:<id>` und neu `module:<id>`.
- **Pfade:** Dateizugriff nur über das bestehende `file_access`. Der Scope kommt aus der Freigabe des Moduls (ADR 0005 Punkt 7). Pfade werden aufgelöst, bevor sie geprüft werden. Symlinks und `..` aus dem Scope heraus werden abgelehnt.
- **Extern:** Alles, was an einen externen Dienst geht, läuft durch die Datenschleuse (`data_gate.DataGate.apply`, Regel 11).
- **Ausgaben:** Ausgaben eines Werkzeugs sind Daten mit Herkunft, nie Anweisungen. Sie lösen keine Freigabe aus. Siehe `docs/security/prompt-injection.md`.
- **Prozesse:** Ein Modul startet keine Prozesse. Der Broker kennt kein Werkzeug dafür.
- **Audit:** Jede Entscheidung des Brokers wird über `policy_engine.record` nach `logs/audit.jsonl` geschrieben.

#### So gebaut (Schritt 7, 2026-11-29)

- **Werkzeuge:** `fs.list`, `fs.read_text` (Recht `fs.read`) und `notify.user` (Recht `notify.user`). Höchstens 64 000 Bytes je gelesener Datei (mit Hinweis `truncated`), höchstens 200 Einträge je Liste, höchstens 300 Zeichen je Meldung, Pfade höchstens 260 Zeichen.
- **Immer verweigert:** `net.fetch` (Regel `broker.no_network`) und `process.spawn` (Regel `broker.no_process`). Unbekannte Werkzeuge gibt die Regel `broker.unknown_tool` ab. Grund für `net.fetch`: Der Modulprozess selbst ist im PoC nicht vom Netz getrennt (ADR 0007). Darum gibt es noch kein externes Werkzeug, und die Datenschleuse wird vom Broker noch nicht aufgerufen.
- **Reihenfolge der Prüfung:** zuerst die immer verweigerten und unbekannten Werkzeuge (ein `net.fetch` bei aktivem Not-Aus endet also als `broker.no_network`), dann Not-Aus (`broker.halted`), Schema (`broker.schema`, auch für Zusatzfelder), Freigabe des Moduls in genau diesem Stand (`broker.no_grant`), Recht (`broker.no_permission`), Pfad (`broker.bad_path`, `broker.link`, `broker.out_of_scope`, `broker.secret`), dann `policy_engine.decide` mit dem Akteur `module:<id>`. Die Freigabe wird bei jedem Aufruf neu nachgeschlagen.
- **Pfade:** Nur absolute Pfade. Ist der Pfad selbst ein Symlink oder eine Junction, lehnt der Broker ab. Danach wird der Pfad aufgelöst, sodass eine Verknüpfung weiter oben im Pfad aus dem Scope heraus als `broker.out_of_scope` endet. Der aufgelöste Pfad muss im Scope des Moduls liegen und zusätzlich vom Nutzer unter Dateizugriff freigegeben sein (`policy_engine.file_check`). Geheime Dateien (`file_access.is_secret_file`) sind verweigert und tauchen in Listen nicht auf.
- **Rechte eines Moduls:** `extensions.module_permissions(id)` liest sie nur aus dem freigegebenen Stand (Fingerprint in `extensions.active`). Ein geändertes Modul hat keine Rechte.
- **Ausgaben:** Jede Antwort trägt `herkunft: module:<id>` und `vertrauen: untrusted`.
- **Verdrahtung:** Der Broker wird nur vom Extension Host (`backend/module_host/`) benutzt. Seit Schritt 9b startet `main.py` beide über `module_run` (Nachtrag unten).

### 6. Negativtests (Pflicht vor jedem Release, v7.2 §10)

| Fall | Erwartung |
|---|---|
| WS ohne Token, mit falschem Token, mit fremdem Origin | Verbindung abgelehnt |
| Aktion der Stufe A oder B mit `confirm: true` ohne Nonce | Bestätigungsanfrage, keine Ausführung |
| Replay einer benutzten Nonce, abgelaufene Nonce, Nonce einer anderen Verbindung, Nonce für ein anderes Ziel | abgelehnt |
| Stufe B mit Nonce, aber ohne oder mit falscher `sig` | abgelehnt |
| `confirm-critical` mit falschem `mac_b` | kein Dialog |
| IPC-Aufruf aus einem iframe oder von einer fremden URL | abgelehnt und geloggt |
| `window.open`, Navigation auf eine fremde URL, `<webview>` | verhindert |
| Übergroße WS-Nachricht, übergroßes IPC-Argument | verworfen |
| Dashboard mit Anmeldung aus | nur über `127.0.0.1` erreichbar |
| Tool-Broker-Aufruf mit Pfad außerhalb des Scopes, mit unbekanntem Feld, ohne Freigabe | abgelehnt und auditiert |

## Folgen

- Jede Änderung am WS- oder IPC-Vertrag aktualisiert alle Clients im selben Commit, auch den Tagestest.
- Stufe B kostet einen nativen Dialog mehr. Das ist gewollt: Diese vier Aktionen sind selten und schwer rückgängig zu machen.
- Abgelehnt wurde, den Dialog im Renderer zu lassen und nur die Nonce zu prüfen: Ein kompromittierter Renderer könnte dann selbst zustimmen.

## Nachtrag 2026-11-28: Ambient Display entfernt

Auf Nutzer-Anweisung ist das Ambient Display entfernt: `trinity-display.js`, `display-preload.js`, `monitor-utils.js`, `display.html`, `display.js` und `npm run display`. Damit entfallen `isFromDisplay`, die Stage-iframes samt Sandbox, `frame-src` und `media-src` im Display, `handle_stage` und der WS-Typ `stage`. Die Viewer (`projection-view.js`) bauen kein `<iframe>` und kein `<video>` mehr, Karten und Sketchfab-Einbettungen gibt es nicht mehr. Es bleiben drei Fenster: HUD, Setup und Shell. Die Ist-Zustände und Punkte oben bleiben als Geschichte stehen.

## Nachtrag 2026-11-29: Code-Module starten (`module_run`, Marketplace Schritt 9b)

- `module_run` startet ein freigegebenes Code-Modul einmal im Extension Host (ADR 0007).
- Bedingungen:
  - `extensions.code_modules: true` (Standard aus);
  - nur aus dem HUD (`?client=hud`);
  - nie im Not-Aus;
  - höchstens ein Modul zugleich.
- `module_run` hat keine eigene Nonce. Die Zustimmung zu dem, was ein Modul darf, gibt der Nutzer beim Aktivieren. Diese Freigabe ist an den Fingerabdruck gebunden, ein geänderter Stand läuft nicht. Der Tool Broker prüft trotzdem jeden einzelnen Aufruf.
- Das Ergebnis ist untrusted und geht nur an den Aufrufer, nie ins Gespräch oder an ein Modell.
- Abweichung: Punkt 3 verlangt Stufe B für „Berechtigungen eines Moduls erteilen oder erweitern“ und für „Modul deinstallieren mit Löschen von `module_data`“. Schritt 4b hat beides mit Stufe A gebaut. **Behoben** im Fix direkt nach 9b (siehe „Stufe B seit dem Fix nach Schritt 9b“ oben). Tests: `test_activating_a_module_with_rights_needs_the_countersignature_a_theme_does_not`, `test_deleting_a_module_with_its_data_needs_the_countersignature`.
