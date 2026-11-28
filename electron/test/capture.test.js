"use strict";

// Global Capture (Produktreife Schritt 5f, Zieldatei 46.2): Kürzel-Prüfung (electron/capture.js) und der
// Dialog (renderer/capture-view.js) mit Attrappen statt DOM.
const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const C = require(path.join(__dirname, "..", "capture.js"));
const V = require(path.join(__dirname, "..", "renderer", "capture-view.js"));
const read = (rel) => fs.readFileSync(path.join(__dirname, "..", rel), "utf-8");

describe("Capture — Tastenkürzel", () => {
  it("Standard ist erlaubt, Schreibweisen werden vereinheitlicht", () => {
    assert.deepEqual(C.checkShortcut(C.DEFAULT_SHORTCUT), { ok: true, shortcut: "Ctrl+Alt+Shift+N" });
    assert.equal(C.normalize("shift+control+n"), "Ctrl+Shift+N");
    assert.equal(C.normalize("Win+Shift+s"), "Shift+Super+S");
  });

  it("gängige Kürzel, AltGr und belegte Trinity-Kürzel werden abgelehnt", () => {
    for (const bad of ["Ctrl+C", "Alt+Tab", "Super+J", "Ctrl+N", "Ctrl+Shift+Esc", "Ctrl+Shift+T", "Ctrl+Alt+Q", "Win+Shift+S", "Ctrl+Shift", ""]) {
      assert.equal(C.checkShortcut(bad).ok, false, bad);
    }
    assert.match(C.checkShortcut("Ctrl+Alt+Q").reason, /AltGr/);
    assert.equal(C.checkShortcut("Ctrl+Shift+B", ["ctrl+shift+b"]).ok, false);
  });

  it("aus: nichts registriert; Konflikt und Sperre werden gemeldet, nie still überschrieben", () => {
    const calls = [];
    const reg = (ok) => (key) => { calls.push(key); return ok; };
    assert.deepEqual(C.setup(undefined, [], reg(true), () => {}), { enabled: false, shortcut: "Ctrl+Alt+Shift+N", active: false, error: null });
    assert.deepEqual(calls, []);
    assert.equal(C.setup({ enabled: true }, [], reg(true), () => {}).active, true);
    const taken = C.setup({ enabled: true }, [], reg(false), () => {});
    assert.equal(taken.active, false);
    assert.match(taken.error, /von einer anderen App belegt/);
    const blocked = C.setup({ enabled: true, shortcut: "Ctrl+V" }, [], reg(true), () => {});
    assert.match(blocked.error, /nicht aktiv/);
    assert.deepEqual(calls, ["Ctrl+Alt+Shift+N", "Ctrl+Alt+Shift+N"]);
  });

  it("main.js registriert nur über capture.setup und reicht den Zustand ans HUD", () => {
    const main = read("main.js");
    assert.match(main, /capture\.setup\(loadSettings\(\)\.capture, \["Super\+J", primaryKey, activeBuilderKey\]/);
    assert.match(main, /ipcMain\.handle\("get-capture-state", \(event\) => \(isFromMainWindow\(event\) \? captureState : null\)\)/);
    // Marketplace Schritt 3c: nur das Signal, nie das IPC-Event
    assert.match(read("preload.js"), /onCaptureOpen: \(callback\) => \{ ipcRenderer\.on\("capture-open", \(\) => callback\(\)\); \}/);
  });
});

function fakeEl(extra = {}) {
  return {
    hidden: false, value: "", textContent: "", disabled: false, listeners: {}, focused: 0,
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    fire(type, ev = {}) { for (const fn of this.listeners[type] || []) fn({ preventDefault() {}, ...ev }); },
    focus() { this.focused += 1; },
    ...extra,
  };
}

function setup(sendOk = true) {
  const el = { dialog: fakeEl({ hidden: true }), input: fakeEl(), kind: fakeEl({ value: "note" }), target: fakeEl(),
    status: fakeEl(), save: fakeEl(), cancel: fakeEl() };
  const sent = [];
  const chat = [];
  const notes = [];
  let timeout = null;
  const view = V.create(el, {
    send: (obj) => { sent.push(obj); return sendOk; },
    toChat: (t) => chat.push(t),
    notify: (t) => notes.push(t),
    later: (fn) => { timeout = fn; return 1; },
    cancelLater: () => { timeout = null; },
    now: () => new Date(2026, 10, 25, 9, 0),
  });
  return { el, view, sent, chat, notes, fireTimeout: () => timeout?.() };
}

describe("Capture — Dialog", () => {
  it("Vorschlag nach festen Regeln, eine eigene Wahl gewinnt", () => {
    assert.equal(V.suggestKind("Merk dir, dass ich Tee mag"), "memory");
    assert.equal(V.suggestKind("Wann kommt das Paket?"), "question");
    assert.equal(V.suggestKind("Steuer muss bis Freitag raus"), "task");
    assert.equal(V.suggestKind("Idee für den Garten"), "note");
    const { el, view } = setup();
    view.open();
    el.input.value = "Wann kommt das Paket?";
    el.input.fire("input");
    assert.equal(el.kind.value, "question");
    el.kind.value = "note";
    el.kind.fire("change");
    el.input.value = "Wann kommt das Paket? Egal";
    el.input.fire("input");
    assert.equal(el.kind.value, "note");
  });

  it("Kontext und Ziel stehen vor dem Speichern da; Work sperrt Merken und Fragen", () => {
    const { el, view } = setup();
    view.onMessage({ type: "context_info", context: "personal", label: "Personal", data_space: "Vault" });
    view.open();
    assert.equal(el.dialog.hidden, false);
    assert.equal(el.target.textContent, "Kontext Personal → Vault · Capture/2026-11-25.md");
    view.onMessage({ type: "context_info", context: "work", label: "Work", data_space: "trinity-work" });
    assert.equal(el.target.textContent, "Kontext Work → trinity-work · Capture/2026-11-25.md");
    el.kind.value = "memory";
    el.kind.fire("change");
    assert.equal(el.save.disabled, true);
    assert.match(el.target.textContent, /nur im Kontext Personal/);
  });

  it("speichert nur mit Bestätigung; ohne Backend bleibt der Text stehen", () => {
    const off = setup(false);
    off.view.open();
    off.el.input.value = "Idee";
    off.view.save();
    assert.match(off.el.status.textContent, /Nicht gespeichert: Backend nicht erreichbar/);
    assert.equal(off.el.input.value, "Idee");

    const on = setup(true);
    on.view.open();
    on.el.input.value = "Idee";
    on.view.save();
    assert.deepEqual(on.sent, [{ type: "capture_save", kind: "note", text: "Idee" }]);
    assert.equal(on.el.save.disabled, true);
    on.view.onMessage({ type: "capture_saved", ok: false, error: "Datenraum nicht erreichbar, nichts gespeichert." });
    assert.equal(on.el.status.textContent, "Datenraum nicht erreichbar, nichts gespeichert.");
    assert.equal(on.el.input.value, "Idee");
    on.view.save();
    on.fireTimeout();
    assert.match(on.el.status.textContent, /Keine Bestätigung/);
    on.view.save();
    on.view.onMessage({ type: "capture_saved", ok: true, context_label: "Personal", target: "Capture/2026-11-25.md" });
    assert.equal(on.el.dialog.hidden, true);
    assert.equal(on.el.input.value, "");
    assert.deepEqual(on.notes, ["Capture gespeichert (Personal): Capture/2026-11-25.md"]);
  });

  it("„Frage“ landet nur in der Chat-Eingabe, nichts wird gesendet", () => {
    const { el, view, sent, chat } = setup();
    view.open();
    el.input.value = "Wie wird das Wetter?";
    el.kind.value = "question";
    view.save();
    assert.deepEqual(sent, []);
    assert.deepEqual(chat, ["Wie wird das Wetter?"]);
    assert.equal(el.dialog.hidden, true);
  });

  it("Markup: Arten wie im Modul, Dialog geladen, Knopf erst mit capture.enabled frei", () => {
    const html = read("renderer/index.html");
    const values = [...html.slice(html.indexOf('id="capture-kind"')).split("</select>")[0].matchAll(/value="([a-z]+)"/g)].map((m) => m[1]);
    assert.deepEqual(values, V.KINDS);
    assert.match(html, /<script src="capture-view\.js"><\/script>/);
    assert.match(html, /id="tb-capture" type="button" disabled hidden/);
    assert.match(html, /#tb-capture:disabled\{display:none;\}/);   // navigation_v2 hebt hidden auf, abgeschaltet bleibt er weg
    const app = read("renderer/app.js");
    assert.match(app, /if \(!capture \|\| !state\?\.enabled\) return;[\s\S]*captureBtn\.disabled = false;/);
    assert.match(app, /capture\?\.onMessage\(data\)/);
  });
});
