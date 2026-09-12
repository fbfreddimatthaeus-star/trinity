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

  it("registriert Win+B (Super+B) und schickt ein toggle-builder-Signal statt ein Fenster zu öffnen", () => {
    assert.ok(has(mainSrc, /["']Super\+B["']/), "Super+B (Win+B) sollte weiterhin der Standard-Shortcut sein");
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

  it("registriert IPC-Handler für Fenstergrößenwechsel statt eines zweiten Fensters", () => {
    assert.ok(has(mainSrc, /ipcMain\.on\(\s*["']resize-for-builder["']/));
    assert.ok(has(mainSrc, /ipcMain\.on\(\s*["']resize-for-chat["']/));
    assert.ok(has(mainSrc, /setSize\(/));
  });

  it("beantwortet get-builder-enabled mit dem echten builder.enabled-Wert (Cleanup 2026-09-12)", () => {
    assert.ok(has(mainSrc, /ipcMain\.handle\(\s*["']get-builder-enabled["']\s*,\s*\(\)\s*=>\s*builderEnabled\(\)\s*\)/));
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

describe("index.html — CSP erlaubt nur genau den einen jsdelivr-CDN-Host", () => {
  it("hat eine Content-Security-Policy mit restriktivem default-src", () => {
    const cspMatch = htmlSrc.match(
      /<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i
    );
    assert.ok(cspMatch, "index.html hat keine Content-Security-Policy <meta>-Tag");
    assert.match(cspMatch[2], /default-src\s+'self'/);
  });

  it("script-src erlaubt 'self' + genau den gepinnten jsdelivr-Host, sonst nichts Externes", () => {
    const cspMatch = htmlSrc.match(/content=(["'])((?:(?!\1)[\s\S])+)\1/i);
    const scriptSrcMatch = cspMatch[2].match(/script-src\s+([^;]+);/);
    assert.ok(scriptSrcMatch, "kein script-src in der CSP gefunden");
    const sources = scriptSrcMatch[1].trim().split(/\s+/);
    assert.deepEqual(new Set(sources), new Set(["'self'", "https://cdn.jsdelivr.net"]));
  });

  it("jedes <script src> ist entweder lokal oder eine der drei gepinnten 3D-Builder-CDN-URLs (2026-09-12)", () => {
    const srcs = [...htmlSrc.matchAll(/<script[^>]+src=["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(srcs.length > 0, "keine <script>-Tags gefunden");
    const allowedRemote = [
      /^https:\/\/cdn\.jsdelivr\.net\/npm\/three@\d+\.\d+\.\d+\/build\/three\.min\.js$/,
      /^https:\/\/cdn\.jsdelivr\.net\/npm\/3d-force-graph@\d+\.\d+\.\d+\/dist\/3d-force-graph\.min\.js$/,
      /^https:\/\/cdn\.jsdelivr\.net\/npm\/three-spritetext@\d+\.\d+\.\d+\/dist\/three-spritetext\.min\.js$/,
    ];
    for (const s of srcs) {
      if (/^https?:\/\//.test(s)) {
        assert.ok(allowedRemote.some((re) => re.test(s)), `unerwartetes Remote-Skript: ${s}`);
      }
    }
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
  it("setzt .innerHTML nie mit externem/dynamischem Text direkt (nur zum Leeren, Inhalte über textContent)", () => {
    const assignments = [...builderViewSrc.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)].map((m) => m[1].trim());
    assert.ok(assignments.length > 0, "keine .innerHTML-Zuweisung gefunden — Test evtl. nicht mehr zutreffend");
    for (const rhs of assignments) {
      assert.ok(
        rhs === '""' || rhs === "''",
        `innerHTML wird mit nicht-leerem/dynamischem Wert gesetzt: ${rhs} — bitte textContent/createElement verwenden`
      );
    }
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

  it("kennt die vier Node-Typ-Farben/-3D-Formen aus der Zieldatei (8.2.6)", () => {
    // Sechseck-Prisma/Kugel/Pyramide/Würfel — seit 2026-09-12 echte
    // Three.js-Geometrien statt vis-network-Formnamen (siehe Moduldoc).
    assert.ok(has(builderViewSrc, /CylinderGeometry/), "Sechseck-Prisma (agent) fehlt");
    assert.ok(has(builderViewSrc, /SphereGeometry/), "Kugel (service) fehlt");
    assert.ok(has(builderViewSrc, /ConeGeometry/), "Pyramide (model) fehlt");
    assert.ok(has(builderViewSrc, /BoxGeometry/), "Würfel (store) fehlt");
    assert.ok(has(builderViewSrc, /#00d4ff/));
    assert.ok(has(builderViewSrc, /#0088cc/));
    assert.ok(has(builderViewSrc, /#9184d9/));
    assert.ok(has(builderViewSrc, /#7fd6a8/));
  });

  it("Block-Nutzer-Wunsch 2026-09-12: nutzt ForceGraph3D für einen echten, drehbaren 3D-Raum", () => {
    assert.ok(has(builderViewSrc, /ForceGraph3D\s*\(\s*\)\s*\(/), "ForceGraph3D-Instanziierung fehlt");
    assert.ok(!has(builderViewSrc, /new\s+vis\.Network/), "altes vis-network sollte entfernt sein");
  });
});
