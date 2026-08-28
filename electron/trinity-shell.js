// TRINITY — TrinityOS Shell (Phase C)
// Permanentes, transparentes Overlay-Fenster UEBER dem normalen Windows-
// Desktop. Läuft als eigener, unabhängiger Electron-Prozess parallel zur
// bestehenden Trinity-Hauptapp (main.js) — beide können gleichzeitig laufen,
// keiner hängt vom anderen ab, und die Hauptapp bleibt der Fallback.
//
// Bewusste Nutzervorgabe: Die Shell startet NIEMALS automatisch (kein
// Windows-Autostart, kein automatischer Start durch die Tray-App) — der
// Nutzer startet sie selbst (start-trinity-shell.bat im Projekt-Root oder
// "npm run shell" hier in electron/) und beendet sie mit einem kompletten
// Schließprotokoll über Strg+C in genau der Konsole, aus der sie gestartet
// wurde (siehe shutdownShell() unten). Ein globaler System-Hotkey auf
// Strg+C wäre hier bewusst NICHT die richtige Wahl: das würde den normalen
// Windows-"Kopieren"-Shortcut überall im System überschreiben und damit
// genau die normale Windows-Nutzung stören, die diese Phase ausdrücklich
// NICHT beeinträchtigen soll. Strg+C in der Startkonsole ist der Standard-
// Weg, einen laufenden Konsolenprozess sauber zu beenden (wie bei npm/node
// Dev-Servern) und trifft die Nutzerabsicht ohne diese Nebenwirkung.
//
// "Nur über dem normalen Windows": das Fenster ist komplett transparent,
// deckt dauerhaft nichts vom echten Desktop ab (nur die eigenen HUD-
// Elemente — Uhr, Waveform-Card, Quick-Access-Leiste — haben einen
// Hintergrund), und leitet jeden Klick, der nicht auf einem Trinity-Element
// liegt, an Windows durch (Klick-Durchleitung). Desktop und Taskleiste
// bleiben darunter jederzeit voll erreichbar und nutzbar.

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

function createShellWindow() {
  const { width, height } = screen.getPrimaryDisplay().bounds;

  shellWindow = new BrowserWindow({
    x: 0,
    y: 0,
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
  shellWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  shellWindow.loadFile(path.join(__dirname, 'renderer', 'shell.html'));

  // Standard: komplette Klick-Durchleitung an den Desktop darunter. Der
  // Renderer meldet per IPC (shell:set-interactive), wenn die Maus ueber
  // einem echten Trinity-Element steht — nur dann wird kurz umgeschaltet.
  shellWindow.setIgnoreMouseEvents(true, { forward: true });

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
