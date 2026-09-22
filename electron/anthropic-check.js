"use strict";

// Prüft einen Anthropic API Key, BEVOR der Wizard ihn speichert (Beta 1.2,
// Testfall "Falscher API Key"): ein tippfehlerhafter Key würde sonst still
// gespeichert und fiele erst auf, wenn Claude einmal gebraucht wird — bei
// laufendem Ollama vielleicht nie.
//
// Ein GET auf /v1/models kostet keine Tokens und liefert 200 (gültig) bzw.
// 401/403 (ungültig). Der Key geht ausschließlich an api.anthropic.com — und
// nur, weil der Nutzer ihn gerade eingegeben hat (ausdrückliches Opt-in).
//
// Ergebnis nie ein Fehler, immer {status, message}:
//   valid   — Anthropic akzeptiert den Key
//   invalid — Anthropic lehnt den Key ab (401/403)
//   unknown — nicht prüfbar (offline, Timeout, 5xx, Rate-Limit): der Nutzer
//             entscheidet selbst, ob er trotzdem speichern will
// `request` ist injizierbar (Tests), Standard ist ein echter HTTPS-Aufruf.

const https = require("https");

const API_HOST = "api.anthropic.com";
const API_VERSION = "2023-06-01";

function httpsRequest(key, timeoutMs) {
  return new Promise((resolve, reject) => {
    const req = https.request(
      {
        hostname: API_HOST,
        path: "/v1/models?limit=1",
        method: "GET",
        headers: { "x-api-key": key, "anthropic-version": API_VERSION },
        timeout: timeoutMs,
      },
      (res) => {
        res.resume(); // Antworttext wird nicht gebraucht
        resolve({ statusCode: res.statusCode });
      }
    );
    req.on("timeout", () => req.destroy(new Error("timeout")));
    req.on("error", reject);
    req.end();
  });
}

async function checkAnthropicKey(key, { request = httpsRequest, timeoutMs = 8000 } = {}) {
  const trimmed = String(key === undefined || key === null ? "" : key).trim();
  if (!trimmed) return { status: "invalid", message: "Kein Key eingegeben." };
  try {
    const { statusCode } = await request(trimmed, timeoutMs);
    if (statusCode === 200) return { status: "valid", message: "Key gültig." };
    if (statusCode === 401 || statusCode === 403) {
      return { status: "invalid", message: "Der Key wird von Anthropic nicht akzeptiert. Bitte prüfe ihn." };
    }
    return { status: "unknown", message: "Anthropic hat gerade nicht eindeutig geantwortet — der Key konnte nicht geprüft werden." };
  } catch (err) {
    return { status: "unknown", message: "Der Key konnte nicht geprüft werden (keine Internetverbindung?)." };
  }
}

module.exports = { checkAnthropicKey };
