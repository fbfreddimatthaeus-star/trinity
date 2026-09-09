(() => {
  const WS_URL = `ws://${location.host}/ws`;
  const connLabel = document.getElementById("conn");
  const transcript = document.getElementById("transcript");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("send-btn");

  // Zieldatei 10.2.7: "Verlauf der letzten 10 Nachrichten" — hält bewusst
  // nur die letzten 10 im Speicher, kein unbegrenztes Wachstum im Tab.
  let messages = [];

  function renderTranscript() {
    transcript.innerHTML = "";
    for (const m of messages.slice(-10)) {
      const el = document.createElement("div");
      el.className = `msg ${m.role}` + (m.pending ? " pending" : "");
      el.textContent = m.text;
      transcript.appendChild(el);
    }
    transcript.scrollTop = transcript.scrollHeight;
  }

  async function sendMessage(text) {
    messages.push({ role: "user", text });
    renderTranscript();
    sendBtn.disabled = true;
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      messages.push({ role: "trinity", text: data.reply || "(keine Antwort)" });
    } catch (err) {
      messages.push({ role: "trinity", text: "Verbindung zu Trinity fehlgeschlagen." });
    } finally {
      sendBtn.disabled = false;
      renderTranscript();
    }
  }

  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = chatInput.value.trim();
    if (!text) return;
    chatInput.value = "";
    sendMessage(text);
  });

  // ------------------------------------------------------------------
  // Service-Status — drei echte Zustände (Zieldatei 10.2.7), siehe
  // backend/dashboard/server.py _build_status() für die Datenform.
  // ------------------------------------------------------------------
  const SERVICE_LABELS = {
    local_llm: "Ollama (lokal)",
    claude: "Claude API",
    telegram: "Telegram",
    wake_word_enabled: "Wake-Word",
    voice_loop_enabled: "Voice Loop",
    self_dev_enabled: "Selbstentwicklung",
  };

  function dotClassFor(key, value) {
    if (typeof value === "boolean") {
      return value ? "green" : "gray";
    }
    if (value && typeof value === "object") {
      if (!value.enabled) return "gray";
      return value.reachable ? "green" : "yellow";
    }
    return "gray";
  }

  function renderServices(services) {
    const el = document.getElementById("services");
    el.innerHTML = "";
    for (const [key, label] of Object.entries(SERVICE_LABELS)) {
      const value = services ? services[key] : undefined;
      const row = document.createElement("div");
      row.className = "service-row";
      const dot = document.createElement("span");
      dot.className = "dot " + dotClassFor(key, value);
      row.appendChild(dot);
      const text = document.createElement("span");
      text.textContent = label;
      row.appendChild(text);
      el.appendChild(row);
    }
  }

  function renderAlerts(alerts) {
    const el = document.getElementById("alerts-feed");
    if (!alerts || alerts.length === 0) {
      el.innerHTML = "";
      const hint = document.createElement("div");
      hint.className = "empty-hint";
      hint.textContent = "Noch keine Einträge.";
      el.appendChild(hint);
      return;
    }
    el.innerHTML = "";
    for (const a of alerts) {
      const item = document.createElement("div");
      item.className = "alert-item";

      const meta = document.createElement("div");
      meta.className = "alert-meta";
      const stamp = (a.timestamp || "").slice(0, 16).replace("T", " ");
      meta.textContent = `${a.status || a.type || "Eintrag"} · ${stamp}`;
      item.appendChild(meta);

      const body = document.createElement("div");
      body.textContent = a.description || a.rationale || a.suggestion || "(keine Beschreibung)";
      item.appendChild(body);

      el.appendChild(item);
    }
  }

  function fmtUptime(seconds) {
    seconds = Math.max(0, Math.floor(seconds || 0));
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    if (h === 0) return `${m}m ${seconds % 60}s`;
    return `${h}h ${m}m`;
  }

  function applySnapshot(data) {
    document.getElementById("m-uptime").textContent = fmtUptime(data.uptime_seconds);
    document.getElementById("m-model").textContent = data.last_source || "noch keine Antwort";
    renderServices(data.services);
    renderAlerts(data.alerts);

    const week = data.metrics && data.metrics.week;
    if (week) {
      document.getElementById("m-local-pct").textContent = `${week.local_pct ?? 0}%`;
      document.getElementById("m-local-sub").textContent =
        `${week.local_requests ?? 0} lokal / ${week.api_requests ?? 0} API (7 Tage)`;
      document.getElementById("m-saved-sub").textContent =
        `~€${(week.saved_eur ?? 0).toFixed(2)} diese Woche gespart`;
    }
    const cost = data.metrics && data.metrics.today_cost_usd;
    document.getElementById("m-cost").textContent = cost !== undefined ? `$${cost.toFixed(4)}` : "–";
  }

  // ------------------------------------------------------------------
  // WebSocket — periodischer Snapshot alle 5s (Zieldatei 10.1.3), kein
  // Event-Strom wie bei der Electron-App. Reconnect bei Verbindungsverlust.
  // ------------------------------------------------------------------
  function connect() {
    const ws = new WebSocket(WS_URL);
    ws.onopen = () => {
      connLabel.textContent = "VERBUNDEN";
      connLabel.className = "connected";
    };
    ws.onclose = () => {
      connLabel.textContent = "GETRENNT — VERSUCHE ERNEUT…";
      connLabel.className = "disconnected";
      setTimeout(connect, 3000);
    };
    ws.onerror = () => {
      // onclose folgt automatisch
    };
    ws.onmessage = (event) => {
      try {
        applySnapshot(JSON.parse(event.data));
      } catch (err) {
        // ignorieren — nächster Snapshot in 5s
      }
    };
  }
  connect();

  // Bestehenden Verlauf initial laden (Zieldatei 10.1.4 GET
  // /api/interactions), damit der Chat nicht komplett leer startet.
  fetch("/api/interactions?limit=10")
    .then((r) => r.json())
    .then((data) => {
      const history = (data.interactions || []).slice().reverse();
      for (const entry of history) {
        messages.push({ role: "user", text: entry.user_text });
        messages.push({ role: "trinity", text: entry.trinity_text });
      }
      renderTranscript();
    })
    .catch(() => {});

  // ------------------------------------------------------------------
  // PWA: Service Worker registrieren (Zieldatei 10.3.11) — bewusst nach
  // allem anderen, kein Absturz falls der Browser das nicht unterstützt.
  // ------------------------------------------------------------------
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/service-worker.js").catch(() => {});
  }
})();
