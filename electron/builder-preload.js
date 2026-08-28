// TRINITY Builder — Preload Script (TrinityOS Phase D)
// Minimale, sichere Brücke zwischen Builder-Renderer und Main Process.

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trinityBuilderAPI', {
  getOverview: () => ipcRenderer.invoke('builder:get-overview'),
  updateQuickAccess: (apps) => ipcRenderer.invoke('builder:update-quick-access', apps),
  // Haelt das Auto-Close-Timeout am Leben, solange der Nutzer im Fenster aktiv ist.
  reportActivity: () => ipcRenderer.send('builder:activity'),
});
