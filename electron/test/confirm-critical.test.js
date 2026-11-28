"use strict";

// Marketplace Schritt 3b (ADR 0006 Punkt 3, Stufe B): Electron Main zeigt Restore und Update nur für ein vom Backend
// gezeichnetes Angebot an und zeichnet die Zusage gegen. Gegenstück: backend/services/confirm_gate.py.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

const { verifyOffer, signConsent, mac, MAX_TEXT } = require("../confirm-critical");
const settingsIO = require("../settings-io");

const KEY = Buffer.from([...Array(32).keys()]).toString("hex");
const NONCE = "0123456789abcdef0123456789abcdef";
const read = (file) => fs.readFileSync(path.join(__dirname, "..", file), "utf8");

describe("Gegenzeichnung durch Electron Main", () => {
  const text = "Backup „b.zip“ wiederherstellen?\n\nAlle Bereiche werden ersetzt.";
  const offer = { nonce: NONCE, text, mac_b: mac(KEY, "req", NONCE, text) };

  it("prüft das Angebot des Backends: nur ein passender MAC öffnet den Dialog", () => {
    assert.equal(verifyOffer(KEY, offer), true);
    assert.equal(verifyOffer(KEY, { ...offer, text: text + " " }), false, "anderer Text");
    assert.equal(verifyOffer(KEY, { ...offer, nonce: "f".repeat(32) }), false, "andere Nonce");
    assert.equal(verifyOffer(KEY, { ...offer, mac_b: "0".repeat(64) }), false, "gefälschter MAC");
    assert.equal(verifyOffer("ab".repeat(32), offer), false, "anderer Schlüssel");
    assert.equal(verifyOffer(null, offer), false, "kein Schlüssel");
    for (const bad of [null, "x", { ...offer, nonce: "XYZ" }, { ...offer, mac_b: 5 }, { ...offer, text: "" },
      { ...offer, text: "x".repeat(MAX_TEXT + 1) }]) {
      assert.equal(verifyOffer(KEY, bad), false, JSON.stringify(bad)?.slice(0, 40));
    }
  });

  it("rechnet dieselben MACs wie das Backend", () => {
    const python = path.join(__dirname, "..", "..", "venv", "Scripts", "python.exe");
    if (!fs.existsSync(python)) return;          // ohne venv (frischer Checkout) nur die Node-Seite
    const script = "import sys; from backend.services.confirm_gate import mac; k=bytes(range(32)); "
      + "print(mac(k,'req',sys.argv[1],sys.argv[2])); print(mac(k,'ok',sys.argv[1]))";
    const [req, ok] = execFileSync(python, ["-c", script, NONCE, text], { cwd: path.join(__dirname, "..", ".."), encoding: "utf8" })
      .trim().split(/\r?\n/);
    assert.equal(req, offer.mac_b);
    assert.equal(ok, signConsent(KEY, NONCE));
  });

  it("liest den Schlüssel neben settings.json, nie über IPC an ein Fenster", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-ck-"));
    const before = process.env.TRINITY_SETTINGS_PATH;
    process.env.TRINITY_SETTINGS_PATH = path.join(dir, "settings.json");
    try {
      assert.equal(settingsIO.readConfirmKey(), null);
      fs.writeFileSync(path.join(dir, "confirm_key"), `${KEY}\n`);
      assert.equal(settingsIO.readConfirmKey(), KEY);
    } finally {
      if (before === undefined) delete process.env.TRINITY_SETTINGS_PATH;
      else process.env.TRINITY_SETTINGS_PATH = before;
      fs.rmSync(dir, { recursive: true, force: true });
    }
    for (const preload of ["preload.js", "shell-preload.js", "display-preload.js", "setup-preload.js"]) {
      assert.ok(!/confirm_key|readConfirmKey/.test(read(preload)), preload);
    }
  });

  it("main.js: nur das Hauptfenster, erst prüfen, dann eigener Dialog mit Abbrechen als Standard", () => {
    const main = read("main.js");
    const handler = main.slice(main.indexOf('ipcMain.handle("confirm-critical"'));
    assert.match(handler, /^ipcMain\.handle\("confirm-critical", async \(event, offer\) => \{\s*if \(!isFromMainWindow\(event\)\) return null;/);
    assert.ok(handler.indexOf("verifyOffer(") < handler.indexOf("showMessageBox("), "erst prüfen, dann fragen");
    assert.match(handler, /buttons: \["Abbrechen", "Fortfahren"\],\s*defaultId: 0, cancelId: 0/);
    assert.match(handler, /return response === 1 \? \{ sig: confirmCritical\.signConsent\(key, offer\.nonce\) \} : null;/);
    assert.match(read("preload.js"), /confirmCritical: \(offer\) => ipcRenderer\.invoke\("confirm-critical", offer\)/);
  });

  it("panels.js: Stufe B geht zu Electron Main, Stufe A fragt im HUD, ein Abbruch meldet confirm_cancelled", () => {
    const src = read("renderer/panels.js");
    const answer = src.slice(src.indexOf("async function answerOffer"), src.indexOf("return {\n      openPanel"));
    assert.match(answer, /offer\.tier === "B"[\s\S]{0,200}api\?\.confirmCritical\?\.\(\{ nonce: offer\.nonce, text: offer\.text, mac_b: offer\.mac_b \}\)/);
    assert.match(answer, /reply = \{ \.\.\.request, nonce: offer\.nonce, sig: signed\.sig \}/);
    assert.match(answer, /deliver\(\{ type: "confirm_cancelled", action: offer\.action, request \}\)/);
    assert.match(src, /if \(data\.type === "confirm_offer"\) \{\s*answerOffer\(data\);\s*return true;/);
  });
});
