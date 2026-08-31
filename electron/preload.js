// TRINITY — Preload Script
// Stellt eine minimale, sichere Bruecke zwischen Renderer und Main Process her.

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trinityAPI', {
  getWsPort: () => ipcRenderer.invoke('trinity:get-ws-port'),
  onActivate: (callback) => ipcRenderer.on('activate', () => callback()),
  onMuteToggle: (callback) => ipcRenderer.on('mute-toggle', (_event, muted) => callback(muted)),

  // Redesign (2026-08-31): Voice/Builder sind zwei Vollbild-Modi im selben,
  // konstant grossen Fenster (kein natives Groessenaendern mehr — siehe
  // main.js). onToggleBuilder bleibt als Name (Win+Shift+B toggelt), lauscht
  // aber auf den neuen 'mode:toggle-builder'-Kanal statt 'side-panel:...'.
  // ensureVisible holt das Fenster nach vorn, falls ein WS-Sprachbefehl
  // (Builder/Projektion) kommt waehrend Trinity gerade versteckt ist.
  onToggleBuilder: (callback) => ipcRenderer.on('mode:toggle-builder', () => callback()),
  ensureVisible: () => ipcRenderer.send('window:ensure-visible'),

  // Builder-Inhalte (Quick-Access) — wie zuvor, jetzt im Node-Inspektor der
  // Shell/WindowsAgent-Node statt in einem eigenen Panel-Abschnitt.
  getBuilderOverview: () => ipcRenderer.invoke('builder:get-overview'),
  updateQuickAccess: (apps) => ipcRenderer.invoke('builder:update-quick-access', apps),
});
