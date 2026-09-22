// TrinityOS Builder — Zieldatei Block 8 (KERN). Zweiter Modus im
// Haupt-HUD-Fenster (index.html), kein eigenes BrowserWindow mehr (siehe
// electron/main.js — die alte trinity-builder.js ist entfernt).
//
// 2026-09-12: von vis-network (2D) auf ForceGraph3D umgestellt (Nutzer-
// Wunsch, siehe STATUS.md Phase 11 — der Graph soll sich wieder im Raum
// drehen lassen, wie schon der ursprüngliche, in Phase 8 entfernte
// Three.js-Builder). ForceGraph3D bringt WebGL-Rendering, eine 3D-Kraft-
// simulation (d3-force-3d) UND Orbit-Steuerung (Ziehen = drehen, Scrollen =
// zoomen) bereits eingebaut mit — kein eigener Kamera-Code nötig. Bündelt
// sein internes three.js aber NICHT als globale Variable (offizielle
// Beispiele des Projekts importieren THREE für eigene Node-Formen immer
// separat) — deshalb lädt index.html zusätzlich eine eigene, klassische
// three.js-Instanz (nur zum BAUEN der Formen/Objekte, gerendert wird
// weiterhin mit ForceGraph3Ds eigener, intern gebündelter Instanz — das ist
// der von der Bibliothek selbst vorgesehene Weg, kein Sonderfall).
//
// BEWUSST KEINE schwebenden 3D-Text-Labels (three-spritetext o.ä.): real
// per Playwright/CDP gefunden (siehe STATUS.md Phase 11) — 3d-force-graph
// verlangt intern three>=0.179, das aber keinen klassischen globalen Build
// mehr hat (nur noch ES-Module). Die zwangsläufig ÄLTERE, separat geladene
// three.min.js (s.o.) reicht für einfache Mesh+Material-Objekte, aber ein
// darauf aufbauendes SpriteMaterial (three-spritetext) kollidiert beim
// Rendern mit ForceGraph3Ds neuerer interner Shader-Chunk-Generierung
// ("uvundefined" GLSL-Fehler, Material aus alter Three.js-Version trifft
// auf Shader-Vorlagen einer neueren) — kein Trinity-Bug, eine echte
// Versions-Inkompatibilität zwischen den beiden Three.js-Instanzen. Node-
// Namen bleiben deshalb wie vorher über Sidebar-Liste + Hover-Tooltip
// (nodeLabel) + Inspector sichtbar — kein Informationsverlust, nur keine
// schwebende Beschriftung direkt im Raum.
//
// Besitzt KEINE eigene WebSocket-Verbindung — app.js besitzt die eine
// Verbindung des Fensters und reicht `graph_state`-Nachrichten über
// handleGraphState() hier rein bzw. lässt sich über setSender() eine
// send()-Funktion geben, damit Toggle-Klicks/Positions-Speicherungen über
// dieselbe Verbindung rausgehen (kein zweiter Socket für dasselbe Fenster).
window.TrinityBuilder = (() => {
  // Zieldatei 8.2.6 Node-Typen/-Formen — 3D-Äquivalente der ursprünglichen
  // 2D-Formen (Sechseck/Kreis/Dreieck/Quadrat), exakt wie im alten,
  // vor Phase 8 entfernten Three.js-Builder beschrieben (Sechseck-Prisma/
  // Kugel/Pyramide/Würfel, siehe CLAUDE.md/STATUS.md Block 4).
  const NODE_STYLE = {
    agent: { geometry: () => new THREE.CylinderGeometry(7, 7, 6, 6), color: "#00d4ff" }, // Sechseck-Prisma (6-seitiger Zylinder)
    service: { geometry: () => new THREE.SphereGeometry(6.5, 16, 16), color: "#0088cc" }, // Kugel
    model: { geometry: () => new THREE.ConeGeometry(7.5, 11, 4), color: "#9184d9" }, // Pyramide (4-seitiger Kegel)
    store: { geometry: () => new THREE.BoxGeometry(10, 10, 10), color: "#7fd6a8" }, // Würfel
  };
  const BUCKETS = ["AGENTEN", "SERVICES", "MODELLE", "SPEICHER"];

  let graph = null;
  let latestNodesById = {};
  let latestRawNodes = [];
  let latestRawEdges = [];
  let selectedId = null;
  let sendFn = null;

  function setSender(fn) {
    sendFn = fn;
  }

  // ------------------------------------------------------------------
  // ForceGraph3D Setup
  // ------------------------------------------------------------------
  function buildNodeObject(node) {
    const style = NODE_STYLE[node.type] || NODE_STYLE.service;
    const isError = node.state === "error";
    const isSelected = node.id === selectedId;
    const opacity = node.state === "idle" ? 0.45 : 1;

    const material = new THREE.MeshLambertMaterial({
      color: isError ? "#ff4d4d" : style.color,
      transparent: opacity < 1,
      opacity,
      emissive: isSelected ? "#ffffff" : "#000000",
      emissiveIntensity: isSelected ? 0.4 : 0,
    });
    return new THREE.Mesh(style.geometry(), material);
  }

  function ensureGraph() {
    if (graph) return;
    const container = document.getElementById("builder-network");

    graph = ForceGraph3D()(container)
      .backgroundColor("#050a0e")
      .nodeThreeObject(buildNodeObject)
      .nodeThreeObjectExtend(false)
      .nodeLabel((n) => n.label || n.id)
      .linkColor((l) => (l.state === "error" ? "rgba(255,77,77,0.5)" : l.trinityActive ? "rgba(0,212,255,0.5)" : "rgba(255,255,255,0.12)"))
      .linkWidth((l) => (l.trinityActive ? 1.6 : 0.8))
      .linkOpacity(0.7)
      // Zieldatei 8.2.7 "Fluss-Animation für aktive Connections" — anders
      // als beim alten vis-network-Ansatz (manueller afterDrawing-Hook, ein
      // per Canvas-2D-Kontext selbst gezeichneter Punkt) bringt ForceGraph3D
      // genau das schon eingebaut mit (wandernde Partikel entlang eines
      // Links), kein eigener Animations-Timer mehr nötig.
      .linkDirectionalParticles((l) => (l.trinityActive ? 2 : 0))
      .linkDirectionalParticleColor(() => "#00d4ff")
      .linkDirectionalParticleWidth(3)
      .onNodeClick((node) => selectNode(node.id))
      // Zieldatei 8.2.8 "per Drag & Drop positionierbar" — node.fx/fy/fz
      // (statt vis-networks fixed:{x,y}) hält die Position nach dem
      // Loslassen fest, sonst würde die 3D-Kraftsimulation sie sofort
      // wieder verschieben. Persistenz nach main.py (BuilderService)
      // unverändert dasselbe WS-Event wie vorher, jetzt inkl. z.
      .onNodeDragEnd((node) => {
        node.fx = node.x;
        node.fy = node.y;
        node.fz = node.z;
        sendFn?.({
          type: "save_node_position",
          positions: { [node.id]: { x: node.x, y: node.y, z: node.z } },
        });
      });

    resizeGraph();
    window.addEventListener("resize", resizeGraph);
  }

  function resizeGraph() {
    if (!graph) return;
    const container = document.getElementById("builder-network");
    graph.width(container.clientWidth).height(container.clientHeight);
  }

  function updateGraph(rawNodes, rawEdges) {
    const nodes = rawNodes.map((n) => {
      const hasPos = typeof n.x === "number" && typeof n.y === "number";
      const node = { id: n.id, label: n.label, type: n.type, state: n.state };
      if (hasPos) {
        node.fx = n.x;
        node.fy = n.y;
        if (typeof n.z === "number") node.fz = n.z;
      }
      return node;
    });
    const links = rawEdges.map((e) => ({
      source: e.from,
      target: e.to,
      state: e.state,
      trinityActive: e.state === "active",
    }));
    graph.graphData({ nodes, links });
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
    // nodeThreeObject liest selectedId aus dem Closure-Scope — ein erneuter
    // Aufruf wird durch refresh() erzwungen, sonst würde die Hervorhebung
    // erst beim nächsten echten Datenupdate (alle ~5s) sichtbar.
    graph?.refresh();
    // Kamera sanft zum angeklickten Knoten fliegen lassen — kein Muss,
    // aber im 3D-Raum (anders als der alten 2D-Fläche) hilft das beim
    // Wiederfinden eines Knotens nach dem Drehen/Zoomen.
    const node = graph?.graphData().nodes.find((n) => n.id === id);
    if (node && typeof node.x === "number") {
      const distRatio = 1 + 60 / Math.hypot(node.x, node.y, node.z || 0.01);
      graph.cameraPosition(
        { x: node.x * distRatio, y: node.y * distRatio, z: (node.z || 0) * distRatio },
        node,
        700
      );
    }
  }

  // ------------------------------------------------------------------
  // Öffentliche API
  // ------------------------------------------------------------------
  let hasFittedOnce = false;

  function handleGraphState(data) {
    latestRawNodes = data.nodes || [];
    latestRawEdges = data.edges || [];
    latestNodesById = {};
    for (const n of latestRawNodes) latestNodesById[n.id] = n;
    renderSidebar();
    if (selectedId) renderInspector(latestNodesById[selectedId] || null);
    if (graph) {
      updateGraph(latestRawNodes, latestRawEdges);
      // Erster echter Snapshot nach dem Öffnen — analog zum alten
      // vis-network-Verhalten (siehe show()): einmalig einpassen, sobald
      // wirklich Nodes da sind, statt auf den zeitbasierten Aufruf in
      // show() allein zu vertrauen (kann die Daten knapp verpassen, real
      // beobachtet direkt nach einem Reload/Neustart).
      if (!hasFittedOnce && latestRawNodes.length > 0) {
        hasFittedOnce = true;
        graph.zoomToFit(600, 60);
      }
    }
  }

  function show() {
    // WICHTIG: erst sichtbar machen, DANN den Graphen erzeugen — ein WebGL-
    // Canvas braucht beim ersten Aufbau eine echte, von-Null-verschiedene
    // Containergröße (anders als vis-network, das ein initial verstecktes
    // 0x0-Element noch tolerierte). Reihenfolge bewusst getauscht gegenüber
    // der alten 2D-Fassung.
    document.getElementById("panel").classList.add("builder-active");
    document.getElementById("builder-view").hidden = false;
    ensureGraph();
    resizeGraph();
    if (latestRawNodes.length > 0) updateGraph(latestRawNodes, latestRawEdges);
    setTimeout(() => graph?.zoomToFit(600, 60), 650);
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
