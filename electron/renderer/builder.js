(() => {
  const WS_URL = "ws://localhost:8765";

  const libraryEl = document.getElementById("builder-library");
  const inspectorEl = document.getElementById("builder-inspector");
  const closeBtn = document.getElementById("close-btn");

  closeBtn.addEventListener("click", () => window.close());

  let lastSnapshot = { nodes: [], edges: [] };
  let selectedId = null;

  // ------------------------------------------------------------------
  // 3D-Graph (renderer/builder3d.js, unverändert aus dem alten Commit
  // übernommen — reiner Three.js-Code, kennt weder WS noch Backend).
  // ------------------------------------------------------------------
  function selectNode(id) {
    selectedId = id;
    renderLibrary(lastSnapshot.nodes);
    renderInspector(lastSnapshot.nodes.find((n) => n.id === id));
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
    const buckets = ["AGENTEN", "SERVICES", "MODELLE", "MCPs", "SPEICHER"];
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
        lastSnapshot = { nodes: data.nodes || [], edges: data.edges || [] };
        renderLibrary(lastSnapshot.nodes);
        window.TrinityBuilder3D?.render(lastSnapshot.nodes, lastSnapshot.edges, selectedId);
        if (selectedId) {
          renderInspector(lastSnapshot.nodes.find((n) => n.id === selectedId));
        }
      }
    };
  }
  connect();
})();
