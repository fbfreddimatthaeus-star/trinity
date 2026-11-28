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
// + appearance-main.js (Anhang D.6, 2026-11-09): get-appearance/appearance für alle Fenster
const mainSrc = fs.readFileSync(path.join(ROOT, "trinity-display.js"), "utf-8")
  + fs.readFileSync(path.join(ROOT, "appearance-main.js"), "utf-8");
const preloadSrc = fs.readFileSync(path.join(ROOT, "display-preload.js"), "utf-8");
const monitorUtilsSrc = fs.readFileSync(path.join(ROOT, "monitor-utils.js"), "utf-8");
const rendererSrc = fs.readFileSync(path.join(ROOT, "renderer", "display.js"), "utf-8");
const coreSrc = fs.readFileSync(path.join(ROOT, "renderer", "core.js"), "utf-8"); // 2026-11-09: Linien-Core statt Orb
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "display.html"), "utf-8");
const projectionSrc = fs.readFileSync(path.join(ROOT, "renderer", "projection-view.js"), "utf-8");
const builderViewSrc = fs.readFileSync(path.join(ROOT, "renderer", "builder-view.js"), "utf-8");

// get-ws-token: B7 (2026-09-26); display-set-interactive: Builder Projection System (2026-10-29)
const KNOWN_CHANNELS = ["display-stats", "get-ws-token", "display-set-interactive", "get-appearance", "appearance"];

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

  it("ist standardmäßig klick-durchlässig und schaltet nur über display-set-interactive um", () => {
    // Builder Projection System (2026-10-29): Bühne, Warteschlange und Struktur-Liste sind bedienbar (Zoom,
    // Drehen, Klicks) — das Fenster wird nur solide, solange die Maus darüber ist (Muster der Shell).
    assert.ok(has(mainSrc, /setIgnoreMouseEvents\(\s*true\s*,\s*\{\s*forward:\s*true/), "Standard: klick-durchlässig");
    const handler = mainSrc.match(/ipcMain\.on\(\s*["']display-set-interactive["']\s*,\s*\(event, interactive\)\s*=>\s*\{([\s\S]*?)\}\);/);
    assert.ok(handler, "display-set-interactive-Handler fehlt");
    // Marketplace Schritt 3c: nur display.html im Hauptframe des eigenen Fensters (ipc-guard.js), kein Stage-iframe
    assert.match(handler[1], /!isFromDisplay\(event\)/, "nur das eigene Fenster darf umschalten");
    assert.match(mainSrc, /const isFromDisplay = \(event\) => fromPage\(event, displayWindow, "display\.html"\);/);
    assert.match(handler[1], /typeof interactive\s*!==\s*["']boolean["']/, "nur true/false annehmen");
    assert.ok(!has(mainSrc, /shell-set-interactive/));
  });

  it("verhindert Navigation und neue Fenster aus interaktiven Inhalten", () => {
    assert.match(mainSrc, /on\(\s*["']will-navigate["']\s*,\s*\(event\)\s*=>\s*event\.preventDefault\(\)\s*\)/);
    assert.match(mainSrc, /setWindowOpenHandler\(\s*\(\)\s*=>\s*\(\{\s*action:\s*["']deny["']\s*\}\)\s*\)/);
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

  it("exponiert exakt getStats, getWsToken, setInteractive und das Aussehen — nichts Zusätzliches unbemerkt", () => {
    const body = exposeMatch[1];
    const keys = [...body.matchAll(/(^|\n)\s*(\w+)\s*:/g)].map((m) => m[2]);
    assert.deepStrictEqual(keys, ["getStats", "getWsToken", "getAppearance", "onAppearance", "setInteractive"]);
    // nur ein echtes Boolean geht an den Main-Prozess
    assert.match(preloadSrc, /setInteractive:\s*\(interactive\)\s*=>\s*ipcRenderer\.send\(\s*["']display-set-interactive["']\s*,\s*interactive === true\s*\)/);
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

  it("jeder vom Preload gesendete Channel hat einen ipcMain.on im Main-Prozess", () => {
    const sent = [...preloadSrc.matchAll(/ipcRenderer\.send\(\s*["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(sent.length > 0, "kein ipcRenderer.send im Preload gefunden");
    for (const ch of sent) {
      assert.ok(new RegExp(`ipcMain\\.on\\(\\s*["']${ch}["']`).test(mainSrc), `Main-Prozess hört nicht auf "${ch}"`);
    }
  });

  it("liest Kosten robust (kein Absturz bei fehlender/kaputter tokens.json)", () => {
    assert.ok(has(mainSrc, /existsSync\(/), "muss auf Existenz der tokens.json prüfen (Regel 10)");
    assert.ok(has(mainSrc, /catch/), "Kosten-Lesepfad muss Fehler abfangen statt abzustürzen");
  });
});

describe("TrinityOS Display — Renderer (display.js, core.js) vermeidet riskante DOM-/JS-Patterns", () => {
  it("nutzt nirgends innerHTML (nur textContent für Backend-Text)", () => {
    assert.ok(!has(rendererSrc, /\.innerHTML\s*=/), "display.js darf keine innerHTML-Zuweisung enthalten");
    assert.ok(has(rendererSrc, /\.textContent\s*=/), "erwartete mindestens eine textContent-Zuweisung");
  });

  it("ruft nie eval/Function/document.write auf (display.js + core.js)", () => {
    for (const src of [rendererSrc, coreSrc]) {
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
    assert.match(cspMatch[2], /img-src\s+'self'\s+data:/, "img-src muss data: für Bild-Projektion erlauben");
    // Marketplace Schritt 3c: beliebige Nutzer-URLs, aber nur https
    assert.match(cspMatch[2], /frame-src\s+https:;/, "frame-src erlaubt nur https für den stage-Modus");
    const imgSrc = cspMatch[2].match(/img-src([^;]*)/)[1].trim().split(/\s+/);
    // nie file: — ein Bild mit UNC-Pfad schickte die Windows-Anmeldung (NTLM) an fremde Server (2026-10-29)
    assert.ok(!imgSrc.includes("file:"), "img-src darf file: nicht erlauben");
    for (const source of imgSrc) {
      assert.ok(["'self'", "data:", "blob:", "https://tile.openstreetmap.org", "https://tiles.stadiamaps.com"]
        .includes(source), `unerwartete img-src-Quelle: ${source}`);
    }
  });

  it("script-src/style-src: nur lokal (Bibliotheken mitgeliefert) — kein CDN, nie unsafe-eval", () => {
    const cspMatch = htmlSrc.match(
      /<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i
    );
    const scriptSrc = cspMatch[2].match(/script-src([^;]*)/)[1].trim().split(/\s+/);
    assert.deepStrictEqual(scriptSrc, ["'self'"]);
    const styleSrc = cspMatch[2].match(/style-src([^;]*)/)[1].trim().split(/\s+/);
    assert.deepStrictEqual(styleSrc, ["'self'", "'unsafe-inline'"]);
    assert.ok(!/cdnjs|jsdelivr|unpkg/.test(cspMatch[2]), "kein CDN in der CSP (Eigenbau vor Fremddienst 5.6)");
    assert.ok(!/unsafe-eval/.test(cspMatch[2]), "unsafe-eval darf nie in der CSP stehen (Vega läuft mit Interpreter)");
    assert.match(cspMatch[2], /connect-src\s+ws:\/\/localhost:8765\s+blob:\s+data:;/, "WS weiter nur zu localhost");
  });
});

describe("TrinityOS Display — stage-Modus (Bildschirm 2 als Bühne) rendert sicher", () => {
  it("baut Inhalte nur über createElement/DOMPurify, nie über innerHTML (display.js + projection-view.js)", () => {
    for (const src of [rendererSrc, projectionSrc]) {
      assert.ok(!has(src, /\.innerHTML\s*=|\.outerHTML\s*=|insertAdjacentHTML|document\.write\s*\(/));
      assert.ok(!has(src, /\beval\s*\(|new\s+Function\s*\(/));
    }
    assert.ok(has(projectionSrc, /createElement\(\s*["']img["']/) || has(projectionSrc, /el\(\s*["']img["']/),
      "erwartet ein per createElement gebautes <img>");
    assert.ok(has(projectionSrc, /createElement\(\s*["']iframe["']\s*\)/), "erwartet ein per createElement gebautes <iframe>");
  });

  it("validiert die Bildquelle vor der Zuweisung (nur data:image/…, nie file:/UNC)", () => {
    assert.ok(projectionSrc.includes("const SAFE_IMAGE_RE = /^data:image\\/(png|jpeg|webp|gif|svg\\+xml);base64,"),
      "erwartet eine Validierung der Bild-Data-URL vor der Zuweisung");
    assert.match(projectionSrc, /if \(!SAFE_IMAGE_RE\.test\(String\(src \|\| ""\)\)\) \{/);
    // lokale Videos nur mit Laufwerksbuchstabe
    assert.ok(projectionSrc.includes("/^file:\\/\\/\\/[A-Za-z]:\\/[^?#]+\\.(mp4|webm)$/i"));
  });

  it("validiert URL-Inhalte vor der iframe-Zuweisung (nur https bzw. Sketchfab-Einbettung, immer mit Sandbox)", () => {
    assert.ok(projectionSrc.includes("if (!/^https:\\/\\//i.test(url))"), "erwartet eine https-Prüfung vor iframe.src");
    // Marketplace Schritt 3c: jedes iframe bekommt die Sandbox, bevor es eine Adresse bekommt
    assert.match(projectionSrc, /const FRAME_SANDBOX = "allow-scripts allow-same-origin allow-forms";/);
    const frames = [...projectionSrc.matchAll(/createElement\("iframe"\);([\s\S]*?)frame\.src = /g)];
    assert.equal(frames.length, 2);
    for (const [, before] of frames) {
      assert.match(before, /frame\.sandbox = FRAME_SANDBOX;/);
      assert.match(before, /frame\.referrerPolicy = "no-referrer";/);
    }
    assert.ok(!/allow-popups|allow-top-navigation|allow-downloads/.test(projectionSrc));
    assert.ok(projectionSrc.includes("const SKETCHFAB_RE = /^https:\\/\\/sketchfab\\.com\\/models\\/[0-9a-f]{32}\\/embed"));
    assert.match(projectionSrc, /if \(!SKETCHFAB_RE\.test\(data\.embed_url\)\)/);
  });

  it("Markdown und SVG gehen nur durch DOMPurify ins DOM, Links navigieren nie", () => {
    const sanitizeCalls = [...projectionSrc.matchAll(/DOMPurify\.sanitize\([\s\S]*?RETURN_DOM_FRAGMENT: true[^}]*\}/g)];
    assert.strictEqual(sanitizeCalls.length, 2, "Markdown und SVG müssen beide über DOMPurify (Fragment) laufen");
    for (const call of sanitizeCalls) {
      assert.match(call[0], /ALLOWED_URI_REGEXP: SAFE_URI_RE/, "relative Adressen (UNC über //server) müssen raus");
    }
    assert.ok(projectionSrc.includes("const SAFE_URI_RE = /^(?:https?:|#)/i;"));
    assert.match(projectionSrc, /closest\("a"\)\) event\.preventDefault\(\)/);
  });

  it("lädt Viewer-Bibliotheken nur mitgeliefert aus vendor/, jede mit stimmendem SRI-Hash", () => {
    const crypto = require("node:crypto");
    const entries = [...projectionSrc.matchAll(/\{\s*(src|css):\s*"([^"]+)",\s*integrity:\s*"([^"]+)"\s*\}/g)];
    assert.ok(entries.length >= 14, `erwartet alle Bibliotheken mit Hash, gefunden: ${entries.length}`);
    for (const [, , rel, hash] of entries) {
      assert.match(rel, /^vendor\/[\w.-]+-r?\d[\w.]*\/[\w.-]+\.(js|css)$/, `nicht mitgeliefert oder ohne Version: ${rel}`);
      // Bytes der Datei müssen dem Hash des Originals vom CDN entsprechen (sonst bricht der Browser ab) —
      // .gitattributes hält vendor/ binär, ein Klon mit core.autocrlf würde sonst CRLF einsetzen.
      const data = fs.readFileSync(path.join(ROOT, "renderer", rel));
      assert.strictEqual(`sha384-${crypto.createHash("sha384").update(data).digest("base64")}`, hash, `Hash passt nicht: ${rel}`);
    }
    assert.ok(!/https:\/\/(cdnjs|cdn\.jsdelivr|unpkg)/.test(projectionSrc), "keine CDN-Adresse mehr im Viewer");
    assert.match(projectionSrc, /node\.integrity = entry\.integrity;/);
    const attrs = fs.readFileSync(path.join(ROOT, "..", ".gitattributes"), "utf-8");
    assert.match(attrs, /^electron\/renderer\/vendor\/\*\* binary$/m);
    // Leaflet-Bilder (Marker, Ebenen) liegen neben der CSS, Lizenzen neben jeder Bibliothek
    for (const name of ["marker-icon.png", "marker-icon-2x.png", "marker-shadow.png", "layers.png", "layers-2x.png"]) {
      assert.ok(fs.existsSync(path.join(ROOT, "renderer", "vendor", "leaflet-1.9.4", "images", name)), name);
    }
    for (const dir of new Set(entries.map(([, , rel]) => rel.split("/")[1]))) {
      assert.ok(fs.existsSync(path.join(ROOT, "renderer", "vendor", dir, "LICENSE.txt")), `Lizenz fehlt: ${dir}`);
    }
  });

  it("Vega läuft mit dem Ausdrucks-Interpreter (kein eval, kein unsafe-eval nötig)", () => {
    assert.match(projectionSrc, /ast: true, expr: window\.vega\.expressionInterpreter/);
  });

  it("Kartenkacheln nur von bekannten Hosts, Attribution fest im Code", () => {
    assert.match(projectionSrc, /"https:\/\/tile\.openstreetmap\.org\/": "© OpenStreetMap-Mitwirkende"/);
    assert.match(projectionSrc, /attribution: TILE_HOSTS\[host\]/);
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

  it("kennt den Projektions-Vertrag (projection, _queue, _clear, _nodes) und meldet sich als Display an", () => {
    for (const type of ["projection", "projection_queue", "projection_clear", "projection_nodes"]) {
      assert.ok(has(rendererSrc, new RegExp(`type\\s*===\\s*["']${type}["']`)), `Handler für type:'${type}' fehlt`);
    }
    assert.match(rendererSrc, /send\(\{ type: "display_ready" \}\)/);
    assert.match(rendererSrc, /function renderProjection\(msg\)/);
    assert.match(rendererSrc, /function projectForNode\(nodeType, nodePath, nodeData\)/);
    assert.match(rendererSrc, /type: "project_node"/);
    for (const control of ["projection_next", "projection_show", "projection_remove"]) {
      assert.ok(projectionSrc.includes(`type: "${control}"`), `Warteschlange sendet ${control} nicht`);
    }
  });

  it("der Builder-Graph im HUD projiziert den angeklickten Knoten", () => {
    assert.match(builderViewSrc, /sendFn\?\.\(\{ type: "project_node", node_id: selectedId/);
  });

  it("die Viewer laden in der richtigen Reihenfolge (projection-view.js vor display.js)", () => {
    const srcs = [...htmlSrc.matchAll(/<script[^>]+src=["']([^"']+)["']/g)].map((m) => m[1]);
    // 2026-10-31: task-bar.js (Hintergrund-Aufgaben in der Ecke unten rechts) vor display.js
    assert.deepStrictEqual(srcs, ["appearance.js", "core.js", "task-bar.js", "projection-view.js", "display.js"]);
  });
});
