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
    if (!text || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "text", text }));
    textInput.value = "";
  }
  sendBtn.addEventListener("click", sendText);
  textInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") sendText();
  });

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
        // Zieldatei Block 4 (GATE) "Builder aus Chat aufrufbar" — Backend
        // hat den 'builder'-Intent erkannt (Chat-Text oder Sprache), das
        // oeffnet denselben Prozess wie der Klick auf den Button unten.
        window.trinityAPI?.openBuilder();
      }
    };
  }
  connect();

  if (window.trinityAPI && window.trinityAPI.onWinJ) {
    window.trinityAPI.onWinJ(() => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "wake" }));
      }
    });
  }

  // 3D-Builder öffnen — startet den separaten TrinityOS-Builder-Prozess
  // (siehe main.js openBuilder()). Braucht builder.enabled:true in
  // settings.json, sonst beendet sich der gestartete Prozess sofort wieder.
  builderLink.addEventListener("click", () => {
    window.trinityAPI?.openBuilder();
  });
})();
