# ADR 0008: Signatur, Katalog und Kanäle für Module

- **Status:** PROTOTYP seit 2026-11-29 (Marketplace, Schritt 8), entschieden 2026-11-28 (Schritt 2). Gebaut sind `backend/services/catalog.py` (Client), `tools/make_modules.py` (Pipeline, Schlüssel, Kanäle, Sperrliste, Rotation) und die Anbindung in `extensions.py`. Was vom Plan abweicht, steht unter „So gebaut“. PROTOTYP, weil es nur lokale Ordner als Quelle gibt, der Root-Schlüssel nicht offline liegt und noch kein externer Review stattfand.
- **Zieldatei:** v7.2 §9, §10. Marketplace-Plan v1.1 §7, §8, §11.4, §12.
- **Entscheidungen:** Nutzer-Entscheidungen vom 2026-11-28. Zum Start gibt es nur interne Trinity-Publisher (Marketplace §8). Eine entfernte Veröffentlichung wird vorbereitet, aber nicht ausgeführt.

## Kontext

Marketplace §8 verlangt unveränderliche Pakete, lokale Prüfung von Hash und Signatur, Metadaten mit Schutz gegen Manipulation, Rollback und veraltete Stände, rollengetrennte und widerrufbare Schlüssel, gepinnte Abhängigkeiten und eine SBOM. TUF und Sigstore sind Vorbilder. Trinity hat schon eine Ed25519-Signatur für Updates. Sie wird als Verfahren wiederverwendet, der Schlüssel aber nicht.

## Ist-Stand im Code

| Stelle | Heute |
|---|---|
| `backend/services/updater.py:124` `verify_signature` | Ed25519 über kanonisches JSON (`sort_keys`, `separators=(",", ":")`), Felder je Zweck (`signature`, `link_signature`, `info_signature`) |
| `updater.PUBLIC_KEY` | `tools/setup/update_signing.pub` im Repository |
| `tools/make_setup.py:40` `SIGNING_KEY` | `trinity-build\update-signing-key.pem` außerhalb des Repositorys |
| Erweiterungen | keine Signatur. Freigabe über Fingerprint in `extensions.active`. |
| Katalog, Kanäle, Sperrliste | gibt es nicht |

## Entscheidung

### 1. Rollen und Schlüssel (TUF-lite)

| Rolle | Signiert | Ablauf | Schlüssel |
|---|---|---|---|
| `root` | die öffentlichen Schlüssel aller Rollen und ihre Schwellen | 365 Tage | `trinity-build\marketplace\root.pem` |
| `targets` | Pakete mit Version, Länge, sha256, Kanal, Publisher; Delegationen; Sperrliste | 180 Tage | `trinity-build\marketplace\targets.pem` |
| `snapshot` | Versionsnummern aller `targets`-Dateien | 30 Tage | `trinity-build\marketplace\snapshot.pem` |
| `timestamp` | Version und Hash von `snapshot` | 7 Tage | `trinity-build\marketplace\timestamp.pem` |

- Ein Schlüssel je Rolle, Schwelle 1. Mehr Schlüssel sind möglich, sobald es mehr als einen Bauenden gibt.
- Alle privaten Schlüssel liegen in `C:\Users\Frederik\trinity-build\marketplace\`, außerhalb des Repositorys. Sie erscheinen nie in Ausgaben, Logs oder Berichten.
- Im Repository liegt nur die erste `root.json` (öffentlich) unter `tools/setup/marketplace_root.json`. Sie kommt mit dem signierten Setup.
- `trinity-build\update-signing-key.pem` wird nie neu erzeugt und nie für Katalogpakete verwendet. Er signiert weiter nur, was mit dem Setup kommt, dazu gehört `modules/index.json` (ADR 0005 Punkt 9). Die Trennung verhindert, dass ein Katalog-Schlüssel ein Trinity-Update signieren kann.
- **Ehrliche Grenze:** Der Root-Schlüssel liegt auf demselben PC wie die anderen Schlüssel. Er ist nicht offline. Wer diesen PC übernimmt, hat alle Rollen. Die Rollentrennung schützt gegen Fehler, gegen einen verlorenen Online-Schlüssel und macht Rotation möglich. Sie ersetzt keinen Offline-Root. Ein Offline-Root (USB-Stick, getrennter Rechner) ist ein offener Punkt für die Öffnung nach außen.
- `tools/make_modules.py --refresh` signiert `timestamp` und `snapshot` neu, ohne Pakete neu zu bauen. So bleibt ein lokaler Katalog trotz kurzer Ablaufzeit nutzbar.

### 2. Client-Prüfung

Reihenfolge wie TUF:
1. `root.json` aktualisieren: jede neue Version muss mit dem alten und dem neuen Root-Schlüssel signiert sein. Versionen springen nicht.
2. `timestamp.json` laden, Signatur, Ablauf und steigende Version prüfen.
3. `snapshot.json` laden, Hash gegen `timestamp`, Signatur, Ablauf und Versionen prüfen.
4. `targets.json` und Delegationen laden, Hash gegen `snapshot`, Signatur und Ablauf prüfen.
5. Paket laden, Länge und sha256 gegen `targets` prüfen.

- Die letzten gesehenen Versionen jeder Rolle stehen in `extensions/.catalog/state.json`. Eine kleinere Version wird abgelehnt (Rollback-Schutz). Eine gleiche Version mit anderem Inhalt wird abgelehnt (Freeze-Erkennung).
- **Abgelaufene oder eingefrorene Metadaten blockieren nur Installation und Update.** Installierte Module laufen weiter. Health und das Marketplace-Panel zeigen den Grund.
- Ohne Verbindung laufen installierte Module weiter. Der Katalog zeigt den letzten geprüften Stand mit Datum.
- Unterbrochene Downloads werden mit `Range` fortgesetzt. Erst ein vollständiges Paket mit passender Länge und passendem Hash verlässt `.staging`.
- Spiegel: Die Quelle ist eine Liste von Adressen. Fällt eine aus, wird die nächste versucht. Die Prüfung ist dieselbe, weil nur Signaturen zählen.
- **Lab-Tests nutzen eine feste Uhr.** Die Ablaufprüfung bekommt die Zeit als Argument.

### 3. Publisher und Delegation

- `targets` delegiert Namespaces an Publisher: `{publisher, keyids, namespaces: ["trinity.*"], channels}`.
- Ein Paket gilt nur, wenn es von der Delegation signiert ist, deren Namespace zur Modul-ID passt. Das Präfix der ID allein beweist nichts (ADR 0005 Punkt 2).
- Zum Start gibt es nur die Delegation `trinity`. `local` wird nie delegiert. Ein Katalogpaket mit `publisher: "local"` oder `source: "bundled"` wird abgelehnt.

### 4. Kanäle

- `internal`, `preview`, `beta`, `stable`. Der Kanal steht je Version in `targets`.
- Eine Version wechselt den Kanal nur durch einen neuen signierten Eintrag. Es gibt keinen automatischen Übergang.
- Der Client nimmt standardmäßig nur `stable`. Andere Kanäle stellt der Nutzer unter `marketplace.channel` ein (Regel 9).

### 5. Sperrliste und Notfall

- `targets` enthält `revoked: {versions: [{id, version, reason}], publishers: [{publisher, reason}]}` und `recommended: {id: version}`.
- Eine gesperrte Version, die installiert ist, wird sofort angehalten (Notfall nach Marketplace §7). Der Nutzer wird informiert. Ihre Daten in `module_data/<id>/` bleiben erhalten. Sie lässt sich erst wieder einschalten, wenn die Sperre aufgehoben ist.
- Ein gesperrter Publisher kann nichts mehr installieren oder aktualisieren.
- Die empfohlene sichere Version wird im Panel angeboten, aber nicht still installiert.
- Schlüsselrotation und Widerruf laufen über eine neue `root.json`. Ein widerrufener Schlüssel macht alle seine Signaturen ab der neuen Root-Version ungültig. Das wird im Lab getestet.

### 6. Paket

- Ein Paket ist eine zip-Datei mit Name `<id>-<version>.zip`. Ein veröffentlichtes Paket wird nie geändert. Eine Korrektur ist eine neue Version.
- Grenzen beim Entpacken, geprüft vor dem Schreiben:
  - Pfade nur relativ und mit `/`. Kein `..`, kein Laufwerk, kein absoluter Pfad, kein Backslash, kein `:`.
  - Keine Symlinks, keine Gerätedateien, keine Duplikate (auch nicht nach Groß- und Kleinschreibung).
  - Keine reservierten Windows-Namen (`CON`, `NUL`, `COM1` und so weiter).
  - Jede Datei steht in `files` des Manifests mit passendem sha256 (ADR 0005 Punkt 3).
  - Größe: `declarative` höchstens 1 MB entpackt, `functional` höchstens 5 MB. Höchstens 200 Einträge. Kompressionsverhältnis je Datei höchstens 100:1.
- Stimmen-Pakete sind größer und kommen vorerst weiter mit dem Setup (`tools/make_setup.py`), nicht über den Katalog.
- Jedes Paket hat eine SBOM (`sbom.json`, CycloneDX-Form) mit allen Abhängigkeiten und ihren Versionen. `functional`-Pakete dürfen nur Abhängigkeiten nutzen, die gepinnt im gebündelten Python liegen. Eigene Wheels sind im ersten Marketplace nicht erlaubt.

### 7. Pipeline (Marketplace §12)

`tools/make_modules.py` baut und prüft in dieser Reihenfolge:
1. Manifest gegen Schema v2 (ADR 0005).
2. Lizenz und Pflichtangaben.
3. Dateiliste und Hashes.
4. Secret-Scan über `tools/beta_scenarios/scan_files.py`.
5. Abhängigkeiten gegen die gepinnte Liste.
6. SBOM.
7. Resolver-Probe gegen den Startkatalog (kein neuer Konflikt ohne Erklärung).
8. Lab-Tests des Pakets.
9. Paket bauen, `targets` eintragen (Kanal `internal`).
10. `snapshot` und `timestamp` signieren.

Die Ausgabe liegt in `trinity-build\marketplace\repo\`. Ein Upload findet nicht statt.

## So gebaut (Schritt 8, 2026-11-29)

**Schlüssel und Ablage**
- Fünf Schlüssel statt vier: Zu `root`, `targets`, `snapshot` und `timestamp` kommt je Publisher ein Delegations-Schlüssel (`publisher-trinity.pem`). Die Delegationen liegen als eigene signierte Dateien unter `repo/delegations/<publisher>.json` und laufen nach 180 Tagen ab.
- Die echten Schlüssel wurden am 2026-11-29 mit `tools/make_modules.py --init-keys` angelegt. Ausgegeben wurden nur die Schlüssel-IDs. Ein zweites `--init-keys` bricht ab und überschreibt nichts (Schreiben mit `open("xb")`).
- `tools/setup/marketplace_root.json` ist byte-gleich mit `repo/root/1.root.json`. Sie enthält nur öffentliche Schlüssel.
- `--refresh` signiert jede Rolle neu, die in weniger als 30 Tagen abläuft. Die Versionen steigen dabei.

**Client (`backend/services/catalog.py`)**
- Quellen sind vorerst nur lokale Ordner (`marketplace.sources`, höchstens 5). Eine fehlende Quelle wird übersprungen, die nächste versucht. Statt `Range` setzt der Client eine `.part`-Datei fort. Eine HTTP-Quelle braucht denselben Code mit `Range`, kommt aber erst mit der Öffnung nach außen.
- Downloads liegen unter `extensions/.catalog/downloads/`, nicht in `.staging`. Erst ein Paket mit passender Länge und passendem sha256 verlässt die `.part`-Datei. Ein falscher Hash löscht sie.
- Ein abgelehnter Refresh (Signatur, Rollback, Freeze, Ablauf, fremde Delegation) speichert einen Sperrgrund im Stand. Installation und Update sind dann gesperrt, installierte Module laufen weiter. Der nächste gültige Refresh hebt die Sperre auf.
- Ohne erreichbare Quelle bleibt der letzte geprüfte Stand unverändert. Ist er abgelaufen, sind Installation und Update gesperrt, installierte Module laufen weiter.
- Die Versionen jeder Rolle zählen über eine Rotation hinweg weiter und fangen nie wieder bei 1 an. So greift der Rollback-Schutz auch nach einer Rotation. Metadaten, die mit einem zurückgezogenen Schlüssel signiert sind, lehnt der Client ab (`meta.signature`).
- Kaputte Metadaten (Schlüssel-ID kein Text, einzelne Surrogate, zu tiefe Verschachtelung) lehnt der Client als `meta.signature` bzw. `meta.format` ab, statt abzustürzen. Ein unerwarteter Fehler einer Quelle bricht den Refresh nicht ab, die nächste Quelle wird versucht. Eine gesperrte Vorversion wird nie wiederhergestellt (Sicherheitsreview 2026-11-29).

**Sperrliste und Herkunft**
- Ein gesperrter Publisher hält auch seine schon installierten Module an, nicht nur neue Installationen (strenger als Punkt 5). Ihre Daten bleiben.
- `extensions/.catalog/verified.json` merkt sich je Modul die Fingerprints, die über den Katalog kamen. So zeigt die Liste `source: catalog` nur für geprüfte Stände.
- Eine ältere Katalogversion als die installierte wird abgelehnt. Zurück geht es nur über „Vorversion wiederherstellen“ (Rollback-Schutz auch auf Paketebene).

**Pipeline (`tools/make_modules.py`)**
- `kind: functional` wird bis Schritt 9 abgelehnt (Extension Host, gepinnte Abhängigkeiten). Die Pipeline baut nur deklarative Pakete.
- Ein Kanalwechsel geht nur eine Stufe höher (`internal` → `preview` → `beta` → `stable`). Eine gesperrte Version wird nie befördert.
- Der Secret-Scan nutzt die Dateiregeln aus `scan_files.py` und zusätzlich die Schlüsselmuster der Datenschleuse (`data_gate._SECRET_PATTERNS`). `scan_files.py` findet jetzt in jeder Datei einen privaten PEM-Schlüssel, gleich welcher Endung.
- `requires` und `optional` dürfen nur auf mitgelieferte Module oder schon signierte Katalogpakete zeigen (gegen Dependency Confusion).
- Die SBOM (`sbom.json`, CycloneDX) liefert der Autor mit, sie steht wie jede Datei mit Hash in `files`. Die Pipeline prüft nur ihre Form, sie erzeugt keine. Für deklarative Pakete ist die Liste der Komponenten leer. Mit `functional` (Schritt 9) kommt der Abgleich der Komponenten gegen die gepinnte Liste.
- Lizenzen nur aus einer festen SPDX-Liste: Apache-2.0, MIT, BSD-2-Clause, BSD-3-Clause, ISC, MPL-2.0, CC0-1.0, CC-BY-4.0.
- Schritt 8 der Pipeline (Lab-Tests des Pakets) prüft dieselben Bytes über `read_package`. Die Installation im Lab-Profil belegt `backend/tests/test_make_modules.py`.

**Rotation**
- `--rotate <rolle>` legt einen neuen Schlüssel an. Der alte wandert nach `keys/retired/<rolle>-<id>.pem` und wird nie gelöscht. Eine Root-Rotation ist mit dem alten und dem neuen Root-Schlüssel signiert. Eine Publisher-Rotation ändert nur die Delegation in `targets`.

**Belege:** `backend/tests/test_catalog.py` (12 Tests, alle sieben Fälle aus Marketplace §11.4) und `backend/tests/test_make_modules.py` (13 Tests). Die Lab-Matrix (`tools/beta_scenarios/marketplace_lab/matrix.json`) führt §11.4 als abgedeckt.

## Folgen

- Gebündelte Module unter `modules/` brauchen keinen Katalog. Ihr Vertrauen kommt aus `modules/index.json.sig` (ADR 0005 Punkt 9), signiert mit dem Update-Schlüssel beim Setup-Bau.
- Abgelehnt wurde Sigstore mit Transparenz-Log: Es braucht einen externen Dienst. Für den Start mit nur internen Publishern reicht TUF-lite. Für die Öffnung nach außen wird es neu bewertet.
