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
  const stageSource = document.getElementById("stage-source");
  const stageContent = document.getElementById("stage-content");

  const orb = window.TrinityOrb(orbCanvas);
  let ws = null;
  let currentState = "idle";
  let mode = "ambient"; // ambient | builder | stage

  const STATE_TEXT = {
    idle: "",
    listening: "Ich höre zu.",
    thinking: "Ich denke...",
    // speaking: kein fester Text — läuft mit der type:"message"-Nachricht mit
  };

  // ------------------------------------------------------------------
  // Modus-Umschaltung — drei Modi in EINEM Fenster (CLAUDE.md "Ambient
  // Display": "Drei Modi: ambient (Standard), builder (Win+B), stage
  // (Inhalte projizieren)"). Kugel wird nie neu erzeugt, nur per CSS-Klasse
  // umgehängt (klein+oben rechts in builder/stage) — Vorgabe: Übergang
  // 700ms, kein Sprung.
  // ------------------------------------------------------------------
  function setMode(next) {
    mode = next;
    orbWrap.classList.toggle("compact", mode !== "ambient");
    builderWrap.hidden = mode !== "builder";
    stageWrap.hidden = mode !== "stage";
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
    el.classList.remove("up", "warn");
    if (level === "up") el.classList.add("up");
    else if (level === "warn") el.classList.add("warn");
    // sonst: grau (aus/unbekannt), keine zusätzliche Klasse
  }

  function statusLevel(value) {
    if (value === true || value === "up" || value === "loaded" || value === "ok") return "up";
    if (value === "warn" || value === "loading" || value === "idle") return "warn";
    return null;
  }

  // ------------------------------------------------------------------
  // Builder-Modus — vereinfachte Text-Übersicht aus dem bestehenden
  // graph_state-Broadcast (derselbe, den auch der Haupt-HUD-3D-Graph nutzt,
  // siehe electron/renderer/builder-view.js). Der volle interaktive Graph
  // lebt bewusst nur dort — hier reicht ein Ambient-Status ("wie viele
  // Nodes je Kategorie sind gerade aktiv"), ein zweiter 3D-Graph auf dem
  // Ambient-Monitor wäre reine Redundanz.
  // ------------------------------------------------------------------
  function renderBuilderSummary(data) {
    const buckets = new Map();
    for (const node of (data && data.nodes) || []) {
      const bucket = node.bucket || "?";
      if (!buckets.has(bucket)) buckets.set(bucket, { active: 0, total: 0 });
      const counts = buckets.get(bucket);
      counts.total += 1;
      if (node.state === "active") counts.active += 1;
    }
    builderList.textContent = "";
    for (const [bucket, counts] of buckets) {
      const row = document.createElement("div");
      row.className = "status-line";
      row.textContent = `${bucket}: ${counts.active}/${counts.total} aktiv`;
      builderList.appendChild(row);
    }
  }

  // ------------------------------------------------------------------
  // Stage-Modus — Bildschirm 2 als Bühne. `kind`: image|url|note; `action`:
  // show|clear. Bild-Element ausschließlich per createElement + Attribut-
  // Zuweisung (nie innerHTML mit dynamischem Inhalt).
  // ------------------------------------------------------------------
  function toFileUrl(rawPath) {
    if (!rawPath) return "";
    const normalized = String(rawPath).replace(/\\/g, "/");
    return normalized.startsWith("file://") ? normalized : `file:///${normalized}`;
  }

  function handleStage(msg) {
    if (msg.action === "clear") {
      setMode("ambient");
      stageContent.textContent = "";
      stageSource.textContent = "";
      return;
    }

    setMode("stage");
    stageSource.textContent = `${msg.kind || "?"} · ${msg.title || msg.src || ""}`;
    stageContent.textContent = "";

    if (msg.kind === "image") {
      const img = document.createElement("img");
      const src = msg.data_url || toFileUrl(msg.src);
      if (/^data:image\/(png|jpeg|webp);base64,/.test(src) || /^file:\/\//.test(src)) {
        img.src = src;
      }
      stageContent.appendChild(img);
    } else if (msg.kind === "url" && typeof msg.src === "string" && /^https?:\/\//.test(msg.src)) {
      const frame = document.createElement("iframe");
      frame.src = msg.src;
      stageContent.appendChild(frame);
    } else if (msg.kind === "note") {
      const pre = document.createElement("pre");
      pre.textContent = msg.text || "";
      stageContent.appendChild(pre);
    } else {
      const fallback = document.createElement("div");
      fallback.id = "stage-empty";
      fallback.textContent = "Dieser Inhaltstyp wird noch nicht unterstützt.";
      stageContent.appendChild(fallback);
    }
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
        if (mode === "builder") renderBuilderSummary(data);
      } else if (data.type === "stage") {
        handleStage(data);
      }
    };
  }
  connect();
})();
