// TRINITY — Renderer: Waveform-Animation + WebSocket-Client zum Python-Backend.
// Default: nur Waveform sichtbar. State: idle (ruhiger Puls, cyan gedaempft),
// listening (cyan, aktiv), speaking (weiss, aktiv).
//
// Punkt 2/3 (2026-08-30): Builder und Projektion sind Seiten-Panels im
// selben Fenster (kein eigenes Builder-Fenster mehr) — sidePanelState haelt
// fest, welches der beiden (falls ueberhaupt eines) gerade offen ist.

const canvas = document.getElementById('waveform');
const ctx = canvas.getContext('2d');
const statusText = document.getElementById('status-text');
const responseText = document.getElementById('response-text');
const panelEl = document.getElementById('panel');
const panelTitleEl = document.getElementById('panel-title');
const panelFieldsEl = document.getElementById('panel-fields');

let panelCloseTimer = null;
const PANEL_AUTO_CLOSE_MS = 12000;

function showPanel(data) {
  if (!data) return;
  panelTitleEl.textContent = data.title || '';
  panelFieldsEl.innerHTML = '';
  (data.fields || []).forEach(([key, value]) => {
    const row = document.createElement('div');
    row.className = 'panel-row';
    const k = document.createElement('span');
    k.className = 'key';
    k.textContent = key;
    const v = document.createElement('span');
    v.className = 'value';
    v.textContent = value;
    row.appendChild(k);
    row.appendChild(v);
    panelFieldsEl.appendChild(row);
  });
  panelEl.classList.add('open');

  clearTimeout(panelCloseTimer);
  panelCloseTimer = setTimeout(() => panelEl.classList.remove('open'), PANEL_AUTO_CLOSE_MS);
}

function hidePanel() {
  clearTimeout(panelCloseTimer);
  panelEl.classList.remove('open');
}

// --- Seiten-Panel: Builder + Projektion (Punkt 2/3) -------------------------

const sidePanelEl = document.getElementById('side-panel');
const builderContentEl = document.getElementById('builder-content');
const projectionContentEl = document.getElementById('projection-content');

let sidePanelState = 'none'; // 'none' | 'builder' | 'project'

function openBuilderPanel() {
  sidePanelState = 'builder';
  sidePanelEl.classList.add('open');
  builderContentEl.classList.add('active');
  projectionContentEl.classList.remove('active');
  window.trinityAPI.expandSidePanel('builder');
  loadBuilderOverview();
}

function closeBuilderPanel() {
  if (sidePanelState !== 'builder') return;
  sidePanelState = 'none';
  sidePanelEl.classList.remove('open');
  builderContentEl.classList.remove('active');
  window.trinityAPI.collapseSidePanel();
}

function toggleBuilderPanel() {
  if (sidePanelState === 'builder') {
    closeBuilderPanel();
  } else {
    openBuilderPanel();
  }
}

function openProjectPanel(data) {
  sidePanelState = 'project';
  sidePanelEl.classList.add('open');
  projectionContentEl.classList.add('active');
  builderContentEl.classList.remove('active');
  window.trinityAPI.expandSidePanel('project');
  renderProjection(data);
}

function closeProjectPanel() {
  sidePanelState = 'none';
  sidePanelEl.classList.remove('open');
  projectionContentEl.classList.remove('active');
  window.trinityAPI.collapseSidePanel();
  clearProjection();
}

// --- Builder-Inhalt (Quick-Access/Routing/Vault/Stimme) ---------------------
// Portiert aus dem vorherigen eigenstaendigen Builder-Fenster (builder.js).

const qaListEl = document.getElementById('quick-access-list');
const qaInputEl = document.getElementById('quick-access-input');
const qaAddBtn = document.getElementById('quick-access-add-btn');
const qaStatusEl = document.getElementById('quick-access-status');
const routingInfoEl = document.getElementById('routing-info');
const vaultInfoEl = document.getElementById('vault-info');
const voiceInfoEl = document.getElementById('voice-info');

let currentQuickAccessApps = [];

// Haelt das 60s-Auto-Close-Fenster im Main-Prozess am Leben, solange der
// Nutzer tatsaechlich mit dem Builder-Panel interagiert (throttled, kein IPC-Spam).
let lastActivityPing = 0;
function reportActivity() {
  if (sidePanelState !== 'builder') return;
  const now = Date.now();
  if (now - lastActivityPing > 4000) {
    lastActivityPing = now;
    window.trinityAPI.reportActivity();
  }
}
['mousemove', 'mousedown', 'keydown'].forEach((evt) => {
  window.addEventListener(evt, reportActivity);
});

function renderInfoGrid(el, rows) {
  el.innerHTML = '';
  rows.forEach(([key, value]) => {
    const row = document.createElement('div');
    row.className = 'info-row';
    const k = document.createElement('span');
    k.className = 'info-key';
    k.textContent = key;
    const v = document.createElement('span');
    v.className = 'info-value';
    v.textContent = value;
    row.appendChild(k);
    row.appendChild(v);
    el.appendChild(row);
  });
}

function renderQuickAccessList() {
  qaListEl.innerHTML = '';
  currentQuickAccessApps.forEach((name, idx) => {
    const chip = document.createElement('div');
    chip.className = 'qa-chip';

    const label = document.createElement('span');
    label.textContent = name;

    const removeBtn = document.createElement('span');
    removeBtn.className = 'qa-remove';
    removeBtn.textContent = '×';
    removeBtn.addEventListener('click', () => {
      currentQuickAccessApps.splice(idx, 1);
      saveQuickAccess();
    });

    chip.appendChild(label);
    chip.appendChild(removeBtn);
    qaListEl.appendChild(chip);
  });
}

async function saveQuickAccess() {
  renderQuickAccessList();
  const result = await window.trinityAPI.updateQuickAccess(currentQuickAccessApps);
  qaStatusEl.textContent = result.ok
    ? 'Gespeichert — die Shell übernimmt es beim nächsten Start.'
    : `Fehler beim Speichern: ${result.error}`;
  qaStatusEl.classList.toggle('error', !result.ok);
}

qaAddBtn.addEventListener('click', () => {
  const name = qaInputEl.value.trim();
  if (!name) return;
  currentQuickAccessApps.push(name);
  qaInputEl.value = '';
  saveQuickAccess();
});

qaInputEl.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') qaAddBtn.click();
});

async function loadBuilderOverview() {
  const overview = await window.trinityAPI.getBuilderOverview();
  if (!overview.ok) {
    qaStatusEl.textContent = `Konnte settings.json nicht lesen: ${overview.error}`;
    qaStatusEl.classList.add('error');
    return;
  }

  currentQuickAccessApps = overview.quickAccessApps.slice();
  renderQuickAccessList();

  renderInfoGrid(routingInfoEl, [
    ['Lokales Modell (Standard)', overview.routing.localModelDefault || '—'],
    ['Lokales Modell (Fallback)', overview.routing.localModelFallback || '—'],
    ['Coding-Modell', overview.routing.coderModel || '—'],
    ['Lokales LLM aktiv', overview.routing.localEnabled ? 'Ja' : 'Nein'],
    ['Windows-Steuerung aktiv', overview.routing.windowsAgentEnabled ? 'Ja' : 'Nein'],
    ['Shell aktiv', overview.routing.shellEnabled ? 'Ja' : 'Nein'],
  ]);

  renderInfoGrid(vaultInfoEl, [
    ['Vault-Pfad', overview.obsidianVaultPath || '(nicht gesetzt)'],
  ]);

  renderInfoGrid(voiceInfoEl, [
    ['Aktuelle Stimmdatei', overview.voiceFile || '(Standardstimme aktiv)'],
  ]);
}

// --- Projektions-Inhalt (Webseite/Bild/Video) -------------------------------

const projectionStatusEl = document.getElementById('projection-status-text');
const projectionEmptyEl = document.getElementById('projection-empty');
const projectionWebviewEl = document.getElementById('projection-webview');
const projectionImageEl = document.getElementById('projection-image');
const projectionVideoEl = document.getElementById('projection-video');

function isYouTubeUrl(src) {
  return /youtube\.com|youtu\.be/i.test(src || '');
}

function toYouTubeEmbedUrl(src) {
  try {
    const u = new URL(src);
    let id = u.searchParams.get('v');
    if (!id && u.hostname.includes('youtu.be')) id = u.pathname.slice(1);
    return id ? `https://www.youtube.com/embed/${id}` : src;
  } catch (e) {
    return src;
  }
}

function toDisplaySrc(src, isWebPage) {
  // Lokaler Windows-/Unix-Pfad -> file://-URL. Bereits vollstaendige
  // http(s)-URLs bleiben unveraendert. Eine Domain ohne Protokoll
  // (z.B. "example.com", nur bei Webseiten relevant) bekommt https:// voran.
  if (/^[a-zA-Z]:[\\/]/.test(src)) {
    return 'file:///' + src.replace(/\\/g, '/');
  }
  if (src.startsWith('/')) {
    return 'file://' + src;
  }
  if (isWebPage && !/^https?:\/\//i.test(src)) {
    return 'https://' + src;
  }
  return src;
}

function hideAllProjectionMedia() {
  [projectionWebviewEl, projectionImageEl, projectionVideoEl].forEach((el) => el.classList.add('hidden'));
}

function renderProjection(data) {
  hideAllProjectionMedia();
  projectionVideoEl.pause();
  projectionVideoEl.removeAttribute('src');
  projectionWebviewEl.src = 'about:blank';
  projectionImageEl.removeAttribute('src');
  projectionEmptyEl.classList.add('hidden');
  projectionStatusEl.textContent = data.title || '';

  if (data.kind === 'image') {
    projectionImageEl.src = toDisplaySrc(data.src, false);
    projectionImageEl.classList.remove('hidden');
  } else if (data.kind === 'video' && isYouTubeUrl(data.src)) {
    projectionWebviewEl.src = toYouTubeEmbedUrl(data.src);
    projectionWebviewEl.classList.remove('hidden');
  } else if (data.kind === 'video') {
    projectionVideoEl.src = toDisplaySrc(data.src, false);
    projectionVideoEl.classList.remove('hidden');
    projectionVideoEl.play().catch(() => {});
  } else {
    // 'url' — normale Webseite im Webview (nodeintegration/contextIsolation
    // der Guest-Seite siehe index.html-Attribute).
    projectionWebviewEl.src = toDisplaySrc(data.src, true);
    projectionWebviewEl.classList.remove('hidden');
  }
}

function clearProjection() {
  hideAllProjectionMedia();
  projectionVideoEl.pause();
  projectionVideoEl.removeAttribute('src');
  projectionWebviewEl.src = 'about:blank';
  projectionImageEl.removeAttribute('src');
  projectionStatusEl.textContent = '';
  projectionEmptyEl.classList.remove('hidden');
}

// --- Waveform + WebSocket ----------------------------------------------------

const COLORS = {
  idle: 'rgba(0, 212, 255, 0.35)',
  listening: '#00d4ff',
  speaking: '#ffffff',
};

let state = 'idle';
let phase = 0;
let ws = null;
let reconnectTimer = null;
let heartbeatInterval = null;
let heartbeatTimeout = null;
const HEARTBEAT_INTERVAL_MS = 15000;
const HEARTBEAT_TIMEOUT_MS = 5000;

function resizeCanvas() {
  const rect = canvas.getBoundingClientRect();
  canvas.width = rect.width * window.devicePixelRatio;
  canvas.height = rect.height * window.devicePixelRatio;
  ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
}

function drawWaveform() {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  ctx.clearRect(0, 0, w, h);

  const color = COLORS[state] || COLORS.idle;
  const bars = 40;
  const barWidth = w / bars;
  const amplitudeBase = state === 'idle' ? 4 : 22;
  const speed = state === 'idle' ? 0.03 : 0.18;

  ctx.fillStyle = color;
  ctx.shadowColor = color;
  ctx.shadowBlur = state === 'idle' ? 4 : 14;

  for (let i = 0; i < bars; i++) {
    const t = phase + i * 0.35;
    const amp = amplitudeBase * (0.4 + 0.6 * Math.abs(Math.sin(t)));
    const barHeight = Math.max(2, amp + (state !== 'idle' ? Math.random() * 6 : 0));
    const x = i * barWidth + barWidth * 0.25;
    const y = h / 2 - barHeight / 2;
    ctx.fillRect(x, y, barWidth * 0.5, barHeight);
  }

  phase += speed;
  requestAnimationFrame(drawWaveform);
}

function setState(newState) {
  state = newState;
  statusText.textContent = {
    idle: 'TRINITY',
    listening: 'HÖRT ZU',
    speaking: 'ANTWORTET',
  }[newState] || 'TRINITY';
}

function stopHeartbeat() {
  clearInterval(heartbeatInterval);
  clearTimeout(heartbeatTimeout);
  heartbeatInterval = null;
  heartbeatTimeout = null;
}

function startHeartbeat() {
  stopHeartbeat();
  heartbeatInterval = setInterval(() => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: 'ping' }));
    // Kommt binnen HEARTBEAT_TIMEOUT_MS kein 'pong', gilt die Verbindung als tot
    // (kann bei Netzwerkproblemen passieren, ohne dass onclose zuverlaessig feuert) —
    // erzwungenes Schliessen stoesst darueber den normalen Reconnect an.
    heartbeatTimeout = setTimeout(() => {
      console.warn('Kein Pong vom Backend erhalten, erzwinge Reconnect.');
      ws.close();
    }, HEARTBEAT_TIMEOUT_MS);
  }, HEARTBEAT_INTERVAL_MS);
}

function connectWebSocket(port) {
  ws = new WebSocket(`ws://localhost:${port}`);

  ws.onopen = () => {
    console.log('Mit Trinity-Backend verbunden.');
    clearTimeout(reconnectTimer);
    startHeartbeat();
  };

  ws.onmessage = (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch (e) {
      return;
    }

    if (msg.type === 'pong') {
      clearTimeout(heartbeatTimeout);
    } else if (msg.type === 'state') {
      setState(msg.state);
      if (msg.state === 'listening') {
        responseText.textContent = '';
        hidePanel();
      }
    } else if (msg.type === 'response') {
      responseText.textContent = msg.text;
    } else if (msg.type === 'panel') {
      showPanel(msg.data);
    } else if (msg.type === 'builder') {
      // Punkt 2: Sprachbefehl "Builder öffnen/schließen" -> Seiten-Panel togglen.
      if (msg.state === 'open') openBuilderPanel();
      else if (msg.state === 'close') closeBuilderPanel();
    } else if (msg.type === 'project') {
      // Punkt 3: Webseite/Bild/Video im Hauptfenster zeigen oder ausblenden.
      if (msg.action === 'show') openProjectPanel(msg);
      else if (msg.action === 'clear') closeProjectPanel();
    } else if (msg.type === 'notify') {
      // Windows-Toast fuer Meldungen ohne Sprachausgabe (z.B. Self-Optimize-
      // Vorschlag, Wochenreport) — laeuft unabhaengig davon ob das HUD sichtbar ist.
      try {
        new Notification(msg.title || 'Trinity', { body: msg.body || '' });
      } catch (e) {
        console.warn('Notification fehlgeschlagen:', e);
      }
    }
  };

  ws.onclose = () => {
    stopHeartbeat();
    reconnectTimer = setTimeout(() => connectWebSocket(port), 2000);
  };

  ws.onerror = () => {
    ws.close();
  };
}

function activate() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'activate' }));
  }
}

window.addEventListener('DOMContentLoaded', async () => {
  resizeCanvas();
  drawWaveform();

  const port = await window.trinityAPI.getWsPort();
  connectWebSocket(port);

  window.trinityAPI.onActivate(() => activate());
  window.trinityAPI.onMuteToggle((muted) => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'mute', muted }));
    }
  });
  // Win+B (Hotkey aus main.js) -> Builder-Panel togglen.
  window.trinityAPI.onToggleBuilder(() => toggleBuilderPanel());
  // 60s Inaktivitaet im Builder-Panel -> automatisch schliessen.
  window.trinityAPI.onSidePanelAutoClose(() => closeBuilderPanel());
});

window.addEventListener('resize', resizeCanvas);
