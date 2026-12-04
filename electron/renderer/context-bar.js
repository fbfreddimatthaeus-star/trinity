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

  // 2026-11-21 (Zieldatei 37, PROTOTYP): Lebensbereich innerhalb von Personal. Die Auswahl meldet nur den Wunsch
  // (onArea -> area_set); was gilt, kommt vom Backend mit context_info (showAreas). Ohne Bereiche oder in Work versteckt.
  function create({ bar, panel, band, input, sendBtn, areaSelect, onChange, onSwitch, onArea } = {}) {
    let ctx = "personal";
    let areaInfo = { area: "", areas: [] };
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
      renderAreas();
      onChange?.(ctx);
      return ctx;
    }

    function renderAreas() {
      if (!areaSelect) return;
      const usable = (areaInfo.areas || []).filter((a) => a.enabled !== false);
      areaSelect.hidden = ctx !== "personal" || !usable.length;
      const doc = areaSelect.ownerDocument;
      const options = [{ id: "", label: "Allgemein" }, ...usable].map((a) => {
        const opt = doc.createElement("option");
        opt.value = a.id;
        opt.textContent = a.label;   // textContent: Namen schreibt der Nutzer, nie als HTML
        return opt;
      });
      areaSelect.replaceChildren(...options);
      areaSelect.value = areaInfo.area || "";
    }

    function showAreas(info) {
      if (info) areaInfo = { area: info.area || "", areas: Array.isArray(info.areas) ? info.areas : [] };
      renderAreas();   // ohne info: abgelehnter Wechsel, Auswahl springt auf den gültigen Bereich zurück
    }

    // Nutzerwechsel: anzeigen und ans Backend melden; apply() übernimmt nur die Bestätigung des Backends
    function choose(next) {
      const now = set(next);
      onSwitch?.(now);
      return now;
    }

    function setDock(dock) {
      const workBtn = buttons.find((b) => b.dataset.ctx === "work");
      if (!workBtn) return;
      const connected = Boolean(dock && dock.connected);
      workBtn.textContent = connected ? "Work · Verbunden" : "Work · Lokal";
      if (connected && dock.workspace_name) {
        workBtn.title = `Work-Kontext — Verbunden mit ${dock.workspace_name}`;
      } else {
        workBtn.title = "Work-Kontext — Workflows mit eigenem lokalem Datenraum, Gespräche nur in Personal";
      }
    }

    for (const b of buttons) b.addEventListener("click", () => choose(b.dataset.ctx));
    areaSelect?.addEventListener("change", () => onArea?.(areaSelect.value));
    set("personal");
    return {
      get: () => ctx,
      set: choose,
      apply: (next) => (next === ctx ? ctx : set(next)),
      toggle: () => choose(ctx === "work" ? "personal" : "work"),
      showAreas,
      setDock,
    };
  }

  return { create, LOCK_HINT };
});
