(() => {
  const WS_URL = "ws://localhost:8765";
  const stateLabel = document.getElementById("state-label");
  const canvas = document.getElementById("waveform");
  const connLabel = document.getElementById("conn");
  const notifyContainer = document.getElementById("notifications");
  const quickAccessContainer = document.getElementById("quick-access");
  const clockTime = document.getElementById("clock-time");
  const clockDate = document.getElementById("clock-date");

  const waveform = window.TrinityWaveform(canvas, stateLabel);
  // 2026-11-09 (Titanium Copper): der Linien-Core zeigt den Zustand, darunter der Zustand auf Deutsch
  const core = window.TrinityCore ? window.TrinityCore.create(document.getElementById("shell-core")) : null;
  const shellState = document.getElementById("shell-state");
  // Anhang D.6: Aussehen wie im HUD, live
  const applyAppearance = (value) => window.TrinityAppearance?.apply(document, value, ":root");
  window.trinityShellAPI?.getAppearance?.().then(applyAppearance).catch(() => {});
  window.trinityShellAPI?.onAppearance?.(applyAppearance);
  const STATE_TEXT = { idle: "Bereit", listening: "Hört zu", thinking: "Denkt nach", speaking: "Spricht" };
  let ws = null;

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
  // WebSocket — State + Benachrichtigungen
  // ------------------------------------------------------------------
  function showNotification(text, level) {
    const el = document.createElement("div");
    el.className = "notify" + (level && level !== "info" ? ` ${level}` : "");
    el.textContent = text;
    notifyContainer.appendChild(el);
    setTimeout(() => el.remove(), 8000);
  }

  // B7 (2026-09-26): Token des Backends an die Adresse hängen (backend/main.py make_ws_token_check).
  async function wsUrl() {
    try {
      const token = await window.trinityShellAPI?.getWsToken?.();
      return token ? `${WS_URL}/?token=${encodeURIComponent(token)}` : WS_URL;
    } catch (_err) {
      return WS_URL;
    }
  }

  async function connect() {
    ws = new WebSocket(await wsUrl());

    ws.onopen = () => {
      connLabel.textContent = "VERBUNDEN";
    };
    ws.onclose = () => {
      connLabel.textContent = "GETRENNT — VERSUCHE ERNEUT...";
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
        waveform.setState(data.state);
        core?.setState(data.state);
        if (shellState) shellState.textContent = STATE_TEXT[data.state] || STATE_TEXT.idle;
      } else if (data.type === "notify") {
        showNotification(data.text, data.level);
      }
    };
  }
  connect();

  // ------------------------------------------------------------------
  // Quick-Access-Leiste — einziger standardmäßig interaktiver Bereich.
  // Klick sendet den konfigurierten Befehl als Text-Turn ans Backend
  // (nutzt denselben Pfad wie die Debug-Texteingabe, siehe main.py
  // handle_ws_message type='text' -> Orchestrator windows-Intent).
  // ------------------------------------------------------------------
  function renderQuickAccess(items) {
    quickAccessContainer.innerHTML = "";
    for (const item of items || []) {
      const el = document.createElement("div");
      el.className = "qa-item";
      el.textContent = item.label;
      el.addEventListener("mouseenter", () => window.trinityShellAPI?.setInteractive(true));
      el.addEventListener("mouseleave", () => window.trinityShellAPI?.setInteractive(false));
      el.addEventListener("click", () => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "text", text: item.command }));
        }
      });
      quickAccessContainer.appendChild(el);
    }
  }

  if (window.trinityShellAPI && window.trinityShellAPI.onConfig) {
    window.trinityShellAPI.onConfig((config) => {
      renderQuickAccess(config.quickAccess);
    });
  }
})();
