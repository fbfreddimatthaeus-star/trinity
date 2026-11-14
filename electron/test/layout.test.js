"use strict";

// Anhang D.6 Stufe 2 (D.10 Schritt 5): Layout an festen Stellen — nur feste Klassen, nie freies CSS.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const L = require(path.join(ROOT, "renderer", "layout.js"));
const read = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf-8");

function fakeDoc() {
  const node = () => {
    const set = new Set();
    return { classList: { toggle: (c, on) => (on ? set.add(c) : set.delete(c)), has: (c) => set.has(c) } };
  };
  const panel = node();
  const sections = Object.fromEntries(["relevant", "activity", "memory", "models"].map((s) => [s, node()]));
  return {
    panel, sections,
    doc: {
      getElementById: (id) => (id === "panel" ? panel : null),
      querySelector: (sel) => sections[(sel.match(/data-sec="([a-z]+)"/) || [])[1]] || null,
    },
  };
}

describe("layout.js", () => {
  it("setzt nur feste Klassen und blendet nur bekannte Abschnitte aus", () => {
    const { doc, panel, sections } = fakeDoc();
    L.apply(doc, { right_column: false, right_width: "breit", density: "kompakt", font: "system", hide_sections: ["memory", "chat"] });
    for (const c of ["layout-no-right", "layout-right-wide", "layout-dense", "layout-font-system"]) assert.ok(panel.classList.has(c), c);
    assert.ok(sections.memory.classList.has("layout-hidden"));
    assert.ok(!sections.activity.classList.has("layout-hidden"));
    L.apply(doc, {});                                            // Standard: alles wieder zurück
    for (const c of ["layout-no-right", "layout-right-wide", "layout-dense", "layout-font-system"]) assert.ok(!panel.classList.has(c), c);
    assert.ok(!sections.memory.classList.has("layout-hidden"));
  });

  it("unbekannte Werte werden Standard", () => {
    assert.deepEqual(L.sanitize({ right_width: "500px", density: "x", font: "Comic Sans", hide_sections: "alle" }),
      { right_column: true, right_width: "normal", density: "normal", font: "geist", hide_sections: [] });
  });

  it("das HUD lädt layout.js, wendet es bei extensions_info an, und die Breite steht vor den Breakpoints", () => {
    const html = read("renderer", "index.html");
    assert.match(html, /<script src="layout\.js"><\/script>/);
    assert.ok(html.indexOf("#panel.layout-right-wide{") < html.indexOf("#panel.side-r-compact{--side-r:48px;}"),
      "ein kleines Fenster (Breakpoint) muss die Layout-Breite überstimmen");
    assert.match(read("renderer", "panel-extensions.js"), /window\.TrinityLayout\?\.apply\(document, data\.layout \|\| \{\}\)/);
  });
});
