# ADR 0007: Isolation von Code-Modulen unter Windows

- **Status:** PROTOTYP seit Schritt 7 (2026-11-29). Der PoC ist durchgeführt, das Ergebnis steht unten. Belegt sind Job-Grenzen, Low-Integrität ohne Privilegien, Restricted Token (seit Schritt 9c), Schreibsperre und Prozesssperre. Nicht belegt sind Netzwerksperre, Lesesperre für gewöhnliche Dateien und Trennung der Module untereinander. Darum gibt es keine Sandbox-Garantie. Code-Module laufen nur im Kanal Internal und im Lab. Das erzwingt der Code (`ExtensionManager.runnable`). Die Sperre fällt erst mit Beleg (Schritt 12).
- **Zieldatei:** v7.2 §9 (Vertrauenszonen). Marketplace-Plan v1.1 §3.3, §9.3.
- **Entscheidungen:** Nutzer-Entscheidungen vom 2026-11-28 (STATUS.md, dreizehnter Auftrag).

## Kontext

Marketplace §9.3 sagt: Die Isolation unter Windows wird durch einen PoC entschieden. Es gibt keine pauschale Garantie. Deklarative Module (ADR 0005, `kind: declarative`) brauchen keine Isolation, weil sie nur Daten nach Schema liefern. Code-Module (`kind: functional` aus dem Katalog) laufen nie im Backend-Prozess, sondern im Extension Host. Gebündelte Funktionsmodule nach ADR 0009 sind davon ausgenommen.

## Ist-Stand im Code (vor Schritt 7)

Seit Schritt 7 gibt es den Extension Host als Prototyp (`backend/module_host/`). Er ist noch nicht verdrahtet, siehe „Ergebnis des PoC“.

| Stelle | Vor Schritt 7 |
|---|---|
| Backend | ein Python-Prozess, startet als normaler Nutzer, liest `config/settings.json` mit allen Schlüsseln |
| `config/ws_token`, künftig Bestätigungsschlüssel (ADR 0006) | Dateien mit Rechten des Nutzers |
| Extension Host | gibt es nicht |
| Sandbox für Code | gibt es nicht. Erweiterungen sind heute nur deklarativ (theme, behavior, skill, layout). |

## Entscheidung

### 1. Extension Host

- Ein eigener Python-Prozess je Code-Modul in `backend/module_host/`.
- Kommunikation nur über JSON-RPC auf stdin und stdout mit Größenlimit je Nachricht.
- Der Host bekommt keine Schlüssel, kein WS-Token, keinen Bestätigungsschlüssel und keine Settings. Er bekommt nur seine Modul-ID, seinen Datenordner `module_data/<id>/` und die Liste seiner Werkzeuge.
- Alles, was nach außen wirkt, ruft der Host über den Tool Broker (ADR 0006 Punkt 5) im Backend auf.
- Der Host wird mit leerer Umgebung gestartet (nur `SYSTEMROOT`, `PATH` auf das gebündelte Python, `TEMP` auf einen Ordner unter `module_data/<id>/tmp`).

### 2. Was der PoC prüft

Jede Maßnahme wird einzeln mit einem Negativtest belegt. Nur was belegt ist, gilt als IMPLEMENTIERT. Der Rest bleibt PROTOTYP oder wird als Lücke genannt.

| Maßnahme | Mittel (ctypes, ohne neue Abhängigkeit) | Negativtest |
|---|---|---|
| Speicher- und CPU-Grenze | Job Object mit `JOB_OBJECT_LIMIT_PROCESS_MEMORY` und CPU-Rate | Modul allokiert über die Grenze und wird beendet |
| Ende mit dem Backend | `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` | Backend endet, Host endet mit |
| Keine Kindprozesse | `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` = 1 | `subprocess.Popen` im Modul schlägt fehl |
| Kein Lesen von Schlüsseln | Restricted Token oder niedrige Integritätsstufe | Modul liest `config/settings.json`, `config/ws_token` und den Bestätigungsschlüssel und scheitert |
| Kein Schreiben außerhalb des eigenen Ordners | niedrige Integritätsstufe, nur `module_data/<id>/` mit Low-Label | Modul schreibt in `extensions/`, `modules/`, den Vault und scheitert |
| Kein Netzwerk | AppContainer ohne Netzwerk-Capability, sonst Windows-Firewall-Regel je Programm | Modul öffnet eine TCP-Verbindung und scheitert |
| Keine fremden Module | eigener Datenordner, Low-Label nur dort | Modul liest `module_data/<andere-id>/` und scheitert |

### 3. Bekannte Grenzen (vorab)

- Niedrige Integritätsstufe verhindert Schreiben in Ordner mit mittlerer Stufe. Lesen verhindert sie nicht. Für Schlüssel braucht es eine ausdrückliche ACL mit Deny für den eingeschränkten Token oder AppContainer.
- AppContainer verlangt ein Profil und kann das gebündelte Python an Grenzen bringen (Zugriff auf seinen eigenen Installationsordner). Der PoC prüft, ob das Starten so möglich ist.
- Ohne Administratorrechte lassen sich keine Firewall-Regeln setzen. Ist AppContainer nicht nutzbar, bleibt Netzwerk eine dokumentierte Lücke. Dann bekommen Code-Module mit `net.fetch` im ersten Marketplace keine Freigabe.
- Ein Angreifer mit vollen Rechten des Nutzers steht außerhalb dieses Modells.

### 4. Folge für die Freigabe

- Bis der PoC belegt ist, dass der Host Schlüssel, WS-Token und Bestätigungsschlüssel nicht lesen kann, laufen Code-Module nur im Kanal Internal und im Lab.
- Das Ergebnis des PoC wird hier eingetragen: was belegt ist, mit Test und Datum; was nicht belegt ist, mit Folge für die Freigabe.

## Ergebnis des PoC

Durchgeführt am 2026-11-29 (Marketplace, Schritt 7). Code: `backend/module_host/` (`win_sandbox.py`, `bootstrap.py`, `host.py`), Tool Broker `backend/services/tool_broker.py`. Belege: `backend/tests/test_module_host.py` (17 Tests) und `backend/tests/test_tool_broker.py`. Jede Sperre hat eine Gegenprobe ohne die Sperre. Getestet wurde nur in Wegwerf-Ordnern unter tmp mit wertlosen Ködern. Keine echte Datei, keine Python-Installation, keine Firewall-Regel und keine Systemeinstellung wurde geändert.

### So gebaut (Abweichungen von Punkt 1 und 2)

- **Start:** Der Host startet das Basis-Python (`sys._base_executable`, nie den venv-Starter) mit `-I -B` und `bootstrap.py`. Die Umgebung enthält nur `SYSTEMROOT`, `PATH` auf den Python-Ordner und `TEMP`/`TMP` auf `<Datenordner>/tmp`. stderr geht ins Leere.
- **Reihenfolge (seit Schritt 9c):** Der Host baut aus dem eigenen Token einen Restricted Token und setzt darauf schon vor dem Start die Integritätsstufe Low. Er startet den Prozess angehalten (`CreateProcessAsUserW`, nur die Pipes werden vererbt), steckt ihn in das Job Object und lässt ihn erst dann laufen. Das Startprogramm meldet sich (`hello`), bekommt `go`, gibt seine restlichen Privilegien ab und meldet `ready`. Modulcode läuft erst nach `ready`. Der Host prüft von außen, dass der Prozess auf Low läuft und die Gruppe Administratoren nur deny-only trägt, sonst bricht er ab.
- **Restricted Token (seit Schritt 9c):** `CreateRestrictedToken` mit `DISABLE_MAX_PRIVILEGE` und den Gruppen Administratoren (`S-1-5-32-544`) und Lokales Konto mit Administratorrechten (`S-1-5-114`) als deny-only. Das Startprogramm entfernt danach die übrigen Privilegien endgültig (`SE_PRIVILEGE_REMOVED`) außer dem Traverse-Recht. Bis Schritt 9b gab das Startprogramm nur seine Rechte ab, die Gruppen blieben im Token.
- **Kein Rückfall auf Popen:** Scheitert der Restricted Token, läuft nichts. `subprocess.Popen` gibt es nur für die Gegenprobe ohne Low (`low_integrity=False`).
- **CPU:** Statt einer CPU-Rate begrenzt das Job Object die CPU-Zeit je Prozess (`PerProcessUserTimeLimit`). Die Wanduhr begrenzt der Host zusätzlich (`run_timeout`).
- **Protokoll:** JSON-Zeilen statt JSON-RPC. Höchstens 64 KiB je Zeile, höchstens 50 Werkzeugaufrufe je Lauf. Zu lange oder kaputte Zeilen, unbekannte Nachrichten, zu viele Aufrufe und Zeitüberschreitung beenden das Modul.
- **Kein Rückfall:** Ist die Windows-Isolation nicht verfügbar (Job, Zuordnung, Label), läuft nichts.

### Belegt (2026-11-29)

| Maßnahme | Beleg |
|---|---|
| Job-Grenzen gesetzt und zurückgelesen (Speicher, CPU-Zeit, 1 Prozess, Kill-on-close, keine Fehlerdialoge, UI-Sperren) | `test_a_module_runs_in_a_job_with_limits_read_back` |
| Speichergrenze: 200 MB unter 128 MB scheitern mit `MemoryError`, mit 512 MB klappt es | `test_memory_is_capped` |
| CPU-Grenze: Endlosschleife endet nach 1 s CPU-Zeit mit `STATUS_QUOTA_EXCEEDED` (0xC0000044), ohne Grenze stoppt nur die Wanduhr | `test_cpu_time_is_capped` |
| Hängendes Modul wird nach `run_timeout` beendet | `test_a_hanging_module_is_stopped` |
| Ende mit dem Job: Schließen des letzten Handles beendet den Prozess. Stirbt das Backend, schließt Windows den Handle genauso. | `test_closing_the_job_kills_its_processes` |
| Keine Kindprozesse: `subprocess.Popen` scheitert mit Fehler 1816, mit 2 erlaubten Prozessen klappt es | `test_starting_a_process_is_blocked` |
| Low ohne Privilegien: Integritätsstufe 0x1000, nur noch 1 Privileg (Traverse) | `test_the_module_runs_at_low_integrity_without_privileges` |
| Schreiben nur im eigenen Datenordner: fremder Ordner gibt Zugriff verweigert (errno 13), ohne Low klappt es | `test_low_integrity_cannot_write_outside_its_own_folder` |
| Lesesperre mit No-Read-Up-Label: Köder `ws_token` mit Label `S:(ML;;NWNR;;;ME)` ist für Low nicht lesbar | `test_a_no_read_up_label_hides_a_decoy_from_low` |
| Werkzeuge nur über den Broker: Lesen im Scope klappt, `net.fetch` und Pfade außerhalb werden verweigert, ohne Broker gibt es kein Werkzeug | `test_tools_go_through_the_broker`, `test_tool_broker.py` |
| Protokollverletzungen und zu viele Aufrufe beenden das Modul | `test_a_broken_protocol_stops_the_module`, `test_too_many_tool_calls_stop_the_module` |
| Ohne Isolation läuft kein Modulcode | `test_without_windows_isolation_nothing_runs` |
| Not-Aus beendet einen laufenden Modulprozess sofort, danach startet keiner mehr (Schritt 9a) | `test_stop_ends_a_running_module_at_once`, `test_after_stop_no_module_starts` |
| Datenordner überschneidet nie Paket-, Modul- oder Bündelordner (Schritt 9a) | `test_the_data_folder_never_overlaps_package_or_module_folders` |
| Tausch des Pfads zwischen Prüfung und Zugriff wird erkannt, Moduldaten öffnet der Broker nie (Schritt 9a) | `test_a_path_swapped_between_check_and_open_is_denied`, `test_module_data_is_never_opened` |
| No-Read-Up für einen Ordner (`protect_folder`): alte, neue und per `os.replace` ersetzte Dateien sind für Low nicht lesbar, nach `unprotect_folder` wieder (Schritt 9b, nur Köder in tmp) | `test_a_protected_folder_hides_old_new_and_replaced_files_from_low_until_undone` |
| `module_run` nur mit `extensions.code_modules`, nur aus dem HUD, nie im Not-Aus, höchstens ein Modul; `stop_all` beendet ein laufendes Modul (Schritt 9b) | `test_module_run.py` |
| `module_run` nur im Kanal Internal, auch wenn der Kanal fehlt (Standard `stable`): fail closed bis zum Nachweis der Isolation | `test_code_modules_run_only_in_the_internal_channel` |
| Restricted Token: Köder, den nur Administratoren lesen dürfen, ist für das Modul nicht lesbar, ohne Low und Token schon; Administratoren von außen als deny-only geprüft (Schritt 9c) | `test_the_restricted_token_hides_an_administrators_only_file`, `test_the_module_runs_at_low_integrity_without_privileges` |
| Scheitert der Restricted Token oder fehlt deny-only, läuft kein Modulcode (Schritt 9c) | `test_without_a_restricted_token_nothing_runs` |
| Erstes First-Party-Modul `trinity.ordner-zaehler` (`tools/module_src`) unverändert durch die echte Pipeline, signiert, installiert, mit Stufe B freigegeben, läuft im Host, danach eine Stufe weiter nach Preview, dort gesperrt (Schritt 9c) | `test_the_first_party_module_from_module_src_runs_in_internal_and_promotes_to_preview` |

### Nicht belegt, mit Folge für die Freigabe

- **Netzwerk ist offen.** Ein Modul auf Low erreicht das Netz (`test_the_network_is_not_blocked_yet`, nur 127.0.0.1). AppContainer ist ohne ACL-Änderung nicht nutzbar: `icacls` zeigt, dass weder das Basis-Python (`…\Programs\Python\Python311`) noch das gebündelte Python (`C:\Trinity\python`) der Gruppe ALL APPLICATION PACKAGES Lesen erlaubt. Ein AppContainer-Prozess könnte Python also nicht laden. Eine Firewall-Regel braucht Administratorrechte und wurde nicht gesetzt. **Folge:** `net.fetch` bekommt keine Freigabe. Der Broker verweigert es immer. Prüfen in Schritt 9: ACL für ALL APPLICATION PACKAGES auf dem gebündelten Python durch das Setup (eigene Installation, nicht das System-Python).
- **Low liest gewöhnliche Nutzerdateien.** Integritätsstufen sperren Lesen nur mit No-Read-Up-Label. Auch mit Restricted Token liest das Modul jede Datei ohne Label, die der Benutzer, Users oder Everyone lesen darf. **Folge:** Das Setup setzt das Label auf `config/settings.json`, `config/ws_token`, den Bestätigungsschlüssel und den Vault, mit Rückweg. Bis dahin laufen Code-Module nur im Kanal Internal und im Lab. Das erzwingt seit dem Fix nach 9b der Code (`ExtensionManager.runnable`), nicht nur dieser Text. **Stand 9b:** Das Werkzeug `protect_folder` ist gebaut und auf Ködern belegt. Angewendet wird es erst vom Setup im Ordner der Testinstallation (Schritt 12), nie auf echte Nutzerdateien ohne Freigabe.
- **Keine Trennung der Module untereinander.** Alle Module laufen mit demselben Benutzer auf Low, jeder Moduldatenordner trägt dasselbe Low-Label. Ein Modul liest und beschreibt den Ordner eines anderen direkt, nur der Broker verweigert ihn (Befund-Test `test_a_foreign_module_data_folder_is_still_reachable_at_os_level`, Schritt 9c). **Folge:** Höchstens ein Code-Modul zugleich, nur Kanal Internal. Trennung braucht AppContainer oder einen eigenen Restricted-SID je Modul. Kippt der Befund-Test, ist dieser Punkt neu zu bewerten.
- **Prüfen und Öffnen sind getrennt (geschlossen in Schritt 9a).** Der Broker löst den Pfad auf, prüft ihn und öffnet ihn danach erneut über den Pfad. Ein Prozess auf Low darf ohne Privileg Junctions in Ordnern anlegen, in die er schreiben darf (eigener Datenordner, wegen des gemeinsamen Labels auch fremde Moduldatenordner). Mit einem zweiten Thread könnte ein Modul zwischen Prüfung und Öffnen einen Ordner im Pfad gegen eine Junction tauschen. Das trifft nur, wenn ein freigegebener Scope einen für Low beschreibbaren Ordner enthält. **Folge:** Schritt 9 prüft nach dem Öffnen den echten Pfad des Handles (`GetFinalPathNameByHandleW`) gegen den Scope oder lehnt jeden Scope ab, der einen Moduldatenordner überlappt, und bekommt dafür einen Negativtest. **So gebaut (9a):** Der Broker prüft den echten Pfad des Handles gegen das geprüfte Ziel (`broker.race`), hält beim Auflisten einen Handle ohne `FILE_SHARE_DELETE` und öffnet `module_data` nie (`broker.module_data`).
- **Gruppen bleiben (geschlossen in Schritt 9c).** Rechte abgeben entfernt Privilegien, nicht Gruppenmitgliedschaften. Bis 9b blieb in einer Sitzung mit Administratorrechten die Gruppe Administratoren im Token, Low verhinderte Schreiben, aber nicht Lesen von Dateien nur für Administratoren. **So gebaut (9c):** Restricted Token mit Administratoren deny-only, belegt mit einem Köder nur für Administratoren.
- **Moduldaten im Entwicklungs-Repo.** Im Repo erbt `module_data` nur Lesen und Ausführen für Users. Unter dem Restricted Token darf das Modul seinen Datenordner dort nicht beschreiben. In `C:\Trinity` haben Authentifizierte Benutzer Ändern. **Folge:** Schreiben im Datenordner ist nur in tmp belegt. Die Testinstallation prüft es in Schritt 12.
- **`~` ist das Profil des Backend-Benutzers.** Das Backend läuft hier als Administrator, darum zeigt `~/Documents` im Scope eines Moduls auf dessen Profil, nicht auf das des Nutzers. Der Test setzt `USERPROFILE` auf tmp. **Folge:** Schritt 12 prüft den Scope in einer Installation ohne Erhöhung.
- **PoC lief erhöht.** Diese Sitzung läuft mit hoher Integritätsstufe (S-1-16-12288). Der Weg Medium → Low wurde nicht getrennt geprüft. Dieselben Aufrufe gelten dafür, ein Lauf ohne Erhöhung steht aus (Schritt 12, frischer Testlauf).
- **UI-Sperren** sind gesetzt und zurückgelesen, aber nicht einzeln mit einem Negativtest belegt (zum Beispiel Zwischenablage).
- **Verdrahtet seit Schritt 9b.** `module_run` startet Host und Broker aus `main.py`, nur mit `extensions.code_modules` (Standard aus). `stop_all` ruft `stop()` jedes laufenden Hosts. Ein Knopf in der Oberfläche fehlt bis Schritt 10. Der echte Katalog in `trinity-build` liefert `trinity.ordner-zaehler` 1.0.0 an Internal und Preview, nicht an Beta (nur lesend geprüft, Schritt 9c).
