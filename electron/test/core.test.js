"use strict";

// Linien-Core (2026-11-09, PDF Seiten 6 und 10): adaptive Framerate, Geometrie, Zustände — ohne Browser, mit einer
// Canvas-Attrappe, die jeden Zeichenaufruf zählt.

const { describe, it, mock } = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");

const Core = require(path.join(__dirname, "..", "renderer", "core.js"));

describe("frameBudget — Tabelle „Adaptive Framerate“", () => {
  const base = { state: "idle", event: null, hidden: false, focused: true, idleForMs: 0, reducedMotion: false };
  const b = (over) => Core.frameBudget({ ...base, ...over });

  it("aktiver Zustand, Fenster vorne: 30 fps, DPR max. 1,5", () => assert.deepEqual(b({ state: "thinking" }), { fps: 30, dpr: 1.5 }));
  it("Ruhe, sichtbar: 15 fps, DPR max. 1,25", () => assert.deepEqual(b({}), { fps: 15, dpr: 1.25 }));
  it("Ereignis (Memory, Dienst): 24 fps", () => assert.equal(b({ event: "memory" }).fps, 24));
  it("Ruhe > 5 min oder ohne Fokus: 8 fps, DPR 1", () => {
    assert.deepEqual(b({ idleForMs: 6 * 60 * 1000 }), { fps: 8, dpr: 1 });
    assert.deepEqual(b({ focused: false }), { fps: 8, dpr: 1 });
  });
  it("verdeckt oder minimiert: 0 fps, Loop pausiert", () => assert.equal(b({ hidden: true, state: "speaking" }).fps, 0));
  it("reduzierte Bewegung: kein Loop (Einzelbild bei Zustandswechsel)", () => assert.equal(b({ reducedMotion: true, state: "listening" }).fps, 0));
});

describe("Geometrie", () => {
  it("einmal berechnet: Strang, Echo, Innenring, Knoten, Verbindungen, Sterne", () => {
    const g = Core.buildGeometry();
    assert.equal(g.strand.length, 221);
    assert.ok(g.inner.length > 100 && g.echo.length > 100);
    assert.equal(g.nodes.filter((n) => n.copper).length, 2);
    assert.ok(g.threads.length >= 10 && g.stars.length >= 50);
    for (const [x, y, z] of g.strand) assert.ok(Math.abs(x) <= 1.2 && Math.abs(y) <= 1.2 && Math.abs(z) <= 1.2);
  });

  it("Projektion: Zentrum bleibt Zentrum, vorne ist größer als hinten", () => {
    assert.deepEqual(Core.project([0, 0, 0], 0, 100, 50, 50).slice(0, 2), [50, 50]);
    const front = Core.project([1, 0, 0.9], 0, 100, 0, 0)[0];
    const back = Core.project([1, 0, -0.9], 0, 100, 0, 0)[0];
    assert.ok(front > back);
  });
});

function fakeCanvas() {
  const calls = { stroke: 0, fill: 0, clear: 0 };
  const ctx = new Proxy({}, {
    get(target, prop) {
      if (prop === "stroke") return () => { calls.stroke += 1; };
      if (prop === "fill") return () => { calls.fill += 1; };
      if (prop === "clearRect") return () => { calls.clear += 1; };
      if (prop in target) return target[prop];
      return () => {};
    },
    set(target, prop, value) { target[prop] = value; return true; },
  });
  return { calls, canvas: { width: 0, height: 0, getContext: () => ctx, getBoundingClientRect: () => ({ width: 400, height: 300 }) } };
}

function env({ reduced = false, hidden = false } = {}) {
  const listeners = {};
  const on = (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); };
  return {
    window: { devicePixelRatio: 2, matchMedia: () => ({ matches: reduced }), addEventListener: on, requestAnimationFrame: (fn) => fn() },
    document: { hidden, hasFocus: () => true, addEventListener: on },
    listeners,
  };
}

describe("create — zeichnet und folgt den Zuständen", () => {
  it("zeichnet sofort ein Bild in begrenzter Auflösung (DPR 2 → 1,25 in Ruhe)", () => {
    const { canvas, calls } = fakeCanvas();
    const e = env();
    const core = Core.create(canvas, { ...e, style: "lines" });
    assert.ok(calls.clear >= 1 && calls.stroke > 100, "Linien gezeichnet");
    assert.equal(canvas.width, 500);           // 400 CSS-Pixel × 1,25
    core.stop();
  });

  it("reduzierte Bewegung: kein Loop, aber ein neues Standbild bei jedem Zustandswechsel", () => {
    const { canvas, calls } = fakeCanvas();
    const core = Core.create(canvas, env({ reduced: true }));
    const before = calls.clear;
    core.setState("listening");
    assert.equal(calls.clear, before + 1);
    core.setState("listening");                // gleicher Zustand: kein neues Bild
    assert.equal(calls.clear, before + 1);
    core.stop();
  });

  it("verdecktes Fenster: nichts wird geplant; Vorschlag und Impuls sind erlaubt, Unbekanntes wird ignoriert", () => {
    const { canvas } = fakeCanvas();
    const core = Core.create(canvas, env({ hidden: true }));
    core.setProposal(true);
    core.pulse("service", 10);
    core.pulse("unbekannt");
    core.setLevel(5);
    core.setState("quatsch");                  // fällt auf idle zurück
    core.stop();
  });
});

describe("setPaused — im Builder zeichnet der große Core nicht", () => {
  it("pausiert: kein Bild bei Zustandswechsel; fortgesetzt: wieder Bilder", () => {
    const { canvas, calls } = fakeCanvas();
    const core = Core.create(canvas, env());
    try {
      core.setPaused(true);
      const before = calls.clear;
      core.setState("thinking");
      assert.equal(calls.clear, before);
      core.setPaused(false);
      assert.ok(calls.clear > before);
    } finally {
      core.stop();   // sonst hielte die Bildschleife den Testlauf offen
    }
  });
});

describe("Stil (Anhang E.1, appearance.core_style) — Partikel-Netz als Standard, Linien oder aus", () => {
  it("Netz aus denselben Ringen: 115 Punkte, 258 Verbindungen, kein Punkt ohne Nachbarn", () => {
    const g = Core.buildGeometry();
    assert.equal(g.particles.length, 115);
    assert.equal(g.links.length, 258);
    const degree = new Array(g.particles.length).fill(0);
    for (const [i, j] of g.links) {
      assert.ok(i < j && j < g.particles.length);
      degree[i] += 1; degree[j] += 1;
    }
    assert.ok(degree.every((d) => d >= 1 && d <= 7), "jeder Punkt hat 1 bis 7 Nachbarn");
    assert.deepEqual(Core.STYLES, ["particles", "lines", "off"]);
  });

  it("Standard ist das Partikel-Netz, Unbekanntes fällt darauf zurück", () => {
    const { canvas, calls } = fakeCanvas();
    const core = Core.create(canvas, { ...env(), style: "wirbel" });
    try {
      assert.equal(core.style(), "particles");
      assert.ok(calls.fill >= 115 && calls.stroke >= 258, "Punkte und Netz gezeichnet");
      core.setStyle("lines");
      assert.equal(core.style(), "lines");
      core.setStyle(undefined);
      assert.equal(core.style(), "particles");
    } finally {
      core.stop();
    }
  });

  it("aus: nur die Fläche leeren, nichts zeichnen und kein Bild planen; danach wieder im Takt", () => {
    mock.timers.enable({ apis: ["setTimeout"] });
    const { canvas, calls } = fakeCanvas();
    const core = Core.create(canvas, { ...env(), style: "off" });
    try {
      assert.equal(core.style(), "off");
      assert.ok(calls.clear >= 1);
      assert.equal(calls.stroke + calls.fill, 0);
      core.setState("thinking");                 // Zustände wirken weiter, es bleibt aber leer
      mock.timers.tick(1000);
      assert.equal(calls.stroke + calls.fill, 0);
      const clears = calls.clear;
      mock.timers.tick(5000);
      assert.equal(calls.clear, clears, "kein Bild mehr geplant");
      core.setStyle("particles");
      assert.ok(calls.fill > 0, "sofort wieder sichtbar");
      const fills = calls.fill;
      mock.timers.tick(200);
      assert.ok(calls.fill > fills, "und wieder im Takt");
    } finally {
      core.stop();
      mock.timers.reset();
    }
  });

  it("reduzierte Bewegung gilt in beiden Stilen: ein Standbild je Zustandswechsel", () => {
    for (const style of ["particles", "lines"]) {
      const { canvas, calls } = fakeCanvas();
      const core = Core.create(canvas, { ...env({ reduced: true }), style });
      const before = calls.clear;
      core.setState("speaking");
      assert.equal(calls.clear, before + 1, style);
      core.stop();
    }
  });
});

describe("Stil — Einstellung und Verdrahtung", () => {
  const fs = require("node:fs");
  const A = require(path.join(__dirname, "..", "renderer", "appearance.js"));
  const src = (name) => fs.readFileSync(path.join(__dirname, "..", "renderer", name), "utf-8");

  it("appearance.js: core_style ist particles, lines oder off, sonst Standard", () => {
    assert.equal(A.DEFAULTS.core_style, "particles");
    for (const s of ["particles", "lines", "off"]) assert.equal(A.sanitize({ core_style: s }).core_style, s);
    assert.equal(A.sanitize({ core_style: "<b>" }).core_style, "particles");
  });

  it("HUD: großer und kleiner Core folgen dem Aussehen, lesbare Namen im Settings-Panel", () => {
    const app = src("app.js");
    assert.match(app, /const coreStyle = window\.TrinityAppearance\?\.sanitize\(value\)\.core_style;/);
    assert.match(app, /core\?\.setStyle\(coreStyle\);/);
    assert.match(app, /builderCore\?\.setStyle\(coreStyle\);/);
    const panels = src("panels.js");
    assert.match(panels, /particles: "Partikel \(Standard\)", lines: "Linien", off: "Aus"/);
    assert.match(panels, /"appearance\.core_style": \["Core", /);
  });
});
