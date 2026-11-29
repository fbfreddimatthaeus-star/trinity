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

const crypto = require("crypto");
const fs = require("fs");
const path = require("path");

const DEFAULT_VAULT_PATH = "C:\\trinity-vault";
// 2026-11-07 (Zieldatei 7.1 Kriterium 6): erst Hardware & Betriebsmodell, dann die Schlüssel der Cloud-Anbieter
const Appearance = require("./renderer/appearance");

// Reihenfolge nach Zieldatei Anhang D.4 (2026-11-09): Willkommen (Datenschutz, Lizenz, „mindestens 18“), Hardware und
// Betriebsmodell, Verhalten, Aussehen, Mikrofon und Stimme, Schlüssel. Der Gedächtnis-Ordner steht nicht in D.4 — im
// Erststart reicht der Standard (das Backend legt ihn an), „Einrichtung öffnen“ zeigt ihn weiter.
const ALL_STEPS = ["welcome", "hardware", "behavior", "appearance", "microphone", "tts", "api_key", "vault", "permissions", "wallet"];
// zurückgestellt (nicht in 1.0, Produktreife 5h): nur noch als einzelner Schritt aufrufbar, nie in „Einrichtung öffnen“
const DEFERRED_STEPS = ["wallet"];
// Junior-Modus (Zieldatei 8.4, 2026-11-12): Altersgruppe als Selbstauskunft. Die Eltern-PIN wird wie im Backend
// gespeichert (backend/services/junior.py: PBKDF2-SHA256, PIN_ITERATIONS) — nie im Klartext.
const JUNIOR_GROUPS = ["16-17", "u16"];
const JUNIOR_PIN_PATTERN = /^\d{4,12}$/;
const JUNIOR_PIN_ITERATIONS = 200000;
function hashJuniorPin(pin, saltHex = crypto.randomBytes(16).toString("hex")) {
  const hash = crypto.pbkdf2Sync(String(pin), Buffer.from(saltHex, "hex"), JUNIOR_PIN_ITERATIONS, 32, "sha256").toString("hex");
  return { pin_salt: saltHex, pin_hash: hash };
}
function juniorLocked(settings) {
  return Boolean(settings && settings.junior && settings.junior.pin_hash);
}

const TERMS_VERSION = "2026-11-09";   // Stand von Datenschutz-Entwurf und Lizenzhinweis, die das Setup zeigt
// Verhalten beim Einstieg (D.5): nur Auswahlfelder, dazu optional ein Name
const BEHAVIOR_OPTIONS = { address: ["du", "sie"], tone: ["locker", "sachlich"], length: ["kurz", "ausfuehrlich"] };
const NAME_PATTERN = /^[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' .-]{0,39}$/;
const TTS_ENGINES = ["piper", "pyttsx3", "xtts"];   // Piper ist Standard (Nutzer-Entscheidung 2026-11-09)
// Anhang D.7: Stimme — feste Stufen (Backend: tts_service.RATES/PITCHES/ENGLISH_VOICES), Windows-Stimme als Token-Name
const VOICE_RATES = ["langsam", "normal", "schnell"];
const VOICE_PITCHES = ["tief", "normal", "hoch"];
const ENGLISH_VOICES = ["af_heart", "am_michael"];
const PIPER_VOICES = ["de_DE-kerstin-low", "de_DE-thorsten-medium"];
const VOICE_TOKEN = /^[A-Za-z0-9_.-]{0,80}$/;
const KEY_PATTERN = /^sk-ant-[A-Za-z0-9_-]{10,}$/;
// Zieldatei 1.1: Standard ist Lokal; ein Wechsel nur durch aktive Wahl des Nutzers
const OPERATING_MODES = ["local", "mixed", "cloud"];
const ROUTING_FOR_MODE = { local: "local_first", mixed: "hybrid", cloud: "cloud_first" };
// Key-Felder im Setup (Vorbelegung der Ziel-Architektur, Anhang A.5); Claude bleibt das eigene Feld apiKey
const SETUP_KEY_PROVIDERS = ["groq", "gemini", "openrouter"];
const ALL_PROVIDERS = ["openai", "groq", "mistral", "perplexity", "anthropic", "cohere", "together_ai", "gemini", "openrouter"];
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

// Hat der Anbieter schon einen Schlüssel? "@keystore" (geschützter Speicher) zählt als gesetzt — nie der Wert selbst.
function providerHasKey(settings, provider) {
  const entry = settings && settings.api_providers && settings.api_providers[provider];
  return !isPlaceholderKey(entry && entry.api_key);
}

function hasAnyCloudKey(settings) {
  return hasRealApiKey(settings) || ALL_PROVIDERS.some((p) => providerHasKey(settings, p));
}

function looksLikeAnthropicKey(key) {
  return KEY_PATTERN.test(String(key === undefined || key === null ? "" : key).trim());
}


// Welche Schritte hat der Nutzer noch nicht selbst festgelegt? Einheitliche
// Regel: übersprungen wird nur, was der Nutzer ERKENNBAR selbst angepasst hat
// (echter Key, gewähltes Mikrofon, XTTS, eigener Vault-Ordner) — nie ein
// ausgelieferter Standardwert.
function validBehavior(value) {
  const v = value && typeof value === "object" ? value : null;
  return Boolean(v) && Object.entries(BEHAVIOR_OPTIONS).every(([key, options]) => options.includes(v[key]))
    && typeof v.humor === "boolean";
}

// Welche Schritte hat der Nutzer noch nicht selbst festgelegt? Einheitliche Regel: übersprungen wird nur, was der
// Nutzer ERKENNBAR selbst angepasst hat (bestätigt, echter Key, gewähltes Mikrofon, XTTS, Verhalten, Aussehen) — nie
// ein ausgelieferter Standardwert. Der Gedächtnis-Ordner gehört seit D.4 nicht mehr zum Erststart.
function stepsNeeded(settings, _opts = {}) {
  const setup = (settings && settings.setup) || {};
  const steps = [];
  if (setup.age_confirmed !== true && !JUNIOR_GROUPS.includes(setup.age_group)) steps.push("welcome");
  if (!OPERATING_MODES.includes(setup.operating_mode)) steps.push("hardware");
  if (!validBehavior(setup.behavior)) steps.push("behavior");
  if (!(settings && settings.appearance && typeof settings.appearance.preset === "string")) steps.push("appearance");
  const device = settings && settings.stt && settings.stt.input_device;
  if (!device || !String(device).trim()) steps.push("microphone");
  // "pyttsx3" ist der ausgelieferte Standard und von einer bewussten Wahl nicht zu unterscheiden — nur "xtts" gilt als
  // schon festgelegt.
  const engine = settings && settings.tts && settings.tts.engine;
  if (engine !== "xtts") steps.push("tts");
  if (!hasAnyCloudKey(settings)) steps.push("api_key");
  // Zieldatei 27.1 Punkt 9: Berechtigungen einmal zeigen, wie das Wallet nur bei einer frischen Installation — der
  // Schritt erklärt und schaltet nichts ein, später über „Einrichtung öffnen“
  if (steps.includes("hardware")) steps.push("permissions");
  // Zieldatei 4.6: das Wallet ist zurückgestellt (nicht in 1.0, Produktreife 5h) — der Schritt bleibt im Code, der
  // Assistent bietet ihn nicht mehr an (DEFERRED_STEPS)
  return steps;
}

function wizardNeeded(settings, opts) {
  if (settings && settings.setup && settings.setup.completed === true) return false;
  return stepsNeeded(settings, opts).length > 0;
}

// mode: "first-run" (nur fehlende Schritte), "all" (alle, z.B. "Einrichtung
// erneut öffnen"), oder ein einzelner Schritt (z.B. "api_key" vom Link im Chat).
function stepsForMode(settings, mode, opts) {
  if (mode === "all") return ALL_STEPS.filter((step) => !DEFERRED_STEPS.includes(step));
  if (ALL_STEPS.includes(mode)) return [mode];
  return stepsNeeded(settings, opts);
}

// Anhang D.2: Cloud als erste Stufe nur nach ausdrücklicher Zustimmung, die den Anbieter nennt. Die Namen kommen aus
// derselben Einstellung, nach der die Datenschleuse Gespräche hinauslässt (Voreinstellung nur Groq, Zieldatei 4.5).
const PROVIDER_NAMES = { groq: "Groq", gemini: "Gemini", openrouter: "OpenRouter", anthropic: "Claude", openai: "OpenAI",
  mistral: "Mistral", perplexity: "Perplexity", together_ai: "Together AI" };
function cloudConsentText(settings) {
  const gate = (settings && settings.data_gate) || {};
  const list = Array.isArray(gate.conversation_providers) ? gate.conversation_providers : ["groq"];
  const names = gate.allow_conversation === true ? "jeden eingeschalteten Cloud-Anbieter"
    : list.filter((p) => typeof p === "string").map((p) => PROVIDER_NAMES[p] || p).join(", ")
      || "keinen Anbieter (die Datenschleuse sperrt Gespräche)";
  const memory = gate.conversation_memory === true ? " Auch Gedächtnis-Inhalte gehen mit."
    : " Gedächtnis-Inhalte bleiben auf diesem PC, bekannte Namen werden durch Platzhalter ersetzt.";
  return `Ich bin einverstanden: Alles, was ich schreibe, geht an ${names}.${memory}`;
}

// Nur was der Renderer zum Vorbelegen braucht — NIE der eigentliche Key.
function currentValues(settings) {
  const memory = (settings && settings.memory) || {};
  const stt = (settings && settings.stt) || {};
  const tts = (settings && settings.tts) || {};
  const setup = (settings && settings.setup) || {};
  return {
    hasKey: hasRealApiKey(settings),
    providerKeys: Object.fromEntries(SETUP_KEY_PROVIDERS.map((p) => [p, providerHasKey(settings, p)])),
    // ohne gespeicherte Wahl: der tatsächliche Betrieb (routing_mode) — „Einrichtung öffnen“ darf eine laufende
    // Gemischt-Instanz nicht still auf Lokal zurückstellen; eine neue Installation (local_first) bleibt Lokal
    operatingMode: OPERATING_MODES.includes(setup.operating_mode) ? setup.operating_mode
      : ({ hybrid: "mixed", cloud_first: "cloud" }[settings && settings.routing_mode] || "local"),
    microphone: stt.input_device ? String(stt.input_device) : null,
    vaultPath: memory.vault_path ? String(memory.vault_path) : DEFAULT_VAULT_PATH,
    ttsEngine: TTS_ENGINES.includes(tts.engine) ? tts.engine : "piper",
    voice: {
      voiceDe: typeof tts.voice_de === "string" && VOICE_TOKEN.test(tts.voice_de) ? tts.voice_de : "",
      rate: VOICE_RATES.includes(tts.rate) ? tts.rate : "normal",
      pitch: VOICE_PITCHES.includes(tts.pitch) ? tts.pitch : "normal",
      voiceEn: ENGLISH_VOICES.includes(tts.kokoro && tts.kokoro.voice_en) ? tts.kokoro.voice_en : "af_heart",
      piperVoice: PIPER_VOICES.includes(tts.piper && tts.piper.voice) ? tts.piper.voice : PIPER_VOICES[0],
    },
    ageConfirmed: setup.age_confirmed === true,
    ageGroup: JUNIOR_GROUPS.includes(setup.age_group) ? setup.age_group : null,
    juniorLocked: juniorLocked(settings),
    cloudConsent: Boolean(setup.cloud_consent && setup.cloud_consent.text),
    cloudConsentText: cloudConsentText(settings),
    behavior: validBehavior(setup.behavior)
      ? { ...setup.behavior, name: typeof setup.behavior.name === "string" ? setup.behavior.name : "" }
      : { address: "du", tone: "locker", length: "kurz", humor: true, name: "" },
    appearance: Appearance.sanitize(settings && settings.appearance),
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
function buildPatch(answers, { markCompleted = true, settings = {} } = {}) {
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
  // Schlüssel der Cloud-Anbieter (2026-11-07): settings-io legt sie geschützt ab (secret-store.js), nie im Klartext
  const keys = input.keys && typeof input.keys === "object" ? input.keys : {};
  const newKeys = [];
  for (const provider of SETUP_KEY_PROVIDERS) {
    const raw = typeof keys[provider] === "string" ? keys[provider].trim() : "";
    if (!raw) continue;
    if (raw.length < 10 || raw.length > 400 || /[\s\u0000-\u001f\u007f]/.test(raw)) {
      errors.apiKey = `Der Schlüssel für ${provider} sieht nicht richtig aus (Leerzeichen oder zu kurz?).`;
      continue;
    }
    patch.api_providers = patch.api_providers || {};
    patch.api_providers[provider] = { api_key: raw };
    newKeys.push(provider);
  }
  // Betriebsmodell (Zieldatei 1.1): Lokal schaltet jeden Cloud-Anbieter und die Spezialisten aus; Gemischt und
  // Cloud schalten nur Anbieter mit Schlüssel ein — gesendet wird trotzdem nur, was die Datenschleuse erlaubt.
  if (input.operatingMode !== undefined) {
    if (!OPERATING_MODES.includes(input.operatingMode)) {
      errors.operatingMode = "Unbekanntes Betriebsmodell.";
    } else {
      const mode = input.operatingMode;
      patch.setup = { ...(patch.setup || {}), operating_mode: mode };
      // D.2: „Cloudbasiert“ nur mit der Zustimmung; gespeichert wird der genaue Text, dem der Nutzer zugestimmt hat
      if (mode === "cloud" && input.cloudConsent !== true) {
        errors.operatingMode = "Für „Cloudbasiert“ bitte zustimmen, dass alles, was du schreibst, an den Anbieter geht — oder Lokal/Gemischt wählen.";
      }
      patch.setup.cloud_consent = mode === "cloud" && input.cloudConsent === true
        ? { text: cloudConsentText(settings), date: new Date().toISOString().slice(0, 10) } : null;
      patch.routing_mode = ROUTING_FOR_MODE[mode];
      patch.specialists = { enabled: mode !== "local" };
      patch.api_providers = patch.api_providers || {};
      for (const provider of ALL_PROVIDERS) {
        const keyed = newKeys.includes(provider) || providerHasKey(settings, provider);
        if (mode === "local" || keyed) {
          patch.api_providers[provider] = { ...(patch.api_providers[provider] || {}), enabled: mode !== "local" };
        }
      }
    }
  } else {
    // nur Schlüssel nachgetragen: im gewählten Gemischt/Cloud-Betrieb ist der neue Anbieter gleich eingeschaltet
    const current = settings && settings.setup && settings.setup.operating_mode;
    if (current === "mixed" || current === "cloud") {
      for (const provider of newKeys) patch.api_providers[provider].enabled = true;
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
  // Willkommen (D.4 Schritt 1): Datenschutz und Lizenz gesehen, Selbstauskunft „mindestens 18“
  // Mit Eltern-PIN ändert die Einrichtung nichts mehr am Alter — das geht nur im Panel Junior-Modus mit der PIN.
  if (juniorLocked(settings)) {
    // nichts
  } else if (input.ageGroup !== undefined) {
    // Zieldatei 8.4: 16–17 = Junior-Modus an (Eltern-PIN freiwillig); unter 16 nur mit Einwilligung und Eltern-PIN
    const pin = typeof input.juniorPin === "string" ? input.juniorPin.trim() : "";
    if (!JUNIOR_GROUPS.includes(input.ageGroup)) errors.ageConfirmed = "Bitte wähle dein Alter.";
    else if (input.ageGroup === "u16" && input.parentConsent !== true) errors.ageConfirmed = "Unter 16 geht Trinity nur mit Einwilligung eines Elternteils.";
    else if ((input.ageGroup === "u16" || pin) && !JUNIOR_PIN_PATTERN.test(pin)) errors.ageConfirmed = "Die Eltern-PIN braucht 4 bis 12 Ziffern.";
    else {
      patch.setup = { ...(patch.setup || {}), age_confirmed: false, age_group: input.ageGroup, terms_version: TERMS_VERSION,
        ...(input.ageGroup === "u16" ? { parent_consent: true } : {}) };
      patch.junior = { enabled: true, ...(pin ? hashJuniorPin(pin) : {}) };
    }
  } else if (input.ageConfirmed !== undefined) {
    if (input.ageConfirmed === true) patch.setup = { ...(patch.setup || {}), age_confirmed: true, terms_version: TERMS_VERSION };
    else errors.ageConfirmed = "Bitte bestätige, dass du mindestens 18 Jahre alt bist.";
  }
  // Verhalten (D.5): nur die festen Auswahlwerte; der Name ist optional und streng geprüft (wird ein Gedächtnis-Fakt)
  if (input.behavior !== undefined) {
    const b = input.behavior && typeof input.behavior === "object" ? input.behavior : {};
    const name = typeof b.name === "string" ? b.name.trim() : "";
    const behavior = { address: b.address, tone: b.tone, length: b.length, humor: b.humor === true || b.humor === false ? b.humor : null };
    if (!validBehavior(behavior)) errors.behavior = "Bitte wähle Anrede, Ton, Länge und Humor.";
    else if (name && !NAME_PATTERN.test(name)) errors.behavior = "Der Name darf nur Buchstaben, Leerzeichen, Punkt, Apostroph und Bindestrich enthalten (höchstens 40 Zeichen).";
    else patch.setup = { ...(patch.setup || {}), behavior: { ...behavior, name } };
  }
  // Wallet (Zieldatei 4.6): gesehen = nicht wieder anbieten; einschalten nur ab 18 (Selbstauskunft, gleicher Lauf zählt)
  if (input.wallet !== undefined) {
    patch.setup = { ...(patch.setup || {}), wallet_seen: true };
    const adult = !juniorLocked(settings) && input.ageGroup === undefined
      && (input.ageConfirmed === true || (settings && settings.setup && settings.setup.age_confirmed === true));
    if (input.wallet && input.wallet.enabled === true && adult) patch.wallet = { enabled: true };
  }
  // Aussehen (D.6 Stufe 1): Voreinstellung, Akzentfarbe, Schriftgröße, Kontrast — unbekannte Werte werden Standard
  if (input.appearance !== undefined) {
    patch.appearance = Appearance.sanitize(input.appearance);
    delete patch.appearance.theme;   // appearance.theme schreibt nur der Module Manager (Marketplace 5a)
  }
  if (input.ttsEngine !== undefined) {
    if (TTS_ENGINES.includes(input.ttsEngine)) patch.tts = { engine: input.ttsEngine };
    else errors.ttsEngine = "Unbekannte Sprachausgabe.";
  }
  if (input.voice !== undefined) {
    const v = input.voice && typeof input.voice === "object" ? input.voice : {};
    if (typeof v.voiceDe === "string" && VOICE_TOKEN.test(v.voiceDe) && VOICE_RATES.includes(v.rate)
        && VOICE_PITCHES.includes(v.pitch) && ENGLISH_VOICES.includes(v.voiceEn) && PIPER_VOICES.includes(v.piperVoice)) {
      patch.tts = { ...(patch.tts || {}), voice_de: v.voiceDe, rate: v.rate, pitch: v.pitch, kokoro: { voice_en: v.voiceEn },
        piper: { voice: v.piperVoice } };
    } else {
      errors.voice = "Unbekannte Stimme, Tempo oder Tonhöhe.";
    }
  }

  const ok = Object.keys(errors).length === 0;
  if (ok && markCompleted) patch.setup = { ...(patch.setup || {}), completed: true };
  return { patch, errors, ok };
}

module.exports = {
  JUNIOR_GROUPS,
  hashJuniorPin,
  DEFAULT_VAULT_PATH,
  ALL_STEPS,
  DEFERRED_STEPS,
  TERMS_VERSION,
  BEHAVIOR_OPTIONS,
  validBehavior,
  TTS_ENGINES,
  OPERATING_MODES,
  SETUP_KEY_PROVIDERS,
  isPlaceholderKey,
  hasRealApiKey,
  providerHasKey,
  hasAnyCloudKey,
  cloudConsentText,
  looksLikeAnthropicKey,
  stepsNeeded,
  wizardNeeded,
  stepsForMode,
  currentValues,
  validateVaultPath,
  checkVaultWritable,
  buildPatch,
};
