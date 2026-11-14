(() => {
  const WS_URL = "ws://localhost:8765";

  const clockTime = document.getElementById("clock-time");
  const clockDate = document.getElementById("clock-date");
  const orbWrap = document.getElementById("orb-wrap");
  const orbCanvas = document.getElementById("orb");
  const orbText = document.getElementById("orb-text");
  const costEl = document.getElementById("cost-today");
  const escalationsEl = document.getElementById("escalations-today");
  const statusBackend = document.getElementById("status-backend");
  const statusOllama = document.getElementById("status-ollama");
  const statusWhisper = document.getElementById("status-whisper");
  const builderWrap = document.getElementById("builder-wrap");
  const builderList = document.getElementById("builder-list");
  const stageWrap = document.getElementById("stage-wrap");
  const stageContent = document.getElementById("stage-content");
  const displayTasks = document.getElementById("display-tasks");

  // 2026-10-31: Hintergrund-Aufgaben in der Ecke unten rechts (Kosten + Jobs), je eine Textzeile
  // "🎓 Lernen: Quantencomputing ████████░░ 4/6 · ~12 min" — nur laufende/pausierte, höchstens drei
  function renderDisplayTasks(tasks) {
    if (!displayTasks || !window.TrinityTaskBar) return;
    while (displayTasks.firstChild) displayTasks.removeChild(displayTasks.firstChild);
    const active = (Array.isArray(tasks) ? tasks : []).filter((t) => t && (t.status === "running" || t.status === "paused"));
    for (const task of active.slice(0, 3)) {
      const row = document.createElement("div");
      row.className = "job-line";
      row.textContent = window.TrinityTaskBar.line(task);
      displayTasks.appendChild(row);
    }
  }

  // 2026-11-09 (Titanium Copper): derselbe Linien-Core wie im HUD (core.js) statt des Orbs
  const orb = window.TrinityCore.create(orbCanvas);
  // Anhang D.6: Aussehen wie im HUD (Voreinstellung, Akzent, Schriftgröße, Kontrast), live
  const applyAppearance = (value) => window.TrinityAppearance?.apply(document, value, ":root");
  window.trinityDisplayAPI?.getAppearance?.().then(applyAppearance).catch(() => {});
  window.trinityDisplayAPI?.onAppearance?.(applyAppearance);
  let ws = null;
  let currentState = "idle";
  let mode = "ambient"; // ambient | builder | stage

  const STATE_TEXT = {
    idle: "",
    listening: "Ich höre zu.",
    thinking: "Ich denke...",
    // speaking: kein fester Text — läuft mit der type:"message"-Nachricht mit
  };

  function send(message) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message));
  }

  // Builder Projection System (2026-10-29): die Bühne mit ihren Viewern (projection-view.js)
  const projection = window.TrinityProjection.create({
    stage: stageContent,
    queueList: document.getElementById("queue-list"),
    queueNext: document.getElementById("queue-next"),
    queueCount: document.getElementById("queue-count"),
    send,
  });

  // ------------------------------------------------------------------
  // Klick-Durchlässigkeit: das Fenster ignoriert die Maus (trinity-display.js),
  // außer über Bereichen mit data-interactive (Bühne, Warteschlange,
  // Struktur-Liste) — dort Zoom, Drehen, Klicks. Gleiches Muster wie die Shell.
  // ------------------------------------------------------------------
  function setInteractive(on) {
    try {
      window.trinityDisplayAPI?.setInteractive?.(Boolean(on));
    } catch (_err) {
      // Regel 10: ohne Main-Prozess-Kanal bleibt das Fenster einfach passiv
    }
  }
  for (const region of document.querySelectorAll("[data-interactive]")) {
    region.addEventListener("pointerenter", () => setInteractive(true));
    region.addEventListener("pointerleave", () => setInteractive(false));
  }

  // ------------------------------------------------------------------
  // Modus-Umschaltung — drei Modi in EINEM Fenster (CLAUDE.md "Ambient
  // Display": "Drei Modi: ambient (Standard), builder (Win+B), stage
  // (Inhalte projizieren)"). Kugel wird nie neu erzeugt, nur per CSS-Klasse
  // umgehängt (klein+oben rechts in builder/stage) — Vorgabe: Übergang
  // 700ms, kein Sprung. Im Builder liegt die Bühne rechts neben der Struktur.
  // ------------------------------------------------------------------
  function setMode(next) {
    const entering = next !== mode;
    mode = next;
    orbWrap.classList.toggle("compact", mode !== "ambient");
    builderWrap.hidden = mode !== "builder";
    stageWrap.hidden = mode === "ambient";
    stageWrap.classList.toggle("split", mode === "builder");
    if (mode === "ambient") setInteractive(false);
    if (entering && mode === "builder") send({ type: "projection_nodes" });
  }

  // ------------------------------------------------------------------
  // Uhrzeit + Datum
  // ------------------------------------------------------------------
  function updateClock() {
    const now = new Date();
    clockTime.textContent = now.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    clockDate.textContent = now.toLocaleDateString("de-DE", {
      weekday: "long", day: "2-digit", month: "long",
    });
  }
  updateClock();
  setInterval(updateClock, 1000 * 15);

  // ------------------------------------------------------------------
  // Kosten + Eskalationen heute — beim Start + alle 60s
  // ------------------------------------------------------------------
  function updateStats() {
    if (!window.trinityDisplayAPI) return;
    window.trinityDisplayAPI
      .getStats()
      .then((stats) => {
        costEl.textContent = `${Number((stats && stats.costToday) || 0).toFixed(2)} $ heute`;
        escalationsEl.textContent = `Eskalationen heute: ${(stats && stats.escalationsToday) || 0}`;
      })
      .catch(() => {
        // Regel 10: kein Absturz, Anzeige bleibt einfach auf dem letzten Stand
      });
  }
  updateStats();
  setInterval(updateStats, 60000);

  // ------------------------------------------------------------------
  // Statuszeilen oben rechts
  // ------------------------------------------------------------------
  function setStatusDot(el, level) {
    el.classList.remove("up", "warn", "error");
    if (level === "up") el.classList.add("up");
    else if (level === "warn") el.classList.add("warn");
    else if (level === "error") el.classList.add("error");
    // sonst: grau (aus/unbekannt), keine zusätzliche Klasse
  }

  function statusLevel(value) {
    if (value === true || value === "up" || value === "loaded" || value === "ok" || value === "active") return "up";
    if (value === "warn" || value === "loading" || value === "idle") return "warn";
    if (value === "error") return "error";
    return null;
  }

  // ------------------------------------------------------------------
  // Builder-Modus — links die Struktur: Knoten des Builder-Graphen (Dienste,
  // Agenten, Modelle, Speicher), Python-Dateien und Vault (WS
  // `projection_nodes`). Klick auf einen Knoten projiziert ihn rechts
  // (Builder Projection System, Teil 6). Der volle interaktive Graph lebt
  // weiter im Haupt-HUD (builder-view.js) — dort projiziert ein Klick genauso.
  // ------------------------------------------------------------------
  const nodeRows = new Map();
  let selectedNode = null;

  function projectForNode(nodeType, nodePath, nodeData) {
    const data = nodeData || {};
    send({
      type: "project_node",
      node_id: data.id || nodePath || "",
      node_type: nodeType || "",
      node_path: nodePath || "",
      label: data.label || "",
    });
  }

  function renderBuilderNodes(groups) {
    builderList.textContent = "";
    nodeRows.clear();
    for (const group of groups || []) {
      builderList.appendChild(Object.assign(document.createElement("div"), {
        className: "b-group", textContent: String(group.name || ""),
      }));
      for (const node of group.nodes || []) {
        const row = document.createElement("div");
        row.className = "b-node";
        row.tabIndex = 0;
        row.setAttribute("role", "button");
        const dot = document.createElement("span");
        dot.className = "status-dot";
        setStatusDot(dot, statusLevel(node.state));
        const label = document.createElement("span");
        label.textContent = String(node.label || node.id || "?");
        row.title = String(node.path || node.id || "");
        row.append(dot, label);
        const activate = () => {
          if (selectedNode) selectedNode.classList.remove("selected");
          selectedNode = row;
          row.classList.add("selected");
          projectForNode(node.node_type, node.path || "", node);
        };
        row.addEventListener("click", activate);
        row.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            activate();
          }
        });
        builderList.appendChild(row);
        if (node.id) nodeRows.set(node.id, dot);
      }
    }
  }

  function updateBuilderStates(data) {
    for (const node of (data && data.nodes) || []) {
      const dot = nodeRows.get(node.id);
      if (dot) setStatusDot(dot, statusLevel(node.state));
    }
  }

  // ------------------------------------------------------------------
  // Projektionen (WS `projection`, siehe backend/services/projection_service.py)
  // ------------------------------------------------------------------
  function renderProjection(msg) {
    // aktiviert automatisch den stage-Modus; im Builder bleibt die Struktur links stehen
    if (mode === "ambient") setMode("stage");
    projection.show(msg);
  }

  // Älterer WS-Typ `stage` (URL, Vault-Notiz, Bild) — läuft über dieselbe Bühne
  // Zieldatei 4.6 (Plan-Schritt 5): Finanz-Ecke unten links — Stand des Wallets statt des Trading-Platzhalters,
  // nur solange das Wallet an ist; ohne Adresse, nur Betrag (wallet_panel.display_summary)
  function renderWallet(data) {
    const title = document.getElementById("finance-title");
    const line = document.getElementById("finance-line");
    if (!title || !line) return;
    if (!data || !data.enabled) {
      title.textContent = "Trading";
      line.textContent = "nicht integriert (Langzeit-Ziel)";
      return;
    }
    title.textContent = data.test ? "Wallet · Testnetz" : "Wallet";
    line.textContent = data.locked ? "gesperrt" : (data.usdc === null || data.usdc === undefined ? "Stand gerade nicht abrufbar" : `${data.usdc} USDC`);
  }

  function handleStage(msg) {
    if (msg.action === "clear") {
      projection.clear();
      setMode("ambient");
      return;
    }
    const kind = msg.kind;
    const converted = {
      content_type: kind === "url" ? "webpage" : kind === "note" ? "markdown" : kind === "image" ? "image" : kind,
      data: kind === "url" ? { url: msg.src } : kind === "note" ? msg.text || "" : msg.data_url || msg.src,
      title: msg.title || msg.src || "",
      caption: "",
      projection_id: `stage-${Date.now()}`,
    };
    renderProjection(converted);
  }

  // ------------------------------------------------------------------
  // WebSocket — State + Nachrichten + Service-Status + Modus-Wechsel
  // ------------------------------------------------------------------
  // B7 (2026-09-26): Token des Backends an die Adresse hängen (backend/main.py make_ws_token_check).
  async function wsUrl() {
    try {
      const token = await window.trinityDisplayAPI?.getWsToken?.();
      return token ? `${WS_URL}/?token=${encodeURIComponent(token)}` : WS_URL;
    } catch (_err) {
      return WS_URL;
    }
  }

  async function connect() {
    ws = new WebSocket(await wsUrl());

    ws.onopen = () => {
      setStatusDot(statusBackend, "up");
      // als Display anmelden: nur Displays bekommen Projektionen (samt aktuellem Stand nach einem Neustart)
      send({ type: "display_ready" });
      if (mode === "builder") send({ type: "projection_nodes" });
    };
    ws.onclose = () => {
      setStatusDot(statusBackend, null);
      setStatusDot(statusOllama, null);
      setStatusDot(statusWhisper, null);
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

      if (data.type === "state") {
        currentState = data.state;
        orb.setState(data.state);
        if (Object.prototype.hasOwnProperty.call(STATE_TEXT, data.state)) {
          orbText.textContent = STATE_TEXT[data.state];
        }
      } else if (data.type === "message" && data.role === "trinity" && currentState === "speaking") {
        // Läuft mit dem, was gerade gesprochen wird (Vorgabe: "gesprochener
        // Satz läuft mit"), siehe backend main.py process_turn()-Broadcasts.
        orbText.textContent = data.text || "";
      } else if (data.type === "service_status") {
        setStatusDot(statusOllama, statusLevel(data.ollama));
        setStatusDot(statusWhisper, statusLevel(data.whisper));
      } else if (data.type === "open_builder") {
        setMode("builder");
      } else if (data.type === "close_builder") {
        setMode("ambient");
      } else if (data.type === "graph_state") {
        if (mode === "builder") updateBuilderStates(data);
      } else if (data.type === "projection_nodes") {
        renderBuilderNodes(data.groups);
      } else if (data.type === "projection") {
        renderProjection(data);
      } else if (data.type === "projection_queue") {
        projection.renderQueue(data);
      } else if (data.type === "projection_clear") {
        // Stage-Modus Idle-State (Auftrag: clear() „zeigt Stage-Modus Idle-State“)
        projection.clear();
      } else if (data.type === "projection_error") {
        orbText.textContent = data.message || "";
      } else if (data.type === "stage") {
        handleStage(data);
      } else if (data.type === "task_update") {
        renderDisplayTasks(data.tasks);
      } else if (data.type === "wallet_summary") {
        renderWallet(data);
      }
    };
  }
  connect();
})();
