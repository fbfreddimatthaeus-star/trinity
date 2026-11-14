// Tastaturbedienung im HUD (Zieldatei Anhang E.8, 2026-11-14): Pfeiltasten in der linken Leiste, Tab bleibt im
// offenen Seiten-Panel (Escape schließt es und gibt den Fokus an den Auslöser zurück, siehe panels.js).
// Die Rechnung (step, trap) ist rein und ohne DOM testbar; bindRail/bindTrap hängen sie an echte Elemente.
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TrinityKeyboard = api;
})(typeof self !== "undefined" ? self : this, function () {
  const FOCUSABLE = 'button, [href], input, select, textarea, summary, [tabindex]:not([tabindex="-1"])';

  // Rail: ↓/↑ wandern (am Ende wieder vorn), Pos1/Ende springen. -1 = die Taste gehört nicht der Rail.
  function step(count, index, key) {
    if (!count) return -1;
    if (key === "Home") return 0;
    if (key === "End") return count - 1;
    if (key === "ArrowDown") return index < 0 ? 0 : (index + 1) % count;
    if (key === "ArrowUp") return index < 0 ? count - 1 : (index - 1 + count) % count;
    return -1;
  }

  // Tab im Panel: vom letzten Element zurück zum ersten, mit Umschalt vom ersten zum letzten.
  // index -1 = der Fokus liegt auf dem Panel selbst. -1 als Ergebnis = der Browser macht normal weiter.
  function trap(count, index, shift) {
    if (!count) return -1;
    if (index < 0) return shift ? count - 1 : 0;
    if (!shift && index === count - 1) return 0;
    if (shift && index === 0) return count - 1;
    return -1;
  }

  // sichtbar und bedienbar: nicht deaktiviert, nicht versteckt, nicht in einem zugeklappten Bereich
  function usable(el) {
    if (!el || el.disabled || el.hidden) return false;
    if (el.closest && el.closest("[hidden]")) return false;
    return typeof el.getClientRects === "function" ? el.getClientRects().length > 0 : true;
  }

  const focusables = (container) => [...container.querySelectorAll(FOCUSABLE)].filter(usable);

  function bindRail(rail) {
    if (!rail) return;
    rail.addEventListener("keydown", (e) => {
      if (e.altKey || e.ctrlKey || e.metaKey) return;
      const items = [...rail.querySelectorAll(".rail-btn")].filter(usable);
      const index = items.indexOf(e.target);
      if (index < 0) return;
      const next = step(items.length, index, e.key);
      if (next < 0) return;
      e.preventDefault();
      items[next].focus();
    });
  }

  function bindTrap(container) {
    if (!container) return;
    container.addEventListener("keydown", (e) => {
      if (e.key !== "Tab" || e.altKey || e.ctrlKey || e.metaKey) return;
      const items = focusables(container);
      const active = container.ownerDocument ? container.ownerDocument.activeElement : null;
      if (!items.length) { e.preventDefault(); return; }          // nichts Bedienbares: Fokus bleibt am Panel
      const next = trap(items.length, items.indexOf(active), e.shiftKey);
      if (next < 0) return;
      e.preventDefault();
      items[next].focus();
    });
  }

  return { FOCUSABLE, step, trap, usable, focusables, bindRail, bindTrap };
});
