"use strict";

// Tests für die verständlichen Verbindungszustände (Beta-Vorbereitung 1.3):
// Zeitlogik mit Fake-Uhr (kein echtes Warten) + statische Prüfung, dass die
// Oberfläche keine rohen Zustände/Codes mehr anzeigt.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const { MESSAGES, create } = require(path.join(ROOT, "renderer", "connection-state.js"));
const appSrc = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "index.html"), "utf-8");

function clock() {
  const state = { t: 1_000_000 };
  return { now: () => state.t, advance: (ms) => { state.t += ms; } };
}
const SEC = 1000;

describe("Meldungstexte aus dem Auftrag (wörtlich)", () => {
  it("startet noch / antwortet nicht", () => {
    assert.equal(MESSAGES.connecting, "Trinity Backend startet noch... bitte warte kurz.");
    assert.equal(MESSAGES.timeout, "Trinity antwortet nicht. Versuche neu zu starten.");
  });
  it("keine Meldung enthält technische Begriffe", () => {
    for (const text of Object.values(MESSAGES)) assert.ok(!/websocket|ECONN|error|exception|code \d+/i.test(text), text);
  });
});

describe("Zustandsautomat", () => {
  it("direkt nach dem App-Start: 'startet noch' (Backend braucht einen Moment)", () => {
    const c = clock();
    const state = create({ now: c.now });
    assert.equal(state.evaluate(), "connecting");
    c.advance(30 * SEC);
    assert.equal(state.evaluate(), "connecting");
  });

  it("nach 60s ohne je verbunden zu sein: 'antwortet nicht' + Neustart", () => {
    const c = clock();
    const state = create({ now: c.now });
    c.advance(59 * SEC);
    assert.equal(state.evaluate(), "connecting");
    c.advance(2 * SEC);
    assert.equal(state.evaluate(), "timeout");
  });

  it("verbunden und das Backend meldet sich: ok", () => {
    const c = clock();
    const state = create({ now: c.now });
    state.onOpen();
    c.advance(20 * SEC);
    state.onMessage();
    c.advance(80 * SEC);
    assert.equal(state.evaluate(), "ok");
  });

  it("verbunden, aber 90s Stille (Event-Loop hängt): 'antwortet nicht'", () => {
    const c = clock();
    const state = create({ now: c.now });
    state.onOpen();
    c.advance(89 * SEC);
    assert.equal(state.evaluate(), "ok");
    c.advance(2 * SEC);
    assert.equal(state.evaluate(), "timeout");
  });

  it("jede Nachricht setzt die Stille-Uhr zurück", () => {
    const c = clock();
    const state = create({ now: c.now });
    state.onOpen();
    for (let i = 0; i < 10; i += 1) {
      c.advance(80 * SEC);
      state.onMessage();
    }
    assert.equal(state.evaluate(), "ok");
  });

  it("kurzer Aussetzer (Supervisor startet Backend nach Absturz neu): wieder 'startet noch', dann ok — kein Neustart-Button", () => {
    const c = clock();
    const state = create({ now: c.now });
    state.onOpen();
    c.advance(500 * SEC);
    state.onClose(); // Backend abgestürzt
    c.advance(4 * SEC);
    assert.equal(state.evaluate(), "connecting");
    state.onOpen(); // Supervisor hat nach 3s neu gestartet
    assert.equal(state.evaluate(), "ok");
  });

  it("die 60s zählen ab der TRENNUNG, nicht ab dem App-Start", () => {
    const c = clock();
    const state = create({ now: c.now });
    state.onOpen();
    c.advance(3600 * SEC); // eine Stunde problemlos verbunden
    state.onClose();
    assert.equal(state.evaluate(), "connecting");
  });

  it("wiederholte Fehlversuche beim Verbinden setzen die 60s nicht zurück", () => {
    const c = clock();
    const state = create({ now: c.now });
    for (let i = 0; i < 40; i += 1) {
      c.advance(2 * SEC);
      state.onClose(); // jeder Reconnect-Versuch scheitert
    }
    assert.equal(state.evaluate(), "timeout"); // 80s
  });

  it("nach dem Neustart-Klick: 'wird neu gestartet', dann ok sobald das Backend da ist", () => {
    const c = clock();
    const state = create({ now: c.now });
    c.advance(120 * SEC);
    assert.equal(state.evaluate(), "timeout");
    state.startRestart();
    assert.equal(state.evaluate(), "restarting");
    c.advance(20 * SEC);
    assert.equal(state.evaluate(), "restarting");
    state.onOpen();
    assert.equal(state.evaluate(), "ok");
  });

  it("Neustart bei hängendem (verbundenem) Backend: Verbindung gilt sofort als getrennt", () => {
    const c = clock();
    const state = create({ now: c.now });
    state.onOpen();
    c.advance(100 * SEC);
    assert.equal(state.evaluate(), "timeout");
    state.startRestart();
    assert.equal(state.evaluate(), "restarting");
  });

  it("ließ sich der Neustart gar nicht anstoßen, gibt es sofort wieder den Button (erneut versuchbar)", () => {
    const c = clock();
    const state = create({ now: c.now });
    c.advance(120 * SEC);
    state.startRestart();
    assert.equal(state.evaluate(), "restarting");
    state.cancelRestart();
    assert.equal(state.evaluate(), "timeout");
  });

  it("kommt nach dem Neustart nichts zurück, erscheint nach 90s wieder 'antwortet nicht'", () => {
    const c = clock();
    const state = create({ now: c.now });
    c.advance(120 * SEC);
    state.startRestart();
    c.advance(91 * SEC);
    assert.equal(state.evaluate(), "timeout");
  });
});

describe("Oberfläche zeigt keine rohen Zustände mehr", () => {
  it("app.js enthält den alten Text 'GETRENNT — VERSUCHE ERNEUT' nicht mehr", () => {
    assert.ok(!/GETRENNT/.test(appSrc));
    assert.ok(!/VERSUCHE ERNEUT/.test(appSrc));
  });

  it("app.js nutzt den Zustandsautomaten und meldet dem Backend 'hud_ready'", () => {
    assert.match(appSrc, /TrinityConnection\.create\(\)/);
    assert.match(appSrc, /type:\s*["']hud_ready["']/);
    assert.match(appSrc, /connection\.onMessage\(\)/);
  });

  it("der Neustart-Button ruft die IPC-Brücke auf und meldet ein Scheitern verständlich", () => {
    assert.match(appSrc, /trinityAPI\.restartBackend\(\)/);
    assert.match(appSrc, /MESSAGES\.restartFailed/);
    assert.match(appSrc, /connection\.cancelRestart\(\)/, "bei gescheitertem Neustart muss der Button wieder erscheinen");
  });

  it("index.html lädt connection-state.js VOR app.js und hat Banner samt Spinner und Neustart-Button", () => {
    assert.ok(htmlSrc.indexOf("connection-state.js") > 0);
    assert.ok(htmlSrc.indexOf("connection-state.js") < htmlSrc.indexOf('src="app.js"'));
    assert.match(htmlSrc, /id="status-banner"/);
    assert.match(htmlSrc, /class="spinner"/);
    assert.match(htmlSrc, /id="banner-action"[^>]*>Neustart</);
  });

  it("Systemmeldungen werden nur über textContent gerendert und ersetzen gleiche Codes statt sich zu stapeln", () => {
    assert.match(appSrc, /function\s+appendSystemNotice/);
    assert.match(appSrc, /data\.type\s*===\s*["']system_notice["']/);
    assert.match(appSrc, /data\.type\s*===\s*["']system_notice_clear["']/);
    assert.match(appSrc, /text\.textContent\s*=\s*data\.text/);
    assert.match(appSrc, /removeNotice\(code\)/);
    assert.ok(!/\.innerHTML\s*=/.test(appSrc));
  });

  it("Fehlercode (27.7) und Lösungshinweis stehen als Klartext unter der Meldung, der interne Code nie", () => {
    assert.match(appSrc, /errorCode\.textContent\s*=\s*data\.error_code/);
    assert.match(appSrc, /fix\.append\(errorCode, ` \$\{data\.fix\}`\)/);
    assert.match(appSrc, /text\.appendChild\(fix\)/);
    assert.ok(!/textContent\s*=\s*(data\.)?code\b/.test(appSrc));
    assert.match(htmlSrc, /\.notice-fix\{display:block;/);
    assert.match(htmlSrc, /\.notice-code\{font-family:var\(--font-mono\)/);
  });

  it("Aktions-Buttons öffnen nur den Setup-Wizard bzw. lösen die Kalibrierung aus (feste Whitelist)", () => {
    assert.match(appSrc, /NOTICE_ACTIONS\[data\.action\]/);
    assert.match(appSrc, /open_setup:/);
    assert.match(appSrc, /openSetup\("api_key"\)/);
  });
});
