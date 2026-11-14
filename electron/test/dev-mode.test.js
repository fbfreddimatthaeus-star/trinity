"use strict";

// Zieldatei 6.4 (2026-11-10): Entwicklermodus — dauerhaft sichtbar in der Kopfzeile, Einschalten nur mit Satz und Zeitraum.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const DevMode = require("../renderer/dev-mode");
const read = (...p) => fs.readFileSync(path.join(__dirname, "..", "renderer", ...p), "utf8");

describe("Entwicklermodus im HUD", () => {
  const now = Date.parse("2026-11-10T12:00:00Z");

  it("zeigt die Restzeit aufgerundet und blendet nach Ablauf aus", () => {
    assert.equal(DevMode.badgeText({ active: true, until: "2026-11-10T12:41:00Z" }, now), "noch 41 min");
    assert.equal(DevMode.badgeText({ active: true, until: "2026-11-10T14:05:00Z" }, now), "noch 2 h 05 min");
    assert.equal(DevMode.badgeText({ active: true, until: "2026-11-10T11:59:00Z" }, now), "");
    assert.equal(DevMode.badgeText({ active: false, until: "2026-11-10T13:00:00Z" }, now), "");
    assert.equal(DevMode.badgeText(null, now), "");
    assert.equal(DevMode.minutesLeft("kaputt", now), 0);
  });

  it("die Kopfzeile hat die Anzeige, das Settings-Panel schickt Satz und Zeitraum ans Backend", () => {
    const html = read("index.html");
    assert.match(html, /id="stat-devmode" role="status"[^>]*hidden>/);
    assert.match(html, /<script src="dev-mode\.js"><\/script>/);
    const panels = read("panels.js");
    assert.match(panels, /type: "dev_mode_enable", sentence: sentence\.value, minutes: Number\(minutes\.value\)/);
    assert.match(panels, /type: "dev_mode_disable"/);
    assert.match(panels, /onConnected\(ctx\) \{\s*ctx\.send\(\{ type: "dev_mode_get" \}\)/);
    assert.match(panels, /window\.TrinityDevMode\?\.apply\(document, data\)/);
  });
});
