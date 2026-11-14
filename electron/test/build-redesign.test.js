"use strict";

// Build-Redesign 2026-09-23 (Nutzer-Auftrag: Build-Modus optisch auf
// infos/dashboard-design/Build.dc.html, OHNE Funktionsverlust von
// builder-view.js). Statische Analyse — das echte Verhalten ist per
// Playwright/CDP gegen das laufende Electron geprüft (STATUS.md 2026-09-23).

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const html = fs.readFileSync(path.join(ROOT, "renderer", "index.html"), "utf-8");
const view = fs.readFileSync(path.join(ROOT, "renderer", "builder-view.js"), "utf-8");
const app = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");
const backend = fs.readFileSync(path.join(ROOT, "..", "backend", "main.py"), "utf-8");

const between = (src, start, end) => src.slice(src.indexOf(start), src.indexOf(end, src.indexOf(start)));

describe("index.html — Build-Layout nach der Vorlage", () => {
  it("keine eigene Builder-Titelleiste und kein ✕ mehr (die Top-Bar mit Core/Build reicht)", () => {
    assert.ok(!/id="builder-topbar"/.test(html));
    assert.ok(!/id="builder-close-btn"/.test(html));
    assert.ok(!/TrinityOS Builder<\/div>/.test(html));
  });

  it("linke Sidebar + Seiten-Panel liegen außerhalb der wechselnden Ansichten (bleiben in Build sichtbar)", () => {
    const rail = html.indexOf('<aside class="rail" id="rail-left">');
    const sidePanel = html.indexOf('<section id="side-panel"');
    const modeStack = html.indexOf('<div class="mode-stack">');
    const chatView = html.indexOf('<div id="chat-view">');
    const builderView = html.indexOf('<div id="builder-view"');
    assert.ok(rail > 0 && rail < sidePanel && sidePanel < modeStack && modeStack < chatView && chatView < builderView);
    assert.match(html, /\.content-area\{[^}]*display:flex/);
  });

  it("#builder-network sitzt in der Canvas mit Punktraster und Lineal (Titanium Copper, 2026-11-09)", () => {
    const canvas = between(html, '<div class="build-canvas" id="builder-canvas">', "</main>");
    assert.match(canvas, /id="builder-ruler"/);
    assert.match(canvas, /id="builder-network"/);
    const css = html.match(/\.build-canvas\{[\s\S]*?\}\r?\n/)[0];
    assert.match(css, /border-radius:var\(--r-float\)/);
    assert.match(css, /background-image:radial-gradient\(circle/);            // Punktraster statt Linien
    assert.match(css, /background-size:calc\(24px \* var\(--bp-zoom\)\)/);    // wandert mit dem Zoom
  });

  it("schwebende Toolbar mit Undo/Redo, Zoom −/100%/+, Verschieben, Speichern + Speicherstand", () => {
    const toolbar = between(html, 'id="builder-toolbar"', "</main>");
    for (const id of ["tb-undo", "tb-redo", "tb-zoom-out", "tb-zoom-reset", "tb-zoom-in", "tb-pan", "tb-save", "tb-saved"]) {
      assert.match(toolbar, new RegExp(`id="${id}"`), id);
    }
    assert.match(toolbar, />100%</);
    assert.match(toolbar, /Noch nicht gespeichert/);
  });

  it("rechts der Inspector, links die Bibliothek", () => {
    assert.match(html, /<aside id="builder-inspector"[^>]*>\s*<span class="panel-title">Inspector<\/span>/);
    assert.match(html, /<aside id="builder-sidebar" aria-label="Bibliothek">/);
    assert.match(html, /\.insp-note\{[^}]*border-left:2px solid var\(--accent\)/);
    assert.match(html, /\.lib-item\.selected\{[^}]*dashed var\(--accent\)/);
  });
});

describe("builder-view.js — Funktion bleibt, Toolbar ist gekoppelt", () => {
  it("Blueprint statt 3D: Blöcke + SVG-Verbindungen in einer verschieb-/zoombaren Welt über dem Raster", () => {
    assert.match(html, /<div class="bp-world" id="builder-world">\s*<svg class="bp-links" id="builder-links"/);
    assert.match(view, /world\.style\.transform = `translate\(\$\{view\.x\}px, \$\{view\.y\}px\) scale\(\$\{view\.zoom\}\)`/);
    assert.match(view, /canvas\.style\.setProperty\("--bp-zoom"/); // Raster wandert mit
    assert.match(html, /\.bp-link\.active\{[^}]*stroke-dasharray:3 5[^}]*animation:bp-flow/);
  });

  it("ausgewählter Block bekommt den gestrichelten Akzent-Rahmen mit vier Anfassern (wie die Vorlage)", () => {
    assert.match(html, /\.lo-block\.selected\{border:1px dashed var\(--accent\)/);
    assert.match(view, /for \(const corner of \["h-tl", "h-tr", "h-bl", "h-br"\]\)/);
  });

  it("Toggles und Positions-Speicherung laufen weiter über dieselben WS-Nachrichten", () => {
    assert.match(view, /sendFn\?\.\(\{ type: "toggle_node", node_id: node\.id \}\)/);
    assert.match(view, /sendFn\?\.\(\{ type: "save_node_position", positions: payload \}\)/);
    assert.match(view, /const blueprintPos = \(pos\) => \(\{ x: pos\.x, y: pos\.y, plane: PLANE \}\)/);
  });

  it("Zoom, Einpassen, Verschieben und Speichern sind an die Blueprint-Ansicht gekoppelt", () => {
    assert.match(view, /\$\("tb-zoom-in"\)\?\.addEventListener\("click", \(\) => zoomBy\(ZOOM_STEP\)\)/);
    assert.match(view, /\$\("tb-zoom-reset"\)\?\.addEventListener\("click", fitView\)/);
    assert.match(view, /\$\("tb-save"\)\?\.addEventListener\("click", saveLayout\)/);
    assert.match(view, /\$\("tb-undo"\)\?\.addEventListener\("click", undo\)/);
    assert.match(view, /\$\("tb-pan"\)\?\.addEventListener\("click", \(\) => setPanMode\(!panMode\)\)/);
    assert.match(view, /net\.addEventListener\("wheel"/);
  });

  it("alte 3D-Koordinaten werden nicht als Blueprint-Positionen missverstanden", () => {
    assert.match(view, /const saved = node\.plane === PLANE && Number\.isFinite\(node\.x\)/);
  });

  it("'Gespeichert vor X Min' kommt aus der Backend-Bestätigung bzw. saved_at", () => {
    assert.match(app, /data\.type === "builder_saved"/);
    assert.match(app, /TrinityBuilder\?\.handleSaved\(data\)/);
    assert.match(view, /data\.saved_at/);
    assert.match(backend, /"type": "builder_saved"/);
  });

  it("app.js ruft das entfernte ✕ nicht mehr an", () => {
    assert.ok(!/onCloseButtonClick/.test(app));
    assert.ok(!/onCloseButtonClick/.test(view));
  });
});
