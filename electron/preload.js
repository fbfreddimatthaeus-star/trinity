// TRINITY — Preload Script
// Stellt eine minimale, sichere Bruecke zwischen Renderer und Main Process her.

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trinityAPI', {
  getWsPort: () => ipcRenderer.invoke('trinity:get-ws-port'),
  onActivate: (callback) => ipcRenderer.on('activate', () => callback()),
});
