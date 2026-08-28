// TRINITY — Preload Script
// Stellt eine minimale, sichere Bruecke zwischen Renderer und Main Process her.

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trinityAPI', {
  getWsPort: () => ipcRenderer.invoke('trinity:get-ws-port'),
  onActivate: (callback) => ipcRenderer.on('activate', () => callback()),
  onMuteToggle: (callback) => ipcRenderer.on('mute-toggle', (_event, muted) => callback(muted)),
  // TrinityOS Phase D: Backend meldet per WS 'open_builder' (Sprachbefehl
  // "Trinity Builder") -> Renderer leitet das ueber IPC an den Main-Prozess
  // weiter, der das eigentliche Fenster erzeugt.
  requestOpenBuilder: () => ipcRenderer.send('trinity:open-builder'),
});
