"use strict";

// Produktreife Schritt 2 (Zieldatei 53, PROTOTYP, 2026-11-24): Navigation nach acht Bereichen hinter ui.navigation_v2.
// Geprüft wird an der echten Leiste aus index.html (als Attrappe nachgebaut): jede Funktion hat genau einen Ort,
// Wallet ist zurückgestellt, apply() verschiebt statt zu kopieren, und die Verdrahtung im Quelltext.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const Nav = require(path.join(__dirname, "..", "renderer", "navigation-v2.js"));
const read = (rel) => fs.readFileSync(path.join(__dirname, "..", rel), "utf-8");
const html = read("renderer/index.html");

const keyOf = (b) => b.attrs["data-panel"] || `#${b.attrs.id}`;

// --- Attrappe: Elemente aus dem Markup der linken Leiste und der Topbar -------------------------------------
function el(tag, openTag = "") {
  const attrs = {};
  for (const m of openTag.matchAll(/\s([a-z-]+)(?:="([^"]*)")?/g)) attrs[m[1]] = m[2] ?? "";
  const classes = new Set((attrs.class || "").split(/\s+/).filter(Boolean));
  return {
    tag, attrs, parent: null, children: [], listeners: {}, hidden: "hidden" in attrs, disabled: "disabled" in attrs,
    textContent: "", clicks: 0,
    classList: {
      contains: (c) => classes.has(c), add: (c) => classes.add(c),
      toggle: (c, on) => { const v = on === undefined ? !classes.has(c) : on; if (v) classes.add(c); else classes.delete(c); return v; },
    },
    setAttribute(n, v) { this.attrs[n] = String(v); },
    getAttribute(n) { return this.attrs[n] ?? null; },
    appendChild(child) {
      if (child.parent) child.parent.children = child.parent.children.filter((c) => c !== child);
      child.parent = this;
      this.children.push(child);
      return child;
    },
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
    click() { this.clicks += 1; for (const fn of this.listeners.click || []) fn(); },
  };
}

function fakeDocument(markup = html) {
  const scroll = markup.slice(markup.indexOf('<div class="rail-scroll">'), markup.indexOf('<div class="rail-footer"'));
  const groups = [];
  const navs = [];
  const all = [];
  for (const m of scroll.matchAll(/<div class="rail-group meta">([^<]*)<\/div>|(<nav [^>]*>)|(<button [^>]*>)/g)) {
    if (m[1] !== undefined) { const g = el("div", ' class="rail-group meta"'); g.textContent = m[1]; groups.push(g); }
    else if (m[2]) navs.push(el("nav", m[2]));
    else { const b = el("button", m[3]); navs[navs.length - 1].appendChild(b); all.push(b); }
  }
  const topRight = markup.slice(markup.indexOf('<div class="top-bar-right">'), markup.indexOf('id="tb-clock"'));
  for (const m of topRight.matchAll(/<button [^>]*>/g)) all.push(el("button", m[0]));
  const panel = el("div", ' id="panel"');
  const byId = (id) => (id === "panel" ? panel : all.find((e) => e.attrs.id === id) || null);
  const railButtons = () => navs.flatMap((n) => n.children);
  const rail = {
    querySelectorAll(sel) {
      if (sel === ".rail-scroll > .rail-group") return groups;
      if (sel === ".rail-scroll > .rail-nav") return navs;
      if (sel === ".rail-group, .rail-btn") return groups.flatMap((g, i) => [g, ...navs[i].children]);   // Dokumentreihenfolge
      if (sel === ".rail-btn") return railButtons();
      throw new Error(`Selektor nicht nachgebaut: ${sel}`);
    },
    querySelector(sel) {
      const panelKey = sel.match(/^\.rail-btn\[data-panel="([^"]+)"\]$/);
      if (panelKey) return railButtons().find((b) => b.attrs["data-panel"] === panelKey[1]) || null;
      if (sel.startsWith("#")) return railButtons().find((b) => b.attrs.id === sel.slice(1)) || null;
      throw new Error(`Selektor nicht nachgebaut: ${sel}`);
    },
  };
  const doc = {
    getElementById: (id) => (id === "rail-left" ? rail : byId(id)),
    querySelectorAll(sel) {
      if (sel === ".nav2-only") return all.filter((e) => e.classList.contains("nav2-only"));
      throw new Error(`Selektor nicht nachgebaut: ${sel}`);
    },
  };
  return { doc, panel, groups, navs, byId, railButtons };
}

function memoryStore(initial = {}) {
  const data = { ...initial };
  return { data, getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); } };
}

describe("Bereiche (kompakte 8-Einträge-Navigation + Sub-Tabs)", () => {
  it("zwei kompakte Gruppen mit 8 Kern-Einträgen und PANEL_GROUPS", () => {
    assert.deepEqual(Nav.AREAS.map((a) => a.label), ["Trinity", "Bereiche"]);
    assert.equal(Nav.AREAS.flatMap((a) => a.items).length, 8);
    assert.equal(Nav.PANEL_GROUPS.length, 8);
    assert.deepEqual(Nav.DEFERRED, ["wallet"]);
    assert.equal(Nav.groupForPanel("privacy")?.id, "system");
    assert.equal(Nav.groupForPanel("sleep")?.id, "knowledge");
    assert.equal(Nav.groupForPanel("unknown"), null);
  });

  it("alle Sub-Panels bleiben über subPanelEntries in Strg+K erreichbar", () => {
    const opened = [];
    const entries = Nav.subPanelEntries((id) => opened.push(id));
    assert.ok(entries.length >= 20);
    const priv = entries.find((e) => e.label === "Privacy");
    assert.equal(priv.group, "System");
    priv.run();
    assert.deepEqual(opened, ["privacy"]);
  });

  it("die alte Leiste hat acht Gruppen; apply() nutzt zwei kompakte Gruppen und blendet die übrigen aus", () => {
    const { groups, navs } = fakeDocument();
    assert.equal(groups.length, 8);
    assert.equal(navs.length, 8);
    assert.ok(groups.length >= Nav.AREAS.length);
  });
});

describe("apply — Leiste umbauen", () => {
  it("reduziert auf 8 Kern-Einträge, blendet Wallet und Detail-Buttons in der Rail aus", () => {
    const { doc, panel, groups, navs, byId, railButtons } = fakeDocument();
    const before = railButtons().length;
    assert.equal(Nav.apply(doc, { storage: memoryStore() }), true);
    assert.deepEqual(groups.slice(0, Nav.AREAS.length).map((g) => g.textContent), Nav.AREAS.map((a) => a.label));
    assert.deepEqual(navs.slice(0, Nav.AREAS.length).map((n) => n.attrs["aria-label"]), Nav.AREAS.map((a) => a.label));
    for (let i = Nav.AREAS.length; i < groups.length; i++) {
      assert.equal(groups[i].hidden, true);
      assert.equal(navs[i].hidden, true);
    }
    const visible = railButtons().filter((b) => !b.hidden).map(keyOf);
    assert.deepEqual(visible, Nav.AREAS.flatMap((a) => a.items));
    assert.equal(railButtons().length, before, "verschoben, nicht kopiert");
    const wallet = railButtons().find((b) => b.attrs["data-panel"] === "wallet");
    assert.equal(wallet.hidden, true);
    for (const id of ["nav2-chat-btn", "tb-capture", "tb-right"]) {
      assert.equal(byId(id).hidden, false, id);
    }
    assert.equal(byId("cmdk-btn").textContent, "Suche · Strg+K");
    assert.equal(panel.classList.contains("nav-v2"), true);
  });

  it("ein zweiter Aufruf ändert nichts", () => {
    const { doc, navs } = fakeDocument();
    Nav.apply(doc, { storage: memoryStore() });
    const snapshot = navs.map((n) => n.children.map(keyOf).join());
    assert.equal(Nav.apply(doc, { storage: memoryStore() }), false);
    assert.deepEqual(navs.map((n) => n.children.map(keyOf).join()), snapshot);
  });

  it("passt das Markup nicht (zu wenig Gruppen), bleibt die alte Leiste", () => {
    const cut = html.replace(/<div class="rail-group meta">[^<]+<\/div>/g, "");
    const { doc, panel } = fakeDocument(cut);
    assert.equal(Nav.apply(doc, { storage: memoryStore() }), false);
    assert.equal(panel.classList.contains("nav-v2"), false);
  });

  it("Gespräch ruft onChat; Operations Center und Systemzustand sind echte Panels; Capture ist gesperrt", () => {
    const { doc, byId } = fakeDocument();
    const calls = [];
    Nav.apply(doc, { storage: memoryStore(), onChat: () => calls.push("chat") });
    byId("nav2-chat-btn").click();
    assert.deepEqual(calls, ["chat"]);
    for (const [id, panel] of [["nav2-ops-btn", "ops"], ["nav2-health-btn", "health"]]) {
      assert.equal(byId(id).disabled, false, id);
      assert.equal(byId(id).attrs["data-panel"], panel);
      assert.doesNotMatch(byId(id).attrs.title, /geplant/);
    }
    assert.equal(byId("tb-capture").disabled, true);
  });
});

describe("Kontextleiste rechts (einklappbar, Standard eingeklappt, gemerkt)", () => {
  it("startet eingeklappt, klappt auf und zu und merkt es sich", () => {
    const { doc, panel, byId } = fakeDocument();
    const store = memoryStore();
    Nav.apply(doc, { storage: store });
    assert.equal(panel.classList.contains("nav2-right-hidden"), true);
    assert.equal(byId("tb-right").attrs["aria-pressed"], "false");
    byId("tb-right").click();
    assert.equal(panel.classList.contains("nav2-right-hidden"), false);
    assert.equal(byId("tb-right").attrs["aria-pressed"], "true");
    assert.equal(store.data["trinity.nav2.right"], "1");
    byId("tb-right").click();
    assert.equal(panel.classList.contains("nav2-right-hidden"), true);
    assert.equal(store.data["trinity.nav2.right"], "0");
  });

  it("gespeichert offen bleibt offen; ein kaputter Speicher stört nicht", () => {
    const open = fakeDocument();
    Nav.apply(open.doc, { storage: memoryStore({ "trinity.nav2.right": "1" }) });
    assert.equal(open.panel.classList.contains("nav2-right-hidden"), false);
    const broken = fakeDocument();
    const store = { getItem() { throw new Error("gesperrt"); }, setItem() { throw new Error("gesperrt"); } };
    assert.equal(Nav.apply(broken.doc, { storage: store }), true);
    broken.byId("tb-right").click();
    assert.equal(broken.panel.classList.contains("nav2-right-hidden"), false);
  });
});

describe("Verdrahtung", () => {
  const app = read("renderer/app.js");

  it("index.html lädt das Modul vor app.js; neue Einträge sind ohne Schalter versteckt", () => {
    assert.ok(html.indexOf('<script src="navigation-v2.js"></script>') > 0);
    assert.ok(html.indexOf('<script src="navigation-v2.js"></script>') < html.indexOf('<script src="app.js"></script>'));
    const fresh = [...html.matchAll(/<button [^>]*nav2-only[^>]*>/g)].map((m) => m[0]);
    assert.equal(fresh.length, 6);
    for (const tag of fresh) assert.match(tag, /\shidden[\s>]/, tag);
    const railNew = [...html.matchAll(/<button class="rail-btn nav2-only[^>]*>[\s\S]*?<\/button>/g)].map((m) => m[0]);
    assert.equal(railNew.length, 4);
    for (const b of railNew) {
      assert.match(b, /title="[^"]+"/, b.slice(0, 80));
      assert.match(b, /class="rail-label">[^<]+</, b.slice(0, 80));
      assert.match(b, /<svg viewBox="0 0 256 256" width="16" height="16" fill="currentColor" aria-hidden="true">/, b.slice(0, 80));
    }
  });

  it("hidden wirkt auf Leisten- und Topbar-Knöpfe trotz all:unset", () => {
    assert.match(html, /\.rail-btn\[hidden\]\{display:none;\}/);
    assert.match(html, /\.tb-cmdk\[hidden\]\{display:none;\}/);
    assert.match(html, /#panel\.nav2-right-hidden \.rail-right\{display:none !important;\}/);
    assert.match(html, /#panel\.side-l-compact \.rail-tag\{display:none;\}/);
  });

  it("die Topbar-Knöpfe stehen direkt in .top-bar-right (dort gilt no-drag, Befund 09d1e84)", () => {
    const right = html.slice(html.indexOf('<div class="top-bar-right">'), html.indexOf('id="tb-clock"'));
    for (const id of ["tb-capture", "tb-right"]) {
      assert.match(right, new RegExp(`\\n {8}<button class="tb-cmdk nav2-only" id="${id}"`), id);
    }
    assert.match(html, /\.top-bar-left > \*, ?\.top-bar-right > \*\{-webkit-app-region:no-drag;\}/);
  });

  it("app.js schaltet nur mit dem Flag um und lädt beim Speichern neu; Topbar zählt die Inbox mit", () => {
    assert.match(app, /getUiFlags\?\.\(\)\.then\(\(flags\) => \{\s*if \(flags\?\.navigation_v2\) window\.TrinityNavV2\?\.apply\(document, \{ onChat: focusInput, onInbox: showInbox \}\)/);
    assert.match(app, /data\.type === "settings_saved" && data\.ok && data\.key === "ui\.navigation_v2"\) location\.reload\(\)/);
    assert.match(app, /countEl: \[document\.getElementById\("rr-count-inbox"\), document\.getElementById\("tb-count-inbox"\)\]/);
    assert.match(app, /label: "Eingabe fokussieren", keywords: "chat schreiben nachricht", run: focusInput/);
  });

  it("preload und main liefern den Schalter aus settings.json (Standard an, nur false schaltet ab)", () => {
    assert.match(read("preload.js"), /getUiFlags: \(\) => ipcRenderer\.invoke\("get-ui-flags"\)/);
    assert.match(read("main.js"), /ipcMain\.handle\("get-ui-flags", \(event\) => \(isFromMainWindow\(event\)\s*\? \{ navigation_v2: \(loadSettings\(\)\.ui \|\| \{\}\)\.navigation_v2 !== false \} : null\)\)/);
    const example = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "config", "settings.example.json"), "utf-8"));
    assert.equal(example.ui.navigation_v2, true);
    assert.match(read("renderer/panels.js"), /"ui\.navigation_v2": \["Navigation nach Bereichen", "[^"]*Aus: die bisherige Leiste/);
  });
});

describe("Tastatur und Befehlspalette folgen den Bereichen (Produktreife Schritt 4)", () => {
  const Keyboard = require(path.join(__dirname, "..", "renderer", "keyboard-nav.js"));
  const Palette = require(path.join(__dirname, "..", "renderer", "command-palette.js"));
  const reachable = Nav.AREAS.flatMap((a) => a.items);

  it("Pfeiltasten laufen die 8 Kern-Bereiche der Reihe nach ab, ohne Wallet und ausgeblendete Sub-Panels", () => {
    const { doc, railButtons } = fakeDocument();
    Nav.apply(doc, { storage: memoryStore() });
    const order = railButtons().filter(Keyboard.usable).map(keyOf);
    assert.deepEqual(order, reachable);
    assert.equal(Keyboard.step(order.length, order.length - 1, "ArrowDown"), 0, "vom letzten Bereich zurück zum ersten");
  });

  it("die Palette führt die sichtbaren Kern-Einträge und alle Sub-Panels ohne Wallet", () => {
    const { doc } = fakeDocument();
    Nav.apply(doc, { storage: memoryStore() });
    const entries = [...Palette.railEntries(doc.getElementById("rail-left")), ...Nav.subPanelEntries(() => {})];
    assert.ok(entries.some((e) => e.label === "Privacy" && e.group === "System"));
    assert.ok(entries.some((e) => e.label === "Schlaf" && e.group === "Wissen"));
    assert.ok(!entries.some((e) => /wallet/i.test(e.label)));
  });

  it("der Bereich des offenen Panels ist hervorgehoben (53.2), über aria-pressed von Panels und Werkbank", () => {
    assert.match(html, /#panel\.nav-v2 \.rail-group:has\(\+ \.rail-nav \.rail-btn\[aria-pressed="true"\]\)\{color:var\(--text\);\}/);
    assert.match(read("renderer/panels.js"), /btn\.setAttribute\("aria-pressed", active \? "true" : "false"\)/);
    assert.match(read("renderer/app.js"), /workspaceBtn\?\.setAttribute\("aria-pressed", String\(isOpen\)\)/);
  });
});

describe("Ansichten Stage, Split, Workspace, Fokus, Kompakt", () => {
  function viewDoc({ compact = false, rightHidden = true, builder = false } = {}) {
    const store = memoryStore(compact ? { "trinity.hud.compact": "1" } : {});
    const panel = el("div", ' id="panel"');
    if (rightHidden) panel.classList.add("nav2-right-hidden");
    if (builder) panel.classList.add("builder-active");
    const input = el("textarea", ' id="text-input"');
    input.value = "halb geschrieben";
    const buttons = {
      "rail-compact-btn": () => store.setItem("trinity.hud.compact", store.getItem("trinity.hud.compact") === "1" ? "0" : "1"),
      "tb-right": () => panel.classList.toggle("nav2-right-hidden"),
      "builder-link": () => { panel.classList.add("builder-active"); panel.classList.toggle("ws-split", false); },
      "mode-split-btn": () => { panel.classList.add("builder-active"); panel.classList.add("ws-split"); },
      "mode-core-btn": () => { panel.classList.toggle("builder-active", false); panel.classList.toggle("ws-split", false); },
    };
    const byId = { panel, "text-input": input };
    for (const [id, fn] of Object.entries(buttons)) { byId[id] = el("button", ` id="${id}"`); byId[id].addEventListener("click", fn); }
    const modes = [];
    let focused = 0;
    const doc = { getElementById: (id) => byId[id] || null };
    const set = (name) => Nav.setView(doc, name, { storage: store, focusInput: () => { focused += 1; }, setWorkspaceMode: (m) => modes.push(m) });
    return { set, store, panel, input, modes, focused: () => focused };
  }

  it("fünf Ansichten in fester Reihenfolge", () => {
    assert.deepEqual(Nav.VIEWS, ["Stage", "Split", "Workspace", "Fokus", "Kompakt"]);
  });

  it("jede Ansicht setzt den Modus und die Schalter, die Eingabe bleibt stehen", () => {
    const d = viewDoc();
    d.set("Split");
    assert.deepEqual(d.modes, ["split"]);
    d.set("Workspace");
    assert.deepEqual(d.modes, ["split", "workspace"]);
    d.set("Fokus");
    assert.equal(d.store.getItem("trinity.hud.compact"), "1");
    assert.equal(d.focused(), 1);
    d.set("Stage");
    assert.equal(d.store.getItem("trinity.hud.compact"), "0");
    assert.equal(d.input.value, "halb geschrieben");
  });

  it("die Befehlspalette bietet „Ansicht: …“ für jede Ansicht", () => {
    assert.match(read("renderer/app.js"), /\.\.\.\(window\.TrinityNavV2\?\.VIEWS \|\| \[\]\)\.map\(\(view\) => \(\{/);
    assert.match(read("renderer/app.js"), /label: `Ansicht: \$\{view\}`, keywords: `ansicht layout \$\{window\.TrinityNavV2\.VIEW_KEYWORDS\[view\]\}`/);
  });

  it("„Ansicht: X“ in der Palette trifft genau die Ansicht X", () => {
    const Palette = require(path.join(__dirname, "..", "renderer", "command-palette.js"));
    const entries = Nav.VIEWS.map((view) => ({ group: "Aktionen", label: `Ansicht: ${view}`, keywords: `ansicht layout ${Nav.VIEW_KEYWORDS[view]}` }));
    for (const view of Nav.VIEWS) {
      assert.deepEqual(Palette.filter(entries, `Ansicht: ${view}`).map((e) => e.label), [`Ansicht: ${view}`]);
    }
    assert.deepEqual(Palette.filter(entries, "split").map((e) => e.label), ["Ansicht: Split"]);
  });
});
