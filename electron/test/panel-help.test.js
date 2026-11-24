"use strict";

// Hilfe je Panel (Zieldatei 27.7, 2026-11-18): jedes Panel der linken Leiste hat einen kurzen Hilfetext, den der
// „?“-Knopf im Panel-Kopf ein- und ausblendet. Nur textContent, nie innerHTML.
const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf-8");
const html = read("renderer/index.html");
const panels = read("renderer/panels.js");
const helpSrc = read("renderer/panel-help.js");
const Help = require(path.join(ROOT, "renderer", "panel-help.js"));

const railIds = [...html.matchAll(/class="rail-btn[^"]*"[^>]*data-panel="([a-z]+)"/g)].map((m) => m[1]);

describe("Hilfe je Panel — Texte", () => {
  it("jedes Panel der Leiste hat einen Hilfetext, und es gibt keinen ohne Panel", () => {
    assert.equal(railIds.length, 22);
    for (const id of railIds) assert.ok(Help.text(id).length > 40, `Hilfe fehlt: ${id}`);
    assert.deepEqual(Object.keys(Help.TEXTS).sort(), [...railIds].sort());
  });

  it("kurz: höchstens drei Sätze, keine Auszeichnung", () => {
    for (const [id, text] of Object.entries(Help.TEXTS)) {
      const sentences = text.split(/[.!?](?:\s|$)/).filter((s) => s.trim());
      assert.ok(sentences.length <= 3, `${id}: ${sentences.length} Sätze`);
      assert.doesNotMatch(text, /[<>]/, id);
    }
  });

  it("unbekanntes Panel: leerer Text, auch für geerbte Namen", () => {
    assert.equal(Help.text("gibt-es-nicht"), "");
    assert.equal(Help.text("toString"), "");
  });
});

describe("Hilfe je Panel — Verdrahtung und Sicherheit", () => {
  it("kein innerHTML", () => {
    assert.doesNotMatch(helpSrc, /\.(?:innerHTML|outerHTML)|insertAdjacentHTML/);
  });

  it("„?“-Knopf vor dem Schließen-Knopf, Skript vor panels.js", () => {
    const help = html.indexOf('id="side-panel-help"');
    assert.ok(help > html.indexOf('class="sp-head"') && help < html.indexOf('id="side-panel-close"'));
    assert.match(html, /id="side-panel-help"[^>]*aria-expanded="false"/);
    assert.match(html, /\.sp-help\[hidden\]\{display:none;\}/);
    assert.ok(html.indexOf('src="panel-help.js"') > 0 && html.indexOf('src="panel-help.js"') < html.indexOf('src="panels.js"'));
  });

  it("panels.js blendet den Knopf je Panel ein und setzt den Text nur als text", () => {
    assert.match(panels, /TrinityPanelHelp\?\.text\(id\)/);
    assert.match(panels, /h\("div", \{ class: "sp-help-box", text: helpText/);
    assert.match(panels, /helpBtn\.setAttribute\("aria-expanded"/);
  });
});
