// Fenstergröße, Position, Monitor und Maximierung merken (2026-11-09, PDF „Trinity · HUD Redesign“ Seite 12).
// Fehlt der Monitor, auf dem das Fenster zuletzt war, landet es sichtbar zentriert auf dem Hauptbildschirm.
// Reine Funktionen (restore/visibleOn) sind ohne Electron testbar (test/window-state.test.js).
const fs = require("fs");
const path = require("path");

const MIN = { width: 960, height: 600 };

const isNum = (v) => typeof v === "number" && Number.isFinite(v);

// Sichtbar heißt: von der Topbar (44 px hoch) liegen mindestens 160 × 30 px auf der Arbeitsfläche eines Monitors —
// sonst ließe sich das rahmenlose Fenster nicht mehr greifen.
function visibleOn(bounds, displays) {
  return (displays || []).some(({ workArea: a }) => {
    if (!a) return false;
    const x1 = Math.max(bounds.x, a.x);
    const x2 = Math.min(bounds.x + bounds.width, a.x + a.width);
    const y1 = Math.max(bounds.y, a.y);
    const y2 = Math.min(bounds.y + 44, a.y + a.height);
    return x2 - x1 >= 160 && y2 - y1 >= 30;
  });
}

function restore(saved, displays, primary, fallback) {
  const s = saved && typeof saved === "object" ? saved : {};
  const width = Math.max(MIN.width, isNum(s.width) ? Math.round(s.width) : fallback.width);
  const height = Math.max(MIN.height, isNum(s.height) ? Math.round(s.height) : fallback.height);
  if (isNum(s.x) && isNum(s.y)) {
    const bounds = { x: Math.round(s.x), y: Math.round(s.y), width, height };
    if (visibleOn(bounds, displays)) return { ...bounds, maximized: Boolean(s.maximized) };
  }
  const a = (primary && primary.workArea) || { x: 0, y: 0, width: fallback.width, height: fallback.height };
  const w = Math.min(width, a.width);
  const h = Math.min(height, a.height);
  return { x: a.x + Math.round((a.width - w) / 2), y: a.y + Math.round((a.height - h) / 2), width: w, height: h,
    maximized: Boolean(s.maximized) };
}

function load(file) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf-8"));
  } catch (_err) {
    return {};
  }
}

function save(file, win) {
  try {
    if (!win || win.isDestroyed() || win.isMinimized()) return;
    const b = win.getNormalBounds();
    const tmp = `${file}.tmp`;
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(tmp, JSON.stringify({ x: b.x, y: b.y, width: b.width, height: b.height, maximized: win.isMaximized() }));
    fs.renameSync(tmp, file);
  } catch (_err) {
    // Regel 4: ein nicht gespeicherter Fensterzustand ist kein Fehler, beim nächsten Start gilt der Standard
  }
}

function track(win, file, debounceMs = 600) {
  let timer = null;
  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(() => save(file, win), debounceMs);
  };
  for (const ev of ["resize", "move", "maximize", "unmaximize"]) win.on(ev, later);
  win.on("close", () => { clearTimeout(timer); save(file, win); });
}

module.exports = { MIN, visibleOn, restore, load, save, track };
