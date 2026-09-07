// TrinityOS Builder — eigenständiges Fenster für den 3D-Service-Graph
// (Three.js, siehe renderer/builder3d.js). Bewusst NICHT Teil des Haupt-HUDs
// (main.js) oder der TrinityOS Display (trinity-display.js) — der alte
// Builder-Modus hing am Hauptfenster und hätte dessen aktuelles, bereits
// getestetes Tray-Panel-Design (inkl. Chat-Verlauf) zerstört. Eigener,
// separater Electron-Einstiegspunkt (npm run builder), Regel 9: jedes
// Feature einzeln deaktivierbar/startbar.
//
// `builder.enabled` in config/settings.json steuert, ob das Fenster
// überhaupt startet — deaktiviert und trotzdem direkt aufgerufen, beendet
// sich der Prozess sofort mit einer klaren Log-Zeile (kein leeres Fenster).
const { app, BrowserWindow } = require("electron");
const path = require("path");
const fs = require("fs");

function loadSettings() {
  const settingsPath = path.join(__dirname, "..", "config", "settings.json");
  const examplePath = path.join(__dirname, "..", "config", "settings.example.json");
  const target = fs.existsSync(settingsPath) ? settingsPath : examplePath;
  try {
    return JSON.parse(fs.readFileSync(target, "utf-8"));
  } catch (err) {
    console.error("TrinityOS Builder: settings.json/example konnte nicht gelesen werden:", err);
    return {};
  }
}

let builderWindow = null;

function createBuilderWindow() {
  builderWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    frame: false,
    resizable: true,
    movable: true,
    skipTaskbar: false,
    backgroundColor: "#050a0e",
    webPreferences: {
      // Kein Preload: das Fenster braucht keinerlei Node/IPC-Zugriff — die
      // WS-Verbindung zum Backend läuft direkt im Renderer (gleiches Muster
      // wie shell.js/display.js). Kleinstmögliche Angriffsfläche.
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  builderWindow.loadFile(path.join(__dirname, "renderer", "builder.html"));

  builderWindow.on("closed", () => {
    builderWindow = null;
  });
}

// Sicherheitsanforderung "manuelles Schließen": Strg+C im Terminal beendet
// sauber, statt sich auf Task-Manager zu verlassen (siehe auch
// trinity-display.js). Zusätzlich hat builder.html einen sichtbaren
// ×-Button (window.close(), keine IPC nötig).
function shutdown() {
  app.quit();
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

app.whenReady().then(() => {
  const settings = loadSettings();

  if (!(settings.builder && settings.builder.enabled)) {
    console.log("TrinityOS Builder: builder.enabled=false in settings.json — Fenster startet nicht");
    app.quit();
    return;
  }

  createBuilderWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createBuilderWindow();
  });
});

app.on("window-all-closed", () => {
  app.quit();
});
