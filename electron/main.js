const { app, BrowserWindow, Tray, Menu, globalShortcut, nativeImage, ipcMain } = require("electron");
const path = require("path");
const fs = require("fs");

let mainWindow = null;
let tray = null;

// Zieldatei Block 8.1.1: kein zweites BrowserWindow mehr für den Builder —
// derselbe Fenster-Rahmen wechselt nur die Größe (Chat ist kompakt, der
// Node-Graph braucht mehr Platz), siehe resize-for-builder/-chat weiter
// unten. Windows animiert setSize() nicht nativ (das dritte Argument ist
// laut Electron-Doku nur auf macOS wirksam) — der "kollabiert/entfaltet
// sich"-Effekt (8.1.3) kommt stattdessen aus der CSS-Transition in
// index.html/builder-view.js, die Fenstergröße selbst springt hier.
const CHAT_SIZE = { width: 420, height: 620 };
const BUILDER_SIZE = { width: 1200, height: 760 };

function loadSettings() {
  const settingsPath = path.join(__dirname, "..", "config", "settings.json");
  const examplePath = path.join(__dirname, "..", "config", "settings.example.json");
  const target = fs.existsSync(settingsPath) ? settingsPath : examplePath;
  try {
    return JSON.parse(fs.readFileSync(target, "utf-8"));
  } catch (err) {
    console.error("settings.json/example konnte nicht gelesen werden:", err);
    return {};
  }
}

function builderEnabled() {
  const settings = loadSettings();
  return !!(settings.builder && settings.builder.enabled);
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: CHAT_SIZE.width,
    height: CHAT_SIZE.height,
    frame: false,
    // Richtiges App-Fenster statt Overlay (Nutzerwunsch): kein
    // transparent/alwaysOnTop mehr, dafür resizable — verhält sich wie ein
    // normales Fenster (Taskbar/Alt-Tab funktionierten ohnehin schon,
    // skipTaskbar war nie true). frame:false bleibt für den durchgängigen
    // HUD-Look, kein natives Fenster-Chrome nötig dafür.
    transparent: false,
    resizable: true,
    alwaysOnTop: false,
    skipTaskbar: false,
    backgroundColor: "#050a0e",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.loadFile(path.join(__dirname, "renderer", "index.html"));

  mainWindow.on("close", (event) => {
    // Schliessen minimiert nur ins Tray, App laeuft weiter (Voice Loop im Backend
    // ist unabhaengig, aber die HUD soll nicht versehentlich beendet werden)
    if (!app.isQuitting) {
      event.preventDefault();
      mainWindow.hide();
    }
  });
}

function createTray() {
  const icon = nativeImage.createFromPath(path.join(__dirname, "assets", "tray.png"));
  tray = new Tray(icon);
  tray.setToolTip("Trinity");
  const menu = Menu.buildFromTemplate([
    {
      label: "Trinity anzeigen",
      click: () => {
        mainWindow.show();
        mainWindow.focus();
      },
    },
    { type: "separator" },
    {
      label: "Beenden",
      click: () => {
        app.isQuitting = true;
        app.quit();
      },
    },
  ]);
  tray.setContextMenu(menu);
  tray.on("click", () => {
    if (mainWindow.isVisible()) {
      mainWindow.hide();
    } else {
      mainWindow.show();
      mainWindow.focus();
    }
  });
}

// Block B3: `shortcuts.builder` in settings.json überschreibt den Standard
// "Super+B" (Win+B) — z.B. auf "Alt+B", falls Win+B auf einer bestimmten
// Maschine dauerhaft von etwas anderem belegt ist. Schlägt die konfigurierte
// (oder Standard-) Kombination bei der Registrierung fehl, versucht Trinity
// automatisch "Alt+B" als Ausweiche (weniger Konfliktpotenzial mit vom OS
// selbst reservierten Win-Kombinationen) — nur wenn das nicht bereits die
// konfigurierte Kombination war.
function configuredBuilderShortcut() {
  const settings = loadSettings();
  return (settings.shortcuts && settings.shortcuts.builder) || "Super+B";
}

function toggleBuilderViaHotkey() {
  if (!mainWindow) return;
  if (!builderEnabled()) {
    console.log("Builder-Tastenkürzel: builder.enabled=false in settings.json — kein Builder-Modus");
    return;
  }
  mainWindow.show();
  mainWindow.focus();
  mainWindow.webContents.send("toggle-builder");
}

function registerHotkey() {
  // Win+J — zuverlaessiger Alternativ-Einstieg zum gesprochenen Wake-Word
  const ok = globalShortcut.register("Super+J", () => {
    if (!mainWindow) return;
    mainWindow.show();
    mainWindow.focus();
    mainWindow.webContents.send("win-j-pressed");
  });
  if (!ok) {
    console.error("Win+J konnte nicht registriert werden (evtl. von anderer App belegt)");
  }

  // Win+B (Standard) bzw. `shortcuts.builder` — Zieldatei Block 8.1.2:
  // schaltet den Builder-Modus im selben Fenster um (an/aus). Die
  // Renderer-Seite (app.js) entscheidet anhand von TrinityBuilder.isOpen()
  // welche Richtung gemeint ist — main.js schickt nur das rohe Signal,
  // respektiert aber weiterhin builder.enabled (Regel 9, wie zuvor bei der
  // eigenständigen trinity-builder.js).
  const primaryKey = configuredBuilderShortcut();
  let builderOk = globalShortcut.register(primaryKey, toggleBuilderViaHotkey);
  let activeBuilderKey = primaryKey;

  if (!builderOk && primaryKey !== "Alt+B") {
    console.warn(`${primaryKey} konnte nicht registriert werden — versuche Alt+B als Ausweiche`);
    builderOk = globalShortcut.register("Alt+B", toggleBuilderViaHotkey);
    activeBuilderKey = "Alt+B";
  }

  if (!builderOk) {
    console.error(
      `Builder-Tastenkürzel konnte nicht registriert werden (weder ${primaryKey} noch Alt+B) — ` +
      "evtl. von anderer App/vom OS belegt. Builder bleibt über Chat/Sprache und den Chat-Link erreichbar."
    );
  } else {
    console.log(`Builder-Tastenkürzel aktiv: ${activeBuilderKey}`);
  }
}

function registerBuilderResizeHandlers() {
  // Zieldatei 8.1.1/8.1.3 — Größenwechsel statt zweitem Fenster. Respektiert
  // builder.enabled genau wie Win+B oben (falls z.B. der Sprach-/Chat-Intent
  // "öffne den Builder" trotz deaktiviertem Feature ausgelöst wird, siehe
  // backend/agents/orchestrator.py — der Intent kennt settings.json nicht,
  // diese Prüfung hier ist die tatsächliche Durchsetzung).
  ipcMain.on("resize-for-builder", () => {
    if (!mainWindow || !builderEnabled()) return;
    mainWindow.setSize(BUILDER_SIZE.width, BUILDER_SIZE.height);
  });
  ipcMain.on("resize-for-chat", () => {
    if (!mainWindow) return;
    mainWindow.setSize(CHAT_SIZE.width, CHAT_SIZE.height);
  });

  // Cleanup 2026-09-12 (STATUS.md Phase 8 "Offen"): lässt app.js den
  // builder-link-Button ausblenden statt ihn bei deaktiviertem Feature
  // sichtbar, aber wirkungslos zu lassen (die eigentliche Durchsetzung war
  // hier schon immer serverseitig, siehe builderEnabled() oben).
  ipcMain.handle("get-builder-enabled", () => builderEnabled());
}

app.whenReady().then(() => {
  createWindow();
  createTray();
  registerHotkey();
  registerBuilderResizeHandlers();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  // Tray-App bleibt am Leben (Windows-Konvention fuer Tray-Apps), kein app.quit()
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
});
