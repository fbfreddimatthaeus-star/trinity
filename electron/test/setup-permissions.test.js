"use strict";

// Zieldatei 27.1 Punkt 9: Berechtigungen als Setup-Schritt. Der Schritt erklärt Programme und Integrationen und gibt
// Ordner nur über die vorhandene WS-Schnittstelle file_access_* frei (Prüfung im Backend) — er schaltet nichts ein.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const logic = require(path.join(ROOT, "setup-logic.js"));
const read = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf-8");

const FRESH = { stt: { input_device: null }, tts: { engine: "pyttsx3" }, setup: { completed: false } };
const DONE = { setup: { age_confirmed: true, operating_mode: "local",
  behavior: { address: "du", tone: "locker", length: "kurz", humor: true } },
appearance: { preset: "titanium" }, stt: { input_device: "Mikro" }, tts: { engine: "xtts" },
api_providers: { groq: { api_key: "@keystore" } } };

describe("Setup-Schritt Berechtigungen (27.1 Punkt 9)", () => {
  it("kommt bei einer frischen Installation vor dem Wallet, sonst nie von selbst", () => {
    const steps = logic.stepsNeeded(FRESH);
    assert.ok(steps.indexOf("permissions") > steps.indexOf("api_key"));
    assert.equal(steps.indexOf("permissions") + 1, steps.indexOf("wallet"));
    assert.ok(!logic.stepsNeeded({ ...FRESH, setup: { operating_mode: "mixed" } }).includes("permissions"));
    assert.deepEqual(logic.stepsNeeded(DONE), []);
    assert.equal(logic.wizardNeeded(DONE), false);
  });

  it("„Einrichtung öffnen“ und der Einzelschritt zeigen ihn", () => {
    assert.ok(logic.stepsForMode(DONE, "all").includes("permissions"));
    assert.deepEqual(logic.stepsForMode(DONE, "permissions"), ["permissions"]);
  });

  it("der Abschluss schreibt keine Freigaben: buildPatch kennt file_access nicht", () => {
    assert.ok(!/file_access/.test(read("setup-logic.js")));
    assert.ok(!/file_access/.test(read("setup-window.js")));
  });

  const html = read("renderer", "setup.html");
  const section = html.match(/data-step="permissions"[\s\S]*?<\/section>/)[0];
  it("hat Dateien, Programme und Integrationen, ohne Schalter zum Einschalten", () => {
    for (const title of ["Dateien", "Programme", "Integrationen"]) assert.match(section, new RegExp(`<h2>${title}</h2>`));
    for (const id of ["perm-folders", "perm-path", "perm-add", "perm-status"]) assert.match(section, new RegExp(`id="${id}"`));
    assert.ok(!/type="checkbox"|type="radio"/.test(section));
    assert.match(section, /Freigeben \(nur lesen\)/);
  });

  const js = read("renderer", "setup.js").replace(/\r\n/g, "\n");   // Checkout mit core.autocrlf: CRLF
  it("gibt Ordner nur lesend und ohne Cloud frei, Anzeige nur über textContent", () => {
    const adds = js.match(/type: "file_access_add"[^}]*/g) || [];
    assert.equal(adds.length, 1);
    assert.match(adds[0], /write: false, cloud: false/);
    assert.match(js, /type: "file_access_get"/);
    assert.match(js, /type: "file_access_remove"/);
    const apply = js.match(/function applyFileAccess[\s\S]*?\n {2}\}\n/)[0];
    assert.ok(!/innerHTML/.test(apply));
    assert.match(apply, /path\.textContent = folder\.path/);
  });

  it("die Hinweise im Schritt stimmen mit dem Code überein", () => {
    // Fenstersteuerung ohne Löschen/Formatieren, Dashboard und Trinity Connect ab Werk nur auf 127.0.0.1
    const agent = read("..", "backend", "services", "windows_agent.py");
    assert.ok(!/def (delete|remove|format)\w*\(/.test(agent));
    const example = JSON.parse(read("..", "config", "settings.example.json"));
    assert.equal(example.dashboard.host, "127.0.0.1");
    assert.equal(example.trinity_connect.host, "127.0.0.1");
    assert.deepEqual(example.extensions.active, []);
    assert.equal(example.telegram.bot_token, "");
    assert.deepEqual(example.file_access.folders, []);
  });
});
