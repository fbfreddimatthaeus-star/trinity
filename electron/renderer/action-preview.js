(function (root, factory) {
  // Läuft im Browser (window.TrinityActionPreview) UND in Node (require) — testbar ohne Browser
  // (electron/test/action-preview.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityActionPreview = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Produktreife Schritt 5d (Zieldatei 46.6, PROTOTYP) — gemeinsame Vorschau einer Aktion vor der Freigabe: Ziel,
  // Schritte in Reihenfolge (Unumkehrbares markiert), Dateien, Datenräume, Dienste mit Datenübertragung, Kosten,
  // Unsicherheiten und der Plan-Hash, an den die Freigabe gebunden ist. Das Backend baut die Vorschau aus dem echten
  // Plan (backend/services/action_preview.py). Nur textContent: Thema und Pfade sind Nutzerdaten.
  function el(doc, tag, cls, text) {
    const node = doc.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function list(doc, title, lines) {
    if (!lines.length) return null;
    const box = el(doc, "div", "ap-group");
    box.appendChild(el(doc, "div", "ap-label", title));
    const ul = el(doc, "ul", "ap-list");
    for (const line of lines) ul.appendChild(el(doc, "li", "", line));
    box.appendChild(ul);
    return box;
  }

  function render(doc, preview) {
    const box = el(doc, "div", "action-preview");
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", "Vorschau vor dem Start");
    const p = preview && typeof preview === "object" ? preview : {};
    box.appendChild(el(doc, "p", "ap-goal", p.goal || "Vorschau nicht verfügbar."));
    const steps = Array.isArray(p.steps) ? p.steps : [];
    const ol = el(doc, "ol", "ap-steps");
    for (const step of steps) {
      const li = el(doc, "li", step.reversible ? "ap-step" : "ap-step ap-irreversible", step.text || "");
      if (!step.reversible) li.appendChild(el(doc, "span", "ap-flag", " — nicht umkehrbar"));
      ol.appendChild(li);
    }
    if (steps.length) box.appendChild(ol);
    const arr = (v) => (Array.isArray(v) ? v : []);
    const groups = [
      list(doc, "Dateien", arr(p.files).map((f) => `${f.path} · ${f.change}`)),
      list(doc, "Datenraum", arr(p.data_rooms).map(String)),
      list(doc, "Externe Dienste", arr(p.services).map((s) => `${s.name} · überträgt ${s.transfer}`)),
      list(doc, "Kosten", p.cost ? [p.cost] : []),
      list(doc, "Unsicherheiten", arr(p.uncertainties).map(String)),
    ];
    for (const g of groups) if (g) box.appendChild(g);
    if (p.plan_hash) box.appendChild(el(doc, "div", "ap-hash", `Plan ${p.plan_hash}: die Freigabe gilt nur für diese Fassung.`));
    return box;
  }

  return { render };
});
