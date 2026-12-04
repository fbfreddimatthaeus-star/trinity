const { app, BrowserWindow, Tray, Menu, globalShortcut, nativeImage, ipcMain, clipboard, screen, dialog } = require("electron");
const windowState = require("./window-state");
const path = require("path");

const settingsIO = require("./settings-io");
const { buildProviderPatch } = require("./provider-settings");
const { buildTelegramPatch } = require("./telegram-settings");
const setupWindow = require("./setup-window");
const appearanceMain = require("./appearance-main"); // Anhang D.6: Aussehen live an alle Fenster
const { wizardNeeded } = require("./setup-logic");
const capture = require("./capture"); // Produktreife 5f (Zieldatei 46.2): Global Capture
const confirmCritical = require("./confirm-critical"); // Marketplace Schritt 3b: Gegenzeichnung (ADR 0006 Punkt 3)
const { fromPage, sizeOk, MAX_SETTINGS_PAYLOAD } = require("./ipc-guard"); // Marketplace Schritt 3c (ADR 0006 Punkt 4)

let mainWindow = null;
let tray = null;

// Zieldatei Block 8.1.1: kein zweites BrowserWindow mehr für den Builder —
// derselbe Fenster-Rahmen wechselt nur die Größe. Windows animiert setSize()
// nicht nativ (das dritte Argument ist laut Electron-Doku nur auf macOS
// wirksam) — der "kollabiert/entfaltet sich"-Effekt (8.1.3) kommt
// stattdessen aus der CSS-Transition in index.html/builder-view.js, die
// Fenstergröße selbst springt hier.
//
// Dashboard-Redesign (2026-09-22, Nutzerentscheidung): Core ist jetzt die
// neue Standardgröße — der alte kompakte 420×620-Chat-Modus (aus CLAUDE.md
// "immer präsent, nie im Weg") ist mit dem Sternensystem-Layout nicht mehr
// vereinbar. CHAT_SIZE und BUILDER_SIZE sind deshalb bewusst identisch:
// beide Modi teilen sich jetzt dasselbe große Fenster, resize-for-builder/
// -chat bleiben als IPC-Round-Trip bestehen (Builder-Öffnen/Schließen löst
// weiterhin denselben Pfad aus), springen aber effektiv nicht mehr in der
// Größe.
const CHAT_SIZE = { width: 1440, height: 900 };
const BUILDER_SIZE = { width: 1440, height: 900 };

// Beta-Vorbereitung 1.2: Lesen (und für den Setup-Wizard Schreiben) von
// settings.json steckt in settings-io.js — gleiches Verhalten wie zuvor
// (settings.json, sonst das Example, nie eine Exception), plus BOM-Toleranz
// und TRINITY_SETTINGS_PATH-Override für Tests.
function loadSettings() {
  return settingsIO.loadSettings();
}

function builderEnabled() {
  const settings = loadSettings();
  return !!(settings.builder && settings.builder.enabled);
}

function createWindow() {
  // 2026-11-09 (HUD Titanium Copper, PDF Seite 12): Größe, Position, Monitor und Maximierung kommen vom letzten Mal;
  // fehlt der Monitor, öffnet das Fenster sichtbar auf dem Hauptbildschirm.
  const stateFile = path.join(app.getPath("userData"), "window-state.json");
  const bounds = windowState.restore(windowState.load(stateFile), screen.getAllDisplays(), screen.getPrimaryDisplay(), CHAT_SIZE);
  mainWindow = new BrowserWindow({
    x: bounds.x,
    y: bounds.y,
    width: bounds.width,
    height: bounds.height,
    minWidth: windowState.MIN.width,
    minHeight: windowState.MIN.height,
    frame: false,
    // Richtiges App-Fenster statt Overlay (Nutzerwunsch): kein
    // transparent/alwaysOnTop mehr, dafür resizable — verhält sich wie ein
    // normales Fenster (Taskbar/Alt-Tab funktionierten ohnehin schon,
    // skipTaskbar war nie true). frame:false bleibt für den durchgängigen
    // HUD-Look, kein natives Fenster-Chrome nötig dafür.
    transparent: false,
    resizable: true,
    alwaysOnTop: false,
    skipTaskbar: false,
    backgroundColor: "#10100F", // Titanium Copper Grund: kein helles Aufblitzen beim Laden
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  if (bounds.maximized) mainWindow.maximize();
  windowState.track(mainWindow, stateFile);
  mainWindow.loadFile(path.join(__dirname, "renderer", "index.html"));
  // 2026-10-27 (Dateien im Chat): eine Datei, die neben die Ablagefläche fällt, darf das HUD nie
  // durch die Datei ersetzen — das Fenster bleibt immer auf index.html (app.js nimmt Drops selbst an).
  mainWindow.webContents.on("will-navigate", (event) => event.preventDefault());
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" })); // Marketplace Schritt 3c: keine neuen Fenster

  mainWindow.on("close", (event) => {
    // Schliessen minimiert nur ins Tray, App laeuft weiter (Voice Loop im Backend
    // ist unabhaengig, aber die HUD soll nicht versehentlich beendet werden)
    if (!app.isQuitting) {
      event.preventDefault();
      mainWindow.hide();
    }
  });
}

function createTray() {
  const icon = nativeImage.createFromPath(path.join(__dirname, "assets", "tray.png"));
  tray = new Tray(icon);
  tray.setToolTip("Trinity");
  const menu = Menu.buildFromTemplate([
    {
      label: "Trinity anzeigen",
      click: () => {
        if (!mainWindow) return;
        mainWindow.show();
        mainWindow.focus();
      },
    },
    {
      label: "Einrichtung öffnen…",
      click: () => {
        setupWindow.open({ mode: "all" });
      },
    },
    { type: "separator" },
    {
      label: "Beenden",
      click: () => {
        app.isQuitting = true;
        app.quit();
      },
    },
  ]);
  tray.setContextMenu(menu);
  tray.on("click", () => {
    if (!mainWindow) return;
    if (mainWindow.isVisible()) {
      mainWindow.hide();
    } else {
      mainWindow.show();
      mainWindow.focus();
    }
  });
}

// 2026-11-09 (BETA_TESTPLAN-Probelauf): Standard ist Alt+B. Win+B ("Super+B") belegt Windows selbst
// (Fokus auf den Infobereich), die Registrierung scheiterte auf jedem getesteten PC, und die Begrüßung
// nannte trotzdem Win+B.
// Block B3: `shortcuts.builder` in settings.json überschreibt den Standard
// (früher "Super+B"), falls Alt+B auf einer bestimmten Maschine dauerhaft
// von etwas anderem belegt ist. Schlägt die konfigurierte
// (oder Standard-) Kombination bei der Registrierung fehl, versucht Trinity
// automatisch "Alt+B" als Ausweiche (weniger Konfliktpotenzial mit vom OS
// selbst reservierten Win-Kombinationen) — nur wenn das nicht bereits die
// konfigurierte Kombination war.
function configuredBuilderShortcut() {
  const settings = loadSettings();
  return (settings.shortcuts && settings.shortcuts.builder) || "Alt+B";
}

function toggleBuilderViaHotkey() {
  if (!mainWindow) return;
  if (!builderEnabled()) {
    console.log("Builder-Tastenkürzel: builder.enabled=false in settings.json — kein Builder-Modus");
    return;
  }
  mainWindow.show();
  mainWindow.focus();
  mainWindow.webContents.send("toggle-builder");
}

// Produktreife 5f: Zustand des Capture-Kürzels fürs HUD (Konfliktmeldung statt stillem Überschreiben)
let captureState = { enabled: false, shortcut: capture.DEFAULT_SHORTCUT, active: false, error: null };

function registerHotkey() {
  // Win+J — zuverlaessiger Alternativ-Einstieg zum gesprochenen Wake-Word
  const ok = globalShortcut.register("Super+J", () => {
    if (!mainWindow) return;
    mainWindow.show();
    mainWindow.focus();
    mainWindow.webContents.send("win-j-pressed");
  });
  if (!ok) {
    console.error("Win+J konnte nicht registriert werden (evtl. von anderer App belegt)");
  }

  // Win+B (Standard) bzw. `shortcuts.builder` — Zieldatei Block 8.1.2:
  // schaltet den Builder-Modus im selben Fenster um (an/aus). Die
  // Renderer-Seite (app.js) entscheidet anhand von TrinityBuilder.isOpen()
  // welche Richtung gemeint ist — main.js schickt nur das rohe Signal,
  // respektiert aber weiterhin builder.enabled (Regel 9, wie zuvor bei der
  // eigenständigen trinity-builder.js).
  const primaryKey = configuredBuilderShortcut();
  let builderOk = globalShortcut.register(primaryKey, toggleBuilderViaHotkey);
  let activeBuilderKey = primaryKey;

  if (!builderOk && primaryKey !== "Alt+B") {
    console.warn(`${primaryKey} konnte nicht registriert werden — versuche Alt+B als Ausweiche`);
    builderOk = globalShortcut.register("Alt+B", toggleBuilderViaHotkey);
    activeBuilderKey = "Alt+B";
  }

  if (!builderOk) {
    console.error(
      `Builder-Tastenkürzel konnte nicht registriert werden (weder ${primaryKey} noch Alt+B) — ` +
      "evtl. von anderer App/vom OS belegt. Builder bleibt über Chat/Sprache und den Chat-Link erreichbar."
    );
  } else {
    console.log(`Builder-Tastenkürzel aktiv: ${activeBuilderKey}`);
  }

  // Produktreife 5f (Zieldatei 46.2, PROTOTYP): nur mit capture.enabled, eigenes Kürzel, nie Super+J oder das Builder-Kürzel
  captureState = capture.setup(loadSettings().capture, ["Super+J", primaryKey, activeBuilderKey],
    (key, fn) => globalShortcut.register(key, fn), () => {
      if (!mainWindow) return;
      mainWindow.show();
      mainWindow.focus();
      mainWindow.webContents.send("capture-open");
    });
  if (captureState.error) console.warn(`Capture: ${captureState.error}`);
}

function registerBuilderResizeHandlers() {
  // Zieldatei 8.1.1/8.1.3 — Größenwechsel statt zweitem Fenster. Respektiert
  // builder.enabled genau wie Win+B oben (falls z.B. der Sprach-/Chat-Intent
  // "öffne den Builder" trotz deaktiviertem Feature ausgelöst wird, siehe
  // backend/agents/orchestrator.py — der Intent kennt settings.json nicht,
  // diese Prüfung hier ist die tatsächliche Durchsetzung).
  // 2026-11-09: beide Modi teilen sich die gemerkte Fenstergröße — kein setSize() mehr, das hätte die vom Nutzer
  // gewählte Größe bei jedem Wechsel auf CHAT_SIZE/BUILDER_SIZE zurückgesetzt. Die Prüfung builder.enabled bleibt.
  ipcMain.on("resize-for-builder", (event) => {
    if (!isFromMainWindow(event) || !builderEnabled()) return;
  });
  ipcMain.on("resize-for-chat", (event) => {
    if (!isFromMainWindow(event)) return;
  });

  // Cleanup 2026-09-12 (STATUS.md Phase 8 "Offen"): lässt app.js den
  // builder-link-Button ausblenden statt ihn bei deaktiviertem Feature
  // sichtbar, aber wirkungslos zu lassen (die eigentliche Durchsetzung war
  // hier schon immer serverseitig, siehe builderEnabled() oben).
  ipcMain.handle("get-builder-enabled", (event) => isFromMainWindow(event) && builderEnabled());
  ipcMain.handle("get-ui-flags", (event) => (isFromMainWindow(event)
    ? { navigation_v2: (loadSettings().ui || {}).navigation_v2 !== false } : null));   // Standard an (2026-11-25)
  ipcMain.handle("get-capture-state", (event) => (isFromMainWindow(event) ? captureState : null)); // Produktreife 5f
  // B7, auch für das Setup-Fenster
  ipcMain.handle("get-ws-token", (event) => (isFromMainWindow(event) || setupWindow.isFromWizard(event)
    ? settingsIO.readWsToken() : null));
  ipcMain.handle("get-runtime-ports", (event) => (isFromMainWindow(event) || setupWindow.isFromWizard(event)
    ? settingsIO.readRuntimePorts() : null));
}

// Marketplace Schritt 3c (ADR 0006 Punkt 4): Absender ist index.html im Hauptframe des HUD, kein iframe, keine fremde Seite
function isFromMainWindow(event) {
  return fromPage(event, mainWindow, "index.html");
}

// Beta 1.3: die Oberfläche kann das Backend neu starten ("Neustart"-Button bei
// "Trinity antwortet nicht") und den Wizard gezielt öffnen (Link bei "Kein API
// Key hinterlegt"). Nur das Hauptfenster darf das auslösen. Die eigentliche
// Prozess-Logik lebt in backend-control.js (dieses File importiert bewusst
// keine Prozess-Modul, siehe electron/test/builder-mode.test.js).
function registerHudIpc() {
  ipcMain.handle("restart-backend", async (event) => {
    if (!isFromMainWindow(event)) return { ok: false, error: "Nicht erlaubt." };
    return require("./backend-control").restartBackend();
  });
  ipcMain.on("open-setup", (event, mode) => {
    if (!isFromMainWindow(event)) return;
    setupWindow.open({ mode });
  });

  // Marketplace Schritt 3b (ADR 0006 Punkt 3, Stufe B): Restore und Update bestätigt der Nutzer in einem Dialog von
  // Electron Main, nicht im Renderer. Nur ein vom Backend gezeichnetes Angebot öffnet ihn (confirm-critical.js);
  // die Zusage geht als Signatur zurück, die nur mit config/confirm_key entsteht.
  ipcMain.handle("confirm-critical", async (event, offer) => {
    if (!isFromMainWindow(event)) return null;
    const key = settingsIO.readConfirmKey();
    if (!confirmCritical.verifyOffer(key, offer)) return null;
    const { response } = await dialog.showMessageBox(mainWindow, {
      type: "warning", title: "Trinity", buttons: ["Abbrechen", "Fortfahren"],
      defaultId: 0, cancelId: 0, noLink: true, message: offer.text,
    });
    return response === 1 ? { sig: confirmCritical.signConsent(key, offer.nonce) } : null;
  });

  // 2026-09-23 (Aufgabe 2): Models-Panel speichert Cloud-Provider-Keys/
  // routing_mode. provider-settings.js lässt NUR api_providers.<name>.
  // {api_key,enabled,default_model} und routing_mode durch; settings-io.js
  // schreibt atomar (mit .bak) und nie über eine beschädigte settings.json.
  ipcMain.handle("save-provider-settings", (event, input) => {
    if (!isFromMainWindow(event)) return { ok: false, error: "Nicht erlaubt." };
    if (!sizeOk(input, MAX_SETTINGS_PAYLOAD)) return { ok: false, error: "Eingaben zu groß." };
    const built = buildProviderPatch(input, settingsIO.loadSettings());
    if (!built.ok) return built;
    try {
      settingsIO.updateSettings(built.patch);
      return { ok: true };
    } catch (err) {
      return { ok: false, error: err instanceof settingsIO.SettingsError ? err.message : "settings.json konnte nicht geschrieben werden." };
    }
  });

  // 2026-11-07 (Kriterium 8): Telegram einrichten — Token nur per IPC, settings-io legt ihn geschützt ab
  ipcMain.handle("save-telegram-settings", (event, input) => {
    if (!isFromMainWindow(event)) return { ok: false, error: "Nicht erlaubt." };
    if (!sizeOk(input, MAX_SETTINGS_PAYLOAD)) return { ok: false, error: "Eingaben zu groß." };
    const built = buildTelegramPatch(input);
    if (!built.ok) return built;
    try {
      settingsIO.updateSettings(built.patch);
      return { ok: true };
    } catch (err) {
      return { ok: false, error: err instanceof settingsIO.SettingsError ? err.message : "settings.json konnte nicht geschrieben werden." };
    }
  });

  // Connections-Panel: URL/Master-Token kopieren (navigator.clipboard ist in
  // file://-Fenstern nicht zuverlässig). Nur Text, nur aus dem Hauptfenster.
  ipcMain.handle("copy-to-clipboard", (event, text) => {
    if (!isFromMainWindow(event) || typeof text !== "string" || text.length > 10000) return false;
    clipboard.writeText(text);
    return true;
  });
}

// 2026-11-12: ein zweiter Klick auf die Verknüpfung öffnete ein zweites HUD. Jetzt holt er das laufende Fenster nach
// vorn. Prüfläufe mit --remote-debugging-port (Sandkasten, cdp_check.py) dürfen neben dem echten Trinity laufen.
const singleInstance = app.commandLine.hasSwitch("remote-debugging-port") || app.requestSingleInstanceLock();
if (!singleInstance) app.exit(0);
app.on("second-instance", () => {
  const win = mainWindow || BrowserWindow.getAllWindows()[0];
  if (!win) return;
  win.show();
  win.focus();
});

app.whenReady().then(async () => {
  if (!singleInstance) return;
  createTray();
  registerHotkey();
  registerBuilderResizeHandlers();
  registerHudIpc();
  setupWindow.registerIpc();
  appearanceMain.register();

  // Beta 1.2: beim ersten Start (setup.completed fehlt UND noch nicht alles
  // selbst festgelegt) erscheint der Wizard VOR dem HUD; `--setup` erzwingt
  // ihn (Tests/Support). Wird er ohne "Fertig" geschlossen, startet Trinity
  // trotzdem — beim nächsten Start kommt er wieder.
  const forceSetup = process.argv.includes("--setup");
  // Eine kaputte settings.json (Tippfehler) ist kein "frischer Nutzer": kein automatischer Wizard — das Backend
  // meldet das Problem im Chat, und der Wizard würde beim Speichern ohnehin an der beschädigten Datei scheitern.
  const brokenSettings = settingsIO.settingsFileIsInvalid();
  if (brokenSettings) {
    console.warn("config/settings.json ist kein gültiges JSON — der Einrichtungsassistent wird nicht automatisch geöffnet.");
  }
  if (forceSetup || (!brokenSettings && wizardNeeded(loadSettings()))) {
    try {
      await setupWindow.open({ mode: forceSetup ? "all" : "first-run" });
    } catch (err) {
      // Regel 4/10: ein Fehler im Wizard darf Trinity nie am Starten hindern.
      console.error("Setup-Wizard konnte nicht geöffnet werden:", err);
    }
  }
  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  // Tray-App bleibt am Leben (Windows-Konvention fuer Tray-Apps), kein app.quit()
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
});
