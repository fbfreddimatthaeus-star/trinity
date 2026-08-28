// TRINITY Shell — Preload Script
// Minimale, sichere Brücke zwischen Shell-Renderer und Main Process
// (gleiches Muster wie preload.js der Hauptapp).

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trinityShellAPI', {
  getWsPort: () => ipcRenderer.invoke('shell:get-ws-port'),
  getSettings: () => ipcRenderer.invoke('shell:get-settings'),
  // interactive=true: Klicks bleiben auf diesem Element (Quick-Access, Uhr, ...).
  // interactive=false: Klick-Durchleitung an den Windows-Desktop wieder aktiv.
  setInteractive: (interactive) => ipcRenderer.send('shell:set-interactive', interactive),
});
