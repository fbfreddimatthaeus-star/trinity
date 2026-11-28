# ADR 0007: Isolation von Code-Modulen unter Windows

- **Status:** OFFEN bis zum Proof of Concept in Schritt 7 (Marketplace). Bis dahin gilt für Code-Module: GEPLANT. Es gibt keine Sandbox-Garantie ohne Nachweis.
- **Zieldatei:** v7.2 §9 (Vertrauenszonen). Marketplace-Plan v1.1 §3.3, §9.3.
- **Entscheidungen:** Nutzer-Entscheidungen vom 2026-11-28 (STATUS.md, dreizehnter Auftrag).

## Kontext

Marketplace §9.3 sagt: Die Isolation unter Windows wird durch einen PoC entschieden. Es gibt keine pauschale Garantie. Deklarative Module (ADR 0005, `kind: declarative`) brauchen keine Isolation, weil sie nur Daten nach Schema liefern. Code-Module (`kind: functional` aus dem Katalog) laufen nie im Backend-Prozess, sondern im Extension Host. Gebündelte Funktionsmodule nach ADR 0009 sind davon ausgenommen.

## Ist-Stand im Code

| Stelle | Heute |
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

Noch nicht durchgeführt (Schritt 7).
