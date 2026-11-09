"use strict";

// Anhang D.8 (D.10 Schritt 4a): Untertitel-Leiste der Kurztour — ohne Browser getestet.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const T = require(path.join(ROOT, "renderer", "tour-view.js"));
const read = (...parts) => fs.readFileSync(path.join(ROOT, ...parts), "utf-8");

function fakeDoc() {
  const byId = {};
  function el(tag) {
    const classes = new Set();
    const node = {
      tag, children: [], parentNode: null, textContent: "", attrs: {}, listeners: {},
      classList: {
        add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
        toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)),
      },
      setAttribute(k, v) { this.attrs[k] = v; },
      append(...kids) { for (const k of kids) { k.parentNode = this; this.children.push(k); } },
      appendChild(k) { this.append(k); return k; },
      removeChild(k) { this.children = this.children.filter((c) => c !== k); k.parentNode = null; },
      addEventListener(type, fn) { this.listeners[type] = fn; },
    };
    return node;
  }
  const doc = { body: el("body"), createElement: el, getElementById: (id) => byId[id] || null };
  byId.composer = el("div");
  return { doc, byId };
}

describe("tour-view.js", () => {
  it("zeigt Schritt, Untertitel und hebt die Stelle hervor; Überspringen meldet sich und räumt auf", () => {
    const { doc, byId } = fakeDoc();
    let skipped = 0;
    const view = T.create(doc, { onSkip: () => { skipped += 1; } });
    view.step({ index: 1, total: 5, text: "Jetzt du.", highlight: "composer", waits: true });
    const bar = doc.body.children[0];
    assert.equal(bar.children[0].textContent, "2/5");
    assert.equal(bar.children[1].textContent, "Jetzt du.");
    assert.equal(bar.children[2].textContent, "Überspringen");
    assert.ok(bar.classList.contains("waiting"));
    assert.ok(byId.composer.classList.contains("tour-highlight"));
    view.step({ index: 2, total: 5, text: "Weiter.", highlight: "discover" });   // Ziel fehlt: nichts hervorgehoben
    assert.ok(!byId.composer.classList.contains("tour-highlight"));
    bar.children[2].listeners.click();
    assert.equal(skipped, 1);
    assert.equal(doc.body.children.length, 0);
    assert.equal(view.isOpen(), false);
  });

  it("das HUD lädt die Leiste und reicht tour_step / tour_end / tour_skip durch", () => {
    assert.match(read("renderer", "index.html"), /<script src="tour-view\.js"><\/script>/);
    const app = read("renderer", "app.js");
    assert.match(app, /data\.type === "tour_step"\) \{\s+tourView\?\.step\(data\);/);
    assert.match(app, /data\.type === "tour_end"\) \{\s+tourView\?\.end\(\);/);
    assert.match(app, /onSkip: \(\) => send\(\{ type: "tour_skip" \}\)/);
  });
});

describe("Entdecken (D.10 Schritt 4b)", () => {
  it("Rail-Knopf, Panel und Ziele der Hervorhebung sind da", () => {
    const html = read("renderer", "index.html");
    assert.match(html, /data-panel="discover" aria-pressed="false" id="discover-btn"/);
    assert.match(html, /<script src="panel-discover\.js"><\/script>/);
    for (const id of ["models-btn", "addons-btn", "rr-activity", "builder-link", "composer", "mic-btn", "core-wrap"]) {
      assert.match(html, new RegExp(`id="${id}"`), id);
    }
    for (const id of Object.values(T.TARGETS)) assert.match(html, new RegExp(`id="${id}"`), id);
  });
  it("eine Demo startet nur auf Klick und nur bei verfügbaren Kacheln", () => {
    const js = read("renderer", "panel-discover.js");
    assert.match(js, /const action = t\.available && t\.demo/);
    assert.match(js, /ctx\.send\(\{ type: "discover_start", id: t\.id \}\)/);
    assert.ok(!/innerHTML/.test(js));
  });
});
