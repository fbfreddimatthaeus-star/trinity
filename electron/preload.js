const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("trinityAPI", {
  onWinJ: (callback) => ipcRenderer.on("win-j-pressed", callback),
  // Zieldatei Block 8 (KERN) — Builder-Modus im Haupt-HUD-Fenster (kein
  // eigenes BrowserWindow mehr, siehe main.js/app.js/builder-view.js).
  onToggleBuilder: (callback) => ipcRenderer.on("toggle-builder", callback),
  resizeForBuilder: () => ipcRenderer.send("resize-for-builder"),
  resizeForChat: () => ipcRenderer.send("resize-for-chat"),
});
