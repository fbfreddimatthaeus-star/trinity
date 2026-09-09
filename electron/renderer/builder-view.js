// TrinityOS Builder — Zieldatei Block 8 (KERN). Zweiter Modus im
// Haupt-HUD-Fenster (index.html), kein eigenes BrowserWindow mehr (siehe
// electron/main.js — die alte trinity-builder.js ist entfernt). Nutzt
// vis-network (CDN, siehe index.html CSP) statt des alten Three.js-Graphen.
//
// Besitzt KEINE eigene WebSocket-Verbindung — app.js besitzt die eine
// Verbindung des Fensters und reicht `graph_state`-Nachrichten über
// handleGraphState() hier rein bzw. lässt sich über setSender() eine
// send()-Funktion geben, damit Toggle-Klicks/Positions-Speicherungen über
// dieselbe Verbindung rausgehen (kein zweiter Socket für dasselbe Fenster).
window.TrinityBuilder = (() => {
  const NODE_STYLE = {
    agent: { shape: "hexagon", color: "#00d4ff" },
    service: { shape: "dot", color: "#0088cc" },
    model: { shape: "triangle", color: "#9184d9" },
    store: { shape: "square", color: "#7fd6a8" },
  };
  const BUCKETS = ["AGENTEN", "SERVICES", "MODELLE", "SPEICHER"];

  let network = null;
  let nodesDataSet = null;
  let edgesDataSet = null;
  let latestNodesById = {};
  let selectedId = null;
  let sendFn = null;
  let flowTimer = null;
  let flowPhase = 0;

  function setSender(fn) {
    sendFn = fn;
  }

  // ------------------------------------------------------------------
  // vis-network Setup (Zieldatei 8.2.5/8.2.6)
  // ------------------------------------------------------------------
  function ensureNetwork() {
    if (network) return;
    nodesDataSet = new vis.DataSet([]);
    edgesDataSet = new vis.DataSet([]);
    const container = document.getElementById("builder-network");

    network = new vis.Network(
      container,
      { nodes: nodesDataSet, edges: edgesDataSet },
      {
        autoResize: true,
        physics: { stabilization: { iterations: 150 } },
        interaction: { hover: true, dragNodes: true },
        nodes: {
          font: { color: "#cdf4ff", face: "Rajdhani, Segoe UI, sans-serif", size: 13 },
          borderWidth: 2,
        },
        edges: {
          smooth: { type: "continuous" },
          color: { color: "rgba(255,255,255,0.12)", highlight: "#00d4ff" },
        },
      }
    );

    // Physik stoppen sobald der Graph sich gesetzt hat (Zieldatei 8.2.8:
    // "per Drag & Drop positionierbar" heißt STABIL positionierbar, nicht
    // dauerhaft weiterschwingend). Ziehen einzelner Nodes funktioniert
    // trotzdem weiter (interaction.dragNodes bleibt an).
    network.once("stabilizationIterationsDone", () => {
      network.setOptions({ physics: false });
    });

    network.on("click", (params) => {
      if (params.nodes.length > 0) selectNode(params.nodes[0]);
    });

    // Zieldatei 8.2.8: Drag&Drop-Position nach main.py (BuilderService)
    // persistieren, damit ein Neustart das Layout nicht vergisst.
    network.on("dragEnd", (params) => {
      if (params.nodes.length === 0) return;
      const positions = network.getPositions(params.nodes);
      const payload = {};
      for (const id of params.nodes) {
        payload[id] = { x: positions[id].x, y: positions[id].y };
      }
      sendFn?.({ type: "save_node_position", positions: payload });
    });

    // Zieldatei 8.2.7 "Fluss-Animation für aktive Connections" — vis-network
    // hat keine eingebaute Partikel-Animation; Standard-Ansatz dafür ist ein
    // afterDrawing-Hook, der einen kleinen, entlang der Kante wandernden
    // Punkt direkt auf den bereits transformierten Canvas-Kontext zeichnet.
    network.on("afterDrawing", (ctx) => drawFlowParticles(ctx));
    flowTimer = setInterval(() => {
      flowPhase = (flowPhase + 0.02) % 1;
      network?.redraw();
    }, 50);
  }

  function drawFlowParticles(ctx) {
    if (!network) return;
    const activeEdges = edgesDataSet.get({ filter: (e) => e.trinityActive });
    for (const edge of activeEdges) {
      const positions = network.getPositions([edge.from, edge.to]);
      const from = positions[edge.from];
      const to = positions[edge.to];
      if (!from || !to) continue;
      const x = from.x + (to.x - from.x) * flowPhase;
      const y = from.y + (to.y - from.y) * flowPhase;
      ctx.beginPath();
      ctx.arc(x, y, 4, 0, 2 * Math.PI);
      ctx.fillStyle = "#00d4ff";
      ctx.shadowColor = "#00d4ff";
      ctx.shadowBlur = 10;
      ctx.fill();
      ctx.shadowBlur = 0;
    }
  }

  function updateNetwork(nodes, edges) {
    const visNodes = nodes.map((n) => {
      const style = NODE_STYLE[n.type] || NODE_STYLE.service;
      const hasPos = typeof n.x === "number" && typeof n.y === "number";
      const node = {
        id: n.id,
        label: n.label,
        shape: style.shape,
        color: {
          background: style.color,
          border: n.state === "error" ? "#ff4d4d" : style.color,
          highlight: { background: style.color, border: "#ffffff" },
        },
        borderWidth: n.state === "error" ? 3 : 2,
        opacity: n.state === "idle" ? 0.45 : 1,
      };
      if (hasPos) {
        node.x = n.x;
        node.y = n.y;
        node.fixed = { x: true, y: true };
      }
      return node;
    });

    const visEdges = edges.map((e) => ({
      id: `${e.from}->${e.to}`,
      from: e.from,
      to: e.to,
      trinityActive: e.state === "active",
      color: { color: e.state === "active" ? "rgba(0,212,255,0.5)" : "rgba(255,255,255,0.1)" },
      width: e.state === "active" ? 2.5 : 1,
      dashes: e.state === "error",
    }));

    nodesDataSet.update(visNodes);
    edgesDataSet.update(visEdges);

    const liveNodeIds = new Set(nodes.map((n) => n.id));
    for (const existing of nodesDataSet.get()) {
      if (!liveNodeIds.has(existing.id)) nodesDataSet.remove(existing.id);
    }
    const liveEdgeIds = new Set(visEdges.map((e) => e.id));
    for (const existing of edgesDataSet.get()) {
      if (!liveEdgeIds.has(existing.id)) edgesDataSet.remove(existing.id);
    }
  }

  // ------------------------------------------------------------------
  // Sidebar (links) + Inspector (rechts) — Zieldatei 8.2.9
  // ------------------------------------------------------------------
  function renderSidebar() {
    const el = document.getElementById("builder-sidebar");
    el.innerHTML = "";
    const nodes = Object.values(latestNodesById);
    for (const bucket of BUCKETS) {
      const inBucket = nodes.filter((n) => n.bucket === bucket);
      if (inBucket.length === 0) continue;

      const heading = document.createElement("div");
      heading.className = "lib-bucket";
      heading.textContent = bucket;
      el.appendChild(heading);

      for (const node of inBucket) {
        const item = document.createElement("div");
        item.className = "lib-item" + (node.id === selectedId ? " selected" : "");

        const dot = document.createElement("span");
        dot.className = "lib-dot " + (node.state || "idle");
        item.appendChild(dot);

        const label = document.createElement("span");
        label.textContent = node.label;
        item.appendChild(label);

        item.addEventListener("click", () => selectNode(node.id));
        el.appendChild(item);
      }
    }
  }

  function renderInspector(node) {
    const el = document.getElementById("builder-inspector");
    if (!node) {
      el.classList.add("empty");
      el.textContent = "Knoten auswählen …";
      return;
    }
    el.classList.remove("empty");
    el.innerHTML = "";

    const label = document.createElement("div");
    label.id = "inspector-label";
    label.textContent = node.label;
    el.appendChild(label);

    const state = document.createElement("div");
    state.id = "inspector-state";
    state.textContent = `${(node.state || "idle").toUpperCase()} · ${node.meta || ""}`;
    el.appendChild(state);

    if (node.config && node.config.length > 0) {
      const table = document.createElement("table");
      table.id = "inspector-config";
      for (const [key, value] of node.config) {
        const row = document.createElement("tr");
        const keyCell = document.createElement("td");
        keyCell.textContent = key;
        const valCell = document.createElement("td");
        valCell.textContent = String(value);
        row.appendChild(keyCell);
        row.appendChild(valCell);
        table.appendChild(row);
      }
      el.appendChild(table);
    }

    if (node.toggleable) {
      const btn = document.createElement("button");
      btn.id = "inspector-toggle-btn";
      btn.textContent = node.enabled ? "DEAKTIVIEREN" : "AKTIVIEREN";
      btn.addEventListener("click", () => {
        sendFn?.({ type: "toggle_node", node_id: node.id });
      });
      el.appendChild(btn);
    }

    if (node.log && node.log.length > 0) {
      const logTitle = document.createElement("div");
      logTitle.id = "inspector-log-title";
      logTitle.textContent = "LETZTE EREIGNISSE";
      el.appendChild(logTitle);
      for (const entry of node.log) {
        const line = document.createElement("div");
        line.className = "log-line";
        line.textContent = entry.text;
        el.appendChild(line);
      }
    }
  }

  function selectNode(id) {
    selectedId = id;
    renderSidebar();
    renderInspector(latestNodesById[id]);
    network?.selectNodes([id]);
  }

  // ------------------------------------------------------------------
  // Öffentliche API
  // ------------------------------------------------------------------
  let hasFittedOnce = false;

  function handleGraphState(data) {
    latestNodesById = {};
    for (const n of data.nodes || []) latestNodesById[n.id] = n;
    renderSidebar();
    if (selectedId) renderInspector(latestNodesById[selectedId] || null);
    if (network) {
      updateNetwork(data.nodes || [], data.edges || []);
      // Erster echter Snapshot nach dem Öffnen (siehe show() — dessen
      // eigener fit()-Aufruf feuert zeitbasiert und kann die Daten knapp
      // verpassen, real beobachtet direkt nach einem Reload/Neustart) —
      // hier zusätzlich einmalig zoomen, sobald wirklich Nodes da sind.
      if (!hasFittedOnce && (data.nodes || []).length > 0) {
        hasFittedOnce = true;
        network.fit();
      }
    }
  }

  function show() {
    ensureNetwork();
    document.getElementById("panel").classList.add("builder-active");
    document.getElementById("builder-view").hidden = false;
    setTimeout(() => network?.fit(), 650);
  }

  function hide() {
    document.getElementById("panel").classList.remove("builder-active");
    hasFittedOnce = false; // nächstes Öffnen soll wieder frisch einpassen
    setTimeout(() => {
      const el = document.getElementById("builder-view");
      if (el) el.hidden = true;
    }, 650); // nach der 600ms CSS-Transition (index.html), kein hartes Abschneiden
  }

  function isOpen() {
    return document.getElementById("panel")?.classList.contains("builder-active") ?? false;
  }

  // Das ✕ im Builder ruft absichtlich NICHT direkt hide() auf — app.js
  // besitzt die komplette Öffnen/Schließen-Orchestrierung (Fenstergröße +
  // WS-'builder_mode'-Meldung + diese Anzeige), damit alle vier Auslöser
  // (Link, ✕, Win+B, Sprache/Chat) exakt denselben Pfad nehmen. Siehe
  // app.js closeBuilderMode(), dort registriert.
  function onCloseButtonClick(handler) {
    document.getElementById("builder-close-btn")?.addEventListener("click", handler);
  }

  return { setSender, handleGraphState, show, hide, isOpen, onCloseButtonClick };
})();
