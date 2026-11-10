"use strict";

// Models-Panel (Nutzer-Auftrag 2026-09-23, Aufgabe 2): prüft, was der Renderer
// über IPC in config/settings.json schreiben will, und baut daraus einen
// kleinen Patch für settings-io.updateSettings(). Reines Node, ohne
// `require("electron")` — testbar in electron/test/provider-settings.test.js.
//
// Erlaubt sind NUR:
//   api_providers.<bekannter Provider>.{api_key, enabled, default_model}
//   routing_mode (local_first | cloud_first | hybrid); cloud_first nur mit cloud_consent: true, dann
//   setup.cloud_consent mit dem Zustimmungstext (Anhang D.2), bei den anderen Modi wird er gelöscht
// Alles andere wird abgelehnt — der Renderer bekommt keinen allgemeinen
// Schreibzugriff auf settings.json. Ein leeres api_key-Feld heißt "Key
// unverändert lassen"; entfernt wird ein Key nur mit remove_key: true.

// Linie S (2026-10-21): openrouter = Bündler für die Free-Spezialisten (nur Modelle mit ":free").
const PROVIDERS = ["openai", "groq", "mistral", "perplexity", "anthropic", "cohere", "together_ai", "gemini", "openrouter"];
const ROUTING_MODES = ["local_first", "cloud_first", "hybrid"];
const MAX_KEY_LENGTH = 400;
const MAX_MODEL_LENGTH = 200;
const { cloudConsentText } = require("./setup-logic");

function fail(error) {
  return { ok: false, error };
}

function buildProviderPatch(input, settings = {}) {
  if (!input || typeof input !== "object" || Array.isArray(input)) return fail("Ungültige Eingabe.");
  const allowed = new Set(["provider", "api_key", "remove_key", "enabled", "default_model", "routing_mode", "cloud_consent"]);
  for (const key of Object.keys(input)) {
    if (!allowed.has(key)) return fail(`Feld "${key}" darf hier nicht geändert werden.`);
  }
  const patch = {};

  if (input.routing_mode !== undefined) {
    if (!ROUTING_MODES.includes(input.routing_mode)) return fail("Unbekannter Routing-Modus.");
    patch.routing_mode = input.routing_mode;
    // Anhang D.2 wie im Setup: Cloud als erste Stufe nur nach ausdrücklicher Zustimmung, gespeichert mit dem Text
    const text = cloudConsentText(settings);
    if (input.routing_mode === "cloud_first" && input.cloud_consent !== true) {
      return { ok: false, needsConsent: true, consentText: text, error: "„Cloud zuerst“ braucht deine ausdrückliche Zustimmung." };
    }
    patch.setup = { cloud_consent: input.routing_mode === "cloud_first"
      ? { text, date: new Date().toISOString().slice(0, 10) } : null };
  }

  const touchesProvider = ["api_key", "remove_key", "enabled", "default_model"].some((k) => input[k] !== undefined);
  if (input.provider !== undefined || touchesProvider) {
    if (!PROVIDERS.includes(input.provider)) return fail("Unbekannter Provider.");
    const entry = {};
    if (input.remove_key === true) {
      entry.api_key = "";
    } else if (input.api_key !== undefined) {
      if (typeof input.api_key !== "string") return fail("API-Key muss Text sein.");
      const key = input.api_key.trim();
      if (key.length > MAX_KEY_LENGTH) return fail("API-Key ist zu lang.");
      // Keys enthalten nie Leerzeichen/Steuerzeichen — meist ein Kopierfehler.
      if (/[\s\u0000-\u001f\u007f]/.test(key)) return fail("API-Key enthält Leer- oder Steuerzeichen (Kopierfehler?).");
      if (key) entry.api_key = key;
    }
    if (input.enabled !== undefined) {
      if (typeof input.enabled !== "boolean") return fail("enabled muss true/false sein.");
      entry.enabled = input.enabled;
    }
    if (input.default_model !== undefined) {
      if (typeof input.default_model !== "string") return fail("Modellname muss Text sein.");
      const model = input.default_model.trim();
      if (model.length > MAX_MODEL_LENGTH) return fail("Modellname ist zu lang.");
      if (/[\u0000-\u001f\u007f]/.test(model)) return fail("Modellname enthält Steuerzeichen.");
      if (model) entry.default_model = model;
    }
    if (Object.keys(entry).length) patch.api_providers = { [input.provider]: entry };
  }

  if (!Object.keys(patch).length) return fail("Nichts zu speichern.");
  return { ok: true, patch };
}

module.exports = { PROVIDERS, ROUTING_MODES, buildProviderPatch };
