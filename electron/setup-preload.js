const { contextBridge, ipcRenderer } = require("electron");

// Schmale Brücke für den Setup-Wizard (Beta 1.2) — nur diese Funktionen, kein
// rohes ipcRenderer, kein Dateizugriff im Renderer. Die Gegenstücke stehen in
// setup-window.js und prüfen jeweils, dass der Aufruf aus dem Wizard kommt.
contextBridge.exposeInMainWorld("setupAPI", {
  getState: () => ipcRenderer.invoke("setup-get-state"),
  validateKey: (key) => ipcRenderer.invoke("setup-validate-key", key),
  checkVault: (input) => ipcRenderer.invoke("setup-check-vault", input),
  pickVaultDir: (currentPath) => ipcRenderer.invoke("setup-pick-vault-dir", currentPath),
  openExternal: (url) => ipcRenderer.invoke("setup-open-external", url),
  save: (answers) => ipcRenderer.invoke("setup-save", answers),
  finish: () => ipcRenderer.send("setup-finish"),
  getWsToken: () => ipcRenderer.invoke("get-ws-token"), // B7 (2026-09-26)
  getAppearance: () => ipcRenderer.invoke("get-appearance"),
  openPrivacy: () => ipcRenderer.invoke("setup-open-privacy"),
  testKey: (provider, key) => ipcRenderer.invoke("setup-test-key", provider, key),
});
