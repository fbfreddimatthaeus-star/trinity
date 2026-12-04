// Produktreife Schritt 2 + HUD-Aufräumen: kompakte linke Navigation (8 Kern-Einträge statt 25),
// Sub-Tabs im Seiten-Panel (panels.js), eingeklappte Kontextleiste rechts als Standard,
// und Unterstützung für Stage / Split / Workspace in den Ansichten.
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityNavV2 = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // 8 Kern-Einträge der linken Sidebar: Detail-Panels sind als Sub-Tabs im jeweiligen Seiten-Panel gebündelt
  // und bleiben alle direkt über Strg+K erreichbar.
  const PANEL_GROUPS = [
    { id: "chat", label: "Gespräch", key: "#nav2-chat-btn", tabs: [] },
    { id: "workspace", label: "Workspace", key: "#workspace-btn", tabs: [] },
    { id: "inbox", label: "Meldungen", key: "notices", tabs: [{ id: "notices", label: "Meldungen" }] },
    {
      id: "goals",
      label: "Ziele & Lernen",
      key: "goals",
      tabs: [
        { id: "goals", label: "Ziele", keywords: "aufgabe erinnerung" },
        { id: "learning", label: "Lernen", keywords: "lernauftrag fortbildung" },
      ],
    },
    {
      id: "knowledge",
      label: "Wissen",
      key: "memory",
      tabs: [
        { id: "memory", label: "Memory", keywords: "gedächtnis fakten vault lebensbereich" },
        { id: "timeline", label: "Zeitleiste", keywords: "chronik verlauf" },
        { id: "graph", label: "Zusammenhänge", keywords: "wissensgraph knoten" },
        { id: "sleep", label: "Schlaf", keywords: "tageszyklus standby ruhe" },
      ],
    },
    {
      id: "agents",
      label: "Agenten",
      key: "agents",
      tabs: [
        { id: "agents", label: "Agenten", keywords: "subagent" },
        { id: "skills", label: "Skills", keywords: "fähigkeiten" },
        { id: "ops", label: "Operations", keywords: "operations center aufgaben" },
        { id: "observability", label: "Observability", keywords: "verbrauch kosten tokens laufzeit metrik" },
        { id: "traces", label: "Traces", keywords: "antwort verlauf" },
        { id: "workflows", label: "Workflows", keywords: "abläufe" },
      ],
    },
    {
      id: "marketplace",
      label: "Marketplace",
      key: "extensions",
      tabs: [
        { id: "extensions", label: "Add-ons", keywords: "erweiterungen plugins" },
        { id: "discover", label: "Entdecken", keywords: "suchen installieren" },
      ],
    },
    {
      id: "system",
      label: "System",
      key: "settings",
      tabs: [
        { id: "settings", label: "Einstellungen", keywords: "konfiguration theme" },
        { id: "models", label: "Models", keywords: "ki ollama claude groq gemini" },
        { id: "connect", label: "Connections", keywords: "kontakte geräte telegram" },
        { id: "privacy", label: "Privacy", keywords: "datenschleuse datenschutz" },
        { id: "languages", label: "Sprachen", keywords: "stimme tts stt" },
        { id: "identity", label: "Identity", keywords: "identität persönlichkeit" },
        { id: "junior", label: "Junior", keywords: "jugendschutz alter pin" },
        { id: "health", label: "Systemzustand", keywords: "diagnose status" },
      ],
    },
  ];

  // Kompakte Gruppen für die linke Rail (2 klare Abschnitte, insgesamt 8 sichtbare Einträge)
  const AREAS = [
    { label: "Trinity", items: ["#nav2-chat-btn", "#workspace-btn", "notices"] },
    { label: "Bereiche", items: ["goals", "memory", "agents", "extensions", "settings"] },
  ];

  const DEFERRED = ["wallet"];
  const RIGHT_KEY = "trinity.nav2.right";

  function find(rail, key) {
    return key.startsWith("#") ? rail.querySelector(key) : rail.querySelector(`.rail-btn[data-panel="${key}"]`);
  }

  function groupForPanel(panelId) {
    if (!panelId) return null;
    return PANEL_GROUPS.find((g) => g.tabs.some((t) => t.id === panelId)) || null;
  }

  function subPanelEntries(openPanel) {
    const out = [];
    for (const grp of PANEL_GROUPS) {
      for (const tab of grp.tabs) {
        out.push({
          group: grp.label,
          label: tab.label,
          keywords: `${grp.label} ${tab.keywords || ""}`.trim(),
          run: () => openPanel?.(tab.id),
        });
      }
    }
    return out;
  }

  function apply(doc, { onChat, onInbox, storage } = {}) {
    const panel = doc && doc.getElementById("panel");
    const rail = doc && doc.getElementById("rail-left");
    if (!panel || !rail || panel.classList.contains("nav-v2")) return false;
    const groups = [...rail.querySelectorAll(".rail-scroll > .rail-group")];
    const navs = [...rail.querySelectorAll(".rail-scroll > .rail-nav")];
    if (groups.length < AREAS.length || navs.length < AREAS.length || groups.length !== navs.length) return false;

    const visibleKeys = new Set(AREAS.flatMap((a) => a.items));
    const allButtons = [...rail.querySelectorAll(".rail-btn")];

    // Erst alle Kern-Buttons einsortieren
    const placed = AREAS.map((area) => area.items.map((key) => find(rail, key)));
    AREAS.forEach((area, i) => {
      groups[i].hidden = false;
      groups[i].textContent = area.label;
      navs[i].hidden = false;
      navs[i].setAttribute("aria-label", area.label);
      for (const button of placed[i]) {
        if (!button) continue;
        button.hidden = false;
        navs[i].appendChild(button);
      }
    });

    // Überzählige Gruppen ausblenden
    for (let i = AREAS.length; i < groups.length; i++) {
      groups[i].hidden = true;
      groups[i].textContent = "";
      navs[i].hidden = true;
    }

    // Sekundäre Detail-Buttons (die als Sub-Tabs im Panel leben) sowie DEFERRED in der Rail ausblenden
    for (const btn of allButtons) {
      if (btn.id === "rail-compact-btn") continue;
      const p = btn.getAttribute("data-panel");
      const id = btn.getAttribute("id");
      const key = p || (id ? `#${id}` : "");
      if (!visibleKeys.has(key) || DEFERRED.includes(p)) {
        btn.hidden = true;
      }
    }

    // Kern-Labels präzisieren
    const renames = {
      goals: "Ziele & Lernen",
      memory: "Wissen",
      extensions: "Marketplace",
      settings: "System",
    };
    for (const [panelKey, newLabel] of Object.entries(renames)) {
      const btn = find(rail, panelKey);
      if (!btn) continue;
      const lbl = btn.querySelector?.(".rail-label");
      if (lbl) lbl.textContent = newLabel;
      btn.setAttribute("title", newLabel);
    }

    for (const node of doc.querySelectorAll(".nav2-only")) {
      const nid = node.id || node.getAttribute?.("id") || "";
      if (!nid || nid.startsWith("tb-") || nid === "nav2-chat-btn") node.hidden = false;
    }

    doc.getElementById("nav2-chat-btn")?.addEventListener("click", () => onChat?.());
    doc.getElementById("tb-inbox")?.addEventListener("click", () => onInbox?.());
    doc.getElementById("tb-settings")?.addEventListener("click", () => find(rail, "settings")?.click());

    // Rechte Kontextleiste: standardmäßig eingeklappt (stored === "1" öffnet sie)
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
    setRight(stored === "1", false);
    rightBtn?.addEventListener("click", () => setRight(panel.classList.contains("nav2-right-hidden"), true));

    const search = doc.getElementById("cmdk-btn");
    if (search) search.textContent = "Suche · Strg+K";
    doc.getElementById("cmdk-input")?.setAttribute("placeholder", "Bereich, Aktion oder Inhalt suchen");
    panel.classList.add("nav-v2");
    return true;
  }

  // Ansichten: Stage, Split, Workspace, Fokus, Kompakt
  const VIEWS = ["Stage", "Split", "Workspace", "Fokus", "Kompakt"];
  const VIEW_KEYWORDS = {
    Stage: "stage core standard",
    Split: "split geteilt neben",
    Workspace: "workspace builder werkbank vollbild",
    Fokus: "focus",
    Kompakt: "compact",
  };

  function setView(doc, name, { storage, focusInput, setWorkspaceMode } = {}) {
    const panel = doc.getElementById("panel");
    const click = (id) => doc.getElementById(id)?.click();
    if (name === "Workspace") {
      if (setWorkspaceMode) return setWorkspaceMode("workspace");
      return click("builder-link");
    }
    if (name === "Split") {
      if (setWorkspaceMode) return setWorkspaceMode("split");
      return click("mode-split-btn");
    }
    if (setWorkspaceMode) setWorkspaceMode("stage");
    else if (panel.classList.contains("builder-active")) click("mode-core-btn");

    const store = storage || doc.defaultView?.localStorage;
    let compact = false;
    try { compact = store?.getItem("trinity.hud.compact") === "1"; } catch (_err) { compact = false; }
    if (name === "Stage") {
      if (compact) click("rail-compact-btn");
      return;
    }
    if (compact !== (name !== "Stage")) click("rail-compact-btn");
    if (name === "Fokus") {
      if (!panel.classList.contains("nav2-right-hidden")) click("tb-right");
      focusInput?.();
    }
  }

  return { PANEL_GROUPS, AREAS, DEFERRED, VIEWS, VIEW_KEYWORDS, groupForPanel, subPanelEntries, apply, setView };
});
