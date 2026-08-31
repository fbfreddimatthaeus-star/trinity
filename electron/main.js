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

// Redesign (2026-08-31, "Trinity Ui-Komponenten"): Trinity ist jetzt ein
// grosses Vollbild-Fenster mit zwei Modi (Voice/Builder) statt einer kleinen
// schwebenden HUD-Karte. Groesse = Arbeitsbereich des primaeren Monitors
// (screen.workArea, NICHT .bounds — schliesst die Taskleiste aus, damit
// Trinity nie mit ihr um Platz kaempft). Bewusst KEIN echtes OS-Vollbild
// (setFullScreen): das aendert Taskleisten-Verhalten und kann mit anderen
// Vollbild-Apps kollidieren — workArea wirkt visuell genauso "voll", bleibt
// aber ein normales Fenster (Alt-Tab funktioniert, kein Fullscreen-Uebergang).
// Bleibt bewusst auf dem primaeren Monitor (unveraendert) — konkurriert damit
// nie mit dem separat gestarteten Ambient-Display-Fenster auf einem zweiten
// Monitor. Die CSS-Seite (renderer/styles.css) ist entsprechend fluessig
// (flex/vw/vh) gebaut, nicht auf eine feste Pixelgroesse.
function createWindow() {
  const primaryDisplay = screen.getPrimaryDisplay();
  const { x, y, width, height } = primaryDisplay.workArea;

  mainWindow = new BrowserWindow({
    x,
    y,
    width,
    height,
    frame: false,
    transparent: false,
    resizable: false,
    movable: false,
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

  // Kein Auto-Hide bei Fokusverlust mehr (war sinnvoll fuer die kleine
  // schwebende HUD-Karte, widerspricht aber einer dauerhaft praesenten
  // Vollbild-Oberflaeche). Win+J bleibt der einzige Weg zum Ein-/Ausblenden,
  // der aktive Modus (Voice/Builder) bleibt dabei erhalten.
}

// Toggle-Signal an den Renderer, der den eigentlichen Modus-Zustand haelt
// (main.js kennt "Voice/Builder" bewusst nicht selbst, um nicht mit dem
// WS-getriebenen Zustand aus main.py auseinanderzulaufen).
function requestToggleBuilder() {
  if (mainWindow) mainWindow.webContents.send('mode:toggle-builder');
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

// --- Modus-Wechsel (Voice/Builder) -------------------------------------------
// Redesign (2026-08-31): das Fenster hat jetzt eine konstante Groesse
// (workArea) — kein natives Groessenaendern mehr fuer Builder/Projektion,
// der Renderer wechselt den Modus rein per CSS/JS. Vorher: window:expand-
// side-panel/window:collapse-side-panel (native setBounds) + ein 60s-Auto-
// Close-Timer fuer den Builder. Beides entfernt — ein Nutzer, der einen
// live Node-Graphen liest, soll nicht nach 60s ohne Mausbewegung rausfliegen.
// Sicherstellen, dass ein per Sprachbefehl ausgeloester Moduswechsel sichtbar
// ist, auch wenn Trinity gerade versteckt war (show:false ist Standard).
ipcMain.on('window:ensure-visible', () => {
  if (!mainWindow) return;
  if (!mainWindow.isVisible()) mainWindow.show();
  mainWindow.focus();
});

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
