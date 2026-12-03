// Produktreife Schritt 2 (Zieldatei 53, PROTOTYP, 2026-11-24): linke Navigation nach den acht Hauptbereichen,
// Topbar mit Suche, Capture (geplant), Inbox-Zähler, Kontextleiste und Einstellungen.
// Nur mit `ui.navigation_v2` (Standard an seit 2026-11-25, abschaltbar nach Regel 9). app.js ruft apply() einmal beim Start; das Umschalten im
// Settings-Panel lädt das HUD neu, deshalb gibt es keinen Rückbau im laufenden Betrieb.
// Die acht vorhandenen Gruppen (.rail-group + .rail-nav) werden umbenannt und die Knöpfe zwischen ihnen verschoben,
// nicht kopiert: IDs, Handler, data-panel und Pfeiltasten bleiben, die Befehlspalette liest die neuen Namen
// (53.5: keine zweite Navigation).
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityNavV2 = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // Eine Funktion, ein Ort (53.3, Zieldatei v7.2 §7: 7 Hauptbereiche). Schlüssel: data-panel; mit „#“ die ID von Knöpfen ohne Seiten-Panel.
  const AREAS = [
    { label: "Start", items: ["notices", "#nav2-inbox-btn"] },
    { label: "Assistent", items: ["#nav2-chat-btn"] },
    { label: "Arbeitsbereich", items: ["goals", "learning", "#workspace-btn"] },
    { label: "Wissen", items: ["memory", "timeline", "graph", "sleep"] },
    { label: "Agenten & Automationen", items: ["agents", "skills", "traces", "ops", "workflows"] },
    { label: "Marketplace", items: ["extensions", "discover"] },
    { label: "System", items: ["models", "connect", "privacy", "settings", "identity", "languages", "junior", "health"] },
  ];
  // Zieldatei 58: nicht in 1.0. Der Code bleibt, die neue Navigation führt nicht hin.
  const DEFERRED = ["wallet"];
  const RIGHT_KEY = "trinity.nav2.right";

  function find(rail, key) {
    return key.startsWith("#") ? rail.querySelector(key) : rail.querySelector(`.rail-btn[data-panel="${key}"]`);
  }

  function apply(doc, { onChat, onInbox, storage } = {}) {
    const panel = doc && doc.getElementById("panel");
    const rail = doc && doc.getElementById("rail-left");
    if (!panel || !rail || panel.classList.contains("nav-v2")) return false;
    const groups = [...rail.querySelectorAll(".rail-scroll > .rail-group")];
    const navs = [...rail.querySelectorAll(".rail-scroll > .rail-nav")];
    if (groups.length < AREAS.length || navs.length < AREAS.length || groups.length !== navs.length) return false;

    // erst alle Knöpfe suchen, dann einsortieren; appendChild verschiebt und setzt die Reihenfolge der Liste
    const placed = AREAS.map((area) => area.items.map((key) => find(rail, key)));
    AREAS.forEach((area, i) => {
      groups[i].hidden = false;
      groups[i].textContent = area.label;
      navs[i].hidden = false;
      navs[i].setAttribute("aria-label", area.label);
      for (const button of placed[i]) if (button) navs[i].appendChild(button);
    });
    for (let i = AREAS.length; i < groups.length; i++) {
      groups[i].hidden = true;
      groups[i].textContent = "";
      navs[i].hidden = true;
    }
    const extBtn = find(rail, "extensions");
    if (extBtn) {
      const extLabel = extBtn.querySelector?.(".rail-label");
      if (extLabel) extLabel.textContent = "Marketplace";
      extBtn.setAttribute("title", "Marketplace");
    }
    for (const key of DEFERRED) {
      const button = find(rail, key);
      if (button) button.hidden = true;
    }
    for (const node of doc.querySelectorAll(".nav2-only")) node.hidden = false;

    doc.getElementById("nav2-chat-btn")?.addEventListener("click", () => onChat?.());
    for (const id of ["nav2-inbox-btn", "tb-inbox"]) doc.getElementById(id)?.addEventListener("click", () => onInbox?.());
    doc.getElementById("tb-settings")?.addEventListener("click", () => find(rail, "settings")?.click());

    // 53.2: rechte Kontextleiste einklappbar, gemerkt. Eigene Klasse, weil TrinityLayout „layout-no-right“ neu setzt.
    const store = storage || doc.defaultView?.localStorage;
    const rightBtn = doc.getElementById("tb-right");
    const setRight = (on, remember) => {
      panel.classList.toggle("nav2-right-hidden", !on);
      rightBtn?.setAttribute("aria-pressed", String(on));
      if (remember) {
        try { store?.setItem(RIGHT_KEY, on ? "1" : "0"); } catch (_err) { /* ohne Speicher gilt es nur bis zum Neustart */ }
      }
    };
    let stored = null;
    try { stored = store?.getItem(RIGHT_KEY); } catch (_err) { stored = null; }
    setRight(stored !== "0", false);
    rightBtn?.addEventListener("click", () => setRight(panel.classList.contains("nav2-right-hidden"), true));

    const search = doc.getElementById("cmdk-btn");
    if (search) search.textContent = "Suche · Strg+K";
    doc.getElementById("cmdk-input")?.setAttribute("placeholder", "Bereich, Aktion oder Inhalt suchen");   // 5b
    panel.classList.add("nav-v2");
    return true;
  }

  // 53.4 (Abnahme 2026-11-25): fünf Ansichten über die vorhandenen Schalter, kein neues Layout. Es wechseln nur Klassen,
  // darum bleiben Eingabe und Auswahl stehen. Kompakt merkt hud-layout.js unter trinity.hud.compact (der Breakpoint
  // allein zählt nicht als Wunsch), die rechte Leiste apply() unter RIGHT_KEY.
  const VIEWS = ["Normal", "Fokus", "Kompakt", "Build", "Monitoring"];
  // Stichwörter je Ansicht: die Palette verlangt jedes Suchwort, gemeinsame Stichwörter ließen „Build“ auf alle passen
  const VIEW_KEYWORDS = { Normal: "stage core standard", Fokus: "focus", Kompakt: "compact", Build: "builder werkbank",
    Monitoring: "operations ops" };
  function setView(doc, name, { storage, openPanel, focusInput } = {}) {
    const panel = doc.getElementById("panel");
    const click = (id) => doc.getElementById(id)?.click();
    if (name === "Build") return click("builder-link");
    if (panel.classList.contains("builder-active")) click("mode-core-btn");
    if (name === "Monitoring") return openPanel?.("ops");
    const store = storage || doc.defaultView?.localStorage;
    let compact = false;
    try { compact = store?.getItem("trinity.hud.compact") === "1"; } catch (_err) { compact = false; }
    if (compact !== (name !== "Normal")) click("rail-compact-btn");
    if (panel.classList.contains("nav2-right-hidden") !== (name === "Fokus")) click("tb-right");
    if (name === "Fokus") focusInput?.();
  }

  return { AREAS, DEFERRED, VIEWS, VIEW_KEYWORDS, apply, setView };
});
