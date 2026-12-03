"use strict";

// Setup-Wizard-Fenster (Beta-Vorbereitung 1.2) — Main-Prozess-Seite. Die reine
// Logik (welche Schritte, Patch bauen, Pfad prüfen) steckt in setup-logic.js,
// das Lesen/Schreiben von settings.json in settings-io.js; hier nur das
// Fenster und der IPC-Vertrag zum Renderer (renderer/setup.js).
//
// Sicherheit: contextIsolation an, nodeIntegration aus, sandbox ausdrücklich an
// (Marketplace Schritt 3c). Jeder IPC-Handler akzeptiert NUR Aufrufe aus der
// Seite setup.html im Hauptframe des Wizard-Fensters (ipc-guard.js). Externe Links nur über eine feste Allowlist. Der
// Renderer bekommt nie den gespeicherten API Key zu sehen (currentValues()
// liefert nur `hasKey`). Was in settings.json landen darf, entscheidet die
// Whitelist in setup-logic.buildPatch().

const { BrowserWindow, ipcMain, dialog, shell } = require("electron");
const path = require("path");

const settingsIO = require("./settings-io");
const { fromPage, sizeOk, MAX_SETTINGS_PAYLOAD } = require("./ipc-guard");
const logic = require("./setup-logic");
const { checkAnthropicKey } = require("./anthropic-check");
const { checkProviderKey, PROVIDERS } = require("./provider-check");

const EXTERNAL_ALLOWLIST = [
  /^https:\/\/console\.anthropic\.com\//,
  /^https:\/\/docs\.anthropic\.com\//,
  /^https:\/\/ollama\.com\//,
  // Anhang D.4 Schritt 6: „Schlüssel holen“ je Anbieter
  /^https:\/\/console\.groq\.com\//,
  /^https:\/\/aistudio\.google\.com\//,
  /^https:\/\/openrouter\.ai\//,
];

let win = null;
let session = null; // { mode, steps, markCompleted, completed, resolve }
let ipcRegistered = false;

function isFromWizard(event) {
  return fromPage(event, win, "setup.html");
}

function normalizeMode(mode) {
  return mode === "all" || logic.ALL_STEPS.includes(mode) ? mode : "first-run";
}

function registerIpc() {
  if (ipcRegistered) return;
  ipcRegistered = true;

  ipcMain.handle("setup-get-state", (event) => {
    if (!isFromWizard(event) || !session) return null;
    const settings = settingsIO.loadSettings();
    return {
      mode: session.mode,
      steps: session.steps,
      values: logic.currentValues(settings),
      defaultVaultPath: logic.DEFAULT_VAULT_PATH,
    };
  });

  ipcMain.handle("setup-validate-key", async (event, key) => {
    if (!isFromWizard(event)) return { status: "unknown", message: "Nicht erlaubt." };
    if (!logic.looksLikeAnthropicKey(key)) {
      return { status: "invalid", message: "Das sieht nicht wie ein Anthropic API Key aus (sollte mit sk-ant- beginnen)." };
    }
    return checkAnthropicKey(key);
  });

  // Anhang D.4 Schritt 6: Test-Knopf je Schlüssel, vor dem Speichern
  ipcMain.handle("setup-test-key", async (event, provider, key) => {
    if (!isFromWizard(event)) return { status: "unknown", message: "Nicht erlaubt." };
    if (!Object.prototype.hasOwnProperty.call(PROVIDERS, provider)) return { status: "invalid", message: "Unbekannter Anbieter." };
    return checkProviderKey(provider, key);
  });

  // Anhang D.4 Schritt 1: der Datenschutzhinweis öffnet sich im Standardprogramm — genau diese eine Datei
  ipcMain.handle("setup-open-privacy", async (event) => {
    if (!isFromWizard(event)) return false;
    const file = path.join(settingsIO.PROJECT_ROOT, "DATENSCHUTZ.md");
    return (await shell.openPath(file)) === "";
  });

  ipcMain.handle("setup-check-vault", (event, input) => {
    if (!isFromWizard(event)) return { ok: false, error: "Nicht erlaubt." };
    const checked = logic.validateVaultPath(input);
    if (!checked.ok) return checked;
    const writable = logic.checkVaultWritable(checked.normalized);
    return writable.ok ? { ok: true, normalized: checked.normalized } : writable;
  });

  ipcMain.handle("setup-pick-vault-dir", async (event, currentPath) => {
    if (!isFromWizard(event)) return null;
    const result = await dialog.showOpenDialog(win, {
      title: "Ordner für Trinitys Gedächtnis wählen",
      defaultPath: typeof currentPath === "string" && currentPath ? currentPath : undefined,
      properties: ["openDirectory", "createDirectory"],
    });
    return result.canceled || result.filePaths.length === 0 ? null : result.filePaths[0];
  });

  ipcMain.handle("setup-open-external", (event, url) => {
    if (!isFromWizard(event)) return false;
    if (typeof url !== "string" || !EXTERNAL_ALLOWLIST.some((pattern) => pattern.test(url))) return false;
    shell.openExternal(url);
    return true;
  });

  ipcMain.handle("setup-save", (event, answers) => {
    if (!isFromWizard(event) || !session) return { ok: false, error: "Nicht erlaubt." };
    if (!sizeOk(answers, MAX_SETTINGS_PAYLOAD)) return { ok: false, error: "Eingaben zu groß." };
    const { patch, errors, ok } = logic.buildPatch(answers, {
      markCompleted: session.markCompleted, settings: settingsIO.loadSettings(),
    });
    if (!ok) return { ok: false, errors };
    if (patch.memory) {
      const writable = logic.checkVaultWritable(patch.memory.vault_path);
      if (!writable.ok) return { ok: false, errors: { vaultPath: writable.error } };
    }
    try {
      settingsIO.updateSettings(patch);
    } catch (err) {
      return { ok: false, error: err instanceof settingsIO.SettingsError ? err.message : "settings.json konnte nicht geschrieben werden." };
    }
    session.completed = true;
    return { ok: true };
  });

  ipcMain.on("setup-finish", (event) => {
    if (isFromWizard(event)) win.close();
  });
}

// Öffnet den Wizard und wartet, bis er geschlossen wird. Liefert
// { completed } — wurde er ohne "Fertig" geschlossen, startet Trinity trotzdem
// (mit den bisherigen Einstellungen); beim nächsten Start erscheint er erneut.
function open({ mode = "first-run" } = {}) {
  registerIpc();
  if (win && !win.isDestroyed()) {
    win.focus();
    return Promise.resolve({ completed: false });
  }

  const normalized = normalizeMode(mode);
  const settings = settingsIO.loadSettings();
  const steps = logic.stepsForMode(settings, normalized);
  if (steps.length === 0) return Promise.resolve({ completed: false });

  return new Promise((resolve) => {
    session = {
      mode: normalized,
      steps,
      // Ein einzelner Schritt (z.B. Key nachtragen) ist nicht "die Einrichtung".
      markCompleted: normalized === "first-run" || normalized === "all",
      completed: false,
    };

    win = new BrowserWindow({
      width: 620,
      height: 720,
      frame: false,
      resizable: false,
      show: false,
      center: true,
      title: "Trinity — Einrichtung",
      backgroundColor: "#10100F",
      webPreferences: {
        preload: path.join(__dirname, "setup-preload.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
      },
    });

    // Der Wizard lädt genau eine lokale Datei — keine Navigation, keine neuen Fenster.
    win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
    win.webContents.on("will-navigate", (event) => event.preventDefault());
    win.once("ready-to-show", () => win.show());
    win.on("closed", () => {
      const completed = Boolean(session && session.completed);
      win = null;
      session = null;
      resolve({ completed });
    });
    win.loadFile(path.join(__dirname, "renderer", "setup.html"));
  });
}

module.exports = { open, registerIpc, isFromWizard, EXTERNAL_ALLOWLIST };
