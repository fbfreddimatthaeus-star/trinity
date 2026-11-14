"use strict";

// Telegram einrichten ohne settings.json (2026-11-07, Zieldatei 7.1 Kriterium 8). Prüft, was das Connections-Panel
// über IPC speichern will — nie über WebSocket. Der Bot-Token geht über settings-io in den geschützten Speicher
// (secret-store.js, Windows-Anmeldeinformationsverwaltung). Reines Node, testbar in electron/test/telegram-settings.test.js.

const TOKEN = /^\d{6,12}:[A-Za-z0-9_-]{30,64}$/;
const USER_ID = /^\d{4,15}$/;

function buildTelegramPatch(input) {
  if (!input || typeof input !== "object" || Array.isArray(input)) return { ok: false, error: "Ungültige Eingabe." };
  for (const key of Object.keys(input)) {
    if (!["bot_token", "allowed_user_id"].includes(key)) return { ok: false, error: `Feld "${key}" darf hier nicht geändert werden.` };
  }
  const telegram = {};
  if (typeof input.bot_token === "string" && input.bot_token.trim()) {
    const token = input.bot_token.trim();
    if (!TOKEN.test(token)) return { ok: false, error: "Das sieht nicht wie ein Bot-Token aus (Zahl, Doppelpunkt, Zeichenfolge — von @BotFather)." };
    telegram.bot_token = token;
  }
  if (typeof input.allowed_user_id === "string" && input.allowed_user_id.trim()) {
    const id = input.allowed_user_id.trim();
    if (!USER_ID.test(id)) return { ok: false, error: "Die Nutzer-ID besteht nur aus Ziffern (z.B. von @userinfobot)." };
    telegram.allowed_user_id = id;
  }
  if (!Object.keys(telegram).length) return { ok: false, error: "Nichts zu speichern." };
  return { ok: true, patch: { telegram } };
}

module.exports = { buildTelegramPatch };
