const { contextBridge, ipcRenderer } = require("electron");

// Bewusst minimal: die Display läuft rein passiv (kein Quick-Access, keine
// Buttons, siehe Vorgabe "Kein Menü, keine Buttons, keine sichtbaren
// Controls im Betrieb") — der einzige Bedarf an Main-Prozess-Daten sind die
// Kosten-/Eskalations-Werte aus logs/tokens.json, die der Renderer selbst
// nicht lesen darf (contextIsolation/kein nodeIntegration).
contextBridge.exposeInMainWorld("trinityDisplayAPI", {
  getStats: () => ipcRenderer.invoke("display-stats"),
  getWsToken: () => ipcRenderer.invoke("get-ws-token"), // B7 (2026-09-26)
});
