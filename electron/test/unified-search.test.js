"use strict";

// Produktreife Schritt 5b (Zieldatei 46.3, 53.5, PROTOTYP hinter ui.navigation_v2): Suche über die Quellen in der
// Befehlspalette. Die Palette fragt nur über den mitgegebenen Rückruf; Antworten zählen nur zur letzten Anfrage und zum
// angezeigten Kontext. „Keine Treffer“ und „nicht verfügbar“ bleiben getrennt.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const Palette = require(path.join(ROOT, "renderer", "command-palette.js"));
const read = (name) => fs.readFileSync(path.join(ROOT, "renderer", name), "utf-8");
const html = read("index.html");
const app = read("app.js");
const backend = fs.readFileSync(path.join(ROOT, "..", "backend", "services", "unified_search.py"), "utf-8");
const tick = () => new Promise((resolve) => setTimeout(resolve, 5));

function fakeDocument() {
  const docListeners = {};
  const doc = {
    activeElement: null,
    addEventListener(name, fn) { (docListeners[name] ||= []).push(fn); },
    createElement(tag) {
      const attrs = {};
      const listeners = {};
      const node = {
        tagName: tag.toUpperCase(), id: "", className: "", textContent: "", hidden: false, disabled: false, value: "", children: [],
        setAttribute(k, v) { attrs[k] = String(v); },
        getAttribute(k) { return k in attrs ? attrs[k] : null; },
        removeAttribute(k) { delete attrs[k]; },
        appendChild(child) { this.children.push(child); return child; },
        removeChild(child) { this.children = this.children.filter((c) => c !== child); },
        get firstChild() { return this.children[0] || null; },
        addEventListener(name, fn) { (listeners[name] ||= []).push(fn); },
        dispatch(name, ev = {}) { for (const fn of listeners[name] || []) fn(ev); },
        click() { this.dispatch("click", { target: this }); },
        focus() { doc.activeElement = this; },
      };
      return node;
    },
  };
  return doc;
}

function key(k, extra = {}) {
  const ev = { key: k, shiftKey: false, defaultPrevented: false, stopped: false, ...extra };
  ev.preventDefault = () => { ev.defaultPrevented = true; };
  ev.stopPropagation = () => { ev.stopped = true; };
  return ev;
}

const ENTRIES = [
  { group: "Wissen", label: "Garten-Notizen", run: () => {} },
  { group: "Aktionen", kind: "Aktion", label: "Garten gießen", run: () => {} },
];

function setup({ on = true, entries = ENTRIES } = {}) {
  const doc = fakeDocument();
  const [dialog, input, list, kind, range, source, status] = ["div", "input", "ul", "select", "select", "select", "div"].map((t) => doc.createElement(t));
  dialog.hidden = true;
  status.hidden = true;
  const sent = [];
  const opened = [];
  const flags = { on };
  const api = Palette.create({
    doc, dialog, input, list, entries: () => entries,
    search: { enabled: () => flags.on, kind, range, source, status, delay: 0, query: (p) => sent.push(p), open: (t) => opened.push(t) },
  });
  const type = (text) => { input.value = text; input.dispatch("input"); };
  return { doc, dialog, input, list, kind, range, source, status, sent, opened, flags, api, type };
}

const labels = (list) => list.children.map((li) => li.children[0]?.textContent ?? li.textContent);

function reply(seq, context = "personal", groups = null) {
  return {
    type: "search_results", seq, query: "Garten", context, context_label: context === "work" ? "Work" : "Personal", message: "",
    groups: groups || [
      { source: "facts", category: "Fakten", kind: "Objekt", status: "empty", reason: "", total: 0, hits: [] },
      { source: "notes", category: "Notizen und Gespräche", kind: "Dokument", status: "ok", reason: "", total: 1,
        hits: [{ kind: "Dokument", category: "Notiz", title: "Garten", snippet: "Hochbeet anlegen", origin: "Projekte",
          date: "2026-11-20", status: "", target: { panel: "memory", ref: "Projekte/Garten.md" } }] },
      { source: "decisions", category: "Entscheidungen", kind: "Objekt", status: "unavailable", reason: "aus", total: 0, hits: [] },
    ],
  };
}

describe("Suche — reine Helfer", () => {
  it("dateFrom: Tage zurück als JJJJ-MM-TT, leer oder 0 heißt ohne Grenze", () => {
    const now = Date.parse("2026-11-24T12:00:00Z");
    assert.equal(Palette.dateFrom("7", now), "2026-11-17");
    assert.equal(Palette.dateFrom("365", now), "2025-11-24");
    assert.equal(Palette.dateFrom("", now), "");
    assert.equal(Palette.dateFrom("0", now), "");
  });

  it("remoteEntries: Art-Filter, Meta mit Kategorie, Herkunft, Datum und Status", () => {
    const all = Palette.remoteEntries(reply(1));
    assert.deepEqual(all.map((e) => [e.label, e.kind, e.meta, e.group]), [["Garten", "Dokument", "Notiz · Projekte · 2026-11-20", "Notizen und Gespräche"]]);
    assert.deepEqual(Palette.remoteEntries(reply(1), "Objekt"), []);
  });

  it("statusText: Kontext, „Keine Treffer in“ und „Nicht verfügbar“ getrennt, Meldung hat Vorrang", () => {
    assert.equal(Palette.statusText(reply(1)), "Kontext Personal · Keine Treffer in: Fakten · Nicht verfügbar: Entscheidungen (aus)");
    assert.equal(Palette.statusText({ message: "Mindestens zwei Zeichen.", groups: [] }), "Mindestens zwei Zeichen.");
  });
});

describe("Suche — Palette fragt, prüft und zeigt", () => {
  it("Tippen fragt nach der Pause mit seq, Quelle und Zeitraum; Treffer erscheinen nach den lokalen Einträgen", async () => {
    const t = setup();
    t.api.setContext("personal");
    t.api.open();
    t.source.value = "notes";
    t.range.value = "";
    t.type("garten");
    assert.equal(t.status.textContent, "Suche …");
    await tick();
    assert.equal(t.sent.length, 1);
    const q = t.sent[0];
    assert.deepEqual({ ...q, seq: 0 }, { seq: 0, query: "garten", sources: ["notes"], date_from: "" });
    assert.equal(t.api.setRemote(reply(q.seq)), true);
    assert.deepEqual(labels(t.list), ["Garten-Notizen", "Garten gießen", "Garten"]);
    const item = t.list.children[2];
    assert.deepEqual(item.children.map((c) => c.className), ["cmdk-label", "cmdk-kind meta", "cmdk-group meta"]);
    assert.equal(item.children[1].textContent, "Dokument");
    assert.equal(item.getAttribute("title"), "Hochbeet anlegen");
    assert.equal(t.status.hidden, false);
    item.click();
    assert.deepEqual(t.opened, [{ panel: "memory", ref: "Projekte/Garten.md" }]);
    assert.equal(t.api.isOpen(), false);
  });

  it("verwirft veraltete Antworten, fremden Kontext und Antworten ohne bekannten Kontext", async () => {
    const t = setup();
    t.api.open();
    t.type("garten");
    await tick();
    assert.equal(t.api.setRemote(reply(t.sent[0].seq)), false, "Kontext noch unbekannt");
    t.api.setContext("personal");
    await tick();
    const latest = t.sent.at(-1).seq;
    assert.equal(t.api.setRemote(reply(latest - 1)), false, "ältere Anfrage");
    assert.equal(t.api.setRemote(reply(latest, "work")), false, "anderer Kontext");
    assert.equal(t.api.setRemote(reply(latest)), true);
    assert.ok(labels(t.list).includes("Garten"));

    t.api.setContext("work");   // Wechsel: alte Treffer sofort weg, neue Anfrage
    assert.ok(!labels(t.list).includes("Garten"));
    await tick();
    assert.equal(t.api.setRemote(reply(latest)), false);
    assert.equal(t.api.setRemote(reply(t.sent.at(-1).seq, "work", [])), true);
    t.type("gartenx");
    assert.equal(t.api.setRemote(reply(t.sent.at(-1).seq, "work", [])), false, "Antwort vor der neuen Anfrage");
    t.api.close();
    await tick();
    assert.equal(t.api.setRemote(reply(t.sent.at(-1).seq, "work", [])), false, "geschlossen");
  });

  it("Art-Filter: Navigation/Aktion fragt nicht, Objekt/Dokument blendet die lokalen Einträge aus", async () => {
    const t = setup();
    t.api.setContext("personal");
    t.api.open();
    t.kind.value = "Aktion";
    t.kind.dispatch("change");
    t.type("garten");
    await tick();
    assert.equal(t.sent.length, 0);
    assert.deepEqual(labels(t.list), ["Garten gießen"]);
    assert.equal(t.status.hidden, true);
    t.kind.value = "Dokument";
    t.kind.dispatch("change");
    await tick();
    assert.equal(t.sent.length, 1);
    t.api.setRemote(reply(t.sent[0].seq));
    assert.deepEqual(labels(t.list), ["Garten"]);
  });

  it("kurze Eingabe fragt nicht; ohne navigation_v2 weder Anfrage noch Art-Abzeichen", async () => {
    const t = setup();
    t.api.setContext("personal");
    t.api.open();
    t.type("g");
    await tick();
    assert.equal(t.sent.length, 0);
    const off = setup({ on: false });
    off.api.setContext("personal");
    off.api.open();
    off.type("garten");
    await tick();
    assert.equal(off.sent.length, 0);
    assert.equal(off.api.setRemote(reply(1)), false);
    assert.equal(off.list.children[0].children.length, 2, "Name und Bereich wie bisher");
  });

  it("Tab wandert durch Suchfeld und Filter, Esc im Filter schließt", () => {
    const t = setup();
    t.api.open();
    const tab = key("Tab");
    t.input.dispatch("keydown", tab);
    assert.equal(tab.defaultPrevented, true);
    assert.equal(t.doc.activeElement, t.kind);
    t.kind.dispatch("keydown", key("Tab"));
    t.range.dispatch("keydown", key("Tab"));
    assert.equal(t.doc.activeElement, t.source);
    t.source.dispatch("keydown", key("Tab"));
    assert.equal(t.doc.activeElement, t.input);
    t.input.dispatch("keydown", key("Tab", { shiftKey: true }));
    assert.equal(t.doc.activeElement, t.source);
    const esc = key("Escape");
    t.source.dispatch("keydown", esc);
    assert.equal(esc.stopped, true);
    assert.equal(t.api.isOpen(), false);
  });
});

describe("Suche — Markup und Verdrahtung", () => {
  it("index.html: Filterzeile nur mit navigation_v2, Statuszeile als role=status, Quellen wie im Backend", () => {
    assert.match(html, /<div class="cmdk-filters nav2-only" hidden>/);
    for (const id of ["cmdk-kind", "cmdk-range", "cmdk-source"]) assert.match(html, new RegExp(`<select class="cmdk-select" id="${id}" aria-label="`));
    assert.match(html, /<div class="cmdk-status meta" id="cmdk-status" role="status" aria-live="polite" hidden><\/div>/);
    assert.match(html, /\.cmdk-filters\[hidden\]\{display:none;\}/);
    assert.match(html, /\.cmdk-status\[hidden\]\{display:none;\}/);
    const block = html.slice(html.indexOf('id="cmdk-source"'), html.indexOf("</select>", html.indexOf('id="cmdk-source"')));
    const front = [...block.matchAll(/<option value="([a-z]+)">/g)].map((m) => m[1]);
    const back = [...backend.slice(backend.indexOf("SOURCES = ("), backend.indexOf("class Unavailable")).matchAll(/\("([a-z]+)", "/g)].map((m) => m[1]);
    assert.deepEqual(front, back);
    assert.ok(html.indexOf('id="cmdk-status"') < html.indexOf('id="cmdk-list"'));
  });

  it("app.js: Suche nur mit nav-v2, search_query über send, Antworten und Kontext an die Palette", () => {
    assert.match(app, /const palette = window\.TrinityPalette\?\.create\(/);
    assert.match(app, /enabled: \(\) => document\.getElementById\("panel"\)\.classList\.contains\("nav-v2"\)/);
    assert.match(app, /query: \(payload\) => send\(\{ type: "search_query", \.\.\.payload \}\)/);
    assert.match(app, /if \(data\.type === "search_results"\) palette\?\.setRemote\(data\);/);
    assert.match(app, /if \(data\.type === "context_info"\) palette\?\.setContext\(data\.context\);/);
    assert.match(app, /if \(target\?\.panel\) panels\?\.openPanel\(target\.panel, \{ focus: true \}\);/);
    assert.match(app, /if \(target\?\.action === "knowledge_open"\) send\(\{ type: "knowledge_open", id: target\.id \}\);/);
  });
});
