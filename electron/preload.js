// TRINITY — Preload Script
// Stellt eine minimale, sichere Bruecke zwischen Renderer und Main Process her.

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trinityAPI', {
  getWsPort: () => ipcRenderer.invoke('trinity:get-ws-port'),
  onActivate: (callback) => ipcRenderer.on('activate', () => callback()),
  onMuteToggle: (callback) => ipcRenderer.on('mute-toggle', (_event, muted) => callback(muted)),

  // Punkt 2/3 (2026-08-30): Builder + Projektion sind Seiten-Panels im
  // Hauptfenster (kein eigenes Fenster mehr). expandSidePanel/collapseSidePanel
  // aendern die native Fenstergroesse (kann nur der Main-Prozess), der
  // Renderer selbst steuert per CSS welches Panel sichtbar ist.
  expandSidePanel: (panelType) => ipcRenderer.invoke('window:expand-side-panel', panelType),
  collapseSidePanel: () => ipcRenderer.invoke('window:collapse-side-panel'),
  onToggleBuilder: (callback) => ipcRenderer.on('side-panel:toggle-builder', () => callback()),
  onSidePanelAutoClose: (callback) => ipcRenderer.on('side-panel:auto-close', () => callback()),
  reportActivity: () => ipcRenderer.send('builder:activity'),

  // Builder-Inhalte (Quick-Access/Routing/Vault/Stimme) — wie zuvor im
  // eigenstaendigen Builder-Fenster, jetzt vom Hauptfenster aus aufgerufen.
  getBuilderOverview: () => ipcRenderer.invoke('builder:get-overview'),
  updateQuickAccess: (apps) => ipcRenderer.invoke('builder:update-quick-access', apps),
});
