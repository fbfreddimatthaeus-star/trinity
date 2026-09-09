(() => {
  const WS_URL = "ws://localhost:8765";
  const stateLabel = document.getElementById("state-label");
  const connLabel = document.getElementById("conn");
  const canvas = document.getElementById("waveform");
  const transcript = document.getElementById("transcript");
  const textInput = document.getElementById("text-input");
  const sendBtn = document.getElementById("send-btn");
  const builderLink = document.getElementById("builder-link");

  const waveform = window.TrinityWaveform(canvas, stateLabel);
  const setState = waveform.setState;

  let ws = null;

  function send(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(obj));
    }
  }
  window.TrinityBuilder?.setSender(send);

  // --------------------------------------------------------------
  // Verlauf — zeigt jede Nachricht (type:'message' vom Backend), egal ob
  // sie per Mikrofon gesprochen oder hier eingetippt wurde (siehe
  // TrinityCore.process_turn() in backend/main.py — genau ein Broadcast-Pfad
  // für beides).
  // --------------------------------------------------------------
  function appendMessage(role, text) {
    const el = document.createElement("div");
    el.className = `msg ${role === "user" ? "user" : "trinity"}`;
    el.textContent = text;
    transcript.appendChild(el);
    transcript.scrollTop = transcript.scrollHeight;
  }

  function sendText() {
    const text = textInput.value.trim();
    if (!text) return;
    send({ type: "text", text });
    textInput.value = "";
  }
  sendBtn.addEventListener("click", sendText);
  textInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") sendText();
  });

  // --------------------------------------------------------------
  // Builder-Modus (Zieldatei Block 8, KERN) — zweiter Modus in DIESEM
  // Fenster (siehe builder-view.js + index.html #builder-view), kein
  // eigenes BrowserWindow mehr. openBuilderMode()/closeBuilderMode() sind
  // die einzigen beiden Stellen, die den Wechsel tatsächlich auslösen —
  // Win+B, der Chat-Link, das ✕ im Builder und der Sprach-/Chat-Intent
  // laufen alle hier zusammen.
  // --------------------------------------------------------------
  function openBuilderMode() {
    if (window.TrinityBuilder?.isOpen()) return;
    window.trinityAPI?.resizeForBuilder();
    window.TrinityBuilder?.show();
    send({ type: "builder_mode", active: true });
  }

  function closeBuilderMode() {
    if (!window.TrinityBuilder?.isOpen()) return;
    window.TrinityBuilder?.hide();
    window.trinityAPI?.resizeForChat();
    send({ type: "builder_mode", active: false });
  }

  builderLink.addEventListener("click", openBuilderMode);
  window.TrinityBuilder?.onCloseButtonClick(closeBuilderMode);

  function connect() {
    ws = new WebSocket(WS_URL);

    ws.onopen = () => {
      connLabel.textContent = "VERBUNDEN";
      connLabel.className = "connected";
    };

    ws.onclose = () => {
      connLabel.textContent = "GETRENNT — VERSUCHE ERNEUT...";
      connLabel.className = "disconnected";
      setTimeout(connect, 2000);
    };

    ws.onerror = () => {
      // onclose folgt automatisch, kein zusaetzliches Handling noetig
    };

    ws.onmessage = (event) => {
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (e) {
        return;
      }
      if (data.type === "state") {
        setState(data.state);
      } else if (data.type === "message") {
        appendMessage(data.role, data.text);
      } else if (data.type === "tts_done") {
        // Der naechste 'state'-Broadcast (listening/idle) uebernimmt die Anzeige
      } else if (data.type === "open_builder") {
        // Zieldatei Block 8 "öffne Builder" (Sprache/Chat) erkannt.
        openBuilderMode();
      } else if (data.type === "close_builder") {
        // Zieldatei Block 8 "schließe Builder" (Sprache/Chat) erkannt.
        closeBuilderMode();
      } else if (data.type === "graph_state") {
        window.TrinityBuilder?.handleGraphState(data);
      }
    };
  }
  connect();

  if (window.trinityAPI && window.trinityAPI.onWinJ) {
    window.trinityAPI.onWinJ(() => {
      send({ type: "wake" });
    });
  }

  // Win+B — schaltet den Builder-Modus um (an/aus), siehe electron/main.js.
  if (window.trinityAPI && window.trinityAPI.onToggleBuilder) {
    window.trinityAPI.onToggleBuilder(() => {
      if (window.TrinityBuilder?.isOpen()) {
        closeBuilderMode();
      } else {
        openBuilderMode();
      }
    });
  }
})();
