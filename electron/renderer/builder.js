(() => {
  const WS_URL = "ws://localhost:8765";

  const libraryEl = document.getElementById("builder-library");
  const inspectorEl = document.getElementById("builder-inspector");
  const closeBtn = document.getElementById("close-btn");
  const viewToggleBtn = document.getElementById("view-toggle-btn");

  closeBtn.addEventListener("click", () => window.close());

  // Zieldatei Block 4 (GATE) "Memory-Graph sichtbar": zwei getrennte
  // Graphen (Services aus graph_state, Vault-Struktur aus vault_graph,
  // siehe backend/services/graph_state_service.py), umschaltbar per
  // Button statt vermischt in einer Ansicht — die Bucket-Spalten-Layouts
  // in builder3d.js sind für die beiden Fälle bewusst getrennt.
  let currentView = "services"; // "services" | "vault"
  const snapshots = {
    services: { nodes: [], edges: [] },
    vault: { nodes: [], edges: [] },
  };
  let selectedId = null;

  function currentSnapshot() {
    return snapshots[currentView];
  }

  function rerenderCurrentView() {
    const snap = currentSnapshot();
    renderLibrary(snap.nodes);
    window.TrinityBuilder3D?.render(snap.nodes, snap.edges, selectedId);
    renderInspector(snap.nodes.find((n) => n.id === selectedId));
  }

  viewToggleBtn.addEventListener("click", () => {
    currentView = currentView === "services" ? "vault" : "services";
    viewToggleBtn.textContent = currentView === "services" ? "Memory anzeigen" : "Services anzeigen";
    selectedId = null; // Node-IDs zwischen beiden Graphen sind nicht identisch
    rerenderCurrentView();
  });

  // ------------------------------------------------------------------
  // 3D-Graph (renderer/builder3d.js, unverändert aus dem alten Commit
  // übernommen — reiner Three.js-Code, kennt weder WS noch Backend).
  // ------------------------------------------------------------------
  function selectNode(id) {
    selectedId = id;
    const snap = currentSnapshot();
    renderLibrary(snap.nodes);
    renderInspector(snap.nodes.find((n) => n.id === id));
    window.TrinityBuilder3D?.setSelected(id);
  }

  window.TrinityBuilder3D.init({ onSelect: selectNode });
  window.TrinityBuilder3D.setActive(true);
  window.TrinityBuilder3D.resize();

  // ------------------------------------------------------------------
  // Node-Liste links, nach Bucket gruppiert
  // ------------------------------------------------------------------
  function renderLibrary(nodes) {
    libraryEl.innerHTML = "";
    const buckets = currentView === "vault"
      ? ["VAULT"]
      : ["AGENTEN", "SERVICES", "MODELLE", "MCPs", "SPEICHER"];
    for (const bucket of buckets) {
      const inBucket = nodes.filter((n) => n.bucket === bucket);
      if (inBucket.length === 0) continue;

      const heading = document.createElement("div");
      heading.className = "lib-bucket";
      heading.textContent = bucket;
      libraryEl.appendChild(heading);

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
        libraryEl.appendChild(item);
      }
    }
  }

  // ------------------------------------------------------------------
  // Inspector rechts — Details des selektierten Knotens
  // ------------------------------------------------------------------
  function renderInspector(node) {
    if (!node) {
      inspectorEl.classList.add("empty");
      inspectorEl.textContent = "Knoten auswählen …";
      return;
    }
    inspectorEl.classList.remove("empty");
    inspectorEl.innerHTML = "";

    const label = document.createElement("div");
    label.id = "inspector-label";
    label.textContent = node.label;
    inspectorEl.appendChild(label);

    const state = document.createElement("div");
    state.id = "inspector-state";
    state.textContent = `${(node.state || "idle").toUpperCase()} · ${node.meta || ""}`;
    inspectorEl.appendChild(state);

    if (node.config && node.config.length > 0) {
      const table = document.createElement("table");
      table.id = "inspector-config";
      for (const [key, value] of node.config) {
        const row = document.createElement("tr");
        const keyCell = document.createElement("td");
        keyCell.textContent = key;
        const valCell = document.createElement("td");
        valCell.textContent = value;
        row.appendChild(keyCell);
        row.appendChild(valCell);
        table.appendChild(row);
      }
      inspectorEl.appendChild(table);
    }

    if (node.log && node.log.length > 0) {
      const logTitle = document.createElement("div");
      logTitle.id = "inspector-log-title";
      logTitle.textContent = "LETZTE EREIGNISSE";
      inspectorEl.appendChild(logTitle);

      for (const entry of node.log) {
        const line = document.createElement("div");
        line.className = "log-line";
        line.textContent = entry.text;
        inspectorEl.appendChild(line);
      }
    }
  }

  // ------------------------------------------------------------------
  // WebSocket — direkt im Renderer, gleiches Muster wie shell.js/display.js
  // ------------------------------------------------------------------
  function connect() {
    const ws = new WebSocket(WS_URL);

    ws.onopen = () => {
      // Signalisiert dem Backend, auf den schnelleren 12s-Broadcast-Zyklus
      // zu wechseln, solange dieses Fenster offen ist (siehe backend/main.py
      // _graph_state_loop).
      ws.send(JSON.stringify({ type: "builder_mode", active: true }));
    };
    ws.onclose = () => {
      setTimeout(connect, 2000);
    };
    ws.onerror = () => {};

    ws.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (e) {
        return;
      }
      if (data.type === "graph_state") {
        snapshots.services = { nodes: data.nodes || [], edges: data.edges || [] };
        if (currentView === "services") rerenderCurrentView();
      } else if (data.type === "vault_graph") {
        snapshots.vault = { nodes: data.nodes || [], edges: data.edges || [] };
        if (currentView === "vault") rerenderCurrentView();
      }
    };
  }
  connect();
})();
