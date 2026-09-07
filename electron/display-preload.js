const { contextBridge, ipcRenderer } = require("electron");

// Bewusst minimal: die Display läuft rein passiv (kein Quick-Access, keine
// Buttons, siehe Vorgabe "Kein Menü, keine Buttons, keine sichtbaren
// Controls im Betrieb") — der einzige Bedarf an Main-Prozess-Daten ist der
// Kosten-Wert aus logs/tokens.json, den der Renderer selbst nicht lesen darf
// (contextIsolation/kein nodeIntegration).
contextBridge.exposeInMainWorld("trinityDisplayAPI", {
  getCostToday: () => ipcRenderer.invoke("display-cost-today"),
});
