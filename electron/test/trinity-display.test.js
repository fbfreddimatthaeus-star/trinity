"use strict";

// Sicherheits-Regressionstests für die TrinityOS Display (trinity-display.js
// + display-preload.js + monitor-utils.js + renderer/display.{html,js} +
// renderer/orb.js). Eigene Datei, getrennt von trinity-shell.test.js (siehe
// dort) — die Display hat eine noch kleinere IPC-Fläche (nur ein einziger,
// rein lesender Channel) und eine zusätzliche Sicherheitsanforderung
// (manuelles Schließen per Strg+C, siehe trinity-display.js).
//
// Statische Analyse des Quellcodes, keine zusätzlichen Abhängigkeiten (Node
// 18+, node:test/node:assert). Ausführen: npm test (bzw. node --test) im
// Ordner electron/

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const mainSrc = fs.readFileSync(path.join(ROOT, "trinity-display.js"), "utf-8");
const preloadSrc = fs.readFileSync(path.join(ROOT, "display-preload.js"), "utf-8");
const monitorUtilsSrc = fs.readFileSync(path.join(ROOT, "monitor-utils.js"), "utf-8");
const rendererSrc = fs.readFileSync(path.join(ROOT, "renderer", "display.js"), "utf-8");
const orbSrc = fs.readFileSync(path.join(ROOT, "renderer", "orb.js"), "utf-8");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "display.html"), "utf-8");

const KNOWN_CHANNELS = ["display-stats", "get-ws-token"]; // get-ws-token: B7 (2026-09-26)

function has(source, pattern) {
  return pattern.test(source);
}

describe("TrinityOS Display — BrowserWindow webPreferences bleiben gehärtet", () => {
  it("aktiviert contextIsolation und deaktiviert nodeIntegration", () => {
    assert.ok(has(mainSrc, /contextIsolation\s*:\s*true/), "contextIsolation:true fehlt");
    assert.ok(has(mainSrc, /nodeIntegration\s*:\s*false/), "nodeIntegration:false fehlt");
    assert.ok(!has(mainSrc, /nodeIntegration\s*:\s*true/), "nodeIntegration darf nie true sein");
  });

  it("deaktiviert nirgends sandbox, webSecurity oder remote-Module", () => {
    assert.ok(!has(mainSrc, /sandbox\s*:\s*false/));
    assert.ok(!has(mainSrc, /webSecurity\s*:\s*false/));
    assert.ok(!has(mainSrc, /enableRemoteModule/));
    assert.ok(!has(mainSrc, /allowRunningInsecureContent/));
  });

  it("lädt die UI nur aus der lokalen display.html, nie per loadURL", () => {
    assert.ok(has(mainSrc, /loadFile\(/));
    assert.ok(!has(mainSrc, /loadURL\(/));
  });

  it("behält den display.enabled-Killswitch aus settings.json (CLAUDE.md Regel 9)", () => {
    assert.ok(
      has(mainSrc, /if\s*\(\s*!\(\s*settings\.display\s*&&\s*settings\.display\.enabled\s*\)\s*\)/),
      "display.enabled-Check fehlt — Feature muss einzeln deaktivierbar bleiben"
    );
    assert.ok(has(mainSrc, /app\.quit\(\)/));
  });

  it("bleibt dauerhaft klick-durchlässig (keine interaktiven Controls laut Vorgabe)", () => {
    assert.ok(has(mainSrc, /setIgnoreMouseEvents\(\s*true/), "muss dauerhaft klick-durchlässig sein");
    // Anders als die Shell: keine "interactive"-Umschaltung nötig, da keine
    // Buttons/Controls vorgesehen sind — auch im stage-Modus bleibt die
    // Display rein passiv (Projektion, keine Bedienfläche).
    assert.ok(!has(mainSrc, /shell-set-interactive/));
  });

  it("führt keine Shell-Kommandos/eval aus (main + preload + monitor-utils)", () => {
    for (const src of [mainSrc, preloadSrc, monitorUtilsSrc]) {
      assert.ok(!has(src, /require\(\s*["']child_process["']\s*\)/));
      assert.ok(!has(src, /\beval\s*\(/));
      assert.ok(!has(src, /new\s+Function\s*\(/));
    }
  });
});

describe("TrinityOS Display — manuelles Schließen (Sicherheitsanforderung)", () => {
  it("beendet sauber über Strg+C/SIGTERM statt sich auf Task-Manager zu verlassen", () => {
    assert.ok(has(mainSrc, /process\.on\(\s*["']SIGINT["']/), "SIGINT-Handler fehlt");
    assert.ok(has(mainSrc, /process\.on\(\s*["']SIGTERM["']/), "SIGTERM-Handler fehlt");
  });

  it("beendet den Prozess wirklich bei window-all-closed (kein Tray-Minimieren wie main.js)", () => {
    const match = mainSrc.match(/window-all-closed["']\s*,\s*\(\)\s*=>\s*\{([\s\S]*?)\}\s*\)\s*;/);
    assert.ok(match, "window-all-closed-Handler nicht gefunden");
    assert.ok(/app\.quit\(\)/.test(match[1]), "window-all-closed muss app.quit() aufrufen");
  });
});

describe("TrinityOS Display — Preload exponiert nur eine minimale, feste API", () => {
  const exposeMatch = preloadSrc.match(
    /exposeInMainWorld\(\s*["']trinityDisplayAPI["']\s*,\s*\{([\s\S]*)\}\s*\)/
  );

  it("nutzt contextBridge.exposeInMainWorld statt direktem window.x = ...", () => {
    assert.ok(exposeMatch, "contextBridge.exposeInMainWorld('trinityDisplayAPI', ...) nicht gefunden");
    assert.ok(!has(preloadSrc, /window\.\w+\s*=/));
  });

  it("exponiert exakt getStats und getWsToken — nichts Zusätzliches unbemerkt", () => {
    const body = exposeMatch[1];
    const keys = [...body.matchAll(/(^|\n)\s*(\w+)\s*:/g)].map((m) => m[2]);
    assert.deepStrictEqual(keys, ["getStats", "getWsToken"]);
  });

  it("reicht ipcRenderer nie roh durch, nur über feste, bekannte Channel-Namen", () => {
    assert.ok(!has(preloadSrc, /:\s*ipcRenderer\b/));
    const channels = [...preloadSrc.matchAll(/ipcRenderer\.(?:invoke|send|on)\(\s*["']([^"']+)["']/g)].map(
      (m) => m[1]
    );
    assert.ok(channels.length > 0, "keine IPC-Channels im Preload gefunden");
    for (const ch of channels) {
      assert.ok(KNOWN_CHANNELS.includes(ch), `unbekannter/undokumentierter IPC-Channel im Preload: ${ch}`);
    }
  });
});

describe("TrinityOS Display — IPC-Vertrag zwischen Main- und Preload-Prozess stimmt überein", () => {
  it("der vom Preload aufgerufene invoke-Channel hat einen ipcMain.handle im Main-Prozess", () => {
    const invoked = [...preloadSrc.matchAll(/ipcRenderer\.invoke\(\s*["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(invoked.length > 0, "kein ipcRenderer.invoke im Preload gefunden");
    for (const ch of invoked) {
      assert.ok(
        new RegExp(`ipcMain\\.handle\\(\\s*["']${ch}["']`).test(mainSrc),
        `Main-Prozess registriert keinen Handler für "${ch}"`
      );
    }
  });

  it("liest Kosten robust (kein Absturz bei fehlender/kaputter tokens.json)", () => {
    assert.ok(has(mainSrc, /existsSync\(/), "muss auf Existenz der tokens.json prüfen (Regel 10)");
    assert.ok(has(mainSrc, /catch/), "Kosten-Lesepfad muss Fehler abfangen statt abzustürzen");
  });
});

describe("TrinityOS Display — Renderer (display.js, orb.js) vermeidet riskante DOM-/JS-Patterns", () => {
  it("nutzt nirgends innerHTML (nur textContent für Backend-Text)", () => {
    assert.ok(!has(rendererSrc, /\.innerHTML\s*=/), "display.js darf keine innerHTML-Zuweisung enthalten");
    assert.ok(has(rendererSrc, /\.textContent\s*=/), "erwartete mindestens eine textContent-Zuweisung");
  });

  it("ruft nie eval/Function/document.write auf (display.js + orb.js)", () => {
    for (const src of [rendererSrc, orbSrc]) {
      assert.ok(!has(src, /\beval\s*\(/));
      assert.ok(!has(src, /new\s+Function\s*\(/));
      assert.ok(!has(src, /document\.write\s*\(/));
    }
  });

  it("verbindet den WebSocket nur zu localhost, nie zu einem Remote-Host", () => {
    const match = rendererSrc.match(/WS_URL\s*=\s*["']([^"']+)["']/);
    assert.ok(match, "WS_URL-Konstante nicht gefunden");
    assert.match(match[1], /^ws:\/\/(localhost|127\.0\.0\.1)(:\d+)?\/?$/);
  });
});

describe("TrinityOS Display — display.html lädt keine Remote-Ressourcen und trägt eine CSP", () => {
  it('lädt Skripte nur lokal (kein <script src="http...">)', () => {
    const srcs = [...htmlSrc.matchAll(/<script[^>]+src=["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(srcs.length > 0, "keine <script>-Tags gefunden");
    for (const s of srcs) {
      assert.ok(!/^https?:\/\//.test(s), `Remote-Skript in display.html: ${s}`);
    }
  });

  it("trägt eine Content-Security-Policy mit restriktivem default-src", () => {
    const cspMatch = htmlSrc.match(
      /<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i
    );
    assert.ok(cspMatch, "display.html hat keine Content-Security-Policy <meta>-Tag");
    assert.match(cspMatch[2], /default-src\s+'(none|self)'/);
  });

  it("erlaubt img-src/frame-src nur als eng benannte Ausnahme für den stage-Modus", () => {
    const cspMatch = htmlSrc.match(
      /<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i
    );
    assert.match(cspMatch[2], /img-src\s+'self'\s+data:\s+file:/, "img-src muss data:/file: für Bild-Projektion erlauben");
    assert.match(cspMatch[2], /frame-src\s+\*/, "frame-src muss beliebige URLs für den stage-Modus erlauben");
    // script-src/style-src dürfen dabei NICHT mit-gelockert worden sein.
    assert.match(cspMatch[2], /script-src\s+'self'(?!\s+http)/);
  });
});

describe("TrinityOS Display — stage-Modus (Bildschirm 2 als Bühne) rendert sicher", () => {
  it("baut Bild-/URL-/Note-Inhalte nur über createElement, nie über innerHTML", () => {
    assert.ok(!has(rendererSrc, /\.innerHTML\s*=/), "display.js darf innerHTML nirgends zuweisen");
    assert.ok(has(rendererSrc, /createElement\(\s*["']img["']\s*\)/), "erwartet ein per createElement gebautes <img>");
    assert.ok(has(rendererSrc, /createElement\(\s*["']iframe["']\s*\)/), "erwartet ein per createElement gebautes <iframe>");
  });

  it("validiert die Bildquelle vor der Zuweisung (nur data:image/… oder file://)", () => {
    assert.ok(
      rendererSrc.includes("data:image\\/(png|jpeg|webp);base64,") ||
      rendererSrc.includes("data:image/(png|jpeg|webp);base64,"),
      "erwartet eine Validierung der Bild-Data-URL vor der Zuweisung"
    );
  });

  it("validiert URL-Inhalte vor der iframe-Zuweisung (nur http/https)", () => {
    assert.ok(rendererSrc.includes("https?:\\/\\/"), "erwartet eine http(s)-Prüfung vor iframe.src");
  });

  it("stage-wrap überschreibt die [hidden]-Regel nicht (Phase-10 #lock-overlay-Bugmuster)", () => {
    // display.html setzt `display:flex` per ID-Selektor auf #stage-wrap —
    // ohne eine eigene #stage-wrap[hidden]-Regel würde das die eingebaute
    // [hidden]{display:none} des Browsers überstimmen (höhere Spezifität),
    // das Element bliebe trotz hidden-Attribut sichtbar. Real per
    // Screenshot gefunden, siehe Kommentar in display.html.
    assert.match(htmlSrc, /#stage-wrap\[hidden\]\s*\{\s*display:\s*none/);
  });

  it("kennt den open_builder/close_builder/graph_state/stage-Vertrag des Backends", () => {
    for (const type of ["open_builder", "close_builder", "graph_state", "stage"]) {
      assert.ok(has(rendererSrc, new RegExp(`type\\s*===\\s*["']${type}["']`)), `Handler für type:'${type}' fehlt`);
    }
  });
});
