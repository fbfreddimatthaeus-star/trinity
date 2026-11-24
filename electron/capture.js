"use strict";

// Global Capture (Zieldatei 46.2, Produktreife Schritt 5f, PROTOTYP hinter capture.enabled, Standard aus):
// eigenes, konfigurierbares Tastenkürzel. Gängige Windows- und Programmkürzel werden nie belegt, ein Konflikt
// wird gemeldet statt still überschrieben. Reine Logik, main.js reicht globalShortcut.register herein.

const DEFAULT_SHORTCUT = "Ctrl+Shift+Alt+N";
// Zwei-Zusatztasten-Kürzel, die Windows oder verbreitete Programme schon nutzen (Einzel-Zusatztasten sind ohnehin gesperrt)
const RESERVED = [
  "Ctrl+Shift+Esc", "Ctrl+Shift+T", "Ctrl+Shift+N", "Ctrl+Shift+V", "Ctrl+Shift+Z", "Ctrl+Shift+S", "Ctrl+Shift+P",
  "Ctrl+Shift+I", "Ctrl+Shift+Delete", "Ctrl+Shift+Tab", "Super+Shift+S", "Super+Shift+Left", "Super+Shift+Right",
  "Super+Ctrl+D", "Super+Ctrl+Left", "Super+Ctrl+Right", "Super+Ctrl+F4", "Super+Alt+R", "Super+Alt+G",
];
const MODS = ["Ctrl", "Alt", "Shift", "Super"];
const ALIAS = { control: "Ctrl", ctrl: "Ctrl", cmdorctrl: "Ctrl", commandorcontrol: "Ctrl", alt: "Alt", option: "Alt",
  shift: "Shift", super: "Super", meta: "Super", win: "Super", cmd: "Super", command: "Super" };

// "shift+ctrl+n" -> "Ctrl+Shift+N" (feste Reihenfolge der Zusatztasten, damit Vergleiche stimmen)
function normalize(accel) {
  const mods = new Set();
  let key = "";
  for (const raw of String(accel || "").split("+").map((p) => p.trim()).filter(Boolean)) {
    const mod = ALIAS[raw.toLowerCase()];
    if (mod) mods.add(mod);
    else key = raw.length === 1 ? raw.toUpperCase() : raw[0].toUpperCase() + raw.slice(1);
  }
  return [...MODS.filter((m) => mods.has(m)), key].filter(Boolean).join("+");
}

function checkShortcut(accel, taken = []) {
  const shortcut = normalize(accel);
  const parts = shortcut.split("+");
  const key = parts.pop();
  if (!key || MODS.includes(key) || parts.length < 2) {
    return { ok: false, shortcut, reason: "braucht eine Taste mit mindestens zwei Zusatztasten" };
  }
  if (parts.length === 2 && parts.includes("Ctrl") && parts.includes("Alt")) {
    return { ok: false, shortcut, reason: "Strg+Alt ist auf deutschen Tastaturen AltGr (@, €, {)" };
  }
  if ([...RESERVED, ...taken].map(normalize).includes(shortcut)) {
    return { ok: false, shortcut, reason: "schon von Windows, einem gängigen Programm oder Trinity belegt" };
  }
  return { ok: true, shortcut };
}

// Liefert den Zustand fürs HUD: {enabled, shortcut, active, error}. Ohne capture.enabled wird nichts registriert.
function setup(cfg, taken, register, onPress) {
  const c = cfg || {};
  const check = checkShortcut(c.shortcut || DEFAULT_SHORTCUT, taken);
  const state = { enabled: c.enabled === true, shortcut: check.shortcut, active: false, error: null };
  if (!state.enabled) return state;
  if (!check.ok) return { ...state, error: `Tastenkürzel ${check.shortcut} nicht aktiv: ${check.reason}. Capture bleibt über den Knopf erreichbar.` };
  let ok = false;
  try {
    ok = register(check.shortcut, onPress) === true;
  } catch {
    ok = false;
  }
  if (!ok) return { ...state, error: `Tastenkürzel ${check.shortcut} ist von einer anderen App belegt. Capture bleibt über den Knopf erreichbar.` };
  return { ...state, active: true };
}

module.exports = { DEFAULT_SHORTCUT, RESERVED, normalize, checkShortcut, setup };
