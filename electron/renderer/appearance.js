// Aussehen, Stufe 1 (Zieldatei Anhang D.6, 2026-11-09): fünf Voreinstellungen, eigene Akzentfarbe, Schriftgröße
// und Kontrast. Eine Quelle für alle Fenster — HUD (#panel), Shell und Setup (:root). Die Werte kommen aus
// settings.json (`appearance`), der Main-Prozess verteilt Änderungen live (appearance-main.js).
// Marketplace 5a (2026-11-29): Die Farben kommen aus dem Theme-Modul des Presets (modules/trinity.theme.*). Der Module
// Manager schreibt sie nach `appearance.theme`; fällt das Modul aus, gilt das neutrale FALLBACK. PRESETS ist die
// eingebaute Kopie derselben Werte (Test gegen modules/) für das Setup und den Moment bis zum Abgleich des Backends.
// Standard ist Titanium Copper (Nutzer-Entscheidung 28.11.).
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TrinityAppearance = api;
})(typeof self !== "undefined" ? self : this, function () {
  // nocturne (2026-11-16, /design-sync): Blau-Lila mit eigenen kühlen Textstufen (Kontrast wie Titanium).
  const PRESETS = {
    titanium: { label: "Titanium Copper", bg: "#10100F", surface: "#191816", surface2: "#211F1B", elevated: "#29251F", border: "#39332C",
      line: "#221F1B", lineCard: "#2B2723", accent: "#C68D61" },
    nocturne: { label: "Nocturne", bg: "#161826", surface: "#1C1E2B", surface2: "#232532", elevated: "#2B2D3B", border: "#3F424D",
      line: "#212331", lineCard: "#2A2C3A", accent: "#9184D9",
      text: { normal: { text: "#E9E9ED", muted: "#A3A7BA", meta: "#8A8EA3", faint: "#6E7287" },
        high: { text: "#F3F5FE", muted: "#C7CAD8", meta: "#B6B9CA", faint: "#A2A6B9" } } },
    graphit: { label: "Graphit Salbei", bg: "#0F1011", surface: "#17191A", surface2: "#1F2224", elevated: "#272B2D", border: "#343A3D",
      line: "#1E2224", lineCard: "#292E30", accent: "#8FB39A" },
    nacht: { label: "Mitternacht Indigo", bg: "#0E0F14", surface: "#16171E", surface2: "#1E2029", elevated: "#262833", border: "#343747",
      line: "#1C1E27", lineCard: "#272A36", accent: "#8C93D9" },
    glut: { label: "Glut", bg: "#110F0E", surface: "#1A1716", surface2: "#231E1C", elevated: "#2C2522", border: "#3D332E",
      line: "#221D1B", lineCard: "#2E2724", accent: "#D9785A" },
  };
  const TEXT = {
    normal: { text: "#ECE8E1", muted: "#A49D93", meta: "#8E887F", faint: "#716D66" },
    high: { text: "#F6F3EE", muted: "#C9C2B8", meta: "#B3ACA2", faint: "#948E86" },   // hoher Kontrast: alles ≥ 7:1
  };
  const FONT_SCALE = { normal: 1, large: 1.125 };
  // core_style (Anhang E.1, 2026-11-14): Darstellung des Core, gilt in core.js (particles, lines, off)
  const CORE_STYLES = ["particles", "lines", "off"];
  // Neutrales Rückfall-Theme (Marketplace 5a): Theme-Modul defekt, abgeschaltet oder Module aus. Graustufen ohne
  // Markenfarbe, Kontrast wie die Presets (Test design-tokens).
  const FALLBACK = { label: "Neutral", bg: "#121212", surface: "#1A1A1A", surface2: "#222222", elevated: "#2A2A2A", border: "#3A3A3A",
    line: "#1F1F1F", lineCard: "#2A2A2A", accent: "#A0A0A0",
    text: { normal: { text: "#E8E8E8", muted: "#A8A8A8", meta: "#8F8F8F", faint: "#717171" },
      high: { text: "#F5F5F5", muted: "#CACACA", meta: "#B4B4B4", faint: "#959595" } } };
  const DEFAULTS = { preset: "titanium", accent: "", font_scale: "normal", contrast: "normal", core_style: "particles" };
  const HEX = /^#[0-9a-fA-F]{6}$/;
  const TOKENS = ["bg", "surface", "surface2", "elevated", "border", "line", "lineCard", "accent"];
  const LEVELS = ["text", "muted", "meta", "faint"];
  // v1-Variablen eines lokalen Themes: dieselbe Liste und dieselbe Farbprüfung wie extensions.py (THEME_VARS, HEX_COLOR_RE)
  const THEME_VARS = ["--bg", "--surface", "--surface-2", "--border", "--text", "--text-muted", "--accent", "--active"];
  const VAR_COLOR = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/;
  const has = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);
  const isObject = (v) => Boolean(v) && typeof v === "object";

  // Tokens eines Theme-Moduls; fehlt etwas oder ist ein Wert kein #RRGGBB, gilt das Rückfall-Theme (null)
  function sanitizeTokens(t) {
    if (!isObject(t) || !isObject(t.text)) return null;
    const out = { text: {} };
    for (const key of TOKENS) {
      if (typeof t[key] !== "string" || !HEX.test(t[key])) return null;
      out[key] = t[key];
    }
    for (const contrast of Object.keys(TEXT)) {
      const level = t.text[contrast];
      if (!isObject(level)) return null;
      out.text[contrast] = {};
      for (const key of LEVELS) {
        if (typeof level[key] !== "string" || !HEX.test(level[key])) return null;
        out.text[contrast][key] = level[key];
      }
    }
    return out;
  }

  // appearance.theme schreibt nur der Module Manager: {for: Preset, tokens: Tokens oder null, vars: v1-Variablen oder null}
  function sanitizeTheme(th) {
    if (!isObject(th) || !has(PRESETS, th.for)) return null;
    const vars = {};
    if (isObject(th.vars)) {
      for (const name of THEME_VARS) if (typeof th.vars[name] === "string" && VAR_COLOR.test(th.vars[name])) vars[name] = th.vars[name];
    }
    return { for: th.for, tokens: sanitizeTokens(th.tokens), vars: Object.keys(vars).length ? vars : null };
  }

  function sanitize(value) {
    const v = isObject(value) ? value : {};
    const out = {
      preset: has(PRESETS, v.preset) ? v.preset : DEFAULTS.preset,
      accent: typeof v.accent === "string" && HEX.test(v.accent) ? v.accent.toUpperCase() : "",
      font_scale: has(FONT_SCALE, v.font_scale) ? v.font_scale : DEFAULTS.font_scale,
      contrast: has(TEXT, v.contrast) ? v.contrast : DEFAULTS.contrast,
      core_style: CORE_STYLES.includes(v.core_style) ? v.core_style : DEFAULTS.core_style,
    };
    const theme = sanitizeTheme(v.theme);
    if (theme) out.theme = theme;
    return out;
  }

  // Gehört appearance.theme zu einem anderen Preset (eben im Setup oder Panel gewählt, das Backend gleicht gleich ab),
  // gilt bis dahin die eingebaute Kopie
  function palette(a) {
    if (!a.theme || a.theme.for !== a.preset) return PRESETS[a.preset];
    return a.theme.tokens || FALLBACK;
  }

  // Akzent-Highlight: die Akzentfarbe ein Fünftel Richtung Weiß
  function lighten(hex, amount = 0.2) {
    const n = parseInt(hex.slice(1), 16);
    const mix = (c) => Math.round(c + (255 - c) * amount);
    const r = mix((n >> 16) & 255), g = mix((n >> 8) & 255), b = mix(n & 255);
    return `#${((1 << 24) | (r << 16) | (g << 8) | b).toString(16).slice(1).toUpperCase()}`;
  }

  function varsFor(value) {
    const a = sanitize(value);
    const p = palette(a);
    const t = (p.text || TEXT)[a.contrast];
    const accent = a.accent || p.accent;
    const lines = a.contrast === "high"
      ? { line: lighten(p.line, 0.06), lineCard: lighten(p.lineCard, 0.08), border: lighten(p.border, 0.1) }
      : { line: p.line, lineCard: p.lineCard, border: p.border };
    const vars = {
      "--bg": p.bg, "--surface": p.surface, "--surface-2": p.surface2, "--elevated": p.elevated, "--border": lines.border,
      "--line": lines.line, "--line-card": lines.lineCard,
      "--text": t.text, "--text-muted": t.muted, "--text-meta": t.meta, "--text-faint": t.faint,
      "--accent": accent, "--accent-hi": lighten(accent), "--active": accent,
    };
    // ein lokales v1-Theme gewinnt wie früher inline auf #panel (panel-extensions.js bis 5a), auch gegen die eigene Akzentfarbe
    if (a.theme && a.theme.for === a.preset && a.theme.vars) Object.assign(vars, a.theme.vars);
    return vars;
  }

  function cssRule(value, selector) {
    const vars = varsFor(value);
    return `${selector}{${Object.entries(vars).map(([k, v]) => `${k}:${v};`).join("")}}`;
  }

  function zoomFor(value) {
    return FONT_SCALE[sanitize(value).font_scale];
  }

  // Grundwerte als eigene <style>-Regel (gleiche Spezifität wie das Stylesheet, später im Dokument -> gewinnt).
  // Schriftgröße über zoom des Dokuments.
  function apply(doc, value, selector = ":root") {
    if (!doc || !doc.head) return;
    let style = doc.getElementById("trinity-appearance");
    if (!style) {
      style = doc.createElement("style");
      style.id = "trinity-appearance";
      doc.head.appendChild(style);
    }
    style.textContent = cssRule(value, selector);
    const zoom = zoomFor(value);
    doc.documentElement.style.zoom = zoom === 1 ? "" : String(zoom);
  }

  return { PRESETS, FALLBACK, DEFAULTS, sanitize, varsFor, cssRule, zoomFor, apply, lighten };
});
