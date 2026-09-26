const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("trinityShellAPI", {
  // true = dieses HUD-Element ist gerade "solide" (fängt Klicks), false =
  // wieder klick-durchlässig (Standardzustand). Renderer ruft das bei
  // mouseenter/mouseleave auf interaktiven Elementen auf.
  setInteractive: (interactive) => ipcRenderer.send("shell-set-interactive", interactive),
  onConfig: (callback) => ipcRenderer.on("shell-config", (_event, config) => callback(config)),
  getWsToken: () => ipcRenderer.invoke("get-ws-token"), // B7 (2026-09-26)
});
