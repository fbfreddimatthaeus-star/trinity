"use strict";

// 2026-11-22 (Zieldatei 41, PROTOTYP): Panel „Lernen“ — Lernziele, Plan, Karten, Abfrage mit Selbstbewertung,
// Vorschläge von Trinity nur auf Wunsch und unbestätigt.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = (...p) => fs.readFileSync(path.join(__dirname, "..", ...p), "utf8");
const panel = read("renderer", "panel-learning.js");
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
const click = (e) => { assert.ok(e, "Knopf fehlt"); for (const fn of e.listeners.click || []) fn(); };

function load(confirmAnswer = true) {
  let spec = null;
  const window = {
    confirm: () => confirmAnswer,
    TrinityPanels: {
      h, clear: (e) => { e.children = []; },
      section: (title, children) => h("div", { class: "sp-section" }, [h("div", { class: "sp-h", text: title }), ...[].concat(children || [])]),
      status: (e, text) => { if (e) e.textContent = text || ""; },
      register: (id, s) => { assert.equal(id, "learning"); spec = s; },
    },
  };
  vm.runInNewContext(panel, { window });
  const sent = [];
  // JSON-Kopie: Objekte aus dem vm-Kontext haben einen anderen Prototyp (deepEqual wäre sonst falsch-rot)
  const ctx = { body: el("div"), send: (m) => sent.push(JSON.parse(JSON.stringify(m))), isOpen: () => true };
  spec.open(ctx);
  return { spec, ctx, sent };
}

const GOAL = {
  id: "statistik", title: "Statistik", area_label: "Studium", profile: {},
  plan: [{ id: "s1", text: "Kapitel 1 lesen", done: false, origin: "nutzer" }],
  cards: [
    { id: "k1", front: "Was ist der Median?", back: "Der mittlere Wert", source: "Skript S. 4", box: 1, due: "2026-11-22", due_now: true, last: "" },
    { id: "k2", front: "Was ist die Varianz?", back: "Mittlere quadratische Abweichung", source: "", box: 3, due: "2026-11-30", due_now: false, last: "gewusst" },
  ],
  proposals: [{ id: "v1", kind: "card", front: "Was ist ein Quantil?", back: "Ein Teilungspunkt" }],
  progress: { text: "Fortschritt: noch kein Beleg." },
};
const INFO = { type: "learning_info", enabled: true, blocked: "", goals: [GOAL], note: "Selbsteinschätzung bei der Abfrage — ein Hinweis, keine Bewertung deines Könnens.",
  grades: { gewusst: "gewusst", teilweise: "teilweise", nicht: "nicht gewusst" }, proposal_label: "Vorschlag (Trinity, unbestätigt)" };

describe("Panel „Lernen“", () => {
  it("jeder gesendete learning_*-Typ hat einen Handler im Backend, das Panel steht im HUD", () => {
    const sent = new Set([...panel.matchAll(/type: "(learning_[a-z]+)"/g)].map((m) => m[1]));
    assert.deepEqual([...sent].sort(), ["learning_get", "learning_propose", "learning_update"]);
    for (const type of sent) {
      assert.match(main, new RegExp(`"${type}": "_ws_${type}"`), `kein Backend-Handler für ${type}`);
      assert.match(main, new RegExp(`async def _ws_${type}\\(`), `Methode _ws_${type} fehlt`);
    }
    const html = read("renderer", "index.html");
    assert.match(html, /data-panel="learning"[^>]*id="learning-btn"/);
    assert.match(html, /<script src="panel-sleep\.js"><\/script>\s*<script src="panel-learning\.js"><\/script>/);
  });

  it("baut alles mit h()/textContent — kein innerHTML, kein eval", () => {
    assert.doesNotMatch(panel, /\.innerHTML|\.outerHTML|insertAdjacentHTML|\beval\(|new Function/);
  });

  it("Abfrage: erst die Frage, Antwort nur auf Klick, dann bewertet der Nutzer sich selbst", () => {
    const { spec, ctx, sent } = load();
    assert.deepEqual(sent, [{ type: "learning_get" }]);
    spec.onMessage(INFO, ctx);
    assert.ok(texts(ctx.body).includes("Fortschritt: noch kein Beleg."));
    click(find(ctx.body, "Abfrage starten"));
    assert.ok(texts(ctx.body).includes("Was ist der Median?"));
    assert.ok(!texts(ctx.body).includes("Der mittlere Wert"), "Antwort erst nach „Antwort zeigen“");
    assert.equal(find(ctx.body, "gewusst"), undefined, "Bewerten erst nach dem Aufdecken");
    click(find(ctx.body, "Antwort zeigen"));
    assert.ok(texts(ctx.body).includes("Der mittlere Wert"));
    assert.ok(texts(ctx.body).includes("Quelle: Skript S. 4"));
    assert.ok(find(ctx.body, "teilweise") && find(ctx.body, "nicht gewusst"));
    click(find(ctx.body, "gewusst"));
    assert.deepEqual(sent.at(-1), { type: "learning_update", action: "grade", id: "statistik", item: "k1", grade: "gewusst" });
    // nach der Bewertung ist nichts mehr fällig → die Abfrage endet von selbst
    spec.onMessage({ ...INFO, type: "learning_saved", ok: true, message: "Eingetragen.",
      goals: [{ ...GOAL, cards: GOAL.cards.map((c) => ({ ...c, due_now: false })) }] }, ctx);
    assert.ok(texts(ctx.body).includes("Heute ist keine Karte fällig."));
  });

  it("Vorschläge sind als unbestätigt markiert und werden nur auf Klick übernommen oder verworfen", () => {
    const { spec, ctx, sent } = load();
    spec.onMessage(INFO, ctx);
    assert.ok(texts(ctx.body).some((t) => t.startsWith("Vorschlag (Trinity, unbestätigt)")));
    assert.equal(sent.filter((m) => m.type === "learning_propose").length, 0, "kein Vorschlag ohne Wunsch");
    click(find(ctx.body, "Übernehmen"));
    assert.deepEqual(sent.at(-1), { type: "learning_update", action: "accept", id: "statistik", item: "v1" });
    click(find(ctx.body, "Verwerfen"));
    assert.deepEqual(sent.at(-1), { type: "learning_update", action: "reject", id: "statistik", item: "v1" });
    click(find(ctx.body, "Karten vorschlagen"));
    assert.deepEqual(sent.at(-1), { type: "learning_propose", id: "statistik", kind: "cards" });
  });

  it("Löschen nur nach Bestätigung; gesperrt (Arbeit) zeigt nur den Hinweis", () => {
    const no = load(false);
    no.spec.onMessage(INFO, no.ctx);
    click(find(no.ctx.body, "Lernziel löschen"));
    assert.ok(!no.sent.some((m) => m.action === "delete"));
    const yes = load(true);
    yes.spec.onMessage(INFO, yes.ctx);
    click(find(yes.ctx.body, "Lernziel löschen"));
    assert.deepEqual(yes.sent.at(-1), { type: "learning_update", action: "delete", id: "statistik" });

    const blocked = load();
    blocked.spec.onMessage({ type: "learning_info", enabled: true, blocked: "Lernziele gibt es nur im Kontext Personal.", goals: [] }, blocked.ctx);
    assert.deepEqual(texts(blocked.ctx.body), ["Lernziele gibt es nur im Kontext Personal."]);
  });
});
