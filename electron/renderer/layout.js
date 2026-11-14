(function (root, factory) {
  // Läuft im Browser (window.TrinityLayout) UND in Node (require) — ohne Browser testbar (electron/test/layout.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityLayout = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Anhang D.6 Stufe 2 (D.10 Schritt 5): Layout-Erweiterung an festen Stellen. Aus layout.json werden nur feste
  // Klassen am #panel und an den Abschnitten der rechten Spalte — nie freies CSS, nie Positionen in Pixeln. Das Backend
  // prüft dieselben Werte (extensions.LAYOUT_OPTIONS); hier wird zur Sicherheit noch einmal bereinigt.
  const OPTIONS = { right_width: ["schmal", "normal", "breit"], density: ["normal", "kompakt"], font: ["geist", "system"] };
  const SECTIONS = ["relevant", "activity", "memory", "models"];
  const DEFAULTS = { right_column: true, right_width: "normal", density: "normal", font: "geist", hide_sections: [] };

  function sanitize(value) {
    const v = value && typeof value === "object" ? value : {};
    const out = { ...DEFAULTS, right_column: v.right_column !== false };
    for (const [key, allowed] of Object.entries(OPTIONS)) if (allowed.includes(v[key])) out[key] = v[key];
    out.hide_sections = Array.isArray(v.hide_sections) ? SECTIONS.filter((s) => v.hide_sections.includes(s)) : [];
    return out;
  }

  function classesFor(value) {
    const l = sanitize(value);
    return {
      "layout-no-right": !l.right_column,
      "layout-right-narrow": l.right_width === "schmal",
      "layout-right-wide": l.right_width === "breit",
      "layout-dense": l.density === "kompakt",
      "layout-font-system": l.font === "system",
    };
  }

  function apply(doc, value) {
    const panel = doc.getElementById("panel");
    if (!panel) return;
    for (const [name, on] of Object.entries(classesFor(value))) panel.classList.toggle(name, on);
    const hidden = sanitize(value).hide_sections;
    for (const section of SECTIONS) {
      const el = doc.querySelector(`.rr-sec[data-sec="${section}"]`);
      if (el) el.classList.toggle("layout-hidden", hidden.includes(section));
    }
  }

  return { sanitize, classesFor, apply, OPTIONS, SECTIONS };
});
