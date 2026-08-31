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

    // Phase 3/4: Backend broadcastet den Live-Graphen schneller waehrend
    // jemand den Builder-Modus offen hat (siehe main.py start_graph_broadcast_
    // thread) — genau eine Nachricht beim Rein-/Rauswechseln, kein Polling.
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'builder_mode', active: next === 'builder' }));
    }
    if (next === 'builder') requestGraphRefresh();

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
    } else if (msg.type === 'graph_state') {
      renderBuilderGraph(msg);
    }
  };

  ws.onclose = () => {
    wsConnected = false;
    setDot(dotOnlineEl, false);
    setDot(dotLlmEl, false);
    // Builder-Modus zeigt bei Verbindungsverlust wieder klar "nicht
    // verbunden" statt eines veralteten letzten Graphen weiter anzuzeigen
    // (siehe Plan §4: nie einen stehengebliebenen Zustand als aktuell ausgeben).
    builderDisconnectedEl.classList.remove('hidden');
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

// --- Builder-Modus: Node-Bibliothek + Graph + Inspektor (Phase 4) ------------
// Rendert komplett aus dem 'graph_state'-Broadcast (siehe graph_state_service.py)
// — keine erfundenen Platzhalterdaten, siehe Kommentar oben in Phase 1.

const BUCKET_ORDER = ['AGENTEN', 'SERVICES', 'MODELLE', 'MCPs', 'SPEICHER'];
const BUCKET_LABELS = { AGENTEN: 'AGENTEN', SERVICES: 'SERVICES', MODELLE: 'MODELLE', MCPs: 'MCPs', SPEICHER: 'SPEICHER' };
const TYPE_SHAPE_CLASS = { agent: 'shape-agent', service: 'shape-service', mcp: 'shape-mcp', model: 'shape-model', store: 'shape-store' };
const TYPE_COLOR = {
  agent: 'var(--accent-cyan)', service: 'var(--color-service)', mcp: 'var(--color-warning)',
  model: 'var(--color-model)', store: 'var(--color-ok)',
};
const TYPE_LABEL = { agent: 'AGENT', service: 'SERVICE', mcp: 'MCP', model: 'MODELL', store: 'SPEICHER' };

let lastGraphSnapshot = null;
let selectedNodeId = null;
let librarySearchTerm = '';

const builderLibraryEl = document.getElementById('builder-library');
const builderDisconnectedEl = document.getElementById('builder-disconnected');
const builderNodesEl = document.getElementById('builder-nodes');
const builderEdgesEl = document.getElementById('builder-edges');
const builderCanvasEl = document.getElementById('builder-canvas');
const builderLegendEl = document.getElementById('builder-legend');
const builderStatsEl = document.getElementById('builder-stats');
const inspectorEmptyEl = document.getElementById('inspector-empty');
const inspectorContentEl = document.getElementById('inspector-content');
const builderSearchEl = document.getElementById('builder-search');

function requestGraphRefresh() {
  // Beim (Wieder-)Betreten des Builder-Modus sofort mit dem letzten bekannten
  // Snapshot rendern (kein "nicht verbunden" nur weil der naechste Broadcast
  // noch ein paar Sekunden braucht) — ein frischerer folgt ohnehin gleich,
  // siehe main.py set_builder_mode_active()/Wake-Event.
  if (lastGraphSnapshot) renderBuilderGraph(lastGraphSnapshot);
}

// Spalten-Layout statt fest-verdrahteter Einzel-Koordinaten (anders als das
// kleinere, statische Diagramm im Ambient Display/display.js): der echte
// Service-Roster hat ~25 Nodes (der Mockup zeigte nur 12 illustrative) —
// Buckets werden in Spalten angeordnet, SERVICES faechert sich dabei in
// mehrere Unter-Spalten auf. Prozent-Koordinaten relativ zu #builder-canvas,
// damit das Layout bei jeder Fenstergroesse (workArea-Fenster, siehe main.js)
// proportional bleibt. Ein Node, den es (noch) nicht gibt, faellt einfach
// weg statt zu crashen — kein hartcodiertes "muss existieren".
function layoutNodes(nodes) {
  const byBucket = {};
  nodes.forEach((n) => {
    const key = n.bucket === 'SPEICHER' ? 'MODELLE' : n.bucket; // teilen sich die rechte Spalte
    (byBucket[key] = byBucket[key] || []).push(n);
  });

  const positions = {};
  function placeColumn(list, xPct, yFrom = 10, yTo = 92) {
    if (!list.length) return;
    const step = list.length > 1 ? (yTo - yFrom) / (list.length - 1) : 0;
    list.forEach((n, i) => {
      positions[n.id] = { x: xPct, y: list.length > 1 ? yFrom + step * i : (yFrom + yTo) / 2 };
    });
  }

  placeColumn(byBucket.AGENTEN || [], 8);

  const services = byBucket.SERVICES || [];
  const subCols = 3;
  const perCol = Math.ceil(services.length / subCols) || 1;
  for (let c = 0; c < subCols; c++) {
    placeColumn(services.slice(c * perCol, (c + 1) * perCol), 30 + c * 20);
  }

  placeColumn(byBucket.MODELLE || [], 92);

  return positions;
}

function renderLegend() {
  builderLegendEl.innerHTML = Object.entries(TYPE_LABEL).map(([type, label]) => `
    <span class="legend-item">
      <span class="legend-swatch ${TYPE_SHAPE_CLASS[type]}" style="background:${TYPE_COLOR[type]}"></span>${label}
    </span>
  `).join('');
}

function nodeMatchesSearch(node) {
  if (!librarySearchTerm) return true;
  return node.label.toLowerCase().includes(librarySearchTerm) || node.id.toLowerCase().includes(librarySearchTerm);
}

function renderLibrary(nodes) {
  const byBucket = {};
  nodes.forEach((n) => (byBucket[n.bucket] = byBucket[n.bucket] || []).push(n));

  builderLibraryEl.innerHTML = BUCKET_ORDER.map((bucket) => {
    const list = byBucket[bucket] || [];
    const rows = list.length
      ? list.map((n) => `
          <div class="lib-node-row ${n.id === selectedNodeId ? 'selected' : ''} ${nodeMatchesSearch(n) ? '' : 'dimmed'}" data-node-id="${n.id}">
            <span class="lib-node-glyph ${TYPE_SHAPE_CLASS[n.type]}" style="background:${TYPE_COLOR[n.type]}"></span>${n.label}
          </div>
        `).join('')
      : `<div class="lib-section-empty">Keine MCP-Server konfiguriert</div>`;
    return `
      <div>
        <div class="lib-section-header"><span class="chevron">▾</span>${BUCKET_LABELS[bucket]}</div>
        ${rows}
      </div>
    `;
  }).join('');

  builderLibraryEl.querySelectorAll('.lib-node-row').forEach((row) => {
    row.addEventListener('click', () => selectNode(row.dataset.nodeId));
  });
}

function renderGraphCanvas(nodes, edges) {
  const positions = layoutNodes(nodes);
  const byId = {};
  nodes.forEach((n) => (byId[n.id] = n));

  builderNodesEl.innerHTML = '';
  nodes.forEach((n) => {
    const pos = positions[n.id];
    if (!pos) return; // kein Layout-Platz (sollte nicht vorkommen, siehe layoutNodes) -> lieber fehlen als falsch sitzen
    const el = document.createElement('div');
    el.className = `graph-node state-${n.state} ${n.id === selectedNodeId ? 'selected' : ''}`;
    el.style.left = pos.x + '%';
    el.style.top = pos.y + '%';
    el.dataset.nodeId = n.id;
    el.innerHTML = `
      <div class="graph-node-shape ${TYPE_SHAPE_CLASS[n.type]}"><span class="graph-node-glyph" style="color:${TYPE_COLOR[n.type]}">${n.glyph || ''}</span></div>
      <div class="graph-node-label">${n.label}</div>
      <div class="graph-node-meta">${n.meta || ''}</div>
    `;
    el.addEventListener('click', () => selectNode(n.id));
    builderNodesEl.appendChild(el);
  });

  // Kanten erst NACH dem Einhaengen der Nodes zeichnen — braucht deren
  // tatsaechliche, gerenderte Pixel-Positionen (offsetLeft/-Top), nicht die
  // Prozent-Werte selbst, damit die Bezier-Kurven exakt an den Node-
  // Mittelpunkten andocken.
  const centers = {};
  builderNodesEl.querySelectorAll('.graph-node').forEach((el) => {
    centers[el.dataset.nodeId] = {
      x: el.offsetLeft + el.offsetWidth / 2,
      y: el.offsetTop + el.offsetHeight / 2,
    };
  });

  builderEdgesEl.innerHTML = '';
  edges.forEach((e) => {
    const a = centers[e.from];
    const b = centers[e.to];
    if (!a || !b) return;
    const midX = (a.x + b.x) / 2;
    const d = `M ${a.x} ${a.y} C ${midX} ${a.y}, ${midX} ${b.y}, ${b.x} ${b.y}`;
    const strokeColor = e.state === 'error' ? 'var(--color-critical)' : e.state === 'idle' ? 'var(--border-subtle)' : '#0a6f8c';
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    g.innerHTML = `
      <path class="edge-base" d="${d}" stroke="${strokeColor}" stroke-dasharray="${e.state === 'idle' ? '4 6' : 'none'}"></path>
      <path class="edge-flow ${e.state === 'idle' ? '' : e.state === 'error' ? 'animate-error' : 'animate'}" d="${d}"
            stroke="${e.state === 'error' ? 'var(--color-critical)' : 'var(--accent-cyan)'}"
            style="${e.state === 'idle' ? 'display:none' : ''}"></path>
    `;
    builderEdgesEl.appendChild(g);
  });
}

function renderInspector(node) {
  if (!node) {
    inspectorEmptyEl.classList.remove('hidden');
    inspectorContentEl.classList.add('hidden');
    return;
  }
  inspectorEmptyEl.classList.add('hidden');
  inspectorContentEl.classList.remove('hidden');

  const statusLabel = { active: 'AKTIV', idle: 'INAKTIV', error: 'FEHLER' }[node.state] || node.state.toUpperCase();
  const statusColor = node.state === 'error' ? 'var(--color-critical)' : node.state === 'active' ? 'var(--color-ok)' : 'var(--text-dim-2)';

  const configRows = (node.config || []).map(([k, v]) => `
    <div class="info-row"><span class="info-key">${k}</span><span class="info-value">${v}</span></div>
  `).join('') || '<div class="section-hint">Keine weitere Konfiguration.</div>';

  const linkRows = (node.connections || []).map((id) => {
    const target = lastGraphSnapshot && lastGraphSnapshot.nodes.find((n) => n.id === id);
    return `<div class="inspector-link-row"><span class="inspector-link-dash"></span>${target ? target.label : id}</div>`;
  }).join('') || '<div class="section-hint">Keine.</div>';

  const logLines = (node.log || []).length
    ? node.log.map((e) => `${new Date(e.ts * 1000).toLocaleTimeString('de-DE')} ${e.text}`).join('<br>')
    : '(noch keine Ereignisse)';

  inspectorContentEl.innerHTML = `
    <div class="inspector-name">${node.label}</div>
    <div class="inspector-badge-row">
      <span class="inspector-badge" style="color:${TYPE_COLOR[node.type]}">${TYPE_LABEL[node.type]}</span>
      <span class="inspector-status" style="color:${statusColor}"><span class="dot" style="background:${statusColor}"></span>${statusLabel}</span>
    </div>
    <div>
      <div class="section-title">KONFIGURATION</div>
      <div class="info-grid">${configRows}</div>
      <div id="inspector-extra"></div>
    </div>
    <div class="inspector-toggle-row">
      <span style="font-size:13px;letter-spacing:1.5px;color:var(--text-bright)">AKTIV</span>
      <div class="toggle-track ${node.state !== 'idle' ? 'on' : ''}"><div class="toggle-knob"></div></div>
    </div>
    <div>
      <div class="section-title">VERBUNDENE NODES</div>
      <div class="inspector-links">${linkRows}</div>
    </div>
    <div>
      <div class="section-title">LOG</div>
      <div class="inspector-log">${logLines}</div>
    </div>
  `;

  // Quick-Access-Editor (das einzige tatsaechlich editierbare Feld aus dem
  // frueheren Builder-Panel) lebt jetzt hier statt in einem eigenen
  // Panel-Abschnitt — gleiche, unveraenderte IPC-Aufrufe wie vorher.
  if (node.id === 'windows_agent') {
    renderQuickAccessEditor(document.getElementById('inspector-extra'));
  }

  // AKTIV-Schalter ist bewusst nur Anzeige, kein Steuerelement (siehe Plan
  // §4.3) — es gibt keine Live-An/Aus-API fuer Backend-Services, alle
  // enabled-Flags werden nur beim Start aus settings.json gelesen.
  inspectorContentEl.querySelector('.toggle-track').addEventListener('click', (e) => {
    e.stopPropagation();
  });
}

function selectNode(id) {
  selectedNodeId = id;
  if (lastGraphSnapshot) {
    renderLibrary(lastGraphSnapshot.nodes);
    renderGraphCanvas(lastGraphSnapshot.nodes, lastGraphSnapshot.edges);
    renderInspector(lastGraphSnapshot.nodes.find((n) => n.id === id) || null);
  }
}

function renderBuilderGraph(snapshot) {
  lastGraphSnapshot = snapshot;
  builderDisconnectedEl.classList.add('hidden');

  renderLibrary(snapshot.nodes);
  renderGraphCanvas(snapshot.nodes, snapshot.edges);
  renderInspector(snapshot.nodes.find((n) => n.id === selectedNodeId) || null);

  builderStatsEl.innerHTML = `
    <span>NODES <span class="accent">${snapshot.nodes.length}</span></span>
    <span>VERBINDUNGEN <span class="accent">${snapshot.edges.length}</span></span>
    <span>LETZTES EVENT <span style="color:var(--text-bright)">${snapshot.latest_event || '—'}</span></span>
  `;
}

builderSearchEl.addEventListener('input', () => {
  librarySearchTerm = builderSearchEl.value.trim().toLowerCase();
  if (lastGraphSnapshot) {
    renderLibrary(lastGraphSnapshot.nodes);
    renderGraphCanvas(lastGraphSnapshot.nodes, lastGraphSnapshot.edges);
  }
});

renderLegend();

// --- Quick-Access-Editor (Shell) — 1:1 aus der vorherigen Builder-Panel-
// Implementierung uebernommen, jetzt als Funktion die sich in den Node-
// Inspektor haengt statt in ein statisches Panel. Gleiche IPC-Aufrufe
// (Architektur-Regel 5: settings.json-Lese-/Schreibzugriff bleibt exakt so
// eng begrenzt wie vorher, siehe main.js builder:get-overview/update-quick-access). --

let currentQuickAccessApps = [];

function renderQuickAccessEditor(container) {
  container.innerHTML = `
    <div class="section-title" style="margin-top:14px">QUICK-ACCESS-LEISTE (SHELL)</div>
    <div id="quick-access-list"></div>
    <div id="quick-access-add">
      <input id="quick-access-input" type="text" placeholder="App-Name hinzufügen..." maxlength="40" />
      <button id="quick-access-add-btn">+</button>
    </div>
    <div id="quick-access-status"></div>
  `;
  const qaListEl = container.querySelector('#quick-access-list');
  const qaInputEl = container.querySelector('#quick-access-input');
  const qaAddBtn = container.querySelector('#quick-access-add-btn');
  const qaStatusEl = container.querySelector('#quick-access-status');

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

  window.trinityAPI.getBuilderOverview().then((overview) => {
    if (!overview.ok) {
      qaStatusEl.textContent = `Konnte settings.json nicht lesen: ${overview.error}`;
      qaStatusEl.classList.add('error');
      return;
    }
    currentQuickAccessApps = overview.quickAccessApps.slice();
    renderQuickAccessList();
  });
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
