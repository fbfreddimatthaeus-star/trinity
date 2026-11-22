"use strict";

// 2026-11-22 (Zieldatei 43, PROTOTYP): Panel „Zeitleiste“ — Ereignisse nur aus freigegebenen Quellen, alte Stände
// vergleichen und einzeln löschen, Szenarien als reine Rechnung aus den Annahmen des Nutzers.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = (...p) => fs.readFileSync(path.join(__dirname, "..", ...p), "utf8");
const panel = read("renderer", "panel-timeline.js");
const main = read("..", "backend", "main.py");

// Kleines Ersatz-DOM: genug für h()/clear()/section()/status() aus panels.js.
function el(tag) {
  return {
    tag, children: [], className: "", textContent: "", value: "", checked: false, attrs: {}, listeners: {},
    appendChild(c) { this.children.push(c); return c; },
    append(...cs) { for (const c of cs) this.children.push(c); },
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener(evt, fn) { (this.listeners[evt] = this.listeners[evt] || []).push(fn); },
  };
}
function h(tag, props, children) {
  const e = el(tag);
  const p = props || {};
  if (p.class) e.className = p.class;
  if (p.text !== undefined && p.text !== null) e.textContent = String(p.text);
  if (p.type) e.type = p.type;
  if (p.value !== undefined) e.value = p.value;
  if (p.attrs) for (const [k, v] of Object.entries(p.attrs)) e.setAttribute(k, String(v));
  if (p.on) for (const [evt, fn] of Object.entries(p.on)) e.addEventListener(evt, fn);
  for (const c of [].concat(children || [])) {
    if (c === null || c === undefined || c === false) continue;
    e.appendChild(typeof c === "string" ? Object.assign(el("#text"), { textContent: c }) : c);
  }
  return e;
}
const texts = (e) => [e.textContent, ...e.children.flatMap(texts)].filter(Boolean);
const find = (e, text) => (e.tag === "button" && e.textContent === text ? e : e.children.map((c) => find(c, text)).find(Boolean));
const byLabel = (e, label) => (e.attrs["aria-label"] === label ? e : e.children.map((c) => byLabel(c, label)).find(Boolean));
const fire = (e, evt) => { assert.ok(e, "Element fehlt"); for (const fn of e.listeners[evt] || []) fn(); };
const click = (e) => fire(e, "click");

function load(confirmAnswer = true) {
  let spec = null;
  const window = {
    confirm: () => confirmAnswer,
    TrinityPanels: {
      h, clear: (e) => { e.children = []; },
      section: (title, children) => h("div", { class: "sp-section" }, [h("div", { class: "sp-h", text: title }), ...[].concat(children || [])]),
      status: (e, text) => { if (e) e.textContent = text || ""; },
      register: (id, s) => { assert.equal(id, "timeline"); spec = s; },
    },
  };
  vm.runInNewContext(panel, { window });
  const sent = [];
  // JSON-Kopie: Objekte aus dem vm-Kontext haben einen anderen Prototyp (deepEqual wäre sonst falsch-rot)
  const ctx = { body: el("div"), send: (m) => sent.push(JSON.parse(JSON.stringify(m))), isOpen: () => true };
  spec.open(ctx);
  return { spec, ctx, sent };
}

const NOTE = "Ein Szenario ist eine Rechnung aus deinen Annahmen, keine Vorhersage.";
const INFO = {
  type: "timeline_info", enabled: true, versions_enabled: true, scenarios_enabled: true, blocked: "",
  source_labels: { goals: "Ziele", decisions: "Entscheidungen", learning: "Lernziele" },
  sources: { goals: true, decisions: true, learning: true }, scenarios: true, scenario_note: NOTE, note: "",
  events: [{ key: "ev-1", date: "2026-11-01", source: "goals", label: "Ziel angelegt", text: "Halbmarathon laufen", hidden: false }],
  more: 2,
  hidden: [{ key: "ev-2", date: "2026-10-01", source: "decisions", label: "Entschieden", text: "Neues Rad", hidden: true }],
  own: [{ id: "o1", date: "2026-09-01", text: "Umzug nach Köln" }],
  versions: [{ key: "goal-halbmarathon-laufen", kind: "goal", kind_label: "Ziel", title: "Halbmarathon laufen", gone: false,
    gone_label: "", source_on: true, versions: [{ n: 0, at: "2026-11-01T10:00:00", how: "gespeichert" },
      { n: 1, at: "2026-11-20T10:00:00", how: "erkannt" }] }],
  scenario_goals: [{ id: "halbmarathon-laufen", title: "Halbmarathon laufen", due: "2027-04-01",
    milestones: [{ id: "m1", title: "10 km", done: false, after: "", due: "" }, { id: "m2", title: "15 km", done: true, after: "", due: "" }],
    inputs: { a: { hours_per_item: "7", hours_per_week: "3,5" } } }],
  today: "2026-11-22",
};

describe("Panel „Zeitleiste“", () => {
  it("jeder gesendete timeline_*-Typ hat einen Handler im Backend, das Panel steht im HUD", () => {
    const sent = new Set([...panel.matchAll(/type: "(timeline_[a-z]+)"/g)].map((m) => m[1]));
    assert.deepEqual([...sent].sort(), ["timeline_compare", "timeline_get", "timeline_scenario", "timeline_update"]);
    for (const type of sent) {
      assert.match(main, new RegExp(`"${type}": "_ws_${type}"`), `kein Backend-Handler für ${type}`);
      assert.match(main, new RegExp(`async def _ws_${type}\\(`), `Methode _ws_${type} fehlt`);
    }
    const html = read("renderer", "index.html");
    assert.match(html, /data-panel="timeline"[^>]*id="timeline-btn"/);
    assert.match(html, /<script src="panel-learning\.js"><\/script>\s*<script src="panel-timeline\.js"><\/script>/);
  });

  it("baut alles mit h()/textContent — kein innerHTML, kein eval", () => {
    assert.doesNotMatch(panel, /\.innerHTML|\.outerHTML|insertAdjacentHTML|\beval\(|new Function/);
  });

  it("Quellen freigeben, Ereignisse aus- und einblenden, eigene Ereignisse eintragen", () => {
    const { spec, ctx, sent } = load();
    assert.deepEqual(sent, [{ type: "timeline_get" }]);
    spec.onMessage(INFO, ctx);
    assert.ok(texts(ctx.body).includes("01.11.2026 · Ziel angelegt"));
    assert.ok(texts(ctx.body).includes("… und 2 ältere."));
    byLabel(ctx.body, "Entscheidungen").checked = false;
    click(find(ctx.body, "Freigabe speichern"));
    assert.deepEqual(sent.at(-1), { type: "timeline_update", action: "sources", sources: { goals: true, decisions: false, learning: true } });
    click(find(ctx.body, "Ausblenden"));
    assert.deepEqual(sent.at(-1), { type: "timeline_update", action: "hide", key: "ev-1" });
    click(find(ctx.body, "Einblenden"));
    assert.deepEqual(sent.at(-1), { type: "timeline_update", action: "unhide", key: "ev-2" });
    const count = sent.length;
    click(find(ctx.body, "Eintragen"));
    assert.equal(sent.length, count, "ohne Datum und Text wird nichts gesendet");
    byLabel(ctx.body, "Datum des Ereignisses").value = "2026-11-21";
    byLabel(ctx.body, "Ereignis").value = "  Erster Lauf  ";
    click(find(ctx.body, "Eintragen"));
    assert.deepEqual(sent.at(-1), { type: "timeline_update", action: "add_event", date: "2026-11-21", text: "Erster Lauf" });
  });

  it("Stände vergleichen zeigt die Unterschiede; Versionen und eigene Ereignisse nur nach Bestätigung löschen", () => {
    const no = load(false);
    no.spec.onMessage(INFO, no.ctx);
    click(find(no.ctx.body, "Versionen löschen"));
    click(find(no.ctx.body, "Entfernen"));
    assert.ok(!no.sent.some((m) => m.action === "delete_versions" || m.action === "remove_event"));

    const { spec, ctx, sent } = load(true);
    spec.onMessage(INFO, ctx);
    assert.ok(texts(ctx.body).some((t) => t.includes("2 Stände, zuletzt 20.11.2026")));
    click(find(ctx.body, "Vergleichen"));
    assert.deepEqual(sent.at(-1), { type: "timeline_compare", key: "goal-halbmarathon-laufen", a: 0, b: 1 });
    spec.onMessage({ type: "timeline_compared", ok: true, key: "goal-halbmarathon-laufen",
      a: { n: 0, at: "2026-11-01T10:00:00", how: "gespeichert" }, b: { n: 1, at: "2026-11-20T10:00:00", how: "erkannt" },
      changes: [{ field: "due", label: "Frist", old: "2027-05-01", new: "2027-04-01" },
        { field: "risks", label: "Risiken", added: ["Knie"], removed: ["Zeit"] },
        { field: "milestones", label: "Teilziele", added: [], removed: [], reordered: true }] }, ctx);
    const shown = texts(ctx.body);
    for (const line of ["Frist: „2027-05-01“ → „2027-04-01“", "+ Knie", "− Zeit", "Reihenfolge geändert"]) {
      assert.ok(shown.includes(line), line);
    }
    click(find(ctx.body, "Versionen löschen"));
    assert.deepEqual(sent.at(-1), { type: "timeline_update", action: "delete_versions", key: "goal-halbmarathon-laufen" });
    click(find(ctx.body, "Entfernen"));
    assert.deepEqual(sent.at(-1), { type: "timeline_update", action: "remove_event", id: "o1" });
  });

  it("Szenario: rechnet mit den Annahmen des Nutzers, zeigt den Hinweis, behält die Eingaben", () => {
    const { spec, ctx, sent } = load();
    spec.onMessage(INFO, ctx);
    assert.ok(texts(ctx.body).includes(NOTE));
    const drop = byLabel(ctx.body, "Szenario A: Fällt weg");
    assert.deepEqual(drop.children.map((o) => o.value), ["", "m1"], "nur offene Teilziele zur Auswahl");
    byLabel(ctx.body, "Szenario A: Zeit pro Woche (Stunden)").value = "5";
    click(find(ctx.body, "Rechnen"));
    assert.deepEqual(sent.at(-1), { type: "timeline_scenario", id: "halbmarathon-laufen",
      a: { hours_per_item: "7", hours_per_week: "5" }, b: null });
    spec.onMessage({ type: "timeline_scenario_result", ok: true, goal: "Halbmarathon laufen", note: NOTE, diff: {}, b: null,
      a: { ok: true, items: [{ id: "m1", title: "10 km", finish: "2026-12-02", due: "", buffer_days: null }], end: "2026-12-02",
        goal_due: "2027-04-01", buffer_days: 120, blocked: [], moved: [], assumptions: ["Aufwand je Teilziel: 7 Stunden (deine Annahme)"],
        data: ["Gelesen aus Ziele/…/meta.json, nichts daran geändert"] } }, ctx);
    const shown = texts(ctx.body);
    assert.ok(shown.includes("Ende: 02.12.2026 · Zielfrist 01.04.2027 · Puffer +120 Tage"));
    assert.ok(shown.includes("Annahmen: Aufwand je Teilziel: 7 Stunden (deine Annahme)"));
    assert.equal(byLabel(ctx.body, "Szenario A: Zeit pro Woche (Stunden)").value, "5", "Eingabe bleibt nach dem Rechnen stehen");
  });

  it("Szenarien ausschalten nur nach Bestätigung; gesperrt (Arbeit) zeigt nur den Hinweis", () => {
    const no = load(false);
    no.spec.onMessage(INFO, no.ctx);
    const toggle = byLabel(no.ctx.body, "Szenarien an");
    toggle.checked = false;
    fire(toggle, "change");
    assert.ok(!no.sent.some((m) => m.action === "scenarios"));
    assert.equal(toggle.checked, true);
    const yes = load(true);
    yes.spec.onMessage(INFO, yes.ctx);
    const on = byLabel(yes.ctx.body, "Szenarien an");
    on.checked = false;
    fire(on, "change");
    assert.deepEqual(yes.sent.at(-1), { type: "timeline_update", action: "scenarios", on: false });

    const blocked = load();
    blocked.spec.onMessage({ type: "timeline_info", enabled: true, blocked: "Die Zeitleiste gibt es nur im Kontext Personal.",
      events: [], versions: [] }, blocked.ctx);
    assert.deepEqual(texts(blocked.ctx.body), ["Die Zeitleiste gibt es nur im Kontext Personal."]);
  });
});
