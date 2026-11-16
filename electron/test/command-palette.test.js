"use strict";

// Befehlspalette (HUD Nocturne, 2026-11-16, Schritt H5): Strg+K öffnet sie, Einträge sind die Knöpfe der linken
// Leiste plus ein paar Aktionen aus app.js. Tippen filtert, ↑/↓ wählt, Enter führt aus, Esc schließt.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const Palette = require(path.join(ROOT, "renderer", "command-palette.js"));
const read = (name) => fs.readFileSync(path.join(ROOT, "renderer", name), "utf-8");
const src = read("command-palette.js");
const html = read("index.html");
const app = read("app.js");

function fakeDocument() {
  const docListeners = {};
  const doc = {
    activeElement: null,
    addEventListener(name, fn) { (docListeners[name] ||= []).push(fn); },
    dispatch(name, ev) { for (const fn of docListeners[name] || []) fn(ev); },
    createElement(tag) {
      const attrs = {};
      const listeners = {};
      const node = {
        tagName: tag.toUpperCase(), id: "", className: "", textContent: "", hidden: false, disabled: false, value: "", children: [],
        setAttribute(k, v) { attrs[k] = String(v); },
        getAttribute(k) { return k in attrs ? attrs[k] : null; },
        removeAttribute(k) { delete attrs[k]; },
        hasAttribute(k) { return k in attrs; },
        appendChild(child) { this.children.push(child); return child; },
        removeChild(child) { this.children = this.children.filter((c) => c !== child); },
        get firstChild() { return this.children[0] || null; },
        addEventListener(name, fn) { (listeners[name] ||= []).push(fn); },
        dispatch(name, ev = {}) { for (const fn of listeners[name] || []) fn(ev); },
        click() { this.dispatch("click", { target: this }); },
        focus() { doc.activeElement = this; },
        classList: { contains: (n) => node.className.split(/\s+/).includes(n) },
      };
      return node;
    },
  };
  return doc;
}

function key(k, extra = {}) {
  const ev = { key: k, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, defaultPrevented: false, stopped: false, ...extra };
  ev.preventDefault = () => { ev.defaultPrevented = true; };
  ev.stopPropagation = () => { ev.stopped = true; };
  return ev;
}

function setup(entries) {
  const doc = fakeDocument();
  const dialog = doc.createElement("div");
  dialog.hidden = true;
  const input = doc.createElement("input");
  const list = doc.createElement("ul");
  const opener = doc.createElement("button");
  const before = doc.createElement("textarea");
  before.focus();
  const api = Palette.create({ doc, dialog, input, list, opener, entries: () => entries });
  return { doc, dialog, input, list, opener, before, api };
}
const labels = (list) => list.children.map((li) => li.children[0]?.textContent ?? li.textContent);
const selected = (list) => list.children.findIndex((li) => li.getAttribute("aria-selected") === "true");

const ENTRIES = [
  { group: "Übersicht", label: "Meldungen", run: () => {} },
  { group: "Einstellungen", label: "Datenschutz", run: () => {} },
  { group: "Aktionen", label: "Inbox zeigen", keywords: "offen freigabe", run: () => {} },
];

describe("Befehlspalette — Filtern und Wandern", () => {
  it("filter: ohne Akzente, jedes Wort muss passen, Stichwörter zählen mit, Reihenfolge bleibt", () => {
    assert.deepEqual(Palette.filter(ENTRIES, "").map((e) => e.label), ["Meldungen", "Datenschutz", "Inbox zeigen"]);
    assert.deepEqual(Palette.filter(ENTRIES, "ubersicht").map((e) => e.label), ["Meldungen"]);
    assert.deepEqual(Palette.filter(ENTRIES, "  einstellungen   daten ").map((e) => e.label), ["Datenschutz"]);
    assert.deepEqual(Palette.filter(ENTRIES, "FREIGABE").map((e) => e.label), ["Inbox zeigen"]);
    assert.deepEqual(Palette.filter(ENTRIES, "meldungen datenschutz"), []);
  });

  it("move: ↑/↓ im Kreis, andere Tasten und leere Liste = -1", () => {
    assert.equal(Palette.move(3, 2, "ArrowDown"), 0);
    assert.equal(Palette.move(3, 0, "ArrowUp"), 2);
    assert.equal(Palette.move(3, 1, "ArrowDown"), 2);
    assert.equal(Palette.move(3, 1, "a"), -1);
    assert.equal(Palette.move(0, 0, "ArrowDown"), -1);
  });

  it("railEntries: Bereich aus der letzten Gruppen-Überschrift, versteckte und gesperrte Knöpfe fehlen", () => {
    const doc = fakeDocument();
    const mk = (cls, text, extra = {}) => Object.assign(doc.createElement(cls === "rail-group" ? "div" : "button"), { className: cls, textContent: text }, extra);
    const clicked = [];
    const notices = mk("rail-btn", "", { click: () => clicked.push("notices") });
    notices.setAttribute("title", "Meldungen");
    const items = [
      mk("rail-group meta", " Übersicht "), notices,
      mk("rail-group meta", "Einstellungen"), mk("rail-btn", " Datenschutz "), mk("rail-btn", "Versteckt", { hidden: true }),
      mk("rail-btn", "Gesperrt", { disabled: true }), mk("rail-btn", "  "),
    ];
    const rail = { querySelectorAll: (sel) => (assert.equal(sel, ".rail-group, .rail-btn"), items) };
    const out = Palette.railEntries(rail);
    assert.deepEqual(out.map((e) => [e.group, e.label]), [["Übersicht", "Meldungen"], ["Einstellungen", "Datenschutz"]]);
    out[0].run();
    assert.deepEqual(clicked, ["notices"]);
    assert.deepEqual(Palette.railEntries(null), []);
  });
});

describe("Befehlspalette — Dialog", () => {
  it("ohne Dialog-Teile gibt create() eine stille Hülle zurück", () => {
    const api = Palette.create({ doc: fakeDocument() });
    assert.doesNotThrow(() => { api.open(); api.close(); api.toggle(); });
    assert.equal(api.isOpen(), false);
  });

  it("Strg+K öffnet, Liste mit erster Wahl, aria-activedescendant, Fokus im Suchfeld; Strg+K schließt, Fokus zurück", () => {
    const { doc, dialog, input, list, opener, before, api } = setup(ENTRIES);
    const ev = key("k", { ctrlKey: true });
    doc.dispatch("keydown", ev);
    assert.equal(ev.defaultPrevented, true);
    assert.equal(api.isOpen(), true);
    assert.equal(dialog.hidden, false);
    assert.equal(opener.getAttribute("aria-expanded"), "true");
    assert.equal(doc.activeElement, input);
    assert.deepEqual(labels(list), ["Meldungen", "Datenschutz", "Inbox zeigen"]);
    assert.equal(selected(list), 0);
    assert.equal(list.children[0].getAttribute("role"), "option");
    assert.equal(input.getAttribute("aria-activedescendant"), list.children[0].id);
    doc.dispatch("keydown", key("K", { metaKey: true }));
    assert.equal(api.isOpen(), false);
    assert.equal(opener.getAttribute("aria-expanded"), "false");
    assert.equal(doc.activeElement, before);
  });

  it("Strg+Shift+K, Strg+Alt+K und K allein lassen die Palette zu", () => {
    const { doc, api } = setup(ENTRIES);
    for (const ev of [key("k", { ctrlKey: true, shiftKey: true }), key("k", { ctrlKey: true, altKey: true }), key("k")]) {
      doc.dispatch("keydown", ev);
      assert.equal(ev.defaultPrevented, false);
    }
    assert.equal(api.isOpen(), false);
  });

  it("Tippen filtert, ↓ wählt, Enter schließt erst (Fokus zurück) und führt dann aus", () => {
    const seen = [];
    const entries = [
      { group: "A", label: "Eins", run: () => seen.push("eins") },
      { group: "A", label: "Zwei", run: () => seen.push("zwei") },
    ];
    const { doc, input, list, before, api } = setup(entries);
    entries[1].run = () => seen.push(["zwei", api.isOpen(), doc.activeElement === before]);
    api.open();
    input.value = "a";
    input.dispatch("input");
    assert.deepEqual(labels(list), ["Eins", "Zwei"]);
    const down = key("ArrowDown");
    input.dispatch("keydown", down);
    assert.equal(down.defaultPrevented, true);
    assert.equal(selected(list), 1);
    assert.equal(input.getAttribute("aria-activedescendant"), list.children[1].id);
    input.dispatch("keydown", key("Enter"));
    assert.deepEqual(seen, [["zwei", false, true]]);
  });

  it("kein Treffer: Hinweis statt Liste, kein aria-activedescendant, Enter tut nichts", () => {
    const { input, list, api } = setup(ENTRIES);
    api.open();
    input.value = "gibtsnicht";
    input.dispatch("input");
    assert.deepEqual(labels(list), ["Kein Treffer."]);
    assert.equal(list.children[0].className, "cmdk-empty");
    assert.equal(input.hasAttribute("aria-activedescendant"), false);
    input.dispatch("keydown", key("Enter"));
    assert.equal(api.isOpen(), true);
  });

  it("Esc schließt und hält die Taste auf (kein zweites Schließen im Seiten-Panel); Tab bleibt im Suchfeld", () => {
    const { doc, input, before, api } = setup(ENTRIES);
    api.open();
    const tab = key("Tab");
    input.dispatch("keydown", tab);
    assert.equal(tab.defaultPrevented, true);
    assert.equal(doc.activeElement, input);
    const esc = key("Escape");
    input.dispatch("keydown", esc);
    assert.equal(esc.stopped, true);
    assert.equal(api.isOpen(), false);
    assert.equal(doc.activeElement, before);
  });

  it("Klick auf einen Eintrag führt ihn aus; Klick neben die Box schließt, Klick in die Box nicht; Knopf schaltet um", () => {
    const seen = [];
    const { dialog, list, opener, api } = setup([{ group: "A", label: "Eins", run: () => seen.push(1) }]);
    opener.click();
    assert.equal(api.isOpen(), true);
    dialog.dispatch("click", { target: list });
    assert.equal(api.isOpen(), true);
    dialog.dispatch("click", { target: dialog });
    assert.equal(api.isOpen(), false);
    opener.click();
    list.children[0].click();
    assert.deepEqual(seen, [1]);
    assert.equal(api.isOpen(), false);
  });

  it("ein Fehler in entries() oder run() reißt nichts mit", () => {
    const err = console.error;
    console.error = () => {};
    try {
      const doc = fakeDocument();
      const parts = { dialog: Object.assign(doc.createElement("div"), { hidden: true }), input: doc.createElement("input"), list: doc.createElement("ul") };
      const broken = Palette.create({ doc, ...parts, entries: () => { throw new Error("kaputt"); } });
      broken.open();
      assert.deepEqual(labels(parts.list), ["Kein Treffer."]);
      const { input, api } = setup([{ group: "A", label: "Eins", run: () => { throw new Error("kaputt"); } }]);
      api.open();
      assert.doesNotThrow(() => input.dispatch("keydown", key("Enter")));
      assert.equal(api.isOpen(), false);
    } finally {
      console.error = err;
    }
  });
});

describe("Befehlspalette — keine Speicherung, Markup, Verdrahtung", () => {
  it("command-palette.js sendet nichts und speichert nichts", () => {
    for (const bad of [/localStorage/, /sessionStorage/, /WebSocket/, /\bsend\(/, /fetch\(/, /innerHTML/]) {
      assert.doesNotMatch(src, bad, String(bad));
    }
  });

  it("index.html: Dialog mit role=dialog und aria-modal, Combobox und Liste, Knopf in der Topbar vor der Uhr", () => {
    assert.match(html, /<div class="cmdk" id="cmdk" role="dialog" aria-modal="true" aria-label="Befehlspalette" hidden>/);
    assert.match(html, /id="cmdk-input"[^>]*role="combobox"[^>]*aria-controls="cmdk-list"/);
    assert.match(html, /<ul class="cmdk-list" id="cmdk-list" role="listbox"/);
    const btn = html.indexOf('id="cmdk-btn"');
    assert.ok(btn > html.indexOf('class="top-bar-right"') && btn < html.indexOf('id="tb-clock"'));
    assert.ok(html.indexOf('id="cmdk"') > html.indexOf('id="loading-action"'), "Dialog liegt in #panel nach dem Ladeschirm");
    assert.match(html, /\.cmdk\[hidden\]\{display:none;\}/);
  });

  it("index.html: Skript nach inbox.js und vor app.js", () => {
    const pos = html.indexOf('<script src="command-palette.js"></script>');
    assert.ok(pos > html.indexOf('<script src="inbox.js"></script>'));
    assert.ok(pos < html.indexOf('<script src="app.js"></script>'));
  });

  it("app.js: Palette nach der Kontext-Leiste, Einträge aus der linken Leiste plus Aktionen", () => {
    const at = app.indexOf("window.TrinityPalette?.create(");
    assert.ok(at > app.indexOf("const contextBar = window.TrinityContext?.create("));
    assert.match(app, /window\.TrinityPalette\.railEntries\(document\.getElementById\("rail-left"\)\)/);
    for (const label of ["Kontext wechseln", "Eingabe fokussieren", "Inbox zeigen", "Stage", "Build"]) {
      assert.ok(app.indexOf(`label: "${label}`, at) > at, label);
    }
    assert.match(html, /<aside class="rail" id="rail-left">/);
  });
});
