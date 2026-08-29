// TRINITY — TrinityOS Shell (Phase C, seit Nutzer-Redesign: dedizierter
// Bildschirm statt Overlay)
// Läuft als eigener, unabhängiger Electron-Prozess parallel zur bestehenden
// Trinity-Hauptapp (main.js) — beide können gleichzeitig laufen, keiner
// hängt vom anderen ab, und die Hauptapp bleibt der Fallback.
//
// Nutzer-Redesign: Statt eines Klick-durchlässigen Overlays über dem
// gesamten virtuellen Desktop nimmt die Shell jetzt EINEN kompletten,
// dedizierten Monitor ein (per Vorgabe: den "oberen" Bildschirm bei
// vertikal gestapelten Monitoren, siehe resolveTargetDisplay() unten) —
// dieser Monitor gehört dann komplett Trinity, keine gleichzeitige normale
// Windows-Nutzung dort mehr vorgesehen. Andere Monitore bleiben davon
// vollstaendig unberuehrt und laufen normal weiter ("laeuft nur ueber dem
// normalen Windows" bezieht sich jetzt auf: der Rest des Systems/der
// anderen Bildschirme bleibt unangetastet). Visuelles Design folgt einer
// eigenen Vorlage des Nutzers (wird in den Projektordner gelegt) — die
// aktuelle shell.html/.js/-styles.css ist ein funktionaler Platzhalter bis
// dahin.
//
// Unveraendert aus dem ursprünglichen Phase-C-Auftrag: Die Shell startet
// NIEMALS automatisch (kein Windows-Autostart, kein automatischer Start
// durch die Tray-App) — der Nutzer startet sie selbst
// (start-trinity-shell.bat im Projekt-Root oder "npm run shell" hier in
// electron/) und beendet sie mit einem kompletten Schließprotokoll über
// Strg+C in genau der Konsole, aus der sie gestartet wurde (siehe
// shutdownShell() unten). Ein globaler System-Hotkey auf Strg+C wäre
// bewusst NICHT die richtige Wahl: das würde den normalen Windows-
// "Kopieren"-Shortcut überall im System überschreiben. Strg+C in der
// Startkonsole ist der Standard-Weg, einen laufenden Konsolenprozess
// sauber zu beenden (wie bei npm/node Dev-Servern).

const { app, BrowserWindow, screen, ipcMain } = require('electron');
const path = require('path');
const fs = require('fs');

let shellWindow = null;
let shuttingDown = false;

function readShellSettings() {
  // Nur der nicht-geheime 'shell'-Block wird gelesen (kein API-Key-Zugriff
  // aus Electron, Architektur-Regel 5 bleibt gewahrt).
  try {
    const raw = fs.readFileSync(path.join(__dirname, '..', 'config', 'settings.json'), 'utf-8');
    return JSON.parse(raw).shell || {};
  } catch (e) {
    return {};
  }
}

// Nutzervorgabe: Trinity soll den "oberen Bildschirm" (bei vertikal
// gestapelten Monitoren derjenige mit dem kleinsten bounds.y) komplett
// einnehmen — eine dedizierte Trinity-Anzeige statt eines Overlays ueber dem
// normalen Desktop. Bei nur einem Monitor faellt das automatisch auf den
// primaeren Bildschirm zurueck (kein Absturz bei fehlendem zweiten Monitor).
function resolveTargetDisplay() {
  const cfg = readShellSettings();
  const setting = cfg.target_display; // "upper" (Default), "primary", oder ein Display-Index
  const displays = screen.getAllDisplays();

  if (typeof setting === 'number') {
    return displays[setting] || screen.getPrimaryDisplay();
  }
  if (setting === 'primary') {
    return screen.getPrimaryDisplay();
  }
  // Default 'upper': der Monitor mit dem kleinsten y (am weitesten oben in
  // der Windows-Bildschirmanordnung). Bei nur einem Monitor ist das ohnehin
  // der einzige/primaere.
  return displays.reduce((top, d) => (d.bounds.y < top.bounds.y ? d : top), displays[0]);
}

function createShellWindow() {
  const target = resolveTargetDisplay();
  const { x, y, width, height } = target.bounds;

  shellWindow = new BrowserWindow({
    x,
    y,
    width,
    height,
    frame: false,
    transparent: true,
    resizable: false,
    movable: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    fullscreenable: false,
    hasShadow: false,
    icon: path.join(__dirname, 'assets', 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'shell-preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
    },
  });

  // 'screen-saver'-Level haelt die Shell auch ueber anderen Always-on-Top-
  // Fenstern und (soweit vom OS erlaubt) ueber Vollbild-Apps sichtbar.
  shellWindow.setAlwaysOnTop(true, 'screen-saver');
  // Anders als in der urspruenglichen Overlay-Variante: dieser Bildschirm ist
  // jetzt komplett Trinity zugeteilt (keine gleichzeitige normale Windows-
  // Nutzung mehr auf diesem Monitor vorgesehen), daher standardmaessig KEINE
  // Klick-Durchleitung mehr noetig — der andere/untere Monitor bleibt davon
  // komplett unberuehrt und laeuft normal weiter.
  shellWindow.loadFile(path.join(__dirname, 'renderer', 'shell.html'));

  shellWindow.on('closed', () => {
    shellWindow = null;
  });
}

ipcMain.on('shell:set-interactive', (_event, interactive) => {
  if (!shellWindow || shellWindow.isDestroyed()) return;
  if (interactive) {
    shellWindow.setIgnoreMouseEvents(false);
  } else {
    shellWindow.setIgnoreMouseEvents(true, { forward: true });
  }
});

ipcMain.handle('shell:get-ws-port', () => 8765);
ipcMain.handle('shell:get-settings', () => readShellSettings());

// --- Schließprotokoll -------------------------------------------------------
// Wird durch Strg+C (SIGINT) oder ein SIGTERM in der Startkonsole ausgelöst.
// Beendet NUR diesen Prozess (die Overlay-Shell) vollständig und sauber —
// Python-Backend und die normale Trinity-Tray-App laufen komplett
// unabhängig weiter, dieser Prozess weiß nichts von ihnen und muss sie
// daher auch nicht anfassen.
function shutdownShell(reason) {
  if (shuttingDown) return;
  shuttingDown = true;
  console.log(`\n[Trinity Shell] Schließprotokoll gestartet (Grund: ${reason})...`);

  // Sicherheitsnetz: falls beim Aufräumen etwas hängt (z.B. ein Fenster
  // reagiert nicht mehr), nach kurzer Frist trotzdem hart beenden statt die
  // Konsole des Nutzers unbegrenzt zu blockieren.
  const forceExitTimer = setTimeout(() => {
    console.warn('[Trinity Shell] Aufräumen dauert zu lange, erzwinge Beenden.');
    process.exit(1);
  }, 3000);
  forceExitTimer.unref();

  try {
    if (shellWindow && !shellWindow.isDestroyed()) {
      // Klick-Durchleitung zurücksetzen, bevor das Fenster verschwindet —
      // sauberer Endzustand, auch wenn destroy() das Fenster ohnehin entfernt.
      shellWindow.setIgnoreMouseEvents(false);
      shellWindow.destroy();
    }
  } catch (e) {
    console.warn('[Trinity Shell] Fehler beim Schließen des Fensters:', e);
  }
  shellWindow = null;

  clearTimeout(forceExitTimer);
  console.log('[Trinity Shell] Sauber beendet. Windows-Desktop unverändert, Backend/Tray-App laufen unabhängig weiter.');
  app.exit(0);
}

app.whenReady().then(() => {
  createShellWindow();
});

app.on('window-all-closed', () => {
  // Anders als main.js (die im Tray weiterlebt) soll die Shell bei
  // Fenster-Ende wirklich enden — es gibt keinen Tray-Fallback fuer diesen
  // eigenstaendigen Prozess.
  if (!shuttingDown) shutdownShell('window-all-closed');
});

process.on('SIGINT', () => shutdownShell('SIGINT / Strg+C'));
process.on('SIGTERM', () => shutdownShell('SIGTERM'));
