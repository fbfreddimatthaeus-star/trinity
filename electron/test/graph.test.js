"use strict";

// 2026-11-22 (Zieldatei 36.3, PROTOTYP): Panel „Zusammenhänge“ — Ziele, Entscheidungen und Lernziele mit ihren
// Beziehungen, nur aus freigegebenen Quellen, jede Beziehung mit ihrer Datei als Grundlage.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = (...p) => fs.readFileSync(path.join(__dirname, "..", ...p), "utf8");
const panel = read("renderer", "panel-graph.js");
const main = read("..", "backend", "main.py");

// Kleines Ersatz-DOM: genug für h()/clear()/section() aus panels.js.
function el(tag) {
  return {
    tag, children: [], className: "", textContent: "", attrs: {}, listeners: {},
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

function load() {
  let spec = null;
  const window = {
    TrinityPanels: {
      h, clear: (e) => { e.children = []; },
      section: (title, children) => h("div", { class: "sp-section" }, [h("div", { class: "sp-h", text: title }), ...[].concat(children || [])]),
      register: (id, s) => { assert.equal(id, "graph"); spec = s; },
    },
  };
  vm.runInNewContext(panel, { window });
  const sent = [];
  // JSON-Kopie: Objekte aus dem vm-Kontext haben einen anderen Prototyp (deepEqual wäre sonst falsch-rot)
  const ctx = { body: el("div"), send: (m) => sent.push(JSON.parse(JSON.stringify(m))), isOpen: () => true };
  spec.open(ctx);
  return { spec, ctx, sent };
}

const INFO = {
  type: "graph_info", ok: true, available: true, note: "Nur was in deinen Dateien steht.", truncated: false,
  sources: { goals: true, decisions: true, learning: false },
  nodes: [
    { id: "ziel:hm", type: "ziel", label: "Halbmarathon laufen", detail: "Ziel · aktiv", path: "Ziele/hm/ziel.md", source: "goals" },
    { id: "teilziel:hm:m1", type: "teilziel", label: "10 km", detail: "offen", path: "Ziele/hm/meta.json", source: "goals" },
    { id: "entscheidung:d1", type: "entscheidung", label: "Neue Laufschuhe?", detail: "Entscheidung", path: "Entscheidungen/d1.md", source: "decisions" },
  ],
  edges: [
    { from: "ziel:hm", to: "teilziel:hm:m1", relation: "hat Teilziel", kind: "struktur", basis: "Ziele/hm/meta.json" },
    { from: "ziel:hm", to: "entscheidung:d1", relation: "verweist auf", kind: "verweis", basis: "Ziele/hm/ziel.md" },
    { from: "ziel:hm", to: "link:weg", relation: "verweist auf", kind: "verweis", basis: "Ziele/hm/ziel.md" },
  ],
};

describe("Panel „Zusammenhänge“", () => {
  it("graph_get hat einen Handler im Backend, das Panel steht im HUD", () => {
    const sent = new Set([...panel.matchAll(/type: "(graph_[a-z]+)"/g)].map((m) => m[1]));
    assert.deepEqual([...sent], ["graph_get"]);
    assert.match(main, /"graph_get": "_ws_graph_get"/);
    assert.match(main, /async def _ws_graph_get\(/);
    const html = read("renderer", "index.html");
    assert.match(html, /data-panel="graph"[^>]*id="graph-btn"/);
    assert.match(html, /<script src="panel-timeline\.js"><\/script>\s*<script src="panel-graph\.js"><\/script>/);
  });

  it("baut alles mit h()/textContent — kein innerHTML, kein eval", () => {
    assert.doesNotMatch(panel, /\.innerHTML|\.outerHTML|insertAdjacentHTML|\beval\(|new Function/);
  });

  it("Übersicht, Eintrag mit Grundlage je Beziehung, zurück zur Übersicht", () => {
    const { spec, ctx, sent } = load();
    assert.deepEqual(sent, [{ type: "graph_get" }]);
    assert.ok(texts(ctx.body).includes("Lade …"));
    spec.onMessage(INFO, ctx);
    const overview = texts(ctx.body);
    assert.ok(overview.includes("Freigegeben: Ziele, Entscheidungen"));
    assert.ok(overview.includes("Ziele (1)") && overview.includes("Entscheidungen (1)"));
    assert.ok(!overview.some((t) => t.startsWith("10 km")), "Teilziele nur über ihr Ziel");
    click(find(ctx.body, "Halbmarathon laufen · 3 Beziehungen"));
    const detail = texts(ctx.body);
    assert.ok(detail.includes("Ziel · aktiv · Datei: Ziele/hm/ziel.md"));
    assert.ok(detail.includes("Grundlage: Ziele/hm/meta.json (steht in der Datei)"));
    assert.ok(detail.includes("Grundlage: Ziele/hm/ziel.md (Link in der Datei)"));
    assert.ok(detail.includes("nicht angezeigt"));
    click(find(ctx.body, "Neue Laufschuhe?"));
    assert.ok(texts(ctx.body).includes("← verweist auf"));
    click(find(ctx.body, "Zur Übersicht"));
    assert.ok(texts(ctx.body).includes("Ziele (1)"));
    click(find(ctx.body, "Neu berechnen"));
    assert.deepEqual(sent.at(-1), { type: "graph_get" });
  });

  it("ohne Freigabe, Kürzung und Sperre", () => {
    const { spec, ctx } = load();
    spec.onMessage({ ...INFO, sources: {}, nodes: [], edges: [], truncated: true }, ctx);
    assert.ok(texts(ctx.body).includes("Freigegeben: keine"));
    assert.ok(texts(ctx.body).includes("Noch keine Einträge."));
    assert.ok(texts(ctx.body).includes("Gekürzt: gezeigt werden 0 Einträge."));
    // Befund Oberfläche 2026-11-22: Kopf und leere Liste stehen in Karten wie in den anderen Panels
    const body = ctx.body.children[0];
    assert.deepEqual(body.children.map((c) => c.className), ["sp-section", "sp-section"]);
    spec.onMessage({ type: "graph_info", ok: false, message: "Die Zusammenhänge gibt es nur im Kontext Personal." }, ctx);
    assert.deepEqual(texts(ctx.body), ["Die Zusammenhänge gibt es nur im Kontext Personal."]);
  });
});
