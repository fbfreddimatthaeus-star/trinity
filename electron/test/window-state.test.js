"use strict";

// Fensterzustand (2026-11-09, PDF Seite 12): Größe, Position, Monitor und Maximierung kommen wieder; fehlt der
// Monitor, öffnet das Fenster sichtbar auf dem Hauptbildschirm.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ws = require(path.join(__dirname, "..", "window-state.js"));

const primary = { workArea: { x: 0, y: 0, width: 1920, height: 1040 } };
const second = { workArea: { x: 1920, y: 0, width: 2560, height: 1400 } };
const FALLBACK = { width: 1440, height: 900 };

describe("window-state.restore", () => {
  it("ohne gespeicherten Zustand: Standardgröße, zentriert auf dem Hauptbildschirm", () => {
    assert.deepEqual(ws.restore({}, [primary], primary, FALLBACK), { x: 240, y: 70, width: 1440, height: 900, maximized: false });
  });

  it("gemerkte Position auf dem zweiten Monitor bleibt, samt Maximierung", () => {
    const saved = { x: 2100, y: 120, width: 1600, height: 1000, maximized: true };
    assert.deepEqual(ws.restore(saved, [primary, second], primary, FALLBACK), { ...saved });
  });

  it("zweiter Monitor fehlt: sichtbar auf dem Hauptbildschirm, nie größer als dessen Arbeitsfläche", () => {
    const r = ws.restore({ x: 2100, y: 120, width: 2400, height: 1300 }, [primary], primary, FALLBACK);
    assert.equal(r.width, 1920);
    assert.equal(r.height, 1040);
    assert.ok(ws.visibleOn(r, [primary]));
  });

  it("kaputte Werte und Mindestgröße", () => {
    const r = ws.restore({ x: "a", width: 200, height: null }, [primary], primary, FALLBACK);
    assert.equal(r.width, ws.MIN.width);
    assert.equal(r.height, 900);
  });

  it("die Topbar muss greifbar sein: nur 50 px sichtbar reicht nicht", () => {
    assert.equal(ws.visibleOn({ x: 1870, y: 10, width: 1440, height: 900 }, [primary]), false);
    assert.equal(ws.visibleOn({ x: 1700, y: 10, width: 1440, height: 900 }, [primary]), true);
  });
});

describe("window-state.save/load", () => {
  it("speichert die normale Größe atomar und liest sie wieder", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-ws-"));
    const file = path.join(dir, "window-state.json");
    const win = { isDestroyed: () => false, isMinimized: () => false, isMaximized: () => true,
      getNormalBounds: () => ({ x: 10, y: 20, width: 1500, height: 950 }) };
    ws.save(file, win);
    assert.deepEqual(ws.load(file), { x: 10, y: 20, width: 1500, height: 950, maximized: true });
    assert.deepEqual(ws.load(path.join(dir, "fehlt.json")), {});
    fs.rmSync(dir, { recursive: true, force: true });
  });

  it("ein minimiertes Fenster überschreibt den Zustand nicht", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "trinity-ws-"));
    const file = path.join(dir, "window-state.json");
    ws.save(file, { isDestroyed: () => false, isMinimized: () => true, isMaximized: () => false, getNormalBounds: () => ({}) });
    assert.equal(fs.existsSync(file), false);
    fs.rmSync(dir, { recursive: true, force: true });
  });
});
