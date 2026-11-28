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
    console.error("TrinityOS Display: settings.json/example konnte nicht gelesen werden:", err);
    return {};
  }
}

// Gleiche Summierlogik wie backend/services/token_log.py::today_cost_usd()/
// weekly_report() ("source"=="claude" -> Eskalation) — bewusst dupliziert
// statt über IPC/HTTP an Python angebunden, damit die Display auch ohne
// laufendes Backend ihren Kosten-/Job-Block anzeigen kann. Regel 10:
// fehlende/kaputte Datei -> Nullwerte, nie ein Absturz.
function readStatsToday() {
  const tokensPath = path.join(__dirname, "..", "logs", "tokens.json");
  const result = { costToday: 0, escalationsToday: 0 };
  try {
    if (!fs.existsSync(tokensPath)) return result;
    const data = JSON.parse(fs.readFileSync(tokensPath, "utf-8"));
    if (!Array.isArray(data)) return result;
    const today = new Date().toISOString().slice(0, 10); // UTC YYYY-MM-DD, wie Python date.isoformat()
    let cost = 0;
    let escalations = 0;
    for (const entry of data) {
      if (!entry || typeof entry !== "object") continue;
      const ts = String(entry.timestamp || "");
      if (!ts.startsWith(today)) continue;
      cost += Number(entry.cost_usd) || 0;
      if (entry.source === "claude") escalations += 1;
    }
    result.costToday = Math.round(cost * 1e6) / 1e6;
    result.escalationsToday = escalations;
    return result;
  } catch (err) {
    console.warn("TrinityOS Display: Kosten-/Statistik-Log konnte nicht gelesen werden:", err);
    return result;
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
      sandbox: true,
    },
  });

  displayWindow.setAlwaysOnTop(true, "screen-saver");
  displayWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  // Standardmäßig klick-durchlässig (Vorgabe: "Kein Menü, keine Buttons im
  // Betrieb"). Seit dem Builder Projection System (2026-10-29) schaltet der
  // Renderer über display-set-interactive um, solange die Maus über der Bühne,
  // der Warteschlange oder der Struktur-Liste ist (Zoom, Drehen, Klicks) —
  // gleiches Muster wie die Shell (trinity-shell.js).
  displayWindow.setIgnoreMouseEvents(true, { forward: true });
  // Interaktive Inhalte (Markdown-Links, Karten, Viewer) dürfen das Fenster nie
  // wegnavigieren oder neue Fenster öffnen.
  displayWindow.webContents.on("will-navigate", (event) => event.preventDefault());
  displayWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  // Marketplace Schritt 3c: fremde Seiten in der Bühne bekommen keine Kamera, kein Mikrofon, keinen Standort,
  // keine Benachrichtigung. Nur Vollbild für Videos (Electron erlaubt sonst alles).
  displayWindow.webContents.session.setPermissionRequestHandler((_wc, permission, callback) =>
    callback(permission === "fullscreen"));
  displayWindow.webContents.session.setPermissionCheckHandler((_wc, permission) => permission === "fullscreen");

  displayWindow.loadFile(path.join(__dirname, "renderer", "display.html"));

  displayWindow.on("closed", () => {
    displayWindow = null;
  });
}

// Marketplace Schritt 3c: nur display.html im Hauptframe, nie ein Stage-iframe
const isFromDisplay = (event) => fromPage(event, displayWindow, "display.html");

ipcMain.handle("display-stats", (event) => (isFromDisplay(event) ? readStatsToday() : null));
ipcMain.handle("get-ws-token", (event) => (isFromDisplay(event) ? readWsToken() : null)); // B7 (2026-09-26)

// Builder Projection System (2026-10-29): nur vom eigenen Fenster, nur true/false.
ipcMain.on("display-set-interactive", (event, interactive) => {
  if (!isFromDisplay(event) || typeof interactive !== "boolean") return;
  displayWindow.setIgnoreMouseEvents(!interactive, { forward: !interactive });
});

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
  appearanceMain.register();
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
