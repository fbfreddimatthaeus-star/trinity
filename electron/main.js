const { app, BrowserWindow, Tray, Menu, globalShortcut, nativeImage, ipcMain } = require("electron");
const path = require("path");
const { spawn } = require("child_process");

let mainWindow = null;
let tray = null;

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 420,
    height: 620,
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

// 3D-Builder-Verknüpfung: startet trinity-builder.js als eigenen,
// unabhängigen Prozess (gleiches Muster wie `npm run builder` — bewusst
// nicht als Fenster/Modus in diesem Prozess, siehe electron/trinity-builder.js
// Kopfkommentar zur Architektur-Entscheidung). detached+unref, damit der
// Builder-Prozess weiterläuft/eigenständig bleibt, auch wenn das Haupt-HUD
// später beendet wird. Respektiert `builder.enabled` in settings.json wie
// gehabt — bei false beendet sich der gestartete Prozess selbst sofort.
function openBuilder() {
  try {
    const child = spawn(process.execPath, [path.join(__dirname, "trinity-builder.js")], {
      cwd: __dirname,
      detached: true,
      stdio: "ignore",
    });
    child.unref();
  } catch (err) {
    console.error("3D-Builder konnte nicht gestartet werden:", err);
  }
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

  // Win+B — Zieldatei Block 4 (GATE) "Builder aus Chat aufrufbar": zweiter,
  // von Chat/Sprache unabhängiger Weg denselben Builder-Prozess zu öffnen
  // (identischer Pfad wie der Button/das open_builder-WS-Event, siehe
  // openBuilder() oben und renderer/app.js).
  const builderOk = globalShortcut.register("Super+B", openBuilder);
  if (!builderOk) {
    console.error("Win+B konnte nicht registriert werden (evtl. von anderer App belegt)");
  }
}

app.whenReady().then(() => {
  createWindow();
  createTray();
  registerHotkey();
  ipcMain.on("open-builder", openBuilder);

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
