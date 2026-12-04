"use strict";

// Tastaturbedienung (Zieldatei Anhang E.8, 2026-11-14): Pfeiltasten in der Rail, Tab-Falle im Panel, Fokus zurück
// an den Auslöser, Hinweis ohne Backend — reine Rechnung, Attrappen-Elemente und die Verdrahtung im Quelltext.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const K = require(path.join(__dirname, "..", "renderer", "keyboard-nav.js"));
const read = (rel) => fs.readFileSync(path.join(__dirname, "..", rel), "utf-8");

describe("step — Pfeiltasten in der Rail", () => {
  it("↓/↑ wandern und laufen am Ende herum, Pos1/Ende springen", () => {
    assert.equal(K.step(5, 0, "ArrowDown"), 1);
    assert.equal(K.step(5, 4, "ArrowDown"), 0);
    assert.equal(K.step(5, 0, "ArrowUp"), 4);
    assert.equal(K.step(5, 3, "ArrowUp"), 2);
    assert.equal(K.step(5, 2, "Home"), 0);
    assert.equal(K.step(5, 2, "End"), 4);
  });
  it("andere Tasten und eine leere Leiste gehören nicht der Rail", () => {
    for (const key of ["Enter", " ", "Tab", "ArrowLeft", "a"]) assert.equal(K.step(5, 1, key), -1, key);
    assert.equal(K.step(0, 0, "ArrowDown"), -1);
  });
});

describe("trap — Tab bleibt im Panel", () => {
  it("vom letzten zum ersten, mit Umschalt vom ersten zum letzten", () => {
    assert.equal(K.trap(3, 2, false), 0);
    assert.equal(K.trap(3, 0, true), 2);
  });
  it("dazwischen macht der Browser weiter; vom Panel selbst geht es ins Panel", () => {
    assert.equal(K.trap(3, 1, false), -1);
    assert.equal(K.trap(3, 1, true), -1);
    assert.equal(K.trap(3, -1, false), 0);
    assert.equal(K.trap(3, -1, true), 2);
    assert.equal(K.trap(0, -1, false), -1);
  });
});

// Attrappe: Elemente mit focus(), ein Container mit querySelectorAll und keydown-Listener
function fakeDom(count, extra = {}) {
  const doc = { activeElement: null };
  const items = Array.from({ length: count }, (_, i) => ({
    i, hidden: false, disabled: false, ...((extra[i]) || {}),
    focus() { doc.activeElement = this; },
  }));
  let listener = null;
  const container = {
    ownerDocument: doc,
    querySelectorAll: () => items,
    addEventListener: (type, fn) => { if (type === "keydown") listener = fn; },
  };
  const press = (key, target, over = {}) => {
    const e = { key, target, shiftKey: false, altKey: false, ctrlKey: false, metaKey: false, prevented: false, ...over };
    e.preventDefault = () => { e.prevented = true; };
    listener(e);
    return e;
  };
  return { doc, items, container, press };
}

describe("bindRail / bindTrap — an Attrappen", () => {
  it("Rail: ↓ fokussiert den nächsten sichtbaren Knopf und überspringt versteckte", () => {
    const { doc, items, container, press } = fakeDom(4, { 1: { hidden: true } });
    K.bindRail(container);
    const e = press("ArrowDown", items[0]);
    assert.ok(e.prevented);
    assert.equal(doc.activeElement, items[2]);
    press("End", items[2]);
    assert.equal(doc.activeElement, items[3]);
    const other = press("Enter", items[3]);
    assert.ok(!other.prevented, "Enter bleibt beim Knopf");
    const withAlt = press("ArrowDown", items[3], { altKey: true });
    assert.ok(!withAlt.prevented, "Alt+Pfeil bleibt frei");
  });

  it("Panel: Tab am Ende springt zum Anfang, mitten drin nicht; ohne Bedienbares bleibt der Fokus", () => {
    const { doc, items, container, press } = fakeDom(3, { 2: { disabled: true } });
    K.bindTrap(container);
    doc.activeElement = items[1];                  // letzter bedienbarer (2 ist deaktiviert)
    assert.ok(press("Tab", items[1]).prevented);
    assert.equal(doc.activeElement, items[0]);
    assert.ok(!press("Tab", items[0]).prevented);
    assert.ok(press("Tab", items[0], { shiftKey: true }).prevented);
    assert.equal(doc.activeElement, items[1]);
    const empty = fakeDom(0);
    K.bindTrap(empty.container);
    assert.ok(empty.press("Tab", null).prevented);
  });
});

describe("Verdrahtung im HUD (E.8)", () => {
  const html = read("renderer/index.html");
  const panels = read("renderer/panels.js");

  it("keyboard-nav.js lädt vor panels.js, das Panel ist fokussierbar und zeigt den Fokus", () => {
    assert.ok(html.indexOf('src="keyboard-nav.js"') > 0 && html.indexOf('src="keyboard-nav.js"') < html.indexOf('src="panels.js"'));
    assert.match(html, /<section id="side-panel" role="dialog" aria-modal="false" aria-labelledby="side-panel-title" tabindex="-1" hidden>/);
    assert.match(html, /#side-panel:focus-visible\{outline:2px solid var\(--accent\)/);
    assert.match(html, /\.sp-status\.warn\{/);
  });

  it("panels.js: Rail und Panel gebunden, Fokus beim Öffnen ins Panel und beim Schließen zurück", () => {
    assert.match(panels, /window\.TrinityKeyboard\?\.bindRail\(document\.querySelector\("\.rail"\)\)/);
    assert.match(panels, /window\.TrinityKeyboard\?\.bindTrap\(panelEl\)/);
    assert.match(panels, /openPanel\(targetId, \{ focus: true \}\)/);
    assert.match(panels, /openPanel: \(id\) => openPanel\(id, \{ focus: true \}\)/);
    assert.match(panels, /if \(opts\.focus\) panelEl\.focus\(\{ preventScroll: true \}\)/);
    assert.match(panels, /back && back\.isConnected && !back\.hidden\) back\.focus\(\)/);
    // nach dem Wiederverbinden lädt das offene Panel neu, ohne dem Nutzer den Fokus wegzunehmen
    assert.match(panels, /if \(openId\) openPanel\(openId\);/);
  });

  it("ohne Backend oder ohne Antwort sagt das Panel es, statt leer zu bleiben", () => {
    assert.match(panels, /Keine Verbindung zum Backend\./);
    assert.match(panels, /Keine Antwort vom Backend\./);
    assert.match(panels, /const ANSWER_TIMEOUT_MS = 10000;/);
    assert.match(panels, /role: "status"/);
  });

  it("jede statische Bedienung im HUD hat einen Namen (Text, aria-label oder Tooltip)", () => {
    const src = html.replace(/<!--[\s\S]*?-->/g, "");
    const unnamed = [];
    for (const m of src.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)) {
      const text = m[2].replace(/<svg[\s\S]*?<\/svg>/g, "").replace(/<[^>]+>/g, "").trim();
      if (!text && !/aria-label="[^"]+"|aria-labelledby="|title="[^"]+"/.test(m[1])) unnamed.push(m[1].trim());
    }
    for (const m of src.matchAll(/<(input|select|textarea)\b([^>]*)>/g)) {
      const a = m[2];
      if (/type="hidden"|\shidden[\s/>]/.test(a) || /aria-label="[^"]+"|aria-labelledby="|title="[^"]+"|placeholder="[^"]+"/.test(a)) continue;
      const id = (a.match(/id="([^"]+)"/) || [])[1];
      if (!(id && new RegExp(`<label[^>]*for="${id}"`).test(src))) unnamed.push(a.trim());
    }
    assert.deepEqual(unnamed, []);
  });

  it("jeder Rail-Knopf hat Tooltip, Beschriftung und aria-pressed; kein Panel ist nur „Kommt bald“", () => {
    const start = html.indexOf('<aside class="rail" id="rail-left">');
    const rail = html.slice(start, html.indexOf("</aside>", start));
    const buttons = [...rail.matchAll(/<button[^>]*class="rail-btn[^"]*"[^>]*>[\s\S]*?<\/button>/g)].map((m) => m[0]);
    assert.ok(buttons.length >= 15);
    for (const b of buttons) {
      assert.match(b, /title="[^"]+"/, b.slice(0, 80));
      // Prototyp-Einträge der navigation_v2 (Inbox, Gespräch, geplante) öffnen kein Panel und sind keine Umschalter
      if (!/nav2-only/.test(b)) assert.match(b, /aria-pressed="false"/, b.slice(0, 80));
      assert.match(b, /class="rail-label"[^>]*>[^<]+</, b.slice(0, 80));
    }
    const files = fs.readdirSync(path.join(__dirname, "..", "renderer")).filter((f) => /^panels?(-[\w-]+)?\.js$/.test(f));
    assert.ok(files.length >= 10, files.join(","));
    const all = files.map((f) => read(`renderer/${f}`)).join("\n");
    assert.ok(!/[^.]\bcomingSoon\(\{/.test(all.replace(/function comingSoon\(def\)/, "")), "kein Platzhalter-Panel mehr");
  });
});
