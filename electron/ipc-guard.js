"use strict";

// Marketplace Schritt 3c (ADR 0006 Punkt 4): IPC zählt nur aus der eigenen Seite im Hauptframe des eigenen Fensters.
// Ohne require("electron"), damit die Prüfung mit nachgebauten Events testbar bleibt.

const path = require("path");
const { fileURLToPath } = require("url");

const RENDERER_DIR = path.join(__dirname, "renderer");
// Einstellungen (Schlüssel, Namen, Pfade) brauchen nur wenige KB: alles darüber kommt nicht vom Nutzer.
const MAX_SETTINGS_PAYLOAD = 64 * 1024;

function samePath(a, b) {
  return path.normalize(a).toLowerCase() === path.normalize(b).toLowerCase();
}

// Abgelehnt aus dem eigenen Fenster (iframe, weggelenkte Seite) ist ein Angriffszeichen: ins Log, nur die URL.
function rejected(event) {
  const frame = event && event.senderFrame;
  console.warn(`[ipc] Absender abgelehnt: ${frame && frame.parent ? "iframe " : ""}${String(frame && frame.url).slice(0, 200)}`);
  return false;
}

// event.sender muss das Fenster sein, event.senderFrame sein Hauptframe (kein iframe) und dessen URL genau
// renderer/<page>. Ein eingebettetes Stage-iframe oder eine weggelenkte Seite bekommt damit nichts.
// Ein anderes Fenster (HUD ruft get-ws-token, Prüfung erst HUD, dann Wizard) ist kein Angriff und wird nicht geloggt.
function fromPage(event, win, page) {
  try {
    if (!event || !win || win.isDestroyed()) return false;
    if (event.sender !== win.webContents) return false;
    const frame = event.senderFrame;
    if (!frame || frame.parent) return rejected(event);
    const url = new URL(frame.url);
    if (url.protocol !== "file:") return rejected(event);
    return samePath(fileURLToPath(url), path.join(RENDERER_DIR, page)) || rejected(event);
  } catch {
    return rejected(event);
  }
}

// Schwächere Prüfung für Lesewerte ohne Geheimnis (Aussehen): irgendeine eigene Seite im Hauptframe.
function fromRenderer(event) {
  try {
    const frame = event && event.senderFrame;
    if (!frame || frame.parent) return rejected(event);
    const url = new URL(frame.url);
    return (url.protocol === "file:" && samePath(path.dirname(fileURLToPath(url)), RENDERER_DIR)) || rejected(event);
  } catch {
    return rejected(event);
  }
}

// Größe als JSON gemessen: was sich nicht serialisieren lässt, ist auch zu groß.
function sizeOk(value, max) {
  try {
    const text = JSON.stringify(value);
    return typeof text === "string" && text.length <= max;
  } catch {
    return false;
  }
}

module.exports = { fromPage, fromRenderer, sizeOk, RENDERER_DIR, MAX_SETTINGS_PAYLOAD };
