// TrinityOS Shell — fullscreen Overlay über dem Windows-Desktop (siehe
// CLAUDE.md "TrinityOS Shell"). Eigener, separater Electron-Einstiegspunkt
// (npm run shell / start-trinity-shell.bat), getrennt vom kompakten Tray-HUD
// (main.js) — Regel 9: jedes Feature einzeln deaktivierbar/startbar.
//
// `shell_enabled` in config/settings.json steuert, ob die Shell überhaupt
// startet — wird die Datei direkt aufgerufen aber ist deaktiviert, beendet
// sich der Prozess sofort mit einer klaren Log-Zeile statt eines leeren
// Fensters (kein stilles Nichtstun).
const { app, BrowserWindow, screen, ipcMain, Menu } = require("electron");
const path = require("path");
const fs = require("fs");
const { readWsToken } = require("./settings-io");
const appearanceMain = require("./appearance-main"); // Anhang D.6: Aussehen wie im HUD
const { fromPage } = require("./ipc-guard"); // Marketplace Schritt 3c (ADR 0006 Punkt 4)

function loadSettings() {
  const settingsPath = path.join(__dirname, "..", "config", "settings.json");
  const examplePath = path.join(__dirname, "..", "config", "settings.example.json");
  const target = fs.existsSync(settingsPath) ? settingsPath : examplePath;
  try {
    return JSON.parse(fs.readFileSync(target, "utf-8"));
  } catch (err) {
    console.error("TrinityOS Shell: settings.json/example konnte nicht gelesen werden:", err);
    return {};
  }
}

let shellWindow = null;

function createShellWindow() {
  const display = screen.getPrimaryDisplay();
  const { x, y, width, height } = display.bounds; // echtes Vollbild, inkl. Taskbar-Bereich

  shellWindow = new BrowserWindow({
    x,
    y,
    width,
    height,
    frame: false,
    transparent: true,
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    movable: false,
    hasShadow: false,
    focusable: true,
    backgroundColor: "#00050a0e",
    webPreferences: {
      preload: path.join(__dirname, "shell-preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  shellWindow.setAlwaysOnTop(true, "screen-saver");
  shellWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  // Standardmäßig klick-durchlässig — Klicks auf leere Flächen gehen zum
  // Desktop durch. Der Renderer schaltet auf interaktiven HUD-Elementen
  // (Quick-Access-Leiste etc.) per IPC gezielt wieder um.
  shellWindow.setIgnoreMouseEvents(true, { forward: true });

  shellWindow.loadFile(path.join(__dirname, "renderer", "shell.html"));
  // Marketplace Schritt 3c: die Shell bleibt auf shell.html, keine neuen Fenster
  shellWindow.webContents.on("will-navigate", (event) => event.preventDefault());
  shellWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" }));

  shellWindow.webContents.on("did-finish-load", () => {
    const settings = loadSettings();
    shellWindow.webContents.send("shell-config", {
      quickAccess: (settings.shell && settings.shell.quick_access) || [],
    });
  });

  shellWindow.on("closed", () => {
    shellWindow = null;
  });
}

const isFromShell = (event) => fromPage(event, shellWindow, "shell.html");

ipcMain.handle("get-ws-token", (event) => (isFromShell(event) ? readWsToken() : null)); // B7 (2026-09-26)

ipcMain.on("shell-set-interactive", (event, interactive) => {
  if (!isFromShell(event) || typeof interactive !== "boolean") return;
  shellWindow.setIgnoreMouseEvents(!interactive, { forward: !interactive });
});

function applyAutostart(settings) {
  const autostart = !!(settings.shell && settings.shell.autostart);
  try {
    // Eigener Autostart-Eintrag, getrennt vom Tray-App (main.js) — Regel:
    // "Autostart: eigener Eintrag getrennt vom Tray-App" (CLAUDE.md Phase 4).
    // Best-effort: in dieser frühen, ungepackten Entwicklungsphase (electron
    // trinity-shell.js statt eines fertigen .exe-Installers) ist der
    // registrierte Pfad auf die electron.exe + dieses Skript zugeschnitten —
    // kein Absturz falls das scheitert (Regel 10), nur ein Log-Hinweis.
    app.setLoginItemSettings({
      openAtLogin: autostart,
      name: "Trinity Shell",
      path: process.execPath,
      args: [path.join(__dirname, "trinity-shell.js")],
    });
    if (autostart) {
      console.log("TrinityOS Shell: Autostart aktiviert (shell.autostart=true)");
    }
  } catch (err) {
    console.warn("TrinityOS Shell: Autostart konnte nicht gesetzt werden:", err);
  }
}

app.whenReady().then(() => {
  appearanceMain.register();
  const settings = loadSettings();

  if (!settings.shell_enabled) {
    console.log("TrinityOS Shell: shell_enabled=false in settings.json — Shell startet nicht");
    app.quit();
    return;
  }

  Menu.setApplicationMenu(null);
  applyAutostart(settings);
  createShellWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createShellWindow();
  });
});

app.on("window-all-closed", () => {
  app.quit();
});
