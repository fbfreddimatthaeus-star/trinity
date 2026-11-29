"use strict";

// Design-Tokens, Komponenten und Icons (Zieldatei 55.3–55.8, Produktreife Schritt 3, 2026-11-24):
// eine tokens.css für alle Fenster, semantische Namen über den Theme-Werten, Raster und Radius-Skala,
// „Bewegung reduzieren“ überall, Phosphor statt Emoji.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const RENDERER = path.join(__dirname, "..", "renderer");
const read = (name) => fs.readFileSync(path.join(RENDERER, name), "utf-8");
const tokens = read("tokens.css");
const Icons = require(path.join(RENDERER, "icons.js"));
const Appearance = require(path.join(RENDERER, "appearance.js"));

describe("tokens.css", () => {
  it("semantische Namen aus 55.3 lesen die Theme-Werte, auf :root und #panel", () => {
    const block = tokens.match(/:root, #panel\{([^}]*)\}/);
    assert.ok(block, "Block für :root, #panel fehlt");
    const expected = {
      "--color-app-bg": "--bg", "--color-workspace": "--surface", "--color-raised": "--surface-2", "--color-overlay": "--elevated",
      "--color-text-primary": "--text", "--color-text-secondary": "--text-muted", "--color-text-disabled": "--text-faint",
      "--color-border": "--border", "--color-divider": "--line", "--color-accent": "--accent", "--color-focus": "--accent",
      "--color-success": "--success", "--color-warning": "--warning", "--color-error": "--danger", "--color-info": "--accent-hi",
    };
    for (const [name, base] of Object.entries(expected)) {
      assert.match(block[1], new RegExp(`${name}:var\\(${base}\\);`), name);
    }
  });

  it("Raster 4/8/12/16/24/32/40 und Radius-Skala 4/8/14 (55.5)", () => {
    const spaces = [...tokens.matchAll(/--space-\d+:(\d+)px;/g)].map((m) => Number(m[1]));
    assert.deepEqual(spaces, [4, 8, 12, 16, 24, 32, 40]);
    assert.match(tokens, /--radius-sm:4px; --radius-md:8px; --radius-lg:14px;/);
    // dieselbe Skala wie die HUD-Radien
    assert.match(read("index.html"), /--r-chip:4px; --r-card:8px; --r-float:14px;/);
  });

  it("Statusfarben sind auf jeder Fläche jedes Presets mindestens 4,5:1 lesbar", () => {
    const lum = (hex) => {
      const n = parseInt(hex.slice(1), 16);
      const lin = [16, 8, 0].map((s) => { const c = ((n >> s) & 255) / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
      return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
    };
    const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
    for (const name of ["success", "warning", "danger"]) {
      const color = tokens.match(new RegExp(`--${name}:(#[0-9A-F]{6});`))[1];
      for (const [preset, p] of Object.entries({ ...Appearance.PRESETS, fallback: Appearance.FALLBACK })) {
        for (const bg of [p.bg, p.surface, p.surface2, p.elevated]) {
          assert.ok(ratio(color, bg) >= 4.5, `${name} auf ${preset} ${bg}: ${ratio(color, bg).toFixed(2)}`);
        }
      }
    }
  });

  it("„Bewegung reduzieren“ stoppt jede CSS-Animation und jeden Übergang (55.8)", () => {
    assert.match(tokens, /@media \(prefers-reduced-motion: reduce\)\{\s*\*, \*::before, \*::after\{[^}]*animation-duration:\.01ms !important;[^}]*transition-duration:\.01ms !important;/);
  });

  it("alle drei Fenster laden tokens.css nach den Schriften und vor ihrem eigenen Stil", () => {
    for (const page of ["index.html", "setup.html", "shell.html"]) {
      const html = read(page);
      const link = html.indexOf('<link rel="stylesheet" href="tokens.css" />');
      assert.ok(link > html.indexOf('href="fonts/fonts.css"'), page);
      assert.ok(link < html.indexOf("<style>"), page);
    }
  });

  it("Komponenten-Varianten im HUD: Buttons primary/ghost/danger, Badges mit Statusfarben", () => {
    const html = read("index.html");
    for (const rule of [/\.sp-btn\.primary\{/, /\.sp-btn\.ghost\{/, /\.sp-btn\.danger:hover/, /\.sp-badge\.ok\{[^}]*var\(--color-success\)/,
      /\.sp-badge\.warn\{[^}]*var\(--color-warning\)/, /\.sp-badge\.err\{[^}]*var\(--danger\)/, /\.sp-badge\.info\{[^}]*var\(--color-info\)/]) {
      assert.match(html, rule, String(rule));
    }
  });
});

describe("Icons (Phosphor regular, 55.7)", () => {
  function fakeDoc() {
    const make = (tag) => ({ tagName: tag, attributes: {}, children: [],
      setAttribute(k, v) { this.attributes[k] = String(v); }, appendChild(c) { this.children.push(c); return c; } });
    return { createElementNS: (ns, tag) => Object.assign(make(tag), { ns }) };
  }

  it("jeder Pfad ist ein gültiger SVG-Pfad, die MIT-Lizenz liegt bei", () => {
    for (const [name, d] of Object.entries(Icons.PATHS)) assert.match(d, /^M[0-9MLHVCSQTAZmlhvcsqtaz.,\s-]+$/, name);
    assert.ok(fs.existsSync(path.join(RENDERER, "LICENSE-phosphor.txt")));
  });

  it("svg(): dekorativ aria-hidden, mit label role=img und Name, unbekannt = Zahnrad, ohne SVG-DOM null", () => {
    const plain = Icons.svg(fakeDoc(), "paperclip");
    assert.equal(plain.attributes["aria-hidden"], "true");
    assert.equal(plain.attributes.class, "icon");
    assert.equal(plain.attributes.width, "16");
    assert.equal(plain.children[0].attributes.d, Icons.PATHS.paperclip);
    const named = Icons.svg(fakeDoc(), "eye", { label: "Ansehen", size: 20, className: "x" });
    assert.equal(named.attributes.role, "img");
    assert.equal(named.attributes["aria-label"], "Ansehen");
    assert.equal(named.attributes.class, "icon x");
    assert.equal(named.attributes["aria-hidden"], undefined);
    assert.equal(Icons.svg(fakeDoc(), "gibt-es-nicht").children[0].attributes.d, Icons.PATHS.gear);
    assert.equal(Icons.svg({}, "eye"), null);
  });

  it("jeder im Renderer benutzte Icon-Name existiert", () => {
    const used = new Set();
    for (const file of fs.readdirSync(RENDERER).filter((f) => f.endsWith(".js"))) {
      const src = read(file);
      for (const m of src.matchAll(/\bicon\("([a-z-]+)"/g)) used.add(m[1]);
      for (const m of src.matchAll(/\["(?:up|down)", "([a-z-]+)"/g)) used.add(m[1]);
      for (const m of src.matchAll(/svg\(document, "([a-z-]+)"/g)) used.add(m[1]);
    }
    const bar = read("task-bar.js").match(/const ICONS = \{([^}]*)\}/)[1];
    for (const m of bar.matchAll(/: "([a-z-]+)"/g)) used.add(m[1]);
    assert.ok(used.size >= 15, [...used].join(","));
    for (const name of used) assert.ok(Icons.PATHS[name], name);
  });

  it("kein Emoji als UI-Icon in Renderer-Code, HTML oder CSS", () => {
    const emoji = /[\u{1F000}-\u{1FAFF}️⚙✅❌✨⭐]/u;
    const hits = [];
    const walk = (dir) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        if (entry.isDirectory()) { if (!["vendor", "fonts"].includes(entry.name)) walk(path.join(dir, entry.name)); continue; }
        if (!/\.(js|html|css)$/.test(entry.name)) continue;
        fs.readFileSync(path.join(dir, entry.name), "utf-8").split("\n").forEach((line, i) => {
          if (emoji.test(line)) hits.push(`${entry.name}:${i + 1}`);
        });
      }
    };
    walk(RENDERER);
    assert.deepEqual(hits, []);
  });
});
