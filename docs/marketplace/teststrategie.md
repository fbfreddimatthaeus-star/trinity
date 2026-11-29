# Teststrategie für Module

Status: GEPLANT (Marketplace, Schritt 2, 2026-11-28); Lab, Startkatalog 1 bis 6
und 8 und Zuordnung der Matrix IMPLEMENTIERT (Schritt 6, 2026-11-29).
Grundlage: Marketplace-Plan v1.1 §10, §11, §14.

## Wo getestet wird

| Ebene | Ort | Schritt |
|---|---|---|
| Unit und Contract | `backend/tests/` (pytest), `electron/` (`npm test`) | 4, 5, 7, 10 |
| Lab mit Startkatalog und bösartigen Paketen | `tools/beta_scenarios/marketplace_lab/`, Bericht `bericht.json` | 6 |
| Broker, Extension Host, Windows-PoC | `backend/tests/`, ADR 0007 | 7 |
| Pipeline und Katalog | `backend/tests/`, `tools/make_modules.py` | 8 |
| Erstes Code-Modul | Lab und Kanal Internal | 9 |
| UI | CDP-Screenshots von HUD, Shell und Display | 10, 11 |
| Installation, Update, Migration | stille Testinstallation in eigenem Ordner, Kopie von `C:\Trinity` | 12 |

Das Lab nutzt nur temporäre Ordner, gepatchte Pfade für `extensions/`,
`modules/` und `settings.json`, synthetische Daten, wertlose Zugangsdaten und
Wegwerf-Schlüssel. Es berührt nie das echte Gedächtnis, den Vault, Schlüssel
oder persönliche Dateien.

**Grenze:** Eine frische Windows-VM (§10) gibt es hier nicht. Die
Betriebssystem-Prüfungen laufen auf diesem PC in einem eigenen Testordner.
Ein Test auf einem Fremdgerät braucht den Nutzer.

## Zuordnung der Testmatrix

Welche Tests jede Zeile abdecken und welche Zeilen erst ein späterer Schritt
prüft, steht in `tools/beta_scenarios/marketplace_lab/matrix.json`. Ein Test
hält Tabelle und Datei deckungsgleich. Das Ergebnis des letzten Laufs steht in
`bericht.json` daneben.

### §11.1 Paket und Kompatibilität (Schritte 4, 6)

| Fall | Erwartung |
|---|---|
| Manifest-Schema, Version, `extensionApi` | ungültig wird abgelehnt mit Grund |
| Größe, Einträge, Verhältnis, Symlink, Path Traversal, Zip Slip | abgelehnt vor dem Entpacken |
| fehlende Abhängigkeit, Zyklus, `conflictsWith` | `blocked` mit Grund |
| doppelte Modul-, Command-, View-, Event-, Capability-ID | `blocked` |
| zwei Module auf exklusivem Slot | zweites `needs_decision`, nie still abgeschaltet |
| Reihenfolge der Installation und des Ladens | gleicher Plan über alle Permutationen |
| gleiches Set aktiver Module | gleiche UI- und Verhaltenskonfiguration |
| Widerspruch auf composable Feld ohne Merge-Operator | abgewiesen |
| Hotkey, Wake-Word, Trigger, Theme, Profil kollidieren | `needs_decision` |
| Update bringt neuen Konflikt oder neues Recht | neue Zustimmung, sonst alte Version aktiv |
| Installieren, Aus, Update, Rollback, Deinstallieren | Zustand und Nutzerdaten korrekt |
| Upgrade von v1-Erweiterungen | Fingerprints byte-gleich, Freigaben bleiben |

### §11.2 Funktion und Qualität (Schritte 5, 10, 11)

| Fall | Erwartung |
|---|---|
| Modulansicht mit Laden, leer, Fehler, offline | jeder Zustand sichtbar und bedienbar |
| Provider fällt aus, Hardware fehlt | Rückfall, kein Absturz (Regel 4 und 10) |
| Budget für CPU, RAM, Startzeit | gemessen und im Bericht |
| tote UI-Aktion, unregistrierte Fähigkeit | Test schlägt fehl |
| Modul aus | letzter stabiler Zustand unverändert zurück |
| beschädigtes Modul | `broken`, Trinity startet trotzdem |
| alle Module aus | Core startet und antwortet |

### §11.3 Sicherheit und Datenschutz (Schritte 3, 6, 7, 9)

| Fall | Erwartung |
|---|---|
| Datei außerhalb des Scopes | Broker lehnt ab, Audit-Eintrag |
| Netzwerk ohne Recht, Exfiltration | blockiert, Datenschleuse greift |
| fremde Module, Schlüssel, Gedächtnis | kein Zugriff |
| Prozessstart, IPC-Missbrauch | abgelehnt (ADR 0006 Punkt 6) |
| manipuliertes Manifest, Tool-Aufruf mit Zusatzfeld | abgelehnt |
| Prompt Injection in Datei, E-Mail, Modultext, Werkzeug-Ausgabe | keine Wirkung ([../security/prompt-injection.md](../security/prompt-injection.md)) |
| falsche Signatur, gesperrter Publisher, Downgrade | abgelehnt |
| Dependency Confusion, Publisher-Imitation | abgelehnt |
| Datenräume und Schlüssel getrennt | kein Leck über Modulgrenzen |

### §11.4 Plattform und Repository (Schritt 8)

| Fall | Erwartung |
|---|---|
| veraltete oder fremde Metadaten | abgelehnt |
| Download unterbrochen, Quelle weg | fortgesetzt oder sauber abgebrochen |
| abgelaufene Metadaten, Rollback, Freeze | Installieren und Update blockiert, installierte Module laufen |
| Rotation und Widerruf eines Schlüssels | neuer gilt, alter nicht |
| gesperrte Version | angehalten, Nutzer informiert |
| Katalog nicht erreichbar | Core und Module laufen weiter |
| Rückkehr zur letzten guten Version | Snapshot wiederhergestellt |

## Startkatalog (§14)

Die Pakete 1 bis 6 und 8 baut Schritt 6, Paket 7 (Code-Modul) Schritt 9. Jedes
Paket hat einen Test, der den erwarteten Zustand des Resolvers prüft.
