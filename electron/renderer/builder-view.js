// TrinityOS Builder — Zieldatei Block 8 (KERN). Zweiter Modus im
// Haupt-HUD-Fenster (index.html), kein eigenes BrowserWindow (siehe
// electron/main.js).
//
// 2026-09-23 — BLUEPRINT STATT 3D (Nutzer: "das 3D-Modell gehört nicht mehr in
// den Builder"): Trinitys Bausteine (graph_state vom Backend) erscheinen als
// flache Layout-Blöcke auf der gerasterten Canvas der Vorlage
// infos/dashboard-design/Build.dc.html, Verbindungen als SVG-Linien (aktive
// gestrichelt im Akzent und animiert — ersetzt die früheren 3D-Fluss-
// Partikel). Reines DOM/SVG — ForceGraph3D/three.js und damit jedes externe
// Skript sind entfernt (CSP script-src 'self'). Unverändert geblieben:
// graph_state-Live-Daten, Auswahl + Eigenschaften, Toggles (`toggle_node`),
// Positions-Speicherung (`save_node_position`, jetzt mit plane:"blueprint"),
// Undo/Redo, Zoom, Verschieben, Speichern + "Gespeichert vor X Min".
//
// Anordnung: Spalten nach Bucket (Agenten | Services | Modelle + Speicher),
// solange ein Block keine gespeicherte Blueprint-Position hat. Alte
// 3D-Koordinaten aus der ForceGraph3D-Zeit tragen kein plane-Feld und werden
// ignoriert (BuilderService.get_graph() reicht "plane" durch).
//
// Besitzt KEINE eigene WebSocket-Verbindung — app.js reicht `graph_state`/
// `builder_saved` über handleGraphState()/handleSaved() herein und gibt über
// setSender() die send()-Funktion der einen Verbindung des Fensters.
window.TrinityBuilder = (() => {
  const TYPE_LABEL = { agent: "Agent", service: "Service", model: "Modell", store: "Speicher" };
  const STATE_LABEL = { active: "aktiv", idle: "idle", error: "Fehler" };
  const BUCKETS = ["AGENTEN", "SERVICES", "MODELLE", "SPEICHER"];
  const PLANE = "blueprint";

  // Raster der Canvas: 24px fein / 120px grob (index.html .build-canvas) —
  // Blockmaße und Snap passen dazu.
  const BLOCK_W = 180;
  const BLOCK_H = 60;
  const GAP_X = 24;
  const GAP_Y = 24;
  const LANE_GAP = 72;
  const ORIGIN_X = 48;
  const ORIGIN_Y = 72;
  const LANE_LABEL_OFFSET = 26;
  const SNAP = 12;
  const ZOOM_STEP = 1.25;
  const MIN_ZOOM = 0.3;
  const MAX_ZOOM = 2.5;
  const RULER_STEP = 120;
  const SVG_NS = "http://www.w3.org/2000/svg";

  let latestNodesById = {};
  let latestRawNodes = [];
  let latestRawEdges = [];
  let selectedId = null;
  let sendFn = null;

  const positions = new Map(); // id -> {x, y} Weltkoordinaten der linken oberen Ecke
  const manual = new Set(); // Blöcke mit gespeicherter/gezogener Position
  const blocks = new Map(); // id -> Element
  const laneLabels = new Map(); // Text -> Element
  const view = { zoom: 1, x: 0, y: 0 };
  let drag = null;
  let panMode = false;
  let hasFitted = false;
  let linksFrame = 0;
  let lastSavedAt = null;
  let savePending = false;
  let saveError = false;
  let savedTimer = null;
  const history = { undo: [], redo: [] };

  const $ = (id) => document.getElementById(id);

  function setSender(fn) {
    sendFn = fn;
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  const snap = (v) => Math.round(v / SNAP) * SNAP;

  // ------------------------------------------------------------------
  // Anordnung
  // ------------------------------------------------------------------
  // Spalten-Layout nach Bucket. Jeder Block hat einen festen Platz in seiner
  // Spalte (auch wenn andere Blöcke manuell verschoben sind), damit nichts
  // nachrückt, sobald ein einzelner Block bewegt wird.
  function autoLayout(nodes) {
    const byBucket = Object.fromEntries(BUCKETS.map((b) => [b, []]));
    for (const node of nodes) (byBucket[node.bucket] || byBucket.SERVICES).push(node);
    const slots = new Map();
    const labels = [];
    let x = ORIGIN_X;

    const column = (bucketNodes, cols, startY, label) => {
      if (!bucketNodes.length) return 0;
      labels.push({ text: label, x, y: startY - LANE_LABEL_OFFSET });
      bucketNodes.forEach((node, i) => {
        const col = cols > 1 ? i % cols : 0;
        const row = cols > 1 ? Math.floor(i / cols) : i;
        slots.set(node.id, { x: x + col * (BLOCK_W + GAP_X), y: startY + row * (BLOCK_H + GAP_Y) });
      });
      return Math.ceil(bucketNodes.length / cols) * (BLOCK_H + GAP_Y);
    };

    if (column(byBucket.AGENTEN, 1, ORIGIN_Y, "Agenten")) x += BLOCK_W + LANE_GAP;
    const serviceCols = byBucket.SERVICES.length > 8 ? 2 : 1;
    if (column(byBucket.SERVICES, serviceCols, ORIGIN_Y, "Services")) {
      x += serviceCols * BLOCK_W + (serviceCols - 1) * GAP_X + LANE_GAP;
    }
    const modelsHeight = column(byBucket.MODELLE, 1, ORIGIN_Y, "Modelle");
    column(byBucket.SPEICHER, 1, ORIGIN_Y + modelsHeight + (modelsHeight ? LANE_GAP : 0), "Speicher");
    return { slots, labels };
  }

  function applyNodes(rawNodes) {
    const { slots, labels } = autoLayout(rawNodes);
    const seen = new Set();
    for (const node of rawNodes) {
      seen.add(node.id);
      if (drag && drag.kind === "block" && drag.id === node.id) continue; // gerade gezogen: nicht zurückspringen
      const saved = node.plane === PLANE && Number.isFinite(node.x) && Number.isFinite(node.y);
      if (saved) {
        positions.set(node.id, { x: node.x, y: node.y });
        manual.add(node.id);
      } else if (!manual.has(node.id) || !positions.has(node.id)) {
        positions.set(node.id, slots.get(node.id) || { x: ORIGIN_X, y: ORIGIN_Y });
      }
    }
    for (const id of [...positions.keys()]) if (!seen.has(id)) positions.delete(id);
    return labels;
  }

  // ------------------------------------------------------------------
  // Rendern
  // ------------------------------------------------------------------
  function renderLanes(labels) {
    const world = $("builder-world");
    const wanted = new Set(labels.map((l) => l.text));
    for (const [text, node] of laneLabels) {
      if (!wanted.has(text)) {
        node.remove();
        laneLabels.delete(text);
      }
    }
    for (const label of labels) {
      let node = laneLabels.get(label.text);
      if (!node) {
        node = el("div", "lo-lane", label.text);
        world.appendChild(node);
        laneLabels.set(label.text, node);
      }
      node.style.left = `${label.x}px`;
      node.style.top = `${label.y}px`;
    }
  }

  function blockClass(node) {
    const state = node.state || "idle";
    return `lo-block ${node.type || "service"} ${state}${node.id === selectedId ? " selected" : ""}`;
  }

  function renderBlock(node) {
    const world = $("builder-world");
    let block = blocks.get(node.id);
    if (!block) {
      block = el("div");
      block.dataset.id = node.id;
      block.tabIndex = 0;
      block.setAttribute("role", "button");
      block.appendChild(el("span", "lo-label"));
      block.appendChild(el("span", "lo-title"));
      block.addEventListener("keydown", (e) => onBlockKey(e, node.id));
      world.appendChild(block);
      blocks.set(node.id, block);
    }
    const state = node.state || "idle";
    const selected = node.id === selectedId;
    block.className = blockClass(node);
    if (drag && drag.kind === "block" && drag.id === node.id && drag.moved) block.classList.add("dragging");
    block.setAttribute("aria-pressed", selected ? "true" : "false");
    block.title = `${node.label} — ${TYPE_LABEL[node.type] || node.type || ""}, ${STATE_LABEL[state] || state}`;
    block.style.width = `${BLOCK_W}px`;
    block.style.height = `${BLOCK_H}px`;
    const pos = positions.get(node.id);
    block.style.left = `${pos.x}px`;
    block.style.top = `${pos.y}px`;

    const label = block.querySelector(".lo-label");
    clear(label);
    label.appendChild(el("span", `state-dot ${state}`));
    label.appendChild(document.createTextNode(`${TYPE_LABEL[node.type] || node.type || "Service"} · ${STATE_LABEL[state] || state}`));
    block.querySelector(".lo-title").textContent = node.label;

    block.querySelectorAll(".handle, .ai-badge").forEach((n) => n.remove());
    if (node.toggleable && !node.enabled) block.appendChild(el("span", "ai-badge off", "aus"));
    if (selected) {
      for (const corner of ["h-tl", "h-tr", "h-bl", "h-br"]) block.appendChild(el("span", `handle ${corner}`));
    }
  }

  function renderBlocks() {
    for (const node of latestRawNodes) renderBlock(node);
    for (const [id, block] of blocks) {
      if (!latestNodesById[id]) {
        block.remove();
        blocks.delete(id);
      }
    }
  }

  // Verbindungen docken an der zugewandten Blockseite an (nebeneinander:
  // links/rechts, übereinander: oben/unten). Mehrere Verbindungen auf
  // derselben Seite werden entlang der Seite verteilt — sortiert nach der
  // Lage des Gegenübers, damit sie sich nicht zu einem Bündel überlagern.
  const SIDE_DIR = { r: [1, 0], l: [-1, 0], b: [0, 1], t: [0, -1] };
  const centerOf = (p) => ({ x: p.x + BLOCK_W / 2, y: p.y + BLOCK_H / 2 });

  function facingSides(a, b) {
    const ca = centerOf(a);
    const cb = centerOf(b);
    if (Math.abs(cb.x - ca.x) >= BLOCK_W * 0.75) return cb.x > ca.x ? ["r", "l"] : ["l", "r"];
    return cb.y > ca.y ? ["b", "t"] : ["t", "b"];
  }

  function anchorOn(pos, side, t) {
    if (side === "r") return { x: pos.x + BLOCK_W, y: pos.y + BLOCK_H * t };
    if (side === "l") return { x: pos.x, y: pos.y + BLOCK_H * t };
    if (side === "b") return { x: pos.x + BLOCK_W * t, y: pos.y + BLOCK_H };
    return { x: pos.x + BLOCK_W * t, y: pos.y };
  }

  function curve(p1, s1, p2, s2) {
    const k = Math.max(28, Math.min(120, Math.hypot(p2.x - p1.x, p2.y - p1.y) / 2));
    const c1 = { x: p1.x + SIDE_DIR[s1][0] * k, y: p1.y + SIDE_DIR[s1][1] * k };
    const c2 = { x: p2.x + SIDE_DIR[s2][0] * k, y: p2.y + SIDE_DIR[s2][1] * k };
    return `M${p1.x} ${p1.y} C ${c1.x} ${c1.y}, ${c2.x} ${c2.y}, ${p2.x} ${p2.y}`;
  }

  // Liefert je Verbindung {d, p1, p2} mit verteilten Andockpunkten.
  function layoutLinks(edges) {
    const ends = new Map(); // "blockId:seite" -> [{key, other}]
    const plan = [];
    edges.forEach((edge, i) => {
      const a = positions.get(edge.from);
      const b = positions.get(edge.to);
      if (!a || !b) return;
      const [sa, sb] = facingSides(a, b);
      plan.push({ i, edge, a, b, sa, sb });
      for (const [id, side, other, key] of [[edge.from, sa, centerOf(b), `${i}:a`], [edge.to, sb, centerOf(a), `${i}:b`]]) {
        const group = `${id}:${side}`;
        if (!ends.has(group)) ends.set(group, []);
        ends.get(group).push({ key, side, other });
      }
    });
    const share = new Map();
    for (const list of ends.values()) {
      list.sort((u, v) => (u.side === "l" || u.side === "r" ? u.other.y - v.other.y : u.other.x - v.other.x));
      list.forEach((end, idx) => share.set(end.key, list.length === 1 ? 0.5 : 0.2 + (0.6 * idx) / (list.length - 1)));
    }
    return plan.map(({ i, edge, a, b, sa, sb }) => {
      const p1 = anchorOn(a, sa, share.get(`${i}:a`));
      const p2 = anchorOn(b, sb, share.get(`${i}:b`));
      return { edge, d: curve(p1, sa, p2, sb), p1: [p1.x, p1.y], p2: [p2.x, p2.y] };
    });
  }

  function renderLinks() {
    linksFrame = 0;
    const svg = $("builder-links");
    if (!svg) return;
    clear(svg);
    for (const { edge, d, p1, p2 } of layoutLinks(latestRawEdges)) {
      const path = document.createElementNS(SVG_NS, "path");
      const hot = selectedId && (edge.from === selectedId || edge.to === selectedId);
      path.setAttribute("d", d);
      path.setAttribute("class", `bp-link${edge.state === "active" ? " active" : ""}${edge.state === "error" ? " error" : ""}${hot ? " hot" : ""}`);
      svg.appendChild(path);
      if (edge.state === "active" || hot) {
        for (const [cx, cy] of [p1, p2]) {
          const dot = document.createElementNS(SVG_NS, "circle");
          dot.setAttribute("cx", cx);
          dot.setAttribute("cy", cy);
          dot.setAttribute("r", "3");
          dot.setAttribute("class", "bp-end");
          svg.appendChild(dot);
        }
      }
    }
  }

  function scheduleLinks() {
    if (!linksFrame) linksFrame = requestAnimationFrame(renderLinks);
  }

  function render() {
    renderBlocks();
    renderLinks();
  }

  // ------------------------------------------------------------------
  // Ansicht: Verschieben/Zoomen, Lineal
  // ------------------------------------------------------------------
  function applyView() {
    const world = $("builder-world");
    const canvas = $("builder-canvas");
    if (!world || !canvas) return;
    world.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.zoom})`;
    canvas.style.setProperty("--bp-zoom", String(view.zoom));
    canvas.style.setProperty("--bp-x", `${view.x}px`);
    canvas.style.setProperty("--bp-y", `${view.y}px`);
    const label = $("tb-zoom-reset");
    if (label) label.textContent = `${Math.round(view.zoom * 100)}%`;
    renderRuler();
  }

  function renderRuler() {
    const ruler = $("builder-ruler");
    const canvas = $("builder-canvas");
    if (!ruler || !canvas) return;
    clear(ruler);
    const step = RULER_STEP * view.zoom;
    if (step < 28) return; // zu dicht, um lesbar zu sein
    const first = Math.ceil(-view.x / step);
    for (let k = first; view.x + k * step < canvas.clientWidth - 24; k += 1) {
      const mark = el("span", null, k * RULER_STEP);
      mark.style.left = `${view.x + k * step + 4}px`;
      ruler.appendChild(mark);
    }
  }

  function zoomAt(sx, sy, factor) {
    const zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, view.zoom * factor));
    const k = zoom / view.zoom;
    view.x = sx - (sx - view.x) * k;
    view.y = sy - (sy - view.y) * k;
    view.zoom = zoom;
    applyView();
  }

  function zoomBy(factor) {
    const net = $("builder-network");
    zoomAt(net.clientWidth / 2, net.clientHeight / 2, factor);
  }

  function contentBounds() {
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const pos of positions.values()) {
      minX = Math.min(minX, pos.x);
      minY = Math.min(minY, pos.y);
      maxX = Math.max(maxX, pos.x + BLOCK_W);
      maxY = Math.max(maxY, pos.y + BLOCK_H);
    }
    for (const node of laneLabels.values()) {
      minY = Math.min(minY, parseFloat(node.style.top) || 0);
    }
    return Number.isFinite(minX) ? { minX, minY, maxX, maxY } : null;
  }

  // "Einpassen": alle Blöcke sichtbar, höchstens 125 % (sonst wirken wenige
  // Blöcke riesig).
  function fitView() {
    const net = $("builder-network");
    const b = contentBounds();
    if (!net || !b || !net.clientWidth) return;
    const pad = 48;
    const zoom = Math.min(1.25, Math.max(MIN_ZOOM, Math.min(
      (net.clientWidth - pad * 2) / (b.maxX - b.minX),
      (net.clientHeight - pad * 2) / (b.maxY - b.minY),
    )));
    view.zoom = zoom;
    view.x = (net.clientWidth - (b.maxX - b.minX) * zoom) / 2 - b.minX * zoom;
    view.y = (net.clientHeight - (b.maxY - b.minY) * zoom) / 2 - b.minY * zoom;
    applyView();
  }

  function ensureVisible(id) {
    const pos = positions.get(id);
    const net = $("builder-network");
    if (!pos || !net) return;
    const left = view.x + pos.x * view.zoom;
    const top = view.y + pos.y * view.zoom;
    const right = left + BLOCK_W * view.zoom;
    const bottom = top + BLOCK_H * view.zoom;
    if (left >= 24 && top >= 24 && right <= net.clientWidth - 24 && bottom <= net.clientHeight - 24) return;
    view.x = net.clientWidth / 2 - (pos.x + BLOCK_W / 2) * view.zoom;
    view.y = net.clientHeight / 2 - (pos.y + BLOCK_H / 2) * view.zoom;
    applyView();
  }

  // ------------------------------------------------------------------
  // Maus/Tastatur auf der Canvas
  // ------------------------------------------------------------------
  function bindCanvas() {
    const net = $("builder-network");
    if (!net) return;

    net.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 && e.button !== 1) return;
      const block = e.target.closest(".lo-block");
      const id = block ? block.dataset.id : null;
      net.setPointerCapture(e.pointerId);
      if (id && !panMode && e.button === 0) {
        drag = { kind: "block", id, sx: e.clientX, sy: e.clientY, from: { ...positions.get(id) }, moved: false };
      } else {
        drag = { kind: "pan", sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y, moved: false, id };
      }
    });

    net.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.sx;
      const dy = e.clientY - drag.sy;
      if (!drag.moved && Math.hypot(dx, dy) < 4) return;
      drag.moved = true;
      if (drag.kind === "block") {
        const pos = { x: snap(drag.from.x + dx / view.zoom), y: snap(drag.from.y + dy / view.zoom) };
        positions.set(drag.id, pos);
        const block = blocks.get(drag.id);
        if (block) {
          block.style.left = `${pos.x}px`;
          block.style.top = `${pos.y}px`;
          block.classList.add("dragging");
        }
        scheduleLinks();
      } else {
        view.x = drag.vx + dx;
        view.y = drag.vy + dy;
        net.classList.add("panning");
        applyView();
      }
    });

    const finish = (e) => {
      if (!drag) return;
      const done = drag;
      drag = null;
      net.classList.remove("panning");
      if (net.hasPointerCapture?.(e.pointerId)) net.releasePointerCapture(e.pointerId);
      if (done.kind === "block") {
        blocks.get(done.id)?.classList.remove("dragging");
        if (!done.moved) {
          selectNode(done.id);
          return;
        }
        const to = { ...positions.get(done.id) };
        if (to.x !== done.from.x || to.y !== done.from.y) {
          history.undo.push({ id: done.id, from: done.from, to });
          history.redo.length = 0;
          manual.add(done.id);
          savePositions({ [done.id]: blueprintPos(to) });
          updateToolbar();
          if (done.id === selectedId) renderInspector(latestNodesById[done.id]);
        }
        return;
      }
      if (!done.moved) selectNode(done.id || null);
    };
    net.addEventListener("pointerup", finish);
    net.addEventListener("pointercancel", finish);

    net.addEventListener("wheel", (e) => {
      e.preventDefault();
      const rect = net.getBoundingClientRect();
      zoomAt(e.clientX - rect.left, e.clientY - rect.top, e.deltaY < 0 ? 1.1 : 1 / 1.1);
    }, { passive: false });
  }

  // Tastatur: Enter/Leertaste wählt aus, Pfeiltasten schieben den
  // ausgewählten Block um ein Rasterfeld (Umschalt: vier Felder).
  function onBlockKey(e, id) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      selectNode(id);
      return;
    }
    const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (!arrows[e.key] || id !== selectedId) return;
    e.preventDefault();
    const step = SNAP * (e.shiftKey ? 4 : 1);
    const from = { ...positions.get(id) };
    const to = { x: from.x + arrows[e.key][0] * step, y: from.y + arrows[e.key][1] * step };
    history.undo.push({ id, from, to });
    history.redo.length = 0;
    moveBlock(id, to);
    updateToolbar();
  }

  // ------------------------------------------------------------------
  // Toolbar: Undo/Redo, Zoom, Verschieben, Speichern
  // ------------------------------------------------------------------
  const blueprintPos = (pos) => ({ x: pos.x, y: pos.y, plane: PLANE });

  function moveBlock(id, pos) {
    if (!positions.has(id)) return;
    positions.set(id, { x: pos.x, y: pos.y });
    manual.add(id);
    const node = latestNodesById[id];
    if (node) renderBlock(node);
    scheduleLinks();
    savePositions({ [id]: blueprintPos(pos) });
    if (id === selectedId) renderInspector(node);
  }

  function undo() {
    const step = history.undo.pop();
    if (!step) return;
    moveBlock(step.id, step.from);
    history.redo.push(step);
    updateToolbar();
  }

  function redo() {
    const step = history.redo.pop();
    if (!step) return;
    moveBlock(step.id, step.to);
    history.undo.push(step);
    updateToolbar();
  }

  // Verschieben-Werkzeug: Ziehen bewegt immer die Ansicht, auch über einem
  // Block (ohne Werkzeug verschiebt Ziehen auf einem Block den Block).
  function setPanMode(on) {
    panMode = on;
    $("builder-network")?.classList.toggle("hand", on);
    const button = $("tb-pan");
    if (button) {
      button.classList.toggle("tb-active", on);
      button.setAttribute("aria-pressed", on ? "true" : "false");
    }
  }

  function savePositions(payload) {
    if (!payload || !Object.keys(payload).length) return;
    savePending = true;
    saveError = false;
    renderSavedLabel();
    sendFn?.({ type: "save_node_position", positions: payload });
  }

  // Speichern-Knopf: das aktuelle Layout aller Blöcke festhalten.
  function saveLayout() {
    const payload = {};
    for (const [id, pos] of positions) {
      payload[id] = blueprintPos(pos);
      manual.add(id);
    }
    savePositions(payload);
    if (selectedId) renderInspector(latestNodesById[selectedId]);
  }

  function relativeTime(ms) {
    const seconds = (Date.now() - ms) / 1000;
    if (seconds < 60) return "gerade eben";
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return `vor ${minutes} Min`;
    const hours = Math.floor(minutes / 60);
    if (hours < 24) return `vor ${hours} Std`;
    return new Date(ms).toLocaleDateString("de-DE");
  }

  function renderSavedLabel() {
    const label = $("tb-saved");
    if (!label) return;
    label.classList.toggle("err", saveError);
    if (savePending) label.textContent = "Speichere …";
    else if (saveError) label.textContent = "Speichern fehlgeschlagen";
    else if (lastSavedAt) label.textContent = `Gespeichert ${relativeTime(lastSavedAt)}`;
    else label.textContent = "Noch nicht gespeichert";
  }

  function updateToolbar() {
    const undoBtn = $("tb-undo");
    const redoBtn = $("tb-redo");
    if (undoBtn) undoBtn.disabled = history.undo.length === 0;
    if (redoBtn) redoBtn.disabled = history.redo.length === 0;
  }

  function bindToolbar() {
    $("tb-undo")?.addEventListener("click", undo);
    $("tb-redo")?.addEventListener("click", redo);
    $("tb-zoom-in")?.addEventListener("click", () => zoomBy(ZOOM_STEP));
    $("tb-zoom-out")?.addEventListener("click", () => zoomBy(1 / ZOOM_STEP));
    $("tb-zoom-reset")?.addEventListener("click", fitView);
    $("tb-pan")?.addEventListener("click", () => setPanMode(!panMode));
    $("tb-save")?.addEventListener("click", saveLayout);
    document.addEventListener("keydown", (e) => {
      if (!isOpen() || !(e.ctrlKey || e.metaKey)) return;
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const key = e.key.toLowerCase();
      if (key === "z" && !e.shiftKey) {
        e.preventDefault();
        undo();
      } else if (key === "y" || (key === "z" && e.shiftKey)) {
        e.preventDefault();
        redo();
      } else if (key === "s") {
        e.preventDefault();
        saveLayout();
      }
    });
    const canvas = $("builder-canvas");
    if (canvas && typeof ResizeObserver === "function") new ResizeObserver(renderRuler).observe(canvas);
    updateToolbar();
    renderSavedLabel();
  }

  // ------------------------------------------------------------------
  // Bibliothek (links) + Eigenschaften (rechts) — Zieldatei 8.2.9
  // ------------------------------------------------------------------
  function renderSidebar() {
    const sidebar = $("builder-sidebar");
    clear(sidebar);
    const nodes = Object.values(latestNodesById);
    const head = el("div", "lib-head");
    head.appendChild(el("span", "panel-title", "Bibliothek"));
    head.appendChild(el("span", "lib-count", `${nodes.length} Elemente`));
    sidebar.appendChild(head);
    for (const bucket of BUCKETS) {
      const inBucket = nodes.filter((n) => n.bucket === bucket);
      if (inBucket.length === 0) continue;
      sidebar.appendChild(el("div", "lib-bucket", bucket));
      for (const node of inBucket) {
        const state = node.state || "idle";
        const item = el("div", `lib-item ${state}${node.id === selectedId ? " selected" : ""}`);
        item.tabIndex = 0;
        item.setAttribute("role", "button");
        item.setAttribute("aria-pressed", node.id === selectedId ? "true" : "false");
        item.appendChild(el("span", `lib-dot ${node.type || "service"}`));
        item.appendChild(el("span", "lib-label", node.label));
        item.appendChild(el("span", "lib-meta", STATE_LABEL[state] || state));
        item.title = node.label;
        item.addEventListener("click", () => selectNode(node.id, { reveal: true }));
        item.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            selectNode(node.id, { reveal: true });
          }
        });
        sidebar.appendChild(item);
      }
    }
  }

  function row(key, value, dotState) {
    const r = el("div", "insp-row");
    r.appendChild(el("span", "insp-k", key));
    const v = el("span", "insp-v");
    if (dotState) v.appendChild(el("span", `state-dot ${dotState}`));
    v.appendChild(document.createTextNode(String(value)));
    r.appendChild(v);
    return r;
  }

  function field(key, value) {
    const f = el("div", "insp-field");
    f.appendChild(el("span", "insp-field-k", key));
    const num = el("span", "insp-num", value);
    num.title = String(value);
    f.appendChild(num);
    return f;
  }

  function renderInspector(node) {
    const panel = $("builder-inspector");
    const body = $("builder-inspector-body");
    if (!panel || !body) return;
    clear(body);
    if (!node) {
      panel.classList.add("empty");
      body.appendChild(el("div", "insp-empty", "Block auf der Canvas oder in der Bibliothek auswählen."));
      return;
    }
    panel.classList.remove("empty");
    const state = node.state || "idle";
    body.appendChild(row("Element", node.label));
    body.appendChild(row("Typ", TYPE_LABEL[node.type] || node.type || "—"));
    body.appendChild(row("Status", STATE_LABEL[state] || state, state));

    // Werte-Grid wie in der Vorlage: X/Y/B/H des Blocks auf dem Blueprint.
    const pos = positions.get(node.id) || { x: 0, y: 0 };
    const grid = el("div", "insp-grid");
    grid.appendChild(field("X", Math.round(pos.x)));
    grid.appendChild(field("Y", Math.round(pos.y)));
    grid.appendChild(field("B", BLOCK_W));
    grid.appendChild(field("H", BLOCK_H));
    body.appendChild(grid);

    const links = latestRawEdges.filter((e) => e.from === node.id || e.to === node.id).length;
    const details = el("div", "insp-config");
    details.appendChild(row("Verbindungen", links));
    for (const [key, value] of node.config || []) details.appendChild(row(key, value));
    if (node.meta) details.appendChild(row("Info", node.meta));
    details.appendChild(row("Quelle", manual.has(node.id) ? "builder_graph.json" : "automatisch"));
    body.appendChild(details);

    const hint = node.toggleable
      ? "Lässt sich hier an- und abschalten — Trinity bestätigt die Änderung per Sprache."
      : manual.has(node.id)
        ? "Position gespeichert — Block ziehen verschiebt ihn, Strg+Z macht es rückgängig."
        : "Automatisch in seiner Spalte angeordnet — Block ziehen legt die Position fest.";
    body.appendChild(el("div", "insp-note", hint));

    if (node.toggleable) {
      const btn = el("button", node.enabled ? "" : "off");
      btn.id = "inspector-toggle-btn";
      btn.type = "button";
      btn.appendChild(el("span", `state-dot ${node.enabled ? "active" : ""}`));
      btn.appendChild(document.createTextNode(node.enabled ? "Deaktivieren" : "Aktivieren"));
      btn.addEventListener("click", () => {
        sendFn?.({ type: "toggle_node", node_id: node.id });
      });
      body.appendChild(btn);
    }

    if (node.log && node.log.length > 0) {
      const log = el("div", "insp-log");
      log.appendChild(el("span", "panel-title", "Letzte Ereignisse"));
      for (const entry of node.log) log.appendChild(el("div", "log-line", entry.text));
      body.appendChild(log);
    }
  }

  function selectNode(id, options = {}) {
    selectedId = id || null;
    renderSidebar();
    renderInspector(selectedId ? latestNodesById[selectedId] : null);
    render();
    if (selectedId && options.reveal) ensureVisible(selectedId);
    if (selectedId) {
      // Builder Projection System (2026-10-29): der angeklickte Knoten erscheint im Workspace
      // (Statistik des Dienstes, Vault-Notiz, …) — ist kein Workspace offen, meldet das Backend einen Fehler.
      const node = latestNodesById[selectedId] || {};
      sendFn?.({ type: "project_node", node_id: selectedId, node_type: node.type || "", label: node.label || "" });
    }
  }

  // ------------------------------------------------------------------
  // Öffentliche API
  // ------------------------------------------------------------------
  function handleGraphState(data) {
    latestRawNodes = data.nodes || [];
    latestRawEdges = data.edges || [];
    latestNodesById = {};
    for (const n of latestRawNodes) latestNodesById[n.id] = n;
    if (data.saved_at && !savePending) {
      const saved = Date.parse(data.saved_at);
      if (Number.isFinite(saved) && (!lastSavedAt || saved > lastSavedAt)) lastSavedAt = saved;
      renderSavedLabel();
    }
    const labels = applyNodes(latestRawNodes);
    renderLanes(labels);
    render();
    renderSidebar();
    if (selectedId) renderInspector(latestNodesById[selectedId] || null);
    // Erster echter Snapshot nach dem Öffnen: einmalig einpassen.
    if (isOpen() && !hasFitted && latestRawNodes.length > 0) {
      hasFitted = true;
      fitView();
    }
  }

  // Bestätigung vom Backend auf `save_node_position` (main.py).
  function handleSaved(data) {
    savePending = false;
    saveError = !data.ok;
    if (data.ok) {
      const saved = Date.parse(data.saved_at || "");
      lastSavedAt = Number.isFinite(saved) ? saved : Date.now();
    }
    renderSavedLabel();
  }

  function show() {
    $("panel").classList.add("builder-active");
    $("builder-view").hidden = false;
    // Erst nach dem Sichtbarwerden hat die Canvas eine echte Größe zum Einpassen.
    requestAnimationFrame(() => {
      if (latestRawNodes.length > 0) {
        hasFitted = true;
        fitView();
      } else {
        applyView();
      }
    });
    clearInterval(savedTimer);
    savedTimer = setInterval(renderSavedLabel, 30000);
  }

  function hide() {
    $("panel").classList.remove("builder-active");
    hasFitted = false; // nächstes Öffnen passt wieder frisch ein
    clearInterval(savedTimer);
    savedTimer = null;
    setTimeout(() => {
      const viewEl = $("builder-view");
      if (viewEl) viewEl.hidden = true;
    }, 650); // nach der 600ms CSS-Transition (index.html)
  }

  function isOpen() {
    return $("panel")?.classList.contains("builder-active") ?? false;
  }

  bindCanvas();
  bindToolbar();

  return { setSender, handleGraphState, handleSaved, show, hide, isOpen, fitView };
})();
