// Aussehen (Anhang D.6, 2026-11-09) im Main-Prozess: liefert `settings.appearance` an die Fenster und schickt jede
// Änderung von settings.json live hinterher (Setup, Settings-Panel, Hand). Genutzt von main.js (HUD + Setup),
// trinity-display.js und trinity-shell.js — jeder ist ein eigener Electron-Prozess.
const fs = require("fs");
const path = require("path");
const { ipcMain, BrowserWindow } = require("electron");
const settingsIO = require("./settings-io");
const Appearance = require("./renderer/appearance");
const { fromRenderer } = require("./ipc-guard");

function current() {
  try {
    return Appearance.sanitize((settingsIO.loadSettings() || {}).appearance);
  } catch (_err) {
    return Appearance.sanitize({});
  }
}

let registered = false;

function register() {
  if (registered) return;
  registered = true;
  // Marketplace Schritt 3c: nur eigene Seiten im Hauptframe; ein Stage-iframe bekommt nichts
  ipcMain.handle("get-appearance", (event) => (fromRenderer(event) ? current() : null));
  let last = JSON.stringify(current());
  let timer = null;
  const file = settingsIO.settingsPath();
  try {
    // das Verzeichnis beobachten: settings.json wird atomar ersetzt (os.replace), ein Datei-Watch verlöre die Spur
    fs.watch(path.dirname(file), (_event, name) => {
      if (name && name !== path.basename(file)) return;
      clearTimeout(timer);
      timer = setTimeout(() => {
        const now = current();
        const key = JSON.stringify(now);
        if (key === last) return;
        last = key;
        for (const win of BrowserWindow.getAllWindows()) {
          if (!win.isDestroyed()) win.webContents.send("appearance", now);
        }
      }, 300);
    });
  } catch (_err) {
    // Regel 4: ohne Watch gilt das Aussehen eben ab dem nächsten Start
  }
}

module.exports = { register, current };
