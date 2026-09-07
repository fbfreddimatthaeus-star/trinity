// TrinityOS Display — Ambient Display für den oberen/zweiten Monitor (siehe
// CLAUDE.md "Ambient Display"). Eigener, separater Electron-Einstiegspunkt
// (npm run display), unabhängig von main.js (Tray) und trinity-shell.js
// (Hauptmonitor-Overlay) — Regel 9: jedes Feature einzeln
// deaktivierbar/startbar.
//
// `display.enabled` in config/settings.json steuert, ob die Display
// überhaupt startet — wird die Datei direkt aufgerufen aber ist deaktiviert,
// beendet sich der Prozess sofort mit einer klaren Log-Zeile (kein stilles
// Nichtstun, kein leeres Fenster).
const { app, BrowserWindow, screen, ipcMain } = require("electron");
const path = require("path");
const fs = require("fs");
const { resolveDisplay } = require("./monitor-utils");

function loadSettings() {
  const settingsPath = path.join(__dirname, "..", "config", "settings.json");
  const examplePath = path.join(__dirname, "..", "config", "settings.example.json");
  const target = fs.existsSync(settingsPath) ? settingsPath : examplePath;
  try {
    return JSON.parse(fs.readFileSync(target, "utf-8"));
  } catch (err) {
    console.error("TrinityOS Display: settings.json/example konnte nicht gelesen werden:", err);
    return {};
  }
}

// Gleiche Summierlogik wie backend/services/token_log.py::today_cost_usd() —
// bewusst dupliziert statt über IPC/HTTP an Python angebunden, damit die
// Display auch ohne laufendes Backend ihren Kosten-Block anzeigen kann.
// Regel 10: fehlende/kaputte Datei -> 0, nie ein Absturz.
function readCostToday() {
  const tokensPath = path.join(__dirname, "..", "logs", "tokens.json");
  try {
    if (!fs.existsSync(tokensPath)) return 0;
    const data = JSON.parse(fs.readFileSync(tokensPath, "utf-8"));
    if (!Array.isArray(data)) return 0;
    const today = new Date().toISOString().slice(0, 10); // UTC YYYY-MM-DD, wie Python date.isoformat()
    const total = data.reduce((sum, entry) => {
      if (!entry || typeof entry !== "object") return sum;
      const ts = String(entry.timestamp || "");
      if (!ts.startsWith(today)) return sum;
      return sum + (Number(entry.cost_usd) || 0);
    }, 0);
    return Math.round(total * 1e6) / 1e6;
  } catch (err) {
    console.warn("TrinityOS Display: Kosten-Log konnte nicht gelesen werden:", err);
    return 0;
  }
}

let displayWindow = null;

function createDisplayWindow(settings) {
  const target = resolveDisplay(screen, (settings.display && settings.display.index) ?? 1);
  const { x, y, width, height } = target.bounds;

  displayWindow = new BrowserWindow({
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
    backgroundColor: "#00161826",
    webPreferences: {
      preload: path.join(__dirname, "display-preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  displayWindow.setAlwaysOnTop(true, "screen-saver");
  displayWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  // Anders als die Shell: keine interaktiven Elemente vorgesehen (Vorgabe:
  // "Kein Menü, keine Buttons, keine sichtbaren Controls im Betrieb") —
  // deshalb dauerhaft klick-durchlässig, kein Umschalt-IPC nötig.
  displayWindow.setIgnoreMouseEvents(true, { forward: true });

  displayWindow.loadFile(path.join(__dirname, "renderer", "display.html"));

  displayWindow.on("closed", () => {
    displayWindow = null;
  });
}

ipcMain.handle("display-cost-today", () => readCostToday());

// Sicherheitsanforderung "manuelles Schließen" (nur für diese Display, siehe
// Vorgabe "sauber beenden via Strg+C"): Electron beendet ein always-on-top,
// frameloses, skipTaskbar-Fenster ohne explizites Handling nicht zuverlässig
// über Strg+C im Terminal — hier bewusst verdrahtet, statt sich auf
// Task-Manager/Kill zu verlassen.
function shutdown() {
  app.quit();
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

app.whenReady().then(() => {
  const settings = loadSettings();

  if (!(settings.display && settings.display.enabled)) {
    console.log("TrinityOS Display: display.enabled=false in settings.json — Display startet nicht");
    app.quit();
    return;
  }

  createDisplayWindow(settings);

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createDisplayWindow(settings);
  });
});

app.on("window-all-closed", () => {
  // Anders als main.js (Tray-App, minimiert nur): dies ist ein einzweckiges
  // Anzeige-Fenster, Schließen soll den Prozess wirklich beenden.
  app.quit();
});
