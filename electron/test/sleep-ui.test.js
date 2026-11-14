"use strict";

// Zieldatei 11.6 (2026-11-10): Tageszyklus im HUD — Kopfzeile Standby/Schlaf, Panel mit Herzschlag und Rücknahme.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const read = (...p) => fs.readFileSync(path.join(__dirname, "..", "renderer", ...p), "utf8");

describe("Schlaf im HUD", () => {
  it("die Kopfzeile zeigt Standby bzw. Schlaf nur, wenn Trinity nicht arbeitet", () => {
    const html = read("index.html");
    assert.match(html, /id="stat-cycle" role="status"[^>]*hidden>/);
    assert.match(html, /data-panel="sleep"/);
    assert.match(html, /<script src="panel-sleep\.js"><\/script>/);
    const panel = read("panel-sleep.js");
    assert.match(panel, /const show = data && data\.enabled !== false && data\.state && data\.state !== "work";/);
    assert.match(panel, /onConnected\(ctx\) \{\s*ctx\.send\(\{ type: "cycle_get" \}\)/);
  });

  it("jede Korrektur der Nacht lässt sich einzeln zurücknehmen, Einschätzungen sind als solche markiert", () => {
    const panel = read("panel-sleep.js");
    assert.match(panel, /ctx\.send\(\{ type: "sleep_undo", id: c\.id \}\)/);
    assert.match(panel, /EINSCHÄTZUNG: \$\{c\.text\}/);
    assert.match(panel, /type: "sleep_now"/);
    assert.ok(!/\.innerHTML\s*=/.test(panel));
  });
});
