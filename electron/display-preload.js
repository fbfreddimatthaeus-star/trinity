// TRINITY Ambient Display — Preload Script
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trinityDisplayAPI', {
  getWsPort: () => ipcRenderer.invoke('trinity:get-ws-port'),
  getOverview: () => ipcRenderer.invoke('display:get-overview'),
  getCostOverview: () => ipcRenderer.invoke('display:get-cost-overview'),
  updateQuickAccess: (apps) => ipcRenderer.invoke('display:update-quick-access', apps),
  sendStageCommand: (data) => ipcRenderer.send('display:stage-command', data),
});
