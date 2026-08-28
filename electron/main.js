// TRINITY — Electron Main Process
// Voice-First HUD: kleines, randloses, transparentes Fenster mit Waveform.
// Tray-Icon + Win+J Global-Hotkey zum Ein-/Ausblenden + Aktivieren.

const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, screen, Notification, shell } = require('electron');
const path = require('path');
const fs = require('fs');

let mainWindow = null;
let tray = null;
let muted = false;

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
