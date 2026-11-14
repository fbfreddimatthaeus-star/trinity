"use strict";

// Geschützter Schlüsselspeicher, Electron-Seite (2026-11-07, Zieldatei 4.4, Kriterium 3).
//
// Models-Panel und Setup-Assistent schreiben Schlüssel nicht mehr in settings.json: jeder Schlüssel im Patch geht
// über den Python-Helfer (backend/services/keystore.py, Windows-Anmeldeinformationsverwaltung) — das Geheimnis über
// stdin, nie als Argument (stünde in der Prozessliste) — und im Patch steht danach nur der Verweis "@keystore".
// Scheitert das, wird NICHTS gespeichert (lieber ein Fehler im Panel als ein Schlüssel im Klartext).
// Mit TRINITY_SETTINGS_PATH (Tests, Sandkasten) bleibt alles in der eigenen Datei — der echte Speicher wird nie
// angefasst, wie im Backend (config._is_real_settings_file).
// Reines Node, ohne require("electron") — testbar in electron/test/secret-store.test.js.

const path = require("path");
const fs = require("fs");
const { spawnSync } = require("child_process");

const REF = "@keystore";
const PROJECT_ROOT = path.join(__dirname, "..");
const FIXED_SECRET_PATHS = ["anthropic.api_key", "telegram.bot_token", "trinity_connect_master_token", "colibri.api_key"];

class SecretStoreError extends Error {}

function pythonExe(root = PROJECT_ROOT) {
  const venv = path.join(root, "venv", "Scripts", "python.exe");
  // Setup-Installation (tools/make_setup.py): mitgeliefertes Python im Programmordner, kein venv
  const bundled = path.join(root, "python", "python.exe");
  return fs.existsSync(venv) || !fs.existsSync(bundled) ? venv : bundled;
}

// Portable-Instanz (make_portable.bat): Schlüssel liegen verschlüsselt mit Passphrase in config\keys.enc. Die Oberfläche
// kennt die Passphrase nicht — eingetragen wird nur über portable-keys.bat.
function isPortable() {
  return process.env.TRINITY_PORTABLE === "1" || fs.existsSync(path.join(PROJECT_ROOT, "portable.flag"));
}

// Ein Geheimnis speichern (leer = Eintrag löschen). true nur, wenn der Helfer "ok" meldet.
function runHelper(secretPath, value) {
  const exe = pythonExe();
  if (!fs.existsSync(exe)) return false;
  const result = spawnSync(exe, ["-m", "backend.services.keystore", "set", secretPath], {
    cwd: PROJECT_ROOT, input: value, encoding: "utf-8", timeout: 20000, windowsHide: true,
  });
  return result.status === 0 && String(result.stdout || "").trim() === "ok";
}

function secretPathsInPatch(patch) {
  const found = [];
  for (const fixed of FIXED_SECRET_PATHS) {
    const [head, tail] = fixed.split(".");
    const value = tail === undefined ? patch[head] : patch[head] && patch[head][tail];
    if (typeof value === "string") found.push(fixed);
  }
  const providers = patch.api_providers && typeof patch.api_providers === "object" ? patch.api_providers : {};
  for (const [name, entry] of Object.entries(providers)) {
    if (entry && typeof entry.api_key === "string") found.push(`api_providers.${name}.api_key`);
  }
  return found;
}

function setAt(patch, dotted, value) {
  const parts = dotted.split(".");
  let node = patch;
  for (const part of parts.slice(0, -1)) node = node[part];
  node[parts[parts.length - 1]] = value;
}

function getAt(patch, dotted) {
  return dotted.split(".").reduce((node, part) => (node && typeof node === "object" ? node[part] : undefined), patch);
}

// Gibt eine Kopie des Patches zurück, in der jeder Schlüssel durch REF ersetzt ist (leerer Schlüssel bleibt leer und
// löscht den Eintrag). Wirft SecretStoreError, wenn ein Schlüssel nicht gespeichert werden konnte.
function protectSecrets(
  patch,
  { run = runHelper, sandbox = Boolean(process.env.TRINITY_SETTINGS_PATH), portable = isPortable() } = {}
) {
  const copy = JSON.parse(JSON.stringify(patch));
  if (sandbox) return copy;
  for (const secretPath of secretPathsInPatch(copy)) {
    const value = getAt(copy, secretPath);
    if (value === REF) continue;
    if (portable) {
      throw new SecretStoreError(
        "Portable-Instanz: Schlüssel bitte mit portable-keys.bat im Instanzordner eintragen (verschlüsselt mit deiner " +
          "Passphrase) — es wurde nichts geändert."
      );
    }
    if (!run(secretPath, value)) {
      throw new SecretStoreError(
        "Der Schlüssel konnte nicht geschützt gespeichert werden (Windows-Anmeldeinformationsverwaltung) — es wurde " +
          "nichts geändert. Ist die Python-Umgebung eingerichtet (install.bat)?"
      );
    }
    if (value) setAt(copy, secretPath, REF);
  }
  return copy;
}

module.exports = { REF, SecretStoreError, protectSecrets, secretPathsInPatch, pythonExe, isPortable };
