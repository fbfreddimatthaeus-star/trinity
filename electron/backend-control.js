"use strict";

// Neustart des Python-Backends aus der Oberfläche (Beta 1.3: "Trinity
// antwortet nicht. Versuche neu zu starten." + Neustart-Button).
//
// Warum das hier nötig ist: start-trinity.bat startet das Backend in einem
// EIGENEN Konsolenfenster (Electron besitzt den Prozess nicht). Hängt es oder
// hat der Supervisor nach zu vielen Abstürzen aufgegeben (run_supervised.py),
// muss Electron selbst aufräumen und neu starten:
//   1. alle Prozesse dieses Projekts finden, die `backend.run_supervised` oder
//      `backend.main` ausführen (nur python*, nur unter DIESEM Projektordner —
//      nie ein fremdes Programm, nie ein anderes Trinity-Checkout),
//   2. ihre Prozessbäume beenden (/T: Supervisor + Backend + TTS-Worker),
//   3. start-trinity-backend.bat in einem neuen Fenster starten
//      (Standardstartweg über run_supervised.py, Beta 1.5).
//
// Abhängigkeiten sind injizierbar (run/spawnFn) -> ohne echte Prozesse testbar
// (electron/test/backend-control.test.js). Hinweis: dieses Modul gehört NICHT
// in main.js — dort ist der Prozess-Import bewusst verboten (builder-mode.test.js).

const { execFile, spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

const PROJECT_ROOT = path.join(__dirname, "..");
const BACKEND_BAT = "start-trinity-backend.bat";

function run(file, args) {
  return new Promise((resolve, reject) => {
    execFile(file, args, { windowsHide: true, timeout: 15000 }, (error, stdout, stderr) => {
      if (error) {
        error.stdout = stdout;
        error.stderr = stderr;
        reject(error);
      } else {
        resolve({ stdout, stderr });
      }
    });
  });
}

function psQuote(text) {
  return `'${String(text).replace(/'/g, "''")}'`;
}

function findScript(root) {
  return [
    `$root = ${psQuote(root)}`,
    // Pfadgrenze: "C:\Trinity" darf nicht auch "C:\Trinity Test\..." treffen (ein anderes Checkout,
    // z.B. der im Testplan empfohlene Ordner) — deshalb mit abschließendem Backslash vergleichen.
    "$root = $root.TrimEnd('\\') + '\\'",
    "Get-CimInstance Win32_Process |",
    "  Where-Object {",
    "    $_.Name -like 'python*' -and $_.CommandLine -and",
    "    $_.CommandLine -match 'backend\\.(run_supervised|main)' -and",
    "    (($_.ExecutablePath -and $_.ExecutablePath.IndexOf($root, [StringComparison]::OrdinalIgnoreCase) -ge 0) -or",
    "     $_.CommandLine.IndexOf($root, [StringComparison]::OrdinalIgnoreCase) -ge 0)",
    "  } |",
    "  ForEach-Object { $_.ProcessId }",
  ].join("\n");
}

async function listBackendProcessIds(root = PROJECT_ROOT, runFn = run) {
  const { stdout } = await runFn("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", findScript(root)]);
  return String(stdout)
    .split(/\r?\n/)
    .map((line) => parseInt(line.trim(), 10))
    .filter((pid) => Number.isInteger(pid) && pid > 0);
}

// cmd.exe /s /c "<...>" entfernt das äußere Anführungszeichenpaar — nur so
// überlebt ein Pfad mit Leerzeichen das doppelte Quoting von `start`.
function startCommandArgs(bat) {
  return ["/d", "/s", "/c", `"start "Trinity Backend" cmd /k "${bat}""`];
}

async function restartBackend({ root = PROJECT_ROOT, runFn = run, spawnFn = spawn, waitMs = 500 } = {}) {
  let pids = [];
  try {
    pids = await listBackendProcessIds(root, runFn);
  } catch (err) {
    console.warn("Backend-Prozesse konnten nicht ermittelt werden:", err.message);
  }

  const killed = [];
  for (const pid of pids) {
    try {
      await runFn("taskkill.exe", ["/PID", String(pid), "/T", "/F"]);
      killed.push(pid);
    } catch (err) {
      // Prozess war durch den Baum-Kill eines Vorgängers ohnehin schon weg.
    }
  }
  if (killed.length > 0 && waitMs > 0) {
    await new Promise((resolve) => setTimeout(resolve, waitMs)); // Ports freigeben lassen
  }

  const bat = path.join(root, BACKEND_BAT);
  if (!fs.existsSync(bat)) {
    return { ok: false, killed, error: `${BACKEND_BAT} wurde nicht gefunden.` };
  }
  try {
    const child = spawnFn("cmd.exe", startCommandArgs(bat), {
      cwd: root,
      detached: true,
      stdio: "ignore",
      windowsVerbatimArguments: true,
    });
    if (child && typeof child.unref === "function") child.unref();
    return { ok: true, killed };
  } catch (err) {
    return { ok: false, killed, error: err.message };
  }
}

module.exports = { PROJECT_ROOT, BACKEND_BAT, findScript, listBackendProcessIds, startCommandArgs, restartBackend };
