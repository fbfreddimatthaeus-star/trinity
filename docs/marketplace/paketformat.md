# Paketformat

Status: GEPLANT (Marketplace, Schritt 2, 2026-11-28). Gebaut wird in Schritt 4
(Module Manager) und Schritt 8 (Pipeline).

Die Festlegungen stehen in den ADRs:

| Thema | Wo |
|---|---|
| Orte (`modules/`, `extensions/`, `module_data/`) und Herkunft | [ADR 0005](../architecture/adr/0005-modulformat.md) Punkt 1 |
| Modul-IDs `publisher.name`, reservierte Publisher | ADR 0005 Punkt 2 |
| Manifest v2, Pflichtfelder, Abbildung von v1 | ADR 0005 Punkt 3 |
| Extension Points mit Version und Modus | ADR 0005 Punkt 4 |
| Berechtigungen | ADR 0005 Punkt 7 |
| Archiv, Grenzen, SBOM | [ADR 0008](../architecture/adr/0008-signatur-und-katalog.md) Punkt 6 |
| Gebündelte Funktionsmodule (`source: bundled`) | [ADR 0009](../architecture/adr/0009-ueberfuehrung-bestehender-funktionen.md) Punkt 1 |

## Für Bauende: ein Modul in drei Schritten

1. Ordner `<publisher>.<name>/` mit `manifest.json` (v2) und den Dateien, die
   das Manifest unter `files` mit sha256 nennt.
2. Prüfen: `tools/make_modules.py --check <ordner>` (Schritt 8). Es prüft
   Schema, Hashes, Grenzen, Lizenz und Secrets.
3. Bauen und signieren: `tools/make_modules.py --build <ordner> --channel internal`.
   Das Paket kommt in den Kanal Internal, nie direkt nach Stable.

Ein deklaratives Modul enthält nur Daten (JSON, CSS-Tokens, Markdown,
Bilder). Ein Code-Modul hat `kind: functional`, `source: catalog` und ein
`entry`. Es läuft nur im Extension Host (ADR 0007).

## Was abgelehnt wird

Eine Liste der Ablehnungsgründe mit Testfall steht in
[teststrategie.md](teststrategie.md) unter §11.1 und §11.3.
