const { contextBridge, ipcRenderer } = require("electron");

// Bewusst minimal: die Kosten-/Eskalations-Werte aus logs/tokens.json, die der
// Renderer selbst nicht lesen darf (contextIsolation/kein nodeIntegration),
// der WS-Token und seit dem Builder Projection System (2026-10-29) das
// Umschalten der Klick-Durchlässigkeit über interaktiven Bereichen.
contextBridge.exposeInMainWorld("trinityDisplayAPI", {
  getStats: () => ipcRenderer.invoke("display-stats"),
  getWsToken: () => ipcRenderer.invoke("get-ws-token"), // B7 (2026-09-26)
  getAppearance: () => ipcRenderer.invoke("get-appearance"), // Anhang D.6 (2026-11-09): Aussehen aus settings.json
  // Marketplace Schritt 3c: nur Daten an den Renderer, nie das IPC-Event, kein Rückgabewert
  onAppearance: (callback) => { ipcRenderer.on("appearance", (_event, value) => callback(value)); },
  setInteractive: (interactive) => ipcRenderer.send("display-set-interactive", interactive === true),
});
