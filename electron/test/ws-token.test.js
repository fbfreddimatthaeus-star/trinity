"use strict";

// B7 (2026-09-26): WebSocket-Token. Das Backend schreibt bei jedem Start einen Token
// neben settings.json (backend/main.py write_ws_token); Verbindungen mit Origin file://
// brauchen ihn. Hier: Electron liest ihn richtig und JEDES Fenster hängt ihn an.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf-8");

describe("settings-io.readWsToken", () => {
  it("liest den Token neben settings.json frisch bei jedem Aufruf, ohne Datei null", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-ws-token-"));
    const before = process.env.TRINITY_SETTINGS_PATH;
    process.env.TRINITY_SETTINGS_PATH = path.join(dir, "settings.json");
    try {
      const { readWsToken } = require(path.join(ROOT, "settings-io.js"));
      assert.equal(readWsToken(), null);
      fs.writeFileSync(path.join(dir, "ws_token"), "erster\r\n");
      assert.equal(readWsToken(), "erster");
      fs.writeFileSync(path.join(dir, "ws_token"), "zweiter");       // Backend neu gestartet
      assert.equal(readWsToken(), "zweiter");
      fs.writeFileSync(path.join(dir, "ws_token"), "   ");
      assert.equal(readWsToken(), null);
    } finally {
      if (before === undefined) delete process.env.TRINITY_SETTINGS_PATH;
      else process.env.TRINITY_SETTINGS_PATH = before;
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe("jedes Fenster verbindet sich mit Token", () => {
  const renderers = {
    "renderer/app.js": "trinityAPI", "renderer/shell.js": "trinityShellAPI",
    "renderer/display.js": "trinityDisplayAPI", "renderer/setup.js": "setupAPI",
  };
  for (const [file, api] of Object.entries(renderers)) {
    it(`${file}: holt den Token über ${api}.getWsToken und hängt ihn URL-kodiert an`, () => {
      const src = read(file);
      assert.ok(src.includes(`await window.${api}?.getWsToken?.()`));
      // Marketplace 3b: das HUD meldet sich als client=hud — nur dort gehen kritische Aktionen (Selbstauskunft, ADR 0006)
      const hud = file === "renderer/app.js" ? "&client=hud" : "";
      assert.ok(src.includes(`\`\${WS_URL}/?token=\${encodeURIComponent(token)}${hud}\``), file);
      if (!hud) assert.ok(!src.includes("client=hud"), `${file} ist kein HUD`);
      assert.ok(/async function connect\(\)/.test(src));
      assert.ok(!/new WebSocket\(WS_URL\)/.test(src), "noch eine Verbindung ohne Token");
    });
  }

  it("alle vier Preloads bieten getWsToken, alle drei Hauptprozesse beantworten get-ws-token", () => {
    for (const preload of ["preload.js", "shell-preload.js", "display-preload.js", "setup-preload.js"]) {
      assert.match(read(preload), /getWsToken: \(\) => ipcRenderer\.invoke\("get-ws-token"\)/, preload);
    }
    // Marketplace Schritt 3c: nur die eigene Seite bekommt den Token (ipc-guard.js), im HUD-Prozess auch der Wizard
    assert.match(read("main.js"), /ipcMain\.handle\("get-ws-token", \(event\) => \(isFromMainWindow\(event\) \|\| setupWindow\.isFromWizard\(event\)\s*\? settingsIO\.readWsToken\(\) : null\)\)/);
    for (const [entry, check] of [["trinity-shell.js", "isFromShell"], ["trinity-display.js", "isFromDisplay"]]) {
      assert.match(read(entry), new RegExp(`ipcMain\\.handle\\("get-ws-token", \\(event\\) => \\(${check}\\(event\\) \\? readWsToken\\(\\) : null\\)\\)`), entry);
    }
  });
});
