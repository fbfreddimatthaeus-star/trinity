"use strict";

// Tests für das Dashboard-Redesign (2026-09-22, Nutzerauftrag: Trinity-
// Dashboard aus infos/dashboard-design/Core.dc.html + Build.dc.html im
// Electron-Renderer umsetzen). Statische Quellcode-Analyse, gleiches Muster
// wie builder-mode.test.js/onboarding.test.js — kein Browser nötig.

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.join(__dirname, "..");
const htmlSrc = fs.readFileSync(path.join(ROOT, "renderer", "index.html"), "utf-8");
const appSrc = fs.readFileSync(path.join(ROOT, "renderer", "app.js"), "utf-8");
const mainSrc = fs.readFileSync(path.join(ROOT, "main.js"), "utf-8");
const starSystemSrc = fs.readFileSync(path.join(ROOT, "renderer", "star-system.js"), "utf-8");

function has(source, pattern) {
  return pattern.test(source);
}

describe("main.js — Core ist die neue Standardfenstergröße (Nutzerentscheidung 2026-09-22)", () => {
  it("CHAT_SIZE und BUILDER_SIZE sind beide 1440x900", () => {
    assert.match(mainSrc, /CHAT_SIZE\s*=\s*\{\s*width:\s*1440,\s*height:\s*900\s*\}/);
    assert.match(mainSrc, /BUILDER_SIZE\s*=\s*\{\s*width:\s*1440,\s*height:\s*900\s*\}/);
  });

  it("resize-for-builder/-chat IPC-Handler bleiben erhalten (nur die Werte ändern sich)", () => {
    assert.match(mainSrc, /ipcMain\.on\(\s*["']resize-for-builder["']/);
    assert.match(mainSrc, /ipcMain\.on\(\s*["']resize-for-chat["']/);
  });
});

describe("index.html — CSP: Fonts liegen lokal, das HUD lädt nichts von außen (2026-11-09, Kriterium 11)", () => {
  function cspContent() {
    const m = htmlSrc.match(/<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*content=(["'])((?:(?!\1)[\s\S])+)\1/i);
    assert.ok(m, "keine CSP <meta> gefunden");
    return m[2];
  }

  it("style-src und font-src erlauben nur 'self' — kein CDN, das bei jedem Start die IP bekäme", () => {
    const csp = cspContent();
    const styleSrc = csp.match(/style-src\s+([^;]+);/);
    const fontSrc = csp.match(/font-src\s+([^;]+);/);
    assert.ok(styleSrc, "kein style-src in der CSP");
    assert.ok(fontSrc, "kein font-src in der CSP");
    assert.deepEqual(new Set(styleSrc[1].trim().split(/\s+/)), new Set(["'self'", "'unsafe-inline'"]));
    assert.deepEqual(new Set(fontSrc[1].trim().split(/\s+/)), new Set(["'self'"]));
    assert.ok(!/https?:\/\//.test(csp.replace(/ws:\/\/localhost:8765/, "")), "keine externe Herkunft in der CSP");
  });

  it("KEINE Google-Fonts-Domain (fonts.googleapis.com/fonts.gstatic.com) wird als neue Herkunft vertraut", () => {
    // Nur die CSP selbst und die tatsächlichen <link href>-Ziele zählen — ein
    // erklärender Kommentar darf die Domain nennen (dokumentiert bewusst,
    // WARUM sie NICHT genutzt wird), ohne den Test auszulösen.
    const csp = cspContent();
    assert.ok(!/fonts\.googleapis\.com/.test(csp));
    assert.ok(!/fonts\.gstatic\.com/.test(csp));
    const hrefs = [...htmlSrc.matchAll(/href=["']([^"']+)["']/g)].map((m) => m[1]);
    assert.ok(hrefs.every((h) => !/fonts\.googleapis\.com|fonts\.gstatic\.com/.test(h)));
  });

  it("die Schriften kommen aus renderer/fonts/: jede Datei existiert, Lizenztext liegt daneben", () => {
    const links = [...htmlSrc.matchAll(/<link[^>]+rel=["']stylesheet["'][^>]+href=["']([^"']+)["']/g)].map((m) => m[1]);
    assert.deepEqual(links, ["fonts/fonts.css"]);
    const fontsDir = path.join(ROOT, "renderer", "fonts");
    const css = fs.readFileSync(path.join(fontsDir, "fonts.css"), "utf-8");
    const urls = [...css.matchAll(/url\(([^)]+)\)/g)].map((m) => m[1]);
    assert.ok(urls.length >= 6, "erwartet Geist Sans und Geist Mono in 400 und 500");
    for (const u of urls) {
      assert.match(u, /^\.\/[a-z0-9-]+\.woff2$/, `nur lokale Dateien: ${u}`);
      assert.ok(fs.existsSync(path.join(fontsDir, u)), `fehlt: ${u}`);
    }
    for (const family of ["Geist Sans", "Geist Mono"]) {          // Titanium Copper (2026-11-09)
      assert.ok(css.includes(`font-family: '${family}'`), family);
    }
    for (const name of ["geist-sans", "geist-mono"]) {
      assert.match(fs.readFileSync(path.join(fontsDir, `OFL-${name}.txt`), "utf-8"), /Open Font License/);
    }
  });

  it("script-src ist nur 'self' (seit 2026-09-23 keine 3D-Skripte mehr)", () => {
    const csp = cspContent();
    const scriptSrc = csp.match(/script-src\s+([^;]+);/);
    assert.deepEqual(scriptSrc[1].trim().split(/\s+/), ["'self'"]);
  });
});

describe("index.html — persistente Top-Bar bleibt in Core UND Build sichtbar", () => {
  it(".top-bar liegt VOR .content-area im Markup (Kopfzeile, nicht Teil der wechselnden Ansichten)", () => {
    const topBar = htmlSrc.indexOf('<div class="top-bar">');
    const contentArea = htmlSrc.indexOf('<div class="content-area">');
    assert.ok(topBar > 0 && contentArea > topBar);
  });

  it(".content-area umschließt sowohl #chat-view als auch #builder-view (kreuzblenden sich dort)", () => {
    const contentAreaStart = htmlSrc.indexOf('<div class="content-area">');
    const chatView = htmlSrc.indexOf('<div id="chat-view">');
    const builderView = htmlSrc.indexOf('<div id="builder-view"');
    assert.ok(contentAreaStart > 0 && contentAreaStart < chatView && chatView < builderView);
  });

  it(".top-bar hat einen höheren z-index als der absolut positionierte Inhaltsbereich (kein Verdecken durch #builder-view)", () => {
    assert.match(htmlSrc, /\.top-bar\{[^}]*z-index:\s*3/);
  });

  it("#mode-core-btn und #builder-link (Build-Tab) sitzen beide im mode-switch der Top-Bar", () => {
    const topBarStart = htmlSrc.indexOf('<div class="top-bar">');
    const contentAreaStart = htmlSrc.indexOf('<div class="content-area">');
    const barHtml = htmlSrc.slice(topBarStart, contentAreaStart);
    assert.match(barHtml, /id="mode-core-btn"/);
    assert.match(barHtml, /id="builder-link"/);
    assert.match(barHtml, /id="voice-pill"/);
    assert.match(barHtml, /id="state-label"/);
  });
});

describe("index.html — Sternensystem-Stage enthält alle für star-system.js nötigen Anker", () => {
  it("hat #star-system (rotierender Container) und #stage-caption", () => {
    assert.match(htmlSrc, /<div class="system" id="star-system">/);
    assert.match(htmlSrc, /id="stage-caption"/);
  });

  it("lädt star-system.js nach builder-view.js und vor app.js", () => {
    const builderView = htmlSrc.indexOf('src="builder-view.js"');
    const starSystem = htmlSrc.indexOf('src="star-system.js"');
    const app = htmlSrc.indexOf('src="app.js"');
    assert.ok(builderView > 0 && builderView < starSystem && starSystem < app);
  });

  it("das rechte Rail hat #rn-list für die 'Relevant Now'-Karten", () => {
    assert.match(htmlSrc, /id="rn-list"/);
  });
});

describe("star-system.js — reiner DOM-Renderer, keine riskanten Patterns", () => {
  it("exponiert window.TrinityStarSystem.render", () => {
    assert.match(starSystemSrc, /window\.TrinityStarSystem\s*=/);
    assert.match(starSystemSrc, /render\s*\(/);
  });

  it("ruft nie eval/Function/document.write auf und setzt nie .innerHTML mit Inhalt", () => {
    assert.ok(!has(starSystemSrc, /\beval\s*\(/));
    assert.ok(!has(starSystemSrc, /new\s+Function\s*\(/));
    assert.ok(!has(starSystemSrc, /document\.write\s*\(/));
    assert.ok(!has(starSystemSrc, /\.innerHTML\s*=/));
  });

  it("nutzt title-Attribute (Tooltip) für den vollen Pfad je Satellit/Hub", () => {
    assert.match(starSystemSrc, /\.title\s*=\s*n\.path/);
  });

  it("bekannte Mockup-Positionen sind deterministisch, unbekannte Dateien bekommen eine Ausweichposition statt zu fehlen", () => {
    assert.match(starSystemSrc, /KNOWN_POSITIONS/);
    assert.match(starSystemSrc, /function\s+fallbackPosition/);
  });
});

describe("app.js — Dashboard-Daten (WS `dashboard_data`) und Meldungen-Badge", () => {
  it("reagiert auf den WS-Typ dashboard_data und rendert Sternensystem + Relevant Now", () => {
    assert.match(appSrc, /data\.type\s*===\s*["']dashboard_data["']/);
    assert.match(appSrc, /TrinityStarSystem\?\.render\(/);
    assert.match(appSrc, /function\s+renderRelevantNow/);
  });

  it("baut die Relevant-Now-Karten über createElement/textContent, nie innerHTML", () => {
    assert.ok(!/rnList\.innerHTML\s*=/.test(appSrc));
  });

  it("der Core-Tab (#mode-core-btn) ruft closeBuilderMode auf — Gegenstück zu #builder-link/openBuilderMode", () => {
    assert.match(appSrc, /getElementById\(["']mode-core-btn["']\)\?\.addEventListener\(["']click["'],\s*closeBuilderMode\)/);
  });

  it("das Meldungen-Badge zählt echte aktive Systemmeldungen (kein hart kodierter Wert wie im Design-Mockup)", () => {
    assert.match(appSrc, /activeNoticeCodes/);
    assert.match(appSrc, /function\s+updateMeldungenBadge/);
    assert.ok(!/id="meldungen-badge"[^>]*>2</.test(htmlSrc), "Badge-Startwert sollte nicht das Mockup-'2' hart kodieren");
  });

  it("die Waveform-Canvas bleibt funktional (waveform.js unverändert), ist aber visuell versteckt", () => {
    assert.match(appSrc, /window\.TrinityWaveform\(canvas,\s*stateLabel\)/);
    assert.match(htmlSrc, /#hud-top\{[^}]*width:\s*0;\s*height:\s*0/);
  });
});

describe("config/dashboard_groups.json + backend/services/project_map_service.py — nur Referenzprüfung im Frontend-Kommentar", () => {
  it("app.js dokumentiert die Quelle der dashboard_data-Nachricht (Nachvollziehbarkeit)", () => {
    assert.match(appSrc, /_send_dashboard_data/);
  });
});
