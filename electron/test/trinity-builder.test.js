"use strict";

// Sicherheits-Regressionstests für die TrinityOS Builder (trinity-builder.js
// + renderer/builder.{html,js}). Eigene Datei, analog zu
// trinity-shell.test.js/trinity-display.test.js. Dieses Fenster hat die
// kleinste IPC-Fläche der drei — gar keinen Preload, gar keine Channels.
//
// Statische Analyse des Quellcodes, keine zusätzlichen Abhängigkeiten (Node
// 18+, node:test/node:assert). Ausführen: npm test (bzw. node --test) im
// Ordner electron/

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const mainSrc = fs.readFileSync(path.join(ROOT, "trinity-builder.js"), "utf-8");
const rendererSrc = fs.readFileSync(path.join(ROOT, "renderer", "builder.js"), "utf-8");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "builder.html"), "utf-8");

function has(source, pattern) {
  return pattern.test(source);
}

describe("TrinityOS Builder — BrowserWindow webPreferences bleiben gehärtet", () => {
  it("aktiviert contextIsolation und deaktiviert nodeIntegration", () => {
    assert.ok(has(mainSrc, /contextIsolation\s*:\s*true/));
    assert.ok(has(mainSrc, /nodeIntegration\s*:\s*false/));
    assert.ok(!has(mainSrc, /nodeIntegration\s*:\s*true/));
  });

  it("deaktiviert nirgends sandbox, webSecurity oder remote-Module", () => {
    assert.ok(!has(mainSrc, /sandbox\s*:\s*false/));
    assert.ok(!has(mainSrc, /webSecurity\s*:\s*false/));
    assert.ok(!has(mainSrc, /enableRemoteModule/));
    assert.ok(!has(mainSrc, /allowRunningInsecureContent/));
  });

  it("hat keinerlei Preload — kleinste mögliche IPC-Fläche der drei Fenster", () => {
    assert.ok(!has(mainSrc, /preload\s*:/), "trinity-builder.js darf keinen Preload registrieren");
    assert.ok(!has(mainSrc, /ipcMain/), "kein ipcMain nötig ohne Preload/Renderer-IPC");
  });

  it("lädt die UI nur aus der lokalen builder.html, nie per loadURL", () => {
    assert.ok(has(mainSrc, /loadFile\(/));
    assert.ok(!has(mainSrc, /loadURL\(/));
  });

  it("behält den builder.enabled-Killswitch aus settings.json (CLAUDE.md Regel 9)", () => {
    assert.ok(
      has(mainSrc, /if\s*\(\s*!\(\s*settings\.builder\s*&&\s*settings\.builder\.enabled\s*\)\s*\)/),
      "builder.enabled-Check fehlt — Feature muss einzeln deaktivierbar bleiben"
    );
    assert.ok(has(mainSrc, /app\.quit\(\)/));
  });

  it("beendet sauber über Strg+C/SIGTERM statt sich auf Task-Manager zu verlassen", () => {
    assert.ok(has(mainSrc, /process\.on\(\s*["']SIGINT["']/));
    assert.ok(has(mainSrc, /process\.on\(\s*["']SIGTERM["']/));
  });

  it("führt keine Shell-Kommandos/eval aus", () => {
    assert.ok(!has(mainSrc, /require\(\s*["']child_process["']\s*\)/));
    assert.ok(!has(mainSrc, /\beval\s*\(/));
    assert.ok(!has(mainSrc, /new\s+Function\s*\(/));
  });
});

describe("TrinityOS Builder — Renderer (builder.js) vermeidet riskante DOM-/JS-Patterns", () => {
  it("setzt .innerHTML nie mit externem/dynamischem Text direkt (nur zum Leeren, Inhalte über textContent)", () => {
    const assignments = [...rendererSrc.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)].map((m) => m[1].trim());
    for (const rhs of assignments) {
      assert.ok(
        rhs === '""' || rhs === "''",
        `innerHTML wird mit nicht-leerem/dynamischem Wert gesetzt: ${rhs} — bitte textContent/createElement verwenden`
      );
    }
  });

  it("rendert Node-Label/Meta/Log-Text über textContent statt innerHTML", () => {
    assert.ok(has(rendererSrc, /\.textContent\s*=/));
  });

  it("ruft nie eval/Function/document.write auf", () => {
    assert.ok(!has(rendererSrc, /\beval\s*\(/));
    assert.ok(!has(rendererSrc, /new\s+Function\s*\(/));
    assert.ok(!has(rendererSrc, /document\.write\s*\(/));
  });

  it("verbindet den WebSocket nur zu localhost, nie zu einem Remote-Host", () => {
    const match = rendererSrc.match(/WS_URL\s*=\s*["']([^"']+)["']/);
    assert.ok(match, "WS_URL-Konstante nicht gefunden");
    assert.match(match[1], /^ws:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/?$/);
  });

  it("schließt das Fenster über die Web-API window.close() statt IPC", () => {
    assert.ok(has(rendererSrc, /window\.close\(\)/));
  });
});

describe("TrinityOS Builder — builder.html lädt keine Remote-Ressourcen und trägt eine CSP", () => {
  it('lädt Skripte nur lokal (kein <script src="http...">)', () => {
    const srcs = [...htmlSrc.matchAll(/<script[^>]+src=["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(srcs.length > 0, "keine <script>-Tags gefunden");
    for (const s of srcs) {
      assert.ok(!/^https?:\/\//.test(s), `Remote-Skript in builder.html: ${s}`);
    }
  });

  it("trägt eine Content-Security-Policy mit restriktivem default-src", () => {
    const cspMatch = htmlSrc.match(
      /<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i
    );
    assert.ok(cspMatch, "builder.html hat keine Content-Security-Policy <meta>-Tag");
    assert.match(cspMatch[2], /default-src\s+'(none|self)'/);
  });
});
