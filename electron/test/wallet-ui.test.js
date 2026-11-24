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

  it("das Panel Wallet zeigt die Wörter nur bis zur Prüfung, löst nie selbst Zahlungen aus", () => {
    const panel = read("panel-wallet.js");
    assert.match(panel, /P\.register\("wallet", \{/);
    assert.match(panel, /close\(\) \{\s*refs = null;\s*fresh = null;/);                 // Wörter weg mit dem Panel
    assert.match(panel, /if \(data\.result !== false\) \{ fresh = null; render\(ctx\); \}/);
    assert.match(panel, /ctx\.send\(\{ type: "wallet_check", answers \}\)/);
    assert.ok(!/type: "wallet_pay|type: "payment_request/.test(panel));                // keine Zahlung aus dem Panel
    assert.ok(!/\.innerHTML\s*=/.test(panel));
    assert.match(read("index.html"), /data-panel="wallet" aria-pressed="false" id="wallet-btn" title="Wallet" hidden>/);   // 5h: verborgen
  });

  it("Karte: nur letzte 4 Ziffern sichtbar, Eingaben werden nach dem Senden geleert, Entfernen mit Rückfrage", () => {
    const panel = read("panel-wallet.js");
    assert.match(panel, /Karte •••• \$\{info\.card\.last4\}/);
    assert.match(panel, /type: "wallet_card_set", number: number\.value/);
    assert.match(panel, /\[number, month, year, cvc\]\.forEach\(\(el\) => \{ el\.value = ""; \}\)/);
    assert.match(panel, /window\.confirm\("Karte entfernen\?/);
    assert.match(panel, /r\.kind === "card" \? `\$\{r\.amount_eur\} € per Karte`/);
  });

  it("Setup-Schritt Wallet: optional, Wörter weg nach der Prüfung, einschalten erst danach", () => {
    const html = read("setup.html");
    const js = read("setup.js");
    assert.match(html, /<section class="step" data-step="wallet" hidden>/);
    assert.match(html, /<label class="choice" id="wallet-enable-row" hidden>/);
    assert.match(js, /\$\("wallet-enable-row"\)\.hidden = !walletChecked;/);
    assert.match(js, /answers\.wallet = \{ enabled: walletChecked && \$\("wallet-enable"\)\.checked \};/);
    assert.match(js, /Bitte erst die zwei Wörter prüfen/);
    assert.ok(!/\.innerHTML\s*=/.test(js));
  });

  it("die Finanz-Ecke des Displays zeigt den Stand nur bei eingeschaltetem Wallet, ohne Adresse", () => {
    const display = read("display.js");
    assert.match(display, /data\.type === "wallet_summary"/);
    assert.match(display, /title\.textContent = "Trading";/);                          // aus: wie bisher
    assert.ok(!/address/.test(display.slice(display.indexOf("function renderWallet"), display.indexOf("function handleStage"))));
  });

  it("das Goals-Panel setzt ein Budget nur nach Bestätigung und zeigt den Rest", () => {
    const goals = read("panel-goals.js");
    assert.match(goals, /type: "budget_set", goal: goal\.slug, eur, title: goal\.title/);
    assert.match(goals, /window\.confirm\(`Trinity darf für/);
    assert.match(goals, /ctx\.send\(\{ type: "wallet_budgets_get" \}\)/);
    assert.match(goals, /Budget: zurückgestellt \(nicht in 1\.0\), das Wallet ist aus/);
    assert.ok(!/\.innerHTML\s*=/.test(goals));
  });
});
