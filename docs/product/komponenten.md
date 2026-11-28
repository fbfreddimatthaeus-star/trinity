# Komponenten und Tokens (Zieldatei 55, Produktreife Schritt 3)

Stand 2026-11-24. Dieses Dokument ordnet jede Komponente aus 55.6 einer vorhandenen Klasse oder einem Modul zu. Neue Panels nutzen nur diese Bausteine. Eigene Klassen je Panel nur für Layout, nie für Farben, Rundungen oder Zustände.

Kennzeichnung: **vorhanden** (schon im Code, nur benannt), **neu** (in Schritt 3 ergänzt), **offen** (noch nicht gebaut).

## Tokens (`electron/renderer/tokens.css`)

Eine Datei für alle drei Fenster (`index.html`, `setup.html`, `shell.html`; das Ambient Display ist seit 2026-11-28 entfernt). Sie wird nach `fonts/fonts.css` und vor dem Seiten-`<style>` geladen.

| Gruppe | Namen | Herkunft |
|---|---|---|
| Flächen | `--color-app-bg`, `--color-workspace`, `--color-raised`, `--color-overlay` | Aliase auf `--bg`, `--surface`, `--surface-2`, `--elevated` |
| Text | `--color-text-primary`, `-secondary`, `-meta`, `-disabled` | Aliase auf `--text`, `--text-muted`, `--text-meta`, `--text-faint` |
| Linien | `--color-border`, `--color-divider` | Aliase auf `--border`, `--line` |
| Akzent | `--color-accent`, `--color-focus`, `--color-info`, `--accent-soft`, `--accent-line` | aus `--accent` / `--accent-hi` |
| Status | `--color-success`, `--color-warning`, `--color-error` | feste Werte `--success #8FBF9F`, `--warning #D9B979`, `--danger #D98A7A` |
| Raster | `--space-1` … `--space-10` = 4/8/12/16/24/32/40 px | 55.5 |
| Radius | `--radius-sm` 4, `--radius-md` 8, `--radius-lg` 14 | dieselbe Skala wie `--r-chip`/`--r-card`/`--r-float` im HUD |
| Control-Höhe | `--control-h` 32 px | |

Die semantischen Namen stehen auf `:root, #panel`. Grund: Das HUD setzt die Theme-Werte auf `#panel` (`appearance.js`). Ein nur auf `:root` deklarierter Alias würde den dort schon aufgelösten Nocturne-Wert erben und den Theme-Wechsel ignorieren.

Die Grundwerte (`--bg`, `--accent` …) bleiben in jeder Seite stehen. Sie sind der Wert vor dem ersten Skript, `appearance.js` überschreibt sie mit dem gewählten Preset. Tests verankern sie (`hud-layout.test.js`).

Statusfarben erreichen auf jeder Fläche jedes Presets mindestens 4,5:1 (gemessen: Erfolg ≥ 6,6, Warnung ≥ 7,2, Fehler ≥ 5,1; Test `design-tokens.test.js`). Status nie nur über Farbe: immer mit Text oder Icon.

„Bewegung reduzieren“: `tokens.css` setzt bei `prefers-reduced-motion: reduce` jede CSS-Animation und jeden Übergang auf 0,01 ms. Canvas-Zeichnungen erreicht das nicht; `core.js` prüft die Einstellung selbst.

## Komponenten

| Komponente (55.6) | Klasse / Modul | Varianten und Zustände | Tastatur | Kennzeichnung |
|---|---|---|---|---|
| Button Primary | `.sp-btn.primary` | Hover, Fokus, deaktiviert, `hidden` | Tab, Enter/Leertaste (natives `<button>`), Fokusring 2 px Akzent | vorhanden |
| Button Secondary | `.sp-btn` | wie oben | wie oben | vorhanden |
| Button Tertiary/Ghost | `.sp-btn.ghost` | ohne Rahmen, Hover hebt auf `--surface-2` | wie oben | neu |
| Button Destructive | `.sp-btn.danger` | Fehlerfarbe erst bei Hover; Aktion immer mit Bestätigung | wie oben | vorhanden |
| Aktionsknopf im Chat | `.action-btn`, `.action-btn.danger` | Akzentrahmen, deaktiviert | wie oben | vorhanden |
| Textfeld | `.sp-input`, `.sp-input.mono` (Code, Schlüssel, Pfade) | Fokus mit Akzentlinie | Tab | vorhanden |
| Auswahl | `.sp-select` | Fokus | Pfeiltasten (nativ) | vorhanden |
| Schalter | `.sp-switch` (verstecktes Checkbox + `span`) | an/aus, Fokusring | Leertaste | vorhanden |
| Badge | `.sp-badge` mit `.on`, `.off`, `.ok`, `.warn`, `.err`, `.info` | Text immer sichtbar, Farbe nur zusätzlich | nicht fokussierbar | vorhanden; `.ok`, `.info` neu, `.warn` auf `--color-warning` |
| Statuszeile | `.sp-status` mit `.ok`, `.err`, `.warn` | ohne eigenes `aria-live`; Ansagen laufen über `#status-banner` (`role=status`) | — | vorhanden; `aria-live` je Panel offen |
| Abschnitt / Karte | `.sp-section`, Zeilen `.sp-row`, `.sp-row.between` | `hidden` | — | vorhanden |
| Leerer Zustand | `.sp-empty`; „Kommt bald“ über `TrinityPanels.comingSoon(def)` mit Icon | — | — | vorhanden |
| Dialog / Seitenpanel | `#side-panel` (`role=dialog`), Aufgaben-Details `#task-details` | offen/geschlossen | Esc schließt, Fokus zurück | vorhanden |
| Befehlspalette | `#cmdk`, `command-palette.js` | Treffer, keine Treffer | Strg+K, Pfeile, Enter, Esc | vorhanden |
| Aufgabenleiste | `task-bar.js` (`render`, `line`), Container `#task-bar` (`role=status`) | läuft, fertig, Fehler | — | vorhanden |
| Icons | `icons.js` (`TrinityIcons.svg(doc, name, opts)`), im Panel `TrinityPanels.icon(name, opts)` | dekorativ `aria-hidden`; mit `label` `role=img` + Name | — | neu |
| Tabelle, Tabs, Toast | — | — | — | offen (kommen mit Schritt 5, wo gebraucht) |

## Icons

Eine Familie: Phosphor 2.1.1 regular, Inline-SVG, Farbe aus `currentColor`, Größe Standard 16 px. Lizenz MIT in `electron/renderer/LICENSE-phosphor.txt`. Neue Icons als Pfad in `icons.js` → `PATHS` ergänzen; der Test prüft, dass jeder im Renderer benutzte Name existiert.

Keine Emoji als UI-Icon (Test `design-tokens.test.js`). Typografische Zeichen ✓ ✗ ✕ ▶ sind Text und bleiben erlaubt.
