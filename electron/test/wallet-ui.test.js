"use strict";

// Zieldatei 4.6 (2026-11-10): Rückfragen zu Zahlungen und Budgets im HUD, Budget je Ziel im Goals-Panel.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const read = (...p) => fs.readFileSync(path.join(__dirname, "..", "renderer", ...p), "utf8");

describe("Wallet im HUD", () => {
  it("Hinweise zeigen Ja/Nein nur für Zahlung und Budget und senden genau die Antwort", () => {
    const app = read("app.js");
    assert.match(app, /const NOTICE_CHOICE_TYPES = \["payment_decide", "budget_decide"\];/);
    assert.match(app, /if \(!NOTICE_CHOICE_TYPES\.includes\(choice\.type\) \|\| typeof choice\.id !== "string"\) continue;/);
    assert.match(app, /send\(\{ type: choice\.type, id: choice\.id, approve: choice\.approve === true \}\)/);
    assert.match(app, /b\.disabled = true/);                                  // kein Doppelklick
  });

  it("das Goals-Panel setzt ein Budget nur nach Bestätigung und zeigt den Rest", () => {
    const goals = read("panel-goals.js");
    assert.match(goals, /type: "budget_set", goal: goal\.slug, eur, title: goal\.title/);
    assert.match(goals, /window\.confirm\(`Trinity darf für/);
    assert.match(goals, /ctx\.send\(\{ type: "wallet_budgets_get" \}\)/);
    assert.match(goals, /Budget: geht, sobald das Wallet an ist/);
    assert.ok(!/\.innerHTML\s*=/.test(goals));
  });
});
