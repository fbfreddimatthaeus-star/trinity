# TRINITY — Oberer Bildschirm (Ambient Display) · Umsetzungs-Spec

> **ENTFERNT am 2026-11-28 (Nutzer-Anweisung).** Das Fenster, seine Dateien und `npm run display` gibt es nicht mehr. Projektionen zeigt der Workspace im HUD. Diese Spec bleibt nur als Geschichte.

> Ablegen als `trinity/TRINITY_DISPLAY_SPEC.md`. Claude Code: diese Datei ist die
> Vorgabe für ein neues Renderer-Fenster. Design-Referenz liegt als HTML-Entwurf
> vor (`Trinity Oberer Bildschirm.dc.html`, separat), diese Spec ist bindend.
> Nach der Umsetzung STATUS.md ergänzen.

## 1. Was gebaut wird

Ein dritter Electron-Renderer neben Tray-HUD (`renderer/index.html`) und Shell
(`renderer/shell.html`): ein **Vollbild-Fenster für den oberen Monitor**, das
dauerhaft läuft und Trinity als Präsenz zeigt — keine Fenster, keine Icons.
Der **zweite Bildschirm** bleibt Ausgabefläche für Inhalte (Bilder, Website-
Designs, Screenshots), gesteuert aus demselben Prozess.

### Neue Dateien
```
electron/trinity-display.js          # Main-Prozess, eigenes BrowserWindow (analog trinity-shell.js)
electron/display-preload.js
electron/renderer/display.html
electron/renderer/display.js
electron/renderer/display-styles.css
electron/renderer/orb.js             # Canvas-Rendering Kugel + Hintergrundlicht
backend/services/alpaca_service.py   # neu, siehe §6
```
Bestehende Dateien bleiben unverändert außer:
`electron/package.json` (`npm run display`), `config/settings.example.json`
(neue Blöcke `display`, `alpaca`), `backend/main.py` (Broadcast `finance`,
`stage`), `backend/agents/orchestrator.py` (neuer Intent `stage`).

### Start
Kein Autostart (gleiche Vorgabe wie Shell). Start über
`start-trinity-display.bat` oder `npm run display`; Beenden über Strg+C in der
Startkonsole mit `shutdownDisplay()` analog `trinity-shell.js`.

## 2. Drei Modi

Ein Fenster, drei Zustände. Umschalten per Sprachbefehl, Hotkey und WS-Signal —
kein sichtbares Menü im Betrieb (die Chip-Leiste im Entwurf ist nur Demo).

| Modus | Auslöser | Layout |
|---|---|---|
| `ambient` | Standard, Rückfall nach 60 s ohne Aktion | Kugel groß und zentriert, vier Ecken belegt |
| `builder` | Win+B, „Trinity Builder", Geste offene Hand | Kugel klein oben rechts, links Struktur-Graph, rechts Konfiguration |
| `stage` | „Zeig mir … auf Bildschirm 2", Drop einer Datei | Kugel klein oben rechts, links Inhaltsbühne, rechts Warteschlange |

Übergang Kugel groß ⇄ klein: 700 ms, `cubic-bezier(.4,0,.2,1)`, Größe und
Position gleichzeitig. Kugel-Canvas nie neu erzeugen — dasselbe Element
umhängen, damit die Animation nicht springt.

## 3. Die Kugel

Canvas 2D, 760×760 intern, CSS-Größe `min(46vh,660px)` (ambient) bzw.
`min(15vh,170px)` (klein). Ein `requestAnimationFrame`-Loop für Kugel und
Hintergrund zusammen.

Aufbau pro Frame, in dieser Reihenfolge:
1. **Hof** — Radialgradient außerhalb der Kugel, Lila `145,132,217` innen,
   Grün `80,220,160` außen, Alpha aus Zustand + Pegel.
2. **Marmor** — in die Kugel geclippt. Basis `#141822`. Sechs bis acht
   Schlieren als Radialgradienten, gezeichnet mit
   `filter: blur(R*0.16) saturate(1.75) brightness(1.28)`.
   Lila (`#7a68d8`, `#b5abfc`, `#d2cefd`) additiv (`screen`, Alpha 0.92),
   Grün (`#10c97a`, `#2fe28f`, `#6bf5ae`) und die helleren Lila-Adern
   (`#8f7ff0`, `#c9c2ff`) deckend (`source-over`, Alpha 0.70) darüber —
   sonst summiert `screen` den Blaukanal und die Kugel wird grau-lavendel.
   Positionen aus Sinus/Kosinus mit unterschiedlichen Frequenzen pro Schliere.
3. **Adern** — drei `multiply`-Flecken `#1b1d24`, Alpha 0.20, für Kontrast.
4. **Kugel-Shading** — Licht oben links (`rgba(255,255,255,0.22)`), Rand nach
   außen bis `rgba(12,13,21,0.78)`.
5. **Randlicht** — Kreislinie `rgba(210,206,253, .20 + Pegel*.5)` plus grüner
   Bogen oben `rgba(110,240,176, .14 + Pegel*.35)`.

### Zustände (aus dem WS-Typ `state` der Hauptapp, keine neue Logik)
| Zustand | Tempo | Amplitude | Hof | Drift | Zeile darunter |
|---|---|---|---|---|---|
| `idle` | 0.16 | 0.10 | 0.55 | 0.5 | „Hey Jarvis — oder Win+J." |
| `listening` | 0.62 | 0.34 | 1.00 | 1.5 | laufende Transkription |
| `thinking` | 1.15 | 0.20 | 0.80 | 3.0 | aktives Modell, z. B. `qwen2.5:14b · lokal` |
| `speaking` | 0.48 | 0.46 | 0.95 | 1.0 | gesprochener Satz |

Pegel: `level += (target - level) * 0.09` pro Frame, `target` aus Amplitude und
zwei Sinus-Termen. Sobald der STT-Stream echte RMS-Werte liefert, `target`
direkt daraus speisen (Feld `level` im WS-Typ `state`, 0–1).

## 4. Hintergrundlicht

Zweite Canvas-Ebene, `position:absolute; inset:0`, 1920×1080 intern,
`pointer-events:none`, hinter allem. Fünf Lichtfelder, `lighter`,
`filter: blur(90px)`, Alpha 0.10–0.20.

Das Schweben muss **ungleichmäßig** sein: pro Feld eigene, nicht ganzzahlig
verwandte Frequenzen (z. B. 0.011 / 0.017 / 0.019 / 0.023 / 0.029 / 0.031 /
0.037 / 0.041 / 0.047 / 0.053), Position aus zwei überlagerten Termen
unterschiedlicher Frequenz, dazu eigene langsame Alpha- und Radius-Modulation.
Kein gemeinsamer Takt, keine Schleife die sich sichtbar wiederholt. Helligkeit
insgesamt gekoppelt an den Kugel-Hof (`0.75 + 0.35 * glow`), damit der Raum beim
Zuhören leicht mitatmet.

## 5. Ambient — Belegung der vier Ecken

- **oben links** Uhr `clamp(38px,5.4vh,64px)`, Datum, Wortmarke „Trinity",
  Sitzungsdauer.
- **oben rechts** Service-Zeilen mit Statuspunkt: Backend, Ollama (`ollama ps`),
  aktives Modell, Whisper, Stimme, Wake-Word. Darunter eine Zeile
  „Bildschirm 2: <Titel>". Grün `#7fd6a8` = läuft, Gelb `#e0c477` = mit
  Einschränkung, Grau = aus.
- **unten links** Alpaca (§6).
- **unten rechts** Kosten heute aus `logs/tokens.json` + `budget_state.json`,
  darunter die nächsten Scheduler-Jobs (Briefing 07:00, Self-Optimize 03:30,
  Kosten-Report Fr 18:00) und die Zahl der Eskalationen heute.

Alle vier Blöcke absolut positioniert mit `clamp()`-Abständen, damit sie auf
1080p und 1440p gleich sitzen. Mittelkorridor für Zustandszeile:
`max-width: min(720px, 28vw)` — sonst läuft sie in die Ecken.

## 6. Alpaca-Finanzstand (neu)

`backend/services/alpaca_service.py`, Architektur-Regel 1 und 4 gelten:
Try/Except mit Fallback, Keys nur aus `config/settings.json`.

```json
"alpaca": {
  "enabled": false,
  "key_id": "",
  "secret_key": "",
  "base_url": "https://paper-api.alpaca.markets",
  "poll_seconds": 60
}
```

Endpunkte: `GET /v2/account` (equity, last_equity, buying_power, cash),
`GET /v2/positions`, `GET /v2/clock` (Marktstatus). Tagesveränderung aus
`equity - last_equity`. Kein Handel, keine Order-Endpunkte — dieselbe Logik wie
der fehlende `gmail.send`-Scope: Order-Methoden existieren nicht.

Broadcast als neuer WS-Typ `finance`:
```json
{"type":"finance","provider":"alpaca","market":"open","equity":128430.72,
 "day_change":1742.18,"day_change_pct":1.37,"buying_power":42118.04,"cash":21059.02,
 "positions":[{"symbol":"NVDA","qty":120,"market_value":38412.0,"unrealized_plpc":3.82}]}
```
Anzeige: Depotwert groß, Tagesveränderung daneben (grün `#6ef0b0` / rot
`#e08a8a`), Buying Power und Cash als Zeile, maximal fünf Positionen nach
Marktwert, Fußzeile „Paper-Konto · Stand hh:mm". Ohne Keys zeigt der Block
„Alpaca nicht verbunden" statt zu verschwinden.

## 7. Builder-Modus

Links Struktur-Graph in einem Koordinatenraum 1000×520, `preserveAspectRatio="none"`,
Knoten als absolut positionierte Karten (`translate(-50%,-50%)`), Kanten als
kubische SVG-Pfade zwischen den Knotenkoordinaten.

Knoten (Quelle: bestehende Services):
`Wake-Word`, `STT`, `Telegram`, `Shell/HUD` → `Orchestrator` →
`ModelRouter` → `Ollama`, `Claude`; `Orchestrator` → `MemoryService` → `Vault`;
`ModelRouter` → `TokenLog` → `BudgetGuard` → zurück auf `ModelRouter`
(gestrichelt grün = Sperre); `ModelRouter` → `TTS`; `Orchestrator` → `WindowsAgent`.

Farbcode Kicker: Eingänge neutral, Mind lila (`--color-accent-300`, zusätzlich
Accent-Rahmen), Memory grün `#6ef0b0`, Motion neutral hell.

Rechts vier Karten, Inhalte wie `renderer/builder.html`: Quick-Access
(Chips + Eingabefeld, schreibt nur `shell.quick_access_apps`), Routing
(primär/Fallback/Coder/Eskalationsregel/Budget), Vault & Stimme (Pfad,
`tts.voice_file`, Anleitung), Gesten (Mapping aus `hand_tracking.py`, sichtbar
als inaktiv solange `config.hand_tracking.enabled` false).

Auto-Close-Timer des alten Builder-Fensters entfällt hier: Rückfall nach
`ambient` nach 60 s ohne Interaktion.

## 8. Bildschirm 2 als Bühne

Der zweite Monitor ist Ausgabefläche, nicht Bedienfläche. Neuer WS-Typ `stage`:
```json
{"type":"stage","action":"show","kind":"image|url|file|note",
 "src":"C:/…/entwurf3.png","title":"Shell-Design, Entwurf 3","meta":"2560×1440"}
```
`action`: `show`, `queue`, `fullscreen`, `clear`.

Im Display-Fenster zeigt der `stage`-Modus, **was** auf Bildschirm 2 läuft:
Quellzeile (Pfad/URL + Auflösung), großer Vorschaubereich, Leiste mit vier
Ablagen für die Warteschlange, rechts Warteschlange, Quellenwahl
(Vault, Screenshot, URL, Zwischenablage) und Anzeige-Status.

Auf Bildschirm 2 selbst ein zweites, rahmenloses `BrowserWindow` auf dem
Display mit Index aus `config.display.stage_display_index`:
- `kind: image|file` → `<img>` eingepasst, dunkler Rand, kein Zoom-UI
- `kind: url` → `<webview>`/`BrowserView` mit der URL, kein Chrome, kein Eingabefeld
- `kind: note` → Markdown aus dem Vault, gerendert in derselben Typografie
Inhalt bleibt stehen bis zum nächsten Befehl (kein Timeout).

Neuer Intent `stage` im Orchestrator, geprüft **vor** `windows` (sonst greift
„zeig/öffne" als App-Befehl). Keywords: `zeig`, `zeige`, `bildschirm 2`,
`zweiter bildschirm`, `design`, `screenshot`. Destruktiv-Prüfung bleibt vorn.

## 9. Optik — verbindlich

Farben, Typografie und Abstände aus dem Nocturne-Token-Set des Entwurfs; keine
neuen Werte erfinden.
- Grund `#161826`, Fläche `#232532`, Text `#e9e9ed`, Akzent `#9184d9`
- Inter, Überschriften Gewicht 500 — nicht fetter, Hierarchie über Größe
- Radien 4/8/14 px, Abstände 2.8/5.6/8.4/11.2/16.8/22.4 px
- Statusfarben: grün `#7fd6a8`, gelb `#e0c477`, rot `#e08a8a`, Neongrün der
  Kugel `#6ef0b0`
- Buttons sind Umrandung, keine Füllung; Fokus `2px solid var(--color-accent)`
- Kein reines Schwarz, kein reines Weiß, keine flächigen Akzentfüllungen

## 10. Definition of Done

- [ ] `npm run display` öffnet das Fenster auf dem Monitor aus `config.display.index`, Strg+C beendet sauber
- [ ] Kugel läuft in allen vier Zuständen, Übergang groß ⇄ klein ohne Sprung
- [ ] Hintergrundlicht schwebt sichtbar unregelmäßig (kein erkennbarer Takt über 2 Minuten Beobachtung)
- [ ] `state`-Broadcast der Hauptapp steuert Kugel und Zeile ohne eigene Backend-Änderung
- [ ] Alpaca-Block zeigt echte Paper-Konto-Daten; ohne Keys sauberer Hinweis statt Absturz
- [ ] Kosten- und Job-Block lesen echte Werte aus `logs/tokens.json` und `budget_state.json`
- [ ] Builder-Modus zeigt den Graphen und schreibt Quick-Access korrekt in `settings.json` zurück
- [ ] `stage`-Befehl per Sprache zeigt Bild, Datei und URL auf Bildschirm 2, `clear` räumt auf
- [ ] Bestehende Tray-App und Shell laufen unverändert weiter (Regressionstest: Chat, `remember`, `windows`)
