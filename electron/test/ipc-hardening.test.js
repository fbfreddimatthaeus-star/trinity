"use strict";

// Marketplace Schritt 3c (ADR 0006 Punkt 4): jedes Fenster in der Sandbox, Preloads geben nur Daten weiter,
// jeder IPC-Handler prüft zuerst den Absender, kein Fenster navigiert weg oder öffnet neue Fenster.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const read = (file) => fs.readFileSync(path.join(__dirname, "..", file), "utf8");
const WINDOWS = ["main.js", "setup-window.js", "trinity-shell.js", "trinity-display.js"];
const PRELOADS = ["preload.js", "shell-preload.js", "display-preload.js", "setup-preload.js"];
const GUARD = /isFromMainWindow\(event\)|isFromWizard\(event\)|isFromShell\(event\)|isFromDisplay\(event\)|fromRenderer\(event\)/;

describe("Schritt 3c: Fenster", () => {
  it("jedes Fenster läuft in der Sandbox, mit Kontext-Isolation und ohne Node im Renderer", () => {
    for (const file of WINDOWS) {
      const src = read(file);
      assert.match(src, /sandbox: true/, file);
      assert.match(src, /contextIsolation: true/, file);
      assert.ok(!/sandbox: false|nodeIntegration: true|contextIsolation: false|webviewTag: true/.test(src), file);
    }
  });

  it("kein Fenster navigiert weg oder öffnet ein neues Fenster", () => {
    for (const file of WINDOWS) {
      const src = read(file);
      assert.match(src, /webContents\.on\("will-navigate", \(event\) => event\.preventDefault\(\)\)/, file);
      assert.match(src, /webContents\.setWindowOpenHandler\(\(\) => \(\{ action: "deny" \}\)\)/, file);
    }
  });

  it("das Display (fremde Seiten in der Bühne) gibt keine Berechtigung außer Vollbild", () => {
    const src = read("trinity-display.js");
    assert.match(src, /setPermissionRequestHandler\(\(_wc, permission, callback\) =>\s*callback\(permission === "fullscreen"\)\)/);
    assert.match(src, /setPermissionCheckHandler\(\(_wc, permission\) => permission === "fullscreen"\)/);
  });
});

describe("Schritt 3c: IPC", () => {
  it("jeder Handler in den Hauptprozessen prüft zuerst den Absender", () => {
    let count = 0;
    for (const file of [...WINDOWS, "appearance-main.js"]) {
      const src = read(file);
      for (const match of src.matchAll(/ipcMain\.(?:handle|on)\("([\w-]+)", (?:async )?\(event[^)]*\) => /g)) {
        const head = src.slice(match.index, match.index + match[0].length + 120);
        assert.match(head, GUARD, `${file}: ${match[1]} ohne Absenderprüfung`);
        count++;
      }
      assert.ok(!/ipcMain\.(?:handle|on)\("[\w-]+", (?:async )?\(\) =>/.test(src), `${file}: Handler ohne event`);
    }
    assert.ok(count >= 27, `nur ${count} Handler gefunden`);   // Stand 3c: HUD 12, Wizard 9, Display 3, Shell 2, Aussehen 1
  });

  it("Preloads geben nie das IPC-Event oder ipcRenderer an den Renderer", () => {
    for (const file of PRELOADS) {
      const src = read(file);
      assert.ok(!/=> ipcRenderer\.on\(/.test(src), `${file}: on* gibt ipcRenderer zurück`);
      assert.ok(!/ipcRenderer\.on\("[\w-]+", callback\)/.test(src), `${file}: on* reicht das Event weiter`);
      assert.ok(!/exposeInMainWorld\([^)]*ipcRenderer\s*\)/.test(src), file);
    }
  });

  it("Einstellungen speichern nimmt höchstens MAX_SETTINGS_PAYLOAD an", () => {
    const main = read("main.js");
    for (const channel of ["save-provider-settings", "save-telegram-settings"]) {
      const start = main.indexOf(`ipcMain.handle("${channel}"`);
      assert.ok(start > 0, channel);
      assert.match(main.slice(start, start + 300),
        /if \(!sizeOk\(input, MAX_SETTINGS_PAYLOAD\)\) return \{ ok: false, error: "Eingaben zu groß\." \};/, channel);
    }
    const setup = read("setup-window.js");
    const start = setup.indexOf('ipcMain.handle("setup-save"');
    assert.match(setup.slice(start, start + 300), /if \(!sizeOk\(answers, MAX_SETTINGS_PAYLOAD\)\)/);
  });
});
