// TRINITY — Electron Main Process
// Voice-First HUD: kleines, randloses, transparentes Fenster mit Waveform.
// Tray-Icon + Win+J Global-Hotkey zum Ein-/Ausblenden + Aktivieren.

const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, screen, Notification, shell } = require('electron');
const path = require('path');
const fs = require('fs');

let mainWindow = null;
let tray = null;
let muted = false;

// --- TrinityOS Phase D: Trinity Builder ---------------------------------------
let builderWindow = null;
let builderAutoCloseTimer = null;
const BUILDER_WIDTH = 800;
const BUILDER_HEIGHT = 540;
const BUILDER_AUTO_CLOSE_MS = 60000; // schliesst sich selbst nach 60s Inaktivitaet

function readAppSettings() {
  // Nur der nicht-geheime 'app'-Block wird gelesen (kein API-Key-Zugriff aus
  // Electron, Architektur-Regel 5 bleibt gewahrt). Fehlt settings.json (z.B.
  // frisch geklontes Repo ohne Setup), einfach mit Defaults weitermachen.
  try {
    const raw = fs.readFileSync(path.join(__dirname, '..', 'config', 'settings.json'), 'utf-8');
    return JSON.parse(raw).app || {};
  } catch (e) {
    return {};
  }
}

const WINDOW_WIDTH = 420;
const WINDOW_HEIGHT = 400; // genug Platz fuer HUD-Card + ausgefahrenes Info-Panel

function createWindow() {
  const primaryDisplay = screen.getPrimaryDisplay();
  const { width } = primaryDisplay.workAreaSize;

  mainWindow = new BrowserWindow({
    width: WINDOW_WIDTH,
    height: WINDOW_HEIGHT,
    x: Math.round((width - WINDOW_WIDTH) / 2),
    y: 60,
    frame: false,
    transparent: true,
    resizable: false,
    movable: true,
    alwaysOnTop: true,
    skipTaskbar: true,
    show: false,
    icon: path.join(__dirname, 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      // Trinity ist standardmaessig versteckt (show:false, zeigt sich nur per Win+J).
      // Chromium drosselt Timer/rAF/Netzwerk in verstecken/verdeckten Fenstern stark,
      // was den WebSocket zum Backend sowie den eigenen Reconnect-Timer in app.js
      // lahmlegen kann (beobachtet: Trennung nach ~2 Min, danach minutenlang kein
      // Reconnect). backgroundThrottling:false haelt den Renderer immer aktiv.
      backgroundThrottling: false,
    },
  });

  mainWindow.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  mainWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });

  mainWindow.on('close', (event) => {
    // Nie wirklich schliessen, nur verstecken (minimize to tray).
    if (!app.isQuitting) {
      event.preventDefault();
      mainWindow.hide();
    }
  });

  mainWindow.on('blur', () => {
    if (mainWindow && mainWindow.isVisible() && !mainWindow.webContents.isDevToolsOpened()) {
      mainWindow.hide();
    }
  });
}

function resetBuilderAutoClose() {
  clearTimeout(builderAutoCloseTimer);
  builderAutoCloseTimer = setTimeout(() => {
    if (builderWindow) builderWindow.close();
  }, BUILDER_AUTO_CLOSE_MS);
}

function createBuilderWindow() {
  if (builderWindow) {
    builderWindow.show();
    builderWindow.focus();
    resetBuilderAutoClose();
    return;
  }

  const primaryDisplay = screen.getPrimaryDisplay();
  const { width, height } = primaryDisplay.workAreaSize;

  builderWindow = new BrowserWindow({
    width: BUILDER_WIDTH,
    height: BUILDER_HEIGHT,
    x: Math.round((width - BUILDER_WIDTH) / 2),
    y: Math.round((height - BUILDER_HEIGHT) / 2),
    frame: false,
    transparent: true,
    resizable: false,
    movable: true,
    alwaysOnTop: true,
    skipTaskbar: true,
    icon: path.join(__dirname, 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'builder-preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  builderWindow.loadFile(path.join(__dirname, 'renderer', 'builder.html'));

  builderWindow.on('closed', () => {
    builderWindow = null;
    clearTimeout(builderAutoCloseTimer);
  });

  resetBuilderAutoClose();
}

function settingsPath() {
  return path.join(__dirname, '..', 'config', 'settings.json');
}

function toggleWindow() {
  if (!mainWindow) return;
  if (mainWindow.isVisible()) {
    mainWindow.hide();
  } else {
    mainWindow.show();
    mainWindow.focus();
    mainWindow.webContents.send('activate');
  }
}

function rebuildTrayMenu() {
  const contextMenu = Menu.buildFromTemplate([
    { label: 'Trinity anzeigen', click: () => toggleWindow() },
    { type: 'separator' },
    {
      label: 'Stumm schalten',
      type: 'checkbox',
      checked: muted,
      click: (menuItem) => {
        muted = menuItem.checked;
        if (mainWindow) mainWindow.webContents.send('mute-toggle', muted);
      },
    },
    {
      label: 'Einstellungen öffnen',
      click: () => {
        shell.openPath(path.join(__dirname, '..', 'config', 'settings.json'));
      },
    },
    { type: 'separator' },
    {
      label: 'Beenden',
      click: () => {
        app.isQuitting = true;
        app.quit();
      },
    },
  ]);
  tray.setContextMenu(contextMenu);
}

function createTray() {
  tray = new Tray(path.join(__dirname, 'assets', 'tray.png'));
  tray.setToolTip('TRINITY');
  rebuildTrayMenu();
  tray.on('click', () => toggleWindow());
}

app.whenReady().then(() => {
  // Ohne AppUserModelID zeigen Windows-Toasts oft "Electron" statt "Trinity" als
  // Absender an (haeufige Electron-Falle) — appId aus dem electron-builder-Config.
  app.setAppUserModelId('com.frederik.trinity');

  createWindow();
  createTray();

  const appSettings = readAppSettings();
  if (app.isPackaged) {
    // Nur in der gepackten .exe sinnvoll (im Dev-Modus via 'npm start' wuerde das
    // sonst den electron.exe-Dev-Runner als Autostart eintragen).
    app.setLoginItemSettings({
      openAtLogin: appSettings.auto_start_windows === true,
      path: process.execPath,
    });
  }

  const registered = globalShortcut.register('Super+J', toggleWindow);
  if (!registered) {
    console.error('Konnte Hotkey Win+J nicht registrieren.');
  }

  const registeredBuilder = globalShortcut.register('Super+B', createBuilderWindow);
  if (!registeredBuilder) {
    console.error('Konnte Hotkey Win+B (Trinity Builder) nicht registrieren.');
  }

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('will-quit', () => {
  globalShortcut.unregisterAll();
});

app.on('window-all-closed', () => {
  // App laeuft im Tray weiter, nicht beenden (ausser auf macOS irrelevant hier, Windows-only).
});

ipcMain.handle('trinity:get-ws-port', () => {
  return 8765;
});

// --- TrinityOS Phase D: Trinity Builder — IPC ---------------------------------
ipcMain.on('trinity:open-builder', () => createBuilderWindow());
ipcMain.on('builder:activity', () => resetBuilderAutoClose());

ipcMain.handle('builder:get-overview', () => {
  // Liest ausschliesslich die fuer die Anzeige relevanten, nicht-geheimen
  // Felder aus settings.json (Architektur-Regel 5: keine API-Keys aus
  // Electron heraus zugreifen/anzeigen).
  try {
    const raw = fs.readFileSync(settingsPath(), 'utf-8');
    const cfg = JSON.parse(raw);
    return {
      ok: true,
      quickAccessApps: (cfg.shell && cfg.shell.quick_access_apps) || [],
      routing: {
        localModelDefault: (cfg.local_llm && cfg.local_llm.model_default) || '',
        localModelFallback: (cfg.local_llm && cfg.local_llm.model_fallback) || '',
        coderModel: (cfg.local_llm && cfg.local_llm.coder_model) || '',
        localEnabled: !!(cfg.local_llm && cfg.local_llm.enabled),
        windowsAgentEnabled: !!(cfg.windows_agent && cfg.windows_agent.enabled),
        shellEnabled: !!(cfg.shell && cfg.shell.enabled),
      },
      obsidianVaultPath: (cfg.obsidian && cfg.obsidian.vault_path) || '',
      voiceFile: (cfg.tts && cfg.tts.voice_file) || '',
    };
  } catch (e) {
    return { ok: false, error: String(e) };
  }
});

ipcMain.handle('builder:update-quick-access', (_event, apps) => {
  // Absichtlich eng begrenzter Schreibzugriff: liest+schreibt ausschliesslich
  // shell.quick_access_apps zurueck, alle anderen Schluessel (inkl. API-Keys)
  // bleiben unangetastet. Kein Schreibversuch, falls settings.json nicht
  // sauber lesbar/parsebar ist — nie eine kaputte Datei erzeugen.
  if (!Array.isArray(apps) || !apps.every((a) => typeof a === 'string')) {
    return { ok: false, error: 'Ungültiges Format.' };
  }
  try {
    const p = settingsPath();
    const raw = fs.readFileSync(p, 'utf-8');
    const cfg = JSON.parse(raw);
    cfg.shell = cfg.shell || {};
    cfg.shell.quick_access_apps = apps.map((a) => a.trim()).filter(Boolean);
    fs.writeFileSync(p, JSON.stringify(cfg, null, 2), 'utf-8');
    return { ok: true };
  } catch (e) {
    return { ok: false, error: String(e) };
  }
});
