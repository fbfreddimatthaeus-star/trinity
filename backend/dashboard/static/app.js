(() => {
  // Protokoll-abhängig statt hartcodiert "ws://" — echter Bug, real vom
  // Handy über die Tailscale-HTTPS-URL gefunden (2026-09-19): eine über
  // https:// geladene Seite darf laut Browser-Mixed-Content-Regel kein
  // unverschlüsseltes ws:// öffnen, die Verbindung blieb dadurch dauerhaft
  // bei "VERBINDE…" hängen (weder onopen noch onclose feuerten), obwohl
  // /api/chat (normales HTTPS) weiterhin problemlos funktionierte. `tailscale
  // serve` proxied WebSocket-Upgrades transparent zum lokalen Server, sobald
  // der Client korrekt wss:// anfragt.
  const WS_URL = `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/ws`;
  const connLabel = document.getElementById("conn");
  const transcript = document.getElementById("transcript");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("send-btn");

  // Zieldatei 10.2.7: "Verlauf der letzten 10 Nachrichten" — hält bewusst
  // nur die letzten 10 im Speicher, kein unbegrenztes Wachstum im Tab.
  let messages = [];

  // ------------------------------------------------------------------
  // Auth — Zieldatei 10.4 (GATE). Solange dashboard.auth.enabled
  // serverseitig false ist (Default), bleibt #lock-overlay permanent
  // [hidden] und nichts hier ändert sichtbares Verhalten (Regel 9).
  //
  // WICHTIG: WebAuthn (Fingerabdruck/Face ID) verlangt einen "secure
  // context" — HTTPS oder den WÖRTLICHEN Origin "localhost"/"127.0.0.1".
  // http://trinity.local:PORT und die LAN-IP (also der Handy-Zugriff aus
  // 10.3) sind das NICHT — dort ist window.PublicKeyCredential schlicht
  // undefined (live geprüft, siehe STATUS.md Phase 10). Der Fingerabdruck-
  // Button erscheint deshalb nur, wenn der Browser die API wirklich
  // anbietet; sonst bleibt PIN die einzige angebotene Option.
  // ------------------------------------------------------------------
  const TOKEN_KEY = "trinity_dashboard_token";
  let authToken = null;
  try { authToken = localStorage.getItem(TOKEN_KEY); } catch (err) { authToken = null; }

  function authHeaders() {
    return authToken ? { Authorization: `Bearer ${authToken}` } : {};
  }
  function saveToken(token) {
    authToken = token;
    try { localStorage.setItem(TOKEN_KEY, token); } catch (err) { /* privater Modus o.ä. — Regel 4 */ }
  }
  function clearToken() {
    authToken = null;
    try { localStorage.removeItem(TOKEN_KEY); } catch (err) { /* Regel 4 */ }
  }

  const webauthnAvailable = typeof window.PublicKeyCredential !== "undefined";
  const lockOverlay = document.getElementById("lock-overlay");
  const lockSetup = document.getElementById("lock-setup");
  const lockLogin = document.getElementById("lock-login");
  const lockMessage = document.getElementById("lock-message");
  const webauthnSetupBtn = document.getElementById("webauthn-setup-btn");
  const webauthnLoginBtn = document.getElementById("webauthn-login-btn");
  const webauthnUnavailableHint = document.getElementById("webauthn-unavailable-hint");
  const pinSetupForm = document.getElementById("pin-setup-form");
  const pinLoginForm = document.getElementById("pin-login-form");
  const logoutBtn = document.getElementById("logout-btn");
  const addFingerprintBtn = document.getElementById("add-fingerprint-btn");

  function showLock(configured) {
    lockOverlay.hidden = false;
    lockSetup.hidden = configured;
    lockLogin.hidden = !configured;
    webauthnSetupBtn.hidden = !webauthnAvailable;
    webauthnUnavailableHint.hidden = webauthnAvailable;
    webauthnLoginBtn.hidden = !webauthnAvailable;
  }
  function hideLock() {
    lockOverlay.hidden = true;
    lockMessage.textContent = "";
    loadHistory(); // 2026-10-28: der Verlauf braucht jetzt eine Sitzung — erst nach dem Entsperren laden
    refreshApprovals();
  }

  // Real beobachtet (2026-09-20): sobald irgendein Faktor (z.B. PIN)
  // eingerichtet ist, zeigte #lock-setup (mit dem einzigen "Gerät
  // registrieren"-Button) sich nie wieder — ein bereits angemeldeter
  // Nutzer hatte dadurch keine Möglichkeit, nachträglich noch einen
  // Fingerabdruck zu registrieren oder sich abzumelden, um PIN/Fingerabdruck
  // erneut zu testen. Server-seitig war das schon immer erlaubt
  // (can_modify_auth_setup() lässt jeden mit gültiger Session durch, siehe
  // auth.py) — es fehlten nur die Bedienelemente dafür. Diese zwei Buttons
  // im Header schließen die Lücke, ohne die Erstinstallation zu verändern.
  function updateAuthControls(status) {
    const loggedIn = Boolean(authToken);
    const enabled = Boolean(status && status.enabled);
    logoutBtn.hidden = !(enabled && loggedIn);
    const hasWebauthn = Boolean(status && Array.isArray(status.methods) && status.methods.includes("webauthn"));
    addFingerprintBtn.hidden = !(enabled && loggedIn && webauthnAvailable && !hasWebauthn);
  }

  async function checkAuth() {
    let status;
    try {
      status = await fetch("/api/auth/status").then((r) => r.json());
    } catch (err) {
      return; // Regel 4: kein Absturz — /api/chat räumt bei 401 selbst auf
    }
    updateAuthControls(status);
    if (!status.enabled) { hideLock(); return; }
    if (authToken) { hideLock(); return; } // optimistisch; ein 401 später zeigt das Overlay erneut
    showLock(status.configured);
  }

  async function logout() {
    try {
      await fetch("/api/auth/logout", { method: "POST", headers: authHeaders() });
    } catch (err) { /* Regel 4 — Session ist clientseitig ohnehin gleich weg */ }
    clearToken();
    checkAuth();
  }
  logoutBtn.addEventListener("click", logout);
  addFingerprintBtn.addEventListener("click", webauthnRegister);

  // Moderne Browser bieten PublicKeyCredential.parseCreationOptionsFromJSON/
  // parseRequestOptionsFromJSON + credential.toJSON() nativ an (live geprüft,
  // Chromium 151 — siehe STATUS.md Phase 10) — kein Eigenbau-Base64url/
  // ArrayBuffer-Konvertierungscode nötig.
  async function webauthnRegister() {
    lockMessage.textContent = "";
    try {
      const optionsJson = await fetch("/api/auth/webauthn/register/options", { headers: authHeaders() }).then((r) => r.json());
      const options = PublicKeyCredential.parseCreationOptionsFromJSON(optionsJson);
      const credential = await navigator.credentials.create({ publicKey: options });
      const verifyResp = await fetch("/api/auth/webauthn/register/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify(credential.toJSON()),
      }).then((r) => r.json());
      if (verifyResp.ok) { saveToken(verifyResp.token); await checkAuth(); }
      else lockMessage.textContent = verifyResp.message || "Registrierung fehlgeschlagen.";
    } catch (err) {
      lockMessage.textContent = "Registrierung fehlgeschlagen oder abgebrochen.";
    }
  }

  async function webauthnLogin() {
    lockMessage.textContent = "";
    try {
      const optionsJson = await fetch("/api/auth/webauthn/login/options").then((r) => r.json());
      const options = PublicKeyCredential.parseRequestOptionsFromJSON(optionsJson);
      const credential = await navigator.credentials.get({ publicKey: options });
      const verifyResp = await fetch("/api/auth/webauthn/login/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(credential.toJSON()),
      }).then((r) => r.json());
      if (verifyResp.ok) { saveToken(verifyResp.token); await checkAuth(); }
      else lockMessage.textContent = verifyResp.message || "Login fehlgeschlagen.";
    } catch (err) {
      lockMessage.textContent = "Login fehlgeschlagen oder abgebrochen.";
    }
  }

  webauthnSetupBtn.addEventListener("click", webauthnRegister);
  webauthnLoginBtn.addEventListener("click", webauthnLogin);

  pinSetupForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pin = document.getElementById("pin-setup-input").value.trim();
    const resp = await fetch("/api/auth/pin/set", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ pin }),
    }).then((r) => r.json()).catch(() => ({ ok: false, message: "Verbindung fehlgeschlagen." }));
    if (resp.ok) { saveToken(resp.token); await checkAuth(); }
    else lockMessage.textContent = resp.message || "Fehlgeschlagen.";
  });

  pinLoginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pin = document.getElementById("pin-login-input").value.trim();
    const resp = await fetch("/api/auth/pin/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    }).then((r) => r.json()).catch(() => ({ ok: false, message: "Verbindung fehlgeschlagen." }));
    if (resp.ok) { saveToken(resp.token); await checkAuth(); }
    else lockMessage.textContent = resp.message || "Falscher PIN.";
  });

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

  // 2026-10-27 (Nutzer-Auftrag) — Dateien wie im HUD (📎), auch vom Handy. Grenzen wie
  // electron/renderer/attachments.js; das Backend prüft sie ohnehin (attachments.py).
  const fileInput = document.getElementById("chat-file");
  const attachBtn = document.getElementById("attach-btn");
  const filesBox = document.getElementById("chat-files");
  const MAX_FILES = 3;
  const MAX_FILE_BYTES = 20 * 1024 * 1024;
  let pendingFiles = [];

  function renderFiles() {
    if (!filesBox) return;
    while (filesBox.firstChild) filesBox.removeChild(filesBox.firstChild);
    pendingFiles.forEach((file, index) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "file-chip";
      chip.textContent = `📎 ${file.name} ✕`;
      chip.title = "Datei entfernen";
      chip.addEventListener("click", () => { pendingFiles.splice(index, 1); renderFiles(); });
      filesBox.appendChild(chip);
    });
    filesBox.hidden = pendingFiles.length === 0;
  }

  function toBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(binary);
  }

  attachBtn?.addEventListener("click", () => fileInput?.click());
  fileInput?.addEventListener("change", () => {
    for (const file of Array.from(fileInput.files || [])) {
      if (pendingFiles.length >= MAX_FILES || file.size === 0 || file.size > MAX_FILE_BYTES) continue;
      pendingFiles.push(file);
    }
    fileInput.value = "";
    renderFiles();
  });

  async function sendMessage(text) {
    const files = pendingFiles;
    pendingFiles = [];
    renderFiles();
    const shown = [text, ...files.map((f) => `📎 ${f.name}`)].filter(Boolean).join("\n");
    messages.push({ role: "user", text: shown });
    renderTranscript();
    sendBtn.disabled = true;
    try {
      const attachments = await Promise.all(
        files.map(async (f) => ({ name: f.name, size: f.size, data: toBase64(await f.arrayBuffer()) })),
      );
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify(attachments.length ? { text, attachments } : { text }),
      });
      if (res.status === 401) {
        // Zieldatei 10.4: Session abgelaufen/ungültig — Sperrbildschirm
        // erneut zeigen statt einer verwirrenden Fehlermeldung im Chat.
        clearToken();
        checkAuth();
        messages.pop(); // die gerade gesendete Nachricht kam nie an
        return;
      }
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
    if (!text && !pendingFiles.length) return;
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

  // ------------------------------------------------------------------
  // Freigaben (2026-11-11, Vorschlag 4 der Bestandsaufnahme): offene Rückfragen mit Ja/Nein, auch ohne Telegram.
  // Der Server verlangt dafür IMMER eine Anmeldung (403 ohne PIN/Passkey, 401 ohne gültige Sitzung).
  // ------------------------------------------------------------------
  const APPROVAL_KIND = { payment: "Zahlung", budget: "Budget", goal: "Ziel", self_dev: "Selbstentwicklung" };
  let approvalsBusy = false;
  function approvalsHint(text) {
    const el = document.getElementById("approvals");
    el.replaceChildren();
    const hint = document.createElement("div");
    hint.className = "empty-hint";
    hint.textContent = text;
    el.appendChild(hint);
  }
  function renderApprovals(items) {
    if (!items.length) return approvalsHint("Keine offenen Freigaben.");
    const el = document.getElementById("approvals");
    el.replaceChildren();
    for (const a of items) {
      const item = document.createElement("div");
      item.className = "alert-item";
      const meta = document.createElement("div");
      meta.className = "alert-meta";
      meta.textContent = APPROVAL_KIND[a.kind] || a.kind;
      const body = document.createElement("div");
      body.textContent = a.text || "";
      const row = document.createElement("div");
      row.style.display = "flex";
      row.style.gap = "8px";
      row.style.marginTop = "8px";
      for (const [label, approve] of [["Ja", true], ["Nein", false]]) {
        const btn = document.createElement("button");
        btn.className = "header-btn";
        btn.type = "button";
        btn.textContent = label;
        btn.addEventListener("click", () => decideApproval(a, approve, row));
        row.appendChild(btn);
      }
      item.append(meta, body, row);
      el.appendChild(item);
    }
  }
  async function refreshApprovals() {
    if (approvalsBusy) return;
    if (!authToken) return approvalsHint("Freigaben nur angemeldet (PIN oder Fingerabdruck).");
    approvalsBusy = true;
    try {
      const r = await fetch("/api/approvals", { headers: authHeaders() });
      if (r.status === 403) return approvalsHint("Freigaben gibt es hier nur mit eingeschalteter Anmeldung (PIN oder Passkey).");
      if (r.status === 401) return approvalsHint("Bitte neu anmelden, um Freigaben zu sehen.");
      if (!r.ok) return;
      renderApprovals((await r.json()).approvals || []);
    } catch (err) {
      // nächster Versuch mit dem nächsten Snapshot
    } finally {
      approvalsBusy = false;
    }
  }
  async function decideApproval(a, approve, row) {
    for (const btn of row.querySelectorAll("button")) btn.disabled = true;
    const msg = document.getElementById("approvals-msg");
    try {
      const r = await fetch("/api/approvals/decide", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify({ kind: a.kind, id: a.id, approve }),
      });
      const data = await r.json().catch(() => ({}));
      msg.textContent = data.message || (r.ok ? "Entschieden." : "Nicht entschieden.");
      if (r.ok && dockBridge && dockBridge.isEmbedded()) {
        dockBridge.notify(data.message || "Freigabe entschieden.");
      }
    } catch (err) {
      msg.textContent = "Keine Verbindung — nicht entschieden.";
    }
    refreshApprovals();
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
    // 2026-10-28: mit Anmeldung verlangt auch der Status-WebSocket die Sitzung (Browser-WebSockets senden keine
    // Header, deshalb als ?token=); ohne gültige schließt der Server mit 4401
    const ws = new WebSocket(authToken ? `${WS_URL}?token=${encodeURIComponent(authToken)}` : WS_URL);
    ws.onopen = () => {
      connLabel.textContent = "VERBUNDEN";
      connLabel.className = "connected";
    };
    ws.onclose = (event) => {
      connLabel.textContent = "GETRENNT — VERSUCHE ERNEUT…";
      connLabel.className = "disconnected";
      if (event.code === 4401) {
        if (authToken) clearToken();
        checkAuth();
      }
      setTimeout(connect, 3000);
    };
    ws.onerror = () => {
      // onclose folgt automatisch
    };
    ws.onmessage = (event) => {
      try {
        applySnapshot(JSON.parse(event.data));
        refreshApprovals();
      } catch (err) {
        // ignorieren — nächster Snapshot in 5s
      }
    };
  }

  // Bestehenden Verlauf laden (Zieldatei 10.1.4 GET /api/interactions), damit der Chat nicht komplett leer startet —
  // einmal, sobald er lesbar ist (ohne Anmeldung sofort, mit Anmeldung nach dem Entsperren, siehe hideLock).
  let historyLoaded = false;
  function loadHistory() {
    if (historyLoaded) return;
    fetch("/api/interactions?limit=10", { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data || historyLoaded) return;
        historyLoaded = true;
        const history = (data.interactions || []).slice().reverse();
        messages = [...history.flatMap((entry) => [
          { role: "user", text: entry.user_text },
          { role: "trinity", text: entry.trinity_text },
        ]), ...messages];
        renderTranscript();
      })
      .catch(() => {});
  }
  // ------------------------------------------------------------------
  // Trinity Dock Protocol v1.0 (optional, nur im Workspace-Iframe aktiv)
  // ------------------------------------------------------------------
  let dockBridge = null;
  const dockBanner = document.getElementById("dock-banner");
  const dockContextLabel = document.getElementById("dock-context-label");
  const dockUserLabel = document.getElementById("dock-user-label");

  function renderDockContext(ctx) {
    if (!dockBanner || !ctx) return;
    const parts = [];
    if (ctx.organization && ctx.organization.name) parts.push(ctx.organization.name);
    if (ctx.activeContext && ctx.activeContext.label) parts.push(ctx.activeContext.label);
    if (dockContextLabel) dockContextLabel.textContent = parts.join(" · ") || "Trinity Workspace";
    if (dockUserLabel) {
      dockUserLabel.textContent = ctx.user && ctx.user.displayName
        ? (ctx.user.role ? `${ctx.user.displayName} (${ctx.user.role})` : ctx.user.displayName)
        : "";
    }
    dockBanner.hidden = false;
  }

  async function initDock() {
    if (!window.TrinityDock) return;
    try {
      const cfg = await fetch("/api/dock/config").then((r) => (r.ok ? r.json() : null));
      if (!cfg || !cfg.workspace_origin) return;
      dockBridge = window.TrinityDock.create({
        expectedOrigin: cfg.workspace_origin,
        win: window,
        onContext: renderDockContext,
      });
      if (dockBridge.isEmbedded()) {
        document.body.classList.add("dock-embedded");
      }
    } catch (err) {
      // Standalone bleibt unberührt (Regel 4)
    }
  }

  connect();
  checkAuth();
  initDock();

  // ------------------------------------------------------------------
  // PWA: Service Worker registrieren (Zieldatei 10.3.11) — bewusst nach
  // allem anderen, kein Absturz falls der Browser das nicht unterstützt.
  // ------------------------------------------------------------------
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/service-worker.js").catch(() => {});
  }
})();
