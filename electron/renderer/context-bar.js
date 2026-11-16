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
  // eindeutig sichtbar). Seit Vorschlag c (2026-11-16) ist Work echt, aber nur für Workflows (ADR 0001): ein Klick
  // meldet den Wechsel ans Backend (onSwitch -> context_set), das Backend bestätigt mit context_info (apply, still).
  // Der Kontext wird nicht gespeichert und startet als Personal. Gespräch und Stimme laufen nur im Personal-Kontext,
  // darum ist in Work die Eingabe gesperrt.
  const LOCK_HINT = "Gespräche laufen nur im Personal-Kontext";

  function create({ bar, panel, band, input, sendBtn, onChange, onSwitch } = {}) {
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

    // Nutzerwechsel: anzeigen und ans Backend melden; apply() übernimmt nur die Bestätigung des Backends
    function choose(next) {
      const now = set(next);
      onSwitch?.(now);
      return now;
    }

    for (const b of buttons) b.addEventListener("click", () => choose(b.dataset.ctx));
    set("personal");
    return {
      get: () => ctx,
      set: choose,
      apply: (next) => (next === ctx ? ctx : set(next)),
      toggle: () => choose(ctx === "work" ? "personal" : "work"),
    };
  }

  return { create, LOCK_HINT };
});
