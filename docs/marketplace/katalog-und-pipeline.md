# Katalog, Publisher und Veröffentlichung

Status: GEPLANT (Marketplace, Schritt 2, 2026-11-28). Gebaut wird in
Schritt 8.

| Thema | Wo |
|---|---|
| Rollen root, targets, snapshot, timestamp und ihr Ablauf | [ADR 0008](../architecture/adr/0008-signatur-und-katalog.md) Punkt 1 |
| Prüfung im Client (Signatur, Frische, Rollback, Freeze) | ADR 0008 Punkt 2 |
| Publisher und Delegation | ADR 0008 Punkt 3 |
| Kanäle Internal, Preview, Beta, Stable | ADR 0008 Punkt 4 |
| Sperrliste und empfohlene Version | ADR 0008 Punkt 5 |
| Pipeline nach Marketplace §12 | ADR 0008 Punkt 7 |
| Vorfälle | [../security/incident-response.md](../security/incident-response.md) |

## Publisher zum Start

Nur interne Publisher: `trinity` (First-Party) und `local` (eigene Module des
Nutzers, nie im Katalog). Ein fremder Publisher braucht eine Delegation in
`targets` mit eigenem Schlüssel. Das ist für die Öffnung nach außen vorgesehen
und braucht die Freigabe des Nutzers (Marketplace §15.12).

## Wo der Katalog liegt

- **Lokal:** Datei-Repository in `C:\Users\Frederik\trinity-build\marketplace\repo\`.
  Die Schlüssel liegen daneben, nie im Repo, nie in einer Ausgabe.
- **Im Setup:** eine Kopie der Metadaten und der vorinstallierten Pakete.
  Ohne Verbindung laufen installierte Module weiter.
- **Entfernt:** vorbereitet, nicht ausgeführt. Ein Upload zu GitHub oder
  einem anderen Dienst braucht die Freigabe des Nutzers.

## Ablauf einer Version

1. `tools/make_modules.py` prüft, baut, testet im Lab und trägt die Version
   signiert in Internal ein (ADR 0008 Punkt 7). Das deckt Marketplace §12
   Stufen 1, 3, 5, 6 und 8 ab.
2. Manuelle Prüfung nach Risiko (§12 Stufe 7). Bei Code-Modulen immer.
3. Hochstufen nach Preview, Beta, Stable nur einzeln mit
   `tools/make_modules.py --promote <id>@<version> --to <kanal>`. Es gibt
   keinen automatischen Übergang. Ein offener kritischer Befund blockiert.

Was hier ohne Dritte nicht geht: Build in einer isolierten CI-Umgebung
(§12 Stufe 2), statische Analyse und Malware-Scan mit einem externen Dienst
(Stufe 4), geschlossene Beta (Stufe 9). Diese Stufen
werden lokal so weit wie möglich nachgebildet und im Bericht als
„nicht extern geprüft“ markiert.
