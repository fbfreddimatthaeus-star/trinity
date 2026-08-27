// TRINITY — Renderer: Waveform-Animation + WebSocket-Client zum Python-Backend.
// Default: nur Waveform sichtbar. State: idle (ruhiger Puls, cyan gedaempft),
// listening (cyan, aktiv), speaking (weiss, aktiv).

const canvas = document.getElementById('waveform');
const ctx = canvas.getContext('2d');
const statusText = document.getElementById('status-text');
const responseText = document.getElementById('response-text');

const COLORS = {
  idle: 'rgba(0, 212, 255, 0.35)',
  listening: '#00d4ff',
  speaking: '#ffffff',
};

let state = 'idle';
let phase = 0;
let ws = null;
let reconnectTimer = null;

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

function connectWebSocket(port) {
  ws = new WebSocket(`ws://localhost:${port}`);

  ws.onopen = () => {
    console.log('Mit Trinity-Backend verbunden.');
    clearTimeout(reconnectTimer);
  };

  ws.onmessage = (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch (e) {
      return;
    }

    if (msg.type === 'state') {
      setState(msg.state);
      if (msg.state === 'listening') responseText.textContent = '';
    } else if (msg.type === 'response') {
      responseText.textContent = msg.text;
    }
  };

  ws.onclose = () => {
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
});

window.addEventListener('resize', resizeCanvas);
