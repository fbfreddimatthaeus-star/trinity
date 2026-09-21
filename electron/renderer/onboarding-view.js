(function (root, factory) {
  // Läuft im Browser (window.TrinityOnboarding) UND in Node (require) — der
  // Aufbau ist so ohne Browser testbar (electron/test/onboarding.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityOnboarding = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Beta-Vorbereitung 2.1 — die einmalige Begrüßung im Chat: ein Satz, die
  // Fähigkeiten-Übersicht (grüner Punkt = läuft, grauer Punkt = läuft nicht,
  // jeweils mit Erklärung) und ein Schlusssatz. Alle Texte kommen fertig
  // formuliert aus backend/services/user_messages.py — hier wird nur gebaut.
  //
  // DOM ausschließlich über createElement/textContent (nie innerHTML). `doc` wird
  // übergeben statt `document` global zu nutzen, damit der Aufbau ohne Browser
  // getestet werden kann.
  function make(doc, tag, className, text) {
    const node = doc.createElement(tag);
    if (className) node.className = className;
    if (typeof text === "string") node.textContent = text;
    return node;
  }

  function build(doc, data) {
    if (!data || typeof data.greeting !== "string" || !data.greeting.trim()) return null;

    const bubble = make(doc, "div", "msg trinity onboarding");
    bubble.appendChild(make(doc, "div", "onb-greeting", data.greeting));

    const list = make(doc, "ul", "onb-caps");
    let count = 0;
    for (const cap of Array.isArray(data.capabilities) ? data.capabilities : []) {
      if (!cap || typeof cap.label !== "string" || !cap.label) continue;
      const item = make(doc, "li", `onb-cap ${cap.active === true ? "on" : "off"}`);
      const dot = make(doc, "span", "onb-dot");
      dot.setAttribute("aria-hidden", "true"); // der Zustand steht zusätzlich als Text im Detail
      item.appendChild(dot);
      item.appendChild(make(doc, "span", "onb-label", cap.label));
      if (typeof cap.detail === "string" && cap.detail) item.appendChild(make(doc, "span", "onb-detail", cap.detail));
      list.appendChild(item);
      count += 1;
    }
    if (count > 0) bubble.appendChild(list);

    if (typeof data.closing === "string" && data.closing.trim()) {
      bubble.appendChild(make(doc, "div", "onb-closing", data.closing));
    }
    return bubble;
  }

  return { build };
});
