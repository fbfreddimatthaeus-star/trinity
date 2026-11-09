"use strict";

// Sicherheits-Regressionstests für die TrinityOS Shell (trinity-shell.js +
// shell-preload.js + renderer/shell.{html,js}). Separat von jedem künftigen
// Test für das Tray-HUD (main.js/preload.js/index.html) gehalten, da die
// Shell als eigenständiger Electron-Einstiegspunkt läuft (siehe CLAUDE.md
// "TrinityOS Shell").
//
// Electron lässt sich hier nicht headless starten, deshalb statische Analyse
// des Quellcodes: Härtungsregeln für BrowserWindow/Preload (contextIsolation,
// nodeIntegration, sandbox), der IPC-Vertrag zwischen Main- und
// Preload-Prozess, und riskante Renderer-Patterns (innerHTML mit dynamischem
// Inhalt, eval, Remote-Skripte, fehlende CSP). Keine zusätzlichen
// Abhängigkeiten — nur node:test/node:assert (Node 18+).
//
// Ausführen: npm test  (bzw. node --test)  im Ordner electron/

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
// + appearance-main.js (Anhang D.6, 2026-11-09): get-appearance/appearance für alle Fenster
const mainSrc = fs.readFileSync(path.join(ROOT, "trinity-shell.js"), "utf-8")
  + fs.readFileSync(path.join(ROOT, "appearance-main.js"), "utf-8");
const preloadSrc = fs.readFileSync(path.join(ROOT, "shell-preload.js"), "utf-8");
const rendererSrc = fs.readFileSync(path.join(ROOT, "renderer", "shell.js"), "utf-8");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "shell.html"), "utf-8");

const KNOWN_CHANNELS = ["shell-set-interactive", "shell-config", "get-ws-token", "get-appearance", "appearance"]; // get-ws-token: B7 (2026-09-26)

function has(source, pattern) {
  return pattern.test(source);
}

describe("TrinityOS Shell — BrowserWindow webPreferences bleiben gehärtet", () => {
  it("aktiviert contextIsolation", () => {
    assert.ok(has(mainSrc, /contextIsolation\s*:\s*true/), "contextIsolation:true fehlt");
  });

  it("deaktiviert nodeIntegration und lässt es nie auf true kippen", () => {
    assert.ok(has(mainSrc, /nodeIntegration\s*:\s*false/), "nodeIntegration:false fehlt");
    assert.ok(!has(mainSrc, /nodeIntegration\s*:\s*true/), "nodeIntegration darf nie true sein");
  });

  it("deaktiviert nirgends sandbox, webSecurity oder remote-Module", () => {
    assert.ok(!has(mainSrc, /sandbox\s*:\s*false/), "sandbox darf nicht deaktiviert werden");
    assert.ok(!has(mainSrc, /webSecurity\s*:\s*false/), "webSecurity darf nicht deaktiviert werden");
    assert.ok(!has(mainSrc, /enableRemoteModule/), "enableRemoteModule darf nicht verwendet werden");
    assert.ok(!has(mainSrc, /allowRunningInsecureContent/), "allowRunningInsecureContent darf nicht gesetzt werden");
  });

  it("lädt die UI nur aus der lokalen shell.html, nie per loadURL", () => {
    assert.ok(has(mainSrc, /loadFile\(/), "muss loadFile() nutzen");
    assert.ok(!has(mainSrc, /loadURL\(/), "loadURL() würde Remote-Inhalte erlauben");
  });

  it("behält den shell_enabled-Killswitch aus settings.json (CLAUDE.md Regel 9)", () => {
    assert.ok(
      has(mainSrc, /if\s*\(\s*!settings\.shell_enabled\s*\)/),
      "shell_enabled-Check fehlt — Feature muss einzeln deaktivierbar bleiben"
    );
    assert.ok(has(mainSrc, /app\.quit\(\)/), "Shell muss sich beenden statt leer weiterzulaufen, wenn deaktiviert");
  });

  it("führt keine Shell-Kommandos/eval aus (main + preload)", () => {
    for (const src of [mainSrc, preloadSrc]) {
      assert.ok(!has(src, /require\(\s*["']child_process["']\s*\)/), "kein child_process im Electron-Prozess");
      assert.ok(!has(src, /\beval\s*\(/), "kein eval()");
      assert.ok(!has(src, /new\s+Function\s*\(/), "kein dynamisches new Function()");
    }
  });
});

describe("TrinityOS Shell — Preload exponiert nur eine minimale, feste API", () => {
  const exposeMatch = preloadSrc.match(
    /exposeInMainWorld\(\s*["']trinityShellAPI["']\s*,\s*\{([\s\S]*)\}\s*\)/
  );

  it("nutzt contextBridge.exposeInMainWorld statt direktem window.x = ...", () => {
    assert.ok(exposeMatch, "contextBridge.exposeInMainWorld('trinityShellAPI', ...) nicht gefunden");
    assert.ok(!has(preloadSrc, /window\.\w+\s*=/), "kein direktes Schreiben auf window im Preload");
  });

  it("exponiert exakt die erwarteten Methoden — nichts Zusätzliches unbemerkt", () => {
    const body = exposeMatch[1];
    const keys = [...body.matchAll(/(^|\n)\s*(\w+)\s*:/g)].map((m) => m[2]).sort();
    assert.deepStrictEqual(keys, ["getAppearance", "getWsToken", "onAppearance", "onConfig", "setInteractive"].sort());
  });

  it("reicht ipcRenderer nie roh durch, nur über feste, bekannte Channel-Namen", () => {
    assert.ok(!has(preloadSrc, /:\s*ipcRenderer\b/), "ipcRenderer darf nicht direkt exponiert werden");
    const channels = [...preloadSrc.matchAll(/ipcRenderer\.(?:send|on)\(\s*["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(channels.length > 0, "keine IPC-Channels im Preload gefunden");
    for (const ch of channels) {
      assert.ok(KNOWN_CHANNELS.includes(ch), `unbekannter/undokumentierter IPC-Channel im Preload: ${ch}`);
    }
  });
});

describe("TrinityOS Shell — IPC-Vertrag zwischen Main- und Preload-Prozess stimmt überein", () => {
  it("jeder vom Preload gesendete Channel hat einen Handler im Main-Prozess", () => {
    const sent = [...preloadSrc.matchAll(/ipcRenderer\.send\(\s*["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(sent.length > 0, "keine gesendeten Channels gefunden");
    for (const ch of sent) {
      assert.ok(
        new RegExp(`ipcMain\\.(?:on|handle)\\(\\s*["']${ch}["']`).test(mainSrc),
        `Main-Prozess registriert keinen Handler für "${ch}"`
      );
    }
  });

  it("jeder vom Preload abonnierte Channel wird im Main-Prozess auch tatsächlich gesendet", () => {
    const listened = [...preloadSrc.matchAll(/ipcRenderer\.on\(\s*["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(listened.length > 0, "keine abonnierten Channels gefunden");
    for (const ch of listened) {
      assert.ok(
        new RegExp(`webContents\\.send\\(\\s*["']${ch}["']`).test(mainSrc),
        `Main-Prozess sendet nie auf Channel "${ch}", auf den der Preload hört`
      );
    }
  });

  it("das Interactive-Flag vom (potenziell kompromittierten) Renderer wird zu echtem Boolean gezwungen", () => {
    assert.ok(
      has(mainSrc, /setIgnoreMouseEvents\(\s*!interactive/),
      "Handler muss den IPC-Wert vor Gebrauch mit ! zu Boolean coercen, statt ihn roh durchzureichen"
    );
  });
});

describe("TrinityOS Shell — Renderer (shell.js) vermeidet riskante DOM-/JS-Patterns", () => {
  it("setzt .innerHTML nie mit dynamischem Inhalt (nur zum Leeren erlaubt)", () => {
    const assignments = [...rendererSrc.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)].map((m) => m[1].trim());
    assert.ok(assignments.length > 0, "erwartete mindestens eine innerHTML-Zuweisung (renderQuickAccess-Reset)");
    for (const rhs of assignments) {
      assert.ok(
        rhs === '""' || rhs === "''",
        `innerHTML wird mit nicht-leerem/dynamischem Wert gesetzt: ${rhs} — bitte textContent/createElement verwenden`
      );
    }
  });

  it("rendert Backend-Text (WS-Notify, Quick-Access-Label) über textContent statt innerHTML", () => {
    assert.ok(has(rendererSrc, /el\.textContent\s*=\s*text/), "showNotification muss textContent verwenden");
    assert.ok(has(rendererSrc, /el\.textContent\s*=\s*item\.label/), "renderQuickAccess muss textContent verwenden");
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
});

describe("TrinityOS Shell — shell.html lädt keine Remote-Ressourcen und trägt eine CSP", () => {
  it('lädt Skripte nur lokal (kein <script src="http...">)', () => {
    const srcs = [...htmlSrc.matchAll(/<script[^>]+src=["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(srcs.length > 0, "keine <script>-Tags gefunden");
    for (const s of srcs) {
      assert.ok(!/^https?:\/\//.test(s), `Remote-Skript in shell.html: ${s}`);
    }
  });

  it("trägt eine Content-Security-Policy mit restriktivem default-src", () => {
    // Achtung: der CSP-Wert selbst enthält einfache Anführungszeichen
    // ('none', 'self', ...) — die Value-Quote per Backreference matchen,
    // sonst bricht ein naiver [^"']-Charset am ersten inneren ' ab.
    const cspMatch = htmlSrc.match(
      /<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i
    );
    assert.ok(cspMatch, "shell.html hat keine Content-Security-Policy <meta>-Tag");
    assert.match(cspMatch[2], /default-src\s+'(none|self)'/);
  });
});
