// TRINITY Ambient Display — Renderer (siehe TRINITY_DISPLAY_SPEC.md)
// Drei Modi in einem Fenster: ambient (Standard), builder, stage.
// Steuert Kugel + Hintergrundlicht (orb.js), die vier Ambient-Ecken, den
// Builder-Graph und die Stage-Vorschau — alles ueber denselben WS-Client
// wie die Hauptapp (state/response/panel/notify/open_builder/finance/stage).

const bgCanvas = document.getElementById('bg-canvas');
const orbCanvas = document.getElementById('orb-canvas');
const orbLine = document.getElementById('orb-line');

const orb = createOrbRenderer(orbCanvas, bgCanvas);
orb.start();

let currentMode = 'ambient';
let modeReturnTimer = null;
const MODE_AUTO_RETURN_MS = 60000;

function setMode(mode) {
  currentMode = mode;
  document.body.classList.remove('mode-ambient', 'mode-builder', 'mode-stage');
  document.body.classList.add(`mode-${mode}`);

  clearTimeout(modeReturnTimer);
  if (mode !== 'ambient') {
    modeReturnTimer = setTimeout(() => setMode('ambient'), MODE_AUTO_RETURN_MS);
  }
}

function bumpModeTimer() {
  if (currentMode === 'ambient') return;
  clearTimeout(modeReturnTimer);
  modeReturnTimer = setTimeout(() => setMode('ambient'), MODE_AUTO_RETURN_MS);
}

// --- Uhr / Datum / Sitzungsdauer -------------------------------------------
const clockEl = document.getElementById('clock');
const clockDateEl = document.getElementById('clock-date');
const sessionDurationEl = document.getElementById('session-duration');
const sessionStart = Date.now();

function updateClock() {
  const now = new Date();
  clockEl.textContent = now.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  clockDateEl.textContent = now.toLocaleDateString('de-DE', {
    weekday: 'long', day: '2-digit', month: 'long',
  });
  const mins = Math.floor((Date.now() - sessionStart) / 60000);
  sessionDurationEl.textContent = mins < 1 ? 'gerade gestartet' : `seit ${mins} Min. aktiv`;
}

// --- Zustand -> Kugel + Statuszeile -----------------------------------------
const STATE_LINES = {
  idle: 'Hey Jarvis — oder Win+J.',
  listening: '...',
  thinking: '...',
  speaking: '...',
};

function handleState(msg) {
  orb.setState(msg.state);
  if (msg.state === 'idle') {
    orbLine.textContent = STATE_LINES.idle;
  } else if (msg.state === 'listening') {
    orbLine.textContent = 'Ich höre zu ...';
  } else if (msg.state === 'speaking') {
    orbLine.textContent = lastResponseText || '...';
  }
}

let lastResponseText = '';

// --- Service-Status (oben rechts) -------------------------------------------
const serviceStatusEl = document.getElementById('service-status');
const screen2LineEl = document.getElementById('screen2-line');

// Backend-Status kommt live vom WS-Verbindungsstatus. Ollama/Whisper/Wake-Word
// kommen jetzt aus einem echten periodischen Healthcheck vom Backend (WS-Typ
// 'service_status', siehe main.py start_health_check_thread) statt aus einem
// optimistischen Platzhalter — bis der erste Snapshot ankommt, zeigen sie
// 'warn' (unbekannt) statt faelschlich 'ok'.
let backendConnected = false;
let lastOverview = null;
let lastServiceStatus = null; // {whisper, wake_word, ollama} oder null vor dem ersten Snapshot

function statusFor(value) {
  // true -> 'ok', false -> 'off', null/undefined (noch kein Snapshot, oder
  // z.B. Ollama deaktiviert -> 'ollama' ist dann explizit null) -> 'warn'.
  if (value === true) return 'ok';
  if (value === false) return 'off';
  return 'warn';
}

function renderServiceStatus() {
  const rows = [
    ['Backend', backendConnected ? 'ok' : 'off'],
    ['Ollama', backendConnected ? statusFor(lastServiceStatus && lastServiceStatus.ollama) : 'off'],
    [
      lastOverview ? `Modell: ${lastOverview.routing.localModelDefault || '—'}` : 'Modell: —',
      backendConnected ? 'ok' : 'off',
    ],
    ['Whisper', backendConnected ? statusFor(lastServiceStatus && lastServiceStatus.whisper) : 'off'],
    ['Wake-Word', backendConnected ? statusFor(lastServiceStatus && lastServiceStatus.wake_word) : 'off'],
  ];
  serviceStatusEl.innerHTML = '';
  rows.forEach(([label, status]) => {
    const row = document.createElement('div');
    row.className = 'status-line';
    const dot = document.createElement('span');
    dot.className = `status-dot ${status === 'warn' ? 'warn' : status === 'off' ? 'bad' : ''}`;
    const text = document.createElement('span');
    text.textContent = label;
    row.appendChild(text);
    row.appendChild(dot);
    serviceStatusEl.appendChild(row);
  });
}

// --- Alpaca (unten links) ---------------------------------------------------
const alpacaEquityEl = document.getElementById('alpaca-equity');
const alpacaChangeEl = document.getElementById('alpaca-change');
const alpacaCashLineEl = document.getElementById('alpaca-cash-line');
const alpacaPositionsEl = document.getElementById('alpaca-positions');
const alpacaFooterEl = document.getElementById('alpaca-footer');

function formatEur(n) {
  return new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'USD' }).format(n);
}

function handleFinance(msg) {
  if (!msg || msg.provider !== 'alpaca') return;
  alpacaEquityEl.textContent = formatEur(msg.equity);
  const positive = msg.day_change >= 0;
  alpacaChangeEl.textContent = `${positive ? '+' : ''}${formatEur(msg.day_change)} (${msg.day_change_pct.toFixed(2)}%)`;
  alpacaChangeEl.className = positive ? 'positive' : 'negative';
  alpacaCashLineEl.textContent = `Buying Power ${formatEur(msg.buying_power)} · Cash ${formatEur(msg.cash)}`;
  alpacaPositionsEl.innerHTML = '';
  (msg.positions || []).forEach((p) => {
    const row = document.createElement('div');
    row.className = 'alpaca-position-row';
    row.textContent = `${p.symbol}  ${formatEur(p.market_value)}  ${p.unrealized_plpc >= 0 ? '+' : ''}${p.unrealized_plpc.toFixed(1)}%`;
    alpacaPositionsEl.appendChild(row);
  });
  const now = new Date();
  alpacaFooterEl.textContent = `Paper-Konto · Markt ${msg.market === 'open' ? 'offen' : 'geschlossen'} · Stand ${now.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })}`;
}

function showAlpacaDisconnected() {
  alpacaEquityEl.textContent = 'Alpaca nicht verbunden';
  alpacaChangeEl.textContent = '';
  alpacaCashLineEl.textContent = '';
  alpacaPositionsEl.innerHTML = '';
  alpacaFooterEl.textContent = '';
}

// --- Kosten/Jobs (unten rechts) ----------------------------------------------
const costTodayEl = document.getElementById('cost-today');
const jobLinesEl = document.getElementById('job-lines');

function renderCostAndJobs(overview) {
  if (!overview) return;
  costTodayEl.textContent = `${overview.costToday.toFixed(2)} € heute`;
  jobLinesEl.innerHTML = '';
  [
    `Briefing 07:00`,
    `Self-Optimize 03:30`,
    `Kosten-Report Fr 18:00`,
    `${overview.escalationsToday} Eskalation(en) heute`,
  ].forEach((line) => {
    const el = document.createElement('div');
    el.className = 'job-line';
    el.textContent = line;
    jobLinesEl.appendChild(el);
  });
}

// --- Builder-Modus: Quick-Access + Routing + Vault/Stimme + Gesten ----------
const qaListEl = document.getElementById('qa-list');
const qaInputEl = document.getElementById('qa-input');
const qaAddBtnEl = document.getElementById('qa-add-btn');
const qaStatusEl = document.getElementById('qa-status');
const routingInfoEl = document.getElementById('routing-info');
const vaultVoiceInfoEl = document.getElementById('vault-voice-info');
const gestureInfoEl = document.getElementById('gesture-info');
const graphSvg = document.getElementById('builder-graph');
const graphWrap = document.getElementById('builder-graph-wrap');

let currentApps = [];

function renderQaList() {
  qaListEl.innerHTML = '';
  currentApps.forEach((name, idx) => {
    const chip = document.createElement('span');
    chip.className = 'btn';
    chip.style.marginRight = '6px';
    chip.style.marginBottom = '6px';
    chip.style.display = 'inline-block';
    chip.textContent = `${name}  ×`;
    chip.addEventListener('click', () => {
      currentApps.splice(idx, 1);
      saveQa();
    });
    qaListEl.appendChild(chip);
  });
}

async function saveQa() {
  renderQaList();
  const result = await window.trinityDisplayAPI.updateQuickAccess(currentApps);
  qaStatusEl.textContent = result.ok ? 'Gespeichert.' : `Fehler: ${result.error}`;
}

qaAddBtnEl.addEventListener('click', () => {
  const name = qaInputEl.value.trim();
  if (!name) return;
  currentApps.push(name);
  qaInputEl.value = '';
  saveQa();
});
qaInputEl.addEventListener('keydown', (e) => { if (e.key === 'Enter') qaAddBtnEl.click(); });

function renderInfoRows(el, rows) {
  el.innerHTML = '';
  rows.forEach(([k, v]) => {
    const row = document.createElement('div');
    row.className = 'status-line';
    row.style.justifyContent = 'space-between';
    row.innerHTML = `<span style="opacity:.7">${k}</span><span>${v}</span>`;
    el.appendChild(row);
  });
}

// Struktur-Graph: feste Koordinaten in einem 1000x520-Raum (siehe Spec §7).
const GRAPH_NODES = [
  { id: 'wake', label: 'Wake-Word', x: 60, y: 80 },
  { id: 'stt', label: 'STT', x: 60, y: 200 },
  { id: 'telegram', label: 'Telegram', x: 60, y: 320 },
  { id: 'shell', label: 'Shell/HUD', x: 60, y: 440 },
  { id: 'orchestrator', label: 'Orchestrator', x: 340, y: 260, cls: 'mind' },
  { id: 'router', label: 'ModelRouter', x: 600, y: 180, cls: 'mind' },
  { id: 'ollama', label: 'Ollama', x: 860, y: 100 },
  { id: 'claude', label: 'Claude', x: 860, y: 200 },
  { id: 'memory', label: 'MemoryService', x: 600, y: 340, cls: 'memory' },
  { id: 'vault', label: 'Vault', x: 860, y: 340, cls: 'memory' },
  { id: 'tokenlog', label: 'TokenLog', x: 600, y: 440 },
  { id: 'budget', label: 'BudgetGuard', x: 860, y: 440 },
  { id: 'tts', label: 'TTS', x: 860, y: 470 },
  { id: 'windows', label: 'WindowsAgent', x: 600, y: 60 },
];
const GRAPH_EDGES = [
  ['wake', 'orchestrator'], ['stt', 'orchestrator'], ['telegram', 'orchestrator'], ['shell', 'orchestrator'],
  ['orchestrator', 'router'], ['router', 'ollama'], ['router', 'claude'],
  ['orchestrator', 'memory'], ['memory', 'vault'],
  ['router', 'tokenlog'], ['tokenlog', 'budget'], ['budget', 'router', true],
  ['router', 'tts'], ['orchestrator', 'windows'],
];

function renderGraph() {
  const w = graphWrap.clientWidth || 1000;
  const h = graphWrap.clientHeight || 520;
  const sx = w / 1000;
  const sy = h / 520;

  graphSvg.setAttribute('viewBox', '0 0 1000 520');
  graphSvg.setAttribute('preserveAspectRatio', 'none');
  graphSvg.innerHTML = '';

  GRAPH_EDGES.forEach(([fromId, toId, dashed]) => {
    const from = GRAPH_NODES.find((n) => n.id === fromId);
    const to = GRAPH_NODES.find((n) => n.id === toId);
    if (!from || !to) return;
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    const midX = (from.x + to.x) / 2;
    path.setAttribute('d', `M ${from.x} ${from.y} C ${midX} ${from.y}, ${midX} ${to.y}, ${to.x} ${to.y}`);
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', dashed ? '#6ef0b0' : 'rgba(233,233,237,0.25)');
    if (dashed) path.setAttribute('stroke-dasharray', '4 4');
    path.setAttribute('stroke-width', '1.5');
    graphSvg.appendChild(path);
  });

  GRAPH_NODES.forEach((n) => {
    const div = document.createElement('div');
    div.className = `graph-node ${n.cls || ''}`;
    div.style.left = `${(n.x / 1000) * 100}%`;
    div.style.top = `${(n.y / 520) * 100}%`;
    div.textContent = n.label;
    graphWrap.appendChild(div);
  });
}

async function loadBuilderOverview() {
  const overview = await window.trinityDisplayAPI.getOverview();
  if (!overview.ok) {
    qaStatusEl.textContent = `Konnte settings.json nicht lesen: ${overview.error}`;
    return;
  }
  currentApps = overview.quickAccessApps.slice();
  renderQaList();

  renderInfoRows(routingInfoEl, [
    ['Lokal (Standard)', overview.routing.localModelDefault || '—'],
    ['Lokal (Fallback)', overview.routing.localModelFallback || '—'],
    ['Coder', overview.routing.coderModel || '—'],
    ['Budget-Eskalation', overview.routing.localEnabled ? 'aktiv' : 'aus'],
  ]);
  renderInfoRows(vaultVoiceInfoEl, [
    ['Vault', overview.obsidianVaultPath || '(nicht gesetzt)'],
    ['Stimme', overview.voiceFile || '(Standard)'],
  ]);
  renderInfoRows(gestureInfoEl, [
    ['open_hand', 'Builder öffnen'],
    ['fist', 'stoppen'],
    ['index_up', 'zuhören'],
    ['Status', overview.handTrackingEnabled ? 'aktiv' : 'inaktiv (Phase E)'],
  ]);
}

// --- Stage-Modus -------------------------------------------------------------
const stageSourceLineEl = document.getElementById('stage-source-line');
const stagePreviewBoxEl = document.getElementById('stage-preview-box');
const stageQueueListEl = document.getElementById('stage-queue-list');
let stageQueue = [];

function handleStage(msg) {
  bumpModeTimer();
  setMode('stage');
  screen2LineEl.textContent = `Bildschirm 2: ${msg.title || msg.kind || '—'}`;

  if (msg.action === 'clear') {
    stagePreviewBoxEl.textContent = 'Nichts auf Bildschirm 2 angezeigt.';
    stageSourceLineEl.textContent = 'Quelle: —';
    return;
  }
  stageSourceLineEl.textContent = `Quelle: ${msg.src || '—'} ${msg.meta ? `(${msg.meta})` : ''}`;
  stagePreviewBoxEl.textContent = `${msg.kind || '?'}: ${msg.title || msg.src || ''}`;
  stageQueue = [{ title: msg.title || msg.src, kind: msg.kind }, ...stageQueue].slice(0, 4);
  stageQueueListEl.innerHTML = '';
  stageQueue.forEach((q) => {
    const row = document.createElement('div');
    row.className = 'queue-row';
    row.textContent = `${q.kind}: ${q.title}`;
    stageQueueListEl.appendChild(row);
  });

  // Weiterreichen an den Main-Prozess, der das eigentliche Fenster auf
  // Bildschirm 2 steuert.
  window.trinityDisplayAPI.sendStageCommand(msg);
}

// --- WebSocket ---------------------------------------------------------------
let ws = null;
let reconnectTimer = null;

function connectWebSocket(port) {
  ws = new WebSocket(`ws://localhost:${port}`);
  ws.onopen = () => {
    clearTimeout(reconnectTimer);
    backendConnected = true;
    renderServiceStatus();
  };
  ws.onmessage = (event) => {
    let msg;
    try { msg = JSON.parse(event.data); } catch (e) { return; }

    if (msg.type === 'state') {
      handleState(msg);
    } else if (msg.type === 'response') {
      lastResponseText = msg.text;
    } else if (msg.type === 'builder' && msg.state === 'open') {
      // Punkt 2 (2026-08-30): Backend broadcastet jetzt {type:'builder',
      // state:'open'/'close'} statt des alten 'open_builder' (siehe
      // orchestrator.py/main.py) — das Hauptfenster hat dafuer ein eigenes
      // Seiten-Panel, der Ambient-Display-Builder-Modus bleibt unveraendert.
      bumpModeTimer();
      setMode('builder');
      loadBuilderOverview();
      renderGraph();
    } else if (msg.type === 'service_status') {
      lastServiceStatus = msg;
      renderServiceStatus();
    } else if (msg.type === 'finance') {
      handleFinance(msg);
    } else if (msg.type === 'stage') {
      handleStage(msg);
    }
  };
  ws.onclose = () => {
    backendConnected = false;
    renderServiceStatus();
    reconnectTimer = setTimeout(() => connectWebSocket(port), 2000);
  };
  ws.onerror = () => ws.close();
}

window.addEventListener('DOMContentLoaded', async () => {
  updateClock();
  setInterval(updateClock, 15000);

  renderServiceStatus();
  showAlpacaDisconnected();

  const overview = await window.trinityDisplayAPI.getOverview();
  if (overview.ok) {
    lastOverview = overview;
    renderServiceStatus();
  }
  if (!overview.ok || !overview.alpacaEnabled) showAlpacaDisconnected();

  renderCostAndJobs(await window.trinityDisplayAPI.getCostOverview());

  const port = await window.trinityDisplayAPI.getWsPort();
  connectWebSocket(port);

  window.addEventListener('resize', renderGraph);
});
