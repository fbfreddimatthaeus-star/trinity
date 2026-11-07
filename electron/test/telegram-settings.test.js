"use strict";

// Telegram einrichten und Textwerte im Settings-Panel (2026-11-07, Zieldatei 7.1 Kriterium 8).

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const { buildTelegramPatch } = require("../telegram-settings");
const read = (rel) => fs.readFileSync(path.join(__dirname, "..", rel), "utf-8");

describe("Telegram-Einrichtung ohne settings.json", () => {
  it("nimmt Bot-Token und Nutzer-ID an, sonst nichts", () => {
    const built = buildTelegramPatch({ bot_token: " 123456789:AAH-abcdefghijklmnopqrstuvwxyz012345 ", allowed_user_id: "123456789" });
    assert.ok(built.ok);
    assert.deepEqual(built.patch, { telegram: { bot_token: "123456789:AAH-abcdefghijklmnopqrstuvwxyz012345", allowed_user_id: "123456789" } });
    assert.equal(buildTelegramPatch({ chat_id: "1" }).ok, false);
    assert.equal(buildTelegramPatch({ bot_token: "kein token" }).ok, false);
    assert.equal(buildTelegramPatch({ allowed_user_id: "@name" }).ok, false);
    assert.equal(buildTelegramPatch({}).ok, false);
  });

  it("der Token geht per IPC und settings-io (geschützter Speicher), nie per WebSocket", () => {
    assert.match(read("main.js"), /ipcMain\.handle\("save-telegram-settings"[\s\S]*?buildTelegramPatch\(input\)[\s\S]*?settingsIO\.updateSettings\(built\.patch\)/);
    assert.match(read("preload.js"), /saveTelegramSettings: \(patch\) => ipcRenderer\.invoke\("save-telegram-settings", patch\)/);
    const panel = read("renderer/panel-connect.js");
    assert.match(panel, /ctx\.api\.saveTelegramSettings\(patch\)/);
    assert.ok(!/send\(\{[^}]*bot_token/.test(panel), "kein Token über ctx.send");
    assert.match(read("secret-store.js"), /"telegram\.bot_token"/);
  });

  it("Settings-Panel: Textwerte für Wohnort und Browser mit Speichern-Knopf", () => {
    const panels = read("renderer/panels.js");
    assert.match(panels, /if \(item\.kind === "text"\)/);
    assert.match(panels, /"weather\.location": \["Wohnort fürs Wetter"/);
    assert.match(panels, /"apps\.browser": \["Browser"/);
  });
});
