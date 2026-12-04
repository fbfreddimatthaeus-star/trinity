const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("trinityAPI", {
  // Marketplace Schritt 3c (ADR 0006 Punkt 4): on* geben nur Daten weiter, nie das IPC-Event (event.sender) und
  // nie das ipcRenderer-Objekt als Rückgabewert.
  onWinJ: (callback) => { ipcRenderer.on("win-j-pressed", () => callback()); },
  // Zieldatei Block 8 (KERN) — Builder-Modus im Haupt-HUD-Fenster (kein
  // eigenes BrowserWindow mehr, siehe main.js/app.js/builder-view.js).
  onToggleBuilder: (callback) => { ipcRenderer.on("toggle-builder", () => callback()); },
  resizeForBuilder: () => ipcRenderer.send("resize-for-builder"),
  resizeForChat: () => ipcRenderer.send("resize-for-chat"),
  // Cleanup 2026-09-12 (STATUS.md Phase 8 "Offen"): Renderer kannte
  // builder.enabled bisher nicht — der Button blieb sichtbar auch wenn das
  // Feature per settings.json deaktiviert war (Klick hätte den Chat-
  // Bereich beengt in den Builder-Modus zwingen können, statt gar nicht zu
  // reagieren). Win+B/resize-for-builder waren serverseitig schon immer
  // dagegen abgesichert (siehe main.js builderEnabled()) — das hier ist
  // rein die Sichtbarkeit des Buttons selbst.
  isBuilderEnabled: () => ipcRenderer.invoke("get-builder-enabled"),
  // Produktreife Schritt 2: Schalter, die das HUD beim Start braucht (ui.navigation_v2)
  getUiFlags: () => ipcRenderer.invoke("get-ui-flags"),
  // Produktreife 5f (Zieldatei 46.2): Zustand des Capture-Kürzels und das Signal, den Dialog zu öffnen
  getCaptureState: () => ipcRenderer.invoke("get-capture-state"),
  onCaptureOpen: (callback) => { ipcRenderer.on("capture-open", () => callback()); },
  // Beta-Vorbereitung 1.3: "Neustart"-Button bei "Trinity antwortet nicht" und
  // der Link "Setup öffnen" bei "Kein API Key hinterlegt". `mode`: "all" oder
  // ein einzelner Schritt ("api_key"); alles andere öffnet die Ersteinrichtung.
  restartBackend: () => ipcRenderer.invoke("restart-backend"),
  openSetup: (mode) => ipcRenderer.send("open-setup", mode),
  // 2026-09-23: Models-Panel (Cloud-Provider-Keys, routing_mode — geprüft in
  // electron/provider-settings.js) und Connections-Panel (Kopieren).
  saveProviderSettings: (patch) => ipcRenderer.invoke("save-provider-settings", patch),
  saveTelegramSettings: (patch) => ipcRenderer.invoke("save-telegram-settings", patch),
  copyToClipboard: (text) => ipcRenderer.invoke("copy-to-clipboard", text),
  // B7 (2026-09-26): Token für die WebSocket-Verbindung (siehe settings-io.js readWsToken).
  getWsToken: () => ipcRenderer.invoke("get-ws-token"),
  getRuntimePorts: () => ipcRenderer.invoke("get-runtime-ports"),
  // Marketplace Schritt 3b: Restore/Update zeigt Electron Main als eigenen Dialog an (main.js "confirm-critical")
  confirmCritical: (offer) => ipcRenderer.invoke("confirm-critical", offer),
  getAppearance: () => ipcRenderer.invoke("get-appearance"), // Anhang D.6 (2026-11-09): Aussehen aus settings.json
  onAppearance: (callback) => { ipcRenderer.on("appearance", (_event, value) => callback(value)); },
});
