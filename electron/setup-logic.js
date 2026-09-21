"use strict";

// Reine Logik des Setup-Wizards (Beta-Vorbereitung 1.2) — kein Electron, kein
// DOM, deshalb ohne laufende App testbar (electron/test/setup-wizard.test.js).
//
// Grundsatz "Wizard nur einmal": `setup.completed` in settings.json ist die
// EINZIGE Wahrheit dafür, ob der Wizard je durchlaufen wurde. Ohne das Flag
// zeigt der Wizard nur die Schritte, deren Wert noch nicht vom Nutzer
// festgelegt wurde ("Felder die bereits in settings.json stehen werden
// übersprungen"). Der Anthropic-Key ist bewusst OPTIONAL (Nutzer-Entscheidung
// 2026-09-21, passt zu "vollständig lokal, Cloud nur per Opt-in").

const fs = require("fs");
const path = require("path");

const DEFAULT_VAULT_PATH = "C:\\trinity-vault";
const ALL_STEPS = ["api_key", "microphone", "vault", "tts"];
const TTS_ENGINES = ["pyttsx3", "xtts"];
const KEY_PATTERN = /^sk-ant-[A-Za-z0-9_-]{10,}$/;
const ILLEGAL_PATH_CHARS = /[<>"|?*\x00-\x1f]/;
const PROTECTED_DIRS = ["c:\\windows", "c:\\program files", "c:\\program files (x86)"];

// Wie backend/services/llm_service.py is_placeholder_key(): leer oder der
// Platzhalter aus settings.example.json heißt "kein echter Key".
function isPlaceholderKey(key) {
  const text = key === undefined || key === null ? "" : String(key).trim();
  return text === "" || text.startsWith("sk-ant-DEIN");
}

function hasRealApiKey(settings) {
  return !isPlaceholderKey(settings && settings.anthropic && settings.anthropic.api_key);
}

function looksLikeAnthropicKey(key) {
  return KEY_PATTERN.test(String(key === undefined || key === null ? "" : key).trim());
}

function normalizeWinPath(value) {
  return path.win32.normalize(String(value)).replace(/[\\/]+$/, "").toLowerCase();
}

// Welche Schritte hat der Nutzer noch nicht selbst festgelegt? Einheitliche
// Regel: übersprungen wird nur, was der Nutzer ERKENNBAR selbst angepasst hat
// (echter Key, gewähltes Mikrofon, XTTS, eigener Vault-Ordner) — nie ein
// ausgelieferter Standardwert.
function stepsNeeded(settings, { exists = fs.existsSync } = {}) {
  const steps = [];
  if (!hasRealApiKey(settings)) steps.push("api_key");
  const device = settings && settings.stt && settings.stt.input_device;
  if (!device || !String(device).trim()) steps.push("microphone");
  const vault = settings && settings.memory && settings.memory.vault_path;
  // Der Standardpfad zählt NIE als gewählt, auch wenn er existiert: das Backend
  // startet vor der Oberfläche und legt ihn beim allerersten Start selbst an
  // (memory.auto_create_vault) — "existiert" wäre sonst auf jedem frischen PC
  // wahr und der Vault-Schritt würde für alle Tester übersprungen (real beim
  // Frisch-Installations-Test gefunden).
  const chosenVault = Boolean(vault) && normalizeWinPath(vault) !== normalizeWinPath(DEFAULT_VAULT_PATH) && exists(vault);
  if (!chosenVault) steps.push("vault");
  // "pyttsx3" ist der ausgelieferte Standard und von einer bewussten Wahl
  // nicht zu unterscheiden — nur "xtts" gilt als schon festgelegt.
  const engine = settings && settings.tts && settings.tts.engine;
  if (engine !== "xtts") steps.push("tts");
  return steps;
}

function wizardNeeded(settings, opts) {
  if (settings && settings.setup && settings.setup.completed === true) return false;
  return stepsNeeded(settings, opts).length > 0;
}

// mode: "first-run" (nur fehlende Schritte), "all" (alle vier, z.B. "Einrichtung
// erneut öffnen"), oder ein einzelner Schritt (z.B. "api_key" vom Link im Chat).
function stepsForMode(settings, mode, opts) {
  if (mode === "all") return [...ALL_STEPS];
  if (ALL_STEPS.includes(mode)) return [mode];
  return stepsNeeded(settings, opts);
}

// Nur was der Renderer zum Vorbelegen braucht — NIE der eigentliche Key.
function currentValues(settings) {
  const memory = (settings && settings.memory) || {};
  const stt = (settings && settings.stt) || {};
  const tts = (settings && settings.tts) || {};
  return {
    hasKey: hasRealApiKey(settings),
    microphone: stt.input_device ? String(stt.input_device) : null,
    vaultPath: memory.vault_path ? String(memory.vault_path) : DEFAULT_VAULT_PATH,
    ttsEngine: TTS_ENGINES.includes(tts.engine) ? tts.engine : "pyttsx3",
  };
}

// Absoluter Windows-Pfad, kein Laufwerks-Root, keine Systemordner, keine
// ungültigen Zeichen. Erstellt/prüft nichts auf der Platte (siehe checkVaultWritable).
function validateVaultPath(input) {
  const raw = input === undefined || input === null ? "" : String(input).trim();
  if (!raw) return { ok: false, error: "Bitte einen Ordner angeben." };
  if (ILLEGAL_PATH_CHARS.test(raw.replace(/^[A-Za-z]:/, ""))) {
    return { ok: false, error: 'Der Pfad enthält ungültige Zeichen (< > " | ? *).' };
  }
  if (!(/^[A-Za-z]:[\\/]/.test(raw) || /^\\\\[^\\]+\\[^\\]+/.test(raw))) {
    return { ok: false, error: "Bitte einen vollständigen Pfad angeben, z.B. C:\\trinity-vault." };
  }
  // '..' im ROHEN Pfad prüfen — path.win32.normalize() löst es sonst auf
  // (C:\a\..\b wird zu C:\b) und der Nutzer bekäme einen anderen Ordner als
  // den, den er eingetippt hat.
  if (raw.split(/[\\/]+/).includes("..")) {
    return { ok: false, error: "Der Pfad darf kein '..' enthalten." };
  }
  const normalized = path.win32.normalize(raw).replace(/[\\/]+$/, "");
  if (/^[A-Za-z]:$/.test(normalized) || normalized === "") {
    return { ok: false, error: "Bitte einen Unterordner wählen, nicht das ganze Laufwerk." };
  }
  const lowered = normalized.toLowerCase();
  if (PROTECTED_DIRS.some((dir) => lowered === dir || lowered.startsWith(dir + "\\"))) {
    return { ok: false, error: "In Systemordnern kann Trinity nichts speichern. Bitte einen anderen Ordner wählen." };
  }
  return { ok: true, normalized };
}

// Legt den Ordner an (falls nötig) und prüft per Testdatei, ob Trinity dort
// schreiben darf — sonst scheitert das Backend später leise.
function checkVaultWritable(dir, fsApi = fs) {
  try {
    fsApi.mkdirSync(dir, { recursive: true });
    const probe = path.join(dir, `.trinity-write-test-${process.pid}`);
    fsApi.writeFileSync(probe, "ok");
    fsApi.unlinkSync(probe);
    return { ok: true };
  } catch (err) {
    return { ok: false, error: `Trinity kann in diesem Ordner nicht speichern (${err.code || err.message}). Bitte einen anderen wählen.` };
  }
}

// Antworten des Wizards -> Patch für settings.json. Whitelist: NUR diese
// Felder können den Wizard verlassen, alles andere im Aufruf wird ignoriert.
function buildPatch(answers, { markCompleted = true } = {}) {
  const input = answers || {};
  const patch = {};
  const errors = {};

  if (typeof input.apiKey === "string" && input.apiKey.trim() !== "") {
    if (looksLikeAnthropicKey(input.apiKey)) {
      patch.anthropic = { api_key: input.apiKey.trim() };
    } else {
      errors.apiKey = "Das sieht nicht wie ein Anthropic API Key aus (sollte mit sk-ant- beginnen).";
    }
  }
  if (Object.prototype.hasOwnProperty.call(input, "microphone")) {
    const mic = input.microphone;
    patch.stt = { input_device: typeof mic === "string" && mic.trim() ? mic.trim() : null };
  }
  if (input.vaultPath !== undefined) {
    const checked = validateVaultPath(input.vaultPath);
    if (checked.ok) patch.memory = { vault_path: checked.normalized };
    else errors.vaultPath = checked.error;
  }
  if (input.ttsEngine !== undefined) {
    if (TTS_ENGINES.includes(input.ttsEngine)) patch.tts = { engine: input.ttsEngine };
    else errors.ttsEngine = "Unbekannte Sprachausgabe.";
  }

  const ok = Object.keys(errors).length === 0;
  if (ok && markCompleted) patch.setup = { completed: true };
  return { patch, errors, ok };
}

module.exports = {
  DEFAULT_VAULT_PATH,
  ALL_STEPS,
  TTS_ENGINES,
  isPlaceholderKey,
  hasRealApiKey,
  looksLikeAnthropicKey,
  stepsNeeded,
  wizardNeeded,
  stepsForMode,
  currentValues,
  validateVaultPath,
  checkVaultWritable,
  buildPatch,
};
