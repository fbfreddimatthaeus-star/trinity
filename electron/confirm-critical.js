"use strict";

// Marketplace Schritt 3b (ADR 0006 Punkt 3, Stufe B): Electron Main zeigt Restore und Update selbst an.
// Das Backend schickt mit dem Angebot mac_b = HMAC(K, "req:" + nonce + ":" + sha256(text)). Nur wenn das stimmt,
// kommt der Text wirklich vom Backend und der Dialog erscheint. Nach „Fortfahren“ geht sig = HMAC(K, "ok:" + nonce)
// zurück — ohne K (config/confirm_key, nur Backend und Main lesen ihn) kann ein Renderer keine Zusage fälschen.
// Gegenstück: backend/services/confirm_gate.py mac(). Reines Node, ohne laufende App testbar.

const crypto = require("crypto");

const NONCE = /^[0-9a-f]{32}$/;
const MAC = /^[0-9a-f]{64}$/;
const KEY = /^[0-9a-f]{64}$/;
const MAX_TEXT = 4000;

function mac(keyHex, label, nonce, text) {
  let message = `${label}:${nonce}`;
  if (typeof text === "string") message += ":" + crypto.createHash("sha256").update(text, "utf8").digest("hex");
  return crypto.createHmac("sha256", Buffer.from(keyHex, "hex")).update(message, "utf8").digest("hex");
}

// true nur für ein vollständiges, vom Backend gezeichnetes Angebot; alles andere ist kein Dialog wert
function verifyOffer(keyHex, offer) {
  if (typeof keyHex !== "string" || !KEY.test(keyHex) || !offer || typeof offer !== "object") return false;
  const { nonce, text, mac_b: macB } = offer;
  if (typeof nonce !== "string" || !NONCE.test(nonce)) return false;
  if (typeof text !== "string" || !text || text.length > MAX_TEXT) return false;
  if (typeof macB !== "string" || !MAC.test(macB)) return false;
  return crypto.timingSafeEqual(Buffer.from(mac(keyHex, "req", nonce, text), "hex"), Buffer.from(macB, "hex"));
}

function signConsent(keyHex, nonce) {
  return mac(keyHex, "ok", nonce);
}

module.exports = { verifyOffer, signConsent, mac, MAX_TEXT };
