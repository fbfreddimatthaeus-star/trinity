"use strict";

// Einziger Ort im Electron-Teil, der config/settings.json liest und (nur für
// den Setup-Wizard, siehe setup-window.js) schreibt. Reines Node, kein
// `require("electron")` — deshalb ohne laufende App testbar
// (electron/test/setup-wizard.test.js).
//
// Schreib-Regeln (Beta-Vorbereitung 1.2):
// - Frisch von der Platte lesen, tief mergen, atomar schreiben (Temp-Datei +
//   rename) — ein Absturz mitten im Schreiben darf settings.json nie halb
//   zurücklassen.
// - Ist settings.json vorhanden, aber KEIN gültiges JSON, wird sie NICHT
//   überschrieben (der Nutzer würde seine Einstellungen verlieren) — stattdessen
//   ein Fehler mit verständlicher Meldung.
// - Vor dem ersten Überschreiben eine Kopie settings.json.bak.
// TRINITY_SETTINGS_PATH überschreibt den Pfad (Tests/Diagnose), wie im Backend
// (backend/services/config.py).

const fs = require("fs");
const path = require("path");
const secretStore = require("./secret-store");

const PROJECT_ROOT = path.join(__dirname, "..");

function settingsPath() {
  return process.env.TRINITY_SETTINGS_PATH || path.join(PROJECT_ROOT, "config", "settings.json");
}

// B7 (2026-09-26): Token, den das Backend bei jedem Start neben settings.json schreibt
// (backend/main.py write_ws_token). Die Fenster hängen ihn an die WebSocket-Adresse —
// eine lokal geöffnete HTML-Datei (Origin ebenfalls "file://") kennt ihn nicht. Bei
// jedem Verbindungsversuch frisch gelesen: nach einem Backend-Neustart gilt ein neuer.
function readWsToken() {
  try {
    const token = fs.readFileSync(path.join(path.dirname(settingsPath()), "ws_token"), "utf-8").trim();
    return token || null;
  } catch (_err) {
    return null;
  }
}

// Marketplace Schritt 3b: Schlüssel für die Gegenzeichnung (backend/main.py write_confirm_key), nur Electron Main
// liest ihn (confirm-critical.js) — nie über IPC an ein Fenster. Ebenfalls je Backend-Start neu.
function readConfirmKey() {
  try {
    const key = fs.readFileSync(path.join(path.dirname(settingsPath()), "confirm_key"), "utf-8").trim();
    return key || null;
  } catch (_err) {
    return null;
  }
}

function readRuntimePorts() {
  try {
    const raw = fs.readFileSync(path.join(path.dirname(settingsPath()), "runtime_ports.json"), "utf-8");
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch (_err) {
    return null;
  }
}

function examplePath() {
  return path.join(PROJECT_ROOT, "config", "settings.example.json");
}

// utf-8-sig-Verhalten: ein führendes BOM (Notepad, PowerShell 5.1) entfernen.
function readJsonFile(file) {
  return JSON.parse(fs.readFileSync(file, "utf-8").replace(/^﻿/, ""));
}

// Wie bisher in main.js: settings.json, sonst das Example; nie eine Exception.
// Portable (2026-11-07, wie backend/services/config.py): der Vault-Pfad steht relativ zum Instanzordner in der Datei —
// der Laufwerksbuchstabe eines Sticks wechselt —, im Programm ist er absolut.
function portableVault(settings, toFile) {
  const vault = settings && settings.memory && settings.memory.vault_path;
  if (!secretStore.isPortable() || typeof vault !== "string" || !vault.trim()) return settings;
  if (!toFile) {
    if (!path.win32.isAbsolute(vault)) settings.memory.vault_path = path.join(PROJECT_ROOT, vault);
    return settings;
  }
  const rel = path.relative(PROJECT_ROOT, vault);
  if (path.win32.isAbsolute(vault) && rel && !rel.startsWith("..") && !path.isAbsolute(rel)) settings.memory.vault_path = rel;
  return settings;
}

function loadSettings() {
  const target = fs.existsSync(settingsPath()) ? settingsPath() : examplePath();
  try {
    return portableVault(readJsonFile(target), false);
  } catch (err) {
    console.error("settings.json/example konnte nicht gelesen werden:", err);
    return {};
  }
}

function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function deepMerge(base, patch) {
  const merged = { ...base };
  for (const [key, value] of Object.entries(patch)) {
    merged[key] = isPlainObject(value) && isPlainObject(merged[key]) ? deepMerge(merged[key], value) : value;
  }
  return merged;
}

class SettingsError extends Error {}

// true, wenn settings.json existiert, aber kein gültiges JSON-Objekt enthält (Tippfehler nach Handbearbeitung).
// loadSettings() fällt dann still auf das Example zurück — der Wizard würde für einen "frischen" Nutzer
// aufpoppen, obwohl das Problem eine kaputte Datei ist, die er reparieren muss.
function settingsFileIsInvalid() {
  const file = settingsPath();
  if (!fs.existsSync(file)) return false;
  try {
    return !isPlainObject(readJsonFile(file));
  } catch (err) {
    return true;
  }
}

// Basis für den Merge: die echte settings.json, sonst das Example (damit nie
// eine Datei mit NUR dem Patch entsteht). Beschädigte settings.json -> Fehler.
function loadForUpdate() {
  const file = settingsPath();
  if (fs.existsSync(file)) {
    try {
      return readJsonFile(file);
    } catch (err) {
      throw new SettingsError(
        "config/settings.json ist beschädigt (kein gültiges JSON) und wurde deshalb nicht verändert. " +
          "Bitte die Datei reparieren oder löschen — dann legt Trinity sie neu an."
      );
    }
  }
  try {
    return readJsonFile(examplePath());
  } catch (err) {
    throw new SettingsError("config/settings.example.json fehlt oder ist beschädigt.");
  }
}

function updateSettings(patch) {
  // 2026-11-07 (Zieldatei 4.4): Schlüssel gehen in die Windows-Anmeldeinformationsverwaltung, nie in die Datei
  let safePatch;
  try {
    safePatch = secretStore.protectSecrets(patch);
  } catch (err) {
    throw new SettingsError(err.message);
  }
  const merged = portableVault(deepMerge(loadForUpdate(), safePatch), true);
  const file = settingsPath();
  fs.mkdirSync(path.dirname(file), { recursive: true });
  if (fs.existsSync(file)) {
    try {
      fs.copyFileSync(file, `${file}.bak`);
    } catch (err) {
      console.warn("settings.json.bak konnte nicht angelegt werden:", err.message);
    }
  }
  const tmp = `${file}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(merged, null, 2) + "\n", "utf-8");
  fs.renameSync(tmp, file);
  return merged;
}

module.exports = {
  PROJECT_ROOT, settingsPath, examplePath, loadSettings, updateSettings, deepMerge, SettingsError, settingsFileIsInvalid,
  readWsToken,
  readConfirmKey,
  readRuntimePorts,
};
