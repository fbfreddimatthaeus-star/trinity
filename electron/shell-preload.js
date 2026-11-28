const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("trinityShellAPI", {
  // true = dieses HUD-Element ist gerade "solide" (fängt Klicks), false =
  // wieder klick-durchlässig (Standardzustand). Renderer ruft das bei
  // mouseenter/mouseleave auf interaktiven Elementen auf.
  setInteractive: (interactive) => ipcRenderer.send("shell-set-interactive", interactive === true),
  // Marketplace Schritt 3c: nur Daten an den Renderer, nie das IPC-Event, kein Rückgabewert
  onConfig: (callback) => { ipcRenderer.on("shell-config", (_event, config) => callback(config)); },
  getWsToken: () => ipcRenderer.invoke("get-ws-token"), // B7 (2026-09-26)
  getAppearance: () => ipcRenderer.invoke("get-appearance"), // Anhang D.6 (2026-11-09): Aussehen aus settings.json
  onAppearance: (callback) => { ipcRenderer.on("appearance", (_event, value) => callback(value)); },
});
