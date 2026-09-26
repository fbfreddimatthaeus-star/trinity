"use strict";

// Tests für backend-control.js (Beta 1.3, Neustart-Button): mit injizierten
// run/spawn-Funktionen — es wird hier nie ein echter Prozess beendet oder
// gestartet. Der echte Prozess-Test (Attrappe finden + beenden) lief separat
// gegen die Maschine, siehe STATUS.md.

const { after, describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const control = require(path.join(ROOT, "backend-control.js"));

// Temp-Ordner nach den Tests wieder weg (2026-09-26: 371 liegengebliebene in %TEMP% gefunden).
const tempDirs = [];
function tempDir(prefix) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefix));
  tempDirs.push(dir);
  return dir;
}
after(() => tempDirs.forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })));

function projectWithBat() {
  const root = tempDir("trinity-root-");
  fs.writeFileSync(path.join(root, "start-trinity-backend.bat"), "@echo off\r\n");
  return root;
}

function recorder({ pids = [], failKill = [] } = {}) {
  const calls = [];
  const runFn = async (file, args) => {
    calls.push({ file, args });
    if (file === "powershell.exe") return { stdout: pids.map(String).join("\r\n") + (pids.length ? "\r\n" : "") };
    if (file === "taskkill.exe" && failKill.includes(Number(args[1]))) throw new Error("Prozess nicht gefunden");
    return { stdout: "" };
  };
  return { calls, runFn };
}

describe("Prozesssuche", () => {
  it("findScript sucht nur python-Prozesse mit backend.run_supervised/backend.main unter dem Projektordner", () => {
    const script = control.findScript("C:\\Users\\Test\\Trinity");
    assert.match(script, /\$root = 'C:\\Users\\Test\\Trinity'/);
    assert.match(script, /\$_\.Name -like 'python\*'/);
    assert.match(script, /backend\\\.\(run_supervised\|main\)/);
    assert.match(script, /IndexOf\(\$root/);
  });

  it("maskiert Hochkommas im Pfad (sonst bricht/injiziert das PowerShell-Skript)", () => {
    const script = control.findScript("C:\\Leute\\O'Brien\\Trinity");
    assert.match(script, /\$root = 'C:\\Leute\\O''Brien\\Trinity'/);
  });

  it("vergleicht mit Pfadgrenze: 'C:\\Trinity' trifft NICHT 'C:\\Trinity Test\\...' (anderes Checkout)", () => {
    const { execFileSync } = require("node:child_process");
    if (process.platform !== "win32") return;
    // die ersten zwei Zeilen von findScript setzen $root samt Pfadgrenze — danach prüfen wir die Bedingung selbst
    const setup = control.findScript("C:\\Trinity").split("\n").slice(0, 2).join("\n");
    assert.match(setup, /TrimEnd\('\\'\) \+ '\\'/);
    const probe = (candidate) =>
      execFileSync(
        "powershell.exe",
        ["-NoProfile", "-NonInteractive", "-Command",
          `${setup}\n'${candidate}'.IndexOf($root, [StringComparison]::OrdinalIgnoreCase) -ge 0`],
        { encoding: "utf-8" }
      ).trim();
    assert.equal(probe("C:\\Trinity\\venv\\Scripts\\python.exe"), "True");
    assert.equal(probe("c:\\trinity\\venv\\Scripts\\python.exe"), "True");        // Groß-/Kleinschreibung egal
    assert.equal(probe("C:\\Trinity Test\\venv\\Scripts\\python.exe"), "False");   // fremdes Checkout
    assert.equal(probe("C:\\Trinity2\\venv\\Scripts\\python.exe"), "False");
    assert.equal(probe("C:\\Users\\x\\Trinity\\venv\\python.exe"), "False");
  });

  it("parst die Prozess-IDs aus der Ausgabe und ignoriert Müll", async () => {
    const runFn = async () => ({ stdout: "1234\r\n\r\nabc\r\n  5678  \r\n-4\r\n0\r\n" });
    assert.deepEqual(await control.listBackendProcessIds("C:\\x", runFn), [1234, 5678]);
  });
});

describe("Neustart", () => {
  it("beendet jeden gefundenen Prozessbaum und startet start-trinity-backend.bat in einem neuen Fenster", async () => {
    const root = projectWithBat();
    const { calls, runFn } = recorder({ pids: [111, 222] });
    const spawned = [];
    const spawnFn = (file, args, options) => { spawned.push({ file, args, options }); return { unref() { spawned.unrefed = true; } }; };

    const result = await control.restartBackend({ root, runFn, spawnFn, waitMs: 0 });

    assert.deepEqual(result, { ok: true, killed: [111, 222] });
    const kills = calls.filter((c) => c.file === "taskkill.exe").map((c) => c.args);
    assert.deepEqual(kills, [["/PID", "111", "/T", "/F"], ["/PID", "222", "/T", "/F"]]);
    assert.equal(spawned.length, 1);
    assert.equal(spawned[0].file, "cmd.exe");
    assert.equal(spawned[0].options.detached, true);
    assert.equal(spawned[0].options.windowsVerbatimArguments, true);
    assert.equal(spawned[0].options.cwd, root);
    assert.equal(spawned.unrefed, true, "Electron darf nicht auf das Backend-Fenster warten");
  });

  it("Neustart-Kommando quotet einen Pfad mit Leerzeichen korrekt (cmd /s /c \"start ...\")", () => {
    const bat = "C:\\Users\\Max Muster\\Trinity\\start-trinity-backend.bat";
    const args = control.startCommandArgs(bat);
    assert.deepEqual(args.slice(0, 3), ["/d", "/s", "/c"]);
    assert.equal(args[3], `"start "Trinity Backend" cmd /k "${bat}""`);
  });

  it("startet trotzdem, wenn gerade kein Backend-Prozess läuft (Supervisor hat aufgegeben)", async () => {
    const root = projectWithBat();
    const { calls, runFn } = recorder({ pids: [] });
    let started = false;
    const result = await control.restartBackend({ root, runFn, spawnFn: () => { started = true; return { unref() {} }; }, waitMs: 0 });
    assert.deepEqual(result, { ok: true, killed: [] });
    assert.equal(started, true);
    assert.ok(!calls.some((c) => c.file === "taskkill.exe"));
  });

  it("ein schon beendeter Prozess (Baum-Kill des Vorgängers) stoppt den Neustart nicht", async () => {
    const root = projectWithBat();
    const { runFn } = recorder({ pids: [111, 222], failKill: [222] });
    const result = await control.restartBackend({ root, runFn, spawnFn: () => ({ unref() {} }), waitMs: 0 });
    assert.equal(result.ok, true);
    assert.deepEqual(result.killed, [111]);
  });

  it("scheitert die Prozesssuche (PowerShell fehlt/gesperrt), wird trotzdem neu gestartet", async () => {
    const root = projectWithBat();
    const runFn = async () => { throw new Error("powershell nicht verfügbar"); };
    const result = await control.restartBackend({ root, runFn, spawnFn: () => ({ unref() {} }), waitMs: 0 });
    assert.equal(result.ok, true);
  });

  it("fehlt start-trinity-backend.bat, kommt ein klarer Fehler statt eines Absturzes", async () => {
    const root = tempDir("trinity-leer-");
    const { runFn } = recorder();
    const result = await control.restartBackend({ root, runFn, spawnFn: () => { throw new Error("darf nicht aufgerufen werden"); }, waitMs: 0 });
    assert.equal(result.ok, false);
    assert.match(result.error, /start-trinity-backend\.bat/);
  });

  it("wirft spawn, kommt {ok:false} statt einer Exception", async () => {
    const root = projectWithBat();
    const { runFn } = recorder();
    const result = await control.restartBackend({ root, runFn, spawnFn: () => { throw new Error("EACCES"); }, waitMs: 0 });
    assert.equal(result.ok, false);
  });

  it("wartet nach dem Beenden kurz, damit die Ports frei sind — aber nur wenn etwas beendet wurde", async () => {
    const root = projectWithBat();
    const started = Date.now();
    await control.restartBackend({ root, runFn: recorder({ pids: [1] }).runFn, spawnFn: () => ({ unref() {} }), waitMs: 120 });
    assert.ok(Date.now() - started >= 100);
    const t2 = Date.now();
    await control.restartBackend({ root, runFn: recorder({ pids: [] }).runFn, spawnFn: () => ({ unref() {} }), waitMs: 500 });
    assert.ok(Date.now() - t2 < 300, "ohne beendete Prozesse gibt es nichts abzuwarten");
  });
});
