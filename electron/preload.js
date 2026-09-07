const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("trinityAPI", {
  onWinJ: (callback) => ipcRenderer.on("win-j-pressed", callback),
  openBuilder: () => ipcRenderer.send("open-builder"),
});
