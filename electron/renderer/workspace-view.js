(function (root, factory) {
  // Läuft im HUD (window.TrinityWorkspace) und in Node (require, electron/test/workspace.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityWorkspace = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Workspace im HUD (Zieldatei Anhang E.6, 2026-11-14) — Modul-Reiter über dem Build-Mode.
  //
  // Builder (2D-Blueprint aus builder-view.js) bleibt das erste Modul und wird nicht ersetzt. Dazu Dateien (Bild,
  // Screenshot, Dokument), Statistik, Code (Code-Graph), Diagramm (Skizze) und 3D (eigene .glb/.gltf). Sie zeigen
  // Projektionen (WS `projection`) mit den Viewern aus projection-view.js.
  // - Karten, Videos und eingebettete Seiten (Sketchfab) laden fremde Inhalte: der HUD zeigt sie nicht (CSP
  //   default-src 'self'); seit 2026-11-28 gibt es sie gar nicht mehr (Ambient Display entfernt). „Fremde Apps“ ist geplant.
  // - Nur Anzeige: kein Speichern, Export oder Teilen aus dem Workspace — das bleibt bei den Freigaben.
  // - Ein Wechsel kommt nur angekündigt (WS `workspace_module`): Banner mit Grund und „Zurück“ zum vorigen Stand.
  //   Der Chat bleibt, Inhalte in anderen Modulen bekommen nur eine Marke „neu“ statt eines Wechsels.
  const MODULES = [
    { id: "builder", label: "Builder" },
    { id: "files", label: "Dateien", idle: "Noch nichts geöffnet. Hier zeigt Trinity Bilder, Screenshots und Dokumente." },
    { id: "stats", label: "Statistik", idle: "Noch keine Statistik." },
    { id: "code", label: "Code", idle: "Noch kein Code-Graph." },
    { id: "diagram", label: "Diagramm", idle: "Noch keine Skizze." },
    { id: "3d", label: "3D", idle: "Noch kein 3D-Modell. Sag zum Beispiel „Öffne modell.glb“." },
    { id: "apps", label: "Fremde Apps", planned: true },
  ];
  const MODULE_LABELS = Object.fromEntries(MODULES.map((m) => [m.id, m.label]));
  const PLANNED = "Geplant: Ansichten fremder Apps brauchen erst eine sichere Isolation (Zieldatei Anhang E.6).";
  const KEEP = "Chat und Arbeitsstand bleiben erhalten.";

  function moduleFor(msg) {
    const type = msg && msg.content_type;
    const data = msg && msg.data;
    if (type === "image" || type === "screenshot" || type === "markdown") return "files";
    if (type === "chart") return "stats";
    if (type === "code_graph") return "code";
    if (type === "sketch") return "diagram";
    if (type === "model_3d" && data && typeof data === "object" && data.format) return "3d";
    return null; // Karte, Video, Einbettung, 3D ohne eigenes Format: zeigt der Workspace nicht
  }

  function create(opts) {
    const doc = opts.doc || document;
    const makeStage = opts.makeStage
      || ((stage, idleText) => window.TrinityProjection.create({ stage, send: opts.send, idleText }));
    const buttons = {};
    const panels = { builder: opts.layout };
    const stages = {};
    const pending = {}; // Inhalt für ein verdecktes Modul: erst sichtbar gerendert (Vega/three brauchen eine Größe)
    const usable = MODULES.filter((m) => !m.planned).map((m) => m.id);
    let active = "builder";
    let previous = null; // { open, module } vor einem angekündigten Wechsel

    function onKey(event) {
      const at = usable.indexOf(active);
      const next = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: usable.length - 1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      const id = usable[(next + usable.length) % usable.length];
      select(id);
      buttons[id].focus();
    }

    for (const mod of MODULES) {
      const btn = doc.createElement("button");
      btn.type = "button";
      btn.className = "ws-tab";
      btn.id = `ws-tab-${mod.id}`;
      btn.setAttribute("role", "tab");
      btn.textContent = mod.label;
      opts.tabs.appendChild(btn);
      buttons[mod.id] = btn;
      if (mod.planned) {
        btn.disabled = true;
        btn.setAttribute("aria-disabled", "true");
        btn.title = PLANNED;
        const badge = doc.createElement("span");
        badge.className = "ws-planned";
        badge.textContent = "geplant";
        btn.appendChild(badge);
        continue;
      }
      btn.addEventListener("click", () => select(mod.id));
      btn.addEventListener("keydown", onKey);
      if (mod.id === "builder") continue;
      const panel = doc.createElement("section");
      panel.className = "ws-module";
      panel.id = `ws-module-${mod.id}`;
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", btn.id);
      panel.hidden = true;
      const stage = doc.createElement("div");
      stage.className = "ws-stage";
      panel.appendChild(stage);
      opts.modules.appendChild(panel);
      btn.setAttribute("aria-controls", panel.id);
      panels[mod.id] = panel;
      stages[mod.id] = makeStage(stage, mod.idle);
    }
    if (opts.layout && opts.layout.id) buttons.builder.setAttribute("aria-controls", opts.layout.id);

    function flush(id) {
      const msg = pending[id];
      if (!msg || !stages[id]) return;
      delete pending[id];
      stages[id].show(msg);
    }

    function hideBanner() {
      opts.banner.hidden = true;
      previous = null;
    }

    function unreadList() {
      return Object.entries(buttons)
        .filter(([, btn]) => btn.classList.contains("has-new"))
        .map(([id]) => id);
    }

    function notifyState() {
      opts.onStateChange?.({
        active,
        label: MODULE_LABELS[active] || active,
        unread: unreadList(),
      });
    }

    function select(id, keepBanner) {
      if (!panels[id]) return;
      active = id;
      for (const [key, btn] of Object.entries(buttons)) {
        const on = key === id;
        btn.setAttribute("aria-selected", String(on));
        btn.tabIndex = on ? 0 : -1;
        if (on) btn.classList.remove("has-new");
      }
      for (const [key, panel] of Object.entries(panels)) panel.hidden = key !== id;
      flush(id);
      if (opts.onSelect) opts.onSelect(id);
      if (!keepBanner) hideBanner();
      notifyState();
    }

    function announce(msg) {
      const id = msg.module;
      if (!stages[id]) return;
      if (!previous) previous = { open: opts.isBuilderOpen(), module: active };
      if (!opts.isBuilderOpen()) opts.openBuilder();
      select(id, true);
      opts.bannerText.textContent = `${msg.reason || "Trinity wechselt die Ansicht."} ${KEEP}`;
      opts.banner.hidden = false;
    }

    function back() {
      const prev = previous;
      hideBanner();
      if (!prev) return;
      select(prev.module);
      if (!prev.open) opts.closeBuilder();
    }

    function handle(msg) {
      if (!msg) return;
      if (msg.type === "projection") {
        const id = moduleFor(msg);
        if (!id) return;
        pending[id] = msg;
        const wasOpen = Boolean(opts.isBuilderOpen?.());
        if (!wasOpen && typeof opts.openSplit === "function") {
          opts.openSplit(id);
          select(id, true);
        } else if (id === active && wasOpen) {
          flush(id);
        } else {
          buttons[id].classList.add("has-new");
        }
        notifyState();
        const title = (msg.data && typeof msg.data === "object" && (msg.data.title || msg.data.name)) || msg.title || "";
        opts.onContent?.({
          moduleId: id,
          label: MODULE_LABELS[id] || id,
          title: String(title || MODULE_LABELS[id] || id),
          contentType: msg.content_type,
        });
      } else if (msg.type === "projection_clear") {
        for (const id of Object.keys(stages)) {
          delete pending[id];
          buttons[id].classList.remove("has-new");
          stages[id].clear();
        }
        notifyState();
      } else if (msg.type === "workspace_module") {
        announce(msg);
      }
    }

    opts.back.addEventListener("click", back);
    select("builder");
    return {
      handle,
      select,
      back,
      opened: () => flush(active),   // Build-Mode ging auf: Inhalt des offenen Moduls nachholen
      dismiss: hideBanner,           // Build-Mode ging zu: die Ankündigung ist erledigt
      active: () => active,
    };
  }

  return { MODULES, MODULE_LABELS, PLANNED, moduleFor, create };
});
