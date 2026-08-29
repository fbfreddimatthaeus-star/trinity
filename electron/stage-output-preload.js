// TRINITY Stage-Output — Preload Script
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trinityStageAPI', {
  onCommand: (callback) => ipcRenderer.on('stage:command', (_event, data) => callback(data)),
});
