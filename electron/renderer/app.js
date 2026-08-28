// TRINITY — Renderer: Waveform-Animation + WebSocket-Client zum Python-Backend.
// Default: nur Waveform sichtbar. State: idle (ruhiger Puls, cyan gedaempft),
// listening (cyan, aktiv), speaking (weiss, aktiv).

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
    } else if (msg.type === 'open_builder') {
      // TrinityOS Phase D: Sprachbefehl "Trinity Builder" erkannt -> Fenster
      // im Main-Prozess oeffnen (gleiche Wirkung wie Hotkey Win+B).
      window.trinityAPI.requestOpenBuilder();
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
});

window.addEventListener('resize', resizeCanvas);
