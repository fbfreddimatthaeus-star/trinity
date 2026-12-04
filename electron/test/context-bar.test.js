"use strict";

// Kontext-Leiste (HUD Nocturne, 2026-11-16, Schritt H3; echt seit Vorschlag c): Personal | Work. Startet immer als
// Personal, sperrt in Work die Eingabe, speichert nichts. Ein Klick meldet den Wechsel über onSwitch (app.js schickt
// context_set), die Bestätigung des Backends kommt über apply() und meldet nichts zurück.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const Context = require(path.join(ROOT, "renderer", "context-bar.js"));
const read = (name) => fs.readFileSync(path.join(ROOT, "renderer", name), "utf-8");
const src = read("context-bar.js");
const html = read("index.html");
const app = read("app.js");

function node(extra = {}) {
  const set = new Set();
  return {
    attributes: {}, listeners: {}, dataset: {}, hidden: false, disabled: false, placeholder: "",
    setAttribute(name, value) { this.attributes[name] = String(value); },
    addEventListener(name, fn) { this.listeners[name] = fn; },
    click() { this.listeners.click && this.listeners.click(); },
    classList: { toggle(name, on) { if (on) set.add(name); else set.delete(name); }, contains: (name) => set.has(name) },
    ...extra,
  };
}

function setup() {
  const personal = node({ dataset: { ctx: "personal" } });
  const work = node({ dataset: { ctx: "work" } });
  const bar = { querySelectorAll: () => [personal, work] };
  const panel = node();
  const band = node({ hidden: true });
  const input = node({ placeholder: "Nachricht an Trinity" });
  const sendBtn = node();
  const seen = [];
  const switched = [];
  const ctl = Context.create({ bar, panel, band, input, sendBtn, onChange: (c) => seen.push(c), onSwitch: (c) => switched.push(c) });
  return { ctl, personal, work, panel, band, input, sendBtn, seen, switched };
}

describe("Kontext-Leiste — Verhalten", () => {
  it("startet als Personal, Eingabe offen, Band versteckt", () => {
    const { ctl, personal, work, panel, band, input, sendBtn } = setup();
    assert.equal(ctl.get(), "personal");
    assert.equal(personal.attributes["aria-pressed"], "true");
    assert.equal(work.attributes["aria-pressed"], "false");
    assert.equal(panel.classList.contains("ctx-work"), false);
    assert.equal(band.hidden, true);
    assert.equal(input.disabled, false);
    assert.equal(sendBtn.disabled, false);
  });

  it("Work sperrt Eingabe und Senden, zeigt das Band und markiert das Panel", () => {
    const { ctl, work, panel, band, input, sendBtn, seen } = setup();
    work.click();
    assert.equal(ctl.get(), "work");
    assert.equal(work.attributes["aria-pressed"], "true");
    assert.equal(panel.classList.contains("ctx-work"), true);
    assert.equal(band.hidden, false);
    assert.equal(input.disabled, true);
    assert.equal(input.placeholder, Context.LOCK_HINT);
    assert.equal(sendBtn.disabled, true);
    assert.deepEqual(seen, ["personal", "work"]);
  });

  it("zurück zu Personal stellt Platzhalter und Eingabe wieder her; toggle wechselt hin und her", () => {
    const { ctl, personal, input } = setup();
    ctl.toggle();
    assert.equal(ctl.get(), "work");
    personal.click();
    assert.equal(ctl.get(), "personal");
    assert.equal(input.disabled, false);
    assert.equal(input.placeholder, "Nachricht an Trinity");
    assert.equal(ctl.set("unsinn"), "personal", "unbekannte Werte fallen auf Personal zurück");
  });

  it("Klick und toggle melden den Wechsel (onSwitch), apply() vom Backend nicht", () => {
    const { ctl, work, input, switched } = setup();
    work.click();
    ctl.toggle();
    assert.deepEqual(switched, ["work", "personal"]);
    assert.equal(ctl.apply("work"), "work");
    assert.equal(input.disabled, true, "die Bestätigung des Backends sperrt die Eingabe genauso");
    assert.equal(ctl.apply("work"), "work");
    assert.deepEqual(switched, ["work", "personal"], "apply schickt nichts zurück");
  });

  it("läuft ohne DOM-Teile (fehlende Elemente stürzen nicht ab)", () => {
    const ctl = Context.create({});
    assert.equal(ctl.toggle(), "work");
  });
});

describe("Kontext-Leiste — keine Speicherung, Backend nur über app.js", () => {
  it("context-bar.js speichert nichts und spricht selbst nicht mit dem Backend", () => {
    for (const bad of [/localStorage/, /sessionStorage/, /WebSocket/, /\bsend\(/, /fetch\(/, /ipcRenderer/]) {
      assert.doesNotMatch(src, bad, String(bad));
    }
  });

  it("index.html: Leiste mit Personal aktiv, Work ohne Mock-Marke, Band versteckt, Skript vor app.js", () => {
    assert.match(html, /<div class="ctx-bar" id="ctx-bar" role="group" aria-label="Kontext">/);
    assert.match(html, /data-ctx="personal" aria-pressed="true">Personal</);
    assert.match(html, /data-ctx="work" aria-pressed="false"[^>]*>Work · Lokal<\/button>/);
    assert.doesNotMatch(html, /ctx-mock|Mock-Vorschau/);
    assert.match(html, /<div class="ctx-band" id="ctx-band" role="status" hidden>/);
    const ctxPos = html.indexOf('<script src="context-bar.js"></script>');
    assert.ok(ctxPos > 0 && ctxPos < html.indexOf('<script src="app.js"></script>'));
  });

  it("app.js verdrahtet die Leiste mit Eingabe und Senden-Knopf", () => {
    assert.match(app, /window\.TrinityContext\?\.create\(\{/);
    assert.match(app, /input: textInput, sendBtn/);
    assert.match(app, /onSwitch: \(ctx\) => send\(\{ type: "context_set", context: ctx \}\)/);
    assert.match(app, /data\.type === "context_info"\) contextBar\?\.apply\(data\.context\)/);
    assert.match(app, /send\(\{ type: "context_get" \}\)/);
    assert.match(app, /send\(\{ type: "workflows_get" \}\)/);
  });
});

// Zieldatei 37 (2026-11-21, PROTOTYP): Lebensbereich innerhalb von Personal. Die Auswahl meldet nur den Wunsch
// (onArea -> area_set), was gilt, kommt mit context_info vom Backend (showAreas).
function areaSetup() {
  const select = node({ value: "", children: [] });
  select.ownerDocument = { createElement: () => ({ value: "", textContent: "" }) };
  select.replaceChildren = (...kids) => { select.children = kids; };
  select.change = () => select.listeners.change && select.listeners.change();
  const work = node({ dataset: { ctx: "work" } });
  const personal = node({ dataset: { ctx: "personal" } });
  const asked = [];
  const ctl = Context.create({ bar: { querySelectorAll: () => [personal, work] }, areaSelect: select, onArea: (a) => asked.push(a) });
  return { ctl, select, work, personal, asked };
}
const INFO = { context: "personal", area: "", areas: [
  { id: "familie", label: "Familie", enabled: true },
  { id: "alt", label: "<b>Alt</b>", enabled: false, merged_into: "familie" },
] };

describe("Kontext-Leiste — Lebensbereiche", () => {
  it("ohne Bereiche versteckt, mit Bereichen: Allgemein plus nur die eingeschalteten", () => {
    const { ctl, select } = areaSetup();
    assert.equal(select.hidden, true);
    ctl.showAreas(INFO);
    assert.equal(select.hidden, false);
    assert.deepEqual(select.children.map((o) => [o.value, o.textContent]), [["", "Allgemein"], ["familie", "Familie"]]);
    assert.equal(select.value, "");
  });

  it("Auswahl meldet nur den Wunsch; abgelehnt springt sie auf den bestätigten Bereich zurück", () => {
    const { ctl, select, asked } = areaSetup();
    ctl.showAreas(INFO);
    select.value = "familie";
    select.change();
    assert.deepEqual(asked, ["familie"]);
    ctl.showAreas();   // area_error
    assert.equal(select.value, "");
    ctl.showAreas({ ...INFO, area: "familie" });
    assert.equal(select.value, "familie");
  });

  it("Work versteckt die Auswahl, zurück in Personal ist sie wieder da", () => {
    const { ctl, select, work, personal } = areaSetup();
    ctl.showAreas(INFO);
    work.click();
    assert.equal(select.hidden, true);
    personal.click();
    assert.equal(select.hidden, false);
  });

  it("Namen nur als Text, app.js schickt area_set und zeigt Ablehnungen", () => {
    assert.match(src, /opt\.textContent = a\.label/);
    assert.doesNotMatch(src, /innerHTML/);
    assert.match(html, /<select class="ctx-area" id="ctx-area" aria-label="Lebensbereich"[^>]* hidden><\/select>/);
    assert.match(app, /onArea: \(area\) => send\(\{ type: "area_set", area \}\)/);
    assert.match(app, /data\.type === "context_info"\) contextBar\?\.showAreas\(data\)/);
    assert.match(app, /data\.type === "area_error"\) \{/);
  });

  it("Work zeigt Dock-Status (Work · Lokal / Work · Verbunden) ohne Mock-Label", () => {
    const { ctl, work } = setup();
    assert.doesNotMatch(src, /Mock/);
    assert.match(html, /Work · Lokal/);
    ctl.setDock({ connected: true, workspace_name: "Acme GmbH" });
    assert.equal(work.textContent, "Work · Verbunden");
    assert.match(work.title, /Acme GmbH/);
    ctl.setDock({ connected: false });
    assert.equal(work.textContent, "Work · Lokal");
  });
});
