// TRINITY — Electron Main Process
// Voice-First HUD: kleines, randloses, transparentes Fenster mit Waveform.
// Tray-Icon + Win+J Global-Hotkey zum Ein-/Ausblenden + Aktivieren.

const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, screen } = require('electron');
const path = require('path');

let mainWindow = null;
let tray = null;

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

function createTray() {
  tray = new Tray(path.join(__dirname, 'assets', 'tray.png'));
  tray.setToolTip('TRINITY');

  const contextMenu = Menu.buildFromTemplate([
    { label: 'Trinity anzeigen', click: () => toggleWindow() },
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
  tray.on('click', () => toggleWindow());
}

app.whenReady().then(() => {
  createWindow();
  createTray();

  const registered = globalShortcut.register('Super+J', toggleWindow);
  if (!registered) {
    console.error('Konnte Hotkey Win+J nicht registrieren.');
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
