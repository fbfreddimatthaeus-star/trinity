"use strict";

// Regressionstests für den Builder-Modus (Zieldatei Block 8) — ersetzt
// trinity-builder.test.js, das die alte, jetzt entfernte eigenständige
// trinity-builder.js/renderer/builder.{html,js} abgedeckt hat. Der Builder
// ist jetzt ein zweiter Modus im Haupt-HUD-Fenster (main.js/index.html/
// app.js/builder-view.js) statt eines eigenen BrowserWindows.
//
// Statische Analyse des Quellcodes, keine zusätzlichen Abhängigkeiten (Node
// 18+, node:test/node:assert). Ausführen: npm test (bzw. node --test) im
// Ordner electron/

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const mainSrc = fs.readFileSync(path.join(ROOT, "main.js"), "utf-8");
const preloadSrc = fs.readFileSync(path.join(ROOT, "preload.js"), "utf-8");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "index.html"), "utf-8");
const appSrc = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");
const builderViewSrc = fs.readFileSync(path.join(ROOT, "renderer", "builder-view.js"), "utf-8");

function has(source, pattern) {
  return pattern.test(source);
}

describe("Builder-Modus — kein eigenes BrowserWindow mehr (Zieldatei 8.1.1)", () => {
  it("main.js spawnt keinen separaten Builder-Prozess mehr", () => {
    assert.ok(!has(mainSrc, /child_process/), "child_process/spawn-Import sollte entfernt sein");
    // Ein Kommentar darf die alte Datei zur historischen Einordnung nennen
    // (siehe Zeile zu Regel 9 oben) — geprüft wird nur, dass sie nicht mehr
    // tatsächlich referenziert/geladen wird (join/require/spawn-Aufruf).
    assert.ok(
      !has(mainSrc, /(?:join|require)\([^)]*trinity-builder\.js/),
      "main.js sollte trinity-builder.js nicht mehr laden/referenzieren"
    );
  });

  it("die alte eigenständige Builder-Datei existiert nicht mehr", () => {
    assert.ok(!fs.existsSync(path.join(ROOT, "trinity-builder.js")));
    assert.ok(!fs.existsSync(path.join(ROOT, "renderer", "builder.html")));
    assert.ok(!fs.existsSync(path.join(ROOT, "renderer", "builder3d.js")));
  });

  it("registriert Alt+B als Standard (Win+B gehört der Windows-Taskleiste) und schickt ein toggle-builder-Signal", () => {
    assert.ok(has(mainSrc, /settings\.shortcuts\.builder\)\s*\|\|\s*["']Alt\+B["']/), "Alt+B sollte der Standard-Shortcut sein");
    assert.ok(has(mainSrc, /webContents\.send\(\s*["']toggle-builder["']/));
  });

  it("Block B3: Builder-Shortcut ist über shortcuts.builder konfigurierbar, mit Alt+B als Ausweiche", () => {
    assert.ok(has(mainSrc, /function\s+configuredBuilderShortcut/));
    assert.ok(has(mainSrc, /settings\.shortcuts\s*&&\s*settings\.shortcuts\.builder/));
    assert.ok(has(mainSrc, /["']Alt\+B["']/), "Alt+B-Ausweiche fehlt");
  });

  it("behält den builder.enabled-Killswitch aus settings.json (CLAUDE.md Regel 9)", () => {
    assert.ok(has(mainSrc, /function\s+builderEnabled/));
    assert.ok(has(mainSrc, /settings\.builder\s*&&\s*settings\.builder\.enabled/));
  });

  it("ein Fenster für beide Modi; die gemerkte Größe bleibt beim Wechsel (2026-11-09, kein setSize mehr)", () => {
    assert.ok(has(mainSrc, /ipcMain\.on\(\s*["']resize-for-builder["']/));
    assert.ok(has(mainSrc, /ipcMain\.on\(\s*["']resize-for-chat["']/));
    assert.ok(!has(mainSrc, /mainWindow\.setSize\(/));
    assert.ok(has(mainSrc, /windowState\.track\(mainWindow, stateFile\)/));
  });

  it("beantwortet get-builder-enabled mit dem echten builder.enabled-Wert (Cleanup 2026-09-12)", () => {
    // Marketplace Schritt 3c: nur für das HUD selbst (ipc-guard.js)
    assert.ok(has(mainSrc, /ipcMain\.handle\(\s*["']get-builder-enabled["']\s*,\s*\(event\)\s*=>\s*isFromMainWindow\(event\)\s*&&\s*builderEnabled\(\)\s*\)/));
  });

  it("Haupt-BrowserWindow bleibt gehärtet (contextIsolation/nodeIntegration unverändert)", () => {
    assert.ok(has(mainSrc, /contextIsolation\s*:\s*true/));
    assert.ok(has(mainSrc, /nodeIntegration\s*:\s*false/));
  });
});

describe("preload.js — minimale, bewusste IPC-Fläche", () => {
  it("exponiert nur die erwarteten trinityAPI-Funktionen", () => {
    assert.ok(has(preloadSrc, /onWinJ\s*:/));
    assert.ok(has(preloadSrc, /onToggleBuilder\s*:/));
    assert.ok(has(preloadSrc, /resizeForBuilder\s*:/));
    assert.ok(has(preloadSrc, /resizeForChat\s*:/));
    assert.ok(has(preloadSrc, /isBuilderEnabled\s*:/));
    assert.ok(!has(preloadSrc, /openBuilder\s*:/), "alte openBuilder-Bridge sollte entfernt sein");
  });

  it("nutzt weiterhin contextBridge statt direktem nodeIntegration-Zugriff", () => {
    assert.ok(has(preloadSrc, /contextBridge\.exposeInMainWorld/));
  });
});

describe("index.html — CSP: seit dem Blueprint-Builder (2026-09-23) keine externen Skripte mehr", () => {
  it("hat eine Content-Security-Policy mit restriktivem default-src", () => {
    const cspMatch = htmlSrc.match(
      /<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i
    );
    assert.ok(cspMatch, "index.html hat keine Content-Security-Policy <meta>-Tag");
    // Marketplace Schritt 3c (ADR 0006 Punkt 4): nichts ohne ausdrückliche Quelle
    assert.match(cspMatch[2], /default-src\s+'none'/);
    for (const rule of ["object-src 'none'", "base-uri 'none'", "form-action 'none'"]) {
      assert.ok(cspMatch[2].includes(rule), rule);
    }
  });

  it("script-src erlaubt nur 'self' — kein externer Skript-Host mehr", () => {
    const cspMatch = htmlSrc.match(/content=(["'])((?:(?!\1)[\s\S])+)\1/i);
    const scriptSrcMatch = cspMatch[2].match(/script-src\s+([^;]+);/);
    assert.ok(scriptSrcMatch, "kein script-src in der CSP gefunden");
    assert.deepEqual(scriptSrcMatch[1].trim().split(/\s+/), ["'self'"]);
  });

  it("jedes <script src> ist lokal — die 3D-CDN-Bibliotheken (three, 3d-force-graph) sind entfernt", () => {
    const srcs = [...htmlSrc.matchAll(/<script[^>]+src=["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(srcs.length > 0, "keine <script>-Tags gefunden");
    for (const s of srcs) assert.ok(!/^https?:\/\//.test(s), `unerwartetes Remote-Skript: ${s}`);
    assert.ok(!/3d-force-graph|three\.min\.js|three-spritetext/.test(srcs.join(" ")));
  });

  it("connect-src erlaubt nur den lokalen WebSocket-Server", () => {
    const cspMatch = htmlSrc.match(/content=(["'])((?:(?!\1)[\s\S])+)\1/i);
    assert.match(cspMatch[2], /connect-src\s+ws:\/\/localhost:8765/);
  });
});

describe("app.js — Builder-Modus-Orchestrierung", () => {
  it("verbindet den WebSocket nur zu localhost, nie zu einem Remote-Host", () => {
    const match = appSrc.match(/WS_URL\s*=\s*["']([^"']+)["']/);
    assert.ok(match, "WS_URL-Konstante nicht gefunden");
    assert.match(match[1], /^ws:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/?$/);
  });

  it("besitzt genau einen Wechsel-Pfad je Richtung (open/closeBuilderMode), keine Duplikate", () => {
    assert.equal((appSrc.match(/function\s+openBuilderMode/g) || []).length, 1);
    assert.equal((appSrc.match(/function\s+closeBuilderMode/g) || []).length, 1);
  });

  it("reagiert auf open_builder/close_builder vom Backend UND auf Win+B lokal", () => {
    assert.ok(has(appSrc, /data\.type\s*===\s*["']open_builder["']/));
    assert.ok(has(appSrc, /data\.type\s*===\s*["']close_builder["']/));
    assert.ok(has(appSrc, /onToggleBuilder/));
  });

  it("ruft nie eval/Function/document.write auf", () => {
    assert.ok(!has(appSrc, /\beval\s*\(/));
    assert.ok(!has(appSrc, /new\s+Function\s*\(/));
    assert.ok(!has(appSrc, /document\.write\s*\(/));
  });

  it("blendet builder-link aus, wenn builder.enabled=false ist (Cleanup 2026-09-12)", () => {
    assert.ok(has(appSrc, /isBuilderEnabled\s*\(\)/));
    assert.ok(has(appSrc, /builderLink\.hidden\s*=\s*true/));
  });
});

describe("builder-view.js — Renderer vermeidet riskante DOM-/JS-Patterns", () => {
  it("setzt .innerHTML überhaupt nicht mehr (Build-Redesign 2026-09-23: auch das Leeren läuft über removeChild)", () => {
    assert.ok(!has(builderViewSrc, /\.innerHTML\s*=/), "builder-view.js soll nur createElement/textContent nutzen");
  });

  it("rendert Node-Label/Meta/Log-Text über textContent statt innerHTML", () => {
    assert.ok(has(builderViewSrc, /\.textContent\s*=/));
  });

  it("ruft nie eval/Function/document.write auf", () => {
    assert.ok(!has(builderViewSrc, /\beval\s*\(/));
    assert.ok(!has(builderViewSrc, /new\s+Function\s*\(/));
    assert.ok(!has(builderViewSrc, /document\.write\s*\(/));
  });

  it("sendet Toggle-/Positions-Nachrichten über die von app.js gereichte send()-Funktion, öffnet keinen eigenen Socket", () => {
    assert.ok(!has(builderViewSrc, /new\s+WebSocket\s*\(/), "builder-view.js darf keine eigene WS-Verbindung aufmachen");
    assert.ok(has(builderViewSrc, /sendFn\?\.\(/));
  });

  it("kennt die vier Node-Typen der Zieldatei (8.2.6) und zeigt sie in der Palette der Vorlage", () => {
    // Seit 2026-09-23 flache Blueprint-Blöcke statt 3D-Formen: der Typ steckt
    // in der Blockklasse, die Farbe in der Akzentkante (index.html .lo-block.*::before).
    assert.ok(has(builderViewSrc, /agent: "Agent", service: "Service", model: "Modell", store: "Speicher"/));
    assert.match(htmlSrc, /\.lo-block\.agent::before\{background:var\(--accent\);\}/);
    assert.match(htmlSrc, /\.lo-block\.service::before\{background:var\(--star\);\}/);
    assert.ok(!has(builderViewSrc, /#00d4ff|#0088cc/), "alte Cyan/Blau-Knotenfarben sollen weg sein");
  });

  it("Nutzer-Wunsch 2026-09-23: kein 3D-Modell mehr im Builder (weder ForceGraph3D noch three.js)", () => {
    const code = builderViewSrc.replace(/\/\/.*$/gm, ""); // Kommentare dürfen die Historie erklären
    assert.ok(!/ForceGraph3D|THREE\.|Geometry\(/.test(code), "3D-Reste in builder-view.js");
    assert.ok(!has(builderViewSrc, /new\s+vis\.Network/), "altes vis-network sollte entfernt sein");
    assert.ok(has(builderViewSrc, /createElementNS\(SVG_NS, "path"\)/), "Verbindungen als SVG-Linien fehlen");
  });
});

describe("Fixes 2026-11-12", () => {
  it("zweiter Start holt das laufende Fenster nach vorn statt ein zweites HUD zu öffnen", () => {
    assert.match(mainSrc, /requestSingleInstanceLock\(\)/);
    assert.match(mainSrc, /app\.on\("second-instance"/);
    assert.match(mainSrc, /hasSwitch\("remote-debugging-port"\)/); // Prüfläufe neben dem echten Trinity
  });

  it("ein Knopf mit hidden ist wirklich unsichtbar (all:unset hob das Attribut auf)", () => {
    assert.match(htmlSrc, /\.sp-btn\[hidden\]\{display:none;\}/);
  });
});
