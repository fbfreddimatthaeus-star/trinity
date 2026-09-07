(() => {
  const WS_URL = "ws://localhost:8765";

  const clockTime = document.getElementById("clock-time");
  const clockDate = document.getElementById("clock-date");
  const orbCanvas = document.getElementById("orb");
  const orbText = document.getElementById("orb-text");
  const costEl = document.getElementById("cost-today");
  const statusBackend = document.getElementById("status-backend");
  const statusOllama = document.getElementById("status-ollama");
  const statusWhisper = document.getElementById("status-whisper");

  const orb = window.TrinityOrb(orbCanvas);
  let ws = null;
  let currentState = "idle";

  const STATE_TEXT = {
    idle: "",
    listening: "Ich höre zu.",
    thinking: "Ich denke...",
    // speaking: kein fester Text — läuft mit der type:"message"-Nachricht mit
  };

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
  // Kosten heute — beim Start + alle 60s (Vorgabe)
  // ------------------------------------------------------------------
  function updateCost() {
    if (!window.trinityDisplayAPI) return;
    window.trinityDisplayAPI
      .getCostToday()
      .then((usd) => {
        costEl.textContent = `${Number(usd || 0).toFixed(2)} $ heute`;
      })
      .catch(() => {
        // Regel 10: kein Absturz, Anzeige bleibt einfach auf dem letzten Stand
      });
  }
  updateCost();
  setInterval(updateCost, 60000);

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
  // WebSocket — State + Nachrichten + Service-Status
  // ------------------------------------------------------------------
  function connect() {
    ws = new WebSocket(WS_URL);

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
      }
    };
  }
  connect();
})();
