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
    return el;
  }

  // Block A1 — Token-Streaming (`llm.streaming_enabled`, siehe backend/
  // main.py `_make_stream_broadcaster`). WS-Contract `stream_chunk:
  // {stream_id, text, done}` — `text` ist bei done=false ein Delta, bei
  // done=true nur ein Ende-Signal (leer). Eine Trinity-Bubble wird beim
  // ersten Chunk einer stream_id angelegt und live befüllt; die
  // anschließende, abschließende `message`-Nachricht (trägt dieselbe
  // stream_id) überschreibt den Text noch einmal autoritativ (Absicherung
  // gegen verlorene Chunks) statt eine zweite Bubble anzulegen — siehe
  // handleMessage() unten. Läuft Streaming aus (kein `stream_id` je
  // gesehen), verhält sich alles exakt wie vorher.
  const activeStreams = new Map(); // stream_id -> Bubble-Element

  function handleStreamChunk(data) {
    let el = activeStreams.get(data.stream_id);
    if (!el) {
      el = appendMessage("trinity", "");
      activeStreams.set(data.stream_id, el);
    }
    if (data.text) {
      el.textContent += data.text;
      transcript.scrollTop = transcript.scrollHeight;
    }
    // done:true räumt hier bewusst NICHT aus activeStreams auf — die
    // anschließende, abschließende 'message'-Nachricht (siehe handleMessage)
    // erledigt das, damit ein zwischen 'done' und 'message' eintreffender
    // (theoretisch möglicher, verspäteter) Chunk noch dieselbe Bubble trifft
    // statt eine neue Bubble ohne Vorgeschichte anzulegen.
  }

  // Langzeit-Ziel "Bild-Generierung" — eigener Broadcast-Typ `image` statt
  // den Data-URL-String in den Text zu quetschen (siehe backend/main.py
  // process_turn()). Bild-Element per createElement + Attribut-Zuweisung
  // (nie innerHTML mit dynamischem Inhalt, gleiche Disziplin wie
  // appendMessage/renderQuickAccess in shell.js). `src` wird vor dem
  // Zuweisen validiert (nur `data:image/...;base64,` erlaubt) — Regel:
  // Backend-Daten sind kein Angreifer-Modell hier, aber defensiv trotzdem
  // kein roher, ungeprüfter String in ein Attribut.
  function appendImageMessage(dataUrl, prompt) {
    const wrap = document.createElement("div");
    wrap.className = "msg trinity";
    if (prompt) {
      const caption = document.createElement("div");
      caption.className = "img-caption";
      caption.textContent = prompt;
      wrap.appendChild(caption);
    }
    if (typeof dataUrl === "string" && /^data:image\/(png|jpeg|webp);base64,/.test(dataUrl)) {
      const img = document.createElement("img");
      img.className = "generated-image";
      img.src = dataUrl;
      img.alt = prompt || "Generiertes Bild";
      wrap.appendChild(img);
    }
    transcript.appendChild(wrap);
    transcript.scrollTop = transcript.scrollHeight;
  }

  function handleMessage(data) {
    if (data.role === "trinity" && data.stream_id && activeStreams.has(data.stream_id)) {
      const el = activeStreams.get(data.stream_id);
      el.textContent = data.text; // autoritative Endfassung, ersetzt evtl. verlorene/doppelte Deltas
      activeStreams.delete(data.stream_id);
      transcript.scrollTop = transcript.scrollHeight;
      return;
    }
    appendMessage(data.role, data.text);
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

  // Cleanup 2026-09-12 (STATUS.md Phase 8 "Offen"): Button blieb bisher
  // sichtbar auch wenn builder.enabled=false in settings.json steht — die
  // eigentliche Durchsetzung (Win+B/resize-for-builder) war schon immer
  // serverseitig in main.js abgesichert, hier geht es nur um die Sichtbar-
  // keit selbst. Regel 4/10: kein Absturz falls die IPC-Bridge fehlt/älter
  // ist — Button bleibt dann einfach sichtbar wie bisher.
  window.trinityAPI
    ?.isBuilderEnabled()
    .then((enabled) => {
      if (!enabled) builderLink.hidden = true;
    })
    .catch(() => {});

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
        handleMessage(data);
      } else if (data.type === "stream_chunk") {
        handleStreamChunk(data);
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
      } else if (data.type === "image") {
        appendImageMessage(data.data_url, data.prompt);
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
