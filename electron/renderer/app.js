// TRINITY — Renderer: Waveform, WebSocket-Client, Voice/Builder-Moduswechsel.
//
// Redesign (2026-08-31, "Trinity Ui-Komponenten"): zwei Vollbild-Modi
// (Voice/Builder) im selben, konstant grossen Fenster statt der vorherigen
// kleinen HUD-Karte + nativ groessenveraenderndem Seiten-Panel. main.js
// aendert die Fenstergroesse nicht mehr — der komplette Moduswechsel läuft
// hier per CSS-Klassen + der Collapse->Flash->Expand-Animation.
//
// Phase 1 (dieser Commit): Fenster/Modus-Grundgeruest + Uebergangs-Animation
// + Projektion 1:1 portiert + Toast-Grundgeruest. Die Builder-Node-Graph-
// Inhalte (Phase 3/4) und die volle Waveform-/Info-Panel-Retusche (Phase 2)
// folgen in separaten Commits — Builder-Modus zeigt bis dahin bewusst nur
// das leere Geruest ("nicht verbunden"), keine erfundenen Platzhalterdaten.

const canvas = document.getElementById('waveform');
const ctx = canvas.getContext('2d');
const statusText = document.getElementById('status-text');

// --- Modus-Wechsel (Voice/Builder) ------------------------------------------

const modeVoiceEl = document.getElementById('mode-voice');
const modeBuilderEl = document.getElementById('mode-builder');
const modeFlashEl = document.getElementById('mode-flash');

let currentMode = 'voice'; // 'voice' | 'builder'
let transitioning = false;

function switchMode(target) {
  if (transitioning) return;
  const next = target || (currentMode === 'voice' ? 'builder' : 'voice');
  if (next === currentMode) return;
  transitioning = true;

  const fromEl = currentMode === 'voice' ? modeVoiceEl : modeBuilderEl;
  const toEl = next === 'voice' ? modeVoiceEl : modeBuilderEl;

  fromEl.classList.add('collapsing');

  setTimeout(() => {
    fromEl.classList.remove('active', 'collapsing');
    modeFlashEl.classList.add('flashing');

    toEl.classList.add('active', 'expanding');
    currentMode = next;

    setTimeout(() => modeFlashEl.classList.remove('flashing'), 150);
    setTimeout(() => {
      toEl.classList.remove('expanding');
      transitioning = false;
    }, 350);
  }, 300);
}

document.getElementById('btn-to-builder').addEventListener('click', () => switchMode('builder'));
document.getElementById('btn-to-voice').addEventListener('click', () => switchMode('voice'));

function toggleMode() {
  switchMode(currentMode === 'voice' ? 'builder' : 'voice');
}

// --- Uhr ----------------------------------------------------------------------

const clockEl = document.getElementById('voice-clock');
function updateClock() {
  const now = new Date();
  clockEl.textContent = now.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
}
updateClock();
setInterval(updateClock, 15000);

// --- Status-Punkte (ONLINE echt ab Phase 1, OBSIDIAN/LLM folgen mit
// graph_state in Phase 3 — bis dahin bewusst aus statt erfunden aktiv) -------

const dotOnlineEl = document.getElementById('dot-online');
const dotObsidianEl = document.getElementById('dot-obsidian');
const dotLlmEl = document.getElementById('dot-llm');

function setDot(el, on) {
  el.classList.toggle('on', !!on);
}

// --- Info-Panel / Projektion — rechtes Overlay in Voice Mode ------------------

const voiceOverlayContainerEl = document.getElementById('mode-voice');
const infoPanelContentEl = document.getElementById('info-panel-content');
const projectionContentEl = document.getElementById('projection-content');
const btnOpenOverlayEl = document.getElementById('btn-open-overlay');
const btnClosePanelEl = document.getElementById('btn-close-panel');

const panelTitleEl = document.getElementById('panel-title');
const panelFieldsEl = document.getElementById('panel-fields');
const panelChartEl = document.getElementById('panel-chart');
const panelChartBarsEl = document.getElementById('panel-chart-bars');

let overlayState = 'none'; // 'none' | 'info' | 'projection'
let panelCloseTimer = null;
const PANEL_AUTO_CLOSE_MS = 12000;

function openOverlay(which) {
  overlayState = which;
  voiceOverlayContainerEl.classList.add('overlay-open');
  infoPanelContentEl.classList.toggle('active', which === 'info');
  projectionContentEl.classList.toggle('active', which === 'projection');
  btnOpenOverlayEl.classList.add('hidden');
}

function closeOverlay() {
  overlayState = 'none';
  voiceOverlayContainerEl.classList.remove('overlay-open');
  infoPanelContentEl.classList.remove('active');
  projectionContentEl.classList.remove('active');
  btnOpenOverlayEl.classList.remove('hidden');
  clearTimeout(panelCloseTimer);
}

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

  // Optionaler 'chart'-Zusatz (Phase 6, Token-Sparkline) — nur gezeichnet wenn
  // tatsaechlich mitgeschickt, kein erfundener Platzhalter ohne Backend-Daten.
  if (data.chart && Array.isArray(data.chart.points) && data.chart.points.length) {
    panelChartBarsEl.innerHTML = '';
    const max = Math.max(...data.chart.points.map((p) => p.value), 1);
    const peakIdx = data.chart.points.reduce(
      (best, p, i, arr) => (p.value > arr[best].value ? i : best), 0,
    );
    data.chart.points.forEach((p, i) => {
      const bar = document.createElement('div');
      bar.className = 'chart-bar' + (i === peakIdx ? ' peak' : '');
      bar.style.height = Math.max(2, Math.round((p.value / max) * 100)) + '%';
      bar.title = `${p.label}: ${p.value}`;
      panelChartBarsEl.appendChild(bar);
    });
    panelChartEl.classList.remove('hidden');
  } else {
    panelChartEl.classList.add('hidden');
  }

  if (currentMode === 'voice') openOverlay('info');

  clearTimeout(panelCloseTimer);
  panelCloseTimer = setTimeout(() => closeOverlay(), PANEL_AUTO_CLOSE_MS);
}

btnOpenOverlayEl.addEventListener('click', () => {
  if (overlayState === 'none') openOverlay('info');
});
btnClosePanelEl.addEventListener('click', () => closeOverlay());

// --- Projektions-Inhalt (Webseite/Bild/Video) — 1:1 aus der vorherigen
// Seiten-Panel-Implementierung uebernommen, nur der Container hat sich
// geaendert (jetzt Teil des rechten Overlays statt eines eigenen Panels). ----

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
    projectionWebviewEl.src = toDisplaySrc(data.src, true);
    projectionWebviewEl.classList.remove('hidden');
  }
}

function clearProjectionMedia() {
  hideAllProjectionMedia();
  projectionVideoEl.pause();
  projectionVideoEl.removeAttribute('src');
  projectionWebviewEl.src = 'about:blank';
  projectionImageEl.removeAttribute('src');
  projectionStatusEl.textContent = '';
  projectionEmptyEl.classList.remove('hidden');
}

function openProjection(data) {
  // Projektion ist Teil von Voice Mode (siehe Plan §1.5) — kommt der WS-Befehl
  // waehrend Builder Mode aktiv ist, erst zurueck zu Voice wechseln, genau wie
  // es der 'builder'-Befehl schon fuer den umgekehrten Fall tut.
  if (currentMode !== 'voice') switchMode('voice');
  openOverlay('projection');
  renderProjection(data);
}

function closeProjection() {
  if (overlayState === 'projection') closeOverlay();
  clearProjectionMedia();
}

// --- Waveform + WebSocket ----------------------------------------------------
// Phase 2: Retusche auf den Mockup-Look — 22 statt 40 Balken, groessere
// Amplitude, und ein seeded Pseudo-Zufallswert pro Balken statt eines rein
// globalen Sinus, damit die Balken nicht sichtbar synchron wirken (im Mockup
// per CSS-Keyframe-Delay pro Balken geloest — hier im selben Canvas/rAF-
// Mechanismus nachgebildet, bewusst NICHT auf CSS-scaleY-DOM-Balken
// umgestellt, siehe Plan §3: Performance-Grund).

function seededRandom(seed) {
  // Deterministische, aber unregelmaessig wirkende Pseudo-Zufallszahl (0..1)
  // aus einem Index — keine echte Zufallsquelle noetig, nur "sieht organisch
  // aus" fuer die Balken-Phasenverschiebung.
  const x = Math.sin(seed * 12.9898) * 43758.5453;
  return x - Math.floor(x);
}

const WAVEFORM_BARS = 22;
const BAR_SEEDS = Array.from({ length: WAVEFORM_BARS }, (_, i) => seededRandom(i));

const COLORS = {
  idle: 'rgba(0, 212, 255, 0.35)',
  listening: '#00d4ff',
  speaking: '#ffffff',
};
const STATUS_LABELS = {
  idle: 'STANDBY',
  listening: 'LISTENING...',
  speaking: 'SPEAKING...',
};

let state = 'idle';
let phase = 0;
let ws = null;
let wsConnected = false;
let reconnectTimer = null;
let heartbeatInterval = null;
let heartbeatTimeout = null;
const HEARTBEAT_INTERVAL_MS = 15000;
const HEARTBEAT_TIMEOUT_MS = 5000;

function resizeCanvas() {
  const rect = canvas.getBoundingClientRect();
  canvas.width = rect.width * window.devicePixelRatio;
  canvas.height = rect.height * window.devicePixelRatio;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
}

function drawWaveform() {
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  ctx.clearRect(0, 0, w, h);

  const color = COLORS[state] || COLORS.idle;
  const bars = WAVEFORM_BARS;
  const barWidth = w / bars;
  const amplitudeBase = state === 'idle' ? h * 0.06 : h * 0.42;
  const speed = state === 'idle' ? 0.025 : 0.16;

  ctx.fillStyle = color;
  ctx.shadowColor = color;
  ctx.shadowBlur = state === 'idle' ? 4 : 14;

  for (let i = 0; i < bars; i++) {
    // Jeder Balken laeuft mit leicht eigenem Tempo/Versatz (aus BAR_SEEDS),
    // statt alle am selben globalen Phase-Takt zu haengen — verhindert den
    // "synchron pumpenden" Look bei einer rein gemeinsamen Sinuskurve.
    const seed = BAR_SEEDS[i];
    const t = phase * (0.7 + seed * 0.7) + i * 0.5 + seed * 6.28;
    const amp = amplitudeBase * (0.35 + 0.65 * Math.abs(Math.sin(t)));
    const barHeight = Math.max(2, amp + (state !== 'idle' ? seededRandom(i + phase) * amplitudeBase * 0.25 : 0));
    const x = i * barWidth + barWidth * 0.22;
    const y = h / 2 - barHeight / 2;
    ctx.fillRect(x, y, barWidth * 0.56, barHeight);
  }

  phase += speed;
  requestAnimationFrame(drawWaveform);
}

function setState(newState) {
  state = newState;
  statusText.textContent = STATUS_LABELS[newState] || STATUS_LABELS.idle;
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
    heartbeatTimeout = setTimeout(() => {
      console.warn('Kein Pong vom Backend erhalten, erzwinge Reconnect.');
      ws.close();
    }, HEARTBEAT_TIMEOUT_MS);
  }, HEARTBEAT_INTERVAL_MS);
}

// --- Toasts --------------------------------------------------------------------
// Grundgeruest (Phase 1): rendert jede 'notify'-Nachricht als In-App-Karte,
// zusaetzlich zum bestehenden nativen Windows-Toast (beide bleiben, siehe
// Plan §5 — nativ ueberlebt ein verstecktes/alt-getabtes Fenster, In-App ist
// huebscher waehrend Trinity aktiv angeschaut wird). Backend sendet 'level'
// erst ab Phase 5 (BudgetGuard-Anbindung) — bis dahin faellt jede Nachricht
// ohne Feld sauber auf 'info' zurueck, kein Fehler.
const toastStackEl = document.getElementById('toast-stack');
const TOAST_AUTO_DISMISS_MS = 4000;
const TOAST_MAX_VISIBLE = 4;

function showToast(title, body, level) {
  const lvl = ['info', 'warning', 'critical', 'ok'].includes(level) ? level : 'info';
  const el = document.createElement('div');
  el.className = `toast level-${lvl}`;
  el.innerHTML = `
    <span class="toast-icon"></span>
    <div class="toast-body">
      <div class="toast-level">${lvl.toUpperCase()}</div>
      <div class="toast-message"></div>
    </div>
  `;
  el.querySelector('.toast-message').textContent = body || title || '';
  toastStackEl.appendChild(el);

  while (toastStackEl.children.length > TOAST_MAX_VISIBLE) {
    toastStackEl.removeChild(toastStackEl.firstChild);
  }

  setTimeout(() => {
    el.classList.add('leaving');
    setTimeout(() => el.remove(), 300);
  }, TOAST_AUTO_DISMISS_MS);
}

function connectWebSocket(port) {
  ws = new WebSocket(`ws://localhost:${port}`);

  ws.onopen = () => {
    console.log('Mit Trinity-Backend verbunden.');
    wsConnected = true;
    setDot(dotOnlineEl, true);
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
        closeOverlay();
      }
    } else if (msg.type === 'response') {
      // Antworttext wird aktuell nicht mehr dauerhaft im Voice-Screen
      // eingeblendet (Mockup zeigt nur den Zustand, keinen Fliesstext) —
      // relevante Antworten erscheinen strukturiert im Info-Panel.
    } else if (msg.type === 'panel') {
      showPanel(msg.data);
    } else if (msg.type === 'service_status') {
      // Interim-Signal fuer den LLM-Statuspunkt (Phase 2) bis graph_state
      // (Phase 3) eine vollstaendige Herleitung liefert (lokal ODER Claude
      // konfiguriert). service_status.ollama ist bereits ein echtes,
      // periodisch gepruéftes Signal (siehe start_health_check_thread in
      // main.py) — kein erfundener Platzhalter. OBSIDIAN bleibt bewusst aus:
      // dafuer existiert noch kein WS-Signal, lieber ehrlich dunkel als
      // geraten (kommt mit graph_state in Phase 3).
      setDot(dotLlmEl, msg.ollama === true);
    } else if (msg.type === 'builder') {
      if (msg.state === 'open' && currentMode !== 'builder') {
        window.trinityAPI.ensureVisible();
        switchMode('builder');
      } else if (msg.state === 'close' && currentMode === 'builder') {
        switchMode('voice');
      }
    } else if (msg.type === 'project') {
      window.trinityAPI.ensureVisible();
      if (msg.action === 'show') openProjection(msg);
      else if (msg.action === 'clear') closeProjection();
    } else if (msg.type === 'notify') {
      showToast(msg.title, msg.body, msg.level);
      try {
        new Notification(msg.title || 'Trinity', { body: msg.body || '' });
      } catch (e) {
        console.warn('Notification fehlgeschlagen:', e);
      }
    }
  };

  ws.onclose = () => {
    wsConnected = false;
    setDot(dotOnlineEl, false);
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
  // Win+Shift+B (Hotkey aus main.js) -> Modus togglen.
  window.trinityAPI.onToggleBuilder(() => toggleMode());
});

window.addEventListener('resize', resizeCanvas);
