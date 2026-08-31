// TRINITY — Electron Main Process
// Voice-First HUD: kleines, randloses, transparentes Fenster mit Waveform.
// Tray-Icon + Win+J Global-Hotkey zum Ein-/Ausblenden + Aktivieren.

const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, screen, Notification, shell } = require('electron');
const path = require('path');
const fs = require('fs');

let mainWindow = null;
let tray = null;
let muted = false;

// --- Punkt 2 (2026-08-30): Builder ist ein Panel im Hauptfenster -------------
// Ersetzt das vorherige eigenstaendige Builder-Fenster (TrinityOS Phase D).
// Der Hauptprozess kennt den Panel-Zustand nicht selbst — er reicht
// Win+Shift+B nur als Toggle-Signal an den Renderer durch, der App-Region
// (Builder vs. Projektion) und Fenstergroesse steuert dieser hier ueber IPC.
let builderAutoCloseTimer = null;
const BUILDER_AUTO_CLOSE_MS = 60000; // Panel schliesst sich selbst nach 60s Inaktivitaet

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
// Punkt 2/3 (2026-08-30): Builder- und Projektions-Panel fahren als Seiten-
// Panel neben der HUD-Spalte aus. Das Fenster wird dafuer breiter/hoeher
// (x/y bleiben fix, das Fenster waechst sichtbar nach rechts/unten — ergibt
// den gewuenschten "slide-in von der Seite"-Effekt zusammen mit der
// width-Transition in styles.css).
const SIDE_PANEL_WIDTH = 460;
const EXPANDED_WIDTH = WINDOW_WIDTH + SIDE_PANEL_WIDTH + 14;
const EXPANDED_HEIGHT = 560;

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
      // Punkt 3: <webview> fuer die Hauptfenster-Projektion (Webseiten zeigen).
      // Guest-Seiten bekommen ueber die webview-Attribute in index.html
      // zusaetzlich nodeintegration=false/contextIsolation=yes — kein Zugriff
      // auf Trinity-Interna, komplett isoliert vom Host-Renderer.
      webviewTag: true,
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
    if (mainWindow) mainWindow.webContents.send('side-panel:auto-close');
  }, BUILDER_AUTO_CLOSE_MS);
}

function stopBuilderAutoClose() {
  clearTimeout(builderAutoCloseTimer);
}

// Toggle-Signal an den Renderer, der den eigentlichen Panel-Zustand haelt
// (main.js kennt "offen/geschlossen" bewusst nicht selbst, um nicht mit dem
// WS-getriebenen Zustand aus main.py auseinanderzulaufen).
function requestToggleBuilder() {
  if (mainWindow) mainWindow.webContents.send('side-panel:toggle-builder');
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

  // Win+B ALLEIN ist ein fest eingebauter Windows-Shortcut (Fokus auf die
  // Taskleisten-Symbole) und kann von keiner App ueberschrieben werden —
  // globalShortcut.register('Super+B', ...) schlaegt deshalb IMMER fehl
  // (verifiziert: registrierte nie erfolgreich, auch nicht auf einem frischen
  // System). Win+Shift+B kollidiert nicht.
  const registeredBuilder = globalShortcut.register('Super+Shift+B', requestToggleBuilder);
  if (!registeredBuilder) {
    console.error('Konnte Hotkey Win+Shift+B (Trinity Builder) nicht registrieren.');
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

// --- Punkt 2/3 (2026-08-30): Seiten-Panel (Builder/Projektion) — IPC ----------
// Der Renderer entscheidet WELCHES Panel/WS-Signal offen ist, der Main-Prozess
// kuemmert sich nur um die eigentliche Fenstergroesse (native BrowserWindow-
// Operation, geht nicht aus dem Renderer). expand/collapse sind bewusst
// idempotent (mehrfaches expand bei bereits offenem Panel aendert nichts).
ipcMain.handle('window:expand-side-panel', (_event, panelType) => {
  if (!mainWindow) return;
  // Builder/Projektion koennen per Sprachbefehl kommen, ohne dass vorher
  // Win+J gedrueckt wurde (Trinity ist standardmaessig versteckt) — sonst
  // wuerde das Panel intern korrekt oeffnen, aber niemand wuerde es sehen.
  if (!mainWindow.isVisible()) {
    mainWindow.show();
  }
  mainWindow.focus();
  const [x, y] = mainWindow.getPosition();
  mainWindow.setBounds({ x, y, width: EXPANDED_WIDTH, height: EXPANDED_HEIGHT });
  // Auto-Close nach Inaktivitaet gilt nur fuer den Builder (Phase-D-Vorgabe),
  // nicht fuer die Projektion — dort waere es stoerend (z.B. ein Video laeuft,
  // ohne dass die Maus sich bewegt).
  if (panelType === 'builder') {
    resetBuilderAutoClose();
  } else {
    stopBuilderAutoClose();
  }
});

ipcMain.handle('window:collapse-side-panel', () => {
  if (!mainWindow) return;
  const [x, y] = mainWindow.getPosition();
  mainWindow.setBounds({ x, y, width: WINDOW_WIDTH, height: WINDOW_HEIGHT });
  stopBuilderAutoClose();
});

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
