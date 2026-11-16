(function (root, factory) {
  // Läuft im Browser (window.TrinityContext) und in Node (electron/test/context-bar.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityContext = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  // HUD Nocturne (2026-11-16, Schritt H3): Kontext-Leiste Personal | Work nach Zieldatei v6.0 24.2 (Kontext
  // eindeutig sichtbar). Einen echten Work-Kontext gibt es noch nicht (ADR 0001, Vorschlag): Work ist nur eine
  // Vorschau. Der Zustand lebt nur im Renderer, startet immer als Personal, wird nicht gespeichert und nie ans
  // Backend geschickt. In Work ist die Eingabe gesperrt, damit nichts so aussieht, als liefe es im Work-Kontext.
  const LOCK_HINT = "Gespräche laufen nur im Personal-Kontext";

  function create({ bar, panel, band, input, sendBtn, onChange } = {}) {
    let ctx = "personal";
    const buttons = bar ? [...bar.querySelectorAll("[data-ctx]")] : [];
    const placeholder = input ? input.placeholder : "";

    function set(next) {
      ctx = next === "work" ? "work" : "personal";
      const work = ctx === "work";
      for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.ctx === ctx));
      panel?.classList.toggle("ctx-work", work);
      if (band) band.hidden = !work;
      if (input) {
        input.disabled = work;
        input.placeholder = work ? LOCK_HINT : placeholder;
      }
      if (sendBtn) sendBtn.disabled = work;
      onChange?.(ctx);
      return ctx;
    }

    for (const b of buttons) b.addEventListener("click", () => set(b.dataset.ctx));
    set("personal");
    return { get: () => ctx, set, toggle: () => set(ctx === "work" ? "personal" : "work") };
  }

  return { create, LOCK_HINT };
});
