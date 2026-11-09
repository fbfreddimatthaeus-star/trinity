"use strict";

// Test-Knopf je Schlüssel im Setup (Zieldatei Anhang D.4 Schritt 6, 2026-11-09): prüft einen Groq-, Gemini- oder
// OpenRouter-Schlüssel, BEVOR er gespeichert wird — wie anthropic-check.js. Jeder Aufruf fragt nur die Modell- bzw.
// Schlüssel-Übersicht des Anbieters ab (keine Tokens, keine Inhalte) und nur, weil der Nutzer auf „Testen“ drückt.
// Der Schlüssel geht ausschließlich an den Host seines Anbieters.
//
// Ergebnis nie ein Fehler, immer {status, message}: valid | invalid | unknown (offline, Timeout, 5xx, Rate-Limit).
// `request` ist injizierbar (Tests), Standard ist ein echter HTTPS-Aufruf.

const https = require("https");

const PROVIDERS = {
  groq: { label: "Groq", host: "api.groq.com", path: () => "/openai/v1/models", auth: true,
    link: "https://console.groq.com/keys" },
  gemini: { label: "Google Gemini", host: "generativelanguage.googleapis.com",
    path: (key) => `/v1beta/models?pageSize=1&key=${encodeURIComponent(key)}`, auth: false,
    link: "https://aistudio.google.com/app/apikey" },
  openrouter: { label: "OpenRouter", host: "openrouter.ai", path: () => "/api/v1/key", auth: true,
    link: "https://openrouter.ai/settings/keys" },
};

function httpsRequest(provider, key, timeoutMs) {
  const p = PROVIDERS[provider];
  return new Promise((resolve, reject) => {
    const req = https.request(
      { hostname: p.host, path: p.path(key), method: "GET", timeout: timeoutMs,
        headers: p.auth ? { Authorization: `Bearer ${key}` } : {} },
      (res) => {
        res.resume();
        resolve({ statusCode: res.statusCode });
      }
    );
    req.on("timeout", () => req.destroy(new Error("timeout")));
    req.on("error", reject);
    req.end();
  });
}

async function checkProviderKey(provider, key, { request = httpsRequest, timeoutMs = 8000 } = {}) {
  const p = PROVIDERS[provider];
  if (!p) return { status: "invalid", message: "Unbekannter Anbieter." };
  const trimmed = String(key === undefined || key === null ? "" : key).trim();
  if (!trimmed) return { status: "invalid", message: "Kein Schlüssel eingegeben." };
  if (trimmed.length < 10 || /[\s\u0000-\u001f\u007f]/.test(trimmed)) {
    return { status: "invalid", message: "Der Schlüssel sieht nicht richtig aus (Leerzeichen oder zu kurz?)." };
  }
  try {
    const { statusCode } = await request(provider, trimmed, timeoutMs);
    if (statusCode === 200) return { status: "valid", message: `${p.label} akzeptiert den Schlüssel.` };
    // Gemini meldet einen falschen Schlüssel mit 400 (API_KEY_INVALID), die anderen mit 401/403
    if (statusCode === 401 || statusCode === 403 || (provider === "gemini" && statusCode === 400)) {
      return { status: "invalid", message: `${p.label} lehnt den Schlüssel ab. Bitte prüfe ihn.` };
    }
    return { status: "unknown", message: `${p.label} hat gerade nicht eindeutig geantwortet — der Schlüssel konnte nicht geprüft werden.` };
  } catch (_err) {
    return { status: "unknown", message: "Der Schlüssel konnte nicht geprüft werden (keine Internetverbindung?)." };
  }
}

module.exports = { PROVIDERS, checkProviderKey };
