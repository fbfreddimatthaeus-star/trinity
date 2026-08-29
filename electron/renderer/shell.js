// TRINITY Shell — Renderer für das permanente Desktop-Overlay (Phase C).
// Verbindet sich mit demselben Backend-WebSocket wie die Hauptapp (mehrere
// Clients sind bereits unterstützt, main.py broadcastet an alle) und zeigt
// Uhrzeit/Datum, eine Mini-Waveform (Idle-Puls, aktiv bei listening/speaking),
// eine konfigurierbare Quick-Access-Leiste und HUD-Benachrichtigungen statt
// Windows-Toasts.

const clockEl = document.getElementById('clock');
const dateEl = document.getElementById('date');
const contextEl = document.getElementById('context-line');
const canvas = document.getElementById('shell-waveform');
const ctx = canvas.getContext('2d');
const statusEl = document.getElementById('shell-status');
const responseEl = document.getElementById('shell-response');
const quickAccessEl = document.getElementById('quick-access');
const notifyStackEl = document.getElementById('notify-stack');
const clockBoxEl = document.getElementById('clock-box');
const centerStageEl = document.getElementById('center-stage');

const COLORS = {
  idle: 'rgba(0, 212, 255, 0.3)',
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
  const bars = 28;
  const barWidth = w / bars;
  const amplitudeBase = state === 'idle' ? 3 : 18;
  const speed = state === 'idle' ? 0.025 : 0.16;

  ctx.fillStyle = color;
  ctx.shadowColor = color;
  ctx.shadowBlur = state === 'idle' ? 3 : 12;

  for (let i = 0; i < bars; i++) {
    const t = phase + i * 0.4;
    const amp = amplitudeBase * (0.4 + 0.6 * Math.abs(Math.sin(t)));
    const barHeight = Math.max(2, amp + (state !== 'idle' ? Math.random() * 4 : 0));
    const x = i * barWidth + barWidth * 0.25;
    const y = h / 2 - barHeight / 2;
    ctx.fillRect(x, y, barWidth * 0.5, barHeight);
  }

  phase += speed;
  requestAnimationFrame(drawWaveform);
}

function setState(newState) {
  state = newState;
  statusEl.textContent = {
    idle: 'TRINITY',
    listening: 'HÖRT ZU',
    speaking: 'ANTWORTET',
  }[newState] || 'TRINITY';
}

function updateClock() {
  const now = new Date();
  clockEl.textContent = now.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  dateEl.textContent = now.toLocaleDateString('de-DE', {
    weekday: 'long', day: '2-digit', month: 'long',
  });
}

// Hinweis: Der Zielbildschirm wird jetzt komplett Trinity zugeteilt (siehe
// trinity-shell.js resolveTargetDisplay/createShellWindow) statt als
// Klick-durchlaessiges Overlay ueber dem normalen Desktop zu laufen. Deshalb
// hier bewusst KEIN Hover-basiertes Umschalten von Klick-Durchleitung mehr —
// das wuerde beim Verlassen einer HUD-Karte versehentlich den ganzen
// Bildschirm durchklickbar machen. window.trinityShellAPI.setInteractive
// bleibt als IPC-Bruecke verfuegbar, falls ein kuenftiges Design (siehe
// Nutzer-Redesign) gezielte Klick-Durchleitungs-Zonen braucht.
function registerInteractiveZone(_el) {}

function showHudNotification(title, body) {
  const card = document.createElement('div');
  card.className = 'hud-card notify-card';

  const titleEl = document.createElement('div');
  titleEl.className = 'notify-title';
  titleEl.textContent = title || 'TRINITY';

  const bodyEl = document.createElement('div');
  bodyEl.className = 'notify-body';
  bodyEl.textContent = body || '';

  card.appendChild(titleEl);
  card.appendChild(bodyEl);
  notifyStackEl.appendChild(card);
  registerInteractiveZone(card);

  setTimeout(() => {
    card.classList.add('fade-out');
    setTimeout(() => card.remove(), 400);
  }, 8000);
}

function buildQuickAccess(apps) {
  quickAccessEl.innerHTML = '';
  (apps || []).forEach((name) => {
    const btn = document.createElement('div');
    btn.className = 'quick-app';
    btn.textContent = name;
    btn.addEventListener('click', () => {
      // Nutzt denselben 'windows'-Intent wie Phase B (App öffnen) —
      // keine neue Logik nötig, läuft über den bereits getesteten Pfad.
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'text_input', text: `Öffne ${name}` }));
      }
    });
    quickAccessEl.appendChild(btn);
  });
}

function connectWebSocket(port) {
  ws = new WebSocket(`ws://localhost:${port}`);

  ws.onopen = () => {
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
      if (msg.state === 'listening') responseEl.textContent = '';
    } else if (msg.type === 'response') {
      responseEl.textContent = msg.text;
    } else if (msg.type === 'notify') {
      // Auf der Shell erscheinen Meldungen als HUD-Overlay statt als
      // Windows-Toast (Phase-C-Vorgabe). Die Hauptapp zeigt weiterhin
      // zusätzlich einen echten Toast — beides stört sich nicht.
      showHudNotification(msg.title, msg.body);
    }
  };

  ws.onclose = () => {
    reconnectTimer = setTimeout(() => connectWebSocket(port), 2000);
  };

  ws.onerror = () => {
    ws.close();
  };
}

window.addEventListener('DOMContentLoaded', async () => {
  updateClock();
  setInterval(updateClock, 15000);
  resizeCanvas();
  drawWaveform();

  registerInteractiveZone(clockBoxEl);
  registerInteractiveZone(centerStageEl);
  registerInteractiveZone(quickAccessEl);

  const settings = await window.trinityShellAPI.getSettings();
  buildQuickAccess(settings.quick_access_apps);

  const port = await window.trinityShellAPI.getWsPort();
  connectWebSocket(port);
});

window.addEventListener('resize', resizeCanvas);
