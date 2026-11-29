"use strict";

// Marketplace 5a (2026-11-29): Die Farben kommen aus den Theme-Modulen (modules/trinity.theme.*), der Module Manager
// schreibt sie nach appearance.theme. appearance.js liest sie, prüft sie erneut und fällt sonst neutral zurück.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const A = require(path.join(__dirname, "..", "renderer", "appearance.js"));
const MODULES = path.join(__dirname, "..", "..", "modules");
const PRESET_OF = { "titanium-copper": "titanium" };
const TOKENS = ["bg", "surface", "surface2", "elevated", "border", "line", "lineCard", "accent"];
const TEXT_VARS = { text: "--text", muted: "--text-muted", meta: "--text-meta", faint: "--text-faint" };

const lum = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  const lin = [16, 8, 0].map((s) => { const c = ((n >> s) & 255) / 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
};
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

const modules = fs.readdirSync(MODULES).filter((d) => d.startsWith("trinity.theme."))
  .map((d) => ({ dir: d, data: JSON.parse(fs.readFileSync(path.join(MODULES, d, "data.json"), "utf-8")) }));
const moduleTheme = (preset, data) => ({ for: preset, tokens: data, vars: null });

describe("Theme-Module und eingebaute Kopie (Marketplace 5a)", () => {
  it("jedes Preset hat sein Modul mit denselben Werten, auch den Textstufen", () => {
    const presets = modules.map(({ dir }) => { const s = dir.slice("trinity.theme.".length); return PRESET_OF[s] || s; });
    assert.deepEqual(presets.sort(), Object.keys(A.PRESETS).sort());
    for (const { dir, data } of modules) {
      const s = dir.slice("trinity.theme.".length);
      const preset = PRESET_OF[s] || s;
      for (const key of TOKENS) assert.equal(data[key], A.PRESETS[preset][key], `${dir} ${key}`);
      for (const contrast of ["normal", "high"]) {
        const vars = A.varsFor({ preset, contrast });
        for (const [level, name] of Object.entries(TEXT_VARS)) assert.equal(data.text[contrast][level], vars[name], `${dir} ${contrast} ${level}`);
        // aus dem Modul gelesen sieht es genau aus wie die eingebaute Kopie
        assert.deepEqual(A.varsFor({ preset, contrast, theme: moduleTheme(preset, data) }), vars, `${dir} ${contrast}`);
      }
    }
  });

  it("neutrales Rückfall-Theme ist lesbar: Text auf Grund und Flächen ≥ 4,5:1, bei hohem Kontrast ≥ 7:1", () => {
    const F = A.FALLBACK;
    for (const [contrast, minimum] of [["normal", 4.5], ["high", 7]]) {
      for (const bg of [F.bg, F.surface, F.surface2]) {
        assert.ok(ratio(F.text[contrast].text, bg) >= minimum, `${contrast} ${bg}: ${ratio(F.text[contrast].text, bg).toFixed(2)}`);
      }
    }
  });

  it("Tokens aus appearance.theme wirken nur für das gewählte Preset, kaputte Tokens geben das Rückfall-Theme", () => {
    const blau = { ...A.PRESETS.titanium, text: { normal: { text: "#FFFFFF", muted: "#CCCCCC", meta: "#BBBBBB", faint: "#AAAAAA" },
      high: { text: "#FFFFFF", muted: "#DDDDDD", meta: "#CCCCCC", faint: "#BBBBBB" } }, bg: "#101418", accent: "#5B9BD5" };
    const own = A.varsFor({ preset: "titanium", theme: moduleTheme("titanium", blau) });
    assert.equal(own["--bg"], "#101418");
    assert.equal(own["--accent"], "#5B9BD5");
    assert.equal(own["--text"], "#FFFFFF");
    // eben ein anderes Preset gewählt, das Backend hat noch nicht abgeglichen: eingebaute Kopie
    assert.deepEqual(A.varsFor({ preset: "nocturne", theme: moduleTheme("titanium", blau) }), A.varsFor({ preset: "nocturne" }));
    // Modul defekt oder aus (tokens null) und kaputte Tokens: neutral
    const neutral = A.varsFor({ preset: "titanium", theme: { for: "titanium", tokens: null } });
    assert.equal(neutral["--bg"], A.FALLBACK.bg);
    assert.equal(neutral["--text"], A.FALLBACK.text.normal.text);
    for (const bad of [{ ...blau, bg: "red;}body{" }, { ...blau, accent: "#12345" }, { ...blau, text: { normal: blau.text.normal } }, "x"]) {
      assert.equal(A.varsFor({ preset: "titanium", theme: moduleTheme("titanium", bad) })["--bg"], A.FALLBACK.bg);
    }
    // die eigene Akzentfarbe gilt auch über Modul-Tokens
    assert.equal(A.varsFor({ preset: "titanium", accent: "#00FF88", theme: moduleTheme("titanium", blau) })["--accent"], "#00FF88");
  });

  it("sanitize behält nur ein geprüftes appearance.theme", () => {
    assert.equal(A.sanitize({ theme: { for: "unbekannt", tokens: null } }).theme, undefined);
    assert.equal(A.sanitize({ theme: "x" }).theme, undefined);
    const th = A.sanitize({ theme: { for: "nocturne", tokens: { bg: "#000000" },
      vars: { "--bg": "#050a0e", "--accent": "#0df", "--evil": "#ffffff", "--text": "url(x)" } } }).theme;
    assert.deepEqual(th, { for: "nocturne", tokens: null, vars: { "--bg": "#050a0e", "--accent": "#0df" } });
  });

  it("ein lokales v1-Theme liegt über den Tokens, auch über der eigenen Akzentfarbe — nur für sein Preset", () => {
    const theme = { for: "titanium", tokens: A.PRESETS.titanium.text ? A.PRESETS.titanium : null, vars: { "--accent": "#00d4ff", "--bg": "#050a0e" } };
    const vars = A.varsFor({ preset: "titanium", accent: "#AABBCC", theme });
    assert.equal(vars["--accent"], "#00d4ff");
    assert.equal(vars["--bg"], "#050a0e");
    assert.equal(A.varsFor({ preset: "nocturne", theme })["--bg"], A.PRESETS.nocturne.bg);
  });

  it("das Setup schreibt nie appearance.theme, das gehört dem Module Manager", () => {
    const { buildPatch } = require(path.join(__dirname, "..", "setup-logic.js"));
    const { patch } = buildPatch({ appearance: { preset: "nocturne", theme: { for: "nocturne", tokens: null } } });
    assert.equal(patch.appearance.preset, "nocturne");
    assert.equal("theme" in patch.appearance, false);
  });
});
