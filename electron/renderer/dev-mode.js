(function (root, factory) {
  // Läuft im Browser (window.TrinityDevMode) UND in Node (require) — ohne Browser testbar (electron/test/dev-mode.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityDevMode = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Zieldatei 6.4 (2026-11-10): solange der Entwicklermodus an ist, steht er dauerhaft sichtbar in der Kopfzeile des HUD,
  // mit Restzeit. Das Backend entscheidet allein (dev_mode.py); hier wird nur angezeigt und nach Ablauf ausgeblendet.
  let timer = null;
  let current = null;

  function minutesLeft(until, now = Date.now()) {
    const end = Date.parse(until || "");
    if (!Number.isFinite(end) || end <= now) return 0;
    return Math.ceil((end - now) / 60000);
  }

  function badgeText(info, now = Date.now()) {
    const left = info && info.active ? minutesLeft(info.until, now) : 0;
    if (!left) return "";
    return left >= 60 ? `noch ${Math.floor(left / 60)} h ${String(left % 60).padStart(2, "0")} min` : `noch ${left} min`;
  }

  function render(doc) {
    const badge = doc.getElementById("stat-devmode");
    if (!badge) return;
    const text = badgeText(current);
    badge.hidden = !text;
    const value = doc.getElementById("stat-devmode-value");
    if (value) value.textContent = text;
    if (!text && timer) { clearInterval(timer); timer = null; }
  }

  function apply(doc, info) {
    current = info && typeof info === "object" ? info : null;
    render(doc);
    if (badgeText(current) && !timer) timer = setInterval(() => render(doc), 20000);
  }

  return { minutesLeft, badgeText, apply };
});
