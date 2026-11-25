"use strict";

// 2026-11-25 (Zieldatei 60.4, Stufe Personal 1.0): Abschnitt „Lokale Laufzeit“ im Models-Panel — Runtime, Ressourcen,
// installierte Modelle mit Einschätzung, geladene Modelle; Deep Local nur als „nicht verfügbar“ (60.5).

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = (...p) => fs.readFileSync(path.join(__dirname, "..", ...p), "utf8");
const panel = read("renderer", "panel-models.js");
const main = read("..", "backend", "main.py");

// Kleines Ersatz-DOM wie in graph.test.js: genug für h()/clear()/section()/badge() aus panels.js.
function el(tag) {
  return {
    tag, children: [], className: "", textContent: "", attrs: {}, listeners: {}, style: {},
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
  for (const c of [].concat(children || [])) {
    if (c === null || c === undefined || c === false) continue;
    e.appendChild(typeof c === "string" ? Object.assign(el("#text"), { textContent: c }) : c);
  }
  return e;
}
const texts = (e) => [e.textContent, ...e.children.flatMap(texts)].filter(Boolean);
const badges = (e) => [...(e.tag === "span" && e.className.startsWith("sp-badge") ? [[e.textContent, e.className.slice(9).trim()]] : []), ...e.children.flatMap(badges)];

function load() {
  let spec = null;
  const sections = {};
  const window = {
    TrinityPanels: {
      h, clear: (e) => { e.children = []; },
      badge: (text, kind) => h("span", { class: `sp-badge ${kind || ""}`, text }),
      section: (title, children) => {
        const s = h("div", { class: "sp-section" }, [h("div", { class: "sp-h", text: title }), ...[].concat(children || [])]);
        sections[title] = s;
        return s;
      },
      status: () => {}, formatDate: () => "", switchInput: () => h("input", {}),
      register: (id, s) => { if (id === "models") spec = s; },
    },
    confirm: () => false,
  };
  vm.runInNewContext(panel, { window });
  const sent = [];
  const ctx = { body: el("div"), send: (m) => sent.push(JSON.parse(JSON.stringify(m))), isOpen: () => true };
  spec.open(ctx);
  return { spec, ctx, sent, runtime: () => sections["Lokale Laufzeit"] };
}

const INFO = {
  type: "runtime_info", enabled: true, adapter: "ollama", label: "Ollama", reachable: true, version: "0.12.3",
  resources: { gpus: [{ name: "Testkarte", vram_gb: 16 }, { name: "Zweitkarte", vram_gb: null }], vram_gb: 16, ram_gb: 16, disk_free_gb: 120.5, vram_used_gb: 4.2, ram_used_gb: 9.1 },
  models: [
    { name: "klein:7b", size_gb: 4.4, parameters: "7.6B", quantization: "Q4_K_M", fit: "gpu", fit_text: "passt in den Grafikspeicher" },
    { name: "mittel:24b", size_gb: 17.5, parameters: "24B", quantization: "Q4_K_M", fit: "split", fit_text: "passt nur teilweise in den Grafikspeicher, der Rest läuft auf dem Prozessor: deutlich langsamer" },
    { name: "riesig:70b", size_gb: 40, parameters: "70B", quantization: "Q4_K_M", fit: "too_big", fit_text: "zu groß für Grafik- und Arbeitsspeicher dieses PCs" },
  ],
  loaded: [{ name: "klein:7b", size_gb: 5.1, vram_gb: 5.1, gpu_share: 1 }],
  deep_local: { available: false, text: "Deep Local … ist für Personal 2.x geplant und in dieser Version nicht verfügbar." },
};

describe("Models-Panel: Lokale Laufzeit (Zieldatei 60.4, Stufe 1.0)", () => {
  it("runtime_get hat einen Handler im Backend und wird beim Öffnen angefragt", () => {
    assert.match(main, /"runtime_get": "_ws_runtime_get"/);
    assert.match(main, /async def _ws_runtime_get\(/);
    const { sent } = load();
    assert.ok(sent.some((m) => m.type === "runtime_get"));
  });

  it("zeigt Runtime, Ressourcen, Einschätzung je Modell, geladene Modelle und Deep Local als nicht verfügbar", () => {
    const { spec, ctx, runtime } = load();
    assert.ok(texts(runtime()).includes("Lade Laufzeit …"));
    spec.onMessage(INFO, ctx);
    const t = texts(runtime()).join("\n");
    assert.match(t, /Runtime: Ollama 0\.12\.3/);
    assert.match(t, /Grafikkarte: Testkarte \(16 GB\), Zweitkarte\n/);   // hardware.detect liefert {name, vram_gb}
    assert.match(t, /Grafikspeicher 4,2 GB von 16 GB belegt · Arbeitsspeicher 9,1 GB von 16 GB · frei auf der Festplatte 120,5 GB/);
    assert.match(t, /mittel:24b/);
    assert.match(t, /17,5 GB · 24B · Q4_K_M: passt nur teilweise/);
    assert.ok(!/passt in den Grafikspeicher/.test(t), "bei gpu nur die Eckdaten, kein Zusatztext");
    assert.match(t, /Geladen: klein:7b \(100 % im Grafikspeicher\)/);
    assert.match(t, /in dieser Version nicht verfügbar/);
    assert.deepEqual(badges(runtime()), [["erreichbar", "on"], ["Grafikkarte", "on"], ["teilweise Prozessor", "warn"], ["zu groß", "err"]]);
  });

  it("Runtime nicht erreichbar oder abgeschaltet: klare Meldung, kein Absturz", () => {
    const { spec, ctx, runtime } = load();
    spec.onMessage({ ...INFO, reachable: false, version: null, models: [], loaded: [],
      resources: { gpus: [], vram_gb: null, ram_gb: 16, disk_free_gb: null, vram_used_gb: null, ram_used_gb: null } }, ctx);
    const t = texts(runtime()).join("\n");
    assert.match(t, /Ollama läuft nicht, keine Modelle lesbar/);
    assert.match(t, /Grafikkarte: keine erkannt/);
    assert.match(t, /Grafikspeicher \? von \? belegt/);
    assert.match(t, /Gerade ist kein Modell geladen/);
    assert.deepEqual(badges(runtime()), [["nicht erreichbar", "err"]]);
    spec.onMessage({ type: "runtime_info", enabled: false }, ctx);
    assert.deepEqual(texts(runtime()).slice(1), ["Ausgeschaltet (local_runtime.enabled)."]);
  });

  it("nach einem Modell-Download wird die Laufzeit neu angefragt; nach dem Schließen kein Zeichnen ins Leere", () => {
    const src = panel;
    assert.match(src, /ctx\.send\(\{ type: "providers_get" \}\);[^\n]*\n\s+ctx\.send\(\{ type: "runtime_get" \}\);/);
    const { spec, ctx } = load();
    spec.close();
    spec.onMessage(INFO, ctx);   // darf nicht werfen
  });
});
