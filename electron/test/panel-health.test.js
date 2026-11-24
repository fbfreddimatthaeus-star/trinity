"use strict";

// Systemzustand (Produktreife Schritt 5e): reine Anzeige-Helfer aus renderer/panel-health.js
const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const V = require(path.join(__dirname, "..", "renderer", "panel-health.js"));

describe("Systemzustand — Anzeige", () => {
  it("fünf Stufen von kritisch bis in Ordnung, Unbekanntes nie grün", () => {
    assert.deepEqual(V.LEVELS, ["critical", "warning", "unknown", "info", "ok"]);
    assert.deepEqual(Object.keys(V.BADGE).sort(), [...V.LEVELS].sort());
    assert.equal(V.BADGE.critical, "err");
    assert.notEqual(V.BADGE.unknown, "ok");
  });

  it("Zeitpunkt lesbar, ohne Prüfung „nie geprüft“", () => {
    assert.equal(V.checkedText("2026-11-25T09:05:00"), "geprüft 25.11. 09:05");
    assert.equal(V.checkedText(null), "nie geprüft");
    assert.equal(V.checkedText(""), "nie geprüft");
  });

  it("Zusammenfassung nur mit vorhandenen Stufen, dringendste zuerst", () => {
    assert.equal(V.summary({ ok: 4, critical: 1, unknown: 2, warning: 0 }), "1 kritisch · 2 unbekannt · 4 in Ordnung");
    assert.equal(V.summary({}), "");
  });
});
