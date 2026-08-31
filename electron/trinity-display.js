// TRINITY — Ambient Display (oberer Bildschirm), siehe TRINITY_DISPLAY_SPEC.md
// Eigener, unabhängiger Electron-Prozess parallel zur Hauptapp und zur Shell
// (trinity-shell.js) — alle drei können gleichzeitig laufen.
//
// Gleiche Nutzervorgaben wie die Shell (Phase C): startet NIEMALS
// automatisch (kein Windows-Autostart) — manueller Start über
// start-trinity-display.bat oder "npm run display" in electron/, Beenden
// per Strg+C in genau der Konsole, aus der sie gestartet wurde
// (shutdownDisplay() unten, identisches Muster wie trinity-shell.js).
//
// Der Ziel-Monitor (config.display.index, Standard 'upper') gehört komplett
// Trinity. Ein zweiter, unabhängiger BrowserWindow (stageWindow) zeigt auf
// einem WEITEREN Monitor (config.display.stage_display_index) Inhalte an,
// die per Sprachbefehl ("zeig mir ... auf Bildschirm 2") ausgewählt werden —
// reine Ausgabefläche, siehe renderer/stage-output.html.

const { app, BrowserWindow, screen, ipcMain } = require('electron');
const path = require('path');
const fs = require('fs');
const { resolveDisplay } = require('./monitor-utils');

let displayWindow = null;
let stageWindow = null;
let shuttingDown = false;

function settingsPath() {
  return path.join(__dirname, '..', 'config', 'settings.json');
}

function readSettings() {
  try {
    return JSON.parse(fs.readFileSync(settingsPath(), 'utf-8'));
  } catch (e) {
    return {};
  }
}

function createDisplayWindow() {
  const cfg = readSettings();
  const displayCfg = cfg.display || {};
  const target = resolveDisplay(screen, displayCfg.index);
  const { x, y, width, height } = target.bounds;

  displayWindow = new BrowserWindow({
    x, y, width, height,
    frame: false,
    resizable: false,
    movable: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    fullscreenable: false,
    hasShadow: false,
    backgroundColor: '#161826',
    icon: path.join(__dirname, 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'display-preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
    },
  });

  displayWindow.setAlwaysOnTop(true, 'screen-saver');
  displayWindow.loadFile(path.join(__dirname, 'renderer', 'display.html'));

  displayWindow.on('closed', () => {
    displayWindow = null;
  });
}

function ensureStageWindow() {
  if (stageWindow && !stageWindow.isDestroyed()) return stageWindow;

  const cfg = readSettings();
  const displayCfg = cfg.display || {};
  const displays = screen.getAllDisplays();
  const ambientDisplay = resolveDisplay(screen, displayCfg.index);

  let target;
  if (typeof displayCfg.stage_display_index === 'number' && displays[displayCfg.stage_display_index]) {
    target = displays[displayCfg.stage_display_index];
  } else {
    // Kein zweiter Monitor konfiguriert/vorhanden -> auf den primaeren
    // zurueckfallen (kein Absturz, nur ueberlappt es dann mit dem Ambient-
    // Fenster falls es nur einen Monitor gibt).
    target = displays.find((d) => d.id !== ambientDisplay.id) || screen.getPrimaryDisplay();
  }
  const { x, y, width, height } = target.bounds;

  stageWindow = new BrowserWindow({
    x, y, width, height,
    frame: false,
    resizable: false,
    movable: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    fullscreenable: false,
    backgroundColor: '#0c0d15',
    webPreferences: {
      preload: path.join(__dirname, 'stage-output-preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      webviewTag: true, // fuer kind:'url' — Nutzer-gesteuerte Anzeige, siehe stage-output.js
    },
  });
  stageWindow.loadFile(path.join(__dirname, 'renderer', 'stage-output.html'));
  stageWindow.on('closed', () => {
    stageWindow = null;
  });
  return stageWindow;
}

function sendStageCommand(data) {
  if (data.action === 'clear') {
    if (stageWindow && !stageWindow.isDestroyed()) {
      stageWindow.webContents.send('stage:command', data);
    }
    return;
  }
  const win = ensureStageWindow();
  const send = () => win.webContents.send('stage:command', data);
  if (win.webContents.isLoading()) {
    win.webContents.once('did-finish-load', send);
  } else {
    send();
  }
}

ipcMain.on('display:stage-command', (_event, data) => sendStageCommand(data));

ipcMain.handle('trinity:get-ws-port', () => 8765);

ipcMain.handle('display:get-overview', () => {
  try {
    const cfg = readSettings();
    return {
      ok: true,
      quickAccessApps: (cfg.shell && cfg.shell.quick_access_apps) || [],
      routing: {
        localModelDefault: (cfg.local_llm && cfg.local_llm.model_default) || '',
        localModelFallback: (cfg.local_llm && cfg.local_llm.model_fallback) || '',
        coderModel: (cfg.local_llm && cfg.local_llm.coder_model) || '',
        localEnabled: !!(cfg.local_llm && cfg.local_llm.enabled),
      },
      obsidianVaultPath: (cfg.obsidian && cfg.obsidian.vault_path) || '',
      voiceFile: (cfg.tts && cfg.tts.voice_file) || '',
      alpacaEnabled: !!(cfg.alpaca && cfg.alpaca.enabled),
      handTrackingEnabled: !!(cfg.hand_tracking && cfg.hand_tracking.enabled),
    };
  } catch (e) {
    return { ok: false, error: String(e) };
  }
});

ipcMain.handle('display:update-quick-access', (_event, apps) => {
  // Gleiches enges Schreibmuster wie im Hauptfenster (main.js
  // 'builder:update-quick-access'): nur shell.quick_access_apps, kein
  // Schreibversuch bei kaputter Datei.
  if (!Array.isArray(apps) || !apps.every((a) => typeof a === 'string')) {
    return { ok: false, error: 'Ungültiges Format.' };
  }
  try {
    const p = settingsPath();
    const cfg = JSON.parse(fs.readFileSync(p, 'utf-8'));
    cfg.shell = cfg.shell || {};
    cfg.shell.quick_access_apps = apps.map((a) => a.trim()).filter(Boolean);
    fs.writeFileSync(p, JSON.stringify(cfg, null, 2), 'utf-8');
    return { ok: true };
  } catch (e) {
    return { ok: false, error: String(e) };
  }
});

ipcMain.handle('display:get-cost-overview', () => {
  // Liest logs/tokens.json direkt (read-only, keine Geheimnisse enthalten)
  // statt eine eigene Backend-Route zu brauchen.
  try {
    const tokensPath = path.join(__dirname, '..', 'logs', 'tokens.json');
    const entries = JSON.parse(fs.readFileSync(tokensPath, 'utf-8'));
    const today = new Date().toISOString().slice(0, 10);
    let costToday = 0;
    let escalationsToday = 0;
    (Array.isArray(entries) ? entries : []).forEach((e) => {
      if (typeof e.timestamp === 'string' && e.timestamp.startsWith(today)) {
        costToday += e.cost_eur || 0;
        if (e.provider === 'claude') escalationsToday += 1;
      }
    });
    return { costToday, escalationsToday };
  } catch (e) {
    return { costToday: 0, escalationsToday: 0 };
  }
});

// --- Schließprotokoll (identisches Muster wie trinity-shell.js) ------------
function shutdownDisplay(reason) {
  if (shuttingDown) return;
  shuttingDown = true;
  console.log(`\n[Trinity Display] Schließprotokoll gestartet (Grund: ${reason})...`);

  const forceExitTimer = setTimeout(() => {
    console.warn('[Trinity Display] Aufräumen dauert zu lange, erzwinge Beenden.');
    process.exit(1);
  }, 3000);
  forceExitTimer.unref();

  try {
    if (stageWindow && !stageWindow.isDestroyed()) stageWindow.destroy();
    if (displayWindow && !displayWindow.isDestroyed()) displayWindow.destroy();
  } catch (e) {
    console.warn('[Trinity Display] Fehler beim Schließen der Fenster:', e);
  }
  stageWindow = null;
  displayWindow = null;

  clearTimeout(forceExitTimer);
  console.log('[Trinity Display] Sauber beendet. Backend/Tray-App/Shell laufen unabhängig weiter.');
  app.exit(0);
}

app.whenReady().then(() => {
  createDisplayWindow();
});

app.on('window-all-closed', () => {
  if (!shuttingDown) shutdownDisplay('window-all-closed');
});

process.on('SIGINT', () => shutdownDisplay('SIGINT / Strg+C'));
process.on('SIGTERM', () => shutdownDisplay('SIGTERM'));
