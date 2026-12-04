"use strict";

// Workspace im HUD (Zieldatei Anhang E.6, 2026-11-14): Modul-Zuordnung und Verhalten von workspace-view.js mit
// einem kleinen Schein-DOM und Attrappen-Viewern, die Verdrahtung in app.js/index.html statisch.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const Workspace = require(path.join(ROOT, "renderer", "workspace-view.js"));
const read = (name) => fs.readFileSync(path.join(ROOT, "renderer", name), "utf-8");
const appSrc = read("app.js");
const htmlSrc = read("index.html");
const wsSrc = read("workspace-view.js");

function fakeDocument() {
  const doc = {
    focused: null,
    createElement(tag) {
      const node = {
        tagName: tag.toUpperCase(), children: [], className: "", textContent: "", id: "", hidden: false,
        attributes: {}, listeners: {}, type: "", title: "", disabled: false, tabIndex: 0,
        appendChild(child) { this.children.push(child); return child; },
        setAttribute(name, value) { this.attributes[name] = String(value); },
        addEventListener(name, fn) { this.listeners[name] = fn; },
        click() { this.listeners.click && this.listeners.click(); },
        focus() { doc.focused = this; },
        classList: {
          set: new Set(),
          add(name) { this.set.add(name); },
          remove(name) { this.set.delete(name); },
          contains(name) { return this.set.has(name); },
        },
      };
      return node;
    },
  };
  return doc;
}

function setup({ open = true } = {}) {
  const doc = fakeDocument();
  const el = (id) => Object.assign(doc.createElement("div"), { id });
  const shown = new Map(); // Bühne → Attrappen-Viewer
  const state = { open, opened: 0, closed: 0 };
  const opts = {
    doc,
    send: () => {},
    tabs: el("ws-bar"), modules: el("ws-modules"), layout: el("builder-layout"),
    banner: Object.assign(el("ws-banner"), { hidden: true }), bannerText: el("ws-banner-text"), back: el("ws-banner-back"),
    openBuilder: () => { state.open = true; state.opened += 1; },
    closeBuilder: () => { state.open = false; state.closed += 1; },
    isBuilderOpen: () => state.open,
    makeStage: (stage, idle) => {
      const viewer = { idle, shown: [], cleared: 0, show(msg) { this.shown.push(msg); }, clear() { this.cleared += 1; } };
      shown.set(stage, viewer);
      return viewer;
    },
  };
  const ws = Workspace.create(opts);
  const tab = (id) => opts.tabs.children.find((b) => b.id === `ws-tab-${id}`);
  const panel = (id) => opts.modules.children.find((p) => p.id === `ws-module-${id}`);
  const viewer = (id) => shown.get(panel(id).children[0]);
  return { ws, opts, state, tab, panel, viewer, doc };
}

const GLB = { type: "projection", content_type: "model_3d", title: "Auto", data: { format: "glb", data: "AAAA" } };

describe("Workspace — Modul-Zuordnung", () => {
  it("eigene Inhalte bekommen ein Modul, fremde keins", () => {
    const of = (content_type, data) => Workspace.moduleFor({ content_type, data });
    assert.equal(of("image"), "files");
    assert.equal(of("screenshot"), "files");
    assert.equal(of("markdown"), "files");
    assert.equal(of("chart"), "stats");
    assert.equal(of("code_graph"), "code");
    assert.equal(of("sketch"), "diagram");
    assert.equal(of("model_3d", { format: "glb" }), "3d");
    assert.equal(of("model_3d", { embed_url: "https://sketchfab.com/models/x/embed" }), null);
    assert.equal(of("map", { lat: 1, lon: 2 }), null);
    assert.equal(of("video", "https://x.org/a.mp4"), null);
    assert.equal(Workspace.moduleFor(null), null);
  });

  it("Builder bleibt das erste Modul, Fremde Apps ist als geplant markiert", () => {
    assert.equal(Workspace.MODULES[0].id, "builder");
    assert.deepEqual(Workspace.MODULES.map((m) => m.id), ["builder", "files", "stats", "code", "diagram", "3d", "apps"]);
    assert.ok(Workspace.MODULES.find((m) => m.id === "apps").planned);
  });
});

describe("Workspace — Reiter und Module", () => {
  it("baut Reiter mit Rollen, geplante Module sind gesperrt", () => {
    const { opts, tab, panel } = setup();
    assert.equal(opts.tabs.children.length, 7);
    assert.equal(opts.modules.children.length, 5);   // Builder ist #builder-layout, Fremde Apps hat kein Modul
    const apps = tab("apps");
    assert.ok(apps.disabled && apps.attributes["aria-disabled"] === "true");
    assert.equal(apps.children[0].textContent, "geplant");
    assert.equal(apps.title, Workspace.PLANNED);
    assert.equal(tab("3d").attributes.role, "tab");
    assert.equal(tab("3d").attributes["aria-controls"], "ws-module-3d");
    assert.equal(tab("builder").attributes["aria-controls"], "builder-layout");
    assert.equal(panel("3d").attributes.role, "tabpanel");
    assert.equal(panel("3d").attributes["aria-labelledby"], "ws-tab-3d");
  });

  it("startet im Builder: nur er ist sichtbar und fokussierbar", () => {
    const { opts, tab, panel } = setup();
    assert.equal(tab("builder").attributes["aria-selected"], "true");
    assert.equal(tab("builder").tabIndex, 0);
    assert.equal(tab("files").tabIndex, -1);
    assert.equal(opts.layout.hidden, false);
    assert.equal(panel("files").hidden, true);
  });

  it("Klick wechselt das Modul und blendet den Builder aus", () => {
    const { ws, opts, tab, panel } = setup();
    tab("stats").click();
    assert.equal(ws.active(), "stats");
    assert.equal(opts.layout.hidden, true);
    assert.equal(panel("stats").hidden, false);
    assert.equal(tab("stats").attributes["aria-selected"], "true");
    assert.equal(tab("builder").attributes["aria-selected"], "false");
  });

  it("Pfeiltasten, Pos1 und Ende wandern über die nutzbaren Reiter", () => {
    const { ws, tab, doc } = setup();
    const key = (k) => tab(ws.active()).listeners.keydown({ key: k, preventDefault() {} });
    key("ArrowRight");
    assert.equal(ws.active(), "files");
    assert.equal(doc.focused, tab("files"));
    key("End");
    assert.equal(ws.active(), "3d");   // Fremde Apps ist gesperrt und wird übersprungen
    key("ArrowRight");
    assert.equal(ws.active(), "builder");
    key("ArrowLeft");
    assert.equal(ws.active(), "3d");
    key("Home");
    assert.equal(ws.active(), "builder");
    key("a");
    assert.equal(ws.active(), "builder");
  });
});

describe("Workspace — Inhalte", () => {
  it("Inhalt für das offene Modul wird sofort gezeigt", () => {
    const { ws, tab, viewer } = setup();
    tab("files").click();
    const msg = { type: "projection", content_type: "markdown", data: "# Plan" };
    ws.handle(msg);
    assert.deepEqual(viewer("files").shown, [msg]);
  });

  it("Inhalt für ein verdecktes Modul wartet und bekommt die Marke neu", () => {
    const { ws, tab, viewer } = setup();
    const msg = { type: "projection", content_type: "chart", data: {} };
    ws.handle(msg);
    assert.deepEqual(viewer("stats").shown, []);   // Vega braucht eine sichtbare Größe
    assert.ok(tab("stats").classList.contains("has-new"));
    tab("stats").click();
    assert.deepEqual(viewer("stats").shown, [msg]);
    assert.ok(!tab("stats").classList.contains("has-new"));
  });

  it("bei geschlossenem Build-Mode wird erst beim Öffnen gerendert", () => {
    const { ws, state, tab, viewer } = setup();
    tab("files").click();
    state.open = false;
    const msg = { type: "projection", content_type: "image", data: "data:image/png;base64,AA" };
    ws.handle(msg);
    assert.deepEqual(viewer("files").shown, []);
    state.open = true;
    ws.opened();
    assert.deepEqual(viewer("files").shown, [msg]);
  });

  it("Karten, Videos und Einbettungen zeigt der Workspace nicht", () => {
    const { ws, opts, viewer } = setup();
    ws.handle({ type: "projection", content_type: "map", data: { lat: 1, lon: 2 } });
    ws.handle({ type: "projection", content_type: "video", data: "https://x.org/a.mp4" });
    ws.handle({ type: "projection", content_type: "model_3d", data: { embed_url: "https://sketchfab.com/x" } });
    for (const id of ["files", "stats", "code", "diagram", "3d"]) assert.deepEqual(viewer(id).shown, []);
    assert.ok(opts.tabs.children.every((b) => !b.classList.contains("has-new")));
  });

  it("projection_clear leert alle Module", () => {
    const { ws, tab, viewer } = setup();
    ws.handle({ type: "projection", content_type: "sketch", data: {} });
    ws.handle({ type: "projection_clear" });
    assert.ok(!tab("diagram").classList.contains("has-new"));
    tab("diagram").click();
    assert.deepEqual(viewer("diagram").shown, []);
    assert.equal(viewer("diagram").cleared, 1);
  });
});

describe("Workspace — angekündigter Wechsel zu 3D", () => {
  it("öffnet den Build-Mode, wechselt zu 3D und sagt es an; Zurück stellt den Stand wieder her", () => {
    const { ws, opts, state, tab, viewer } = setup({ open: false });
    ws.handle(GLB);
    assert.ok(tab("3d").classList.contains("has-new"));
    ws.handle({ type: "workspace_module", module: "3d", reason: "Trinity zeigt ein 3D-Modell: Auto" });
    assert.equal(state.opened, 1);
    assert.equal(ws.active(), "3d");
    assert.deepEqual(viewer("3d").shown, [GLB]);
    assert.equal(opts.banner.hidden, false);
    assert.equal(opts.bannerText.textContent, "Trinity zeigt ein 3D-Modell: Auto Chat und Arbeitsstand bleiben erhalten.");
    opts.back.click();
    assert.equal(ws.active(), "builder");
    assert.equal(state.closed, 1);
    assert.equal(opts.banner.hidden, true);
  });

  it("war der Build-Mode offen, bleibt er offen und das vorige Modul kommt zurück", () => {
    const { ws, opts, state, tab } = setup();
    tab("code").click();
    ws.handle({ type: "workspace_module", module: "3d", reason: "x" });
    ws.handle({ type: "workspace_module", module: "3d", reason: "y" });   // zweite Ansage merkt sich nicht 3D als Ausgang
    assert.equal(state.opened, 0);
    opts.back.click();
    assert.equal(ws.active(), "code");
    assert.equal(state.closed, 0);
  });

  it("ein eigener Reiter-Wechsel beendet die Ankündigung, unbekannte Module werden ignoriert", () => {
    const { ws, opts, tab } = setup();
    ws.handle({ type: "workspace_module", module: "3d", reason: "x" });
    tab("files").click();
    assert.equal(opts.banner.hidden, true);
    ws.handle({ type: "workspace_module", module: "apps", reason: "x" });
    ws.handle({ type: "workspace_module", module: "nichts", reason: "x" });
    assert.equal(ws.active(), "files");
    assert.equal(opts.banner.hidden, true);
  });
});

describe("Workspace — Verdrahtung und Grenzen", () => {
  it("index.html lädt die Viewer vor app.js und erlaubt blob: nur für Bilder und Modell-Daten", () => {
    const order = ["builder-view.js", "projection-view.js", "workspace-view.js", "app.js"].map((f) => htmlSrc.indexOf(`<script src="${f}">`));
    assert.ok(order.every((at) => at > 0));
    assert.deepEqual([...order].sort((a, b) => a - b), order);
    const csp = htmlSrc.match(/Content-Security-Policy"[^>]*>/)[0];
    assert.match(csp, /default-src 'none'; script-src 'self';/);   // Marketplace Schritt 3c
    assert.match(csp, /media-src 'self';/);
    assert.match(csp, /img-src 'self' data: blob:;/);
    assert.match(csp, /connect-src ws:\/\/localhost:8765 blob: data:;/);
    assert.ok(!/frame-src|https?:/.test(csp));   // keine fremden Seiten im HUD
  });

  it("Markup und CSS: Reiterleiste, Banner mit Zurück, #builder-layout[hidden] schlägt display:grid", () => {
    assert.match(htmlSrc, /id="ws-bar" role="tablist" aria-label="Workspace-Module"/);
    assert.match(htmlSrc, /id="ws-banner" role="status" aria-live="polite" hidden/);
    assert.match(htmlSrc, /id="ws-banner-back" type="button">Zurück</);
    assert.match(htmlSrc, /#builder-layout\[hidden\]\{display:none !important;\}/);
  });

  it("app.js meldet den Workspace an und reicht nur seine Nachrichten durch", () => {
    assert.match(appSrc, /send\(\{ type: "workspace_ready" \}\)/);
    assert.match(appSrc, /data\.type === "workspace_module"\) \{\s*workspace\?\.handle\(data\)/);
    assert.match(appSrc, /workspace\?\.opened\(\)/);
    assert.match(appSrc, /workspace\?\.dismiss\(\)/);
    assert.ok(appSrc.indexOf("const workspace =") < appSrc.indexOf("function openBuilderMode()"));
  });

  it("nur Anzeige: kein Speichern, Export oder Teilen aus dem Workspace", () => {
    assert.ok(!/download|saveAs|writeFile|clipboard|share|window\.open|trinityAPI/.test(wsSrc));
  });
});

describe("Workspace — Visuelle Brücke (Split-View, Chat-Karten, Dock-Pille)", () => {
  it("MODULE_LABELS exportiert lesbare Namen", () => {
    assert.equal(Workspace.MODULE_LABELS.builder, "Builder");
    assert.equal(Workspace.MODULE_LABELS.diagram, "Diagramm");
    assert.equal(Workspace.MODULE_LABELS["3d"], "3D");
  });

  it("neue Projektion bei geschlossenem Workspace öffnet Split-View und meldet Chat-Karte + Status", () => {
    const splits = [];
    const contents = [];
    const states = [];
    const fakeDoc = { createElement: () => ({ classList: { add() {}, remove() {}, toggle() {}, contains: () => false }, attrs: {}, children: [], setAttribute(k, v) { this.attrs[k] = v; }, appendChild(c) { this.children.push(c); return c; }, addEventListener() {} }) };
    const tabs = fakeDoc.createElement();
    const modules = fakeDoc.createElement();
    const back = fakeDoc.createElement();
    const banner = fakeDoc.createElement();
    const bannerText = fakeDoc.createElement();
    const layout = fakeDoc.createElement();
    const ws = Workspace.create({
      doc: fakeDoc,
      tabs,
      modules,
      layout,
      banner,
      bannerText,
      back,
      makeStage: () => ({ show() {}, clear() {} }),
      isBuilderOpen: () => splits.length > 0,
      openBuilder: () => {},
      closeBuilder: () => {},
      openSplit: (id) => splits.push(id),
      onContent: (info) => contents.push(info),
      onStateChange: (st) => states.push(st),
    });
    ws.handle({ type: "projection", content_type: "sketch", data: { title: "Systemarchitektur" } });
    assert.deepEqual(splits, ["diagram"]);
    assert.equal(ws.active(), "diagram");
    assert.equal(contents.length, 1);
    assert.equal(contents[0].moduleId, "diagram");
    assert.equal(contents[0].title, "Systemarchitektur");
    assert.equal(states[states.length - 1].active, "diagram");
  });
});
